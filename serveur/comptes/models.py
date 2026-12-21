"""Comptes (architecture §4.4)."""
from django.conf import settings
from django.db import models
from django.utils import timezone


class EchecConnexion(models.Model):
    """Mot de passe faux : sert au verrouillage après 5 essais ratés (comptes/verrouillage.py)."""

    identifiant = models.CharField(max_length=150, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    quand = models.DateTimeField(default=timezone.now, db_index=True)


class EtatCompte(models.Model):
    """Ce que l'appli doit savoir d'un compte en plus de Django (mot de passe provisoire)."""

    utilisateur = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="etat_compte")
    # Vrai après une création par l'autre compte ou une réinitialisation : la personne doit
    # choisir son propre mot de passe avant d'aller plus loin.
    mot_de_passe_a_changer = models.BooleanField(default=False)

    @classmethod
    def de(cls, utilisateur):
        etat, _ = cls.objects.get_or_create(utilisateur=utilisateur)
        return etat
