"""
Serveur d'essai des tests de bout en bout (Playwright) : une installation jetable.

Lancé par playwright.config.js (un seul serveur pour tous les fichiers *.spec.js) :

1. crée un dossier temporaire (données, bibliothèque, sauvegardes) : rien n'est écrit dans le dépôt,
   dans serveur/.local ni dans une vraie installation ;
2. migrate, données de démonstration (donnees_demo --forcer), puis chaque script « *_donnees.py »
   de ce dossier, par ordre alphabétique (lecteur_donnees.py : données du lecteur web). Chaque
   module ajoute ses données d'essai dans son propre script, sans toucher à celui-ci ;
3. démarre le serveur web (runserver sans rechargement) et le worker, qui fabrique les livrets ;
4. à l'arrêt (SIGTERM envoyé par Playwright), arrête ses deux programmes et retire le dossier
   temporaire, sauf avec E2E_GARDER=1 (pour lire la base et les journaux après un échec).

Usage : python e2e/serveur_essai.py [port]   (Python du serveur : celui qui lance ce script)
Les journaux du serveur web et du worker vont dans <dossier temporaire>/web.log et worker.log ;
avec E2E_JOURNAL=1 (ou en CI), ils sont aussi recopiés à l'écran.
"""
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
SERVEUR = ICI.parent / "serveur"


def port_libre():
    """Un port que le système dit libre, pour le serveur interne du worker (jamais exposé)."""
    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        return prise.getsockname()[1]


def fin_du_journal(chemin, lignes=30):
    try:
        return "\n".join(chemin.read_text(encoding="utf-8", errors="replace").splitlines()[-lignes:])
    except OSError:
        return ""


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("E2E_PORT", "8622")
    dossier = Path(tempfile.mkdtemp(prefix="partitions-e2e-"))
    env = dict(os.environ)
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings",
            "DJANGO_SECRET_KEY": "cle-de-test-e2e-sans-valeur-0123456789abcdef",
            "PARTITIONS_DONNEES": str(dossier / "donnees"),
            "PARTITIONS_BIBLIOTHEQUE": str(dossier / "bibliotheque"),
            "PARTITIONS_SAUVEGARDES": str(dossier / "sauvegardes"),
            # Adresses d'exemple : celle de l'extérieur (https) et celle de la maison, longues comme les vraies.
            "PARTITIONS_ADRESSES": "https://partitions.un-domaine-assez-long.exemple.fr,http://192.168.100.200:8050",
            "PARTITIONS_DEBUG": "0",
            "PYTHONUNBUFFERED": "1",
        }
    )
    for nom in ("donnees", "bibliotheque", "sauvegardes"):
        (dossier / nom).mkdir()
    python = sys.executable
    afficher = bool(env.get("CI") or env.get("E2E_JOURNAL"))
    programmes = {}
    arret = {"demande": False}

    def arreter(*_arguments):
        arret["demande"] = True

    signal.signal(signal.SIGTERM, arreter)
    signal.signal(signal.SIGINT, arreter)
    code = 0
    try:
        commandes = [
            [python, "manage.py", "migrate", "--noinput", "-v", "0"],
            [python, "manage.py", "donnees_demo", "--forcer"],
        ]
        commandes += [[python, str(script)] for script in sorted(ICI.glob("*_donnees.py"))]
        for commande in commandes:
            subprocess.run(commande, cwd=SERVEUR, env=env, check=True)
        lancements = {
            "web": [python, "manage.py", "runserver", f"127.0.0.1:{port}", "--noreload"],
            "worker": [python, "manage.py", "worker", "--port-interne", str(env.get("E2E_PORT_INTERNE") or port_libre())],
        }
        for nom, commande in lancements.items():
            journal = open(dossier / f"{nom}.log", "ab")  # noqa: SIM115 (fermé avec le programme)
            sortie = None if afficher else journal
            programmes[nom] = subprocess.Popen(commande, cwd=SERVEUR, env=env, stdout=sortie, stderr=sortie)
        print(f"Serveur d'essai sur http://127.0.0.1:{port}/ (dossier {dossier})", file=sys.stderr)
        # Attente : jusqu'au signal d'arrêt, ou jusqu'à ce qu'un des deux programmes s'arrête seul.
        while not arret["demande"]:
            for nom, programme in programmes.items():
                if programme.poll() is not None:
                    print(
                        f"Le programme « {nom} » s'est arrêté ({programme.returncode}) :\n"
                        f"{fin_du_journal(dossier / f'{nom}.log')}",
                        file=sys.stderr,
                    )
                    code = 1
                    arret["demande"] = True
            time.sleep(0.3)
    except subprocess.CalledProcessError as erreur:
        print(f"Préparation du serveur d'essai impossible : {erreur}", file=sys.stderr)
        code = 1
    finally:
        for programme in programmes.values():
            if programme.poll() is None:
                programme.terminate()
        limite = time.monotonic() + 5
        for programme in programmes.values():
            try:
                programme.wait(timeout=max(0.1, limite - time.monotonic()))
            except subprocess.TimeoutExpired:
                programme.kill()
        if env.get("E2E_GARDER"):
            print(f"Données et journaux de l'essai gardés dans {dossier}", file=sys.stderr)
        else:
            # Dossier temporaire de l'essai (liste fermée des suppressions : fichiers temporaires).
            shutil.rmtree(dossier, ignore_errors=True)
    sys.exit(code)


if __name__ == "__main__":
    main()
