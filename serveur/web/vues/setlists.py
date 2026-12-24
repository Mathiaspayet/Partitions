"""
Setlists (web:setlists, web:setlist, web:feuille_setlist, web:ajouter_a_une_setlist), architecture §8.3.

Chaque changement (ordre, ajout, note, retrait) réécrit la liste des éléments par
bibliotheque.setlists.enregistrer_setlist (§9) : validation, révision et historique. « Dupliquer »
crée une nouvelle setlist avec les mêmes éléments (titre et date à choisir).
"""
import json
import re
from collections import Counter
from functools import partial
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_http_methods

from bibliotheque import corbeille, droits, taches
from bibliotheque.models import Ensemble, Oeuvre, Repertoire, Setlist, Tache
from bibliotheque.pertes import qui_quittent
from bibliotheque.setlists import LONGUEURS, SetlistInvalide, SetlistModifieeEntretemps, enregistrer_setlist

from .. import ecritures, repertoire, setlists_etat
from ..formulaires import FormulaireSetlist
from ..pdf import feuille
from ..tableau import quand
from .confirmer import (
    CHANGER_LA_FORMATION,
    JETER_LA_SETLIST,
    RETIRER_DE_LA_SETLIST,
    confirmer_les_pertes,
    essayer_ou_demander,
)
from .exports import peut_ouvrir
from .outils import EcritureRefusee, comptes, erreur, est_htmx, objet_ou_404, retour, visibles


def _rangees(request):
    """Les setlists visibles, prêtes pour _liste.html : (à venir, sans date, passées de la plus récente à la plus ancienne)."""
    aujourd_hui, regard = timezone.localdate(), droits.Regard(request.user)
    toutes = list(visibles(request, Setlist).select_related("ensemble", "proprietaire__profil").order_by("date", "heure", "titre"))
    formations = set(visibles(request, Ensemble).values_list("pk", flat=True))
    for setlist in toutes:
        setlist.modifiable = droits.peut_modifier_setlist(regard, setlist)
        setlist.a_confirmer = setlist.deposee_par_id is not None and setlist.modifiable
        setlist.formation = setlist.ensemble if setlist.ensemble_id in formations else None
        setlist.quand = quand(setlist, aujourd_hui, court=True)
    a_venir = [s for s in toutes if s.date and s.date >= aujourd_hui]
    sans_date = [s for s in toutes if not s.date]
    passees = sorted((s for s in toutes if s.date and s.date < aujourd_hui), key=lambda s: s.date, reverse=True)
    return a_venir, sans_date, passees


@login_required
@require_http_methods(["GET", "POST"])
def setlists(request):
    formulaire = FormulaireSetlist(
        request.POST if request.method == "POST" else None, initial={"type": Setlist.Type.CONCERT}, pour=request.user
    )
    if request.method == "POST" and formulaire.is_valid():
        try:
            setlist = enregistrer_setlist(formulaire.donnees() | {"elements": []}, par=request.user, via="web")
        except SetlistInvalide as refus:
            formulaire.add_error(None, str(refus))
        else:
            return retour(request, reverse("web:setlist", args=[setlist.uuid]), f"Setlist « {setlist.titre} » créée. Ajoutez-y vos morceaux.")
    a_venir, sans_date, passees = _rangees(request)
    return render(
        request,
        "web/setlists/liste.html",
        {
            "a_venir": a_venir,
            "sans_date": sans_date,
            "passees": passees,
            "formulaire": formulaire,
            "ouvrir_creation": request.method == "POST",
            "rubrique": "setlists",
            "sujet_aide": "setlists",
        },
        status=400 if request.method == "POST" else 200,
    )


