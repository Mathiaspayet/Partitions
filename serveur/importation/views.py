"""
Pages et petites API JSON de l'import (préfixe /import/, architecture §8.1 et §8.2).

Pages : liste des imports (À vérifier, En cours, Erreurs, Derniers), dépôt de fichiers, vérification
d'un import, exploration des dossiers du NAS. Les écritures passent toutes par importation.services
(et importation.dossier) ; la bibliothèque elle-même n'est écrite que par le worker.

Les adresses appelées en JavaScript répondent en JSON : {"import": {...}} ou, en cas de refus,
{"message": "<phrase>"} (avec "erreur": "<code>" quand le cas est dans contrats/erreurs.json :
session_expiree, fichier_trop_gros). Sans session, elles répondent 401 au lieu de rediriger.
"""
import functools
import json
import logging
import uuid as uuid_module
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from bibliotheque import droits, fichiers
from bibliotheque.models import Cle, Ensemble, Instrument, Oeuvre, Partie, Tache, Transposition
from connecteur import liens

from . import actualisation, dates, dossier, indications, pages_doubles, services
from .forms import DepotFormulaire
from .models import Import

logger = logging.getLogger(__name__)

LIBELLES_SOURCE = {
    Import.Source.WEB: "envoyé par le site",
    Import.Source.DEPOT: "pris dans « À importer »",
    Import.Source.DOSSIER: "copié d'un dossier du NAS",
    Import.Source.APPLI: "envoyé par une tablette",
    Import.Source.CLAUDE: "envoyé par Claude",
}

MESSAGE_SESSION = "Votre session a expiré : reconnectez-vous, puis recommencez."


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------


def _veut_json(request):
    return "application/json" in request.headers.get("Accept", "") or request.content_type == "application/json"


def _json_erreur(message, statut=400, code=None):
    corps = {"message": message}
    if code:
        corps["erreur"] = code
    return JsonResponse(corps, status=statut)


def connexion_requise_json(vue):
    """Comme login_required, mais une demande JSON sans session reçoit 401 session_expiree (§8.2)."""

    @functools.wraps(vue)
    def enveloppe(request, *args, **kwargs):
        if not request.user.is_authenticated and (_veut_json(request) or request.method != "GET"):
            return _json_erreur(MESSAGE_SESSION, 401, "session_expiree")
        return login_required(vue)(request, *args, **kwargs)

    return enveloppe


def _lire_json(request):
    """Corps JSON de la requête (dictionnaire), ou None s'il n'y en a pas ; ValueError s'il est illisible."""
    if request.content_type != "application/json":
        return None
    try:
        donnees = json.loads(request.body.decode("utf-8") or "null")
    except (UnicodeDecodeError, ValueError):
        raise ValueError("La demande reçue n'est pas lisible : rechargez la page, puis recommencez.") from None
    if donnees is not None and not isinstance(donnees, dict):
        raise ValueError("La demande reçue n'est pas lisible : rechargez la page, puis recommencez.")
    return donnees


def titre_import(imp, compte):
    """Ce qu'on montre à ce compte comme titre d'un import : l'œuvre proposée (ou le nom du fichier)."""
    oeuvres = (services.proposition_pour(imp.proposition, compte) or {}).get("oeuvres") or []
    titres = [oeuvre.get("titre") for oeuvre in oeuvres if oeuvre.get("titre")]
    if not titres and oeuvres and oeuvres[0].get("existante"):
        existante = Oeuvre.objets_actifs.filter(uuid=oeuvres[0]["existante"]).values_list("titre", flat=True).first()
        titres = [existante] if existante else []
    if not titres:
        return services.nom_affiche(imp)
    if len(oeuvres) > 1:
        autres = len(oeuvres) - 1
        return f"{titres[0]} et {autres} autre{'s' if autres > 1 else ''} morceau{'x' if autres > 1 else ''}"
    return titres[0]


