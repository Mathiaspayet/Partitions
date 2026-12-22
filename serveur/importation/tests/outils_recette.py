"""
Outils des tests de la reconnaissance : jeu d'essai, Tesseract, variantes scannées.

En CI (variable CI présente), un test qui a besoin de Tesseract ou du jeu d'essai échoue au lieu de
sauter (architecture §13).
"""
import hashlib
import importlib.util
import json
import os
import tempfile
from pathlib import Path

from importation import ocr, recette

EN_CI = bool(os.environ.get("CI"))
CACHE = Path(tempfile.gettempdir()) / "partitions-recette"


def exiger_jeu_essai(test):
    """Dossier du jeu d'essai, ou saut du test (échec en CI)."""
    dossier = recette.dossier_jeu_essai()
    if dossier is None:
        message = "Jeu d'essai introuvable (variable PARTITIONS_JEU_ESSAI ou dossier jeu-essai/)."
        if EN_CI:
            test.fail(message)
        test.skipTest(message)
    return dossier


def exiger_tesseract(test):
    """Saut du test si Tesseract manque (échec en CI)."""
    if not ocr.tesseract_disponible():
        message = "Tesseract n'est pas installé."
        if EN_CI:
            test.fail(message)
        test.skipTest(message)


def module_degrader(dossier):
    """jeu-essai/degrader.py (le jeu d'essai n'est pas un paquet Python du serveur)."""
    spec = importlib.util.spec_from_file_location("degrader_jeu_essai", Path(dossier) / "degrader.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def chemin_variante(dossier, nom, variante):
    """
    (chemin du PDF, rotations attendues) pour une variante : « vectoriel », « scan300 » ou
    « scan200_degrade ». Les variantes scannées sont calculées avec la graine fixe du jeu d'essai puis
    gardées dans un dossier temporaire (clé = contenu du PDF source + version du dégradeur).
    """
    source = Path(dossier) / "pdf" / f"{nom}.pdf"
    if variante == "vectoriel":
        return source, None
    degrader = module_degrader(dossier)
    octets = source.read_bytes()
    empreinte = hashlib.sha1(octets).hexdigest()[:12]
    CACHE.mkdir(parents=True, exist_ok=True)
    cible = CACHE / f"{nom}@{variante}-v{degrader.VERSION}-{empreinte}.pdf"
    rotations_cible = cible.with_suffix(".json")
    if not cible.exists() or not rotations_cible.exists():
        resultat, rotations = degrader.degrader(octets, variante, degrader.graine_de(nom, variante))
        # Écrit à côté puis lié sous son nom (jamais d'écrasement : un autre processus a pu le faire).
        temporaire = CACHE / f"{cible.name}.{os.getpid()}.partiel"
        temporaire.write_bytes(resultat)
        try:
            os.link(temporaire, cible)
        except FileExistsError:
            pass
        temporaire.unlink()
        rotations_temporaire = CACHE / f"{rotations_cible.name}.{os.getpid()}.partiel"
        rotations_temporaire.write_text(json.dumps(rotations), encoding="utf-8")
        try:
            os.link(rotations_temporaire, rotations_cible)
        except FileExistsError:
            pass
        rotations_temporaire.unlink()
    return cible, json.loads(rotations_cible.read_text(encoding="utf-8"))


def noms_jeu_essai(dossier):
    """Fichiers du jeu d'essai qui ont une vérité."""
    return sorted(p.stem for p in (Path(dossier) / "verite").glob("*.json") if (Path(dossier) / "pdf" / f"{p.stem}.pdf").exists())


def _evaluer(tache):
    dossier, nom, variante = tache
    chemin, rotations = chemin_variante(dossier, nom, variante)
    resultat = recette.evaluer_fichier(chemin, Path(dossier) / "verite" / f"{nom}.json", rotations)
    resultat["variante"] = variante
    resultat["nom"] = nom
    return resultat


def evaluer_jeu_essai(dossier, variantes, processus=None):
    """
    Évalue tous les fichiers du jeu d'essai pour les variantes demandées, en parallèle (un processus
    par cœur, au plus 4). Renvoie {variante: [résultats]}.
    """
    import multiprocessing

    taches = [(dossier, nom, variante) for variante in variantes for nom in noms_jeu_essai(dossier)]
    # Les gros fichiers d'abord : la durée totale dépend surtout d'eux.
    taches.sort(key=lambda t: -(Path(dossier) / "pdf" / f"{t[1]}.pdf").stat().st_size * (2 if t[2] != "vectoriel" else 1))
    processus = processus or max(1, min(4, os.cpu_count() or 1))
    if multiprocessing.current_process().daemon:
        processus = 1  # déjà dans un processus de « manage.py test --parallel » : pas de sous-processus
    if processus == 1:
        resultats = [_evaluer(t) for t in taches]
    else:
        with multiprocessing.get_context("fork").Pool(processus) as groupe:
            resultats = groupe.map(_evaluer, taches, chunksize=1)
    par_variante = {variante: [] for variante in variantes}
    for resultat in resultats:
        par_variante[resultat["variante"]].append(resultat)
    return par_variante
