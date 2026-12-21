"""Formatage JSON lisible : un objet court tient sur une ligne."""
import json

LARGEUR = 110


def formater(obj, retrait=0):
    compact = json.dumps(obj, ensure_ascii=False, separators=(", ", ": "))
    if not isinstance(obj, (dict, list)) or not obj or len(compact) + retrait <= LARGEUR:
        return compact
    marge = " " * (retrait + 2)
    if isinstance(obj, dict):
        lignes = [f"{marge}{json.dumps(cle, ensure_ascii=False)}: {formater(valeur, retrait + 2)}" for cle, valeur in obj.items()]
        return "{\n" + ",\n".join(lignes) + "\n" + " " * retrait + "}"
    lignes = [marge + formater(valeur, retrait + 2) for valeur in obj]
    return "[\n" + ",\n".join(lignes) + "\n" + " " * retrait + "]"


def ecrire(chemin, obj):
    with open(chemin, "w", encoding="utf-8") as fichier:
        fichier.write(formater(obj) + "\n")