def resume_import(imp, compte, *, avec_progression=False):
    """Ce que le JavaScript (dépôt, liste) sait d'un import."""
    resume = {
        "uuid": str(imp.uuid),
        "nom": services.nom_affiche(imp),
        "etat": imp.etat,
        "etat_libelle": imp.get_etat_display(),
        "message": services.message_pour(imp, compte),
        "nb_pages": imp.nb_pages,
        "url": reverse("importation:verifier", args=[imp.uuid]),
        "deja_recu": bool(getattr(imp, "deja_recu", False)),
    }
    if avec_progression and imp.etat in (Import.Etat.RECU, Import.Etat.ANALYSE):
        resume["progression"] = services.progression(imp)
    return resume


def _import_ou_404(request, uuid):
    """Un import que la personne voit : les siens, et ceux que cite une setlist qui lui est ouverte (à lire)."""
    return get_object_or_404(droits.visibles(request.user, Import), uuid=uuid)


def _uuids_en_validation():
    """Imports dont la validation a été demandée et n'est pas encore faite par le worker."""
    return {
        str((parametres or {}).get("import"))
        for parametres in Tache.objects.filter(
            type="valider_import", etat__in=[Tache.Etat.ATTENTE, Tache.Etat.EN_COURS]
        ).values_list("parametres", flat=True)
    }


def file_a_verifier(compte, sauf=None):
    """
    Les imports que ce compte doit vérifier, dans l'ordre de la file (le plus ancien d'abord), sans ceux en
    cours de validation.
    """
    en_validation = _uuids_en_validation()
    imports = droits.imports_a_traiter(compte).filter(etat=Import.Etat.A_VERIFIER).order_by("cree_le", "id")
    return [imp for imp in imports if str(imp.uuid) not in en_validation and (sauf is None or imp.pk != sauf.pk)]


def import_suivant(imp, compte):
    """L'import à vérifier après celui-ci (le suivant dans la file, sinon le premier), ou None."""
    file = file_a_verifier(compte, sauf=imp)
    if not file:
        return None
    for candidat in file:
        if (candidat.cree_le, candidat.pk) > (imp.cree_le, imp.pk):
            return candidat
    return file[0]


# ---------------------------------------------------------------------------
# Liste des imports
# ---------------------------------------------------------------------------


def _ligne(imp, regard, *, seuil=None, en_validation=frozenset()):
    imp.message = services.message_pour(imp, regard)  # pour l'affichage seulement : rien n'est enregistré ici
    proposition = imp.proposition or {}
    segments = [segment for segment in proposition.get("segments") or [] if not segment.get("ecarte")]
    oeuvres = {segment.get("oeuvre") for segment in segments}
    return {
        "imp": imp,
        "titre": titre_import(imp, regard),
        "nom": services.nom_affiche(imp),
        "peut_traiter": droits.peut_traiter_import(regard, imp),
        "source": LIBELLES_SOURCE.get(imp.source, ""),
        "nb_parties": len(segments),
        "nb_oeuvres": len(oeuvres),
        "sur": seuil is not None and services.est_sur(imp, seuil, regard),
        "en_validation": str(imp.uuid) in en_validation,
        "progression": services.progression(imp) if imp.etat in (Import.Etat.RECU, Import.Etat.ANALYSE) else None,
        "peut_reprendre_analyse": bool(imp.chemin_pdf and imp.nb_pages),
        # Vignette : la première page rangée (pas une page de garde ignorée).
        "page_vignette": min((int(segment.get("debut") or 0) for segment in segments), default=0),
    }


