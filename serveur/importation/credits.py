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

_INSTITUTION = (
    r"(?:harmonie|orchestr|fanfare|batterie|musique|big\s+band|brass|ensemble|chorale|ch[œo]e?ur|festival|concours|ville"
    r"|commune|mairie|r[ée]gion|d[ée]partement|minist[èe]re|[ée]tat|soci[ée]t[ée]|association|f[ée]d[ée]ration"
    r"|conf[ée]d[ée]ration|union|conservatoire|[ée]cole)"
)
_RE_MENTION_LEGALE = re.compile(
    r"©|\(c\)\s*(?:copyright\s*)?\d{4}|\bcopyright\b|\border\s+(?:date|number|no)\b"
    # « Licence to Dream » est un titre : il faut une tournure de contrat.
    r"|\blicen[cs]ed\s+(?:to|for|by|exclusively)\b|\bexclusively\s+licen[cs]ed\b|\blicen[cs]e\s+(?:key|number|n[°ºo]|:)"
    r"|\b(?:under|sous|without(?:\s+an?)?|with(?:out)?\s+this)\s+licen[cs]e\b"
    r"|\brights?\s+(?:reserved|secured)\b|\b(?:used\s+)?by\s+(?:kind\s+)?permission\b|\bauthori[sz]ed\s+edition\b"
    r"|\bphotocop(?:y|ies|ying|ier)\b|\bfotocopi|\bkopieren\b"
    # « Tout droit devant » est un titre.
    r"|\btous\s+droits\s+(?:r[ée]serv|de\s|d['’]|pour\s)"
    r"|\btout\s+droit\s+(?:de\s+(?:reproduction|copie|diffusion|traduction|repr[ée]sentation|location)"
    r"|d['’]\s?(?:ex[ée]cution|arrangement|adaptation|auteur|enregistrement))"
    r"|\bdroits?\s+(?:réservés?|de\s+reproduction|d['’]ex[ée]cution)\b"
    r"|\bpropri[ée]t[ée]\s+(?:de|exclusive|intellectuelle)\b|\bpropriet[àa]\b"
    r"|\bdiritti\s+riservati\b|\bderechos\s+reservados\b|\brechte\s+vorbehalten\b"
    r"|\bpartition\s+achet[ée]e\b|\bautorisation\s+pour\b|\bn[°ºo]\s*de\s+commande\b"
    r"|\bcommission(?:n[ée]e?|ed|ata|ato)\s+(?:by|par|da|dal|dalla|dall['’]|for|pour|per)\b"
    # « La commande de la reine » aussi : une œuvre est commandée par une formation, une ville…
    rf"|\bcommand[ée]e?\s+(?:par|de|du)\b.{{0,40}}\b{_INSTITUTION}|\bauftragswerk\b"
    r"|\bin\s+occasione\s+de|\b[àa]\s+l['’]occasion\s+d|\bon\s+the\s+occasion\s+of\b"
    r"|\bwww\.|https?://|\bprinted\s+in\b|\bimprim[ée]\s+en\b|\ball\s+rights\b",
    re.IGNORECASE,
)
# Chaque vendeur a sa formule, dans sa langue : plutôt que de les énumérer, deux idées dans la même ligne
# (copier + interdit), un exemplaire accordé à quelqu'un, ou un numéro de commande. Texte normalisé.
_COPIER = (
    r"(?:(?:photo|foto)?(?:cop(?:y|ies|ied|ying|ie|ier|iee?s?|ia|ie|iar|iare|iato)|kopi\w+)|re?produ[cktz]\w+|riprodu\w+"
    r"|vervielf\w+|distribu\w+|diffu\w+|weitergabe|nachdruck|duplica\w+)"
)
_INTERDIT = (
    r"(?:interdit\w*|prohib\w+|proibi\w+|vietat\w+|verboten|untersagt|forbidden|not\s+(?:permitted|allowed)|illegal\w*"
    r"|unlawful\w*|illicit\w*|illecit\w*|ilegal\w*|strafbar)"
)
_RE_LICENCE = re.compile(
    rf"\b{_COPIER}\b.*\b{_INTERDIT}\b|\b{_INTERDIT}\b.*\b{_COPIER}\b"
    rf"|\b(?:do\s+not|don\s+t|ne\s+pas|nicht|non|no)\s+{_COPIER}\b"
    r"|\blizenziert\b|\blizenz(?:nehmer|nummer|schlussel)\b|\bin\s+licenza\b|\blicenciad[ao]\s+(?:a|para)\b"
    r"|\b(?:exemplaire|exemplar|copie|kopie|copy|copia|esemplare|ejemplar|partition|spartito|partitura)\s+(?:de\s+musique\s+)?"
    r"(?:personn?el(?:le)?|personale|personal|persoonlijk|nominati\w+|autoris\w+|autoriz\w+|licen[cs]\w+|reserv\w+)\b"
    r"|\b(?:un)?authori[sz]ed\s+(?:for|to|cop\w+)\b|\bautoris[ée]e?\s+pour\b"
    r"|\b(?:order|commande|bestellung|bestellnummer|ordine|pedido|purchase|invoice|facture|rechnung|fattura|factura)"
    r"\s+(?:n|no|nr|num|numero|number|nummer)?\s*\d{4,}\b"
    # « Edición exclusiva para el Orfeón del Pinar », « Exklusive Ausgabe für… » : le nom de l'acheteur suit.
    r"|\b(?:edition|edicion|edicio|edizione|edicao|ausgabe)\s+(?:\w+\s+)?(?:exclusiv|esclusiv|exklusiv)\w*\b"
    r"|\b(?:exclusiv|esclusiv|exklusiv)\w*\s+(?:edition|edicion|edicio|edizione|edicao|ausgabe)\b"
    r"|\balle\s+rechte\s+(?:vorbehalten|bei|liegen|reserviert)\b|\btutti\s+i\s+diritti\b|\btodos\s+los\s+derechos\b|\beigentum\s+(?:des|der|und)\s+verl\w+",
)


