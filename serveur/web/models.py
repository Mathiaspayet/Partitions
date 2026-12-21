"""
Modèle propre à l'application « web » (les autres pages utilisent ceux de bibliotheque).

DemandeRemplacement : « Remplacer le PDF » d'une partie (web:partie_remplacer). Le conteneur « app »
ne peut pas écrire dans la bibliothèque : le fichier envoyé passe donc par l'import habituel
(importation.services.recevoir). Cette demande garde le lien entre l'import et la partie à remplacer ;
dès que l'analyse est finie, web.remplacements prépare la proposition « nouvelle version de… » et
confie la validation au worker (§4.1, §5.2 « remplace »).

La partie est désignée par son uuid (pas de clé étrangère) : vider la corbeille ne doit jamais être
bloqué par une demande ancienne.
"""
from django.conf import settings
from django.db import models
from django.utils import timezone


class DemandeRemplacement(models.Model):
    class Etat(models.TextChoices):
        ATTENTE = "attente", "En préparation"
        VALIDATION = "validation", "Rangement en cours"
        TERMINEE = "terminee", "Terminé"
        ECHEC = "echec", "À reprendre"

    import_uuid = models.UUIDField(unique=True)
    partie_uuid = models.UUIDField(db_index=True)
    oeuvre_uuid = models.UUIDField(db_index=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    etat = models.CharField(max_length=12, choices=Etat.choices, default=Etat.ATTENTE)
    message = models.TextField(blank=True)
    cree_le = models.DateTimeField(default=timezone.now)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-cree_le", "-id"]
        verbose_name = "demande de remplacement"

    def __str__(self):
        return f"Remplacement de la partie {self.partie_uuid} par l'import {self.import_uuid}"
