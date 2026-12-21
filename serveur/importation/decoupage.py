"""
Découpage d'un import en parties (architecture §5.2, §5.6.5 et §3.5).

    proposer(analyse, nom_fichier, *, oeuvres_connues=None) -> dict au format §5.2
    extraire_pages(source, index_pages) -> octets d'un PDF ne contenant que ces pages
    controler_rendu(octets_pdf) -> None, ou DecoupageImpossible si une page ne s'affiche pas

La proposition est faite à partir de l'analyse (§5.1) seule : elle ne relit pas le PDF. Chaque
segment reçoit une confiance de 0 à 1 ; elle est calibrée sur le jeu d'essai (§13) pour qu'un
segment proposé avec une confiance d'au moins 0,9 soit juste dans au moins 98 % des cas.

L'extraction copie les pages sans les ré-encoder (pypdf) : la rotation et le rognage proposés ne sont
jamais écrits dans le PDF (§3.5). Rien n'est écrit sur le disque ici : l'appelant enregistre les
octets par les fonctions partagées (bibliotheque/fichiers.py).
"""
import io
import re
from pathlib import PurePath

from rapidfuzz import fuzz

from bibliotheque.normalisation import normaliser

from . import proposition
from .etiquettes import lire_etiquette, normaliser_pupitre

SEUIL_COUPURE = 0.5
DISTANCE_COPIE = 5  # bits de différence au plus entre deux vignettes « identiques » (§5.6.5, point 7)
TYPES_AVEC_PORTEES = ("partie", "lead_sheet", "tablature")
TYPES_SANS_PORTEE = ("grille", "paroles")


class DecoupageImpossible(Exception):
    """Les pages demandées ne peuvent pas être extraites ou affichées ; message prêt à montrer."""


# ---------------------------------------------------------------------------------------------
# Petits outils
# ---------------------------------------------------------------------------------------------


def distance_empreintes(a, b):
    """Bits différents entre deux empreintes (hachages perceptuels 64 bits en hexadécimal)."""
    if not a or not b:
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


_MOTS_DE_SUITE = {"suite", "cont", "continued", "fortsetzung", "seguito", "continuacion"}


def _titre_sans_suite(titre):
    """« Summer Nights (suite) » -> « summer nights »."""
    mots = normaliser(titre or "").split()
    while mots and mots[-1] in _MOTS_DE_SUITE:
        mots.pop()
    return " ".join(mots)


def titres_pareils(a, b):
    """Deux titres lus sont le même (à une erreur d'OCR près, « (suite) » ignoré)."""
    a, b = _titre_sans_suite(a), _titre_sans_suite(b)
    if not a or not b:
        return False
    return a == b or fuzz.ratio(a, b) >= 85


def _cle_etiquette(etiquette):
    if not etiquette:
        return None
    return (etiquette.get("nom") or etiquette.get("instrument"), etiquette.get("transposition") or "",
            normaliser_pupitre(etiquette.get("pupitre") or ""))


def _titre_du_fichier(nom_fichier):
    """« Marche_des_volontaires-clarinette.pdf » -> « Marche des volontaires clarinette »."""
    racine = PurePath(nom_fichier or "").stem
    racine = re.sub(r"[_\-.]+", " ", racine).strip()
    return racine[:1].upper() + racine[1:] if racine else ""


def _genre(page):
    """Rôle d'une page dans le découpage : conducteur, partie, lead_sheet, tablature, grille, paroles ou None."""
    portees = page.get("portees")
    if portees and portees.get("nb"):
        if portees.get("portees_par_systeme", 1) >= 4:
            return "conducteur"
        if page.get("type") in ("lead_sheet", "tablature"):
            return page["type"]
        return "partie"
    if page.get("type") in TYPES_SANS_PORTEE:
        return page["type"]
    return None  # garde, liste d'instrumentation, page blanche : couverte par aucun segment


def _famille(genre):
    """Pages qui peuvent se suivre dans un même segment : musique (portées), texte (grille, paroles), conducteur."""
    if genre in TYPES_AVEC_PORTEES:
        return "musique"
    if genre in TYPES_SANS_PORTEE:
        return "texte"
    return genre


# ---------------------------------------------------------------------------------------------
# Proposition
# ---------------------------------------------------------------------------------------------


