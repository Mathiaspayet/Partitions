"""
Dossier de dépôt « À importer » (architecture §3.4).

Le worker appelle examiner_depot() toutes les 10 secondes. À chaque passage :

- chaque fichier de « À importer/ » (sous-dossiers compris, sauf « _erreurs » et les fichiers
  parasites du NAS) est mesuré : taille et date de modification ;
- un fichier est pris quand ces deux mesures sont identiques à deux passages de suite et que sa date
  de modification a plus de 10 secondes (la copie par le réseau est finie) ;
- un fichier vide, abîmé, protégé par un mot de passe ou d'un type non pris en charge est déplacé
  dans « À importer/_erreurs/ » avec un fichier .txt qui explique quoi faire ;
- sinon, il est déplacé (jamais copié puis effacé : un lien, puis le retrait de l'ancien nom) vers
  « Originaux/AAAA-MM/ », un Import (source « depot ») et sa tâche « recevoir_arrivee » sont créés
  dans la même transaction, puis services.preparer() fabrique le PDF et planifie l'analyse (la tâche,
  devenue inutile, est close ; après un arrêt brutal, c'est elle qui reprend la préparation) ;
- un déplacement refusé (fichier encore ouvert, verrouillé par le partage Windows) est réessayé au
  passage suivant. Les sous-dossiers vides restent ;
- un fichier qui provoque une erreur imprévue est mis de côté : il n'est réessayé que s'il change (ou
  au redémarrage du worker), pour ne pas remplir le journal de la même erreur toutes les 10 secondes ;
- un fichier qui fait TOMBER le worker (processus tué pour mémoire dépassée, plantage de PDFium : aucune
  exception à attraper) est noté dans la base juste avant d'être pris (réglage « depot_prise_en_cours »,
  effacé juste après). Au démarrage suivant, si l'arrêt n'avait pas été demandé, ce fichier est déplacé
  dans « _erreurs/ » avec son .txt (reprendre_apres_arret) : sinon il referait tomber le worker à chaque
  démarrage, et plus rien ne serait importé.

Le nom du sous-dossier (« À importer/Marche des volontaires/scan.pdf ») est gardé dans
Import.nom_origine : services.completer_proposition() le propose comme titre si l'en-tête n'en
donne pas.
"""
import logging
import time
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from bibliotheque import fichiers, historique
from bibliotheque.models import Reglage

from . import dates, services
from .models import Import

logger = logging.getLogger(__name__)

# Un fichier n'est pris que si sa dernière modification date d'au moins ce nombre de secondes.
DELAI_STABILITE = 10
# Réglage tenu par le worker : le fichier en train d'être pris ({"relatif", "mesure", "le"}), ou None.
CLE_PRISE_EN_COURS = "depot_prise_en_cours"
EXPLICATION_PLANTAGE = (
    "Le service d'import (worker) s'est arrêté brutalement pendant qu'il ouvrait ce fichier : il est sans "
    "doute abîmé, ou trop gros pour la mémoire du NAS. Ouvrez-le sur un ordinateur : s'il s'affiche bien, "
    "enregistrez-en une nouvelle copie (par exemple avec « Imprimer → Enregistrer en PDF », ou un scan à "
    "300 ppp) et déposez-la dans « À importer »."
)


def racine_depot():
    return fichiers.chemin_absolu(fichiers.DOSSIER_A_IMPORTER)


def _mesure(chemin):
    statistiques = chemin.stat()
    return statistiques.st_size, statistiques.st_mtime_ns


