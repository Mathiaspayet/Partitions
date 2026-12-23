"""
Livrets (web:livret, web:livret_oeuvre), export annoté (web:exporter_annote) et téléchargement des
PDF rangés dans Exports/ (web:telecharger, aussi pour la feuille de setlist), §8.3.

Le PDF est fabriqué par le worker (tâches livret_setlist et exporter_annote), le seul à écrire
dans la bibliothèque ; la page suit la tâche (htmx) puis propose le téléchargement (web:telecharger).
"""
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods

from bibliotheque import droits, fichiers, taches
from bibliotheque.models import Oeuvre, Partie, Setlist, Tache

from ..correspondances import TACET, Correspondances
from .outils import compte_du_profil, comptes, est_htmx, nom_compte, retour, visibles

NB_TACHES_AFFICHEES = 5


def _taches(type_tache, cle, valeur, utilisateur):
    """Les dernières tâches de ce type pour cet objet et ce compte (la plus récente d'abord)."""
    resultat = []
    for tache in Tache.objects.filter(type=type_tache).order_by("-cree_le", "-id")[:200]:
        parametres = tache.parametres or {}
        if parametres.get(cle) == valeur and parametres.get("utilisateur") == utilisateur.pk:
            resultat.append(tache)
            if len(resultat) >= NB_TACHES_AFFICHEES:
                break
    for tache in resultat:
        chemin = (tache.resultat or {}).get("chemin") if isinstance(tache.resultat, dict) else None
        tache.chemin = chemin
        tache.nom_fichier = Path(chemin).name if chemin else ""
        tache.remplace = bool(isinstance(tache.resultat, dict) and tache.resultat.get("remplace_par"))
    return resultat


def _avec_annotations(tache):
    """Ce PDF montre-t-il les annotations du compte pour qui il est fait ?"""
    return tache.type == "exporter_annote" or bool((tache.parametres or {}).get("annotations", True))


def _oeuvres_nommees(tache):
    """Les uuid (texte) des morceaux nommés dans ce PDF ; fabriqué avant que ce soit noté : tous ceux de son objet."""
    resultat = tache.resultat if isinstance(tache.resultat, dict) else {}
    if "oeuvres" in resultat:
        return set(resultat["oeuvres"])
    parametres = tache.parametres or {}
    if parametres.get("oeuvre"):
        return {parametres["oeuvre"]}
    if parametres.get("partie"):
        return {str(uuid) for uuid in Partie.objects.filter(uuid=parametres["partie"]).values_list("oeuvre__uuid", flat=True)}
    setlist = Setlist.objects.filter(uuid=parametres.get("setlist")).first()
    elements = (setlist.elements or []) if setlist is not None else []
    return {e["oeuvre"] for e in elements if e.get("type") == "oeuvre" and e.get("oeuvre")}


def peut_ouvrir(compte, tache):
    """
    Un PDF d'export se télécharge par ceux qui voient ce qu'il contient (§4.7) : la feuille d'une setlist, par
    ceux qui voient la setlist ; un livret, par le cercle de son compte ; sans annotations, aussi par un
    administrateur (il voit tout, sauf ce que les autres écrivent). Et seulement si on voit encore tous les
    morceaux nommés dedans : une formation refermée depuis reste cachée, même dans un PDF déjà fabriqué.
    """
    regard = droits.Regard(compte)
    parametres = tache.parametres or {}
    if tache.type == "feuille_setlist":
        permis = regard.visibles(Setlist).filter(uuid=parametres.get("setlist")).exists()
    else:
        permis = parametres.get("utilisateur") in regard.cercle or (regard.administrateur and not _avec_annotations(tache))
    if not permis or regard.administrateur:
        return permis
    nommees = _oeuvres_nommees(tache)
    return regard.visibles(Oeuvre).filter(uuid__in=nommees).count() == len(nommees)


