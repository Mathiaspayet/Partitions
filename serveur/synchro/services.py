"""
Appareils et appairage (architecture §4.3 et §6.6) : le « métier » derrière l'API et les pages.

- adresses_tablettes() : les adresses données aux tablettes (PARTITIONS_ADRESSES, normalisées et
  filtrées par la politique des adresses, dans l'ordre d'essai).
- bilan_adresses() / signaler_adresses() : PARTITIONS_ADRESSES relue au démarrage de l'appli (message
  clair au journal) et sur la page État (§6.6).
- creer_codes(utilisateur) : un code de 8 caractères (Crockford base32) pour la maison et, si le NAS a
  une adresse https, un code de 16 caractères pour ailleurs ; valables 10 minutes, l'un ou l'autre une
  seule fois ; seuls leurs SHA-256 sont gardés ; un nouveau code annule les codes non utilisés du même
  compte. creer_code(utilisateur) : le même, pour qui n'a besoin que du code de la maison.
- appairer(...) : vérifie un code saisi sur une tablette (avec les limites d'essais) et crée l'Appareil
  avec son jeton (renvoyé une seule fois, seul son SHA-256 est gardé).
- revoquer(), renommer(), modifier_depuis_la_tablette() : changements d'un appareil, tracés dans
  l'historique.

Les règles pures (alphabet, normalisation, empreintes, politique des adresses, lien du QR) sont dans
bibliotheque/appairage.py, partagées avec le noyau Kotlin par contrats/appairage.json et adresses.json.
"""
import json
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from bibliotheque import appairage as regles
from bibliotheque import historique
from bibliotheque.models import Reglage

from .models import Appareil, CodeAppairage, EssaiAppairage

journal = logging.getLogger("partitions.appairage")

DUREE_CODE = timedelta(minutes=10)
FENETRE_ESSAIS = timedelta(minutes=10)
ESSAIS_RATES_PAR_ADRESSE = 5  # au-delà : 429 « trop_d_essais » pour cette adresse
ESSAIS_RATES_TOUTES_ADRESSES = 20  # à la maison seulement ; au-delà : tous les codes en cours sont annulés
ESSAIS_DISTANTS_GARDES = 200  # venus d'Internet, par fenêtre : au-delà, on refuse sans plus rien écrire en base
VU_LE_TOUTES_LES = timedelta(minutes=5)  # Appareil.vu_le réécrit au plus toutes les 5 minutes (§4.0.2)

LONGUEUR_NOM = 100
LONGUEUR_MODELE = 200
LONGUEUR_VERSION = 50
TAILLE_MAX_ETAT = 64 * 1024  # Appareil.etat envoyé par la tablette (PATCH /moi)


# ---------------------------------------------------------------------------
# Adresses
# ---------------------------------------------------------------------------


_deja_signalees = set()  # adresses refusées déjà écrites au journal (une fois par processus)


def adresses_tablettes():
    """
    Les adresses de PARTITIONS_ADRESSES que les tablettes accepteront, normalisées, sans doublon, dans
    l'ordre (une adresse refusée par la politique est écartée et signalée une fois au journal).
    """
    adresses = []
    for brute in settings.PARTITIONS_ADRESSES:
        adresse = regles.normaliser_adresse(brute)
        if adresse is None or not regles.adresse_autorisee(adresse):
            if brute not in _deja_signalees:
                _deja_signalees.add(brute)
                journal.warning("Adresse de PARTITIONS_ADRESSES écartée (les tablettes la refuseraient) : %s", brute)
            continue
        if adresse not in adresses:
            adresses.append(adresse)
    return adresses


# Fin de phrase des problèmes d'adresses : le .env est récrit par la tâche d'installation, le modifier à la
# main ne servirait à rien.
COMMENT_CHANGER = (
    "dans l'option --adresses de la tâche d'installation, puis relancez l'installation (guide d'installation, "
    "« Changer une adresse ou un dossier partagé »)."
)


