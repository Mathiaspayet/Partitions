"""
Ce qui suit chaque enregistrement, d'où qu'il vienne :
- chaque compte a son Profil (nom affiché, couleur), créé avec lui ;
- une œuvre qui entre dans ce que voit un simple utilisateur part vers ses tablettes (§4.7).
"""
from django.conf import settings
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from . import droits
from .models import COULEURS_PROFIL, Partie, Profil, Repertoire, Setlist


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


# Ce qui peut faire entrer une œuvre : les autres écritures (statut, titre, pages, simple révision) sont sautées.
CHAMPS_D_ENTREE = {"supprime", "elements", "ensemble", "ensemble_id", "proprietaire", "proprietaire_id", "oeuvre", "oeuvre_id"}


def _noter_les_entrantes(sender, instance, raw=False, update_fields=None, **kwargs):
    utile = not raw and (update_fields is None or CHAMPS_D_ENTREE & set(update_fields))
    instance._entrantes = droits.oeuvres_qui_entrent(instance) if utile else set()


def _faire_entrer(sender, instance, **kwargs):
    entrantes = instance.__dict__.pop("_entrantes", None)
    if entrantes:
        droits.faire_entrer(entrantes)


for modele in (Partie, Repertoire, Setlist):
    pre_save.connect(_noter_les_entrantes, sender=modele, dispatch_uid=f"bibliotheque_entrantes_{modele.__name__}")
    post_save.connect(_faire_entrer, sender=modele, dispatch_uid=f"bibliotheque_faire_entrer_{modele.__name__}")
