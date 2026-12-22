"""
Verrouillage après 5 mots de passe faux en 15 minutes (repris de triphotos, architecture §4.4).
Compté par identifiant ET par adresse : changer d'identifiant ne permet pas de continuer à
essayer depuis le même appareil. L'adresse réelle vient de comptes.reseau.adresse_ip().
"""
import math
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .models import EchecConnexion

MAX_ECHECS = 5
DUREE = timedelta(minutes=15)


def _fin_verrouillage(echecs):
    """Les échecs sont triés du plus récent au plus ancien."""
    dates = list(echecs.values_list("quand", flat=True)[:MAX_ECHECS])
    if len(dates) < MAX_ECHECS:
        return None
    return dates[-1] + DUREE


def minutes_restantes(identifiant, ip, maintenant=None):
    """0 si la connexion est permise, sinon le nombre de minutes à attendre."""
    maintenant = maintenant or timezone.now()
    recents = EchecConnexion.objects.filter(quand__gt=maintenant - DUREE).order_by("-quand")
    fins = [_fin_verrouillage(recents.filter(identifiant__iexact=identifiant))]
    if ip:
        fins.append(_fin_verrouillage(recents.filter(ip=ip)))
    fins = [fin for fin in fins if fin and fin > maintenant]
    if not fins:
        return 0
    return max(1, math.ceil((max(fins) - maintenant).total_seconds() / 60))


def noter_echec(identifiant, ip):
    EchecConnexion.objects.create(identifiant=(identifiant or "")[:150], ip=ip or None)


def effacer(identifiant, ip=None):
    """Après une connexion réussie (ou une réinitialisation), les échecs précédents ne comptent plus."""
    condition = Q(identifiant__iexact=identifiant)
    if ip:
        condition |= Q(ip=ip)
    EchecConnexion.objects.filter(condition).delete()
