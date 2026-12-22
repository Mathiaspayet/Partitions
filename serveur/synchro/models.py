"""Tablettes et appairage (architecture §4.3)."""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Appareil(models.Model):
    """Une tablette (ou un téléphone) appairée à un compte."""

    class Perimetre(models.TextChoices):
        TOUT = "tout", "Tout"
        MES_ENSEMBLES = "mes_ensembles", "Mes formations"
        MES_PARTIES = "mes_parties", "Mes parties"
        AUCUN = "aucun", "Aucun PDF"

    uuid = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="appareils")
    nom = models.CharField(max_length=100)
    modele = models.CharField(max_length=200, blank=True)
    # SHA-256 hexadécimal du jeton (le jeton lui-même n'est jamais gardé).
    jeton_empreinte = models.CharField(max_length=64, unique=True)
    cree_le = models.DateTimeField(default=timezone.now)
    vu_le = models.DateTimeField(null=True, blank=True)  # réécrit au plus toutes les 5 minutes
    version_app = models.CharField(max_length=50, blank=True)
    perimetre = models.CharField(max_length=20, choices=Perimetre.choices, default=Perimetre.MES_PARTIES)
    inclure_autre_compte = models.BooleanField(default=True)
    revision_vue = models.BigIntegerField(default=0)
    etat = models.JSONField(null=True, blank=True)  # envoyé par la tablette (PATCH /moi)
    decalage_horloge_s = models.IntegerField(default=0)
    derniere_synchro_reussie = models.DateTimeField(null=True, blank=True)
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom


class CodeAppairage(models.Model):
    """
    Une demande « Afficher un code » (§6.6) : le code de la maison (8 caractères, en direct seulement) et,
    si le NAS a une adresse https, le code à distance (16 caractères, en https seulement). Seuls leurs
    SHA-256 sont gardés ; durée et usage unique sont communs : se servir de l'un consomme l'autre.
    """

    code_empreinte = models.CharField(max_length=64, unique=True)
    code_distant_empreinte = models.CharField(max_length=64, unique=True, null=True, blank=True)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    expire_le = models.DateTimeField()
    utilise = models.BooleanField(default=False)


class EssaiAppairage(models.Model):
    """
    Essai d'appairage (limite de 5 essais ratés par adresse et par 10 minutes). « distant » : arrivé par
    Internet ; compté à part, pour ne jamais gêner un appairage à la maison (§6.6).
    """

    ip = models.GenericIPAddressField(null=True, blank=True)
    quand = models.DateTimeField(default=timezone.now, db_index=True)
    reussi = models.BooleanField(default=False)
    distant = models.BooleanField(default=False)


class JournalAppareil(models.Model):
    """Événement envoyé par une tablette (POST /api/v1/journal) ; purgé après 30 jours."""

    appareil = models.ForeignKey(Appareil, on_delete=models.CASCADE, related_name="journal")
    quand = models.DateTimeField()
    niveau = models.CharField(max_length=10)
    message = models.CharField(max_length=2000)
    details = models.JSONField(null=True, blank=True)  # 8 Ko au plus
    recu_le = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-quand", "-id"]
