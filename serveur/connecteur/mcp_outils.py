"""
Outils proposés à Claude par le serveur MCP (architecture §14, cahier des charges §3.8).

Même mécanique que triphotos (coeur/mcp_outils.py) : chaque outil est une fonction décorée par
@outil. Le décorateur décrit l'outil à Claude (nom, explication, paramètres) ; la fonction fait le
travail et renvoie un dictionnaire, transmis à Claude en JSON (avec des images JPEG quand elle
renvoie AvecImages). Une ErreurOutil est renvoyée à Claude comme message d'erreur : il peut
corriger sa demande.

Règles (règles d'or et architecture §9) :
  - aucune écriture directe : les outils n'écrivent que par les fonctions partagées
    (bibliotheque.historique.tracer, corbeille, setlists, Synchronisable.save qui attribue la
    révision), par importation.services, et par web.formulaires et web.ecritures pour les formations
    et les pupitres (mêmes contrôles et mêmes écritures que la page Formations) ; chaque
    modification est tracée « via Claude » ;
  - aucun outil ne prend un chemin de fichier, n'efface une partition, ne vide la corbeille ni ne
    touche aux originaux ; les réponses ne contiennent que des noms, des dates, des nombres et des
    uuid, et des images réduites seulement quand on les demande (tailles bornées, images.py) ;
  - validation en masse : au-delà d'un import, valider_imports répond d'abord ce qu'il ferait ;
    confirmer=true seulement après l'accord explicite de la personne ;
  - aucune entrée/sortie de fichier dans une transaction (§4.0.2) : pas de transaction autour des
    outils, chaque écriture a sa transaction courte.

Rien de personnel ici (image Docker publique) : les données viennent de la base.
"""
import base64
import datetime
import json
import logging
import re
import unicodedata
import uuid as uuid_module
from functools import partial

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from bibliotheque import (
    corbeille,
    correspondance,
    geometrie,
    historique,
    miniatures,
    normalisation,
    ordre_lecture,
    pertes,
    setlists,
)
from bibliotheque import parties as module_parties
from bibliotheque.models import (
    Cle,
    Ensemble,
    Fichier,
    Historique,
    MorceauArchive,
    Oeuvre,
    Partie,
    Pupitre,
    Repertoire,
    Setlist,
    Tache,
    Transposition,
)
from bibliotheque.taches import planifier_rangement

from . import images, lectures

journal = logging.getLogger(__name__)

VIA = "claude"
LIMITE_RECHERCHE = 20
LIMITE_RECHERCHE_MAX = 100
ENTETES_MAX = 12  # images par appel de voir_entetes (12 × 60 Ko au plus)
PAGES_LUES_MAX = 150  # pages détaillées par voir_import
IMPORTS_LISTES_MAX = 50
IMPORTS_A_VALIDER_MAX = 50
HISTORIQUE_DEFAUT = 30
HISTORIQUE_MAX = 200
SEUIL_ETIQUETTE_DOUTEUSE = 0.6  # §14 : pages dont la confiance d'étiquette est < 0,6
TYPES_AVEC_ETIQUETTE = ("partie", "tablature")


class ErreurOutil(Exception):
    """Erreur expliquée à Claude (en français), qui peut corriger sa demande."""


class OutilInconnu(Exception):
    pass


class AvecImages:
    """Résultat d'outil accompagné d'images JPEG : [(légende, octets)], montrées dans cet ordre."""

    def __init__(self, donnees, images_):
        self.donnees = donnees
        self.images = images_


OUTILS = {}

ENTIER = {"type": "integer"}
TEXTE = {"type": "string"}
BOOLEEN = {"type": "boolean"}
OBJET = {"type": "object"}
UUID = {"type": "string", "description": "Identifiant (uuid), repris tel quel d'une réponse précédente."}
DATE = {"type": "string", "description": "Date au format AAAA-MM-JJ."}
PAGE = {"type": "integer", "description": "Index de page à partir de 0 (page 1 du document = 0), comme debut/fin des segments."}


def outil(nom, titre, description, proprietes=None, requis=(), lecture_seule=False, destructif=False):
    def decorer(fonction):
        OUTILS[nom] = (
            {
                "name": nom,
                "title": titre,
                "description": description,
                "inputSchema": {
                    "type": "object",
                    "properties": proprietes or {},
                    "required": list(requis),
                    "additionalProperties": False,
                },
                "annotations": {
                    "title": titre,
                    "readOnlyHint": lecture_seule,
                    "destructiveHint": destructif,
                    "idempotentHint": lecture_seule,
                    "openWorldHint": False,
                },
            },
            fonction,
        )
        return fonction

    return decorer


def definitions():
    return [definition for definition, _ in OUTILS.values()]


_TYPES = {"string": str, "boolean": bool, "array": list, "object": dict}


def _du_type(valeur, attendu):
    if isinstance(valeur, bool):
        return attendu == "boolean"
    if attendu == "integer":
        return isinstance(valeur, int)
    if attendu == "number":
        return isinstance(valeur, (int, float))
    return attendu not in _TYPES or isinstance(valeur, _TYPES[attendu])


def _verifier_arguments(definition, arguments):
    schema = definition["inputSchema"]
    if not isinstance(arguments, dict):
        raise ErreurOutil("Les arguments doivent être un objet JSON.")
    inconnus = set(arguments) - set(schema["properties"])
    if inconnus:
        raise ErreurOutil(f"Paramètre(s) inconnu(s) : {', '.join(sorted(inconnus))}.")
    manquants = [p for p in schema["required"] if arguments.get(p) is None]
    if manquants:
        raise ErreurOutil(f"Paramètre(s) obligatoire(s) manquant(s) : {', '.join(manquants)}.")
    for cle, valeur in arguments.items():
        if valeur is None:
            continue
        propriete = schema["properties"][cle]
        attendus = propriete.get("type")
        attendus = attendus if isinstance(attendus, list) else [attendus] if attendus else []
        if attendus and not any(_du_type(valeur, attendu) for attendu in attendus):
            raise ErreurOutil(f"« {cle} » doit être de type {' ou '.join(attendus)}.")
        if "enum" in propriete and valeur not in propriete["enum"]:
            raise ErreurOutil(f"« {cle} » : valeurs permises {', '.join(str(v) or '« »' for v in propriete['enum'])}.")
        if isinstance(valeur, list) and "items" in propriete:
            attendu = propriete["items"].get("type")
            if attendu and not all(_du_type(element, attendu) for element in valeur):
                raise ErreurOutil(f"« {cle} » : chaque élément doit être de type {attendu}.")


def _erreurs_attendues():
    """Exceptions des fonctions partagées dont le message (en français) est fait pour être lu."""
    from importation import services
    from web.ecritures import EcritureRefusee

    return (
        ErreurOutil,
        EcritureRefusee,
        setlists.SetlistInvalide,
        services.PropositionInvalide,
        ordre_lecture.ErreurOrdreLecture,
        module_parties.ModificationImpossible,
        miniatures.PageIntrouvable,
        images.TexteIndisponible,
    )


def appeler(nom, arguments, utilisateur):
    """Exécute un outil et renvoie le résultat au format MCP (tools/call)."""
    if nom not in OUTILS:
        raise OutilInconnu(nom)
    definition, fonction = OUTILS[nom]
    try:
        _verifier_arguments(definition, arguments)
        resultat = fonction(utilisateur, **{k: v for k, v in arguments.items() if v is not None})
    except _erreurs_attendues() as e:
        return {"content": [{"type": "text", "text": str(e)}], "isError": True}
    except Exception:
        journal.exception("Erreur dans l'outil MCP %s", nom)
        return {
            "content": [{"type": "text", "text": "Erreur interne de l'application (voir le journal du conteneur)."}],
            "isError": True,
        }
    images_ = []
    if isinstance(resultat, AvecImages):
        images_, resultat = resultat.images, resultat.donnees
    texte = resultat if isinstance(resultat, str) else json.dumps(resultat, ensure_ascii=False, default=str)
    contenu = [{"type": "text", "text": texte}]
    for legende, octets in images_:
        contenu.append({"type": "text", "text": legende})
        contenu.append({"type": "image", "mimeType": "image/jpeg", "data": base64.b64encode(octets).decode("ascii")})
    return {"content": contenu, "isError": False}


# ---------------------------------------------------------------------------
# Aides
# ---------------------------------------------------------------------------


def _uuid(valeur, quoi):
    try:
        return str(uuid_module.UUID(str(valeur)))
    except (TypeError, ValueError, AttributeError):
        raise ErreurOutil(f"{quoi} : « {valeur} » n'est pas un uuid. Reprendre l'uuid d'une réponse précédente.") from None


def _oeuvre(valeur):
    oeuvre = Oeuvre.objects.filter(uuid=_uuid(valeur, "Œuvre")).first()
    if oeuvre is None:
        raise ErreurOutil("Aucune œuvre n'a cet uuid (chercher_oeuvres pour la retrouver).")
    return oeuvre


def _partie(valeur):
    partie = Partie.objects.filter(uuid=_uuid(valeur, "Partie")).select_related("oeuvre", "instrument", "fichier").first()
    if partie is None:
        raise ErreurOutil("Aucune partie n'a cet uuid (voir_oeuvre donne les parties d'une œuvre).")
    return partie


def _ensemble(valeur, *, actif=True):
    """Une formation par son uuid ou son nom exact (sans tenir compte de la casse)."""
    texte = str(valeur or "").strip()
    try:
        ensemble = Ensemble.objects.filter(uuid=uuid_module.UUID(texte)).first()
    except ValueError:
        trouves = [e for e in Ensemble.objets_actifs.all() if e.nom.lower() == texte.lower()]
        if len(trouves) > 1:
            raise ErreurOutil(
                f"Plusieurs formations s'appellent « {texte} » : redonner l'uuid de la bonne "
                f"({', '.join(str(e.uuid) for e in trouves)} ; lister_ensembles pour les distinguer)."
            ) from None
        ensemble = trouves[0] if trouves else None
    if ensemble is None:
        raise ErreurOutil(f"Formation « {texte} » inconnue (lister_ensembles donne les formations et leurs uuid).")
    if actif and ensemble.supprime:
        raise ErreurOutil(f"La formation « {ensemble.nom} » est à la corbeille : la restaurer d'abord dans l'appli.")
    return ensemble


def _setlist(valeur):
    setlist = Setlist.objects.filter(uuid=_uuid(valeur, "Setlist")).select_related("ensemble", "proprietaire__profil").first()
    if setlist is None:
        raise ErreurOutil("Aucune setlist n'a cet uuid (lister_setlists pour la retrouver).")
    return setlist


def _import(valeur):
    from importation.models import Import

    imp = Import.objects.filter(uuid=_uuid(valeur, "Import")).select_related("utilisateur__profil", "doublon_de").first()
    if imp is None:
        raise ErreurOutil("Aucun import n'a cet uuid (lister_imports pour les retrouver).")
    return imp


def _texte_court(nom, valeur, longueur, *, vide_permis=True):
    if valeur is None:
        valeur = ""
    if not isinstance(valeur, str):
        raise ErreurOutil(f"« {nom} » est un texte.")
    valeur = " ".join(valeur.split())
    if not valeur and not vide_permis:
        raise ErreurOutil(f"« {nom} » ne peut pas être vide.")
    if len(valeur) > longueur:
        raise ErreurOutil(f"« {nom} » a au plus {longueur} caractères.")
    return valeur


def _verifier_decalage(decalage):
    if decalage < 0:
        raise ErreurOutil("« decalage » est un nombre positif ou nul (0 pour commencer au début).")


def _jour(texte, nom):
    try:
        return datetime.date.fromisoformat(str(texte))
    except ValueError:
        raise ErreurOutil(f"« {nom} » : date au format AAAA-MM-JJ attendue.") from None


def _date_debut(texte, nom):
    try:
        jour = datetime.date.fromisoformat(str(texte))
    except ValueError:
        raise ErreurOutil(f"« {nom} » : date au format AAAA-MM-JJ attendue.") from None
    return timezone.make_aware(datetime.datetime.combine(jour, datetime.time()))


def _avant_apres(objet, champs):
    return {champ: _valeur_json(getattr(objet, champ)) for champ in champs}


def _valeur_json(valeur):
    if valeur is None or isinstance(valeur, (str, int, float, bool, list, dict)):
        return valeur
    return str(valeur)


# ---------------------------------------------------------------------------
# Vue d'ensemble
# ---------------------------------------------------------------------------


@outil(
    "etat_bibliotheque",
    "État de la bibliothèque",
    "Vue d'ensemble, à appeler en premier : nombre d'œuvres et de parties, imports à vérifier (et combien sont "
    "« sûrs », validables d'un coup), imports en cours ou en erreur, prochaines setlists avec les morceaux sans "
    "partie pour chaque compte, alertes (concert de la semaine sans partie, fichiers altérés ou manquants), "
    "tâches en erreur, état du worker et de la dernière sauvegarde, et « a_faire ».",
    lecture_seule=True,
)
def etat_bibliotheque(utilisateur):
    from importation import services
    from importation.models import Import

    imports = Import.objects.all()
    a_verifier = list(imports.filter(etat=Import.Etat.A_VERIFIER).order_by("cree_le", "id"))
    surs = [imp for imp in a_verifier if services.est_sur(imp) and not services.validation_en_cours(imp)]
    en_cours = imports.filter(etat__in=[Import.Etat.RECU, Import.Etat.ANALYSE]).count()
    en_erreur = imports.filter(etat=Import.Etat.ERREUR).count()
    fichiers_a_probleme = Fichier.objects.filter(etat__in=[Fichier.Etat.MANQUANT, Fichier.Etat.ALTERE]).count()
    taches_erreur = list(Tache.objects.filter(etat=Tache.Etat.ERREUR).order_by("-fin", "-id")[:10])
    prochaines = lectures.setlists_a_venir(limite=5)

    compteurs = {
        "oeuvres": Oeuvre.objets_actifs.count(),
        "parties": Partie.objets_actifs.filter(remplacee_par__isnull=True).count(),
        "oeuvres_sans_partie": Oeuvre.objets_actifs.annotate(
            n=Count("parties", filter=Q(parties__supprime=False))
        ).filter(n=0).count(),
        "formations": Ensemble.objets_actifs.filter(archive=False).count(),
        "setlists_a_venir": len(lectures.setlists_a_venir()),
    }
    alertes = lectures.alertes_setlists()
    if fichiers_a_probleme:
        alertes.append(
            f"{fichiers_a_probleme} fichier(s) de la bibliothèque manquant(s) ou altéré(s) : voir la page État de l'appli."
        )
    worker = _etat_worker()
    if worker and not worker["en_marche"]:
        alertes.append(f"Worker : {worker['message']} Les imports et les validations attendent qu'il reparte.")

    a_faire = []
    if a_verifier:
        texte = f"{len(a_verifier)} import(s) à vérifier (lister_imports, puis voir_import et voir_entetes)."
        if surs:
            texte += f" Dont {len(surs)} sûr(s) : validables d'un coup avec valider_imports, après accord de la personne."
        a_faire.append(texte)
    if en_erreur:
        a_faire.append(f"{en_erreur} import(s) en erreur (lister_imports etat=erreur) : dire à la personne ce qui s'est passé.")
    for compte in lectures.comptes():
        if not lectures.pupitres_de(compte):
            a_faire.append(
                f"{lectures.nom_compte(compte)} n'a aucun pupitre : sans pupitre, la tablette ne sait pas quelle est sa "
                "partie (enregistrer_pupitre avec ce que la personne indique, ou l'appli, Formations)."
            )
    if taches_erreur:
        a_faire.append(f"{len(taches_erreur)} tâche(s) du worker en erreur : la personne peut les relancer depuis la page État.")

    from exploitation.execution import libelle

    return {
        "aujourd_hui": lectures.aujourdhui().isoformat(),
        "connecte": lectures.nom_compte(utilisateur),
        "comptes": [lectures.nom_compte(c) for c in lectures.comptes()],
        "compteurs": compteurs,
        "imports": {
            "a_verifier": len(a_verifier),
            "surs": len(surs),
            "en_cours": en_cours,
            "en_erreur": en_erreur,
            "a_verifier_premiers": [lectures.resume_import(imp) for imp in a_verifier[:10]],
            "seuil_validation_masse": services.seuil_validation_masse(),
        },
        "prochaines_setlists": [lectures.resume_setlist(s) for s in prochaines],
        "alertes": alertes,
        "taches_en_erreur": [
            {"tache": libelle(t.type), "quand": lectures.quand(t.fin or t.cree_le), "message": (t.message or "")[:300]}
            for t in taches_erreur
        ],
        "worker": worker,
        "derniere_sauvegarde": _derniere_sauvegarde(),
        "a_faire": a_faire,
    }


