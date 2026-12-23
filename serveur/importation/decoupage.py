"""
Découpage d'un import en œuvres et en parties (architecture §5.2 et §5.6.5).

    proposer(analyse, nom_fichier, *, oeuvres_connues=None) -> dict au format §5.2

La proposition est faite à partir de l'analyse (§5.1) seule : elle ne relit pas le PDF et n'écrit
rien. Chaque segment reçoit une confiance de 0 à 1, calibrée sur le jeu d'essai (§13) : un segment
proposé avec une confiance d'au moins 0,9 (seuil de la validation en masse) doit être entièrement
juste dans au moins 98 % des cas. Dans le doute, la confiance baisse : la personne vérifie.

L'extraction des pages à la validation (pypdf, sans ré-encodage) est faite par
importation/services.py (§3.5).
"""
from bibliotheque.normalisation import normaliser

from . import proposition
from .etiquettes import CUIVRES_CLE_SELON_TRANSPOSITION, lire_etiquette, normaliser_pupitre
from .titres import (
    accorder_au_titre_lu,
    autre_auteur,
    comparer_titres,
    lire_nom_de_fichier,
    n_est_qu_un_tempo,
    nomme_un_conducteur,
    presentee_comme,
    reparer_titre,
    titre_confirme,
    titre_dans_l_entete,
    titre_du_fichier,
    titres_identiques,
    titres_pareils,
)

SEUIL_COUPURE = 0.5
EMPREINTE_BLANCHE = "8000000000000000"  # celle d'une page toute blanche
DISTANCE_COPIE = 5  # bits de différence au plus entre deux vignettes « identiques » (§5.6.5, point 7)
TYPES_AVEC_PORTEES = ("partie", "lead_sheet", "tablature")
TYPES_SANS_PORTEE = ("grille", "paroles")
# Instruments qui lisent la clé de fa : une partie qui ne commence pas par des clés de sol est en clé de fa.
INSTRUMENTS_GRAVES = CUIVRES_CLE_SELON_TRANSPOSITION | {
    "Basson", "Contrebasson", "Violoncelle", "Contrebasse", "Guitare basse", "Timbales",
}
# Plafonds de confiance, sous le seuil de la validation en masse (0,9) : la personne regarde.
PLAFOND_DOUTE = 0.85  # le nom du fichier s'écarte de ce qui est lu (titre à une lettre près, pupitre)
PLAFOND_CONTRADICTION = 0.6  # il nomme un autre instrument, ou une autre ligne de l'en-tête comme titre
PLAFOND_DEUX_PARTIES = 0.5  # deux parties l'une sous l'autre sur la même page
PLAFOND_PERCUSSION = 0.6  # portées d'une ou deux lignes
PLAFOND_MUSIQUE_POSSIBLE = 0.5  # page sans portée sûre, gardée pour que rien ne disparaisse
CONFIANCE_FRAGILE = 0.7  # étiquette lue sur la page à laquelle une étiquette bien plus sûre du nom de fichier est préférée
SURETE_NOM_OCR = 0.9  # netteté d'OCR à partir de laquelle un compositeur est cru
PLAFOND_SANS_MUSIQUE = 0.3  # fichier où aucune page de musique n'a été reconnue

# ---------------------------------------------------------------------------------------------
# Petits outils
# ---------------------------------------------------------------------------------------------


def distance_empreintes(a, b):
    """Bits différents entre deux empreintes (hachages perceptuels 64 bits en hexadécimal)."""
    if not a or not b:
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def _cle_etiquette(etiquette):
    if not etiquette:
        return None
    return (etiquette.get("nom") or etiquette.get("instrument"), etiquette.get("transposition") or "",
            normaliser_pupitre(etiquette.get("pupitre") or ""))


def _genre(page):
    """Rôle d'une page dans le découpage : conducteur, partie, lead_sheet, tablature, grille, paroles ou None."""
    portees = page.get("portees")
    if portees and portees.get("nb"):
        if portees.get("portees_par_systeme", 1) >= 4:
            return "conducteur"
        if page.get("type") in ("lead_sheet", "tablature"):
            return page["type"]
        return "partie"
    if page.get("musique_possible"):
        return "partie"
    if page.get("type") in TYPES_SANS_PORTEE:
        return page["type"]
    return None  # garde, liste d'instrumentation, page blanche : couverte par aucun segment


