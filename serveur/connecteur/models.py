"""Connexion de Claude par OAuth 2.1 (architecture §4.5), mêmes champs que triphotos."""
from django.conf import settings
from django.db import models


class ClientOAuth(models.Model):
    """Application qui s'est enregistrée pour demander un accès (Claude)."""

    client_id = models.CharField(max_length=64, unique=True)
    nom = models.CharField(max_length=200, blank=True)
    redirect_uris = models.JSONField(default=list)
    cree_le = models.DateTimeField(auto_now_add=True)
    # Adresse d'où l'enregistrement est venu (vraie adresse derrière le proxy de DSM) : seulement pour
    # limiter les enregistrements anonymes par adresse (connecteur/oauth.py, architecture §4.5).
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        verbose_name = "application connectée"
        verbose_name_plural = "applications connectées"

    def __str__(self):
        return self.nom or self.client_id


class CodeOAuth(models.Model):
    """Code à usage unique, valable quelques minutes, échangé contre un jeton."""

    code_hash = models.CharField(max_length=64, unique=True)
    client = models.ForeignKey(ClientOAuth, on_delete=models.CASCADE)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    redirect_uri = models.TextField()
    code_challenge = models.CharField(max_length=128)
    scope = models.CharField(max_length=200, blank=True)
    expire_le = models.DateTimeField()


class JetonOAuth(models.Model):
    """Accès de Claude au compte d'une personne. Supprimer la ligne = déconnecter Claude."""

    client = models.ForeignKey(ClientOAuth, on_delete=models.CASCADE, related_name="jetons")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    acces_hash = models.CharField(max_length=64, unique=True)
    acces_expire_le = models.DateTimeField()
    rafraichissement_hash = models.CharField(max_length=64, unique=True)
    rafraichissement_expire_le = models.DateTimeField()
    scope = models.CharField(max_length=200, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    utilise_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]