def bilan_adresses():
    """
    Relecture complète de PARTITIONS_ADRESSES avec la même règle que les tablettes (§6.6) :
    {"acceptees": [adresses normalisées], "problemes": [phrases à montrer telles quelles]}.
    Chaque phrase dit ce qui ne va pas puis quoi faire. Sur un poste de développement sans adresse
    déclarée, rien n'est signalé.
    """
    acceptees, problemes = [], []
    for brute in settings.PARTITIONS_ADRESSES:
        adresse = regles.normaliser_adresse(brute)
        if adresse is None:
            problemes.append(
                f"L'adresse « {brute} » du fichier .env (PARTITIONS_ADRESSES) n'est pas valide : elle est ignorée. "
                "Écrivez-la sous la forme http://192.168.1.10:8050 ou https://partitions.votre-domaine "
                + COMMENT_CHANGER
            )
        elif not regles.adresse_autorisee(adresse):
            problemes.append(
                f"L'adresse « {brute} » du fichier .env (PARTITIONS_ADRESSES) est en http vers un nom public : "
                "les tablettes la refuseraient, elle est ignorée. En http, seule l'adresse IP du NAS à la maison "
                "est permise ; depuis l'extérieur, utilisez l'adresse en https."
            )
        elif adresse not in acceptees:
            acceptees.append(adresse)
    if not acceptees:
        if settings.PARTITIONS_ADRESSES or not settings.MODE_DEVELOPPEMENT:
            problemes.append(
                "Aucune adresse utilisable n'est déclarée (PARTITIONS_ADRESSES dans le fichier .env) : "
                "les tablettes ne peuvent pas être appairées et le connecteur Claude est indisponible. "
                "Ajoutez l'adresse du NAS " + COMMENT_CHANGER
            )
        return {"acceptees": acceptees, "problemes": problemes}
    if not any(adresse.startswith("https://") for adresse in acceptees):
        problemes.append(
            "Aucune adresse en https n'est déclarée : le connecteur Claude est indisponible et les tablettes "
            "ne se relient et ne se synchronisent qu'à la maison. Pour y remédier, ajoutez https://partitions.votre-domaine "
            "à PARTITIONS_ADRESSES (guide d'installation, accès depuis l'extérieur)."
        )
    if not any(adresse.startswith("http://") for adresse in acceptees):
        problemes.append(
            "Aucune adresse du réseau de la maison n'est déclarée : les tablettes passent toujours par "
            "Internet, même à la maison. Ajoutez http://<adresse IP du NAS>:8050 à PARTITIONS_ADRESSES."
        )
    return {"acceptees": acceptees, "problemes": problemes}


def signaler_adresses():
    """Au démarrage de l'appli : écrit au journal les adresses retenues et chaque problème trouvé."""
    bilan = bilan_adresses()
    for probleme in bilan["problemes"]:
        journal.warning("%s", probleme)
    if bilan["acceptees"]:
        journal.info("Adresses données aux tablettes, dans l'ordre : %s", ", ".join(bilan["acceptees"]))
    return bilan


def adresse_locale(adresses=None):
    """L'adresse à afficher en gros pour la saisie à la main : la première en http (réseau de la maison)."""
    adresses = adresses_tablettes() if adresses is None else adresses
    for adresse in adresses:
        if adresse.startswith("http://"):
            return adresse
    return adresses[0] if adresses else ""


def adresse_distante(adresses=None):
    """L'adresse qui marche de partout : la première en https, ou « » si l'accès extérieur n'est pas en place."""
    adresses = adresses_tablettes() if adresses is None else adresses
    return next((adresse for adresse in adresses if adresse.startswith("https://")), "")


# ---------------------------------------------------------------------------
# Codes d'appairage
# ---------------------------------------------------------------------------


@dataclass
class Codes:
    """Les codes d'une demande, en clair : montrés une seule fois, jamais gardés. « distant » : None sans adresse https."""

    maison: str
    distant: str | None
    objet: CodeAppairage


def tirer_code(longueur=regles.LONGUEUR_CODE):
    """8 caractères de l'alphabet Crockford (16 pour le code à distance), tirés par secrets.choice."""
    return "".join(secrets.choice(regles.ALPHABET) for _ in range(longueur))


def creer_code(utilisateur):
    """(code de la maison en clair, CodeAppairage) : voir creer_codes()."""
    codes = creer_codes(utilisateur)
    return codes.maison, codes.objet


