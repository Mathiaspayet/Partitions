"""
Serveur MCP (Model Context Protocol) de Partitions, à l'adresse /mcp (architecture §14).

Repris de triphotos (coeur/mcp.py). Claude (web, ordinateur, téléphone, Claude Code) y envoie des
messages JSON-RPC en HTTP POST (transport « Streamable HTTP »). Ce serveur est sans session et
répond toujours en JSON simple, ce que la spécification autorise : pas de flux SSE, donc rien de
particulier à régler sur le proxy inversé du NAS.

Chaque requête doit porter un jeton obtenu par la connexion OAuth (oauth.py) : les outils
(mcp_outils.py) agissent alors au nom de la personne qui a autorisé Claude. /mcp est exempté du
contrôle CSRF : il n'accepte que ce jeton, jamais la session du navigateur.
"""
import logging
from urllib.parse import urlsplit

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from bibliotheque import textes

from . import mcp_outils, oauth

journal = logging.getLogger(__name__)

# Versions du protocole comprises, de la plus récente à la plus ancienne.
VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26"]
# Au-delà, la requête est refusée (une correction d'import tient en quelques dizaines de Ko).
TAILLE_MAX_REQUETE = 2 * 1024 * 1024
NOMBRE_MAX_MESSAGES = 20

INSTRUCTIONS = (
    "Application « Partitions » : la bibliothèque de partitions (PDF) de deux musiciens, rangée sur leur NAS, "
    "copiée sur leurs tablettes pour jouer hors ligne. Une œuvre (morceau) a des parties (une par instrument et "
    "pupitre : « Clarinette en Si♭ 1 », « Grille – Sol », conducteur...) ; les formations (harmonie, big band, "
    "groupe) ont des membres avec leurs pupitres et un répertoire ; les setlists enchaînent les morceaux d'un "
    "concert ou d'une répétition. « Ma partie » : la partie qu'une personne ouvre pour un morceau, trouvée "
    "d'après ses pupitres. "
    "Par où commencer : etat_bibliotheque (vue d'ensemble, imports à vérifier, prochaines setlists, alertes, "
    "a_faire). Recherche : chercher_oeuvres puis voir_oeuvre ; formations : lister_ensembles puis voir_ensemble. "
    "Identifiants : chaque objet a un uuid, à reprendre tel quel d'une réponse précédente (jamais inventé). "
    "Imports (fichiers déposés ou envoyés, à ranger) : l'appli lit chaque PDF et propose un découpage en œuvres "
    "et en parties (segments de pages) avec une confiance. Pour vérifier un import : lister_imports (etat "
    "a_verifier ; 50 à la fois, du plus ancien au plus récent ; imports d'un jour : depuis=AAAA-MM-JJ ; la suite : "
    "decalage), voir_import (proposition et lecture de chaque page), voir_entetes (images des bandes d'en-tête "
    "des débuts de partie et des pages douteuses, à comparer avec ce qui a été lu : instrument, pupitre, "
    "transposition, titre) ; voir_page et lire_texte_page seulement si un doute reste. Dans les outils, les pages "
    "sont numérotées à partir de 0, comme debut et fin des segments : ajouter 1 pour parler à la personne, sauf "
    "ordre_lecture (voir_oeuvre, modifier_partie), écrit comme dans l'appli avec des pages à partir de 1, sans "
    "conversion. "
    "Corriger : corriger_import avec la proposition complète (même format que celle de voir_import : oeuvres, "
    "segments, ensembles) ; écarter une page = la laisser hors de tout segment ; une copie en double = segment "
    "avec ecarte=true ; deux pages côte à côte sur une feuille = « couper » (true par défaut quand l'appli les a "
    "reconnues : chaque feuille devient deux pages). Puis montrer à la personne ce qui sera rangé et attendre son accord avant valider_imports. "
    "Règles de confirmation : ne jamais valider ni écarter un import sans l'accord explicite de la personne. "
    "Au-delà d'un import, valider_imports répond d'abord ce qu'il ferait (a_confirmer) : le résumer à la "
    "personne, puis redemander avec confirmer=true seulement après son accord explicite ; modifier_repertoire aussi, quand "
    "retirer un morceau l'enlèverait d'une setlist à venir de quelqu'un. La validation est faite "
    "par le worker en quelques secondes : relire avec lister_imports ou voir_import. "
    "Faire entrer des fichiers dans Import, jamais directement dans la bibliothèque. Un dossier Google Drive partagé : "
    "lister toi-même ses sous-dossiers et ses fichiers (ton accès à Google Drive ; sinon, demander les liens), puis "
    "importer_liens avec le lien de chaque fichier, 50 au plus par appel ; le NAS les télécharge, donc ils doivent être "
    "partagés par lien (« Tous les utilisateurs disposant du lien »). Suivre avec lister_liens ; dire à la personne ceux "
    "qui sont refusés et pourquoi. Des fichiers que tu as dans ton espace de travail (pièces jointes d'un e-mail) : "
    "preparer_envoi, puis lancer la commande curl qu'il donne, une fois par fichier. Dans les deux cas : le même "
    "« dossier » pour toutes les parties d'un morceau, et des « indications » lues dans les noms (« 123-TITRE-"
    "COMPOSITEUR », « TITRE-SAX ALTO 1.pdf » : titre, compositeur, instrument, pupitre), sans rien deviner. Si tu peux "
    "ouvrir un fichier avant de l'envoyer, regarder l'image de sa première page et donner ce qu'elle dit, avec "
    "verifie=true : la personne n'aura pas à corriger une lecture fausse. Jamais verifie=true d'après le seul nom du "
    "fichier. une_partie=true quand tout le fichier est une seule partie. Un "
    "instrument inconnu : lister_instruments, puis demander à la personne avant de l'ajouter avec "
    "enregistrer_instrument. Puis vérifier les imports comme les autres : si la page et les indications ne disent pas la "
    "même chose, regarder l'image et montrer les deux (« propose » dit laquelle est dans la proposition actuelle) ; ne rien "
    "valider sans accord. "
    "Listes longues : chaque liste donne « total » ; si elle est coupée, la remarque dit comment voir la suite "
    "(decalage) ; ne jamais conclure qu'un objet n'existe pas sans avoir tout parcouru ou cherché par texte. "
    "Fiches : modifier_oeuvre, modifier_partie (type, instrument, transposition, clé, pupitre, tonalité, "
    "libellé, ordre de lecture « 1-3, 1-2, 4 » pour les reprises, rotation des pages affichées couchées ou à "
    "l'envers, à vérifier avec voir_page) et modifier_repertoire ; ne jamais deviner un "
    "titre, un compositeur ou un instrument : le lire sur l'image ou le demander. "
    "Partitions rangées au format A3 avec deux pages par feuille : couper_pages_doubles en fait des pages A4 (voir_oeuvre "
    "le signale dans « pages_doubles ») ; les annotations suivent et l'ancienne version reste. "
    "Formations (« crée le groupe ... ») : enregistrer_ensemble la crée avec le nom que la personne donne, ou en "
    "change la fiche ou l'archive (avec uuid) ; si elle existe déjà, la réponse donne son uuid. « Archive ce "
    "morceau » : modifier_repertoire avec archive_pour_moi=true, pour la personne connectée seulement. Puis "
    "enregistrer_pupitre dit ce que joue chaque personne (un compte existant) : demander l'instrument et le pupitre "
    "s'ils n'ont pas été donnés, jamais les deviner ; il modifie ou retire aussi un pupitre (son uuid est dans "
    "voir_ensemble). "
    "Setlists : lister_setlists (à venir ; une ancienne : texte=« Noël 2024 » ou depuis/jusqu_a), voir_setlist "
    "(la partie trouvée pour chaque compte et ce qui manque), "
    "enregistrer_setlist pour créer ou modifier (« prépare la setlist du concert de samedi ») ; pour modifier, "
    "redonner la revision lue par voir_setlist : si la setlist a changé depuis, rien n'est écrit, la relire et "
    "refaire le changement (ne jamais retirer ce qu'un autre a ajouté sans le demander) ; manquants donne "
    "la liste « Il me manque » (morceaux sans partie pour les pupitres d'une personne). historique montre les "
    "dernières actions. "
    "Jamais possible par ce connecteur : effacer une partition, vider la corbeille, toucher aux fichiers "
    "d'origine, mettre une formation à la corbeille, gérer les comptes ou les tablettes (seulement dans l'appli "
    "web). Dates au format AAAA-MM-JJ, "
    "heures HH:MM. Annoncer clairement chaque modification faite (chaque outil d'écriture renvoie « fait ») : "
    "elle est notée dans l'historique de l'appli avec la mention Claude."
)