def _a_garder(page):
    """
    Une page sans rôle, au milieu ou à la fin de la musique, où rien ne se lit : ni titre, ni liste. Ce peut
    être de la musique mal mesurée, qui ne doit pas disparaître sans être signalée.
    """
    return page.get("type") != "vide" and not page.get("titre") and len((page.get("texte") or page.get("entete") or "").split()) < 8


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
    fichier = lire_nom_de_fichier(nom_fichier)
    pages = [_accorder_au_fichier(page, fichier) for page in analyse.get("pages") or []]
    signets = {}
    for signet in analyse.get("signets") or []:
        if 0 <= signet.get("page", -1) < len(pages):
            signets.setdefault(signet["page"], signet.get("titre") or "")

    conducteur = nomme_un_conducteur(nom_fichier)
    bruts = _segments_bruts(pages, signets, conducteur)
    segments = []
    for brut in bruts:
        lu_du_nom = accorder_au_titre_lu(fichier, brut.get("titre"))
        segments.append(_completer_segment(brut, pages, lu_du_nom["etiquette"], fichier.get("tonalite"), seul=len(bruts) == 1))
    _marquer_copies(segments, pages)
    oeuvres = _oeuvres(segments, bruts, pages, signets, nom_fichier, oeuvres_connues)
    _confiances(segments, bruts, pages)
    _confronter_au_fichier(segments, oeuvres, pages, fichier)

    for segment, oeuvre in ((s, next(o for o in oeuvres if o["cle"] == s["oeuvre"])) for s in segments):
        segment["remplace"] = proposition.partie_remplacee(oeuvre["existante"], segment) \
            if oeuvre["existante"] else None
    for segment in segments:
        segment.pop("_titre", None)
    return {"oeuvres": oeuvres, "segments": segments, "ensembles": []}


def _accorder_au_fichier(page, fichier):
    """
    La page, avec son titre confronté à celui du nom de fichier (titre_confirme) et sans l'instrument que l'OCR a
    tiré de deux lettres (« Ss », « As ») si le nom du fichier ne dit pas la même chose.
    """
    changements = {}
    if page.get("titre") or (page.get("portees") or {}).get("nb"):
        titre, change = titre_confirme(page.get("titre"), fichier["titre"], page.get("entete"),
                                       ocr=page.get("source_texte") != "pdf")
        if change:
            changements = {"titre": titre, "titre_confirme": True}
    lu = page.get("instrument")
    if lu and lu.get("a_confirmer") == "sigle" and not _meme_instrument(fichier["etiquette"], lu):
        changements["instrument"] = None
    return {**page, **changements} if changements else page


