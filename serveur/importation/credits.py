"""
Lecture des lignes de crédit d'un en-tête (architecture §5.6.2) : qui a composé, écrit, arrangé.

    lire_credit("Music by Ada Fontaine, arranged by Jean Duroc")
    -> {"avant": "", "roles": [("compositeur", "Ada Fontaine"), ("arrangeur", "Jean Duroc")], "douteux": False}

Les rôles sont annoncés par des mots connus (« Music by », « Paroles : », « Arrgt »…), en français,
anglais, allemand, italien et espagnol. Rien n'est deviné : une ligne sans mot de rôle renvoie None, un
rôle dont le nom est à la ligne suivante est rendu avec un nom vide.

est_mention_legale reconnaît ce qui n'est jamais un titre ni un nom : licence, copyright, texte de
commande d'une œuvre, interdiction de photocopier.
"""
import re

from rapidfuzz import fuzz

from bibliotheque.normalisation import normaliser

# ---------------------------------------------------------------------------------------------
# Mentions légales et commerciales
# ---------------------------------------------------------------------------------------------

_RE_MENTION_LEGALE = re.compile(
    r"©|\(c\)\s*(?:copyright\s*)?\d{4}|\bcopyright\b|\border\s+(?:date|number|no)\b"
    # « Licence to Dream » est un titre : il faut une tournure de contrat.
    r"|\blicen[cs]ed\s+(?:to|for|by|exclusively)\b|\bexclusively\s+licen[cs]ed\b|\blicen[cs]e\s+(?:key|number|n[°ºo]|:)"
    r"|\b(?:under|sous|without\s+an?|with(?:out)?\s+this)\s+licen[cs]e\b"
    r"|\brights?\s+(?:reserved|secured)\b|\b(?:used\s+)?by\s+(?:kind\s+)?permission\b|\bauthori[sz]ed\s+edition\b"
    r"|\bis\s+illegal\b|\bdo\s+not\s+(?:copy|photocopy)\b|\bphotocop(?:y|ies|ying|ier)\b|\bfotocopi|\bkopieren\b"
    r"|\btous\s+droits\b|\btout\s+droit\s+d|\bdroits?\s+(?:réservés?|de\s+reproduction|d['’]ex[ée]cution)\b"
    r"|\breproduction\s+interdite\b|\bpropri[ée]t[ée]\s+(?:de|exclusive|intellectuelle)\b|\bpropriet[àa]\b"
    r"|\bdiritti\s+riservati\b|\bderechos\s+reservados\b|\brechte\s+vorbehalten\b"
    r"|\bpartition\s+achet[ée]e\b|\bautorisation\s+pour\b|\bn[°ºo]\s*de\s+commande\b"
    r"|\bcommission(?:n[ée]e?|ed|ata|ato)\s+(?:by|par|da|dal|dalla|dall['’]|for|pour|per)\b"
    r"|\bcommand[ée]e?\s+(?:par|de\s+l['’]|de\s+la|du)\b|\bauftragswerk\b"
    r"|\bin\s+occasione\s+de|\b[àa]\s+l['’]occasion\s+d|\bon\s+the\s+occasion\s+of\b"
    r"|\bwww\.|https?://|\bprinted\s+in\b|\bimprim[ée]\s+en\b|\ball\s+rights\b",
    re.IGNORECASE,
)


def est_mention_legale(texte):
    """Licence, copyright, commande d'œuvre, photocopies interdites… : jamais un titre ni un nom."""
    return bool(_RE_MENTION_LEGALE.search(texte or ""))


# ---------------------------------------------------------------------------------------------
# Rôles
# ---------------------------------------------------------------------------------------------

_MUSIQUE = r"(?:(?:original\s+)?music|musique|musica|música|musik)"
_PAROLES = r"(?:words|lyrics?|paroles?|text[eo]?|testo|letra|worte)"
_ET = r"\s*(?:\band\b|&|\bet\b|\be\b|\by\b|\bund\b|\+|/|,)\s*"
# « by », « par », « : »… Avec « de » ou « di » seuls, « Musique de nuit » est un titre : il faut un nom
# à la suite (capitale), et la ligne reste « douteuse ».
_PAR = r"(?:\s*\b(?:composed|written|compos[ée]e?|[ée]crite?s?)\b)?\s*(?P<{0}>by(?=\W|[A-Z]|$)|\bpar\b|\bvon\b|:|\bd[ei]\b)"
_ARRANGE = (
    r"(?:arr(?:angements?|ang[ée]e?s?|anged|angiert|angiamento|angeur|gm?ts?|g|t|\.|\b)"
    r"|bearb(?:eitung|eitet|\.|\b)|transcription|transcribed|transcrit|transcr\.|orchestration|orchestrated"
    r"|orchestr[ée]e?|orch\.|adaptation|adapted|adapt\.|harmonisation|harmonis[ée]e?|instrumentation)"
)

