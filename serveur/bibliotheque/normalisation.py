"""
Normalisation des textes (recherche, synonymes d'instruments, titre de tri).

Règles et cas de test partagés avec Kotlin et JavaScript : contrats/normalisation.json.

normaliser(« Clarinette en Si♭ 1 ») -> « clarinette en sib 1 »
titre_tri(« Le Beau Danube bleu, op. 314 ») -> « beau danube bleu op 000314 »
"""
import re
import unicodedata

# Lettres que la décomposition Unicode ne sépare pas de leur accent.
REMPLACEMENTS = {
    "♭": "b",
    "♯": "#",
    "♮": "",
    "œ": "oe",
    "Œ": "oe",
    "æ": "ae",
    "Æ": "ae",
    "ß": "ss",
    "ø": "o",
    "Ø": "o",
    "ł": "l",
    "Ł": "l",
    "đ": "d",
    "Đ": "d",
    "ı": "i",
}

# Articles retirés en tête du titre de tri (après normalisation).
ARTICLES = (
    "le", "la", "les", "l", "un", "une", "des",
    "the", "a", "an",
    "der", "die", "das", "ein", "eine",
    "il", "lo", "gli", "uno", "una",
    "el", "los", "las",
)

LONGUEUR_NOMBRES = 6  # « 9 » -> « 000009 » : le titre de tri range « n° 9 » avant « n° 10 »

_NOMBRE = re.compile(r"\d+")


def normaliser(texte):
    """
    Minuscules, sans accents, ponctuation remplacée par une espace, espaces réduites.
    Seuls restent les lettres a-z, les chiffres et « # » (dièse). None -> « ».
    """
    if not texte:
        return ""
    texte = "".join(REMPLACEMENTS.get(caractere, caractere) for caractere in str(texte))
    texte = unicodedata.normalize("NFKD", texte)
    texte = "".join(caractere for caractere in texte if not unicodedata.combining(caractere))
    texte = texte.lower()
    # Une lettre qui n'est pas a-z après décomposition (grec, cyrillique...) est gardée telle quelle.
    morceaux = []
    for caractere in texte:
        if ("a" <= caractere <= "z") or ("0" <= caractere <= "9") or caractere == "#":
            morceaux.append(caractere)
        elif caractere.isalpha():
            morceaux.append(caractere)
        else:
            morceaux.append(" ")
    return " ".join("".join(morceaux).split())


def titre_tri(titre):
    """
    Clé de tri d'un titre : normalisé, sans article en tête (s'il reste un mot après),
    nombres complétés par des zéros à 6 chiffres.
    """
    mots = normaliser(titre).split()
    if len(mots) > 1 and mots[0] in ARTICLES:
        mots = mots[1:]
    texte = " ".join(mots)
    return _NOMBRE.sub(lambda m: m.group(0).zfill(LONGUEUR_NOMBRES), texte)