def _segments_bruts(pages, signets, conducteur=False):
    """
    Parcourt les pages et décide des coupures (§5.6.5). Renvoie des listes
    {"debut", "fin", "genre", "raison"} où raison dit pourquoi le segment commence. conducteur : le nom du
    fichier annonce un conducteur ; il faut alors, en plus d'un titre, un compositeur ou la présentation d'une
    première page pour en commencer un autre.
    """
    bruts = []
    courant = None
    for index, page in enumerate(pages):
        genre = _genre(page)
        if genre is None and courant is not None and _a_garder(page):
            courant["fin"] = index
            continue
        if genre is None:
            courant = None
            continue
        if conducteur and genre == "partie" and courant is not None and courant["genre"] == "conducteur" \
                and not page.get("titre") and not page.get("instrument") and index + 1 < len(pages) \
                and _genre(pages[index + 1]) == "conducteur":
            courant["fin"] = index  # une page du conducteur où peu d'instruments jouent
            courant["plafond"] = PLAFOND_DOUTE
            continue
        raison, plafond = None, 1.0
        if courant is None:
            raison = "structure"
        elif _famille(genre) != _famille(courant["genre"]):
            raison = "structure"
        elif genre == "conducteur":
            # Point 2 : les noms à gauche des systèmes ne coupent jamais. Seul le fait un nouveau titre
            # sur une page qui a l'air d'une première page (score de début, pas de numéro de suite) :
            # un mot mal lu au-dessus d'un système n'ouvre pas un nouveau conducteur.
            if page.get("titre") and courant.get("titre") and not titres_pareils(page["titre"], courant["titre"]) \
                    and page.get("numero_page") in (None, 1) and (page.get("debut_probable") or 0.0) >= SEUIL_COUPURE:
                sans_auteur = conducteur and not page.get("compositeur")
                if sans_auteur:
                    courant["plafond"] = PLAFOND_DOUTE  # un autre morceau, un mouvement ou une indication
                if not sans_auteur or presentee_comme(page, pages[courant["debut"]]):
                    raison = "titre"
                    plafond = PLAFOND_DOUTE if sans_auteur else 1.0
        elif genre in TYPES_SANS_PORTEE:
            if index in signets or (page.get("titre") and not titres_pareils(page["titre"], courant.get("titre"))):
                raison = "titre"
        else:
            raison = _raison_de_couper(page, pages, courant, index in signets)
        if raison:
            courant = {"debut": index, "fin": index, "genre": genre, "raison": raison, "titre": page.get("titre"),
                       "etiquette": page.get("instrument"), "plafond": plafond}
            bruts.append(courant)
        else:
            courant["fin"] = index
            if not courant.get("titre") and page.get("titre") and genre != "conducteur":
                courant["titre"] = page["titre"]
            if courant.get("etiquette") is None and page.get("instrument"):
                courant["etiquette"] = page["instrument"]
    if not bruts and any(page.get("type") != "vide" or page.get("empreinte") not in (None, EMPREINTE_BLANCHE) for page in pages):
        # Aucune musique reconnue : le fichier entier en une partie, plutôt que rien du tout.
        titre = next((page["titre"] for page in pages if page.get("titre")), None)
        bruts.append({"debut": 0, "fin": len(pages) - 1, "genre": "partie", "raison": "structure", "titre": titre,
                      "etiquette": None})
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


