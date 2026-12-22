"""
Lecture d'une étiquette d'instrument (architecture §5.6.4).

Une « étiquette » est le petit texte qui dit pour qui est une partie : « Clarinette en Si♭ 1 »,
« 1st B♭ Clarinet », « 2. Trompete in B », « Sax. A. Mib 2 »… La fonction principale est :

    lire_etiquette("1st B♭ Clarinet")
    -> {"instrument": "Clarinette", "transposition": "sib", "pupitre": "1", "cle": "sol",
        "confiance": 1.0, "reste": ""}

Elle renvoie None quand aucun instrument n'est reconnu. Le dictionnaire des instruments vient de
la base (modèle Instrument : nom et synonymes normalisés), jamais d'une liste écrite ici : un
instrument ajouté par la personne est reconnu aussitôt.

Étapes (dans cet ordre, comme le demande l'architecture) :
1. corriger les altérations (glyphes musicaux, bémols mal lus par l'OCR), puis normaliser ;
2. découper en jetons ;
3. repérer la clé écrite (« T.C. », « clé de fa »…), puis l'instrument (plus long synonyme) ;
4. la transposition (« en Sib », « in B », « E♭ ») ;
5. le pupitre (« 1 », « II », « 2nd », « 1 & 3 ») ;
6. la clé (écrite, sinon règles des cuivres graves, sinon clé habituelle de l'instrument).
"""
import re
import threading

from rapidfuzz import fuzz, process

from bibliotheque.normalisation import normaliser

# ---------------------------------------------------------------------------------------------
# 1. Altérations
# ---------------------------------------------------------------------------------------------

# Noms de notes après lesquels un glyphe musical ou un caractère bizarre est un bémol (§5.6.3).
_NOTES_ALTERABLES = r"(?:Sol|Si|Mi|La|Ré|Re|Do|Fa|B|E|A|D|G|C|F)"

# Glyphes « bémol » : U+266D (♭), U+E260 (SMuFL), U+F062 (anciennes polices musicales), U+0000.
_BEMOLS = "\u266d\ue260\uf062\x00"
# Glyphes « dièse » : U+266F (♯), U+E262 (SMuFL).
_DIESES = "\u266f\ue262"

_RE_BEMOL_GLYPHE = re.compile(rf"(?<![A-Za-zÀ-ÿ])({_NOTES_ALTERABLES})\s?[{_BEMOLS}]")
_RE_DIESE_GLYPHE = re.compile(rf"(?<![A-Za-zÀ-ÿ])({_NOTES_ALTERABLES})\s?[{_DIESES}]")
# Bémol mal lu par l'OCR : « Si} », « Si| », « Si) », « Sih », « Si6 »… (seulement après un nom de
# note isolé, pour ne pas toucher aux mots ordinaires).
_RE_BEMOL_OCR = re.compile(
    r"(?<![A-Za-zÀ-ÿ])(?:(Sol|Si|Mi|La|Ré|Re)(?:[}|\]h6])|(B|E|A|D|G)[}|\]])(?![A-Za-zÀ-ÿ0-9])",
    re.IGNORECASE,
)


def corriger_alterations(texte):
    """
    Remplace les bémols et dièses écrits avec un glyphe musical, ou mal lus par l'OCR, par
    « b » et « # » collés au nom de la note : « Si♭ » -> « Sib », « E\ue260 » -> « Eb »,
    « Si} » -> « Sib ». Le reste du texte n'est pas touché.
    """
    if not texte:
        return ""
    texte = _RE_BEMOL_GLYPHE.sub(lambda m: m.group(1) + "b", texte)
    texte = _RE_DIESE_GLYPHE.sub(lambda m: m.group(1) + "#", texte)
    texte = _RE_BEMOL_OCR.sub(lambda m: (m.group(1) or m.group(2)) + "b", texte)
    return texte


# ---------------------------------------------------------------------------------------------
# Vocabulaire (formes normalisées : minuscules, sans accents)
# ---------------------------------------------------------------------------------------------