def _sections(compte):
    """Tous les imports pour un administrateur ; pour un autre, ceux qu'il a envoyés (§4.7)."""
    regard = droits.Regard(compte)
    imports = droits.imports_a_traiter(regard)
    seuil = services.seuil_validation_masse()
    en_validation = _uuids_en_validation()
    a_verifier = [
        _ligne(imp, regard, seuil=seuil, en_validation=en_validation)
        for imp in imports.filter(etat=Import.Etat.A_VERIFIER).order_by("cree_le", "id")
    ]
    en_cours = [_ligne(imp, regard) for imp in imports.filter(etat__in=[Import.Etat.RECU, Import.Etat.ANALYSE]).order_by("cree_le", "id")]
    erreurs = [_ligne(imp, regard) for imp in imports.filter(etat=Import.Etat.ERREUR).order_by("-cree_le", "-id")]
    depuis = timezone.now() - timedelta(days=30)
    recents = [
        _ligne(imp, regard)
        for imp in imports.filter(etat__in=[Import.Etat.VALIDE, Import.Etat.ECARTE])
        .filter(Q(cree_le__gte=depuis) | Q(valide_le__gte=depuis))
        .order_by("-cree_le", "-id")[:20]
    ]
    for ligne in recents:
        ligne["oeuvres"] = _oeuvres_rangees(ligne["imp"], regard)
    # Copies d'un dossier du NAS et liens Google Drive de Claude : demandés par un administrateur, et pour lui.
    dossiers, google_drive = [], {"a_montrer": False, "bientot": False}
    copies = Tache.objects.none()
    if regard.administrateur:
        copies = Tache.objects.filter(type="importer_dossier", etat__in=[Tache.Etat.ATTENTE, Tache.Etat.EN_COURS])
        google_drive = liens.pour_la_page_import()  # demandés par Claude, pas encore arrivés
    for tache in copies.order_by("cree_le"):
        resultat = tache.resultat if isinstance(tache.resultat, dict) else {}
        dossiers.append(
            {
                "chemin": (tache.parametres or {}).get("chemin", ""),
                "fait": int(resultat.get("fait") or 0),
                "total": int(resultat.get("total") or 0),
                "commence": tache.etat == Tache.Etat.EN_COURS,
            }
        )
    a_suivre = [ligne for ligne in en_cours if ligne["progression"]["etape"] != "interrompu"]
    return {
        "a_verifier": a_verifier,
        "nb_surs": sum(1 for ligne in a_verifier if ligne["sur"] and ligne["peut_traiter"] and not ligne["en_validation"]),
        "seuil_pourcent": round(seuil * 100),
        "en_cours": en_cours,
        "nb_en_cours": len(en_cours) + len(dossiers),
        "erreurs": erreurs,
        "recents": recents,
        "dossiers": dossiers,
        "google_drive": google_drive,
        # La liste se recharge toute seule tant que quelque chose avance (analyse, validation, copie).
        "actualiser": bool(a_suivre or dossiers or google_drive["bientot"] or any(ligne["en_validation"] for ligne in a_verifier)),
        "vide": not (a_verifier or en_cours or erreurs or recents or dossiers or google_drive["a_montrer"]),
    }


def _oeuvres_rangees(imp, regard):
    """Les œuvres où cet import a été rangé, avec un lien : celles que la personne voit."""
    return list(regard.visibles(Oeuvre).filter(supprime=False, uuid__in=imp.oeuvres or []).order_by("titre"))


@login_required
@require_GET
def liste(request):
    from exploitation.outils import alerte_disque  # place mesurée en direct (SFI-05)

    return render(request, "importation/liste.html", {**_sections(request.user), "alerte_disque": alerte_disque()})


@login_required
@require_GET
def sections(request):
    """Le contenu de la liste seul, rechargé par htmx toutes les 3 s pendant une analyse."""
    return render(request, "importation/_sections.html", {**_sections(request.user), "partiel": True})


# ---------------------------------------------------------------------------
# Dépôt
# ---------------------------------------------------------------------------


@connexion_requise_json
@require_http_methods(["GET", "POST"])
def deposer(request):
    if request.method == "GET":
        return render(
            request,
            "importation/deposer.html",
            {
                "formulaire": DepotFormulaire(),
                "taille_max": settings.PARTITIONS_TAILLE_MAX_FICHIER,
                "dossier_a_importer": _dossier_a_importer_nas(),
                "extensions": ",".join(services.EXTENSIONS_ACCEPTEES),
            },
        )
    # Un envoi trop gros est refusé avant d'être lu (un fichier par requête en JavaScript).
    longueur = int(request.META.get("CONTENT_LENGTH") or 0)
    if _veut_json(request) and longueur > settings.PARTITIONS_TAILLE_MAX_FICHIER + 1024 * 1024:
        return _json_erreur(
            f"Ce fichier est trop gros pour être reçu (plus de {settings.PARTITIONS_TAILLE_MAX_FICHIER // (1024 * 1024)} Mo). "
            "Découpez-le en plusieurs fichiers, puis recommencez.",
            413,
            "fichier_trop_gros",
        )
    fichier = request.FILES.get("fichier")
    if fichier is not None:
        groupe = request.POST.get("groupe") or None
        try:
            imp = services.recevoir(
                fichier, fichier.name, source=Import.Source.WEB, utilisateur=request.user, groupe=groupe,
                horodatage=dates.du_navigateur(request.POST.get("date")),
            )  # fmt: skip
        except services.ImportRefuse as erreur:
            return _json_erreur(erreur.message, erreur.statut, erreur.code)
        statut = 200 if imp.deja_recu or groupe else 201
        return JsonResponse({"import": resume_import(imp, request.user)}, status=statut)
    return _deposer_sans_javascript(request)


