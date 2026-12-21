"""
Historique : chaque action est tracée (qui, quand, d'où), architecture §9.

    tracer("modifier", oeuvre, par=request.user, via="web", resume="Œuvre « Africa » modifiée.")

« resume » est une phrase en français, lisible telle quelle dans la page Historique.
« details » (facultatif) garde ce qu'il faut pour comprendre ou défaire (valeurs avant/après...).
"""
from django.utils import timezone

from .models import Historique

VIAS = {choix.value for choix in Historique.Via}


def type_objet(objet):
    """« oeuvre », « partie », « choix_partie »... (nom du type de synchro, sinon du modèle)."""
    if objet is None:
        return ""
    return getattr(objet, "TYPE_SYNCHRO", None) or objet._meta.model_name


def tracer(action, objet, *, par, via, resume, details=None, appareil=None):
    """Écrit une ligne d'historique et la renvoie. « par » est un compte (User) ou None."""
    if via not in VIAS:
        raise ValueError(f"via inconnu : « {via} » (valeurs permises : {', '.join(sorted(VIAS))}).")
    if not resume:
        raise ValueError("Une ligne d'historique a toujours un résumé en français.")
    return Historique.objects.create(
        quand=timezone.now(),
        utilisateur=par if par is not None and getattr(par, "is_authenticated", False) else None,
        via=via,
        appareil=appareil,
        action=action,
        objet_type=type_objet(objet),
        objet_uuid=getattr(objet, "uuid", None) if objet is not None else None,
        resume=resume,
        details=details or {},
    )