# Clé écrite sur l'étiquette. Les plus longues d'abord.
CLES_ECRITES = [
    (("cle", "de", "sol"), "sol"),
    (("cle", "de", "fa"), "fa"),
    (("cle", "sol"), "sol"),
    (("cle", "fa"), "fa"),
    (("clef", "de", "sol"), "sol"),
    (("clef", "de", "fa"), "fa"),
    (("treble", "clef"), "sol"),
    (("bass", "clef"), "fa"),
    (("chiave", "di", "violino"), "sol"),
    (("chiave", "di", "basso"), "fa"),
    (("chiave", "di", "sol"), "sol"),
    (("chiave", "di", "fa"), "fa"),
    (("clave", "de", "sol"), "sol"),
    (("clave", "de", "fa"), "fa"),
    (("violinschlussel",), "sol"),
    (("bassschlussel",), "fa"),
    (("treble",), "sol"),
    (("t", "c"), "sol"),
    (("b", "c"), "fa"),
    (("tc",), "sol"),
    (("bc",), "fa"),
]

# Notes « collées » reconnues partout dans l'étiquette (elles ne peuvent pas être autre chose).
NOTES_SURES = {
    "sib": "sib", "mib": "mib", "lab": "lab", "reb": "reb",
    "bb": "sib", "eb": "mib", "ab": "lab", "db": "reb",
    "ut": "ut",
}

# Notes reconnues après « en / in » (fr, en, de, it, es).
NOTES_APRES_EN = {
    # français, italien, espagnol
    "do": "ut", "ut": "ut", "re": "re", "mi": "mi", "fa": "fa", "sol": "sol", "la": "la", "si": "autre",
    # anglais
    "c": "ut", "d": "re", "e": "mi", "f": "fa", "g": "sol", "a": "la",
    # allemand (B = si bémol, H = si)
    "b": "sib", "es": "mib", "as": "lab", "des": "reb", "h": "autre",
}
NOTES_APRES_EN.update(NOTES_SURES)

# Notes reconnues seulement juste avant ou juste après le nom de l'instrument (« Cor Fa », « F Horn »).
NOTES_VOISINES = {
    "do": "ut", "re": "re", "mi": "mi", "fa": "fa", "sol": "sol", "la": "la",
    "c": "ut", "f": "fa", "g": "sol", "d": "re", "a": "la", "e": "mi",
}

MOTS_EN = {"en", "in"}

# Note lue sans son bémol alors que l'instrument est justement en <note>♭ par défaut.
NOTE_SANS_BEMOL = {"si": "sib", "mi": "mib", "la": "lab", "re": "reb"}

# Pupitres : chiffres, chiffres romains, ordinaux (fr, en, de, it, es).
PUPITRES = {
    "1": "1", "2": "2", "3": "3", "4": "4",
    "i": "1", "ii": "2", "iii": "3", "iv": "4",
    "1st": "1", "2nd": "2", "3rd": "3", "4th": "4",
    "1er": "1", "1re": "1", "1ere": "1", "1eme": "1", "2e": "2", "2eme": "2", "2nde": "2", "2d": "2",
    "3e": "3", "3eme": "3", "4e": "4", "4eme": "4",
    "1o": "1", "2o": "2", "3o": "3", "1a": "1", "2a": "2", "3a": "3",
    "first": "1", "second": "2", "third": "3", "fourth": "4",
    "premier": "1", "premiere": "1", "deuxieme": "2", "seconde": "2", "troisieme": "3", "quatrieme": "4",
    "prima": "1", "primo": "1", "seconda": "2", "secondo": "2", "terza": "3", "terzo": "3",
    "quarta": "4", "quarto": "4",
    "erste": "1", "erster": "1", "zweite": "2", "zweiter": "2", "dritte": "3", "dritter": "3",
    "vierte": "4", "vierter": "4",
    "primera": "1", "primer": "1", "segunda": "2", "segundo": "2", "tercera": "3", "tercero": "3",
    # Ordinaux mal lus par l'OCR : le « 1 » devient « l » ou « i ».
    "lre": "1", "ire": "1", "ler": "1", "ier": "1", "lere": "1", "iere": "1", "lst": "1", "lire": "1",
    # … et le « 3 » devient « 8 » (il n'y a pas de 8e pupitre).
    "8e": "3", "8eme": "3",
}
MOTS_SOLO = {"solo", "soli"}
LIAISONS = {"et", "and", "und", "e", "y"}

