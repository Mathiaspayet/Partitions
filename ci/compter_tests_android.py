#!/usr/bin/env python3
"""
Vérifie que les tests sur émulateur ont vraiment tourné (architecture §12.12), et l'écrit dans le journal.

Gradle est content dès que rien n'échoue : si le lanceur ne trouvait plus les tests du noyau, il en lancerait
moins et tout resterait vert. On compare donc les résultats à la liste écrite par la construction
(app/build/noyau-tests/tests-noyau.txt, tâche jarTestsNoyau) : chaque test du noyau doit avoir tourné, sans
être sauté, sauf ceux que cette liste écarte avec leur raison. De même, chaque classe de test de l'appli écrite
pour l'appareil (app/src/androidTest, app/src/essaisCommuns) doit avoir tourné.

Usage : ci/compter_tests_android.py [dossier android]     (bibliothèque standard seulement)
"""
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

LISTE = Path("app/build/noyau-tests/tests-noyau.txt")
RESULTATS = Path("app/build/outputs/androidTest-results")
NOYAU = "fr.partitions.noyau."
# Garde-fou si la liste elle-même se vidait : le noyau a 135 tests en décembre 2026.
MINIMUM_NOYAU = 120
# Les tests de l'appli écrits pour l'appareil : chaque classe doit avoir au moins un test exécuté.
SOURCES_APPLI = ("app/src/androidTest/kotlin", "app/src/essaisCommuns/kotlin")


def lire_liste(chemin):
    """Les tests attendus, et ceux laissés de côté (« classe.methode : raison »)."""
    lignes = [ligne for ligne in chemin.read_text(encoding="utf-8").splitlines() if ligne] if chemin.is_file() else []
    ecartes = [ligne.removeprefix("ECARTE ") for ligne in lignes if ligne.startswith("ECARTE ")]
    return {ligne for ligne in lignes if not ligne.startswith("ECARTE ")}, ecartes


def lire_resultats(dossier):
    """Les tests qui ont tourné, et ceux que le lanceur a sautés, d'après les résultats XML."""
    tournes, sautes = set(), set()
    for fichier in sorted(dossier.rglob("TEST-*.xml")):
        for cas in ET.parse(fichier).iter("testcase"):
            nom = f"{cas.get('classname')}.{cas.get('name')}"
            (sautes if cas.find("skipped") is not None else tournes).add(nom)
    return tournes, sautes


def classes_de_l_appli(android):
    """« fr.partitions.lecteur.pdf.RenduPdfReelTest », d'après les fichiers *Test.kt."""
    return {
        ".".join(fichier.relative_to(android / racine).with_suffix("").parts)
        for racine in SOURCES_APPLI
        for fichier in (android / racine).rglob("*Test.kt")
    }


def controler(android):
    """Écrit le compte dans le journal ; renvoie les problèmes trouvés."""
    attendus, ecartes = lire_liste(android / LISTE)
    tournes, sautes = lire_resultats(android / RESULTATS)
    print(f"Tests exécutés sur l'émulateur : {len(tournes)}, dont {len(attendus & tournes)} du noyau sur {len(attendus)} attendus.")
    for classe, nombre in sorted(Counter(nom.rpartition(".")[0] for nom in tournes).items()):
        print(f"  {nombre:4d}  {classe}")
    for ligne in ecartes:
        print(f"  écarté : {ligne}")
    problemes = []
    if len(attendus) < MINIMUM_NOYAU:
        problemes.append(f"la liste des tests du noyau n'en contient que {len(attendus)} (au moins {MINIMUM_NOYAU} attendus) : {android / LISTE}")
    for nom in sorted(attendus - tournes):
        problemes.append(f"{nom} a été sauté" if nom in sautes else f"{nom} n'a pas tourné")
    classes = classes_de_l_appli(android)
    if not classes:
        problemes.append(f"aucun test de l'appli dans {', '.join(SOURCES_APPLI)}")
    for classe in sorted(classes - {nom.rpartition(".")[0] for nom in tournes}):
        problemes.append(f"{classe} : aucun test n'a tourné")
    for nom in sorted(sautes - attendus):
        problemes.append(f"{nom} a été sauté")
    # L'inverse : un test du noyau qui tourne sans être dans la liste montre que celle-ci ne dit plus vrai.
    for nom in sorted(nom for nom in tournes - attendus if nom.startswith(NOYAU)):
        problemes.append(f"{nom} a tourné mais n'est pas dans la liste")
    return problemes


def principal(arguments):
    problemes = controler(Path(arguments[0] if arguments else "android"))
    for probleme in problemes[:30]:
        print(f"  MANQUE : {probleme}")
    if problemes:
        print(f"::error::{len(problemes)} problème(s) dans les tests sur émulateur : tous n'ont pas tourné (détail juste au-dessus).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
