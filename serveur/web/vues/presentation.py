"""Le bouton « Mode jeu » / « Administration » (web:mode) et le manifeste de l'icône d'accueil (web:manifeste), §8.2."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from bibliotheque import droits

from .. import mode


@login_required
@require_http_methods(["GET", "POST"])
def changer_mode(request):
    """
    Le bouton de l'en-tête (POST). GET : l'accueil, sans rien changer ; la page de connexion ramène ici quand la
    session était finie au moment de toucher le bouton.
    """
    return _changer_mode(request) if request.method == "POST" else redirect("web:accueil")


@droits.administrateur_requis
def _changer_mode(request):
    """Retient la présentation choisie sur cet appareil. Un simple utilisateur n'a que le mode jeu."""
    voulu = request.POST.get("mode")
    if voulu not in (mode.JEU, mode.ADMINISTRATION):
        return HttpResponseBadRequest("Mode inconnu.")
    reponse = redirect("web:accueil")
    reponse.set_cookie(
        mode.COOKIE, voulu, max_age=mode.DUREE_COOKIE, samesite="Lax", secure=request.is_secure(), httponly=True
    )
    return reponse


@require_safe
def manifeste(request):
    """
    Lu par la tablette quand on met Partitions sur l'écran d'accueil : son nom, son icône, et l'ouverture en
    plein écran. Sans connexion : le navigateur le demande sans cookie, et il ne dit rien de personnel.
    """
    icones = [
        {"src": static(f"web/icone-{taille}.png"), "sizes": f"{taille}x{taille}", "type": "image/png"} for taille in (192, 512)
    ]
    return JsonResponse(
        {
            "name": "Partitions",
            "short_name": "Partitions",
            "lang": "fr",
            "start_url": reverse("web:accueil"),
            "scope": "/",
            "display": "standalone",
            "background_color": "#f7f3ea",
            "theme_color": "#1f3a5f",
            "icons": icones,
        },
        content_type="application/manifest+json",
    )