# Mots qui peuvent accompagner une étiquette sans la rendre douteuse.
MOTS_NEUTRES = {
    "partie", "parties", "part", "parts", "stimme", "parte", "parti", "voce", "particella",
    "de", "du", "des", "la", "le", "les", "l", "d", "pour", "for", "fur", "per", "para", "the",
    "en", "in", "et", "and", "und", "di", "del", "della", "y", "e",
    "instrument", "instruments", "pupitre", "voix", "no", "nr", "n",
}

# Cuivres graves : la clé dépend de la transposition écrite (règle 6).
CUIVRES_CLE_SELON_TRANSPOSITION = {"Trombone", "Trombone basse", "Euphonium", "Tuba", "Baryton"}

# Instrument corrigé selon la transposition écrite. « Basse » et « contrebasse » écrits avec une
# transposition de cuivre désignent un cuivre grave d'harmonie, pas une guitare basse ou une
# contrebasse à cordes : « Basse Sib » = saxhorn basse (rangé sous Euphonium), « Bass in E♭ » =
# tuba. « Klarinette in Es » = petite clarinette.
_SELON_TRANSPOSITION = {
    ("Clarinette", "mib", None): "Petite clarinette",
    ("Guitare basse", "sib", "basse"): "Euphonium",
    ("Guitare basse", "sib", "basses"): "Euphonium",
    ("Guitare basse", "sib", "bass"): "Tuba",
    ("Guitare basse", "mib", None): "Tuba",
    ("Contrebasse", "sib", None): "Tuba",
    ("Contrebasse", "mib", None): "Tuba",
}

# Famille des saxophones : un de ces mots à côté d'un mot de tessiture désigne toujours un saxophone,
# jamais un cuivre (« Sax bariton » n'est pas un baryton) ni une guitare basse. Les mêmes mots dans
# toutes les langues et toutes les abréviations : une règle, plutôt que des dizaines de synonymes.
FAMILLE_SAXOPHONE = {
    "sax", "saxo", "saxos", "saxes", "saxs", "saxoph", "saxophon", "saxophons", "saxophone", "saxophones",
    "saxophono", "saxof", "saxofon", "saxofone", "saxofones", "saxofono", "saxofoni", "saxofonos",
    "sassofono", "sassofoni", "sassofon", "sassof",
}
TESSITURES_SAXOPHONE = {
    "sopranino": "sopranino",
    "soprano": "soprano", "sopranos": "soprano", "soprani": "soprano", "sopran": "soprano", "sopr": "soprano",
    "sop": "soprano",
    "alto": "alto", "altos": "alto", "alti": "alto", "alt": "alto", "contralto": "alto", "contralti": "alto",
    "tenor": "tenor", "tenors": "tenor", "tenore": "tenor", "tenori": "tenor", "tenores": "tenor", "ten": "tenor",
    "baryton": "baryton", "barytons": "baryton", "bariton": "baryton", "baritons": "baryton",
    "baritono": "baryton", "baritoni": "baryton", "baritonos": "baryton", "baritone": "baryton",
    "baritones": "baryton", "barytone": "baryton", "baryt": "baryton", "barit": "baryton", "bary": "baryton",
    "bari": "baryton", "bar": "baryton",
    "basse": "basse", "basses": "basse", "bass": "basse", "basso": "basse", "bassi": "basse", "bajo": "basse",
}

# « Sax ténor » devient un seul jeton, « saxophone+ténor » : « saxophone » ne peut plus s'accrocher au mot
# d'avant (« Baritone (Tenor Sax) » n'est pas un saxophone baryton).
LIEN_SAXOPHONE = "+"

LONGUEUR_MAX_SYNONYME = 4  # jetons
# Chiffres que l'OCR met à la place de lettres dans un mot (« Tromb0ne », « C1arinette »).
_CHIFFRES_LUS_COMME_LETTRES = str.maketrans({"0": "o", "1": "l", "5": "s", "8": "b"})
SEUIL_APPROCHE = 86  # rapidfuzz, pour un mot mal lu par l'OCR (« Clarinctte »)
SEUIL_VOISIN = 80  # le même, quand le mot voisin est déjà un indice (« Saxophone barytcn »)

# ---------------------------------------------------------------------------------------------
# Dictionnaire des instruments (depuis la base, gardé en mémoire tant qu'il ne change pas)
# ---------------------------------------------------------------------------------------------

