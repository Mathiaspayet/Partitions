"""
Fabriques communes aux tests de l'import (aucun test ici) : PDF et photos d'essai, analyses (§5.1)
et propositions (§5.2) écrites à la main, doublures des modules de reconnaissance.

Les modules importation.analyse et importation.decoupage sont écrits à part (reconnaissance) : ici,
ils sont remplacés par des doublures qui renvoient une analyse écrite à la main.
"""
import io
import sys
import types
from contextlib import contextmanager
from unittest import mock

from bibliotheque import fichiers
from bibliotheque.management.commands.donnees_demo import pdf_de_partie
from bibliotheque.tests.outils import DossiersTemporaires

from importation import services
from importation.models import Import


# ---------------------------------------------------------------------------
# Fichiers d'essai
# ---------------------------------------------------------------------------


def pdf_partie(nb_pages=2, titre="Marche des Volontaires", libelle="Clarinette en Sib 1", graine=1):
    """Un PDF qui ressemble à une partie (reportlab, sortie stable)."""
    return pdf_de_partie(titre, "Louis Ganne", libelle, nb_pages, graine)


def pdf_pages_texte(textes, *, paysage=False):
    """Un PDF d'une page par texte (le texte en haut à gauche), pour reconnaître les pages extraites."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas

    taille = landscape(A4) if paysage else A4
    tampon = io.BytesIO()
    page = canvas.Canvas(tampon, pagesize=taille, invariant=1)
    for texte in textes:
        page.setFont("Helvetica", 14)
        page.drawString(50, taille[1] - 60, texte)
        page.rect(50, 100, taille[0] - 100, taille[1] - 200)
        page.showPage()
    page.save()
    return tampon.getvalue()


def texte_des_pages(contenu):
    """Le texte de chaque page d'un PDF (octets), lu par pypdf."""
    from pypdf import PdfReader

    return [page.extract_text().strip() for page in PdfReader(io.BytesIO(contenu)).pages]


def pdf_protege():
    """Un PDF qui demande un mot de passe pour s'ouvrir."""
    from pypdf import PdfReader, PdfWriter

    ecrivain = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_partie(1))))
    ecrivain.encrypt(user_password="secret", owner_password="secret-proprietaire")
    tampon = io.BytesIO()
    ecrivain.write(tampon)
    return tampon.getvalue()


def pdf_ressources_partagees(nb_pages=6, cote=160):
    """
    Un PDF de nb_pages pages qui partagent UN SEUL dictionnaire /Resources contenant une image par
    page (bruit, non compressible) : chaque page n'en dessine qu'une (cas des PDF de scanners et
    de certains logiciels de gravure, §3.5).
    """
    import random

    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        NumberObject,
        StreamObject,
    )

    hasard = random.Random(4)
    ecrivain = PdfWriter()
    images = DictionaryObject()
    for numero in range(nb_pages):
        image = StreamObject()
        image.set_data(bytes(hasard.getrandbits(8) for _ in range(cote * cote)))
        image.update(
            {
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(cote),
                NameObject("/Height"): NumberObject(cote),
                NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                NameObject("/BitsPerComponent"): NumberObject(8),
            }
        )
        images[NameObject(f"/Im{numero}")] = ecrivain._add_object(image)
    ressources = ecrivain._add_object(DictionaryObject({NameObject("/XObject"): images}))
    for numero in range(nb_pages):
        page = ecrivain.add_blank_page(width=300, height=300)
        contenu = DecodedStreamObject()
        contenu.set_data(f"q 200 0 0 200 50 50 cm /Im{numero} Do Q".encode())
        page[NameObject("/Contents")] = ecrivain._add_object(contenu)
        page[NameObject("/Resources")] = ressources
        page[NameObject("/MediaBox")] = ArrayObject([FloatObject(0), FloatObject(0), FloatObject(300), FloatObject(300)])
    tampon = io.BytesIO()
    ecrivain.write(tampon)
    return tampon.getvalue()


def jpeg(largeur=60, hauteur=40, *, orientation=None, couleur=(30, 30, 30)):
    from PIL import Image

    image = Image.new("RGB", (largeur, hauteur), couleur)
    tampon = io.BytesIO()
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation
        image.save(tampon, "JPEG", quality=90, exif=exif.tobytes())
    else:
        image.save(tampon, "JPEG", quality=90)
    return tampon.getvalue()