def creer_codes(utilisateur):
    """
    Nouveaux codes pour ce compte : celui de la maison et, si une adresse https est déclarée, celui qui
    sert ailleurs (§6.6). Les codes non utilisés du même compte sont annulés, les deux à la fois (leur
    validité s'arrête maintenant). Les codes en clair sont seulement dans la réponse.
    """
    maintenant = timezone.now()
    a_distance = bool(adresse_distante())
    for _essai in range(5):
        code = tirer_code()
        distant = tirer_code(regles.LONGUEUR_CODE_DISTANT) if a_distance else None
        try:
            with transaction.atomic():
                CodeAppairage.objects.filter(utilisateur=utilisateur, utilise=False, expire_le__gt=maintenant).update(
                    expire_le=maintenant
                )
                objet = CodeAppairage.objects.create(
                    code_empreinte=regles.empreinte(code),
                    code_distant_empreinte=regles.empreinte(distant) if distant else None,
                    utilisateur=utilisateur,
                    expire_le=maintenant + DUREE_CODE,
                )
        except IntegrityError:  # pragma: no cover - deux codes identiques : une chance sur 10^12
            continue
        return Codes(code, distant, objet)
    raise RuntimeError("Impossible de tirer un code d'appairage libre.")  # pragma: no cover


def etat_code(objet):
    """« utilise », « expire » ou « valable »."""
    if objet.utilise:
        return "utilise"
    if objet.expire_le <= timezone.now():
        return "expire"
    return "valable"


# ---------------------------------------------------------------------------
# Appairage d'une tablette
# ---------------------------------------------------------------------------


@dataclass
class Refus:
    """Un appairage refusé : code de contrats/erreurs.json et, pour un 429, l'attente conseillée."""

    code: str
    attente_s: int = 0


@dataclass
class Appairage:
    appareil: Appareil
    jeton: str


def _texte(valeur, longueur, defaut=""):
    """Un texte court reçu de la tablette : espaces aux bords retirés, coupé à « longueur »."""
    if not isinstance(valeur, str):
        return defaut
    valeur = re.sub(r"\s+", " ", valeur).strip()
    return valeur[:longueur] or defaut


def _echecs_recents(maintenant, *, distant):
    """
    Les essais ratés des 10 dernières minutes, à la maison ou venus d'Internet : deux comptes séparés.
    N'importe qui peut envoyer des codes faux depuis Internet ; cela ne doit ni annuler les codes en
    cours, ni bloquer une tablette à la maison (§6.6).
    """
    return EssaiAppairage.objects.filter(reussi=False, distant=distant, quand__gt=maintenant - FENETRE_ESSAIS)


def attente_avant_essai(ip, maintenant=None, *, distant=False):
    """0 si cette adresse peut essayer un code, sinon le nombre de secondes à attendre (429)."""
    maintenant = maintenant or timezone.now()
    echecs = _echecs_recents(maintenant, distant=distant).filter(ip=ip).order_by("quand")
    nombre = echecs.count()
    if nombre < ESSAIS_RATES_PAR_ADRESSE:
        return 0
    # Le plus ancien des échecs qui comptent doit sortir de la fenêtre.
    plus_ancien = echecs[nombre - ESSAIS_RATES_PAR_ADRESSE].quand
    return max(1, int((plus_ancien + FENETRE_ESSAIS - maintenant).total_seconds()) + 1)