_verrou = threading.Lock()
_cache = {"cle": None, "dictionnaire": None}


class _Dictionnaire:
    """Synonymes normalisés -> instrument, préparés pour la recherche."""

    def __init__(self, instruments):
        self.par_forme = {}  # tuple de jetons -> description de l'instrument
        self.mots_simples = {}  # forme d'un seul mot (≥ 5 lettres) -> description (recherche approchée)
        for instrument in instruments:
            description = {
                "nom": instrument["nom"],
                "transposition_defaut": instrument["transposition_defaut"] or "",
                "cle_defaut": instrument["cle_defaut"] or "",
                "ordre": instrument["ordre"],
            }
            formes = {normaliser(instrument["nom"])} | {normaliser(s) for s in instrument["synonymes"] or []}
            for forme in formes:
                jetons = tuple(forme.split())
                if not jetons or len(jetons) > LONGUEUR_MAX_SYNONYME:
                    continue
                if len(jetons) == 2 and jetons[0] == "saxophone":
                    self.par_forme.setdefault((LIEN_SAXOPHONE.join(jetons),), description)  # _reunir_saxophones
                # Un synonyme ne désigne jamais deux instruments (testé sur la liste initiale) ;
                # si la personne en crée un en double, le premier dans l'ordre du conducteur gagne.
                self.par_forme.setdefault(jetons, description)
                if len(jetons) == 1 and len(jetons[0]) >= 5 and jetons[0].isalpha():
                    self.mots_simples.setdefault(jetons[0], description)
        self.liste_mots_simples = list(self.mots_simples)
        # Mots des noms d'instruments, pour décoller une étiquette que l'OCR a lue sans espaces.
        self.mots_instruments = {mot for forme in self.par_forme for mot in forme if len(mot) >= 3 and mot.isalpha()}


def _charger_dictionnaire():
    from django.db.models import Count, Max

    from bibliotheque.models import Instrument

    actifs = Instrument.objets_actifs.filter(actif=True)
    resume = actifs.aggregate(nb=Count("id"), revision=Max("revision"))
    cle = (resume["nb"], resume["revision"])
    with _verrou:
        if _cache["cle"] == cle and _cache["dictionnaire"] is not None:
            return _cache["dictionnaire"]
    instruments = list(
        actifs.order_by("ordre", "nom").values("nom", "transposition_defaut", "cle_defaut", "synonymes", "ordre")
    )
    dictionnaire = _Dictionnaire(instruments)
    with _verrou:
        _cache["cle"] = cle
        _cache["dictionnaire"] = dictionnaire
    return dictionnaire


def oublier_dictionnaire():
    """Vide le cache (tests)."""
    with _verrou:
        _cache["cle"] = None
        _cache["dictionnaire"] = None


# ---------------------------------------------------------------------------------------------
# 2. Jetons
# ---------------------------------------------------------------------------------------------

_RE_NOMBRE_ENTRE_PARENTHESES = re.compile(r"\(\s*\d+\s*\)\s*(?=[A-Za-zÀ-ÿ])|\(\s*\d+\s+[A-Za-zÀ-ÿ][^)]*\)")
_RE_NUMERO_PAGE_FINAL = re.compile(r"(?:\s{3,}|\t)\d{1,3}\s*$")
_RE_LIAISON_SYMBOLE = re.compile(r"\s*[&+/]\s*")
_RE_TIRET_ENTRE_PUPITRES = re.compile(r"(?<=\b[1-4IVi])\s*-\s*(?=[1-4IVi]\b)")


_RE_NOTE_COLLEE = re.compile(r"^(fa|ut|sib|mib|lab|reb|si|mi|la|re|do|sol|bb|eb)([1-4]|l)$")