def _deposer_sans_javascript(request):
    """Formulaire classique (navigateur sans JavaScript) : tous les fichiers dans une seule requête."""
    formulaire = DepotFormulaire(request.POST, request.FILES)
    envoyes = request.FILES.getlist("fichiers")
    if not envoyes:
        messages.error(request, "Aucun fichier n'a été reçu. Choisissez un ou plusieurs fichiers, puis recommencez.")
        return redirect("importation:deposer")
    groupe = None
    if formulaire.is_valid() and formulaire.cleaned_data.get("une_seule_partition") and len(envoyes) > 1:
        if all(services.extension(fichier.name) in services.EXTENSIONS_IMAGES for fichier in envoyes):
            groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=request.user)
    recus, refus = 0, []
    for fichier in envoyes:
        try:
            services.recevoir(
                fichier,
                fichier.name,
                source=Import.Source.WEB,
                utilisateur=request.user,
                groupe=str(groupe.uuid) if groupe else None,
            )
            recus += 1
        except services.ImportRefuse as erreur:
            refus.append(erreur.message)
    if groupe is not None and recus:
        try:
            services.terminer_groupe(groupe, par=request.user)
        except services.ImportRefuse as erreur:
            refus.append(erreur.message)
    if recus:
        messages.success(
            request,
            f"{recus} fichier{'s' if recus > 1 else ''} reçu{'s' if recus > 1 else ''} : "
            "les partitions apparaîtront dans « À vérifier » dès la fin de leur analyse.",
        )
    for message in refus:
        messages.error(request, message)
    return redirect("importation:liste")


def _dossier_a_importer_nas():
    """Le chemin du dossier « À importer » tel qu'on le voit sur le NAS (si l'installation l'a donné)."""
    base = (settings.PARTITIONS_BIBLIOTHEQUE_NAS or "").rstrip("/")
    return f"{base}/{fichiers.DOSSIER_A_IMPORTER}" if base else ""


@connexion_requise_json
@require_POST
def groupe(request):
    """Ouvre un import groupé (« Ces photos forment une seule partition »)."""
    imp = services.creer_groupe(source=Import.Source.WEB, utilisateur=request.user)
    return JsonResponse({"groupe": str(imp.uuid)}, status=201)


@connexion_requise_json
@require_POST
def groupe_terminer(request, uuid):
    imp = _import_ou_404(request, uuid)
    try:
        services.terminer_groupe(imp, par=request.user)
    except services.ImportRefuse as erreur:
        return _json_erreur(erreur.message, erreur.statut, erreur.code)
    imp.refresh_from_db()
    return JsonResponse({"import": resume_import(imp, request.user)})


@connexion_requise_json
@require_GET
def etats(request):
    """État de quelques imports (page de dépôt) : ?uuid=…&uuid=…"""
    demandes = request.GET.getlist("uuid")[:50]
    valides = []
    for valeur in demandes:
        try:
            valides.append(uuid_module.UUID(valeur))
        except ValueError:
            continue
    imports = droits.visibles(request.user, Import).filter(uuid__in=valides)
    return JsonResponse({"imports": [resume_import(imp, request.user, avec_progression=True) for imp in imports]})


# ---------------------------------------------------------------------------
# Vérification
# ---------------------------------------------------------------------------


