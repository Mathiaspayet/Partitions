"""
Fabrication d'un livret (setlist ou œuvre) ou d'un export annoté : un PDF A4 (architecture §8.3).

Chaque page de partition est recopiée sans perte (web.pdf.pages), avec la rotation d'affichage mais
sans rognage, dans l'ordre naturel des pages ; ses annotations sont dessinées par-dessus (liens de
saut exclus), et la marge haute porte l'en-tête « 3/14 · Titre · Trompette en Sib 2 · p. 1/2 ».
Un livret de setlist commence par un sommaire cliquable ; un élément sans partie donne une page
« Tacet : Titre », « Pas de partie : Titre » ou une page de pause.
"""
import io
import math
from dataclasses import dataclass, field

from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas as canvas_reportlab

from . import dessin, pages

GRIS = HexColor("#5b6472")
ENCRE = HexColor("#1d2430")
TAILLE_ENTETE = 9
LIGNES_PAR_PAGE_SOMMAIRE = 28


@dataclass
class Morceau:
    """Un élément du livret : une partie à recopier, ou une page spéciale (texte seul)."""

    titre: str
    numero: int | None = None
    total: int | None = None
    libelle: str = ""
    chemin: str | None = None  # chemin absolu du PDF de la partie, ou None pour une page spéciale
    rotations: list = field(default_factory=list)  # rotation d'affichage de chaque page
    annotations: dict = field(default_factory=dict)  # index de page -> [(type, donnees)]
    special: str = ""  # texte de la page spéciale (« Tacet : Titre »...)
    note: str = ""  # note de la setlist, imprimée sous le texte d'une page spéciale


@dataclass
class _Page:
    morceau: Morceau
    index: int | None  # page du PDF source (0 = première), None pour une page spéciale
    nb: int


def _ajuster_texte(texte, largeur_max, taille):
    """Raccourcit un texte (« … ») pour qu'il tienne sur largeur_max points."""
    if stringWidth(texte, dessin.POLICE, taille) <= largeur_max:
        return texte
    while texte and stringWidth(texte + "…", dessin.POLICE, taille) > largeur_max:
        texte = texte[:-1]
    return texte.rstrip() + "…"


def entete(morceau, index, nb):
    """« 3/14 · Titre · Trompette en Sib 2 · p. 1/2 » (sans numéro hors setlist)."""
    elements = []
    if morceau.numero and morceau.total:
        elements.append(f"{morceau.numero}/{morceau.total}")
    elements.append(morceau.titre)
    if morceau.libelle:
        elements.append(morceau.libelle)
    if index is not None and nb > 1:
        elements.append(f"p. {index + 1}/{nb}")
    return dessin.texte_pdf(" · ".join(elements))


def _dessiner_entete(c, texte, largeur, hauteur):
    c.setFillColor(GRIS)
    c.setFont(dessin.POLICE, TAILLE_ENTETE)
    c.drawString(pages.MARGE, hauteur - 21, _ajuster_texte(texte, largeur - 2 * pages.MARGE, TAILLE_ENTETE))


def _lignes(texte, largeur_max, taille):
    """Découpe un texte en lignes qui tiennent sur largeur_max points (mots entiers)."""
    resultat = []
    for paragraphe in str(texte).splitlines() or [""]:
        ligne = ""
        for mot in paragraphe.split():
            essai = f"{ligne} {mot}".strip()
            if stringWidth(essai, dessin.POLICE, taille) <= largeur_max or not ligne:
                ligne = essai
            else:
                resultat.append(ligne)
                ligne = mot
        resultat.append(ligne)
    return resultat


def _dessiner_special(c, morceau, largeur, hauteur):
    c.setFillColor(ENCRE)
    taille = 30
    y = hauteur * 0.58
    for ligne in _lignes(dessin.texte_pdf(morceau.special), largeur - 4 * pages.MARGE, taille)[:6]:
        c.setFont(dessin.POLICE, taille)
        c.drawCentredString(largeur / 2, y, ligne)
        y -= taille * 1.3
    if morceau.note:
        c.setFillColor(GRIS)
        for ligne in _lignes(dessin.texte_pdf(morceau.note), largeur - 6 * pages.MARGE, 16)[:12]:
            y -= 4
            c.setFont(dessin.POLICE, 16)
            c.drawCentredString(largeur / 2, y, ligne)
            y -= 16 * 1.3


def _dessiner_annotations(c, placement, annotations):
    c.saveState()
    c.transform(*placement.vers_feuille)
    chemin = c.beginPath()
    chemin.rect(0, 0, placement.largeur_repere, placement.hauteur_repere)
    c.clipPath(chemin, stroke=0, fill=0)
    for type_annotation, donnees in annotations:
        dessin.dessiner_annotation(c, type_annotation, donnees, placement.largeur_repere, placement.hauteur_repere)
    c.restoreState()


def _plan(morceaux):
    """Liste des pages à produire (hors sommaire) ; lit le nombre de pages de chaque PDF."""
    plan, lecteurs = [], {}
    for morceau in morceaux:
        lecteur = None
        if morceau.chemin:
            try:
                lecteur = lecteurs.get(morceau.chemin) or PdfReader(morceau.chemin)
                lecteurs[morceau.chemin] = lecteur
                nb = len(lecteur.pages)
            except (OSError, ValueError, Exception):  # noqa: BLE001 - un PDF illisible donne une page explicative
                lecteur = None
            if lecteur is None or nb == 0:
                morceau.special = morceau.special or f"Fichier introuvable : {morceau.titre}"
                morceau.chemin = None
        if morceau.chemin:
            plan.extend(_Page(morceau, i, nb) for i in range(nb))
        else:
            plan.append(_Page(morceau, None, 1))
    return plan, lecteurs


