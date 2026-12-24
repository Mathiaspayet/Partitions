"""
Services de l'import (architecture §3.4, §3.5, §4.2, §5.2 et §9).

Le parcours d'un fichier, de son arrivée à la bibliothèque :

1. Réception.
   - Envoi par le web, la tablette ou Claude : recevoir() écrit le fichier dans
     <DONNEES>/arrivees/<uuid>/<nom> (le conteneur « app » ne voit la bibliothèque qu'en lecture),
     crée l'Import (état « recu ») et la tâche « recevoir_arrivee ». Le worker copie ensuite le
     fichier dans Originaux/AAAA-MM/, vérifie l'empreinte, puis efface l'arrivée (traiter_arrivee).
   - Dossier « À importer » (depot.py) et dossier du NAS (dossier.py) : le worker range lui-même le
     fichier dans Originaux/, crée l'Import et sa tâche « recevoir_arrivee » dans la même transaction
     (planifier_reception), puis appelle preparer() tout de suite et close la tâche (clore_reception).
     Après un arrêt brutal entre les deux, la tâche reprend la préparation : un import ne reste
     jamais « reçu » sans suite (reprendre_receptions_interrompues sert de filet au démarrage).
2. Préparation (preparer) : les photos deviennent un PDF rangé à côté de l'original (img2pdf, HEIC
   par pillow-heif), le PDF est ouvert une fois (illisible, vide ou protégé → état « erreur »), les
   doublons sont écartés (signalés, pas réimportés), puis la tâche « analyser_import » est planifiée.
3. Analyse (analyser) : importation.analyse.analyser() lit les pages (§5.1), puis
   importation.decoupage.proposer() propose les œuvres et les parties (§5.2). État « a_verifier ».
4. Vérification par la personne (pages web) : la proposition corrigée est enregistrée
   (enregistrer_proposition), puis demander_validation() planifie la tâche « valider_import ».
5. Validation (valider, dans le worker, seul à écrire dans la bibliothèque) : chaque segment devient
   un PDF extrait sans perte (extraire_pages), rangé dans Bibliothèque/<Titre> (<Compositeur>)/, puis
   une transaction courte crée les Fichier, les Oeuvre (ou complète l'existante), les Partie (avec la
   rotation et le rognage de l'analyse dans Partie.pages, jamais dans le PDF) et les Repertoire.

Règles d'or : un original n'est jamais modifié (Originaux/ ne reçoit que des fichiers nouveaux) ;
aucune suppression ici (seul bibliotheque.fichiers efface, et seulement sa liste fermée) ; aucune
entrée/sortie de fichier dans une transaction.
"""
import errno
import hashlib
import importlib
import io
import logging
import os
import re
import secrets
import time
import uuid as uuid_module
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from bibliotheque import correspondance, droits, fichiers, historique, normalisation, textes
from bibliotheque import instruments as module_instruments
from bibliotheque.models import (
    Annotation,
    Cle,
    Ensemble,
    Fichier,
    Instrument,
    Oeuvre,
    Partie,
    Reglage,
    Repertoire,
    Tache,
    Transposition,
)
from bibliotheque.taches import planifier, planifier_rangement, point_de_controle

from . import actualisation, dates
from . import indications as module_indications
from .models import Import

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

EXTENSIONS_PDF = (".pdf",)
EXTENSIONS_IMAGES = (".jpg", ".jpeg", ".png", ".heic", ".heif")
EXTENSIONS_ACCEPTEES = EXTENSIONS_PDF + EXTENSIONS_IMAGES
# Au-delà, un fichier occuperait le worker pendant des heures, ou plus de mémoire qu'il n'en a (1,5 Go,
# §11.2) : il est refusé tout de suite, avec un message. Une page A3 à 600 ppp fait 70 millions de pixels.
PAGES_MAX = 2000
PIXELS_A_DECODER_MAX = 100_000_000  # photo à décoder en entier (HEIC, PNG avec transparence)

# Priorités des tâches du worker (la plus grande passe en premier) : une validation demandée par la
# personne ne doit pas attendre la fin d'une longue file d'analyses.
PRIORITE_VALIDATION = 7
PRIORITE_RECEPTION = 6
PRIORITE_ANALYSE = 5

# Champs d'une œuvre proposée (§5.2) recopiés dans Oeuvre.
CHAMPS_OEUVRE = ("titre", "sous_titre", "compositeur", "arrangeur", "parolier", "genre", "tonalite", "annee", "editeur")
# Champs d'une œuvre existante qu'une validation peut compléter (seulement s'ils sont vides).
# Champs de l'œuvre dont dépend le chemin de ses fichiers (« <Titre> (<Compositeur>)/ ») ; le titre
# d'une œuvre existante n'est jamais changé par un import.
CHAMPS_NOM_FICHIER = {"titre", "compositeur"}
CHAMPS_A_COMPLETER = ("sous_titre", "compositeur", "arrangeur", "parolier", "genre", "tonalite", "annee", "editeur")

TYPES_PARTIE = {choix.value for choix in Partie.Type}
TRANSPOSITIONS = {choix.value for choix in Transposition}
CLES = {choix.value for choix in Cle}

# Source de l'import -> « via » de l'historique.
VIA_PAR_SOURCE = {
    Import.Source.WEB: "web",
    Import.Source.DEPOT: "depot",
    Import.Source.DOSSIER: "web",
    Import.Source.APPLI: "tablette",
    Import.Source.CLAUDE: "claude",
}

TAILLES_MINIATURES = (200, 400, 800, 1600)

# Confiance (§5.1) à partir de laquelle le sens trouvé par l'analyse passe devant celui de l'ancienne version (§4.1).
# Une page sans portée n'y arrive presque jamais (0,6) : parties.pages_nouvelle_version regarde alors le quart de tour.
ROTATION_SURE = 0.7
PAS_ORDRE = 10  # entre deux parties ajoutées à la suite (Partie.ordre) : la place d'en glisser d'autres


# ---------------------------------------------------------------------------
# Erreurs
# ---------------------------------------------------------------------------