def png_transparent(largeur=40, hauteur=40):
    """PNG entièrement transparent sauf un carré noir au centre."""
    from PIL import Image

    image = Image.new("RGBA", (largeur, hauteur), (0, 0, 0, 0))
    for x in range(largeur // 4, 3 * largeur // 4):
        for y in range(hauteur // 4, 3 * hauteur // 4):
            image.putpixel((x, y), (0, 0, 0, 255))
    tampon = io.BytesIO()
    image.save(tampon, "PNG")
    return tampon.getvalue()


def heic(largeur=64, hauteur=48):
    import pillow_heif
    from PIL import Image

    pillow_heif.register_heif_opener()
    tampon = io.BytesIO()
    Image.new("RGB", (largeur, hauteur), (200, 30, 30)).save(tampon, "HEIF", quality=80)
    return tampon.getvalue()


# ---------------------------------------------------------------------------
# Analyse (§5.1) et proposition (§5.2) écrites à la main
# ---------------------------------------------------------------------------


def page_analyse(index, **valeurs):
    page = {
        "index": index,
        "source_texte": "pdf",
        "qualite_texte_pdf": 0.95,
        "blocs": [],
        "entete": "",
        "texte": "",
        "rotation": 0,
        "rotation_confiance": 0.95,
        "inclinaison": 0.0,
        "portees": {
            "nb": 10, "lignes_par_portee": [5, 5], "portees_par_systeme": 1, "interligne": 0.0105,
            "y_premiere": 0.15, "y_derniere": 0.9, "retrait_premier_systeme": 0.0,
        },
        "rognage": None,
        "coupure": None,
        "page_double": False,
        "debut_probable": 0.1,
        "instrument": None,
        "type": "partie",
        "titre": None,
        "numero_page": None,
        "accords": 0.0,
    }  # fmt: skip
    page.update(valeurs)
    return page


def analyse_ecrite(nb_pages, par_page=None):
    """Analyse de nb_pages pages ; par_page : {index: {clé: valeur}} pour les pages particulières."""
    par_page = par_page or {}
    pages = [page_analyse(index, **(par_page.get(index) or {})) for index in range(nb_pages)]
    return {"version": 1, "duree_ms": 1200, "signets": [], "pages": pages}


def oeuvre_proposee(cle="o1", titre="Marche des Volontaires", **valeurs):
    oeuvre = {
        "cle": cle, "existante": None, "titre": titre, "sous_titre": "", "compositeur": "Louis Ganne",
        "arrangeur": "", "parolier": "", "genre": "", "tonalite": "", "annee": None, "editeur": "",
        "confiance": {"titre": 0.95, "compositeur": 0.9}, "candidats": [],
    }  # fmt: skip
    oeuvre.update(valeurs)
    return oeuvre


def segment_propose(debut, fin, oeuvre="o1", **valeurs):
    segment = {
        "debut": debut, "fin": fin, "oeuvre": oeuvre, "type": "partie", "instrument": "Clarinette",
        "transposition": "sib", "cle": "sol", "pupitre": "1", "tonalite": "", "libelle": "",
        "copie_de": None, "ecarte": False, "remplace": None, "confiance": 0.95,
    }  # fmt: skip
    segment.update(valeurs)
    return segment


def proposition(oeuvres=None, segments=None, ensembles=None):
    return {
        "oeuvres": oeuvres if oeuvres is not None else [oeuvre_proposee()],
        "segments": segments if segments is not None else [segment_propose(0, 1)],
        "ensembles": ensembles or [],
    }


@contextmanager
def reconnaissance_simulee(analyse, proposition_rendue, *, erreur=None):
    """
    Remplace importation.analyse et importation.decoupage par des doublures : analyser() renvoie
    « analyse » (et appelle le rappel de progression), proposer() renvoie « proposition_rendue ».
    Donne les deux doublures (pour vérifier les appels).
    """
    faux_analyse = types.ModuleType("importation.analyse")
    faux_decoupage = types.ModuleType("importation.decoupage")

    def analyser(chemin_pdf, rappel_progression=None):
        if erreur is not None:
            raise erreur
        total = len(analyse["pages"])
        for numero in range(1, total + 1):
            if rappel_progression is not None:
                rappel_progression(numero, total)
        return analyse

    faux_analyse.analyser = mock.Mock(side_effect=analyser)
    faux_decoupage.proposer = mock.Mock(return_value=proposition_rendue)
    with mock.patch.dict(sys.modules, {"importation.analyse": faux_analyse, "importation.decoupage": faux_decoupage}):
        yield faux_analyse, faux_decoupage


# ---------------------------------------------------------------------------
# Imports tout prêts
# ---------------------------------------------------------------------------


class ImportsDEssai(DossiersTemporaires):
    """Mixin : dossiers temporaires et imports d'essai à différents états."""

    def recevoir_et_ranger(self, contenu, nom="Marche.pdf", *, source=Import.Source.WEB, utilisateur=None, **options):
        """Comme un envoi web suivi du passage du worker (tâche « recevoir_arrivee »)."""
        imp = services.recevoir(contenu, nom, source=source, utilisateur=utilisateur, **options)
        services.traiter_arrivee(imp)
        imp.refresh_from_db()
        return imp

    def import_a_verifier(self, contenu=None, nom="Marche.pdf", *, analyse=None, proposition_=None, **champs):
        """Un import « à vérifier » dont l'original est dans Originaux/ et l'analyse écrite à la main."""
        contenu = contenu if contenu is not None else pdf_partie(2)
        chemin = fichiers.ecrire_nouveau(fichiers.chemin_original(nom), contenu)
        nb_pages = services.verifier_lisible(fichiers.chemin_absolu(chemin))
        imp = Import.objects.create(
            source=champs.pop("source", Import.Source.WEB),
            nom_origine=champs.pop("nom_origine", nom),
            originaux=[{"chemin": chemin, "sha256": fichiers.sha256_fichier(fichiers.chemin_absolu(chemin)), "taille": len(contenu)}],
            chemin_pdf=chemin,
            nb_pages=nb_pages,
            etat=champs.pop("etat", Import.Etat.A_VERIFIER),
            analyse=analyse if analyse is not None else analyse_ecrite(nb_pages),
            proposition=proposition_ if proposition_ is not None else proposition(segments=[segment_propose(0, nb_pages - 1)]),
            **champs,
        )
        return imp
