"""
Les liens Google Drive demandés par Claude (outil importer_liens, architecture §14) : enregistrés tout de
suite, téléchargés un par un par le worker (tâche « importer_lien »), puis reçus comme n'importe quel envoi.

  - Le même fichier redemandé retrouve sa ligne (LienDrive, unique par identifiant Google) : en attente,
    il n'est pas redemandé deux fois ; reçu, il ne donne pas un second import ; refusé, ou reçu mais dont
    l'import est en erreur, il est retenté (le fichier a pu être remplacé chez Google depuis).
  - Un échec passager (réseau, Google indisponible, limite de téléchargement) est retenté après les
    attentes ATTENTES, puis refusé avec la raison. La tâche suivante porte sa date (Tache.pas_avant) :
    rien ne se perd quand le NAS s'éteint, elle repart à l'allumage.
  - Un arrêt pendant un téléchargement ne laisse qu'un fichier temporaire (effacé par le nettoyage) : le
    worker remet la tâche en attente et recommence.
"""
import hashlib
import logging
import uuid as uuid_module
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from bibliotheque import fichiers
from bibliotheque.taches import planifier, point_de_controle
from importation import services
from importation.models import Import

from . import drive, reception
from .models import LienDrive

journal = logging.getLogger(__name__)

TYPE_TACHE = "importer_lien"
LIENS_MAX = 50  # par appel de l'outil
# Attente avant chaque nouvel essai après un échec passager : 5 essais en tout.
ATTENTES = (timedelta(minutes=1), timedelta(minutes=10), timedelta(hours=1), timedelta(hours=6))
REFUS_MONTRES = timedelta(days=7)  # sur la page Import ; lister_liens les garde 30 jours
# Ce que le worker écrit. Jamais le reste (nom, dossier, indications) : demander() a pu le changer pendant
# le téléchargement, et un enregistrement complet remettrait les anciennes valeurs.
CHAMPS_ETAT = ["etat", "message", "essais", "prochain_essai", "fini_le", "import_recu"]
MESSAGE_COMPTE = "Le compte qui a demandé ce fichier est désactivé : rien n'a été téléchargé."


def demander(identifiant, cle, *, utilisateur, nom="", dossier="", indications=None):
    """
    Enregistre un fichier à télécharger. Renvoie (LienDrive, nouvelle demande ou non) : faux quand il
    était déjà en attente ou déjà reçu.
    """
    valeurs = {"cle_ressource": cle, "nom": nom, "dossier": dossier, "indications": indications or {}}
    with transaction.atomic():
        lien = LienDrive.objects.filter(identifiant=identifiant).select_related("import_recu").first()
        if lien is not None and lien.etat == LienDrive.Etat.RECU and _encore_la(lien.import_recu):
            return lien, False
        if lien is not None and lien.etat == LienDrive.Etat.ATTENTE:
            # Pas encore téléchargé : ce qui est donné maintenant (nom, indications) remplace ce qui l'était.
            for champ, valeur in valeurs.items():
                if valeur:
                    setattr(lien, champ, valeur)
            lien.save()
            return lien, False
        if lien is None:
            lien = LienDrive(identifiant=identifiant)
        for champ, valeur in valeurs.items():
            setattr(lien, champ, valeur)
        lien.utilisateur = utilisateur
        lien.etat, lien.message, lien.essais = LienDrive.Etat.ATTENTE, "", 0
        lien.prochain_essai, lien.demande_le, lien.fini_le, lien.import_recu = None, timezone.now(), None, None
        lien.save()
        planifier(TYPE_TACHE, {"lien": str(lien.uuid)}, priorite=services.PRIORITE_RECEPTION)
    return lien, True


def trop_tard(lien, *, nom="", dossier="", indications=None):
    """
    Ce qui est redonné pour un fichier déjà reçu, et qui ne changera donc rien à son import : la remarque à
    faire à Claude, ou None. Sans elle, une indication corrigée serait perdue en silence.
    """
    if lien.etat != LienDrive.Etat.RECU:
        return None
    redonnes = (("le nom", nom, lien.nom), ("le dossier", dossier, lien.dossier), ("les indications", indications, lien.indications))
    changes = [libelle for libelle, donne, garde in redonnes if donne and donne != garde]
    if not changes:
        return None
    liste = " et ".join(filter(None, [", ".join(changes[:-1]), changes[-1]]))
    return (
        f"Ce fichier est déjà reçu : {liste} de cette demande n'y changent rien. S'il attend sa vérification, corriger son "
        "import avec voir_import puis corriger_import."
    )


def _encore_la(imp):
    """
    Faux quand le fichier peut être redemandé (§4.2) : import écarté, parties effacées depuis, ou import en
    erreur (illisible, protégé... : son propriétaire l'a peut-être remplacé ; un contenu identique ne donnera
    pas un second import).
    """
    if imp is not None and imp.etat == Import.Etat.ERREUR:
        return False
    if imp is None or not imp.originaux:
        return imp is not None and imp.etat != Import.Etat.ECARTE
    return services.doublon_par_empreintes([original.get("sha256") for original in imp.originaux]) is not None


