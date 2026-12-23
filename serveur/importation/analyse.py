"""
Analyse des pages d'un PDF importé (architecture §5.1 et §5.6).

    analyser(chemin_pdf, *, rappel_progression=None) -> dict au format §5.1

Pour chaque page, sans jamais modifier le PDF :
1. le texte du PDF, s'il existe, caractère par caractère (police, taille, position) ; les
   caractères des polices musicales sont écartés (§5.6.3) ;
2. une image en niveaux de gris à 150 ppp, binarisée par la méthode d'Otsu ;
3. l'orientation (page à l'envers ou de côté) et l'inclinaison (§5.6.1) ;
4. les portées : nombre de lignes, interligne, systèmes, retrait du premier système ;
5. les zones d'en-tête, de pied et de marge (§5.6.2), lues dans le texte du PDF s'il est fiable,
   sinon par OCR (Tesseract) sur ces seules bandes ;
6. le rognage automatique (§5.6.7), la coupure en demi-page, la page double (§5.6.8) ;
7. le type de page (§5.6.6), l'étiquette d'instrument (§5.6.4), le titre, les auteurs, le numéro
   imprimé, l'en-tête d'une seconde partie au milieu de la page ;
8. enfin, pour tout le document, le score de début de partie (§5.6.5).

Repères : les boîtes des blocs, le rognage et la coupure sont dans le repère du §5.5 (page telle que
le PDF la montre, avant la rotation choisie pour lire). Les mesures des portées (y_premiere,
interligne…) sont prises sur la page remise à l'endroit (après la rotation « rotation »), car elles
décrivent la musique.

Les seuils sont réglés sur le jeu d'essai (§13) ; les entrées et les sorties sont figées par
l'architecture.
"""
import ctypes
import io
import itertools
import math
import re
import statistics
import time
from dataclasses import dataclass, field

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image
from scipy import fft as scipy_fft
from scipy import ndimage

from bibliotheque.normalisation import normaliser

from . import ocr
from .credits import (
    est_mention_legale,
    est_un_groupe,
    est_une_formation,
    est_une_formation_connue,
    lire_credit,
    nettoyer_noms,
    noms_des_formations,
    ressemble_a_un_nom,
)
from .etiquettes import corriger_alterations, lire_etiquette, lire_tonalite_seule, normaliser_pupitre
from .titres import (
    RE_METRONOME,
    TEMPOS,
    autre_auteur,
    est_un_sous_titre,
    est_un_tempo,
    n_est_qu_un_tempo,
    presentee_comme,
    titre_dans_l_entete,
    titres_identiques,
    titres_pareils,
)

VERSION = 1
PPP_ANALYSE = 150
PPP_OCR = ocr.PPP_OCR
# Plafond d'une image rendue (pixels) : une page A2 à 300 ppp (35 Mpx) passe, une page démesurée est
# rendue moins finement (ppp_plafonne), pour que la mémoire du worker reste bornée.
PIXELS_MAX_RENDU = 36_000_000
LONGUEUR_TEXTE_MAX = 4000
SEUIL_RETRAIT = 0.03  # retrait du premier système (fraction de la largeur) qui signale un début (§5.6.5)
CONFIANCE_TITRE_OCR = 0.75  # confiance d'OCR minimale d'un bloc pour en faire un titre
SURETE_VRAI_MOT = 0.88  # netteté d'OCR d'un mot à partir de laquelle il n'est pas un débris lu dans des notes
CONFIANCE_NOM_OCR = 0.70  # la même, pour un nom qu'aucun mot de rôle n'annonce
SCORE_DE_SUITE = 0.2  # score de début le plus haut d'une page numérotée 2, 3… sous un en-tête courant
SCORE_TITRE_SEUL = 0.45  # le plus haut d'une page qu'un titre douteux est seul à faire passer pour un début
SCORE_DE_SUITE_DOUTEUSE = 0.4  # le même, quand le titre n'est que voisin : pas de coupure, mais à vérifier
TAILLE_FILIGRANE = 8  # points : taille maximale d'un texte de licence imprimé par-dessus la page
PART_FILIGRANE = {False: 0.5, True: 0.3}  # sa longueur minimale, en part de la page ; sur_image en second
ECART_NUMERO_PAGE = 0.05  # un numéro de page est à moins de 5 % de la page du haut de l'en-tête
HAUTEUR_DU_MILIEU = 0.15  # hauteur lue au plus, en fraction de la page, pour l'en-tête d'une seconde partie
ECART_ENTRE_LIGNES = 0.022  # écart maximal, en part de la hauteur de la page, entre deux lignes d'une portée
ECART_SENS_SUR, ECART_SENS = 0.3, 0.2  # écart de ressemblance des débuts de portées (sens_des_debuts) qui décide du sens
INTERLIGNE_SERRE = 0.004  # interligne, en part de la hauteur de la page, d'un conducteur difficile à 150 ppp
BARRE_COURTE = 0.006  # demi-hauteur, en part de la page, d'une barre de mesure sur une portée d'une seule ligne
ENCRE_CLE_DE_SOL = 0.6  # encre sous la portée, en interlignes carrés, à partir de laquelle une clé y descend
ECART_DANS_UN_MOT = 0.12  # en cadratins : au-delà, un saut de ligne de PDFium sépare vraiment deux mots
# PDFium garde en mémoire les images de chaque page lue tant que le document reste ouvert (1,7 Mo par
# page d'un scan à 300 ppp) : le document est refermé puis rouvert toutes les PAGES_PAR_OUVERTURE pages,
# pour que la mémoire d'un gros scan (Real Book de 400 pages) ne grandisse pas avec sa taille.
PAGES_PAR_OUVERTURE = 20
PAGES_PAR_APPEL_OCR = 8  # bandes de plusieurs pages envoyées ensemble à Tesseract…
PIXELS_PAR_APPEL_OCR = 6_000_000  # … dans la limite de 6 millions de pixels par appel

# Polices « musicales » (§5.6.3) : leurs caractères ne sont pas du texte.
POLICES_MUSICALES = (
    "emmentaler", "bravura", "leland", "petaluma", "maestro", "opus", "helsinki", "reprise", "inkpen",
    "norfolk", "engraver", "sebastian", "gonville", "november", "sonata", "petrucci", "mscore", "finale", "smufl",
)
# Glyphes de bémol et de dièse des polices musicales (Emmentaler : U+0000 ; SMuFL : U+E260 et U+E262 ;
# Unicode : ♭ et ♯ ; Maestro et polices voisines : « b » et « # »).
BEMOLS = {0x0000, 0x266D, 0xE260, 0xF062, 0x0062}
DIESES = {0x266F, 0xE262, 0x0023}
_NOTE_FINALE = re.compile(r"(?:^|[^A-Za-zÀ-ÿ])(B|E|A|D|G|C|F|Si|Mi|La|Ré|Re|Sol|Do|Fa)$")
PONCTUATION_COURANTE = set(".,;:!?'\"()[]-–—/&+#*%°’«»…")

# Mots courants d'un en-tête de partition (fr, en, de, it, es), en plus des noms d'instruments :
# ils servent à vérifier que le texte d'un PDF n'est pas du charabia (§5.6.3, point 5).
MOTS_COURANTS = {
    "des", "les", "une", "pour", "par", "avec", "sur", "dans", "the", "and", "for", "with", "der", "die",
    "das", "und", "von", "für", "fur", "per", "con", "del", "della", "los", "las", "por", "arr", "arrangement",
    "arranged", "bearb", "musique", "music", "musik", "musica", "paroles", "words", "lyrics", "text", "texte",
    "tempo", "allegro", "allegretto", "moderato", "andante", "adagio", "largo", "presto", "vivace", "maestoso",
    "marche", "march", "marsch", "marcia", "valse", "waltz", "walzer", "polka", "suite", "ouverture", "overture",
    "grille", "page", "seite", "pagina", "conducteur", "score", "full", "partitur", "partitura", "partition",
    "instrumentation", "refrain", "couplet", "intro", "coda", "chorus", "verse", "bridge", "pont", "solo",
    "tutti", "fine", "swing", "rock", "ballad", "ballade", "blues", "jazz", "fanfare", "concert", "harmonie",
    "band", "orchestre", "orchestra", "orchester", "banda", "editions", "edition", "verlag", "copyright",
    "traditionnel", "traditional", "trad", "anonyme", "anonymous", "opus", "part", "partie", "stimme",
}


class AnalyseImpossible(Exception):
    """Le PDF ne peut pas être analysé ; le message est prêt à être montré (ce qui s'est passé, quoi faire)."""


# ---------------------------------------------------------------------------------------------
# Outils d'image
# ---------------------------------------------------------------------------------------------


def seuil_otsu(gris, histogramme=None):
    """Seuil d'Otsu d'une image en niveaux de gris (tableau uint8) ; None si l'image est presque unie."""
    if histogramme is None:
        histogramme = np.bincount(gris.ravel(), minlength=256)
    histogramme = histogramme.astype(np.float64)
    total = histogramme.sum()
    if total == 0:
        return None
    niveaux = np.arange(256, dtype=np.float64)
    poids0 = np.cumsum(histogramme)
    somme0 = np.cumsum(histogramme * niveaux)
    somme_totale = somme0[-1]
    poids1 = total - poids0
    with np.errstate(divide="ignore", invalid="ignore"):
        moyenne0 = somme0 / poids0
        moyenne1 = (somme_totale - somme0) / poids1
        variance = poids0 * poids1 * (moyenne0 - moyenne1) ** 2
    variance = np.nan_to_num(variance)
    seuil = int(np.argmax(variance))
    if poids0[seuil] == 0 or poids1[seuil] == 0:
        return None
    if moyenne1[seuil] - moyenne0[seuil] < 50:
        return None  # pas assez de contraste : page blanche (ou toute grise)
    return seuil


def _mediane_histogramme(valeurs, poids):
    """Médiane pondérée (valeurs triées, poids positifs)."""
    cumul = np.cumsum(poids)
    if cumul[-1] <= 0:
        return 0.0
    return float(valeurs[int(np.searchsorted(cumul, cumul[-1] / 2))])


def seuil_binarisation(tableau):
    """
    Seuil de l'encre (pixels ≤ seuil) d'un tableau uint8, ou None pour une image presque unie.

    Le seuil d'Otsu sépare l'encre franche du papier, mais un trait fin et pâle (ligne de portée d'un
    scan flou) peut rester au-dessus. On le remonte donc vers le papier : au moins à mi-chemin de sa
    teinte (la médiane), et jusqu'à 4,5 fois son grain (écart absolu médian des pixels clairs) sous
    cette teinte. Le grain du papier reste ainsi au-dessus du seuil. Tout est calculé sur
    l'histogramme (256 cases) : c'est rapide, même sur une page entière.
    """
    histogramme = np.bincount(tableau.ravel(), minlength=256)
    seuil = seuil_otsu(tableau, histogramme)
    if seuil is None:
        return None
    niveaux = np.arange(256)
    fond = _mediane_histogramme(niveaux, histogramme)
    if fond <= seuil:
        return float(seuil)
    clairs = niveaux > seuil
    ecarts = np.abs(niveaux[clairs] - fond)
    ordre = np.argsort(ecarts, kind="stable")
    grain = 1.4826 * _mediane_histogramme(ecarts[ordre], histogramme[clairs][ordre])
    return max(seuil + 0.5 * (fond - seuil), fond - max(4.5 * grain, 0.2 * (fond - seuil)))


def binariser(gris):
    """Image Pillow « L » -> tableau booléen (True = encre), par seuil_binarisation()."""
    tableau = np.asarray(gris, dtype=np.uint8)
    seuil = seuil_binarisation(tableau)
    if seuil is None:
        return np.zeros(tableau.shape, dtype=bool)
    return tableau <= seuil


def bords_noirs(binaire):
    """
    Bandes noires collées aux bords (couvercle du scanner, ombre) : colonnes ou lignes presque
    entièrement noires à moins de 6 % du bord. Renvoie leurs épaisseurs (gauche, droite, haut, bas)
    en fractions de la largeur ou de la hauteur, marge comprise ; 0 s'il n'y en a pas.
    """
    hauteur, largeur = binaire.shape
    colonnes = binaire.mean(axis=0)
    lignes = binaire.mean(axis=1)

    def etendue(profil, limite, sens):
        n = len(profil)
        rang = 0
        dernier = -1
        while rang < limite:
            index = rang if sens > 0 else n - 1 - rang
            if profil[index] > 0.45:
                dernier = rang
            elif rang > dernier + 3:
                break
            rang += 1
        return 0.0 if dernier < 0 else (dernier + 1 + 3) / n

    limite_x = max(1, int(largeur * 0.06))
    limite_y = max(1, int(hauteur * 0.06))
    return (etendue(colonnes, limite_x, 1), etendue(colonnes, limite_x, -1),
            etendue(lignes, limite_y, 1), etendue(lignes, limite_y, -1))


def retirer_bords(binaire):
    """Copie du tableau sans les bandes noires des bords."""
    b = binaire.copy()
    hauteur, largeur = b.shape
    gauche, droite, haut, bas = bords_noirs(b)
    if gauche:
        b[:, : int(math.ceil(gauche * largeur))] = False
    if droite:
        b[:, largeur - int(math.ceil(droite * largeur)):] = False
    if haut:
        b[: int(math.ceil(haut * hauteur)), :] = False
    if bas:
        b[hauteur - int(math.ceil(bas * hauteur)):, :] = False
    return b


def blanchir_bords(image, bords):
    """Peint en blanc, dans une image Pillow « L », les bandes noires des bords (avant tout redressement)."""
    gauche, droite, haut, bas = bords
    if not any(bords):
        return image
    image = image.copy()
    largeur, hauteur = image.size
    if gauche:
        image.paste(255, (0, 0, int(math.ceil(gauche * largeur)), hauteur))
    if droite:
        image.paste(255, (largeur - int(math.ceil(droite * largeur)), 0, largeur, hauteur))
    if haut:
        image.paste(255, (0, 0, largeur, int(math.ceil(haut * hauteur))))
    if bas:
        image.paste(255, (0, hauteur - int(math.ceil(bas * hauteur)), largeur, hauteur))
    return image


def _points_encre(binaire):
    """Coordonnées (ys, xs) d'un échantillon des points d'encre (une ligne et une colonne sur deux)."""
    petit = binaire[::2, ::2]
    ys, xs = np.nonzero(petit)
    if len(ys) > 400_000:
        pas = len(ys) // 400_000 + 1
        ys, xs = ys[::pas], xs[::pas]
    return ys, xs, petit.shape


def _meilleur_angle(ys, xs, hauteur, largeur):
    """
    Angle entre −3° et +3° (pas de 0,25°, puis affiné au 0,05° près) qui maximise la variance du profil
    des rangées ; renvoie (angle, netteté) où la netteté est la somme des carrés de ce profil rapportée
    au carré du nombre de points (comparable entre les deux sens d'une même page).
    """
    marge = int(largeur * math.tan(math.radians(3.2))) + 2

    def profil(angle):
        decalees = np.round(ys + xs * math.tan(math.radians(angle))).astype(np.int64) + marge
        return np.bincount(decalees, minlength=hauteur + 2 * marge).astype(np.float64)

    def variance(angle):
        return float(np.var(profil(angle)))

    # Recherche par pas de 0,25° (§5.6.1), puis affinage au 0,05° près autour du meilleur angle :
    # sur une page de 20 cm, 0,1° d'erreur décale déjà une ligne de portée d'un tiers d'interligne.
    meilleur = max(np.arange(-3.0, 3.0001, 0.25), key=lambda a: (variance(a), -abs(a)))
    meilleur = float(max(np.arange(meilleur - 0.2, meilleur + 0.2001, 0.05), key=lambda a: (variance(a), -abs(a))))
    valeurs = profil(meilleur)
    return round(meilleur, 2), float((valeurs ** 2).sum() / max(1.0, float(len(ys))) ** 2)


def page_de_cote(binaire):
    """
    §5.6.1 (2) : vrai si la page est posée de côté (lignes de portée ou de texte verticales). On compare
    la netteté du profil des rangées et celle du profil des colonnes, chacune au meilleur angle entre
    −3° et +3° : contrairement aux « 40 colonnes contre 40 lignes les plus noires », une page penchée
    de 2° (scan de travers) n'est pas prise pour une page de côté.
    """
    ys, xs, (hauteur, largeur) = _points_encre(binaire)
    if len(ys) < 200:
        return False
    _angle, rangees = _meilleur_angle(ys, xs, hauteur, largeur)
    _angle, colonnes = _meilleur_angle(xs, ys, largeur, hauteur)
    return colonnes > rangees


def inclinaison(binaire):
    """
    §5.6.1 (1) : angle entre −3° et +3° (pas de 0,25°) qui maximise la variance du profil horizontal.
    Angle positif : le contenu monte vers la droite (tourné dans le sens inverse des aiguilles).
    """
    ys, xs, (hauteur, largeur) = _points_encre(binaire)
    if len(ys) < 200:
        return 0.0
    return _meilleur_angle(ys, xs, hauteur, largeur)[0]


def tourner(image, rotation):
    """Tourne une image Pillow de « rotation » degrés dans le sens des aiguilles d'une montre."""
    if rotation == 90:
        return image.transpose(Image.Transpose.ROTATE_270)
    if rotation == 180:
        return image.transpose(Image.Transpose.ROTATE_180)
    if rotation == 270:
        return image.transpose(Image.Transpose.ROTATE_90)
    return image


def redresser(image, angle):
    """Corrige une inclinaison mesurée (en degrés) ; rien sous 0,2°."""
    if abs(angle) < 0.2:
        return image
    return image.rotate(-angle, resample=Image.Resampling.BILINEAR, fillcolor=255)


def hachage_perceptuel(gris):
    """Hachage perceptuel 64 bits (DCT 32×32, 8×8 basses fréquences) en hexadécimal."""
    petite = np.asarray(gris.resize((32, 32), Image.Resampling.BILINEAR), dtype=np.float64)
    dct = scipy_fft.dctn(petite, norm="ortho")[:8, :8]
    valeurs = dct.ravel()[1:]
    mediane = np.median(valeurs)
    bits = np.concatenate([[dct[0, 0] > mediane], valeurs > mediane])
    nombre = 0
    for bit in bits:
        nombre = (nombre << 1) | int(bit)
    return f"{nombre:016x}"


def distance_hachages(a, b):
    """Nombre de bits différents entre deux hachages perceptuels (64 si l'un manque)."""
    if not a or not b:
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


# ---------------------------------------------------------------------------------------------
# Portées
# ---------------------------------------------------------------------------------------------


@dataclass
class Portee:
    lignes: list  # ordonnées (pixels) des lignes
    x_debut: float
    x_fin: float
    corps: float = 0.0  # portée d'une seule ligne (percussion) : interligne d'une portée de cinq à sa place

    @property
    def haut(self):
        return self.lignes[0] - 2 * self.corps

    @property
    def bas(self):
        return self.lignes[-1] + 2 * self.corps

    @property
    def interligne(self):
        return self.corps or (self.lignes[-1] - self.lignes[0]) / max(1, len(self.lignes) - 1)


@dataclass
class Portees:
    portees: list
    systemes: list  # listes d'index de portées
    largeur: int
    hauteur: int
    milieu: float = None  # page double : abscisse (fraction) de la bande blanche entre les deux pages
    nb_lignes: int = 0  # lignes horizontales longues de la page, dans une portée ou non

    @property
    def interligne(self):
        return statistics.median(p.interligne for p in self.portees) if self.portees else 0.0

    @property
    def incertaines(self):
        """
        Beaucoup de lignes longues, dont moins de la moitié dans des portées de cinq, le reste en vrac ou dans
        des groupes très serrés : la musique est sans doute trop petite pour cette résolution.
        """
        seules = self.nb_lignes - sum(len(p.lignes) for p in self.portees)
        cinq = sum(5 for p in self.portees if len(p.lignes) == 5)
        return self.nb_lignes >= 15 and cinq < 0.5 * self.nb_lignes \
            and (seules >= 10 or self.interligne < INTERLIGNE_SERRE * self.hauteur)

    def a_l_echelle(self, largeur, hauteur):
        """Les mêmes portées, en pixels d'une image de la même page à une autre résolution."""
        x, y = largeur / self.largeur, hauteur / self.hauteur
        return Portees(portees=[Portee(lignes=[ligne * y for ligne in p.lignes], x_debut=p.x_debut * x,
                                       x_fin=p.x_fin * x, corps=p.corps * y) for p in self.portees],
                       systemes=self.systemes, largeur=largeur, hauteur=hauteur, milieu=self.milieu,
                       nb_lignes=self.nb_lignes)


