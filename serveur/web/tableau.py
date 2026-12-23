"""
Tableau de bord (web:accueil, architecture §8.3 et W1) : ce qu'il faut savoir en arrivant.

- carte « Pour bien démarrer » (cinq étapes, calculées ; cachée quand tout est fait) ;
- imports à vérifier, prochaines setlists, alertes (« Concert de samedi : pas de partie pour
  Camille sur 2 morceaux », pendant les 7 jours qui précèdent la date) ;
- tâches en erreur, fichiers altérés ou manquants, tablettes, dernière sauvegarde.
"""
import datetime

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from bibliotheque.models import Fichier, Oeuvre, Partie, Pupitre, Reglage, Setlist, Tache

from .correspondances import Correspondances
from .setlists_etat import etat_setlist, oeuvres_des_elements, setlists_a_venir

# Réglage propre au tableau de bord : la personne a dit avoir ajouté la bibliothèque à Hyper Backup.
REGLAGE_HYPER_BACKUP = "demarrage_hyper_backup"
JOURS_ALERTE = 7
AGE_MAX_SAUVEGARDE = datetime.timedelta(hours=36)  # le NAS est éteint la nuit : un jour et demi de marge


def jour_texte(date, aujourd_hui=None):
    """« aujourd'hui », « demain », « samedi 14 mars » (« samedi 14 mars 2028 » une autre année)."""
    aujourd_hui = aujourd_hui or timezone.localdate()
    if date == aujourd_hui:
        return "aujourd'hui"
    if date == aujourd_hui + datetime.timedelta(days=1):
        return "demain"
    texte = date_format(date, "l j F" if date.year == aujourd_hui.year else "l j F Y")
    return texte


def etapes_demarrage():
    """Les cinq étapes de « Pour bien démarrer » (§8.3), chacune avec « fait »."""
    from importation.models import Import
    from synchro.models import Appareil

    return [
        {
            "cle": "compte",
            "titre": "Ajouter le second compte",
            "texte": "Chacun garde ses parties, ses annotations et ses réglages.",
            "fait": get_user_model().objects.count() >= 2,
            "adresse": reverse("comptes:comptes"),
        },
        {
            "cle": "pupitres",
            "titre": "Créer vos formations et vos pupitres",
            "texte": "Sans pupitre, la tablette ne sait pas quelle est votre partie.",
            "fait": Pupitre.objets_actifs.exists(),
            "adresse": reverse("web:ensembles"),
        },
        {
            "cle": "import",
            "titre": "Importer un premier PDF",
            "texte": "Déposez des PDF ou des photos : Partitions repère les parties et les range.",
            "fait": Partie.objets_actifs.exists() or Import.objects.exists(),
            "adresse": reverse("importation:deposer"),
        },
        {
            "cle": "tablette",
            "titre": "Ajouter une tablette ou un téléphone",
            "texte": "Vos partitions vous suivent, même sans réseau, jusque sur scène.",
            "fait": Appareil.objects.exists(),
            "adresse": reverse("synchro:ajouter_tablette"),
        },
        {
            "cle": "hyper_backup",
            "titre": "Ajouter le dossier à Hyper Backup",
            "texte": "Sauvegardez le dossier des partitions et celui de l'appli (sans « donnees »), entre 9 h et 19 h.",
            "fait": bool(Reglage.lire(REGLAGE_HYPER_BACKUP, False)),
            "adresse": reverse("web:aide_sujet", args=["sauvegardes"]),
            "confirmer": True,
        },
    ]


def alertes_setlists(*, aujourd_hui=None):
    """
    Pour chaque setlist des 7 prochains jours : les comptes à qui il manque une partie.
    Renvoie [{"setlist", "compte", "nombre", "texte", "adresse"}].
    """
    aujourd_hui = aujourd_hui or timezone.localdate()
    setlists = list(setlists_a_venir(JOURS_ALERTE, aujourd_hui=aujourd_hui))
    if not setlists:
        return []
    oeuvres = {}
    for setlist in setlists:
        oeuvres.update(oeuvres_des_elements(setlist.elements or []))
    correspondances = Correspondances(oeuvres.values())
    alertes = []
    for setlist in setlists:
        etat = etat_setlist(setlist, correspondances=correspondances, avec_tablettes=False)
        for bilan in etat["comptes"]:
            nombre = bilan["nb_manques"]
            if not nombre:
                continue
            compte = bilan["compte"]
            nom = getattr(getattr(compte, "profil", None), "nom_affiche", "") or compte.get_username()
            quand = jour_texte(setlist.date, aujourd_hui)
            alertes.append(
                {
                    "setlist": setlist,
                    "compte": compte,
                    "nombre": nombre,
                    "texte": f"{setlist.titre} ({quand}) : pas de partie pour {nom} sur {nombre} morceau{'x' if nombre > 1 else ''}",
                    "adresse": reverse("web:setlist", args=[setlist.uuid]),
                }
            )
    return alertes


