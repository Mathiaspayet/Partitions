"""
Recette de la reconnaissance (architecture §13) : compare une proposition (§5.2) à la vérité d'un
fichier du jeu d'essai et compte les parties justes.

Utilisé par le test de recette (importation/tests/test_recette_decoupage.py) et par la commande
`python manage.py evaluer_import <dossier> <verite>`.
"""
import json
import os
from pathlib import Path

from django.conf import settings

from .etiquettes import normaliser_pupitre

SEUIL_CONFIANCE = 0.9  # seuil_validation_masse par défaut (§13, calibration)


def dossier_jeu_essai():
    """Dossier du jeu d'essai : $PARTITIONS_JEU_ESSAI, sinon jeu-essai/ à côté de serveur/ ; None s'il manque."""
    chemin = os.environ.get("PARTITIONS_JEU_ESSAI")
    candidats = [Path(chemin)] if chemin else [Path(settings.BASE_DIR).parent / "jeu-essai"]
    for candidat in candidats:
        if (candidat / "pdf").is_dir() and (candidat / "verite").is_dir():
            return candidat
    return None


def lire_verite(chemin):
    with open(chemin, encoding="utf-8") as fichier:
        return json.load(fichier)


def cle_segment(segment):
    """Ce qui doit être exactement juste : début, fin, instrument, transposition, pupitre (normalisé)."""
    return (segment["debut"], segment["fin"], segment.get("instrument") or None,
            segment.get("transposition") or "", normaliser_pupitre(segment.get("pupitre") or ""))


def comparer(proposition, verite):
    """
    Renvoie un bilan : {"attendues", "justes", "cles_justes", "erreurs" (liste de phrases),
    "segments" : [(confiance, juste)], "parties_sur_pages_interdites", "nb_oeuvres"}.
    """
    proposes = {}
    for segment in proposition["segments"]:
        proposes.setdefault(cle_segment(segment), segment)
    justes = 0
    cles_justes = 0
    erreurs = []
    for attendu in verite["segments"]:
        trouve = proposes.get(cle_segment(attendu))
        if trouve is not None:
            justes += 1
            if (trouve.get("cle") or "") == (attendu.get("cle") or ""):
                cles_justes += 1
        else:
            erreurs.append(
                f"pages {attendu['debut'] + 1}-{attendu['fin'] + 1} : attendu {attendu.get('instrument')} "
                f"{attendu.get('transposition')} {attendu.get('pupitre')!r} ({attendu.get('etiquette', '')})"
            )
    attendus = {cle_segment(s): s for s in verite["segments"]}
    bilan_segments = []
    for segment in proposition["segments"]:
        attendu = attendus.get(cle_segment(segment))
        juste = attendu is not None and attendu.get("type", "partie") == segment.get("type", "partie")
        bilan_segments.append((segment.get("confiance", 0.0), juste))
    interdites = {p["page"] for p in verite.get("pages_non_couvertes", [])}
    interdites |= {i for i, t in enumerate(verite.get("types_pages", [])) if t == "conducteur"}
    sur_interdites = [
        s for s in proposition["segments"]
        if s.get("type") == "partie" and any(s["debut"] <= p <= s["fin"] for p in interdites)
    ]
    return {
        "attendues": len(verite["segments"]),
        "justes": justes,
        "cles_justes": cles_justes,
        "erreurs": erreurs,
        "segments": bilan_segments,
        "parties_sur_pages_interdites": len(sur_interdites),
        "nb_oeuvres": len(proposition["oeuvres"]),
        "segments_par_oeuvre": [
            sum(1 for s in proposition["segments"] if s["oeuvre"] == o["cle"]) for o in proposition["oeuvres"]
        ],
    }


def calibration(bilans, seuil=SEUIL_CONFIANCE):
    """(segments de confiance ≥ seuil, dont justes) sur une liste de bilans."""
    retenus = [juste for bilan in bilans for confiance, juste in bilan["segments"] if confiance >= seuil]
    return len(retenus), sum(1 for juste in retenus if juste)


# ---------------------------------------------------------------------------------------------
# Évaluation de plusieurs fichiers
# ---------------------------------------------------------------------------------------------


def evaluer_fichier(chemin_pdf, chemin_verite, rotations=None):
    """
    Analyse, découpe et compare un fichier ; renvoie {"nom", "bilan", "duree_s", "nb_pages", "proposition"}.
    rotations : rotations attendues page par page (variantes scannées), pour les compter à part.
    """
    import time

    from .analyse import analyser
    from .decoupage import proposer

    verite = lire_verite(chemin_verite)
    debut = time.monotonic()
    analyse = analyser(str(chemin_pdf))
    duree = time.monotonic() - debut
    proposition = proposer(analyse, verite.get("fichier") or Path(chemin_pdf).name)
    bilan = comparer(proposition, verite)
    if rotations is not None:
        bilan["rotations_justes"] = sum(
            1 for page, attendue in zip(analyse["pages"], rotations, strict=False) if page["rotation"] == attendue
        )
        bilan["rotations_attendues"] = len(rotations)
    return {"nom": Path(chemin_pdf).name, "bilan": bilan, "duree_s": duree, "nb_pages": len(analyse["pages"]),
            "proposition": proposition}


def _evaluer_tache(tache):
    return evaluer_fichier(*tache)


def evaluer_plusieurs(taches, processus=1):
    """
    Évalue des tâches (chemin_pdf, chemin_verite, rotations) ; en parallèle si processus > 1
    (processus copiés par « fork », qui gardent la base de données du processus principal).
    """
    if processus <= 1 or len(taches) <= 1:
        return [_evaluer_tache(t) for t in taches]
    import multiprocessing

    contexte = multiprocessing.get_context("fork")
    with contexte.Pool(processus) as groupe:
        return groupe.map(_evaluer_tache, taches, chunksize=1)
