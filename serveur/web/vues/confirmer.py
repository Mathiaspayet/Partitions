"""Demander avant d'enlever à quelqu'un un morceau d'une setlist à venir (bibliotheque.pertes, architecture §4.7)."""
from bibliotheque.pertes import essayer
from comptes.views import demander_confirmation

from .outils import est_htmx

RETIRER_DU_REPERTOIRE = {
    "question": "Retirer ce morceau avant un concert ?",
    "bouton": "Retirer du répertoire",
    "remede": "Pour que tout le monde le garde, laissez-le au répertoire jusqu'à cette date.",
    "suite": "Rien n'est effacé : le remettre au répertoire le fait revenir, annotations comprises.",
    "sujet_aide": "formations",
}
JETER_LA_FORMATION = {
    "question": "Mettre cette formation à la corbeille avant un concert ?",
    "bouton": "Mettre à la corbeille",
    "remede": "Pour que tout le monde garde ces morceaux, choisissez plutôt « Archiver la formation ».",
    "suite": "Rien n'est effacé : la restaurer depuis la corbeille fait tout revenir, annotations comprises.",
    "sujet_aide": "formations",
}
JETER_LE_MORCEAU = {
    "question": "Mettre ce morceau à la corbeille avant un concert ?",
    "bouton": "Mettre à la corbeille",
    "remede": "Pour que tout le monde le garde, attendez cette date.",
    "suite": "Rien n'est effacé : le restaurer depuis la corbeille fait revenir ses parties et ses annotations.",
    "sujet_aide": "setlists",
}
RETIRER_DE_LA_SETLIST = {
    "question": "Retirer ce morceau avant un autre concert ?",
    "bouton": "Retirer de la setlist",
    "remede": (
        "Il s'y voyait grâce à la setlist où vous le retirez. Pour l'y garder, mettez-le d'abord au répertoire de la "
        "formation concernée."
    ),
    "suite": "Rien n'est effacé : le remettre dans cette setlist le fait revenir dans l'autre.",
    "sujet_aide": "setlists",
}
JETER_LA_SETLIST = {
    "question": "Mettre cette setlist à la corbeille avant un autre concert ?",
    "bouton": "Mettre à la corbeille",
    "remede": "C'est elle qui montrait ce qui manquerait. Pour ne rien perdre, gardez-la jusqu'à cette date.",
    "suite": "Rien n'est effacé : tout revient si vous restaurez la setlist depuis la corbeille.",
    "sujet_aide": "setlists",
}
CHANGER_LA_FORMATION = {
    "question": "Changer la formation de cette setlist avant un autre concert ?",
    "bouton": "Changer la formation",
    "remede": (
        "C'est elle qui montrait ce qui manquerait. Pour ne rien perdre, laissez-la dans sa formation jusqu'à cette date."
    ),
    "suite": "Vos autres changements sont enregistrés aussi. Rien n'est effacé : tout revient si vous remettez la setlist "
    "dans sa formation.",
    "sujet_aide": "setlists",
}


def confirmer_les_pertes(request, geste, adresse, textes, **limites):
    """
    Fait geste() et renvoie None. Si quelqu'un y perd un morceau d'une setlist à venir, rien n'est écrit et la page à
    confirmer est renvoyée : elle rejoue le même formulaire, avec « confirme ». adresse : où revenir en annulant.
    limites : « morceaux » et « setlist » de bibliotheque.pertes.essayer.
    """
    return essayer_ou_demander(request, geste, adresse, textes, **limites)[1]


def essayer_ou_demander(request, geste, adresse, textes, **limites):
    """Comme confirmer_les_pertes, pour un geste dont le résultat sert ensuite : (ce résultat, la page à renvoyer ou None)."""
    fait, pertes = essayer(geste, par=request.user, confirme=request.POST.get("confirme") == "1", **limites)
    if not pertes:
        return fait, None
    page = demander_confirmation(request, pertes, adresse, **textes)
    if est_htmx(request):  # un bouton qui ne recharge qu'une zone : la question prend la place de toute la page
        page["HX-Retarget"] = page["HX-Reselect"] = "#contenu"
        page["HX-Reswap"] = "outerHTML show:window:top"
    return fait, page
