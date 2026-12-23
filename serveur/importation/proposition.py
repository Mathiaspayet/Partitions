"""
Rapprochement d'une proposition d'import avec la bibliothèque (architecture §5.2).

- candidats_oeuvre : les œuvres connues qui ressemblent au titre (et au compositeur) lus, avec un
  score de 0 à 1, pour la liste « candidats » ;
- oeuvre_existante : l'œuvre connue à compléter quand la ressemblance est quasi certaine ;
- arrangeur_compatible : faux quand l'arrangeur lu ne ressemble pas à celui de l'œuvre connue (un
  autre arrangement du même morceau n'est jamais rattaché tout seul) ;
- partie_remplacee : la partie existante dont un segment serait la nouvelle version (même œuvre,
  même instrument, même transposition, même pupitre, même type ; sans pupitre, et si le segment a son propre
  libellé, même libellé aussi).

Les œuvres connues peuvent être des objets Oeuvre (queryset ou liste) ou des dictionnaires
{"uuid", "titre", "compositeur", "arrangeur"[, "sous_titre"]} (c'est ce que passe services.py).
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


def _champ(oeuvre, nom):
    """Champ d'une œuvre connue, objet Oeuvre ou dictionnaire ("" s'il manque)."""
    if isinstance(oeuvre, dict):
        valeur = oeuvre.get(nom)
    else:
        valeur = getattr(oeuvre, nom, None)
    return "" if valeur is None else valeur


def score_oeuvre(titre, compositeur, oeuvre):
    """Score de 0 à 1 entre un titre (et compositeur) lus et une œuvre connue."""
    titre_connu = _champ(oeuvre, "titre")
    score_titre = _ressemblance(titre, titre_connu)
    sous_titre = _champ(oeuvre, "sous_titre")
    if sous_titre:
        score_titre = max(score_titre, _ressemblance(titre, f"{titre_connu} {sous_titre}"))
    score_compositeur = _ressemblance_noms(compositeur, _champ(oeuvre, "compositeur"))
    if score_compositeur is None:
        return round(score_titre, 3)
    return round(0.8 * score_titre + 0.2 * score_compositeur, 3)


def candidats_oeuvre(titre, compositeur, oeuvres_connues, limite=NB_CANDIDATS):
    """
    Œuvres connues qui ressemblent au titre lu, de la plus proche à la moins proche :
    [{"uuid", "titre", "compositeur", "score"}]. oeuvres_connues : queryset ou liste d'Oeuvre, ou liste
    de dictionnaires (None = aucune).
    """
    if not titre or oeuvres_connues is None:
        return []
    candidats = []
    for oeuvre in oeuvres_connues:
        if _champ(oeuvre, "supprime") or not _champ(oeuvre, "uuid"):
            continue
        score = score_oeuvre(titre, compositeur, oeuvre)
        if score >= SCORE_MIN_CANDIDAT:
            candidats.append({"uuid": str(_champ(oeuvre, "uuid")), "titre": _champ(oeuvre, "titre"),
                              "compositeur": _champ(oeuvre, "compositeur"), "score": score})
    candidats.sort(key=lambda c: (-c["score"], normaliser(c["titre"])))
    return candidats[:limite]


def oeuvre_existante(candidats):
    """uuid de l'œuvre à compléter si le meilleur candidat est quasi certain et sans rival proche, sinon None."""
    if not candidats or candidats[0]["score"] < SCORE_EXISTANTE:
        return None
    if len(candidats) > 1 and candidats[1]["score"] > candidats[0]["score"] - 0.05:
        return None  # deux œuvres presque pareilles : la personne choisit
    return candidats[0]["uuid"]


SCORE_MEME_ARRANGEUR = 0.8


def arrangeur_compatible(arrangeur_lu, oeuvre_uuid, oeuvres_connues):
    """
    Vrai si l'œuvre connue « oeuvre_uuid » peut être rattachée sans demander : aucun arrangeur n'a été
    lu, ou il ressemble à celui de l'œuvre connue. Un arrangeur lu différent (ou absent de l'œuvre
    connue) peut être un autre arrangement du même morceau (« Africa » pour l'harmonie et pour le big
    band) : l'œuvre reste alors un simple candidat, et la personne choisit (I8).
    """
    if not normaliser(arrangeur_lu or ""):
        return True
    for oeuvre in oeuvres_connues or ():
        if str(_champ(oeuvre, "uuid")) == str(oeuvre_uuid):
            ressemblance = _ressemblance_noms(arrangeur_lu, _champ(oeuvre, "arrangeur"))
            return ressemblance is not None and ressemblance >= SCORE_MEME_ARRANGEUR
    return False


def partie_remplacee(oeuvre_uuid, segment):
    """
    uuid de la partie existante dont ce segment serait la nouvelle version, ou None : il faut qu'une seule
    partie de l'œuvre soit la même (parties_pareilles).
    """
    if not oeuvre_uuid or segment.get("ecarte"):
        return None
    trouvees = parties_pareilles(oeuvre_uuid, segment)
    return trouvees[0] if len(trouvees) == 1 else None


def parties_pareilles(oeuvre_uuid, segment):
    """
    uuid des parties actives (non remplacées) de l'œuvre de même type, instrument, transposition et pupitre que
    ce segment. Une autre clé en fait une autre partie (meme_cle). S'il n'a pas de pupitre mais son propre
    libellé, elles doivent aussi porter ce nom (porte_ce_nom).
    """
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
    return [
        str(partie.uuid) for partie in parties.select_related("instrument")
        if meme_cle(segment, partie.cle) and porte_ce_nom(segment, partie.libelle_affiche)
    ]  # fmt: skip


def meme_cle(segment, cle):
    """
    Faux si les deux clés sont connues et différentes : l'euphonium ou le trombone en clé de sol et en clé de fa
    sont deux parties que l'éditeur donne ensemble, pas deux versions. Une clé inconnue ne distingue rien.
    """
    return not segment.get("cle") or not cle or segment["cle"] == cle


def porte_ce_nom(segment, libelle):
    """
    Le libellé ne distingue deux parties par ailleurs pareilles que si aucun pupitre ne le fait : « Percussions
    (cymbales) » et « Percussions (caisse claire) » sont deux parties, « 1re clarinette » et « Clarinette en Si♭ 1 »
    la même. Faux seulement si le segment, sans pupitre, a un autre nom à lui que « libelle » (ce qu'affiche une partie).
    """
    nom = normaliser(segment.get("libelle") or "")
    return bool(segment.get("pupitre")) or not nom or nom == normaliser(libelle)