def _pages_pour_verification(imp):
    pages_analyse = (imp.analyse or {}).get("pages") or []
    paysages = pages_doubles.pages_en_paysage(imp) if imp.chemin_pdf else []
    pages = []
    for index in range(imp.nb_pages or 0):
        page = pages_analyse[index] if index < len(pages_analyse) and isinstance(pages_analyse[index], dict) else {}
        instrument = page.get("instrument") if isinstance(page.get("instrument"), dict) else None
        pages.append(
            {
                "index": index,
                "type": page.get("type") or "",
                "rotation": services.rotation_page(imp, index),
                "double": bool(page.get("page_double")),
                "paysage": index < len(paysages) and paysages[index],
                "deux_parties": bool(page.get("seconde_partie")),
                "sans_portee": bool(page) and not page.get("portees"),
                "entete": " ".join(str(page.get("entete") or "").split())[:300],
                "titre": page.get("titre") or "",
                "instrument": (
                    {
                        "nom": instrument.get("nom") or "",
                        "transposition": instrument.get("transposition") or "",
                        "pupitre": instrument.get("pupitre") or "",
                        "cle": instrument.get("cle") or "",
                    }
                    if instrument and instrument.get("nom")
                    else None
                ),
            }
        )
    return pages


def _proposition_pour_verification(imp, compte):
    if imp.proposition and (imp.proposition.get("segments") or imp.proposition.get("oeuvres")):
        return services.proposition_pour(actualisation.actualiser(imp, imp.proposition), compte)
    # Analyse impossible : une proposition simple, à corriger à la main.
    return services.proposition_pour(services.proposition_de_secours(imp), compte)


def _oeuvres_existantes(proposition):
    uuids = set()
    for oeuvre in proposition.get("oeuvres") or []:
        if oeuvre.get("existante"):
            uuids.add(str(oeuvre["existante"]))
    return {
        str(oeuvre.uuid): {
            "uuid": str(oeuvre.uuid),
            "titre": oeuvre.titre,
            "compositeur": oeuvre.compositeur,
            "arrangeur": oeuvre.arrangeur,
        }
        for oeuvre in Oeuvre.objets_actifs.filter(uuid__in=uuids)
    }


def _sans_remplacement_interdit(proposition, compte):
    """
    L'analyse propose de remplacer une partition déjà là ; si elle est à quelqu'un d'autre, un simple
    utilisateur range la sienne à côté (« une partie de plus »), le seul choix que la page lui montre.
    """
    for segment in proposition.get("segments") or []:
        if segment.get("remplace"):
            ancienne = Partie.objects.filter(uuid=segment["remplace"]).first()
            if ancienne is not None and not droits.peut_remplacer(compte, ancienne):
                segment[actualisation.MARQUE_PARTIE] = str(segment["remplace"])  # ne pas le reproposer
                segment["remplace"] = None
    return proposition


def donnees_verification(imp, compte):
    """Tout ce dont la page de vérification a besoin, passé au JavaScript en JSON."""
    proposition = _sans_remplacement_interdit(_proposition_pour_verification(imp, compte), compte)
    file = file_a_verifier(compte)
    rang = next((numero for numero, autre in enumerate(file, start=1) if autre.pk == imp.pk), None)
    suivant = import_suivant(imp, compte)
    return {
        "import": {
            "uuid": str(imp.uuid),
            "nom": services.nom_affiche(imp),
            "etat": imp.etat,
            "nb_pages": imp.nb_pages or 0,
            "sur": services.est_sur(imp, compte=compte),
            "date": dates.de_l_import(imp).pour_page(),
        },
        "pages": _pages_pour_verification(imp),
        "proposition": proposition,
        "existantes": _oeuvres_existantes(proposition),
        "instruments": [
            {
                "nom": instrument.nom,
                "famille": instrument.get_famille_display(),
                "transposition": instrument.transposition_defaut,
                "cle": instrument.cle_defaut,
                "synonymes": instrument.synonymes or [],
            }
            for instrument in Instrument.objets_actifs.filter(actif=True).order_by("ordre", "nom")
        ],
        "ensembles": [
            {"uuid": str(ensemble.uuid), "nom": ensemble.nom}
            for ensemble in droits.visibles(compte, Ensemble).filter(supprime=False).order_by("nom")
        ],
        "choix": {
            "transpositions": [[valeur, libelle] for valeur, libelle in Transposition.choices],
            "cles": [[valeur, libelle] for valeur, libelle in Cle.choices],
            "types": [[valeur, libelle] for valeur, libelle in Partie.Type.choices],
        },
        "seuil": services.seuil_validation_masse(),
        "file": {"rang": rang, "total": len(file)},
        "urls": {
            "miniature": reverse("importation:page", args=[imp.uuid, 0]).replace("/0.jpg", "/__PAGE__.jpg"),
            "enregistrer": reverse("importation:enregistrer", args=[imp.uuid]),
            "valider": reverse("importation:valider", args=[imp.uuid]),
            "ecarter": reverse("importation:ecarter", args=[imp.uuid]),
            "chercher_oeuvres": reverse("importation:chercher_oeuvres"),
            "parties_oeuvre": reverse("importation:parties_oeuvre", args=["00000000-0000-0000-0000-000000000000"]).replace(
                "00000000-0000-0000-0000-000000000000", "__UUID__"
            ),
            "liste": reverse("importation:liste"),
            "suivant": reverse("importation:verifier", args=[suivant.uuid]) if suivant else None,
        },
    }


