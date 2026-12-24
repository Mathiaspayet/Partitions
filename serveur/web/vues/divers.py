"""« Il me manque », « Mon compte », réglages, corbeille, historique et aide (§8.1, §8.2, §8.3)."""
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.http import require_GET, require_http_methods

from bibliotheque import corbeille, droits, taches
from bibliotheque.models import Ensemble, Historique, Oeuvre, Partie, Profil, Reglage, Setlist, Tache

from .. import aide as aide_textes
from .. import ecritures, manquants as calcul_manquants
from ..formulaires import FormulaireProfil
from .outils import comptes, erreur, objet_ou_404, retour

SEUIL_DEFAUT = 0.9


@login_required
@require_GET
def manquants(request):
    donnees = calcul_manquants.oeuvres_manquantes(request.user)
    return render(request, "web/manquants.html", donnees | {"rubrique": "bibliotheque", "sujet_aide": "importer"})


# ---------------------------------------------------------------------------
# « Mon compte » (pour tous) et réglages (administrateur)
# ---------------------------------------------------------------------------


def _mon_profil(request, adresse):
    """(formulaire du profil ou None, réponse ou None) : le même formulaire sur « Mon compte » et dans Réglages."""
    profil = Profil.objets_actifs.filter(utilisateur=request.user).first()
    if profil is None:
        return None, None
    envoye = request.method == "POST" and request.POST.get("action") == "profil"
    formulaire = FormulaireProfil(request.POST if envoye else None, instance=profil)
    if not envoye or not formulaire.is_valid():
        return formulaire, None
    changes = ecritures.modifier(
        Profil.objets_actifs.get(pk=profil.pk),
        {"nom_affiche": formulaire.cleaned_data["nom_affiche"], "couleur": formulaire.cleaned_data["couleur"]},
        par=request.user, resume="Profil modifié ({champs}).",
    )
    return formulaire, retour(request, adresse, "Profil enregistré." if changes else "Rien n'a changé.")


@login_required
@require_GET
def plus(request):
    """Le reste du menu : ce qui ne tient pas dans la barre d'un téléphone (§8.2)."""
    from synchro.models import Appareil

    tablettes = droits.visibles(request.user, Appareil).filter(actif=True).count()
    return render(request, "web/plus.html", {"nb_tablettes": tablettes})


@login_required
@require_http_methods(["GET", "POST"])
def mon_compte(request):
    """Ce qui est à chacun : profil, mot de passe, tablettes, corbeille, historique."""
    formulaire, reponse = _mon_profil(request, reverse("web:mon_compte"))
    if reponse is not None:
        return reponse
    return render(
        request, "web/mon_compte.html", {"formulaire": formulaire, "rubrique": "compte", "sujet_aide": "ipad"},
        status=400 if request.method == "POST" else 200,
    )


@login_required
@require_http_methods(["GET", "POST"])
def reglages(request):
    if request.method == "GET" and not droits.est_administrateur(request.user):
        return redirect("web:mon_compte")  # ancienne adresse : tout ce qui est à lui est là
    return _reglages(request)


@droits.administrateur_requis
def _reglages(request):
    formulaire, reponse = _mon_profil(request, reverse("web:reglages"))
    if reponse is not None:
        return reponse
    seuil = Reglage.lire("seuil_validation_masse", SEUIL_DEFAUT)
    if request.method == "POST":
        if request.POST.get("action") == "seuil":
            adresse_import = reverse("web:reglages") + "#titre-import"
            try:
                valeur = round(float(request.POST.get("seuil", "").replace(",", ".")) / 100, 2)
            except ValueError:
                valeur = None
            if valeur is None or not 0.5 <= valeur <= 1:
                return erreur(request, adresse_import, "Le seuil n'a pas changé : écrivez un pourcentage entre 50 et 100.")
            Reglage.ecrire("seuil_validation_masse", valeur)
            from bibliotheque import historique

            historique.tracer("reglage", None, par=request.user, via="web",
                              resume=f"Seuil de « Valider les imports sûrs » réglé à {int(valeur * 100)} %.")
            return retour(request, adresse_import, "Seuil enregistré.")
    from connecteur.models import JetonOAuth
    from exploitation.views import constat
    from synchro.models import Appareil

    return render(
        request,
        "web/reglages.html",
        {
            "formulaire": formulaire,
            "seuil": int(round(float(seuil) * 100)),
            "comptes": comptes(),
            # La valeur actuelle de chaque rangée : on sait sans l'ouvrir.
            "nb_tablettes": Appareil.objects.filter(actif=True).count(),
            "nb_claude": JetonOAuth.objects.filter(
                rafraichissement_expire_le__gt=timezone.now(), utilisateur__is_active=True
            ).count(),
            "nb_corbeille": len(_elements_corbeille(request.user)),
            "etat": constat(),
            "rubrique": "reglages",
            "sujet_aide": "sauvegardes",
        },
        status=400 if request.method == "POST" else 200,
    )


