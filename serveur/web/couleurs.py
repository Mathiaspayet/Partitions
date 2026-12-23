"""
La couleur calmée d'une formation : la couleur choisie reste telle quelle en base, l'écran n'en montre que trois
teintes calculées. Sobres et lisibles quel que soit le choix, un jaune vif compris : la teinte est gardée, la
saturation plafonnée, la clarté imposée.

Le même calcul est fait par l'appli (ui/theme/CouleursFormation.kt) : règles et cas dans contrats/couleurs.json.
Dans un gabarit : {% couleurs_formation ensemble.couleur %}.
"""
import math
import re
from functools import lru_cache
from typing import NamedTuple

# L'accent de l'appli, hors d'une formation et pour une couleur illisible.
ACCENT_APPLI = "#1F4E79"

_FORMAT = re.compile(r"#[0-9a-fA-F]{6}")

# (clarté, part de la saturation retenue) de chaque teinte.
_CLAIR, _SOMBRE, _SIGLE_SOMBRE = (0.42, 1), (0.80, 0.85), (0.50, 1.1)
_SATURATION_D_UN_GRIS, _SATURATION_MAXIMALE = 0.02, 0.095


class CouleursFormation(NamedTuple):
    """Toujours des « #RRGGBB » calculés, jamais un texte reçu."""

    clair: str  # l'accent, et le fond du sigle (lettres blanches)
    sombre: str  # l'accent la nuit
    sigle_sombre: str  # le fond du sigle la nuit (lettres blanches)


def calmer(couleur):
    """Les trois teintes d'une couleur « #RRGGBB » ; vide, None ou illisible : celles de l'accent de l'appli."""
    if not isinstance(couleur, str) or not _FORMAT.fullmatch(couleur):
        couleur = ACCENT_APPLI
    return _calmer(couleur.upper())


@lru_cache(maxsize=256)
def _calmer(couleur):
    saturation, teinte = _saturation_et_teinte(couleur)
    k = 0 if saturation < _SATURATION_D_UN_GRIS else min(_SATURATION_MAXIMALE, saturation)
    return CouleursFormation(
        *(_affichable(clarte, k * part, teinte) for clarte, part in (_CLAIR, _SOMBRE, _SIGLE_SOMBRE))
    )


def _saturation_et_teinte(couleur):
    """« #RRGGBB » -> C et h (en radians) d'OKLCH ; la clarté d'origine ne sert pas."""
    composantes = [int(couleur[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, v, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in composantes)
    grand = math.cbrt(0.4122214708 * r + 0.5363325363 * v + 0.0514459929 * b)
    moyen = math.cbrt(0.2119034982 * r + 0.6806995451 * v + 0.1073969566 * b)
    court = math.cbrt(0.0883024619 * r + 0.2817188376 * v + 0.6299787005 * b)
    axe_a = 1.9779984951 * grand - 2.428592205 * moyen + 0.4505937099 * court
    axe_b = 0.0259040371 * grand + 0.7827717662 * moyen - 0.808675766 * court
    return math.hypot(axe_a, axe_b), math.atan2(axe_b, axe_a)


def _vers_rvb(clarte, saturation, teinte):
    """OKLCH -> rouge, vert, bleu linéaires, hors de [0, 1] si l'écran ne sait pas montrer cette couleur."""
    a, b = saturation * math.cos(teinte), saturation * math.sin(teinte)
    grand = (clarte + 0.3963377774 * a + 0.2158037573 * b) ** 3
    moyen = (clarte - 0.1055613458 * a - 0.0638541728 * b) ** 3
    court = (clarte - 0.0894841775 * a - 1.291485548 * b) ** 3
    return (
        4.0767416621 * grand - 3.3077115913 * moyen + 0.2309699292 * court,
        -1.2684380046 * grand + 2.6097574011 * moyen - 0.3413193965 * court,
        -0.0041960863 * grand - 0.7034186147 * moyen + 1.707614701 * court,
    )


def _affichable(clarte, saturation, teinte):
    """OKLCH -> « #RRGGBB ». Hors de l'écran, on perd de la saturation, jamais de la clarté : les contrastes tiennent."""
    rvb = _vers_rvb(clarte, saturation, teinte)
    while saturation > 0 and any(c < -0.0005 or c > 1.0005 for c in rvb):
        saturation = max(saturation - 0.002, 0)
        rvb = _vers_rvb(clarte, saturation, teinte)
    bornees = (min(1, max(0, c)) for c in rvb)
    corrigees = (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in bornees)
    # int(x + 0.5) et non round(), qui arrondit un demi au pair : la même règle qu'en Kotlin.
    return "#" + "".join(f"{int(c * 255 + 0.5):02X}" for c in corrigees)