def jetons_etiquette(texte):
    """
    Prépare le texte d'une étiquette et le découpe en jetons normalisés.
    Sert aussi pour les noms de fichiers (« Clarinette_Sib_1.pdf »).
    """
    texte = corriger_alterations(texte or "")
    # Un nombre entre parenthèses suivi de mots (« (2) Clarinets », « (2 joueurs) ») n'est pas un
    # pupitre ; un nombre isolé en fin de ligne après un grand blanc est un numéro de page.
    texte = _RE_NOMBRE_ENTRE_PARENTHESES.sub(" ", texte)
    texte = _RE_NUMERO_PAGE_FINAL.sub(" ", texte)
    # Liaisons entre pupitres : « 1 & 2 », « 1+2 », « 1/2 », « 1-2 » -> « 1 et 2 ».
    texte = _RE_TIRET_ENTRE_PUPITRES.sub(" et ", texte)
    texte = _RE_LIAISON_SYMBOLE.sub(" et ", texte)
    texte = texte.replace("_", " ")
    jetons = []
    for jeton in normaliser(texte).split():
        # Note collée à un numéro de pupitre : « Sib2 » (noms de fichiers), « Fal » (« Fa1 » mal lu).
        colle = _RE_NOTE_COLLEE.match(jeton)
        if colle:
            jetons.extend([colle.group(1), "1" if colle.group(2) == "l" else colle.group(2)])
        else:
            jetons.append(jeton)
    return jetons


# Petits mots qui peuvent suivre un nom d'instrument dans une étiquette collée.
_MOTS_COLLES = MOTS_EN | set(NOTES_APRES_EN) | set(PUPITRES) | LIAISONS | MOTS_SOLO


def decoller(jeton, dictionnaire):
    """
    Découpe un mot que l'OCR a lu sans espaces (« horninf1 » -> horn, in, f, 1) en mots connus : un mot
    d'un nom d'instrument d'abord, puis des petits mots (en, in, notes, pupitres) ou d'autres mots
    d'instruments. Le découpage en moins de morceaux gagne. None si le mot ne se découpe pas ainsi.
    """
    n = len(jeton)
    if n < 5:
        return None
    # meilleur[i] = (nombre de morceaux, morceaux) pour jeton[:i], le premier étant un mot d'instrument.
    meilleur = [None] * (n + 1)
    for i in range(3, n + 1):
        if jeton[:i] in dictionnaire.mots_instruments:
            meilleur[i] = (1, [jeton[:i]])
    for i in range(3, n):
        if meilleur[i] is None:
            continue
        for j in range(i + 1, n + 1):
            morceau = jeton[i:j]
            if morceau in _MOTS_COLLES or morceau.isdigit() or morceau in dictionnaire.mots_instruments:
                candidat = (meilleur[i][0] + 1, meilleur[i][1] + [morceau])
                if meilleur[j] is None or candidat[0] < meilleur[j][0]:
                    meilleur[j] = candidat
    if meilleur[n] is None or meilleur[n][0] < 2:
        return None
    return meilleur[n][1]


# ---------------------------------------------------------------------------------------------
# 3 à 6. Lecture
# ---------------------------------------------------------------------------------------------


def _chercher_cle(jetons, pris):
    for i in range(len(jetons)):
        if pris[i]:
            continue
        for forme, cle in CLES_ECRITES:
            n = len(forme)
            if tuple(jetons[i : i + n]) == forme and not any(pris[i : i + n]):
                for j in range(i, i + n):
                    pris[j] = "cle"
                return cle
    return None


def _de_la_famille_sax(jeton):
    """« sax », « saxo », « saxofono »… ou « saxophone » mal lu par l'OCR (« saxophcne »)."""
    if jeton in FAMILLE_SAXOPHONE:
        return True
    return len(jeton) >= 7 and fuzz.ratio(jeton, "saxophone") >= SEUIL_VOISIN


def _tessiture(jeton):
    """Tessiture écrite par ce mot, ou None (« barytcn » mal lu compte aussi, à côté de « saxophone »)."""
    if jeton in TESSITURES_SAXOPHONE:
        return TESSITURES_SAXOPHONE[jeton]
    if len(jeton) < 5 or not jeton.isalpha():
        return None
    proche = process.extractOne(jeton, TESSITURES_SAXOPHONE.keys(), scorer=fuzz.ratio, score_cutoff=SEUIL_VOISIN)
    return TESSITURES_SAXOPHONE[proche[0]] if proche else None


