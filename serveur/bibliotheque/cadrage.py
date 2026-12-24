"""
Cadrer la miniature « titre » d'une page (architecture §6.1) : le haut de la page, sur toute sa largeur imprimée.

La page entière, marges comprises, est un gris uniforme une fois réduite à 118 × 94 ; son haut, sans les marges, se
reconnaît : chaque édition a sa typographie. image_titre(image) travaille sur la seule image de la page, à l'endroit, sans
base ni fichier :

1. le gris : une mention de licence en petites lettres rouges disparaît, même imprimée à travers le titre ;
2. l'encre : ce qui est nettement plus sombre que le papier autour, pour qu'une photo ombrée se lise comme un scan ;
3. le cadre : de part et d'autre, tout ce qui est imprimé (portées, titre, instrument, compositeur) et la même petite
   marge ; en haut, le premier texte utile, jamais entamé ;
4. l'image : le papier, gris ou jaune, devient blanc, et les traits fins sont foncés pour survivre à la réduction.

Aucune image ne fait échouer le cadrage : sans titre ni encre reconnus, c'est le haut de la page.
"""
import logging
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageChops

journal = logging.getLogger("partitions.miniatures")

TAILLE = (560, 728)  # 10:13 ; affichée en « couvrir, alignée en haut », à toute proportion
PETIT_COTE_RENDU = 905  # px : la largeur imprimée y fait environ 800, de quoi réduire nettement sans rien inventer
PETIT_COTE_ANALYSE = 640  # px : 3 px par mm sur une feuille A4, assez pour séparer les lignes d'une portée
# Les longueurs sont en « millimètres d'une feuille A4 » : la page dont le petit côté est divisé en 210. Un carnet de
# défilé, plus petit, est donc agrandi comme on le regarderait de plus près.
MM_PETIT_COTE = 210
MARGE = 0.026  # à gauche, à droite et en haut, par rapport à la largeur du cadre
SEUIL_ENCRE = 0.72  # luminosité, par rapport au papier autour
SEUIL_PORTEE = 0.86  # une ligne de portée est plus fine qu'un pixel : elle est pâle
PETITES_LETTRES = 2.2  # mm : au plus, dans une mention de licence
LETTRES_MENTION = 20  # moins de petits morceaux rouges : les points et les accents d'un titre en couleur
MORCEAUX_MAX = 600  # lettres examinées : un en-tête en a moins de 500, un scan tramé des milliers de points
# Un trait ordinaire (le gris médian de l'encre) est foncé jusqu'à cette valeur : essayé de 0 à 0,75 aux tailles réelles,
# en dessous les portées fines s'effacent, au-dessus les pages chargées font des bandes noires.
NOIR_DES_TRAITS = 0.6
GAIN_MAX = 2.2


@dataclass(eq=False)
class Ligne:
    """Des lettres voisines de même taille : une ligne de texte, ou un bout de ligne (boîte en pixels de l'analyse)."""

    x0: int
    y0: int
    x1: int
    y1: int
    hauteurs: list = field(default_factory=list)

    @property
    def corps(self):
        """La hauteur des grandes lettres, sans se laisser tromper par un signe isolé."""
        return sorted(self.hauteurs)[int(0.8 * (len(self.hauteurs) - 1))]

    def __post_init__(self):
        self.haut_des_lettres = self.y0  # sans les accents

    def ajouter(self, x0, y0, x1, y1):
        self.x0, self.y0 = min(self.x0, x0), min(self.y0, y0)
        self.x1, self.y1 = max(self.x1, x1), max(self.y1, y1)
        self.haut_des_lettres = self.y0
        self.hauteurs.append(y1 - y0)


def image_titre(image):
    """La miniature « titre » (image en niveaux de gris, TAILLE) de cette page à l'endroit. Ne lève jamais d'exception."""
    try:
        gris = _en_gris(image.convert("RGB"))
        return _composer(gris, *_cadrer(gris))
    except Exception:  # noqa: BLE001 - une page étrange garde une miniature : le haut de la page
        journal.warning("Cadrage impossible : miniature du haut de la page", exc_info=True)
        try:
            cote = min(image.width, image.height * TAILLE[0] / TAILLE[1])
            gauche = (image.width - cote) / 2
            return _decouper(image.convert("L"), (gauche, 0, gauche + cote))
        except Exception:  # noqa: BLE001
            return Image.new("L", TAILLE, 255)


# ---------------------------------------------------------------------------
# Le gris et l'encre
# ---------------------------------------------------------------------------


