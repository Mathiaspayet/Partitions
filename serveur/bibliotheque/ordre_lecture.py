"""
Ordre de lecture d'une partie (architecture §5.3) : reprises, D.S., D.C.

On le saisit sous la forme « 1-3, 1-2, 4 » (numéros de pages à partir de 1) ; il est rangé dans
Partie.ordre_lecture sous la forme d'une liste d'index à partir de 0 : [0, 1, 2, 0, 1, 3].
Mêmes règles en Kotlin (noyau) et en JavaScript : cas de test dans contrats/ordre_lecture.json.

Syntaxe acceptée : des éléments séparés par des virgules, des points-virgules ou des espaces ;
chaque élément est un numéro de page (« 4 ») ou une plage croissante (« 1-3 », tirets « - », « – »
ou « — », espaces permises autour). Texte vide : ordre naturel (None).
"""
import re

NOMBRE_MAX_POSITIONS = 1000

_ELEMENT = re.compile(r"^(\d+)(?:\s*[-–—]\s*(\d+))?$")


class ErreurOrdreLecture(ValueError):
    """Ordre de lecture mal écrit. « code » : syntaxe, page_hors_limites, plage_inversee, trop_long."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _elements(texte):
    # Les espaces autour d'un tiret font partie de la plage : « 1 - 3 » = « 1-3 ».
    compact = re.sub(r"\s*([-–—])\s*", r"\1", texte.strip())
    return [element for element in re.split(r"[\s,;]+", compact) if element]


def lire(texte, nb_pages):
    """
    « 1-3, 1-2, 4 » -> [0, 1, 2, 0, 1, 3] pour une partie de nb_pages pages.
    Texte vide ou None -> None (ordre naturel). Lève ErreurOrdreLecture sinon.
    """
    if texte is None or not str(texte).strip():
        return None
    positions = []
    for element in _elements(str(texte)):
        correspondance = _ELEMENT.match(element)
        if not correspondance:
            raise ErreurOrdreLecture(
                "syntaxe",
                f"« {element} » n'est pas compris. Écrivez des numéros de pages et des plages, "
                "par exemple « 1-3, 1-2, 4 ».",
            )
        debut = int(correspondance.group(1))
        fin = int(correspondance.group(2)) if correspondance.group(2) else debut
        if fin < debut:
            raise ErreurOrdreLecture(
                "plage_inversee", f"La plage « {element} » va à l'envers : écrivez « {fin}-{debut} »."
            )
        for numero in (debut, fin):
            if not 1 <= numero <= nb_pages:
                raise ErreurOrdreLecture(
                    "page_hors_limites",
                    f"La page {numero} n'existe pas : cette partie a {nb_pages} page{'s' if nb_pages > 1 else ''}.",
                )
        if len(positions) + (fin - debut + 1) > NOMBRE_MAX_POSITIONS:
            raise ErreurOrdreLecture(
                "trop_long", f"L'ordre de lecture dépasse {NOMBRE_MAX_POSITIONS} pages : raccourcissez-le."
            )
        positions.extend(range(debut - 1, fin))
    return positions


def ecrire(positions):
    """[0, 1, 2, 0, 1, 3] -> « 1-3, 1-2, 4 » ; None ou [] -> « »."""
    if not positions:
        return ""
    morceaux = []
    debut = precedent = positions[0]
    for index in list(positions[1:]) + [None]:
        if index is not None and index == precedent + 1:
            precedent = index
            continue
        morceaux.append(f"{debut + 1}-{precedent + 1}" if precedent != debut else f"{debut + 1}")
        if index is not None:
            debut = precedent = index
    return ", ".join(morceaux)


def positions(ordre_lecture, nb_pages):
    """La liste des pages à lire : l'ordre de lecture, ou toutes les pages dans l'ordre."""
    if ordre_lecture:
        return list(ordre_lecture)
    return list(range(nb_pages))
