"""
« Il me manque » (web:manquants, architecture §8.3 et W8) : la liste de numérisation.

Les œuvres du répertoire des formations où la personne a un pupitre, et
celles des setlists à venir, pour lesquelles aucune partie ne lui correspond (§7.2 dans le contexte
de la formation ou de la setlist). Un « je ne joue pas ce morceau » (tacet) n'est pas un manque.

C'est LA liste de numérisation : l'outil « manquants » de Claude (connecteur.lectures.manquants_de)
la reprend telle quelle et ne fait que la mettre en forme. Règles :
  - formations : celles où la personne a un pupitre et qu'elle voit (§4.7), sauf archivées ou à la corbeille ;
  - un morceau qu'elle a archivé pour elle dans une formation n'y compte plus, sauf s'il est dans une
    setlist à venir : un vrai manque ne se cache pas avant un concert ;
  - setlists à venir (date d'aujourd'hui ou plus tard) et sans date, comme lister_setlists ;
  - une setlist d'une formation ne concerne que ses membres (formation retenue ci-dessus) ; une
    setlist sans formation ne concerne que son propriétaire, ou tout le monde si elle n'en a pas.
"""
from django.db.models import F, Q
from django.utils import timezone

from bibliotheque import droits
from bibliotheque.models import Ensemble, MorceauArchive, Oeuvre, Pupitre, Repertoire, Setlist

from .correspondances import Correspondances


def oeuvres_manquantes(utilisateur, *, aujourd_hui=None):
    """
    Renvoie {"lignes": [...], "sans_pupitre": bool}. Chaque ligne : {"oeuvre", "raisons": [texte],
    "pupitres": [libellés des pupitres concernés], "date": prochaine date de setlist ou None,
    "ensembles": [Ensemble], "setlists": [Setlist], "pupitres_concernes": [Pupitre]}, triées par date
    de setlist (les plus proches d'abord), puis par titre.
    """
    aujourd_hui = aujourd_hui or timezone.localdate()
    regard = droits.Regard(utilisateur)
    pupitres = list(
        Pupitre.objets_actifs.filter(
            utilisateur=utilisateur, ensemble__in=regard.visibles(Ensemble).filter(supprime=False)
        ).select_related("ensemble", "instrument")
    )
    ensembles = {pupitre.ensemble_id: pupitre.ensemble for pupitre in pupitres if not pupitre.ensemble.archive}

    # (oeuvre, ensemble ou None, raison, date, setlist ou None)
    a_verifier = []
    archives = set(MorceauArchive.objets_actifs.filter(utilisateur=utilisateur).values_list("ensemble_id", "oeuvre_id"))
    repertoires = Repertoire.objets_actifs.filter(
        ensemble_id__in=list(ensembles), oeuvre__supprime=False
    ).select_related("oeuvre", "ensemble")
    for ligne in repertoires:
        if (ligne.ensemble_id, ligne.oeuvre_id) in archives:
            continue
        raison = f"Répertoire de « {ligne.ensemble.nom} »" + (" (à travailler)" if ligne.statut == Repertoire.Statut.A_TRAVAILLER else "")
        a_verifier.append((ligne.oeuvre, ligne.ensemble, raison, None, None))

    setlists = (
        Setlist.objets_actifs.filter(Q(date__gte=aujourd_hui) | Q(date__isnull=True))
        .select_related("ensemble")
        .order_by(F("date").asc(nulls_last=True), "titre")
    )
    uuids = set()
    retenues = []
    for setlist in setlists:
        if setlist.ensemble_id:
            if setlist.ensemble_id not in ensembles:
                continue  # formation où la personne ne joue pas (ou archivée, ou à la corbeille)
        elif setlist.proprietaire_id is not None and setlist.proprietaire_id != utilisateur.pk:
            continue  # setlist personnelle d'un autre compte
        retenues.append(setlist)
        uuids.update(e.get("oeuvre") for e in setlist.elements or [] if e.get("type") == "oeuvre" and e.get("oeuvre"))
    oeuvres = {str(o.uuid): o for o in regard.visibles(Oeuvre).filter(supprime=False, uuid__in=uuids)}
    for setlist in retenues:
        for element in setlist.elements or []:
            oeuvre = oeuvres.get(element.get("oeuvre")) if element.get("type") == "oeuvre" else None
            if oeuvre is not None:
                quand = f"du {setlist.date:%d/%m/%Y}" if setlist.date else "(sans date)"
                a_verifier.append((oeuvre, setlist.ensemble, f"Setlist « {setlist.titre} » {quand}", setlist.date, setlist))

    correspondances = Correspondances({oeuvre for oeuvre, *_reste in a_verifier})
    lignes = {}
    for oeuvre, ensemble, raison, date, setlist in a_verifier:
        if correspondances.partie(utilisateur, oeuvre, ensemble) is not None:
            continue
        ligne = lignes.setdefault(
            oeuvre.pk,
            {"oeuvre": oeuvre, "raisons": [], "pupitres": [], "date": None, "ensembles": [], "setlists": [], "pupitres_concernes": []},
        )
        if raison not in ligne["raisons"]:
            ligne["raisons"].append(raison)
        if ensemble is not None and ensemble not in ligne["ensembles"]:
            ligne["ensembles"].append(ensemble)
        if setlist is not None and setlist not in ligne["setlists"]:
            ligne["setlists"].append(setlist)
        concernes = [p for p in pupitres if (p.ensemble_id == ensemble.pk if ensemble is not None else p.ensemble_id in ensembles)]
        for pupitre in concernes:
            if pupitre not in ligne["pupitres_concernes"]:
                ligne["pupitres_concernes"].append(pupitre)
                ligne["pupitres"].append(str(pupitre))
        if date is not None and (ligne["date"] is None or date < ligne["date"]):
            ligne["date"] = date

    resultat = sorted(
        lignes.values(),
        key=lambda ligne: (ligne["date"] is None, ligne["date"] or aujourd_hui, ligne["oeuvre"].titre_tri),
    )
    return {"lignes": resultat, "sans_pupitre": not pupitres}
