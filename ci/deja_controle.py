#!/usr/bin/env python3
"""
Ce qui reste à contrôler : un contrôle n'est refait que si ce qu'il vérifie a changé (architecture §11.5).

    python3 ci/deja_controle.py        (job « tri » de ci.yml, avec GH_TOKEN)

Deux groupes de contrôles, et pour chacun « oui » (à faire) ou « non » (déjà fait) :

- `tests` : serveur, site, noyau et essais de l'appli contre le vrai serveur, import dans l'image. Refaits dès
  qu'un fichier change, sauf la documentation.
- `appli` : tests de l'appli, captures et émulateurs, les plus longs. Refaits si l'appli peut avoir changé.

« non » demande une preuve pour chaque contrôle du groupe : la dernière fois qu'il a VRAIMENT tourné (sur
n'importe quelle branche, avec tous les fichiers du groupe exactement les mêmes qu'ici : git compare les
contenus), il a réussi, et c'était il y a moins de 14 jours. Un contrôle sauté ne prouve rien : on remonte à la
fois où il a tourné. ci/ et ci.yml sont dans les deux groupes : changer la façon de contrôler refait tout.

Dans le doute, on contrôle : API muette, commit introuvable, date illisible, bouton « Run workflow »,
« Re-run all jobs », tout donne « oui ». « Re-run failed jobs » reprend la réponse d'avant : la sortie `limite`
dit jusqu'à quand elle vaut, et le job « image » refuse de publier après. Ne sont jamais sautés, quoi qu'il arrive : la construction de l'APK, le
contrôle de sa signature, les tests qui comparent la documentation au code, et l'essai de l'image sur le faux NAS.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

# Au-delà, les outils que la CI télécharge (Tesseract, émulateurs…) ont pu changer : on refait tout.
AGE_MAXIMUM = timedelta(days=14)
# Une preuve qui expirerait pendant ce passage est refusée tout de suite, pas au moment de publier.
MARGE = timedelta(hours=6)
# La même liste que « paths-ignore » de ci.yml (test_deja_controle.py).
DOCUMENTATION = ("docs", "README.md", "CLAUDE.md")

ANDROID = "Appli Android (tests et APK)"


class Groupe(NamedTuple):
    nom: str
    fichiers: tuple[str, ...]
    # (nom affiché du job, nom de l'étape ; None : le job entier). test_deja_controle.py vérifie que ce sont
    # exactement les jobs et les étapes que ci.yml saute.
    controles: tuple[tuple[str, str | None], ...]


GROUPES = {
    "tests": Groupe(
        "serveur, site et essais contre le vrai serveur",
        (".", *(f":(exclude){chemin}" for chemin in DOCUMENTATION)),
        (
            ("Tests du serveur", "Tests (les tests lents de l'import tournent dans l'image, plus bas)"),
            ("Interface web (Playwright)", None),
            (ANDROID, "Tests du noyau, avec l'essai d'intégration contre le vrai serveur Django"),
            (ANDROID, "Essai de bout en bout de l'appli contre le vrai serveur Django et son worker"),
            ("Image Docker et essai sur un faux NAS", "Tests de l'import dans l'image (jeu d'essai, Tesseract de l'image)"),
        ),
    ),
    "appli": Groupe(
        "appli Android et émulateurs",
        # Ce que l'APK contient (android/, aide/, contrats/), ce que ses tests lisent ailleurs (la liste des
        # sujets d'aide du site), et la façon de contrôler.
        ("android", "aide", "contrats", "serveur/web/aide.py", "ci", ".github/workflows/ci.yml"),
        (
            (ANDROID, "Tests de l'appli et captures Roborazzi"),
            (ANDROID, "Le schéma de la base de la tablette n'a pas changé pendant la construction"),
            ("Appli Android sur émulateur (Android 9)", None),
            ("Appli Android sur émulateur (Android 14)", None),
            ("Appli publiée sur émulateur (Android 9)", None),
            ("Appli publiée sur émulateur (Android 14)", None),
        ),
    ),
}


class Doute(Exception):
    """GitHub n'a pas répondu, ou pas comme prévu : on contrôle."""


def lire_date(texte: str) -> datetime:
    return datetime.fromisoformat(texte.replace("Z", "+00:00"))