def _en_gris(image):
    """
    La page en niveaux de gris, sans ses mentions en petites lettres rouges (« This PDF is exclusively licensed to… », en
    haut ou dans une marge). Un titre, un logo ou un tampon rouges, plus grands, restent : en gris.
    """
    from scipy import ndimage

    gris = image.convert("L")
    rouge, vert, bleu = image.split()
    ecart = np.asarray(ImageChops.subtract(rouge, ImageChops.lighter(vert, bleu)))
    vif = ecart > 60
    if not vif.any():
        return gris
    etiquettes, _nombre = ndimage.label(vif, structure=np.ones((3, 3), dtype=bool))
    boites = ndimage.find_objects(etiquettes)
    petite = PETITES_LETTRES * min(image.size) / MM_PETIT_COTE
    grandes = [boite for boite in boites if min(tranche.stop - tranche.start for tranche in boite) > petite]
    if len(boites) - len(grandes) < LETTRES_MENTION:
        return gris
    # Vu à travers un filtre rouge : le rouge devient blanc, le noir reste noir, même là où ils se croisent.
    encre_rouge = max(1.0, float(np.percentile(np.asarray(rouge)[vif], 20)))
    filtre = rouge.point([min(255, round(valeur * 255 / encre_rouge)) for valeur in range(256)])
    mention = ecart > 12
    for boite in grandes:
        mention[boite] = False
    gris.paste(filtre, (0, 0), Image.fromarray(mention.astype(np.uint8) * 255))
    return gris


