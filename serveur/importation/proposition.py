"""
Rapprochement d'une proposition d'import avec la bibliothèque (architecture §5.2).

- candidats_oeuvre : les œuvres connues qui ressemblent au titre (et au compositeur) lus, avec un
  score de 0 à 1, pour la liste « candidats » ;
- oeuvre_existante : l'œuvre connue à compléter quand la ressemblance est quasi certaine ;
- partie_remplacee : la partie existante dont un segment serait la nouvelle version (même œuvre,
  même instrument, même transposition, même pupitre, même type).

Ces fonctions ne font que lire la base : rien n'est créé ni modifié ici.
"""
from rapidfuzz import fuzz

from bibliotheque.normalisation import normaliser

SCORE_MIN_CANDIDAT = 0.6
SCORE_EXISTANTE = 0.93
NB_CANDIDATS = 5


def _ressemblance(a, b):
    """Ressemblance de deux textes, de 0 à 1, sans tenir compte de la casse, des accents ni de l'ordre des mots."""
    a, b = normaliser(a or ""), normaliser(b or "")
    if not a or not b:
        return 0.0
    return max(fuzz.ratio(a, b), fuzz.token_sort_ratio(a, b)) / 100


def _ressemblance_noms(a, b):
    """Compositeurs : « Ganne » ressemble à « Louis Ganne » (nom de famille seul)."""
    a, b = normaliser(a or ""), normaliser(b or "")
    if not a or not b:
        return None
    return max(fuzz.token_set_ratio(a, b), fuzz.ratio(a, b)) / 100


def score_oeuvre(titre, compositeur, oeuvre):
    """Score de 0 à 1 entre un titre (et compositeur) lus et une œuvre connue."""
    score_titre = _ressemblance(titre, oeuvre.titre)
    if oeuvre.sous_titre:
        score_titre = max(score_titre, _ressemblance(titre, f"{oeuvre.titre} {oeuvre.sous_titre}"))
    score_compositeur = _ressemblance_noms(compositeur, oeuvre.compositeur)
    if score_compositeur is None:
        return round(score_titre, 3)
    return round(0.8 * score_titre + 0.2 * score_compositeur, 3)


def candidats_oeuvre(titre, compositeur, oeuvres_connues, limite=NB_CANDIDATS):
    """
    Œuvres connues qui ressemblent au titre lu, de la plus proche à la moins proche :
    [{"uuid", "titre", "compositeur", "score"}]. oeuvres_connues : queryset ou liste d'Oeuvre (None = aucune).
    """
    if not titre or oeuvres_connues is None:
        return []
    candidats = []
    for oeuvre in oeuvres_connues:
        if getattr(oeuvre, "supprime", False):
            continue
        score = score_oeuvre(titre, compositeur, oeuvre)
        if score >= SCORE_MIN_CANDIDAT:
            candidats.append({"uuid": str(oeuvre.uuid), "titre": oeuvre.titre, "compositeur": oeuvre.compositeur,
                              "score": score})
    candidats.sort(key=lambda c: (-c["score"], normaliser(c["titre"])))
    return candidats[:limite]


def oeuvre_existante(candidats):
    """uuid de l'œuvre à compléter si le meilleur candidat est quasi certain et sans rival proche, sinon None."""
    if not candidats or candidats[0]["score"] < SCORE_EXISTANTE:
        return None
    if len(candidats) > 1 and candidats[1]["score"] > candidats[0]["score"] - 0.05:
        return None  # deux œuvres presque pareilles : la personne choisit
    return candidats[0]["uuid"]


def partie_remplacee(oeuvre_uuid, segment):
    """
    uuid de la partie existante dont ce segment serait la nouvelle version, ou None.
    Il faut exactement une partie active (non remplacée) de même type, instrument, transposition et pupitre.
    """
    if not oeuvre_uuid or segment.get("ecarte"):
        return None
    from bibliotheque.models import Partie

    parties = Partie.objets_actifs.filter(
        oeuvre__uuid=oeuvre_uuid,
        type=segment.get("type") or "partie",
        transposition=segment.get("transposition") or "",
        pupitre=segment.get("pupitre") or "",
        remplacee_par__isnull=True,
    )
    if segment.get("instrument"):
        parties = parties.filter(instrument__nom=segment["instrument"])
    else:
        parties = parties.filter(instrument__isnull=True)
    trouvees = list(parties.values_list("uuid", flat=True)[:2])
    return str(trouvees[0]) if len(trouvees) == 1 else None