def est_mention_legale(texte):
    """Licence, copyright, commande d'œuvre, photocopies interdites… : jamais un titre ni un nom."""
    return bool(_RE_MENTION_LEGALE.search(texte or "") or _RE_LICENCE.search(normaliser(texte)))


# ---------------------------------------------------------------------------------------------
# Rôles
# ---------------------------------------------------------------------------------------------

_MUSIQUE = r"(?:(?:original\s+)?music|musi(?:que|ca)|música|musik)(?:\s+originale?)?"
_PAROLES = r"(?:words|lyrics?|paroles?|text[eo]?|test[oi]|letras?|worte)"
_ET = r"\s*(?:\band\b|&|\bet\b|\be\b|\by\b|\bund\b|\+|/|,)\s*"
# « by », « par », « : »… Avec « de », « di » ou « da » seuls, « Musique de nuit » est un titre : il faut un
# nom à la suite (capitale), et la ligne reste « douteuse ».
_PAR = (r"(?:\s*\b(?:composed|written|compos[ée]e?|[ée]crite?s?)\b)?"
        r"\s*(?P<{0}>by(?=\W|[A-Z]|$)|\b(?:par|por|von)\b|:|\bd[aei]\b|\bd['’](?=\w))")
_ARRANGE = (
    r"(?:arr(?:angements?|ang[ée]e?s?|anged|angiert|angiamento|angiat[ao]|angeur|egl(?:os?|ad[ao]s?)|gm?ts?|g|t|\.|\b)"
    r"|bearb(?:eitung|eitet|\.|\b)|einrichtung|eingerichtet"
    r"|trans[ck]ription|transcribed|transcrit|transkribiert|transcr\.|trascri(?:zione|tt[ao])|transcripci[óo]n|riduzione"
    r"|orchestration|orchestrated|orchestriert|orchestrée?|orchestre(?=\s+par\b)|orchestrazione|orquestaci[óo]n|orch\."
    r"|adapta(?:tion|ted)|adaptaci[óo]n|adapted|adattamento|adapt\.|elaborazione"
    r"|harmonisation|harmoni[sz]ed|harmonis[ée]e?|harmonisierung|armonizzazione"
    r"|instrumentation|instrumentierung|instrumentiert|strumentazione|instrumentaci[óo]n)"
)
_COMPOSE = r"(?:compos(?:ed|[ée]e?)|komponiert|compuest[ao]|compost[ao])"
_DE_QUI = r"(?:by|par|por|von|d[aei])"