@login_required
@require_GET
def verifier(request, uuid):
    from exploitation.outils import alerte_disque  # place mesurée en direct (SFI-05)

    regard = droits.Regard(request.user)
    imp = get_object_or_404(regard.visibles(Import), uuid=uuid)
    imp.message = services.message_pour(imp, regard)  # pour l'affichage seulement : rien n'est enregistré ici
    editable = imp.etat == Import.Etat.A_VERIFIER or (
        imp.etat == Import.Etat.ERREUR and bool(imp.chemin_pdf) and bool(imp.nb_pages)
    )
    peut_traiter = droits.peut_traiter_import(regard, imp)
    en_validation = services.validation_en_cours(imp)
    contexte = {
        "imp": imp,
        "nom": services.nom_affiche(imp),
        "titre": titre_import(imp, regard),
        "source": LIBELLES_SOURCE.get(imp.source, ""),
        "editable": editable and peut_traiter and not en_validation,
        "peut_traiter": peut_traiter,
        "en_validation": en_validation,
        "progression": services.progression(imp) if imp.etat in (Import.Etat.RECU, Import.Etat.ANALYSE) else None,
        "peut_reprendre": peut_traiter and imp.etat in (Import.Etat.ECARTE, Import.Etat.ERREUR) and not imp.doublon_de_id,
        "oeuvres": _oeuvres_rangees(imp, regard),
        "alerte_disque": alerte_disque(),
    }
    if contexte["editable"]:
        contexte["date_fichier"] = dates.de_l_import(imp)
        contexte["donnees"] = donnees_verification(imp, request.user)
        contexte["indications"] = indications.pour_affichage(imp, contexte["donnees"]["proposition"])
        contexte["dossier_de_claude"] = services.sous_dossier(imp) if imp.source == Import.Source.CLAUDE else ""
    return render(request, "importation/verifier.html", contexte)


@login_required
@require_GET
def page(request, uuid, page):
    """Image d'une page de l'import : ?largeur=200|400|800|1600 et, pour la bande d'en-tête, bande=entete."""
    from bibliotheque import miniatures

    imp = _import_ou_404(request, uuid)
    try:
        largeur = int(request.GET.get("largeur") or 200)
    except ValueError:
        return HttpResponseBadRequest("Largeur incorrecte.")
    bande = request.GET.get("bande") or ""
    if bande not in ("", "entete") or largeur not in services.TAILLES_MINIATURES:
        return HttpResponseBadRequest("Demande incorrecte.")
    if not imp.chemin_pdf:
        raise Http404("Pas de PDF pour cet import.")
    try:
        chemin = services.miniature_page(imp, page, largeur, bande=bande)
    except miniatures.PageIntrouvable:
        raise Http404("Page introuvable.") from None
    except Exception:  # noqa: BLE001 - PDF absent ou page qui ne se rend pas : l'image manque, la page reste utilisable
        logger.warning("Image de la page %s de l'import %s impossible", page, imp.uuid, exc_info=True)
        raise Http404("Image impossible.") from None
    reponse = FileResponse(open(chemin, "rb"), content_type="image/jpeg")
    reponse["Cache-Control"] = "private, max-age=3600"
    return reponse