def _profil_traits(binaire, longueur_min):
    """Pour chaque ligne de pixels : longueur totale des traits horizontaux ≥ longueur_min, x min et x max."""
    hauteur, largeur = binaire.shape
    bord = np.zeros((hauteur, 1), dtype=np.int8)
    differences = np.diff(np.concatenate([bord, binaire.astype(np.int8), bord], axis=1), axis=1)
    ys_debut, xs_debut = np.nonzero(differences == 1)
    _ys_fin, xs_fin = np.nonzero(differences == -1)
    longueurs = xs_fin - xs_debut
    garde = longueurs >= longueur_min
    ys, x0, x1, longueurs = ys_debut[garde], xs_debut[garde], xs_fin[garde], longueurs[garde]
    profil = np.bincount(ys, weights=longueurs, minlength=hauteur)
    x_min = np.full(hauteur, largeur, dtype=np.int64)
    x_max = np.zeros(hauteur, dtype=np.int64)
    if len(ys):
        np.minimum.at(x_min, ys, x0)
        np.maximum.at(x_max, ys, x1)
    return profil, x_min, x_max


def _lignes_longues(binaire):
    """
    Lignes horizontales longues d'une page : [(ordonnée du centre, x de début, x de fin, longueur encrée)].
    Une bande de rangées encrées est recoupée là où elle faiblit nettement : une barre de silence ou
    des ligures remplissent l'espace entre deux lignes d'une portée sans en faire une seule.
    """
    hauteur, largeur = binaire.shape
    longueur_min = max(12, int(largeur * 0.02))
    profil, x_min, x_max = _profil_traits(binaire, longueur_min)
    lisse = profil.copy()
    lisse[1:] += profil[:-1]
    lisse[:-1] += profil[1:]
    lignes = []
    for debut, fin in _suites(lisse >= 0.22 * largeur):
        bande = lisse[debut:fin]
        for d, f in _suites(bande >= 0.6 * bande.max()):
            d, f = debut + d, debut + f
            poids = profil[d:f]
            if poids.sum() <= 0:
                continue
            encrees = poids > 0
            # Longueur couverte par le trait (colonnes encrées de la bande) : une ligne de portée court sur
            # toute la portée, une ligure épaisse ou une barre de nuance non, même si elle pèse autant.
            lignes.append((
                float((np.arange(d, f) * poids).sum() / poids.sum()),
                float(np.median(x_min[d:f][encrees])), float(np.median(x_max[d:f][encrees])),
                float(np.count_nonzero(binaire[d:f].any(axis=0))),
            ))
    return lignes


def _suites(masque):
    """Suites de vrais d'un tableau booléen : [(début, fin exclue)]."""
    changements = np.diff(np.concatenate([[0], masque.astype(np.int8), [0]]))
    return list(zip(np.nonzero(changements == 1)[0].tolist(), np.nonzero(changements == -1)[0].tolist(), strict=True))


def detecter_portees(binaire):
    """
    Portées d'une page à l'endroit (tableau booléen, 150 ppp environ) : lignes horizontales longues,
    groupées par 3 à 6 à intervalles réguliers, puis systèmes (portées reliées à gauche ou par les
    barres de mesure). Une page double (deux pages côte à côte sur une feuille en paysage) est lue moitié par
    moitié, la gauche d'abord : les lignes des deux pages ne sont pas à la même hauteur et s'entremêleraient.
    """
    lignes = _lignes_longues(binaire)
    milieu = _milieu_de_feuille(binaire, [y for y, *_reste in lignes])
    if milieu is None:
        return _regrouper(binaire, lignes)
    hauteur, largeur = binaire.shape
    x = int(milieu * largeur)
    gauche, droite = (_regrouper(moitie, _lignes_longues(moitie)) for moitie in (binaire[:, :x], binaire[:, x:]))
    if not gauche.portees or not droite.portees:
        return _regrouper(binaire, lignes)
    for portee in droite.portees:
        portee.x_debut += x
        portee.x_fin += x
    rang = len(gauche.portees)
    return Portees(portees=gauche.portees + droite.portees,
                   systemes=gauche.systemes + [[i + rang for i in systeme] for systeme in droite.systemes],
                   largeur=largeur, hauteur=hauteur, milieu=milieu, nb_lignes=gauche.nb_lignes + droite.nb_lignes)


def _plus_long_trait(binaire, y, trou=3):
    """
    Longueur de la plus longue suite de colonnes encrées sur une ligne, des trous de quelques pixels compris. Une
    ligne de texte, prise dans un scan peu fin, a une allure de trait, mais les blancs entre ses mots la coupent.
    """
    centre = int(round(y))
    colonnes = np.nonzero(binaire[max(0, centre - 1): centre + 2].any(axis=0))[0]
    if not len(colonnes):
        return 0
    return max(int(suite[-1] - suite[0]) for suite in np.split(colonnes, np.nonzero(np.diff(colonnes) > trou)[0] + 1))


def _barres_courtes(binaire, haut, bas):
    """
    Abscisses des barres de mesure d'une portée d'une ou deux lignes (haut, bas) : traits qui la traversent et
    s'arrêtent peu après. Une tête de note posée sur une ligne n'est pas si haute ; entre deux lignes, elle est
    plus large qu'un trait, et une hampe ne dépasse que d'un côté.
    """
    hauteur, _largeur = binaire.shape
    loin, depassement = int(ECART_ENTRE_LIGNES * hauteur), 0 if bas > haut else max(3, int(BARRE_COURTE * hauteur))
    traversent = binaire[haut - depassement: bas + depassement + 1].mean(axis=0) >= 0.9
    courtes = traversent & (binaire[haut - loin: bas + loin + 1].mean(axis=0) < 0.9)
    barres = []
    for debut, fin in _suites(courtes):
        if bas > haut:
            colonne = binaire[haut - loin: bas + loin + 1, debut:fin].any(axis=1)
            dessus = next((k for k in range(loin) if not colonne[loin - 1 - k]), loin)
            dessous = next((k for k in range(loin) if not colonne[loin + bas - haut + 1 + k]), loin)
            if fin - debut > max(5, 0.5 * (bas - haut)) or abs(dessus - dessous) > max(3, 0.003 * hauteur):
                continue
        barres.append((debut + fin) / 2)
    return barres


def _portees_de_percussion(binaire, lignes):
    """
    Portées d'une ou deux lignes (triangle, tambourin, bongos) parmi les longues lignes d'une page sans portée
    ordinaire : traits continus d'une moitié de la page au moins, coupés de barres de mesure courtes qui ne les
    relient pas aux autres. Les ligatures d'une suite de croches, coupées à chaque temps, ne sont pas des
    lignes ; un tableau (ses montants relient les lignes), du papier réglé, un texte souligné ou encadré
    n'ont pas de barres de mesure.
    """
    hauteur, largeur = binaire.shape
    loin = int(ECART_ENTRE_LIGNES * hauteur)
    continues = [ligne for ligne in lignes if ligne[3] >= 0.5 * largeur
                 and _plus_long_trait(binaire, ligne[0]) >= 0.5 * largeur]
    groupes = []
    for ligne in continues:
        if groupes and ligne[0] - groupes[-1][-1][0] < loin:
            groupes[-1].append(ligne)
        else:
            groupes.append([ligne])
    portees = []
    for groupe in groupes:
        haut, bas = (int(round(ligne[0])) for ligne in (groupe[0], groupe[-1]))
        if len(groupe) > 2 or haut < loin or bas + loin >= hauteur:
            continue
        x_debut, x_fin = min(ligne[1] for ligne in groupe), max(ligne[2] for ligne in groupe)
        barres = _barres_courtes(binaire, haut, bas)
        if len(groupe) == 2:  # les deux côtés d'un cadre sont à ses bouts
            barres = [x for x in barres if x_debut + 0.03 * largeur < x < x_fin - 0.03 * largeur]
        if len(barres) >= 2:
            portees.append(Portee(lignes=[ligne[0] for ligne in groupe], x_debut=x_debut, x_fin=x_fin,
                                  corps=0.006 * hauteur if len(groupe) == 1 else 0.0))
    return portees


def portees_d_une_ligne(binaire):
    """
    Portées d'une ou deux lignes d'une partie de percussion, sur une page sans portée ordinaire
    (_portees_de_percussion). None s'il n'y en a pas au moins deux.
    """
    hauteur, largeur = binaire.shape
    lignes = _lignes_longues(binaire)
    portees = _portees_de_percussion(binaire, lignes)
    if len(portees) < 2:
        return None
    return Portees(portees=portees, systemes=[[i] for i in range(len(portees))], largeur=largeur, hauteur=hauteur,
                   nb_lignes=len(lignes))


def _traversees(binaire, y):
    """Nombre de traits (hampes, barres, notes) qui traversent une longue ligne."""
    hauteur, _largeur = binaire.shape
    centre, ecart = int(round(y)), max(4, int(0.0025 * hauteur))
    return len(_suites(binaire[max(0, centre - ecart): centre + ecart + 1].all(axis=0)))


def traces_de_musique(binaire):
    """
    Page où aucune portée n'est sûre, mais où il y a peut-être de la musique : une seule portée de percussion
    (une page de longs silences), une portée très courte, ou trois longues lignes au moins qui traversent le
    milieu de la page, que des hampes et des barres croisent et qu'aucun montant ne relie. Un cadre, un tableau,
    des filets et du papier réglé n'en sont pas.
    """
    hauteur, largeur = binaire.shape
    longues = _lignes_longues(binaire)
    if _portees_de_percussion(binaire, longues):
        return True
    for groupe in zip(longues, longues[1:], longues[2:], strict=False):
        dessus, dessous = groupe[1][0] - groupe[0][0], groupe[2][0] - groupe[1][0]
        if 2.5 <= dessus <= ECART_ENTRE_LIGNES * hauteur and abs(dessus - dessous) <= 0.22 * dessus + 1 \
                and all(max(g[k] for g in groupe) - min(g[k] for g in groupe) <= dessus for k in (1, 2)):
            return True  # une mesure ou deux, sur trop peu de largeur pour une portée sûre
    lignes = [ligne for ligne in longues if ligne[3] >= 0.5 * largeur and 0.1 * hauteur <= ligne[0] <= 0.9 * hauteur]
    if len(lignes) < 3 or statistics.median(_traversees(binaire, ligne[0]) for ligne in lignes) < 3:
        return False
    portees = [Portee(lignes=[y], x_debut=x_debut, x_fin=x_fin) for y, x_debut, x_fin, _longueur in lignes]
    reliees = sum(b.haut - a.bas >= 6 and _reliees(binaire, a, b) for a, b in itertools.pairwise(portees))
    return 2 * reliees < len(portees) - 1


def _regrouper(binaire, centres):
    """Portées et systèmes d'une page, d'après ses lignes horizontales longues."""
    hauteur, largeur = binaire.shape
    ecart_max = max(4.0, hauteur * ECART_ENTRE_LIGNES)
    portees = []
    i = 0
    while i < len(centres):
        groupe = [centres[i]]
        j = i + 1
        while j < len(centres) and len(groupe) < 6:
            ecart = centres[j][0] - groupe[-1][0]
            if len(groupe) == 1:
                if 2.5 <= ecart <= ecart_max:
                    groupe.append(centres[j])
                    j += 1
                    continue
                break
            reference = (groupe[-1][0] - groupe[0][0]) / (len(groupe) - 1)
            if abs(ecart - reference) <= 0.22 * reference + 1.0:
                groupe.append(centres[j])
                j += 1
            else:
                break
        if len(groupe) >= 3:
            # Une ligure (barre de croches) ou une ligne supplémentaire collée à la portée peut
            # s'ajouter au groupe : on retire aux deux bouts les « lignes » nettement plus courtes
            # (moins des trois quarts de la longueur médiane).
            reference = statistics.median(g[3] for g in groupe)
            debut_groupe, fin_groupe = 0, len(groupe)
            while debut_groupe < fin_groupe and groupe[debut_groupe][3] < 0.75 * reference:
                debut_groupe += 1
            while fin_groupe > debut_groupe and groupe[fin_groupe - 1][3] < 0.75 * reference:
                fin_groupe -= 1
            garde = groupe[debut_groupe:fin_groupe]
            if len(garde) >= 3 and min(g[3] for g in garde) >= 0.5 * reference:
                lignes = [g[0] for g in garde]
                etendue = _etendue_portee(binaire, lignes)
                if etendue is not None:
                    portees.append(Portee(lignes=lignes, x_debut=etendue[0], x_fin=etendue[1]))
                i += debut_groupe + len(garde)
                continue
        i += 1

    systemes = []
    for index, portee in enumerate(portees):
        if index and _reliees(binaire, portees[index - 1], portee):
            systemes[-1].append(index)
        else:
            systemes.append([index])
    return _sans_faux_groupes(Portees(portees=portees, systemes=systemes, largeur=largeur, hauteur=hauteur,
                                      nb_lignes=len(centres)))


def _sans_faux_groupes(page):
    """
    Retire les groupes de lignes qui ne sont pas des portées (lignes d'un texte de copyright, d'un tableau) :
    seuls dans leur système, ils n'ont pas cinq lignes, et leur interligne est étranger à la page ou leur
    longueur fait moins de la moitié des autres portées.
    """
    if len(page.portees) < 3:
        return page
    interligne = page.interligne
    longueur = statistics.median(p.x_fin - p.x_debut for p in page.portees)
    faux = {
        systeme[0] for systeme in page.systemes if len(systeme) == 1
        for p in [page.portees[systeme[0]]]
        if len(p.lignes) != 5
        and (abs(p.interligne - interligne) > 0.35 * interligne or p.x_fin - p.x_debut < 0.5 * longueur)
    }
    if not faux:
        return page
    gardees = [i for i in range(len(page.portees)) if i not in faux]
    rangs = {ancien: nouveau for nouveau, ancien in enumerate(gardees)}
    return Portees(portees=[page.portees[i] for i in gardees],
                   systemes=[[rangs[i] for i in systeme] for systeme in page.systemes if systeme[0] not in faux],
                   largeur=page.largeur, hauteur=page.hauteur, nb_lignes=page.nb_lignes)


def _etendue_portee(binaire, lignes):
    """
    Début et fin horizontale d'une portée : colonnes où au moins 3 lignes de la portée ont de l'encre
    (à ±2 pixels près, pour tolérer un reste d'inclinaison), plus longue suite avec des trous de moins
    d'une interligne. None si la portée fait moins de 20 % de la largeur.
    """
    hauteur, largeur = binaire.shape
    interligne = (lignes[-1] - lignes[0]) / max(1, len(lignes) - 1)
    compte = np.zeros(largeur, dtype=np.int16)
    for y in lignes:
        y0, y1 = max(0, int(round(y)) - 2), min(hauteur, int(round(y)) + 3)
        compte += binaire[y0:y1].any(axis=0)
    presentes = compte >= min(3, len(lignes))
    trou_max = max(2, int(interligne))
    meilleur, debut, dernier = (0, 0), None, None
    for x in np.nonzero(presentes)[0]:
        if debut is None or x - dernier > trou_max:
            debut = x
        dernier = x
        if dernier - debut > meilleur[1] - meilleur[0]:
            meilleur = (debut, dernier)
    if meilleur[1] - meilleur[0] < 0.2 * largeur:
        return None
    return float(meilleur[0]), float(meilleur[1] + 1)


def _reliees(binaire, dessus, dessous):
    """Deux portées sont du même système si une colonne d'encre continue les relie (accolade, barres)."""
    y0 = int(math.ceil(dessus.bas)) + 2
    y1 = int(math.floor(dessous.haut)) - 1
    if y1 - y0 < 2:
        return True
    interligne = max(dessus.interligne, 3.0)
    x0 = max(0, int(min(dessus.x_debut, dessous.x_debut) - 3 * interligne))
    x1 = min(binaire.shape[1], int(max(dessus.x_fin, dessous.x_fin)) + 2)
    bande = binaire[y0:y1, x0:x1]
    if bande.size == 0:
        return False
    # Une colonne (ou deux voisines, pour un trait penché d'un pixel) presque toute noire.
    colonnes = bande.mean(axis=0)
    paires = np.maximum(colonnes[:-1], colonnes[1:]) if len(colonnes) > 1 else colonnes
    if paires.max() >= 0.97:
        return True
    double = (bande[:, :-1] | bande[:, 1:]).mean(axis=0) if bande.shape[1] > 1 else colonnes
    return bool(double.max() >= 0.97)


def colonnes_barres(binaire, portee):
    """
    Colonnes des barres de mesure d'une portée (tableau booléen de la largeur de la page) : encre sur
    toute la hauteur de la portée, sans dépasser au-dessus ni au-dessous (une hampe ou la clé de sol
    dépassent). Les colonnes voisines sont comprises (bords adoucis d'un scan).
    """
    hauteur, largeur = binaire.shape
    interligne = max(portee.interligne, 2.0)
    y0, y1 = int(round(portee.haut)), int(round(portee.bas)) + 1
    if y1 - y0 < 3:
        return np.zeros(largeur, dtype=bool)
    coeur = binaire[y0:y1].mean(axis=0) >= 0.9
    proche, loin = max(2, int(round(0.35 * interligne))), max(3, int(round(0.9 * interligne)))
    dessus = binaire[max(0, y0 - loin): max(0, y0 - proche)]
    dessous = binaire[min(hauteur, y1 + proche): min(hauteur, y1 + loin)]
    depasse = np.zeros(largeur, dtype=bool)
    if dessus.size:
        depasse |= dessus.mean(axis=0) > 0.5
    if dessous.size:
        depasse |= dessous.mean(axis=0) > 0.5
    return _elargir(coeur & ~depasse)


def rapport_cles(binaire, portees):
    """
    §5.6.1 (3) : encre des 4 premiers interlignes de chaque portée (clé, armure) / encre des 4 derniers,
    dans la bande de 2 interlignes au-dessus à 2 interlignes au-dessous. None sans portée.
    Les lignes de portée et les barres de mesure (la double barre de fin pèse plus lourd qu'une clé
    de fa) ne comptent pas : elles sont des deux côtés, ou n'indiquent pas le sens.
    """
    gauche = droite = 0.0
    hauteur, largeur = binaire.shape
    for portee in portees.portees:
        interligne = max(portee.interligne, 2.0)
        y0 = max(0, int(portee.haut - 2 * interligne))
        y1 = min(hauteur, int(portee.bas + 2 * interligne) + 1)
        largeur_cle = int(round(4 * interligne))
        xa = int(portee.x_debut)
        xb = int(portee.x_fin)
        if xb - xa < 3 * largeur_cle:
            continue
        bande = binaire[y0:y1].copy()
        for ligne in portee.lignes:
            rang = int(round(ligne)) - y0
            bande[max(0, rang - 1): rang + 2] = False
        bande[:, colonnes_barres(binaire, portee)] = False
        gauche += bande[:, xa: xa + largeur_cle].sum()
        droite += bande[:, max(0, xb - largeur_cle): xb].sum()
    if gauche + droite == 0:
        return None
    return float(gauche / max(droite, 1.0))


def part_cle_de_sol(binaire, portees, retournee=False):
    """
    Part des portées de cinq lignes qui commencent par une clé de sol (§5.6.1) : c'est la seule clé qui
    descend nettement sous la portée, en traversant son dernier interligne. Le petit « 8 » écrit sous une clé de
    fa et la barre d'un système n'en sont pas. « retournee » : la même mesure pour la page lue dans l'autre
    sens (la clé serait à droite, et dépasserait vers le haut). None s'il n'y a pas trois portées à mesurer.
    """
    hauteur, largeur = binaire.shape
    if retournee:
        binaire = binaire[::-1, ::-1]
    mesurees = avec = 0
    for portee in portees.portees:
        i = portee.interligne
        bas, x0 = (hauteur - 1 - portee.haut, largeur - portee.x_fin) if retournee else (portee.bas, portee.x_debut)
        if len(portee.lignes) != 5 or bas + 1.8 * i >= hauteur or x0 < 0 or x0 + 4.2 * i > largeur:
            continue
        mesurees += 1
        avec += _descend_sous_la_portee(binaire[:, int(x0): int(x0) + int(4.2 * i)], bas, i)
    return round(float(avec) / mesurees, 2) if mesurees >= 3 else None


