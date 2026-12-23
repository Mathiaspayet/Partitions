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
    """
    Ce que l'appli doit savoir d'un compte en plus de Django : mot de passe provisoire, rôle, formations
    visibles et cercle de partage.

    Le rôle, les formations et le partage se changent par comptes.services.changer_compte() seulement
    (contrôles, révision des droits, historique), et se lisent par bibliotheque.droits.
    """

    utilisateur = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="etat_compte")
    # Vrai après une création par l'autre compte ou une réinitialisation : la personne doit
    # choisir son propre mot de passe avant d'aller plus loin.
    mot_de_passe_a_changer = models.BooleanField(default=False)
    # Deux rôles : un administrateur voit et gère tout ; un utilisateur voit les formations cochées ici,
    # et ne supprime que ce qu'il a ajouté. Toujours au moins un administrateur actif.
    administrateur = models.BooleanField(default=False)
    # Formations visibles d'un simple utilisateur (sans effet pour un administrateur).
    formations = models.ManyToManyField("bibliotheque.Ensemble", blank=True, related_name="+")
    # Cercle : ces comptes voient les annotations, favoris et choix de parties les uns des autres.
    partage_avec = models.ManyToManyField("self", blank=True, symmetrical=True)
    # Révision (compteur partagé, §4.0.1) du dernier changement de ce que ce compte a le droit de voir : une
    # tablette dont le point de reprise est plus ancien refait un tirage complet.
    revision_droits = models.BigIntegerField(default=0)

    @classmethod
    def de(cls, utilisateur):
        etat, _ = cls.objects.get_or_create(utilisateur=utilisateur)
        return etat
