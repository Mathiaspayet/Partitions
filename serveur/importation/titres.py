"""
Titres et noms de fichiers (architecture §5.6.5) : comparer deux titres lus, tirer d'un nom de fichier le
titre et l'étiquette d'instrument, réparer les espaces d'un titre mal lu.

    lire_nom_de_fichier("Danse du phare - Sax baryton (2).pdf")
    -> {"titre": "Danse du phare", "etiquette": lecture de « Sax baryton », "sure": True}

Le nom du fichier est un appui, jamais une preuve : il complète ce qui n'a pas été lu et fait baisser la
confiance quand il dit autre chose que la page.
"""
import itertools
import re
from pathlib import PurePath

from rapidfuzz import fuzz

from bibliotheque.normalisation import normaliser

from .credits import lire_credit
from .etiquettes import lire_etiquette, lire_tonalite_seule

_MOTS_DE_SUITE = {"suite", "cont", "continued", "fortsetzung", "seguito", "continuacion"}


def _titre_sans_suite(titre):
    """« Summer Nights (suite) » -> « summer nights »."""
    mots = normaliser(titre or "").split()
    while mots and mots[-1] in _MOTS_DE_SUITE:
        mots.pop()
    return " ".join(mots)


_ROMAINS = {
    "i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12,
}
# « II » lu « Il » ou « ll » par l'OCR : seulement en dernier mot, « il » est aussi un mot.
_ROMAINS_MAL_LUS = {
    "l": 1, "il": 2, "li": 2, "ll": 2, "iil": 3, "ili": 3, "ill": 3, "lii": 3, "lil": 3, "lli": 3, "lll": 3,
}
_MODES = {"majeur": "majeur", "major": "majeur", "dur": "majeur", "maggiore": "majeur", "mayor": "majeur",
          "mineur": "mineur", "minor": "mineur", "moll": "mineur", "minore": "mineur", "menor": "mineur"}
_TONALITES = {"ut", "do", "re", "mi", "fa", "sol", "la", "si", "a", "b", "c", "d", "e", "f", "g", "h", "es", "as",
              "sib", "mib", "lab", "reb", "solb", "bb", "eb", "ab", "db"}
_ALTERATIONS = {"b", "bemol", "flat", "diese", "sharp"}


def _signes_distinctifs(titre):
    """
    Ce qui distingue deux morceaux d'un même recueil : numéros (« Menuet II », « n° 5 »), tonalité (« en la
    mineur », « in G ») et mode. Renvoie (nombres, tonalité).
    """
    mots = titre.split()
    nombres, tonalite = [], []
    for rang, mot in enumerate(mots):
        dernier = rang + 1 == len(mots)
        suivant = "" if dernier else mots[rang + 1]
        if mot.isdigit():
            nombres.append(int(mot))
        elif mot in _MODES:
            tonalite.append(_MODES[mot])
        elif mot in _TONALITES and (rang and mots[rang - 1] in ("en", "in") or suivant in _MODES):
            tonalite.append(mot)
        elif mot in _ALTERATIONS and tonalite:
            tonalite.append(mot)
        elif mot in _ROMAINS and (len(mot) > 1 or (dernier and rang)):  # « Should I Stay » n'a pas de numéro
            nombres.append(_ROMAINS[mot])
        elif mot in _ROMAINS_MAL_LUS and dernier and rang:
            nombres.append(_ROMAINS_MAL_LUS[mot])
        else:
            nombres.extend(int(n) for n in re.findall(r"\d+", mot))
    return nombres, tonalite


def titres_pareils(a, b):
    """
    Deux titres lus sont le même (à une erreur d'OCR près, « (suite) » ignoré). Deux titres qui diffèrent
    par un numéro ou une tonalité (« Menuet I » et « Menuet II », « Danse hongroise n° 5 » et « n° 6 »,
    « Sonate en la mineur » et « en ré mineur ») sont deux œuvres.
    """
    a, b = _titre_sans_suite(a), _titre_sans_suite(b)
    if not a or not b:
        return False
    if a.replace(" ", "") == b.replace(" ", ""):
        return True
    if fuzz.ratio(a, b) < 85:
        return False
    (nombres_a, tonalite_a), (nombres_b, tonalite_b) = _signes_distinctifs(a), _signes_distinctifs(b)
    # Un signe lu d'un seul côté ne tranche pas : il a pu être oublié ou ajouté par la lecture.
    return not (tonalite_a and tonalite_b and tonalite_a != tonalite_b) \
        and not (nombres_a and nombres_b and nombres_a != nombres_b)


