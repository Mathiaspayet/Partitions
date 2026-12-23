"""Demander avant d'enlever à quelqu'un un morceau d'une setlist à venir (bibliotheque.pertes, architecture §4.7)."""
from bibliotheque.pertes import essayer
from comptes.views import demander_confirmation

from .outils import est_htmx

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
JETER_LE_MORCEAU = {
    "question": "Mettre ce morceau à la corbeille avant un concert ?",
    "bouton": "Mettre à la corbeille",
    "remede": "Pour que tout le monde le garde, annulez, et attendez cette date pour le mettre à la corbeille.",
    "suite": "Si vous continuez, rien n'est effacé : le morceau revient avec ses parties et ses annotations si vous le "
    "restaurez depuis la corbeille.",
    "sujet_aide": "setlists",
}  # fmt: skip
RETIRER_DE_LA_SETLIST = {
    "question": "Retirer ce morceau avant un autre concert ?",
    "bouton": "Retirer de la setlist",
    "remede": (
        "Ce morceau s'y voyait grâce à la setlist où vous le retirez. Pour l'y garder, annulez, puis mettez-le d'abord au "
        "répertoire de la formation concernée."
    ),
    "suite": "Si vous continuez, rien n'est effacé : le morceau reste dans la bibliothèque, et le remettre dans la setlist où "
    "vous le retirez le fait revenir dans l'autre.",
    "sujet_aide": "setlists",
}  # fmt: skip
JETER_LA_SETLIST = {
    "question": "Mettre cette setlist à la corbeille avant un autre concert ?",
    "bouton": "Mettre à la corbeille",
    "remede": (
        "C'est la setlist que vous jetez qui montrait ce qui manquerait. Pour ne rien perdre, annulez : gardez-la jusqu'à "
        "cette date, ou mettez d'abord ce qui manquerait au répertoire de la formation concernée."
    ),
    "suite": "Si vous continuez, rien n'est effacé : tout revient si vous restaurez la setlist depuis la corbeille.",
    "sujet_aide": "setlists",
}  # fmt: skip
CHANGER_LA_FORMATION = {
    "question": "Changer la formation de cette setlist avant un autre concert ?",
    "bouton": "Changer la formation",
    "remede": (
        "C'est la setlist que vous modifiez qui montrait ce qui manquerait. Pour ne rien perdre, annulez : laissez-la dans "
        "sa formation jusqu'à cette date, ou mettez d'abord ce qui manquerait au répertoire de la formation concernée."
    ),
    "suite": "Si vous continuez, vos autres changements sont enregistrés aussi. Rien n'est effacé : tout revient si vous remettez "
    "la setlist dans sa formation.",
    "sujet_aide": "setlists",
}  # fmt: skip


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
