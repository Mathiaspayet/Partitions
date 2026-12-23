"""Demander avant d'enlever à quelqu'un un morceau d'une setlist à venir (bibliotheque.pertes, architecture §4.7)."""
from bibliotheque.pertes import essayer
from comptes.views import demander_confirmation

RETIRER_DU_REPERTOIRE = {
    "question": "Retirer ce morceau avant un concert ?",
    "bouton": "Retirer du répertoire",
    "remede": (
        "Pour que tout le monde le garde, annulez, et laissez-le au répertoire de la formation jusqu'à cette date, ou "
        "mettez-le d'abord au répertoire d'une autre formation que ces personnes voient."
    ),
    "suite": "Si vous continuez, rien n'est effacé : le morceau reste dans la bibliothèque, et revient avec les annotations "
    "si vous le remettez au répertoire.",
    "sujet_aide": "formations",
}  # fmt: skip
JETER_LA_FORMATION = {
    "question": "Mettre cette formation à la corbeille avant un concert ?",
    "bouton": "Mettre à la corbeille",
    "remede": (
        "Pour que tout le monde garde ces morceaux, annulez, puis choisissez plutôt « Archiver la formation », ou mettez "
        "d'abord les morceaux au répertoire d'une autre formation que ces personnes voient."
    ),
    "suite": "Si vous continuez, rien n'est effacé : tout revient, annotations comprises, si vous restaurez la formation depuis "
    "la corbeille.",
    "sujet_aide": "formations",
}  # fmt: skip


def confirmer_les_pertes(request, geste, adresse, textes):
    """
    Fait geste() et renvoie None. Si quelqu'un y perd un morceau d'une setlist à venir, rien n'est écrit et la page à
    confirmer est renvoyée : elle rejoue le même formulaire, avec « confirme ». adresse : où revenir en annulant.
    """
    _fait, pertes = essayer(geste, par=request.user, confirme=request.POST.get("confirme") == "1")
    return demander_confirmation(request, pertes, adresse, **textes) if pertes else None