def _noter_echec(ip, maintenant, *, distant=False):
    """
    Un essai raté. À la maison, après 20 échecs en 10 minutes (toutes adresses), tous les codes en cours
    sont annulés : 8 caractères finiraient par se deviner. Jamais pour ceux d'Internet : les 16 caractères
    du code à distance (80 bits) ne se devinent pas, et l'annulation donnerait à n'importe qui le moyen
    d'empêcher l'ajout d'une tablette. On en garde au plus ESSAIS_DISTANTS_GARDES par fenêtre, pour qu'un
    robot ne remplisse pas la base.
    """
    if distant:
        if _echecs_recents(maintenant, distant=True).count() < ESSAIS_DISTANTS_GARDES:
            EssaiAppairage.objects.create(ip=ip, quand=maintenant, reussi=False, distant=True)
        return
    with transaction.atomic():
        EssaiAppairage.objects.create(ip=ip, quand=maintenant, reussi=False)
        echecs = _echecs_recents(maintenant, distant=False).count()
        if echecs < ESSAIS_RATES_TOUTES_ADRESSES:
            return
        annules = CodeAppairage.objects.filter(utilise=False, expire_le__gt=maintenant).update(expire_le=maintenant)
        if annules or echecs == ESSAIS_RATES_TOUTES_ADRESSES:
            historique.tracer(
                "appairage_bloque",
                None,
                par=None,
                via="systeme",
                resume=(
                    f"{echecs} codes d'appairage faux en 10 minutes : par précaution, les codes en cours ont "
                    "été annulés. Affichez un nouveau code pour ajouter une tablette."
                ),
                details={"echecs": echecs, "codes_annules": annules},
            )
    journal.warning("Appairage refusé (adresse %s)", ip or "inconnue")


def appairer(code_saisi, *, nom, modele, version_app, ip, distant=False):
    """
    Vérifie le code saisi sur la tablette et crée l'Appareil. « distant » : la demande est arrivée en
    https, avec un code de 16 caractères ; sinon c'est le code de 8 caractères de la maison (l'appelant a
    vérifié d'où elle vient, vues_api.appairage). Renvoie Appairage(appareil, jeton) ou Refus(code) :
    « trop_d_essais » (5 échecs pour cette adresse en 10 minutes), « code_invalide » (code mal formé ou
    inconnu), « code_expire » (plus de 10 minutes, déjà utilisé, ou annulé).
    """
    maintenant = timezone.now()
    attente = attente_avant_essai(ip, maintenant, distant=distant)
    if attente:
        # Pendant le blocage, les essais ne sont plus notés : la table ne grossit pas sous une attaque.
        return Refus("trop_d_essais", attente)

    if distant:
        code, champ = regles.normaliser_code_distant(code_saisi), "code_distant_empreinte"
    else:
        code, champ = regles.normaliser_code(code_saisi), "code_empreinte"
    objet = None
    if code is not None:
        objet = CodeAppairage.objects.select_related("utilisateur").filter(**{champ: regles.empreinte(code)}).first()
    if objet is None:
        _noter_echec(ip, maintenant, distant=distant)
        return Refus("code_invalide")
    if etat_code(objet) != "valable" or not objet.utilisateur.is_active:
        _noter_echec(ip, maintenant, distant=distant)
        return Refus("code_expire")

    utilisateur = objet.utilisateur
    jeton = secrets.token_urlsafe(32)
    nom = _texte(nom, LONGUEUR_NOM) or f"Tablette de {utilisateur.profil.nom_affiche}"
    with transaction.atomic():
        # Une seule fois : si deux tablettes envoient le même code en même temps (ou l'une le court et
        # l'autre le long), une seule l'emporte.
        pris = CodeAppairage.objects.filter(pk=objet.pk, utilise=False, expire_le__gt=maintenant).update(utilise=True)
        if not pris:
            EssaiAppairage.objects.create(ip=ip, quand=maintenant, reussi=False, distant=distant)
            return Refus("code_expire")
        appareil = Appareil.objects.create(
            utilisateur=utilisateur,
            nom=nom,
            modele=_texte(modele, LONGUEUR_MODELE),
            version_app=_texte(version_app, LONGUEUR_VERSION),
            jeton_empreinte=regles.empreinte(jeton),
            vu_le=maintenant,
        )
        EssaiAppairage.objects.create(ip=ip, quand=maintenant, reussi=True, distant=distant)
        historique.tracer(
            "appairer",
            appareil,
            par=utilisateur,
            via="tablette",
            appareil=appareil,
            resume=(
                f"Tablette « {appareil.nom} » ajoutée pour {utilisateur.profil.nom_affiche}"
                + (", par l'adresse en https." if distant else ".")
            ),
            details={"modele": appareil.modele, "version_app": appareil.version_app, "a_distance": distant},
        )
    return Appairage(appareil, jeton)