def _page(request, *, modele_tache, cle, valeur, utilisateur, contexte, gabarit="web/exports/livret.html"):
    """GET : la page et ses tâches ; POST : planifie une nouvelle fabrication (sans doublon en attente)."""
    partage = utilisateur.pk in droits.cercle(request.user)  # sinon : son livret, sans ce qu'il a écrit dessus
    if request.method == "POST":
        en_cours = [t for t in _taches(modele_tache, cle, valeur, utilisateur) if t.etat in (Tache.Etat.ATTENTE, Tache.Etat.EN_COURS)]
        if not en_cours:
            parametres = {cle: valeur, "utilisateur": utilisateur.pk, "par": request.user.pk}
            if modele_tache == "livret_setlist":
                parametres["annotations"] = partage and request.POST.get("annotations") == "1"
            taches.planifier(modele_tache, parametres, priorite=3)
        return retour(request, request.path, "C'est parti : le PDF sera prêt dans quelques instants.")
    liste = [t for t in _taches(modele_tache, cle, valeur, utilisateur) if partage or not _avec_annotations(t)]
    for tache in liste:
        tache.cachee = tache.etat == Tache.Etat.TERMINEE and not peut_ouvrir(request.user, tache)
    contexte["avec_annotations"] = contexte["avec_annotations"] and partage
    contexte |= {
        "taches": liste,
        "en_cours": any(t.etat in (Tache.Etat.ATTENTE, Tache.Etat.EN_COURS) for t in liste),
        "compte": utilisateur,
        "nom_compte": nom_compte(utilisateur),
        "autres_comptes": [c for c in comptes(request.user) if c.pk != utilisateur.pk],
    }
    if est_htmx(request):
        # La liste rechargée toutes les 2 s remet aussi à jour le bouton (hors bande) : il se réactive
        # quand le PDF est prêt, sans recharger la page.
        return render(request, "web/exports/_taches.html", contexte | {"oob": True})
    return render(request, gabarit, contexte)


@login_required
@require_http_methods(["GET", "POST"])
def livret(request, uuid, utilisateur):
    setlist = get_object_or_404(visibles(request, Setlist).select_related("ensemble"), uuid=uuid)
    compte = compte_du_profil(utilisateur, pour=request.user)
    return _page(
        request, modele_tache="livret_setlist", cle="setlist", valeur=str(setlist.uuid), utilisateur=compte,
        contexte={
            "objet": setlist, "titre": f"Livret de « {setlist.titre} »", "retour": reverse("web:setlist", args=[setlist.uuid]),
            "nom_vue": "web:livret", "avec_annotations": True, "rubrique": "setlists", "sujet_aide": "ipad",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def livret_oeuvre(request, uuid, utilisateur):
    oeuvre = get_object_or_404(visibles(request, Oeuvre), uuid=uuid)
    compte = compte_du_profil(utilisateur, pour=request.user)
    trouvee = Correspondances([oeuvre]).partie(compte, oeuvre)
    return _page(
        request, modele_tache="livret_setlist", cle="oeuvre", valeur=str(oeuvre.uuid), utilisateur=compte,
        contexte={
            "objet": oeuvre, "titre": f"Livret de « {oeuvre.titre} »", "retour": reverse("web:oeuvre", args=[oeuvre.uuid]),
            "nom_vue": "web:livret_oeuvre", "avec_annotations": True, "partie": None if trouvee in (None, TACET) else trouvee,
            "sans_partie": trouvee in (None, TACET), "rubrique": "bibliotheque", "sujet_aide": "ipad",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def exporter_annote(request, uuid):
    partie = get_object_or_404(visibles(request, Partie).select_related("oeuvre", "fichier", "instrument"), uuid=uuid)
    return _page(
        request, modele_tache="exporter_annote", cle="partie", valeur=str(partie.uuid), utilisateur=request.user,
        contexte={
            "objet": partie, "partie": partie, "titre": f"Export annoté de « {partie.oeuvre.titre} »",
            "retour": reverse("web:oeuvre", args=[partie.oeuvre.uuid]), "nom_vue": "web:exporter_annote",
            "avec_annotations": False, "rubrique": "bibliotheque", "sujet_aide": "ipad",
        },
    )


@login_required
@require_GET
def telecharger(request, pk):
    """Le PDF fabriqué par une tâche de livret ou d'export (seulement sous Exports/)."""
    tache = get_object_or_404(
        Tache, pk=pk, type__in=("livret_setlist", "exporter_annote", "feuille_setlist"), etat=Tache.Etat.TERMINEE
    )
    if not peut_ouvrir(request.user, tache):
        raise Http404("Fichier inconnu.")
    chemin = (tache.resultat or {}).get("chemin") if isinstance(tache.resultat, dict) else None
    if not chemin or not str(chemin).startswith("Exports/"):
        raise Http404("Fichier inconnu.")
    try:
        absolu = fichiers.chemin_absolu(chemin)
    except Exception as refus:  # noqa: BLE001 - chemin hors de la bibliothèque : refusé
        raise Http404("Fichier inconnu.") from refus
    racine = Path(settings.PARTITIONS_BIBLIOTHEQUE).resolve()
    if not absolu.resolve().is_relative_to(racine) or not absolu.is_file():
        if (tache.resultat or {}).get("remplace_par"):
            raise Http404("Ce PDF a été remplacé par un plus récent : téléchargez le dernier de la liste.")
        raise Http404("Ce fichier n'est plus sur le NAS : fabriquez-le à nouveau.")
    return FileResponse(open(absolu, "rb"), as_attachment=True, filename=absolu.name, content_type="application/pdf")
