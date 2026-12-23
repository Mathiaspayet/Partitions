"""
API v1 des tablettes (préfixe /api/v1/, architecture §6).

Chaque vue est enveloppée par @vue_api (méthodes, CSRF exempté, no-store, erreurs en JSON) et, sauf
l'appairage et la preuve d'identité, par @jeton_appareil (request.appareil). Les règles de synchro ne
sont pas ici : le tirage et l'envoi appellent bibliotheque.echanges (tirer, appliquer_changements), et
l'envoi d'un fichier appelle importation.services.recevoir.
"""
import json
import logging
import uuid as uuid_module
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from django.utils import timezone

from bibliotheque import appairage as regles
from bibliotheque import droits, echanges, revisions
from bibliotheque.models import Partie, Reglage
from comptes.reseau import adresse_ip, est_reseau_local
from importation import services as imports
from importation.models import Import

from . import fichiers, services
from .authentification import jeton_appareil, version_a_jour, vue_api
from .erreurs import reponse_erreur, reponse_json, reponse_sans_code
from .models import Appareil, JournalAppareil

journal = logging.getLogger("partitions.api")

# Journal des tablettes (POST /api/v1/journal) : bornes d'un envoi et d'une journée.
EVENEMENTS_PAR_ENVOI = 500  # au-delà : 413 « requete_trop_grosse »
EVENEMENTS_PAR_JOUR = 5000  # par appareil, sur 24 h glissantes : au-delà, les événements sont ignorés
LONGUEUR_MESSAGE = 2000
TAILLE_DETAILS = 8 * 1024
NIVEAUX = ("debug", "info", "attention", "erreur")

UUIDS_PAR_DEMANDE = 200  # GET /api/v1/imports?uuids=…


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------


class CorpsInvalide(ValueError):
    """Corps JSON illisible : 400 avec ce message."""


class CorpsTropGros(ValueError):
    """Corps au-delà de la limite : 413 « requete_trop_grosse »."""