def proposer(analyse, nom_fichier, *, oeuvres_connues=None):
    """
    Propose œuvres et segments (§5.2) à partir de l'analyse d'un PDF (§5.1).
    oeuvres_connues : queryset ou liste d'Oeuvre pour les candidats (None = pas de rapprochement).
    """
    pages = list(analyse.get("pages") or [])
    signets = {}
    for signet in analyse.get("signets") or []:
        if 0 <= signet.get("page", -1) < len(pages):
            signets.setdefault(signet["page"], signet.get("titre") or "")

    bruts = _segments_bruts(pages, signets)
    etiquette_fichier = lire_etiquette(_titre_du_fichier(nom_fichier))
    segments = []
    for brut in bruts:
        segments.append(_completer_segment(brut, pages, etiquette_fichier))
    _marquer_copies(segments, pages)
    oeuvres = _oeuvres(segments, bruts, pages, signets, nom_fichier, oeuvres_connues)
    _confiances(segments, bruts, pages)

    for segment, oeuvre in ((s, next(o for o in oeuvres if o["cle"] == s["oeuvre"])) for s in segments):
        segment["remplace"] = proposition.partie_remplacee(oeuvre["existante"], segment) \
            if oeuvre["existante"] else None
    for segment in segments:
        segment.pop("_titre", None)
    return {"oeuvres": oeuvres, "segments": segments, "ensembles": []}


def _segments_bruts(pages, signets):
    """
    Parcourt les pages et décide des coupures (§5.6.5). Renvoie des listes
    {"debut", "fin", "genre", "raison"} où raison dit pourquoi le segment commence.
    """
    bruts = []
    courant = None
    for index, page in enumerate(pages):
        genre = _genre(page)
        if genre is None:
            courant = None
            continue
        raison = None
        if courant is None:
            raison = "structure"
        elif _famille(genre) != _famille(courant["genre"]):
            raison = "structure"
        elif genre == "conducteur":
            # Point 2 : les noms à gauche des systèmes ne coupent jamais ; seul un nouveau titre le fait.
            if page.get("titre") and courant.get("titre") and not titres_pareils(page["titre"], courant["titre"]):
                raison = "titre"
        elif genre in TYPES_SANS_PORTEE:
            if index in signets or (page.get("titre") and not titres_pareils(page["titre"], courant.get("titre"))):
                raison = "titre"
        else:
            raison = _raison_de_couper(page, pages, courant, index in signets)
        if raison:
            courant = {"debut": index, "fin": index, "genre": genre, "raison": raison, "titre": page.get("titre"),
                       "etiquette": page.get("instrument")}
            bruts.append(courant)
        else:
            courant["fin"] = index
            if not courant.get("titre") and page.get("titre") and genre != "conducteur":
                courant["titre"] = page["titre"]
            if courant.get("etiquette") is None and page.get("instrument"):
                courant["etiquette"] = page["instrument"]
    return bruts


def _raison_de_couper(page, pages, courant, signet):
    """Faut-il commencer une nouvelle partie à cette page ? Renvoie la raison, ou None."""
    if signet:
        return "signet"
    score = page.get("debut_probable") or 0.0
    if score >= SEUIL_COUPURE:
        return "score"
    # Une page identique à la première page du segment en cours : un exemplaire en double recommence.
    premiere = pages[courant["debut"]]
    if distance_empreintes(page.get("empreinte"), premiere.get("empreinte")) <= DISTANCE_COPIE:
        return "copie"
    # Une étiquette nette d'un autre instrument, sur une page sans numéro de suite imprimé, ne peut
    # pas être une page de suite (une page numérotée 2, 3… garde son segment : l'OCR a pu mal lire
    # l'en-tête courant).
    etiquette, reference = page.get("instrument"), courant.get("etiquette")
    if etiquette and reference and etiquette.get("confiance", 0) >= 0.8 and reference.get("confiance", 0) >= 0.8 \
            and etiquette.get("nom") != reference.get("nom") and page.get("numero_page") in (None, 1):
        return "etiquette"
    return None