@login_required
@require_http_methods(["GET", "POST"])
def ajouter_a_une_setlist(request, uuid):
    """
    « Setlist », dans le menu d'un morceau et sur sa fiche : choisir une des setlists qu'on peut changer, ou en créer une.
    htmx reçoit le choix seul (morceaux.js l'ouvre en fenêtre), puis « Ajouté à … [Annuler] » ; sans JavaScript, c'est une page.
    """
    oeuvre = get_object_or_404(visibles(request, Oeuvre), uuid=uuid)
    origine = repertoire.formation_d_origine(request)
    fiche = reverse("web:oeuvre", args=[oeuvre.uuid]) + repertoire.suite_d_origine(origine)
    if request.method == "POST":
        try:
            reponse = _action_ajout(request, oeuvre, fiche)
        except (EcritureRefusee, SetlistInvalide) as refus:
            if est_htmx(request):
                return JsonResponse({"message": str(refus)}, status=400)
            return erreur(request, fiche, str(refus))
        if reponse is not None:
            return reponse
    formulaire = _formulaire_nouvelle(request, origine)
    groupes = [[s for s in groupe if s.modifiable] for groupe in _rangees(request)]
    for setlist in (s for groupe in groupes for s in groupe):
        setlist.deja = any(element.get("oeuvre") == str(oeuvre.uuid) for element in setlist.elements or [])
    contexte = {
        "oeuvre": oeuvre,
        "fiche": fiche,
        "adresse": reverse("web:ajouter_a_une_setlist", args=[oeuvre.uuid]) + repertoire.suite_d_origine(origine),
        "a_venir": groupes[0],
        "sans_date": groupes[1],
        "passees": groupes[2],
        "formulaire": formulaire,
        "ouvrir_creation": formulaire.is_bound or not any(groupes),
        "rubrique": "formations" if origine else "bibliotheque",
        "sujet_aide": "setlists",
    }
    gabarit = "web/setlists/_ajouter.html" if est_htmx(request) else "web/setlists/ajouter.html"
    reponse = render(request, gabarit, contexte, status=400 if request.method == "POST" else 200)
    patch_vary_headers(reponse, ["HX-Request"])
    return reponse


def _formulaire_nouvelle(request, origine):
    """« Nouvelle setlist », réduite au titre, au jour et à la formation : le reste se complète dans sa page."""
    creation = request.method == "POST" and request.POST.get("action") == "creer"
    return FormulaireSetlist(
        request.POST if creation else None, pour=request.user, auto_id="setlist-%s",
        initial={"type": Setlist.Type.CONCERT, "ensemble": str(origine.uuid) if origine else None},
    )


def _action_ajout(request, oeuvre, fiche):
    """Ajoute, crée ou annule ; None : la nouvelle setlist est refusée, la page la remontre avec ses erreurs."""
    action, par = request.POST.get("action"), request.user
    if action == "creer":
        formulaire = _formulaire_nouvelle(request, None)
        if not formulaire.is_valid():
            if est_htmx(request):  # la fenêtre est déjà refermée : la première erreur suffit
                champ, erreurs = next(iter(formulaire.errors.items()))
                raise EcritureRefusee(f"Setlist pas créée ({formulaire.fields[champ].label.lower()}) : {erreurs[0]}")
            return None
        elements = [{"type": "oeuvre", "oeuvre": str(oeuvre.uuid)}]
        setlist = enregistrer_setlist(formulaire.donnees() | {"elements": elements}, par=par, via="web")
        return _reponse_ajout(request, fiche, setlist, f"Ajouté à « {setlist.titre} ».", annuler=setlist.elements[-1]["cle"])
    if action not in ("ajouter", "annuler"):
        return HttpResponseBadRequest("Action inconnue.")
    try:
        setlist = objet_ou_404(visibles(request, Setlist), request.POST.get("setlist"))
    except Http404:
        raise EcritureRefusee("Cette setlist n'existe plus : elle est peut-être à la corbeille. Choisissez-en une autre.") from None
    if action == "ajouter":
        cle = ecritures.ajouter_a_la_setlist(setlist, oeuvre, par=par)
        return _reponse_ajout(request, fiche, setlist, f"Ajouté à « {setlist.titre} ».", annuler=cle)
    # Annuler, c'est retirer : même droit et même question que dans la page de la setlist, si quelqu'un y perd un morceau.
    droits.verifier_setlist(par, setlist)
    a_retirer = (request.POST.get("cle"), str(oeuvre.uuid))
    restants = [e for e in setlist.elements or [] if (e["cle"], e.get("oeuvre")) != a_retirer]
    a_confirmer = confirmer_les_pertes(
        request, partial(_ecrire_elements, request, setlist, restants), fiche, RETIRER_DE_LA_SETLIST,
        morceaux=qui_quittent(setlist.elements, restants), setlist=setlist,
    )  # fmt: skip
    return a_confirmer or _reponse_ajout(request, fiche, setlist, f"Retiré de « {setlist.titre} ».")


