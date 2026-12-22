"""Petits filtres d'affichage des pages « Tablettes »."""
from django import template
from django.utils import timezone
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