# ---------------------------------------------------------------------------
# Corbeille
# ---------------------------------------------------------------------------


GENRES_CORBEILLE = {Oeuvre: "Morceau", Partie: "Partie", Ensemble: "Formation", Setlist: "Setlist"}


def _elements_corbeille(compte):
    """Toute la corbeille pour un administrateur ; pour un autre, ce qu'il a ajouté et peut restaurer (§4.7)."""
    from exploitation.outils import heure_texte

    regard = droits.Regard(compte)
    elements = []
    for modele in corbeille.MODELES_AFFICHES:
        lignes = modele.objects.filter(supprime=True, suppression_directe=True).order_by("-supprime_le")
        if not regard.administrateur:
            lignes = lignes.filter(**{"proprietaire" if modele is Setlist else "cree_par": regard.moi})
        for objet in lignes[:500]:
            if not regard.administrateur and not droits.peut_restaurer(regard, objet):
                continue
            elements.append(
                {
                    "objet": objet,
                    "type": objet.TYPE_SYNCHRO,
                    "nom": corbeille.nom_objet(objet, majuscule=True),
                    "titre": getattr(objet, "titre", "") or getattr(objet, "nom", "") or str(objet),
                    "genre": GENRES_CORBEILLE[modele],
                    "quand": objet.supprime_le,
                    "quand_texte": heure_texte(objet.supprime_le),
                    "lot": str(objet.lot_suppression) if objet.lot_suppression else "",
                }
            )
    elements.sort(key=lambda e: (e["quand"] is None, e["quand"]), reverse=True)
    return elements


MODELES_PAR_TYPE = {modele.TYPE_SYNCHRO: modele for modele in corbeille.MODELES_AFFICHES}


@login_required
@require_http_methods(["GET", "POST"])
def page_corbeille(request):
    adresse = reverse("web:corbeille")
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "restaurer":
            modele = MODELES_PAR_TYPE.get(request.POST.get("type"))
            if modele is None:
                return HttpResponseBadRequest("Type inconnu.")
            objet = objet_ou_404(modele.objects, request.POST.get("uuid"), supprime=True)
            corbeille.restaurer(objet, par=request.user, via="web")
            return retour(request, adresse, f"{corbeille.nom_objet(objet, majuscule=True)} est de retour.")
        if action == "vider":
            if not droits.est_administrateur(request.user):
                raise droits.ActionInterdite("Seul l'administrateur peut vider la corbeille. Rien n'a été effacé.")
            vus = set(request.POST.getlist("lots"))
            lots = sorted(vus & set(corbeille.lots_a_vider()))
            if not lots:
                return retour(request, adresse, "La corbeille est déjà vide (ou a changé) : rien à faire.", 30)
            taches.planifier("vider_corbeille", {"par": request.user.pk, "lots": lots}, priorite=3)
            return retour(
                request, adresse,
                "La corbeille va être vidée dans quelques instants. Les PDF ne sont jamais effacés : ils sont rangés dans le dossier « Corbeille » du NAS.",
            )
        return HttpResponseBadRequest("Action inconnue.")
    elements = _elements_corbeille(request.user)
    vidage = Tache.objects.filter(type="vider_corbeille").order_by("-cree_le", "-id").first()
    return render(
        request,
        "web/corbeille.html",
        {
            "elements": elements,
            "lots": sorted({e["lot"] for e in elements if e["lot"]} & set(corbeille.lots_a_vider())),
            "vidage": vidage,
            "rubrique": "reglages",
            "sujet_aide": "probleme",
        },
    )


# ---------------------------------------------------------------------------
# Historique
# ---------------------------------------------------------------------------