def _completer_segment(brut, pages, etiquette_fichier, tonalite_fichier=None, seul=True):
    """
    Segment §5.2 (sans œuvre ni confiance pour l'instant). etiquette_fichier, tonalite_fichier : ce que dit le nom
    du fichier ; seul : le fichier ne contient que cette partie, que son nom désigne donc sûrement.
    """
    genres = [_genre(pages[i]) or brut["genre"] for i in range(brut["debut"], brut["fin"] + 1)]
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
    seconde = pages[brut["debut"]].get("seconde_partie")
    if seconde and _meme_instrument(etiquette_fichier, seconde) \
            and not _meme_instrument(etiquette_fichier, pages[brut["debut"]].get("instrument")):
        # Deux parties sur la page, et le nom du fichier désigne celle du bas.
        etiquette, origine = seconde, "page"
        if not titres_pareils(seconde.get("titre"), brut.get("titre")):
            brut["titre"] = seconde.get("titre") or brut.get("titre")
    else:
        etiquette = choisir_etiquette([pages[i].get("instrument") for i in range(brut["debut"], brut["fin"] + 1)])
        origine = "page" if etiquette and pages[brut["debut"]].get("instrument") else "suite"
        if seul and etiquette and etiquette_fichier and not _meme_instrument(etiquette_fichier, etiquette):
            # « Caisse claire » et « Percussion 1 » sur la même page : le nom du fichier désigne l'une des deux.
            confirmee = _etiquette_dans_l_entete(etiquette_fichier, pages[brut["debut"]])
            if confirmee:
                etiquette, brut["plafond"] = confirmee, PLAFOND_DOUTE
        if seul and etiquette and etiquette_fichier \
                and etiquette.get("confiance", 0.0) <= CONFIANCE_FRAGILE \
                and etiquette_fichier["confiance"] >= etiquette.get("confiance", 0.0) + 0.25:
            etiquette = None  # « cie 4 Hautbois ~e lu » : le nom du fichier est plus sûr que ces débris
    if etiquette is None and etiquette_fichier is not None and genre in TYPES_AVEC_PORTEES:
        etiquette = {"nom": etiquette_fichier["instrument"], "transposition": etiquette_fichier["transposition"],
                     "pupitre": etiquette_fichier["pupitre"], "cle": etiquette_fichier["cle"],
                     "confiance": etiquette_fichier["confiance"] * 0.8}
        origine = "fichier"
    brut["origine_etiquette"] = origine if etiquette else None
    if etiquette and origine == "page" and etiquette.get("a_confirmer") == "trait" and etiquette_fichier \
            and etiquette_fichier["instrument"] == etiquette.get("nom") and etiquette_fichier["pupitre"] == "1":
        # « Bugle | » : le nom du fichier dit que ce trait est le pupitre I.
        etiquette = dict(etiquette, pupitre="1")
        brut["plafond"] = PLAFOND_DOUTE
    if etiquette:
        segment.update({
            "instrument": etiquette.get("nom"), "transposition": etiquette.get("transposition") or "",
            "cle": etiquette.get("cle") or "", "pupitre": normaliser_pupitre(etiquette.get("pupitre") or ""),
        })
        brut["confiance_etiquette"] = etiquette.get("confiance", 0.0)
        _regler_tonalite_et_cle(segment, brut, pages, etiquette, etiquette_fichier if origine != "fichier" else None)
    else:
        # « Solo Part in B♭ » : la tonalité est connue, l'instrument reste à choisir.
        du_segment = pages[brut["debut"]: brut["fin"] + 1]
        segment["transposition"] = next((p["tonalite_seule"] for p in du_segment if p.get("tonalite_seule")),
                                        tonalite_fichier or "")
        if segment["transposition"] and (_part_cle_de_sol(du_segment) or 0) >= 0.8:
            segment["cle"] = "sol"
    if genre == "partie" and _portees_de_percussion(pages[brut["debut"]: brut["fin"] + 1]):
        segment["cle"] = "percussion"
    return segment


def _etiquette_dans_l_entete(etiquette_fichier, page):
    """L'étiquette du nom de fichier, lue aussi dans l'en-tête de la page à côté de celle qui a été choisie, ou None."""
    for texte in (page.get("entete") or "").split(" | "):
        lu = lire_etiquette(texte)
        if lu and lu["instrument"] == etiquette_fichier["instrument"] and lu["confiance"] > 0.6:
            return {"nom": lu["instrument"], "texte": texte, **{champ: lu[champ] for champ in (
                "transposition", "pupitre", "cle", "confiance", "tonalite_ecrite", "cle_ecrite", "en_cle_de_fa")}}
    return None


def _lignes_par_portee(pages):
    return [n for page in pages for n in (page.get("portees") or {}).get("lignes_par_portee") or []]


def _portees_de_percussion(pages):
    """Toutes les portées ont une ou deux lignes : triangle, tambourin, bongos…"""
    lignes = _lignes_par_portee(pages)
    return bool(lignes) and max(lignes) <= 2


def _part_cle_de_sol(pages):
    """Part des portées qui commencent par une clé de sol, d'après l'image des pages d'un segment ; None si inconnue."""
    mesures = [(page["portees"]["cle_de_sol"], page["portees"].get("nb") or 1) for page in pages
               if (page.get("portees") or {}).get("cle_de_sol") is not None]
    return sum(part * nb for part, nb in mesures) / sum(nb for _part, nb in mesures) if mesures else None


