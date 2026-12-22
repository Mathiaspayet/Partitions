#!/usr/bin/env python3
"""
Contrôle du certificat de l'APK publié (architecture §12.1), lancé par la CI sur main.

    python3 ci/empreinte_attendue.py android/certificat-attendu.txt
        affiche l'empreinte SHA-256 attendue (64 chiffres hexadécimaux en minuscules) ;
    python3 ci/empreinte_attendue.py android/certificat-attendu.txt <sortie d'apksigner>
        compare en plus avec l'empreinte du certificat de l'APK (`apksigner verify --print-certs`).

Le fichier certificat-attendu.txt contient ce qui a été copié depuis keytool à l'installation : la ligne
« SHA256: AB:CD:… » (ou « SHA 256: AB:CD:… » quand l'ordinateur est en français, « SHA256: » en
allemand…), toute la sortie de `keytool -list -v`, ou l'empreinte seule. On n'y cherche donc pas un
libellé, qui change avec la langue, mais l'empreinte elle-même : 32 paires de chiffres séparées par
« : », ou un bloc isolé de 64 chiffres hexadécimaux. La ligne SHA1 (20 paires) n'est jamais prise.
Casse, tabulations, fins de ligne Windows et BOM sont indifférents.

Codes de sortie : 0 si tout va bien, 1 avec un message « ::error:: » (affiché par GitHub) sinon.
"""
import re
import sys
from pathlib import Path

FICHIER = "android/certificat-attendu.txt"

# 32 paires « AB: » (keytool), puis un bloc de 64 chiffres (empreinte seule, apksigner), chacun isolé :
# ni chiffre hexadécimal ni « : » juste avant ou juste après (une empreinte plus longue n'est pas prise).
_PAIRES = re.compile(r"(?<![0-9A-Fa-f:])((?:[0-9A-Fa-f]{2}:){31}[0-9A-Fa-f]{2})(?![0-9A-Fa-f]|:[0-9A-Fa-f])")
_BLOC = re.compile(r"(?<![0-9A-Fa-f:])([0-9A-Fa-f]{64})(?![0-9A-Fa-f]|:[0-9A-Fa-f])")
_APKSIGNER = re.compile(r"SHA-256 digest:\s*([0-9A-Fa-f]{64})\b")

AIDE = (
    "recopiez-y la ligne SHA256 de « keytool -list -v -keystore partitions.jks -alias partitions » "
    "(« SHA 256: » si votre ordinateur est en français), en entier : 32 paires de chiffres ou de "
    "lettres séparées par « : » (voir docs/installation-nas.md, étape 2b)."
)


class EmpreinteIntrouvable(ValueError):
    """Pas d'empreinte SHA-256 utilisable : le message dit quoi faire."""


def empreinte_attendue(texte):
    """L'empreinte SHA-256 (64 chiffres hexadécimaux en minuscules) contenue dans `texte`."""
    texte = texte.replace("\ufeff", "")
    trouvees = [m.replace(":", "").lower() for m in _PAIRES.findall(texte)]
    trouvees += [m.lower() for m in _BLOC.findall(texte)]
    differentes = sorted(set(trouvees))
    if not differentes:
        raise EmpreinteIntrouvable(f"{FICHIER} ne contient pas d'empreinte SHA-256 : {AIDE}")
    if len(differentes) > 1:
        raise EmpreinteIntrouvable(
            f"{FICHIER} contient plusieurs empreintes SHA-256 différentes ({', '.join(differentes)}) : "
            f"gardez-en une seule ; {AIDE}"
        )
    return differentes[0]


def lire_fichier(chemin):
    """L'empreinte attendue lue dans le fichier `chemin` (UTF-8, avec ou sans BOM)."""
    return empreinte_attendue(Path(chemin).read_bytes().decode("utf-8", errors="replace"))


def empreinte_apksigner(sortie):
    """L'empreinte SHA-256 du premier signataire, dans la sortie d'`apksigner verify --print-certs`."""
    trouvee = _APKSIGNER.search(sortie)
    if trouvee is None:
        raise EmpreinteIntrouvable("apksigner n'a pas donné l'empreinte SHA-256 du certificat de l'APK.")
    return trouvee.group(1).lower()


def principal(arguments):
    if len(arguments) not in (1, 2):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        attendue = lire_fichier(arguments[0])
        if len(arguments) == 1:
            print(attendue)
            return 0
        obtenue = empreinte_apksigner(Path(arguments[1]).read_text(encoding="utf-8", errors="replace"))
    except EmpreinteIntrouvable as erreur:
        print(f"::error::{erreur}")
        return 1
    if obtenue != attendue:
        print(
            f"::error::Le certificat de l'APK ({obtenue}) n'est pas celui attendu dans {FICHIER} ({attendue}) : "
            "les tablettes refuseraient la mise à jour. Vérifiez que le secret ANDROID_KEYSTORE_B64 vient bien "
            "de votre fichier partitions.jks, et que la ligne recopiée dans le fichier est celle de cette clé."
        )
        return 1
    print(f"Certificat de l'APK conforme : {obtenue}.")
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
