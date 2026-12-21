"""
Enveloppe des vues de l'API v1 (architecture §6.1).

- @vue_api("GET", "POST") : méthodes permises (405 JSON sinon), csrf_exempt (seulement l'API : les pages
  web gardent leur protection), Cache-Control: no-store, et une erreur imprévue devient une réponse
  JSON avec un numéro court (jamais une page HTML). Base occupée (SQLite verrouillé trop longtemps) :
  503 « serveur_occupe » avec Retry-After.
- @jeton_appareil : en-tête « Authorization: Bearer <jeton> » obligatoire ; remplit request.appareil.
  La session web est ignorée. Jeton absent, inconnu ou révoqué : 401 « jeton_invalide », qui ne fait
  jamais rien effacer sur la tablette (§12.3 règle 9). L'en-tête facultatif « X-Version-App » (le
  versionCode de l'appli) met à jour Appareil.version_app.
- @version_a_jour : 426 « version_trop_ancienne » si l'appli est sous Reglage("version_app_minimale")
  (§6.7) ; posé sur la synchro et l'envoi de fichiers (lire, se mettre à jour et écrire au journal
  restent permis).
"""
import functools
import logging

from django.db import OperationalError
from django.views.decorators.csrf import csrf_exempt

from . import services
from .erreurs import reponse_erreur, reponse_sans_code

journal = logging.getLogger("partitions.api")

RETRY_AFTER_OCCUPE = "5"


def _jeton(request):
    entete = request.META.get("HTTP_AUTHORIZATION", "")
    schema, _espace, jeton = entete.partition(" ")
    if schema.lower() != "bearer":
        return None
    return jeton.strip() or None


def vue_api(*methodes):
    """Décorateur des vues de l'API : méthodes permises, CSRF exempté, no-store, erreurs en JSON."""
    permises = set(methodes)
    if "GET" in permises:
        permises.add("HEAD")

    def decorer(vue):
        @functools.wraps(vue)
        def enveloppe(request, *args, **kwargs):
            if request.method not in permises:
                reponse = reponse_sans_code(
                    f"La méthode {request.method} n'est pas permise ici.",
                    405,
                    entetes={"Allow": ", ".join(sorted(permises))},
                )
                return reponse
            try:
                reponse = vue(request, *args, **kwargs)
            except OperationalError as erreur:
                if "locked" not in str(erreur).lower() and "busy" not in str(erreur).lower():
                    raise
                return reponse_erreur(
                    "serveur_occupe",
                    cause=f"base occupée : {erreur}",
                    entetes={"Retry-After": RETRY_AFTER_OCCUPE},
                    niveau=logging.WARNING,
                )
            if not reponse.has_header("Cache-Control"):
                reponse["Cache-Control"] = "no-store"
            return reponse

        @functools.wraps(vue)
        def protegee(request, *args, **kwargs):
            try:
                return enveloppe(request, *args, **kwargs)
            except Exception as erreur:  # noqa: BLE001 - toujours une réponse JSON pour l'appli
                return reponse_sans_code(
                    "Le serveur a rencontré un problème imprévu. Réessayez plus tard ; s'il persiste, "
                    "donnez le numéro de détail à la personne qui s'occupe du NAS.",
                    500,
                    cause=f"{type(erreur).__name__} : {erreur}",
                    niveau=logging.ERROR,
                    exc_info=True,
                )

        return csrf_exempt(protegee)

    return decorer


def jeton_appareil(vue):
    """Exige un jeton d'appareil valable ; remplit request.appareil (la session est ignorée)."""

    @functools.wraps(vue)
    def verifiee(request, *args, **kwargs):
        appareil = services.appareil_du_jeton(_jeton(request))
        if appareil is None:
            return reponse_erreur("jeton_invalide", entetes={"WWW-Authenticate": 'Bearer realm="partitions"'})
        services.noter_passage(appareil, request.META.get("HTTP_X_VERSION_APP"))
        request.appareil = appareil
        return vue(request, *args, **kwargs)

    return verifiee


def version_a_jour(vue):
    """426 « version_trop_ancienne » si l'appli est trop ancienne (à poser après @jeton_appareil)."""

    @functools.wraps(vue)
    def verifiee(request, *args, **kwargs):
        if services.version_trop_ancienne(request.appareil):
            return reponse_erreur(
                "version_trop_ancienne",
                cause=f"appareil {request.appareil.uuid} en version {request.appareil.version_app}",
            )
        return vue(request, *args, **kwargs)

    return verifiee