def _descend_sous_la_portee(debut, bas, i):
    """Dans les premières colonnes d'une portée (debut), une clé traverse-t-elle sa ligne du bas (bas, interligne i) ?"""
    y0 = int(bas + 0.35 * i) + 1
    # La barre d'un système longe la portée à son début, ou descend tout droit, bien plus bas que la clé.
    barre = debut[y0: int(bas + 2.5 * i)].mean(axis=0) >= 0.95
    barre[: int(0.5 * i)] |= debut[int(bas - 4 * i): int(bas)].mean(axis=0)[: int(0.5 * i)] >= 0.95
    barre = _elargir(barre)
    dessous = debut[y0: int(bas + 1.8 * i)] & ~barre
    if dessous.sum() < ENCRE_CLE_DE_SOL * i * i:
        return False
    centre = float((dessous.sum(axis=0) * np.arange(dessous.shape[1])).sum() / dessous.sum())
    passage = (debut & ~barre)[int(bas - 0.7 * i): int(bas - 0.2 * i), max(0, int(centre - i)): int(centre + i) + 1]
    return bool(passage.any(axis=1).mean() >= 0.8)


def _elargir(colonnes):
    """Un masque de colonnes, élargi d'une colonne de chaque côté (bords adoucis d'un scan)."""
    elargies = colonnes.copy()
    elargies[1:] |= colonnes[:-1]
    elargies[:-1] |= colonnes[1:]
    return elargies


def ressemblance_des_debuts(binaire, portees, retournee=False):
    """
    À quel point les portées d'une page commencent toutes par les mêmes signes (clé et armure), de −1 à 1 : à
    l'endroit, elles se répètent à chaque ligne ; au bout des lignes, les notes diffèrent. « retournee » : la même
    mesure pour la page lue dans l'autre sens. None s'il n'y a pas trois portées à comparer.
    """
    if retournee:
        binaire = binaire[::-1, ::-1]
    hauteur, largeur = binaire.shape
    vignettes = []
    for portee in portees.portees:
        i = portee.interligne
        if len(portee.lignes) < 4 or i < 3:
            continue
        lignes, x_debut = portee.lignes, portee.x_debut
        if retournee:
            lignes, x_debut = [hauteur - 1 - y for y in lignes[::-1]], largeur - portee.x_fin
        y0, y1 = int(round(lignes[0] - 2 * i)), int(round(lignes[-1] + 2 * i))
        x0, x1 = int(x_debut + 0.3 * i), int(x_debut + 4.8 * i)
        if y0 < 0 or y1 > hauteur or x0 < 0 or x1 > largeur:
            continue
        debut = binaire[y0:y1, x0:x1].copy()
        for y in lignes:
            rang = int(round(y)) - y0
            debut[max(0, rang - 1): rang + 2] = False
        petite = np.asarray(Image.fromarray(debut.astype(np.uint8) * 255).resize((9, 16), Image.Resampling.BOX), dtype=np.float64)
        ecart = petite - petite.mean()
        norme = float(np.sqrt((ecart ** 2).sum()))
        vignettes.append((ecart / norme if norme and debut.mean() > 0.01 else 0 * ecart).ravel())
    if len(vignettes) < 3:
        return None
    paires = np.array(vignettes) @ np.array(vignettes).T
    np.fill_diagonal(paires, -1.0)
    # Chaque portée face aux trois qui lui ressemblent le plus : un clavier, un conducteur ont plusieurs clés.
    proches = np.sort(paires, axis=1)[:, -min(3, len(vignettes) - 1):].mean(axis=1)
    return round(float(np.median(proches)), 3)


def sens_des_debuts(binaire, portees):
    """
    De quel côté des portées sont les signes qui se répètent à chaque ligne : (1, écart) à gauche, la page est à
    l'endroit ; (−1, écart) à droite ; (0, écart) quand rien ne se répète nettement ou qu'il n'y a rien à comparer.
    """
    gauche, droite = (ressemblance_des_debuts(binaire, portees, retournee) for retournee in (False, True))
    if gauche is None or droite is None or max(gauche, droite) < 0.7:
        return 0, 0.0
    return (1 if gauche > droite else -1), abs(gauche - droite)


def _milieu_de_feuille(binaire, ordonnees):
    """
    §5.6.8 : pour une page en paysage dont les lignes longues (ordonnees, en pixels) sont coupées par une
    bande blanche verticale entre 40 % et 60 % de la largeur, abscisse (fraction) du milieu de cette bande ;
    sinon None.
    """
    hauteur, largeur = binaire.shape
    if largeur <= hauteur:
        return None
    rangees = [r for y in ordonnees for r in (int(y) - 1, int(y), int(y) + 1) if 0 <= r < hauteur]
    if not rangees:
        return None
    encre = binaire[rangees, :].sum(axis=0)
    debut, fin = int(largeur * 0.4), int(largeur * 0.6)
    # Un texte écrit de bas en haut dans la pliure peut croiser quelques lignes.
    bandes = _suites(encre[debut:fin] <= 0.04 * len(rangees))
    if not bandes:
        return None
    # La plus longue bande blanche : au moins 0,5 % de la largeur, avec des lignes de portée de part
    # et d'autre.
    debut_bande, fin_bande = max(bandes, key=lambda b: (b[1] - b[0], -b[0]))
    if fin_bande - debut_bande >= largeur * 0.005 and (encre[:debut] > 0).mean() > 0.5 and (encre[fin:] > 0).mean() > 0.5:
        return round((debut + (debut_bande + fin_bande) / 2) / largeur, 4)
    return None


def rognage_auto(binaire):
    """
    §5.6.7 : boîte englobante de l'encre utile (sans les composantes collées au bord, les poussières de
    moins de 3 × 3 px ni les perforations), plus 2 % de marge, en fractions [x0, y0, x1, y1] ; None si
    elle couvre moins de 30 % de la largeur ou de la hauteur, ou plus de 97 % des deux.
    """
    hauteur, largeur = binaire.shape
    etiquettes, nombre = ndimage.label(binaire, structure=np.ones((3, 3), dtype=bool))
    if nombre == 0:
        return None
    objets = ndimage.find_objects(etiquettes)
    surfaces = np.bincount(etiquettes.ravel(), minlength=nombre + 1)
    mm = PPP_ANALYSE / 25.4
    x0 = y0 = 10**9
    x1 = y1 = -1
    for numero, tranche in enumerate(objets, start=1):
        if tranche is None:
            continue
        ya, yb = tranche[0].start, tranche[0].stop
        xa, xb = tranche[1].start, tranche[1].stop
        h, w = yb - ya, xb - xa
        if h < 3 and w < 3:
            continue
        if ya == 0 or xa == 0 or yb >= hauteur or xb >= largeur:
            continue
        if 4 * mm <= w <= 8 * mm and 4 * mm <= h <= 8 * mm and 0.75 <= w / h <= 1.33:
            remplissage = surfaces[numero] / (w * h)
            cx, cy = (xa + xb) / 2, (ya + yb) / 2
            pres_du_bord = min(cx, largeur - cx) < 0.15 * largeur or min(cy, hauteur - cy) < 0.15 * hauteur
            if 0.6 <= remplissage <= 0.9 and pres_du_bord:
                continue  # perforation de classeur
        x0, y0, x1, y1 = min(x0, xa), min(y0, ya), max(x1, xb), max(y1, yb)
    if x1 < 0:
        return None
    boite = [x0 / largeur - 0.02, y0 / hauteur - 0.02, x1 / largeur + 0.02, y1 / hauteur + 0.02]
    boite = [round(min(1.0, max(0.0, v)), 4) for v in boite]
    largeur_boite, hauteur_boite = boite[2] - boite[0], boite[3] - boite[1]
    if largeur_boite < 0.3 or hauteur_boite < 0.3:
        return None
    if largeur_boite > 0.97 and hauteur_boite > 0.97:
        return None
    return boite


def coupure(binaire, portees):
    """Milieu de la bande blanche entre deux systèmes la plus proche de 0,5 (fraction de la hauteur), ou None."""
    if len(portees.systemes) < 2:
        return None
    hauteur = binaire.shape[0]
    encre_par_rangee = binaire.sum(axis=1)
    candidats = []
    for avant, apres in itertools.pairwise(portees.systemes):
        y0 = int(portees.portees[avant[-1]].bas) + 1
        y1 = int(portees.portees[apres[0]].haut)
        if y1 - y0 < 3:
            continue
        bande = encre_par_rangee[y0:y1]
        vides = bande <= 1
        meilleur_debut, meilleure_longueur, debut = None, 0, None
        for rang, vide in enumerate(list(vides) + [False]):
            if vide and debut is None:
                debut = rang
            elif not vide and debut is not None:
                if rang - debut > meilleure_longueur:
                    meilleur_debut, meilleure_longueur = debut, rang - debut
                debut = None
        if meilleur_debut is None:
            milieu = y0 + int(np.argmin(bande))
        else:
            milieu = y0 + meilleur_debut + meilleure_longueur / 2
        candidats.append(milieu / hauteur)
    if not candidats:
        return None
    return round(min(candidats, key=lambda y: abs(y - 0.5)), 4)


# ---------------------------------------------------------------------------------------------
# Repères
# ---------------------------------------------------------------------------------------------


def vers_lecture(x, y, rotation):
    """Point du repère §5.5 -> point de la page tournée pour la lire (fractions)."""
    if rotation == 90:
        return 1 - y, x
    if rotation == 180:
        return 1 - x, 1 - y
    if rotation == 270:
        return y, 1 - x
    return x, y


def depuis_lecture(u, v, rotation):
    """Point de la page tournée pour la lire -> point du repère §5.5 (fractions)."""
    if rotation == 90:
        return v, 1 - u
    if rotation == 180:
        return 1 - u, 1 - v
    if rotation == 270:
        return 1 - v, u
    return u, v


def boite_depuis_lecture(boite, rotation):
    xa, ya = depuis_lecture(boite[0], boite[1], rotation)
    xb, yb = depuis_lecture(boite[2], boite[3], rotation)
    return [round(min(xa, xb), 4), round(min(ya, yb), 4), round(max(xa, xb), 4), round(max(ya, yb), 4)]


def boite_vers_lecture(boite, rotation):
    xa, ya = vers_lecture(boite[0], boite[1], rotation)
    xb, yb = vers_lecture(boite[2], boite[3], rotation)
    return [min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)]


# ---------------------------------------------------------------------------------------------
# Texte : lignes et blocs
# ---------------------------------------------------------------------------------------------


@dataclass
class Ligne:
    """Une ligne de texte (PDF ou OCR) dans le repère de lecture (fractions de la page)."""
    texte: str
    boite: list
    hauteur: float
    confiance: float
    source: str
    mots: list = field(default_factory=list)  # [(texte, boîte)] pour découper en blocs
    surete: list = field(default_factory=list)  # confiance de chaque mot lu par OCR


def _police_musicale(nom):
    nom = (nom or "").lower()
    return any(marque in nom for marque in POLICES_MUSICALES)


def caracteres_pdf(page, textpage, largeur_px, hauteur_px):
    """
    Caractères du texte du PDF : [(caractère, musical, boîte en fractions du repère §5.5, taille, généré)].
    La boîte est calculée comme le fait le rendu (rotation propre du PDF et CropBox comprises).
    """
    nombre = pdfium_c.FPDFText_CountChars(textpage)
    if nombre <= 0:
        return []
    caracteres = []
    tampon = ctypes.create_string_buffer(128)
    drapeaux = ctypes.c_int()
    gauche, bas, droite, haut = (ctypes.c_double() for _ in range(4))
    dx, dy = ctypes.c_int(), ctypes.c_int()
    matrice = pdfium_c.FS_MATRIX()
    polices = {}
    for index in range(nombre):
        code = pdfium_c.FPDFText_GetUnicode(textpage, index)
        genere = bool(pdfium_c.FPDFText_IsGenerated(textpage, index))
        if code in (0x0D, 0x0A):
            caracteres.append(("\n", False, None, 0.0, True))
            continue
        longueur = pdfium_c.FPDFText_GetFontInfo(textpage, index, tampon, 128, ctypes.byref(drapeaux))
        nom = tampon.raw[: max(0, longueur - 1)].decode("latin-1", errors="replace") if longueur else ""
        musical = polices.get(nom)
        if musical is None:
            musical = polices[nom] = _police_musicale(nom)
        if not pdfium_c.FPDFText_GetCharBox(textpage, index, gauche, droite, bas, haut):
            continue
        coins = []
        for px, py in ((gauche.value, haut.value), (droite.value, bas.value)):
            pdfium_c.FPDF_PageToDevice(page, 0, 0, largeur_px, hauteur_px, 0, px, py, dx, dy)
            coins.append((dx.value / largeur_px, dy.value / hauteur_px))
        boite = [min(coins[0][0], coins[1][0]), min(coins[0][1], coins[1][1]),
                 max(coins[0][0], coins[1][0]), max(coins[0][1], coins[1][1])]
        taille = pdfium_c.FPDFText_GetFontSize(textpage, index)
        # Taille imprimée : certains logiciels écrivent tout en taille 1 (ou 200) et agrandissent par la
        # matrice du texte.
        if not genere and pdfium_c.FPDFText_GetMatrix(textpage, index, matrice):
            taille *= math.hypot(matrice.c, matrice.d) or 1.0
        caracteres.append((chr(code) if code else "\x00", musical, boite, taille, genere))
    return caracteres


def qualite_texte(caracteres):
    """§5.6.3 (5) : part des caractères non blancs (hors polices musicales) qui sont du texte courant."""
    utiles = [c for c, musical, _b, _t, _g in caracteres if not musical and c.strip() and c != "\x00"]
    if not utiles:
        return 0.0
    bons = sum(1 for c in utiles if c.isalnum() or c in PONCTUATION_COURANTE)
    return round(bons / len(utiles), 3)


def sens_du_texte(caracteres):
    """
    Rotation (0, 90, 180 ou 270) à appliquer pour lire le texte du PDF, d'après la suite des caractères de ses
    mots ; None s'il y en a trop peu, s'ils ne vont pas dans le même sens, ou si rien n'y est un mot courant.
    """
    sens = {0: 0, 90: 0, 180: 0, 270: 0}
    for (avant, _m, a, _t, _g), (apres, _n, b, _u, _h) in itertools.pairwise(caracteres):
        if not a or not b or not avant.isalpha() or not apres.isalpha():
            continue
        dx, dy = (b[0] + b[2] - a[0] - a[2]) / 2, (b[1] + b[3] - a[1] - a[3]) / 2
        if max(abs(dx), abs(dy)) > 0.1:
            continue
        sens[(0 if dx > 0 else 180) if abs(dx) > abs(dy) else (270 if dy > 0 else 90)] += 1
    meilleur, total = max(sens, key=sens.get), sum(sens.values())
    if total < 20 or sens[meilleur] < 0.9 * total:
        return None
    return meilleur if contient_mot_du_lexique("".join(c[0] for c in caracteres)) else None


def lignes_pdf(caracteres, rotation, hauteur_page_pt, largeur_page_pt=None):
    """
    Regroupe les caractères en lignes (repère de lecture), en convertissant les bémols musicaux.
    La hauteur d'une ligne est la taille de sa police, en fraction de la hauteur de la page lue
    (largeur_page_pt : sa largeur, celle d'un A4 debout si elle n'est pas donnée).
    """
    largeur_page_pt = largeur_page_pt or hauteur_page_pt / math.sqrt(2)
    lignes = []
    courante = None
    saut = False  # pdfium a coupé la ligne : fin de mot seulement s'il y a un écart

    def fermer():
        nonlocal courante
        if courante and courante["texte"].strip():
            lignes.append(courante)
        courante = None

    def separer_mot():
        if courante is not None and courante["mots"][-1][0]:
            courante["texte"] += " "
            courante["mots"].append(["", None])

    for caractere, musical, boite, taille, genere in caracteres:
        if caractere == "\n":
            # pdfium coupe aussi les lignes à chaque changement de police (le bémol musical, par
            # exemple), ou au milieu d'un mot quand une capitale accentuée dépasse : on ne ferme la
            # ligne, ou le mot, que sur un critère de position, plus bas.
            saut = True
            continue
        if boite is None:
            continue
        boite = boite_vers_lecture(boite, rotation)
        hauteur = boite[3] - boite[1]
        if musical:
            code = ord(caractere) if caractere else 0
            # §5.6.3 (3) : un glyphe musical collé à un nom de note devient « b » (ou « # »).
            if courante is not None and code in BEMOLS | DIESES:
                texte = courante["texte"].rstrip()
                centre = (boite[1] + boite[3]) / 2
                dans_la_ligne = courante["boite"][1] <= centre <= courante["boite"][3]
                if dans_la_ligne and _NOTE_FINALE.search(texte) and -0.005 < boite[0] - courante["droite"] < 0.02:
                    signe = "#" if code in DIESES else "b"
                    while len(courante["mots"]) > 1 and not courante["mots"][-1][0]:
                        courante["mots"].pop()
                    courante["texte"] = texte + signe
                    courante["mots"][-1][0] = courante["mots"][-1][0].rstrip() + signe
            continue
        code = ord(caractere)
        if code < 0x20 or 0xE000 <= code <= 0xF8FF:
            continue
        if genere and caractere == " ":
            separer_mot()
            continue
        if saut and courante is not None and courante["texte"] \
                and boite[0] - courante["droite"] > ECART_DANS_UN_MOT * taille / largeur_page_pt:
            separer_mot()
        saut = False
        if courante is not None:
            centre = (boite[1] + boite[3]) / 2
            centre_ligne = (courante["boite"][1] + courante["boite"][3]) / 2
            hauteur_ligne = max(courante["boite"][3] - courante["boite"][1], hauteur, 1e-4)
            if abs(centre - centre_ligne) > 0.6 * hauteur_ligne or boite[0] < courante["droite"] - 0.02:
                fermer()
        if courante is None:
            courante = {"texte": "", "boite": list(boite), "droite": boite[2], "hauteurs": [], "mots": [["", None]]}
        if caractere == " ":
            separer_mot()
            continue
        # Un grand blanc horizontal sépare deux mots même sans espace dans le PDF. Il se mesure à la
        # hauteur de la ligne, pas à celle du signe : un trait d'union est haut de presque rien.
        hauteur_ligne = max(courante["boite"][3] - courante["boite"][1], hauteur, 0.004)
        if courante["texte"] and boite[0] - courante["droite"] > hauteur_ligne * 0.8:
            separer_mot()
        courante["texte"] += caractere
        mot = courante["mots"][-1]
        mot[0] += caractere
        mot[1] = list(boite) if mot[1] is None else [
            min(mot[1][0], boite[0]), min(mot[1][1], boite[1]), max(mot[1][2], boite[2]), max(mot[1][3], boite[3])
        ]
        courante["boite"] = [min(courante["boite"][0], boite[0]), min(courante["boite"][1], boite[1]),
                             max(courante["boite"][2], boite[2]), max(courante["boite"][3], boite[3])]
        courante["droite"] = max(courante["droite"], boite[2])
        if caractere.isalnum() and taille > 1.5:
            courante["hauteurs"].append(taille / hauteur_page_pt)
    fermer()
    resultat = []
    for ligne in lignes:
        mots = [(m[0], m[1]) for m in ligne["mots"] if m[0].strip() and m[1] is not None]
        if not mots:
            continue
        hauteur = statistics.median(ligne["hauteurs"]) if ligne["hauteurs"] else ligne["boite"][3] - ligne["boite"][1]
        resultat.append(Ligne(
            texte=" ".join(ligne["texte"].split()), boite=ligne["boite"], hauteur=hauteur, confiance=1.0,
            source="pdf", mots=mots,
        ))
    return resultat


_RE_MOT_PLAUSIBLE = re.compile(r"^[A-Za-zÀ-ÿ'’-]{3,}[.,;:]?$")


def _mot_plausible(texte):
    """Un mot qui a l'air d'un vrai mot : lettres seulement, voyelles et consonnes, pas de lettre triplée."""
    return bool(_RE_MOT_PLAUSIBLE.match(texte)) and bool(re.search(r"[aeiouyàâéèêëîïôöûü]", texte, re.I)) \
        and bool(re.search(r"[^aeiouyàâéèêëîïôöûü'’.,;:-]", texte, re.I)) and not re.search(r"(.)\1\1", texte)


