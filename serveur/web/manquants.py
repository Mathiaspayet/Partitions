"""
« Il me manque » (web:manquants, architecture §8.3 et W8) : la liste de numérisation.

Les œuvres du répertoire (actuel ou à travailler) des formations où la personne a un pupitre, et
celles des setlists à venir, pour lesquelles aucune partie ne lui correspond (§7.2 dans le contexte
de la formation ou de la setlist). Un « je ne joue pas ce morceau » (tacet) n'est pas un manque.
"""
from django.utils import timezone

from bibliotheque.models import Oeuvre, Pupitre, Repertoire, Setlist

from .correspondances import Correspondances

STATUTS_SUIVIS = (Repertoire.Statut.ACTUEL, Repertoire.Statut.A_TRAVAILLER)


def oeuvres_manquantes(utilisateur, *, aujourd_hui=None):
    """
    Renvoie {"lignes": [...], "sans_pupitre": bool}. Chaque ligne : {"oeuvre", "raisons": [texte],
    "pupitres": [libellés des pupitres concernés], "date": prochaine date de setlist ou None}, triées
    par date de setlist (les plus proches d'abord), puis par titre.
    """
    aujourd_hui = aujourd_hui or timezone.localdate()
    pupitres = list(
        Pupitre.objets_actifs.filter(utilisateur=utilisateur, ensemble__supprime=False).select_related("ensemble", "instrument")
    )
    ensembles = {pupitre.ensemble_id: pupitre.ensemble for pupitre in pupitres if not pupitre.ensemble.archive}
    pupitres_par_ensemble = {}
    for pupitre in pupitres:
        pupitres_par_ensemble.setdefault(pupitre.ensemble_id, []).append(str(pupitre))

    # (oeuvre, ensemble ou None, raison, date)
    a_verifier = []
    repertoires = Repertoire.objets_actifs.filter(
        ensemble_id__in=list(ensembles), statut__in=STATUTS_SUIVIS, oeuvre__supprime=False
    ).select_related("oeuvre", "ensemble")
    for ligne in repertoires:
        raison = f"Répertoire de « {ligne.ensemble.nom} »" + (" (à travailler)" if ligne.statut == Repertoire.Statut.A_TRAVAILLER else "")
        a_verifier.append((ligne.oeuvre, ligne.ensemble, raison, None))

    setlists = Setlist.objets_actifs.filter(date__gte=aujourd_hui).select_related("ensemble").order_by("date")
    uuids = set()
    retenues = []
    for setlist in setlists:
        if setlist.ensemble_id and setlist.ensemble_id not in ensembles:
            continue  # formation où la personne ne joue pas
        retenues.append(setlist)
        uuids.update(e.get("oeuvre") for e in setlist.elements or [] if e.get("type") == "oeuvre" and e.get("oeuvre"))
    oeuvres = {str(o.uuid): o for o in Oeuvre.objets_actifs.filter(uuid__in=uuids)}
    for setlist in retenues:
        for element in setlist.elements or []:
            oeuvre = oeuvres.get(element.get("oeuvre")) if element.get("type") == "oeuvre" else None
            if oeuvre is not None:
                quand = setlist.date.strftime("%d/%m/%Y")
                a_verifier.append((oeuvre, setlist.ensemble, f"Setlist « {setlist.titre} » du {quand}", setlist.date))

    correspondances = Correspondances({oeuvre for oeuvre, _e, _r, _d in a_verifier})
    lignes = {}
    for oeuvre, ensemble, raison, date in a_verifier:
        if correspondances.partie(utilisateur, oeuvre, ensemble) is not None:
            continue
        ligne = lignes.setdefault(oeuvre.pk, {"oeuvre": oeuvre, "raisons": [], "pupitres": [], "date": None})
        if raison not in ligne["raisons"]:
            ligne["raisons"].append(raison)
        concernes = pupitres_par_ensemble.get(ensemble.pk, []) if ensemble is not None else [str(p) for p in pupitres]
        for libelle in concernes:
            if libelle not in ligne["pupitres"]:
                ligne["pupitres"].append(libelle)
        if date is not None and (ligne["date"] is None or date < ligne["date"]):
            ligne["date"] = date

    resultat = sorted(
        lignes.values(),
        key=lambda ligne: (ligne["date"] is None, ligne["date"] or aujourd_hui, ligne["oeuvre"].titre_tri),
    )
    return {"lignes": resultat, "sans_pupitre": not pupitres}