def _regler_tonalite_et_cle(segment, brut, pages, etiquette, etiquette_fichier):
    """
    Tonalité et clé d'une partie (§5.6.4). Ce qui n'est que déduit de l'instrument (« Trombone » en ut, clé de
    fa) cède à ce que montre l'image (la clé dessinée au début des portées), à ce qui est écrit sur la page,
    puis à ce qu'écrit le nom du fichier (« Cor Mib 1 », « Trombone (clé de sol) ») pour le même instrument.
    Une valeur déduite, ou deux sources qui se contredisent : la personne vérifie (brut["plafond"]).
    """
    nom = segment["instrument"]
    du_fichier = etiquette_fichier if etiquette_fichier and etiquette_fichier["instrument"] == nom else {}
    # Analyse faite par une version d'avant : on ne sait pas ce qui était écrit, rien ne change.
    tonalite_ecrite = etiquette.get("tonalite_ecrite", True)
    douteux = False
    if not tonalite_ecrite and du_fichier.get("tonalite_ecrite"):
        tonalite_ecrite = True
        douteux = segment["transposition"] != du_fichier["transposition"]
        segment["transposition"] = du_fichier["transposition"]
    if segment["cle"] != "percussion":
        part = _part_cle_de_sol(pages[brut["debut"]: brut["fin"] + 1])
        vue = None
        if part is not None and part >= 0.8:
            vue = "sol"
        elif part is not None and part <= 0.2 and nom in INSTRUMENTS_GRAVES:
            vue = "fa"
        ecrite = etiquette.get("cle") if etiquette.get("cle_ecrite") else \
            du_fichier.get("cle") if du_fichier.get("cle_ecrite") else None
        habituelle = segment["cle"]
        cle = vue or ecrite or habituelle
        if vue and vue != (ecrite or habituelle) and (ecrite or nom not in CUIVRES_CLE_SELON_TRANSPOSITION):
            douteux = True  # l'image dément la clé écrite, ou celle que cet instrument lit toujours
        elif not vue and not _cles_attendues(nom, habituelle, part, pages[brut["debut"]: brut["fin"] + 1]) \
                and (part is not None or not ecrite):
            douteux = douteux or etiquette.get("cle_ecrite") is not None
        segment["cle"] = cle
        if nom in CUIVRES_CLE_SELON_TRANSPOSITION and not tonalite_ecrite and (vue or ecrite):
            # Un cuivre grave en clé de sol se lit en Si♭ ; en clé de fa, en ut.
            deduite = {"sol": "sib", "fa": "ut"}.get(cle, segment["transposition"])
            douteux = douteux or deduite != segment["transposition"]
            segment["transposition"] = deduite
    if segment["cle"] == "fa" and etiquette.get("en_cle_de_fa"):
        segment["instrument"] = etiquette["en_cle_de_fa"]
    if douteux:
        brut["plafond"] = PLAFOND_DOUTE


def _cles_attendues(nom, habituelle, part, pages):
    """
    Les clés vues, ni toutes de sol ni toutes de fa, sont-elles celles de cet instrument ? Clé de sol et clé de fa
    dans chaque système d'un clavier ou d'un chœur ; un violoncelle, un basson ou un alto qui change de clé. Un
    cuivre grave non : selon sa clé, il ne lit pas dans la même tonalité.
    """
    if nom in CUIVRES_CLE_SELON_TRANSPOSITION:
        return False
    if part is None:
        return True
    if habituelle == "sol":
        par_systeme = min(((page.get("portees") or {}).get("portees_par_systeme") or 2 for page in pages), default=1)
        return par_systeme >= 2 and part > 0.2
    return True


def _meme_instrument(etiquette_fichier, etiquette_page):
    """L'étiquette du nom de fichier est-elle celle d'une page (pupitre comparé s'il est écrit des deux côtés) ?"""
    if not etiquette_fichier or not etiquette_page or etiquette_fichier["instrument"] != etiquette_page.get("nom"):
        return False
    pupitres = {etiquette_fichier["pupitre"], normaliser_pupitre(etiquette_page.get("pupitre") or "")} - {""}
    return len(pupitres) < 2