def lignes_ocr(resultat, origine, taille_page):
    """
    Lignes de Tesseract (pixels d'une bande à 300 ppp) -> Ligne (fractions du repère de lecture).
    origine : coin haut gauche de la bande (pixels à 300 ppp) ; taille_page : (largeur, hauteur) à 300 ppp.
    """
    largeur_page, hauteur_page = taille_page
    ox, oy = origine
    lignes = []
    for ligne in resultat or []:
        mots = []
        for mot in ligne["mots"]:
            texte = mot["texte"].strip()
            if not texte:
                continue
            # Mots très douteux : bouts de notes ou de liaisons pris pour des lettres. Tesseract donne
            # parfois une confiance nulle à un mot bien lu : un mot d'allure normale est gardé.
            confiance = mot["confiance"]
            if confiance < 0.30 and not texte.isdigit():
                if not _mot_plausible(texte):
                    continue
                confiance = 0.5
            x0, y0, x1, y1 = mot["boite"]
            boite = [(x0 + ox) / largeur_page, (y0 + oy) / hauteur_page,
                     (x1 + ox) / largeur_page, (y1 + oy) / hauteur_page]
            mots.append((texte, boite, confiance))
        if not mots:
            continue
        confiance = sum(m[2] for m in mots) / len(mots)
        lettres = sum(1 for m in mots for c in m[0] if c.isalnum())
        if confiance < 0.5 and lettres < 3:
            continue
        boite = [min(m[1][0] for m in mots), min(m[1][1] for m in mots),
                 max(m[1][2] for m in mots), max(m[1][3] for m in mots)]
        # Taille approximative de la police : la boîte d'un mot couvre environ 80 % du corps.
        hauteur = statistics.median(m[1][3] - m[1][1] for m in mots) / 0.8
        lignes.append(Ligne(
            texte=" ".join(m[0] for m in mots), boite=boite, hauteur=hauteur, confiance=confiance,
            source="ocr", mots=[(m[0], m[1]) for m in mots], surete=[m[2] for m in mots],
        ))
    return lignes


def _corps(mot):
    """Hauteur des capitales d'un mot lu par OCR, d'après sa boîte ; None pour un signe ou un chiffre isolé."""
    texte, boite = mot
    nu = texte.strip(".,;:()|")
    if not any(c.isalnum() for c in nu) or (len(nu) == 1 and nu.isdigit()):
        return None  # la boîte d'un chiffre isolé prend souvent le trait ou le tampon voisin
    corps = boite[3] - boite[1]
    if not any(c.isupper() or c.isdigit() or c in "bdfhklitßàáâäèéêëìíîïòóôöùúûü" for c in texte):
        corps /= 0.72  # « com », « en » : que des lettres basses
    if any(c in "gjpqyç,;" for c in texte):
        corps *= 0.78
    return corps


def _changements_de_corps(mots):
    """
    Rangs où l'écriture change nettement de taille à côté d'une étiquette : l'étiquette, un tampon et un titre que
    l'OCR a lus d'une seule traite (« Bass in E♭ R.V.L. HARBOUR SONG »). Ailleurs, un changement de taille ne
    sépare rien : « Songs from THE HARBOUR », petites capitales, nom dont une lettre est mal cernée.
    """
    connus = [(rang, _corps(mot)) for rang, mot in enumerate(mots) if _corps(mot)]
    rangs, debut = [], 0
    for k in range(1, len(connus)):
        if max(connus[k][1], connus[k - 1][1]) < 1.4 * min(connus[k][1], connus[k - 1][1]):
            continue
        avant = statistics.median(c for _r, c in connus[max(debut, k - 3): k])
        apres = statistics.median(c for _r, c in connus[k: k + 3])
        if max(avant, apres) < 1.4 * min(avant, apres):
            continue
        # Les signes entre les deux mots restent du côté dont le blanc est le plus étroit.
        entre = range(connus[k - 1][0] + 1, connus[k][0] + 1)
        rangs.append(max(entre, key=lambda r: mots[r][1][0] - mots[r - 1][1][2]))
        debut = k
    bornes = [0, *rangs, len(mots)]
    etiquettes = [_est_une_etiquette(" ".join(m[0] for m in mots[a:b])) for a, b in itertools.pairwise(bornes)]
    return [rang for k, rang in enumerate(rangs) if etiquettes[k] or etiquettes[k + 1]]


def blocs_de_ligne(ligne, proportion=1.0):
    """
    Découpe une ligne en blocs aux grands blancs (instrument … numéro de page). proportion : hauteur de la
    page divisée par sa largeur ; en paysage, un même blanc est une plus petite part de la largeur.
    """
    if not ligne.mots:
        return [ligne]
    seuil = max(2.5 * ligne.hauteur * min(1.0, proportion), 0.03)
    ecarts = [b[1][0] - a[1][2] for a, b in itertools.pairwise(ligne.mots)]
    if len(ecarts) >= 5:
        # Dans une longue ligne, un blanc bien plus large que les autres sépare deux textes, même s'il est
        # assez étroit (étiquette, texte de commande et compositeur serrés sur une seule ligne).
        seuil = min(seuil, max(4 * statistics.median(ecarts), 1.3 * ligne.hauteur * proportion, 0.015))
    coupures = {rang + 1 for rang, ecart in enumerate(ecarts) if ecart > seuil}
    if ligne.source == "ocr":
        coupures.update(_changements_de_corps(ligne.mots))
    if not coupures:
        return [ligne]
    blocs = []
    for debut, fin in itertools.pairwise([0, *sorted(coupures), len(ligne.mots)]):
        groupe, surete = ligne.mots[debut:fin], ligne.surete[debut:fin]
        boite = [min(m[1][0] for m in groupe), min(m[1][1] for m in groupe),
                 max(m[1][2] for m in groupe), max(m[1][3] for m in groupe)]
        # Lu par OCR, chaque bloc a sa taille d'écriture et sa netteté : celles de la ligne les mélangent.
        hauteur = statistics.median(m[1][3] - m[1][1] for m in groupe) / 0.8 if surete else ligne.hauteur
        blocs.append(Ligne(texte=" ".join(m[0] for m in groupe), boite=boite, hauteur=hauteur,
                           confiance=sum(surete) / len(surete) if surete else ligne.confiance,
                           source=ligne.source, mots=groupe, surete=surete))
    return blocs


# ---------------------------------------------------------------------------------------------
# Lecture de l'en-tête (partagée avec le découpage)
# ---------------------------------------------------------------------------------------------

_RE_NOMBRE = re.compile(r"^[-–(]?\s*(\d{1,3})\s*[-–)]?$")
_RE_ACCORD = re.compile(
    r"^(?:[A-G]|Do|Ré|Re|Mi|Fa|Sol|La|Si)(?:#|b|♯|♭)?(?:m|min|maj|M|dim|aug|°|ø|Δ|\+|-|sus|add|alt)?\d{0,2}"
    r"(?:\(?(?:[#b♯♭+-]?\d{1,2}|sus[24]?|add\d+)\)?)*(?:/(?:[A-G]|Do|Ré|Re|Mi|Fa|Sol|La|Si)(?:#|b|♯|♭)?)?$"
)


def est_accord(jeton):
    """§5.6.6 : un jeton est un accord (« Am7 », « F#m7b5 », « Sol/Si »…)."""
    return bool(_RE_ACCORD.match(jeton))


def est_ligne_accords(texte):
    """§5.6.6 : au moins 2 jetons dont 60 % d'accords, ou au moins 3 barres « | » avec des accords entre elles."""
    jetons = texte.split()
    if texte.count("|") >= 3:
        morceaux = [m.strip() for m in texte.split("|")]
        if sum(1 for m in morceaux if m and all(est_accord(j) for j in m.split())) >= 2:
            return True
    jetons = [j for j in jetons if j != "|"]
    if len(jetons) < 2:
        return False
    return sum(1 for j in jetons if est_accord(j)) >= 0.6 * len(jetons)


_RE_ACCORD_NU = re.compile(r"([A-G]|Do|Ré|Re|Mi|Fa|Sol|La|Si)[1-5]?$")
_RANG_DES_NOTES = {"La": 0, "Si": 1, "Do": 2, "Ré": 3, "Re": 3, "Mi": 4, "Fa": 5, "Sol": 6}


def chiffrent_des_accords(textes):
    """
    Les lignes de jetons « A », « Am7 »… écrites au-dessus des portées chiffrent-elles des accords ? Oui dès
    qu'un accord est complet (« Am7 », « F# », « C/G »), que des lettres seules se suivent comme des accords
    (« C F G C ») ou que la même revient trois fois (« A A A »). Des lettres dans l'ordre (« A B C », « D E Presto »)
    sont les repères de répétition d'une partie d'instrument, où chacune ne sert qu'une fois.
    """
    seules = []
    for texte in textes:
        for jeton in texte.replace("|", " ").split():
            if not est_accord(jeton):
                continue
            nu = _RE_ACCORD_NU.match(jeton)
            if nu is None:
                return True
            seules.append(_RANG_DES_NOTES.get(nu.group(1), ord(nu.group(1)[0]) - ord("A")))
    if any(seules.count(rang) >= 3 for rang in set(seules)):
        return True
    # Do, ré, mi se suivent aussi : la gamme, comme l'alphabet, monte.
    montent = all(b >= a for a, b in itertools.pairwise(seules)) \
        or all(b == (a + 1) % 7 for a, b in itertools.pairwise(seules))
    return len(seules) >= 3 and not montent


def _accords_complets(textes):
    """Les accords écrits qui ne peuvent être que des accords (« Am7 », « F# »), pas une lettre seule."""
    return {jeton for texte in textes for jeton in corriger_alterations(texte).replace("|", " ").split()
            if est_accord(jeton) and not _RE_ACCORD_NU.match(jeton)}


def est_numero(texte):
    correspondance = _RE_NOMBRE.match(texte.strip())
    return int(correspondance.group(1)) if correspondance else None


MOTS_SECTION = {
    "intro", "introduction", "couplet", "refrain", "pont", "coda", "outro", "verse", "chorus", "bridge",
    "strophe", "ritornello", "strofa", "estribillo", "estrofa", "solo", "grille",
}

_SECTIONS = MOTS_SECTION | TEMPOS | {
    "trio", "finale", "final", "fine", "fin", "minore", "maggiore", "mineur", "majeur", "grandioso", "stretto", "cadenza",
    "cadence", "interlude", "reprise", "variation", "var", "theme", "tema", "strain", "episode", "segue", "da", "capo", "dc",
    "ds", "al", "i", "ii", "iii", "iv", "v", "vi",
}


def _est_une_section(texte):
    """« TRIO », « Trio II », « Andante » : le titre d'un passage de la même partie."""
    mots = [m for m in normaliser(texte).split() if not m.isdigit()]
    return all(m in _SECTIONS for m in mots)


# Mots qui complètent une étiquette sans rien changer à l'instrument (« Cor en Fa 1 - Partie principale »).
# Pas d'article : « Le Carillon », « Les Trompettes de la nuit » sont des titres.
_COMPLEMENTS = {
    "partie", "parties", "part", "parts", "stimme", "parte", "parti", "voce", "voix", "pupitre", "no", "nr", "n",
    "principal", "principale", "solo", "soli", "soliste", "tutti", "tous", "ad", "lib", "libitum", "facultatif",
    "facultative", "optional", "optionnel", "optionnelle", "opt", "divisi", "div", "obligato", "lead",
}


def _mots_de_trop(lu):
    """Mots d'une étiquette lue qui n'ont rien à y faire."""
    return [m for m in lu["reste"].split() if m not in _COMPLEMENTS]


def _etiquette_nette(lu):
    """Une étiquette lue presque sans reste (pour ne pas prendre « Concerto pour trompette » pour un titre)."""
    return lu is not None and lu["confiance"] >= 0.6 and (len(lu["reste"].split()) <= 1 or not _mots_de_trop(lu))


def _est_une_etiquette(texte):
    lu = lire_etiquette(texte)
    return _etiquette_nette(lu) and not _mots_de_trop(lu)


_RE_MORCEAUX = re.compile(r"\s+[-–—•·]\s+|\s*\|\s*")
# Le numéro est détaché du texte : « Cor en Fa 1-2 » est un pupitre double.
_RE_NUMERO_FINAL = re.compile(r"^(.*[^\W\d_].*?)(?:\s+[-–—]|\s*\|)\s*(\d{1,3})\s*[-–—]?$")
_RE_NUMERO_INITIAL = re.compile(r"^[-–—]?\s*(\d{1,3})(?:\s+[-–—]|\s*\|)\s*(.*[^\W\d_].*)$")
_RE_ANNOTATION = re.compile(r"\s*[(\[]([^()\[\]:]*):([^()\[\]]*)[)\]]\s*$")
_MOTS_DE_PLAN = {"plan", "structure", "forme", "form", "schema", "aufbau", "ablauf", "struttura", "estructura", "forma"}
_RE_SECTIONS = re.compile(r"\s*(?:[A-H]['’\d]*[\s,/–-]*){3,}")  # « AABA », « A-B-A-C »


def _peut_etre_le_titre_courant(morceau):
    """Un morceau d'en-tête courant qui peut être le titre : ni étiquette, ni son complément, ni crédit, ni tempo."""
    return sum(c.isalpha() for c in morceau) >= 3 and not _est_une_etiquette(morceau) and lire_credit(morceau) is None \
        and not est_un_tempo(morceau) and any(m not in _COMPLEMENTS for m in normaliser(morceau).split())


def lire_entete_courant(texte, suite=False):
    """
    En-tête courant « Titre - Instrument[ - Éditeur - référence] » (§5.6.5, point 5) : renvoie {"titre",
    "instrument", "net"} quand un des morceaux est une étiquette nette, sinon None. « Clarinette en Sib - 2ème »
    est une étiquette entière, pas un titre. « net » : l'étiquette porte une tonalité ou un pupitre, ou la page
    est numérotée 2, 3… (suite) ; sinon le nom d'instrument peut être au titre (« Tambourin - Danse
    provençale »), qui n'est jamais pris après lui.
    """
    morceaux = [m.strip() for m in _RE_MORCEAUX.split(texte or "") if m.strip()]
    if len(morceaux) < 2 or _est_une_etiquette(texte):
        return None
    for rang, morceau in enumerate(morceaux):
        lu = lire_etiquette(morceau)
        if lu is None or lu["reste"] or lu["confiance"] < 0.6:
            continue
        net = suite or lu["tonalite_ecrite"] or bool(lu["pupitre"])
        if not rang and not net:
            return None
        titre = next((m for m in morceaux[:rang] or morceaux[rang + 1:] if _peut_etre_le_titre_courant(m)), None)
        return {"titre": titre, "instrument": lu, "net": net} if titre else None
    return None


def _sans_numero_de_page(texte):
    """« Eb baritone sax. - 2 » -> (« Eb baritone sax. », 2) ; (texte, None) sans numéro."""
    trouve = _RE_NUMERO_FINAL.match(texte.strip())
    if trouve:
        return trouve.group(1), int(trouve.group(2))
    trouve = _RE_NUMERO_INITIAL.match(texte.strip())
    if trouve:
        return trouve.group(2), int(trouve.group(1))
    return texte, None


def nettoyer_titre(texte):
    """Titre sans les traits de bord ni l'annotation « (Plan : AABA) » qui le suit."""
    texte = re.sub(r"(?<=\w) -(?=\w)", "-", texte)  # « REVENEZ -NOUS » : espace de trop avant le trait d'union
    trouve = _RE_ANNOTATION.search(texte)
    if trouve and (_MOTS_DE_PLAN & set(normaliser(trouve.group(1)).split()) or _RE_SECTIONS.fullmatch(trouve.group(2))):
        texte = texte[: trouve.start()] or texte  # « (Acte I : Le bal) » reste au titre
    # Trait d'un cadre ou d'un tampon lu devant le titre (« ——— Harbour Song », « {=== Harbour Song »).
    propre = re.sub(r"^(?:[—_=|{}<>~]+\s*)+(?=\w)", "", texte)
    return propre.strip(" |_") or texte.strip()


def _reunir(haut, bas):
    """Deux blocs l'un sous l'autre, lus comme un seul."""
    boite = [min(haut.boite[0], bas.boite[0]), haut.boite[1], max(haut.boite[2], bas.boite[2]), bas.boite[3]]
    return Ligne(texte=f"{haut.texte.strip()} {bas.texte.strip()}", boite=boite, hauteur=max(haut.hauteur, bas.hauteur),
                 confiance=min(haut.confiance, bas.confiance), source=haut.source, mots=haut.mots + bas.mots,
                 surete=haut.surete + bas.surete)


def _juste_dessous(bloc, blocs, ecart=1.0):
    """Le bloc placé juste sous un autre (écart en hauteurs de ligne), le plus proche, ou None."""
    dessous = [
        b for b in blocs
        if b is not bloc and b.boite[1] >= bloc.boite[3] - 0.4 * bloc.hauteur
        and b.boite[1] - bloc.boite[3] <= ecart * max(bloc.hauteur, b.hauteur)
        and min(b.boite[2], bloc.boite[2]) > max(b.boite[0], bloc.boite[0])
    ]
    return min(dessous, key=lambda b: b.boite[1], default=None)


def reunir_etiquettes(blocs):
    """
    Étiquette écrite sur deux lignes, alignées à gauche (« Saxophone » puis « baryton » dessous) : les
    deux blocs n'en font qu'un quand, ensemble, ils disent plus que chacun d'eux, sans mot de trop. Une
    étiquette déjà complète n'avale jamais la ligne d'en dessous (« Allegro », « Solo », un numéro).
    """
    for haut in sorted(blocs, key=lambda b: b.boite[1]):
        bas = _juste_dessous(haut, blocs)
        if bas is None or abs(bas.boite[0] - haut.boite[0]) > 0.02 or est_numero(bas.texte) is not None \
                or not 0.5 <= bas.hauteur / max(haut.hauteur, 1e-6) <= 2 or len(bas.texte.strip()) < 2:
            continue
        ensemble = lire_etiquette(f"{haut.texte} {bas.texte}")
        if ensemble is None or ensemble["reste"]:
            continue
        lu_haut, lu_bas = lire_etiquette(haut.texte), lire_etiquette(bas.texte)
        seuls = {lu["instrument"] for lu in (lu_haut, lu_bas) if lu}
        tonalite = lu_haut is not None and lu_bas is None and ensemble["confiance"] > lu_haut["confiance"] \
            and ensemble["pupitre"] != "solo"
        if ensemble["instrument"] not in seuls or tonalite:
            reuni = _reunir(haut, bas)
            return reunir_etiquettes([reuni if b is haut else b for b in blocs if b is not bas])
    return blocs


_RE_SECOND_INSTRUMENT = re.compile(r"\s*(?:\(.*\)\s*$|(?:or|ou|oder|ossia)\s)", re.IGNORECASE)
_RE_DEUX_PUPITRES = re.compile(r"\s*[1-4]\s*(?:&|\+|et|and|und|e|y)\s*[1-4]\s*")