def _reponse_ajout(request, fiche, setlist, texte, *, annuler=None):
    """Le bandeau « Ajouté à … [Annuler] » (annuler : la clé de l'élément) ; sans htmx, la fiche avec le même message."""
    if not est_htmx(request):
        return retour(request, fiche, texte)
    reponse = render(
        request, "web/setlists/_bandeau_ajout.html",
        {"texte": texte, "setlist": setlist, "annuler": annuler, "adresse": request.get_full_path()},
    )  # fmt: skip
    reponse["HX-Reswap"] = "none"  # rien d'autre ne change dans la page, même si la fenêtre s'est rechargée entre-temps
    return reponse


def derniere_feuille(setlist, compte):
    """La dernière feuille A4 de cette setlist rangée sur le NAS (tâche terminée) que ce compte peut ouvrir, ou None."""
    for tache in Tache.objects.filter(type="feuille_setlist", etat=Tache.Etat.TERMINEE).order_by("-id")[:200]:
        parametres = tache.parametres if isinstance(tache.parametres, dict) else {}
        resultat = tache.resultat if isinstance(tache.resultat, dict) else {}
        if parametres.get("setlist") == str(setlist.uuid) and resultat.get("chemin") and peut_ouvrir(compte, tache):
            tache.chemin = resultat["chemin"]
            return tache
    return None


def titre_de_copie(titre):
    """« Concert de printemps » -> « Concert de printemps (copie) », sans dépasser la longueur permise."""
    suffixe = " (copie)"
    return titre[: LONGUEURS["titre"] - len(suffixe)].rstrip() + suffixe


def libelles_distincts(oeuvres, regard):
    """
    Le libellé proposé pour chaque œuvre dans « Ajouter un morceau » : « Titre (Compositeur) », précisé
    seulement quand deux œuvres auraient le même (arrangements d'un même morceau) : arrangeur,
    sous-titre, éditeur, formations (visibles) qui la jouent, puis un numéro. Chaque libellé est unique : choisir
    une proposition désigne une seule œuvre. Renvoie {pk: libellé}.
    """
    libelles = {o.pk: f"{o.titre} ({o.compositeur})" if o.compositeur else o.titre for o in oeuvres}

    def preciser(precision):
        compte = Counter(libelles.values())
        doublons = [o for o in oeuvres if compte[libelles[o.pk]] > 1]
        valeurs = precision(doublons) if doublons else {}
        for oeuvre in doublons:
            if valeurs.get(oeuvre.pk):
                libelles[oeuvre.pk] += f" · {valeurs[oeuvre.pk]}"

    preciser(lambda doublons: {o.pk: f"arr. {o.arrangeur}" if o.arrangeur else "" for o in doublons})
    preciser(lambda doublons: {o.pk: o.sous_titre for o in doublons})
    preciser(lambda doublons: {o.pk: f"éd. {o.editeur}" if o.editeur else "" for o in doublons})

    def formations(doublons):
        noms = {}
        lignes = regard.visibles(Repertoire).filter(supprime=False, oeuvre__in=doublons, ensemble__supprime=False)
        lignes = lignes.order_by("ensemble__nom")
        for oeuvre_id, nom in lignes.values_list("oeuvre_id", "ensemble__nom"):
            noms.setdefault(oeuvre_id, []).append(nom)
        return {pk: "répertoire de " + ", ".join(liste) for pk, liste in noms.items()}

    preciser(formations)
    compte, vus = Counter(libelles.values()), Counter()
    for oeuvre in oeuvres:
        libelle = libelles[oeuvre.pk]
        if compte[libelle] > 1:
            vus[libelle] += 1
            libelles[oeuvre.pk] = f"{libelle} · n° {vus[libelle]}"
    return libelles