def _completer_segment(brut, pages, etiquette_fichier):
    """Segment §5.2 (sans œuvre ni confiance pour l'instant)."""
    genres = [_genre(pages[i]) for i in range(brut["debut"], brut["fin"] + 1)]
    if brut["genre"] in TYPES_AVEC_PORTEES or brut["genre"] in TYPES_SANS_PORTEE:
        # Type majoritaire (une page mal classée ne change pas le type de la partie) ; à égalité,
        # celui de la première page.
        compte = {g: genres.count(g) for g in set(genres)}
        genre = max(compte, key=lambda g: (compte[g], g == genres[0]))
    else:
        genre = brut["genre"]
    segment = {
        "debut": brut["debut"], "fin": brut["fin"], "oeuvre": None, "type": genre,
        "instrument": None, "transposition": "", "cle": "", "pupitre": "", "tonalite": "", "libelle": "",
        "copie_de": None, "ecarte": False, "remplace": None, "confiance": 0.0,
    }
    if genre == "conducteur" or genre in TYPES_SANS_PORTEE:
        # Conducteur : tous les instruments ; grille et paroles : pour tout le groupe.
        return segment
    etiquette = brut.get("etiquette")
    origine = "page" if etiquette and pages[brut["debut"]].get("instrument") else "suite"
    if etiquette is None and etiquette_fichier is not None and genre in TYPES_AVEC_PORTEES:
        etiquette = {"nom": etiquette_fichier["instrument"], "transposition": etiquette_fichier["transposition"],
                     "pupitre": etiquette_fichier["pupitre"], "cle": etiquette_fichier["cle"],
                     "confiance": etiquette_fichier["confiance"] * 0.8}
        origine = "fichier"
    brut["origine_etiquette"] = origine if etiquette else None
    if etiquette:
        segment.update({
            "instrument": etiquette.get("nom"), "transposition": etiquette.get("transposition") or "",
            "cle": etiquette.get("cle") or "", "pupitre": normaliser_pupitre(etiquette.get("pupitre") or ""),
        })
        brut["confiance_etiquette"] = etiquette.get("confiance", 0.0)
    return segment


def _marquer_copies(segments, pages):
    """§5.6.5, point 7 : même étiquette, même nombre de pages, vignettes identiques -> copie_de."""
    for rang in range(1, len(segments)):
        avant, segment = segments[rang - 1], segments[rang]
        if segment["type"] != avant["type"] or segment["type"] == "conducteur":
            continue
        if (avant["instrument"], avant["transposition"], avant["pupitre"]) != \
                (segment["instrument"], segment["transposition"], segment["pupitre"]):
            continue
        longueur = segment["fin"] - segment["debut"]
        if longueur != avant["fin"] - avant["debut"]:
            continue
        identiques = all(
            distance_empreintes(pages[avant["debut"] + k].get("empreinte"), pages[segment["debut"] + k].get("empreinte"))
            <= DISTANCE_COPIE
            for k in range(longueur + 1)
        )
        if identiques:
            origine = avant["copie_de"] if avant["copie_de"] is not None else rang - 1
            segment["copie_de"] = origine
            segment["ecarte"] = True


def _titre_de_garde(pages, debut):
    """Titre lu sur les pages sans portée qui précèdent (garde, liste) : point 1 du §5.6.5."""
    index = debut - 1
    while index >= 0 and _genre(pages[index]) is None:
        if pages[index].get("titre"):
            return pages[index]["titre"], pages[index]
        index -= 1
    return None, None


def _oeuvres(segments, bruts, pages, signets, nom_fichier, oeuvres_connues):
    """Regroupe les segments en œuvres : un nouveau titre crée une nouvelle œuvre (§5.6.5, point 6)."""
    oeuvres = []
    courante = None
    for segment, brut in zip(segments, bruts):
        titre = brut.get("titre")
        page_titre = None
        if titre:
            page_titre = next((pages[i] for i in range(brut["debut"], brut["fin"] + 1)
                               if titres_pareils(pages[i].get("titre"), titre)), pages[brut["debut"]])
        signet = signets.get(segment["debut"])
        if signet and not titre:
            lu = lire_etiquette(signet)
            if lu is None or lu["confiance"] < 0.6:
                titre = signet
        if not titre:
            titre, page_titre = _titre_de_garde(pages, segment["debut"])
            if titre and courante and titres_pareils(titre, courante["titre"]):
                titre = None
        if courante is None or (titre and not titres_pareils(titre, courante["titre"])):
            source = "fichier"
            if not titre:
                titre = _titre_du_fichier(nom_fichier)
            else:
                source = (page_titre or {}).get("source_texte") or "signet"
            compositeur = (page_titre or {}).get("compositeur") or ""
            arrangeur = (page_titre or {}).get("arrangeur") or ""
            confiance_titre = {"pdf": 0.95, "ocr": 0.8, "signet": 0.85}.get(source, 0.4)
            courante = {
                "cle": f"o{len(oeuvres) + 1}", "existante": None, "titre": titre, "sous_titre": "",
                "compositeur": compositeur, "arrangeur": arrangeur, "parolier": "", "genre": "", "tonalite": "",
                "annee": None, "editeur": "",
                "confiance": {"titre": confiance_titre, "compositeur": 0.8 if compositeur else 0.0},
                "candidats": [],
            }
            oeuvres.append(courante)
        else:
            # Même œuvre : on complète ce qui manquait.
            if page_titre:
                courante["compositeur"] = courante["compositeur"] or page_titre.get("compositeur") or ""
                courante["arrangeur"] = courante["arrangeur"] or page_titre.get("arrangeur") or ""
        segment["oeuvre"] = courante["cle"]
    for oeuvre in oeuvres:
        oeuvre["candidats"] = proposition.candidats_oeuvre(oeuvre["titre"], oeuvre["compositeur"], oeuvres_connues)
        oeuvre["existante"] = proposition.oeuvre_existante(oeuvre["candidats"])
    if not oeuvres:
        # Aucune page de musique : une œuvre vide (la personne choisira quoi garder).
        oeuvres.append({
            "cle": "o1", "existante": None, "titre": _titre_du_fichier(nom_fichier), "sous_titre": "",
            "compositeur": "", "arrangeur": "", "parolier": "", "genre": "", "tonalite": "", "annee": None,
            "editeur": "", "confiance": {"titre": 0.4, "compositeur": 0.0}, "candidats": [],
        })
    return oeuvres


