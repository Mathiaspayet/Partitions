"""
Recette de la reconnaissance sur le jeu d'essai (architecture §13).

- Score : une partie attendue est juste si un segment proposé a exactement le même début, la même fin,
  le même instrument, la même transposition et le même pupitre. Seuils bloquants : PDF vectoriels
  ≥ 95 %, scan300 ≥ 90 % ; scan200_degrade est mesuré et affiché.
- Calibration : au moins 98 % des segments de confiance ≥ 0,9 sont entièrement justes, sur toutes
  les variantes. Si ce test échoue, on corrige la formule de confiance, pas le seuil.
- Durées : tests marqués « lent ».

Le jeu d'essai est dans jeu-essai/ (ou $PARTITIONS_JEU_ESSAI) ; les variantes scannées sont calculées
pendant le test (graine fixe). Sans jeu d'essai ou sans Tesseract, ces tests sautent ; en CI, ils
échouent.
"""
import json
import sys
import tempfile
import time
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, tag

from bibliotheque.normalisation import normaliser
from importation import etiquettes, recette
from importation.analyse import analyser
from importation.decoupage import proposer

from .outils_recette import chemin_variante, evaluer_jeu_essai, exiger_jeu_essai, exiger_tesseract

SEUIL_VECTORIEL = 0.95
SEUIL_SCAN300 = 0.90
SEUIL_CLE = 0.90  # mesuré, non bloquant
SEUIL_CALIBRATION = 0.98

# Résultats gardés d'un test à l'autre (une variante ne s'évalue qu'une fois par lancement).
_RESULTATS = {}


def resultats(dossier, variante):
    if variante not in _RESULTATS:
        _RESULTATS.update(evaluer_jeu_essai(dossier, [variante]))
    return _RESULTATS[variante]


def bilan_variante(liste):
    attendues = sum(r["bilan"]["attendues"] for r in liste)
    justes = sum(r["bilan"]["justes"] for r in liste)
    cles = sum(r["bilan"]["cles_justes"] for r in liste)
    retenus, bons = recette.calibration([r["bilan"] for r in liste])
    return {"attendues": attendues, "justes": justes, "cles": cles, "retenus": retenus, "bons": bons,
            "score": justes / attendues if attendues else 1.0}


def afficher(variante, liste):
    """Affiche le score de chaque fichier (visible dans la sortie des tests)."""
    bilan = bilan_variante(liste)
    lignes = [f"\n[recette {variante}] {bilan['justes']}/{bilan['attendues']} parties justes "
              f"({100 * bilan['score']:.1f} %), clés {bilan['cles']}/{bilan['justes']}, "
              f"confiance ≥ 0,9 : {bilan['bons']}/{bilan['retenus']} justes"]
    for resultat in sorted(liste, key=lambda r: r["nom"]):
        b = resultat["bilan"]
        rotations = f", rotations {b['rotations_justes']}/{b['rotations_attendues']}" if "rotations_attendues" in b else ""
        lignes.append(f"  {resultat['nom']} : {b['justes']}/{b['attendues']}, {b['nb_oeuvres']} œuvre(s), "
                      f"{resultat['nb_pages']} pages en {resultat['duree_s']:.1f} s{rotations}")
        lignes.extend(f"      manquée : {erreur}" for erreur in b["erreurs"])
    sys.stderr.write("\n".join(lignes) + "\n")
    return bilan


class ComparaisonTests(SimpleTestCase):
    """La règle de score elle-même (sans jeu d'essai)."""

    def test_partie_juste_et_pupitres_normalises(self):
        verite = {"segments": [
            {"debut": 0, "fin": 1, "type": "partie", "instrument": "Cor", "transposition": "fa", "pupitre": "1+2",
             "cle": "sol"},
            {"debut": 2, "fin": 2, "type": "partie", "instrument": "Tuba", "transposition": "ut", "pupitre": "",
             "cle": "fa"},
        ], "types_pages": ["partie", "partie", "partie", "garde"], "pages_non_couvertes": [{"page": 3}]}
        proposition = {"oeuvres": [{"cle": "o1"}], "segments": [
            {"debut": 0, "fin": 1, "type": "partie", "instrument": "Cor", "transposition": "fa", "pupitre": "1 & 2",
             "cle": "sol", "confiance": 0.95, "oeuvre": "o1"},
            {"debut": 2, "fin": 3, "type": "partie", "instrument": "Tuba", "transposition": "ut", "pupitre": "",
             "cle": "fa", "confiance": 0.92, "oeuvre": "o1"},
        ]}
        bilan = recette.comparer(proposition, verite)
        self.assertEqual((bilan["attendues"], bilan["justes"], bilan["cles_justes"]), (2, 1, 1))
        self.assertEqual(bilan["segments"], [(0.95, True), (0.92, False)])
        self.assertEqual(bilan["parties_sur_pages_interdites"], 1)  # le tuba couvre la page de garde
        self.assertEqual(recette.calibration([bilan]), (2, 1))
        self.assertEqual(len(bilan["erreurs"]), 1)