def _tonalite_fixe(nom, jetons):
    """
    Un saxophone écrit avec sa tessiture n'existe que dans une tonalité (alto et baryton en Mi♭, soprano
    et ténor en Si♭) : ne pas l'écrire ne laisse aucun doute, au contraire d'une clarinette ou d'un cor.
    Il faut que l'étiquette dise « sax » : « Alto » ou « Ténor » seuls peuvent être une voix ou une corde.
    """
    mots = normaliser(nom).split()
    return len(mots) == 2 and mots[0] == "saxophone" and any("sax" in j or _de_la_famille_sax(j) for j in jetons)


def _saxophone_suivant(jetons, i, j, dictionnaire):
    """
    « Baryton, Sax ténor » : le premier mot est un instrument à lui seul et le mot « sax » va avec la tessiture
    qui le suit. « Alto sax, tenor sax » : chaque tessiture a le sien.
    """
    seul = dictionnaire.par_forme.get((jetons[i],))
    return (
        bool(seul) and not normaliser(seul["nom"]).startswith("saxophone")
        and j + 1 < len(jetons) and jetons[j + 1] in TESSITURES_SAXOPHONE
        and not (j + 2 < len(jetons) and _de_la_famille_sax(jetons[j + 2]))
    )


def _reunir_saxophones(jetons, dictionnaire):
    """
    Un mot de la famille sax et un mot de tessiture côte à côte, dans un ordre ou dans l'autre, ou
    séparés par la seule tonalité ou le numéro (« Saxophone en Mi♭ baryton », « Sax 1 alto »), sont
    remplacés par un seul jeton, « saxophone+baryton », que le dictionnaire connaît. Un saxophone absent du
    dictionnaire (instrument désactivé) ne change rien.
    """
    entre_deux = MOTS_EN | set(NOTES_SURES) | set(PUPITRES)
    resultat = []
    i = 0
    while i < len(jetons):
        j = i + 1
        while j < len(jetons) and j - i <= 2 and jetons[j] in entre_deux:
            j += 1
        if j < len(jetons):
            if _de_la_famille_sax(jetons[i]):
                tessiture = _tessiture(jetons[j])
            elif _de_la_famille_sax(jetons[j]) and not _saxophone_suivant(jetons, i, j, dictionnaire):
                tessiture = _tessiture(jetons[i])
            else:
                tessiture = None
            jeton = f"saxophone{LIEN_SAXOPHONE}{tessiture}"
            if tessiture and (jeton,) in dictionnaire.par_forme:
                resultat.extend([jeton, *jetons[i + 1 : j]])
                i = j + 1
                continue
        resultat.append(jetons[i])
        i += 1
    return resultat


def _chercher_instrument(jetons, pris, dictionnaire, approche_permise=True):
    """
    Plus long synonyme à la première position où un instrument est reconnu (« cor anglais » avant
    « cor », « saxophone alto » avant « alto »). Renvoie (description, début, fin, approché).
    Sinon, avec approche_permise, un mot mal lu proche d'un synonyme.
    """
    trouves = []
    for i in range(len(jetons)):
        if pris[i]:
            continue
        for n in range(min(LONGUEUR_MAX_SYNONYME, len(jetons) - i), 0, -1):
            if any(pris[i : i + n]):
                continue
            description = dictionnaire.par_forme.get(tuple(jetons[i : i + n]))
            if description:
                trouves.append((description, i, i + n, False))
                break
    if trouves:
        # Le premier trouvé, sauf si un synonyme plus long commence dans ses jetons.
        premier = trouves[0]
        # Un mot du nom retenu n'est pas un second instrument (« baryton » dans « saxophone baryton »).
        return premier, [t for t in trouves[1:] if t[1] >= premier[2] and t[0]["nom"] != premier[0]["nom"]]
    if not approche_permise:
        return None, []
    # Recherche approchée : un mot mal lu (« Clarinctte », « Trompctte »).
    for i, jeton in enumerate(jetons):
        if pris[i] or len(jeton) < 5:
            continue
        mot = jeton.translate(_CHIFFRES_LUS_COMME_LETTRES)
        if not mot.isalpha():
            continue
        resultat = process.extractOne(mot, dictionnaire.liste_mots_simples, scorer=fuzz.ratio, score_cutoff=SEUIL_APPROCHE)
        if resultat:
            return (dictionnaire.mots_simples[resultat[0]], i, i + 1, True), []
    return None, []