class Surveillance:
    """
    Mémoire des passages précédents (taille et date de chaque fichier vu). Une seule instance vit dans
    le worker ; les tests en créent une par cas.
    """

    def __init__(self):
        self.vus = {}
        # Fichiers qui ont provoqué une erreur imprévue : relatif -> mesure à ce moment-là.
        self.ecartes = {}

    def passage(self, maintenant=None):
        """Un passage sur « À importer/ ». Renvoie les imports créés pendant ce passage."""
        maintenant = time.time() if maintenant is None else maintenant
        racine = racine_depot()
        if not racine.is_dir():
            return []
        mesures = {}
        a_prendre = []
        for chemin in fichiers.parcourir(racine):
            try:
                mesure = _mesure(chemin)
            except OSError:
                continue  # disparu entre-temps
            relatif = chemin.relative_to(racine).as_posix()
            mesures[relatif] = mesure
            if self.ecartes.get(relatif) == mesure:
                continue  # mis de côté après une erreur imprévue : réessayé seulement s'il change
            if self.vus.get(relatif) == mesure and maintenant - mesure[1] / 1e9 >= DELAI_STABILITE:
                a_prendre.append((chemin, relatif))
        # On oublie les fichiers qui ne sont plus là ; les autres seront comparés au passage suivant.
        self.vus = mesures
        self.ecartes = {relatif: mesure for relatif, mesure in self.ecartes.items() if mesures.get(relatif) == mesure}

        crees = []
        for chemin, relatif in a_prendre:
            # Noté AVANT : si ce fichier fait tomber le worker, le prochain démarrage le met de côté.
            Reglage.ecrire(
                CLE_PRISE_EN_COURS,
                {"relatif": relatif, "mesure": list(mesures[relatif]), "le": timezone.now().isoformat()},
            )
            try:
                imp = prendre(chemin, relatif)
            except OSError as erreur:
                # Fichier verrouillé (partage Windows), disque occupé... : réessayé au prochain passage.
                if services.disque_plein(erreur):
                    # Rien ne s'arrangera tout seul : une erreur au journal ; les pages Import, tableau de
                    # bord et État affichent la place libre mesurée en direct (SFI-05).
                    logger.error(
                        "Dépôt : « %s » n'a pas pu être pris, le disque du NAS est plein. Nouvel essai au "
                        "prochain passage, une fois la place libérée.",
                        relatif,
                        exc_info=True,
                    )
                else:
                    logger.warning(
                        "Dépôt : « %s » n'a pas pu être pris, nouvel essai au prochain passage", relatif, exc_info=True
                    )
                continue
            except Exception:  # noqa: BLE001 - un fichier qui pose problème ne bloque pas les autres
                logger.exception("Dépôt : erreur imprévue sur « %s » (mis de côté jusqu'à ce qu'il change)", relatif)
                self.ecartes[relatif] = mesures[relatif]
                continue
            finally:
                Reglage.ecrire(CLE_PRISE_EN_COURS, None)
            self.vus.pop(relatif, None)
            if imp is not None:
                crees.append(imp)
        return crees


_surveillance = Surveillance()


def examiner_depot(maintenant=None):
    """Appelée par la boucle du worker toutes les 10 s (§10.1). Renvoie les imports créés."""
    return _surveillance.passage(maintenant)


def reprendre_apres_arret(plantage):
    """
    Au démarrage du worker (§10.1). Si le worker précédent est tombé (plantage=True) pendant qu'il prenait
    un fichier de « À importer », et que ce fichier est toujours là sans avoir changé, il est mis dans
    « _erreurs/ » avec son .txt. Après un arrêt demandé, il sera simplement repris. Renvoie le nom
    (relatif à « À importer ») du fichier mis de côté, ou None.
    """
    note = Reglage.lire(CLE_PRISE_EN_COURS)
    if not note:
        return None
    Reglage.ecrire(CLE_PRISE_EN_COURS, None)
    relatif = str(note.get("relatif") or "") if isinstance(note, dict) else ""
    if not plantage or not relatif:
        return None
    chemin = racine_depot() / relatif
    try:
        mesure = _mesure(chemin)
    except OSError:
        return None  # déjà rangé dans Originaux/ (ou retiré) : rien à mettre de côté
    if list(mesure) != list(note.get("mesure") or []):
        return None  # remplacé par une nouvelle version depuis : elle sera essayée normalement
    logger.error("Dépôt : « %s » a fait tomber le worker, il est mis de côté dans _erreurs", relatif)
    mettre_en_erreur(chemin, relatif, EXPLICATION_PLANTAGE)
    return relatif