def _etat_worker():
    try:
        from exploitation import sante

        etat = sante.etat_worker()
    except Exception:  # noqa: BLE001 - l'état du worker est une information, pas une condition
        journal.warning("État du worker illisible", exc_info=True)
        return None
    return {"en_marche": etat["en_marche"], "message": etat["message"], "vu_le": lectures.quand(etat["vu_le"])}


def _derniere_sauvegarde():
    try:
        from exploitation import sauvegardes

        fichiers_ = sauvegardes.inventaire()["fichiers"]
    except Exception:  # noqa: BLE001
        journal.warning("Inventaire des sauvegardes illisible", exc_info=True)
        return None
    if not fichiers_:
        return None
    return lectures.quand(fichiers_[0].get("date"))


# ---------------------------------------------------------------------------
# Œuvres et parties
# ---------------------------------------------------------------------------

STATUTS_REPERTOIRE = [choix.value for choix in Repertoire.Statut]


def _score(cherche, mots, cible):
    if all(mot in cible for mot in mots):
        return 1.0
    from rapidfuzz import fuzz

    return max(fuzz.partial_ratio(cherche, cible), fuzz.token_set_ratio(cherche, cible)) / 100


@outil(
    "chercher_oeuvres",
    "Chercher des œuvres",
    "Recherche dans la bibliothèque (œuvres actives) : par texte (titre, compositeur, arrangeur, étiquettes ; "
    "fautes de frappe tolérées), par formation (uuid ou nom : son répertoire), par statut de répertoire, par "
    "instrument (nom ou synonyme : œuvres qui ont une partie de cet instrument). Sans critère : toutes, par "
    "ordre alphabétique. Renvoie l'uuid, le titre, le compositeur, le nombre de parties et les formations.",
    {
        "texte": TEXTE,
        "ensemble": {**TEXTE, "description": "Formation (uuid ou nom exact)."},
        "instrument": {**TEXTE, "description": "Instrument (« Clarinette », « sax alto »...)."},
        "statut": {**TEXTE, "enum": STATUTS_REPERTOIRE, "description": "Statut au répertoire (avec ou sans formation)."},
        "limite": {**ENTIER, "description": f"Nombre de résultats (défaut {LIMITE_RECHERCHE}, au plus {LIMITE_RECHERCHE_MAX})."},
        "decalage": {**ENTIER, "description": "Nombre de résultats à sauter (défaut 0), pour voir la suite d'une longue liste."},
    },
    lecture_seule=True,
)
def chercher_oeuvres(utilisateur, texte=None, ensemble=None, instrument=None, statut=None, limite=LIMITE_RECHERCHE, decalage=0):
    if not 1 <= limite <= LIMITE_RECHERCHE_MAX:
        raise ErreurOutil(f"« limite » va de 1 à {LIMITE_RECHERCHE_MAX}.")
    _verifier_decalage(decalage)
    oeuvres = Oeuvre.objets_actifs.all()
    criteres = {}
    if ensemble:
        formation = _ensemble(ensemble)
        lignes = Repertoire.objets_actifs.filter(ensemble=formation)
        if statut:
            lignes = lignes.filter(statut=statut)
        oeuvres = oeuvres.filter(pk__in=lignes.values("oeuvre_id"))
        criteres["formation"] = formation.nom
    elif statut:
        oeuvres = oeuvres.filter(pk__in=Repertoire.objets_actifs.filter(statut=statut, ensemble__supprime=False).values("oeuvre_id"))
    if statut:
        criteres["statut"] = statut
    if instrument:
        trouve = lectures.instrument_par_nom(instrument)
        if trouve is None:
            raise ErreurOutil(f"Instrument « {instrument} » inconnu : l'écrire comme dans la liste de l'appli (« Clarinette »).")
        oeuvres = oeuvres.filter(
            pk__in=Partie.objets_actifs.filter(instrument=trouve, remplacee_par__isnull=True).values("oeuvre_id")
        )
        criteres["instrument"] = trouve.nom
    candidates = list(oeuvres)
    if texte and normalisation.normaliser(texte):
        cherche = normalisation.normaliser(texte)
        mots = cherche.split()
        notees = []
        for oeuvre in candidates:
            cible = normalisation.normaliser(
                " ".join([oeuvre.titre, oeuvre.sous_titre, oeuvre.compositeur, oeuvre.arrangeur, oeuvre.parolier]
                         + [str(e) for e in oeuvre.etiquettes or []])
            )
            score = _score(cherche, mots, cible)
            if score >= 0.75:
                notees.append((score, oeuvre))
        notees.sort(key=lambda paire: (-paire[0], paire[1].titre_tri))
        candidates = [oeuvre for _score_, oeuvre in notees]
        criteres["texte"] = texte
    else:
        candidates.sort(key=lambda oeuvre: (oeuvre.titre_tri, oeuvre.pk))
    total = len(candidates)
    retenues = candidates[decalage : decalage + limite]
    ids = [oeuvre.pk for oeuvre in retenues]
    nb_parties = dict(
        Partie.objets_actifs.filter(oeuvre_id__in=ids, remplacee_par__isnull=True)
        .values_list("oeuvre_id")
        .annotate(n=Count("id"))
        .values_list("oeuvre_id", "n")
    )
    formations = {}
    archives = set(
        MorceauArchive.objets_actifs.filter(utilisateur=utilisateur, oeuvre_id__in=ids).values_list("ensemble_id", "oeuvre_id")
    )
    for ligne in Repertoire.objets_actifs.filter(oeuvre_id__in=ids, ensemble__supprime=False).select_related("ensemble"):
        archive = {"archive_pour_moi": True} if (ligne.ensemble_id, ligne.oeuvre_id) in archives else {}
        formations.setdefault(ligne.oeuvre_id, []).append({"nom": ligne.ensemble.nom, "statut": ligne.statut, **archive})
    resultat = {
        "criteres": criteres,
        "total": total,
        "oeuvres": [
            {**lectures.resume_oeuvre(o, avec_formations=formations.get(o.pk, [])), "parties": nb_parties.get(o.pk, 0)}
            for o in retenues
        ],
    }
    if decalage + len(retenues) < total:
        moyens = ["préciser la recherche (texte, formation, instrument, statut)"]
        if limite < LIMITE_RECHERCHE_MAX:
            moyens.append(f"augmenter « limite » (au plus {LIMITE_RECHERCHE_MAX})")
        moyens.append(f"decalage={decalage + len(retenues)} pour les suivantes")
        debut = f"Seules les {len(retenues)} premières" if not decalage else f"Seules les n° {decalage + 1} à {decalage + len(retenues)}"
        resultat["remarque"] = f"{debut} sont listées sur {total} : " + ", ".join(moyens[:-1]) + f" ou {moyens[-1]}."
    if not total:
        resultat["remarque"] = "Aucune œuvre trouvée. Essayer un mot du titre seul, ou le compositeur."
    elif not retenues:
        resultat["remarque"] = f"Aucune œuvre à partir du n° {decalage + 1} : il y en a {total} en tout."
    return resultat


def _remarque_sans_partie(oeuvre, courantes, a_la_corbeille):
    """
    Ce que Claude doit savoir d'une œuvre à la corbeille ou sans partie (CC-04) : restaurer plutôt que
    rescanner ; « Il me manque » seulement si l'œuvre y est vraiment, d'après la même fonction que la
    page et l'outil manquants (web.manquants.oeuvres_manquantes).
    """
    nombre = len(a_la_corbeille)
    ses_parties = "sa partie" if nombre == 1 else f"ses {nombre} parties"
    if oeuvre.supprime:
        avec = f" avec {ses_parties}" if nombre else ""
        return (
            f"Cette œuvre est à la corbeille{avec} : on peut la restaurer depuis la page Corbeille de l'appli "
            "(Claude ne peut pas la restaurer)."
        )
    if courantes:
        return None
    if nombre:
        sont = "Sa partie est à la corbeille" if nombre == 1 else f"Ses {nombre} parties sont à la corbeille"
        return f"{sont} : les restaurer depuis la page Corbeille de l'appli, ou numériser de nouvelles parties."
    from web.manquants import oeuvres_manquantes

    comptes = [
        lectures.nom_compte(compte)
        for compte in lectures.comptes()
        if any(ligne["oeuvre"].pk == oeuvre.pk for ligne in oeuvres_manquantes(compte, aujourd_hui=lectures.aujourdhui())["lignes"])
    ]
    if comptes:
        return f"Aucune partie : cette œuvre est à numériser (elle apparaît dans « Il me manque » de {' et de '.join(comptes)})."
    return "Aucune partie : cette œuvre est à numériser."


@outil(
    "voir_oeuvre",
    "Voir une œuvre",
    "Fiche complète d'une œuvre : champs, parties (uuid, libellé, instrument, transposition, clé, pupitre, "
    "pages, ordre de lecture), anciennes versions, formations et statut au répertoire (« archive_pour_moi » : "
    "archivée par la personne connectée, pour elle seule), setlists où elle figure, "
    "« pages_doubles » (parties dont chaque feuille montre deux pages, à couper avec couper_pages_doubles), "
    "et « ma partie » de chaque compte (sans contexte et dans chaque formation où il a un pupitre).",
    {"uuid": UUID},
    requis=["uuid"],
    lecture_seule=True,
)
def voir_oeuvre(utilisateur, uuid):
    oeuvre = _oeuvre(uuid)
    toutes = list(Partie.objects.filter(oeuvre=oeuvre).select_related("instrument", "fichier", "remplacee_par").order_by("ordre", "id"))
    courantes = [p for p in toutes if not p.supprime and p.remplacee_par_id is None]
    anciennes = [p for p in toutes if not p.supprime and p.remplacee_par_id is not None]
    a_la_corbeille = [p for p in toutes if p.supprime]
    setlists_ = [
        {"uuid": str(s.uuid), "titre": s.titre, "date": lectures.jour(s.date)}
        for s in Setlist.objets_actifs.order_by("date", "titre")
        if any(e.get("type") == "oeuvre" and e.get("oeuvre") == str(oeuvre.uuid) for e in s.elements or [])
    ]
    fiche = {
        **lectures.fiche_oeuvre(oeuvre),
        "parties": [lectures.resume_partie(p) for p in courantes],
        "formations": lectures.formations_de(oeuvre, utilisateur),
        "setlists": setlists_,
        "ma_partie": lectures.ma_partie_par_compte(oeuvre) if not oeuvre.supprime else [],
    }
    if anciennes:
        fiche["anciennes_versions"] = [lectures.resume_partie(p) for p in anciennes]
    if a_la_corbeille:
        fiche["parties_a_la_corbeille"] = len(a_la_corbeille)
    remarque = _remarque_sans_partie(oeuvre, courantes, a_la_corbeille)
    if remarque:
        fiche["remarque"] = remarque
    doubles = outils_pages_doubles.etat_pour_fiche(oeuvre, courantes) if not oeuvre.supprime else None
    if doubles:
        fiche["pages_doubles"] = doubles
    return fiche


TEXTES_OEUVRE = {
    "titre": 300, "sous_titre": 300, "compositeur": 200, "arrangeur": 200, "parolier": 200, "genre": 100,
    "tonalite": 50, "tempo": 50, "editeur": 200, "reference": 100, "niveau": 50,
}  # fmt: skip
CHAMPS_OEUVRE = tuple(TEXTES_OEUVRE) + ("duree_secondes", "annee", "etiquettes", "notes")


def _duree_secondes(valeur):
    """275, « 4:35 » ou « 1:02:30 » -> secondes ; None ou « » -> None."""
    if valeur is None or valeur == "":
        return None
    if isinstance(valeur, bool):
        raise ErreurOutil("« duree_secondes » est un nombre de secondes ou « m:ss ».")
    if isinstance(valeur, int):
        secondes = valeur
    elif isinstance(valeur, str):
        try:
            morceaux = [int(m) for m in valeur.strip().split(":")]
        except ValueError:
            raise ErreurOutil("« duree_secondes » : écrire un nombre de secondes ou « m:ss » (« 4:35 »).") from None
        secondes = 0
        for morceau in morceaux:
            secondes = secondes * 60 + morceau
    else:
        raise ErreurOutil("« duree_secondes » est un nombre de secondes ou « m:ss ».")
    if not 0 <= secondes <= 6 * 3600:
        raise ErreurOutil("« duree_secondes » va de 0 à 6 heures.")
    return secondes


def _annee(valeur):
    if valeur is None or valeur == "":
        return None
    if isinstance(valeur, bool) or not isinstance(valeur, (int, str)):
        raise ErreurOutil("« annee » est un nombre (« 1920 »).")
    try:
        annee = int(valeur)
    except ValueError:
        raise ErreurOutil("« annee » est un nombre (« 1920 »).") from None
    if not 0 < annee < 3000:
        raise ErreurOutil("« annee » est une année comprise entre 1 et 2999.")
    return annee