# ---------------------------------------------------------------------------
# Jeton et version de l'appli
# ---------------------------------------------------------------------------


def appareil_du_jeton(jeton):
    """L'Appareil actif de ce jeton (compte actif), ou None."""
    if not jeton or not isinstance(jeton, str) or len(jeton) > 200:
        return None
    try:
        empreinte = regles.empreinte(jeton)
    except UnicodeEncodeError:
        return None
    appareil = Appareil.objects.select_related("utilisateur", "utilisateur__profil").filter(
        jeton_empreinte=empreinte, actif=True
    ).first()
    if appareil is None or not appareil.utilisateur.is_active:
        return None
    return appareil


def noter_passage(appareil, version_app=None):
    """
    Met à jour vu_le (au plus toutes les 5 minutes, §4.0.2) et la version de l'appli annoncée par
    l'en-tête X-Version-App (seulement si elle change). Appareil n'est pas synchronisable : une
    écriture ciblée suffit.
    """
    maintenant = timezone.now()
    champs = {}
    if appareil.vu_le is None or maintenant - appareil.vu_le >= VU_LE_TOUTES_LES:
        champs["vu_le"] = maintenant
    version_app = _texte(version_app, LONGUEUR_VERSION) if version_app is not None else ""
    if version_app and version_app != appareil.version_app:
        champs["version_app"] = version_app
    if champs:
        Appareil.objects.filter(pk=appareil.pk).update(**champs)
        for champ, valeur in champs.items():
            setattr(appareil, champ, valeur)


def numero_de_version(version_app):
    """Le versionCode de l'appli (« 57 ») sous forme d'entier, ou None si le texte n'est pas un nombre."""
    texte = (version_app or "").strip()
    return int(texte) if texte.isdigit() and len(texte) <= 12 else None


def version_minimale():
    try:
        return int(Reglage.lire(Reglage.VERSION_APP_MINIMALE) or 0)
    except (TypeError, ValueError):
        return 0


def version_trop_ancienne(appareil):
    """Vrai si l'appli de cet appareil est sous Reglage("version_app_minimale") (§6.7)."""
    minimum = version_minimale()
    numero = numero_de_version(appareil.version_app)
    return bool(minimum) and numero is not None and numero < minimum


# ---------------------------------------------------------------------------
# Changements d'un appareil
# ---------------------------------------------------------------------------


def _nom_compte(utilisateur):
    profil = getattr(utilisateur, "profil", None)
    return getattr(profil, "nom_affiche", "") or utilisateur.get_username()


def _qui(appareil, par):
    """
    Les deux comptes de la maison peuvent renommer ou déconnecter toutes les tablettes (une tablette
    perdue se déconnecte depuis n'importe quel compte, §6.6). Quand ce n'est pas le compte de la
    tablette, l'historique le dit en toutes lettres : (« de Camille », « par Sacha »), sinon ("", "").
    """
    if par is None or par.pk == appareil.utilisateur_id:
        return "", ""
    return f" de {_nom_compte(appareil.utilisateur)}", f" par {_nom_compte(par)}"


def revoquer(appareil, *, par):
    """
    La tablette ne peut plus se synchroniser (401 « jeton_invalide »). Elle garde tout ce qu'elle a et
    continue de lire hors ligne (règle d'or n° 5) ; on la ré-appaire avec un nouveau code.
    """
    if not appareil.actif:
        return False
    de, par_qui = _qui(appareil, par)
    with transaction.atomic():
        appareil.actif = False
        appareil.save(update_fields=["actif"])
        historique.tracer(
            "revoquer",
            appareil,
            par=par,
            via="web",
            appareil=appareil,
            resume=f"Tablette « {appareil.nom} »{de} déconnectée du NAS{par_qui}.",
            details={"proprietaire": _nom_compte(appareil.utilisateur)},
        )
    return True