def lire_entete(blocs, contenu, limite_numero=None, courant=False, pied=False):
    """
    Interprète les blocs d'en-tête d'une page (repère de lecture) :
    {"titre", "compositeur", "parolier", "arrangeur", "instrument" (lecture d'étiquette + texte), "numero",
    "tonalite" (« Solo Part in C » : une tonalité sans instrument), "surete_compositeur" (OCR)}.
    contenu : boîte [x0, y0, x1, y1] de l'encre de la page (repère de lecture).
    limite_numero : un nombre plus bas que cette ordonnée est un numéro de mesure, pas de page.
    courant : page qui en suit une autre : « Instrument - 2 » y porte un numéro de page. pied : idem, et
    un numéro de page peut y être à n'importe quelle hauteur.
    """
    x_gauche, x_droite = contenu[0], contenu[2]
    largeur = max(x_droite - x_gauche, 0.2)
    centre_page = (x_gauche + x_droite) / 2
    # Licence, copyright, texte de commande : ni titre, ni nom, ni étiquette. Mais un logo rond devant
    # une étiquette est lu « © » par l'OCR.
    blocs = reunir_etiquettes([b for b in blocs if not est_mention_legale(b.texte) or _est_une_etiquette(b.texte)])
    formations = noms_des_formations()
    hauteurs = [b.hauteur for b in blocs if b.texte.strip()]
    hauteur_mediane = statistics.median(hauteurs) if hauteurs else 0.0
    credits = {id(b): lire_credit(b.texte) for b in blocs}

    def hors_credit(bloc):
        """« Clarinette en Sib 1 (arr. J. Duroc) » -> « Clarinette en Sib 1 » ; « » pour « Arranged by… »."""
        credit = credits[id(bloc)]
        return bloc.texte if credit is None or (credit["douteux"] and not credit["avant"]) else credit["avant"]

    def position(bloc):
        milieu = (bloc.boite[0] + bloc.boite[2]) / 2
        if bloc.boite[2] - bloc.boite[0] >= 0.4 * largeur and abs(milieu - centre_page) < 0.06 * largeur:
            return "centre"  # un long titre commence près de la marge gauche
        if bloc.boite[0] - x_gauche < 0.12 * largeur and milieu < centre_page:
            return "gauche"
        if x_droite - bloc.boite[2] < 0.08 * largeur and milieu > centre_page:
            return "droite"
        if abs(milieu - centre_page) < 0.12 * largeur:
            return "centre"
        return "autre"

    resultat = {"titre": None, "titre_bloc": None, "compositeur": None, "parolier": None, "arrangeur": None,
                "instrument": None, "instrument_bloc": None, "numero": None, "courant": False, "groupe": None,
                "tonalite": None, "surete_compositeur": None}
    # Numéro de page : un nombre seul dans un coin, ou centré, en haut de l'en-tête (plus bas, c'est un
    # numéro de mesure ou de repère).
    haut = min((b.boite[1] for b in blocs), default=0.0)
    for bloc in blocs:
        numero = est_numero(bloc.texte)
        if limite_numero is not None and bloc.boite[3] > limite_numero:
            continue
        if not pied and bloc.boite[1] > haut + ECART_NUMERO_PAGE:
            continue
        if numero is not None and position(bloc) in ("gauche", "droite", "centre") and 0 < numero < 1000:
            resultat["numero"] = numero
            break

    courants = {id(b): lire_entete_courant(hors_credit(b), suite=(resultat["numero"] or 0) >= 2) for b in blocs}
    for bloc in blocs:
        lu = courants[id(bloc)]
        # « Danse provençale - Tambourin », et ailleurs « Clarinette en Sib 1 » : un titre entier.
        if lu is not None and not lu["net"] \
                and any(b is not bloc and courants[id(b)] is None and _est_une_etiquette(hors_credit(b)) for b in blocs):
            courants[id(bloc)] = None
    lectures = {id(b): courants[id(b)]["instrument"] if courants[id(b)] else lire_etiquette(hors_credit(b)) for b in blocs}

    # Titre : la ligne centrée la plus grosse qui n'est ni un crédit, ni une étiquette, ni un tempo.
    def au_centre(bloc):
        return position(bloc) == "centre" and est_numero(bloc.texte) is None \
            and (courants[id(bloc)] is not None or not _etiquette_nette(lectures[id(bloc)])) \
            and not est_ligne_accords(bloc.texte)

    def est_un_credit(bloc):
        return credits[id(bloc)] is not None and not credits[id(bloc)]["avant"]

    plus_gros = max((b.hauteur for b in blocs if au_centre(b) and not est_un_credit(b)), default=0.0)

    def peut_etre_titre(bloc):
        # « Musique de Nuit », « Selections from… » : un titre si rien d'autre au centre n'est écrit aussi gros.
        if est_un_credit(bloc) and (not credits[id(bloc)]["douteux"] or bloc.hauteur <= 1.02 * plus_gros):
            return False
        return au_centre(bloc)

    candidats = [
        b for b in blocs
        if peut_etre_titre(b) and len(b.texte) >= 3 and sum(c.isalpha() for c in b.texte) >= 3
        and not _accords_complets([b.texte] if len(b.texte.split()) == 1 else [])
        and b.hauteur >= 0.009
        and (len(hauteurs) < 3 or b.hauteur >= 1.15 * hauteur_mediane
             or (b.hauteur >= 0.98 * max(hauteurs) and b.hauteur >= 1.15 * min(hauteurs)))
        # Lu par OCR, un titre doit être lu nettement : au-dessus d'un conducteur, les nuances et
        # les signes donnent des « mots » peu sûrs (« ORIO NE ») qui ne sont pas des titres.
        and (b.source != "ocr" or b.confiance >= CONFIANCE_TITRE_OCR)
    ]
    def tempo_en_titre(bloc):
        # « Misterioso » : le titre d'une pièce, écrit plus gros que tout le reste et plus haut que le nom de l'auteur ou
        # que le sous-titre. Un tempo est le dernier texte avant la musique.
        autres = [b for b in blocs if b is not bloc and b.texte.strip()]
        return not courant and not RE_METRONOME.search(bloc.texte) and bloc.boite[1] <= haut + 0.05 \
            and all(bloc.hauteur >= 1.1 * b.hauteur for b in autres) and any(b.boite[1] > bloc.boite[1] for b in autres)

    candidats = [b for b in candidats if not n_est_qu_un_tempo(b.texte) or tempo_en_titre(b)]
    # Le nom de la formation, imprimé ou tamponné en tête de la partie, n'est pas le titre.
    candidats = [b for b in candidats if not est_une_formation_connue(b.texte, formations)] or candidats
    if not candidats and blocs:
        # Tailles trop proches pour trancher (même police partout, ou hauteurs d'OCR imprécises) :
        # le titre est alors le plus haut des blocs centrés qui ne sont ni étiquette, ni tempo…
        candidats = [
            b for b in blocs
            if peut_etre_titre(b) and b.confiance >= 0.75 and b.boite[1] <= haut + 0.06
            and sum(c.isalpha() for c in b.texte) >= 4 and not est_un_tempo(b.texte)
        ]
        candidats = sorted(candidats, key=lambda b: b.boite[1])[:1]
    if candidats:
        bloc = max(candidats, key=lambda b: (round(b.hauteur, 3), -b.boite[1]))
        texte = bloc.texte
        if courants[id(bloc)] is not None:
            texte = courants[id(bloc)]["titre"]
            resultat["courant"] = True
        elif credits[id(bloc)] is not None and credits[id(bloc)]["avant"]:
            texte = credits[id(bloc)]["avant"]  # « Harbour Song - arr. Jean Duroc »
        resultat["titre"] = nettoyer_titre(texte)
        resultat["titre_bloc"] = bloc
    if (courant or pied) and resultat["titre"] is None:
        for bloc in blocs:
            texte, numero = _sans_numero_de_page(hors_credit(bloc))
            lu = lire_etiquette(texte) if numero is not None else None
            if _etiquette_nette(lu) and resultat["numero"] in (None, numero):
                lectures[id(bloc)] = lu
                resultat["numero"] = resultat["numero"] or numero

    compositeur_bloc = _lire_credits(resultat, blocs, credits, lectures, position, formations)
    # Instrument : bloc aligné à gauche d'abord, puis les autres (en-tête courant « numéro … instrument »).
    ordre = {"gauche": 0, "droite": 1, "centre": 2, "autre": 3}
    meilleur = None
    for bloc in blocs:
        lu = lectures[id(bloc)]
        if lu is None or (bloc is resultat["titre_bloc"] and courants[id(bloc)] is None):
            continue
        if bloc is compositeur_bloc and not _etiquette_nette(lu):
            continue
        if position(bloc) != "gauche" and _mots_de_trop(lu):
            # Hors de la place habituelle de l'étiquette, il faut une étiquette sans mot de trop
            # (« Basse Ville » aligné à droite est un nom d'artiste, pas une guitare basse).
            continue
        if bloc.source == "ocr" and _sigle_douteux(lu):
            # « Ss », « As » : deux lettres lues dans des notes ou un tampon, plus souvent qu'un instrument.
            lu = lectures[id(bloc)] = dict(lu, confiance=round(0.5 * lu["confiance"], 3))
        # « (Triangle) », « ou Hautbois » : le second instrument d'une étiquette écrite à part.
        second = bool(_RE_SECOND_INSTRUMENT.match(bloc.texte)) or lu["confiance"] < 0.5
        # « Percussion 1 », et « Batterie » dessous : le nom de la partie est celui qui porte le numéro.
        cle = (second, ordre[position(bloc)], -lu["confiance"] * bloc.confiance * (1 if lu["pupitre"] else 0.9))
        if meilleur is None or cle < meilleur[0]:
            meilleur = (cle, bloc, lu)
    if meilleur:
        resultat["instrument"] = meilleur[2]
        resultat["instrument_bloc"] = meilleur[1]
        a_cote = (b for b in blocs if abs(b.boite[1] - meilleur[1].boite[1]) <= 0.04
                  and b.boite[0] - meilleur[1].boite[2] <= 0.1 and meilleur[1].boite[0] - b.boite[2] <= 0.1)
        double = next((b for b in a_cote if _RE_DEUX_PUPITRES.fullmatch(b.texte)), None)
        if double is not None and not meilleur[2]["pupitre"]:  # « Trombone », et « 3 & 4 » écrit à part
            resultat["instrument"] = dict(meilleur[2], pupitre=normaliser_pupitre(double.texte))
    else:
        morceaux = [m for b in blocs for m in b.texte.split("|")]
        resultat["tonalite"] = next((n for n in map(lire_tonalite_seule, morceaux) if n), None)
    return resultat


def _lire_credits(resultat, blocs, credits, lectures, position, formations=()):
    """
    Compositeur, parolier et arrangeur (§5.6.2) : les rôles écrits d'abord (« Music by », « Paroles : »,
    « Arrgt »…), où qu'ils soient ; à défaut de compositeur annoncé, le premier nom aligné à droite.
    Complète « resultat » et renvoie le bloc du compositeur (None s'il est annoncé par un rôle). Un nom de
    groupe (« Les Rameurs ») est gardé à part, dans « groupe » : il n'est l'auteur que d'un morceau pop.
    """
    champs = {"compositeur": ("compositeur",), "parolier": ("parolier",), "auteurs": ("compositeur", "parolier"),
              "arrangeur": ("arrangeur",)}
    dans_l_ordre = [b for b in sorted(blocs, key=lambda b: b.boite[1]) if b is not resultat["titre_bloc"]]
    pris = set()

    def est_un_nom(bloc):
        return credits[id(bloc)] is None and est_numero(bloc.texte) is None and id(bloc) not in pris \
            and not _etiquette_nette(lectures[id(bloc)]) and not est_ligne_accords(bloc.texte) \
            and not est_un_tempo(bloc.texte) and ressemble_a_un_nom(bloc.texte) \
            and not est_une_formation_connue(bloc.texte, formations, tampon=True) \
            and (bloc.source != "ocr" or bloc.confiance >= CONFIANCE_NOM_OCR)

    def surete(bloc):
        resultat["surete_compositeur"] = round(bloc.confiance, 2) if bloc.source == "ocr" else None

    for bloc in [*dans_l_ordre, *(b for b in blocs if b is resultat["titre_bloc"])]:
        credit = credits[id(bloc)]
        if credit is None or (credit["douteux"] and bloc is resultat["titre_bloc"]):
            continue
        for role, nom in credit["roles"]:
            if role not in champs:
                continue
            suivant = None
            if not nom:  # « Paroles & Musique : » : le nom est à la ligne suivante
                suivant = _juste_dessous(bloc, dans_l_ordre, ecart=1.5)
                if suivant is None or not est_un_nom(suivant):
                    continue
                pris.add(id(suivant))
                nom = nettoyer_noms(suivant.texte)
            for champ in champs[role]:
                if champ == "compositeur" and nom and not resultat[champ]:
                    surete(bloc if suivant is None else suivant)
                resultat[champ] = resultat[champ] or nom or None
    if resultat["compositeur"] is not None:
        return None
    for bloc in dans_l_ordre:
        credit = credits[id(bloc)]
        # « Ada Fontaine, » juste au-dessus de « arranged by Jean Duroc » : la suite d'une même phrase.
        dessous = _juste_dessous(bloc, dans_l_ordre) if bloc.texte.rstrip().endswith(",") else None
        annonce = dessous is not None and credits[id(dessous)] is not None and not credits[id(dessous)]["avant"]
        if position(bloc) != "droite" and not annonce:
            continue
        if credit is not None and credit["avant"] and ressemble_a_un_nom(credit["avant"]) \
                and not _etiquette_nette(lectures[id(bloc)]):
            resultat["compositeur"] = nettoyer_noms(credit["avant"]) or None  # « Ada Fontaine / Arrgt Jean Duroc »
            surete(bloc)
            return bloc
        if est_un_nom(bloc) and est_un_groupe(bloc.texte):
            if not est_une_formation(bloc.texte):
                resultat["groupe"] = resultat["groupe"] or nettoyer_noms(bloc.texte) or None
        elif est_un_nom(bloc):
            resultat["compositeur"] = nettoyer_noms(bloc.texte) or None
            surete(bloc)
            return bloc
    return None


def contient_mot_du_lexique(texte):
    """Au moins un mot de 3 lettres ou plus du lexique (instruments, mots courants, mots plausibles)."""
    for mot in normaliser(texte).split():
        if len(mot) < 3 or not mot.isalpha():
            continue
        if mot in MOTS_COURANTS or mot in _lexique_instruments():
            return True
    # Mots « plausibles » écrits proprement (Capitale puis minuscules, ou tout en minuscules).
    for mot in re.findall(r"[A-Za-zÀ-ÿ]{4,}", texte):
        if (mot.islower() or (mot[0].isupper() and mot[1:].islower())) and re.search(r"[aeiouyàâéèêëîïôöûü]", mot, re.I) \
                and re.search(r"[^aeiouyàâéèêëîïôöûü]", mot, re.I) and not re.search(r"(.)\1\1", mot):
            return True
    return False


_cache_lexique = {"mots": None}


def _lexique_instruments():
    if _cache_lexique["mots"] is None:
        from bibliotheque.models import Instrument

        mots = set()
        for nom, synonymes in Instrument.objets_actifs.values_list("nom", "synonymes"):
            for forme in [nom, *(synonymes or [])]:
                mots.update(m for m in normaliser(forme).split() if len(m) >= 3)
        _cache_lexique["mots"] = mots
    return _cache_lexique["mots"]


# ---------------------------------------------------------------------------------------------
# Analyse d'une page (première passe : image, texte du PDF, demandes d'OCR)
# ---------------------------------------------------------------------------------------------


@dataclass
class _Page:
    index: int
    resultat: dict
    rotation: int = 0
    rotations_possibles: tuple = (0,)
    lignes: list = field(default_factory=list)  # lignes de texte, repère de lecture
    zones: dict = field(default_factory=dict)  # nom -> [y0, y1] (fractions, repère de lecture)
    zones_droite: dict = None  # page double : les mêmes pour la page de droite, « zones » étant celles de gauche
    contenu: list = field(default_factory=lambda: [0.0, 0.0, 1.0, 1.0])
    demandes: list = field(default_factory=list)  # bandes à lire par OCR
    portees: object = None
    cles: tuple = (None, None)  # part des portées à clé de sol : dans ce sens, dans l'autre
    indecis: bool = False  # le sens de la page dépend de son en-tête, à lire dans les deux sens
    sens_mesure: int = None  # rotation que donne l'encre des clés quand l'en-tête doit encore trancher
    retraits: tuple = (None, None)  # (x du premier système, x des autres)
    retraits_retournes: tuple = (None, None)  # les mêmes, si la page est lue dans l'autre sens
    rangs_sans_portee: bool = False
    mesures: dict = None  # haut, bas, interligne (fractions) des portées, pour les zones
    precedente: object = None  # _Page de la page précédente (sens à reprendre si l'on hésite)
    moities: float = None  # page double : abscisse (fraction) de la bande blanche du milieu
    proportion: float = 1.0  # hauteur / largeur de la page lue
    milieux: list = field(default_factory=list)  # grands blancs entre deux portées : [y0, y1] (§5.6.5, point 9)
    lignes_milieu: list = field(default_factory=list)  # leur texte
    entete_courant: bool = False  # « Titre - Instrument - … » en haut de la page
    hauteur_etiquette: float = 0.0  # hauteur d'écriture de l'étiquette retenue (fraction de la page)


def ppp_plafonne(largeur_pt, hauteur_pt, ppp):
    """
    La résolution de rendu d'une page, abaissée si l'image dépasserait PIXELS_MAX_RENDU : une page
    démesurée (affiche, photo qui déclare une taille physique d'un mètre) est rendue moins finement
    plutôt que de dépasser la mémoire du worker. Une page A2 à 300 ppp passe encore entière.
    """
    pixels = max(1.0, largeur_pt * ppp / 72) * max(1.0, hauteur_pt * ppp / 72)
    if pixels <= PIXELS_MAX_RENDU:
        return ppp
    return ppp * math.sqrt(PIXELS_MAX_RENDU / pixels)


def _image_page(page, ppp):
    largeur_pt, hauteur_pt = page.get_size()
    ppp = ppp_plafonne(largeur_pt, hauteur_pt, ppp)
    return page.render(scale=ppp / 72, grayscale=True).to_pil().convert("L")


def _texte_d_objet(objet, textpage):
    longueur = pdfium_c.FPDFTextObj_GetText(objet, textpage, None, 0)
    if longueur <= 2:
        return ""
    tampon = ctypes.create_string_buffer(longueur)
    pdfium_c.FPDFTextObj_GetText(objet, textpage, ctypes.cast(tampon, ctypes.POINTER(pdfium_c.FPDF_WCHAR)), longueur)
    return tampon.raw[:longueur - 2].decode("utf-16-le", errors="ignore")


def _page_en_image(page):
    """Une image couvre presque toute la page : un scan, dont le texte éventuel a été ajouté par-dessus."""
    largeur, hauteur = page.get_size()
    for objet in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE], max_depth=2):
        gauche, bas, droite, haut = objet.get_bounds()
        if (droite - gauche) * (haut - bas) >= 0.8 * largeur * hauteur:
            return True
    return False


def _est_un_filigrane(ligne, hauteur_pt, sur_image):
    """
    Ligne minuscule qui traverse la moitié de la page (un tiers sur un scan, où tout texte est ajouté) : une
    licence, quels que soient ses mots, sauf un en-tête courant (« Titre - Instrument - Éditeur »).
    """
    return ligne.hauteur * hauteur_pt <= TAILLE_FILIGRANE and any(
        b.boite[2] - b.boite[0] >= PART_FILIGRANE[sur_image] and lire_entete_courant(b.texte) is None
        for b in blocs_de_ligne(ligne))


def retirer_filigranes(page, sur_image=False):
    """
    Retire de la page ouverte en mémoire (jamais du fichier) les textes de licence imprimés par-dessus
    l'en-tête, avant d'en faire une image à lire : mêlés aux lettres, ils empêchaient de les reconnaître.
    Un filigrane est une ligne minuscule (8 points au plus) qui traverse au moins la moitié de la page, en
    haut, en bas ou dans une marge, et dont le texte est une mention légale. Si ce texte est illisible
    (police sans table de caractères), il faut 6,5 points au plus et 70 % de la page : ni un titre, ni un
    nom, ni une étiquette ne sont écrits ainsi. sur_image : la partition est une image, n'importe quel texte
    de cette taille, long d'un tiers de la page, a été ajouté par-dessus. Renvoie le nombre d'objets retirés.
    """
    largeur, hauteur = page.get_size()
    if page.get_rotation() in (90, 270):
        largeur, hauteur = hauteur, largeur  # les objets sont dans le repère d'avant la rotation
    taille = ctypes.c_float()
    lignes = {}
    textpage = page.get_textpage()
    try:
        for objet in page.get_objects(max_depth=1):
            if objet.type != pdfium_c.FPDF_PAGEOBJ_TEXT or not pdfium_c.FPDFTextObj_GetFontSize(objet, taille):
                continue
            matrice = objet.get_matrix()
            if not 0 < taille.value * math.hypot(matrice.c, matrice.d) <= TAILLE_FILIGRANE:
                continue
            gauche, bas, droite, haut = objet.get_bounds()
            couche = abs(matrice.a) >= abs(matrice.b)  # ligne horizontale, ou verticale dans une marge
            # Les morceaux d'une même ligne ont la même ligne de base.
            cle = (couche, round((matrice.f if couche else matrice.e) / 1.5))
            corps = taille.value * math.hypot(matrice.c, matrice.d)
            lignes.setdefault(cle, []).append(
                (objet, gauche, bas, droite, haut, _texte_d_objet(objet, textpage), corps))
    finally:
        textpage.close()  # avant de retirer un objet : PDFium l'exige
    retires = 0
    for (couche, _base), objets in lignes.items():
        x0, y0 = min(o[1] for o in objets), min(o[2] for o in objets)
        x1, y1 = max(o[3] for o in objets), max(o[4] for o in objets)
        longueur, cote = (x1 - x0, largeur) if couche else (y1 - y0, hauteur)
        milieu, etendue = ((y0 + y1) / 2, hauteur) if couche else ((x0 + x1) / 2, largeur)
        if longueur < PART_FILIGRANE[sur_image] * cote or 0.15 * etendue < milieu < 0.85 * etendue:
            continue
        objets.sort(key=lambda o: o[1] if couche else o[2])
        textes = [o[5] for o in objets]
        mots = [m for m in " ".join(textes).split() if len(m) >= 3]
        illisible = sum(map(_mot_plausible, mots)) < 0.4 * max(1, len(mots))
        if not (sur_image or est_mention_legale(" ".join(textes)) or est_mention_legale("".join(textes))
                or (illisible and longueur >= 0.7 * cote and max(o[6] for o in objets) <= 6.5)):
            continue
        for objet, *_reste in objets:
            page.remove_obj(objet)
            retires += 1
    return retires