def _etiquettes(valeur):
    if valeur is None:
        return []
    if not isinstance(valeur, list) or not all(isinstance(e, str) for e in valeur):
        raise ErreurOutil("« etiquettes » est une liste de textes.")
    propres = []
    for etiquette in valeur:
        etiquette = " ".join(etiquette.split())[:50]
        if etiquette and etiquette not in propres:
            propres.append(etiquette)
    if len(propres) > 30:
        raise ErreurOutil("Au plus 30 étiquettes.")
    return propres


def _verifier_champs(champs, permis):
    if not isinstance(champs, dict) or not champs:
        raise ErreurOutil(f"« champs » est un objet non vide ; champs permis : {', '.join(permis)}.")
    inconnus = sorted(set(champs) - set(permis))
    if inconnus:
        raise ErreurOutil(f"Champ(s) non modifiable(s) ici : {', '.join(inconnus)}. Champs permis : {', '.join(permis)}.")


@outil(
    "modifier_oeuvre",
    "Modifier une œuvre",
    "Corrige la fiche d'une œuvre. « champs » ne contient que ce qui change, parmi : titre, sous_titre, "
    "compositeur, arrangeur, parolier, genre, tonalite, tempo, duree_secondes (secondes ou « m:ss »), annee, "
    "editeur, reference, niveau, etiquettes (liste), notes. Ne jamais deviner une valeur : la lire sur la "
    "partition ou la demander. Noté dans l'historique (via Claude).",
    {"uuid": UUID, "champs": {**OBJET, "description": "Champs à changer et leur nouvelle valeur."}},
    requis=["uuid", "champs"],
)
def modifier_oeuvre(utilisateur, uuid, champs):
    oeuvre = _oeuvre(uuid)
    if oeuvre.supprime:
        raise ErreurOutil(f"L'œuvre « {oeuvre.titre} » est à la corbeille : la restaurer d'abord dans l'appli.")
    _verifier_champs(champs, CHAMPS_OEUVRE)
    valeurs = {}
    for champ, valeur in champs.items():
        if champ in TEXTES_OEUVRE:
            valeurs[champ] = _texte_court(champ, valeur, TEXTES_OEUVRE[champ], vide_permis=champ != "titre")
        elif champ == "notes":
            if valeur is not None and not isinstance(valeur, str):
                raise ErreurOutil("« notes » est un texte.")
            if valeur and len(valeur) > 10000:
                raise ErreurOutil("« notes » a au plus 10 000 caractères.")
            valeurs[champ] = valeur or ""
        elif champ == "duree_secondes":
            valeurs[champ] = _duree_secondes(valeur)
        elif champ == "annee":
            valeurs[champ] = _annee(valeur)
        elif champ == "etiquettes":
            valeurs[champ] = _etiquettes(valeur)
    with transaction.atomic():
        oeuvre = Oeuvre.objects.get(pk=oeuvre.pk)
        avant = _avant_apres(oeuvre, valeurs)
        changes = [champ for champ, valeur in valeurs.items() if avant[champ] != _valeur_json(valeur)]
        if not changes:
            return {"fait": "Rien n'a changé : la fiche avait déjà ces valeurs.", "oeuvre": lectures.fiche_oeuvre(oeuvre)}
        for champ in changes:
            setattr(oeuvre, champ, valeurs[champ])
        oeuvre.save()
        historique.tracer(
            "modifier",
            oeuvre,
            par=utilisateur,
            via=VIA,
            resume=f"Œuvre « {oeuvre.titre} » modifiée ({', '.join(changes)}).",
            details={"avant": {c: avant[c] for c in changes}, "apres": _avant_apres(oeuvre, changes)},
        )
    if {"titre", "compositeur"} & set(changes):
        planifier_rangement(f"œuvre « {oeuvre.titre} » renommée par Claude")
    return {
        "fait": f"Œuvre « {oeuvre.titre} » modifiée : {', '.join(changes)}.",
        "oeuvre": lectures.fiche_oeuvre(oeuvre),
    }


CHAMPS_PARTIE = ("type", "instrument", "transposition", "cle", "pupitre", "tonalite", "libelle", "ordre_lecture", "rotation")
ROTATION_ATTENDUE = (
    "« rotation » : 0, 90, 180 ou 270 (sens horaire, l'orientation finale) pour toutes les pages, ou "
    "{\"0\": 90} pour certaines (numéros de page à partir de 0)."
)


@outil(
    "modifier_partie",
    "Modifier une partie",
    "Corrige une partie. « champs » ne contient que ce qui change, parmi : type (partie, conducteur, grille, "
    "lead_sheet, paroles, tablature, autre), instrument (nom de la liste de l'appli, « » pour aucun), "
    "transposition (« », ut, sib, mib, fa, la, re, sol, reb, lab, mi, autre), cle (« », sol, fa, ut3, ut4, "
    "percussion, tablature), pupitre (« 1 », « 2 », « 1 & 2 »...), tonalite, libelle (« » = libellé "
    "automatique), ordre_lecture (pages à partir de 1 avec reprises : « 1-3, 1-2, 4 » ; « » = ordre naturel), "
    "rotation (0, 90, 180 ou 270 degrés dans le sens horaire : l'orientation finale de toutes les pages, quelle que "
    "soit l'actuelle ; ou {\"<page à partir de 0>\": angle} pour certaines pages seulement), pour une page affichée "
    "couchée ou à l'envers : regarder voir_page avant (il donne la rotation actuelle) et après. "
    "Le PDF n'est jamais modifié.",
    {"uuid": UUID, "champs": {**OBJET, "description": "Champs à changer et leur nouvelle valeur."}},
    requis=["uuid", "champs"],
)
def modifier_partie(utilisateur, uuid, champs):
    partie = _partie(uuid)
    if partie.supprime:
        raise ErreurOutil(f"La partie « {partie} » est à la corbeille : la restaurer d'abord dans l'appli.")
    _verifier_champs(champs, CHAMPS_PARTIE)
    valeurs = {}
    for champ, valeur in champs.items():
        if champ == "type":
            if valeur not in Partie.Type.values:
                raise ErreurOutil(f"Type « {valeur} » inconnu : {', '.join(Partie.Type.values)}.")
            valeurs["type"] = valeur
        elif champ == "instrument":
            if valeur in (None, ""):
                valeurs["instrument"] = None
            else:
                trouve = lectures.instrument_par_nom(str(valeur))
                if trouve is None:
                    raise ErreurOutil(f"Instrument « {valeur} » inconnu : l'écrire comme dans la liste de l'appli.")
                valeurs["instrument"] = trouve
        elif champ == "transposition":
            if (valeur or "") not in Transposition.values:
                raise ErreurOutil(f"Transposition « {valeur} » inconnue : {', '.join(v or '« »' for v in Transposition.values)}.")
            valeurs["transposition"] = valeur or ""
        elif champ == "cle":
            if (valeur or "") not in Cle.values:
                raise ErreurOutil(f"Clé « {valeur} » inconnue : {', '.join(v or '« »' for v in Cle.values)}.")
            valeurs["cle"] = valeur or ""
        elif champ == "pupitre":
            valeurs["pupitre"] = _texte_court("pupitre", valeur, 20)
        elif champ == "tonalite":
            valeurs["tonalite"] = _texte_court("tonalite", valeur, 50)
        elif champ == "libelle":
            valeurs["libelle"] = _texte_court("libelle", valeur, 200)
        elif champ == "ordre_lecture":
            if valeur is not None and not isinstance(valeur, str):
                raise ErreurOutil("« ordre_lecture » s'écrit comme dans l'appli : « 1-3, 1-2, 4 » (« » = ordre naturel).")
            valeurs["ordre_lecture"] = ordre_lecture.lire(valeur, partie.fichier.nb_pages)
    rotations = _rotations(champs["rotation"], partie.fichier.nb_pages) if "rotation" in champs else {}
    with transaction.atomic():
        partie = Partie.objects.select_related("oeuvre", "instrument", "fichier").get(pk=partie.pk)
        avant = {c: _valeur_partie(partie, c) for c in valeurs}
        for champ, valeur in valeurs.items():
            setattr(partie, champ, valeur)
        apres = {c: _valeur_partie(partie, c) for c in valeurs}
        changes = [c for c in valeurs if avant[c] != apres[c]]
        if changes:
            partie.save()
            historique.tracer(
                "modifier",
                partie,
                par=utilisateur,
                via=VIA,
                resume=f"Partie « {partie} » modifiée ({', '.join(changes)}).",
                details={"avant": {c: avant[c] for c in changes}, "apres": {c: apres[c] for c in changes}},
            )
        if rotations:
            # Page par page, sur la ligne relue : ce qu'une tablette a réglé sur les autres pages reste.
            changes += module_parties.modifier_partie(partie, {"rotation": rotations}, par=utilisateur, via=VIA)
            partie.refresh_from_db(fields=["pages"])
    if set(changes) - {"ordre_lecture", "rotation"}:
        planifier_rangement(f"partie « {partie} » modifiée par Claude")
    fait = f"Partie « {partie} » modifiée : {', '.join(changes)}." if changes else "Rien n'a changé : la partie avait déjà ces valeurs."
    resultat = {"fait": fait, "partie": lectures.resume_partie(partie)}
    if rotations:
        resultat["rotations"] = [_rotation_partie(partie, page) for page in range(partie.fichier.nb_pages)]
    return resultat


def _rotations(valeur, nb_pages):
    """« rotation » reçue -> {index de page: angle}, pour les pages citées ou toutes."""
    par_page = valeur if isinstance(valeur, dict) else {str(page): valeur for page in range(nb_pages)}
    rotations = {}
    for page, angle in par_page.items():
        if type(angle) is not int or angle not in geometrie.ROTATIONS or not re.fullmatch(r"[0-9]{1,6}", page):
            raise ErreurOutil(ROTATION_ATTENDUE)
        _page_valable(int(page), nb_pages)
        rotations[int(page)] = angle
    if not rotations:
        raise ErreurOutil(ROTATION_ATTENDUE)
    return rotations


def _valeur_partie(partie, champ):
    if champ == "instrument":
        return partie.instrument.nom if partie.instrument_id else None
    if champ == "ordre_lecture":
        return ordre_lecture.ecrire(partie.ordre_lecture)
    return getattr(partie, champ)


# ---------------------------------------------------------------------------
# Formations et répertoires
# ---------------------------------------------------------------------------


def _pupitres(ensemble):
    return Pupitre.objets_actifs.filter(ensemble=ensemble).select_related("utilisateur__profil", "instrument").order_by(
        "-principal", "instrument__ordre", "pk"
    )


def _membres(ensemble):
    membres = {}
    for pupitre in _pupitres(ensemble):
        membres.setdefault(lectures.nom_compte(pupitre.utilisateur), []).append(lectures.libelle_pupitre(pupitre))
    return [{"compte": compte, "pupitres": pupitres} for compte, pupitres in membres.items()]


def _fiche_ensemble(ensemble):
    return {
        "uuid": str(ensemble.uuid),
        "nom": ensemble.nom,
        "type": ensemble.get_type_display(),
        "couleur": ensemble.couleur,
        "description": ensemble.description,
        "archivee": ensemble.archive,
        "membres": _membres(ensemble),
    }


@outil(
    "lister_ensembles",
    "Lister les formations",
    "Les formations (harmonie, big band, groupe...) : uuid, nom, type, archivée ou non, membres avec leurs "
    "pupitres, et nombre d'œuvres au répertoire par statut (actuel, à travailler) ; « archives_pour_moi » : celles "
    "que la personne connectée a archivées pour elle.",
    lecture_seule=True,
)
def lister_ensembles(utilisateur):
    resultat = []
    for ensemble in Ensemble.objets_actifs.order_by("archive", "nom"):
        statuts = dict(
            Repertoire.objets_actifs.filter(ensemble=ensemble, oeuvre__supprime=False)
            .values_list("statut")
            .annotate(n=Count("id"))
            .values_list("statut", "n")
        )
        resultat.append(
            {
                "uuid": str(ensemble.uuid),
                "nom": ensemble.nom,
                "type": ensemble.get_type_display(),
                "archivee": ensemble.archive,
                "membres": _membres(ensemble),
                "repertoire": {statut: statuts.get(statut, 0) for statut in STATUTS_REPERTOIRE},
                "archives_pour_moi": len(lectures.archives_de(utilisateur, ensemble)),
            }
        )
    if not resultat:
        return {
            "formations": [],
            "remarque": "Aucune formation : enregistrer_ensemble en crée une avec le nom que donne la personne, puis "
            "enregistrer_pupitre dit ce que chacun y joue (ou la personne le fait dans l'appli, Formations).",
        }
    return {"formations": resultat}


@outil(
    "voir_ensemble",
    "Voir une formation",
    "Une formation : membres et pupitres (avec l'uuid de chaque pupitre, à redonner à enregistrer_pupitre pour le "
    "modifier), répertoire (œuvres avec leur statut, « archive_pour_moi » si la personne connectée l'a archivée, et, "
    "pour chaque membre, si une partie lui correspond) et setlists à venir.",
    {"uuid": {**TEXTE, "description": "uuid de la formation (ou son nom exact)."}},
    requis=["uuid"],
    lecture_seule=True,
)
def voir_ensemble(utilisateur, uuid):
    ensemble = _ensemble(uuid, actif=False)
    membres = sorted(
        {p.utilisateur for p in ensemble.pupitres.filter(supprime=False).select_related("utilisateur__profil")},
        key=lambda compte: compte.pk,
    )
    repertoire, archives = [], lectures.archives_de(utilisateur, ensemble)
    for ligne in (
        Repertoire.objets_actifs.filter(ensemble=ensemble, oeuvre__supprime=False)
        .select_related("oeuvre")
        .order_by("statut", "oeuvre__titre_tri")
    ):
        entree = {**lectures.resume_oeuvre(ligne.oeuvre), "statut": ligne.statut}
        if ligne.oeuvre_id in archives:
            entree["archive_pour_moi"] = True
        sans_partie = [
            lectures.nom_compte(compte)
            for compte in membres
            if lectures.ma_partie_texte(compte, ligne.oeuvre, ensemble) is None
        ]
        if sans_partie:
            entree["sans_partie_pour"] = sans_partie
        repertoire.append(entree)
    setlists_ = [
        lectures.resume_setlist(s, avec_manquants=False)
        for s in lectures.setlists_a_venir()
        if s.ensemble_id == ensemble.pk
    ]
    fiche = {
        **_fiche_ensemble(ensemble),
        "pupitres": [lectures.fiche_pupitre(p) for p in _pupitres(ensemble)],
        "repertoire": repertoire,
        "setlists_a_venir": setlists_,
    }
    if ensemble.supprime:
        fiche["a_la_corbeille"] = True
    return fiche


