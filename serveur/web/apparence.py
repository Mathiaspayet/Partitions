"""
Les couleurs du site (architecture §8.2) : comme l'appareil, claires ou sombres, les trois choix de l'appli.
Retenues par un cookie, appareil par appareil, et lues par le serveur : la page arrive d'emblée comme il faut, à la
page de connexion comme dans le lecteur. Le papier des partitions n'en dépend jamais (réglage du lecteur).
"""
COOKIE = "partitions_apparence"
APPAREIL, CLAIRE, SOMBRE = "appareil", "claire", "sombre"
CHOIX = ((APPAREIL, "Comme l'appareil"), (CLAIRE, "Claire"), (SOMBRE, "Sombre"))
DUREE_COOKIE = 365 * 24 * 3600

# Quand la feuille de nuit (nuit.css) s'applique : son attribut « media » ; vide : jamais. « screen » : pas sur le papier.
MEDIA_NUIT = {APPAREIL: "screen and (prefers-color-scheme: dark)", CLAIRE: "", SOMBRE: "screen"}


def retenue(request):
    """Le choix fait sur cet appareil ; absent ou illisible : comme l'appareil."""
    choix = request.COOKIES.get(COOKIE)
    return choix if choix in MEDIA_NUIT else APPAREIL


def retenir(request, reponse, choix):
    """« Comme l'appareil » efface le cookie : c'est ce qui se passe quand rien n'est choisi."""
    if choix == APPAREIL:
        reponse.delete_cookie(COOKIE, samesite="Lax")
    else:
        reponse.set_cookie(
            COOKIE, choix, max_age=DUREE_COOKIE, samesite="Lax", secure=request.is_secure(), httponly=True
        )
    return reponse