class RecetteVectorielleTests(TestCase):
    """PDF vectoriels du jeu d'essai : rapide, lancé à chaque fois."""

    @classmethod
    def setUpTestData(cls):
        cls.dossier = recette.dossier_jeu_essai()

    def setUp(self):
        exiger_jeu_essai(self)
        self.liste = resultats(self.dossier, "vectoriel")

    def test_score_vectoriel(self):
        bilan = afficher("vectoriel", self.liste)
        self.assertGreaterEqual(bilan["score"], SEUIL_VECTORIEL)
        self.assertGreaterEqual(bilan["cles"] / max(1, bilan["justes"]), SEUIL_CLE)
        self.assertGreaterEqual(bilan["bons"], SEUIL_CALIBRATION * bilan["retenus"])

    def test_aucune_partie_sur_garde_liste_ou_conducteur(self):
        for resultat in self.liste:
            self.assertEqual(resultat["bilan"]["parties_sur_pages_interdites"], 0, resultat["nom"])

    def test_classeur_30_oeuvres(self):
        classeur = next(r for r in self.liste if r["nom"] == "classeur-30")
        self.assertEqual(classeur["bilan"]["nb_oeuvres"], 30)
        self.assertEqual(classeur["bilan"]["segments_par_oeuvre"], [1] * 30)

    def test_groupe_auteur_d_un_morceau_pop(self):
        # Sur une grille, des paroles ou une tablature, le nom de groupe écrit à droite est celui de l'auteur.
        for nom, attendus in (("pop-grille", {"Les Vagabonds", "The Boardwalk Band"}), ("pop-paroles", {"Les Lampadaires"}),
                              ("pop-tablature", {"Les Cordes Sensibles"})):
            oeuvres = next(r for r in self.liste if r["nom"] == nom)["proposition"]["oeuvres"]
            self.assertLessEqual(attendus, {o["compositeur"] for o in oeuvres}, nom)

    def test_etiquette_illisible_a_verifier(self):
        illisible = next(r for r in self.liste if r["nom"] == "etiquette-illisible")
        segment = illisible["proposition"]["segments"][0]
        self.assertIsNone(segment["instrument"])
        self.assertLess(segment["confiance"], 0.6)


@tag("lent")
class RecetteScansTests(TestCase):
    """Variantes scannées (Tesseract) : quelques minutes, marquées « lent »."""

    @classmethod
    def setUpTestData(cls):
        cls.dossier = recette.dossier_jeu_essai()

    def setUp(self):
        exiger_jeu_essai(self)
        exiger_tesseract(self)

    def test_score_scan300(self):
        liste = resultats(self.dossier, "scan300")
        bilan = afficher("scan300", liste)
        self.assertGreaterEqual(bilan["score"], SEUIL_SCAN300)
        for resultat in liste:
            self.assertEqual(resultat["bilan"]["parties_sur_pages_interdites"], 0, resultat["nom"])

    def test_scan200_degrade_mesure(self):
        # Mesuré et affiché (§13) ; seule la calibration est bloquante pour cette variante.
        liste = resultats(self.dossier, "scan200_degrade")
        bilan = afficher("scan200_degrade", liste)
        self.assertGreater(bilan["attendues"], 0)

    def test_calibration_toutes_variantes(self):
        bilans = [r["bilan"] for variante in ("vectoriel", "scan300", "scan200_degrade")
                  for r in resultats(self.dossier, variante)]
        retenus, bons = recette.calibration(bilans)
        sys.stderr.write(f"\n[recette] calibration, toutes variantes : {bons}/{retenus} segments sûrs justes\n")
        self.assertGreater(retenus, 0)
        self.assertGreaterEqual(bons, SEUIL_CALIBRATION * retenus)
        faux = [
            f"{variante} {r['nom']} pages {s['debut'] + 1}-{s['fin'] + 1} ({s['instrument']}, confiance {c})"
            for variante in ("vectoriel", "scan300", "scan200_degrade") for r in resultats(self.dossier, variante)
            for (c, juste), s in zip(r["bilan"]["segments"], r["proposition"]["segments"], strict=False) if c >= 0.9 and not juste
        ]
        if faux:
            sys.stderr.write("  segments sûrs mais faux : " + "; ".join(faux) + "\n")

    def test_etiquette_illisible_reste_a_verifier(self):
        for variante in ("scan300", "scan200_degrade"):
            illisible = next(r for r in resultats(self.dossier, variante) if r["nom"] == "etiquette-illisible")
            for segment in illisible["proposition"]["segments"]:
                self.assertLess(segment["confiance"], 0.6, variante)