def choisir_etiquette(etiquettes):
    """
    Étiquette d'un segment d'après celles lues sur ses pages (None pour une page sans étiquette) :
    l'instrument qui pèse le plus (somme des confiances, la première page comptant double, car son
    en-tête est le plus complet), puis la lecture la plus sûre de cet instrument. Si elle n'a pas de
    pupitre et qu'une autre lecture sûre du même instrument, même transposition, en a un (« lre
    Clarinette » relu « 1re » sur l'en-tête courant), ce pupitre est repris.
    """
    lues = [(rang, e) for rang, e in enumerate(etiquettes) if e and e.get("nom")]
    if not lues:
        return None
    poids = {}
    for rang, etiquette in lues:
        poids[etiquette["nom"]] = poids.get(etiquette["nom"], 0.0) + etiquette.get("confiance", 0.0) * (2 if rang == 0 else 1)
    nom = max(poids, key=lambda n: (poids[n], -min(r for r, e in lues if e["nom"] == n)))
    memes = [e for _r, e in lues if e["nom"] == nom]
    choisie = dict(max(memes, key=lambda e: e.get("confiance", 0.0)))
    if not choisie.get("pupitre"):
        avec_pupitre = [e for e in memes if e.get("pupitre") and e.get("transposition") == choisie.get("transposition")
                        and e.get("confiance", 0.0) >= 0.8]
        if avec_pupitre:
            choisie["pupitre"] = max(avec_pupitre, key=lambda e: e.get("confiance", 0.0))["pupitre"]
    return choisie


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

    def est_la_meme(titre, page, oeuvre):
        # « Blue Harbour » après « Old Blue Harbour » : à quelques lettres près, mais pas du même auteur.
        return titres_pareils(titre, oeuvre["titre"]) \
            and (titres_identiques(titre, oeuvre["titre"]) or not autre_auteur(page or {}, oeuvre))

    for segment, brut in zip(segments, bruts, strict=True):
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
        if courante is None or (titre and not est_la_meme(titre, page_titre, courante)):
            # Un titre déjà rencontré dans ce fichier (conducteur puis parties, page de garde puis
            # parties) rejoint son œuvre au lieu d'en créer une seconde.
            deja = next((o for o in oeuvres if titre and est_la_meme(titre, page_titre, o)), None)
            if deja is not None:
                courante = deja
                _completer_oeuvre(courante, page_titre)
                segment["oeuvre"] = courante["cle"]
                continue
            source = "fichier"
            if page_titre is None:
                page_titre = pages[segment["debut"]]  # ce que la première page dit du compositeur reste vrai sans titre
            confirme = bool(titre and page_titre.get("titre_confirme"))
            if not titre:
                titre = titre_du_fichier(nom_fichier)
            else:
                source = page_titre.get("source_texte") if page_titre.get("titre") else "signet"
                titre = reparer_titre(titre, _temoins_du_titre(titre, pages, nom_fichier))
            compositeur = page_titre.get("compositeur") or ""
            arrangeur = page_titre.get("arrangeur") or ""
            parolier = page_titre.get("parolier") or ""
            courante = {
                "cle": f"o{len(oeuvres) + 1}", "existante": None, "titre": titre, "sous_titre": "",
                "compositeur": compositeur, "arrangeur": arrangeur, "parolier": parolier, "genre": "", "tonalite": "",
                "annee": None, "editeur": "",
                "confiance": {"titre": 0.0, "compositeur": _confiance_compositeur(page_titre)},
                "candidats": [],
                "_source": source, "_confirme": confirme,
            }
            oeuvres.append(courante)
        else:
            # Même œuvre : on complète ce qui manquait.
            _completer_oeuvre(courante, page_titre)
        segment["oeuvre"] = courante["cle"]
    for oeuvre in oeuvres:
        oeuvre["confiance"]["titre"] = _confiance_titre(oeuvre, pages)
        if n_est_qu_un_tempo(oeuvre["titre"]) and comparer_titres(oeuvre["titre"], lire_nom_de_fichier(nom_fichier)["titre"]) != "pareil":
            oeuvre["confiance"]["titre"] = min(oeuvre["confiance"]["titre"], PLAFOND_DOUTE)  # « Misterioso » : titre, ou tempo ?
        oeuvre.pop("_source", None)
        if oeuvre.pop("_confirme", False):
            oeuvre["confiance"]["titre"] = min(oeuvre["confiance"]["titre"], PLAFOND_DOUTE)
    for oeuvre in oeuvres:
        oeuvre["candidats"] = proposition.candidats_oeuvre(oeuvre["titre"], oeuvre["compositeur"], oeuvres_connues)
        existante = proposition.oeuvre_existante(oeuvre["candidats"])
        if existante and not proposition.arrangeur_compatible(oeuvre["arrangeur"], existante, oeuvres_connues):
            existante = None  # autre arrangement possible : reste un candidat, la personne choisit
        oeuvre["existante"] = existante
    if not oeuvres:
        # Aucune page de musique : une œuvre vide (la personne choisira quoi garder).
        oeuvres.append({
            "cle": "o1", "existante": None, "titre": titre_du_fichier(nom_fichier), "sous_titre": "",
            "compositeur": "", "arrangeur": "", "parolier": "", "genre": "", "tonalite": "", "annee": None,
            "editeur": "", "confiance": {"titre": 0.4, "compositeur": 0.0}, "candidats": [],
        })
    return oeuvres


