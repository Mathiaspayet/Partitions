"""
Bibliothèque (web:bibliotheque), fiche d'une œuvre (web:oeuvre) et remplacement d'une partie
(web:partie_remplacer). Toutes les écritures passent par web.ecritures, bibliotheque.corbeille ou
web.remplacements (§9).
"""
from datetime import timedelta
from functools import partial

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_http_methods

from bibliotheque import corbeille, droits, parties as versions, transposition
from bibliotheque.models import ChoixPartie, Ensemble, Favori, Oeuvre, Partie, Pupitre, Repertoire, Tache
from importation import dates, pages_doubles
from importation.services import ImportRefuse

from .. import ecritures, recherche, remplacements, repertoire
from ..correspondances import TACET, Correspondances
from ..formulaires import FormulaireNouvelleOeuvre, FormulaireOeuvre, FormulairePartie, FormulaireRemplacement
from ..mode import est_en_mode_jeu
from .confirmer import JETER_LE_MORCEAU, RETIRER_DU_REPERTOIRE, confirmer_les_pertes
from .outils import (
    EcritureRefusee, comptes, erreur, est_htmx, fragment, maintenant_lu, objet_ou_404, retour, retour_fiche, visibles,
)


# ---------------------------------------------------------------------------
# Bibliothèque
# ---------------------------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def bibliotheque(request):
    if request.method == "POST":
        formulaire = FormulaireNouvelleOeuvre(request.POST)
        if formulaire.is_valid():
            oeuvre = ecritures.creer_oeuvre(formulaire.cleaned_data, par=request.user)
            return retour(request, reverse("web:oeuvre", args=[oeuvre.uuid]), f"Œuvre « {oeuvre.titre} » créée.")
        return erreur(request, reverse("web:bibliotheque"), "Pour créer un morceau, donnez au moins son titre.")
    criteres = recherche.Criteres.depuis(request.GET)
    resultats = recherche.chercher(criteres, request.user)
    page = Paginator(resultats, recherche.PAR_PAGE).get_page(request.GET.get("page"))
    parametres = request.GET.copy()
    parametres.pop("page", None)
    filtres = recherche.choix_des_filtres(request.user)
    contexte = {
        "criteres": criteres,
        "page": page,
        "nb_resultats": len(resultats),
        "parametres": parametres.urlencode(),
        "filtres": filtres,
        "poses": recherche.filtres_poses(criteres, filtres, request.GET),
        "fragment": est_htmx(request),
        "formulaire_oeuvre": FormulaireNouvelleOeuvre(),
        "rubrique": "bibliotheque",
        "sujet_aide": "importer",
    }
    reponse = render(request, "web/bibliotheque/_resultats.html" if contexte["fragment"] else "web/bibliotheque/liste.html", contexte)
    # Même adresse, deux réponses : sans cela, « Retour » du navigateur montrerait les résultats seuls, sans la page.
    patch_vary_headers(reponse, ["HX-Request"])
    return reponse


# ---------------------------------------------------------------------------
# Fiche d'une œuvre
# ---------------------------------------------------------------------------


def _versions(partie):
    """Les versions précédentes d'une partie (remplacées), de la plus récente à la plus ancienne."""
    anciennes, courante = [], partie
    while True:
        precedente = Partie.objets_actifs.filter(remplacee_par=courante).select_related("fichier").first()
        if precedente is None or len(anciennes) > 20:
            return anciennes
        anciennes.append(precedente)
        courante = precedente