def _hotes_autorises(request):
    """Hôtes d'où une page web peut appeler /mcp : Partitions elle-même et les applis Claude."""
    hotes = set(oauth.HOTES_CLAUDE)
    for adresse in settings.PARTITIONS_ADRESSES:
        try:
            hote = urlsplit(adresse).hostname
        except ValueError:
            hote = None
        if hote:
            hotes.add(hote.lower())
    if not settings.PARTITIONS_ADRESSES:
        # Poste de développement (aucune adresse déclarée) : l'adresse de la requête elle-même.
        hotes.add(request.get_host().rsplit(":", 1)[0].lower())
    return hotes


def _origine_autorisee(origine, request):
    """
    Protection contre le « DNS rebinding » demandée par la spécification : une page web d'un autre site
    ne doit pas pouvoir appeler /mcp avec le navigateur de la personne. Les serveurs de Claude n'envoient
    pas d'en-tête Origin ; un navigateur, lui, en envoie toujours un. On n'accepte que les adresses de
    Partitions (PARTITIONS_ADRESSES) et les applis Claude : jamais l'en-tête Host de la requête, que
    la page piégée choisirait elle-même.
    """
    try:
        hote = (urlsplit(origine).hostname or "").lower()
    except ValueError:
        return False
    return bool(hote) and hote in _hotes_autorises(request)


