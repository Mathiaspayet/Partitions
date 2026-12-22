"""
Outils MCP qui font entrer des fichiers dans Import (architecture §14) : par des liens Google Drive
(connecteur/liens.py, téléchargés par le worker) ou par une adresse d'envoi temporaire (connecteur/envois.py,
où Claude envoie ce qu'il a dans son espace de travail). Tout ce qui entre attend la vérification de la
personne : aucun de ces outils ne valide rien.

Chargé par connecteur/mcp_outils.py, qui tient la liste des outils.
"""
from django.conf import settings
from django.db import transaction

from bibliotheque import historique
from importation import indications

from . import drive, envois, lectures, liens, oauth
from .mcp_outils import BOOLEEN, ENTIER, TEXTE, VIA, ErreurOutil, _ensemble, _texte_court, outil
from .models import LienDrive

LIENS_LISTES_MAX = 100
CHAMPS_FICHIER = {"lien", "nom", "dossier", "indications"}
DESCRIPTION_INDICATIONS = (
    "« indications » (facultatives) : ce que tu as lu dans le nom du dossier ou du fichier, ou sur la page si tu l'as "
    "regardée, parmi titre, compositeur, arrangeur, type (partie, conducteur, grille, lead_sheet, paroles, tablature, "
    "autre), instrument (nom ou synonyme du dictionnaire, lister_instruments), transposition, cle, pupitre (« 1 », "
    "« 1 & 2 »), et libelle : le nom affiché de la partie, seulement quand celui que l'appli compose (« Clarinette en "
    "Si♭ 1 ») ne suffit pas (« Percussions (cymbales, triangle) »). Elles complètent ce que la page ne dit pas ; si "
    "elle dit autre chose, c'est sa lecture qui est proposée. Ne rien deviner : ne pas donner un champ qu'on ne connaît pas. "
    "« verifie » : true SEULEMENT si tu as ouvert et regardé l'image de la page de ce fichier avant de l'envoyer, "
    "jamais d'après le seul nom du fichier. Chaque champ donné remplace alors la lecture de l'appli, même quand elle en est "
    "sûre ; un champ donné vide (\"\") veut dire « rien » et efface ce qui aurait été mal lu (un tampon pris pour "
    "l'arrangeur, un pupitre inventé) ; un champ absent garde la lecture. "
    "« une_partie » : true si tout le fichier est une seule partie (un conducteur, une partie de plusieurs pages) : l'appli "
    "ne le découpe pas. Sans lui, un fichier que l'appli a découpé en plusieurs parties garde l'instrument et le pupitre lus ; "
    "ce que tu as donné est seulement montré à la personne. "
    "Rien de tout cela ne valide : la personne vérifie toujours."
)
SCHEMA_INDICATIONS = {
    "type": "object",
    "properties": {
        **{champ: TEXTE for champ in indications.CHAMPS},
        "libelle": {**TEXTE, "description": "Nom affiché de la partie, seulement si celui de l'appli ne suffit pas."},
        "verifie": {
            **BOOLEEN,
            "description": "true seulement si l'image de la page a été regardée : ces valeurs l'emportent sur la lecture de l'appli.",
        },
        "une_partie": {**BOOLEEN, "description": "true si tout le fichier est une seule partie : ne pas le découper."},
    },
}
ENSEMBLE = {**TEXTE, "description": "Formation (nom ou uuid) au répertoire de laquelle proposer les morceaux (facultatif)."}