@tag("lent")
class DureesTests(TestCase):
    """§13 : un scan de 40 pages s'analyse en 90 s au plus ; un scan de 2 pages, bien moins d'une minute."""

    def setUp(self):
        self.dossier = exiger_jeu_essai(self)
        exiger_tesseract(self)

    def test_scan_de_40_pages(self):
        chemin, _rotations = chemin_variante(self.dossier, "harmonie-40p", "scan300")
        debut = time.monotonic()
        analyse = analyser(str(chemin))
        duree = time.monotonic() - debut
        sys.stderr.write(f"\n[recette] harmonie-40p scan300 : {len(analyse['pages'])} pages analysées en {duree:.1f} s\n")
        self.assertEqual(len(analyse["pages"]), 40)
        self.assertLessEqual(duree, 90)

    def test_scan_de_2_pages(self):
        # Analyse et proposition seules : le trajet complet depuis « À importer » (dépôt, empreinte,
        # file d'attente du worker) est mesuré par les tests du dépôt.
        chemin, _rotations = chemin_variante(self.dossier, "etiquette-illisible", "scan200_degrade")
        debut = time.monotonic()
        analyse = analyser(str(chemin))
        proposer(analyse, "etiquette-illisible.pdf")
        duree = time.monotonic() - debut
        sys.stderr.write(f"\n[recette] scan de 2 pages : analysé et découpé en {duree:.1f} s\n")
        self.assertEqual(len(analyse["pages"]), 2)
        self.assertLessEqual(duree, 30)


class JeuEssaiTests(TestCase):
    """Le jeu d'essai lui-même respecte le §13."""

    def setUp(self):
        self.dossier = exiger_jeu_essai(self)

    def test_fichiers_obligatoires_et_taille(self):
        noms = {p.stem for p in (self.dossier / "pdf").glob("*.pdf")}
        for nom in ("harmonie-40p", "classeur-30", "harmonie-mono", "pop-grille", "pop-lead-sheet", "pop-paroles",
                    "pop-tablature", "scan-couche-ocr-fausse", "etiquette-illisible"):
            self.assertIn(nom, noms)
            self.assertTrue((self.dossier / "verite" / f"{nom}.json").exists(), nom)
        for nom in ("photo-partie.heic", "corrompu.pdf", "protege.pdf"):
            self.assertTrue((self.dossier / "autres" / nom).exists(), nom)
        self.assertTrue((self.dossier / "LICENCES.md").exists())
        taille = sum(p.stat().st_size for p in (self.dossier / "pdf").glob("*.pdf"))
        self.assertLess(taille, 5 * 1024 * 1024)

    def test_harmonie_40p(self):
        verite = recette.lire_verite(self.dossier / "verite" / "harmonie-40p.json")
        self.assertEqual(verite["nb_pages"], 40)
        parties = [s for s in verite["segments"] if s["type"] == "partie"]
        self.assertEqual(len(parties), 20)
        self.assertTrue(any(s["copie_de"] is not None for s in parties))  # une partie en double
        self.assertIn("conducteur", verite["types_pages"])

    def test_au_moins_30_etiquettes_hors_dictionnaire(self):
        etiquettes.oublier_dictionnaire()
        dictionnaire = etiquettes._charger_dictionnaire()
        formes = set()
        for chemin in (self.dossier / "verite").glob("*.json"):
            for segment in recette.lire_verite(chemin)["segments"]:
                if segment.get("instrument") and segment.get("etiquette"):
                    formes.add(segment["etiquette"])
        absentes = {f for f in formes if tuple(normaliser(f).split()) not in dictionnaire.par_forme}
        self.assertGreaterEqual(len(absentes), 30, sorted(absentes))


class CommandeEvaluerImportTests(TestCase):
    def test_score_par_fichier(self):
        dossier = exiger_jeu_essai(self)
        with tempfile.TemporaryDirectory() as temporaire:
            pdfs, verites = Path(temporaire) / "pdf", Path(temporaire) / "verite"
            pdfs.mkdir()
            verites.mkdir()
            (pdfs / "pop-paroles.pdf").write_bytes((dossier / "pdf" / "pop-paroles.pdf").read_bytes())
            (verites / "pop-paroles.json").write_text(
                json.dumps(recette.lire_verite(dossier / "verite" / "pop-paroles.json")), encoding="utf-8")
            (pdfs / "sans-verite.pdf").write_bytes(b"%PDF-1.4")
            sortie = StringIO()
            call_command("evaluer_import", str(pdfs), str(verites), "--detail", stdout=sortie)
        texte = sortie.getvalue()
        self.assertIn("pop-paroles.pdf : 2/2 parties justes", texte)
        self.assertIn("sans-verite.pdf : pas de vérité", texte)
        self.assertIn("Total : 2/2", texte)

    def test_dossier_absent(self):
        with self.assertRaises(CommandError):
            call_command("evaluer_import", "/dossier/qui/n/existe/pas", "/ni/celui-ci", stdout=StringIO())
