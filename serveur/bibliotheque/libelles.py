"""
Libellé automatique d'une partie (« Clarinette en Si♭ 1 », « Grille – Sol »).

Un libellé saisi à la main (Partie.libelle) prime toujours ; vide, on affiche celui-ci.
Fonction pure, partagée avec Kotlin et JavaScript : cas de test dans contrats/libelles.json.
"""

NOMS_TRANSPOSITION = {
    "ut": "Ut",
    "sib": "Si♭",
    "mib": "Mi♭",
    "fa": "Fa",
    "la": "La",
    "re": "Ré",
    "sol": "Sol",
    "reb": "Ré♭",
    "lab": "La♭",
    "mi": "Mi",
}

NOMS_CLE = {
    "sol": "clé de sol",
    "fa": "clé de fa",
    "ut3": "clé d'ut 3",
    "ut4": "clé d'ut 4",
}

NOMS_TYPE = {
    "partie": "Partie",
    "conducteur": "Conducteur",
    "grille": "Grille",
    "lead_sheet": "Lead sheet",
    "paroles": "Paroles",
    "tablature": "Tablature",
    "autre": "Autre",
}


def libelle_auto(partie, instrument=None):
    """
    partie : dict avec type, transposition, cle, pupitre, tonalite (comme les « donnees » §6.2) ;
    instrument : dict avec nom, transposition_defaut, cle_defaut, ou None.

    Règles :
    - partie d'instrument : « <instrument>[ en <transposition>][ <pupitre>][ (<clé>)] » ; la
      transposition est écrite si elle n'est ni vide ni « ut » ; la clé seulement si elle diffère
      de la clé habituelle de l'instrument ; sans instrument : « Partie ».
    - autres types : « <Type>[ <instrument en minuscules>] » ;
    - puis « – <tonalité> » si une tonalité est donnée.
    """
    type_partie = partie.get("type") or "partie"
    transposition = partie.get("transposition") or ""
    cle = partie.get("cle") or ""
    pupitre = (partie.get("pupitre") or "").strip()
    tonalite = (partie.get("tonalite") or "").strip()

    if type_partie == "partie":
        if instrument:
            morceaux = [instrument["nom"]]
            if transposition and transposition not in ("ut", "autre"):
                morceaux.append(f"en {NOMS_TRANSPOSITION.get(transposition, transposition)}")
            if pupitre:
                morceaux.append(pupitre)
            if cle and cle in NOMS_CLE and cle != (instrument.get("cle_defaut") or ""):
                morceaux.append(f"({NOMS_CLE[cle]})")
            texte = " ".join(morceaux)
        else:
            texte = " ".join(["Partie", pupitre]).strip()
    else:
        texte = NOMS_TYPE.get(type_partie, "Partie")
        if instrument:
            texte = f"{texte} {instrument['nom'].lower()}"
        if pupitre:
            texte = f"{texte} {pupitre}"
    if tonalite:
        texte = f"{texte} – {tonalite}"
    return texte