def _boite_encre(binaire, sans_poussiere=False):
    """
    Boîte de l'encre (fractions) d'un tableau booléen, ou None. sans_poussiere : les points isolés
    (grain d'un scan) sont d'abord retirés.
    """
    if sans_poussiere and binaire.size:
        binaire = ndimage.binary_opening(binaire, structure=np.ones((2, 2), dtype=bool))
    lignes = np.nonzero(binaire.any(axis=1))[0]
    colonnes = np.nonzero(binaire.any(axis=0))[0]
    if not len(lignes):
        return None
    hauteur, largeur = binaire.shape
    return [colonnes[0] / largeur, lignes[0] / hauteur, (colonnes[-1] + 1) / largeur, (lignes[-1] + 1) / hauteur]


def _orientation_par_portees(gris_redresse, image_fine):
    """
    Binarise, détecte les portées et renvoie (binaire, portées, rapport des clés). Un conducteur imprimé très
    serré (un interligne de 4 ou 5 pixels à 150 ppp) se relit sur la page à 300 ppp, donnée par image_fine().
    """
    binaire = retirer_bords(binariser(gris_redresse))
    portees = detecter_portees(binaire)
    if portees.incertaines:
        fines = detecter_portees(retirer_bords(binariser(image_fine())))
        if sum(len(p.lignes) == 5 for p in fines.portees) > sum(len(p.lignes) == 5 for p in portees.portees):
            portees = fines.a_l_echelle(binaire.shape[1], binaire.shape[0])
    if not portees.portees:
        portees = portees_d_une_ligne(binaire) or portees
    return binaire, portees, rapport_cles(binaire, portees)


def effacer_cadres(bande):
    """
    Efface d'une bande à lire les traits qui gênent Tesseract : cadres autour d'une étiquette,
    soulignés, soufflets (composantes grandes mais presque vides). Renvoie une nouvelle image.
    """
    tableau = np.asarray(bande, dtype=np.uint8)
    seuil = seuil_otsu(tableau)
    if seuil is None:
        return bande
    encre = tableau <= seuil
    etiquettes, nombre = ndimage.label(encre, structure=np.ones((3, 3), dtype=bool))
    if nombre == 0:
        return bande
    surfaces = np.bincount(etiquettes.ravel(), minlength=nombre + 1)
    a_effacer = []
    for numero, tranche in enumerate(ndimage.find_objects(etiquettes), start=1):
        if tranche is None:
            continue
        h = tranche[0].stop - tranche[0].start
        w = tranche[1].stop - tranche[1].start
        remplissage = surfaces[numero] / float(w * h)
        cadre = w >= 40 and h >= 25 and remplissage < 0.12
        trait = w >= 0.25 * tableau.shape[1] and w >= 60 and h <= 8
        if cadre or trait:
            a_effacer.append(numero)
    nettoye = tableau.copy()
    if a_effacer:
        nettoye[np.isin(etiquettes, a_effacer)] = 255
    # Cadres et soulignés collés aux lettres (scan flou) : on efface seulement leurs traits.
    traits = traits_de_cadres(encre)
    if traits.any():
        nettoye[traits] = 255
    if not a_effacer and not traits.any():
        return bande
    return Image.fromarray(nettoye)


def _runs_longs(encre, longueur):
    """Masque des suites horizontales d'encre d'au moins « longueur » pixels (tableau booléen)."""
    hauteur, largeur = encre.shape
    bord = np.zeros((hauteur, 1), dtype=np.int8)
    differences = np.diff(np.concatenate([bord, encre.astype(np.int8), bord], axis=1), axis=1)
    ys, x0 = np.nonzero(differences == 1)
    _ys, x1 = np.nonzero(differences == -1)
    garde = (x1 - x0) >= longueur
    marques = np.zeros((hauteur, largeur + 1), dtype=np.int32)
    np.add.at(marques, (ys[garde], x0[garde]), 1)
    np.add.at(marques, (ys[garde], x1[garde]), -1)
    return np.cumsum(marques, axis=1)[:, :largeur] > 0


def traits_de_cadres(encre, longueur=100):
    """
    Pixels des traits à effacer d'une bande à lire (300 ppp) : traits horizontaux d'au moins 100 px
    (8 mm : soulignés, bords haut et bas des cadres ; aucune lettre n'est si large), et côtés verticaux
    des cadres, reconnus entre deux traits horizontaux de même étendue. Les lettres dans le cadre ne
    sont pas touchées.
    """
    hauteur, largeur = encre.shape
    if largeur < longueur:
        return np.zeros(encre.shape, dtype=bool)
    horizontaux = _runs_longs(encre, longueur)
    if not horizontaux.any():
        return horizontaux
    traits = horizontaux.copy()
    etiquettes, nombre = ndimage.label(horizontaux, structure=np.ones((3, 3), dtype=bool))
    segments = []
    for tranche in ndimage.find_objects(etiquettes):
        if tranche is not None:
            segments.append((tranche[0].start, tranche[0].stop, tranche[1].start, tranche[1].stop))
    # Deux traits de même étendue horizontale, l'un au-dessus de l'autre : un cadre ; on efface ses
    # côtés (une bande de quelques pixels à chaque bout, entre les deux traits).
    for haut in segments:
        for bas in segments:
            if bas[0] <= haut[1] or bas[0] - haut[1] > 250:
                continue
            if abs(haut[2] - bas[2]) > 8 or abs(haut[3] - bas[3]) > 8:
                continue
            epaisseur = max(haut[1] - haut[0], bas[1] - bas[0]) + 4
            y0, y1 = haut[0], bas[1]
            for x0, x1 in ((min(haut[2], bas[2]) - 3, min(haut[2], bas[2]) + epaisseur),
                           (max(haut[3], bas[3]) - epaisseur, max(haut[3], bas[3]) + 3)):
                x0, x1 = max(0, x0), min(largeur, x1)
                traits[y0:y1, x0:x1] |= encre[y0:y1, x0:x1]
    return traits


def _demande(page_etat, nom, image300, boite, rotation_ocr=0):
    """Ajoute une bande à lire par OCR (boite en fractions du repère de lecture)."""
    largeur, hauteur = image300.size
    x0 = max(0, int(boite[0] * largeur) - 12)
    y0 = max(0, int(boite[1] * hauteur) - 12)
    x1 = min(largeur, int(math.ceil(boite[2] * largeur)) + 12)
    y1 = min(hauteur, int(math.ceil(boite[3] * hauteur)) + 12)
    if x1 - x0 < 16 or y1 - y0 < 12:
        return
    bande = effacer_cadres(image300.crop((x0, y0, x1, y1)))
    page_etat.demandes.append({"zone": nom, "image": bande, "origine": (x0, y0), "taille": (largeur, hauteur),
                               "rotation": rotation_ocr})


def _premiere_passe(document, index, rotation_precedente):
    """Analyse image et texte d'une page ; prépare les bandes à lire par OCR."""
    page = document[index]
    textpage = page.get_textpage()
    try:
        largeur_pt, hauteur_pt = page.get_size()
        # Même résolution que l'image de la page (_image_page), plafond compris.
        ppp_analyse = ppp_plafonne(largeur_pt, hauteur_pt, PPP_ANALYSE)
        largeur_px = max(1, int(round(largeur_pt * ppp_analyse / 72)))
        hauteur_px = max(1, int(round(hauteur_pt * ppp_analyse / 72)))
        caracteres = caracteres_pdf(page, textpage, largeur_px, hauteur_px)
    finally:
        textpage.close()
    sur_image = _page_en_image(page)
    a_du_texte = any(not musical and c.strip() for c, musical, _b, _t, _g in caracteres)
    qualite = qualite_texte(caracteres)

    if a_du_texte:
        image300 = None
        gris = _image_page(page, PPP_ANALYSE)
    else:
        image300 = _image_page(page, PPP_OCR)
        gris = image300.reduce(2)

    brut = binariser(gris)
    rognage = rognage_auto(brut)
    # Les bandes noires du scanner sont effacées avant le redressement (penchées, on ne les
    # reconnaîtrait plus).
    bords = bords_noirs(brut)
    gris = blanchir_bords(gris, bords)
    if image300 is not None:
        image300 = blanchir_bords(image300, bords)
    nettoye = retirer_bords(brut)

    def image_fine(rotation, angle):
        """La page à 300 ppp, tournée et redressée ; dessinée une fois, seulement si l'on en a besoin."""
        nonlocal image300
        if image300 is None:
            retirer_filigranes(page, sur_image)  # après la lecture du texte, et seulement dans l'image à lire
            image300 = blanchir_bords(_image_page(page, PPP_OCR), bords)
        return redresser(tourner(image300, rotation), angle)

    # Orientation (§5.6.1).
    de_cote = page_de_cote(nettoye)
    base = 90 if de_cote else 0
    gris_base = tourner(gris, base)
    angle = inclinaison(retirer_bords(binariser(gris_base)))
    gris_redresse = redresser(gris_base, angle)
    binaire, portees, rapport = _orientation_par_portees(gris_redresse, lambda: image_fine(base, angle))
    cles = (part_cle_de_sol(binaire, portees), part_cle_de_sol(binaire, portees, retournee=True))
    rotation_decidee = sens_mesure = sens_texte = sens_debuts = None
    ecart_debuts = 0.0
    cles_a_l_endroit = False
    rotations_possibles = (base,)
    texte_lisible = a_du_texte and qualite >= 0.7
    if portees.portees:
        oppose = (base + 180) % 360
        cote, ecart_debuts = sens_des_debuts(binaire, portees)
        if max(len(p.lignes) for p in portees.portees) <= 3:
            rapport = None  # une partie de percussion n'a pas de clé qui pèse : seul l'en-tête dit le sens
        sens_mesure = oppose if rapport is not None and rapport < 0.8 else None
        # Presque toutes les portées commencent par une clé de sol, et peu finiraient par une si l'on retournait
        # la page : elle est à l'endroit, même si les notes de droite pèsent autant que les clés.
        cles_a_l_endroit = sens_mesure is None and None not in cles and cles[0] >= 0.8 and cles[1] <= 0.5
        sens_texte = sens_du_texte(caracteres) if texte_lisible else None
        sens_debuts = {1: base, -1: oppose}.get(cote)
        if ecart_debuts >= ECART_SENS_SUR:
            rotation_decidee = sens_debuts
        elif cles_a_l_endroit or (rapport is not None and rapport > 1.25):
            rotation_decidee = base
        elif sens_texte in (base, oppose):
            rotation_decidee = sens_texte
        elif ecart_debuts >= ECART_SENS:
            rotation_decidee = sens_debuts
        elif sens_mesure is not None and not ocr.tesseract_disponible():
            rotation_decidee = oppose
        else:
            # Une clé de fa pèse peu : sur une page à l'endroit, des notes serrées en fin de ligne suffisent à
            # inverser le rapport. Seul l'en-tête, lu dans les deux sens, tranche.
            rotations_possibles = (base, oppose)
    else:
        if texte_lisible and not de_cote:
            rotation_decidee = 0
        elif ocr.tesseract_disponible() and nettoye.mean() > 0.0005:
            osd = ocr.orientation(gris)
            if osd is not None and osd[1] >= 1.0:
                rotation_decidee = osd[0]
        if rotation_decidee is None:
            rotation_decidee = rotation_precedente if rotation_precedente is not None else base
    sens_repris = False
    if rotation_decidee is None and not texte_lisible and not ocr.tesseract_disponible() \
            and rotation_precedente in rotations_possibles:
        # Indécis, et pas d'OCR pour trancher : le sens de la page précédente (§5.6.1, point 5).
        rotation_decidee = rotation_precedente
        sens_repris = True
    if rotation_decidee is None:
        # Indécis : on garde l'orientation de base ; l'OCR des deux sens tranchera (deuxième passe).
        rotation = base
    else:
        rotation = rotation_decidee
    if rotation != base:
        angle_final = inclinaison(retirer_bords(binariser(tourner(gris, rotation))))
        gris_redresse = redresser(tourner(gris, rotation), angle_final)
        binaire, portees, _rapport = _orientation_par_portees(gris_redresse, lambda: image_fine(rotation, angle_final))
        cles = (part_cle_de_sol(binaire, portees), None)
        angle = angle_final
    hachage = hachage_perceptuel(gris_redresse)

    hauteur, largeur = binaire.shape
    resultat = {
        "index": index,
        "source_texte": "aucun",
        "qualite_texte_pdf": qualite if a_du_texte else 0.0,
        "blocs": [],
        "entete": "",
        "texte": "",
        "rotation": rotation,
        "rotation_confiance": 0.0,
        "inclinaison": round(angle, 2),
        "portees": None,
        "musique_possible": False,
        "rognage": rognage,
        "coupure": None,
        "page_double": False,
        "seconde_partie": None,
        "debut_probable": 0.0,
        "instrument": None,
        "type": "vide",
        "titre": None,
        "compositeur": None,
        "parolier": None,
        "arrangeur": None,
        "numero_page": None,
        "accords": 0.0,
        "empreinte": hachage,
    }
    if sens_repris:
        resultat["rotation_confiance"] = 0.5
    elif rotation_decidee is not None and portees.portees:
        # Rapport nul : toute l'encre des clés est d'un seul côté, le sens est sûr.
        if ecart_debuts >= ECART_SENS_SUR or cles_a_l_endroit or sens_texte == rotation:
            resultat["rotation_confiance"] = 0.95
        elif ecart_debuts >= ECART_SENS and rotation == sens_debuts:
            resultat["rotation_confiance"] = 0.7
        else:
            resultat["rotation_confiance"] = round(min(1.0, abs(math.log(max(rapport, 1e-3))) / math.log(2.5)), 2) \
                if rapport is not None else 0.5
    elif rotation_decidee is not None:
        resultat["rotation_confiance"] = 0.9 if texte_lisible else 0.6

    etat = _Page(index=index, resultat=resultat, rotation=rotation, rotations_possibles=rotations_possibles)
    etat.portees = portees
    etat.cles = cles
    etat.sens_mesure = sens_mesure
    etat.proportion = binaire.shape[0] / binaire.shape[1]
    contenu = _boite_encre(binaire)
    if contenu is None:
        resultat["type"] = "vide"
        return etat, image300, page
    etat.contenu = contenu

    # Portées et systèmes.
    if portees.portees:
        interligne = portees.interligne
        nb_par_systeme = [len(s) for s in portees.systemes]
        premier = portees.systemes[0]
        x_premier = min(portees.portees[i].x_debut for i in premier) / largeur
        autres = [portees.portees[i].x_debut for s in portees.systemes[1:] for i in s]
        x_autres = statistics.median(autres) / largeur if autres else None
        etat.retraits = (x_premier, x_autres)
        fins = [[1 - portees.portees[i].x_fin / largeur for i in s] for s in portees.systemes]
        etat.retraits_retournes = (min(fins[-1]), statistics.median(x for f in fins[:-1] for x in f) if fins[1:] else None)
        resultat["portees"] = {
            "nb": len(portees.portees),
            "lignes_par_portee": [len(p.lignes) for p in portees.portees],
            "portees_par_systeme": int(statistics.median(nb_par_systeme)),
            "interligne": round(interligne / hauteur, 4),
            "y_premiere": round(portees.portees[0].haut / hauteur, 4),
            "y_derniere": round(portees.portees[-1].bas / hauteur, 4),
            "retrait_premier_systeme": round(x_premier, 4),
            "cle_de_sol": cles[0],
        }
        y_coupure = coupure(binaire, portees)
        if y_coupure is not None and rotation in (0, 180):
            resultat["coupure"] = round(y_coupure if rotation == 0 else 1 - y_coupure, 4)
        etat.moities = portees.milieu
        resultat["page_double"] = etat.moities is not None
        if etat.moities is None and resultat["portees"]["portees_par_systeme"] == 1:
            etat.milieux = blancs_du_milieu([(p.haut / hauteur, p.bas / hauteur) for p in portees.portees],
                                            interligne / hauteur)

    # Zones (§5.6.2), dans le repère de lecture.
    if portees.portees:
        milieu = etat.moities * largeur if etat.moities is not None else largeur
        gauche = [p for p in portees.portees if p.x_debut < milieu]
        etat.mesures = {
            "haut": gauche[0].haut / hauteur,
            "bas": gauche[-1].bas / hauteur,
            "interligne": portees.interligne / hauteur,
            "marge": (min(p.x_debut for p in portees.portees) - portees.interligne) / largeur
            if resultat["portees"]["portees_par_systeme"] >= 4 else None,
        }
        droite = portees.portees[len(gauche):]
        if droite:
            etat.mesures["droite"] = {"haut": droite[0].haut / hauteur, "bas": droite[-1].bas / hauteur,
                                      "interligne": portees.interligne / hauteur}
    else:
        etat.rangs_sans_portee = True
        resultat["musique_possible"] = traces_de_musique(binaire)
    _ranger_les_zones(etat)

    # Texte du PDF.
    if a_du_texte:
        cotes = (hauteur_pt, largeur_pt) if rotation in (0, 180) else (largeur_pt, hauteur_pt)
        etat.lignes = lignes_pdf(caracteres, rotation, *cotes)
        resultat["texte"] = "\n".join(l.texte for l in etat.lignes)[:LONGUEUR_TEXTE_MAX]
        # Un texte de licence imprimé par-dessus un scan ne dit rien de la partition : s'il est le seul
        # texte de l'en-tête, la page se lit par OCR.
        utiles = [l for l in etat.lignes if not est_mention_legale(l.texte)
                  and not _est_un_filigrane(l, cotes[0], sur_image)]
        entete = [l for l in utiles if _zone_de(etat, l) == "entete"]
        fiable = qualite >= 0.7 and entete and contient_mot_du_lexique(" ".join(l.texte for l in entete))
        if fiable or (qualite >= 0.7 and not portees.portees and utiles):
            resultat["source_texte"] = "pdf"
            return etat, image300, page
        etat.lignes = []

    # Il faut l'OCR : bandes à 300 ppp de la page remise à l'endroit.
    if not ocr.tesseract_disponible():
        return etat, image300, page
    etat.indecis = rotation_decidee is None
    for rotation_ocr in rotations_possibles if etat.indecis else (rotation,):
        retournee = rotation_ocr != rotation
        image_lecture = image_fine(rotation_ocr, angle)
        binaire_lecture = np.flipud(np.fliplr(binaire)) if retournee else binaire
        for nom, (y0, y1, x0, x1) in _zones_a_lire(etat, retournee):
            zone = binaire_lecture[int(y0 * hauteur): int(math.ceil(y1 * hauteur)),
                                   int(x0 * largeur): int(math.ceil(x1 * largeur))]
            boite = _boite_encre(zone, sans_poussiere=True) if zone.size else None
            if boite is None:
                continue
            largeur_zone = x1 - x0
            hauteur_zone = y1 - y0
            boite_page = [x0 + boite[0] * largeur_zone, y0 + boite[1] * hauteur_zone,
                          x0 + boite[2] * largeur_zone, y0 + boite[3] * hauteur_zone]
            _demande(etat, nom, image_lecture, boite_page, rotation_ocr)
        if not retournee:
            for y0, y1 in etat.milieux:
                _demande(etat, "milieu", image_lecture, [etat.contenu[0], y0, etat.contenu[2], y1], rotation_ocr)
    return etat, image300, page


def blancs_du_milieu(portees, interligne):
    """
    Grands blancs entre deux portées, vers le milieu de la page, où tiendrait l'en-tête d'une seconde
    partie (§5.6.5, point 9). portees : [(haut, bas)] en fractions de la page. Renvoie des [y0, y1], au plus
    HAUTEUR_DU_MILIEU au-dessus de la portée du bas : un en-tête est juste au-dessus de sa musique.
    """
    if len(portees) < 4:
        return []
    ecarts = [suivante[0] - portee[1] for portee, suivante in itertools.pairwise(portees)]
    seuil = max(1.6 * statistics.median(ecarts), 0.04)
    return [
        [max(portees[rang][1] + interligne, portees[rang + 1][0] - HAUTEUR_DU_MILIEU),
         portees[rang + 1][0] - 0.5 * interligne]
        for rang, ecart in enumerate(ecarts)
        if ecart >= seuil and 0.3 <= (portees[rang][1] + portees[rang + 1][0]) / 2 <= 0.7
    ]