def _parties_groupees(lignes, moi, courts):
    """« Pas de partie : Sacha, Dominique » : une seule fois ce qui se dit de plusieurs personnes."""
    groupes = {}
    for ligne in lignes:
        texte = courts[ligne["partie"].pk] if ligne["etat"] == "partie" else ligne["motif"] or ligne["libelle"]
        groupes.setdefault((texte, ligne["classe"]), []).append(ligne)
    return [
        {"texte": texte, "classe": classe, "qui": [] if groupe == [moi] else [ligne["compte"] for ligne in groupe]}
        for (texte, classe), groupe in groupes.items()
    ]


def _contexte(request, setlist, *, formulaire=None):
    regard = droits.Regard(request.user)
    etat = setlists_etat.etat_setlist(setlist, pour=regard)
    deja = {e.get("oeuvre") for e in setlist.elements or [] if e.get("type") == "oeuvre"}
    oeuvres = list(
        regard.visibles(Oeuvre).filter(supprime=False).order_by("titre_tri", "pk")
        .only("uuid", "titre", "sous_titre", "compositeur", "arrangeur", "editeur")
    )
    libelles = libelles_distincts(oeuvres, regard)
    je_joue = any(bilan["compte"] == request.user and not bilan["sans_pupitre"] for bilan in etat["comptes"])
    courts = repertoire.libelles_courts(
        {ligne["partie"] for element in etat["elements"] for ligne in element["comptes"] if ligne["partie"]}
    )
    # Pas une seule partie de toute la setlist : l'alerte du haut le dit une fois, pas chaque ligne.
    nb_oeuvres = sum(1 for element in etat["elements"] if element["type"] == "oeuvre" and element["oeuvre_etat"] == "")
    sans_aucune = {bilan["compte"].pk for bilan in etat["comptes"] if bilan["nb_manques"] and bilan["nb_manques"] == nb_oeuvres}
    titres = Counter(oeuvre.titre for oeuvre in oeuvres)
    for element in etat["elements"]:
        # L'arrangeur ne sert qu'à distinguer deux arrangements d'un même morceau.
        element["arrangeur"] = element["oeuvre"].arrangeur if element["oeuvre"] and titres[element["titre"]] > 1 else ""

        # La petite page de la ligne : ma partie, sinon celle de quelqu'un d'autre.
        parties = {ligne["compte"].pk: ligne["partie"] for ligne in element["comptes"] if ligne["partie"]}
        element["apercu"] = parties.get(request.user.pk) or next(iter(parties.values()), None)
        moi = next((ligne for ligne in element["comptes"] if ligne["compte"] == request.user), None)
        ma_partie = ""
        if moi and moi["etat"] in ("partie", "tacet"):
            ma_partie = courts[moi["partie"].pk] if moi["partie"] else moi["libelle"] or moi["motif"]
        element["ma_partie"] = re.sub(r" (?=\S{1,2}$)", "\u00a0", ma_partie)  # le numéro ne passe pas seul à la ligne
        # Puis ce qui manque, à moi ou aux autres. Je n'y joue pas ? La partie de chacun.
        lignes = [
            ligne for ligne in element["comptes"]
            if (ligne["classe"] in ("attention", "danger") or not je_joue and ligne is not moi)
            and not (ligne["etat"] == "sans_partie" and (ligne["sans_pupitre"] or ligne["compte"].pk in sans_aucune))
        ] if element["oeuvre_etat"] == "" and element["type"] == "oeuvre" else []  # sinon, la ligne le dit déjà
        element["parties"] = _parties_groupees(lignes, moi, courts)
    fiches = {e["cle"]: reverse("web:oeuvre", args=[e["oeuvre"].uuid]) for e in etat["elements"] if e["oeuvre"]}
    en_manque = [bilan for bilan in etat["comptes"] if bilan["nb_manques"]]
    a_inviter = [bilan for bilan in en_manque if bilan["sans_pupitre"] and bilan["compte"] == request.user]
    for bilan in en_manque:
        for manque in bilan["manques"]:
            manque["fiche"] = fiches.get(manque["cle"])  # là où l'on choisit, ou importe, la partie
    for oeuvre in oeuvres:
        oeuvre.deja = str(oeuvre.uuid) in deja
        oeuvre.libelle = libelles[oeuvre.pk]
    return {
        "setlist": setlist,
        "quand": quand(setlist),
        "formation": setlist.ensemble if setlist.ensemble_id and regard.est_visible(setlist.ensemble) else None,
        # L'ordre que la page affiche, renvoyé avec un glisser-déposer (§8.3 : refus si le NAS a changé).
        "ordre_affiche": json.dumps([e.get("cle") for e in setlist.elements or []]),
        "etat": etat,
        # C'est son instrument qui manque, pas ses parties : on le lui demande.
        "inviter_pupitre": bool(a_inviter),
        "sans_partie": [bilan for bilan in en_manque if bilan not in a_inviter],
        "se_lit": setlists_etat.se_lit(setlist),
        "oeuvres": oeuvres,
        "comptes": comptes(request.user),
        "formulaire": formulaire or FormulaireSetlist(instance=setlist, pour=request.user),
        "feuille_nas": derniere_feuille(setlist, request.user),
        "titre_copie": titre_de_copie(setlist.titre),
        # La setlist d'une autre personne se lit et se duplique, sans se changer (§4.7).
        "peut_modifier": droits.peut_modifier_setlist(regard, setlist),
        "rubrique": "setlists",
        "sujet_aide": "setlists",
    }