def telecharger(lien):
    """Un essai (dans le worker) : télécharge et reçoit le fichier. Renvoie le résumé rangé dans la tâche."""
    if lien.etat != LienDrive.Etat.ATTENTE:
        return {"deja_fait": True, "etat": lien.etat}
    if not lien.utilisateur.is_active:
        return _finir(lien, LienDrive.Etat.REFUSE, MESSAGE_COMPTE)
    dossier = Path(settings.PARTITIONS_DONNEES) / "tmp"
    dossier.mkdir(parents=True, exist_ok=True)
    temporaire = dossier / f"lien-{uuid_module.uuid4().hex}.partiel"
    try:
        with open(temporaire, "xb") as sortie:
            recu = drive.telecharger(
                lien.identifiant,
                lien.cle_ressource,
                sortie,
                taille_max=settings.PARTITIONS_TAILLE_MAX_FICHIER,
                rappel=point_de_controle,
            )
        with open(temporaire, "rb") as fichier:
            empreinte = hashlib.file_digest(fichier, "sha256").hexdigest()
        # Claude a pu redonner le nom, le dossier ou les indications pendant le téléchargement.
        lien.refresh_from_db(fields=["nom", "dossier", "indications"])
        resultat = reception.recevoir(
            temporaire,
            lien.nom or recu["nom"] or "Fichier Google Drive",
            empreinte=empreinte,
            utilisateur=lien.utilisateur,
            dossier=lien.dossier,
            indications=lien.indications,
        )
    except (drive.Refuse, services.ImportRefuse) as erreur:
        return _finir(lien, LienDrive.Etat.REFUSE, erreur.message)
    except drive.Passager as erreur:
        journal.warning("Lien Google Drive %s, essai %s : %s (%r)", lien.uuid, lien.essais + 1, erreur.message, erreur.__cause__)
        return _plus_tard(lien, erreur.message)
    except Exception:  # noqa: BLE001 - disque plein, base occupée... : borné comme un échec passager
        detail = services.numero_detail()
        journal.exception("Lien Google Drive %s : téléchargement impossible (détail n° %s)", lien.uuid, detail)
        return _plus_tard(lien, f"L'appli n'a pas pu enregistrer ce fichier (détail n° {detail}).")
    finally:
        if temporaire.exists():
            fichiers.supprimer_technique(temporaire)
    if not lien.nom and recu["nom"]:
        lien.nom = recu["nom"][:300]
        lien.save(update_fields=["nom"])
    return _finir(lien, LienDrive.Etat.RECU, "" if resultat.etat == "recu" else resultat.message, resultat.imp)


def _finir(lien, etat, message, imp=None):
    lien.etat, lien.message, lien.import_recu = etat, message, imp
    lien.prochain_essai, lien.fini_le = None, timezone.now()
    lien.save(update_fields=CHAMPS_ETAT)
    return {"etat": etat, **({"message": message} if message else {}), **({"import": str(imp.uuid)} if imp else {})}


def _plus_tard(lien, message):
    """Un échec passager : nouvel essai plus tard, ou refus quand ils sont épuisés."""
    lien.essais += 1
    if lien.essais > len(ATTENTES):
        return _finir(
            lien,
            LienDrive.Etat.REFUSE,
            f"{message} {lien.essais} essais n'ont pas suffi. Redonnez ce lien à Claude plus tard, ou récupérez le "
            "fichier autrement puis déposez-le dans la page Import.",
        )
    with transaction.atomic():
        lien.message = message
        lien.prochain_essai = timezone.now() + ATTENTES[lien.essais - 1]
        lien.save(update_fields=CHAMPS_ETAT)
        tache = planifier(TYPE_TACHE, {"lien": str(lien.uuid)}, priorite=services.PRIORITE_RECEPTION)
        tache.pas_avant = lien.prochain_essai
        tache.save(update_fields=["pas_avant"])
    return {"etat": lien.etat, "message": message, "nouvel_essai": lien.prochain_essai.isoformat()}


def telechargement_plante(lien, definitif, nouvel_essai=None):
    """
    Le worker est tombé pendant ce téléchargement (§10.1). Sa tâche est réessayée plus tard, à l'heure
    « nouvel_essai » : le lien la montre, comme après un échec passager. Au 4e arrêt (exploitation.execution),
    la tâche est abandonnée (« definitif ») et le lien refusé.
    """
    if lien.etat != LienDrive.Etat.ATTENTE:
        return
    if not definitif:
        lien.message = "Le service d'import s'est arrêté pendant le téléchargement de ce fichier : il sera réessayé."
        lien.prochain_essai = nouvel_essai
        lien.save(update_fields=["message", "prochain_essai"])
    else:
        _finir(
            lien,
            LienDrive.Etat.REFUSE,
            "Le téléchargement a fait s'arrêter le service d'import à chaque essai. Récupérez ce fichier autrement, "
            "puis déposez-le dans la page Import.",
        )


def pour_la_page_import():
    """Ce que la page Import montre : les fichiers encore attendus de Google Drive et les refus récents."""
    attente = LienDrive.objects.filter(etat=LienDrive.Etat.ATTENTE)
    nombre = attente.count()
    # Un premier essai est à faire tout de suite ; sinon, rien ne bouge avant l'heure du prochain.
    bientot = attente.filter(prochain_essai__isnull=True).exists()
    prochain = None if bientot else attente.order_by("prochain_essai").values_list("prochain_essai", flat=True).first()
    refuses = list(
        LienDrive.objects.filter(etat=LienDrive.Etat.REFUSE, fini_le__gte=timezone.now() - REFUS_MONTRES).order_by("-fini_le", "-id")[:20]
    )
    return {
        "a_montrer": bool(nombre or refuses),
        "en_attente": nombre,
        "bientot": bientot,
        "prochain_essai": prochain,
        "refuses": refuses,
    }