COULEUR = re.compile(r"#[0-9a-fA-F]{6}")  # ce que produit le choix de couleur du site


def _verifier_formulaire(formulaire, quoi):
    """Contrôle la saisie par un formulaire du site ; ses messages, champ par champ, vont à Claude."""
    if not formulaire.is_valid():
        details = " ; ".join(f"« {champ} » : {' '.join(erreurs)}" for champ, erreurs in formulaire.errors.items())
        raise ErreurOutil(f"{quoi}. {details} Corriger, puis recommencer.")


def _meme_nom(nom):
    """
    Les formations (corbeille comprise) dont le nom est le même sans tenir compte des majuscules, des accents
    ni des espaces, les actives d'abord. La ponctuation et les symboles comptent (« 1+1 » n'est pas « 11 ») ;
    l'apostrophe courbe vaut la droite.
    """

    def cle(texte):
        texte = unicodedata.normalize("NFC", texte).replace("’", "'")
        # Signe par signe : normaliser() ôte majuscule et accent d'une lettre, et rend vide un signe (gardé tel quel).
        return "".join(normalisation.normaliser(signe) or signe for signe in texte if not signe.isspace())

    cherche = cle(nom)
    return [e for e in Ensemble.objects.order_by("supprime", "archive", "pk") if cle(e.nom) == cherche]


@outil(
    "enregistrer_ensemble",
    "Créer ou modifier une formation",
    "Sans uuid : crée une formation (harmonie, big band, groupe... ; nom obligatoire, tel que la personne le "
    "donne). Si une formation porte déjà ce nom (majuscules, accents et espaces mis à part), rien n'est créé : la "
    "réponse donne son uuid. Avec uuid : modifie seulement les champs donnés ; archivee=true range une formation "
    "où l'on ne joue plus (elle ne compte plus dans « Il me manque »), false la ressort. Ensuite, "
    "enregistrer_pupitre dit ce que chacun y joue. Mettre une formation à la corbeille se fait dans l'appli. Les "
    "tablettes reçoivent la formation à leur prochaine synchronisation. Noté dans l'historique (via Claude).",
    {
        "uuid": {**TEXTE, "description": "Formation à modifier : uuid ou nom exact (absent pour en créer une)."},
        "nom": {**TEXTE, "description": "Nom de la formation (150 caractères au plus)."},
        "type": {**TEXTE, "enum": list(Ensemble.Type.values), "description": "Genre de formation (défaut : autre)."},
        "couleur": {**TEXTE, "description": "Couleur qui repère la formation, « #RRGGBB »."},
        "description": TEXTE,
        "archivee": BOOLEEN,
    },
)
def enregistrer_ensemble(
    utilisateur, uuid=None, nom=None, type=None, couleur=None, description=None, archivee=None,  # noqa: A002 - nom du champ
):
    from web import ecritures
    from web.formulaires import FormulaireEnsemble

    if couleur is not None and not COULEUR.fullmatch(couleur):
        raise ErreurOutil("« couleur » s'écrit « #RRGGBB » (« #1F4E79 »).")
    donnes = {"nom": nom, "type": type, "couleur": couleur, "description": description}
    donnes = {champ: valeur for champ, valeur in donnes.items() if valeur is not None}
    if nom is not None:
        donnes["nom"] = " ".join(nom.split())
    formation = _ensemble(uuid) if uuid is not None else None
    if formation is None and not donnes.get("nom"):
        raise ErreurOutil("Pour créer une formation, donner au moins son nom.")
    if formation is not None and not donnes and archivee is None:
        raise ErreurOutil("Rien à modifier : donner au moins un champ.")
    # Même contrôle que la page Formations : les champs non donnés gardent leur valeur (ou celle par défaut).
    lue = Ensemble.objects.get(pk=formation.pk) if formation is not None else Ensemble()
    formulaire = FormulaireEnsemble({champ: getattr(lue, champ) for champ in FormulaireEnsemble.Meta.fields} | donnes, instance=lue)
    _verifier_formulaire(formulaire, "Formation non enregistrée")
    champs = {champ: valeur for champ, valeur in formulaire.champs().items() if formation is None or champ in donnes}
    if archivee is not None:
        champs["archive"] = archivee
    if formation is None:
        return _creer_ensemble(champs, par=utilisateur)

    ancien = formation.nom
    if set(champs) == {"archive"}:
        phrase = f"Formation « {ancien} » {'archivée' if archivee else 'sortie des archives'}."
    else:
        phrase = f"Formation « {ancien} » modifiée ({{champs}})."
    changes = ecritures.modifier(formation, champs, par=utilisateur, via=VIA, resume=phrase)
    reponse = {
        "fait": phrase.replace("{champs}", ", ".join(changes)) if changes else "Rien n'a changé : la formation avait déjà ces valeurs.",
        "formation": _fiche_ensemble(formation),
    }
    homonymes = [e for e in _meme_nom(formation.nom) if e.pk != formation.pk and not e.supprime] if "nom" in changes else []
    if homonymes:
        reponse["remarque"] = (
            f"Une autre formation porte déjà ce nom ({homonymes[0].uuid}) : les désigner par leur uuid, ou "
            "demander à la personne si c'est voulu."
        )
    return reponse


def _creer_ensemble(champs, *, par):
    from web import ecritures

    with transaction.atomic():  # recherche du nom et création ensemble : deux demandes n'en créent pas deux
        deja = next(iter(_meme_nom(champs["nom"])), None)
        if deja is not None and deja.supprime:
            raise ErreurOutil(
                f"Rien n'a été créé : la formation « {deja.nom} » est à la corbeille. La personne peut la restaurer, avec "
                "ses pupitres et son répertoire, depuis la page Corbeille de l'appli (Claude ne peut pas la "
                "restaurer). Si c'est bien une autre formation : lui donner un autre nom, ou la créer dans l'appli."
            )
        if deja is not None:
            suite = "pour la ressortir, archivee=false avec cet uuid" if deja.archive else "pour la modifier, redonner cet uuid"
            return {
                "fait": f"Rien n'a été créé : la formation « {deja.nom} » existe déjà{' (archivée)' if deja.archive else ''}, "
                f"uuid {deja.uuid} ; {suite}. Si c'est bien une autre formation, lui donner un autre nom.",
                "formation": _fiche_ensemble(deja),
            }
        formation = ecritures.creer_ensemble(champs, par=par, via=VIA)
    return {
        "fait": f"Formation « {formation.nom} » créée ({formation.get_type_display()}).",
        "formation": _fiche_ensemble(formation),
        "a_faire": "Ajouter le pupitre de chacun (enregistrer_pupitre), avec ce que la personne indique : sans "
        "pupitre, la tablette ne sait pas quelle partie ouvrir.",
    }


def _instrument(texte, en_plus=()):
    """L'instrument de la liste de l'appli, par son nom ou un synonyme ; inconnu ou ambigu : refus avec les choix."""
    trouves = lectures.instruments_nommes(texte, en_plus)
    if len(trouves) == 1:
        return trouves[0]
    if trouves:
        raise ErreurOutil(
            f"« {texte} » désigne plusieurs instruments : {', '.join(i.nom for i in trouves)}. Demander à la personne "
            "lequel, puis l'écrire ainsi."
        )
    raise ErreurOutil(
        f"Instrument « {texte} » inconnu. Les plus proches dans la liste de l'appli : "
        f"{', '.join(lectures.instruments_proches(texte))}. Écrire le nom seul (la transposition et le pupitre ont "
        "leurs champs) ; en cas de doute, demander à la personne."
    )


def _compte(texte, en_plus=()):
    comptes = lectures.comptes_designes(texte, en_plus)
    if len(comptes) == 1:
        return comptes[0]
    if comptes:
        # L'uuid, pas l'identifiant : celui de l'un peut être le nom affiché de l'autre.
        choix = " ; ".join(f"{lectures.nom_compte(c)}, identifiant {c.get_username()} : {c.profil.uuid}" for c in comptes)
        raise ErreurOutil(f"Plusieurs comptes s'appellent « {texte} ». Demander à la personne lequel, puis donner son uuid ({choix}).")
    raise ErreurOutil(
        f"Compte « {texte} » inconnu. Comptes : {', '.join(lectures.nom_compte(c) for c in lectures.comptes())}. Un "
        "compte se crée seulement dans l'appli."
    )


def _identite_pupitre(instrument, transposition, cle, pupitre):
    """Deux pupitres d'une même personne ne font qu'un si l'appli leur trouve les mêmes parties (§7.1)."""
    effective = correspondance.transposition_effective(
        {"instrument": instrument.pk, "transposition": transposition},
        {instrument.pk: {"transposition_defaut": instrument.transposition_defaut}},
    )
    return effective, cle, correspondance.ensemble_pupitres(pupitre)


def _identite(pupitre):
    return _identite_pupitre(pupitre.instrument, pupitre.transposition, pupitre.cle, pupitre.pupitre)


def _avec_uuid(pupitres):
    return ", ".join(f"« {lectures.libelle_pupitre(p)} » ({p.uuid})" for p in pupitres)


@outil(
    "enregistrer_pupitre",
    "Ajouter, modifier ou retirer un pupitre",
    "Ce qu'une personne joue dans une formation : la tablette s'en sert pour ouvrir sa partie. Sans uuid : ajoute "
    "le pupitre (un pupitre identique n'est pas ajouté deux fois ; la même personne peut en avoir plusieurs). Avec "
    "l'uuid d'un pupitre (voir_ensemble) : modifie seulement transposition, cle, pupitre ou principal ; pour "
    "changer d'instrument, retirer ce pupitre et ajouter l'autre. retirer=true : le retire, à la demande de la "
    "personne (instrument, transposition, cle, pupitre ou uuid disent lequel). Ne jamais deviner l'instrument ni "
    "le pupitre : les demander. Le compte doit exister : aucun n'est créé ici. Noté dans l'historique (via Claude).",
    {
        "ensemble": {**TEXTE, "description": "Formation (uuid ou nom exact)."},
        "compte": {
            **TEXTE,
            "description": "La personne : nom affiché (etat_bibliotheque les donne) ou identifiant de son compte ; si "
            "plusieurs comptes portent ce nom, l'uuid que donne le refus.",
        },
        "instrument": {**TEXTE, "description": "Instrument seul, par son nom ou un synonyme (« Clarinette », « sax alto »)."},
        "transposition": {
            **TEXTE, "enum": list(Transposition.values),
            "description": "« » (défaut) : celle de l'instrument.",
        },
        "cle": {**TEXTE, "enum": list(Cle.values), "description": "« » (défaut) : pas de clé particulière."},
        "pupitre": {**TEXTE, "description": "« 1 », « 2 », « 1 & 2 », « solo »... ; « » (défaut) : aucun."},
        "principal": {**BOOLEEN, "description": "Instrument principal de la personne dans cette formation (défaut : non)."},
        "uuid": {**UUID, "description": "uuid du pupitre à modifier ou à retirer (absent pour en ajouter un)."},
        "retirer": {**BOOLEEN, "description": "true : retirer ce pupitre de la formation."},
    },
    requis=["ensemble", "compte", "instrument"],
)
def enregistrer_pupitre(
    utilisateur, ensemble, compte, instrument, transposition=None, cle=None, pupitre=None, principal=None, uuid=None,
    retirer=False,
):
    from web import ecritures
    from web.formulaires import FormulairePupitre

    formation = _ensemble(ensemble)
    # Comme sur le site, un pupitre se retire même si son compte ou son instrument a été désactivé depuis.
    en_place = list(_pupitres(formation)) if retirer else []
    personne = _compte(compte, [p.utilisateur for p in en_place])
    trouve = _instrument(instrument, [p.instrument for p in en_place])
    donnes = {"transposition": transposition, "cle": cle, "pupitre": pupitre, "principal": principal}
    donnes = {champ: valeur for champ, valeur in donnes.items() if valeur is not None}
    nom, lieu = lectures.nom_compte(personne), f"dans « {formation.nom} »"

    with transaction.atomic():  # recherche du doublon et écriture ensemble
        siens = list(_pupitres(formation).filter(utilisateur=personne))
        du_meme_instrument = [p for p in siens if p.instrument_id == trouve.pk]
        vise = _pupitre_vise(uuid, du_meme_instrument) if uuid is not None else None
        if retirer:
            candidats = [vise] if vise is not None else du_meme_instrument
            objet = _pupitre_a_retirer(candidats, siens, trouve, donnes, nom, lieu)
            ecritures.retirer_pupitre(objet, par=utilisateur, via=VIA)
            return {
                "fait": f"Pupitre retiré de « {formation.nom} » : {nom}, {lectures.libelle_pupitre(objet)}. Pour le remettre, "
                "l'ajouter de nouveau.",
                "formation": _fiche_ensemble(formation),
            }

        # Même contrôle que la page Formations : les champs non donnés gardent leur valeur (vide à l'ajout).
        champs = {c: getattr(vise, c) if vise is not None else "" for c in ("transposition", "cle", "pupitre")}
        champs["principal"] = vise.principal if vise is not None else False
        formulaire = FormulairePupitre({"utilisateur": personne.pk, "instrument": trouve.pk, **champs, **donnes}, pour=utilisateur)
        _verifier_formulaire(formulaire, "Pupitre non enregistré")
        champs = {c: formulaire.cleaned_data[c] for c in champs}

        voulue = _identite_pupitre(trouve, champs["transposition"], champs["cle"], champs["pupitre"])
        jumeau = next((p for p in du_meme_instrument if p != vise and _identite(p) == voulue), None)
        if vise is not None and jumeau is not None and voulue != _identite(vise):
            raise ErreurOutil(
                f"Rien n'a été modifié : {nom} a déjà ce pupitre {lieu}, {_avec_uuid([jumeau])}. Retirer plutôt celui qui est en trop."
            )
        if vise is None and jumeau is None:
            objet = ecritures.ajouter_pupitre(formation, personne, trouve, **champs, par=utilisateur, via=VIA)
            reponse = {"fait": f"Pupitre ajouté {lieu} : {nom}, {lectures.libelle_pupitre(objet)}."}
            if du_meme_instrument:
                reponse["remarque"] = (
                    f"{nom} avait déjà {_avec_uuid(du_meme_instrument)} {lieu} : si le nouveau pupitre le remplace, "
                    "retirer l'ancien (retirer=true avec son uuid)."
                )
        else:
            objet = vise or jumeau
            avant = lectures.libelle_pupitre(objet)
            # Un pupitre déjà là : seul « principal » peut encore changer, le reste dit déjà la même chose.
            a_changer = {c: champs[c] for c in donnes if vise is not None or c == "principal"}
            apres = lectures.libelle_pupitre(Pupitre(instrument=trouve, **{c: a_changer.get(c, getattr(objet, c)) for c in champs}))
            phrase = f"Pupitre modifié {lieu} : {nom}, « {avant} » devient « {apres} » ({{champs}})."
            changes = ecritures.modifier(objet, a_changer, par=utilisateur, via=VIA, action="pupitre", resume=phrase)
            if changes:
                reponse = {"fait": phrase.replace("{champs}", ", ".join(changes))}
            else:
                reponse = {"fait": f"Rien n'a changé : {nom} a déjà le pupitre « {avant} » {lieu}."}
    reponse["pupitre"] = lectures.fiche_pupitre(objet)
    if normalisation.normaliser(instrument) != normalisation.normaliser(trouve.nom):
        lu = f"« {instrument} » a été lu comme « {trouve.nom} » (liste des instruments de l'appli) : le dire à la personne."
        reponse["remarque"] = " ".join(filter(None, [lu, reponse.get("remarque")]))
    reponse["formation"] = _fiche_ensemble(formation)
    return reponse