@login_required
@require_GET
def pdf(request, uuid):
    """Le PDF analysé (l'original, ou la conversion des photos), pour l'ouvrir dans le navigateur."""
    imp = _import_ou_404(request, uuid)
    if not imp.chemin_pdf:
        raise Http404("Pas de PDF pour cet import.")
    chemin = services.chemin_pdf_absolu(imp)
    if not chemin.is_file():
        raise Http404("PDF introuvable.")
    nom = services.nom_affiche(imp)
    if not nom.lower().endswith(".pdf"):
        nom = f"{nom.rsplit('.', 1)[0]}.pdf"
    return FileResponse(open(chemin, "rb"), content_type="application/pdf", filename=nom, as_attachment=False)


@connexion_requise_json
@require_POST
def enregistrer(request, uuid):
    """Enregistrement automatique de la proposition corrigée (page de vérification)."""
    imp = _import_ou_404(request, uuid)
    try:
        donnees = _lire_json(request) or {}
        propre = services.enregistrer_proposition(imp, donnees.get("proposition"), par=request.user, via="web")
    except (ValueError, services.PropositionInvalide) as erreur:
        return _json_erreur(str(erreur), 422)
    imp.refresh_from_db()
    return JsonResponse({"proposition": propre, "sur": services.est_sur(imp, compte=request.user)})


@connexion_requise_json
@require_POST
def valider(request, uuid):
    """Confie la validation au worker, puis indique l'import suivant à vérifier."""
    imp = _import_ou_404(request, uuid)
    try:
        donnees = _lire_json(request)
        proposition = (donnees or {}).get("proposition")
        services.demander_validation(imp, proposition, par=request.user, via="web")
    except (ValueError, services.PropositionInvalide) as erreur:
        if _veut_json(request):
            return _json_erreur(str(erreur), 422)
        messages.error(request, str(erreur))
        return redirect("importation:verifier", uuid=imp.uuid)
    imp.refresh_from_db()
    nb = len([segment for segment in imp.proposition["segments"] if not segment["ecarte"]])
    messages.success(
        request,
        f"« {titre_import(imp, request.user)} » est validé : {'sa partie' if nb == 1 else f'ses {nb} parties'} "
        f"{'est rangée' if nb == 1 else 'sont rangées'} dans la bibliothèque dans un instant.",
    )
    suivant = import_suivant(imp, request.user)
    adresse = reverse("importation:verifier", args=[suivant.uuid]) if suivant else reverse("importation:liste")
    if _veut_json(request):
        return JsonResponse({"suivant": adresse, "a_suivre": suivant is not None})
    return redirect(adresse)


@connexion_requise_json
@require_POST
def ecarter(request, uuid):
    imp = _import_ou_404(request, uuid)
    try:
        services.ecarter(imp, par=request.user, via="web")
    except services.PropositionInvalide as erreur:
        if _veut_json(request):
            return _json_erreur(str(erreur), 409)
        messages.error(request, str(erreur))
        return redirect("importation:liste")
    messages.success(request, f"« {services.nom_affiche(imp)} » est écarté. L'original reste dans le dossier Originaux.")
    suivant = import_suivant(imp, request.user) if request.POST.get("suivant") != "non" else None
    adresse = reverse("importation:verifier", args=[suivant.uuid]) if suivant else reverse("importation:liste")
    if _veut_json(request):
        return JsonResponse({"suivant": adresse})
    return redirect(adresse)


@login_required
@require_POST
def reprendre(request, uuid):
    imp = _import_ou_404(request, uuid)
    try:
        services.reprendre(imp, par=request.user, via="web")
    except services.PropositionInvalide as erreur:
        messages.error(request, str(erreur))
        return redirect("importation:liste")
    imp.refresh_from_db()
    if imp.etat == Import.Etat.A_VERIFIER:
        messages.success(request, f"« {services.nom_affiche(imp)} » est de nouveau à vérifier.")
        return redirect("importation:verifier", uuid=imp.uuid)
    messages.success(request, f"L'analyse de « {services.nom_affiche(imp)} » est relancée.")
    return redirect("importation:liste")


