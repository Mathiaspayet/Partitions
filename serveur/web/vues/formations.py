"""
Formations (web:ensembles, web:ensemble), architecture §8.3 : ce que joue une formation, présenté comme dans
l'appli (morceaux en cours puis archivés, parties en boutons : web.repertoire), et sa gestion en dessous (membres et
pupitres, répertoire et statuts). Qui voit et qui change quoi vient de bibliotheque.droits.
"""
from functools import partial
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from bibliotheque import corbeille, droits
from bibliotheque.models import Ensemble, MorceauArchive, Oeuvre, Pupitre, Repertoire, Transposition

from .. import ecritures, repertoire
from ..correspondances import TACET, Correspondances
from ..formulaires import FormulaireEnsemble, FormulairePupitre
from ..mode import est_en_mode_jeu
from .confirmer import JETER_LA_FORMATION, RETIRER_DU_REPERTOIRE, confirmer_les_pertes
from .outils import (
    EcritureRefusee, comptes, erreur, est_htmx, fragment, maintenant_lu, objet_ou_404, retour, retour_fiche, visibles,
)


@login_required
@require_http_methods(["GET", "POST"])
def ensembles(request):
    formulaire = FormulaireEnsemble(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if formulaire.is_valid():
            ensemble = ecritures.creer_ensemble(formulaire.champs(), par=request.user)
            return retour(
                request, reverse("web:ensemble", args=[ensemble.uuid]),
                f"Formation « {ensemble.nom} » créée. Dites maintenant ce que vous y jouez.",
            )
    liste = visibles(request, Ensemble).annotate(
        nb_oeuvres=Count("repertoire", filter=Q(repertoire__supprime=False), distinct=True),
    ).order_by("archive", "nom")
    pupitres = {}
    for pupitre in Pupitre.objets_actifs.select_related("utilisateur__profil", "instrument"):
        pupitres.setdefault(pupitre.ensemble_id, []).append(pupitre)
    ranges = set(MorceauArchive.objets_actifs.filter(utilisateur=request.user).values_list("ensemble", "oeuvre"))
    archives = {}
    if ranges:
        for paire in Repertoire.objets_actifs.values_list("ensemble", "oeuvre"):
            if paire in ranges:
                archives[paire[0]] = archives.get(paire[0], 0) + 1
    actives, archivees = [], []
    for ensemble in liste:
        ensemble.liste_pupitres = pupitres.get(ensemble.pk, [])
        ensemble.nb_archives = archives.get(ensemble.pk, 0)
        ensemble.nb_en_cours = ensemble.nb_oeuvres - ensemble.nb_archives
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


# ---------------------------------------------------------------------------
# Une formation
# ---------------------------------------------------------------------------


def _lignes(ensemble):
    return list(
        Repertoire.objets_actifs.filter(ensemble=ensemble).select_related("oeuvre", "ensemble").order_by("oeuvre__titre_tri", "pk")
    )


def _demande(request):
    """La recherche écrite dans l'adresse (?q=) : sans JavaScript, ou au retour d'une partition."""
    return (request.GET.get("q") or "").strip()[:200]


def _contexte_morceaux(request, ensemble, lignes, correspondances):
    """De quoi afficher web/formations/_morceaux.html (seul rechargé quand on archive ou change un favori)."""
    demande = _demande(request)
    return {
        "ensemble": ensemble,
        "nb_repertoire": len(lignes),
        "demande": demande,
        "affichage": repertoire.affichage_retenu(request),
        "morceaux": repertoire.morceaux_de_la_formation(
            request.user, ensemble, lignes, correspondances, repertoire.choix_retenu(request), demande
        ),
    }


def _formulaire_pupitre(request, donnees=None):
    """Un simple utilisateur n'ajoute de pupitre qu'à lui-même (droits.peut_ajouter_pupitre)."""
    formulaire = FormulairePupitre(donnees, initial={"utilisateur": request.user.pk}, pour=request.user)
    if not droits.est_administrateur(request.user):
        champ = formulaire.fields["utilisateur"]
        champ.queryset = champ.queryset.filter(pk=request.user.pk)
        champ.empty_label = None
    return formulaire


def _contexte_gestion(request, ensemble, lignes, correspondances):
    """Sous les morceaux : les membres et leurs pupitres, puis le statut et la partie de chacun, ligne par ligne."""
    regard = droits.Regard(request.user)
    par_compte = {}
    for pupitre in Pupitre.objets_actifs.filter(ensemble=ensemble).select_related("ensemble", "instrument"):
        pupitre.retirable = droits.peut_supprimer(regard, pupitre)
        par_compte.setdefault(pupitre.utilisateur_id, []).append(pupitre)
    tous = comptes()
    membres = [{"compte": c, "pupitres": par_compte.get(c.pk, [])} for c in tous if c.pk in par_compte or c.pk == request.user.pk]
    oeuvres = [ligne.oeuvre for ligne in lignes]
    trouvees = [(c, correspondances.parties_de(c, oeuvres, ensemble)) for c in tous if c.pk in par_compte]
    for ligne in lignes:
        ligne.modifiable = droits.peut_supprimer(regard, ligne)  # la retirer, ou changer son statut pour tous
        ligne.parties = [
            {"compte": compte, "partie": None if partie in (None, TACET) else partie, "tacet": partie == TACET}
            for compte, partie in ((compte, parties[ligne.oeuvre_id]) for compte, parties in trouvees)
        ]
    deja = {ligne.oeuvre_id for ligne in lignes}
    return {
        "membres": membres,
        "mes_pupitres": par_compte.get(request.user.pk, []),
        "lignes": lignes,
        "peut_modifier": droits.peut_modifier_formation(request.user, ensemble),
        # Seul un administrateur ouvre une formation à d'autres, dans la page Comptes.
        "vue_par": [c for c in tous if droits.est_visible(c, ensemble)] if regard.administrateur else None,
        "oeuvres_a_ajouter": regard.visibles(Oeuvre).filter(supprime=False).exclude(pk__in=deja).order_by("titre_tri"),
        "statuts": Repertoire.Statut.choices,
    }


def _page(request, ensemble, *, status=200, **autres):
    lignes = _lignes(ensemble)
    correspondances = Correspondances([ligne.oeuvre for ligne in lignes])
    morceaux = _contexte_morceaux(request, ensemble, lignes, correspondances)
    contexte = {
        **morceaux,
        "carre": repertoire.carre(ensemble),
        "formations": repertoire.formations_du_menu(request.user, ensemble),
        # En administration, on gère aussi des groupes où l'on ne joue pas : rien à demander, sauf dans le sien, ou
        # tant qu'on n'a dit nulle part ce qu'on joue (la page Comptes le promet au nouveau compte).
        "inviter_pupitre": not morceaux["morceaux"]["avec_pupitre"] and not ensemble.archive
        and (est_en_mode_jeu(request) or ensemble.cree_par_id == request.user.pk
             or not Pupitre.objets_actifs.filter(utilisateur=request.user).exists()),
        **_contexte_gestion(request, ensemble, lignes, correspondances),
        "formulaire": FormulaireEnsemble(instance=ensemble),
        "formulaire_pupitre": _formulaire_pupitre(request),
        "rubrique": "formations",
        "sujet_aide": "formations",
        **autres,
    }
    return render(request, "web/formations/detail.html", contexte, status=status)


@login_required
@require_http_methods(["GET", "POST"])
def ensemble(request, uuid):
    objet = get_object_or_404(visibles(request, Ensemble), uuid=uuid)
    adresse = reverse("web:ensemble", args=[objet.uuid])
    if request.method == "POST":
        try:
            return _action(request, objet, adresse)
        except EcritureRefusee as refus:
            if est_htmx(request):
                return JsonResponse({"message": str(refus)}, status=400)
            return erreur(request, adresse, str(refus))
    if "instruments" in request.GET or "affichage" in request.GET:
        # Retenu sur l'appareil, puis l'adresse redevient simple ; seule la recherche en cours y reste.
        demande = _demande(request)
        reponse = redirect(adresse + (f"?{urlencode({'q': demande})}" if demande else ""))
        if "instruments" in request.GET:
            repertoire.retenir_choix(request, reponse, request.GET["instruments"], adresse)
        if "affichage" in request.GET:
            repertoire.retenir_affichage(request, reponse, request.GET["affichage"])
        return reponse
    return _page(request, objet, ouvrir_pupitre="pupitre" in request.GET)  # « Choisir mon instrument » (setlist)


def _reponse_morceaux(request, objet, adresse, oeuvre, *, bandeau=None, message):
    """Après « Archiver » ou « Ajouter aux favoris » : la liste seule (htmx), sinon la page, au même morceau."""
    if not est_htmx(request):
        return retour(request, f"{adresse}#morceau-{oeuvre.uuid}", message)
    lu_a = maintenant_lu()
    lignes = _lignes(objet)
    contexte = _contexte_morceaux(request, objet, lignes, Correspondances([ligne.oeuvre for ligne in lignes]))
    return fragment(
        request, "web/formations/_morceaux.html", {**contexte, "avec_bandeau": True, "bandeau": bandeau}, lu_a=lu_a
    )


def _action(request, objet, adresse):
    action = request.POST.get("action")
    par = request.user
    if action == "archiver_morceau":  # pour cette personne seulement, dans cette formation
        oeuvre = objet_ou_404(visibles(request, Oeuvre), request.POST.get("oeuvre"))
        bandeau = repertoire.basculer_archive(
            par, objet, oeuvre, request.POST.get("archive") == "1", annulation=request.POST.get("annulation") == "1"
        )
        return _reponse_morceaux(request, objet, adresse, oeuvre, bandeau=bandeau, message=bandeau["texte"])

    if action == "favori":
        oeuvre = objet_ou_404(visibles(request, Oeuvre), request.POST.get("oeuvre"))
        favori = ecritures.changer_favori(par, oeuvre, request.POST.get("favori") == "1", par=par)
        message = f"« {oeuvre.titre} » {'ajoutée à' if favori else 'retirée de'} vos favoris."
        return _reponse_morceaux(request, objet, adresse, oeuvre, message=message)

    if action == "modifier":
        droits.verifier_formation(par, objet)
        formulaire = FormulaireEnsemble(request.POST, instance=Ensemble.objets_actifs.get(pk=objet.pk))
        if not formulaire.is_valid():
            return _page(request, objet, status=400, formulaire=formulaire, ouvrir_fiche=True)
        # Seuls les champs changés sur cette page s'écrivent (base = valeurs affichées à son ouverture, §8.2).
        changes = ecritures.modifier(
            objet, formulaire.champs(), par=par, base=formulaire.base(), resume=f"Formation « {objet.nom} » modifiée ({{champs}})."
        )
        return retour_fiche(request, adresse, formulaire, changes, enregistree="Formation enregistrée.")

    if action == "archiver":
        droits.verifier_formation(par, objet)
        archive = request.POST.get("archive") == "1"
        ecritures.modifier(
            objet, {"archive": archive}, par=par,
            resume=f"Formation « {objet.nom} » {'archivée' if archive else 'sortie des archives'}.",
        )
        return retour(request, adresse, "Formation archivée : elle ne compte plus dans « Il me manque »." if archive else "Formation de nouveau active.")

    if action == "pupitre":
        if not droits.est_administrateur(par) and request.POST.get("utilisateur") != str(par.pk):
            raise droits.ActionInterdite(droits.PUPITRE_POUR_SOI)  # la liste ne propose que soi : une page trafiquée
        formulaire = _formulaire_pupitre(request, request.POST)
        if not formulaire.is_valid():
            return _page(request, objet, status=400, formulaire_pupitre=formulaire, ouvrir_pupitre=True)
        d = formulaire.cleaned_data
        droits.verifier_pupitre(par, objet, d["utilisateur"])
        mien = d["utilisateur"] == par and not Pupitre.objets_actifs.filter(utilisateur=par, ensemble=objet).exists()
        ecritures.ajouter_pupitre(
            objet, d["utilisateur"], d["instrument"],
            transposition=d["transposition"] or "", cle=d["cle"] or "", pupitre=d["pupitre"] or "",
            principal=d["principal"], par=par,
        )
        if mien:  # le premier : en haut de la page, chaque morceau montre maintenant sa partie
            return retour(request, adresse, "C'est noté : Partitions ouvre maintenant votre partie.")
        return retour(request, adresse + "#membres", "Pupitre ajouté.")

    if action == "retirer_pupitre":
        pupitre = objet_ou_404(Pupitre.objets_actifs, request.POST.get("pupitre"), ensemble=objet)
        ecritures.retirer_pupitre(pupitre, par=par)
        return retour(request, adresse + "#membres", "Pupitre retiré.")

    if action == "ajouter_oeuvre":
        oeuvre = objet_ou_404(visibles(request, Oeuvre), request.POST.get("oeuvre"))
        repertoire.verifier_statut(par, objet, oeuvre)  # déjà au répertoire : ce serait changer son statut
        ecritures.mettre_au_repertoire(objet, oeuvre, request.POST.get("statut") or Repertoire.Statut.ACTUEL, par=par)
        return retour(request, adresse + "#gestion-repertoire", f"« {oeuvre.titre} » ajoutée au répertoire.")

    if action == "statut":
        ligne = objet_ou_404(Repertoire.objets_actifs.select_related("oeuvre"), request.POST.get("ligne"), ensemble=objet)
        statut = request.POST.get("statut")
        if statut == "retirer":
            retirer = partial(ecritures.retirer_du_repertoire, ligne, par=par)
            a_confirmer = confirmer_les_pertes(request, retirer, adresse + "#gestion-repertoire", RETIRER_DU_REPERTOIRE)
            return a_confirmer or retour(
                request, adresse + "#gestion-repertoire",
                f"« {ligne.oeuvre.titre} » retirée du répertoire (elle reste dans la bibliothèque).",
            )
        repertoire.verifier_statut(par, objet, ligne.oeuvre)
        ecritures.mettre_au_repertoire(objet, ligne.oeuvre, statut, par=par)
        return retour(request, adresse + "#gestion-repertoire", "Statut enregistré.")

    if action == "corbeille":
        jeter = partial(corbeille.mettre_a_la_corbeille, objet, par=par, via="web")
        return confirmer_les_pertes(request, jeter, adresse, JETER_LA_FORMATION) or retour(
            request, reverse("web:ensembles"),
            f"Formation « {objet.nom} » mise à la corbeille, avec ses pupitres et son répertoire. Les œuvres restent dans la bibliothèque.",
        )
    return HttpResponseBadRequest("Action inconnue.")


TRANSPOSITIONS = dict(Transposition.choices)