def _dessiner_sommaire(c, sommaire, entrees, page_sommaire, nb_pages_sommaire, decalage):
    """Une page du sommaire ; renvoie les rectangles de liens [(rect, index de page cible)]."""
    largeur, hauteur = A4
    liens = []
    y = hauteur - 70
    if page_sommaire == 0:
        c.setFillColor(ENCRE)
        c.setFont(dessin.POLICE, 22)
        c.drawString(pages.MARGE * 2, y, _ajuster_texte(dessin.texte_pdf(sommaire["titre"]), largeur - 4 * pages.MARGE, 22))
        y -= 22
        c.setFillColor(GRIS)
        c.setFont(dessin.POLICE, 11)
        for ligne in sommaire.get("lignes", []):
            c.drawString(pages.MARGE * 2, y, _ajuster_texte(dessin.texte_pdf(ligne), largeur - 4 * pages.MARGE, 11))
            y -= 15
        y -= 16
    debut = page_sommaire * LIGNES_PAR_PAGE_SOMMAIRE
    for texte_numero, titre, cible in entrees[debut : debut + LIGNES_PAR_PAGE_SOMMAIRE]:
        numero_page = str(cible + 1)
        c.setFillColor(ENCRE)
        c.setFont(dessin.POLICE, 13)
        gauche = pages.MARGE * 2
        c.drawString(gauche, y, texte_numero)
        x_titre = gauche + 34
        largeur_titre = largeur - x_titre - 2 * pages.MARGE - 40
        c.drawString(x_titre, y, _ajuster_texte(dessin.texte_pdf(titre), largeur_titre, 13))
        c.setFillColor(GRIS)
        c.drawRightString(largeur - 2 * pages.MARGE, y, numero_page)
        liens.append(((gauche - 4, y - 6, largeur - 2 * pages.MARGE + 4, y + 15), cible))
        y -= 24
    if nb_pages_sommaire > 1:
        c.setFillColor(GRIS)
        c.setFont(dessin.POLICE, TAILLE_ENTETE)
        c.drawRightString(largeur - pages.MARGE, 20, f"Sommaire {page_sommaire + 1}/{nb_pages_sommaire}")
    return liens


def produire(morceaux, *, sommaire=None, titre_document=""):
    """
    Fabrique le PDF et renvoie ses octets. « sommaire » : None (export annoté, livret d'une œuvre)
    ou {"titre": ..., "lignes": [...]} pour un livret de setlist.
    """
    dessin.enregistrer_police()
    plan, lecteurs = _plan(morceaux)
    nb_sommaire = max(1, math.ceil(len(morceaux) / LIGNES_PAR_PAGE_SOMMAIRE)) if sommaire else 0

    # 1. Les entrées du sommaire : premier numéro de page de chaque morceau.
    entrees, deja = [], set()
    for position, page in enumerate(plan):
        if id(page.morceau) not in deja:
            deja.add(id(page.morceau))
            numero = f"{page.morceau.numero}." if page.morceau.numero else "–"
            entrees.append((numero, page.morceau.titre, nb_sommaire + position))

    # 2. Le calque reportlab : sommaire, en-têtes, pages spéciales et annotations.
    sortie_calque = io.BytesIO()
    c = canvas_reportlab.Canvas(sortie_calque, pagesize=A4, invariant=1, pageCompression=1)
    liens_sommaire, formats = [], []
    for page_sommaire in range(nb_sommaire):
        c.setPageSize(A4)
        liens_sommaire.append(_dessiner_sommaire(c, sommaire, entrees, page_sommaire, nb_sommaire, nb_sommaire))
        formats.append((A4, None))
        c.showPage()
    for page in plan:
        if page.index is None:
            largeur, hauteur = A4
            c.setPageSize(A4)
            _dessiner_entete(c, entete(page.morceau, None, 1), largeur, hauteur)
            _dessiner_special(c, page.morceau, largeur, hauteur)
            formats.append((A4, None))
        else:
            source = lecteurs[page.morceau.chemin].pages[page.index]
            rotations = page.morceau.rotations
            rotation = rotations[page.index] if page.index < len(rotations) else 0
            placement = pages.placer(source, rotation)
            largeur, hauteur = placement.largeur_feuille, placement.hauteur_feuille
            c.setPageSize((largeur, hauteur))
            _dessiner_entete(c, entete(page.morceau, page.index, page.nb), largeur, hauteur)
            _dessiner_annotations(c, placement, page.morceau.annotations.get(page.index, []))
            formats.append(((largeur, hauteur), (source, placement)))
        c.showPage()
    c.save()
    calque = PdfReader(io.BytesIO(sortie_calque.getvalue()))

    # 3. Les pages finales : page vierge + contenu d'origine (sans perte) + calque.
    writer = PdfWriter()
    for numero, ((largeur, hauteur), contenu) in enumerate(formats):
        feuille = writer.add_blank_page(width=largeur, height=hauteur)
        if contenu is not None:
            pages.poser(feuille, *contenu)
        feuille.merge_page(calque.pages[numero])
    for page_sommaire, liens in enumerate(liens_sommaire):
        for rect, cible in liens:
            writer.add_annotation(page_number=page_sommaire, annotation=Link(rect=rect, target_page_index=cible))
    for numero, titre, cible in entrees:
        writer.add_outline_item(dessin.texte_pdf(f"{numero} {titre}" if numero != "–" else titre), cible)
    writer.add_metadata({"/Title": dessin.texte_pdf(titre_document), "/Producer": "Partitions"})
    sortie = io.BytesIO()
    writer.write(sortie)
    return sortie.getvalue()