def _choix_par_formation(oeuvre, parties, correspondances, compte_qui_lit):
    """
    Pour chaque compte dont on peut changer le choix (son cercle, ou tous pour un administrateur) : une ligne
    « partout » puis une par formation où il a un pupitre (parmi celles que voit la personne qui lit), avec la
    partie trouvée (§7.2) et le choix enregistré (s'il y en a un).
    """
    choix = {
        (c.utilisateur_id, c.ensemble_id): c
        for c in ChoixPartie.objets_actifs.filter(oeuvre=oeuvre).select_related("partie")
    }
    formations_par_compte = {}
    visibles_ici = droits.visibles(compte_qui_lit, Ensemble).filter(supprime=False, archive=False)
    for pupitre in Pupitre.objets_actifs.filter(ensemble__in=visibles_ici).select_related("ensemble"):
        formations_par_compte.setdefault(pupitre.utilisateur_id, {})[pupitre.ensemble_id] = pupitre.ensemble
    resultat = []
    courts = repertoire.libelles_courts(parties)  # « Auto : Baryton » : le nom entier est dans la liste
    for compte in sorted(comptes(compte_qui_lit), key=lambda c: c != compte_qui_lit):  # la sienne d'abord
        lignes = []
        for ensemble in [None] + sorted(formations_par_compte.get(compte.pk, {}).values(), key=lambda e: e.nom):
            trouvee = correspondances.partie(compte, oeuvre, ensemble)
            enregistre = choix.get((compte.pk, ensemble.pk if ensemble else None))
            if enregistre is None:
                valeur = ecritures.AUTOMATIQUE
            elif enregistre.partie_id is None:
                valeur = "tacet"
            else:
                valeur = str(enregistre.partie.uuid)
            lignes.append(
                {
                    "ensemble": ensemble,
                    "trouvee": None if trouvee in (None, TACET) else trouvee,
                    "court": None if trouvee in (None, TACET) else courts.get(trouvee.pk, trouvee.libelle_affiche),
                    "tacet": trouvee == TACET,
                    "valeur": valeur,
                }
            )
        resultat.append({"compte": compte, "lignes": lignes})
    return resultat


DUREE_RESULTAT_DECOUPE = timedelta(hours=1)  # le résultat d'une découpe reste affiché une heure sur la fiche


def _suivi_decoupe(oeuvre):
    """La découpe des pages doubles à montrer sur la fiche : en attente, en cours, ou finie il y a peu."""
    tache = pages_doubles.en_cours(oeuvre) or pages_doubles.taches_de(oeuvre).first()
    if tache is None:
        return None
    if tache.etat in (Tache.Etat.TERMINEE, Tache.Etat.ERREUR) and (tache.fin or tache.cree_le) < timezone.now() - DUREE_RESULTAT_DECOUPE:
        return None
    bilan = tache.resultat or {}
    return {
        "tache": tache,
        "active": tache.etat in (Tache.Etat.ATTENTE, Tache.Etat.EN_COURS),
        "fait": bilan.get("fait") or 0,
        "total": bilan.get("total") or len((tache.parametres or {}).get("parties") or []),
        "attention": tache.etat == Tache.Etat.ERREUR or bool(bilan.get("echecs") or bilan.get("laissees")),
    }