_ROLES = [
    ("auteurs", rf"{_PAROLES}{_ET}{_MUSIQUE}{_PAR.format('p1')}"),
    ("auteurs", rf"{_MUSIQUE}{_ET}{_PAROLES}{_PAR.format('p2')}"),
    ("auteurs", r"written\s+by\b"),
    ("compositeur", rf"{_MUSIQUE}{_PAR.format('p3')}"),
    ("compositeur", r"compos(?:ed|[ée]e?)\s+(?:by|par)\b|(?:compositeurs?|composer|compositore|compositor|komponist)\s*:"),
    ("parolier", rf"{_PAROLES}{_PAR.format('p4')}"),
    ("parolier", r"(?:paroliers?|auteurs?)\s*:"),
    ("arrangeur", rf"{_ARRANGE}(?!\w)\s*(?:(?:for|pour|für|per|para)\s+[^,;:]{{2,40}}?\s+(?=(?:by|par|von|di|de)\b))?"
                  r"\s*(?:by\b|par\b|von\b|di\b|de\b)?\s*[:.]?"),
    ("interprete", r"(?:as\s+)?(?:performed|recorded|sung|made\s+famous|populari[sz]ed)\s+by\b"
                   r"|(?:interpr[ée]t[ée]e?|chant[ée]e?|popularis[ée]e?)\s+par\b"),
    ("origine", r"main\s+themes?\s+(?:from|of)\b|th[èe]me\s+principal\s+(?:de|du)\b"
                r"|(?:introduction|excerpts?|selections?)\s+from\b"
                r"|from\s+(?=(?:the\s+)?(?:motion\s+picture|movie|film|musical|album|opera|symphonic|tv\b))"
                r"|extraits?\s+(?:de|du|des)\b|tir[ée]e?s?\s+(?:de|du)\b|musique\s+du\s+(?=film)|bande\s+originale\s+(?:de|du)\b"
                r"|aus\s+dem\s+(?=film|musical)|dal\s+(?=film)"),
]
_RE_ROLES = re.compile(
    r"(?<!\w)(?:" + "|".join(f"(?P<r{rang}>{motif})" for rang, (_role, motif) in enumerate(_ROLES)) + r")",
    re.IGNORECASE,
)
# Un rôle est au début de la ligne, ou après la fin d'un nom : un séparateur, ou un mot de rôle qui ne
# peut être que cela (« X arr. Y »). « La musique : un art » n'est pas un crédit.
_RE_FIN_DE_NOM = re.compile(r"(?:^|[/,;|(•·]|\s[-–—])\s*$")
_ROLES_PARTOUT = {"arrangeur", "interprete"}


def _debute_par_un_nom(texte):
    texte = texte.lstrip(" .:'\"“«(|")
    return bool(texte) and texte[0].isupper()


def lire_credit(texte):
    """
    Rôles écrits dans une ligne : {"avant": texte placé avant le premier rôle, "roles": [(rôle, nom)],
    "douteux": vrai si la ligne peut aussi être un titre}. None si la ligne n'annonce aucun rôle.
    Rôles : compositeur, parolier, auteurs (paroles et musique), arrangeur, interprete, origine.
    """
    texte = " ".join((texte or "").split())
    reperes = []
    for trouve in _RE_ROLES.finditer(texte):
        rang = next(k for k in range(len(_ROLES)) if trouve.group(f"r{k}") is not None)
        role = _ROLES[rang][0]
        avant, apres = texte[: trouve.start()], texte[trouve.end():]
        if not _RE_FIN_DE_NOM.search(avant) and not reperes and role not in _ROLES_PARTOUT:
            continue
        mot = next((trouve.group(p) for p in ("p1", "p2", "p3", "p4") if trouve.group(p)), "")
        faible = mot.lower() in ("de", "di")
        if faible and not _debute_par_un_nom(apres):
            continue  # « Musique de nuit »
        if role == "arrangeur" and apres and not _debute_par_un_nom(apres):
            continue
        if not apres.strip(" .:") and not reperes and not _RE_FIN_DE_NOM.search(avant):
            continue  # « Le temps des arrangements »
        reperes.append((trouve.start(), trouve.end(), role, faible))
    if not reperes:
        return None
    roles = []
    for numero, (_debut, fin, role, _faible) in enumerate(reperes):
        suite = reperes[numero + 1][0] if numero + 1 < len(reperes) else len(texte)
        nom = texte[fin:suite].strip(" -–—/,;:|")
        roles.append((role, nom if role == "origine" else nettoyer_noms(nom)))
    return {
        "avant": texte[: reperes[0][0]].strip(" -–—/,;:|("),
        "roles": roles,
        "douteux": len(reperes) == 1 and reperes[0][3],
    }