class ImportRefuse(Exception):
    """
    Un envoi refusé avant toute copie (trop gros, format inconnu, groupe fermé...).
    « code » : code de contrats/erreurs.json quand il en existe un (fichier_trop_gros), sinon None ;
    « statut » : statut HTTP à renvoyer.
    """

    def __init__(self, message, *, code=None, statut=400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.statut = statut


class FichierIllisible(Exception):
    """Fichier vide, abîmé ou protégé par un mot de passe : le message dit quoi faire."""


class PropositionInvalide(ValueError):
    """La proposition (§5.2) envoyée à la vérification n'est pas cohérente ; le message l'explique."""


class ValidationImpossible(Exception):
    """La validation ne peut pas aller au bout (page qui ne se rend pas...) ; rien n'a été rangé."""


def numero_detail():
    """Numéro court affiché à la personne et écrit dans le journal (« détail n° 4F2A »)."""
    return secrets.token_hex(2).upper()


# ---------------------------------------------------------------------------
# Chemins
# ---------------------------------------------------------------------------


def dossier_arrivees():
    return Path(settings.PARTITIONS_DONNEES) / "arrivees"


def dossier_arrivee(imp):
    """<DONNEES>/arrivees/<uuid>/ : les fichiers envoyés pour cet import, pas encore dans Originaux/."""
    return dossier_arrivees() / str(imp.uuid)


def chemin_pdf_absolu(imp):
    return fichiers.chemin_absolu(imp.chemin_pdf)


def nom_affiche(imp):
    """Le nom du fichier reçu, sans le sous-dossier du dépôt."""
    return Path(imp.nom_origine or "").name or "Import sans nom"


def sous_dossier(imp):
    """Le sous-dossier de « À importer » (ou du dossier importé) d'où vient le fichier, ou « »."""
    parent = Path(imp.nom_origine or "").parent
    return parent.name if str(parent) not in ("", ".") else ""


def extension(nom):
    return Path(nom or "").suffix.lower()


def nom_propre(nom):
    """Nom de fichier sûr (§3.1) en gardant l'extension : « ../scan:1.PDF » -> « scan-1.PDF »."""
    base = Path(fichiers.nfc(nom or "")).name
    racine, ext = os.path.splitext(base)
    ext = "".join(caractere for caractere in ext if caractere.isalnum() or caractere == ".")[:11]
    return fichiers.nom_de_fichier(racine or "fichier", longueur_max=fichiers.LONGUEUR_MAX_NOM - len(ext)) + ext


# ---------------------------------------------------------------------------
# 1. Réception (conteneur « app ») : recevoir(), groupes de photos
# ---------------------------------------------------------------------------


def _via(source):
    return VIA_PAR_SOURCE.get(source, "web")


def _ecrire_temporaire(flux_ou_chemin, horodatage=None):
    """
    Copie ce qui est reçu dans <DONNEES>/tmp/ (ouverture exclusive) en vérifiant la taille maximale.
    Renvoie (chemin temporaire, taille). Le temporaire est retiré par supprimer_technique().
    """
    taille_max = settings.PARTITIONS_TAILLE_MAX_FICHIER
    dossier = Path(settings.PARTITIONS_DONNEES) / "tmp"
    dossier.mkdir(parents=True, exist_ok=True)
    temporaire = dossier / f"arrivee-{uuid_module.uuid4().hex}.partiel"
    taille = 0
    try:
        with open(temporaire, "xb") as sortie:
            for bloc in _blocs(flux_ou_chemin):
                taille += len(bloc)
                if taille > taille_max:
                    raise ImportRefuse(
                        "Ce fichier est trop gros pour être reçu (plus de "
                        f"{taille_max // (1024 * 1024)} Mo). Découpez-le en plusieurs fichiers, puis recommencez.",
                        code="fichier_trop_gros",
                        statut=413,
                    )
                sortie.write(bloc)
            sortie.flush()
            os.fsync(sortie.fileno())
        if dates.noter(horodatage):
            os.utime(temporaire, (time.time(), horodatage))  # le nettoyage de tmp/ regarde la plus récente des deux
    except BaseException:
        if temporaire.exists():
            fichiers.supprimer_technique(temporaire)
        raise
    return temporaire, taille


def _blocs(flux_ou_chemin, taille_bloc=1024 * 1024):
    """Les octets reçus, par blocs : octets, chemin, fichier envoyé (Django) ou objet fichier."""
    if isinstance(flux_ou_chemin, (bytes, bytearray, memoryview)):
        yield bytes(flux_ou_chemin)
        return
    if isinstance(flux_ou_chemin, (str, Path)):
        with open(flux_ou_chemin, "rb") as source:
            yield from iter(lambda: source.read(taille_bloc), b"")
        return
    if hasattr(flux_ou_chemin, "chunks"):
        yield from flux_ou_chemin.chunks(taille_bloc)
        return
    yield from iter(lambda: flux_ou_chemin.read(taille_bloc), b"")


def _lier_arrivee(temporaire, dossier, nom, *, suffixer):
    """
    Met le fichier temporaire en place dans <DONNEES>/arrivees/<uuid>/ par un lien (jamais
    d'écrasement). Avec suffixer, « nom (2) »... si le nom est pris (photos d'un groupe).
    Renvoie le chemin final, ou None si le nom existe déjà et que suffixer est faux.
    """
    dossier.mkdir(parents=True, exist_ok=True)
    for numero in range(1, fichiers.NOMBRE_MAX_SUFFIXES + 1):
        cible = dossier / fichiers.nom_suffixe(nom, numero)
        try:
            os.link(temporaire, cible)
        except FileExistsError:
            if not suffixer:
                return None
            continue
        return cible
    raise ImportRefuse("Trop de fichiers portent ce nom dans cet envoi.")  # pragma: no cover


def recevoir(
    flux_ou_chemin, nom, *, source, utilisateur, uuid=None, uuid_partie=None, groupe=None, dossier=None, indications=None,
    horodatage=None,
):  # fmt: skip
    """
    Reçoit un fichier envoyé (web, tablette, Claude) : il est écrit dans <DONNEES>/arrivees/<uuid>/,
    l'Import est créé (état « recu ») et le worker est prévenu (tâche « recevoir_arrivee »).

    - uuid : fourni par la tablette ; s'il existe déjà, l'Import existant est renvoyé sans nouvelle
      copie (un envoi rejoué ne crée jamais de doublon). L'Import renvoyé a alors deja_recu = True.
    - groupe : uuid d'un import groupé ouvert par creer_groupe() (photos qui forment une seule
      partition) ; le fichier s'y ajoute et rien n'est planifié avant terminer_groupe().
    - dossier : nom du dossier d'où vient le fichier (envoi de Claude), gardé dans nom_origine comme pour
      un sous-dossier de « À importer » ; indications : contenu de Import.indications (indications.a_garder()).
    - horodatage : date du fichier chez la personne (secondes), si l'envoi la dit ; portée par l'arrivée, puis notée
      dans Import.originaux (importation/dates.py).
    Lève ImportRefuse (format non pris en charge, fichier trop gros, groupe inconnu ou fermé).
    """
    if source not in Import.Source.values:
        raise ValueError(f"Source d'import inconnue : « {source} ».")
    nom = nom_propre(nom)
    if extension(nom) not in EXTENSIONS_ACCEPTEES:
        raise ImportRefuse(
            f"« {nom} » n'est ni un PDF ni une photo (JPEG, PNG, HEIC) : ce type de fichier n'est pas pris "
            "en charge. Enregistrez-le en PDF, puis recommencez.",
            statut=415,
        )
    try:
        uuid = uuid_module.UUID(str(uuid)) if uuid not in (None, "") else None
        uuid_partie = uuid_module.UUID(str(uuid_partie)) if uuid_partie not in (None, "") else None
    except ValueError:
        raise ImportRefuse("L'identifiant de l'envoi n'est pas valide.", statut=400) from None

    if groupe is not None:
        imp = _groupe_ouvert(groupe, utilisateur)
        if extension(nom) not in EXTENSIONS_IMAGES:
            raise ImportRefuse(
                f"« {nom} » n'est pas une photo : seules des photos peuvent former une partition à plusieurs pages.",
                statut=422,
            )
        temporaire, _taille = _ecrire_temporaire(flux_ou_chemin, horodatage)
        try:
            _lier_arrivee(temporaire, dossier_arrivee(imp), nom, suffixer=True)
        finally:
            fichiers.supprimer_technique(temporaire)
        imp.deja_recu = False
        return imp

    if uuid is not None:
        existant = Import.objects.filter(uuid=uuid).first()
        if existant is not None:
            existant.deja_recu = True
            return existant

    uuid = uuid or uuid_module.uuid4()
    temporaire, taille = _ecrire_temporaire(flux_ou_chemin, horodatage)
    try:
        lien = _lier_arrivee(temporaire, dossier_arrivees() / str(uuid), nom, suffixer=False)
    finally:
        fichiers.supprimer_technique(temporaire)
    if lien is None:
        # Le même envoi arrive deux fois en même temps : l'autre requête a déjà déposé le fichier.
        existant = Import.objects.filter(uuid=uuid).first()
        if existant is not None:
            existant.deja_recu = True
            return existant

    try:
        with transaction.atomic():
            imp = Import.objects.create(
                uuid=uuid,
                utilisateur=utilisateur if getattr(utilisateur, "is_authenticated", False) else None,
                source=source,
                nom_origine=f"{fichiers.nom_de_fichier(dossier)}/{nom}" if dossier else nom,
                uuid_partie=uuid_partie,
                indications=indications or {},
                etat=Import.Etat.RECU,
            )
            planifier("recevoir_arrivee", {"import": str(imp.uuid)}, priorite=PRIORITE_RECEPTION)
            historique.tracer(
                "recevoir_import",
                imp,
                par=utilisateur,
                via=_via(source),
                resume=f"Fichier « {nom} » reçu ({_taille_lisible(taille)}) : il va être analysé.",
            )
    except IntegrityError:
        existant = Import.objects.get(uuid=uuid)
        existant.deja_recu = True
        return existant
    imp.deja_recu = False
    return imp


def _taille_lisible(octets):
    valeur = float(octets)
    for unite in ("octets", "Ko", "Mo", "Go"):
        if valeur < 1024 or unite == "Go":
            return f"{int(valeur)} octets" if unite == "octets" else f"{valeur:.1f} {unite}".replace(".", ",")
        valeur /= 1024
    return ""  # pragma: no cover


def creer_groupe(*, source, utilisateur):
    """
    Ouvre un import groupé (« Ces photos forment une seule partition ») : chaque photo est ensuite
    envoyée avec recevoir(..., groupe=<uuid>), puis terminer_groupe() lance le traitement.
    """
    with transaction.atomic():
        imp = Import.objects.create(
            utilisateur=utilisateur if getattr(utilisateur, "is_authenticated", False) else None,
            source=source,
            nom_origine="Photos",
            etat=Import.Etat.RECU,
        )
    return imp


def groupe_est_ouvert(imp):
    """Un groupe est ouvert tant qu'il est « recu » sans tâche de réception (terminer_groupe pas appelé)."""
    return (
        imp.etat == Import.Etat.RECU
        and not imp.originaux
        and not Tache.objects.filter(type="recevoir_arrivee", parametres__import=str(imp.uuid)).exists()
    )


def _groupe_ouvert(groupe, utilisateur):
    try:
        imp = Import.objects.get(uuid=uuid_module.UUID(str(groupe)))
    except (Import.DoesNotExist, ValueError):
        raise ImportRefuse("Ce groupe de photos est inconnu : rechargez la page, puis recommencez.", statut=404) from None
    proprietaire = imp.utilisateur_id
    if proprietaire is not None and getattr(utilisateur, "pk", None) != proprietaire:
        raise ImportRefuse("Ce groupe de photos a été ouvert par quelqu'un d'autre.", statut=403)
    if not groupe_est_ouvert(imp):
        raise ImportRefuse(
            "Ce groupe de photos est déjà terminé : déposez les photos suivantes dans un nouvel envoi.", statut=409
        )
    return imp


def fichiers_arrives(imp):
    """Les fichiers de <DONNEES>/arrivees/<uuid>/, triés par nom (ordre des pages d'un groupe)."""
    dossier = dossier_arrivee(imp)
    if not dossier.is_dir():
        return []
    return sorted(
        (chemin for chemin in dossier.iterdir() if chemin.is_file() and not chemin.name.startswith(".")),
        key=lambda chemin: _cle_tri_nom(chemin.name),
    )


def _cle_tri_nom(nom):
    """Tri « naturel » : IMG_2 avant IMG_10."""
    return [int(morceau) if morceau.isdigit() else morceau.lower() for morceau in re.split(r"(\d+)", nom)]


def terminer_groupe(imp, *, par):
    """Ferme un groupe de photos et prévient le worker. Lève ImportRefuse s'il est vide ou déjà fermé."""
    if par is not None:
        droits.verifier_import(par, imp)
    if not groupe_est_ouvert(imp):
        raise ImportRefuse("Ce groupe de photos est déjà terminé.", statut=409)
    photos = fichiers_arrives(imp)
    if not photos:
        raise ImportRefuse("Aucune photo n'a été reçue dans ce groupe : déposez-les de nouveau.", statut=422)
    premiere = photos[0].name
    nom = premiere if len(photos) == 1 else f"{premiere} (+ {len(photos) - 1} photo{'s' if len(photos) > 2 else ''})"
    with transaction.atomic():
        imp.nom_origine = nom[:500]
        imp.save(update_fields=["nom_origine"])
        planifier("recevoir_arrivee", {"import": str(imp.uuid)}, priorite=PRIORITE_RECEPTION)
        historique.tracer(
            "recevoir_import",
            imp,
            par=par,
            via=_via(imp.source),
            resume=f"{len(photos)} photo{'s' if len(photos) > 1 else ''} reçue{'s' if len(photos) > 1 else ''} "
            f"pour une seule partition (« {premiere} ») : elles vont être analysées.",
        )
    return imp


# ---------------------------------------------------------------------------
# 2. Dans le worker : arrivée -> Originaux/, fabrication du PDF, doublons
# ---------------------------------------------------------------------------


def _ajouter_original(imp, chemin_rel, empreinte, taille, horodatage=None):
    """
    Mise à jour de la base faite par fichiers.deplacer() dans sa transaction courte. Un même contenu
    n'est noté qu'une fois : si l'empreinte est déjà notée (sa copie avait disparu, sinon l'arrivée
    n'aurait pas été recopiée, voir traiter_arrivee), la ligne pointe désormais vers la nouvelle copie.
    """
    imp.refresh_from_db(fields=["originaux"])
    originaux = list(imp.originaux or [])
    nouveau = {"chemin": chemin_rel, "sha256": empreinte, "taille": taille, **dates.noter(horodatage)}
    if not any(original["chemin"] == chemin_rel for original in originaux):
        meme_contenu = [index for index, original in enumerate(originaux) if original.get("sha256") == empreinte]
        if meme_contenu:
            originaux[meme_contenu[0]] = nouveau
        else:
            originaux.append(nouveau)
    imp.originaux = originaux
    imp.save(update_fields=["originaux"])


def _copie_deja_notee(imp, empreinte, taille):
    """Vrai si un original de même contenu est déjà noté pour cet import, et intact dans Originaux/."""
    imp.refresh_from_db(fields=["originaux"])
    return any(
        original.get("sha256") == empreinte and _intact(original["chemin"], empreinte, taille)
        for original in imp.originaux or []
    )


def traiter_arrivee(imp):
    """
    Tâche « recevoir_arrivee » : chaque fichier reçu est copié dans Originaux/AAAA-MM/ (empreinte
    vérifiée), puis l'arrivée est effacée (§3.6 c). Peut être relancée sans dégât : les fichiers déjà
    copiés sont dans imp.originaux ; si l'arrivée d'un fichier déjà noté est encore là (arrêt brutal
    juste avant son effacement), elle est seulement effacée, jamais recopiée.
    """
    if imp.etat != Import.Etat.RECU:
        return {"deja_fait": True}
    for arrivee in fichiers_arrives(imp):
        empreinte = fichiers.sha256_fichier(arrivee)
        etat_disque = arrivee.stat()
        taille, date = etat_disque.st_size, dates.de_l_arrivee(etat_disque, imp)
        if _copie_deja_notee(imp, empreinte, taille):
            # Arrêt brutal entre l'enregistrement de la copie et l'effacement de l'arrivée (ou même
            # photo envoyée deux fois dans un groupe) : la copie est en place et vérifiée, il ne reste
            # qu'à effacer l'arrivée (§3.6 c). Jamais de seconde copie ni de seconde ligne.
            fichiers.supprimer_arrivee(arrivee, empreinte_verifiee=empreinte)
            continue
        fichiers.deplacer(
            arrivee,
            fichiers.chemin_original(arrivee.name, quand=imp.cree_le),
            mise_a_jour=lambda chemin_rel, e=empreinte, t=taille, d=date: _ajouter_original(imp, chemin_rel, e, t, d),
        )
    imp.refresh_from_db()
    if not imp.originaux:
        mettre_en_erreur(
            imp,
            "Aucun fichier n'a été reçu pour cet import. Déposez de nouveau le fichier.",
        )
        return {"originaux": 0}
    preparer(imp)
    return {"originaux": len(imp.originaux)}


def planifier_reception(imp):
    """
    La tâche « recevoir_arrivee » d'un import. À appeler dans la transaction qui crée l'Import : le
    fichier rangé, sa fiche et la suite à donner apparaissent ensemble (§10.1), si bien qu'un arrêt
    brutal (coupure, manque de mémoire, SIGKILL après le délai d'arrêt) ne laisse jamais un import
    « reçu » que rien ne reprend.
    """
    return planifier("recevoir_arrivee", {"import": str(imp.uuid)}, priorite=PRIORITE_RECEPTION)


def clore_reception(tache):
    """
    L'import a été préparé tout de suite (dépôt, dossier du NAS) : sa tâche « recevoir_arrivee »,
    planifiée par sécurité, n'a plus rien à faire. Elle est close si elle attend encore.
    """
    maintenant = timezone.now()
    Tache.objects.filter(pk=tache.pk, etat=Tache.Etat.ATTENTE).update(
        etat=Tache.Etat.TERMINEE,
        debut=maintenant,
        fin=maintenant,
        resultat={"deja_fait": True},
        message="Préparé dès la réception.",
    )


def reprendre_receptions_interrompues():
    """
    Filet de sécurité au démarrage du worker (§10.1) : un import « reçu » dont les originaux sont
    rangés mais qui n'a plus aucune tâche « recevoir_arrivee » à faire (en attente, en cours ou en
    erreur) en reçoit une. C'est le cas d'un import pris dans « À importer » ou dans un dossier du NAS
    par une version précédente, arrêtée brutalement avant sa préparation. Les groupes de photos encore
    ouverts (aucun original) ne sont pas touchés. Renvoie le nombre d'imports repris.
    """
    repris = 0
    for imp in Import.objects.filter(etat=Import.Etat.RECU).only("uuid", "originaux", "etat").order_by("cree_le", "id"):
        if not imp.originaux:
            continue
        with transaction.atomic():
            en_cours = (
                Tache.objects.filter(type="recevoir_arrivee", parametres__import=str(imp.uuid))
                .exclude(etat=Tache.Etat.TERMINEE)
                .exists()
            )
            if en_cours:
                continue
            planifier_reception(imp)
        repris += 1
    if repris:
        logger.warning("%s import(s) « reçu(s) » sans suite après un arrêt brutal : leur préparation reprend.", repris)
    return repris


def mettre_en_erreur(imp, message, *, via=None):
    """État « erreur » avec un message qui dit ce qui s'est passé puis ce que la personne peut faire."""
    with transaction.atomic():
        imp.etat = Import.Etat.ERREUR
        imp.message = message
        imp.save(update_fields=["etat", "message"])
        historique.tracer(
            "import_en_erreur",
            imp,
            par=None,
            via=via or "systeme",
            resume=f"Import « {nom_affiche(imp)} » en erreur : {message}",
        )


def noter_message(imp, message):
    """Écrit un message sur l'import sans changer son état (validation qui a fait tomber le worker)."""
    with transaction.atomic():
        imp.refresh_from_db()
        imp.message = message
        imp.save(update_fields=["message"])


def verifier_lisible(chemin):
    """
    Ouvre le fichier une fois (PDF par pypdfium2, photo par Pillow) et renvoie son nombre de pages.
    Un PDF est aussi lu par pypdf, qui copiera ses pages à la validation (extraire_pages) : un PDF que
    pypdf ne sait pas copier est signalé dès la réception, pas au moment de valider.
    Lève FichierIllisible avec un message clair : vide, abîmé, protégé par un mot de passe, trop de pages.
    """
    chemin = Path(chemin)
    nom = chemin.name
    if chemin.stat().st_size == 0:
        raise FichierIllisible(
            f"« {nom} » est vide (0 octet) : la copie ou le scan s'est sans doute arrêté en cours de route. "
            "Recopiez le fichier, puis déposez-le de nouveau."
        )
    if extension(nom) in EXTENSIONS_PDF:
        nombre = _pages_pdf(chemin, nom)
        if nombre > PAGES_MAX:
            raise FichierIllisible(
                f"« {nom} » a {nombre} pages, c'est trop pour un seul import ({PAGES_MAX} au plus) : l'analyse "
                "occuperait le NAS pendant des heures. Coupez-le en plusieurs PDF (un par recueil ou par morceau), "
                "puis déposez-les."
            )
        _copiable_par_pypdf(chemin, nom)
        return nombre
    _ouvrir_photo(chemin, nom)
    return 1


def _copiable_par_pypdf(chemin, nom):
    """
    Copie la première page comme le fera la validation (extraire_pages, en mémoire). PDFium ouvre des
    PDF que pypdf ne sait pas copier (chiffrement non pris en charge, structure trop abîmée) : ils
    resteraient sinon bloqués à la validation.
    """
    try:
        extraire_pages(chemin, 0, 0)
    except Exception:  # noqa: BLE001 - toute erreur de pypdf veut dire : la validation échouerait
        logger.warning("« %s » : pypdf ne sait pas en copier les pages", chemin, exc_info=True)
        raise FichierIllisible(
            f"« {nom} » s'ouvre, mais ses pages ne peuvent pas être copiées dans la bibliothèque (protection "
            "ou format inhabituel). Ouvrez-le sur un ordinateur, enregistrez-en une copie avec « Imprimer → "
            "Enregistrer en PDF », puis déposez cette copie."
        ) from None


def _pages_pdf(chemin_ou_octets, nom):
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(chemin_ou_octets if isinstance(chemin_ou_octets, bytes) else str(chemin_ou_octets))
    except pdfium.PdfiumError as erreur:
        if getattr(erreur, "err_code", None) == pdfium.raw.FPDF_ERR_PASSWORD or "password" in str(erreur).lower():
            raise FichierIllisible(
                f"« {nom} » est protégé par un mot de passe. Ouvrez-le sur un ordinateur, enregistrez une copie "
                "sans mot de passe (Imprimer → Enregistrer en PDF), puis déposez cette copie."
            ) from None
        raise FichierIllisible(
            f"« {nom} » est abîmé ou n'est pas un vrai PDF. Ouvrez-le sur un ordinateur pour vérifier, "
            "puis déposez une copie qui s'ouvre correctement."
        ) from None
    try:
        nombre = len(document)
    finally:
        document.close()
    if nombre == 0:
        raise FichierIllisible(f"« {nom} » ne contient aucune page. Déposez un PDF qui contient la partition.")
    return nombre


def _activer_heif():
    from pillow_heif import register_heif_opener

    register_heif_opener()


def _ouvrir_photo(chemin, nom):
    """
    Ouvre la photo une fois (sans la décoder). Toute photo passe par ici avant d'être convertie
    (_fabriquer_pdf, verifier_lisible) : c'est donc ici que se règlent ses erreurs. Une photo au-delà de
    la limite de Pillow (2 × Image.MAX_IMAGE_PIXELS, environ 179 millions de pixels : mode 200 Mpx de
    certains téléphones) n'est jamais décodée ; elle donne un message clair au lieu de faire échouer la
    tâche en boucle (SEC-03).
    """
    from PIL import Image, UnidentifiedImageError

    _activer_heif()
    try:
        with Image.open(chemin) as image:
            image.verify()
    except Image.DecompressionBombError:
        raise FichierIllisible(
            f"La photo « {nom} » est trop grande pour être traitée par le NAS (plus de 179 millions de pixels, "
            "comme le mode 200 Mpx de certains téléphones). Reprenez-la en 12 ou 50 Mpx (réglage de l'appareil "
            "photo), ou réduisez-la, puis déposez-la de nouveau."
        ) from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise FichierIllisible(
            f"La photo « {nom} » est abîmée ou n'est pas une image. Reprenez la photo, puis déposez-la de nouveau."
        ) from None


def _decodable(image, nom):
    """L'image, si le worker a assez de mémoire pour la décoder en entier. Lève FichierIllisible."""
    if image.width * image.height > PIXELS_A_DECODER_MAX:
        raise FichierIllisible(
            f"La photo « {nom} » est trop grande pour la mémoire du NAS ({image.width} × {image.height} pixels). "
            "Réduisez-la, ou enregistrez-la en JPEG, puis déposez-la de nouveau."
        )
    return image


def _octets_pour_pdf(chemin):
    """
    Les octets d'une photo, prêts pour img2pdf (§3.5) :
    - JPEG : inséré tel quel (aucune perte), l'orientation EXIF deviendra /Rotate ;
    - PNG avec transparence : aplati sur fond blanc par Pillow (sans perte) ;
    - HEIC/HEIF : décodé par pillow-heif puis enregistré en JPEG qualité 92 (seule étape avec perte ;
      l'original reste dans Originaux/).
    """
    from PIL import Image

    ext = extension(chemin.name)
    if ext in (".heic", ".heif"):
        _activer_heif()
        with Image.open(chemin) as image:
            # pillow-heif applique déjà la rotation enregistrée dans la photo (irot) : pas d'EXIF ici,
            # sinon img2pdf tournerait la page une seconde fois.
            tampon = io.BytesIO()
            _decodable(image, chemin.name).convert("RGB").save(tampon, "JPEG", quality=92)
            return tampon.getvalue()
    if ext == ".png":
        with Image.open(chemin) as image:
            transparente = image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info)
            if transparente:
                _decodable(image, chemin.name)
                rgba = image if image.mode == "RGBA" else image.convert("RGBA")  # jamais une copie inutile
                fond = Image.new("RGB", rgba.size, (255, 255, 255))
                fond.paste(rgba, mask=rgba.getchannel("A"))
                tampon = io.BytesIO()
                fond.save(tampon, "PNG")
                return tampon.getvalue()
    return chemin.read_bytes()