_ROLES = [
    ("compositeur_arrangeur", rf"(?:{_MUSIQUE}|{_COMPOSE}){_ET}{_ARRANGE}(?!\w)\s*(?:{_DE_QUI}\b|:)"),
    ("auteurs", rf"{_PAROLES}{_ET}{_MUSIQUE}{_PAR.format('p1')}"),
    ("auteurs", rf"{_MUSIQUE}{_ET}{_PAROLES}{_PAR.format('p2')}"),
    ("auteurs", r"written\s+by\b"),
    ("compositeur", rf"{_MUSIQUE}{_PAR.format('p3')}"),
    ("compositeur", rf"{_COMPOSE}\s+(?:by|par|por|von|da)\b|komposition\s+von\b"
                    r"|(?:compositeurs?|composer|compositore|compositor|komponist|[ck]omposition|composizione|composici[óo]n)\s*:"),
    ("parolier", rf"{_PAROLES}{_PAR.format('p4')}"),
    ("parolier", r"(?:paroliers?|auteurs?)\s*:"),
    # « arr. for band by Jean Duroc », « Arr. pour harmonie : Jean Duroc », « Arr. pour harmonie » (nom dessous).
    ("arrangeur", rf"{_ARRANGE}(?!\w)[\s.,]*(?:(?:for|pour|für|fur|per|para)\s+[^,;:]{{2,40}}?"
                  rf"(?:\s+(?={_DE_QUI}\b)|\s*(?=:)|\s*$))?\s*(?P<p5>\b{_DE_QUI}\b|:)?\s*[:.,]*"),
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
# Une ligne qui commence ainsi parle d'un rôle, même quand sa tournure n'est pas comprise : jamais un nom.
_RE_DEBUT_DE_ROLE = re.compile(
    rf"\W*(?:{_MUSIQUE}|{_PAROLES}|{_ARRANGE}|{_COMPOSE}|written|performed|recorded|compositeurs?|composer|komponist"
    r"|compositor[e]?|[ck]omposition)(?!\w)", re.IGNORECASE)
# Un rôle est au début de la ligne, ou après la fin d'un nom : un séparateur, ou un mot de rôle qui ne
# peut être que cela (« X arr. Y »). « La musique : un art » n'est pas un crédit.
_RE_FIN_DE_NOM = re.compile(r"(?:^|[/,;|(•·]|\s[-–—])\s*$")
_ROLES_PARTOUT = {"arrangeur", "interprete"}
_MOTS_FAIBLES = {"de", "di", "da", "d'", "d’"}
# Mots qui ne nomment pas l'œuvre d'origine (« from the motion picture »).
_ORIGINE_SANS_NOM = {
    "the", "a", "motion", "picture", "pictures", "movie", "film", "films", "musical", "album", "opera", "tv", "series",
    "television", "original", "soundtrack", "same", "name", "le", "la", "les", "l", "de", "du", "des", "d", "un", "une",
    "dem", "den", "der", "gleichnamigen", "dal", "omonimo",
}

_RE_PARTICULES = re.compile(
    r"(?:(?:van|von|vom|zu|zum|zur|der|den|de|del|della|di|da|dos|du|des|la|le|les|los|las|ten|ter|af|the)\s+"
    r"|(?:d|l|dell|dall)['’]\s?)+")


def _debute_par_un_nom(texte, particules=True):
    """Une capitale, ou une particule suivie d'une capitale (« van der Linden », « d'Arvor », « the Rowers »)."""
    texte = texte.lstrip(" .,:;'\"“«(|-–—")
    if particules:
        trouve = _RE_PARTICULES.match(texte)
        texte = texte[trouve.end():] if trouve else texte
    return bool(texte) and texte[0].isupper()


def _annonce_un_nom(role, mot, apres, texte):
    """Ce qui suit le mot de rôle (« by », « : », « de »…) a-t-il l'air d'un nom ? « Musique de nuit » : non."""
    if role not in ("compositeur", "parolier", "auteurs", "arrangeur") or not apres.strip(" .:"):
        return True
    if mot in _MOTS_FAIBLES:
        return _debute_par_un_nom(apres, particules=role == "arrangeur")
    if role == "arrangeur":
        return bool(mot) or _debute_par_un_nom(apres)  # « Arr by jean duroc », pas « Arrangement facile »
    # « Música por la noche » n'est pas un crédit ; une ligne écrite toute en minuscules peut l'être.
    return mot in ("", ":") or _debute_par_un_nom(apres) or texte == texte.lower()


def _peut_etre_un_titre(role, mot, nom):
    """
    « Musique de Nuit », « Selections from Harbour Story », « Music by Moonlight » : un crédit, ou un titre ?
    L'œuvre d'origine est nommée, ou le nom n'a qu'un mot : c'est à la taille de l'écriture de trancher.
    """
    if role == "origine":
        return any(m not in _ORIGINE_SANS_NOM for m in normaliser(nom).split())
    if role not in ("compositeur", "parolier", "auteurs"):
        return False
    particules = _RE_PARTICULES.match(nom.lower())
    return mot in _MOTS_FAIBLES or (mot == "by" and len(nom[particules.end() if particules else 0:].split()) == 1)


def lire_credit(texte):
    """
    Rôles écrits dans une ligne : {"avant": texte placé avant le premier rôle, "roles": [(rôle, nom)],
    "douteux": vrai si la ligne peut aussi être un titre}. None si la ligne n'annonce aucun rôle.
    Rôles : compositeur, parolier, auteurs (paroles et musique), arrangeur, compositeur_arrangeur, interprete,
    origine.
    """
    # « * Music by… » : un signe lu devant la ligne ; « Words € Music by… » : l'esperluette mal lue.
    texte = re.sub(r"^[^\w(]+(?=\w)", "", _RE_ESPERLUETTE_MAL_LUE.sub(" & ", " ".join((texte or "").split())))
    reperes = []
    for trouve in _RE_ROLES.finditer(texte):
        rang = next(k for k in range(len(_ROLES)) if trouve.group(f"r{k}") is not None)
        role = _ROLES[rang][0]
        avant, apres = texte[: trouve.start()], _RE_ANNEE_EN_TETE.sub("", texte[trouve.end():])
        if not _RE_FIN_DE_NOM.search(avant) and not reperes and role not in _ROLES_PARTOUT:
            continue
        mot = next((trouve.group(p) for p in ("p1", "p2", "p3", "p4", "p5") if trouve.group(p)), "").lower()
        if not _annonce_un_nom(role, mot, apres, texte):
            continue
        if not apres.strip(" .:") and not reperes and not _RE_FIN_DE_NOM.search(avant):
            continue  # « Le temps des arrangements »
        reperes.append((trouve.start(), trouve.end(), role, mot))
    if not reperes:
        return None
    roles = []
    for numero, (_debut, fin, role, _mot) in enumerate(reperes):
        suite = reperes[numero + 1][0] if numero + 1 < len(reperes) else len(texte)
        nom = _RE_ANNEE_EN_TETE.sub("", texte[fin:suite]).strip(" -–—/,;:|")
        roles.append((role, nom if role == "origine" else nettoyer_noms(nom)))
    return {
        "avant": texte[: reperes[0][0]].strip(" -–—/,;:|("),
        "roles": roles,
        "douteux": len(reperes) == 1 and _peut_etre_un_titre(roles[0][0], reperes[0][3], roles[0][1]),
    }


# ---------------------------------------------------------------------------------------------
# Noms
# ---------------------------------------------------------------------------------------------

_RE_DATES = re.compile(
    r"\(\s*(?:\*|n[ée]e?(?:\s+en)?|born|b\.|geb\.?|nat[oa](?:\s+nel)?)?\s*\d{4}\s*(?:[-–—/]\s*(?:†?\s*\d{4}|\?)?)?\s*\)"
    r"|(?<![\w.])\d{4}\s*[-–—]\s*\d{4}(?![\w.])",
    re.IGNORECASE,
)
# « arr. (2004) Jean Duroc » : l'année de l'arrangement, avant le nom.
_RE_ANNEE_EN_TETE = re.compile(r"^[\s.,:;–-]*(?:\(\s*\d{4}\s*\)|\d{4}(?=\s+[^\W\d]))[\s.,:;–-]*")
_RE_ENTRE_NOMS = re.compile(r"\s+(?:[-–—]|et|and|und)\s+|\s*[/&;]\s*", re.IGNORECASE)
_RE_ESPERLUETTE_MAL_LUE = re.compile(r"(?<=[^\W\d_])\s*€\s*(?=[^\W\d_])")  # « Rose Lenoir € Jean Duroc »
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
    texte = " ".join(_RE_DATES.sub(" ", _RE_ESPERLUETTE_MAL_LUE.sub(" & ", texte or "")).split())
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
    "voix", "voice", "part", "partie", "parts", "page", "no", "nr", "op", "opus", "couplet", "refrain",
    "intro", "introduction", "pont", "coda", "outro", "verse", "chorus", "bridge", "solo", "soli", "tutti", "fin",
    "fine", "suite", "stimme", "score", "conducteur", "vol", "volume", "grade", "niveau",
}
# « Page / Lamarre » : deux noms. « Solo / Tutti » n'en est pas.
_RE_DEUX_NOMS = re.compile(r"^\w+\s*(?:[/&,]|\bet\b|\band\b)\s*([^\W\d_]\w+)")
_RE_RENVOI = re.compile(r"\b(?:al|dal|da)\s+(?:coda|capo|segno|fine)\b|^\W*d\.?\s?[cs]\.?\s*(?:$|al\b)", re.IGNORECASE)