@login_required
@require_http_methods(["GET", "POST"])
def setlist(request, uuid):
    objet = get_object_or_404(visibles(request, Setlist).select_related("ensemble"), uuid=uuid)
    adresse = reverse("web:setlist", args=[objet.uuid])
    if request.method == "POST":
        try:
            reponse = _action(request, objet, adresse)
        except SetlistInvalide as refus:
            if est_htmx(request):
                return JsonResponse({"message": str(refus)}, status=400)
            return erreur(request, adresse, str(refus))
        if reponse is not None:
            return reponse
        objet.refresh_from_db()
        if est_htmx(request):
            return render(request, "web/setlists/_elements.html", _contexte(request, objet) | {"oob": True})
        return retour(request, adresse)
    return render(request, "web/setlists/detail.html", _contexte(request, objet))


# Architecture §8.3 : la liste affichée n'est plus celle du NAS (tablette, Claude, autre page). Pour un
# déplacement, setlist.js remet aussitôt la liste à jour à l'écran : rien à recharger.
PAGE_PERIMEE_ORDRE = (
    "Pendant que la page était ouverte, cette setlist a changé ailleurs (tablette, Claude ou une autre page) : "
    "votre déplacement n'est pas enregistré. La liste à jour est maintenant affichée : refaites le déplacement."
)
PAGE_PERIMEE = (
    "Pendant que la page était ouverte, cette setlist a changé ailleurs (tablette, Claude ou une autre page) : "
    "rechargez la page, puis recommencez."
)


def _ecrire_elements(request, objet, elements, *, perimee=PAGE_PERIMEE):
    """
    Écrit la nouvelle liste, calculée à partir de « objet » tel qu'il a été lu au début de la requête :
    si la setlist a changé entre-temps (même de quelques millisecondes), rien n'est écrit.
    """
    try:
        enregistrer_setlist(
            {"uuid": str(objet.uuid), "elements": elements}, par=request.user, via="web", revision_attendue=objet.revision
        )
    except SetlistModifieeEntretemps:
        raise SetlistInvalide(perimee) from None