def _vers_rvb_png(octets):
    """Dernier recours pour un format qu'img2pdf refuse : image RVB en PNG (sans perte)."""
    from PIL import Image

    with Image.open(io.BytesIO(octets)) as image:
        tampon = io.BytesIO()
        image.convert("RGB").save(tampon, "PNG")
        return tampon.getvalue()


def _mise_en_page_a4():
    """
    Chaque photo est posée sur une page A4 (portrait ou paysage selon la photo), sans perte : le JPEG
    est inséré tel quel, seule la taille de la page change. Sans cela, la page prend la taille
    physique que la photo déclare (72 ppp d'un téléphone : plus d'un mètre de large), que l'analyse
    rendrait ensuite à 300 ppp (§3.5, §5.1).
    """
    import img2pdf

    return img2pdf.get_layout_fun(
        (img2pdf.mm_to_pt(210), img2pdf.mm_to_pt(297)), fit=img2pdf.FitMode.into, auto_orient=True
    )


def photos_en_pdf(chemins):
    """Un PDF (octets) d'une page A4 par photo, dans l'ordre donné. Jamais Image.save(..., "PDF")."""
    import img2pdf

    mise_en_page = _mise_en_page_a4()
    pages = []
    for chemin in chemins:
        octets = _octets_pour_pdf(Path(chemin))
        try:
            img2pdf.convert([octets], layout_fun=mise_en_page)
        except Exception:  # noqa: BLE001 - format qu'img2pdf ne sait pas insérer tel quel
            octets = _vers_rvb_png(octets)
        pages.append(octets)
    return img2pdf.convert(pages, layout_fun=mise_en_page, rotation=img2pdf.Rotation.ifvalid)


def _fabriquer_pdf(imp):
    """
    Le PDF à analyser : l'original s'il est un PDF, sinon la conversion des photos (dans l'ordre des
    noms), rangée à côté du premier original. Renvoie son chemin relatif.
    """
    originaux = list(imp.originaux or [])
    pdfs = [original for original in originaux if extension(original["chemin"]) in EXTENSIONS_PDF]
    photos = [original for original in originaux if extension(original["chemin"]) in EXTENSIONS_IMAGES]
    if len(pdfs) == 1 and not photos:
        return pdfs[0]["chemin"]
    if pdfs:
        raise FichierIllisible(
            "Cet import mélange plusieurs fichiers dont des PDF : seules des photos peuvent former une seule "
            "partition. Déposez chaque PDF séparément."
        )
    if not photos:
        raise FichierIllisible("Aucun fichier utilisable dans cet import. Déposez de nouveau la partition.")
    photos.sort(key=lambda original: _cle_tri_nom(Path(original["chemin"]).name))
    chemins = [fichiers.chemin_absolu(original["chemin"]) for original in photos]
    for chemin in chemins:
        _ouvrir_photo(chemin, chemin.name)
    contenu = photos_en_pdf(chemins)
    premier = Path(photos[0]["chemin"])
    return fichiers.ecrire_nouveau(f"{premier.parent.as_posix()}/{premier.stem}.pdf", contenu)


def chercher_doublon(imp):
    """
    Un import est un doublon si l'empreinte d'un de ses originaux est déjà celle d'un Fichier hors
    corbeille ou d'un original d'un autre import non écarté dont les parties existent encore (§4.2).
    Renvoie un dict {"fichier": Fichier | None, "import": Import | None} ou None.
    """
    return doublon_par_empreintes({original["sha256"] for original in imp.originaux or []}, sauf=imp)


def _parties_purgees(autre):
    """
    Vrai pour un import validé dont aucune partie n'existe plus en base (corbeille vidée, §4.0.5) :
    comme les Fichier purgés, son original ne compte plus comme doublon, sinon la partition ne
    pourrait jamais revenir (ni être redécoupée). Une partie à la corbeille compte encore : on la
    restaure plutôt que de l'importer de nouveau.
    """
    return autre.etat == Import.Etat.VALIDE and not Partie.objects.filter(uuid__in=list(autre.parties or [])).exists()


def doublon_par_empreintes(empreintes, *, sauf=None):
    empreintes = set(empreintes)
    if not empreintes:
        return None
    fichier = (
        Fichier.objects.filter(sha256__in=empreintes).exclude(etat=Fichier.Etat.CORBEILLE).order_by("id").first()
    )
    if fichier is not None:
        return {"fichier": fichier, "import": None}
    autres = Import.objects.exclude(etat=Import.Etat.ECARTE)
    if sauf is not None:
        autres = autres.exclude(pk=sauf.pk)
    for autre in autres.only("id", "uuid", "etat", "originaux", "parties", "nom_origine", "cree_le").order_by("cree_le", "id"):
        if empreintes & {original.get("sha256") for original in autre.originaux or []}:
            if _parties_purgees(autre):
                continue
            return {"fichier": None, "import": autre}
    return None


def parties_du_doublon(imp):
    """
    uuids des parties actives qui ont déjà le fichier d'un import écarté comme doublon (§6.1,
    §12.11 : la tablette affiche « déjà dans la bibliothèque » et retrouve la partie rangée) :
    - doublon d'un Fichier de la bibliothèque : les parties de ce fichier ;
    - doublon d'un autre import (cas habituel : un Fichier rangé est un extrait réécrit, son empreinte
      n'est jamais celle de l'original) : les parties de cet import, chacune remplacée par sa version
      courante si elle a une nouvelle version ; celles qui sont à la corbeille ne comptent pas.
    """
    if imp.doublon_de_id is not None:
        return [
            str(valeur)
            for valeur in Partie.objets_actifs.filter(fichier_id=imp.doublon_de_id).order_by("id").values_list("uuid", flat=True)
        ]
    autre = imp.doublon_import
    if autre is None or not autre.parties:
        return []
    trouvees = []
    for partie in Partie.objects.filter(uuid__in=list(autre.parties)).order_by("id"):
        vues = set()
        while partie.remplacee_par_id is not None and partie.pk not in vues:
            vues.add(partie.pk)
            partie = Partie.objects.get(pk=partie.remplacee_par_id)
        if not partie.supprime and str(partie.uuid) not in trouvees:
            trouvees.append(str(partie.uuid))
    return trouvees


def _premiere_partie(uuids, *, actives):
    parties = Partie.objets_actifs if actives else Partie.objects.filter(supprime=True)
    return parties.filter(uuid__in=list(uuids or [])).select_related("oeuvre", "instrument").order_by("id").first()


def description_doublon(doublon, *, remis=False):
    """
    Phrase qui dit où est déjà ce fichier, puis ce que la personne peut faire. remis : la copie de la
    bibliothèque manquait et vient d'être remise à sa place depuis ce fichier (preparer).
    """
    fichier = doublon.get("fichier")
    if fichier is not None:
        partie = Partie.objets_actifs.filter(fichier=fichier).select_related("oeuvre", "instrument").first()
        ou = f" (« {partie.oeuvre.titre} – {partie.libelle_affiche} »)" if partie is not None else ""
        if remis:
            return (
                f"Ce fichier est déjà dans la bibliothèque{ou} : sa copie y manquait, elle a été remise à sa "
                "place. Il n'a pas été importé une seconde fois."
            )
        return f"Ce fichier est déjà dans la bibliothèque{ou} : il n'a pas été importé une seconde fois."
    autre = doublon["import"]
    quand = timezone.localtime(autre.cree_le).strftime("%d/%m/%Y")
    if autre.etat == Import.Etat.VALIDE:
        partie = _premiere_partie(autre.parties, actives=True)
        if partie is not None:
            return (
                f"Ce fichier est déjà dans la bibliothèque (« {partie.oeuvre.titre} », importé le {quand}) : "
                "il n'a pas été importé une seconde fois."
            )
        partie = _premiere_partie(autre.parties, actives=False)
        if partie is not None:
            return (
                f"Ce fichier a déjà été importé le {quand} et ses parties sont à la corbeille "
                f"(« {partie.oeuvre.titre} ») : restaurez-les depuis la Corbeille plutôt que de l'importer "
                "une seconde fois."
            )
    return (
        f"Ce fichier a déjà été reçu le {quand} (import « {nom_affiche(autre)} ») : "
        "il n'a pas été importé une seconde fois."
        + (" Cet import est en erreur : ouvrez-le pour savoir pourquoi." if autre.etat == Import.Etat.ERREUR else "")
    )


def _doublon_visible(imp, regard):
    """Ce compte voit-il ce dont cet import est le double (partition rangée, ou autre import) ?"""
    if imp.doublon_de_id and regard.visibles(Fichier).filter(pk=imp.doublon_de_id).exists():
        return True
    autre = imp.doublon_import
    return autre is not None and (
        regard.est_visible(autre) or regard.visibles(Partie).filter(uuid__in=list(autre.parties or [])).exists()
    )


def message_pour(imp, compte):
    """
    Le message de cet import, tel que ce compte peut le lire : imp.message, sauf s'il est le double d'une
    partition d'un groupe qu'il ne voit pas. Il apprend alors quoi faire, sans titre ni nom de fichier.
    """
    if not (imp.doublon_de_id or imp.doublon_import_id) or _doublon_visible(imp, droits.regard_de(compte)):
        return imp.message
    if imp.doublon_de_id or imp.doublon_import.etat == Import.Etat.VALIDE:
        return (
            "Ce fichier est déjà dans la bibliothèque, dans un groupe que vous ne voyez pas. Demandez à "
            "l'administrateur de vous l'ouvrir."
        )
    return (
        "Ce fichier a déjà été envoyé par quelqu'un d'autre et n'est pas encore rangé : il n'a pas été importé une "
        "seconde fois. Demandez à l'administrateur où il en est."
    )


def _chemin_de_remise(fichier):
    """Où remettre le PDF manquant d'un Fichier : son chemin s'il est sous Bibliothèque/, sinon sa place standard."""
    if fichiers.nfc(fichier.chemin).startswith(fichiers.DOSSIER_BIBLIOTHEQUE + "/"):
        return fichier.chemin
    partie = (
        Partie.objects.filter(fichier=fichier, supprime=False, remplacee_par__isnull=True)
        .select_related("oeuvre", "instrument")
        .order_by("oeuvre_id", "ordre", "id")
        .first()
    )
    if partie is not None:
        return fichiers.chemin_partie(partie.oeuvre.titre, partie.oeuvre.compositeur, partie.libelle_affiche)
    return f"{fichiers.DOSSIER_BIBLIOTHEQUE}/{Path(fichier.chemin).name}"


def remettre_depuis_original(fichier, original_rel, *, via, raison, altere=False):
    """
    Dans le worker seulement. Le PDF d'un Fichier manque à son chemin (ou, « altere », un autre contenu
    s'y trouve : il est laissé en place), mais un original intact de même
    empreinte est dans Originaux/ (le PDF de la bibliothèque a été glissé dans « À importer », puis
    rangé là par le dépôt) : il est COPIÉ vers le chemin du Fichier (l'original ne bouge jamais ;
    suffixe « (2) » si le nom est pris), puis la ligne Fichier est remise « présente » et tracée.
    Renvoie le nouveau chemin relatif, ou None si l'original n'est pas intact.
    """
    if not _intact(original_rel, fichier.sha256, fichier.taille):
        return None
    final = fichiers.copier(fichiers.chemin_absolu(original_rel), _chemin_de_remise(fichier))
    absolu = fichiers.chemin_absolu(final)
    if fichiers.sha256_fichier(absolu) != fichier.sha256:  # pragma: no cover - disque défaillant
        raise OSError(f"La copie de {original_rel} vers {final} n'a pas la même empreinte.")
    etat_disque = absolu.stat()
    with transaction.atomic():
        ligne = Fichier.objects.select_for_update().get(pk=fichier.pk)
        ancien = ligne.chemin
        ligne.chemin = final
        ligne.etat = Fichier.Etat.OK
        ligne.taille = etat_disque.st_size
        ligne.mtime = etat_disque.st_mtime
        ligne.save(update_fields=["chemin", "etat", "taille", "mtime"])
        historique.tracer(
            "fichier_retrouve",
            ligne,
            par=None,
            via=via,
            resume=(
                f"Le fichier « {ancien} » {'avait changé' if altere else 'manquait'} dans la bibliothèque "
                f"({raison}) : il a été recopié à "
                f"« {final} » depuis l'original « {original_rel} », qui reste dans Originaux."
            ),
            details={"ancien": ancien, "nouveau": final, "original": original_rel, "sha256": ligne.sha256},
        )
    fichier.refresh_from_db()
    return final


def _remettre_le_fichier_du_doublon(imp, fichier, via):
    """
    Un import doublon d'un Fichier dont le PDF n'est plus à sa place dans la bibliothèque : c'est le
    PDF de la bibliothèque lui-même qui a été glissé dans « À importer ». Sa copie est remise à sa place
    depuis l'original qui vient d'être rangé. Renvoie vrai si c'est fait.
    """
    if _intact(fichier.chemin, fichier.sha256, fichier.taille):
        return False
    for original in imp.originaux or []:
        if original.get("sha256") != fichier.sha256:
            continue
        try:
            if remettre_depuis_original(fichier, original["chemin"], via=via, raison="il a été déposé dans « À importer »"):
                return True
        except (OSError, fichiers.EcritureInterdite):
            logger.warning("Import %s : le fichier %s n'a pas pu être remis à sa place", imp.uuid, fichier.chemin, exc_info=True)
    return False


def preparer(imp):
    """
    Après la mise en place des originaux : fabrique le PDF (photos), l'ouvre une fois, écarte les
    doublons, puis planifie l'analyse (état « analyse »). Les erreurs mettent l'import en « erreur »
    avec un message clair ; l'original reste toujours dans Originaux/.
    """
    via = _via(imp.source)
    try:
        chemin_pdf = imp.chemin_pdf or _fabriquer_pdf(imp)
        nb_pages = verifier_lisible(fichiers.chemin_absolu(chemin_pdf))
    except FichierIllisible as erreur:
        mettre_en_erreur(imp, str(erreur), via=via)
        return imp
    doublon = chercher_doublon(imp)
    remis = doublon is not None and doublon["fichier"] is not None and _remettre_le_fichier_du_doublon(
        imp, doublon["fichier"], via
    )
    with transaction.atomic():
        imp.chemin_pdf = chemin_pdf
        imp.nb_pages = nb_pages
        if doublon is not None:
            imp.etat = Import.Etat.ECARTE
            imp.doublon_de = doublon["fichier"]
            imp.doublon_import = doublon["import"]
            imp.message = description_doublon(doublon, remis=remis)
            imp.save(update_fields=["chemin_pdf", "nb_pages", "etat", "doublon_de", "doublon_import", "message"])
            historique.tracer(
                "import_doublon",
                imp,
                par=None,
                via=via,
                resume=f"Import « {nom_affiche(imp)} » écarté : {imp.message}",
                details={"doublon_import": str(doublon["import"].uuid) if doublon["import"] else None,
                         "doublon_fichier": doublon["fichier"].sha256 if doublon["fichier"] else None},
            )
            return imp
        imp.etat = Import.Etat.ANALYSE
        imp.message = ""
        imp.save(update_fields=["chemin_pdf", "nb_pages", "etat", "message"])
        planifier("analyser_import", {"import": str(imp.uuid)}, priorite=PRIORITE_ANALYSE)
    return imp


