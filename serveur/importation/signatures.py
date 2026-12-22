"""
Le vrai type d'un fichier, d'après ses premiers octets : ni son nom, ni le type annoncé par le serveur ou
le navigateur ne le disent. Utilisé pour les fichiers venus d'Internet (connecteur Claude).
"""
from pathlib import PurePath

OCTETS_A_LIRE = 1024  # un PDF peut commencer par quelques octets avant « %PDF- »
MARQUES_HEIC = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}
# Extensions admises pour chaque type ; la première est celle qu'on écrit quand le nom n'en a pas de bonne.
EXTENSIONS = {"pdf": (".pdf",), "jpeg": (".jpg", ".jpeg"), "png": (".png",), "heic": (".heic", ".heif")}


def reconnaitre(debut):
    """« pdf », « jpeg », « png », « heic », ou None : les premiers octets du fichier (OCTETS_A_LIRE)."""
    debut = bytes(debut[:OCTETS_A_LIRE])
    if debut.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if debut.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if debut[4:8] == b"ftyp" and debut[8:12] in MARQUES_HEIC:
        return "heic"
    if b"%PDF-" in debut:
        return "pdf"
    return None


def est_une_page_web(debut):
    texte = bytes(debut[:OCTETS_A_LIRE]).lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return texte.startswith((b"<!doctype html", b"<html", b"<head", b"<?xml")) or b"<html" in texte


def avec_la_bonne_extension(nom, genre):
    """« SAX ALTO 1 » -> « SAX ALTO 1.pdf » ; « scan.pdf » qui est une photo -> « scan.jpg »."""
    toutes = {extension for extensions in EXTENSIONS.values() for extension in extensions}
    suffixe = PurePath(nom).suffix
    if suffixe.lower() in EXTENSIONS[genre]:
        return nom
    racine = nom[: -len(suffixe)] if suffixe.lower() in toutes else nom
    return racine.rstrip(". ") + EXTENSIONS[genre][0]