def _action(request, objet, adresse):
    """Applique l'action demandée ; renvoie une réponse, ou None pour réafficher la liste."""
    action = request.POST.get("action")
    if action != "dupliquer":
        droits.verifier_setlist(request.user, objet)
    elements = [dict(e) for e in objet.elements or []]
    par_cle = {e["cle"]: e for e in elements}

    if action == "modifier":
        formulaire = FormulaireSetlist(request.POST, instance=Setlist.objets_actifs.get(pk=objet.pk), pour=request.user)
        if not formulaire.is_valid():
            contexte = _contexte(request, objet, formulaire=formulaire)
            contexte["ouvrir_fiche"] = True
            return render(request, "web/setlists/detail.html", contexte, status=400)
        # La base (valeurs affichées à l'ouverture de la page) : seuls les champs changés ici s'écrivent,
        # ce qu'une tablette ou Claude a changé entre-temps reste (§8.2).
        revision, donnees = objet.revision, {"uuid": str(objet.uuid)} | formulaire.donnees()
        meme_formation = donnees.get("ensemble", objet.ensemble) == objet.ensemble
        resultat, a_confirmer = essayer_ou_demander(
            request,
            partial(enregistrer_setlist, donnees, par=request.user, via="web", base=formulaire.base()),
            adresse,
            CHANGER_LA_FORMATION,
            morceaux=set() if meme_formation else qui_quittent(objet.elements),
            setlist=objet,
        )
        if a_confirmer is not None:
            return a_confirmer
        if resultat.version_gardee is not None:
            return retour(
                request,
                adresse,
                "Pendant que vous la modifiiez, cette setlist a aussi été modifiée ailleurs (tablette, Claude ou "
                "une autre page). Vos changements sont enregistrés ; la version qu'ils remplacent est gardée dans la "
                f"setlist « {resultat.version_gardee.titre} » : comparez les deux, puis mettez celle qui ne sert plus "
                "à la corbeille.",
                messages.WARNING,
            )
        return retour(request, adresse, "Setlist enregistrée." if resultat.revision != revision else "Rien n'a changé.")

    if action == "ordre":
        try:
            ordre = json.loads(request.POST.get("ordre", "[]"))
        except ValueError:
            return HttpResponseBadRequest("Ordre illisible.")
        try:
            affiche = json.loads(request.POST.get("avant") or "null")
        except ValueError:
            affiche = None
        actuel = [e["cle"] for e in elements]
        if (
            not isinstance(ordre, list)
            or not isinstance(affiche, list)
            or affiche != actuel
            or sorted(map(str, ordre)) != sorted(actuel)
        ):
            # La page montrait une liste qui n'est plus celle du NAS (morceau ajouté, retiré ou déplacé sur
            # une tablette, par Claude ou dans un autre onglet) : rien n'est écrit, la personne sait quoi
            # faire. « avant » : l'ordre que la page affichait (data-ordre-affiche de la liste rendue).
            raise SetlistInvalide(PAGE_PERIMEE_ORDRE)
        _ecrire_elements(request, objet, [par_cle[cle] for cle in ordre], perimee=PAGE_PERIMEE_ORDRE)
        return None

    if action == "ajouter":
        nature = request.POST.get("type")
        if nature == "oeuvre":
            try:
                oeuvre = objet_ou_404(visibles(request, Oeuvre), request.POST.get("oeuvre"))
            except Http404:
                raise SetlistInvalide("Choisissez un morceau dans la liste proposée.") from None
            nouvel = {"type": "oeuvre", "oeuvre": str(oeuvre.uuid)}
        elif nature in ("pause", "texte"):
            texte = (request.POST.get("texte") or "").strip() or ("Pause" if nature == "pause" else "")
            if not texte:
                raise SetlistInvalide("Écrivez le texte à afficher.")
            nouvel = {"type": nature, "texte": texte}
        else:
            return HttpResponseBadRequest("Type d'élément inconnu.")
        _ecrire_elements(request, objet, elements + [nouvel])
        return None

    if action in ("element", "retirer", "monter", "descendre"):
        cle = request.POST.get("cle")
        if cle not in par_cle:
            raise SetlistInvalide("Cet élément n'existe plus : rechargez la page.")
        element = par_cle[cle]
        if action == "retirer":
            restants = [e for e in elements if e["cle"] != cle]
            retirer, au_meme_endroit = partial(_ecrire_elements, request, objet, restants), f"{adresse}#element-{quote(cle)}"
            a_confirmer = confirmer_les_pertes(
                request, retirer, au_meme_endroit, RETIRER_DE_LA_SETLIST, morceaux=qui_quittent(elements, restants), setlist=objet
            )
            if a_confirmer is not None or est_htmx(request):
                return a_confirmer  # rien à confirmer : la liste seule est réaffichée
            return retour(request, adresse + "#elements", "Élément retiré de la setlist.")
        if action in ("monter", "descendre"):
            i = elements.index(element)
            j = i - 1 if action == "monter" else i + 1
            if 0 <= j < len(elements):
                elements[i], elements[j] = elements[j], elements[i]
        else:
            if element["type"] == "oeuvre":
                note = (request.POST.get("note") or "").strip()
                if note:
                    element["note"] = note
                else:
                    element.pop("note", None)
                if request.POST.get("enchainer") == "1":
                    element["enchainer"] = True
                else:
                    element.pop("enchainer", None)
            elif element["type"] in ("pause", "texte"):
                texte = (request.POST.get("texte") or "").strip()
                if not texte:
                    raise SetlistInvalide("Le texte ne peut pas être vide : retirez l'élément s'il ne sert plus.")
                element["texte"] = texte
        _ecrire_elements(request, objet, elements)
        return None

    if action == "dupliquer":
        # La copie n'ouvre rien de plus à personne : ni à son auteur, ni aux autres ce qu'il ne voit plus (§4.7).
        garder_formation = objet.ensemble_id and visibles(request, Ensemble).filter(pk=objet.ensemble_id).exists()
        donnees = {
            nom: getattr(objet, nom)
            for nom in ("type", "heure", "lieu", "notes")
        } | {
            "titre": (request.POST.get("titre") or "").strip() or titre_de_copie(objet.titre),
            "date": request.POST.get("date") or None,
            "ensemble": objet.ensemble if garder_formation else None,
            "elements": [dict(e) for e in droits.elements_a_garder(droits.Regard(request.user), objet)],
        }
        copie = enregistrer_setlist(donnees, par=request.user, via="web")
        return retour(
            request, reverse("web:setlist", args=[copie.uuid]),
            f"Setlist « {copie.titre} » créée à partir de « {objet.titre} ». Changez ce qui doit l'être.",
        )

    if action == "confirmer":  # rendue par la tablette d'un autre après une restauration (§4.7)
        enregistrer_setlist({"uuid": str(objet.uuid)}, par=request.user, via="web")
        return retour(request, adresse, "Setlist confirmée : ceux qui la voient y retrouvent tous ses morceaux.")

    if action == "corbeille":
        jeter = partial(corbeille.mettre_a_la_corbeille, objet, par=request.user, via="web")
        a_confirmer = confirmer_les_pertes(
            request, jeter, adresse, JETER_LA_SETLIST, morceaux=qui_quittent(objet.elements), setlist=objet
        )
        if a_confirmer is not None:
            return a_confirmer
        return retour(request, reverse("web:setlists"), f"Setlist « {objet.titre} » mise à la corbeille. Vous pouvez la restaurer depuis la corbeille.")
    return HttpResponseBadRequest("Action inconnue.")


