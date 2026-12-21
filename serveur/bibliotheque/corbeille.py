"""
Corbeille (architecture §4.0.5). À écrire par le module qui en a la charge : seules les signatures
du §9 sont fixées ici.

Pour effacer réellement des lignes, vider_corbeille() utilise
bibliotheque.revisions.effacement_autorise() (seul endroit où Model.delete() est permis).
"""


def mettre_a_la_corbeille(objet, *, par, via):
    raise NotImplementedError("bibliotheque.corbeille.mettre_a_la_corbeille n'est pas encore écrite.")


def restaurer(objet, *, par, via):
    raise NotImplementedError("bibliotheque.corbeille.restaurer n'est pas encore écrite.")


def vider_corbeille(*, par):
    raise NotImplementedError("bibliotheque.corbeille.vider_corbeille n'est pas encore écrite.")
