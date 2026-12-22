"""Connexion de Claude par OAuth 2.1 (architecture §4.5), mêmes champs que triphotos."""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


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


class LienDrive(models.Model):
    """
    Un fichier de Google Drive que Claude a demandé d'importer (outil importer_liens) : téléchargé par le
    worker (connecteur/liens.py). Une seule ligne par fichier : le même lien redemandé retrouve la sienne.
    Effacée 30 jours après la fin (§3.6 e) ; l'import, lui, reste.
    """

    class Etat(models.TextChoices):
        ATTENTE = "en_attente", "En attente"
        RECU = "recu", "Reçu"
        REFUSE = "refuse", "Refusé"

    uuid = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    identifiant = models.CharField(max_length=100, unique=True)  # celui du fichier chez Google
    cle_ressource = models.CharField(max_length=100, blank=True)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    nom = models.CharField(max_length=300, blank=True)
    dossier = models.CharField(max_length=300, blank=True)
    indications = models.JSONField(default=dict, blank=True)  # contenu de Import.indications à la réception
    etat = models.CharField(max_length=12, choices=Etat.choices, default=Etat.ATTENTE, db_index=True)
    message = models.TextField(blank=True)
    essais = models.PositiveSmallIntegerField(default=0)
    prochain_essai = models.DateTimeField(null=True, blank=True)
    demande_le = models.DateTimeField(default=timezone.now)
    fini_le = models.DateTimeField(null=True, blank=True)
    import_recu = models.ForeignKey(
        "importation.Import", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["demande_le", "id"]
        verbose_name = "lien Google Drive"
        verbose_name_plural = "liens Google Drive"

    def __str__(self):
        return self.nom or f"Fichier Google Drive {self.identifiant[:8]}…"


class Envoi(models.Model):
    """
    Une adresse d'envoi temporaire (outil preparer_envoi, connecteur/envois.py) : elle permet seulement de
    déposer des fichiers dans Import, pendant 30 minutes. Seule l'empreinte de son secret est gardée.
    Rattachée au jeton de la connexion Claude qui l'a ouverte : retirer cette connexion efface la ligne,
    donc ferme l'adresse aussitôt.
    """

    jeton = models.ForeignKey(JetonOAuth, on_delete=models.CASCADE, related_name="envois")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    secret_hash = models.CharField(max_length=64, unique=True)
    ensemble = models.ForeignKey("bibliotheque.Ensemble", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    ouvert_le = models.DateTimeField(default=timezone.now)
    expire_le = models.DateTimeField(db_index=True)
    ferme_le = models.DateTimeField(null=True, blank=True)
    nombre_max = models.PositiveSmallIntegerField()
    taille_max = models.BigIntegerField()
    nombre_recus = models.PositiveSmallIntegerField(default=0)
    taille_recue = models.BigIntegerField(default=0)

    class Meta:
        ordering = ["-ouvert_le", "-id"]
        verbose_name = "envoi ouvert"
        verbose_name_plural = "envois ouverts"


class EssaiEnvoi(models.Model):
    """Essai raté d'une adresse d'envoi (mauvais secret, adresse fermée ou périmée), pour la limite par adresse."""

    ip = models.GenericIPAddressField(null=True, blank=True)
    quand = models.DateTimeField(default=timezone.now, db_index=True)
