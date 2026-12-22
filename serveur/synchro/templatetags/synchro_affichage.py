"""Petits filtres d'affichage des pages « Tablettes »."""
import re

from django import template
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.timesince import timesince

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
