"""
Titres et noms de fichiers (architecture §5.6.5) : comparer deux titres lus, tirer d'un nom de fichier le
titre et l'étiquette d'instrument, réparer les espaces d'un titre mal lu.

    lire_nom_de_fichier("Danse du phare - Sax baryton (2).pdf")
    -> {"titre": "Danse du phare", "etiquette": lecture de « Sax baryton »}

Le nom du fichier est un appui, jamais une preuve : il complète ce qui n'a pas été lu et fait baisser la
confiance quand il dit autre chose que la page.
"""
import re
from pathlib import PurePath

from rapidfuzz import fuzz

from bibliotheque.normalisation import normaliser

from .etiquettes import lire_etiquette

_MOTS_DE_SUITE = {"suite", "cont", "continued", "fortsetzung", "seguito", "continuacion"}


def _titre_sans_suite(titre):
    """« Summer Nights (suite) » -> « summer nights »."""
    mots = normaliser(titre or "").split()
    while mots and mots[-1] in _MOTS_DE_SUITE:
        mots.pop()
    return " ".join(mots)


def titres_pareils(a, b):
    """
    Deux titres lus sont le même (à une erreur d'OCR près, « (suite) » ignoré). Deux titres qui ne
    diffèrent que par leurs numéros (« Danse hongroise n° 5 » et « n° 6 ») sont deux œuvres.
    """
    a, b = _titre_sans_suite(a), _titre_sans_suite(b)
    if not a or not b:
        return False
    if a == b:
        return True
    numeros_a, numeros_b = re.findall(r"\d+", a), re.findall(r"\d+", b)
    if numeros_a and numeros_b and numeros_a != numeros_b:
        return False
    return fuzz.ratio(a, b) >= 85 or a.replace(" ", "") == b.replace(" ", "")


# ---------------------------------------------------------------------------------------------
# Nom du fichier
# ---------------------------------------------------------------------------------------------

# « (2) », « - Copie » : ajoutés par le navigateur ou l'ordinateur, jamais un pupitre.
_RE_COPIE = re.compile(r"\s*\(\d{1,3}\)\s*$|[\s_-]+(?:copie|copy)(?:\s*\(?\d*\)?)?\s*$", re.IGNORECASE)
# « 02 - Marche », « 03_Marche », « 7. Marche » : numéro d'ordre. « 99 marches » est un titre.
_RE_ORDRE = re.compile(r"^(?:0\d{1,2}[\s_.-]+|\d{1,3}\s*(?:[_.)]|\s-)\s*)(?=[^\d\s])")
_RE_SEPARATEURS = re.compile(r"[\s_.–—-]+")
# Un instrument précédé ou suivi d'un de ces mots fait partie du titre : « Concerto pour trompette »,
# « Danse du tambour », « Chant des marins ».
_MOTS_LIANTS = {
    "a", "au", "aux", "avec", "d", "de", "des", "du", "et", "for", "fur", "from", "in", "l", "la", "le", "les",
    "mein", "mon", "of", "per", "por", "pour", "the", "to", "un", "une", "with", "y", "sans", "ma", "my", "and",
}
_NOTES_SEULES = {"la", "si", "mi", "do", "re", "sol", "fa", "a", "e", "d", "b", "c", "f", "g"}
MOTS_PAR_ETIQUETTE = 7


def _racine(nom_fichier):
    racine = PurePath(nom_fichier or "").stem.strip()
    while True:
        plus_courte = _RE_COPIE.sub("", racine)
        if plus_courte == racine or not plus_courte:
            break
        racine = plus_courte
    return _RE_ORDRE.sub("", racine)


def _mots(racine):
    """Mots d'un nom de fichier, et pour chacun s'il suit une vraie séparation (« - », « _ », point)."""
    mots, coupures, fin = [], [], 0
    for separateur in list(_RE_SEPARATEURS.finditer(racine)) + [None]:
        debut_mot, fin = fin, separateur.start() if separateur else len(racine)
        if fin > debut_mot:
            avant = racine[:debut_mot]
            mots.append(racine[debut_mot:fin])
            coupures.append(not avant.strip() or bool(re.search(r"[_.–—-]\s*$", avant)))
        fin = separateur.end() if separateur else fin
    return mots, coupures


def _est_une_etiquette(mots, coupures, i, j):
    """Les mots i à j-1 forment-ils une étiquette d'instrument à part du titre ? Sa lecture, ou None."""
    nus = [normaliser(m) for m in mots]
    if nus[i] in _MOTS_LIANTS or (i and nus[i - 1] in _MOTS_LIANTS):
        return None
    if i and nus[i].isdigit() and not coupures[i]:
        return None  # « Valse 2 saxophone alto » : le 2 est au titre
    if j - i == 1 and i and len(nus[i]) <= 3 and not coupures[i]:
        return None  # « Piano bar » : trop court pour une étiquette, sans séparation
    if j < len(mots):
        if nus[j] in _MOTS_LIANTS - {"la", "le", "les", "l", "un", "une", "the", "mon", "ma", "my"}:
            return None
        if nus[j - 1] in _NOTES_SEULES and (j - 1 == i or nus[j - 2] not in ("en", "in")):
            return None  # « Sax bariton La danse » : « La » est au titre
        if j - i == 1 and not coupures[j]:
            return None  # « Piano rouge »
    lu = lire_etiquette(" ".join(mots[i:j]))
    return lu if lu and not lu["reste"] and lu["confiance"] >= 0.6 else None