def _chercher_transposition(jetons, pris, debut_instrument, fin_instrument):
    """Renvoie (transposition, index des jetons utilisés) ou (None, [])."""
    # Un jeton du nom de l'instrument peut porter la transposition s'il fait partie d'un synonyme
    # de plusieurs mots (« Clarinette Mib », « Eb clarinet », « flûte en sol »), jamais d'un
    # synonyme d'un seul mot (« Db. » = contrebasse, « As » = saxophone alto).
    synonyme_court = debut_instrument is not None and fin_instrument - debut_instrument == 1

    def libre(i):
        return pris[i] is None or (pris[i] == "instrument" and not synonyme_court)

    # « en / in » + note.
    for i in range(len(jetons) - 1):
        if libre(i) and libre(i + 1) and jetons[i] in MOTS_EN and jetons[i + 1] in NOTES_APRES_EN:
            return NOTES_APRES_EN[jetons[i + 1]], [i, i + 1]
    # Note collée sans ambiguïté (Sib, Bb, Mib, Ut).
    for i, jeton in enumerate(jetons):
        if libre(i) and jeton in NOTES_SURES:
            return NOTES_SURES[jeton], [i]
    # Note isolée juste à côté de l'instrument (« Cor Fa », « F Horn »).
    if debut_instrument is not None:
        for i in (fin_instrument, debut_instrument - 1):
            if 0 <= i < len(jetons) and not pris[i] and jetons[i] in NOTES_VOISINES:
                if jetons[i] in LIAISONS and i + 1 < len(jetons) and jetons[i + 1] not in PUPITRES:
                    continue  # « Gran cassa e Piatti » : « e » veut dire « et », pas « mi »
                return NOTES_VOISINES[jetons[i]], [i]
    return None, []


def _chercher_pupitre(jetons, pris):
    """Renvoie (pupitre, index utilisés) : « 1 », « 1 & 2 », « solo », ou ("", [])."""
    numeros = []
    utilises = []
    i = 0
    while i < len(jetons):
        if pris[i]:
            i += 1
            continue
        jeton = jetons[i]
        if jeton in PUPITRES:
            groupe = [PUPITRES[jeton]]
            indices = [i]
            j = i + 1
            while j < len(jetons) and not pris[j]:
                if jetons[j] in PUPITRES:
                    groupe.append(PUPITRES[jetons[j]])
                    indices.append(j)
                    j += 1
                elif jetons[j] in LIAISONS and j + 1 < len(jetons) and jetons[j + 1] in PUPITRES and not pris[j + 1]:
                    indices.append(j)
                    j += 1
                else:
                    break
            if not numeros:
                numeros = groupe
                utilises = indices
            i = j
            continue
        i += 1
    if numeros:
        valeurs = sorted(set(numeros))
        return " & ".join(valeurs), utilises
    for i, jeton in enumerate(jetons):
        if not pris[i] and jeton in MOTS_SOLO:
            return "solo", [i]
    return "", []


