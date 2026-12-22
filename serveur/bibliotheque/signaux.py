"""Chaque compte a son Profil (nom affiché, couleur), créé avec lui."""
from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import COULEURS_PROFIL, Profil


@receiver(post_save, sender=settings.AUTH_USER_MODEL, dispatch_uid="bibliotheque_profil_du_compte")
def creer_profil(sender, instance, created, raw=False, **kwargs):
    if not created or raw:
        return
    if Profil.objects.filter(utilisateur=instance).exists():
        return
    couleur = COULEURS_PROFIL[Profil.objects.count() % len(COULEURS_PROFIL)]
    Profil.objects.create(
        utilisateur=instance,
        nom_affiche=instance.get_full_name() or instance.get_username(),
        couleur=couleur,
    )