def _confiance_debut(brut, page):
    raison = brut["raison"]
    if raison == "structure":
        return 1.0
    if raison in ("signet", "titre"):
        return 0.95
    if raison == "copie":
        return 0.9
    if raison == "etiquette":
        return 0.75
    score = page.get("debut_probable") or 0.0
    if score >= 0.8:
        return 1.0
    if score >= 0.65:
        return 0.93
    return 0.8


def _confiances(segments, bruts, pages):
    """
    Confiance d'un segment = la plus faible de : lecture de l'étiquette, netteté du début, netteté de
    la fin (début du segment suivant, aucune page intérieure qui ressemble à un début).
    """
    for rang, (segment, brut) in enumerate(zip(segments, bruts)):
        premiere = pages[segment["debut"]]
        debut = _confiance_debut(brut, premiere)
        if rang + 1 < len(bruts) and bruts[rang + 1]["debut"] == segment["fin"] + 1:
            fin = _confiance_debut(bruts[rang + 1], pages[bruts[rang + 1]["debut"]])
        else:
            fin = 1.0
        cle = (segment["instrument"], segment["transposition"], segment["pupitre"])
        for index in range(segment["debut"] + 1, segment["fin"] + 1):
            page = pages[index]
            if (page.get("debut_probable") or 0.0) >= 0.35:
                fin = min(fin, 0.7)  # une page intérieure ressemble à un début : coupure manquée ?
            etiquette = page.get("instrument")
            if etiquette and etiquette.get("confiance", 0) >= 0.6 and segment["type"] != "conducteur" \
                    and _cle_etiquette(etiquette) != cle:
                fin = min(fin, 0.6)  # une page de suite porte une autre étiquette
        if segment["type"] == "conducteur":
            lecture = 0.95
        elif segment["type"] in TYPES_SANS_PORTEE:
            # Sur un scan, seules les bandes d'en-tête et de pied ont été lues : type moins sûr.
            ocr = any(pages[i].get("source_texte") != "pdf" for i in range(segment["debut"], segment["fin"] + 1))
            lecture = 0.8 if ocr else 0.9
        elif segment["instrument"] is None:
            # Une lead sheet ou une tablature sans instrument écrit est normale ; une partie sans
            # étiquette lisible doit être vérifiée.
            lecture = 0.85 if segment["type"] in ("lead_sheet", "tablature") else 0.3
        else:
            lecture = brut.get("confiance_etiquette", 0.0)
            if brut.get("origine_etiquette") == "suite":
                lecture *= 0.85
        segment["confiance"] = round(max(0.0, min(lecture, debut, fin)), 3)


# ---------------------------------------------------------------------------------------------
# Extraction des pages (§3.5)
# ---------------------------------------------------------------------------------------------

_NOM = rb"/([^\s/\[\]()<>{}%]+)"
_RE_DO = re.compile(_NOM + rb"\s+Do\b")
_RE_TF = re.compile(_NOM + rb"\s+[-+]?[\d.]+\s+Tf\b")