def _erreur(id_, code, message):
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def _initialiser(params):
    demandee = params.get("protocolVersion")
    return {
        "protocolVersion": demandee if demandee in VERSIONS else VERSIONS[0],
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": "partitions", "title": "Partitions", "version": str(settings.BUILD_VERSION)[:12]},
        "instructions": INSTRUCTIONS,
    }


def _traiter(message, utilisateur):
    """Un message JSON-RPC → la réponse (dict), ou None pour une notification."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _erreur(None, -32600, "Requête JSON-RPC invalide.")
    methode, id_ = message.get("method"), message.get("id")
    if not isinstance(methode, str) or "id" not in message:
        return None  # notification (ex. notifications/initialized) ou réponse du client : rien à renvoyer
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _erreur(id_, -32602, "« params » doit être un objet.")
    try:
        if methode == "initialize":
            resultat = _initialiser(params)
        elif methode == "ping":
            resultat = {}
        elif methode == "tools/list":
            resultat = {"tools": mcp_outils.definitions()}
        elif methode == "tools/call":
            resultat = mcp_outils.appeler(params.get("name"), params.get("arguments") or {}, utilisateur)
        else:
            return _erreur(id_, -32601, f"Méthode non prise en charge : {methode}")
    except mcp_outils.OutilInconnu as e:
        return _erreur(id_, -32602, f"Outil inconnu : {e}")
    except Exception:
        journal.exception("Erreur MCP (%s)", methode)
        return _erreur(id_, -32603, "Erreur interne de l'application.")
    return {"jsonrpc": "2.0", "id": id_, "result": resultat}


def _json(donnees, statut=200):
    reponse = JsonResponse(donnees, status=statut, safe=False, json_dumps_params={"ensure_ascii": False})
    reponse["Cache-Control"] = "no-store"
    return reponse


@csrf_exempt
def point_mcp(request):
    origine = request.headers.get("Origin")
    if origine and not _origine_autorisee(origine, request):
        return HttpResponse("Origine refusée", status=403, content_type="text/plain; charset=utf-8")

    utilisateur, jeton_fourni = oauth.utilisateur_du_jeton(request)
    if not utilisateur:
        return oauth.refus(request, jeton_fourni)

    if request.method != "POST":
        # Pas de flux d'événements (GET) ni de session à fermer (DELETE) : permis par la spécification.
        reponse = HttpResponse(status=405)
        reponse["Allow"] = "POST"
        return reponse

    if len(request.body) > TAILLE_MAX_REQUETE:
        return _json(_erreur(None, -32600, "Requête trop grosse."), 413)
    try:
        message = textes.lire_json(request.body)
    except ValueError:
        return _json(_erreur(None, -32700, "JSON illisible."), 400)

    if isinstance(message, list):  # lot de messages (version 2025-03-26)
        if len(message) > NOMBRE_MAX_MESSAGES:
            return _json(_erreur(None, -32600, f"Au plus {NOMBRE_MAX_MESSAGES} messages par lot."), 400)
        reponses = [r for r in (_traiter(m, utilisateur) for m in message) if r]
        return _json(reponses) if reponses else HttpResponse(status=202)
    reponse = _traiter(message, utilisateur)
    return _json(reponse) if reponse else HttpResponse(status=202)
