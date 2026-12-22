"""
Les textes reçus de l'extérieur (JSON de Claude ou d'un navigateur) : lisibles, et réécrivables partout.

Un texte coupé au milieu d'un emoji arrive en JSON avec un demi-caractère (« \\ud83c », catégorie Unicode
Cs). Python le lit, une colonne JSON de la base le garde, mais aucune page ne peut plus l'écrire en UTF-8 :
gardé dans la proposition d'un seul import, il rendrait toute la page Import inaccessible. Il ne veut rien
dire : on le retire à l'entrée.
"""
import json


def sans_demi_caracteres(valeur):
    """La même valeur (texte, liste, dictionnaire...) sans demi-caractères ; tout le reste est inchangé."""
    if isinstance(valeur, str):
        try:
            valeur.encode("utf-8")
        except UnicodeEncodeError:
            return valeur.encode("utf-8", "ignore").decode("utf-8")
        return valeur
    if isinstance(valeur, dict):
        return {sans_demi_caracteres(cle): sans_demi_caracteres(contenu) for cle, contenu in valeur.items()}
    if isinstance(valeur, list):
        return [sans_demi_caracteres(contenu) for contenu in valeur]
    return valeur


def lire_json(texte):
    """
    Le contenu d'un JSON reçu, sans demi-caractères. Lève ValueError s'il est illisible, y compris un JSON
    imbriqué à l'excès (json.loads lève alors RecursionError, qui n'en est pas une).
    """
    try:
        return sans_demi_caracteres(json.loads(texte))
    except RecursionError:
        raise ValueError("JSON trop imbriqué.") from None