# ---------------------------------------------------------------------------------------------
# Noms
# ---------------------------------------------------------------------------------------------

_RE_DATES = re.compile(
    r"\(\s*(?:\*|n[ée]e?(?:\s+en)?|born|b\.|geb\.?|nat[oa](?:\s+nel)?)?\s*\d{4}\s*(?:[-–—/]\s*(?:†?\s*\d{4}|\?)?)?\s*\)"
    r"|(?<![\w.])\d{4}\s*[-–—]\s*\d{4}(?![\w.])",
    re.IGNORECASE,
)
_RE_ENTRE_NOMS = re.compile(r"\s+(?:[-–—]|et|and|und)\s+|\s*[/&;]\s*", re.IGNORECASE)
_ABREVIATIONS_FINALES = {"jr", "sr", "st"}
# Mots d'un vocabulaire fermé, écrits à la place d'un compositeur : corrigés quand une lettre manque ou
# a changé de place (« Tradtiionnel »). Aucun nom de personne n'est jamais corrigé.
_SANS_AUTEUR = ("traditionnel", "traditional", "tradizionale", "tradicional", "traditionell", "anonyme", "anonymous")


def _corriger_sans_auteur(texte):
    mots = texte.split(" ")
    premier = normaliser(mots[0])
    if len(premier) >= 7 and premier not in _SANS_AUTEUR:
        proches = [m for m in _SANS_AUTEUR if fuzz.ratio(premier, m) >= 90 and len(m) == len(premier)]
        if proches and sorted(proches[0]) == sorted(premier):
            mots[0] = proches[0].upper() if mots[0].isupper() else \
                proches[0].capitalize() if mots[0][:1].isupper() else proches[0]
    return " ".join(mots)


def nettoyer_noms(texte):
    """
    Un ou plusieurs noms de personnes, sans dates ni ponctuation de bord. Plusieurs noms complets sont
    séparés par des virgules (« Léo Marchal - Jean Duroc/ » -> « Léo Marchal, Jean Duroc ») ; des noms de
    famille seuls ou un nom de groupe sont gardés comme ils sont écrits (« Marchal et Duroc »).
    """
    texte = " ".join(_RE_DATES.sub(" ", texte or "").split())
    texte = texte.strip(" \t|/,;:·•*_-–—\"“”()")
    dernier = re.search(r"(\w+)\.$", texte)
    if dernier and len(dernier.group(1)) > 1 and dernier.group(1).lower() not in _ABREVIATIONS_FINALES:
        texte = texte[:-1]
    texte = texte.lstrip(". ")
    if not texte:
        return ""
    morceaux = [m.strip(" ,") for m in _RE_ENTRE_NOMS.split(texte)]
    if len(morceaux) > 1 and all(len(m.split()) >= 2 and m[0].isupper() for m in morceaux if m) and all(morceaux):
        texte = ", ".join(morceaux)
    return _corriger_sans_auteur(texte)


# Mots qui, à droite d'un en-tête, ne sont pas un nom : numéro de voix, de page, section, reprise.
_PAS_UN_NOM = {
    "voix", "voice", "part", "partie", "parts", "page", "p", "n", "no", "nr", "op", "opus", "couplet", "refrain",
    "intro", "introduction", "pont", "coda", "outro", "verse", "chorus", "bridge", "solo", "soli", "tutti", "fin",
    "fine", "suite", "stimme", "score", "conducteur", "vol", "volume", "grade", "niveau",
}


def ressemble_a_un_nom(texte):
    """Un texte aligné à droite qui peut être un nom : des lettres, une capitale, pas un numéro de voix ou de page."""
    texte = (texte or "").strip()
    lettres = sum(c.isalpha() for c in texte)
    if lettres < 3 or lettres < 0.6 * len(texte.replace(" ", "")):
        return False
    mots = normaliser(texte).split()
    if not mots or mots[0] in _PAS_UN_NOM:
        return False
    return _debute_par_un_nom(texte)


def est_un_groupe(texte):
    """« Les Rameurs », « The Rowers » : un groupe, qui peut aussi bien jouer ou arranger que composer."""
    mots = normaliser(texte).split()
    return len(mots) > 1 and mots[0] in ("la", "le", "les", "the", "los", "las")