def _noms_utilises(donnees):
    """Noms des XObjects (Do) et des polices (Tf) utilisés par un flux de contenu."""
    return ({m.decode("latin-1") for m in _RE_DO.findall(donnees)},
            {m.decode("latin-1") for m in _RE_TF.findall(donnees)})


def _reduire_ressources(page):
    """
    Remplace le dictionnaire /Resources de la page par une copie qui ne garde, dans /XObject et
    /Font, que les noms utilisés par son contenu (et par les Form XObjects sans ressources propres).
    """
    from pypdf.generic import DictionaryObject, NameObject

    ressources = page.get("/Resources")
    if ressources is None:
        return
    ressources = ressources.get_object()
    contenu = page.get_contents()
    if contenu is None:
        return
    xobjets_vus, polices = _noms_utilises(contenu.get_data())
    xobjets_page = ressources.get("/XObject")
    xobjets_page = xobjets_page.get_object() if xobjets_page is not None else {}
    a_explorer = list(xobjets_vus)
    xobjets = set()
    while a_explorer:
        nom = a_explorer.pop()
        if nom in xobjets:
            continue
        xobjets.add(nom)
        objet = xobjets_page.get("/" + nom)
        objet = objet.get_object() if objet is not None else None
        if objet is not None and objet.get("/Subtype") == "/Form" and "/Resources" not in objet:
            # Un formulaire sans ressources propres utilise celles de la page.
            dedans_x, dedans_f = _noms_utilises(objet.get_data())
            a_explorer.extend(dedans_x)
            polices |= dedans_f
    nouvelles = DictionaryObject()
    for cle, valeur in ressources.items():
        if cle in ("/XObject", "/Font"):
            garder = xobjets if cle == "/XObject" else polices
            dictionnaire = valeur.get_object()
            reduit = DictionaryObject()
            for nom, objet in dictionnaire.items():
                if nom[1:] in garder:
                    reduit[NameObject(nom)] = objet
            if reduit:
                nouvelles[NameObject(cle)] = reduit
        else:
            nouvelles[NameObject(cle)] = valeur
    page[NameObject("/Resources")] = nouvelles


def extraire_pages(source, index_pages):
    """
    PDF (octets) qui contient seulement les pages demandées (index à partir de 0, dans l'ordre
    donné), copiées sans ré-encodage. source : chemin ou octets du PDF d'origine, jamais modifié.
    """
    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PdfReadError

    try:
        lecteur = PdfReader(io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else str(source))
        if lecteur.is_encrypted:
            raise DecoupageImpossible(
                "Ce PDF est protégé par un mot de passe : ses pages ne peuvent pas être copiées. "
                "Enregistrez-le sans mot de passe, puis importez-le de nouveau."
            )
        ecrivain = PdfWriter()
        nb = len(lecteur.pages)
        for index in index_pages:
            if not 0 <= index < nb:
                raise DecoupageImpossible(
                    f"La page {index + 1} n'existe pas dans ce PDF ({nb} pages). Vérifiez le découpage."
                )
            page = lecteur.pages[index]
            _reduire_ressources(page)
            ecrivain.add_page(page)
        sortie = io.BytesIO()
        ecrivain.write(sortie)
        return sortie.getvalue()
    except DecoupageImpossible:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as erreur:
        raise DecoupageImpossible(
            "Les pages de ce PDF n'ont pas pu être copiées : le fichier semble abîmé. "
            "Vérifiez qu'il s'ouvre sur l'ordinateur, puis importez-le de nouveau."
        ) from erreur


def controler_rendu(octets_pdf, echelle=0.3):
    """
    Affiche chaque page une fois avec PDFium (le moteur de l'appli Android) ; lève
    DecoupageImpossible, avec le numéro de la page, si l'une d'elles ne s'affiche pas (§3.5).
    """
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(octets_pdf)
    except pdfium.PdfiumError as erreur:
        raise DecoupageImpossible(
            "Le PDF fabriqué pour cette partie ne s'ouvre pas. Vérifiez le fichier d'origine, puis recommencez."
        ) from erreur
    try:
        for index in range(len(document)):
            try:
                page = document[index]
                page.render(scale=echelle, grayscale=True).close()
                page.close()
            except pdfium.PdfiumError as erreur:
                raise DecoupageImpossible(
                    f"La page {index + 1} de cette partie ne s'affiche pas. "
                    "Retirez-la du découpage ou vérifiez le fichier d'origine."
                ) from erreur
    finally:
        document.close()