@login_required
@require_http_methods(["GET", "POST"])
def feuille_setlist(request, uuid):
    """
    La feuille A4 à poser sur le pupitre ou au sol, fabriquée à la demande et montrée tout de suite.
    En POST (bouton de la page), le worker en range aussi une copie dans Exports/Feuilles/ (tâche
    feuille_setlist ; la précédente de cette setlist est alors effacée, §3.6 g). En GET, rien n'est
    écrit sur le NAS.
    """
    objet = get_object_or_404(visibles(request, Setlist).select_related("ensemble"), uuid=uuid)
    if request.method == "POST":
        en_attente = any(
            (t.parametres or {}).get("setlist") == str(objet.uuid)
            for t in Tache.objects.filter(type="feuille_setlist", etat__in=(Tache.Etat.ATTENTE, Tache.Etat.EN_COURS))
        )
        if not en_attente:
            taches.planifier("feuille_setlist", {"setlist": str(objet.uuid), "par": request.user.pk}, priorite=3)
    contenu = feuille.produire(objet, droits.Regard(request.user))
    reponse = HttpResponse(contenu, content_type="application/pdf")
    nom = feuille.nom_fichier(objet)
    reponse["Content-Disposition"] = f"inline; filename*=UTF-8''{nom}"
    return reponse
