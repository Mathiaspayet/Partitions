"""« Qui voit cette formation ? » (web:acces_formation) : raccourci de la page Comptes, depuis une formation (§8.2)."""
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from bibliotheque import droits
from bibliotheque.models import Ensemble, Pupitre
from comptes.models import EtatCompte
from comptes.services import changer_avec_confirmation
from comptes.views import RETIRER_L_ACCES, annoncer, demander_confirmation

from .outils import comptes, retour


@droits.administrateur_requis
@require_http_methods(["GET", "POST"])
def acces_formation(request, uuid):
    """Une case par utilisateur ; les administrateurs voient tout. Écrit par comptes.services.changer_compte."""
    ensemble = get_object_or_404(Ensemble.objets_actifs, uuid=uuid)
    etats = {etat.utilisateur_id: etat for etat in EtatCompte.objects.prefetch_related("formations")}
    pupitres = {}
    for pupitre in Pupitre.objets_actifs.filter(ensemble=ensemble).select_related("instrument"):
        pupitres.setdefault(pupitre.utilisateur_id, []).append(str(pupitre))
    lignes = []
    for compte in comptes():
        etat = etats.get(compte.pk)
        lignes.append(
            {
                "compte": compte,
                "administrateur": etat is not None and etat.administrateur,
                "voit": etat is not None and ensemble in etat.formations.all(),
                "createur": ensemble.cree_par_id == compte.pk,
                "pupitres": pupitres.get(compte.pk, []),
            }
        )
    adresse = reverse("web:acces_formation", args=[ensemble.uuid])
    if request.method == "POST":
        coches, vus = set(request.POST.getlist("comptes")), set(request.POST.getlist("vus"))
        demandes = []
        for ligne in lignes:
            compte = ligne["compte"]
            pk = str(compte.pk)
            if ligne["administrateur"] or (pk in coches) == (pk in vus) or (pk in coches) == ligne["voit"]:
                continue  # rien changé sur cette page, ou déjà fait ailleurs
            ouvertes = set(etats[compte.pk].formations.all()) if compte.pk in etats else set()
            demandes.append((compte, {"formations": ouvertes | {ensemble} if pk in coches else ouvertes - {ensemble}}))
        confirme = request.POST.get("confirme") == "1"
        changements, pertes = changer_avec_confirmation(demandes, par=request.user, confirme=confirme)
        if pertes:
            return demander_confirmation(request, pertes, adresse, **RETIRER_L_ACCES)
        annoncer(request, changements)
        return retour(request, adresse)
    return render(
        request,
        "web/formations/acces.html",
        {
            "ensemble": ensemble,
            "administrateurs": [ligne for ligne in lignes if ligne["administrateur"]],
            "utilisateurs": [ligne for ligne in lignes if not ligne["administrateur"]],
            "rubrique": "formations",
            "sujet_aide": "formations",
        },
    )