def titres_identiques(a, b):
    """Plus strict que titres_pareils : les mêmes lettres, aux espaces, accents et majuscules près."""
    a, b = _titre_sans_suite(a).replace(" ", ""), _titre_sans_suite(b).replace(" ", "")
    return bool(a) and a == b


# ---------------------------------------------------------------------------------------------
# Tempos et nuances : jamais un titre
# ---------------------------------------------------------------------------------------------

TEMPOS = {
    "tempo", "di", "de", "del", "con", "ma", "non", "troppo", "poco", "piu", "meno", "molto", "assai", "moto",
    "allegro", "allegretto", "moderato", "andante", "andantino", "adagio", "largo", "larghetto", "lento",
    "presto", "vivace", "vivo", "maestoso", "grave", "marcia", "marziale", "cantabile", "rubato", "swing",
    "ballad", "medium", "fast", "slow", "rock", "shuffle", "valse", "lent", "vif", "modere", "anime",
    "mosso", "a", "plus", "moins", "faster", "slower", "slowly", "moderately", "freely", "brightly", "lively", "gently",
    "driving", "energico", "sostenuto", "giocoso", "brillante", "deciso", "agitato", "misterioso", "pesante", "scherzando",
    # Nuances et changements d'allure, écrits comme les tempos au-dessus d'un système.
    "rit", "ritard", "ritardando", "ritenuto", "rall", "rallentando", "accel", "accelerando", "cresc", "crescendo",
    "decresc", "decrescendo", "dim", "diminuendo", "tranquillo", "dolce", "espressivo", "espress", "cadenza",
}
# Danses et styles : « Valse », « Swing 42 » sont aussi des titres.
_DANSES = {"valse", "swing", "ballad", "rock", "shuffle", "marcia"}
_VRAIS_TEMPOS = {
    "allegro", "allegretto", "moderato", "andante", "andantino", "adagio", "largo", "larghetto", "lento", "presto", "vivace",
    "vivo", "maestoso", "slow", "fast", "faster", "slower", "slowly", "moderately", "gently", "lent", "vif", "modere", "anime",
}
RE_METRONOME = re.compile(r"[=(]|\bM\.\s?M\.")


def _mot_de_tempo(mot):
    """« moderato », ou un mot long lu à une lettre près (« Andanto » pour « Andante »)."""
    return mot in TEMPOS or (len(mot) >= 5 and any(
        abs(len(mot) - len(m)) <= 1 and fuzz.ratio(mot, m) >= 88 for m in _VRAIS_TEMPOS if len(m) >= 5))


def est_un_tempo(texte):
    """« Tempo di marcia », « Allegro ma non troppo », « Tempo I », « Andante (♩ = 88) » : jamais un titre."""
    marque = RE_METRONOME.search(texte)
    if marque:
        # Le mouvement métronomique, même mal lu (« Andante (o =ec, 88 », « Andante ( F »), n'est pas un mot.
        avant, apres = normaliser(texte[: marque.start()]).split(), re.findall(r"[^\W\d_]{3,}", texte[marque.end():])
        if avant and _mot_de_tempo(avant[0]) and (avant[0] not in TEMPOS or avant[0] in _VRAIS_TEMPOS) and not apres:
            return True
    mots = [m for m in normaliser(texte).split() if not m.isdigit()]
    if len(mots) >= 2 and mots[-2] == "tempo" and mots[-1] in ("i", "l", "primo"):
        mots.pop()
    return bool(mots) and mots != ["a"] and all(_mot_de_tempo(m) for m in mots)


def n_est_qu_un_tempo(texte):
    """Un tempo ou une nuance qui n'est pas aussi un nom de danse ou de style (« Valse »)."""
    return est_un_tempo(texte) and normaliser(texte).split()[0] not in _DANSES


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


