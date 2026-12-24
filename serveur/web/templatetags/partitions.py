"""
Petites aides de gabarit, disponibles dans tous les gabarits sans {% load %} (réglage « builtins »).

    {% icone "bibliotheque" %}                 icône du sprite (web/icones.html), 20 px
    {% icone "corbeille" taille=16 classe="x" %}
    {{ 1536|taille_lisible }}                  « 1,5 Ko »
    {{ 215|duree }}                            « 3 min 35 »
    {% vignette sha256 0 400 %}                adresse de l'image d'une page entière
    {% vignette_titre partie %}                adresse du haut de la première page (titre et premières portées)
    {% couleurs_formation ensemble.couleur %}  variables CSS de la couleur calmée d'une formation, pour un attribut style
    {% sigle ensemble %}, {% sigle ensemble "petit" %}   le carré de la formation : ses deux lettres sur sa couleur
"""
from django import template
from django.utils.html import format_html

from bibliotheque import miniatures
from web import couleurs, repertoire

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


@register.simple_tag
def vignette_titre(partie):
    """
    Adresse de la miniature « titre » (§8.4) : le haut de la première page que montre cette partie, tournée comme dans le
    lecteur ; JPEG de 560 × 728, à montrer avec « object-fit: cover; object-position: top ». Vide sans partie.
    partie : une Partie, ou un dictionnaire {"sha256", "pages", "ordre_lecture"} (les deux derniers facultatifs). Aucune
    requête, à condition que la Partie soit lue avec select_related("fichier").
    """
    if not partie:
        return ""
    if isinstance(partie, dict):
        sha256, pages, ordre = partie.get("sha256"), partie.get("pages"), partie.get("ordre_lecture")
    else:
        sha256, pages, ordre = partie.fichier.sha256, partie.pages, partie.ordre_lecture
    if not sha256:
        return ""
    page, rotation = miniatures.premiere_page(pages, ordre)
    return f"/fichiers/{sha256}/pages/{page}.jpg?cadre=titre" + (f"&rotation={rotation}" if rotation else "")


@register.simple_tag
def couleurs_formation(couleur=None):
    """
    « --f-clair: #…; --f-nuit: #…; --f-sigle-nuit: #… » : les teintes calmées d'une formation (web/couleurs.py), pour un
    attribut style. Sans couleur, ou illisible : l'accent de l'appli. Le texte reçu n'est jamais recopié dans la page.
    """
    teintes = couleurs.calmer(couleur)
    return format_html(
        "--f-clair: {}; --f-nuit: {}; --f-sigle-nuit: {}", teintes.clair, teintes.sombre, teintes.sigle_sombre
    )


@register.simple_tag
def sigle(ensemble, classe=""):
    """Le carré d'une formation. Décoratif : son nom est toujours écrit à côté."""
    return format_html(
        '<span class="sigle {}" style="{}" aria-hidden="true">{}</span>',
        classe, couleurs_formation(ensemble.couleur), repertoire.sigle(ensemble.nom),
    )