def _contexte_oeuvre(request, oeuvre, *, formulaire=None, formulaires_parties=None):
    parties = list(
        Partie.objets_actifs.filter(oeuvre=oeuvre, remplacee_par__isnull=True)
        .select_related("fichier", "instrument")
        .order_by("ordre", "id")
    )
    correspondances = Correspondances([oeuvre])
    origine = repertoire.formation_d_origine(request)
    ma_partie = correspondances.partie(request.user, oeuvre, origine)
    formulaires_parties = formulaires_parties or {}
    regard = droits.Regard(request.user)
    decoupe = _suivi_decoupe(oeuvre)
    doubles = [] if decoupe and decoupe["active"] else pages_doubles.a_couper(oeuvre, parties)
    for partie in parties:
        partie.a_couper = partie in doubles
        partie.formulaire = formulaires_parties.get(partie.pk) or FormulairePartie(instance=partie, prefix=f"p{partie.pk}")
        partie.anciennes = _versions(partie)
        if partie.anciennes:  # de quand est chaque version : pour savoir laquelle garder en premier
            recus = dates.des_fichiers(version.fichier for version in [partie, *partie.anciennes])
            for version in [partie, *partie.anciennes]:
                version.date = recus[version.fichier_id]
                version.coupee = transposition.est_coupee(version.pages)  # même date que ses feuilles entières
        partie.a_reprendre = len(versions.annotations_a_reprendre(partie, request.user)) if partie.anciennes else 0
        partie.feuille_entiere = pages_doubles.feuille_entiere_de(partie) if partie.anciennes else None
        partie.peut_supprimer = droits.peut_supprimer(regard, partie)  # ce qui est impossible n'est pas proposé (§4.7)
        partie.peut_remplacer = droits.peut_remplacer(regard, partie)
        partie.est_la_mienne = ma_partie not in (None, TACET) and ma_partie.pk == partie.pk
    lignes_repertoire = {
        ligne.ensemble_id: ligne
        for ligne in Repertoire.objets_actifs.filter(oeuvre=oeuvre).select_related("ensemble")
    }
    formations = [
        {"ensemble": ensemble, "ligne": ligne, "modifiable": ligne is None or droits.peut_supprimer(regard, ligne)}
        for ensemble in visibles(request, Ensemble).order_by("archive", "nom")
        for ligne in [lignes_repertoire.get(ensemble.pk)]
    ]
    boutons = repertoire.parties_de_la_fiche(
        request.user, oeuvre, correspondances.uuid_partie(request.user, oeuvre, origine), origine
    )
    premiere = next(iter(boutons["miennes"] + boutons["autres"]), {}).get("uuid")
    return {
        "oeuvre": oeuvre,
        "parties": parties,
        "apercu": next((partie for partie in parties if str(partie.uuid) == premiere), None),  # la mienne, ou presque
        "ma_partie": None if ma_partie in (None, TACET) else ma_partie,
        "tacet": ma_partie == TACET,
        "origine": origine,
        "suite_origine": repertoire.suite_d_origine(origine),
        "adresse_origine": repertoire.adresse_du_morceau(origine, oeuvre) if origine else "",
        "boutons": boutons,
        "au_repertoire": repertoire.formations_de_la_fiche(request.user, oeuvre),
        "choix": _choix_par_formation(oeuvre, parties, correspondances, request.user),
        "formations": formations,
        "statuts": Repertoire.Statut.choices,
        "favori": _favori(request.user, oeuvre),
        "peut_supprimer": droits.peut_supprimer(regard, oeuvre),
        "formulaire": formulaire or FormulaireOeuvre(instance=oeuvre),
        "demandes": remplacements.demandes_en_cours(oeuvre),
        "decoupe": decoupe,
        "doubles": doubles,
        # Mode jeu : « Modifier ce morceau » est ouvert s'il manque la partie à lire, ou s'il reste une chose à y faire.
        "gestion_ouverte": not parties or bool(formulaires_parties) or any(partie.a_reprendre for partie in parties),
        "profil_uuid": getattr(getattr(request.user, "profil", None), "uuid", None),
        "rubrique": "formations" if origine else "bibliotheque",
        "sujet_aide": "verifier",
    }


def _parties_dans_l_ordre(oeuvre):
    """Les parties affichées sur la fiche (ni à la corbeille, ni remplacées), dans leur ordre."""
    return list(Partie.objets_actifs.filter(oeuvre=oeuvre, remplacee_par__isnull=True).order_by("ordre", "id"))


def _enregistrer_ordre_parties(oeuvre, parties, par):
    """
    Donne à chaque partie son rang (0, 1, 2…) ; seules celles dont le rang change sont réécrites (et
    tracées). Un fichier partagé par plusieurs parties porte le nom de la première (§10.1) : le
    rangement des fichiers est alors planifié.
    """
    changees = []
    with transaction.atomic():
        for position, partie in enumerate(parties):
            if partie.ordre != position:
                # Seul le rang s'écrit (fonction partagée) : les réglages qu'une tablette vient d'envoyer restent.
                versions.modifier_partie(partie, {"ordre": position}, par=par, via="web",
                                         resume=f"Ordre des parties de « {oeuvre.titre} » changé.")
                changees.append(partie)
    fichiers_partages = (
        Partie.objets_actifs.filter(fichier_id__in=[partie.fichier_id for partie in changees], remplacee_par__isnull=True)
        .values("fichier_id").annotate(nombre=Count("id")).filter(nombre__gt=1).exists()
    )
    if changees and fichiers_partages:
        ecritures.planifier_rangement(f"ordre des parties de « {oeuvre.titre} » changé")
    return changees


def _favori(utilisateur, oeuvre):
    return Favori.objets_actifs.filter(utilisateur=utilisateur, oeuvre=oeuvre).exists()


@login_required
@require_http_methods(["GET", "POST"])
def oeuvre(request, uuid):
    objet = get_object_or_404(visibles(request, Oeuvre), uuid=uuid)
    adresse = reverse("web:oeuvre", args=[objet.uuid]) + repertoire.suite_d_origine(repertoire.formation_d_origine(request))
    if request.method == "POST":
        try:
            return _action_oeuvre(request, objet, adresse)
        except (EcritureRefusee, versions.ModificationImpossible) as refus:
            if est_htmx(request):
                return JsonResponse({"message": str(refus)}, status=400)
            return erreur(request, adresse, str(refus))
    return render(request, "web/bibliotheque/oeuvre.html", _contexte_oeuvre(request, objet))