def _etiquette_sure(racine, mots, coupures, i, j, lu):
    """
    « Danse du phare - Clarinette », « Danse Clarinette Sib 2 », « Danse Sax baryton » : une étiquette. Un seul
    mot d'instrument sans tonalité ni vraie séparation peut être au titre (« Jingle Bells », « Ma vieille
    guitare », « Jingle_Bells » où tous les mots sont séparés de même).
    """
    if (i == 0 and j == len(mots)) or (mots[i][0] in "([" and mots[j - 1][-1] in ")]"):
        return True
    if lu["tonalite_ecrite"] or sum(not m.isdigit() for m in mots[i:j]) >= 2:
        return True
    rang = i if i else j
    if not coupures[rang]:
        return False
    separateurs = [m.group(0) for m in _RE_SEPARATEURS.finditer(racine)]
    if len(separateurs) != len(mots) - 1:
        return True
    ici = separateurs.pop(rang - 1)
    return (" " in ici and ici.strip() != "") or any(s != ici for s in separateurs)


def lire_nom_de_fichier(nom_fichier):
    """
    {"titre", "etiquette", "sure", "nom", "reste"} d'un nom de fichier. « sure » est faux quand le mot
    d'instrument peut appartenir au titre : le titre est alors le nom entier (« nom »), et non « reste », ce
    qui est écrit hors de l'étiquette. L'étiquette est la plus longue suite de mots qui se lit
    comme un instrument sans rien de trop, cherchée à la fin du nom, au début, puis au milieu ; le titre est
    ce qui reste. Titre vide : le nom ne contient qu'une étiquette. Étiquette None : aucune. « tonalite » : celle
    d'une partie pour tout instrument (« Danse du phare - Instruments en Sib »), qui n'a pas d'étiquette.
    """
    racine = _racine(nom_fichier)
    mots, coupures = _mots(racine)
    nom = " ".join(mots)
    indice = None  # première étiquette possible, si aucune n'est sûre
    for longueur in range(min(MOTS_PAR_ETIQUETTE, len(mots)), 0, -1):
        dernier = len(mots) - longueur
        for i in dict.fromkeys([dernier, 0, *range(1, dernier)]):
            lu = _est_une_etiquette(mots, coupures, i, i + longueur)
            if lu is not None:
                reste = " ".join(mots[:i] or mots[i + longueur:])
                if _etiquette_sure(racine, mots, coupures, i, i + longueur, lu):
                    return {"titre": reste, "etiquette": lu, "sure": True, "nom": nom, "reste": reste}
                indice = indice or {"titre": nom, "etiquette": lu, "sure": False, "nom": nom, "reste": reste}
    debut = max((i for i in range(1, len(mots)) if coupures[i]), default=None)
    tonalite = lire_tonalite_seule(" ".join(mots[debut:])) if debut and indice is None else None
    if tonalite:
        titre = " ".join(mots[:debut])
        return {"titre": titre, "etiquette": None, "sure": True, "nom": nom, "reste": titre, "tonalite": tonalite}
    return indice or {"titre": nom, "etiquette": None, "sure": False, "nom": nom, "reste": nom}


def accorder_au_titre_lu(fichier, titre_lu):
    """
    La lecture d'un nom de fichier, une fois connu le titre lu sur la page (ou None) : le titre tranche si le
    mot d'instrument en fait partie (« Jingle Bells ») ou non (« Danse du phare clarinette »).
    """
    if not fichier["etiquette"] or not fichier["reste"]:
        return fichier
    if titre_lu and titres_pareils(titre_lu, fichier["nom"]) and not titres_pareils(titre_lu, fichier["reste"]):
        return {**fichier, "titre": fichier["nom"], "etiquette": None, "sure": False}
    if not fichier["sure"] and titre_lu and titres_pareils(titre_lu, fichier["reste"]):
        return {**fichier, "titre": fichier["reste"], "sure": True}
    return fichier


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


def autre_auteur(a, b):
    """
    Un compositeur, ou à défaut un arrangeur, est écrit des deux côtés (pages d'analyse ou œuvres), et ce n'est pas
    le même, même mal lu.
    """
    for champ in ("compositeur", "arrangeur"):
        un, autre = normaliser(a.get(champ) or ""), normaliser(b.get(champ) or "")
        if un and autre:
            return fuzz.ratio(un, autre) < 80 and un not in autre and autre not in un
    return False


