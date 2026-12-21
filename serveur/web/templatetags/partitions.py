"""
Petites aides de gabarit, disponibles dans tous les gabarits sans {% load %} (réglage « builtins »).

    {% icone "bibliotheque" %}                 icône du sprite (web/icones.html), 20 px
    {% icone "corbeille" taille=16 classe="x" %}
    {{ 1536|taille_lisible }}                  « 1,5 Ko »
    {{ 215|duree }}                            « 3 min 35 »
"""
from django import template
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icone(nom, taille=20, classe="", titre=""):
    """Une icône du sprite SVG inclus dans base.html. Décorative sauf si un titre est donné."""
    if titre:
        return format_html(
            '<svg class="icone {}" width="{}" height="{}" role="img" aria-label="{}"><use href="#i-{}"></use></svg>',
            classe, taille, taille, titre, nom,
        )
    return format_html(
        '<svg class="icone {}" width="{}" height="{}" aria-hidden="true" focusable="false"><use href="#i-{}"></use></svg>',
        classe, taille, taille, nom,
    )


@register.filter
def taille_lisible(octets):
    """1536 -> « 1,5 Ko »."""
    if octets in (None, ""):
        return ""
    valeur = float(octets)
    for unite in ("octets", "Ko", "Mo", "Go", "To"):
        if valeur < 1024 or unite == "To":
            if unite == "octets":
                return f"{int(valeur)} octets"
            return f"{valeur:.1f} {unite}".replace(".", ",")
        valeur /= 1024
    return ""


@register.filter
def duree(secondes):
    """215 -> « 3 min 35 » ; 3725 -> « 1 h 02 » ; vide -> « »."""
    if secondes in (None, ""):
        return ""
    secondes = int(secondes)
    heures, reste = divmod(secondes, 3600)
    minutes, secondes = divmod(reste, 60)
    if heures:
        return f"{heures} h {minutes:02d}"
    if minutes:
        return f"{minutes} min {secondes:02d}" if secondes else f"{minutes} min"
    return f"{secondes} s"


@register.simple_tag
def vignette(sha256, page=0, largeur=200):
    """Adresse de la miniature d'une page (0 = première) servie par /fichiers/ (§8.4) ; largeur 200, 400, 800 ou 1600."""
    return f"/fichiers/{sha256}/pages/{int(page)}.jpg?largeur={int(largeur)}"