def _est_sans_auteur(mot):
    """« trad. », « traditionnelle », « anonyme » : ce qu'on écrit à la place d'un compositeur."""
    return mot == "trad" or mot.startswith(("tradi", "anonym"))


def ressemble_a_un_nom(texte):
    """
    Un texte aligné à droite qui peut être un nom : des lettres (sans compter les dates), une capitale après
    les particules ; ni un numéro de voix ou de page, ni une ligne de crédit.
    """
    texte = " ".join(_RE_DATES.sub(" ", texte or "").split())
    lettres = sum(c.isalpha() for c in texte)
    mots = normaliser(texte).split()
    if lettres < 3 or lettres < 0.6 * len(texte.replace(" ", "")) or not mots:
        return False
    if any(_est_sans_auteur(m) for m in mots):
        return True
    if _RE_DEBUT_DE_ROLE.match(texte) or _RE_RENVOI.search(texte):
        return False
    if mots[0] in ("p", "n") and (len(mots) == 1 or mots[1][0].isdigit()):
        return False  # « p. 3 », « n° 4 » ; « P. Marchal » est un nom
    premier = re.match(r"\W*(\w*)", texte).group(1).lower()  # avec ses accents : « Pärt » n'est pas « part »
    if premier in _PAS_UN_NOM:
        second = _RE_DEUX_NOMS.match(texte)
        return bool(second) and second.group(1)[0].isupper() and second.group(1).lower() not in _PAS_UN_NOM
    return _debute_par_un_nom(texte)