def prendre(chemin, relatif):
    """
    Range un fichier stable de « À importer/ » : dans « _erreurs/ » s'il est illisible, sinon dans
    « Originaux/ » avec son Import. Renvoie l'Import créé (ou None pour un fichier mis à l'écart).
    """
    chemin = Path(chemin)
    nom = chemin.name
    if services.extension(nom) not in services.EXTENSIONS_ACCEPTEES:
        mettre_en_erreur(
            chemin,
            relatif,
            f"« {nom} » n'est ni un PDF ni une photo (JPEG, PNG, HEIC) : ce type de fichier n'est pas pris en "
            "charge. Enregistrez-le en PDF (par exemple avec « Imprimer → Enregistrer en PDF »), puis déposez "
            "le PDF dans le dossier « À importer ».",
        )
        return None
    try:
        services.verifier_lisible(chemin)
    except services.FichierIllisible as erreur:
        mettre_en_erreur(chemin, relatif, str(erreur))
        return None

    empreinte = fichiers.sha256_fichier(chemin)
    etat_disque = chemin.stat()
    taille = etat_disque.st_size
    quand = timezone.now()
    cree = {}
    # « chemin » est le chemin réel (peut-être en NFD, écrit depuis un Mac) : il sert à lire et à
    # déplacer le fichier ; la base et l'affichage gardent le nom en NFC (§3.1).
    nom_affiche = fichiers.nfc(relatif)

    def creer_import(chemin_rel):
        # Appelée par fichiers.deplacer() dans sa transaction courte, juste après la mise en place
        # du fichier dans Originaux/ : le fichier et sa fiche apparaissent ensemble.
        imp = Import.objects.create(
            source=Import.Source.DEPOT,
            nom_origine=nom_affiche[:500],
            originaux=[{"chemin": chemin_rel, "sha256": empreinte, "taille": taille, **dates.noter(etat_disque.st_mtime)}],
            etat=Import.Etat.RECU,
            cree_le=quand,
        )
        historique.tracer(
            "recevoir_import",
            imp,
            par=None,
            via="depot",
            resume=f"Fichier « {nom_affiche} » pris dans le dossier « À importer » : il va être analysé.",
        )
        # La tâche « recevoir_arrivee » naît avec l'Import : si le worker est arrêté brutalement avant
        # la fin de preparer(), elle reprend la préparation au redémarrage (§10.1).
        cree["tache"] = services.planifier_reception(imp)
        cree["import"] = imp

    fichiers.deplacer(chemin, fichiers.chemin_original(nom, quand=quand), mise_a_jour=creer_import)
    imp = cree["import"]
    try:
        services.preparer(imp)
    except Exception:  # noqa: BLE001 - l'original est déjà rangé : on confie la suite au worker
        # Le fichier est dans Originaux/ et l'Import existe (état « reçu ») : sa tâche
        # « recevoir_arrivee » reprend la préparation, avec les nouveaux essais du worker (§10.1).
        logger.exception("Dépôt : préparation de « %s » interrompue, confiée au worker", relatif)
    else:
        services.clore_reception(cree["tache"])
    imp.refresh_from_db()
    return imp


def mettre_en_erreur(chemin, relatif, explication):
    """
    Déplace le fichier dans « À importer/_erreurs/ » et écrit à côté « <nom>.txt » : ce qui s'est
    passé, puis ce que la personne peut faire (§3.4, §8.2).
    """
    relatif = fichiers.nfc(relatif)  # pour la note et l'historique ; « chemin » reste le chemin réel
    final = fichiers.deplacer(chemin, f"{fichiers.DOSSIER_ERREURS}/{Path(relatif).name}")
    texte = (
        f"Le fichier « {relatif} » déposé dans « À importer » n'a pas pu être importé "
        f"(le {timezone.localtime():%d/%m/%Y à %H:%M}).\n\n"
        f"{explication}\n\n"
        "Le fichier a été mis de côté ici, sans modification. Une fois le problème réglé, déposez la nouvelle "
        "version dans « À importer » ; vous pourrez ensuite supprimer ce fichier et cette note.\n"
    )
    fichiers.ecrire_nouveau(f"{final}.txt", texte.encode("utf-8"))
    with transaction.atomic():
        historique.tracer(
            "depot_en_erreur",
            None,
            par=None,
            via="depot",
            resume=f"Fichier « {relatif} » mis de côté dans « À importer/_erreurs » : {explication}",
            details={"chemin": final},
        )
    return final
