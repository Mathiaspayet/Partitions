"""
La couleur calmée d'une formation (web/couleurs.py) : tous les cas de contrats/couleurs.json, les contrastes sur les fonds
du site, et la balise {% couleurs_formation %}.
"""
import colorsys
import json
import re
from pathlib import Path

from django.conf import settings
from django.template import engines
from django.test import SimpleTestCase

from bibliotheque.models import COULEURS_PROFIL
from web import couleurs

BLANC = "#FFFFFF"
# Les fonds où l'accent s'écrit, et le contraste attendu : table, carte, survol, puis la zone des archivés, un peu plus foncée
# (les verts y tombent à 6,9:1 ; la clarté est la même pour toutes les teintes).
FONDS_CLAIRS = {"#F6F7F8": 7, BLANC: 7, "#EEF0F2": 7, "#ECEEF0": 6.9}
FONDS_SOMBRES = {"#111214": 7, "#1C1E21": 7, "#282B2F": 7, "#0B0C0D": 7}
# Les lettres posées sur un aplat d'accent, la nuit.
ENCRE_SUR_ACCENT_SOMBRE = "#0F1113"


def luminance(couleur):
    composantes = (int(couleur[i : i + 2], 16) / 255 for i in (1, 3, 5))
    r, v, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in composantes)
    return 0.2126 * r + 0.7152 * v + 0.0722 * b


def contraste(une, autre):
    """Le contraste WCAG de deux couleurs, de 1 à 21."""
    haute, basse = sorted((luminance(une), luminance(autre)), reverse=True)
    return (haute + 0.05) / (basse + 0.05)


def arc_en_ciel():
    """Des couleurs de toutes les teintes, vives, pâles et foncées : ce que le choix de couleur du site peut donner."""
    for degres in range(0, 360, 4):
        for saturation, valeur in ((1, 1), (1, 0.4), (0.4, 0.9), (0.15, 0.6)):
            rvb = colorsys.hsv_to_rgb(degres / 360, saturation, valeur)
            yield "#" + "".join(f"{round(255 * c):02X}" for c in rvb)


class CouleursContratTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = json.loads((Path(settings.PARTITIONS_CONTRATS) / "couleurs.json").read_text(encoding="utf-8"))

    def test_tous_les_cas(self):
        for cas in self.contrat["cas"]:
            with self.subTest(cas=cas["nom"]):
                self.assertEqual(couleurs.calmer(cas["couleur"]), (cas["clair"], cas["sombre"], cas["sigle_sombre"]))

    def test_contrat_bien_rempli(self):
        self.assertEqual(self.contrat["accent_appli"], couleurs.ACCENT_APPLI)
        noms = [cas["nom"] for cas in self.contrat["cas"]]
        self.assertEqual(len(noms), len(set(noms)), "chaque cas a un nom unique")
        self.assertLessEqual(set(COULEURS_PROFIL), {cas["couleur"] for cas in self.contrat["cas"]})

    def test_ce_qui_n_est_pas_un_texte(self):
        """Un gabarit peut passer n'importe quoi : jamais d'erreur 500 pour une couleur."""
        for valeur in (0, 1.5, [], {}, b"#B02A2A", object()):
            with self.subTest(valeur=valeur):
                self.assertEqual(couleurs.calmer(valeur), couleurs.calmer(couleurs.ACCENT_APPLI))


class ContrastesTests(SimpleTestCase):
    def controler(self, choix):
        teintes = couleurs.calmer(choix)
        for fond, minimum in FONDS_CLAIRS.items():
            self.assertGreaterEqual(contraste(teintes.clair, fond), minimum, f"{choix} : accent {teintes.clair} sur {fond}")
        for fond, minimum in FONDS_SOMBRES.items():
            self.assertGreaterEqual(contraste(teintes.sombre, fond), minimum, f"{choix} : accent {teintes.sombre} sur {fond}")
        for fond, lettres in (
            (teintes.clair, BLANC), (teintes.sigle_sombre, BLANC), (teintes.sombre, ENCRE_SUR_ACCENT_SOMBRE),
        ):  # fmt: skip
            self.assertGreaterEqual(contraste(fond, lettres), 4.5, f"{choix} : lettres {lettres} sur {fond}")

    def test_les_couleurs_proposees(self):
        for choix in COULEURS_PROFIL:
            with self.subTest(choix=choix):
                self.controler(choix)

    def test_n_importe_quelle_couleur(self):
        for choix in ("#000000", BLANC, "#808080", *arc_en_ciel()):
            with self.subTest(choix=choix):
                self.controler(choix)


class BaliseCouleursTests(SimpleTestCase):
    def rendre(self, contexte, balise="{% couleurs_formation ensemble.couleur %}"):
        return engines["django"].from_string(f'<i style="{balise}">').render(contexte)

    def test_les_trois_variables(self):
        self.assertEqual(
            self.rendre({"ensemble": {"couleur": "#8E2C48"}}),
            '<i style="--f-clair: #773444; --f-nuit: #ECA8B5; --f-sigle-nuit: #944759">',
        )

    def test_sans_couleur_l_accent_de_l_appli(self):
        attendu = '<i style="--f-clair: #21507B; --f-nuit: #98C2ED; --f-sigle-nuit: #326798">'
        for contexte in ({}, {"ensemble": None}, {"ensemble": {"couleur": ""}}, {"ensemble": {"couleur": None}}):
            with self.subTest(contexte):
                self.assertEqual(self.rendre(contexte), attendu)
        self.assertEqual(self.rendre({}, "{% couleurs_formation %}"), attendu)

    def test_jamais_autre_chose_que_des_couleurs(self):
        """Une couleur trafiquée en base (sauvegarde restaurée) ne sort pas de l'attribut style et n'y ajoute rien."""
        forme = re.compile(r'<i style="--f-clair: #[0-9A-F]{6}; --f-nuit: #[0-9A-F]{6}; --f-sigle-nuit: #[0-9A-F]{6}">')
        for couleur in ('"><script>', "#B02A2A;background:url(//x)", "red", "#B02A2A\n", "var(--accent)", "#b02a2a"):
            with self.subTest(couleur):
                self.assertRegex(self.rendre({"ensemble": {"couleur": couleur}}), rf"\A{forme.pattern}\Z")