def calculer_zones(mesures, retournee=False):
    """
    Zones de la page (§5.6.2), en fractions du repère de lecture : en-tête au-dessus de la première
    portée (moins une demi-interligne, 30 % de la page au plus), pied sous la dernière, marge gauche
    des conducteurs. Sans portée : en-tête = 20 % du haut. « retournee » : mêmes mesures, page à 180°.
    """
    if mesures is None:
        return {"entete": [0.0, 0.20], "corps": [0.20, 0.90], "pied": [0.90, 1.0]}
    haut, bas, interligne = mesures["haut"], mesures["bas"], mesures["interligne"]
    if retournee:
        haut, bas = 1 - bas, 1 - haut
    zones = {"entete": [0.0, max(0.0, min(haut - 0.5 * interligne, 0.30))]}
    fin = bas + 2 * interligne
    if fin < 1.0:
        zones["pied"] = [max(fin, 0.80), 1.0]
    if mesures.get("marge") is not None and not retournee:
        zones["marge"] = [haut, bas, 0.0, max(0.0, mesures["marge"])]
    return zones


def _ranger_les_zones(etat):
    """Zones de la page d'après ses mesures ; page double : celles de chacune des deux pages."""
    etat.zones = calculer_zones(etat.mesures)
    droite = (etat.mesures or {}).get("droite")
    etat.zones_droite = calculer_zones(droite) if droite else None


def _zones_a_lire(etat, retournee):
    """
    Bandes à lire par OCR : [(nom, (y0, y1, x0, x1))], pour la page telle quelle ou retournée. Les deux pages
    d'une feuille double se lisent à part : leur musique ne commence pas à la même hauteur.
    """
    mesures = etat.mesures
    if etat.zones_droite is None:
        moities = [(mesures, 0.0, 1.0)]
    else:
        moities = [(mesures, 0.0, etat.moities), (mesures["droite"], etat.moities, 1.0)]
        if retournee:
            moities = [(m, 1.0 - x1, 1.0 - x0) for m, x0, x1 in reversed(moities)]
    bandes = []
    for mesure, x0, x1 in moities:
        for nom, limites in calculer_zones(mesure, retournee).items():
            if nom == "marge":
                bandes.append((nom, tuple(limites)))
            elif nom != "corps":  # pas d'OCR pleine page à l'analyse (§5.1)
                bandes.append((nom, (*limites, x0, x1)))
    return bandes


def _zone_de(etat, ligne):
    """Zone d'une ligne ou d'un bloc de texte."""
    centre = (ligne.boite[1] + ligne.boite[3]) / 2
    zones = etat.zones
    if etat.zones_droite is not None and (ligne.boite[0] + ligne.boite[2]) / 2 >= etat.moities:
        zones = etat.zones_droite
    if "marge" in zones:
        y0, y1, x0, x1 = zones["marge"]
        if y0 <= centre <= y1 and ligne.boite[2] <= x1 + 0.01:
            return "marge"
    for nom in ("entete", "pied", "corps"):
        if nom in zones:
            y0, y1 = zones[nom]
            if y0 <= centre <= y1:
                return nom
    return "corps"


# ---------------------------------------------------------------------------------------------
# Deuxième passe : OCR groupé, puis lecture des blocs
# ---------------------------------------------------------------------------------------------


def _lire_demandes(etats):
    """
    Envoie à Tesseract les bandes de plusieurs pages en un appel ; range les lignes lues. Si l'appel
    échoue ou dépasse le délai, chaque page est relue seule : une page difficile ne fait pas perdre
    le texte des autres.
    """
    demandes = [(etat, demande) for etat in etats for demande in etat.demandes]
    if not demandes and not any(etat.indecis for etat in etats):
        return
    resultats = ocr.lire_images([d["image"] for _e, d in demandes]) if demandes else []
    if resultats is None and len(etats) > 1:
        for etat in etats:
            _lire_demandes([etat])
        return
    if resultats is not None:
        _relire_entetes(demandes, resultats)
    par_page = {id(etat): (etat, []) for etat in etats if etat.demandes or etat.indecis}
    for rang, (etat, demande) in enumerate(demandes):
        lignes = None if resultats is None else resultats[rang]
        par_page[id(etat)][1].append((demande, lignes))
        demande["image"] = None  # libère la mémoire tout de suite
    for etat, liste in par_page.values():
        if resultats is None:
            etat.resultat["source_texte"] = "aucun"
            etat.demandes = []
            if etat.indecis:
                # Sens indécis et rien de lisible : celui de la page précédente (§5.6.1, point 5).
                choisie, confiance = choisir_sens({rotation: [] for rotation in etat.rotations_possibles}, etat)
                if choisie != etat.rotation:
                    _retourner(etat, choisie)
                etat.resultat["rotation_confiance"] = confiance
            continue
        # Un sens où l'en-tête est tout blanc compte aussi : rien ne s'y lit.
        par_rotation = {rotation: [] for rotation in etat.rotations_possibles} if etat.indecis else {}
        for demande, lignes in liste:
            lues = lignes_ocr(lignes, demande["origine"], demande["taille"])
            if demande["zone"] == "milieu":
                etat.lignes_milieu.extend(lues)
            else:
                par_rotation.setdefault(demande["rotation"], []).extend(lues)
        if len(par_rotation) > 1:
            choisie, confiance = choisir_sens(par_rotation, etat)
            if choisie != etat.rotation:
                _retourner(etat, choisie)
            etat.resultat["rotation_confiance"] = confiance
            choisies = par_rotation[choisie]
        else:
            choisies = next(iter(par_rotation.values()), [])
        etat.lignes = choisies
        etat.resultat["source_texte"] = "ocr"
        etat.demandes = []


def _relire_entetes(demandes, resultats):
    """
    Tesseract lit une bande comme un bloc de texte uniforme : dans un en-tête, il saute parfois une ligne
    (un gros titre entre deux petites) ou en mêle deux (l'étiquette à gauche, un nom un peu plus haut à
    droite). Les en-têtes où cela se voit sont relus en un seul appel, dans l'autre mode, et les deux
    lectures sont réunies. Modifie « resultats » sur place.
    """
    rangs = [rang for rang, (_etat, demande) in enumerate(demandes)
             if demande["zone"] in ("entete", "milieu") and (lignes_melees(resultats[rang])
                                                 or ligne_sautee(demande["image"], resultats[rang]))]
    if not rangs:
        return
    relues = ocr.lire_images([demandes[rang][1]["image"] for rang in rangs], colonne=True)
    for rang, relue in zip(rangs, relues or [], strict=False):
        resultats[rang] = reunir_lectures(resultats[rang], relue)


def _recouvre(a, b, part=0.25):
    """Deux boîtes se recouvrent-elles, en largeur et en hauteur (part de la plus petite) ?"""
    largeur = min(a[2], b[2]) - max(a[0], b[0])
    hauteur = min(a[3], b[3]) - max(a[1], b[1])
    return largeur > part * min(a[2] - a[0], b[2] - b[0]) and hauteur > part * min(a[3] - a[1], b[3] - b[1])


def _mots_a_cheval(ligne):
    """Rangs (premier, dernier) des mots d'une ligne mal lue qui sont à cheval sur deux lignes de la page, ou None."""
    hauteurs = {rang: m["boite"][3] - m["boite"][1] for rang, m in enumerate(ligne["mots"])
                if sum(c.isalpha() for c in m["texte"]) >= 2}
    if ligne["confiance"] >= 0.75 or len(hauteurs) < 4:
        return None
    mediane = statistics.median(hauteurs.values())
    hauts = [rang for rang, hauteur in hauteurs.items() if hauteur >= 1.8 * mediane]
    if len(hauts) < 2:
        return None
    # Leurs voisins immédiats sont des débris des mêmes mots.
    debut, fin, mots = hauts[0], hauts[-1], ligne["mots"]
    while debut and mots[debut]["boite"][0] - mots[debut - 1]["boite"][2] < mediane:
        debut -= 1
    while fin + 1 < len(mots) and mots[fin + 1]["boite"][0] - mots[fin]["boite"][2] < mediane:
        fin += 1
    return debut, fin


def lignes_melees(lignes):
    """
    Tesseract a mêlé deux lignes de l'en-tête : des mots de deux lignes différentes se recouvrent, ou une ligne
    mal lue contient plusieurs mots deux fois plus hauts que les autres, à cheval sur deux lignes de la page.
    """
    if any(map(_mots_a_cheval, lignes)):
        return True
    mots = [(rang, m["boite"]) for rang, ligne in enumerate(lignes) for m in ligne["mots"]
            if m["confiance"] >= 0.3 and sum(c.isalpha() for c in m["texte"]) >= 3]
    return any(a[0] != b[0] and _recouvre(a[1], b[1]) for a, b in itertools.combinations(mots, 2))


def ligne_sautee(image, lignes):
    """
    Reste-t-il, hors des mots lus, une suite de signes qui a l'air d'une ligne de texte : au moins cinq
    formes voisines, de hauteurs proches, posées sur la même ligne de base ? Les notes, les hampes et les
    barres des portées ne s'alignent pas ainsi.
    """
    encre = np.asarray(image) < 128
    encre = encre.copy()
    for ligne in lignes:
        for mot in ligne["mots"]:
            x0, y0, x1, y1 = mot["boite"]
            encre[max(0, y0 - 4): y1 + 4, max(0, x0 - 4): x1 + 4] = False
    etiquettes, nombre = ndimage.label(encre, structure=np.ones((3, 3)))
    if not nombre:
        return False
    formes = []
    for tranche_y, tranche_x in ndimage.find_objects(etiquettes):
        haut, bas, gauche, droite = tranche_y.start, tranche_y.stop, tranche_x.start, tranche_x.stop
        # De 2 à 15 mm de haut, ni plus large que haute de beaucoup (barre, portée), ni un simple trait.
        if 24 <= bas - haut <= 180 and 0.15 * (bas - haut) <= droite - gauche <= 2.5 * (bas - haut):
            formes.append((gauche, droite, haut, bas))
    formes.sort()
    for rang, (gauche, droite, haut, bas) in enumerate(formes):
        suite, fin, corps = 1, droite, bas - haut
        for autre in formes[rang + 1:]:
            if autre[0] - fin > 1.2 * corps:
                break
            if abs(autre[3] - bas) <= 0.15 * corps and 0.6 * corps <= autre[3] - autre[2] <= 1.5 * corps:
                suite, fin = suite + 1, max(fin, autre[1])
        if suite >= 5:
            return True
    return False


def reunir_lectures(premiere, seconde):
    """
    Deux lectures d'une même bande : la meilleure des deux (le plus de vrais mots, les plus sûrs), plus les
    lignes que l'autre est seule à avoir vues.
    """
    def note(lignes):
        return sum(m["confiance"] * len(m["texte"]) for ligne in lignes for m in ligne["mots"]
                   if _mot_plausible(m["texte"].strip(".,;:()[]'’\"-")))

    base, autre = (premiere, seconde) if note(premiere) >= note(seconde) else (seconde, premiere)
    base = _remplacer_les_mots_a_cheval(base, autre)
    ajouts = [ligne for ligne in autre
              if ligne["confiance"] >= 0.6 and sum(c.isalpha() for m in ligne["mots"] for c in m["texte"]) >= 3
              and not any(_recouvre(m["boite"], n["boite"], 0.1) for m in ligne["mots"]
                          for b in base for n in b["mots"])]
    return sorted(base + ajouts, key=lambda ligne: ligne["boite"][1])


def _remplacer_les_mots_a_cheval(base, autre):
    """Les mots à cheval sur deux lignes, remplacés par ce que l'autre lecture, plus sûre, a lu au même endroit."""
    resultat = []
    for ligne in base:
        bornes = _mots_a_cheval(ligne)
        if bornes:
            remplaces = ligne["mots"][bornes[0]: bornes[1] + 1]
            x0, y0, x1, y1 = _ligne_de_mots(remplaces, 0)["boite"]
            ailleurs = [m for b in base if b is not ligne for m in b["mots"]]
            for lue in autre:
                mots = [m for m in lue["mots"]
                        if x0 <= (m["boite"][0] + m["boite"][2]) / 2 <= x1 and y0 <= (m["boite"][1] + m["boite"][3]) / 2 <= y1
                        and not any(_recouvre(m["boite"], a["boite"]) for a in ailleurs)]
                if len(mots) >= 2 and lue["confiance"] > ligne["confiance"] + 0.1:
                    resultat.append(_ligne_de_mots(mots, lue["confiance"]))
                    ligne = _ligne_de_mots([m for m in ligne["mots"] if m not in remplaces], ligne["confiance"])
                    break
        if ligne["mots"]:
            resultat.append(ligne)
    return resultat


def _ligne_de_mots(mots, confiance):
    boite = [f(m["boite"][k] for m in mots) for k, f in enumerate((min, min, max, max))] if mots else [0, 0, 0, 0]
    return {"boite": boite, "confiance": confiance, "mots": mots}


def note_lecture(lignes):
    """
    Qualité d'une lecture OCR, pour choisir le sens d'une page (§5.6.1, point 4) : lettres des mots lus nettement
    (SURETE_VRAI_MOT) qui ont l'air de vrais mots. Un texte lu à l'envers, des notes ou des nuances donnent des
    débris qui ressemblent parfois à des mots, mais que Tesseract n'est jamais sûr d'avoir lus.
    """
    note = 0.0
    for ligne in lignes:
        for rang, (mot, _boite) in enumerate(ligne.mots):
            surete = ligne.surete[rang] if rang < len(ligne.surete) else ligne.confiance
            propre = mot.strip(".,;:()[]'’\"-")
            if surete >= SURETE_VRAI_MOT and (
                    _mot_plausible(propre) or (len(propre) >= 3 and normaliser(propre) in MOTS_COURANTS)):
                note += surete * len(propre)
    return note


def choisir_sens(par_rotation, etat):
    """
    Page dont le sens reste indécis après les portées : on lit l'en-tête dans les deux sens et on garde le sens
    où se lisent nettement de vrais mots (§5.6.1, point 4) ; sinon celui que donne l'encre des clés, sinon celui de
    la page précédente du même import (point 5), sinon le sens de départ. Renvoie (rotation, confiance).
    """
    notes = {rotation: note_lecture(lignes) for rotation, lignes in par_rotation.items()}
    meilleure, seconde = sorted(notes, key=lambda r: -notes[r])[:2]
    if notes[meilleure] >= 6 and notes[meilleure] >= 1.8 * notes[seconde]:
        return meilleure, 0.7 if notes[meilleure] >= 3 * notes[seconde] else 0.6
    precedente = etat.precedente.rotation if etat.precedente is not None else None
    if etat.sens_mesure in par_rotation:
        return etat.sens_mesure, 0.4
    if precedente in par_rotation:
        return precedente, 0.5
    return etat.rotation, 0.4


def _retourner(etat, rotation):
    """L'OCR a montré que la page est dans l'autre sens : on retourne les mesures (180°)."""
    resultat = etat.resultat
    etat.rotation = rotation
    resultat["rotation"] = rotation
    portees = resultat["portees"]
    if portees:
        y_premiere, y_derniere = portees["y_premiere"], portees["y_derniere"]
        portees["y_premiere"] = round(1 - y_derniere, 4)
        portees["y_derniere"] = round(1 - y_premiere, 4)
        portees["cle_de_sol"] = etat.cles[1]
        portees["lignes_par_portee"] = portees["lignes_par_portee"][::-1]
        portees["retrait_premier_systeme"] = round(etat.retraits_retournes[0], 4)
    # La coupure est dans le repère du PDF (§5.5) : elle ne bouge pas.
    etat.retraits = etat.retraits_retournes
    etat.milieux, etat.lignes_milieu = [], []
    etat.contenu = [1 - etat.contenu[2], 1 - etat.contenu[3], 1 - etat.contenu[0], 1 - etat.contenu[1]]
    if etat.mesures is not None:
        def retourner(mesures):
            return dict(mesures, haut=1 - mesures["bas"], bas=1 - mesures["haut"], marge=None)

        droite = etat.mesures.get("droite")
        if droite is None:
            etat.mesures = retourner(etat.mesures)
        else:
            etat.mesures = dict(retourner(droite), droite=retourner(etat.mesures))
            etat.mesures["droite"].pop("droite")
            etat.moities = 1 - etat.moities
    _ranger_les_zones(etat)


def _deuxieme_passe(etat, lexique_rotation=None):
    """Blocs, en-tête, étiquette, titre, numéro, accords et type d'une page."""
    resultat = etat.resultat
    if resultat["type"] == "vide" and not etat.lignes and resultat["portees"] is None:
        return
    rotation = etat.rotation
    blocs = []
    for ligne in etat.lignes:
        zone = _zone_de(etat, ligne)
        for bloc in blocs_de_ligne(ligne, etat.proportion):
            # Une ligne du texte d'un PDF peut courir sur les deux pages d'une feuille double.
            blocs.append((zone if etat.zones_droite is None else _zone_de(etat, bloc), bloc))
    resultat["blocs"] = [
        {
            "zone": zone,
            "texte": corriger_alterations(bloc.texte) if zone == "entete" else bloc.texte,
            "boite": boite_depuis_lecture(bloc.boite, rotation),
            "hauteur": round(bloc.hauteur, 4),
            "confiance": round(bloc.confiance, 2),
            "source": bloc.source,
        }
        for zone, bloc in blocs
        if zone != "corps" or etat.rangs_sans_portee
    ][:200]
    blocs_entete = [b for z, b in blocs if z == "entete"]
    resultat["entete"] = " | ".join(corriger_alterations(b.texte) for b in blocs_entete)

    def limite(mesures):
        return None if mesures is None else mesures["haut"] - 2.5 * mesures["interligne"]

    if etat.zones_droite is not None:
        lecture = _lire_entete_page_double(blocs_entete, etat.contenu, etat.moities,
                                           limite(etat.mesures), limite(etat.mesures["droite"]))
    else:
        lecture = lire_entete(blocs_entete, etat.contenu, limite(etat.mesures), courant=etat.index > 0)
    if lecture["instrument"] is None:
        pied = [b for z, b in blocs if z == "pied"]
        lecture_pied = lire_entete(pied, etat.contenu, pied=True)
        if lecture_pied["instrument"] is not None:
            lecture["instrument"] = lecture_pied["instrument"]
            lecture["instrument_bloc"] = lecture_pied["instrument_bloc"]
        if lecture["numero"] is None:
            lecture["numero"] = lecture_pied["numero"]
    if lecture["titre"] is None and etat.rangs_sans_portee:
        lecture["titre"] = _plus_grand_texte(etat.lignes)
    resultat["titre"] = lecture["titre"]
    resultat["compositeur"] = lecture["compositeur"]
    resultat["compositeur_confiance"] = lecture["surete_compositeur"]
    resultat["parolier"] = lecture["parolier"]
    resultat["arrangeur"] = lecture["arrangeur"]
    resultat["tonalite_seule"] = lecture["tonalite"] if lecture["instrument"] is None else None
    resultat["numero_page"] = lecture["numero"]
    etat.entete_courant = lecture["courant"]
    etat.hauteur_etiquette = lecture["instrument_bloc"].hauteur if lecture["instrument_bloc"] else 0.0
    resultat["instrument"] = _etiquette_de_page(lecture)

    # Lignes d'accords et type (§5.6.6).
    lignes_texte = [l for l in etat.lignes if sum(c.isalnum() for c in l.texte) >= 1]
    lignes_accords = [l for l in lignes_texte if est_ligne_accords(corriger_alterations(l.texte))]
    resultat["accords"] = round(len(lignes_accords) / len(lignes_texte), 3) if lignes_texte else 0.0
    resultat["type"] = _type_de_page(etat, lignes_texte, lignes_accords)
    if resultat["type"] in ("grille", "paroles") and (
            resultat["source_texte"] == "pdf" or resultat["accords"] >= 0.3 or resultat["portees"]):
        # Une grille ou des paroles sur des filets : le texte lu l'emporte sur les longues lignes.
        resultat["musique_possible"], resultat["portees"] = False, None
    if resultat["type"] in ("grille", "paroles", "tablature", "lead_sheet"):
        # Morceau pop : le groupe écrit à droite en est l'auteur, au moins pour le ranger.
        resultat["compositeur"] = resultat["compositeur"] or lecture["groupe"]
    if resultat["type"] == "partie" and "droite" in lecture:
        resultat["seconde_partie"] = _partie_de_droite(lecture, resultat["instrument"])
    if resultat["type"] == "partie" and etat.milieux and not resultat["seconde_partie"]:
        resultat["seconde_partie"] = _seconde_partie(etat, resultat)
    if resultat["type"] in ("conducteur", "garde", "vide") and not resultat["musique_possible"]:
        # Un conducteur porte tous les instruments : son en-tête ne désigne pas une partie.
        resultat["instrument"] = None


