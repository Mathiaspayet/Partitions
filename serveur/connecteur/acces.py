"""Fermer les accès de Claude d'un compte (rétrogradé ou désactivé), architecture §4.4 et §4.5."""
from django.db import transaction
from django.utils import timezone

from .models import ClientOAuth, CodeOAuth, JetonOAuth, LienDrive

MESSAGE_LIEN_FERME = (
    "Le compte qui a demandé ce fichier ne peut plus utiliser Claude : le fichier n'a pas été importé. Un administrateur "
    "peut le redemander."
)


def fermer_les_acces(compte):
    """
    Retire les connexions de Claude faites au nom de ce compte, donc ses adresses d'envoi ouvertes, et refuse
    ses fichiers Google Drive encore attendus. Ce qui est déjà reçu reste dans Import. Renvoie le nombre de
    connexions retirées.
    """
    with transaction.atomic():
        jetons = JetonOAuth.objects.filter(utilisateur=compte)
        clients = list(jetons.values_list("client_id", flat=True).distinct())
        nombre = jetons.count()
        jetons.delete()  # les envois ouverts (Envoi) partent avec leur jeton
        CodeOAuth.objects.filter(utilisateur=compte).delete()
        ClientOAuth.objects.filter(pk__in=clients, jetons__isnull=True).delete()
        LienDrive.objects.filter(utilisateur=compte, etat=LienDrive.Etat.ATTENTE).update(
            etat=LienDrive.Etat.REFUSE, message=MESSAGE_LIEN_FERME, fini_le=timezone.now(), prochain_essai=None
        )
    return nombre