def _temoins_du_titre(titre, pages, nom_fichier):
    """
    Autres écritures du titre, pour en réparer les espaces : le nom du fichier, puis les lectures des
    pages, la plus fréquente d'abord.
    """
    lus = [page["titre"] for page in pages if page.get("titre") and titres_pareils(page["titre"], titre)]
    return [lire_nom_de_fichier(nom_fichier)["titre"], *sorted(dict.fromkeys(lus), key=lambda t: -lus.count(t))]


def _completer_oeuvre(oeuvre, page_titre):
    """Complète le compositeur, le parolier et l'arrangeur d'une œuvre avec ce qu'une autre page a lu."""
    if page_titre:
        if not oeuvre["compositeur"]:
            oeuvre["confiance"]["compositeur"] = _confiance_compositeur(page_titre)
        oeuvre["compositeur"] = oeuvre["compositeur"] or page_titre.get("compositeur") or ""
        oeuvre["arrangeur"] = oeuvre["arrangeur"] or page_titre.get("arrangeur") or ""
        oeuvre["parolier"] = oeuvre["parolier"] or page_titre.get("parolier") or ""


def _confiance_compositeur(page):
    """0,8 ; 0,5 pour un nom que l'OCR a lu sans netteté (« Ada Fon 1 »)."""
    if not page.get("compositeur"):
        return 0.0
    surete = page.get("compositeur_confiance")
    return 0.8 if surete is None or surete >= SURETE_NOM_OCR else 0.5


def _confiance_titre(oeuvre, pages):
    """
    Confiance du titre d'une œuvre : texte du PDF 0,95, signet 0,85, nom du fichier 0,4. Lu par OCR :
    0,8, puis 0,85 s'il est relu à l'identique sur 2 pages et 0,9 sur 3 pages ou plus (les parties
    d'une harmonie répètent toutes le titre).
    """
    source = oeuvre.get("_source")
    if source == "pdf":
        return 0.95
    if source == "signet":
        return 0.85
    if source != "ocr":
        return 0.4
    relus = sum(1 for page in pages if page.get("titre") and normaliser(page["titre"]) == normaliser(oeuvre["titre"]))
    return 0.9 if relus >= 3 else 0.85 if relus == 2 else 0.8


