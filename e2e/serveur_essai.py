"""
Serveur d'essai des tests de bout en bout (Playwright) : une installation jetable, port 8623.

1. Crée un dossier temporaire (données, bibliothèque, sauvegardes) : rien n'est écrit dans le dépôt
   ni dans une vraie installation.
2. migrate, données de démonstration (donnees_demo --forcer), puis chaque script « *_donnees.py »
   de ce dossier, par ordre alphabétique (lecteur_donnees.py : données du lecteur web). Chaque
   module ajoute ses données d'essai dans son propre script, sans toucher à celui-ci.
3. Lance « runserver » (sans rechargement) et attend ; à l'arrêt, le dossier temporaire est retiré.

Usage : python e2e/serveur_essai.py [port]   (Python du serveur : celui qui lance ce script)
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
SERVEUR = ICI.parent / "serveur"


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("PARTITIONS_PORT_ESSAI", "8623")
    dossier = Path(tempfile.mkdtemp(prefix="partitions-e2e-"))
    env = dict(os.environ)
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings",
            "DJANGO_SECRET_KEY": "cle-de-test-e2e-sans-valeur-0123456789abcdef",
            "PARTITIONS_DONNEES": str(dossier / "donnees"),
            "PARTITIONS_BIBLIOTHEQUE": str(dossier / "bibliotheque"),
            "PARTITIONS_SAUVEGARDES": str(dossier / "sauvegardes"),
            "PARTITIONS_DEBUG": "0",
            "PYTHONUNBUFFERED": "1",
        }
    )
    for nom in ("donnees", "bibliotheque", "sauvegardes"):
        (dossier / nom).mkdir()
    python = sys.executable
    processus = None

    def arreter(*_arguments):
        if processus and processus.poll() is None:
            processus.terminate()

    signal.signal(signal.SIGTERM, arreter)
    signal.signal(signal.SIGINT, arreter)
    try:
        commandes = [
            [python, "manage.py", "migrate", "--noinput", "-v", "0"],
            [python, "manage.py", "donnees_demo", "--forcer"],
        ]
        commandes += [[python, str(script)] for script in sorted(ICI.glob("*_donnees.py"))]
        for commande in commandes:
            subprocess.run(commande, cwd=SERVEUR, env=env, check=True)
        processus = subprocess.Popen(
            [python, "manage.py", "runserver", f"127.0.0.1:{port}", "--noreload"], cwd=SERVEUR, env=env
        )
        code = processus.wait()
    finally:
        # Dossier temporaire de l'essai (liste fermée des suppressions : fichiers temporaires).
        shutil.rmtree(dossier, ignore_errors=True)
    sys.exit(code if code and code > 0 else 0)


if __name__ == "__main__":
    main()