# ---------------------------------------------------------------------------
# 3. Analyse (worker) : importation.analyse puis importation.decoupage
# ---------------------------------------------------------------------------


def _oeuvres_de(compte):
    """Les œuvres que voit ce compte ou ce Regard (None : dossier de dépôt ou appli elle-même, toutes)."""
    return Oeuvre.objets_actifs.all() if compte is None else droits.regard_de(compte).visibles(Oeuvre).filter(supprime=False)


def oeuvres_connues(compte=None):
    """
    Les œuvres à qui comparer un import, pour proposer une œuvre existante au lieu d'en créer une (B7) : celles
    que voit la personne qui l'a envoyé. Lui proposer les autres dirait ce que jouent les groupes qui lui sont cachés.
    """
    return [
        {"uuid": str(uuid_oeuvre), "titre": titre, "compositeur": compositeur, "arrangeur": arrangeur}
        for uuid_oeuvre, titre, compositeur, arrangeur in _oeuvres_de(compte).values_list(
            "uuid", "titre", "compositeur", "arrangeur"
        )
    ]


def _lire_progression(args, kwargs, total_defaut):
    """Interprète l'appel du rappel de progression : (fait, total), (fait), ou une fraction de 0 à 1."""
    fait = kwargs.get("fait", kwargs.get("page", args[0] if args else 0))
    total = kwargs.get("total", args[1] if len(args) > 1 else total_defaut) or total_defaut or 0
    if isinstance(fait, float) and 0 <= fait <= 1 and len(args) < 2 and "total" not in kwargs:
        fait = round(fait * (total or 0))
    return int(fait or 0), int(total or 0)


def rappel_progression(tache, total_defaut):
    """Fonction passée à analyse.analyser() : écrit l'avancement dans la tâche, au plus une fois par seconde."""
    dernier = [0.0]

    def rappel(*args, **kwargs):
        # Pendant une longue analyse, le worker regarde aussi « À importer » (CO-01).
        point_de_controle()
        if tache is None:
            return
        try:
            fait, total = _lire_progression(args, kwargs, total_defaut)
        except (TypeError, ValueError):
            return
        maintenant = time.monotonic()
        if maintenant - dernier[0] < 1 and fait < total:
            return
        dernier[0] = maintenant
        tache.resultat = {"fait": fait, "total": total}
        tache.save(update_fields=["resultat"])

    return rappel


def analyser(imp, *, tache=None):
    """
    Tâche « analyser_import » : lit les pages (§5.1), propose le découpage (§5.2) et passe l'import
    « à vérifier ». En cas d'échec, l'import passe en « erreur » (message et numéro de détail) et
    l'exception remonte au worker, qui réessaiera.
    """
    # Modules de la reconnaissance (§5.6), chargés ici seulement : le conteneur « app » n'en a pas besoin.
    module_analyse = importlib.import_module("importation.analyse")
    decoupage = importlib.import_module("importation.decoupage")

    if imp.etat not in (Import.Etat.ANALYSE, Import.Etat.ERREUR):
        return {"deja_fait": True}
    if not imp.chemin_pdf:
        return {"erreur": "fichier illisible"}
    chemin = chemin_pdf_absolu(imp)
    debut = time.monotonic()
    try:
        resultat = module_analyse.analyser(str(chemin), rappel_progression=rappel_progression(tache, imp.nb_pages))
        proposition = decoupage.proposer(resultat, nom_affiche(imp), oeuvres_connues=oeuvres_connues(imp.utilisateur))
        proposition = completer_proposition(imp, proposition, resultat)
    except Exception as erreur:
        detail = numero_detail()
        logger.exception("Analyse de l'import %s impossible (détail n° %s)", imp.uuid, detail)
        mettre_en_erreur(
            imp,
            f"L'analyse des pages a échoué. Elle sera réessayée ; si l'erreur revient, vérifiez quand même "
            f"l'import à la main (détail n° {detail}).",
        )
        raise erreur
    with transaction.atomic():
        imp.analyse = resultat
        imp.proposition = proposition
        imp.nb_pages = len(resultat.get("pages") or []) or imp.nb_pages
        imp.analyse_le = timezone.now()
        imp.etat = Import.Etat.A_VERIFIER
        imp.message = ""
        imp.save(update_fields=["analyse", "proposition", "nb_pages", "analyse_le", "etat", "message", "indications"])
    # Miniatures préparées tout de suite : la page de vérification s'affiche d'un coup.
    preparer_miniatures(imp)
    return {
        "pages": imp.nb_pages,
        "segments": len(proposition["segments"]),
        "oeuvres": len(proposition["oeuvres"]),
        "duree_s": round(time.monotonic() - debut, 1),
    }


def titre_depuis_nom(nom):
    """« marche_des_volontaires-2.pdf » -> « marche des volontaires 2 »."""
    texte = Path(nom or "").stem.replace("_", " ").replace("-", " ")
    return " ".join(texte.split()) or "Sans titre"


def _oeuvre_vide(cle, titre=""):
    return {
        "cle": cle, "existante": None, "titre": titre, "sous_titre": "", "compositeur": "", "arrangeur": "",
        "parolier": "", "genre": "", "tonalite": "", "annee": None, "editeur": "", "confiance": {}, "candidats": [],
    }  # fmt: skip


def _segment_vide(debut, fin, oeuvre):
    return {
        "debut": debut, "fin": fin, "oeuvre": oeuvre, "type": "partie", "instrument": None, "transposition": "",
        "cle": "", "pupitre": "", "tonalite": "", "libelle": "", "copie_de": None, "ecarte": False,
        "remplace": None, "couper": None, "confiance": 0.0,
    }  # fmt: skip


def proposition_minimale(imp):
    """Proposition de secours (analyse impossible) : une œuvre au nom du fichier, une partie de toutes les pages."""
    titre = sous_dossier(imp) or titre_depuis_nom(nom_affiche(imp))
    nb_pages = imp.nb_pages or 1
    return {
        "oeuvres": [_oeuvre_vide("o1", titre)],
        "segments": [_segment_vide(0, nb_pages - 1, "o1")],
        "ensembles": [],
    }


def proposition_de_secours(imp):
    """La proposition minimale, complétée (dossier, indications) : ce que montre la page après une analyse impossible."""
    return completer_proposition(imp, proposition_minimale(imp), imp.analyse)


def completer_proposition(imp, proposition, analyse=None):
    """
    Complète la proposition du découpage : clés manquantes, titre tiré du sous-dossier du dépôt quand
    l'en-tête n'en donne pas (§3.4), candidats parmi les œuvres existantes s'il n'y en a pas (B7), puis
    indications jointes au fichier (indications.appliquer).
    """
    lue = proposition or {}
    proposition = dict(lue)
    oeuvres = []
    for numero, oeuvre in enumerate(proposition.get("oeuvres") or [], start=1):
        complete = _oeuvre_vide(oeuvre.get("cle") or f"o{numero}")
        complete.update(oeuvre)
        for champ in CHAMPS_OEUVRE:
            if champ != "annee" and complete.get(champ) is None:
                complete[champ] = ""
        complete["confiance"] = dict(oeuvre.get("confiance") or {})
        complete["candidats"] = list(oeuvre.get("candidats") or [])
        oeuvres.append(complete)
    segments = []
    for segment in proposition.get("segments") or []:
        complet = _segment_vide(segment.get("debut", 0), segment.get("fin", 0), segment.get("oeuvre"))
        complet.update(segment)
        for cle in ("transposition", "cle", "pupitre", "tonalite", "libelle"):
            complet[cle] = complet.get(cle) or ""
        complet["type"] = complet.get("type") or "partie"
        complet["instrument"] = complet.get("instrument") or None
        segments.append(complet)
    # Transposition et clé non lues : celles de l'instrument (la page de vérification les montre).
    defauts = {
        nom: (transposition, cle)
        for nom, transposition, cle in Instrument.objets_actifs.filter(
            nom__in={segment["instrument"] for segment in segments if segment["instrument"]}
        ).values_list("nom", "transposition_defaut", "cle_defaut")
    }
    for segment in segments:
        if segment["type"] == "partie" and segment["instrument"] in defauts:
            transposition, cle = defauts[segment["instrument"]]
            segment["transposition"] = segment["transposition"] or transposition or ""
            segment["cle"] = segment["cle"] or cle or ""
    if not oeuvres and segments:
        oeuvres.append(_oeuvre_vide("o1"))
    cles_connues = {oeuvre["cle"] for oeuvre in oeuvres}
    for segment in segments:
        if segment["oeuvre"] not in cles_connues and oeuvres:
            segment["oeuvre"] = oeuvres[0]["cle"]

    dossier = sous_dossier(imp)
    nom_sans_extension = normalisation.normaliser(titre_depuis_nom(nom_affiche(imp)))
    for oeuvre in oeuvres:
        titre = (oeuvre.get("titre") or "").strip()
        if dossier and (not titre or normalisation.normaliser(titre) == nom_sans_extension):
            oeuvre["titre"] = dossier
            oeuvre["confiance"]["titre"] = max(oeuvre["confiance"].get("titre", 0) or 0, 0.6)
        elif not titre and not oeuvre.get("existante"):
            oeuvre["titre"] = titre_depuis_nom(nom_affiche(imp))
            oeuvre["confiance"]["titre"] = 0.3
        if not oeuvre.get("candidats") and not oeuvre.get("existante"):
            oeuvre["candidats"] = candidats_oeuvre(oeuvre["titre"], oeuvre.get("compositeur", ""), compte=imp.utilisateur)
    proposition["oeuvres"] = oeuvres
    proposition["segments"] = sorted(segments, key=lambda segment: (segment["debut"], segment["fin"]))
    proposition["ensembles"] = [str(valeur) for valeur in proposition.get("ensembles") or []]
    if not proposition["segments"] and (imp.nb_pages or 0) > 0 and not _toutes_pages_vides(analyse):
        minimale = proposition_minimale(imp)
        if not proposition["oeuvres"]:
            proposition["oeuvres"] = minimale["oeuvres"]
        proposition["segments"] = [_segment_vide(0, imp.nb_pages - 1, proposition["oeuvres"][0]["cle"])]
    return module_indications.appliquer(imp, proposition, lue=lue, analyse=analyse)


def _toutes_pages_vides(analyse):
    pages = (analyse or {}).get("pages") or []
    return bool(pages) and all(page.get("type") in ("vide", "garde") for page in pages)


def candidats_oeuvre(titre, compositeur="", *, compte=None, limite=3, seuil=0.75, exclure=()):
    """
    Œuvres existantes au titre proche (B7), parmi celles que voit « compte » (None : toutes) :
    [{"uuid", "titre", "compositeur", "score"}], du plus proche au moins proche. Le score compare les titres normalisés (et le compositeur s'il est connu).
    """
    from rapidfuzz import fuzz

    cherche = normalisation.titre_tri(titre or "")
    if not cherche:
        return []
    compositeur_cherche = normalisation.normaliser(compositeur or "")
    resultats = []
    for oeuvre in _oeuvres_de(compte).only("uuid", "titre", "compositeur", "titre_tri"):
        if str(oeuvre.uuid) in exclure:
            continue
        score = fuzz.WRatio(cherche, oeuvre.titre_tri or normalisation.titre_tri(oeuvre.titre)) / 100
        if compositeur_cherche and oeuvre.compositeur:
            score_compositeur = fuzz.token_set_ratio(compositeur_cherche, normalisation.normaliser(oeuvre.compositeur)) / 100
            score = 0.8 * score + 0.2 * score_compositeur
        if score >= seuil:
            resultats.append(
                {"uuid": str(oeuvre.uuid), "titre": oeuvre.titre, "compositeur": oeuvre.compositeur, "score": round(score, 2)}
            )
    resultats.sort(key=lambda resultat: (-resultat["score"], resultat["titre"]))
    return resultats[:limite]


def chercher_oeuvres(texte, compte, *, limite=8):
    """Recherche d'une œuvre existante que voit ce compte, par titre ou compositeur (page de vérification)."""
    from rapidfuzz import fuzz

    cherche = normalisation.normaliser(texte or "")
    if len(cherche) < 2:
        return []
    resultats = []
    for oeuvre in _oeuvres_de(compte).only("uuid", "titre", "compositeur", "arrangeur", "titre_tri"):
        cible = normalisation.normaliser(f"{oeuvre.titre} {oeuvre.compositeur} {oeuvre.arrangeur}")
        if cherche in cible:
            score = 1.0
        else:
            score = fuzz.partial_ratio(cherche, cible) / 100
        if score >= 0.7:
            resultats.append(
                {"uuid": str(oeuvre.uuid), "titre": oeuvre.titre, "compositeur": oeuvre.compositeur, "score": round(score, 2)}
            )
    resultats.sort(key=lambda resultat: (-resultat["score"], normalisation.titre_tri(resultat["titre"])))
    return resultats[:limite]


# ---------------------------------------------------------------------------
# 4. Vérification : contrôle et enregistrement de la proposition
# ---------------------------------------------------------------------------


def _instruments_par_nom():
    """Nom ou synonyme normalisé -> Instrument actif (l'ancien nom d'un instrument renommé est un synonyme)."""
    return module_instruments.par_forme()


def proposition_pour(proposition, compte):
    """
    La proposition enregistrée, telle que ce compte peut la lire et la valider : une copie sans les œuvres
    proches ni les formations qu'il ne voit pas, et sans rattachement à une œuvre qu'il ne voit pas (fait par
    l'administrateur, ou formation refermée depuis) : c'est alors une nouvelle œuvre. compte=None : inchangée.
    """
    if not isinstance(proposition, dict) or compte is None:
        return proposition
    regard = droits.regard_de(compte)
    if regard.administrateur:
        return proposition
    marques = ("existante", actualisation.MARQUE_OEUVRE)
    oeuvres = [dict(oeuvre) for oeuvre in proposition.get("oeuvres") or []]
    cites = {str(oeuvre[marque]) for oeuvre in oeuvres for marque in marques if oeuvre.get(marque)}
    cites |= {str(candidat.get("uuid")) for oeuvre in oeuvres for candidat in oeuvre.get("candidats") or []}
    vues = {str(uuid) for uuid in _oeuvres_de(regard).filter(uuid__in=cites).values_list("uuid", flat=True)}
    for oeuvre in oeuvres:
        oeuvre["candidats"] = [c for c in oeuvre.get("candidats") or [] if str(c.get("uuid")) in vues]
        for marque in marques:
            if oeuvre.get(marque) and str(oeuvre[marque]) not in vues:
                oeuvre.pop(marque)
        if not oeuvre.get("existante"):
            oeuvre["existante"] = None
            oeuvre["titre"] = oeuvre.get("titre") or ""
    rattachees = {oeuvre.get("cle") for oeuvre in oeuvres if oeuvre["existante"]}
    segments = [dict(segment) for segment in proposition.get("segments") or []]
    for segment in segments:
        if segment.get("oeuvre") not in rattachees:
            segment["remplace"] = None
            segment.pop(actualisation.MARQUE_PARTIE, None)
    formations = {str(uuid) for uuid in regard.visibles(Ensemble).filter(supprime=False).values_list("uuid", flat=True)}
    ensembles = [uuid for uuid in proposition.get("ensembles") or [] if str(uuid) in formations]
    return {**proposition, "oeuvres": oeuvres, "segments": segments, "ensembles": ensembles}