def _lire_json(request, taille_max=None):
    """Le corps JSON (un objet) de la requête ; CorpsInvalide ou CorpsTropGros sinon."""
    longueur = request.META.get("CONTENT_LENGTH") or "0"
    if taille_max is not None and longueur.isdigit() and int(longueur) > taille_max:
        raise CorpsTropGros(f"{longueur} octets")
    try:
        corps = request.body
    except RequestDataTooBig:
        raise CorpsTropGros("au-delà de DATA_UPLOAD_MAX_MEMORY_SIZE") from None
    if taille_max is not None and len(corps) > taille_max:
        raise CorpsTropGros(f"{len(corps)} octets")
    try:
        donnees = json.loads(corps.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise CorpsInvalide("Le corps de la requête n'est pas du JSON valide.") from None
    if not isinstance(donnees, dict):
        raise CorpsInvalide("Le corps de la requête doit être un objet JSON.")
    return donnees


def _avec_corps(taille_max=None):
    """Décorateur : lit le corps JSON dans request.donnees, avec les réponses 400 et 413."""

    def decorer(vue):
        def lue(request, *args, **kwargs):
            try:
                request.donnees = _lire_json(request, taille_max)
            except CorpsTropGros as erreur:
                return reponse_erreur("requete_trop_grosse", cause=str(erreur))
            except CorpsInvalide as erreur:
                return reponse_sans_code(str(erreur), 400)
            return vue(request, *args, **kwargs)

        return lue

    return decorer


def _utilisateur(compte):
    """Une personne est désignée par l'uuid de son Profil (§6.2)."""
    profil = compte.profil
    return {"uuid": str(profil.uuid), "nom_affiche": profil.nom_affiche}


def _appareil(appareil):
    return {
        "uuid": str(appareil.uuid),
        "nom": appareil.nom,
        "modele": appareil.modele,
        "perimetre": appareil.perimetre,
        "inclure_autre_compte": appareil.inclure_autre_compte,
        "version_app": appareil.version_app,
    }


def _epoque():
    return Reglage.lire(Reglage.EPOQUE)


def _revision_restauration():
    """Compteur de la dernière sauvegarde restaurée (§6.5), publié avec l'époque ; 0 sans restauration."""
    return int(Reglage.lire(Reglage.REVISION_RESTAURATION) or 0)


# ---------------------------------------------------------------------------
# Appairage et preuve d'identité (§6.6), sans jeton
# ---------------------------------------------------------------------------


@vue_api("POST")
@_avec_corps(taille_max=16 * 1024)
def appairage(request):
    """
    {"code", "nom", "modele", "version_app"}
    -> 201 {"jeton", "appareil", "utilisateur", "adresses", "epoque", "revision_restauration"}.

    Deux codes, deux chemins qui ne se croisent jamais (§6.6) :

    - 8 caractères : seulement pour une demande venue directement du réseau de la maison (même règle que
      /identite). C'est un secret court qui peut circuler en clair en http. Racheté à travers le proxy de
      DSM, il se relaierait : un faux NAS sur un Wi-Fi étranger le recevrait de la tablette en http,
      l'enverrait au vrai NAS par https et garderait le jeton. Sinon 403 « appairage_hors_maison ».
    - 16 caractères : seulement en https (par le proxy), où le certificat prouve que c'est le bon NAS.
      Sinon 403 « appairage_sans_https ».

    Ces deux refus passent avant tout le reste : le code n'est pas consommé, aucun essai n'est compté.
    """
    donnees = request.donnees
    code = donnees.get("code")
    a_la_maison = est_reseau_local(request)
    code_long = regles.normaliser_code_distant(code) is not None
    if code_long:
        if not request.is_secure():
            return reponse_erreur(
                "appairage_sans_https",
                cause="code à distance reçu sans https (le proxy inversé doit envoyer X-Forwarded-Proto : https)",
            )
    elif regles.normaliser_code(code) is not None and not a_la_maison:
        return reponse_erreur("appairage_hors_maison", cause="code de la maison reçu hors du réseau de la maison")
    # Un code mal formé est un essai raté, compté du côté d'où il vient.
    resultat = services.appairer(
        code,
        nom=donnees.get("nom"),
        modele=donnees.get("modele"),
        version_app=donnees.get("version_app"),
        ip=adresse_ip(request),
        distant=code_long or not a_la_maison,
    )
    if isinstance(resultat, services.Refus):
        entetes = {"Retry-After": str(resultat.attente_s)} if resultat.attente_s else None
        return reponse_erreur(resultat.code, entetes=entetes)
    appareil = resultat.appareil
    return reponse_json(
        {
            "jeton": resultat.jeton,
            "appareil": {"uuid": str(appareil.uuid), "nom": appareil.nom, "perimetre": appareil.perimetre},
            "utilisateur": _utilisateur(appareil.utilisateur),
            "adresses": services.adresses_tablettes(),
            "epoque": _epoque(),
            "revision_restauration": _revision_restauration(),
        },
        statut=201,
    )


@vue_api("POST")
@_avec_corps(taille_max=4 * 1024)
def identite(request):
    """
    {"appareil": "<uuid>", "defi": "<32 octets base64>"} -> {"preuve": HMAC-SHA256 en hexadécimal}.

    Seulement pour une demande venue directement du réseau de la maison (§6.6) : la preuve ne sert
    qu'aux adresses http, toujours locales. Rendue à travers le proxy de DSM, elle se relaierait : un
    faux NAS sur un Wi-Fi étranger la demanderait au vrai par https, puis recevrait le jeton en clair.
    Même réponse qu'un appareil inconnu, pour ne rien apprendre à qui essaie depuis Internet.
    """
    if not est_reseau_local(request):
        return reponse_sans_code("Cet appareil n'est pas connu de ce serveur.", 404)
    defi = request.donnees.get("defi")
    if regles.decoder_defi(defi) is None:
        return reponse_sans_code("Le défi doit faire 32 octets, écrits en base64 standard (44 caractères).", 400)
    try:
        uuid_appareil = uuid_module.UUID(str(request.donnees.get("appareil")))
    except ValueError:
        return reponse_sans_code("Cet appareil n'est pas connu de ce serveur.", 404)
    appareil = Appareil.objects.filter(uuid=uuid_appareil, actif=True).only("jeton_empreinte").first()
    if appareil is None:
        return reponse_sans_code("Cet appareil n'est pas connu de ce serveur.", 404)
    return reponse_json({"preuve": regles.preuve_identite(appareil.jeton_empreinte, defi)})


# ---------------------------------------------------------------------------
# Moi
# ---------------------------------------------------------------------------


def _moi(appareil):
    return {
        "utilisateur": _utilisateur(appareil.utilisateur),
        "appareil": _appareil(appareil),
        "serveur": {
            "version": settings.BUILD_VERSION,
            "revision": revisions.valeur_actuelle(),
            "seuil": echanges.seuil_de(appareil.utilisateur)[0],
            "epoque": _epoque(),
            "revision_restauration": _revision_restauration(),
            "version_app_minimale": services.version_minimale(),
        },
        "adresses": services.adresses_tablettes(),
    }


@vue_api("GET", "PATCH")
@jeton_appareil
def moi(request):
    """GET : qui je suis et l'état du serveur ; PATCH : nom, périmètre, version, état de la tablette."""
    if request.method == "PATCH":
        try:
            donnees = _lire_json(request, taille_max=services.TAILLE_MAX_ETAT + 16 * 1024)
        except CorpsTropGros as erreur:
            return reponse_erreur("requete_trop_grosse", cause=str(erreur))
        except CorpsInvalide as erreur:
            return reponse_sans_code(str(erreur), 400)
        try:
            services.modifier_depuis_la_tablette(request.appareil, donnees)
        except services.ModificationInvalide as erreur:
            return reponse_sans_code(str(erreur), 400)
    return reponse_json(_moi(request.appareil))


# ---------------------------------------------------------------------------
# Synchro (§6.2 à §6.4) : tout le métier est dans bibliotheque.echanges
# ---------------------------------------------------------------------------


def _entier_positif(texte, defaut):
    if texte in (None, ""):
        return defaut
    texte = texte.strip()
    if not texte.isdigit() or len(texte) > 18:
        raise ValueError(texte)
    return int(texte)


@vue_api("GET", "POST")
@jeton_appareil
@version_a_jour
def synchro(request):
    if request.method == "POST":
        return _envoi(request)
    try:
        depuis = _entier_positif(request.GET.get("depuis"), 0)
        limite = _entier_positif(request.GET.get("limite"), echanges.LIMITE_DEFAUT)
    except ValueError:
        return reponse_sans_code("« depuis » et « limite » doivent être des nombres entiers positifs.", 400)
    complet = request.GET.get("complet", "").lower() in ("1", "true", "vrai", "oui")
    appareil = request.appareil
    reponse = echanges.tirer(depuis, limite, complet, compte=appareil.utilisateur, deja_vu=appareil.revision_vue)
    if reponse["revision"] != appareil.revision_vue and not reponse["reinitialiser"]:
        Appareil.objects.filter(pk=appareil.pk).update(revision_vue=reponse["revision"])
        appareil.revision_vue = reponse["revision"]
    return reponse_json(reponse)


def _envoi(request):
    try:
        corps = _lire_json(request, taille_max=echanges.TAILLE_MAX_ENVOI)
    except CorpsTropGros as erreur:
        return reponse_erreur("requete_trop_grosse", cause=str(erreur))
    except CorpsInvalide as erreur:
        return reponse_sans_code(str(erreur), 400)
    changements = corps.get("changements")
    if not isinstance(changements, list):
        return reponse_sans_code("« changements » doit être une liste.", 400)
    try:
        resultat = echanges.appliquer_changements(
            changements,
            utilisateur=request.appareil.utilisateur,
            appareil=request.appareil,
            via="tablette",
            horloge_envoi=corps.get("horloge_envoi"),
            # Marque d'une restitution après une restauration de la base (§6.4, §6.5) : true exactement.
            restitution=corps.get("restitution") is True,
        )
    except echanges.RequeteTropGrosse as erreur:
        return reponse_erreur("requete_trop_grosse", cause=str(erreur))
    return reponse_json(resultat)


# ---------------------------------------------------------------------------
# Fichiers et miniatures
# ---------------------------------------------------------------------------


@vue_api("GET")
@jeton_appareil
def fichier(request, sha256):
    return fichiers.servir_fichier(request, sha256, pour=request.appareil.utilisateur)


@vue_api("GET")
@jeton_appareil
def miniature(request, sha256, page):
    return fichiers.servir_miniature(request, sha256, int(page), pour=request.appareil.utilisateur)


# ---------------------------------------------------------------------------
# Imports envoyés par la tablette (§12.11)
# ---------------------------------------------------------------------------


def _resume_import(imp):
    return {"uuid": str(imp.uuid), "etat": imp.etat, "nom": imp.nom_origine}


@vue_api("GET", "POST")
@jeton_appareil
@version_a_jour
def imports_(request):
    if request.method == "GET":
        return _etat_imports(request)
    # Un fichier trop gros est refusé avant d'être lu (un fichier par requête).
    longueur = request.META.get("CONTENT_LENGTH") or "0"
    if longueur.isdigit() and int(longueur) > settings.PARTITIONS_TAILLE_MAX_FICHIER + 1024 * 1024:
        return reponse_erreur("fichier_trop_gros", cause=f"{longueur} octets annoncés")
    envoi = request.FILES.get("fichier")
    if envoi is None:
        return reponse_sans_code("Aucun fichier reçu : le champ « fichier » est obligatoire.", 400)
    uuid_import = (request.POST.get("uuid") or "").strip() or None
    if uuid_import is not None:
        try:
            uuid_import = str(uuid_module.UUID(uuid_import))
        except ValueError:
            return reponse_sans_code("« uuid » n'est pas un identifiant valide.", 400)
        autre = Import.objects.filter(uuid=uuid_import).exclude(utilisateur=request.appareil.utilisateur).exists()
        if autre:
            return reponse_sans_code("Cet identifiant d'envoi est déjà pris par un autre compte.", 400)
    nom = (request.POST.get("nom") or "").strip() or envoi.name
    try:
        imp = imports.recevoir(
            envoi,
            nom,
            source=Import.Source.APPLI,
            utilisateur=request.appareil.utilisateur,
            uuid=uuid_import,
            uuid_partie=(request.POST.get("uuid_partie") or "").strip() or None,
        )
    except imports.ImportRefuse as erreur:
        if erreur.code:
            return reponse_erreur(erreur.code, cause=erreur.message)
        return reponse_sans_code(erreur.message, erreur.statut)
    return reponse_json({"import": _resume_import(imp)}, statut=200 if imp.deja_recu else 201)


def _etat_imports(request):
    """{"imports": [{"uuid", "etat", "oeuvres", "parties", "doublon_parties"}]}, dans l'ordre demandé."""
    demandes = []
    for morceau in (request.GET.get("uuids") or "").split(","):
        try:
            valeur = uuid_module.UUID(morceau.strip())
        except ValueError:
            continue
        if valeur not in demandes:
            demandes.append(valeur)
    if len(demandes) > UUIDS_PAR_DEMANDE:
        return reponse_erreur("requete_trop_grosse", cause=f"{len(demandes)} uuids demandés")
    trouves = {
        imp.uuid: imp
        for imp in Import.objects.filter(uuid__in=demandes, utilisateur=request.appareil.utilisateur).select_related(
            "doublon_de", "doublon_import"
        )
    }
    regard = droits.Regard(request.appareil.utilisateur)
    resultat = []
    for valeur in demandes:
        imp = trouves.get(valeur)
        if imp is None:
            continue
        # Doublon d'un Fichier ou d'un autre import (le cas habituel d'un envoi de tablette).
        # Sans celles d'un groupe que ce compte ne voit pas (§4.7) : la page Import lui dit alors quoi faire.
        doublons = imports.parties_du_doublon(imp)
        vues = {str(uuid) for uuid in regard.visibles(Partie).filter(uuid__in=doublons).values_list("uuid", flat=True)}
        resultat.append(
            {
                "uuid": str(imp.uuid),
                "etat": imp.etat,
                "oeuvres": [str(uuid) for uuid in imp.oeuvres or []],
                "parties": [str(uuid) for uuid in imp.parties or []],
                "doublon_parties": [uuid for uuid in doublons if uuid in vues],
            }
        )
    return reponse_json({"imports": resultat})


# ---------------------------------------------------------------------------
# Application (mise à jour de l'appli, §12.11)
# ---------------------------------------------------------------------------


@vue_api("GET")
@jeton_appareil
def application(request):
    version = fichiers.version_apk()
    if version is None:
        return reponse_erreur("fichier_introuvable", cause="pas d'APK sur ce serveur")
    return reponse_json(version)


@vue_api("GET")
@jeton_appareil
def application_apk(request):
    return fichiers.servir_apk(request)


# ---------------------------------------------------------------------------
# Journal de la tablette
# ---------------------------------------------------------------------------


def _details_bornes(details):
    """Les détails d'un événement, 8 Ko au plus en JSON (sinon remplacés par un résumé)."""
    if details is None:
        return None
    try:
        texte = json.dumps(details, ensure_ascii=False)
    except (TypeError, ValueError):
        return {"illisible": True}
    if len(texte.encode("utf-8")) <= TAILLE_DETAILS:
        return details
    return {"tronque": True, "taille": len(texte.encode("utf-8")), "debut": texte[:2000]}


@vue_api("POST")
@jeton_appareil
@_avec_corps(taille_max=settings.DATA_UPLOAD_MAX_MEMORY_SIZE)
def journal_(request):
    """
    {"evenements": [{"quand", "niveau", "message", "details"}]} (500 au plus) -> {"enregistres", "ignores"}.
    Message coupé à 2 000 caractères, détails à 8 Ko ; au plus 5 000 événements par appareil et par 24 h.
    """
    evenements = request.donnees.get("evenements")
    if not isinstance(evenements, list):
        return reponse_sans_code("« evenements » doit être une liste.", 400)
    if len(evenements) > EVENEMENTS_PAR_ENVOI:
        return reponse_erreur("requete_trop_grosse", cause=f"{len(evenements)} événements")
    maintenant = timezone.now()
    appareil = request.appareil
    deja = JournalAppareil.objects.filter(appareil=appareil, recu_le__gt=maintenant - timedelta(hours=24)).count()
    place = max(0, EVENEMENTS_PAR_JOUR - deja)
    lignes, ignores = [], 0
    for evenement in evenements:
        if not isinstance(evenement, dict) or not isinstance(evenement.get("message"), str):
            ignores += 1
            continue
        if len(lignes) >= place:
            ignores += 1
            continue
        try:
            quand = echanges.lire_date_heure(evenement.get("quand"))
        except (ValueError, OverflowError):  # date absente, mal écrite ou hors calendrier
            quand = maintenant
        niveau = str(evenement.get("niveau") or "info").strip().lower()[:10]
        lignes.append(
            JournalAppareil(
                appareil=appareil,
                quand=quand,
                niveau=niveau if niveau in NIVEAUX else "info",
                message=evenement["message"][:LONGUEUR_MESSAGE],
                details=_details_bornes(evenement.get("details")),
                recu_le=maintenant,
            )
        )
    # JournalAppareil n'est pas synchronisable : l'écriture groupée est permise (§4.0.1).
    JournalAppareil.objects.bulk_create(lignes)
    if ignores:
        journal.info("Journal de l'appareil %s : %s événement(s) ignoré(s)", appareil.uuid, ignores)
    return reponse_json({"enregistres": len(lignes), "ignores": ignores})


# ---------------------------------------------------------------------------
# Adresse inconnue sous /api/v1/
# ---------------------------------------------------------------------------


@vue_api("GET", "POST", "PATCH", "PUT", "DELETE")
def introuvable(request, chemin=""):
    return reponse_sans_code("Cette adresse n'existe pas dans l'API des tablettes.", 404, cause=request.path)