def _etiquette_de_page(lecture):
    """Étiquette d'une page au format §5.1, ou None."""
    lu, bloc = lecture["instrument"], lecture["instrument_bloc"]
    if lu is None:
        return None
    return {
        "nom": lu["instrument"], "transposition": lu["transposition"], "pupitre": lu["pupitre"], "cle": lu["cle"],
        "texte": corriger_alterations(bloc.texte),
        "confiance": round(lu["confiance"] * min(1.0, bloc.confiance / 0.9), 3),
        "tonalite_ecrite": lu["tonalite_ecrite"], "cle_ecrite": lu["cle_ecrite"], "en_cle_de_fa": lu["en_cle_de_fa"],
        "a_confirmer": _a_confirmer(lu, bloc),
    }


def _sigle_douteux(lu):
    """Deux lettres lues seules (« Ss ») ou parmi d'autres mots (« … in C | A RV »), sans rien qui les confirme."""
    return lu["sigle"] and (len(lu["reste"].split()) >= 3 or not lu["pupitre"] and not lu["tonalite_ecrite"])


def _a_confirmer(lu, bloc):
    """Ce que l'OCR a pu inventer, et que le nom du fichier doit confirmer : « sigle », « trait » ou None."""
    if bloc.source != "ocr":
        return None
    if _sigle_douteux(lu):
        return "sigle"
    # « Bugle I » lu « Bugle | » : le pupitre, ou le bord d'un cadre.
    return "trait" if not lu["pupitre"] and re.search(r"\w\s+[|!]\s*$", bloc.texte) else None


def _seconde_partie(etat, resultat):
    """
    En-tête complet (titre et étiquette nette) d'une seconde partie, au milieu de la page (§5.6.5,
    point 8) : l'étiquette au format §5.1, avec son titre ; None s'il n'y en a pas, ou si c'est un second
    exemplaire de la partie du haut. « TRIO » et une réplique (« Cornet solo », ou un nom d'instrument écrit
    bien plus petit que l'étiquette du haut) n'annoncent pas une autre partie.
    """
    for y0, y1 in etat.milieux:
        lignes = etat.lignes_milieu or [l for l in etat.lignes if resultat["source_texte"] == "pdf"]
        blocs = [bloc for ligne in lignes if y0 <= (ligne.boite[1] + ligne.boite[3]) / 2 <= y1
                 for bloc in blocs_de_ligne(ligne, etat.proportion)]
        lecture = lire_entete(blocs, etat.contenu)
        etiquette = _etiquette_de_page(lecture)
        if etiquette is None or not lecture["titre"] or lecture["instrument"]["reste"] or etiquette["confiance"] < 0.6:
            continue
        meme_titre = titres_pareils(lecture["titre"], resultat["titre"])
        if _meme_etiquette(etiquette, resultat["instrument"]) and meme_titre:
            continue
        if _est_une_section(lecture["titre"]) or (not meme_titre and (
                etiquette["pupitre"] == "solo"
                or lecture["instrument_bloc"].hauteur < 0.75 * etat.hauteur_etiquette)):
            continue
        return dict(etiquette, titre=lecture["titre"])
    return None


def _partie_de_droite(lecture, etiquette):
    """
    Page double où chaque moitié porte l'étiquette nette d'une autre partie (« Clarinette 1 », « Trompette 2 ») : celle
    de droite, au format §5.1 avec son titre, sinon None. Une étiquette répétée sans son pupitre est la même partie.
    """
    droite = lecture["droite"]
    seconde = _etiquette_de_page(droite)
    if seconde is None or etiquette is None or droite["instrument"]["reste"] \
            or min(seconde["confiance"], etiquette["confiance"]) < 0.6:
        return None
    if seconde["nom"] == etiquette["nom"] and not (
            seconde["pupitre"] and etiquette["pupitre"] and seconde["pupitre"] != etiquette["pupitre"]):
        return None
    return dict(seconde, titre=droite["titre"] or lecture["titre"])


def _lire_entete_page_double(blocs, contenu, milieu, limite=None, limite_droite=None):
    """
    Page double (A3 plié, scanné à plat, §5.6.8) : l'en-tête de chaque moitié est lu à part, comme deux
    pages. La moitié gauche donne la lecture de la page ; ce qu'elle n'a pas (étiquette, titre,
    numéro…) est pris sur la moitié droite. « droite » : la lecture de la moitié droite.
    """
    gauche = [b for b in blocs if (b.boite[0] + b.boite[2]) / 2 < milieu]
    droite = [b for b in blocs if (b.boite[0] + b.boite[2]) / 2 >= milieu]
    lecture = lire_entete(gauche, [contenu[0], contenu[1], milieu, contenu[3]], limite)
    # « Clarinette - 2 » à droite : la page 2, sauf sous un titre.
    lecture_droite = lire_entete(droite, [milieu, contenu[1], contenu[2], contenu[3]], limite_droite, courant=True)
    for cles in (("titre", "titre_bloc"), ("instrument", "instrument_bloc"), ("compositeur", "surete_compositeur"), ("parolier",),
                 ("arrangeur",), ("numero",), ("groupe",), ("tonalite",)):
        if lecture.get(cles[0]) is None and lecture_droite.get(cles[0]) is not None:
            for cle in cles:
                lecture[cle] = lecture_droite[cle]
    lecture["droite"] = lecture_droite
    return lecture


def _plus_grand_texte(lignes):
    """
    Page sans portée (garde, grille, paroles) : son plus grand texte peut donner le titre (§5.6.5,
    point 1), s'il est nettement plus grand que le reste et n'est ni une étiquette ni un numéro.
    """
    candidates = [l for l in lignes if sum(c.isalpha() for c in l.texte) >= 3 and est_numero(l.texte) is None
                  and not est_ligne_accords(corriger_alterations(l.texte)) and l.confiance >= 0.6
                  and l.texte.count("|") < 2 and not est_mention_legale(l.texte)
                  and (lire_credit(l.texte) or {"douteux": True})["douteux"]]
    if not candidates:
        return None
    # À taille égale, « Selections from… » laisse la place à une ligne qui n'est pas un crédit.
    plus_grande = max(candidates, key=lambda l: (round(l.hauteur, 3), lire_credit(l.texte) is None))
    autres = [l.hauteur for l in candidates if l is not plus_grande]
    if autres and plus_grande.hauteur < 1.3 * statistics.median(autres):
        return None
    if _etiquette_nette(lire_etiquette(plus_grande.texte)):
        return None
    return nettoyer_titre(plus_grande.texte)


def _type_de_page(etat, lignes_texte, lignes_accords):
    resultat = etat.resultat
    portees = resultat["portees"]
    accords = resultat["accords"]
    if not portees:
        if not lignes_texte:
            return "vide" if etat.contenu is None or resultat["source_texte"] != "aucun" else "garde"
        if accords >= 0.3:
            return "grille"
        if resultat["source_texte"] == "ocr":
            # Scan sans portée : seules les bandes d'en-tête et de pied sont lues (§5.1). Un mot de
            # section (« Intro », « Couplet », « Refrain »…) en tête de ligne signale une grille
            # (s'il y a aussi des accords ou le mot « grille ») ou des paroles.
            sections = sum(1 for l in lignes_texte if normaliser(l.texte).split()[:1] and
                           normaliser(l.texte).split()[0] in MOTS_SECTION)
            if sections:
                texte = normaliser(" ".join(l.texte for l in lignes_texte))
                return "grille" if accords >= 0.1 or "grille" in texte.split() or "chords" in texte.split() \
                    else "paroles"
        etiquettes = sum(1 for l in lignes_texte if _etiquette_nette(lire_etiquette(l.texte)))
        longues = sum(1 for l in lignes_texte if len(l.texte.split()) >= 4)
        lisibles = sum(1 for l in lignes_texte if l.confiance >= 0.6 and contient_mot_du_lexique(l.texte))
        if accords < 0.1 and len(lignes_texte) >= 5 and etiquettes < 0.3 * len(lignes_texte) \
                and longues >= 0.5 * len(lignes_texte) and lisibles >= 0.5 * len(lignes_texte):
            return "paroles"
        return "garde"
    if max(portees["lignes_par_portee"]) <= 2 and (
            accords >= 0.3 or len(_accords_complets(l.texte for l in lignes_texte if l.confiance >= 0.6)) >= 2):
        return "grille"  # des accords posés sur des lignes graduées
    if _est_une_tablature(etat):
        return "tablature"
    if portees["portees_par_systeme"] >= 4:
        return "conducteur"
    if statistics.median(portees["lignes_par_portee"]) == 5 and portees["portees_par_systeme"] == 1:
        y_premiere = portees["y_premiere"]
        # « B D B » lu par OCR avec 0,5 de confiance au ras de la portée : des têtes de notes.
        au_dessus = [corriger_alterations(l.texte) for l in lignes_accords
                     if (l.source != "ocr" or l.confiance >= 0.6)
                     and (l.boite[3] <= y_premiere + 0.005 or _au_dessus_d_une_portee(etat, l))]
        if chiffrent_des_accords(au_dessus):
            return "lead_sheet"
    return "partie"


def _est_une_tablature(etat):
    """
    §5.6.6 : « TAB » écrit, plus de la moitié des portées à exactement six lignes (guitare) ou quatre (basse),
    ou une portée et sa tablature l'une sous l'autre. Une ligne de trop ou de moins, lue à côté de portées de
    cinq lignes tout aussi serrées, est une erreur de mesure : une tablature est plus espacée.
    """
    if any(re.match(r"\W*TAB(?:LATURE)?\b", l.texte, re.IGNORECASE) for l in etat.lignes):
        return True
    page = etat.portees
    de_cinq = [p.interligne for p in page.portees if len(p.lignes) == 5]
    serre = statistics.median(de_cinq) if de_cinq else 0.0

    def tablature(portee, nombres=(4, 6)):
        return len(portee.lignes) in nombres and portee.interligne > 1.15 * serre

    if any(2 * sum(tablature(p, (nombre,)) for p in page.portees) > len(page.portees) for nombre in (6, 4)):
        return True
    paires = [[page.portees[i] for i in systeme] for systeme in page.systemes if len(systeme) == 2]
    return 2 * sum(any(len(p.lignes) == 5 for p in paire) and any(map(tablature, paire)) for paire in paires) \
        > len(page.systemes)


def _au_dessus_d_une_portee(etat, ligne):
    portees = etat.portees
    if not portees or not portees.portees:
        return False
    hauteur = portees.hauteur
    for portee in portees.portees:
        haut = portee.haut / hauteur
        if 0 <= haut - ligne.boite[3] <= 5 * portee.interligne / hauteur:
            return True
    return False


# ---------------------------------------------------------------------------------------------
# Troisième passe : score de début de partie (§5.6.5, point 3)
# ---------------------------------------------------------------------------------------------


def _meme_etiquette(a, b):
    if a is None or b is None:
        return a is None and b is None
    return (a["nom"], a["transposition"], a["pupitre"]) == (b["nom"], b["transposition"], b["pupitre"])


def _plafond_de_suite(page, precedente):
    """Score le plus haut d'une page à en-tête courant numérotée 2, 3… d'après la page qui la précède."""
    ici, avant = page["instrument"], precedente["instrument"]
    # Un en-tête courant ne répète pas toujours le pupitre : seuls deux pupitres écrits se contredisent.
    if ici and avant and min(ici["confiance"], avant["confiance"]) >= 0.8 and (
            ici["nom"] != avant["nom"] or (ici["pupitre"] and avant["pupitre"] and ici["pupitre"] != avant["pupitre"])):
        return 1.0
    if not precedente["titre"] or titres_identiques(page["titre"], precedente["titre"]):
        return SCORE_DE_SUITE
    a, b = (normaliser(p["titre"]).replace(" ", "") for p in (page, precedente))
    if titres_pareils(page["titre"], precedente["titre"]) or (min(len(a), len(b)) >= 5 and (a in b or b in a)):
        return SCORE_DE_SUITE_DOUTEUSE
    return 1.0


def _titre_sans_preuve(page, debut):
    """
    Un texte pris pour un titre, seule raison de commencer une nouvelle partie : ni étiquette ni crédit sur la
    page, ou un titre déjà écrit dans l'en-tête de la page où commence la partie en cours (debut). Une partie
    nouvelle dit pour qui elle est, ou de qui, ou se présente comme la première.
    """
    if not page["titre"] or autre_auteur(page, debut):
        return False
    deja_ecrit = titre_dans_l_entete(page["titre"], debut["entete"])
    if not deja_ecrit and presentee_comme(page, debut):
        return False
    # « “The Rowers” » : le titre d'un épisode, entre guillemets, au milieu d'un pot-pourri.
    if deja_ecrit or est_un_sous_titre(page["titre"]):
        return page["instrument"] is None or _meme_etiquette(page["instrument"], debut["instrument"])
    return page["instrument"] is None and debut["instrument"] is not None \
        and not any(page[champ] for champ in ("compositeur", "arrangeur", "parolier"))


def scores_de_debut(pages, retraits, suites=()):
    """
    Calcule debut_probable de chaque page (liste de dicts §5.1, modifiés sur place). suites : index des
    pages qui portent un en-tête courant et un numéro de page à partir de 2 ; elles continuent la partie qui
    précède, même si sa première page n'a pas pu être lue, sauf si le titre ou l'étiquette dit autre chose
    (carnet d'un seul instrument, paginé d'un bout à l'autre).
    """
    avec_portees = [p for p in pages if p["portees"]]
    if not avec_portees:
        return
    mediane_y = statistics.median(p["portees"]["y_premiere"] for p in avec_portees)
    # Retrait du premier système par rapport aux autres systèmes (de la page, sinon du document).
    x_autres_document = [x for _p, x in retraits if x is not None]
    reference_document = statistics.median(x_autres_document) if x_autres_document else None
    indentations = {}
    for page, (x_premier, x_autres) in zip(pages, retraits, strict=True):
        if x_premier is None:
            continue
        reference = x_autres if x_autres is not None else reference_document
        indentations[page["index"]] = None if reference is None else x_premier - reference
    # Retrait net du premier système par rapport aux autres : au moins 3 % de la largeur (6 mm sur
    # un A4 ; les logiciels de gravure en mettent 10 à 15). Le seuil ne dépend pas des autres pages :
    # un court PDF fait presque uniquement de débuts de parties doit être lu comme un long.
    seuil_indentation = SEUIL_RETRAIT
    precedente = debut = None  # debut : la page où commence la partie en cours
    for page in pages:
        if not page["portees"]:
            page["debut_probable"] = 0.0
            continue
        score = 0.0
        indentation = indentations.get(page["index"])
        if indentation is not None and indentation > seuil_indentation:
            score += 0.35
        if page["portees"]["y_premiere"] > mediane_y + 0.04:
            score += 0.25
        if page["titre"]:
            score += 0.2
        if page["numero_page"] in (None, 1):
            score += 0.1
        if precedente is not None:
            instrument = page["instrument"]
            if instrument is not None and not _meme_etiquette(instrument, precedente["instrument"]):
                score += 0.3 * instrument["confiance"]
            if page["titre"] and precedente["titre"] and not titres_identiques(page["titre"], precedente["titre"]):
                # À quelques lettres près, le doute reste visible : pas de coupure, mais une confiance réduite.
                pareils = titres_pareils(page["titre"], precedente["titre"]) and not autre_auteur(page, precedente)
                score += 0.15 if pareils else 0.3
            elif page["titre"] and not precedente["titre"] and debut["titre"] \
                    and not titres_pareils(page["titre"], debut["titre"]) and presentee_comme(page, debut):
                score += 0.3  # après les pages de suite d'un morceau, qui n'ont pas de titre
            if page["index"] in suites:
                score = min(score, _plafond_de_suite(page, precedente))
            if score >= SCORE_TITRE_SEUL and _titre_sans_preuve(page, debut) \
                    and not (indentation is not None and indentation > seuil_indentation) \
                    and page["portees"]["y_premiere"] <= mediane_y + 0.04:
                score = SCORE_TITRE_SEUL
        page["debut_probable"] = round(min(1.0, score), 3)
        if debut is None or score >= 0.5:
            debut = page
        precedente = page


# ---------------------------------------------------------------------------------------------
# Signets et point d'entrée
# ---------------------------------------------------------------------------------------------


def lire_signets(chemin_pdf):
    """Table des matières du PDF (pypdf) : [{"titre", "page"}], [] si absente ou illisible."""
    try:
        from pypdf import PdfReader

        lecteur = PdfReader(chemin_pdf)
        signets = []

        def parcourir(elements):
            for element in elements:
                if isinstance(element, list):
                    parcourir(element)
                    continue
                try:
                    page = lecteur.get_destination_page_number(element)
                except Exception:  # noqa: BLE001 - signet mal formé : ignoré
                    continue
                titre = str(getattr(element, "title", "") or "").strip()
                if titre and page is not None and page >= 0:
                    signets.append({"titre": titre, "page": int(page)})

        parcourir(lecteur.outline)
        return sorted(signets, key=lambda s: s["page"])
    except Exception:  # noqa: BLE001 - un signet illisible n'empêche jamais l'analyse
        return []


def _ouvrir(chemin_pdf):
    try:
        document = pdfium.PdfDocument(chemin_pdf)
    except pdfium.PdfiumError as erreur:
        code = getattr(erreur, "err_code", None)
        if code == pdfium_c.FPDF_ERR_PASSWORD or "password" in str(erreur).lower():
            raise AnalyseImpossible(
                "Ce PDF est protégé par un mot de passe : il ne peut pas être lu. "
                "Enregistrez-le sans mot de passe (« Imprimer en PDF »), puis importez-le de nouveau."
            ) from erreur
        raise AnalyseImpossible(
            "Ce fichier PDF est abîmé ou incomplet : il ne peut pas être lu. "
            "Vérifiez qu'il s'ouvre sur l'ordinateur, puis importez-le de nouveau."
        ) from erreur
    if len(document) == 0:
        document.close()
        raise AnalyseImpossible(
            "Ce PDF ne contient aucune page. Vérifiez le fichier, puis importez-le de nouveau."
        )
    return document


def analyser(chemin_pdf, *, rappel_progression=None):
    """
    Analyse toutes les pages d'un PDF (architecture §5.1). Lève AnalyseImpossible (message en
    français prêt à afficher) pour un PDF corrompu, protégé par un mot de passe ou sans page.
    rappel_progression(pages_faites, total) est appelé après chaque page.
    """
    debut = time.monotonic()
    document = _ouvrir(str(chemin_pdf))
    try:
        total = len(document)
        etats = []
        en_attente = []
        rotation_precedente = None
        for index in range(total):
            if index and index % PAGES_PAR_OUVERTURE == 0:
                document.close()  # vide le cache de PDFium (voir PAGES_PAR_OUVERTURE)
                document = _ouvrir(str(chemin_pdf))
            try:
                etat, _image300, page = _premiere_passe(document, index, rotation_precedente)
            except pdfium.PdfiumError as erreur:
                raise AnalyseImpossible(
                    f"La page {index + 1} de ce PDF est abîmée et ne peut pas être lue. "
                    "Vérifiez le fichier, puis importez-le de nouveau."
                ) from erreur
            page.close()
            etat.precedente = etats[-1] if etats else None
            etats.append(etat)
            rotation_precedente = etat.rotation
            if etat.demandes or etat.indecis:
                en_attente.append(etat)
            pixels = sum(d["image"].width * d["image"].height for e in en_attente for d in e.demandes)
            if len(en_attente) >= PAGES_PAR_APPEL_OCR or pixels >= PIXELS_PAR_APPEL_OCR:
                _lire_demandes(en_attente)
                en_attente = []
            if rappel_progression:
                rappel_progression(index + 1, total)
        _lire_demandes(en_attente)
    finally:
        document.close()

    for etat in etats:
        _deuxieme_passe(etat)
    pages = [etat.resultat for etat in etats]
    suites = {e.index for e in etats if e.entete_courant and (e.resultat["numero_page"] or 0) >= 2}
    scores_de_debut(pages, [etat.retraits for etat in etats], suites)
    return {
        "version": VERSION,
        "duree_ms": int((time.monotonic() - debut) * 1000),
        "signets": lire_signets(str(chemin_pdf)),
        "pages": pages,
    }


def image_bande_entete(chemin_pdf, index, largeur=1000):
    """Image JPEG (octets) de la bande d'en-tête d'une page, pour le connecteur (§14, voir_entetes)."""
    document = _ouvrir(str(chemin_pdf))
    try:
        page = document[index]
        image = _image_page(page, PPP_ANALYSE)
        page.close()
    finally:
        document.close()
    hauteur = int(image.height * 0.3)
    bande = image.crop((0, 0, image.width, hauteur))
    bande = bande.resize((largeur, max(1, int(bande.height * largeur / bande.width))))
    sortie = io.BytesIO()
    bande.save(sortie, "JPEG", quality=70)
    return sortie.getvalue()