def lire_nom_de_fichier(nom_fichier):
    """
    {"titre", "etiquette"} d'un nom de fichier. L'étiquette est la plus longue suite de mots qui se lit
    comme un instrument sans rien de trop, cherchée à la fin du nom, au début, puis au milieu ; le titre est
    ce qui reste. Titre vide : le nom ne contient qu'une étiquette. Étiquette None : aucune.
    """
    mots, coupures = _mots(_racine(nom_fichier))
    for longueur in range(min(MOTS_PAR_ETIQUETTE, len(mots)), 0, -1):
        dernier = len(mots) - longueur
        for i in dict.fromkeys([dernier, 0, *range(1, dernier)]):
            lu = _est_une_etiquette(mots, coupures, i, i + longueur)
            if lu is not None:
                titre = " ".join(mots[:i] or mots[i + longueur:])
                return {"titre": titre, "etiquette": lu}
    return {"titre": " ".join(mots), "etiquette": None}


def titre_du_fichier(nom_fichier):
    """« Marche_des_volontaires-clarinette.pdf » -> « Marche des volontaires »."""
    titre = lire_nom_de_fichier(nom_fichier)["titre"]
    if not titre:  # rien d'autre qu'un instrument : le nom entier, à corriger par la personne
        titre = " ".join(_RE_SEPARATEURS.sub(" ", PurePath(nom_fichier or "").stem).split())
    return titre[:1].upper() + titre[1:]


# ---------------------------------------------------------------------------------------------
# Titre lu sur la page et titre du nom de fichier
# ---------------------------------------------------------------------------------------------

# Mots qui ne disent rien du morceau : « scan001 », « partition finale », « Repertoire 2024 ».
_MOTS_GENERIQUES = {
    "scan", "scans", "scanned", "scanner", "numerisation", "numerise", "img", "image", "images", "photo", "photos",
    "dsc", "pxl", "doc", "docs", "document", "documents", "fichier", "file", "files", "pdf", "sans", "titre", "untitled",
    "partition", "partitions", "partie", "parties", "part", "parts", "score", "scores", "sheet", "music", "musique",
    "page", "pages", "copie", "copy", "final", "finale", "version", "nouveau", "nouvelle", "new", "old", "ancien",
    "lot", "classeur", "recueil", "book", "concert", "programme", "repertoire", "harmonie", "fanfare", "orchestre",
    "orchestra", "band", "big", "arrangement", "arr", "whatsapp", "telegram", "download", "imprimer", "print", "complet",
}
_ARTICLES = {"le", "la", "les", "l", "un", "une", "des", "de", "du", "d", "the", "a", "an", "of", "et", "and", "en", "au", "aux"}


def _mots_utiles(texte):
    return [m for m in normaliser(texte).split()
            if len(m) >= 2 and m not in _MOTS_GENERIQUES and m not in _ARTICLES and not re.fullmatch(r"[a-z]*\d+[a-z]*", m)]


def _colle(texte):
    return normaliser(texte).replace(" ", "")


def comparer_titres(lu, fichier):
    """
    Ce que le nom du fichier dit du titre lu : « pareil », « voisin » (à quelques lettres près : l'un des
    deux est mal écrit ou mal lu), « autre », ou None s'il ne dit rien (« scan001 »).
    """
    utiles_lus, utiles_fichier = set(_mots_utiles(lu)), set(_mots_utiles(fichier))
    if not utiles_lus or not utiles_fichier:
        return None
    a, b = _colle(lu), _colle(fichier)
    if a == b or (min(len(a), len(b)) >= 4 and (a in b or b in a)):
        return "pareil"
    communs = utiles_lus & utiles_fichier
    if 2 * len(communs) >= min(len(utiles_lus), len(utiles_fichier)):
        return "pareil"
    if fuzz.ratio(a, b) >= 70 or (min(len(a), len(b)) >= 6 and fuzz.partial_ratio(a, b) >= 80):
        return "voisin"
    return "autre"


def titre_dans_l_entete(fichier, entete):
    """Le titre du nom de fichier est-il écrit quelque part dans l'en-tête (ailleurs que dans le titre lu) ?"""
    colle = _colle(fichier)
    return len(colle) >= 5 and bool(_mots_utiles(fichier)) and colle in _colle(entete)


def reparer_titre(titre, temoins):
    """
    Remet à leur place les espaces d'un titre dont les lettres sont justes (« Ph are » -> « Phare »).
    temoins : autres écritures du même titre (nom du fichier, autres pages), de la plus sûre à la moins sûre.
    Seule une écriture qui a exactement les mêmes lettres sert ; les accents, les majuscules et la
    ponctuation restent ceux de la page.
    """
    mots = normaliser(titre).split()
    for temoin in temoins:
        mots_temoin = normaliser(temoin).split()
        if mots_temoin and mots_temoin != mots and "".join(mots_temoin) == "".join(mots):
            break
        if mots_temoin == mots:
            return titre
    else:
        return titre
    signes = [c for c in titre if c.isalnum()]
    lettres_temoin = [c for c in temoin if c.isalnum()]
    if len(signes) != len(lettres_temoin):
        return titre  # une ligature (œ) : les lettres ne se correspondent pas une à une
    repare, rang = [], 0
    for caractere in temoin.strip():
        if caractere.isalnum():
            repare.append(signes[rang])
            rang += 1
        else:
            repare.append(caractere)
    fin = re.search(r"[^\w\s]*(?:\s[^\w\s]+)?$", titre)
    return "".join(repare).rstrip(" .,;:-_!?") + (fin.group(0).rstrip(" -_") if fin else "")