def _hauteur_du_titre(page):
    colle = _colle(page.get("titre"))
    hauteurs = [b["hauteur"] for b in page.get("blocs") or () if b.get("zone") == "entete" and b.get("hauteur")
                and len(_colle(b["texte"])) >= 3 and (_colle(b["texte"]) in colle or colle in _colle(b["texte"]))]
    return max(hauteurs, default=None) if colle else None


def presentee_comme(page, debut):
    """
    Deux pages d'analyse (§5.1) ont-elles la même présentation : un titre écrit aussi gros, et une musique qui commence
    aussi bas dans la page ? Une page qui imite ainsi la première d'un morceau en commence un autre ; le titre d'un
    épisode ou une indication, au-dessus d'une page de suite, est petit et la musique y commence plus haut.
    """
    ici, modele = _hauteur_du_titre(page), _hauteur_du_titre(debut)
    if not ici or not modele:
        return False
    y, y_modele = (((p.get("portees") or {}).get("y_premiere") or 0.0) for p in (page, debut))
    return ici >= 0.85 * modele and y_modele > 0 and y >= y_modele - 0.025


# Ce qui accompagne un titre sans en être un : « From the motion picture… », « Version pour quatuor », « - Pasodoble - »,
# « (Ouverture) », « “Le bal” ».
_RE_SOUS_TITRE = re.compile(
    r"\s*(?:(?:from|extraits?|excerpts?|tir[ée]e?s?|aus|dal|dalla|version|versi[óo]n|versione|fassung)\b"
    r"|[-–—~].*[-–—~]\s*$|\(.*\)\s*$|[“\"«].*[”\"»]\s*$)", re.IGNORECASE)


def est_un_sous_titre(texte):
    return bool(_RE_SOUS_TITRE.match(texte))


_ROMAINS_ET_NOTES = set(_ROMAINS) | {"op", "no", "nr", "n"}
# Vrais mots d'une ou deux lettres par lesquels un titre peut commencer (« Oh Bright Harbour ») : pas des débris.
_MOTS_COURTS = {
    "a", "ab", "ah", "ai", "al", "am", "an", "as", "at", "ay", "be", "by", "ce", "da", "di", "do", "dr", "du", "e", "eh", "el",
    "en", "er", "es", "go", "he", "hi", "hy", "i", "if", "il", "im", "in", "io", "is", "it", "ja", "je", "lo", "ma", "me", "mi",
    "mr", "my", "na", "ne", "ni", "no", "o", "of", "oh", "on", "or", "os", "ou", "oy", "sa", "se", "si", "so", "st", "su", "ta",
    "te", "to", "tu", "um", "up", "us", "va", "we", "wo", "y", "ya", "ye", "yo", "zu",
}


# Vrais mots de trois lettres, qui ne sont pas un mot plus long dont la première lettre est perdue.
_MOTS_DE_TROIS_LETTRES = {
    "all", "and", "any", "are", "art", "car", "che", "con", "der", "des", "die", "ein", "end", "ere", "est", "eve", "har", "has",
    "her", "his", "ich", "ihr", "ill", "ils", "its", "les", "mes", "mon", "nos", "nur", "old", "one", "our", "out", "own", "par",
    "que", "qui", "ses", "she", "son", "sur", "tes", "the", "ton", "tre", "una", "und", "une", "uno", "vos", "was", "you",
}


def _sont_des_mots(devant, titre):
    """« Oh Bright Harbour », « OH BRIGHT HARBOUR » : ce qui précède est écrit comme le titre ; « IN~ o HARBOUR » non."""
    ecrits = titre.lstrip("“\"«„' ").split()[: len(devant)]
    lettres = [c for c in " ".join(titre.split()[len(ecrits):]) if c.isalpha()]
    majuscules = bool(lettres) and all(c.isupper() for c in lettres)
    return bool(ecrits) and ecrits[0][0].isupper() and all(
        re.fullmatch(r"[^\W\d_]+['’]?[,!.]?", mot) and (mot.isupper() or not majuscules) for mot in ecrits)