def demander(chemin: str) -> dict:
    """Une réponse de l'API de GitHub (gh est installé sur les machines de la CI)."""
    commande = ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/{chemin}"]
    try:
        return json.loads(subprocess.run(commande, capture_output=True, text=True, check=True, timeout=60).stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as erreur:
        raise Doute(f"GitHub n'a pas répondu ({type(erreur).__name__})") from erreur


def passages_recents(maintenant: datetime) -> list[dict]:
    """
    Les autres passages qui ont pu contrôler quelque chose depuis 14 jours. Même en cours ou relancés : un de
    leurs contrôles a pu échouer déjà.
    """
    recus = demander("workflows/ci.yml/runs?per_page=100")["workflow_runs"]
    return [
        {"id": int(p["id"]), "numero": int(p["run_number"]), "commit": p["head_sha"]}
        for p in recus
        if str(p["id"]) != os.environ["GITHUB_RUN_ID"] and maintenant - lire_date(p["updated_at"]) <= AGE_MAXIMUM
    ]


def jobs_du_passage(numero: int) -> list[dict]:
    """Ses jobs terminés, toutes tentatives comprises (« filter=all ») : une relance ne cache pas un échec."""
    recus = demander(f"runs/{numero}/jobs?per_page=100&filter=all")
    if recus["total_count"] != len(recus["jobs"]):
        raise Doute("liste de jobs incomplète")
    return [job for job in recus["jobs"] if job["status"] == "completed"]


def memes_fichiers(commit: str, chemins: tuple[str, ...]) -> bool:
    """Vrai seulement si git affirme que ces fichiers sont identiques (0) ; différence (1) ou erreur (128) : faux."""
    if len(commit) != 40 or set(commit) - set("0123456789abcdef"):
        return False
    commande = ["git", "diff", "--quiet", "--no-ext-diff", "--no-textconv", "--no-renames", commit, "HEAD", "--", *chemins]
    return subprocess.run(commande, capture_output=True, check=False).returncode == 0


class Execution(NamedTuple):
    """Un contrôle qui a vraiment tourné. L'ordre des champs compte : à la même heure, l'échec l'emporte."""

    fin: datetime
    rate: bool
    numero: int


def executions(controle: tuple[str, str | None], passages: list[dict]) -> list[Execution]:
    nom_job, nom_etape = controle
    trouvees = []
    for passage in passages:
        for job in (j for j in passage["jobs"] if j["name"] == nom_job):
            if not job["steps"] and job["conclusion"] in ("skipped", "cancelled"):
                continue  # sauté, ou annulé avant d'avoir commencé
            for fait in [job] if nom_etape is None else [e for e in job["steps"] if e["name"] == nom_etape]:
                if fait["conclusion"] != "skipped":
                    # Interrompu en route (« cancelled », ou un délai dépassé) : pas réussi non plus.
                    trouvees.append(Execution(lire_date(job["completed_at"]), fait["conclusion"] != "success", passage["numero"]))
    return trouvees


def chercher_preuve(groupe: Groupe, passages: list[dict], maintenant: datetime) -> list[Execution] | None:
    """La dernière exécution de chaque contrôle du groupe, si toutes ont réussi et sont récentes ; sinon None."""
    memes = [p for p in passages if memes_fichiers(p["commit"], groupe.fichiers)]
    for passage in memes:
        if "jobs" not in passage:
            passage["jobs"] = jobs_du_passage(passage["id"])
    dernieres = [max(executions(controle, memes), default=None) for controle in groupe.controles]
    if all(d and not d.rate and maintenant - d.fin <= AGE_MAXIMUM - MARGE for d in dernieres):
        return dernieres
    return None


def trier() -> dict[str, list[Execution] | None]:
    """Pour chaque groupe, les exécutions qui prouvent qu'il est déjà contrôlé, ou None."""
    tout_refaire = dict.fromkeys(GROUPES)
    if os.environ.get("GITHUB_EVENT_NAME") != "push" or os.environ.get("GITHUB_RUN_ATTEMPT") != "1":
        print("Lancement demandé à la main (« Run workflow » ou « Re-run all jobs ») : tout est contrôlé.")
        return tout_refaire
    try:
        maintenant = datetime.now(timezone.utc)
        passages = passages_recents(maintenant)
        return {cle: chercher_preuve(groupe, passages, maintenant) for cle, groupe in GROUPES.items()}
    except (Doute, KeyError, TypeError, ValueError, AttributeError) as erreur:
        print(f"::warning::Passages précédents illisibles ({type(erreur).__name__} : {erreur}) : tout est contrôlé.")
        return tout_refaire


def main() -> int:
    preuves = trier()
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as sortie:
        for cle, preuve in preuves.items():
            sortie.write(f"{cle}={'non' if preuve else 'oui'}\n")
            if preuve:
                numeros = ", ".join(f"n° {n}" for n in sorted({e.numero for e in preuve}))
                print(f"::notice::Déjà contrôlé ({GROUPES[cle].nom}) : mêmes fichiers, tout a réussi (passage {numeros}).")
            else:
                print(f"::notice::À contrôler : {GROUPES[cle].nom}.")
        fins = [e.fin for preuve in preuves.values() if preuve for e in preuve]
        sortie.write(f"limite={int((min(fins) + AGE_MAXIMUM).timestamp()) if fins else ''}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
