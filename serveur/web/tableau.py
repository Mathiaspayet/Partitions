"""
Tableau de bord (web:accueil, architecture §8.3 et W1) : ce qu'il faut savoir en arrivant.

- imports à vérifier, prochaines setlists, alertes (« Concert de samedi : pas de partie pour
  Camille sur 2 morceaux », pendant les 7 jours qui précèdent la date) ;
- tâches en erreur, fichiers altérés ou manquants, tablettes, dernière sauvegarde.
"""
import datetime

from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from bibliotheque import droits
from bibliotheque.models import Ensemble, Fichier, Oeuvre, Partie, Pupitre, Reglage, Setlist, Tache

from .correspondances import Correspondances
from .setlists_etat import comptes_concernes, etat_setlist, oeuvres_des_elements, se_lit, setlists_a_venir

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


def alertes_setlists(*, pour=None, aujourd_hui=None):
    """
    Pour chaque setlist des 7 prochains jours que voit « pour » (compte ou Regard ; None : toutes) : les
    comptes concernés à qui il manque une partie. Quelqu'un qui n'y joue pas n'est jamais cité.
    Renvoie [{"setlist", "compte", "nombre", "texte", "adresse"}].
    """
    aujourd_hui = aujourd_hui or timezone.localdate()
    regard = None if pour is None else droits.regard_de(pour)
    setlists = list(setlists_a_venir(JOURS_ALERTE, pour=regard, aujourd_hui=aujourd_hui))
    if not setlists:
        return []
    oeuvres = {}
    for setlist in setlists:
        oeuvres.update(oeuvres_des_elements(setlist.elements or []))
    correspondances = Correspondances(oeuvres.values())
    alertes = []
    for setlist in setlists:
        concernes = {compte.pk for compte in comptes_concernes(setlist)}
        etat = etat_setlist(setlist, pour=regard, correspondances=correspondances, avec_tablettes=False)
        for bilan in etat["comptes"]:
            if bilan["compte"].pk not in concernes:
                continue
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

    aujourd_hui = timezone.localdate()
    prochaines = list(setlists_a_venir(aujourd_hui=aujourd_hui).select_related("proprietaire__profil")[:4])
    for setlist in prochaines:
        setlist.jour = jour_texte(setlist.date, aujourd_hui)
        setlist.nb_morceaux = sum(1 for e in setlist.elements or [] if e.get("type") in ("oeuvre", "fichier"))
    return {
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
        "comptes_a_verifier": bool(Reglage.lire(Reglage.COMPTES_A_VERIFIER)),
    }


def donnees_accueil_jeu(utilisateur):
    """
    L'accueil court du mode jeu : mes setlists à venir, ce qu'il me manque pour elles, et mes formations. Un
    administrateur y trouve ce qu'il joue, pas ce que font les autres : les setlists de ses tablettes, et les
    formations où il a un pupitre ou qu'il a créées (toutes, s'il n'en a aucune).
    """
    aujourd_hui = timezone.localdate()
    regard = droits.Regard(utilisateur, tablette=True)
    prochaines = list(setlists_a_venir(pour=regard, aujourd_hui=aujourd_hui)[:6])
    for setlist in prochaines:
        setlist.jour = jour_texte(setlist.date, aujourd_hui)
        setlist.nb_morceaux = sum(1 for e in setlist.elements or [] if e.get("type") in ("oeuvre", "fichier"))
        setlist.se_lit = se_lit(setlist)
    pupitres = {}
    for pupitre in Pupitre.objets_actifs.filter(utilisateur=utilisateur).select_related("instrument"):
        pupitres.setdefault(pupitre.ensemble_id, []).append(str(pupitre))
    formations = list(regard.visibles(Ensemble).filter(supprime=False, archive=False).order_by("nom"))
    for ensemble in formations:
        ensemble.mes_pupitres = pupitres.get(ensemble.pk, [])
    if regard.administrateur:
        formations = [e for e in formations if e.mes_pupitres or e.cree_par_id == utilisateur.pk] or formations
    formations.sort(key=lambda ensemble: not ensemble.mes_pupitres)  # celles où je joue d'abord
    return {
        "prochaines_setlists": prochaines,
        "alertes": [
            alerte for alerte in alertes_setlists(pour=regard, aujourd_hui=aujourd_hui) if alerte["compte"].pk == utilisateur.pk
        ],
        "formations": formations,
    }  # fmt: skip


def _alerte_disque():
    """Disque du NAS presque plein, mesuré en direct (SFI-05) : None s'il reste de la place."""
    from exploitation.outils import alerte_disque

    return alerte_disque()


def _nb_ensembles():
    from bibliotheque.models import Ensemble

    return Ensemble.objets_actifs.filter(archive=False).count()