@login_required
@require_http_methods(["GET"])
def oeuvre_decoupe(request, uuid):
    """L'avancement de la découpe des pages doubles, redemandé toutes les 2 secondes par la fiche (htmx)."""
    objet = get_object_or_404(visibles(request, Oeuvre), uuid=uuid)
    if not est_htmx(request):
        return redirect("web:oeuvre", uuid=objet.uuid)
    return render(request, "web/bibliotheque/_decoupe.html", {"oeuvre": objet, "decoupe": _suivi_decoupe(objet), "suivi": True})


def _action_oeuvre(request, objet, adresse):
    action = request.POST.get("action")
    par = request.user
    if action == "modifier":
        formulaire = FormulaireOeuvre(request.POST, instance=Oeuvre.objets_actifs.get(pk=objet.pk))
        if not formulaire.is_valid():
            contexte = _contexte_oeuvre(request, objet, formulaire=formulaire)
            contexte["ouvrir_fiche"] = True
            return render(request, "web/bibliotheque/oeuvre.html", contexte, status=400)
        # Seuls les champs changés sur cette page s'écrivent (base = valeurs affichées à son ouverture) :
        # une correction faite entre-temps par Claude ou sur une autre page reste (§8.2).
        changes = ecritures.modifier(
            objet, formulaire.champs(), par=par, base=formulaire.base(), resume=f"Fiche de « {objet.titre} » modifiée ({{champs}})."
        )
        if ecritures.CHAMPS_NOM_OEUVRE.intersection(changes):
            ecritures.planifier_rangement(f"fiche de « {objet.titre} » modifiée")
        suite = "#titre-fiche" if est_en_mode_jeu(request) else ""  # là où est son bouton « Modifier »
        return retour_fiche(request, adresse + suite, formulaire, changes, enregistree="Fiche enregistrée.")

    if action == "partie":
        partie = objet_ou_404(Partie.objets_actifs, request.POST.get("partie"), oeuvre=objet)
        formulaire = FormulairePartie(request.POST, instance=Partie.objets_actifs.get(pk=partie.pk), prefix=f"p{partie.pk}")
        if not formulaire.is_valid():
            contexte = _contexte_oeuvre(request, objet, formulaires_parties={partie.pk: formulaire})
            contexte["partie_ouverte"] = partie.pk
            return render(request, "web/bibliotheque/oeuvre.html", contexte, status=400)
        # Seuls les champs changés sur cette page s'écrivent (base = valeurs affichées à son ouverture) :
        # un ordre de lecture ou des réglages de pages envoyés par une tablette entre-temps restent (§8.2).
        try:
            changes = versions.modifier_partie(partie, formulaire.champs(), par=par, via="web", base=formulaire.base())
        except versions.ModificationImpossible as refus:
            return erreur(request, adresse + f"#partie-{partie.uuid}", str(refus))
        if ecritures.CHAMPS_NOM_PARTIE.intersection(changes):
            ecritures.planifier_rangement(f"partie « {partie} » modifiée")
        return retour_fiche(request, adresse + f"#partie-{partie.uuid}", formulaire, changes, enregistree="Partie enregistrée.")

    if action == "ordre_parties":
        # Ordre complet envoyé (glisser-déposer) : les parties non citées gardent leur rang, à la fin.
        actives = _parties_dans_l_ordre(objet)
        rang = {valeur: position for position, valeur in enumerate(request.POST.getlist("ordre"))}
        actives.sort(key=lambda partie: rang.get(str(partie.uuid), len(rang)))
        _enregistrer_ordre_parties(objet, actives, par)
        return retour(request, adresse + "#titre-parties", "Ordre des parties enregistré.")

    if action == "deplacer_partie":
        actives = _parties_dans_l_ordre(objet)
        rang = next((i for i, partie in enumerate(actives) if str(partie.uuid) == request.POST.get("partie")), None)
        if rang is None:
            return HttpResponseBadRequest("Cette partie n'est pas (ou plus) dans ce morceau : rechargez la page.")
        voisin = rang - 1 if request.POST.get("sens") == "monter" else rang + 1
        if 0 <= voisin < len(actives):
            actives[rang], actives[voisin] = actives[voisin], actives[rang]
            _enregistrer_ordre_parties(objet, actives, par)
        return retour(request, adresse + f"#partie-{actives[voisin if 0 <= voisin < len(actives) else rang].uuid}",
                      "Ordre des parties enregistré.")

    if action == "reprendre_annotations":
        partie = objet_ou_404(Partie.objets_actifs, request.POST.get("partie"), oeuvre=objet, remplacee_par__isnull=True)
        bilan = versions.reprendre_annotations(partie, par=par, via="web")
        if not bilan["reprises"] and not bilan["hors_pages"]:
            return retour(request, adresse + f"#partie-{partie.uuid}",
                          "Rien à reprendre : vos annotations sont déjà sur cette version, ou l'ancienne n'en a pas de vous.")
        if not bilan["reprises"]:
            return retour(request, adresse + f"#partie-{partie.uuid}",
                          "Rien n'a été repris : vos annotations sont sur des pages qui n'existent plus dans le nouveau PDF. "
                          "Elles restent sur l'ancienne version, dans « Versions précédentes ».")
        message = f"{bilan['reprises']} annotation{'s' if bilan['reprises'] > 1 else ''} reprise{'s' if bilan['reprises'] > 1 else ''} sur la nouvelle version."
        if bilan["hors_pages"]:
            message += f" {bilan['hors_pages']} restent sur l'ancienne version : leurs pages n'existent plus dans le nouveau PDF."
        return retour(request, adresse + f"#partie-{partie.uuid}", message)

    if action == "couper_pages_doubles":
        doubles = pages_doubles.a_couper(objet)
        if request.POST.get("partie"):  # une seule partie
            partie = objet_ou_404(Partie.objets_actifs, request.POST["partie"], oeuvre=objet, remplacee_par__isnull=True)
            doubles = [double for double in doubles if double == partie]
        if not doubles:  # double clic, ou page ouverte avant la découpe
            return retour(request, adresse, "Rien à couper : les pages doubles sont déjà coupées en deux, ou vont l'être.")
        pages_doubles.demander(objet, doubles, par=par, via="web")
        return retour(request, adresse + "#pages-doubles", "Découpe demandée : le NAS s'en occupe, vous pouvez continuer.")

    if action == "feuille_entiere":
        partie = objet_ou_404(Partie.objets_actifs, request.POST.get("partie"), oeuvre=objet)
        try:
            entiere = pages_doubles.revenir(partie, par=par, via="web")
        except pages_doubles.DecoupeImpossible as refus:
            return erreur(request, adresse, str(refus))
        return retour(request, adresse + f"#partie-{entiere.uuid}",
                      f"« {entiere.libelle_affiche} » montre de nouveau ses feuilles entières. La version coupée est à la corbeille.")

    if action == "version_en_premier":
        ancienne = objet_ou_404(Partie.objets_actifs, request.POST.get("partie"), oeuvre=objet)
        try:
            remise = versions.remettre_en_premier(ancienne, par=par, via="web")
        except versions.RemplacementImpossible as refus:  # double clic, ou page ouverte avant un autre changement
            return erreur(request, adresse, str(refus))
        return retour(request, adresse + f"#partie-{remise.uuid}",
                      f"« {remise.libelle_affiche} » : cette version est de nouveau en premier. L'autre reste dans « Versions précédentes ».")

    if action == "choix":
        compte = next((c for c in comptes(request.user) if str(c.pk) == request.POST.get("compte")), None)
        if compte is None:
            return HttpResponseBadRequest("Compte inconnu.")
        ensemble = None
        if request.POST.get("ensemble"):
            ensemble = objet_ou_404(visibles(request, Ensemble), request.POST["ensemble"])
        valeur = request.POST.get("partie", ecritures.AUTOMATIQUE)
        if valeur == ecritures.AUTOMATIQUE:
            partie = ecritures.AUTOMATIQUE
        elif valeur == "tacet":
            partie = None
        else:
            partie = objet_ou_404(Partie.objets_actifs, valeur, oeuvre=objet)
        ecritures.choisir_partie(compte, objet, ensemble, partie, par=par)
        return retour(request, adresse + "#choix", "Choix de partie enregistré.")

    if action == "favori":
        etat = ecritures.changer_favori(request.user, objet, request.POST.get("favori") == "1", par=par)
        return retour(request, adresse, "Ajoutée à vos favoris." if etat else "Retirée de vos favoris.")

    if action == "archiver_morceau":  # pour cette personne seulement, dans cette formation
        ensemble = objet_ou_404(visibles(request, Ensemble), request.POST.get("ensemble"))
        bandeau = repertoire.basculer_archive(
            par, ensemble, objet, request.POST.get("archive") == "1", annulation=request.POST.get("annulation") == "1"
        )
        if not est_htmx(request):
            return retour(request, adresse, bandeau["texte"])
        lu_a = maintenant_lu()
        contexte = {
            "oeuvre": objet, "au_repertoire": repertoire.formations_de_la_fiche(par, objet), "avec_bandeau": True, "bandeau": bandeau,
        }
        return fragment(request, "web/bibliotheque/_au_repertoire.html", contexte, lu_a=lu_a)

    if action == "repertoire":
        ensemble = objet_ou_404(visibles(request, Ensemble), request.POST.get("ensemble"))
        statut = request.POST.get("statut", "")
        if statut == "retirer":
            ligne = Repertoire.objets_actifs.filter(ensemble=ensemble, oeuvre=objet).first()
            if ligne is not None:
                retirer = partial(ecritures.retirer_du_repertoire, ligne, par=par)
                a_confirmer = confirmer_les_pertes(request, retirer, adresse + "#repertoire", RETIRER_DU_REPERTOIRE)
                if a_confirmer is not None:
                    return a_confirmer
            return retour(request, adresse + "#repertoire", f"Retirée du répertoire de « {ensemble.nom} ».")
        repertoire.verifier_statut(par, ensemble, objet)
        ecritures.mettre_au_repertoire(ensemble, objet, statut, par=par)
        return retour(request, adresse + "#repertoire", f"Répertoire de « {ensemble.nom} » mis à jour.")

    if action == "corbeille_partie":
        partie = objet_ou_404(Partie.objets_actifs, request.POST.get("partie"), oeuvre=objet)
        corbeille.mettre_a_la_corbeille(partie, par=par, via="web")
        return retour(request, adresse + "#titre-parties", f"Partie « {partie.libelle_affiche} » mise à la corbeille. Elle reste restaurable depuis la corbeille.")

    if action == "corbeille":
        jeter = partial(corbeille.mettre_a_la_corbeille, objet, par=par, via="web")
        a_confirmer = confirmer_les_pertes(request, jeter, adresse, JETER_LE_MORCEAU, morceaux={str(objet.uuid)})
        if a_confirmer is not None:
            return a_confirmer
        return retour(
            request, reverse("web:bibliotheque"),
            f"« {objet.titre} » est à la corbeille, avec ses parties et leurs annotations. Vous pouvez la restaurer depuis la corbeille.",
        )
    return HttpResponseBadRequest("Action inconnue.")