def _tel_qu_ecrit(mots_cherches, texte):
    """La suite de mots du texte qui se normalise en ces mots, telle qu'elle est écrite, ou None."""
    morceaux = [(mot, normaliser(mot).split()) for mot in (texte or "").split()]
    morceaux = [(mot, nus) for mot, nus in morceaux if nus]
    for debut in range(len(morceaux)):
        nus = []
        for fin in range(debut, len(morceaux)):
            nus += morceaux[fin][1]
            if nus == mots_cherches:
                ecrit = " ".join(mot for mot, _nus in morceaux[debut: fin + 1])
                return re.sub(r"^[^\w(«“\"¡¿]+|[\s|_=—–,;:-]+$", "", ecrit)
            if len(nus) >= len(mots_cherches):
                break
    return None


def titre_confirme(titre, fichier, entete, ocr=True):
    """
    Le titre d'une page, une fois confronté au titre du nom de fichier (deux mots au moins). Il n'est changé que
    si les deux disent la même chose et que la lecture de la page a seulement :
    - ajouté devant les débris d'un tampon (« R. V. Harbour Song ») ;
    - perdu le début (« ARBOUR SONG ») ;
    - pris un sous-titre ou un tempo, ou rien, alors que le titre du fichier est écrit dans l'en-tête.
    Les deux premiers cas ne concernent que l'OCR (« ocr ») : le texte d'un PDF n'a ni débris, ni lettre perdue.
    Renvoie (titre, vrai s'il a été changé). Les mots, accents et majuscules sont ceux de la page.
    """
    cherches = normaliser(fichier).split()
    if len(cherches) < 2 or not _mots_utiles(fichier) or len("".join(cherches)) < 6:
        return titre, False
    lus = normaliser(titre or "").split()
    if lus == cherches:
        return titre, False
    devant = lus[: -len(cherches)]
    if ocr and lus[-len(cherches):] == cherches and all(len(m) <= 2 for m in devant) and any(
            m.isalpha() and m not in _ROMAINS_ET_NOTES
            and (m not in _ARTICLES | _MOTS_COURTS or not _sont_des_mots(devant, titre)) for m in devant):
        ecrit = _tel_qu_ecrit(cherches, titre)
        return (ecrit, True) if ecrit else (titre, False)
    # « Our » n'est pas « Your » mal lu : il reste un mot assez long, ou un débris suivi d'au moins deux mots justes.
    perdues = len(cherches[0]) - len(lus[0]) if lus else 0
    if ocr and len(lus) == len(cherches) and lus[1:] == cherches[1:] and cherches[0].endswith(lus[0]) and (
            perdues in (1, 2) if len(lus[0]) >= 4 else
            perdues == 1 and len(lus) >= 3 and lus[0] not in _MOTS_DE_TROIS_LETTRES):
        return fichier, True
    if titre and not est_un_sous_titre(titre) and not n_est_qu_un_tempo(titre) \
            and "origine" not in {role for role, _nom in (lire_credit(titre) or {"roles": []})["roles"]}:
        return titre, False
    lignes = (entete or "").split(" | ")
    for ligne in [*lignes, *map(" ".join, itertools.pairwise(lignes))]:  # aussi un titre écrit sur deux lignes
        nus = normaliser(ligne).split()
        if nus == cherches or (not titre and cherches == nus[-len(cherches):]):
            ecrit = _tel_qu_ecrit(cherches, ligne)
            if ecrit:
                return ecrit, True
    return titre, False


_CONDUCTEURS = {
    "conducteur", "partitur", "partitura", "guion", "score", "direction", "direccion", "directie", "dirigierpartitur",
}


def nomme_un_conducteur(nom_fichier):
    """« Danse du phare - Conducteur.pdf », « Danse_Full Score » : pas « The Final Score », où c'est un titre."""
    mots, coupures = _mots(_racine(nom_fichier))
    nus = [normaliser(m) for m in mots]
    if not nus:
        return False
    if nus[-1] in _CONDUCTEURS - {"score"} or nus[0] in _CONDUCTEURS - {"score"} or nus[-2:] == ["full", "score"]:
        return True
    return nus[-1] == "score" and (coupures[-1] or len(nus) == 1)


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