def _papier(lumiere):
    """La luminosité du papier sous chaque point (image de même taille) : l'encre est effacée, l'ombre d'une photo reste."""
    from scipy import ndimage

    pas = 8
    hauteur, largeur = lumiere.shape
    blocs = np.pad(lumiere, ((0, -hauteur % pas), (0, -largeur % pas)), mode="edge")
    papier = blocs.reshape(blocs.shape[0] // pas, pas, -1, pas).max(axis=(1, 3))
    papier = ndimage.grey_closing(papier, size=(5, 5), mode="nearest")  # plus large que le trait le plus gras d'un titre
    # Un logo noir ou un bord de scan n'est pas du papier sombre.
    papier = np.maximum(papier, max(1, 0.45 * np.percentile(papier, 95))).astype(np.uint8)
    return Image.fromarray(papier).resize(blocs.shape[::-1], Image.Resampling.BILINEAR).crop((0, 0, largeur, hauteur))


# ---------------------------------------------------------------------------
# Le cadre
# ---------------------------------------------------------------------------


def _cadrer(gris):
    """((gauche, haut, droite) en pixels de « gris », le papier) ; le cadre peut dépasser de la page : du blanc."""
    # Une feuille en largeur montre peut-être deux pages : chacune garde assez de pixels.
    cote = min(gris.size) if gris.width < 1.2 * gris.height else min(gris.width / 2, gris.height)
    reduction = max(1.0, cote / PETIT_COTE_ANALYSE)
    petite = gris
    if reduction > 1:
        taille = max(1, round(gris.width / reduction)), max(1, round(gris.height / reduction))
        petite = gris.resize(taille, Image.Resampling.BOX)
    lumiere = np.asarray(petite)
    papier = _papier(lumiere)
    rapport = lumiere / np.asarray(papier)
    cadre = _cadre_de_la_page(rapport < SEUIL_ENCRE, rapport < SEUIL_PORTEE)
    return [valeur * gris.width / petite.width for valeur in cadre], papier


def _cadre_de_la_page(encre, pale):
    """
    (gauche, haut, droite) en pixels de l'analyse ; encre : celle des lettres, pale : celle des portées. Une feuille qui
    montre deux pages côte à côte est cadrée sur l'une des deux : celle qui a le plus grand titre, sinon la gauche.
    """
    encre = _sans_les_bords(encre)
    milieu = _pliure(encre, pale)
    if milieu is None:
        return _poser(encre, *_lire(encre, pale))
    moities = [(encre[:, :milieu], pale[:, :milieu], 0), (encre[:, milieu:], pale[:, milieu:], milieu)]
    lues = [(moitie, decalage, *_lire(moitie, claire)) for moitie, claire, decalage in moities]
    moitie, decalage, *lecture = max(lues, key=lambda lue: lue[-1][0].corps if lue[-1] else 0)
    gauche, haut, droite = _poser(moitie, *lecture)
    return gauche + decalage, haut, droite + decalage


def _mm(encre):
    return min(encre.shape) / MM_PETIT_COTE


def _lire(encre, pale):
    """(une portée ?, lignes de texte de l'en-tête, celles du titre)."""
    portee = _premiere_portee(pale)
    limite = portee if portee is not None else round(encre.shape[0] * 0.7)  # page de garde : le titre est au milieu
    lignes = _lignes_de_texte(encre, limite)
    return portee is not None, lignes, _titre(lignes, encre.shape[1], limite, _mm(encre))


def _poser(encre, musique, lignes, titre):
    """(gauche, haut, droite) : tout ce qui est imprimé, à partir du premier texte utile."""
    largeur = encre.shape[1]
    mm = _mm(encre)
    blocs = _blocs(encre.sum(axis=0) > mm, mm)
    rangees = np.flatnonzero(encre.sum(axis=1) > mm)
    if not blocs or not rangees.size:
        return largeur * 0.1, 0, largeur * 0.9
    if musique:  # les portées : ni la mention écrite dans la marge, ni la page d'à côté restée blanche
        blocs = [max(blocs, key=lambda bloc: bloc[1] - bloc[0])]
    gauche, droite = blocs[0][0], blocs[-1][1]
    haut = titre[0].y0 if titre else int(rangees[0])
    for ligne in sorted(lignes, key=lambda ligne: ligne.y1, reverse=True):
        poussiere = ligne.corps < 3 * mm and (len(ligne.hauteurs) < 2 or ligne.x1 - ligne.x0 < 3 * mm)
        # De petites lettres loin au-dessus du titre : le nom de l'acheteur, pas celui de l'instrument.
        mention = titre and ligne.corps <= PETITES_LETTRES * mm and ligne.y1 < haut - 6 * mm
        if not poussiere and not mention:
            gauche, haut, droite = min(gauche, ligne.x0), min(haut, ligne.y0), max(droite, ligne.x1)
    # Au moins la moitié d'une page : trois mesures ne remplissent pas la miniature à elles seules.
    cadre = max((droite - gauche) / (1 - 2 * MARGE), min(encre.shape) / 2)
    milieu = (gauche + droite) / 2
    return milieu - cadre / 2, haut - MARGE * cadre, milieu + cadre / 2


def _blocs(colonnes, mm):
    """(début, fin) des blocs imprimés, d'après les colonnes qui ont de l'encre : 5 mm au moins les séparent."""
    bords = np.flatnonzero(np.diff(np.concatenate(([0], colonnes.astype(np.int8), [0])))).tolist()
    blocs = []
    for debut, fin in zip(bords[::2], bords[1::2], strict=True):
        if blocs:
            avant, dernier = blocs[-1]
            # Un bloc aussi étroit : une lettre, collée à son mot, ou le bord d'une feuille scannée, qui ne compte pas.
            trait = min(fin - debut, dernier - avant) < 2 * mm
            if debut - dernier <= (2 if trait else 5) * mm:
                debut = blocs.pop()[0]
        blocs.append((debut, fin))
    return [bloc for bloc in blocs if bloc[1] - bloc[0] >= 2 * mm]


def _sans_les_bords(encre):
    """L'encre sans les bandes sombres le long des bords : ombre du capot, bord de la feuille scannée."""
    from scipy import ndimage

    mm = _mm(encre)
    etiquettes, _nombre = ndimage.label(encre, structure=np.ones((3, 3), dtype=bool))
    propre = encre.copy()
    for numero, tranches in enumerate(ndimage.find_objects(etiquettes), start=1):
        for travers, long, cote in zip(tranches, reversed(tranches), encre.shape, strict=True):
            debut, fin = travers.start, travers.stop
            au_bord = (debut < 2 * mm and fin < 8 * mm) or (fin > cote - 2 * mm and debut > cote - 8 * mm)
            if au_bord and long.stop - long.start >= 30 * mm:
                propre[tranches][etiquettes[tranches] == numero] = False
    return propre


def _pliure(encre, pale):
    """Abscisse de la bande blanche qui sépare deux pages côte à côte, ou None : page seule."""
    hauteur, largeur = encre.shape
    if largeur < 1.2 * hauteur:
        return None
    debut, fin = round(largeur * 0.44), round(largeur * 0.56)
    vides = encre[:, debut:fin].sum(axis=0) <= hauteur * 0.004
    bords = np.flatnonzero(np.diff(np.concatenate(([0], vides.astype(np.int8), [0]))))
    if not bords.size:
        return None
    bandes = sorted(((b - a, a, b) for a, b in zip(bords[::2], bords[1::2], strict=True)), reverse=True)
    epaisseur, a, b = bandes[0]
    if epaisseur < largeur * 0.008:
        return None
    milieu = debut + int(a + b) // 2
    # Une page à l'italienne presque vide a aussi un blanc au milieu : il faut de la musique, et de l'encre de chaque côté.
    moitie_vide = min(encre[:, :milieu].sum(), encre[:, milieu:].sum()) < 0.1 * encre.sum()
    if moitie_vide or all(_premiere_portee(moitie) is None for moitie in (pale[:, :milieu], pale[:, milieu:])):
        return None
    return milieu


# ---------------------------------------------------------------------------
# Portées et texte
# ---------------------------------------------------------------------------


def _premiere_portee(encre):
    """
    Le haut de la première portée, ou None. Lu dans dix bandes verticales : une page un peu de travers y garde des lignes
    assez droites. Un titre souligné ou encadré n'a pas quatre lignes rapprochées ; un titre gras a des blancs.
    """
    mm = _mm(encre)
    fenetre = max(5, round(9 * mm))
    epaisse = encre.copy()
    epaisse[1:] |= encre[:-1]  # une ligne qui descend d'un pixel dans la bande reste une ligne
    trouvees = []
    for bande in np.array_split(epaisse, 10, axis=1):
        pleines = np.flatnonzero(bande.sum(axis=1) >= 0.85 * max(1, bande.shape[1]))
        if pleines.size < 4:
            continue
        debuts = pleines[np.concatenate(([True], np.diff(pleines) > 1))]
        for debut in debuts:
            proches = pleines[(pleines >= debut) & (pleines < debut + fenetre)]
            traits = 1 + int((np.diff(proches) > 1).sum())
            etendue = proches[-1] - proches[0] + 1
            # Quatre lignes, ou une bande sombre où elles se touchent (scan épais).
            if etendue >= 3.2 * mm and (traits >= 4 or proches.size >= 0.55 * etendue):
                trouvees.append(int(debut))
                break
    if len(trouvees) < 3:
        return None
    # Une bande isolée tout en haut n'est pas une portée ; une bande qui n'a vu que la suivante ne compte pas non plus.
    return next((y for y in sorted(trouvees) if sum(y <= autre <= y + 12 * mm for autre in trouvees) >= 3), None)


def _lignes_de_texte(encre, limite):
    """Les lignes de texte au-dessus de « limite », de gauche à droite."""
    from scipy import ndimage

    mm = _mm(encre)
    entete = encre[: max(1, min(encre.shape[0], round(limite + 6 * mm)))]
    etiquettes, _nombre = ndimage.label(entete, structure=np.ones((3, 3), dtype=bool))
    lettres, signes = [], []
    for rangees, colonnes in ndimage.find_objects(etiquettes):
        x0, y0, x1, y1 = colonnes.start, rangees.start, colonnes.stop, rangees.stop
        haut, large = y1 - y0, x1 - x0
        if y1 > limite - 0.5 * mm or haut > 24 * mm or large > 160 * mm:
            continue  # portée, note au-dessus de la portée, bord de scan, cadre
        if haut < 1.2 * mm:
            signes.append((x0, y0, x1, y1))  # accent, point, tiret : rattaché ensuite, sans compter dans la taille
        elif large <= 12 * haut:
            lettres.append((x0, y0, x1, y1))
    # Chaque morceau est ensuite comparé aux autres : une trame prendrait des dizaines de secondes. Le titre est grand.
    lettres = sorted(lettres, key=lambda boite: boite[1] - boite[3])[:MORCEAUX_MAX]
    signes = signes if len(signes) <= MORCEAUX_MAX else []
    lignes = []
    for x0, y0, x1, y1 in sorted(lettres):
        haut = y1 - y0
        for ligne in reversed(lignes):
            corps = max(ligne.hauteurs)
            commun = min(y1, ligne.y1) - max(y0, ligne.y0)
            if (
                x0 - ligne.x1 <= max(0.9 * max(corps, haut), 4.5 * mm)  # petites lettres : « Arr. : Untel » reste entier
                and commun >= 0.5 * min(haut, corps)
                and max(haut, corps) <= 2.3 * min(haut, corps)
            ):
                ligne.ajouter(x0, y0, x1, y1)
                break
        else:
            lignes.append(Ligne(x0, y0, x1, y1, [haut]))
    # Un accent, un point ou un tiret rejoint sa ligne sans compter dans la taille des lettres ; sinon, il reste seul.
    accents = [ligne for ligne in lignes if ligne.x1 - ligne.x0 <= 6 * mm and ligne.y1 - ligne.y0 <= 5 * mm]
    lignes = [ligne for ligne in lignes if ligne not in accents]
    accents += [Ligne(*boite, [boite[3] - boite[1]]) for boite in signes]
    seuls = []
    for accent in accents:
        for ligne in lignes:
            if _accompagne(accent, ligne):
                ligne.x0, ligne.y0 = min(ligne.x0, accent.x0), min(ligne.y0, accent.y0)
                ligne.x1, ligne.y1 = max(ligne.x1, accent.x1), max(ligne.y1, accent.y1)
                break
        else:
            seuls.append(accent)
    return lignes + seuls


def _accompagne(accent, ligne):
    """Un accent touche presque les lettres : une petite lettre de la ligne du dessus est plus loin."""
    corps = ligne.corps
    return (
        accent.y1 - accent.y0 <= 0.4 * corps
        and accent.x1 - accent.x0 <= corps
        and ligne.x0 - 0.4 * corps <= accent.x0
        and accent.x1 <= ligne.x1 + 0.4 * corps
        and accent.y1 >= ligne.haut_des_lettres - 0.2 * corps
        and accent.y0 >= ligne.haut_des_lettres - 0.5 * corps
        and accent.y0 <= ligne.y1 + 0.2 * corps
    )


def _titre(lignes, largeur, limite, mm):
    """La ou les lignes du titre, de haut en bas ([] : aucune ne se détache)."""

    def note(ligne):
        ecart = abs((ligne.x0 + ligne.x1) / 2 / largeur - 0.5)
        return ligne.corps * (1 - 2 * max(0, ecart - 0.08)) * (1 - 0.35 * ligne.y0 / max(limite, 1))

    # Un numéro est haut mais court ; un titre est plus large que haut. Un logo et le nom de l'instrument sont dans un coin.
    possibles = [l for l in lignes if l.corps >= 1.8 * mm and l.x1 - l.x0 >= max(1.6 * l.corps, 7 * mm)]
    if not possibles:
        return []
    seuil = 0.72 * max(note(ligne) for ligne in possibles)
    grandes = sorted((ligne for ligne in possibles if note(ligne) >= seuil), key=lambda ligne: ligne.y0)
    titre = [grandes[0]]
    for ligne in grandes[1:]:  # titre sur deux lignes, ou en deux morceaux sur la même ligne
        precedente = titre[-1]
        if ligne.y0 - precedente.y1 <= 1.5 * precedente.corps and abs(ligne.corps - precedente.corps) <= 0.35 * precedente.corps:
            titre.append(ligne)
    return titre


# ---------------------------------------------------------------------------
# L'image
# ---------------------------------------------------------------------------


def _decouper(image, cadre):
    """Ce cadre (gauche, haut, droite) de l'image, à la taille de la miniature ; blanc hors de la page."""
    gauche, haut, droite = cadre
    bas = haut + (droite - gauche) * TAILLE[1] / TAILLE[0]
    x0, y0, x1, y1 = (round(valeur) for valeur in (gauche, haut, droite, bas))
    morceau = Image.new("L", (max(1, x1 - x0), max(1, y1 - y0)), 255)
    morceau.paste(image, (-x0, -y0))
    return morceau.resize(TAILLE, Image.Resampling.LANCZOS)


def _composer(gris, cadre, papier):
    """Le cadre de cette page : papier blanc, traits assez foncés pour rester visibles dans une vignette."""
    fond = _decouper(papier, [valeur * papier.width / gris.width for valeur in cadre])
    clarte = np.asarray(_decouper(gris, cadre)) / np.maximum(np.asarray(fond), 1.0)
    # Le grain du papier : presque tout ce qui n'est pas de l'encre devient tout à fait blanc.
    vides = clarte[clarte > SEUIL_PORTEE]
    blanc = float(np.percentile(vides, 15)) if vides.size else 1.0
    noir = np.clip(1 - clarte / blanc, 0, 1)
    traits = noir[noir > 0.12]
    gain = float(np.clip(NOIR_DES_TRAITS / np.median(traits), 1, GAIN_MAX)) if traits.size else 1.0
    return Image.fromarray(np.uint8(np.round(255 * (1 - np.clip(noir * gain, 0, 1)))))
