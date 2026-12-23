"""
Feuille de setlist (web:feuille_setlist, §8.3) : une seule page A4, lisible de loin.

Police d'au moins 24 pt : on essaie 32 pt, puis on réduit jusqu'à 24 pt ; si la liste ne tient
toujours pas, on passe sur deux colonnes (24 pt). Pour chaque morceau : n°, titre, tonalité, tempo,
durée, « → enchaîner » et la note de la setlist.
"""
import io
import unicodedata

from django.utils.formats import date_format
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as canvas_reportlab

from bibliotheque import navigation

from ..setlists_etat import elements_lisibles, oeuvres_des_elements
from . import dessin
from .livret import _ajuster_texte

TAILLE_MAX = 32
TAILLE_MIN = 24
MARGE = 36
ENCRE = HexColor("#1d2430")
GRIS = HexColor("#5b6472")
INTERLIGNE = 1.22


def duree_texte(secondes):
    if not secondes:
        return ""
    minutes, reste = divmod(int(secondes), 60)
    return f"{minutes}:{reste:02d}"


def lignes_de(setlist, regard=None):
    """
    Les blocs à imprimer, un par élément : [(texte, style)], style ∈ {"titre", "detail", "pause", "texte"}.
    Un morceau ou une partition reçue que « regard » (droits.Regard) ne voit pas s'appelle « Pas dans vos groupes ».
    """
    elements = elements_lisibles(setlist.elements, regard)
    oeuvres = oeuvres_des_elements(elements, regard)
    blocs, numero = [], 0
    for element in elements:
        nature = element.get("type")
        if nature in navigation.NUMEROTES:
            numero += 1
        if nature == "oeuvre":
            oeuvre = oeuvres.get(element.get("oeuvre"))
            titre = oeuvre.titre if oeuvre is not None and not oeuvre.supprime else navigation.TITRE_SUPPRIMEE
            bloc = [(f"{numero}. {titre}", "titre")]
            details = []
            if oeuvre is not None:
                details += [oeuvre.tonalite, oeuvre.tempo, duree_texte(oeuvre.duree_secondes)]
            if element.get("enchainer"):
                details.append("→ enchaîner")
            details = [d for d in details if d]
            if details:
                bloc.append(("   ".join(details), "detail"))
            if element.get("note"):
                bloc.append((element["note"], "detail"))
        elif nature == "fichier":
            bloc = [(f"{numero}. {element.get('titre') or 'Partition reçue'}", "titre")]
        elif nature == "pause":
            bloc = [(f"— {element.get('texte') or navigation.TITRE_PAUSE} —", "pause")]
        else:
            bloc = [(element.get("texte") or "", "texte")]
        blocs.append(bloc)
    return blocs


ESPACE_BLOC = 0.35  # en tailles de police, entre deux éléments
ESPACE_COMPACT = 0.08


def compacter(bloc):
    """Une seule ligne par élément (titre, et « → » s'il faut enchaîner) : pour les très longues setlists."""
    texte, style = bloc[0]
    if any("→ enchaîner" in ligne for ligne, _style in bloc[1:]):
        texte += " →"
    return [(texte, style)]


def _hauteur(blocs, taille, espace):
    return sum(len(bloc) * taille * INTERLIGNE + taille * espace for bloc in blocs)


def _disposition(blocs, hauteur_utile):
    """
    (taille, colonnes, compact) : la plus grande taille (32 à 24 pt) qui tient sur une colonne, sinon
    deux colonnes en 24 pt, sinon une ligne par élément (une puis deux colonnes).
    """
    for taille in range(TAILLE_MAX, TAILLE_MIN - 1, -1):
        if _hauteur(blocs, taille, ESPACE_BLOC) <= hauteur_utile:
            return taille, 1, False
    if _hauteur(blocs, TAILLE_MIN, ESPACE_BLOC) <= 2 * hauteur_utile * 0.95:
        return TAILLE_MIN, 2, False
    compacts = [compacter(bloc) for bloc in blocs]
    if _hauteur(compacts, TAILLE_MIN, ESPACE_COMPACT) <= hauteur_utile:
        return TAILLE_MIN, 1, True
    return TAILLE_MIN, 2, True


def entete(setlist):
    morceaux = [setlist.titre]
    quand = []
    if setlist.date:
        quand.append(date_format(setlist.date, "l j F").capitalize())
    if setlist.heure:
        quand.append(setlist.heure.strftime("%H h %M"))
    if setlist.lieu:
        quand.append(setlist.lieu)
    return morceaux[0], " · ".join(quand)


def produire(setlist, regard=None):
    """Les octets du PDF (une page A4), pour celui qui regarde (droits.Regard ; None : sans rien cacher)."""
    dessin.enregistrer_police()
    largeur, hauteur = A4
    sortie = io.BytesIO()
    c = canvas_reportlab.Canvas(sortie, pagesize=A4, invariant=1)
    c.setTitle(dessin.texte_pdf(setlist.titre))
    titre, quand = entete(setlist)
    y = hauteur - MARGE - TAILLE_MIN
    c.setFillColor(ENCRE)
    c.setFont(dessin.POLICE, TAILLE_MIN + 4)
    c.drawString(MARGE, y, _ajuster_texte(dessin.texte_pdf(titre), largeur - 2 * MARGE, TAILLE_MIN + 4))
    if quand:
        y -= TAILLE_MIN * 1.1
        c.setFillColor(GRIS)
        c.setFont(dessin.POLICE, TAILLE_MIN * 0.75)
        c.drawString(MARGE, y, _ajuster_texte(dessin.texte_pdf(quand), largeur - 2 * MARGE, TAILLE_MIN * 0.75))
    y -= TAILLE_MIN * 0.9
    c.setStrokeColor(GRIS)
    c.line(MARGE, y, largeur - MARGE, y)
    haut = y - 8

    blocs = lignes_de(setlist, regard)
    taille, colonnes, compact = _disposition(blocs, haut - MARGE)
    if compact:
        blocs = [compacter(bloc) for bloc in blocs]
    espace = ESPACE_COMPACT if compact else ESPACE_BLOC
    largeur_colonne = (largeur - 2 * MARGE - (colonnes - 1) * 18) / colonnes
    colonne, y = 0, haut
    for numero_bloc, bloc in enumerate(blocs):
        besoin = len(bloc) * taille * INTERLIGNE
        if y - besoin < MARGE:
            colonne += 1
            y = haut
            if colonne >= colonnes:
                reste = len(blocs) - numero_bloc
                c.setFillColor(GRIS)
                c.setFont(dessin.POLICE, TAILLE_MIN)
                c.drawRightString(largeur - MARGE, MARGE / 2, f"… et {reste} de plus")
                break
        x = MARGE + colonne * (largeur_colonne + 18)
        for texte, style in bloc:
            y -= taille * INTERLIGNE
            c.setFillColor(ENCRE if style in ("titre", "pause") else GRIS)
            c.setFont(dessin.POLICE, taille)
            retrait = taille * 1.2 if style == "detail" else 0
            c.drawString(x + retrait, y + taille * 0.2, _ajuster_texte(dessin.texte_pdf(texte), largeur_colonne - retrait, taille))
        y -= taille * espace
    c.showPage()
    c.save()
    return sortie.getvalue()


def nom_fichier(setlist):
    """Nom proposé au téléchargement, encodé pour l'en-tête Content-Disposition."""
    from urllib.parse import quote

    base = unicodedata.normalize("NFC", f"Feuille {setlist.titre}.pdf").replace("/", "-")
    return quote(base)