@outil(
    "importer_liens",
    "Importer des fichiers de Google Drive",
    f"Fait télécharger par le NAS des fichiers Google Drive partagés par lien ({liens.LIENS_MAX} au plus par appel), qui "
    "attendront ensuite la vérification dans Import. Répond tout de suite : le téléchargement est fait par le worker, "
    "un fichier après l'autre (suivre avec lister_liens, puis lister_imports). Chaque fichier : {lien, nom, dossier, "
    "indications}. « lien » : le lien de partage d'un FICHIER (https://drive.google.com/file/d/…) ; le lien d'un dossier "
    "est refusé, c'est à toi de lister son contenu. « nom » : le nom du fichier. « dossier » : le nom de son sous-dossier, "
    "le même pour toutes les parties d'un morceau. " + DESCRIPTION_INDICATIONS + " Le même lien redemandé ne donne pas "
    "un second import ; un lien refusé, ou dont l'import est en erreur, est retenté.",
    {
        "fichiers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "lien": {**TEXTE, "description": "Lien de partage du fichier Google Drive."},
                    "nom": {**TEXTE, "description": "Nom du fichier, comme dans Google Drive."},
                    "dossier": {**TEXTE, "description": "Nom du sous-dossier d'où il vient."},
                    "indications": SCHEMA_INDICATIONS,
                },
                "required": ["lien"],
            },
            "description": f"Les fichiers à télécharger ({liens.LIENS_MAX} au plus).",
        },
        "ensemble": ENSEMBLE,
    },
    requis=["fichiers"],
)
def importer_liens(utilisateur, fichiers, ensemble=None):
    if not fichiers:
        raise ErreurOutil("Donner au moins un fichier : [{\"lien\": \"https://drive.google.com/file/d/…\", \"nom\": …}].")
    if len(fichiers) > liens.LIENS_MAX:
        raise ErreurOutil(f"Au plus {liens.LIENS_MAX} fichiers par appel : rappeler l'outil pour les suivants.")
    formation = _ensemble(ensemble) if ensemble else None
    with transaction.atomic():  # une panne en cours de liste n'en laisse pas la moitié
        reponses, nouveaux = _demander(fichiers, formation, utilisateur)
        if nouveaux:
            historique.tracer(
                "importer_liens",
                None,
                par=utilisateur,
                via=VIA,
                resume=f"{nouveaux} fichier{'s' if nouveaux > 1 else ''} de Google Drive à télécharger dans Import, à la demande de Claude.",
            )
    refuses = sum(1 for reponse in reponses if reponse["etat"] == "refuse")
    return {
        "fait": f"{nouveaux} fichier(s) à télécharger" + (f", {refuses} refusé(s)" if refuses else "") + ". Rien n'est encore rangé.",
        "fichiers": reponses,
        "suite": (
            "Suivre avec lister_liens jusqu'à ce que plus rien ne soit en attente, puis lister_imports et voir_import : "
            "vérifier, montrer à la personne, et ne valider qu'après son accord."
        ),
    }


def _demander(fichiers, formation, utilisateur):
    """La réponse pour chaque fichier (un refus n'arrête pas les autres), et le nombre de nouvelles demandes."""
    reponses, vus, nouveaux = [], set(), 0
    for numero, demande in enumerate(fichiers, start=1):
        ligne = {"numero": numero, "nom": demande.get("nom") if isinstance(demande.get("nom"), str) else None}
        try:
            identifiant, cle, valeurs = _lire_demande(demande, formation)
            if identifiant in vus:
                raise ErreurOutil("Ce lien est déjà plus haut dans la même demande.")
            vus.add(identifiant)
        except (ErreurOutil, drive.LienRefuse, indications.IndicationRefusee) as erreur:
            reponses.append({**ligne, "etat": "refuse", "message": str(erreur)})
            continue
        lien, nouveau = liens.demander(identifiant, cle, utilisateur=utilisateur, **valeurs)
        nouveaux += nouveau
        remarque = None if nouveau else liens.trop_tard(lien, **valeurs)
        reponses.append(
            {**ligne, **_etat(lien), **({} if nouveau else {"deja_demande": True}), **({"remarque": remarque} if remarque else {})}
        )
    return reponses, nouveaux


def _lire_demande(demande, formation):
    inconnus = sorted(set(demande) - CHAMPS_FICHIER)
    if inconnus:
        raise ErreurOutil(f"Champ inconnu : {', '.join(inconnus)}. Possibles : lien, nom, dossier, indications.")
    identifiant, cle = drive.lire_lien(demande.get("lien"))
    return identifiant, cle, {
        "nom": _texte_court("nom", demande.get("nom"), 300),
        "dossier": _texte_court("dossier", demande.get("dossier"), envois.LONGUEUR_DOSSIER),
        "indications": indications.a_garder(demande.get("indications"), formation),
    }  # fmt: skip


def _etat(lien):
    """L'état lisible d'un lien : en attente (et quand il sera retenté), reçu (et son import), refusé (et pourquoi)."""
    etat = {"etat": lien.etat}
    if lien.message:
        etat["message"] = lien.message
    if lien.etat == LienDrive.Etat.ATTENTE and lien.prochain_essai:
        etat["nouvel_essai"] = lectures.quand(lien.prochain_essai)
    if lien.import_recu_id:
        etat["import"] = {"uuid": str(lien.import_recu.uuid), "etat": lien.import_recu.etat}
    return etat