# Formations : elles jouent ou arrangent, elles ne signent presque jamais.
_FORMATIONS = {"harmonie", "fanfare", "musikverein", "banda"}


def est_une_formation(texte):
    """« Harmonie de Valbrune »."""
    return bool(_FORMATIONS & set(normaliser(texte).split()[:1]))


def est_un_groupe(texte):
    """« Les Rameurs », « The Rowers » : un groupe, qui peut aussi bien jouer ou arranger que composer."""
    mots = normaliser(texte).split()
    return len(mots) > 1 and (mots[0] in ("la", "le", "les", "the", "los", "las") or est_une_formation(texte))


def noms_des_formations():
    """Noms des formations de la bibliothèque : leur tampon n'est ni un compositeur, ni un titre."""
    from bibliotheque.models import Ensemble

    return list(Ensemble.objets_actifs.values_list("nom", flat=True))


# Mots qu'une formation partage avec toutes les autres : ils ne la désignent pas.
_MOTS_DE_FORMATION = _FORMATIONS | {
    "orchestre", "orchestra", "orquesta", "orquestra", "orchester", "ensemble", "musique", "musica", "musical", "musicale",
    "societe", "sociedad", "societat", "association", "union", "amicale", "batterie", "brass", "band", "big", "jazz", "groupe",
    "group", "combo", "chorale", "choeur", "municipale", "municipal", "ville", "junior", "jeunes", "ecole", "conservatoire",
    "duo", "trio", "quatuor", "quartet", "quartette", "quintette", "quintet", "sextuor", "sextet", "septuor", "octuor", "octet",
}
_PETITS_MOTS = {"les", "the", "des", "los", "las", "del", "der", "die", "das", "von", "sur", "aux", "and", "und", "pour", "for"}