def _pupitre_vise(uuid, permis):
    """Le pupitre désigné par son uuid, s'il est bien à cette personne, dans cette formation, pour cet instrument."""
    identifiant = _uuid(uuid, "Pupitre")
    vise = next((p for p in permis if str(p.uuid) == identifiant), None)
    if vise is not None:
        return vise
    autre = Pupitre.objets_actifs.filter(uuid=identifiant).select_related("ensemble", "utilisateur__profil", "instrument").first()
    if autre is None:
        raise ErreurOutil("Aucun pupitre n'a cet uuid, ou il a été retiré (voir_ensemble donne les pupitres d'une formation).")
    raise ErreurOutil(
        f"Rien n'a été modifié : ce pupitre est « {autre} », de {lectures.nom_compte(autre.utilisateur)}, dans "
        f"« {autre.ensemble.nom} ». Redonner cette formation, ce compte et cet instrument ; pour en changer, retirer ce "
        "pupitre et en ajouter un autre."
    )


def _pupitre_a_retirer(candidats, siens, instrument, donnes, nom, lieu):
    """Le seul candidat qui a les champs donnés ; aucun ou plusieurs : refus, avec les pupitres de la personne."""

    def convient(pupitre):
        champs = {c: donnes.get(c, getattr(pupitre, c)) for c in ("transposition", "cle", "pupitre")}
        memes = _identite(pupitre) == _identite_pupitre(instrument, **champs)
        return memes and donnes.get("principal", pupitre.principal) == pupitre.principal

    retenus = [p for p in candidats if convient(p)]
    if len(retenus) == 1:
        return retenus[0]
    if retenus:
        raise ErreurOutil(
            f"Rien n'a été retiré : {nom} a plusieurs pupitres qui conviennent {lieu}, {_avec_uuid(retenus)}. Redonner "
            "l'uuid de celui à retirer."
        )
    actuels = f"Ses pupitres : {_avec_uuid(siens)}." if siens else "Cette personne n'y a aucun pupitre."
    raise ErreurOutil(f"Rien n'a été retiré : {nom} n'a pas ce pupitre {lieu}. {actuels}")


@outil(
    "modifier_repertoire",
    "Modifier le répertoire d'une formation",
    "Ajoute une œuvre au répertoire d'une formation ou change son statut : actuel (joué en ce moment), "
    "a_travailler ; « retirer » la sort du répertoire (l'œuvre reste dans la bibliothèque ; pour "
    "l'y remettre, l'ajouter de nouveau avec un statut). Le répertoire décide des partitions copiées sur "
    "les tablettes. « archive_pour_moi » range le morceau dans les « Archivés » de la personne connectée, sous les "
    "morceaux en cours de cette formation, ou l'en ressort : rien ne change pour les autres musiciens, et rien n'est "
    "retiré des tablettes. Donner statut, archive_pour_moi, ou les deux. Si « retirer » fait disparaître ce morceau d'une "
    "setlist à venir pour quelqu'un, rien n'est fait et la réponse le dit (a_confirmer) : la montrer à la personne, puis "
    "rappeler avec confirmer=true seulement après son accord explicite.",
    {
        "ensemble": {**TEXTE, "description": "Formation (uuid ou nom exact)."},
        "oeuvre": UUID,
        "statut": {**TEXTE, "enum": STATUTS_REPERTOIRE + ["retirer"], "description": "Pour toute la formation."},
        "archive_pour_moi": {
            **BOOLEEN,
            "description": "true : archiver ce morceau pour la personne connectée seulement ; false : le remettre en cours.",
        },
        "confirmer": {**BOOLEEN, "description": "Accord explicite de la personne, demandé seulement si la réponse est a_confirmer."},
    },
    requis=["ensemble", "oeuvre"],
)
def modifier_repertoire(utilisateur, ensemble, oeuvre, statut=None, archive_pour_moi=None, confirmer=False):
    if statut is None and archive_pour_moi is None:
        raise ErreurOutil("Donner « statut », « archive_pour_moi », ou les deux.")
    if archive_pour_moi is None:
        return _changer_repertoire(utilisateur, ensemble, oeuvre, statut, confirmer)
    if statut == "retirer":
        raise ErreurOutil("Rien n'a été modifié : un morceau retiré du répertoire ne peut pas y être archivé. Choisir l'un ou l'autre.")
    with transaction.atomic():
        fait = _changer_repertoire(utilisateur, ensemble, oeuvre, statut)["fait"] if statut else ""
        return {"fait": " ".join([fait, _archiver_pour_moi(utilisateur, _ensemble(ensemble), _oeuvre(oeuvre), archive_pour_moi)]).strip()}


def _archiver_pour_moi(utilisateur, formation, oeuvre, archive):
    from web import ecritures

    if not Repertoire.objets_actifs.filter(ensemble=formation, oeuvre=oeuvre).exists():
        raise ErreurOutil(
            f"« {oeuvre.titre} » n'est pas au répertoire de « {formation.nom} » : l'y ajouter d'abord, avec un statut."
        )
    nom = lectures.nom_compte(utilisateur)
    etat = f"archivée pour {nom}" if archive else f"en cours pour {nom}"
    if (oeuvre.pk in lectures.archives_de(utilisateur, formation)) == archive:
        return f"Rien n'a changé : « {oeuvre.titre} » est déjà {etat} dans « {formation.nom} »."
    ecritures.archiver_morceau(utilisateur, formation, oeuvre, archive, par=utilisateur, via=VIA)
    return f"« {oeuvre.titre} » est maintenant {etat} dans « {formation.nom} » (rien ne change pour les autres)."


def _changer_repertoire(utilisateur, ensemble, oeuvre, statut, confirmer=False):
    libelle_statut = dict(Repertoire.Statut.choices)
    with transaction.atomic():
        # Lues dans la transaction : l'autre compte ne peut plus les mettre à la corbeille entre-temps.
        formation = _ensemble(ensemble)
        oeuvre = _oeuvre(oeuvre)
        if oeuvre.supprime:
            raise ErreurOutil(f"L'œuvre « {oeuvre.titre} » est à la corbeille : la restaurer d'abord dans l'appli.")
        ligne = Repertoire.objects.filter(ensemble=formation, oeuvre=oeuvre).order_by("supprime", "-id").first()
        if statut == "retirer":
            if ligne is None or ligne.supprime:
                return {"fait": f"« {oeuvre.titre} » n'était pas au répertoire de « {formation.nom} » : rien à retirer."}
            retirer = partial(corbeille.mettre_a_la_corbeille, ligne, par=utilisateur, via=VIA)
            _lot, perdues = pertes.essayer(retirer, par=utilisateur, confirme=confirmer)
            if perdues:
                return {
                    "a_confirmer": True,
                    "fait": "Rien n'a été fait.",
                    "consigne": (
                        "Montrer à la personne ce qui ne serait plus visible dans ces setlists à venir, et lui dire que garder "
                        f"« {oeuvre.titre} » au répertoire de « {formation.nom} » jusque-là l'évite. Après son accord explicite "
                        "seulement, rappeler modifier_repertoire avec les mêmes valeurs et confirmer=true."
                    ),
                    "setlists_a_venir": [pertes.en_clair(perte) for perte in perdues],
                }
            # La page Corbeille ne montre pas les lignes de répertoire : on remet l'œuvre en l'ajoutant
            # de nouveau (la ligne est alors réactivée), jamais en passant par la corbeille.
            return {
                "fait": f"« {oeuvre.titre} » retirée du répertoire de « {formation.nom} » (elle reste dans la "
                "bibliothèque). Pour l'y remettre : modifier_repertoire avec un statut, ou la fiche de la "
                "formation dans l'appli."
            }
        if ligne is not None and not ligne.supprime:
            if ligne.statut == statut:
                return {"fait": f"Rien n'a changé : « {oeuvre.titre} » est déjà « {libelle_statut[statut]} » chez « {formation.nom} »."}
            ancien = ligne.statut
            ligne.statut = statut
            ligne.save()
            historique.tracer(
                "modifier",
                ligne,
                par=utilisateur,
                via=VIA,
                resume=f"« {oeuvre.titre} » : statut « {libelle_statut[statut]} » au répertoire de « {formation.nom} ».",
                details={"avant": {"statut": ancien}, "apres": {"statut": statut}},
            )
            return {"fait": f"« {oeuvre.titre} » passe à « {libelle_statut[statut]} » au répertoire de « {formation.nom} »."}
        if ligne is None:
            ligne = Repertoire(ensemble=formation, oeuvre=oeuvre, statut=statut)
        else:
            # §4.0.4 : remettre une œuvre au répertoire réactive la ligne existante.
            ligne.supprime = False
            ligne.supprime_le = None
            ligne.lot_suppression = None
            ligne.suppression_directe = False
            ligne.statut = statut
        ligne.cree_par = utilisateur
        ligne.save()
        historique.tracer(
            "ajouter_repertoire",
            ligne,
            par=utilisateur,
            via=VIA,
            resume=f"« {oeuvre.titre} » ajoutée au répertoire de « {formation.nom} » ({libelle_statut[statut]}).",
        )
    return {"fait": f"« {oeuvre.titre} » ajoutée au répertoire de « {formation.nom} » ({libelle_statut[statut]})."}


# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------

ETATS_IMPORT = ["recu", "analyse", "a_verifier", "valide", "ecarte", "erreur", "en_cours"]


@outil(
    "lister_imports",
    "Lister les imports",
    "Les fichiers reçus à ranger. Sans « etat » : ceux à vérifier, en cours et en erreur. « etat » : "
    "a_verifier, en_cours (reçu ou en analyse), erreur, valide (les plus récents), ecarte. Pour chaque import "
    "à vérifier : œuvres et parties proposées, confiance la plus basse et « sur » (validable d'un coup). "
    f"{IMPORTS_LISTES_MAX} au plus par appel, du plus ancien au plus récent (une file d'attente ; valide et "
    "ecarte : du plus récent au plus ancien) : « depuis » (AAAA-MM-JJ) pour ceux reçus ce jour-là ou après "
    "(« les partitions importées hier »), « decalage » pour voir la suite.",
    {
        "etat": {**TEXTE, "enum": ETATS_IMPORT},
        "depuis": {**DATE, "description": "Seulement les imports reçus ce jour-là ou après (AAAA-MM-JJ)."},
        "decalage": {**ENTIER, "description": f"Nombre d'imports à sauter (défaut 0) : {IMPORTS_LISTES_MAX} pour la page suivante."},
    },
    lecture_seule=True,
)
def lister_imports(utilisateur, etat=None, depuis=None, decalage=0):
    from importation.models import Import

    _verifier_decalage(decalage)
    imports = Import.objects.select_related("utilisateur__profil", "doublon_de")
    if etat is None:
        imports = imports.filter(etat__in=[Import.Etat.A_VERIFIER, Import.Etat.RECU, Import.Etat.ANALYSE, Import.Etat.ERREUR])
    elif etat == "en_cours":
        imports = imports.filter(etat__in=[Import.Etat.RECU, Import.Etat.ANALYSE])
    else:
        imports = imports.filter(etat=etat)
    if depuis is not None:
        imports = imports.filter(cree_le__gte=_date_debut(depuis, "depuis"))
    recents_d_abord = etat in ("valide", "ecarte")
    ordre = ("-cree_le", "-id") if recents_d_abord else ("cree_le", "id")
    total = imports.count()
    liste = [lectures.resume_import(imp) for imp in imports.order_by(*ordre)[decalage : decalage + IMPORTS_LISTES_MAX]]
    resultat = {"total": total, "imports": liste}
    if decalage + len(liste) < total:
        sens = "du plus récent au plus ancien" if recents_d_abord else "du plus ancien au plus récent"
        debut = f"Seuls les {len(liste)} premiers" if not decalage else f"Seuls les n° {decalage + 1} à {decalage + len(liste)}"
        resultat["remarque"] = (
            f"{debut} ({sens}) sont listés sur {total} : decalage={decalage + len(liste)} pour les suivants"
            + ("." if recents_d_abord else ", ou depuis=AAAA-MM-JJ pour les plus récents.")
        )
    a_suivre = lectures.telechargements_en_cours() if etat in (None, "en_cours", "erreur") else None
    if a_suivre:
        resultat["fichiers_google_drive"] = a_suivre
    if not total:
        resultat["remarque"] = "Aucun import dans cet état" + (" depuis cette date." if depuis else ".")
    elif not liste:
        resultat["remarque"] = f"Aucun import à partir du n° {decalage + 1} : il y en a {total} en tout."
    return resultat


def _pages_a_regarder(imp):
    """Débuts des segments, puis pages dont la confiance d'étiquette est < 0,6 (pages avec portées)."""
    pages = set()
    for segment in (imp.proposition or {}).get("segments") or []:
        if isinstance(segment.get("debut"), int):
            pages.add(segment["debut"])
    for page in (imp.analyse or {}).get("pages") or []:
        # Seules les parties portent une étiquette d'instrument (un conducteur, une grille... n'en ont pas).
        if page.get("type") not in TYPES_AVEC_ETIQUETTE or not page.get("portees"):
            continue
        instrument = page.get("instrument") or {}
        if not instrument or float(instrument.get("confiance") or 0) < SEUIL_ETIQUETTE_DOUTEUSE:
            if isinstance(page.get("index"), int):
                pages.add(page["index"])
    return sorted(p for p in pages if 0 <= p < (imp.nb_pages or 0))