def derniere_sauvegarde(maintenant=None):
    """{"date", "trop_vieille", "verifiee", "nombre"} d'après l'inventaire tenu par le worker, ou None."""
    from exploitation import sauvegardes

    maintenant = maintenant or timezone.now()
    try:
        inventaire = sauvegardes.inventaire()
    except Exception:  # noqa: BLE001 - un inventaire illisible ne doit pas casser l'accueil
        return None
    fichiers = inventaire.get("fichiers") or []
    if not fichiers:
        return {"date": None, "trop_vieille": True, "verifiee": None, "nombre": 0}
    derniere = fichiers[0]
    date = derniere.get("date")
    verification = derniere.get("verification") or {}
    return {
        "date": date,
        "trop_vieille": date is None or maintenant - date > AGE_MAX_SAUVEGARDE,
        "verifiee": verification.get("ok") if verification else None,
        "nombre": len(fichiers),
    }


def tablettes():
    from synchro.models import Appareil

    resultat = []
    for appareil in Appareil.objects.filter(actif=True).select_related("utilisateur__profil").order_by("nom"):
        etat = appareil.etat if isinstance(appareil.etat, dict) else {}
        manquants = 0
        for ligne in etat.get("setlists") or []:
            try:
                manquants += int((ligne or {}).get("manquants") or 0)
            except (TypeError, ValueError, AttributeError):
                continue
        resultat.append({"appareil": appareil, "manquants": manquants})
    return resultat


def donnees_accueil(utilisateur):
    """Tout le contexte du tableau de bord."""
    from importation.models import Import

    etapes = etapes_demarrage()
    aujourd_hui = timezone.localdate()
    prochaines = list(setlists_a_venir(aujourd_hui=aujourd_hui)[:4])
    for setlist in prochaines:
        setlist.jour = jour_texte(setlist.date, aujourd_hui)
        setlist.nb_morceaux = sum(1 for e in setlist.elements or [] if e.get("type") in ("oeuvre", "fichier"))
    return {
        "etapes": etapes,
        "etapes_restantes": sum(1 for etape in etapes if not etape["fait"]),
        "compteurs": {
            "oeuvres": Oeuvre.objets_actifs.count(),
            "parties": Partie.objets_actifs.filter(remplacee_par__isnull=True).count(),
            "ensembles": _nb_ensembles(),
            "setlists": Setlist.objets_actifs.count(),
        },
        "imports_a_verifier": Import.objects.filter(etat=Import.Etat.A_VERIFIER).count(),
        "imports_en_erreur": Import.objects.filter(etat=Import.Etat.ERREUR).count(),
        "prochaines_setlists": prochaines,
        "alertes": alertes_setlists(aujourd_hui=aujourd_hui),
        "taches_en_erreur": Tache.objects.filter(etat=Tache.Etat.ERREUR).count(),
        "fichiers_manquants": Fichier.objects.filter(etat=Fichier.Etat.MANQUANT).count(),
        "fichiers_alteres": Fichier.objects.filter(etat=Fichier.Etat.ALTERE).count(),
        "tablettes": tablettes(),
        "sauvegarde": derniere_sauvegarde(),
        "dernieres_oeuvres": list(Oeuvre.objets_actifs.order_by("-id")[:5]),
        "alerte_disque": _alerte_disque(),
    }


def _alerte_disque():
    """Disque du NAS presque plein, mesuré en direct (SFI-05) : None s'il reste de la place."""
    from exploitation.outils import alerte_disque

    return alerte_disque()


def _nb_ensembles():
    from bibliotheque.models import Ensemble

    return Ensemble.objets_actifs.filter(archive=False).count()