def verifier_proposition(proposition, nb_pages, compte=None):
    """
    Contrôle une proposition (§5.2) avant de l'enregistrer ou de la valider et la renvoie complétée
    (valeurs par défaut). Une œuvre ou une formation que « compte » ne voit pas n'existe pas pour lui
    (None : l'appli elle-même, tout existe). Lève PropositionInvalide avec un message en français.
    """
    regard = None if compte is None else droits.regard_de(compte)

    def actifs(modele):
        return modele.objets_actifs.all() if regard is None else regard.visibles(modele).filter(supprime=False)

    if not isinstance(proposition, dict):
        raise PropositionInvalide("La proposition reçue n'est pas lisible : rechargez la page, puis recommencez.")
    proposition = textes.sans_demi_caracteres(proposition)
    nb_pages = int(nb_pages or 0)
    oeuvres = proposition.get("oeuvres")
    segments = proposition.get("segments")
    if not isinstance(oeuvres, list) or not isinstance(segments, list):
        raise PropositionInvalide("La proposition doit contenir des morceaux et des parties.")

    oeuvres_propres = []
    cles = set()
    for numero, oeuvre in enumerate(oeuvres, start=1):
        if not isinstance(oeuvre, dict):
            raise PropositionInvalide("Un morceau de la proposition n'est pas lisible.")
        propre = _oeuvre_vide(str(oeuvre.get("cle") or f"o{numero}"))
        for champ in CHAMPS_OEUVRE:
            valeur = oeuvre.get(champ)
            if champ == "annee":
                propre[champ] = _annee(valeur)
            else:
                propre[champ] = " ".join(str(valeur or "").split())[: _longueur_champ_oeuvre(champ)]
        propre["confiance"] = oeuvre.get("confiance") if isinstance(oeuvre.get("confiance"), dict) else {}
        propre["candidats"] = oeuvre.get("candidats") if isinstance(oeuvre.get("candidats"), list) else []
        if propre["cle"] in cles:
            raise PropositionInvalide(f"Deux morceaux portent la même clé « {propre['cle']} ».")
        cles.add(propre["cle"])
        existante = oeuvre.get("existante")
        if existante:
            try:
                existante = str(uuid_module.UUID(str(existante)))
            except ValueError:
                raise PropositionInvalide("Un morceau existant choisi est inconnu.") from None
            if not actifs(Oeuvre).filter(uuid=existante).exists():
                raise PropositionInvalide(
                    "Le morceau choisi n'est plus dans la bibliothèque (corbeille ?) : choisissez-en un autre."
                )
            propre["existante"] = existante
        actualisation.reporter_marque(oeuvre, propre, actualisation.MARQUE_OEUVRE)
        oeuvres_propres.append(propre)

    instruments = _instruments_par_nom()
    existantes = {oeuvre["cle"]: oeuvre.get("existante") for oeuvre in oeuvres_propres}
    segments_propres = []
    for segment in segments:
        if not isinstance(segment, dict):
            raise PropositionInvalide("Une partie de la proposition n'est pas lisible.")
        try:
            debut, fin = int(segment.get("debut")), int(segment.get("fin"))
        except (TypeError, ValueError):
            raise PropositionInvalide("Les pages d'une partie ne sont pas des numéros.") from None
        if not 0 <= debut <= fin < nb_pages:
            raise PropositionInvalide(
                f"La partie des pages {debut + 1} à {fin + 1} dépasse le document ({nb_pages} page{'s' if nb_pages > 1 else ''})."
            )
        propre = _segment_vide(debut, fin, str(segment.get("oeuvre") or ""))
        if propre["oeuvre"] not in cles:
            raise PropositionInvalide(f"La partie des pages {debut + 1} à {fin + 1} n'est rattachée à aucun morceau.")
        type_partie = segment.get("type") or "partie"
        if type_partie not in TYPES_PARTIE:
            raise PropositionInvalide(f"Type de partie inconnu : « {type_partie} ».")
        propre["type"] = type_partie
        nom_instrument = (segment.get("instrument") or "").strip()
        if nom_instrument:
            instrument = instruments.get(normalisation.normaliser(nom_instrument))
            if instrument is None:
                raise PropositionInvalide(
                    f"Instrument inconnu : « {nom_instrument} » (pages {debut + 1} à {fin + 1}). Choisissez-le dans la liste."
                )
            propre["instrument"] = instrument.nom
        for champ, permis in (("transposition", TRANSPOSITIONS), ("cle", CLES)):
            valeur = segment.get(champ) or ""
            if valeur not in permis:
                raise PropositionInvalide(f"Valeur inconnue pour « {champ} » : « {valeur} ».")
            propre[champ] = valeur
        propre["pupitre"] = " ".join(str(segment.get("pupitre") or "").split())[:20]
        propre["tonalite"] = " ".join(str(segment.get("tonalite") or "").split())[:50]
        propre["libelle"] = " ".join(str(segment.get("libelle") or "").split())[:200]
        propre["ecarte"] = bool(segment.get("ecarte"))
        copie_de = segment.get("copie_de")
        propre["copie_de"] = copie_de if isinstance(copie_de, int) and not isinstance(copie_de, bool) else None
        try:
            propre["confiance"] = max(0.0, min(1.0, float(segment.get("confiance") or 0)))
        except (TypeError, ValueError):
            propre["confiance"] = 0.0
        remplace = segment.get("remplace")
        if remplace and not existantes.get(propre["oeuvre"]):
            # Reste d'un rattachement abandonné (« Créer plutôt une nouvelle œuvre ») : une nouvelle
            # œuvre ne remplace aucune partie, et la page ne montre plus ce choix.
            remplace = None
        if remplace:
            try:
                remplace = str(uuid_module.UUID(str(remplace)))
            except ValueError:
                raise PropositionInvalide("La partie à remplacer est inconnue.") from None
            if not actifs(Partie).filter(uuid=remplace, remplacee_par__isnull=True).exists():
                raise PropositionInvalide(
                    "La partie à remplacer n'existe plus ou a déjà une nouvelle version : choisissez-en une autre."
                )
            if not Partie.objets_actifs.filter(uuid=remplace, oeuvre__uuid=existantes[propre["oeuvre"]]).exists():
                raise PropositionInvalide(
                    f"La partie à remplacer (pages {debut + 1} à {fin + 1}) n'appartient pas au morceau choisi : "
                    "choisissez de nouveau « Nouvelle version d'une partie existante ? »."
                )
            propre["remplace"] = remplace
        # Vrai ou faux : choisi. Absent (proposition d'avant la découpe) ou null : comme l'analyse (faut_couper).
        propre["couper"] = segment["couper"] if isinstance(segment.get("couper"), bool) else None
        actualisation.reporter_marque(segment, propre, actualisation.MARQUE_PARTIE)
        segments_propres.append(propre)

    segments_propres.sort(key=lambda segment: (segment["debut"], segment["fin"]))
    for precedent, suivant in zip(segments_propres, segments_propres[1:], strict=False):
        if suivant["debut"] <= precedent["fin"]:
            raise PropositionInvalide(
                f"Deux parties se chevauchent (page {suivant['debut'] + 1}) : une page n'appartient qu'à une partie."
            )

    ensembles = []
    for valeur in proposition.get("ensembles") or []:
        try:
            ensemble = str(uuid_module.UUID(str(valeur)))
        except ValueError:
            raise PropositionInvalide("Une formation choisie est inconnue.") from None
        if not actifs(Ensemble).filter(uuid=ensemble).exists():
            raise PropositionInvalide("Une formation choisie n'existe plus : décochez-la.")
        if ensemble not in ensembles:
            ensembles.append(ensemble)

    # Les œuvres sans partie sont retirées (une coupure ou un changement d'œuvre les a vidées).
    utilisees = {segment["oeuvre"] for segment in segments_propres}
    oeuvres_propres = [oeuvre for oeuvre in oeuvres_propres if oeuvre["cle"] in utilisees]
    for numero, oeuvre in enumerate(oeuvres_propres, start=1):
        if not oeuvre["existante"] and not oeuvre["titre"]:
            raise PropositionInvalide(
                f"Le morceau n° {numero} n'a pas de titre : donnez-lui un titre ou rattachez-le à un morceau existant."
            )
    return {"oeuvres": oeuvres_propres, "segments": segments_propres, "ensembles": ensembles}


def _annee(valeur):
    if valeur in (None, ""):
        return None
    try:
        annee = int(str(valeur).strip())
    except ValueError:
        raise PropositionInvalide(f"Année incompréhensible : « {valeur} ».") from None
    if not 0 < annee < 3000:
        raise PropositionInvalide(f"Année incompréhensible : « {valeur} ».")
    return annee


def _longueur_champ_oeuvre(champ):
    return Oeuvre._meta.get_field(champ).max_length or 300


def enregistrer_proposition(imp, proposition, *, par, via):
    """Enregistre une proposition corrigée (page de vérification, Claude). Renvoie la proposition contrôlée."""
    if par is not None:
        droits.verifier_import(par, imp)
    if imp.etat not in (Import.Etat.A_VERIFIER, Import.Etat.ERREUR):
        raise PropositionInvalide(f"Cet import est « {imp.get_etat_display().lower()} » : il ne se corrige plus.")
    if not imp.nb_pages:
        raise PropositionInvalide("Ce fichier n'a pas pu être lu : il n'y a rien à corriger.")
    propre = verifier_proposition(proposition, imp.nb_pages, par)
    _noter_les_indications(imp)
    with transaction.atomic():
        imp.proposition = propre
        imp.save(update_fields=["proposition", "indications"])
    return propre


def _noter_les_indications(imp):
    """
    Après une analyse impossible, la proposition de secours n'est écrite que corrigée : ce qu'elle doit aux
    indications se note avec elle (à enregistrer par l'appelant), sinon l'import, repris, passerait pour sûr.
    """
    if imp.indications and not imp.proposition and "completes" not in imp.indications:
        proposition_de_secours(imp)


def validation_en_cours(imp):
    """Vrai si une tâche « valider_import » attend ou tourne pour cet import."""
    return Tache.objects.filter(
        type="valider_import",
        etat__in=[Tache.Etat.ATTENTE, Tache.Etat.EN_COURS],
        parametres__import=str(imp.uuid),
    ).exists()


def demander_validation(imp, proposition, *, par, via):
    """
    Côté « app » : contrôle et enregistre la proposition, puis confie la validation au worker (seul à
    écrire dans la bibliothèque). Renvoie la Tache. Lève PropositionInvalide, ou ActionInterdite si l'import
    est celui d'un autre.
    """
    if par is not None:
        droits.verifier_import(par, imp)
    if imp.etat not in (Import.Etat.A_VERIFIER, Import.Etat.ERREUR):
        raise PropositionInvalide(f"Cet import est « {imp.get_etat_display().lower()} » : il ne peut plus être validé.")
    if not imp.chemin_pdf or not imp.nb_pages:
        raise PropositionInvalide("Ce fichier n'a pas pu être lu : il ne peut pas être validé.")
    propre = _verifiee_et_a_jour(imp, proposition if proposition is not None else proposition_pour(imp.proposition, par), par)
    if not any(not segment["ecarte"] for segment in propre["segments"]):
        raise PropositionInvalide("Aucune partie à ranger : toutes sont écartées. Écartez plutôt l'import entier.")
    _verifier_les_remplacements(propre, par)
    _noter_les_indications(imp)
    with transaction.atomic():
        imp.proposition = propre
        imp.message = ""
        imp.save(update_fields=["proposition", "message", "indications"])
        if validation_en_cours(imp):
            return Tache.objects.filter(type="valider_import", parametres__import=str(imp.uuid)).order_by("-id").first()
        return planifier(
            "valider_import",
            {"import": str(imp.uuid), "par": getattr(par, "pk", None), "via": via},
            priorite=PRIORITE_VALIDATION,
        )


def _verifier_les_remplacements(proposition, par):
    """
    Remplacer la partition d'un autre la retirerait des listes de tout le monde (bibliotheque.droits) :
    contrôlé à la demande, puis à la validation, qui a pu attendre. par=None : l'appli elle-même.
    """
    if par is None:
        return
    for segment in proposition["segments"]:
        if segment["remplace"] and not segment["ecarte"]:
            ancienne = Partie.objects.filter(uuid=segment["remplace"]).first()
            if ancienne is None or droits.peut_remplacer(par, ancienne):
                continue
            raise PropositionInvalide(
                f"« {ancienne.libelle_affiche} » a été ajoutée par quelqu'un d'autre : seul l'administrateur peut la "
                "remplacer. Choisissez « Non : une partie de plus » pour ranger la vôtre à côté."
            )


def _verifiee_et_a_jour(imp, proposition, par):
    """
    La proposition contrôlée, puis mise à jour de ce qui a changé dans la bibliothèque depuis l'analyse
    (actualisation.actualiser). Lève PropositionInvalide, aussi quand une partie rangée entre-temps demande un
    choix que la personne n'a pas pu voir.
    """
    propre = verifier_proposition(proposition, imp.nb_pages, par)
    a_jour = actualisation.actualiser(imp, propre)
    message = actualisation.a_choisir(propre, a_jour)
    if message:
        raise PropositionInvalide(message)
    return a_jour


def confiance_segments(proposition):
    """Les confiances des parties qui seront créées (segments non écartés)."""
    return [float(segment.get("confiance") or 0) for segment in (proposition or {}).get("segments") or [] if not segment.get("ecarte")]


def seuil_validation_masse():
    try:
        return float(Reglage.lire(Reglage.SEUIL_VALIDATION_MASSE))
    except (TypeError, ValueError):
        return 0.9


def est_sur(imp, seuil=None, compte=None):
    """
    Vrai si l'import peut être validé en masse : à vérifier, une proposition dont chaque partie a une
    confiance ≥ seuil (0,9 par défaut, réglable) et chaque œuvre un titre sûr ou une œuvre existante.
    Un import qui remplacerait une partie existante (« nouvelle version de… ») n'est jamais sûr : ce
    choix se confirme à l'œil, sur la page de vérification (I8). Pas plus qu'un import complété, ou
    contredit, par une indication de Claude (indications.a_confirmer). « compte » : celui qui validerait.
    """
    seuil = seuil_validation_masse() if seuil is None else seuil
    if imp.etat != Import.Etat.A_VERIFIER or not imp.proposition or imp.doublon_de_id or module_indications.a_confirmer(imp):
        return False
    confiances = confiance_segments(imp.proposition)
    if not confiances or min(confiances) < seuil:
        return False
    proposition = proposition_pour(actualisation.actualiser(imp, imp.proposition), compte)
    gardes = [segment for segment in proposition["segments"] if not segment.get("ecarte")]
    if any(segment.get("remplace") for segment in gardes) or actualisation.instruments_inconnus(proposition):
        return False
    utilisees = {segment.get("oeuvre") for segment in gardes}
    for oeuvre in proposition.get("oeuvres") or []:
        if oeuvre.get("cle") not in utilisees or oeuvre.get("existante"):
            continue
        if not oeuvre.get("titre") or float((oeuvre.get("confiance") or {}).get("titre", 1) or 0) < seuil:
            return False
    return True