def _confiance_debut(brut, page):
    raison = brut["raison"]
    if raison == "structure":
        return 1.0
    if raison == "signet":
        return 0.95
    if raison == "titre":
        # Changement de titre : sûr s'il est lu dans le texte du PDF, moins s'il vient de l'OCR.
        return 0.95 if page.get("source_texte") == "pdf" else 0.85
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
    for rang, (segment, brut) in enumerate(zip(segments, bruts, strict=True)):
        premiere = pages[segment["debut"]]
        debut = _confiance_debut(brut, premiere)
        if rang + 1 < len(bruts) and bruts[rang + 1]["debut"] == segment["fin"] + 1:
            fin = _confiance_debut(bruts[rang + 1], pages[bruts[rang + 1]["debut"]])
        else:
            fin = 1.0
        cle = (segment["instrument"], segment["transposition"], segment["pupitre"])
        for index in range(segment["debut"], segment["fin"] + 1):
            page = pages[index]
            if index > segment["debut"] and (page.get("debut_probable") or 0.0) >= 0.35:
                fin = min(fin, 0.7)  # une page intérieure ressemble à un début : coupure manquée ?
            etiquette = page.get("instrument")
            if not etiquette or etiquette.get("confiance", 0) < 0.6 or segment["type"] == "conducteur":
                continue
            cle_page = _cle_etiquette(etiquette)
            if not etiquette.get("tonalite_ecrite", True):
                cle_page = (cle_page[0], cle[1], cle_page[2])  # tonalité déduite sur cette page : elle ne contredit rien
            if cle_page == cle:
                continue
            if cle_page[:2] == cle[:2] and not (cle_page[2] and cle[2]):
                fin = min(fin, 0.85)  # pupitre lu sur une page seulement : à vérifier d'un coup d'œil
            else:
                fin = min(fin, 0.6)  # une page du segment porte une autre étiquette
        du_segment = pages[segment["debut"]: segment["fin"] + 1]
        if any(page.get("seconde_partie") for page in du_segment):
            fin = min(fin, PLAFOND_DEUX_PARTIES)
        roles = [_genre(page) for page in du_segment]
        if not any(roles):
            fin = min(fin, PLAFOND_SANS_MUSIQUE)
        elif None in roles or any(page.get("musique_possible") for page in du_segment):
            fin = min(fin, PLAFOND_MUSIQUE_POSSIBLE)
        if min(_lignes_par_portee(du_segment), default=5) <= 2:
            fin = min(fin, PLAFOND_PERCUSSION)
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
        segment["confiance"] = round(max(0.0, min(lecture, debut, fin, brut.get("plafond", 1.0))), 3)


def _confronter_au_fichier(segments, oeuvres, pages, fichier):
    """
    Le nom du fichier contredit ce qui est lu : la confiance passe sous le seuil de la validation en masse,
    sans rien changer à la proposition. Un nom qui ne dit rien (« scan001 ») ne compte pas ; un fichier de
    plusieurs œuvres ou de plusieurs instruments non plus, son nom ne parle pas de chacune.
    """
    if len(oeuvres) != 1 or not segments:
        return
    oeuvre = oeuvres[0]
    titre_lu = oeuvre["confiance"]["titre"] >= 0.8  # sur une page ou dans un signet, pas repris du nom de fichier
    fichier = accorder_au_titre_lu(fichier, oeuvre["titre"] if titre_lu else None)
    etiquette = fichier["etiquette"] if fichier["sure"] else None  # « Ma vieille guitare » n'est pas une étiquette
    plafond = 1.0
    if titre_lu:
        verdict = comparer_titres(oeuvre["titre"], fichier["titre"])
        ailleurs = verdict == "autre" and any(titre_dans_l_entete(fichier["titre"], page.get("entete")) for page in pages)
        if ailleurs:
            plafond = PLAFOND_CONTRADICTION
        elif verdict == "voisin" or (verdict == "autre" and etiquette):
            plafond = PLAFOND_DOUTE
        if plafond < 1.0:
            oeuvre["confiance"]["titre"] = min(oeuvre["confiance"]["titre"], plafond)
    instruments = {(s["instrument"], s["transposition"], s["pupitre"]) for s in segments}
    if etiquette and not etiquette["approche"] and len(instruments) == 1:
        nom, transposition, pupitre = instruments.pop()
        # « Baryton » dit moins que « Saxophone baryton », pas autre chose.
        if nom and not set(normaliser(etiquette["instrument"]).split()) <= set(normaliser(nom).split()):
            plafond = min(plafond, PLAFOND_CONTRADICTION)
        elif nom == etiquette["instrument"] and (
                (etiquette["pupitre"] and etiquette["pupitre"] != pupitre)
                or (etiquette["tonalite_ecrite"] and etiquette["transposition"] != transposition)):
            plafond = min(plafond, PLAFOND_DOUTE)
    for segment in segments:
        segment["confiance"] = min(segment["confiance"], plafond)