@login_required
@require_POST
def valider_sures(request):
    """Validation en masse des imports dont la confiance atteint le seuil (I8)."""
    nombre = 0
    for imp in services.imports_surs(compte=request.user):
        try:
            services.demander_validation(imp, None, par=request.user, via="web")
            nombre += 1
        except services.PropositionInvalide as erreur:
            messages.error(request, f"« {titre_import(imp, request.user)} » n'a pas été validé : {erreur}")
    if nombre:
        messages.success(
            request,
            f"{nombre} import{'s' if nombre > 1 else ''} validé{'s' if nombre > 1 else ''} : "
            "les parties sont rangées dans la bibliothèque dans un instant.",
        )
    else:
        messages.info(request, "Aucun import n'a une confiance suffisante pour être validé sans vérification.")
    return redirect("importation:liste")


@connexion_requise_json
@require_GET
def chercher_oeuvres(request):
    return JsonResponse({"oeuvres": services.chercher_oeuvres(request.GET.get("q", ""), request.user)})


@connexion_requise_json
@require_GET
def parties_oeuvre(request, uuid):
    """Les parties actuelles d'une œuvre existante que ce compte peut remplacer (« Nouvelle version de… »)."""
    regard = droits.Regard(request.user)
    oeuvre = get_object_or_404(regard.visibles(Oeuvre).filter(supprime=False), uuid=uuid)
    actuelles = Partie.objets_actifs.filter(oeuvre=oeuvre, remplacee_par__isnull=True)
    parties = [
        partie
        for partie in actuelles.select_related("instrument", "fichier").order_by("ordre", "id")
        if droits.peut_remplacer(regard, partie)
    ]
    recus = dates.des_fichiers(partie.fichier for partie in parties)
    return JsonResponse(
        {
            "oeuvre": {"uuid": str(oeuvre.uuid), "titre": oeuvre.titre, "compositeur": oeuvre.compositeur},
            "parties": [
                {
                    "uuid": str(partie.uuid),
                    "libelle": partie.libelle_affiche,
                    "instrument": partie.instrument.nom if partie.instrument_id else "",
                    "pupitre": partie.pupitre,
                    "nb_pages": partie.fichier.nb_pages,
                    "date": recus[partie.fichier_id].pour_page(),
                }
                for partie in parties
            ],
        }
    )


# ---------------------------------------------------------------------------
# Dossiers du NAS
# ---------------------------------------------------------------------------


def _fil(chemin):
    """Fil d'Ariane : [(libellé, chemin)] de la racine au dossier affiché."""
    fil = [("Dossiers partagés", "")]
    if not chemin:
        return fil
    partage = next((p for p in dossier.partages() if chemin == p or chemin.startswith(p + "/")), None)
    if partage is None:
        return fil + [(chemin, chemin)]
    fil.append((partage, partage))
    courant = partage
    for morceau in chemin[len(partage):].strip("/").split("/"):
        if morceau:
            courant = f"{courant}/{morceau}"
            fil.append((morceau, courant))
    return fil


@droits.administrateur_requis
@require_http_methods(["GET", "POST"])
def explorer(request):
    if request.method == "POST":
        chemin = request.POST.get("chemin", "")
        try:
            chemin = dossier.normaliser_chemin(chemin)
            dossier.planifier_import(chemin, utilisateur=request.user)
        except dossier.CheminRefuse as erreur:
            messages.error(request, str(erreur))
            return redirect(f"{reverse('importation:explorer')}?{urlencode({'chemin': chemin})}")
        messages.success(
            request,
            f"La copie du dossier « {chemin} » a commencé. Le dossier d'origine n'est pas modifié ; "
            "les partitions apparaîtront ici au fur et à mesure de leur analyse.",
        )
        return redirect("importation:liste")

    erreur = None
    contenu = None
    try:
        chemin = dossier.normaliser_chemin(request.GET.get("chemin", ""))
    except dossier.CheminRefuse as refus:
        chemin, erreur = "", str(refus)
    if erreur is None:
        try:
            contenu = dossier.demander_exploration(chemin)
        except (dossier.CheminRefuse, dossier.ExplorationImpossible) as refus:
            erreur = str(refus)
    return render(
        request,
        "importation/explorer.html",
        {
            "chemin": chemin,
            "contenu": contenu,
            "erreur": erreur,
            "fil": _fil(chemin),
            "partages": dossier.partages(),
        },
    )