def imports_surs(seuil=None, compte=None):
    """Les imports à valider sans vérifier ; « compte » : seulement ceux qu'il peut traiter (bibliotheque.droits)."""
    seuil = seuil_validation_masse() if seuil is None else seuil
    imports = Import.objects.all() if compte is None else droits.imports_a_traiter(compte)
    imports = imports.filter(etat=Import.Etat.A_VERIFIER)
    return [imp for imp in imports if est_sur(imp, seuil, compte) and not validation_en_cours(imp)]


def ecarter(imp, *, par, via):
    """Écarte un import (rien n'est rangé ; l'original reste dans Originaux/). Action humaine, tracée."""
    if par is not None:
        droits.verifier_import(par, imp)
    if imp.etat == Import.Etat.VALIDE:
        raise PropositionInvalide("Cet import est déjà validé : ses parties sont dans la bibliothèque.")
    if imp.etat == Import.Etat.ECARTE:
        return imp
    with transaction.atomic():
        imp.etat = Import.Etat.ECARTE
        imp.save(update_fields=["etat"])
        historique.tracer(
            "ecarter_import",
            imp,
            par=par,
            via=via,
            resume=f"Import « {nom_affiche(imp)} » écarté (l'original reste dans Originaux).",
        )
    return imp


def reprendre(imp, *, par, via):
    """
    Remet en vérification un import écarté, ou relance l'analyse d'un import en erreur (ou écarté
    avant d'avoir été analysé). Renvoie l'import.
    """
    if par is not None:
        droits.verifier_import(par, imp)
    if imp.etat not in (Import.Etat.ECARTE, Import.Etat.ERREUR):
        raise PropositionInvalide("Seul un import écarté ou en erreur peut être repris.")
    doublon = chercher_doublon(imp) if imp.etat == Import.Etat.ECARTE or imp.doublon_de_id else None
    if doublon is not None:
        # Le message dit où est vraiment le fichier (bibliothèque, corbeille ou autre import).
        imp.doublon_de, imp.doublon_import, imp.message = doublon["fichier"], doublon["import"], description_doublon(doublon)
        raise PropositionInvalide(imp.message if par is None else message_pour(imp, par))
    with transaction.atomic():
        imp.doublon_de = None  # plus un doublon (l'autre copie a été purgée de la corbeille)
        imp.doublon_import = None
        if imp.chemin_pdf and imp.nb_pages and imp.proposition:
            imp.etat = Import.Etat.A_VERIFIER
            resume = f"Import « {nom_affiche(imp)} » remis en vérification."
        elif imp.chemin_pdf and imp.nb_pages:
            imp.etat = Import.Etat.ANALYSE
            planifier("analyser_import", {"import": str(imp.uuid)}, priorite=PRIORITE_ANALYSE)
            resume = f"Analyse de l'import « {nom_affiche(imp)} » relancée."
        else:
            raise PropositionInvalide("Ce fichier n'a pas pu être lu : déposez-en une copie qui s'ouvre correctement.")
        imp.message = ""
        imp.save(update_fields=["etat", "message", "doublon_de", "doublon_import"])
        historique.tracer("reprendre_import", imp, par=par, via=via, resume=resume)
    return imp


# ---------------------------------------------------------------------------
# 5. Validation (worker) : extraction sans perte, rangement, création des fiches
# ---------------------------------------------------------------------------


def _noms_utilises(objet_contenu, lecteur, ressources, profondeur=0):
    """
    Noms des ressources /XObject et /Font qu'utilise un flux de contenu (opérateurs Do et Tf), en
    descendant dans les Form XObjects qui n'ont pas leurs propres /Resources (elles prennent alors
    celles de la page).
    """
    from pypdf.generic import ContentStream

    xobjets, polices = set(), set()
    if objet_contenu is None or profondeur > 10:
        return xobjets, polices
    flux = ContentStream(objet_contenu, lecteur)
    for operandes, operateur in flux.operations:
        if operateur == b"Do" and operandes:
            xobjets.add(str(operandes[0]))
        elif operateur == b"Tf" and operandes:
            polices.add(str(operandes[0]))
    dictionnaire_xobjets = ressources.get("/XObject") if ressources is not None else None
    if dictionnaire_xobjets is not None:
        dictionnaire_xobjets = dictionnaire_xobjets.get_object()
        for nom in list(xobjets):
            xobjet = dictionnaire_xobjets.get(nom)
            if xobjet is None:
                continue
            xobjet = xobjet.get_object()
            if xobjet.get("/Subtype") == "/Form" and "/Resources" not in xobjet:
                sous_xobjets, sous_polices = _noms_utilises(xobjet, lecteur, ressources, profondeur + 1)
                xobjets |= sous_xobjets
                polices |= sous_polices
    return xobjets, polices


def _reduire_ressources(page, lecteur):
    """Remplace (en mémoire seulement) les /Resources de la page par celles que son contenu utilise."""
    from pypdf.generic import DictionaryObject, NameObject

    ressources = page.get("/Resources")
    if ressources is None:
        return
    ressources = ressources.get_object()
    contenu = page.get_contents()
    xobjets, polices = _noms_utilises(contenu, lecteur, ressources)
    reduites = DictionaryObject()
    for cle, valeur in ressources.items():
        if cle in ("/XObject", "/Font"):
            garder = xobjets if cle == "/XObject" else polices
            dictionnaire = valeur.get_object()
            filtre = DictionaryObject()
            for nom, reference in dictionnaire.items():
                if nom in garder:
                    filtre[NameObject(nom)] = reference
            reduites[NameObject(cle)] = filtre
        else:
            reduites[NameObject(cle)] = valeur
    page[NameObject("/Resources")] = reduites


def extraire_pages(chemin_pdf, debut, fin, *, feuilles=None):
    """
    Les pages debut..fin (incluses, 0 = première) d'un PDF, copiées sans ré-encodage par pypdf (§3.5),
    chaque page ne gardant dans /Resources que les images et polices qu'elle utilise. Le PDF source
    n'est jamais ouvert en écriture (les réductions se font en mémoire). Renvoie les octets du PDF.

    « feuilles » (facultatif, {index: Feuille} de decoupe.etudier) : une feuille double y est copiée une fois
    par page à montrer, chaque copie avec sa CropBox (§5.6.8). Les copies partagent contenu, images et polices.

    Mémoire (SFI-01, le worker est limité à 1,5 Go) : pypdf reçoit un fichier OUVERT, qu'il lit à la
    demande, jamais un chemin (avec un chemin, il copie tout le fichier en mémoire, et cette copie ne part
    qu'au passage du ramasse-miettes cyclique : un scan de 234 Mo en 40 parties montait à 3 Go). Le
    fichier reste ouvert jusqu'à l'écriture, qui relit les flux des pages. Un lecteur par appel (jamais
    partagé entre parties : _reduire_ressources modifie en mémoire les pages qu'il copie).
    """
    from pypdf import PdfReader, PdfWriter

    with open(chemin_pdf, "rb") as flux:
        lecteur = PdfReader(flux)
        ecrivain = PdfWriter()
        for index in range(debut, fin + 1):
            page = lecteur.pages[index]
            try:
                _reduire_ressources(page, lecteur)
            except Exception:  # noqa: BLE001 - flux de contenu illisible : la page garde toutes ses ressources
                logger.warning("Ressources de la page %s de %s non réduites", index, chemin_pdf, exc_info=True)
            feuille = (feuilles or {}).get(index)
            if feuille is None:
                ecrivain.add_page(page)
                continue
            decoupe = importlib.import_module("importation.decoupe")
            for moitie in feuille.moities:
                decoupe.montrer(ecrivain.add_page(page), moitie.boite)
        tampon = io.BytesIO()
        ecrivain.write(tampon)
    return tampon.getvalue()


def verifier_rendu(contenu, description):
    """Chaque page produite est rendue une fois par PDFium (§3.5) ; sinon ValidationImpossible."""
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(contenu)
    except pdfium.PdfiumError:
        raise ValidationImpossible(
            f"Le PDF de {description} n'a pas pu être fabriqué : le fichier d'origine semble abîmé. "
            "Écartez cette partie ou déposez une meilleure copie du fichier."
        ) from None
    try:
        for index in range(len(document)):
            page = document[index]
            try:
                largeur, _hauteur = page.get_size()
                page.render(scale=min(1.0, 100 / max(largeur, 1))).close()
            except Exception:  # noqa: BLE001 - toute erreur de rendu bloque la validation
                raise ValidationImpossible(
                    f"La page {index + 1} de {description} ne s'affiche pas. Écartez cette page ou déposez une "
                    "meilleure copie du fichier, puis validez de nouveau."
                ) from None
            finally:
                page.close()
    finally:
        document.close()


def pages_de_partie(imp, debut, fin):
    """Partie.pages (§5.3) d'après l'analyse : rotation, rognage_auto et coupure_auto de chaque page."""
    pages_analyse = (imp.analyse or {}).get("pages") or []
    pages = []
    for index in range(debut, fin + 1):
        page = pages_analyse[index] if index < len(pages_analyse) else {}
        rotation, coupure = page.get("rotation") or 0, page.get("coupure")
        if rotation == 180 and coupure is not None:
            # L'analyse la donne dans le repère du PDF (§5.5) ; coupure_auto est dans celui de lecture (§5.3).
            coupure = round(1 - coupure, 4)
        pages.append(
            {
                "rotation": rotation if rotation in (0, 90, 180, 270) else 0,
                "rognage": None,
                "rognage_auto": page.get("rognage"),
                "coupure": None,
                "coupure_auto": coupure,
            }
        )
    return pages


def _comparer_a_l_ancienne(imp, preparee, chemin):
    """
    Pour chaque page d'une nouvelle version, rangée à « chemin » : le sens trouvé par l'analyse est-il sûr, la feuille
    a-t-elle gardé son format et son sens ? (parties.pages_nouvelle_version). None : rien à reprendre de l'ancienne
    version (pas de remplacement, autre nombre de pages, feuilles coupées en deux). Lit les deux PDF : hors transaction.
    """
    segment, nb_pages = preparee["segment"], len(preparee["pages"])
    if not segment["remplace"] or preparee["coupee"]:
        return None
    from bibliotheque import parties as module_parties

    ancienne = Partie.objets_actifs.select_related("fichier").filter(uuid=segment["remplace"]).first()
    if ancienne is None or ancienne.fichier.nb_pages != nb_pages:
        return None
    lues = ((imp.analyse or {}).get("pages") or [])[segment["debut"] : segment["fin"] + 1]
    sures = [(page.get("rotation_confiance") or 0) >= ROTATION_SURE for page in lues]
    formats = module_parties.comparer_formats(ancienne.fichier.chemin, chemin)
    inconnu = {"meme_format": False, "meme_sens": False}
    return [
        {"rotation_sure": index < len(sures) and sures[index], **(formats[index] if index < len(formats) else inconnu)}
        for index in range(nb_pages)
    ]


def _premier_numero(pupitre):
    """Le plus petit numéro d'un pupitre (« 2 & 3 » : 2), ou None (« solo », vide)."""
    return min((int(n) for n in correspondance.ensemble_pupitres(pupitre) if n.isdecimal()), default=None)


def _ordre_avant_les_suivantes(oeuvre, instrument, transposition, pupitre):
    """
    Partie.ordre d'une partie ajoutée, pour qu'« Alto 1 » arrivé en dernier se lise avant « Alto 2 » : juste avant
    la première partie en service du même instrument et de la même transposition au numéro plus grand. None s'il n'y
    en a pas, ou plus de place : elle va à la fin. Les parties déjà là ne bougent jamais.
    """
    numero = _premier_numero(pupitre)
    if instrument is None or numero is None:
        return None
    en_service = Partie.objets_actifs.filter(oeuvre=oeuvre, remplacee_par__isnull=True).order_by("ordre", "id")
    avant = None
    for ordre, *identite, autre in en_service.values_list("ordre", "instrument_id", "transposition", "pupitre"):
        if identite == [instrument.pk, transposition] and (_premier_numero(autre) or 0) > numero:
            milieu = ordre - PAS_ORDRE if avant is None else (avant + ordre) // 2
            return milieu if avant is None or avant < milieu < ordre else None
        avant = ordre
    return None


def _pages_rangees(imp, segment, feuilles):
    """Partie.pages de la partie rangée : celles de l'analyse, ou celles des feuilles coupées en deux."""
    pages = pages_de_partie(imp, segment["debut"], segment["fin"])
    if not feuilles:
        return pages
    return importlib.import_module("importation.decoupe").pages_coupees(pages, feuilles, debut=segment["debut"])


def doubles_du_segment(analyse, segment):
    """Les pages du segment (index dans le PDF) que l'analyse a reconnues doubles (§5.6.8)."""
    pages = (analyse or {}).get("pages") or []
    return [i for i in range(segment["debut"], min(segment["fin"] + 1, len(pages))) if pages[i].get("page_double")]


def faut_couper(analyse, segment):
    """
    Vrai si les pages doubles du segment sont à couper en deux : le choix de la personne (« couper » vrai ou
    faux), sinon oui dès que l'analyse en a reconnu une.
    """
    choix = segment.get("couper")
    return choix if isinstance(choix, bool) else bool(doubles_du_segment(analyse, segment))


def phrase_moities_blanches(nombre):
    """Ce qu'il faut dire quand des moitiés de feuille n'ont pas été rangées (« » s'il n'y en a pas)."""
    if not nombre:
        return ""
    if nombre == 1:
        return "Une moitié de feuille était blanche : elle n'a pas été gardée."
    return f"{nombre} moitiés de feuille étaient blanches : elles n'ont pas été gardées."


def _montre_les_feuilles_de(preparee, chemin):
    """Vrai si cette partie coupée, rangée à « chemin », montre les feuilles de la partie qu'elle remplace."""
    if not preparee["segment"]["remplace"]:
        return False
    from bibliotheque import parties as module_parties

    ancienne = Partie.objets_actifs.select_related("fichier").filter(uuid=preparee["segment"]["remplace"]).first()
    return ancienne is not None and module_parties.memes_feuilles(preparee["pages"], chemin, ancienne)


def sens_relu(chemin_pdf, index):
    """
    La rotation d'une feuille, relue par l'analyse d'aujourd'hui. Certaines feuilles doubles ont été
    mises à l'envers par une version plus ancienne : la page 2 passerait devant la page 1.
    """
    module_analyse = importlib.import_module("importation.analyse")
    dossier = _dossier_validation()
    try:
        chemin = dossier / "feuille.pdf"
        chemin.write_bytes(extraire_pages(chemin_pdf, index, index))
        return module_analyse.analyser(chemin)["pages"][0].get("rotation") or 0
    finally:
        _retirer_dossier_validation(dossier)


def _feuilles_a_couper(imp, segment, source):
    """{index: Feuille} des feuilles doubles d'un segment à ranger ({} : rien à couper)."""
    if not faut_couper(imp.analyse, segment):
        return {}
    decoupe = importlib.import_module("importation.decoupe")  # numpy et scipy : seulement dans le worker
    pages = pages_de_partie(imp, segment["debut"], segment["fin"])
    try:
        return decoupe.etudier(
            source,
            segment["debut"],
            segment["fin"],
            rotations={segment["debut"] + i: page["rotation"] for i, page in enumerate(pages)},
            doubles=doubles_du_segment(imp.analyse, segment),
            relire=lambda index: sens_relu(source, index),
        )
    except decoupe.FeuilleIllisible:
        return {}  # verifier_rendu dira quelle page ne s'affiche pas


def _libelle(segment, instrument):
    """Libellé affiché (saisi, sinon automatique) : il nomme le fichier rangé."""
    if segment["libelle"]:
        return segment["libelle"]
    from bibliotheque import libelles

    return libelles.libelle_auto(
        segment,
        {"nom": instrument.nom, "cle_defaut": instrument.cle_defaut} if instrument is not None else None,
    )