def _lecture_page(page):
    """Ce que l'analyse (§5.1) a lu sur une page, sans les détails techniques."""
    instrument = page.get("instrument")
    lecture = {
        "page": page.get("index"),
        "type": page.get("type"),
        "entete": page.get("entete") or None,
        "instrument_lu": (
            {cle: instrument.get(cle) for cle in ("texte", "nom", "transposition", "pupitre", "cle", "confiance")}
            if instrument
            else None
        ),
        "titre": page.get("titre"),
        "compositeur": page.get("compositeur"),
        "parolier": page.get("parolier"),
        "arrangeur": page.get("arrangeur"),
        "numero_imprime": page.get("numero_page"),
        "rotation": page.get("rotation") or 0,
        "debut_probable": page.get("debut_probable"),
        "source_texte": page.get("source_texte"),
        "portees": (page.get("portees") or {}).get("nb", 0),
    }
    if page.get("page_double"):
        lecture["page_double"] = "deux pages côte à côte (« couper » du segment dit si elles seront coupées en deux)"
    seconde = page.get("seconde_partie")
    if seconde:
        lecture["seconde_partie"] = (
            f"un second en-tête plus bas sur la page : « {seconde.get('texte')} » ({seconde.get('nom')}), "
            f"titre « {seconde.get('titre')} ». Une page n'est qu'à une partie : regarder avec voir_page "
            "et demander à la personne laquelle garder"
        )
    return {cle: valeur for cle, valeur in lecture.items() if valeur not in (None, "")}


def _avec_couper(imp, proposition):
    """
    La proposition avec, dans chaque segment qui a des pages doubles, ce que la validation fera (« couper » :
    true ou false) au lieu du choix automatique laissé vide.
    """
    from importation import services

    segments = []
    for segment in proposition.get("segments") or []:
        copie = {cle: valeur for cle, valeur in segment.items() if cle != "couper" or valeur is not None}
        if services.doubles_du_segment(imp.analyse, segment):
            copie["couper"] = services.faut_couper(imp.analyse, segment)
        segments.append(copie)
    return {**proposition, "segments": segments}


@outil(
    "voir_import",
    "Voir un import",
    "Détail d'un import : état, proposition complète (format à renvoyer tel quel, corrigé, à corriger_import : "
    "oeuvres, segments avec debut/fin à partir de 0, ensembles), ce que la validation rangerait, avec les "
    "« indications » jointes à l'envoi quand la page dit autre chose (« propose » : la valeur qui est dans la proposition "
    "actuelle, corrections comprises : « lu », « indique », ou « autre », donnée par « actuel » ; vide : rien) ou n'a rien "
    "dit (« corrige » : changé depuis), ce que "
    "l'analyse a lu sur chaque page (en-tête, instrument et sa confiance, titre, numéro, rotation), et "
    "« a_regarder » : les pages à vérifier en priorité avec voir_entetes.",
    {"uuid": UUID},
    requis=["uuid"],
    lecture_seule=True,
)
def voir_import(utilisateur, uuid):
    from importation import actualisation, services
    from importation.models import Import

    imp = _import(uuid)
    donnees = lectures.resume_import(imp)
    if imp.proposition:
        donnees["proposition"] = _avec_couper(imp, imp.proposition)
    if imp.etat in (Import.Etat.A_VERIFIER, Import.Etat.ERREUR) and imp.proposition:
        donnees["proposition"] = _avec_couper(imp, actualisation.actualiser(imp, imp.proposition))
        donnees["ce_que_ferait_la_validation"] = lectures.ce_que_ferait(imp)
    pages = (imp.analyse or {}).get("pages") or []
    if pages:
        donnees["lecture_des_pages"] = [_lecture_page(page) for page in pages[:PAGES_LUES_MAX]]
        if len(pages) > PAGES_LUES_MAX:
            donnees["remarque"] = f"Seules les {PAGES_LUES_MAX} premières pages sont détaillées."
        if (imp.analyse or {}).get("signets"):
            donnees["signets"] = imp.analyse["signets"][:100]
        donnees["a_regarder"] = _pages_a_regarder(imp)
    donnees["seuil_validation_masse"] = services.seuil_validation_masse()
    return donnees


def _empreinte_pdf_import(imp):
    """SHA-256 du PDF analysé : celui de l'original quand c'est lui, sinon celui de la conversion."""
    from bibliotheque import fichiers

    for original in imp.originaux or []:
        if isinstance(original, dict) and original.get("chemin") == imp.chemin_pdf and original.get("sha256"):
            return original["sha256"]
    return fichiers.sha256_fichier(fichiers.chemin_absolu(imp.chemin_pdf))


def _import_lisible(imp):
    if not imp.chemin_pdf or not imp.nb_pages:
        raise ErreurOutil("Ce fichier n'est pas encore lisible (réception ou préparation en cours, ou fichier en erreur).")


def _page_valable(page, nb_pages):
    if not 0 <= page < nb_pages:
        raise ErreurOutil(f"Page {page} hors du document : les pages vont de 0 à {nb_pages - 1} (le document a {nb_pages} page(s)).")


@outil(
    "voir_entetes",
    "Voir les en-têtes des pages",
    "Images JPEG (1000 px de large, réduites) des bandes d'en-tête des pages d'un import, avec ce que l'analyse "
    "y a lu, pour vérifier instrument, pupitre, transposition, titre et compositeur. Par défaut (« debuts ») : "
    "les débuts de parties proposés et les pages dont l'étiquette est douteuse (confiance < 0,6) ; sinon une "
    f"liste d'index de pages (à partir de 0). Au plus {ENTETES_MAX} images par appel.",
    {
        "uuid": UUID,
        "pages": {
            "type": ["string", "array"],
            "items": {"type": "integer"},
            "description": "« debuts » (défaut) ou liste d'index de pages à partir de 0.",
        },
    },
    requis=["uuid"],
    lecture_seule=True,
)
def voir_entetes(utilisateur, uuid, pages="debuts"):
    from importation import services

    imp = _import(uuid)
    _import_lisible(imp)
    if isinstance(pages, str):
        if pages != "debuts":
            raise ErreurOutil("« pages » vaut « debuts » ou une liste d'index de pages (à partir de 0).")
        liste = _pages_a_regarder(imp)
    else:
        liste = list(dict.fromkeys(pages))
        for page in liste:
            _page_valable(page, imp.nb_pages)
    if not liste:
        raise ErreurOutil("Aucune page à montrer : donner une liste d'index de pages.")
    restantes = liste[ENTETES_MAX:]
    liste = liste[:ENTETES_MAX]
    analyse = {page.get("index"): page for page in (imp.analyse or {}).get("pages") or []}
    segments = {s.get("debut"): (numero, s) for numero, s in enumerate((imp.proposition or {}).get("segments") or [])}
    chemin = services.chemin_pdf_absolu(imp)
    empreinte = _empreinte_pdf_import(imp)
    lues, images_ = [], []
    for page in liste:
        octets = images.bande_entete(
            chemin,
            empreinte,
            page,
            rotation=services.rotation_page(imp, page),
            hauteur=services.hauteur_entete(imp, page),
        )
        info = _lecture_page(analyse[page]) if page in analyse else {"page": page}
        blocs = [
            {"texte": bloc.get("texte"), "confiance": bloc.get("confiance"), "source": bloc.get("source")}
            for bloc in (analyse.get(page) or {}).get("blocs") or []
            if isinstance(bloc, dict) and bloc.get("zone") == "entete" and bloc.get("texte")
        ]
        if blocs:
            info["blocs_lus"] = blocs[:20]
        if page in segments:
            numero, segment = segments[page]
            info["debut_du_segment"] = {
                "segment": numero,
                "pages": lectures.pages_texte(segment["debut"], segment["fin"]),
                "libelle_propose": lectures.libelle_segment(segment),
                "oeuvre": segment.get("oeuvre"),
                "confiance": segment.get("confiance"),
                "ecarte": bool(segment.get("ecarte")),
            }
        lues.append(info)
        images_.append((f"Page {page} ({lectures.page_texte(page)} du document) : bande d'en-tête.", octets))
    donnees = {"import": str(imp.uuid), "pages": lues, "images": "une image par page, dans l'ordre de la liste"}
    if restantes:
        donnees["pages_restantes"] = restantes
        donnees["remarque"] = "D'autres pages sont à regarder : rappeler voir_entetes avec pages = pages_restantes."
    return AvecImages(donnees, images_)


def _document(uuid):
    """Un import ou une partie désignés par leur uuid : (\"import\", Import) ou (\"partie\", Partie)."""
    from importation.models import Import

    identifiant = _uuid(uuid, "Document")
    imp = Import.objects.filter(uuid=identifiant).first()
    if imp is not None:
        return "import", imp
    partie = Partie.objects.filter(uuid=identifiant).select_related("oeuvre", "instrument", "fichier").first()
    if partie is not None:
        return "partie", partie
    raise ErreurOutil("Ni import ni partie n'a cet uuid.")


def _fichier_de(partie):
    """Le Fichier d'une partie, s'il est lisible (la vérification quotidienne note les absents et les abîmés)."""
    fichier = partie.fichier
    if fichier.etat != Fichier.Etat.OK:
        raise ErreurOutil(
            f"Le PDF de cette partie est « {fichier.get_etat_display().lower()} » : il ne peut pas être lu "
            "(voir la page État de l'appli)."
        )
    return fichier


def _rotation_partie(partie, page):
    reglages = partie.pages or []
    if 0 <= page < len(reglages) and isinstance(reglages[page], dict):
        rotation = reglages[page].get("rotation") or 0
        return rotation if rotation in (0, 90, 180, 270) else 0
    return 0


@outil(
    "voir_page",
    "Voir une page",
    "Image réduite d'une page entière (à l'endroit) d'un import ou d'une partie de la bibliothèque, quand la "
    "bande d'en-tête ne suffit pas. À ne demander qu'en cas de doute.",
    {
        "uuid": {**UUID, "description": "uuid d'un import ou d'une partie."},
        "page": PAGE,
        "largeur": {**ENTIER, "enum": list(images.LARGEURS_PAGE), "description": "Largeur en pixels (défaut 800)."},
    },
    requis=["uuid", "page"],
    lecture_seule=True,
)
def voir_page(utilisateur, uuid, page, largeur=800):
    from importation import services

    sorte, objet = _document(uuid)
    if sorte == "import":
        _import_lisible(objet)
        _page_valable(page, objet.nb_pages)
        chemin_cache = services.miniature_page(objet, page, largeur)
        octets = images.page_entiere(services.chemin_pdf_absolu(objet), page, largeur, chemin_cache=chemin_cache)
        donnees = {"import": str(objet.uuid), "nom": services.nom_affiche(objet), "rotation": services.rotation_page(objet, page)}
    else:
        fichier = _fichier_de(objet)
        _page_valable(page, fichier.nb_pages)
        rotation = _rotation_partie(objet, page)
        chemin_cache = miniatures.miniature(fichier.sha256, page, largeur) if not rotation else None
        octets = images.page_entiere(fichier.chemin_absolu, page, largeur, rotation=rotation, chemin_cache=chemin_cache)
        donnees = {"partie": str(objet.uuid), "libelle": str(objet), "rotation": rotation}
    donnees.update({"page": page, "largeur": largeur})
    return AvecImages(donnees, [(f"Page {page} ({lectures.page_texte(page)} du document).", octets)])


def _texte_pdf(chemin, page):
    """
    Texte d'une page tiré du PDF lui-même (pypdfium2), et s'il paraît fiable. Seulement ce que la page montre : une
    page coupée (§5.6.8) garde dans son contenu le texte de toute la feuille, donc celui de la page voisine.
    """
    import pypdfium2 as pdfium

    with miniatures._verrou_pdfium:  # PDFium n'aime pas les appels simultanés
        document = pdfium.PdfDocument(str(chemin))
        try:
            objet_page = document[page]
            textpage = objet_page.get_textpage()
            visible = objet_page.get_cropbox()
            if visible == objet_page.get_mediabox():
                texte = textpage.get_text_range() or ""
            else:
                gauche, bas, droite, haut = visible
                texte = textpage.get_text_bounded(left=gauche, bottom=bas, right=droite, top=haut) or ""
            textpage.close()
            objet_page.close()
        finally:
            document.close()
    texte = "\n".join(" ".join(ligne.split()) for ligne in texte.replace("\r", "\n").split("\n") if ligne.strip())
    visibles = [c for c in texte if not c.isspace()]
    lisibles = [c for c in visibles if c.isalnum() or c in ".,;:!?'’\"()-–—&/«»#♭♯"]
    fiable = bool(visibles) and len(lisibles) / len(visibles) >= 0.7 and any(len(mot) >= 3 and mot.isalpha() for mot in texte.split())
    return texte, fiable


@outil(
    "lire_texte_page",
    "Lire le texte d'une page",
    "Texte d'une page entière d'un import ou d'une partie : le texte du PDF s'il est fiable, sinon une lecture "
    "OCR pleine page faite à la demande (source_texte « ocr_page », quelques secondes). forcer_ocr=true lit "
    "l'image même si le PDF contient du texte (couche de texte fausse d'un scan).",
    {
        "uuid": {**UUID, "description": "uuid d'un import ou d'une partie."},
        "page": PAGE,
        "forcer_ocr": {**BOOLEEN, "description": "Lire l'image même si le PDF a du texte (défaut : non)."},
    },
    requis=["uuid", "page"],
    lecture_seule=True,
)
def lire_texte_page(utilisateur, uuid, page, forcer_ocr=False):
    from importation import services

    sorte, objet = _document(uuid)
    if sorte == "import":
        _import_lisible(objet)
        _page_valable(page, objet.nb_pages)
        chemin = services.chemin_pdf_absolu(objet)
        empreinte = _empreinte_pdf_import(objet)
        rotation = services.rotation_page(objet, page)
        lue = next((p for p in (objet.analyse or {}).get("pages") or [] if p.get("index") == page), {})
        donnees = {"import": str(objet.uuid), "page": page}
        if lue.get("entete"):
            donnees["entete_lu_par_l_analyse"] = lue["entete"]
        # L'analyse a déjà jugé la couche de texte du PDF (§5.6.3) : « ocr » ou « aucun » veut dire
        # qu'elle est absente ou fausse (scan avec une mauvaise reconnaissance de texte intégrée).
        texte_pdf_permis = lue.get("source_texte", "pdf") == "pdf"
    else:
        fichier = _fichier_de(objet)
        _page_valable(page, fichier.nb_pages)
        chemin = fichier.chemin_absolu
        empreinte = fichier.sha256
        rotation = _rotation_partie(objet, page)
        donnees = {"partie": str(objet.uuid), "libelle": str(objet), "page": page}
        texte_pdf_permis = True
    if not forcer_ocr and texte_pdf_permis:
        texte, fiable = _texte_pdf(chemin, page)
        if fiable:
            donnees.update({"source_texte": "pdf", "texte": texte[: images.LONGUEUR_MAX_TEXTE]})
            return donnees
    donnees.update(images.texte_ocr(chemin, empreinte, page, rotation=rotation))
    if not donnees.get("texte"):
        donnees["remarque"] = "Aucun texte lu sur cette page (musique seule, ou image trop pâle)."
    return donnees


