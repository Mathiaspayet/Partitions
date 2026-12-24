"""Petits filtres d'affichage des pages « Tablettes »."""
import re

from django import template
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.timesince import timesince

from web.templatetags.partitions import taille_lisible

register = template.Library()


@register.filter
def il_y_a(moment):
    """« à l'instant » (moins d'une minute), sinon « il y a 12 minutes »."""
    if not moment:
        return ""
    if (timezone.now() - moment).total_seconds() < 60:
        return "à l'instant"
    return f"il y a {timesince(moment)}"


@register.filter
def depuis(moment):
    """La même chose en court, une seule unité : « il y a 18 min », « il y a 3 h », « il y a 2 jours »."""
    if not moment:
        return ""
    minutes = int((timezone.now() - moment).total_seconds() // 60)
    if minutes < 1:
        return "à l'instant"
    if minutes < 60:
        return f"il y a {minutes} min"
    if minutes < 24 * 60:
        return f"il y a {minutes // 60} h"
    return f"il y a {minutes // (24 * 60)} jour{'s' if minutes >= 2 * 24 * 60 else ''}"


@register.filter
def place_courte(octets):
    """« 38 Go » ; une décimale seulement quand il reste peu de place (« 2,4 Go », « 858,3 Mo »)."""
    if octets is not None and octets >= 10 * 1024**3:
        return f"{octets // 1024**3} Go"
    return taille_lisible(octets)


@register.filter
def adresse_coupable(adresse):
    """
    « https://partitions.exemple.fr » à taper au clavier : si la place manque, elle se coupe avant un point
    ou un « / », jamais au milieu d'un mot ou d'un nombre. Le texte copié reste l'adresse exacte.
    """
    debut, separateur, reste = str(adresse or "").partition("://")
    if not separateur:
        return adresse
    morceaux = re.split(r"(?=[./])", reste)
    return format_html("{}{}", debut + separateur, format_html_join("", "<wbr>{}", ((morceau,) for morceau in morceaux)))