def renommer(appareil, nom, *, par, via="web"):
    nom = _texte(nom, LONGUEUR_NOM)
    if not nom:
        raise ValueError("Le nom de la tablette ne peut pas être vide.")
    if nom == appareil.nom:
        return False
    de, par_qui = _qui(appareil, par)
    with transaction.atomic():
        ancien = appareil.nom
        appareil.nom = nom
        appareil.save(update_fields=["nom"])
        historique.tracer(
            "renommer",
            appareil,
            par=par,
            via=via,
            appareil=appareil,
            resume=f"Tablette « {ancien} »{de} renommée « {nom} »{par_qui}.",
            details={"avant": ancien, "apres": nom, "proprietaire": _nom_compte(appareil.utilisateur)},
        )
    return True


class ModificationInvalide(ValueError):
    """Un champ de PATCH /api/v1/moi est mal formé ; le message dit lequel."""


def modifier_depuis_la_tablette(appareil, donnees):
    """
    PATCH /api/v1/moi : {"nom"?, "perimetre"?, "inclure_autre_compte"?, "version_app"?, "etat"?}.
    Tout est vérifié avant d'écrire (rien n'est écrit si un champ est mal formé). L'envoi de « etat »
    termine une synchro réussie (§12.3 règle 2) : derniere_synchro_reussie prend l'heure du serveur.
    """
    if not isinstance(donnees, dict):
        raise ModificationInvalide("Le corps doit être un objet JSON.")
    inconnus = set(donnees) - {"nom", "perimetre", "inclure_autre_compte", "version_app", "etat"}
    champs = {}
    if "nom" in donnees:
        nom = _texte(donnees["nom"], LONGUEUR_NOM)
        if not nom:
            raise ModificationInvalide("« nom » doit être un texte non vide.")
        champs["nom"] = nom
    if "perimetre" in donnees:
        if donnees["perimetre"] not in Appareil.Perimetre.values:
            raise ModificationInvalide(f"« perimetre » doit valoir {', '.join(Appareil.Perimetre.values)}.")
        champs["perimetre"] = donnees["perimetre"]
    if "inclure_autre_compte" in donnees:
        if not isinstance(donnees["inclure_autre_compte"], bool):
            raise ModificationInvalide("« inclure_autre_compte » doit être vrai ou faux.")
        champs["inclure_autre_compte"] = donnees["inclure_autre_compte"]
    if "version_app" in donnees:
        if not isinstance(donnees["version_app"], str):
            raise ModificationInvalide("« version_app » doit être un texte.")
        champs["version_app"] = _texte(donnees["version_app"], LONGUEUR_VERSION)
    if "etat" in donnees:
        etat = donnees["etat"]
        if not isinstance(etat, dict):
            raise ModificationInvalide("« etat » doit être un objet JSON.")
        if len(json.dumps(etat, ensure_ascii=False).encode("utf-8")) > TAILLE_MAX_ETAT:
            raise ModificationInvalide("« etat » est trop gros (64 Ko au plus).")
        champs["etat"] = etat
        champs["derniere_synchro_reussie"] = timezone.now()

    a_tracer = {cle: (getattr(appareil, cle), valeur) for cle, valeur in champs.items()
                if cle in ("nom", "perimetre", "inclure_autre_compte") and getattr(appareil, cle) != valeur}
    if champs:
        with transaction.atomic():
            for cle, valeur in champs.items():
                setattr(appareil, cle, valeur)
            appareil.save(update_fields=list(champs))
            if a_tracer:
                phrases = []
                if "nom" in a_tracer:
                    phrases.append(f"renommée « {a_tracer['nom'][1]} »")
                if "perimetre" in a_tracer:
                    phrases.append(f"périmètre « {Appareil.Perimetre(a_tracer['perimetre'][1]).label} »")
                if "inclure_autre_compte" in a_tracer:
                    phrases.append("parties de l'autre compte " + ("incluses" if a_tracer["inclure_autre_compte"][1] else "exclues"))
                historique.tracer(
                    "modifier",
                    appareil,
                    par=appareil.utilisateur,
                    via="tablette",
                    appareil=appareil,
                    resume=f"Tablette « {a_tracer.get('nom', (appareil.nom,))[0]} » : {', '.join(phrases)}.",
                    details={cle: {"avant": avant, "apres": apres} for cle, (avant, apres) in a_tracer.items()},
                )
    return sorted(inconnus)