def _intact(chemin_rel, empreinte, taille):
    """Vrai si le fichier « chemin_rel » est sur le disque avec cette taille et cette empreinte."""
    try:
        absolu = fichiers.chemin_absolu(chemin_rel)
        return (
            absolu.is_file()
            and not absolu.is_symlink()
            and absolu.stat().st_size == taille
            and fichiers.sha256_fichier(absolu) == empreinte
        )
    except (OSError, fichiers.EcritureInterdite):
        return False


def _dossier_validation():
    """Un dossier neuf <DONNEES>/tmp/validation-<n>/ pour les parties extraites (effaçable, §3.6 b)."""
    dossier = Path(settings.PARTITIONS_DONNEES) / "tmp" / f"validation-{uuid_module.uuid4().hex}"
    dossier.mkdir(parents=True)
    return dossier


def _retirer_dossier_validation(dossier):
    """Retire le dossier temporaire d'une validation ; un échec ici n'empêche rien (le nettoyage le reprendra)."""
    try:
        fichiers.supprimer_technique(dossier)
    except (OSError, fichiers.EcritureInterdite):
        logger.warning("Validation : le dossier temporaire %s n'a pas pu être retiré", dossier, exc_info=True)


def _ranger_fichier(contenu, chemin_rel, *, empreinte=None, taille=None):
    """
    Écrit le PDF d'une partie dans la bibliothèque, ou retrouve celui d'un essai précédent interrompu
    (même empreinte, déjà rangé) : une validation relancée ne crée jamais de second fichier.
    « contenu » : les octets, ou le chemin du PDF préparé dans <DONNEES>/tmp/validation-<n>/ (avec
    son empreinte et sa taille, déjà calculées).
    Renvoie (chemin relatif, Fichier existant ou None, empreinte SHA-256).

    Un Fichier de même empreinte n'est repris tel quel que s'il est hors corbeille et intact à son
    chemin. Sinon (corbeille vidée : son PDF est dans Corbeille/ ou a été emporté ; fichier manquant
    ou altéré), un nouveau PDF est écrit sous Bibliothèque/ et valider() remet cette même ligne
    Fichier (l'empreinte est unique) sur ce chemin, à l'état « présent ».
    """
    if isinstance(contenu, (bytes, bytearray)):
        empreinte = hashlib.sha256(contenu).hexdigest()
        taille = len(contenu)
    existant = Fichier.objects.filter(sha256=empreinte).first()
    if existant is not None and existant.etat != Fichier.Etat.CORBEILLE and _intact(existant.chemin, empreinte, taille):
        return existant.chemin, existant, empreinte
    dossier, nom = chemin_rel.rsplit("/", 1)
    for numero in range(1, 50):
        candidat = f"{dossier}/{fichiers.nom_suffixe(nom, numero)}"
        absolu = fichiers.chemin_absolu(candidat)
        # Un nom encore noté en base pour un autre fichier (manquant sur le disque) reste réservé :
        # deux lignes Fichier ne partagent jamais un chemin.
        pris_en_base = Fichier.objects.filter(chemin=candidat).exclude(sha256=empreinte).exists()
        if not absolu.exists():
            if pris_en_base:
                continue
            return _ecrire_partie(candidat, contenu), None, empreinte
        if (
            not pris_en_base
            and absolu.is_file()
            and absolu.stat().st_size == taille
            and fichiers.sha256_fichier(absolu) == empreinte
        ):
            # Écrit par un essai précédent interrompu (ou par une validation qui a rétabli cette ligne).
            return candidat, None, empreinte
    return _ecrire_partie(chemin_rel, contenu), None, empreinte


def _ecrire_partie(chemin_rel, contenu):
    """fichiers.ecrire_nouveau avec les octets, ou en recopiant le PDF préparé (par blocs)."""
    if isinstance(contenu, (bytes, bytearray)):
        return fichiers.ecrire_nouveau(chemin_rel, contenu)
    with open(contenu, "rb") as flux:
        return fichiers.ecrire_nouveau(chemin_rel, flux)


def _retablir_fichier(fichier, element, *, avec, par, via):
    """
    Dans la transaction de valider() (ou de la découpe, pages_doubles.py) : la ligne Fichier de même
    empreinte (à la corbeille, manquante ou altérée) désigne désormais le PDF qui vient d'être rangé sous
    Bibliothèque/, à l'état « présent ». L'ancien PDF (dans Corbeille/ par exemple) n'est jamais touché.
    « avec » : ce qui l'a fait revenir (« l'import « … » »). Tracé.
    """
    if fichier.chemin == element["chemin"] and fichier.etat == Fichier.Etat.OK:
        return fichier
    avant = {"chemin": fichier.chemin, "etat": fichier.etat}
    fichier.chemin = element["chemin"]
    fichier.etat = Fichier.Etat.OK
    fichier.taille = element["taille"]
    fichier.mtime = element["mtime"]
    fichier.save(update_fields=["chemin", "etat", "taille", "mtime"])
    historique.tracer(
        "fichier_retabli",
        fichier,
        par=par,
        via=via,
        resume=(
            f"Le fichier « {avant['chemin']} » ({Fichier.Etat(avant['etat']).label.lower()}) revient dans la "
            f"bibliothèque à « {fichier.chemin} » avec {avec}."
        ),
        details={"avant": avant, "apres": fichier.chemin, "sha256": fichier.sha256},
    )
    return fichier


def _oeuvres_existantes(oeuvres_prop, a_creer):
    """
    {uuid: Oeuvre} des œuvres existantes auxquelles des parties seront rattachées, RELUES maintenant :
    leur fiche a pu être corrigée sur le site pendant le découpage (CF-SRV-03). Lève
    ValidationImpossible si l'une a été mise à la corbeille entre-temps : elle n'est pas ressuscitée.
    """
    utilisees = {segment["oeuvre"] for segment in a_creer}
    existantes = {}
    for cle, oeuvre_prop in oeuvres_prop.items():
        if cle not in utilisees or not oeuvre_prop["existante"]:
            continue
        oeuvre = Oeuvre.objects.filter(uuid=oeuvre_prop["existante"]).first()
        if oeuvre is None or oeuvre.supprime:
            titre = oeuvre.titre if oeuvre is not None else oeuvre_prop["titre"]
            raise ValidationImpossible(
                f"Le morceau « {titre} » a été mis à la corbeille pendant ce temps. Restaurez-le depuis la page "
                "Corbeille, ou choisissez un autre morceau pour cet import, puis validez de nouveau."
            )
        existantes[oeuvre_prop["existante"]] = oeuvre
    return existantes


def valider(imp, proposition, *, par, via):
    """
    Range l'import dans la bibliothèque (tâche « valider_import », dans le worker) :
    1. hors transaction : extraction de CHAQUE partie (sans perte) et rendu de contrôle, chacune posée
       dans <DONNEES>/tmp/validation-<n>/ (effaçable, §3.6 b ; pas en mémoire, pour un gros scan) ;
       puis, seulement si toutes ont passé le rendu, écriture des PDF dans
       Bibliothèque/<Titre> (<Compositeur>)/<Titre> - <Libellé>.pdf (jamais d'écrasement). Une partie
       qui ne s'affiche pas ne laisse donc aucun PDF orphelin sous Bibliothèque/ (SFI-04) ;
    2. une transaction courte : Fichier, Oeuvre (ou complète l'existante, relue dans la transaction :
       une correction faite sur le site pendant le découpage n'est jamais écrasée, et une œuvre mise à la
       corbeille entre-temps fait refuser la validation), Partie (pages de l'analyse,
       nouvelle version par bibliotheque.parties.remplacer_partie), Repertoire, Import « validé »,
       historique.
    Relancée, elle ne refait rien (import déjà validé) et réutilise les fichiers déjà écrits.
    Lève PropositionInvalide ou ValidationImpossible (rien n'est alors créé en base).
    Renvoie {"oeuvres": [uuid...], "parties": [uuid...]}.
    """
    if imp.etat == Import.Etat.VALIDE:
        return {"oeuvres": list(imp.oeuvres), "parties": list(imp.parties), "deja_fait": True}
    if imp.etat not in (Import.Etat.A_VERIFIER, Import.Etat.ERREUR):
        raise ValidationImpossible(f"Cet import est « {imp.get_etat_display().lower()} » : il ne peut pas être validé.")
    if not imp.chemin_pdf or not imp.nb_pages:
        raise ValidationImpossible("Le fichier de cet import n'a pas pu être lu : il ne peut pas être validé.")
    proposition = _verifiee_et_a_jour(imp, proposition if proposition is not None else imp.proposition, par)
    a_creer = [segment for segment in proposition["segments"] if not segment["ecarte"]]
    if not a_creer:
        raise ValidationImpossible("Aucune partie à ranger : toutes sont écartées.")
    _verifier_les_remplacements(proposition, par)

    oeuvres_prop = {oeuvre["cle"]: oeuvre for oeuvre in proposition["oeuvres"]}
    instruments = _instruments_par_nom()
    source = chemin_pdf_absolu(imp)

    une_seule = len(a_creer) == 1 and a_creer[0]["debut"] == 0 and a_creer[0]["fin"] == imp.nb_pages - 1
    # Partition reçue sur une tablette (§12.11) : ses annotations, déjà écrites ou en route, sont sur la
    # feuille entière. On la range donc telle quelle, puis la tâche de découpe en fait une version coupée et
    # y transpose les annotations.
    entiere_d_abord = bool(
        une_seule and imp.uuid_partie and not a_creer[0]["remplace"] and faut_couper(imp.analyse, a_creer[0])
    )

    # -- 1. Fichiers (aucune transaction ouverte pendant les entrées/sorties) ------------------
    plan = []
    temporaire = _dossier_validation()
    try:
        # 1a. Toutes les parties sont extraites et rendues AVANT d'écrire la première dans
        # Bibliothèque/ : une partie qui ne s'affiche pas ne laisse aucun PDF orphelin (SFI-04).
        preparees = []
        for numero, segment in enumerate(a_creer, start=1):
            point_de_controle()  # le worker regarde aussi « À importer » pendant un long découpage (CO-01)
            instrument = instruments.get(normalisation.normaliser(segment["instrument"] or "")) if segment["instrument"] else None
            libelle = _libelle(segment, instrument)
            description = f"la partie « {libelle} » (pages {segment['debut'] + 1} à {segment['fin'] + 1})"
            feuilles = {} if entiere_d_abord else _feuilles_a_couper(imp, segment, source)
            contenu = extraire_pages(source, segment["debut"], segment["fin"], feuilles=feuilles)
            verifier_rendu(contenu, description)
            chemin_tmp = temporaire / f"partie-{numero:03d}.pdf"
            with open(chemin_tmp, "xb") as sortie:
                sortie.write(contenu)
            preparees.append(
                {
                    "segment": segment,
                    "instrument": instrument,
                    "tmp": chemin_tmp,
                    "sha256": hashlib.sha256(contenu).hexdigest(),
                    "taille": len(contenu),
                    "libelle": libelle,
                    "pages": _pages_rangees(imp, segment, feuilles),
                    "coupee": bool(feuilles),
                    "blanches": sum(feuille.blanches for feuille in feuilles.values()),
                }
            )
            del contenu  # une seule partie en mémoire à la fois (SFI-01)

        # 1b. Écriture dans Bibliothèque/ (jamais d'écrasement ; un essai interrompu est repris).
        # Les œuvres existantes sont lues ici, après le découpage, qui peut être long.
        existantes = _oeuvres_existantes(oeuvres_prop, a_creer)
        for preparee in preparees:
            oeuvre_prop = oeuvres_prop[preparee["segment"]["oeuvre"]]
            oeuvre_existante = existantes.get(oeuvre_prop["existante"] or "")
            titre = oeuvre_existante.titre if oeuvre_existante else oeuvre_prop["titre"]
            compositeur = (oeuvre_existante.compositeur if oeuvre_existante else "") or oeuvre_prop["compositeur"]
            standard = fichiers.chemin_partie(titre, compositeur, preparee["libelle"])
            chemin_rel, fichier_existant, empreinte = _ranger_fichier(
                preparee["tmp"], standard, empreinte=preparee["sha256"], taille=preparee["taille"]
            )
            statistiques = fichiers.chemin_absolu(chemin_rel).stat()
            plan.append(
                {
                    "segment": preparee["segment"],
                    "instrument": preparee["instrument"],
                    "libelle": preparee["libelle"],
                    "standard": standard,
                    "chemin": chemin_rel,
                    "fichier": fichier_existant,
                    "sha256": empreinte,
                    "taille": statistiques.st_size,
                    "mtime": statistiques.st_mtime,
                    "nb_pages": len(preparee["pages"]),
                    "pages": preparee["pages"],
                    "coupee": preparee["coupee"],
                    # Même document déposé de nouveau, coupé cette fois : ordre, réglages et annotations suivent.
                    "suit_l_ancienne": preparee["coupee"] and _montre_les_feuilles_de(preparee, chemin_rel),
                    "comparaison": _comparer_a_l_ancienne(imp, preparee, chemin_rel),
                }
            )
    finally:
        _retirer_dossier_validation(temporaire)

    # -- 2. Base : une transaction courte -----------------------------------------------------
    from bibliotheque import parties as module_parties

    with transaction.atomic():
        imp = Import.objects.get(pk=imp.pk)
        if imp.etat == Import.Etat.VALIDE:
            return {"oeuvres": list(imp.oeuvres), "parties": list(imp.parties), "deja_fait": True}
        # Relues dans la transaction : on complète la fiche telle qu'elle est MAINTENANT (CF-SRV-03).
        existantes = _oeuvres_existantes(oeuvres_prop, a_creer)
        # Ce que l'import crée est à la personne qui l'a envoyé, même validé par une autre (droits.py).
        auteur = imp.utilisateur or droits.auteur(par)
        oeuvres_creees = {}
        oeuvres_touchees = []
        for cle, oeuvre_prop in oeuvres_prop.items():
            if not any(element["segment"]["oeuvre"] == cle for element in plan):
                continue
            if oeuvre_prop["existante"]:
                oeuvre = existantes[oeuvre_prop["existante"]]
                modifies = []
                for champ in CHAMPS_A_COMPLETER:
                    valeur = oeuvre_prop.get(champ)
                    if valeur not in (None, "") and getattr(oeuvre, champ) in (None, ""):
                        setattr(oeuvre, champ, valeur)
                        modifies.append(champ)
                if modifies:
                    oeuvre.save()
                    historique.tracer(
                        "modifier",
                        oeuvre,
                        par=par,
                        via=via,
                        resume=f"Œuvre « {oeuvre.titre} » complétée par l'import « {nom_affiche(imp)} ».",
                        details={"champs": modifies},
                    )
                    if CHAMPS_NOM_FICHIER.intersection(modifies):
                        # Le dossier de l'œuvre change de nom (« Africa/ » devient « Africa (Toto)/ ») :
                        # les parties déjà rangées le rejoignent (SFI-03).
                        planifier_rangement(f"œuvre « {oeuvre.titre} » complétée par un import")
            else:
                oeuvre = Oeuvre(**{champ: oeuvre_prop[champ] for champ in CHAMPS_OEUVRE}, cree_par=auteur)
                oeuvre.save()
                historique.tracer(
                    "creer",
                    oeuvre,
                    par=par,
                    via=via,
                    resume=f"Œuvre « {oeuvre.titre} » créée par l'import « {nom_affiche(imp)} ».",
                )
            oeuvres_creees[cle] = oeuvre
            oeuvres_touchees.append(oeuvre)
            if any(
                element["standard"] != fichiers.chemin_partie(oeuvre.titre, oeuvre.compositeur, element["libelle"])
                for element in plan
                if element["segment"]["oeuvre"] == cle
            ):
                # Titre ou compositeur corrigé pendant l'écriture des PDF : ils portent l'ancien nom.
                planifier_rangement(f"œuvre « {oeuvre.titre} » modifiée pendant un import")

        nouvelles_parties, a_recopier = [], []
        ordres = {}
        for element in plan:
            segment = element["segment"]
            oeuvre = oeuvres_creees[segment["oeuvre"]]
            fichier = element["fichier"] or Fichier.objects.filter(sha256=element["sha256"]).first()
            if fichier is not None and (fichier.etat != Fichier.Etat.OK or fichier.chemin != element["chemin"]):
                fichier = _retablir_fichier(fichier, element, avec=f"l'import « {nom_affiche(imp)} »", par=par, via=via)
            if fichier is None:
                fichier = Fichier.objects.create(
                    sha256=element["sha256"],
                    chemin=element["chemin"],
                    taille=element["taille"],
                    mtime=element["mtime"],
                    nb_pages=element["nb_pages"],
                    import_origine=imp,
                )
            if segment["remplace"]:
                ancienne = Partie.objets_actifs.select_related("fichier").get(uuid=segment["remplace"])
                try:
                    partie = module_parties.remplacer_partie(
                        ancienne,
                        fichier,
                        par=par,
                        via=via,
                        pages=element["pages"],
                        comparaison=element["comparaison"],
                        coupee=element["suit_l_ancienne"],
                    )
                except module_parties.RemplacementImpossible as erreur:
                    raise ValidationImpossible(str(erreur)) from erreur
                if element["suit_l_ancienne"] and Annotation.objets_actifs.filter(partie=ancienne).exists():
                    a_recopier.append(ancienne)
                # L'ancienne version laisse le nom standard à la nouvelle, et va dans « Anciennes
                # versions/ » (SFI-02, règle d'or n° 3) : c'est le rangement qui le fait, sans risque.
                planifier_rangement(f"nouvelle version de « {partie.libelle_affiche} » ({oeuvre.titre})")
            else:
                if oeuvre.pk not in ordres:
                    derniere = Partie.objets_actifs.filter(oeuvre=oeuvre).order_by("-ordre").values_list("ordre", flat=True).first()
                    ordres[oeuvre.pk] = derniere + PAS_ORDRE if derniere is not None else 0
                ordre = _ordre_avant_les_suivantes(oeuvre, element["instrument"], segment["transposition"], segment["pupitre"])
                if ordre is not None and Partie.objets_actifs.filter(
                    oeuvre=oeuvre, fichier=fichier, remplacee_par__isnull=True, ordre__gt=ordre
                ).exists():
                    # Un fichier partagé porte le nom de la première partie (§10.1) : c'est peut-être celle-ci.
                    planifier_rangement(f"ordre des parties de « {oeuvre.titre} » changé par un import")
                if ordre is None:
                    ordre = ordres[oeuvre.pk]
                    ordres[oeuvre.pk] += PAS_ORDRE
                partie = Partie(
                    oeuvre=oeuvre,
                    fichier=fichier,
                    type=segment["type"],
                    instrument=element["instrument"],
                    transposition=segment["transposition"],
                    cle=segment["cle"],
                    pupitre=segment["pupitre"],
                    tonalite=segment["tonalite"],
                    libelle=segment["libelle"],
                    ordre=ordre,
                    pages=element["pages"],
                    cree_par=auteur,
                )
                if une_seule and imp.uuid_partie and not Partie.objects.filter(uuid=imp.uuid_partie).exists():
                    partie.uuid = imp.uuid_partie  # §5.2 et §12.11 : la tablette retrouve sa partition reçue
                partie.save()
            nouvelles_parties.append(partie)

        for uuid_ensemble in proposition["ensembles"]:
            ensemble = Ensemble.objets_actifs.get(uuid=uuid_ensemble)
            for oeuvre in oeuvres_touchees:
                _mettre_au_repertoire(ensemble, oeuvre, auteur=auteur, par=par, via=via)

        imp.etat = Import.Etat.VALIDE
        imp.proposition = proposition
        imp.oeuvres = list(dict.fromkeys(str(oeuvre.uuid) for oeuvre in oeuvres_touchees))
        imp.parties = [str(partie.uuid) for partie in nouvelles_parties]
        imp.valide_le = timezone.now()
        imp.valide_par = par if getattr(par, "is_authenticated", False) else None
        blanches = sum(preparee["blanches"] for preparee in preparees)
        imp.message = phrase_moities_blanches(blanches)
        imp.save(update_fields=["etat", "proposition", "oeuvres", "parties", "valide_le", "valide_par", "message"])
        nb_parties, nb_oeuvres = len(nouvelles_parties), len(imp.oeuvres)
        historique.tracer(
            "valider_import",
            imp,
            par=par,
            via=via,
            resume=(
                f"Import « {nom_affiche(imp)} » validé : {nb_parties} partie{'s' if nb_parties > 1 else ''} "
                f"rangée{'s' if nb_parties > 1 else ''} dans {nb_oeuvres} œuvre{'s' if nb_oeuvres > 1 else ''}."
                f"{' ' + imp.message if imp.message else ''}"
            ),
            details={"oeuvres": imp.oeuvres, "parties": imp.parties},
        )
        if entiere_d_abord or a_recopier:
            from . import pages_doubles

            if entiere_d_abord:
                pages_doubles.demander(nouvelles_parties[0].oeuvre, nouvelles_parties, par=par, via=via)
            # Déjà coupées : la tâche n'a plus qu'à y transposer les annotations de chaque compte (§4.1).
            for ancienne in a_recopier:
                pages_doubles.demander(ancienne.oeuvre, [ancienne], par=par, via=via)

    _remplacer_dans_les_setlists(imp, par=par)
    return {"oeuvres": list(imp.oeuvres), "parties": list(imp.parties)}