@outil(
    "corriger_import",
    "Corriger un import",
    "Enregistre la proposition corrigée d'un import à vérifier (même format que dans voir_import : « oeuvres » "
    "avec cle, titre, compositeur..., ou « existante » = uuid d'une œuvre de la bibliothèque à compléter ; "
    "« segments » avec debut, fin (index à partir de 0, inclus), oeuvre (cle), type, instrument, transposition, "
    "cle, pupitre, tonalite, libelle, ecarte, remplace (uuid d'une partie dont c'est la nouvelle version), couper "
    "(true : chaque feuille où deux pages sont côte à côte est rangée comme deux pages ; déjà true quand l'appli en a "
    "reconnu ; false : feuilles entières) ; "
    "« ensembles » = uuid des formations où ajouter les œuvres au répertoire). Garder existante_proposee et "
    "remplace_propose comme lus : à côté, existante ou remplace mis à null veut dire « non, une nouvelle œuvre » ou "
    "« non, une partie de plus ». Une page hors de tout segment est ignorée. Rien n'est encore rangé : renvoie ce que "
    "la validation fera.",
    {"uuid": UUID, "proposition": {**OBJET, "description": "La proposition complète corrigée (§5.2)."}},
    requis=["uuid", "proposition"],
)
def corriger_import(utilisateur, uuid, proposition):
    from importation import services

    imp = _import(uuid)
    if services.validation_en_cours(imp):
        raise ErreurOutil("La validation de cet import est déjà en cours : attendre quelques secondes puis relire voir_import.")
    propre = services.enregistrer_proposition(imp, proposition, par=utilisateur, via=VIA)
    imp.refresh_from_db()
    gardes = [s for s in propre["segments"] if not s["ecarte"]]
    historique.tracer(
        "corriger_import",
        imp,
        par=utilisateur,
        via=VIA,
        resume=(
            f"Proposition de l'import « {services.nom_affiche(imp)} » corrigée : {len(gardes)} partie(s), "
            f"{len(propre['oeuvres'])} œuvre(s)."
        ),
        details={"proposition": propre},
    )
    return {
        "fait": f"Proposition de l'import « {services.nom_affiche(imp)} » enregistrée (rien n'est encore rangé).",
        "ce_que_ferait_la_validation": lectures.ce_que_ferait(imp, propre),
        "suite": "Montrer ce résumé à la personne ; valider_imports seulement après son accord.",
    }


def _probleme_validation(imp):
    from importation import services
    from importation.models import Import

    if imp.etat == Import.Etat.VALIDE:
        return "déjà validé"
    if imp.etat not in (Import.Etat.A_VERIFIER, Import.Etat.ERREUR):
        return f"état « {imp.get_etat_display().lower()} » : il ne peut pas être validé"
    if not imp.chemin_pdf or not imp.nb_pages:
        return "fichier illisible : il ne peut pas être validé"
    if not imp.proposition:
        return "aucune proposition : l'analyse n'est pas terminée"
    if services.validation_en_cours(imp):
        return "validation déjà en cours"
    if imp.doublon_de_id:
        return "fichier déjà dans la bibliothèque"
    return None


@outil(
    "valider_imports",
    "Valider des imports",
    "Range des imports vérifiés dans la bibliothèque (œuvres, parties, PDF extraits sans perte) avec leur "
    "proposition enregistrée. Seulement après l'accord explicite de la personne. Au-delà d'un import, le premier "
    "appel ne fait rien et répond ce qu'il ferait (a_confirmer) : le montrer à la personne, puis rappeler avec "
    "confirmer=true seulement après son accord explicite. Le rangement est fait par le worker en quelques "
    "secondes : relire ensuite lister_imports ou voir_import. « a_choisir », ou un refus parce qu'un autre fichier "
    "contient la même partie : relire voir_import, demander à la personne (nouvelle version, ou une partie de plus), "
    "enregistrer sa réponse avec corriger_import, puis valider.",
    {
        "uuids": {"type": "array", "items": {"type": "string"}, "description": "uuid des imports à valider."},
        "confirmer": {**BOOLEEN, "description": "Accord explicite de la personne, obligatoire au-delà d'un import."},
    },
    requis=["uuids"],
)
def valider_imports(utilisateur, uuids, confirmer=False):
    from importation import services

    from . import apercu

    if not uuids:
        raise ErreurOutil("Donner au moins un uuid d'import.")
    if len(uuids) > IMPORTS_A_VALIDER_MAX:
        raise ErreurOutil(f"Au plus {IMPORTS_A_VALIDER_MAX} imports par appel.")
    imports = [_import(valeur) for valeur in dict.fromkeys(uuids)]
    prets, refuses = [], []
    for imp in imports:
        probleme = _probleme_validation(imp)
        if probleme:
            refuses.append({"uuid": str(imp.uuid), "nom": services.nom_affiche(imp), "raison": probleme})
        else:
            prets.append(imp)
    if len(imports) > 1 and not confirmer:
        return {
            "a_confirmer": True,
            "fait": "Rien n'a été fait.",
            "consigne": (
                "Montrer ce résumé à la personne. Après son accord explicite seulement, rappeler valider_imports "
                "avec les mêmes uuids et confirmer=true."
            ),
            **apercu.du_lot(prets),
            "refuses": refuses,
        }
    lances = []
    for imp in prets:
        try:
            tache = services.demander_validation(imp, None, par=utilisateur, via=VIA)
        except services.PropositionInvalide as erreur:
            refuses.append({"uuid": str(imp.uuid), "nom": services.nom_affiche(imp), "raison": str(erreur)})
            continue
        resume = lectures.ce_que_ferait(imp)
        lances.append(
            {
                "uuid": str(imp.uuid),
                "nom": services.nom_affiche(imp),
                "tache": tache.pk,
                "oeuvres": [o["oeuvre"].get("titre") for o in resume["oeuvres"]],
                "parties": resume["parties"],
            }
        )
    if lances:
        fait = (
            f"{len(lances)} import(s) confié(s) au worker pour être rangé(s) dans la bibliothèque : "
            "relire lister_imports ou voir_import dans quelques secondes."
        )
    else:
        fait = "Aucun import n'a pu être confié à la validation."
    resultat = {"fait": fait, "imports": lances}
    if refuses:
        resultat["refuses"] = refuses
    return resultat


@outil(
    "ecarter_import",
    "Écarter un import",
    "Écarte un import (rien n'est rangé ; le fichier reçu reste gardé dans Originaux et l'import peut être "
    "repris dans l'appli). Seulement après l'accord explicite de la personne.",
    {"uuid": UUID},
    requis=["uuid"],
    destructif=True,
)
def ecarter_import(utilisateur, uuid):
    from importation import services
    from importation.models import Import

    imp = _import(uuid)
    if imp.etat == Import.Etat.ECARTE:
        return {"fait": f"L'import « {services.nom_affiche(imp)} » était déjà écarté."}
    if services.validation_en_cours(imp):
        raise ErreurOutil("La validation de cet import est en cours : il ne peut plus être écarté.")
    services.ecarter(imp, par=utilisateur, via=VIA)
    return {"fait": f"Import « {services.nom_affiche(imp)} » écarté (l'original reste gardé, l'import peut être repris dans l'appli)."}


# ---------------------------------------------------------------------------
# Setlists
# ---------------------------------------------------------------------------


SETLISTS_LISTEES_MAX = 50


@outil(
    "lister_setlists",
    "Lister les setlists",
    "Les setlists (concerts, répétitions) : uuid, titre, formation, date, heure, lieu, nombre de morceaux, "
    "durée totale et, pour chaque compte concerné, le nombre de morceaux sans partie. Par défaut celles à "
    "venir (et sans date), les plus proches d'abord ; a_venir=false : toutes, les plus récentes d'abord. "
    "Pour retrouver une ancienne setlist : « texte » (mots du titre, du lieu ou de la formation, accents et "
    f"majuscules ignorés) et/ou « depuis »/« jusqu_a » (dates). {SETLISTS_LISTEES_MAX} au plus par appel, avec "
    "« total » ; « decalage » pour voir la suite.",
    {
        "a_venir": {
            **BOOLEEN,
            "description": "Seulement celles d'aujourd'hui ou plus tard, et sans date (défaut : oui, sauf si "
            "« texte », « depuis » ou « jusqu_a » est donné).",
        },
        "texte": {**TEXTE, "description": "Mots cherchés dans le titre, le lieu, la formation ou la date (« Noël 2024 »)."},
        "depuis": {**DATE, "description": "Seulement les setlists datées de ce jour ou après (AAAA-MM-JJ)."},
        "jusqu_a": {**DATE, "description": "Seulement les setlists datées de ce jour ou avant (AAAA-MM-JJ)."},
        "decalage": {**ENTIER, "description": f"Nombre de setlists à sauter (défaut 0) : {SETLISTS_LISTEES_MAX} pour la page suivante."},
    },
    lecture_seule=True,
)
def lister_setlists(utilisateur, a_venir=None, texte=None, depuis=None, jusqu_a=None, decalage=0):
    _verifier_decalage(decalage)
    criteres = texte is not None or depuis is not None or jusqu_a is not None
    if a_venir is None:
        a_venir = not criteres
    if a_venir:
        liste = lectures.setlists_a_venir()
    else:
        liste = list(Setlist.objets_actifs.select_related("ensemble", "proprietaire__profil").order_by("-date", "titre", "id"))
    if depuis is not None:
        debut = _jour(depuis, "depuis")
        liste = [s for s in liste if s.date is not None and s.date >= debut]
    if jusqu_a is not None:
        fin = _jour(jusqu_a, "jusqu_a")
        liste = [s for s in liste if s.date is not None and s.date <= fin]
    mots = normalisation.normaliser(texte or "").split()
    if mots:

        def cible(setlist):
            morceaux = [setlist.titre, setlist.lieu, setlist.ensemble.nom if setlist.ensemble_id else ""]
            return normalisation.normaliser(" ".join(morceaux + [setlist.date.isoformat() if setlist.date else ""]))

        liste = [s for s in liste if all(mot in cible(s) for mot in mots)]
    total = len(liste)
    retenues = liste[decalage : decalage + SETLISTS_LISTEES_MAX]
    resultat = {"total": total, "setlists": [lectures.resume_setlist(s) for s in retenues]}
    if decalage + len(retenues) < total:
        quelles = "prochaines" if a_venir else "plus récentes"
        debut = f"Seules les {len(retenues)} {quelles}" if not decalage else f"Seules les n° {decalage + 1} à {decalage + len(retenues)}"
        resultat["remarque"] = (
            f"{debut} sont listées sur {total} : préciser avec « texte » ou « depuis »/« jusqu_a », "
            f"ou decalage={decalage + len(retenues)} pour les suivantes."
        )
    if not total:
        if criteres:
            resultat["remarque"] = (
                "Aucune setlist ne correspond : essayer un seul mot du titre, ou d'autres dates"
                + (" (et a_venir=false pour les passées)." if a_venir else ".")
            )
        else:
            resultat["remarque"] = "Aucune setlist" + (" à venir." if a_venir else ".")
    elif not retenues:
        resultat["remarque"] = f"Aucune setlist à partir du n° {decalage + 1} : il y en a {total} en tout."
    return resultat


def _fiche_setlist(setlist):
    detail = lectures.elements_setlist(setlist)
    fiche = {
        **lectures.resume_setlist(setlist, avec_manquants=False),
        # À redonner à enregistrer_setlist pour la modifier : si elle a changé depuis, rien n'est écrit.
        "revision": setlist.revision,
        "notes": setlist.notes,
        "elements": detail["elements"],
        "duree_totale": detail["duree_totale"],
        "sans_partie": detail["manquants"],
        "comptes_concernes": list(detail["manquants"]),
        "tablettes": lectures.etat_tablettes(setlist),
    }
    if setlist.ensemble_id:
        fiche["formation_uuid"] = str(setlist.ensemble.uuid)
    if setlist.supprime:
        fiche["a_la_corbeille"] = True
    if setlist.deposee_par_id:
        fiche["remarque"] = (
            f"Setlist à confirmer : rendue au NAS par une tablette de {setlists.nom_du_compte(setlist.deposee_par)}, elle ne montre aux "
            "autres que les morceaux que ce compte voit lui-même. L'enregistrer (enregistrer_setlist) la confirme : le dire à la "
            "personne avant de la modifier."
        )
    return fiche


@outil(
    "voir_setlist",
    "Voir une setlist",
    "Une setlist en détail : chaque élément (morceau, pause, texte) avec sa clé, la partie trouvée pour chaque "
    "compte concerné (« pas de partie » sinon), les durées cumulées, l'état de chaque tablette (prête ou "
    "fichiers manquants) et sa « revision », à redonner à enregistrer_setlist pour la modifier.",
    {"uuid": UUID},
    requis=["uuid"],
    lecture_seule=True,
)
def voir_setlist(utilisateur, uuid):
    return _fiche_setlist(_setlist(uuid))


def _verifier_elements(elements, setlist=None):
    """Chaque œuvre (ou partition reçue) citée doit exister : Claude ne doit jamais inventer un uuid."""
    from importation.models import Import

    if not isinstance(elements, list):
        raise ErreurOutil("« elements » est une liste.")
    deja = {e.get("oeuvre") for e in (setlist.elements if setlist else []) or [] if e.get("type") == "oeuvre"}
    for position, element in enumerate(elements, start=1):
        if not isinstance(element, dict):
            raise ErreurOutil(f"Élément n° {position} : un objet est attendu ({{\"type\": \"oeuvre\", \"oeuvre\": \"<uuid>\"}}).")
        if element.get("type") == "oeuvre":
            identifiant = _uuid(element.get("oeuvre"), f"Élément n° {position}")
            oeuvre = Oeuvre.objects.filter(uuid=identifiant).first()
            # Une œuvre à la corbeille ou effacée qui était DÉJÀ dans la setlist y reste (« (à la
            # corbeille) », « (œuvre supprimée) ») ; seule une œuvre active peut y entrer.
            if (oeuvre is None or oeuvre.supprime) and identifiant not in deja:
                raise ErreurOutil(f"Élément n° {position} : aucune œuvre active n'a cet uuid (chercher_oeuvres).")
        elif element.get("type") == "fichier":
            identifiant = _uuid(element.get("import"), f"Élément n° {position}")
            if not Import.objects.filter(uuid=identifiant).exists():
                raise ErreurOutil(f"Élément n° {position} : aucun import n'a cet uuid.")