def lire_etiquette(texte):
    """
    Lit une étiquette d'instrument. Renvoie None si aucun instrument n'est reconnu, sinon
    {"instrument": nom de l'Instrument, "transposition", "pupitre", "cle", "confiance" (0 à 1),
    "reste": jetons non expliqués, "approche": vrai si le nom a été reconnu à une lettre près ou décollé,
    "tonalite_ecrite": vrai si la transposition est écrite}.
    """
    jetons = jetons_etiquette(texte)
    if not jetons:
        return None
    dictionnaire = _charger_dictionnaire()
    jetons = _reunir_saxophones(jetons, dictionnaire)
    pris = [None] * len(jetons)

    cle_ecrite = _chercher_cle(jetons, pris)
    (trouve, autres) = _chercher_instrument(jetons, pris, dictionnaire, approche_permise=False)
    decolle = False
    if not trouve:
        # Pas de synonyme exact : des mots collés par l'OCR (« HorninF1 & 2 ») ? Sinon, un mot mal lu.
        nouveaux = []
        for i, jeton in enumerate(jetons):
            morceaux = None if pris[i] else decoller(jeton, dictionnaire)
            decolle = decolle or morceaux is not None
            nouveaux.extend(morceaux or [jeton])
        if decolle:
            jetons = _reunir_saxophones(nouveaux, dictionnaire)
            pris = [None] * len(jetons)
            cle_ecrite = _chercher_cle(jetons, pris)
        (trouve, autres) = _chercher_instrument(jetons, pris, dictionnaire)
        if not trouve:
            return None
    description, debut, fin, approche = trouve
    for j in range(debut, fin):
        pris[j] = "instrument"

    transposition, indices = _chercher_transposition(jetons, pris, debut, fin)
    explicite = transposition is not None
    for j in indices:
        if not pris[j]:
            pris[j] = "transposition"

    nom = description["nom"]
    bemol_perdu = False
    if explicite and indices:
        note = jetons[indices[-1]]
        if NOTE_SANS_BEMOL.get(note) and NOTE_SANS_BEMOL[note] == description["transposition_defaut"]:
            # « Clarinette en Si » : le bémol a sans doute été perdu (OCR, police musicale).
            transposition = description["transposition_defaut"]
            bemol_perdu = True
    if explicite:
        mot = jetons[debut] if fin - debut == 1 else None
        remplacant = _SELON_TRANSPOSITION.get((nom, transposition, mot)) or _SELON_TRANSPOSITION.get(
            (nom, transposition, None)
        )
        if remplacant:
            autre = dictionnaire.par_forme.get(tuple(normaliser(remplacant).split()))
            if autre:
                description = autre
                nom = autre["nom"]
    else:
        transposition = description["transposition_defaut"]

    pupitre, indices = _chercher_pupitre(jetons, pris)
    for j in indices:
        pris[j] = "pupitre"

    cuivre_en_sib_suppose = False
    if cle_ecrite == "sol" and not explicite and nom in CUIVRES_CLE_SELON_TRANSPOSITION:
        # Un cuivre grave écrit en clé de sol (« Euph. T.C. ») est une partie en Si♭.
        transposition = "sib"
        cuivre_en_sib_suppose = True
    if cle_ecrite:
        cle = cle_ecrite
    elif nom in CUIVRES_CLE_SELON_TRANSPOSITION and explicite and transposition in ("sib", "mib"):
        cle = "sol"
    elif nom in CUIVRES_CLE_SELON_TRANSPOSITION and explicite and transposition == "ut":
        cle = "fa"
    else:
        cle = description["cle_defaut"]

    reste = [mot for j in range(len(jetons)) if not pris[j] for mot in jetons[j].split(LIEN_SAXOPHONE)]

    # Confiance : 1 pour une étiquette entièrement expliquée, moins pour chaque doute.
    confiance = 1.0
    if approche:
        confiance *= 0.85
    if decolle:
        confiance *= 0.9
    if bemol_perdu:
        confiance *= 0.7
    if cuivre_en_sib_suppose:
        confiance *= 0.9
    if not explicite and _tonalite_fixe(nom, jetons):
        confiance *= 0.95
    elif not explicite and description["transposition_defaut"] not in ("", "ut"):
        # Instrument transpositeur sans transposition écrite : la valeur par défaut est une supposition.
        confiance *= 0.8
    elif not explicite and not cuivre_en_sib_suppose:
        confiance *= 0.95
    inexpliques = [m for m in reste if m not in MOTS_NEUTRES and not m.isdigit()]
    confiance *= 0.93 ** len(inexpliques)
    chiffres_perdus = [m for m in reste if m.isdigit()]
    confiance *= 0.85 ** len(chiffres_perdus)
    if autres:
        # Deux instruments différents dans la même étiquette (« Glockenspiel / Xylophone ») : on
        # garde le premier, mais c'est moins sûr.
        confiance *= 0.8
    return {
        "instrument": nom,
        "transposition": transposition,
        "pupitre": pupitre,
        "cle": cle,
        "confiance": round(max(0.0, min(1.0, confiance)), 3),
        "reste": " ".join(reste),
        "approche": bool(approche or decolle),
        "tonalite_ecrite": explicite,
    }


def normaliser_pupitre(pupitre):
    """« 1+2 », « 1/2 », « 1 et 2 », « I & II » -> « 1 & 2 » ; « Solo » -> « solo » ; « » -> « »."""
    if not pupitre:
        return ""
    jetons = jetons_etiquette(str(pupitre))
    pris = [None] * len(jetons)
    valeur, _ = _chercher_pupitre(jetons, pris)
    return valeur or normaliser(pupitre)