def _mettre_au_repertoire(ensemble, oeuvre, *, auteur, par, via):
    """Ajoute l'œuvre au répertoire de la formation ; réactive une ligne mise à la corbeille (§4.0.4)."""
    ligne = Repertoire.objects.filter(ensemble=ensemble, oeuvre=oeuvre).order_by("supprime", "-id").first()
    if ligne is not None and not ligne.supprime:
        return ligne
    if ligne is None:
        ligne = Repertoire(ensemble=ensemble, oeuvre=oeuvre, statut=Repertoire.Statut.ACTUEL)
    else:
        ligne.supprime = False
        ligne.supprime_le = None
        ligne.lot_suppression = None
        ligne.suppression_directe = False
        ligne.statut = Repertoire.Statut.ACTUEL
    ligne.cree_par = auteur
    ligne.save()
    historique.tracer(
        "ajouter_repertoire",
        ligne,
        par=par,
        via=via,
        resume=f"« {oeuvre.titre} » ajoutée au répertoire de « {ensemble.nom} ».",
    )
    return ligne


def _remplacer_dans_les_setlists(imp, *, par):
    """
    Une partition reçue sur une tablette et déjà mise dans une setlist (élément « fichier », §5.4) :
    si l'import a produit exactement une œuvre, l'élément devient cette œuvre.
    """
    if len(imp.oeuvres) != 1:
        return
    from bibliotheque import setlists as module_setlists

    try:
        module_setlists.remplacer_fichier_recu(imp.uuid, imp.oeuvres[0], par=par, via="systeme")
    except module_setlists.SetlistInvalide:
        # L'import est validé et rangé : une setlist qui refuse le changement garde son élément
        # « partition reçue », toujours jouable sur la tablette. On le note pour le dépannage.
        logger.warning("Import %s : élément « partition reçue » non remplacé dans une setlist", imp.uuid, exc_info=True)


MESSAGE_DISQUE_PLEIN = (
    "Le disque du NAS est plein : la partition n'a pas pu être rangée. L'administrateur doit libérer de la place "
    "(Corbeille de DSM, fichiers inutiles) ; relancez ensuite la validation, elle est aussi réessayée automatiquement."
)


def disque_plein(erreur):
    """
    Vrai si l'erreur (ou sa cause) dit que le disque du NAS est plein : OSError ENOSPC, ou EDQUOT (quota
    d'un dossier partagé Synology), ou SQLite « database or disk is full » (la base est sur le même
    volume, en général).
    """
    from django.db import OperationalError

    vues = set()
    while erreur is not None and id(erreur) not in vues:
        vues.add(id(erreur))
        if isinstance(erreur, OSError) and erreur.errno in (errno.ENOSPC, errno.EDQUOT):
            return True
        if isinstance(erreur, OperationalError) and "disk is full" in str(erreur).lower():
            return True
        erreur = erreur.__cause__ or erreur.__context__
    return False


def executer_validation(imp, *, par, via):
    """
    Corps de la tâche « valider_import » : valide avec la proposition enregistrée. Une erreur prévisible
    (page illisible, proposition devenue invalide) est notée sur l'import, sans nouvel essai.
    """
    try:
        return valider(imp, imp.proposition, par=par, via=via)
    except (PropositionInvalide, ValidationImpossible) as erreur:
        with transaction.atomic():
            imp.refresh_from_db()
            imp.message = f"La validation n'a pas pu se faire : {erreur}"
            imp.save(update_fields=["message"])
        return {"erreur": str(erreur)}
    except Exception as erreur:
        # Erreur imprévue (bibliothèque PDF, disque…) : l'import le dit, avec le numéro qui relie le
        # message au journal, au lieu de rester « à vérifier » sans un mot. L'exception repart vers la
        # tâche, qui garde sa trace et réessaie (1 min, 10 min, 1 h ; §10.1). Disque plein (SFI-05) : le
        # message dit de libérer de la place (réimprimer le PDF ajouterait encore un fichier). Comme ce
        # message peut lui-même ne pas s'écrire (base sur le même volume), les pages Import, vérification,
        # tableau de bord et État affichent aussi la place libre mesurée en direct.
        numero = secrets.token_hex(2).upper()
        logger.exception("Validation de l'import %s impossible (détail n° %s)", imp.uuid, numero)
        if disque_plein(erreur):
            message = MESSAGE_DISQUE_PLEIN
        else:
            message = (
                f"La validation n'a pas pu se faire (détail n° {numero}). Elle est réessayée "
                "automatiquement dans quelques minutes. Si cela recommence, ouvrez le PDF d'origine sur "
                "un ordinateur, enregistrez-en une copie avec « Imprimer → Enregistrer en PDF », puis "
                "déposez cette copie."
            )
        try:
            with transaction.atomic():
                imp.refresh_from_db()
                if imp.etat in (Import.Etat.A_VERIFIER, Import.Etat.ERREUR):
                    imp.message = message
                    imp.save(update_fields=["message"])
        except Exception:  # noqa: BLE001 - la base occupée ne doit pas masquer l'erreur d'origine
            logger.warning("Message de l'import %s non écrit", imp.uuid, exc_info=True)
        raise


def utilisateur_par_id(identifiant):
    if identifiant is None:
        return None
    return get_user_model().objects.filter(pk=identifiant).first()


# ---------------------------------------------------------------------------
# Miniatures des pages d'un import (page de vérification)
# ---------------------------------------------------------------------------


def dossier_miniatures(imp):
    """<DONNEES>/cache/imports/<uuid>/ (cache jetable, §3.6 b)."""
    return Path(settings.PARTITIONS_DONNEES) / "cache" / "imports" / str(imp.uuid)


def rotation_page(imp, page):
    pages = (imp.analyse or {}).get("pages") or []
    if 0 <= page < len(pages):
        rotation = pages[page].get("rotation") or 0
        return rotation if rotation in (0, 90, 180, 270) else 0
    return 0


def hauteur_entete(imp, page):
    """Hauteur (fraction de la page) de la bande d'en-tête : au-dessus de la première portée."""
    pages = (imp.analyse or {}).get("pages") or []
    if 0 <= page < len(pages) and not rotation_page(imp, page):
        portees = pages[page].get("portees") or {}
        premiere = portees.get("y_premiere")
        if isinstance(premiere, (int, float)) and premiere > 0:
            return min(0.3, max(0.08, float(premiere) + 0.01))
    return 0.2


def miniature_page(imp, page, largeur, *, bande=""):
    """
    JPEG d'une page de l'import (0 = première), tournée selon l'analyse pour se lire à l'endroit ;
    bande="entete" ne garde que la bande d'en-tête. Calculé une fois puis lu dans le cache.
    """
    from bibliotheque import miniatures

    largeur = int(largeur)
    if largeur not in TAILLES_MINIATURES:
        raise ValueError(f"Largeur {largeur} refusée.")
    if not 0 <= page < (imp.nb_pages or 0):
        raise miniatures.PageIntrouvable(f"Cet import n'a pas de page {page + 1}.")
    rotation = rotation_page(imp, page)
    suffixe = f"-entete{round(hauteur_entete(imp, page) * 100)}" if bande == "entete" else ""
    cible = dossier_miniatures(imp) / f"{page}-{largeur}-r{rotation}{suffixe}.jpg"
    if cible.exists():
        return cible
    image = miniatures.rendre_page(chemin_pdf_absolu(imp), page, largeur)
    if rotation:
        image = image.rotate(-rotation, expand=True)
        if image.width != largeur:
            image = image.resize((largeur, max(1, round(image.height * largeur / image.width))))
    if bande == "entete":
        image = image.crop((0, 0, image.width, max(1, round(image.height * hauteur_entete(imp, page)))))
    cible.parent.mkdir(parents=True, exist_ok=True)
    # Écrit à côté (ouverture exclusive) puis mis en place par un lien : jamais de remplacement.
    temporaire = cible.parent / f".{cible.stem}.{secrets.token_hex(4)}.tmp"
    try:
        with open(temporaire, "xb") as flux:
            image.save(flux, "JPEG", quality=82, optimize=True, progressive=True)
        try:
            os.link(temporaire, cible)
        except FileExistsError:
            pass
    finally:
        if temporaire.exists():
            fichiers.supprimer_technique(temporaire)
    return cible


def preparer_miniatures(imp):
    """
    Calcule d'avance ce qu'affiche la page de vérification : la vignette de chaque page (200 px) et la
    bande d'en-tête (800 px) de chaque début de partie. Le reste (agrandissements) se fait à la demande.
    """
    debuts = {segment.get("debut") for segment in (imp.proposition or {}).get("segments") or []}
    for page in range(imp.nb_pages or 0):
        try:
            miniature_page(imp, page, 200)
            if page in debuts:
                miniature_page(imp, page, 800, bande="entete")
        except Exception:  # noqa: BLE001 - une miniature ratée sera recalculée à la demande
            logger.warning("Miniature de la page %s de l'import %s impossible", page, imp.uuid, exc_info=True)


# ---------------------------------------------------------------------------
# Suivi (liste des imports)
# ---------------------------------------------------------------------------


def progression(imp):
    """
    Avancement d'un import en cours, pour la liste : {"etape", "fait", "total"} où etape vaut
    « envoi » (groupe de photos en cours d'envoi), « interrompu » (groupe jamais terminé depuis plus
    d'une heure), « reception », « attente » ou « analyse ».
    """
    if imp.etat == Import.Etat.RECU:
        if groupe_est_ouvert(imp):
            ancien = timezone.now() - imp.cree_le > timedelta(hours=1)
            return {"etape": "interrompu" if ancien else "envoi", "fait": len(fichiers_arrives(imp)), "total": 0}
        return {"etape": "reception", "fait": 0, "total": 0}
    tache = (
        Tache.objects.filter(type="analyser_import", parametres__import=str(imp.uuid))
        .exclude(etat=Tache.Etat.TERMINEE)
        .order_by("-id")
        .first()
    )
    if tache is None or tache.etat == Tache.Etat.ATTENTE:
        return {"etape": "attente", "fait": 0, "total": imp.nb_pages or 0}
    resultat = tache.resultat if isinstance(tache.resultat, dict) else {}
    return {"etape": "analyse", "fait": int(resultat.get("fait") or 0), "total": int(resultat.get("total") or imp.nb_pages or 0)}
