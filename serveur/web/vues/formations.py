"""Formations (web:ensembles, web:ensemble) : membres et pupitres, répertoire et statuts (§8.3)."""
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from bibliotheque import corbeille, droits
from bibliotheque.models import Ensemble, Oeuvre, Pupitre, Repertoire, Transposition

from .. import ecritures
from ..correspondances import TACET, Correspondances
from ..formulaires import FormulaireEnsemble, FormulairePupitre
from .outils import EcritureRefusee, comptes, erreur, objet_ou_404, retour, retour_fiche


@login_required
@require_http_methods(["GET", "POST"])
def ensembles(request):
    formulaire = FormulaireEnsemble(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if formulaire.is_valid():
            ensemble = ecritures.creer_ensemble(formulaire.champs(), par=request.user)
            return retour(
                request, reverse("web:ensemble", args=[ensemble.uuid]),
                f"Formation « {ensemble.nom} » créée. Ajoutez maintenant vos pupitres.",
            )
    liste = Ensemble.objets_actifs.annotate(
        nb_oeuvres=Count("repertoire", filter=Q(repertoire__supprime=False), distinct=True),
        nb_pupitres=Count("pupitres", filter=Q(pupitres__supprime=False), distinct=True),
    ).order_by("archive", "nom")
    pupitres = {}
    for pupitre in Pupitre.objets_actifs.select_related("utilisateur__profil", "instrument"):
        pupitres.setdefault(pupitre.ensemble_id, []).append(pupitre)
    actives, archivees = [], []
    for ensemble in liste:
        ensemble.liste_pupitres = pupitres.get(ensemble.pk, [])
        (archivees if ensemble.archive else actives).append(ensemble)
    return render(
        request,
        "web/formations/liste.html",
        {
            "actives": actives,
            "archivees": archivees,
            "formulaire": formulaire,
            "ouvrir_creation": request.method == "POST",
            "rubrique": "formations",
            "sujet_aide": "formations",
        },
        status=400 if request.method == "POST" else 200,
    )


def _contexte(request, ensemble, *, formulaire=None, formulaire_pupitre=None):
    regard = droits.Regard(request.user)
    lignes = list(
        Repertoire.objets_actifs.filter(ensemble=ensemble).select_related("oeuvre", "ensemble").order_by("oeuvre__titre_tri")
    )
    correspondances = Correspondances([ligne.oeuvre for ligne in lignes])
    membres = []
    pupitres = list(Pupitre.objets_actifs.filter(ensemble=ensemble).select_related("instrument", "utilisateur__profil"))
    tous = comptes()
    for compte in tous:
        siens = [p for p in pupitres if p.utilisateur_id == compte.pk]
        for pupitre in siens:
            pupitre.peut_retirer = droits.peut_supprimer(regard, pupitre)
        membres.append({"compte": compte, "pupitres": siens})
    groupes = {statut: [] for statut, _ in Repertoire.Statut.choices}
    for ligne in lignes:
        ligne.peut_retirer = droits.peut_supprimer(regard, ligne)
        ligne.parties = []
        for compte in tous:
            if not any(p.utilisateur_id == compte.pk for p in pupitres):
                continue
            trouvee = correspondances.partie(compte, ligne.oeuvre, ensemble)
            ligne.parties.append(
                {"compte": compte, "partie": None if trouvee in (None, TACET) else trouvee, "tacet": trouvee == TACET}
            )
        groupes.setdefault(ligne.statut, []).append(ligne)
    deja = {ligne.oeuvre_id for ligne in lignes}
    formulaire_pupitre = formulaire_pupitre or FormulairePupitre(initial={"utilisateur": request.user.pk})
    if not regard.administrateur:  # un pupitre pour soi seulement (§4.7)
        champ = formulaire_pupitre.fields["utilisateur"]
        champ.queryset = champ.queryset.filter(pk=request.user.pk)
    return {
        "ensemble": ensemble,
        "membres": membres,
        "groupes": [(statut, libelle, groupes.get(statut, [])) for statut, libelle in Repertoire.Statut.choices],
        "nb_repertoire": len(lignes),
        "oeuvres_a_ajouter": Oeuvre.objets_actifs.exclude(pk__in=deja).order_by("titre_tri"),
        "statuts": Repertoire.Statut.choices,
        # Droits (§4.7) : fiche et archivage, corbeille ; ce qui est impossible n'est pas proposé.
        "peut_modifier": droits.peut_modifier_formation(regard, ensemble),
        "peut_supprimer": droits.peut_supprimer(regard, ensemble),
        "formulaire": formulaire or FormulaireEnsemble(instance=ensemble),
        "formulaire_pupitre": formulaire_pupitre,
        "rubrique": "formations",
        "sujet_aide": "formations",
    }


@login_required
@require_http_methods(["GET", "POST"])
def ensemble(request, uuid):
    objet = get_object_or_404(Ensemble.objets_actifs, uuid=uuid)
    adresse = reverse("web:ensemble", args=[objet.uuid])
    if request.method == "POST":
        try:
            return _action(request, objet, adresse)
        except EcritureRefusee as refus:
            return erreur(request, adresse, str(refus))
    return render(request, "web/formations/detail.html", _contexte(request, objet))


def _action(request, objet, adresse):
    action = request.POST.get("action")
    par = request.user
    if action in ("modifier", "archiver"):
        droits.verifier_formation(par, objet)
    if action == "modifier":
        formulaire = FormulaireEnsemble(request.POST, instance=Ensemble.objets_actifs.get(pk=objet.pk))
        if not formulaire.is_valid():
            contexte = _contexte(request, objet, formulaire=formulaire)
            contexte["ouvrir_fiche"] = True
            return render(request, "web/formations/detail.html", contexte, status=400)
        # Seuls les champs changés sur cette page s'écrivent (base = valeurs affichées à son ouverture, §8.2).
        changes = ecritures.modifier(
            objet, formulaire.champs(), par=par, base=formulaire.base(), resume=f"Formation « {objet.nom} » modifiée ({{champs}})."
        )
        return retour_fiche(request, adresse, formulaire, changes, enregistree="Formation enregistrée.")

    if action == "archiver":
        archive = request.POST.get("archive") == "1"
        ecritures.modifier(
            objet, {"archive": archive}, par=par,
            resume=f"Formation « {objet.nom} » {'archivée' if archive else 'sortie des archives'}.",
        )
        return retour(request, adresse, "Formation archivée : elle ne compte plus dans « Il me manque »." if archive else "Formation de nouveau active.")

    if action == "pupitre":
        formulaire = FormulairePupitre(request.POST)
        if not formulaire.is_valid():
            contexte = _contexte(request, objet, formulaire_pupitre=formulaire)
            contexte["ouvrir_pupitre"] = True
            return render(request, "web/formations/detail.html", contexte, status=400)
        d = formulaire.cleaned_data
        ecritures.ajouter_pupitre(
            objet, d["utilisateur"], d["instrument"],
            transposition=d["transposition"] or "", cle=d["cle"] or "", pupitre=d["pupitre"] or "",
            principal=d["principal"], par=par,
        )
        return retour(request, adresse + "#membres", "Pupitre ajouté.")

    if action == "retirer_pupitre":
        pupitre = objet_ou_404(Pupitre.objets_actifs, request.POST.get("pupitre"), ensemble=objet)
        ecritures.retirer_pupitre(pupitre, par=par)
        return retour(request, adresse + "#membres", "Pupitre retiré.")

    if action == "ajouter_oeuvre":
        oeuvre = objet_ou_404(Oeuvre.objets_actifs, request.POST.get("oeuvre"))
        ecritures.mettre_au_repertoire(objet, oeuvre, request.POST.get("statut") or Repertoire.Statut.ACTUEL, par=par)
        return retour(request, adresse + "#repertoire", f"« {oeuvre.titre} » ajoutée au répertoire.")

    if action == "statut":
        ligne = objet_ou_404(Repertoire.objets_actifs.select_related("oeuvre"), request.POST.get("ligne"), ensemble=objet)
        statut = request.POST.get("statut")
        if statut == "retirer":
            ecritures.retirer_du_repertoire(ligne, par=par)
            return retour(request, adresse + "#repertoire", f"« {ligne.oeuvre.titre} » retirée du répertoire (elle reste dans la bibliothèque).")
        ecritures.mettre_au_repertoire(objet, ligne.oeuvre, statut, par=par)
        return retour(request, adresse + "#repertoire", "Statut enregistré.")

    if action == "corbeille":
        corbeille.mettre_a_la_corbeille(objet, par=par, via="web")
        return retour(
            request, reverse("web:ensembles"),
            f"Formation « {objet.nom} » mise à la corbeille, avec ses pupitres et son répertoire. Les œuvres restent dans la bibliothèque.",
        )
    return HttpResponseBadRequest("Action inconnue.")


TRANSPOSITIONS = dict(Transposition.choices)