# ---------------------------------------------------------------------------
# Remplacer le PDF d'une partie
# ---------------------------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def partie_remplacer(request, uuid):
    partie = get_object_or_404(visibles(request, Partie).select_related("oeuvre", "fichier", "instrument"), uuid=uuid)
    adresse_oeuvre = reverse("web:oeuvre", args=[partie.oeuvre.uuid])
    if partie.remplacee_par_id:
        return erreur(request, adresse_oeuvre, "Cette version a déjà été remplacée : choisissez la version en cours.")
    droits.verifier_remplacement(request.user, partie)
    formulaire = FormulaireRemplacement(*((request.POST, request.FILES) if request.method == "POST" else ()))
    if request.method == "POST" and formulaire.is_valid():
        fichier = formulaire.cleaned_data["fichier"]
        try:
            remplacements.demander(
                partie, fichier, fichier.name, par=request.user, horodatage=dates.du_navigateur(request.POST.get("date"))
            )
        except (remplacements.RemplacementRefuse, EcritureRefusee) as refus:
            formulaire.add_error("fichier", str(refus))
        except ImportRefuse as refus:  # format, taille, fichier illisible : message lisible
            formulaire.add_error("fichier", str(refus))
        else:
            return retour(
                request, adresse_oeuvre,
                "Fichier reçu : la nouvelle version sera rangée dans quelques instants. L'ancienne reste disponible.",
            )
    return render(
        request,
        "web/bibliotheque/remplacer.html",
        {
            "partie": partie, "date": dates.des_fichiers([partie.fichier])[partie.fichier_id], "formulaire": formulaire,
            "rubrique": "bibliotheque", "sujet_aide": "verifier",
        },
    )
