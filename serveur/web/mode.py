"""
Deux présentations du même site (architecture §8.2) : l'administration (tout) et le mode jeu, plus court, pour
lire et jouer. Un simple utilisateur est toujours en mode jeu ; un administrateur y passe par un bouton, retenu
par un cookie, appareil par appareil. Les adresses sont les mêmes, et les droits viennent du rôle, JAMAIS du mode.
"""
from bibliotheque import droits

COOKIE = "mode"
JEU, ADMINISTRATION = "jeu", "administration"
DUREE_COOKIE = 365 * 24 * 3600


def est_en_mode_jeu(request, *, administrateur=None):
    if administrateur is None:
        administrateur = droits.est_administrateur(request.user)
    return not administrateur or request.COOKIES.get(COOKIE) == JEU