@outil(
    "enregistrer_setlist",
    "Créer ou modifier une setlist",
    "Sans uuid : crée une setlist (titre obligatoire). Avec uuid : modifie seulement les champs donnés. "
    "« oeuvres » : la liste des uuid d'œuvres dans l'ordre, qui REMPLACE toute la liste (fait pour créer) ; "
    "sur une setlist existante, les morceaux déjà présents gardent leur clé, leur note et « enchaîner », et "
    "elle est refusée si la setlist contient des pauses, des textes ou des partitions reçues. Pour modifier "
    "une setlist existante, préférer « elements » : la liste complète renvoyée par voir_setlist (on peut la "
    "renvoyer telle quelle, en ajoutant, retirant ou déplaçant des éléments ; garder la « cle » de chaque "
    "élément existant) ; un nouvel élément s'écrit {\"type\": \"oeuvre\", \"oeuvre\": uuid, \"note\"?, "
    "\"enchainer\"?}, {\"type\": \"pause\", \"texte\"} ou {\"type\": \"texte\", \"texte\"}. "
    "Pour modifier, « revision » est obligatoire : celle que voir_setlist (ou la dernière écriture) a renvoyée. "
    "Si la setlist a changé depuis (tablette, site, autre compte), rien n'est écrit : la relire avec "
    "voir_setlist, puis refaire le changement sur la liste à jour. La réponse cite les éléments retirés. "
    "Si le changement fait disparaître un morceau d'une AUTRE setlist à venir pour quelqu'un (il ne le voyait que grâce à "
    "celle-ci), rien n'est fait et la réponse le dit (a_confirmer) : la montrer à la personne, puis rappeler avec "
    "confirmer=true seulement après son accord explicite. "
    "Les tablettes reçoivent la setlist à leur prochaine synchronisation.",
    {
        "uuid": {**UUID, "description": "uuid de la setlist à modifier (absent pour en créer une)."},
        "revision": {**ENTIER, "description": "Pour modifier : la « revision » renvoyée par voir_setlist (obligatoire avec uuid)."},
        "titre": TEXTE,
        "ensemble": {**TEXTE, "description": "Formation (uuid ou nom exact) ; « » pour aucune."},
        "type": {**TEXTE, "enum": list(Setlist.Type.values)},
        "date": {**DATE, "description": "Date AAAA-MM-JJ ; « » pour aucune."},
        "heure": {**TEXTE, "description": "Heure HH:MM ; « » pour aucune."},
        "lieu": TEXTE,
        "notes": TEXTE,
        "oeuvres": {"type": "array", "items": {"type": "string"}, "description": "uuid des œuvres, dans l'ordre."},
        "elements": {"type": "array", "items": {"type": "object"}, "description": "Liste complète des éléments (§5.4)."},
        "confirmer": {**BOOLEEN, "description": "Accord explicite de la personne, demandé seulement si la réponse est a_confirmer."},
    },
)
def enregistrer_setlist(
    utilisateur, uuid=None, titre=None, ensemble=None, type=None, date=None, heure=None,  # noqa: A002 - nom du champ
    lieu=None, notes=None, oeuvres=None, elements=None, revision=None, confirmer=False,
):
    setlist = None
    donnees = {}
    if uuid is not None:
        setlist = _setlist(uuid)
        if setlist.supprime:
            raise ErreurOutil(f"La setlist « {setlist.titre} » est à la corbeille : la restaurer d'abord dans l'appli.")
        donnees["uuid"] = str(setlist.uuid)
    for nom, valeur in (("titre", titre), ("type", type), ("date", date), ("heure", heure), ("lieu", lieu), ("notes", notes)):
        if valeur is not None:
            donnees[nom] = valeur
    if ensemble is not None:
        donnees["ensemble"] = _ensemble(ensemble) if ensemble != "" else None
    if oeuvres is not None and elements is not None:
        raise ErreurOutil("Donner « oeuvres » ou « elements », pas les deux.")
    if oeuvres is not None:
        elements = _elements_depuis_oeuvres(oeuvres, setlist)
    elif elements is not None:
        elements = _elements_lus(elements)
    if elements is not None:
        _verifier_elements(elements, setlist)
        donnees["elements"] = elements
    if setlist is None and not titre:
        raise ErreurOutil("Pour créer une setlist, donner au moins son titre.")
    if setlist is not None and len(donnees) == 1:
        raise ErreurOutil("Rien à modifier : donner au moins un champ.")
    if setlist is not None and revision is None:
        raise ErreurOutil("Pour modifier une setlist, donner « revision » telle que voir_setlist l'a renvoyée.")
    revision_avant = setlist.revision if setlist else None
    enregistrer = partial(setlists.enregistrer_setlist, donnees, par=utilisateur, via=VIA, revision_attendue=revision)
    try:
        enregistree, perdues = pertes.essayer(
            enregistrer, par=utilisateur, confirme=confirmer, morceaux=_morceaux_quittes(setlist, donnees), setlist=setlist
        )
    except setlists.SetlistModifieeEntretemps as e:
        raise ErreurOutil(
            f"La setlist « {e.setlist.titre} » a été modifiée depuis votre lecture{e.origine()} : rien n'a été "
            "enregistré. La relire avec voir_setlist, puis refaire le changement sur la liste à jour."
        ) from None
    if perdues:
        return {
            "a_confirmer": True,
            "fait": "Rien n'a été fait.",
            "consigne": (
                "Montrer à la personne ce qui ne serait plus visible dans ces autres setlists à venir, et lui dire que mettre "
                "d'abord ces morceaux au répertoire d'une formation que ces personnes voient l'évite. Après son accord "
                "explicite seulement, rappeler enregistrer_setlist avec les mêmes valeurs et confirmer=true."
            ),
            "setlists_a_venir": [pertes.en_clair(perte) for perte in perdues],
        }
    enregistree = _setlist(enregistree.uuid)
    if setlist is None:
        fait = f"Setlist « {enregistree.titre} » créée."
    elif enregistree.revision == revision_avant:
        fait = "Rien n'a changé : la setlist avait déjà ces valeurs."
    else:
        fait = f"Setlist « {enregistree.titre} » modifiée."
        retires = _elements_retires(setlist.elements, elements) if elements is not None else []
        if retires:
            fait += f" Retirés de la liste : {', '.join(retires)}."
    return {"fait": fait, "setlist": _fiche_setlist(enregistree)}


def _morceaux_quittes(setlist, donnees):
    """Les morceaux que cette setlist ne montrerait plus à ceux qui la voyaient (bibliotheque.pertes)."""
    if setlist is None:
        return set()
    meme_formation = donnees.get("ensemble", setlist.ensemble) == setlist.ensemble
    return pertes.qui_quittent(setlist.elements, donnees.get("elements", setlist.elements) if meme_formation else ())


def _elements_retires(avant, envoyes):
    """
    Les éléments de la liste lue qui ne sont plus dans la liste envoyée (comparés par leur clé), décrits
    pour la réponse : morceau « … », pause « … », texte « … », partition reçue « … ».
    """
    gardees = {e.get("cle") for e in envoyes or [] if isinstance(e, dict) and e.get("cle")}
    retires = [e for e in avant or [] if e.get("cle") not in gardees]
    titres = {
        str(o.uuid): o.titre
        for o in Oeuvre.objects.filter(uuid__in=[e.get("oeuvre") for e in retires if e.get("type") == "oeuvre"])
    }
    descriptions = []
    for element in retires:
        genre = element.get("type")
        if genre == "oeuvre":
            descriptions.append(f"morceau « {titres.get(element.get('oeuvre'), '(œuvre supprimée)')} »")
        elif genre == "pause":
            descriptions.append(f"pause « {element.get('texte') or 'Pause'} »")
        elif genre == "texte":
            descriptions.append(f"texte « {element.get('texte') or ''} »")
        elif genre == "fichier":
            descriptions.append(f"partition reçue « {element.get('titre') or 'sans titre'} »")
    return descriptions


# Champs que voir_setlist ajoute pour la lecture : ils ne s'écrivent pas (§5.4).
CHAMPS_LUS_SEULEMENT = ("numero", "duree", "duree_cumulee", "parties", "etat")


def _elements_lus(elements):
    """
    Les éléments au format de voir_setlist ramenés au format de §5.4 : sans les champs de lecture
    (numéro, durées, parties trouvées, état), « oeuvre » réduite à son uuid. Claude peut ainsi
    renvoyer telle quelle la liste qu'il a lue.
    """
    if not isinstance(elements, list):
        raise ErreurOutil("« elements » est une liste.")
    resultat = []
    for element in elements:
        if isinstance(element, dict):
            element = {cle: valeur for cle, valeur in element.items() if cle not in CHAMPS_LUS_SEULEMENT}
            if isinstance(element.get("oeuvre"), dict):
                element["oeuvre"] = element["oeuvre"].get("uuid")
        resultat.append(element)
    return resultat


def _elements_depuis_oeuvres(oeuvres, setlist):
    """
    « oeuvres » (liste d'uuid) -> éléments de §5.4. Sur une setlist existante : refus si elle contient
    autre chose que des morceaux (ils seraient effacés) ; chaque morceau déjà présent garde son élément
    (clé, note, « enchaîner ») ; un nouveau morceau reçoit une clé jamais prise dans cette setlist.
    Renvoie les éléments (les morceaux retirés sont annoncés par _elements_retires).
    """
    if not isinstance(oeuvres, list):
        raise ErreurOutil("« oeuvres » est une liste d'uuid d'œuvres.")
    existants = [dict(e) for e in (setlist.elements or [])] if setlist is not None else []
    if any(e.get("type") != "oeuvre" for e in existants):
        raise ErreurOutil(
            "Cette setlist contient aussi des pauses, des textes ou des partitions reçues : « oeuvres » les "
            "effacerait. Donner plutôt « elements » : la liste complète de voir_setlist (renvoyée telle quelle, "
            "en gardant la « cle » de chaque élément), avec les changements voulus."
        )
    prises = {e.get("cle") for e in existants}
    repris = set()  # positions des éléments existants déjà repris
    elements, numero = [], 0
    for position, valeur in enumerate(oeuvres, start=1):
        identifiant = _uuid(valeur, f"Élément n° {position}")
        index = next((i for i, e in enumerate(existants) if i not in repris and e.get("oeuvre") == identifiant), None)
        if index is not None:
            repris.add(index)
            elements.append(existants[index])
            continue
        numero += 1
        while f"e{numero}" in prises:
            numero += 1
        prises.add(f"e{numero}")
        elements.append({"cle": f"e{numero}", "type": "oeuvre", "oeuvre": identifiant})
    return elements


# ---------------------------------------------------------------------------
# Il me manque, historique
# ---------------------------------------------------------------------------


@outil(
    "manquants",
    "Il me manque",
    "La liste « Il me manque » d'un compte : les œuvres du répertoire (actuel ou à travailler) de ses "
    "formations et des setlists à venir qui le concernent, pour lesquelles aucune partie ne correspond à ses "
    "pupitres. C'est la liste des partitions à numériser ou à demander. Par défaut : le compte connecté.",
    {"utilisateur": {**TEXTE, "description": "Identifiant ou nom affiché du compte (défaut : le compte connecté)."}},
    lecture_seule=True,
)
def manquants(connecte, **arguments):
    # Le paramètre de l'outil s'appelle « utilisateur », comme le compte connecté que reçoit chaque
    # outil : celui-ci est donc nommé « connecte » ici.
    texte = arguments.get("utilisateur")
    compte = connecte
    if texte:
        compte = lectures.trouver_compte(texte)
        if compte is None:
            noms = ", ".join(lectures.nom_compte(c) for c in lectures.comptes())
            raise ErreurOutil(f"Compte « {texte} » inconnu. Comptes : {noms}.")
    pupitres = lectures.pupitres_de(compte)
    resultat = {
        "compte": lectures.nom_compte(compte),
        "pupitres": [f"{p.ensemble.nom} : {lectures.libelle_pupitre(p)}" for p in pupitres if not p.ensemble.supprime],
    }
    if not pupitres:
        resultat["oeuvres"] = []
        resultat["remarque"] = (
            "Ce compte n'a aucun pupitre : sans pupitre, on ne peut pas savoir quelle partie lui manque "
            "(enregistrer_pupitre avec ce que la personne indique, ou l'appli, Formations)."
        )
        return resultat
    liste = lectures.manquants_de(compte)
    resultat["total"] = len(liste)
    resultat["oeuvres"] = liste
    if not liste:
        resultat["remarque"] = "Rien ne manque : chaque morceau a une partie pour ses pupitres."
    return resultat


@outil(
    "historique",
    "Historique",
    "Les dernières actions (qui, quand, d'où : web, tablette, Claude, dossier de dépôt, système), de la plus "
    "récente à la plus ancienne. « depuis » : à partir de cette date ; « objet » : seulement ce qui concerne "
    "cet uuid (œuvre, partie, setlist, import...).",
    {
        "depuis": DATE,
        "limite": {**ENTIER, "description": f"Nombre de lignes (défaut {HISTORIQUE_DEFAUT}, au plus {HISTORIQUE_MAX})."},
        "objet": {**UUID, "description": "uuid de l'objet dont on veut l'historique (facultatif)."},
    },
    lecture_seule=True,
)
def historique_outil(utilisateur, depuis=None, limite=HISTORIQUE_DEFAUT, objet=None):
    # (Nom Python différent : « historique » désigne déjà le module bibliotheque.historique.)
    if not 1 <= limite <= HISTORIQUE_MAX:
        raise ErreurOutil(f"« limite » va de 1 à {HISTORIQUE_MAX}.")
    lignes = Historique.objects.select_related("utilisateur__profil", "appareil")
    if depuis:
        lignes = lignes.filter(quand__gte=_date_debut(depuis, "depuis"))
    if objet:
        lignes = lignes.filter(objet_uuid=_uuid(objet, "Objet"))
    total = lignes.count()
    resultat = {
        "total": total,
        "actions": [
            {
                key: valeur
                for key, valeur in {
                    "quand": lectures.quand(ligne.quand),
                    "qui": lectures.nom_compte(ligne.utilisateur),
                    "via": ligne.get_via_display(),
                    "tablette": ligne.appareil.nom if ligne.appareil_id else None,
                    "action": ligne.action,
                    "objet_type": ligne.objet_type or None,
                    "objet_uuid": str(ligne.objet_uuid) if ligne.objet_uuid else None,
                    "resume": ligne.resume,
                }.items()
                if valeur is not None
            }
            for ligne in lignes.order_by("-quand", "-id")[:limite]
        ],
    }
    if total > limite:
        resultat["remarque"] = f"Seules les {limite} plus récentes sont listées."
    return resultat



# Outils écrits dans leurs propres modules : les charger les ajoute à OUTILS.
from . import outils_envois, outils_instruments, outils_pages_doubles  # noqa: E402,F401