LIENS_OBJETS = {"oeuvre": "web:oeuvre", "ensemble": "web:ensemble", "setlist": "web:setlist"}
MODELES_LIENS = {"oeuvre": Oeuvre, "ensemble": Ensemble, "setlist": Setlist}


def _jour(moment):
    """Le titre d'un groupe : « Aujourd'hui », « Hier », « Lundi 21 décembre » (et l'année si ce n'est pas celle-ci)."""
    jour, aujourd_hui = timezone.localtime(moment).date(), timezone.localdate()
    ecart = (aujourd_hui - jour).days
    if ecart in (0, 1):
        return "Hier" if ecart else "Aujourd'hui"
    return date_format(jour, "l j F" if jour.year == aujourd_hui.year else "l j F Y").capitalize()


def _ajouter_liens(lignes, compte):
    """
    Le lien de chaque ligne vers sa fiche (oeuvre, formation, setlist). Un élément à la corbeille n'a
    plus de fiche : la ligne mène à la corbeille, avec « (à la corbeille) » ; un élément effacé pour de
    bon, ou que ce compte ne voit pas (plus), n'a pas de lien. Une requête par type, pour les 50 lignes de
    la page (constat WL-06).
    """
    lignes, regard = list(lignes), droits.Regard(compte)
    etats = {}
    for type_objet, modele in MODELES_LIENS.items():
        uuids = {ligne.objet_uuid for ligne in lignes if ligne.objet_type == type_objet and ligne.objet_uuid}
        if uuids:
            etats[type_objet] = dict(regard.visibles(modele).filter(uuid__in=uuids).values_list("uuid", "supprime"))
    for ligne in lignes:
        ligne.jour = _jour(ligne.quand)
        ligne.lien, ligne.a_la_corbeille = "", False
        nom = LIENS_OBJETS.get(ligne.objet_type)
        if not nom or not ligne.objet_uuid or ligne.objet_uuid not in etats.get(ligne.objet_type, {}):
            continue
        if etats[ligne.objet_type][ligne.objet_uuid]:
            ligne.lien, ligne.a_la_corbeille = reverse("web:corbeille"), True
        else:
            ligne.lien = reverse(nom, args=[ligne.objet_uuid])


@login_required
@require_GET
def historique(request):
    lignes = droits.visibles(request.user, Historique).select_related("utilisateur__profil", "appareil").order_by("-quand", "-id")
    filtres = {
        "via": request.GET.get("via", ""),
        "compte": request.GET.get("compte", ""),
        "objet": request.GET.get("objet", ""),
        "q": request.GET.get("q", "").strip(),
    }
    if filtres["via"] in Historique.Via.values:
        lignes = lignes.filter(via=filtres["via"])
    if filtres["compte"].isdigit():
        lignes = lignes.filter(utilisateur_id=int(filtres["compte"]))
    if filtres["objet"]:
        try:
            lignes = lignes.filter(objet_uuid=filtres["objet"])
        except Exception:  # noqa: BLE001 - uuid illisible : aucun filtre
            filtres["objet"] = ""
    if filtres["q"]:
        lignes = lignes.filter(resume__icontains=filtres["q"])
    page = Paginator(lignes, 50).get_page(request.GET.get("page"))
    _ajouter_liens(page.object_list, request.user)
    parametres = request.GET.copy()
    parametres.pop("page", None)
    return render(
        request,
        "web/historique.html",
        {
            "page": page,
            "filtres": filtres,
            "vias": Historique.Via.choices,
            "comptes": comptes(request.user) if droits.est_administrateur(request.user) else [],
            "parametres": parametres.urlencode(),
            "rubrique": "reglages",
            "sujet_aide": "probleme",
        },
    )


# ---------------------------------------------------------------------------
# Aide
# ---------------------------------------------------------------------------


@login_required
@require_GET
def aide(request):
    return render(request, "web/aide/index.html", {"sujets": aide_textes.sujets(), "rubrique": "aide"})


@login_required
@require_GET
def aide_sujet(request, sujet):
    page = aide_textes.page(sujet)
    if page is None:
        raise Http404("Cette page d'aide n'existe pas.")
    return render(
        request,
        "web/aide/sujet.html",
        {"page": page, "sujets": aide_textes.sujets(), "sujet_aide": sujet, "rubrique": "aide"},
    )