def est_une_formation_connue(texte, formations, tampon=False):
    """
    Le nom d'une de nos formations, même mal lu sur un tampon (« L'Echo du Valion » pour « L'Écho du Vallon »). C'est
    son nom entier qui la désigne : tous ses mots propres, dans l'ordre, sans mot étranger devant. Un nom de famille
    ou de lieu qu'elle partage (« Jean Duroc » et le « Big Band Duroc ») ne la désigne pas.
    « tampon » : là où l'on cherche un nom de personne, la même allure suffit (même premier mot propre, même petit
    mot de liaison, 70 % du nom), parce qu'un tampon à moitié lu ne doit pas devenir un compositeur.
    """
    lus = normaliser(texte).split()
    mots = [m for m in lus if len(m) >= 3 and m not in _PETITS_MOTS]
    communs = [m for m in mots if any(fuzz.ratio(m, commun) >= 85 for commun in _MOTS_DE_FORMATION)]
    for formation in formations:
        nom = [m for m in normaliser(formation).split() if len(m) >= 3 and m not in _PETITS_MOTS]
        propres = [m for m in nom if m not in _MOTS_DE_FORMATION]
        if sum(map(len, propres)) < 4:
            continue
        liaisons = set(normaliser(formation).split()) - set(nom)
        if tampon and len(propres) >= 2 and mots and fuzz.ratio(mots[0], propres[0]) >= 80 and liaisons & set(lus) \
                and fuzz.ratio(" ".join(lus), normaliser(formation)) >= 70:
            return True
        restants, etrangers = list(propres), 0
        for mot in mots:
            if restants and fuzz.ratio(mot, restants[0]) >= 80:
                restants.pop(0)
            elif restants and mot not in communs:
                etrangers += 1  # « Marche de l'Harmonie du Vallon » : un titre
        if restants or etrangers:
            continue
        # « Lise Marchal » et le « Duo Lise Marchal », « Vallon » et l'« Harmonie du Vallon » : une personne, un lieu.
        # Un prénom et un nom n'ont ni article ni « sainte ».
        nomme = len(propres) >= 2 and (len(lus) > len(mots) or mots[0] in ("saint", "sainte", "san", "santa", "sankt"))
        if communs or len(propres) == len(nom) or nomme:
            return True
    return False