@outil(
    "lister_liens",
    "Suivre les fichiers de Google Drive",
    "Où en sont les fichiers demandés avec importer_liens (30 derniers jours) : en_attente (et l'heure du nouvel essai "
    "si Google n'a pas répondu), recu (avec son import) ou refuse (avec la raison). Les refusés d'abord, puis ceux en "
    f"attente ; {LIENS_LISTES_MAX} au plus, « decalage » pour la suite.",
    {
        "etat": {**TEXTE, "enum": LienDrive.Etat.values},
        "decalage": {**ENTIER, "description": "Nombre de lignes à sauter (défaut 0)."},
    },
    lecture_seule=True,
)
def lister_liens(utilisateur, etat=None, decalage=0):
    if decalage < 0:
        raise ErreurOutil("« decalage » est un nombre positif ou nul.")
    tous = list(LienDrive.objects.select_related("import_recu").order_by("demande_le", "id"))
    rang = {LienDrive.Etat.REFUSE: 0, LienDrive.Etat.ATTENTE: 1, LienDrive.Etat.RECU: 2}
    choisis = sorted((lien for lien in tous if etat in (None, lien.etat)), key=lambda lien: rang[lien.etat])
    page = choisis[decalage : decalage + LIENS_LISTES_MAX]
    resultat = {
        "total": len(choisis),
        "compte": {valeur: sum(1 for lien in tous if lien.etat == valeur) for valeur in LienDrive.Etat.values},
        "fichiers": [
            {"nom": str(lien), **({"dossier": lien.dossier} if lien.dossier else {}), **_etat(lien)} for lien in page
        ],
    }
    if decalage + len(page) < len(choisis):
        resultat["remarque"] = f"La suite : decalage={decalage + len(page)}."
    return resultat


@outil(
    "preparer_envoi",
    "Préparer l'envoi de fichiers",
    "Ouvre, pour 30 minutes, une adresse où envoyer dans Import les fichiers que tu as dans ton espace de travail "
    f"(pièces jointes d'un e-mail, par exemple) : {envois.NOMBRE_MAX} au plus. Renvoie la commande curl à lancer pour "
    "CHAQUE fichier, en changeant le chemin, le dossier (nom du morceau, le même pour toutes ses parties) et les "
    "indications. L'adresse ne permet que de déposer des fichiers ; elle contient un secret : ne pas l'écrire dans une "
    "réponse ni dans un fichier. Une nouvelle adresse ferme la précédente. " + DESCRIPTION_INDICATIONS,
    {
        "nombre": {**ENTIER, "description": f"Nombre de fichiers à envoyer (1 à {envois.NOMBRE_MAX})."},
        "ensemble": ENSEMBLE,
    },
    requis=["nombre"],
)
def preparer_envoi(utilisateur, nombre, ensemble=None):
    if not 1 <= nombre <= envois.NOMBRE_MAX:
        raise ErreurOutil(f"« nombre » va de 1 à {envois.NOMBRE_MAX} : au-delà, préparer un second envoi ensuite.")
    base = oauth.adresse_publique()
    if base is None:
        raise ErreurOutil(
            "Partitions n'a pas d'adresse https joignable depuis Internet : aucun fichier ne peut lui être envoyé. La "
            "personne peut les déposer elle-même, page Import (Réglages, Connexions de Claude, dit comment ajouter l'adresse)."
        )
    jeton = getattr(utilisateur, "jeton_claude", None)
    if jeton is None:
        raise ErreurOutil("Cette demande ne vient pas d'une connexion de Claude : aucune adresse n'a été ouverte.")
    envoi, secret = envois.ouvrir(jeton, nombre=nombre, ensemble=_ensemble(ensemble) if ensemble else None)
    adresse = f"{base}{envois.CHEMIN}"
    return {
        "fait": f"Adresse d'envoi ouverte jusqu'à {lectures.quand(envoi.expire_le)}, pour {nombre} fichier(s).",
        "commande": envois.commande(adresse, secret),
        "consigne": (
            "Lancer cette commande une fois par fichier (PDF, JPEG, PNG ou HEIC). Changer le chemin ; garder les "
            "guillemets autour (noms avec virgule ou point-virgule). Retirer « dossier » ou « indications » si elles ne "
            "servent pas, et dans « indications » ce qui n'est pas connu. Y ajouter \"verifie\": true seulement pour un "
            "fichier dont tu as regardé l'image de la page, et \"une_partie\": true si tout le fichier est une seule partie. "
            "Chaque réponse JSON dit : recu, deja_recu ou refuse (avec la raison)."
        ),
        "taille_max_d_un_fichier_mo": settings.PARTITIONS_TAILLE_MAX_FICHIER // (1024 * 1024),
        "suite": "Puis lister_imports et voir_import : vérifier, montrer à la personne, et ne valider qu'après son accord.",
    }
