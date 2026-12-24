"""
Échanges de synchronisation avec les tablettes et le lecteur web (architecture §6.2 à §6.5).

Deux fonctions, appelées par l'API v1 (synchro) et par l'API du lecteur web (lecteur) :

- tirer(depuis, limite, complet, compte=...) : « tout ce qui a changé depuis la révision N », page par page
  (§6.2), parmi ce que ce compte peut voir (bibliotheque.droits), jamais filtré par périmètre.
- appliquer_changements(changements, utilisateur=..., appareil=..., via=..., horloge_envoi=...) :
  applique les changements envoyés par une tablette (§6.4), UNE transaction par changement, et
  renvoie {"resultats": [...]} (statut « applique », « conflit » ou « refuse » pour chacun).

Les règles de conflit sont déterministes et tout perdant est noté dans l'historique : rien ne se
perd (règle d'or n° 5). Les objets sont échangés au format de §6.2 (serialiser()).
"""
import copy
import datetime
import json
import logging
import secrets
import uuid as uuidlib
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import corbeille, droits, historique, identifiants, pertes, revisions, setlists, taches, transposition
from .models import (
    MODELES_PAR_TYPE,
    MODELES_SYNCHRONISABLES,
    Annotation,
    Ensemble,
    Historique,
    Oeuvre,
    Partie,
    Profil,
    Reglage,
    Setlist,
    Tache,
)

journal = logging.getLogger("partitions.synchro")

LIMITE_DEFAUT = 500
LIMITE_MAX = 1000
TAILLE_MAX_TIRAGE = 2 * 1024 * 1024  # 2 Mo par réponse de tirage (au moins un objet)
NOMBRE_MAX_CHANGEMENTS = 200  # par envoi (au-delà : 413, la tablette coupe son lot en deux)
TAILLE_MAX_ENVOI = 1024 * 1024  # 1 Mo par envoi (vérifié par la vue sur le corps reçu)
TAILLE_MAX_JSON = 512 * 1024  # un champ JSON (dessin d'une annotation, minutage...)

# Objets qu'une tablette rend au NAS pour un AUTRE compte après une restauration de la base (§6.4.1,
# exception de la restitution ; §6.5 ; §12.3 règle 8 c) : jamais une setlist (sans propriétaire), une
# œuvre ou une partie.
TYPES_RESTITUABLES = frozenset({"annotation", "favori", "choix_partie", "lecture", "morceau_archive"})

MOTIF_DROITS = "droits"  # réinitialisation parce que ce que le compte peut voir a changé (§6.3)

STATUT_APPLIQUE = "applique"
STATUT_CONFLIT = "conflit"
STATUT_REFUSE = "refuse"


class RequeteTropGrosse(ValueError):
    """Plus de NOMBRE_MAX_CHANGEMENTS changements : la vue répond 413 « requete_trop_grosse »."""


# ---------------------------------------------------------------------------
# Dates : texte UTC « 2026-12-21T19:15:03Z » (millisecondes seulement si elles existent)
# ---------------------------------------------------------------------------


def texte_date_heure(valeur):
    """Une date et heure en texte UTC au format de l'API (comme Instant.toString() de Kotlin)."""
    if valeur is None:
        return None
    valeur = valeur.astimezone(datetime.timezone.utc)
    millisecondes = valeur.microsecond // 1000
    texte = valeur.strftime("%Y-%m-%dT%H:%M:%S")
    return f"{texte}.{millisecondes:03d}Z" if millisecondes else f"{texte}Z"


def lire_date_heure(texte):
    """Lit une date et heure ISO 8601 avec fuseau (« Z » ou « +01:00 ») ; ValueError sinon."""
    if not isinstance(texte, str):
        raise ValueError("date attendue sous forme de texte")
    valeur = datetime.datetime.fromisoformat(texte)
    if valeur.tzinfo is None:
        raise ValueError("date sans fuseau horaire")
    valeur = valeur.astimezone(datetime.timezone.utc)
    return valeur.replace(microsecond=(valeur.microsecond // 1000) * 1000)


# ---------------------------------------------------------------------------
# Sérialisation (§6.2)
# ---------------------------------------------------------------------------


def _ref(objet):
    """Une référence = l'uuid de l'objet désigné (texte), ou None."""
    return str(objet.uuid) if objet is not None else None


def _compte(compte):
    """Une personne est désignée par l'uuid de son Profil (§6.2)."""
    return str(compte.profil.uuid) if compte is not None else None


def _donnees_profil(objet):
    return {"nom_affiche": objet.nom_affiche, "couleur": objet.couleur}


def _donnees_instrument(objet):
    return {
        "nom": objet.nom,
        "famille": objet.famille,
        "groupe": objet.groupe,
        "transposition_defaut": objet.transposition_defaut,
        "cle_defaut": objet.cle_defaut,
        "synonymes": objet.synonymes,
        "ordre": objet.ordre,
        "actif": objet.actif,
    }


def _donnees_ensemble(objet):
    return {
        "nom": objet.nom,
        "type": objet.type,
        "couleur": objet.couleur,
        "description": objet.description,
        "archive": objet.archive,
    }


def _donnees_pupitre(objet):
    return {
        "ensemble": _ref(objet.ensemble),
        "utilisateur": _compte(objet.utilisateur),
        "instrument": _ref(objet.instrument),
        "transposition": objet.transposition,
        "cle": objet.cle,
        "pupitre": objet.pupitre,
        "principal": objet.principal,
    }


CHAMPS_OEUVRE = (
    "titre", "sous_titre", "compositeur", "arrangeur", "parolier", "genre", "tonalite", "tempo",
    "duree_secondes", "annee", "editeur", "reference", "niveau", "etiquettes", "notes",
)


def _donnees_oeuvre(objet):
    return {champ: getattr(objet, champ) for champ in CHAMPS_OEUVRE}


def _donnees_repertoire(objet):
    return {"ensemble": _ref(objet.ensemble), "oeuvre": _ref(objet.oeuvre), "statut": objet.statut}


def _donnees_partie(objet):
    return {
        "oeuvre": _ref(objet.oeuvre),
        "type": objet.type,
        "instrument": _ref(objet.instrument),
        "transposition": objet.transposition,
        "cle": objet.cle,
        "pupitre": objet.pupitre,
        "tonalite": objet.tonalite,
        "libelle": objet.libelle,
        "ordre": objet.ordre,
        "pages": objet.pages,
        "ordre_lecture": objet.ordre_lecture,
        "rognage_independant": objet.rognage_independant,
        "remplacee_par": _ref(objet.remplacee_par),
        "notes": objet.notes,
        "fichier": {"sha256": objet.fichier.sha256, "taille": objet.fichier.taille, "nb_pages": objet.fichier.nb_pages},
    }


def _donnees_choix(objet):
    return {
        "utilisateur": _compte(objet.utilisateur),
        "oeuvre": _ref(objet.oeuvre),
        "ensemble": _ref(objet.ensemble),
        "partie": _ref(objet.partie),
    }


def _donnees_lecture(objet):
    return {
        "utilisateur": _compte(objet.utilisateur),
        "partie": _ref(objet.partie),
        "derniere_position": objet.derniere_position,
        "minutage": objet.minutage,
    }


def _donnees_setlist(objet):
    donnees = {
        "titre": objet.titre,
        "ensemble": _ref(objet.ensemble),
        "type": objet.type,
        "date": objet.date.isoformat() if objet.date else None,
        "heure": objet.heure.strftime("%H:%M") if objet.heure else None,
        "lieu": objet.lieu,
        "notes": objet.notes,
        "elements": objet.elements,
        "proprietaire": _compte(objet.proprietaire),
    }
    if objet.deposee_par_id is not None:
        # Rendue par un autre (§6.4.1) : ce champ en plus la distingue de celle qu'a son auteur, dont la tablette la
        # rend alors à son tour (§12.3 règle 8 b). Elle le garde sans le montrer : une copie jamais confirmée le reste.
        donnees["deposee_par"] = _compte(objet.deposee_par)
    return donnees


def _donnees_annotation(objet):
    return {
        "utilisateur": _compte(objet.utilisateur),
        "partie": _ref(objet.partie),
        "page": objet.page,
        "type": objet.type,
        "donnees": objet.donnees,
        "cree_le_client": texte_date_heure(objet.cree_le_client),
    }


def _donnees_favori(objet):
    return {"utilisateur": _compte(objet.utilisateur), "oeuvre": _ref(objet.oeuvre)}


def _donnees_morceau_archive(objet):
    return {
        "utilisateur": _compte(objet.utilisateur),
        "ensemble": _ref(objet.ensemble),
        "oeuvre": _ref(objet.oeuvre),
    }


SERIALISEURS = {
    "utilisateur": _donnees_profil,
    "instrument": _donnees_instrument,
    "ensemble": _donnees_ensemble,
    "pupitre": _donnees_pupitre,
    "oeuvre": _donnees_oeuvre,
    "repertoire": _donnees_repertoire,
    "partie": _donnees_partie,
    "choix_partie": _donnees_choix,
    "lecture": _donnees_lecture,
    "setlist": _donnees_setlist,
    "annotation": _donnees_annotation,
    "favori": _donnees_favori,
    "morceau_archive": _donnees_morceau_archive,
}

# Relations chargées d'avance (select_related) pour sérialiser sans une requête par objet.
LIENS = {
    "utilisateur": (),
    "instrument": (),
    "ensemble": (),
    "pupitre": ("ensemble", "utilisateur__profil", "instrument"),
    "oeuvre": (),
    "repertoire": ("ensemble", "oeuvre"),
    "partie": ("oeuvre", "instrument", "remplacee_par", "fichier"),
    "choix_partie": ("utilisateur__profil", "oeuvre", "ensemble", "partie"),
    "lecture": ("utilisateur__profil", "partie"),
    "setlist": ("ensemble", "proprietaire__profil", "deposee_par__profil"),
    "annotation": ("utilisateur__profil", "partie"),
    "favori": ("utilisateur__profil", "oeuvre"),
    "morceau_archive": ("utilisateur__profil", "ensemble", "oeuvre"),
}


def donnees(objet):
    """Les « donnees » d'un objet synchronisable au format de §6.2."""
    return SERIALISEURS[objet.TYPE_SYNCHRO](objet)


def serialiser(objet):
    """Un objet synchronisable au format de §6.2 (tirage, réponse d'un envoi, lecteur web)."""
    return {
        "type": objet.TYPE_SYNCHRO,
        "uuid": str(objet.uuid),
        "revision": objet.revision,
        "supprime": objet.supprime,
        "modifie_le_contenu": texte_date_heure(objet.modifie_le_contenu),
        "donnees": donnees(objet),
    }


def serialiser_pour(regard, objet):
    """L'objet tel qu'il part vers ce compte (droits.elements_a_garder pour la setlist d'un autre)."""
    serialise = serialiser(objet)
    if isinstance(objet, Setlist):
        serialise["donnees"]["elements"] = droits.elements_a_garder(regard, objet)
        if objet.deposee_par_id is not None and objet.modifie_le_contenu and droits.peut_modifier_setlist(regard, objet):
            # Rendue par un autre avec la date qu'elle avait : un rien plus ancienne pour qui peut la confirmer, sa
            # tablette, qui l'a à la même date, la rend alors aussi (§12.3 règle 8 b), et cela suffit.
            serialise["modifie_le_contenu"] = texte_date_heure(objet.modifie_le_contenu - datetime.timedelta(milliseconds=1))
    return serialise


def relire(modele, **filtre):
    """Relit un objet avec ses relations (pour le sérialiser), ou None."""
    return modele.objects.select_related(*LIENS[modele.TYPE_SYNCHRO]).filter(**filtre).first()


# ---------------------------------------------------------------------------
# Tirage (§6.2)
# ---------------------------------------------------------------------------


def _taille(objet_serialise):
    return len(json.dumps(objet_serialise, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 1


def borner_limite(limite):
    """La limite d'un tirage entre 1 et 1000 (500 si absente ou illisible)."""
    try:
        limite = int(limite)
    except (TypeError, ValueError):
        return LIMITE_DEFAUT
    return max(1, min(LIMITE_MAX, limite))


def nue(objet):
    """Une pierre tombale sans contenu : l'objet est à retirer, son titre ou ses notes ne regardent pas ce compte."""
    return {
        "type": objet.TYPE_SYNCHRO,
        "uuid": str(objet.uuid),
        "revision": objet.revision,
        "supprime": True,
        "modifie_le_contenu": None,
        "donnees": {},
    }


def seuil_de(compte):
    """
    (révision sous laquelle une tablette de ce compte refait un tirage complet, celle du dernier changement de ses
    droits) : pierres tombales effacées (§6.3), ou formation ouverte ou fermée, rôle ou partage changés (§4.4).
    """
    seuil = int(Reglage.lire(Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE) or 0)
    droits_changes = droits.revision_des_droits(compte)
    return max(seuil, droits_changes), droits_changes


def _a_tirer(modele, regard, depuis, plafond, limite, *, sans_pierres):
    """Les limite+1 premiers objets d'un type pour ce compte : [(objet, faut-il l'envoyer nu)]."""
    fenetre = {"revision__gt": depuis, "revision__lte": plafond}
    if sans_pierres:
        fenetre["supprime"] = False
    vus = regard.visibles(modele).filter(**fenetre).select_related(*LIENS[modele.TYPE_SYNCHRO]).order_by("revision")
    objets = [(objet, False) for objet in vus[: limite + 1]]
    if not sans_pierres:
        pierres = regard.pierres_tombales(modele).filter(**fenetre).order_by("revision")
        objets += [(objet, True) for objet in pierres[: limite + 1]]
    return objets


def tirer(depuis, limite=LIMITE_DEFAUT, complet=False, *, compte, deja_vu=0):
    """
    Une page du tirage (§6.2) pour une tablette de « compte », au format de la réponse de GET /api/v1/synchro.
    deja_vu : la dernière révision donnée à cette tablette (Appareil.revision_vue).

    1. Sauf en mode complet : un curseur sous le seuil (pierres tombales effacées, ou droits du compte
       changés : seuil_de), ou au-delà du compteur, demande une réinitialisation (§6.3) :
       reinitialiser=true, aucun objet. « motif » vaut « droits » si ce que le compte peut voir a changé
       depuis : la tablette retire alors sans attendre ce qu'il ne voit plus.
    2. plafond = compteur lu AVANT les objets : toute révision ≤ plafond est déjà visible (§4.0.1).
    3. Pour chaque type, les limite+1 premiers objets de révision dans ]depuis, plafond] que ce compte voit
       (bibliotheque.droits). Un objet mis à la corbeille qu'il ne voit pas, ou plus, part comme pierre
       tombale nue. En mode complet, la première page (depuis=0) ne prend que les objets non supprimés ;
       les pages suivantes prennent aussi les pierres tombales : un objet livré par une page déjà tirée puis
       mis à la corbeille avant la fin (réinitialisation interrompue puis reprise) doit être retiré.
    4. Fusion triée par révision, au plus « limite » objets et 2 Mo (au moins un objet).
    5. Objets écartés : encore=true, revision = celle du dernier objet gardé ; sinon encore=false,
       revision = plafond. La tablette prend TOUJOURS « revision » comme prochain « depuis ».
    6. Le seuil est relu après les requêtes : la corbeille a pu être vidée entre-temps (par le
       worker, sans transaction de lecture commune), ou une formation ouverte ou fermée. Le nouveau seuil est
       toujours renvoyé ; hors mode complet, un curseur passé sous ce seuil demande une réinitialisation ; en
       mode complet, la tablette voit le seuil changer et recommence à 0 (§6.3 étape 4). Pas de transaction
       de lecture : avec transaction_mode IMMEDIATE, elle bloquerait le worker.
    """
    try:
        depuis = max(0, int(depuis or 0))
    except (TypeError, ValueError):
        depuis = 0
    limite = borner_limite(limite)
    plafond = revisions.valeur_actuelle()
    seuil, droits_changes = seuil_de(compte)
    reponse = {
        "revision": plafond,
        "revision_serveur": plafond,
        "seuil": seuil,
        "epoque": Reglage.lire(Reglage.EPOQUE),
        "revision_restauration": int(Reglage.lire(Reglage.REVISION_RESTAURATION) or 0),
        "encore": False,
        "reinitialiser": False,
        "objets": [],
    }

    def reinitialiser():
        reponse.update(revision=0, reinitialiser=True)
        if 0 < depuis < droits_changes:
            reponse["motif"] = MOTIF_DROITS
        return reponse

    if not complet and (0 < depuis < seuil or depuis > plafond):
        return reinitialiser()
    if complet and depuis == 0 and 0 < deja_vu < droits_changes:
        reponse["motif"] = MOTIF_DROITS  # tirage complet commencé pour une autre raison (mise à jour de l'appli...)

    regard = droits.Regard(compte, tablette=True)
    candidats = []
    for modele in MODELES_SYNCHRONISABLES:
        candidats.extend(_a_tirer(modele, regard, depuis, plafond, limite, sans_pierres=complet and depuis == 0))
    candidats.sort(key=lambda candidat: candidat[0].revision)

    seuil_apres, droits_changes = seuil_de(compte)
    if seuil_apres != seuil:
        # Corbeille vidée pendant la lecture : des pierres tombales que la tablette n'a pas vues ont
        # pu disparaître. La réponse ne doit pas faire passer son curseur au-dessus du nouveau seuil.
        # En mode complet, la page est gardée : la tablette compare ce seuil à celui de la première
        # page et recommence à 0 s'il a changé (§6.3 étape 4). Une page vide avec encore=false ferait
        # croire à une première page que le NAS est vide.
        reponse["seuil"] = seuil_apres
        if not complet and 0 < depuis < seuil_apres:
            return reinitialiser()

    objets, taille, ecartes = [], 200, False  # 200 octets : l'enveloppe de la réponse
    for objet, sans_contenu in candidats:
        if len(objets) >= limite:
            ecartes = True
            break
        serialise = nue(objet) if sans_contenu else serialiser_pour(regard, objet)
        taille_objet = _taille(serialise)
        if objets and taille + taille_objet > TAILLE_MAX_TIRAGE:
            ecartes = True
            break
        objets.append(serialise)
        taille += taille_objet
    reponse["objets"] = objets
    if ecartes:
        reponse.update(encore=True, revision=objets[-1]["revision"])
    return reponse


# ---------------------------------------------------------------------------
# Envoi (§6.4) : forme et validation des champs
# ---------------------------------------------------------------------------


class Refus(Exception):
    """Un changement refusé : code de la liste fermée (contrats/erreurs.json) et précision."""

    def __init__(self, code, precision=""):
        super().__init__(code)
        self.code = code
        self.precision = precision


def _invalide(precision):
    return Refus("changement_invalide", precision)


def _uuid(valeur, quoi):
    try:
        return str(uuidlib.UUID(str(valeur)))
    except (TypeError, ValueError, AttributeError):
        raise _invalide(f"{quoi} n'est pas un identifiant valable") from None


class Sorte:
    """Une sorte de champ : normalise la valeur reçue en forme canonique (celle de §6.2)."""

    nullable = False

    def normaliser(self, valeur, nom):
        if valeur is None:
            if self.nullable:
                return None
            raise _invalide(f"« {nom} » ne peut pas être vide")
        return self._normaliser(valeur, nom)

    def _normaliser(self, valeur, nom):  # pragma: no cover - toujours redéfinie
        raise NotImplementedError


@dataclass
class Ref(Sorte):
    """Référence à un autre objet par son uuid."""

    modele: type
    nullable: bool = False
    souple: bool = False  # référence absente (purgée) -> null au lieu de « parent_efface »

    def _normaliser(self, valeur, nom):
        return _uuid(valeur, f"« {nom} »")


@dataclass
class Compte(Sorte):
    """Une personne, désignée par l'uuid de son Profil."""

    nullable: bool = False
    souple: bool = False  # compte inconnu du NAS -> null au lieu d'un refus

    def _normaliser(self, valeur, nom):
        return _uuid(valeur, f"« {nom} »")


@dataclass
class Entier(Sorte):
    minimum: int = 0
    maximum: int = 1_000_000

    def _normaliser(self, valeur, nom):
        if isinstance(valeur, bool) or not isinstance(valeur, int) or not self.minimum <= valeur <= self.maximum:
            raise _invalide(f"« {nom} » doit être un nombre entier entre {self.minimum} et {self.maximum}")
        return valeur


@dataclass
class Texte(Sorte):
    longueur: int = 200
    vide_permis: bool = True

    def _normaliser(self, valeur, nom):
        if not isinstance(valeur, str) or len(valeur) > self.longueur:
            raise _invalide(f"« {nom} » doit être un texte d'au plus {self.longueur} caractères")
        if not self.vide_permis and not valeur.strip():
            raise _invalide(f"« {nom} » ne peut pas être vide")
        return valeur


@dataclass
class Choix(Sorte):
    valeurs: tuple = ()

    def _normaliser(self, valeur, nom):
        if valeur not in self.valeurs:
            raise _invalide(f"« {nom} » : valeur « {valeur} » inconnue")
        return valeur


@dataclass
class Booleen(Sorte):
    def _normaliser(self, valeur, nom):
        if not isinstance(valeur, bool):
            raise _invalide(f"« {nom} » vaut vrai ou faux")
        return valeur


@dataclass
class ObjetJson(Sorte):
    nullable: bool = False

    def _normaliser(self, valeur, nom):
        if not isinstance(valeur, dict):
            raise _invalide(f"« {nom} » doit être un objet JSON")
        if len(json.dumps(valeur, ensure_ascii=False)) > TAILLE_MAX_JSON:
            raise _invalide(f"« {nom} » est trop gros")
        return valeur


@dataclass
class DateHeure(Sorte):
    nullable: bool = True

    def _normaliser(self, valeur, nom):
        try:
            return texte_date_heure(lire_date_heure(valeur))
        except ValueError:
            raise _invalide(f"« {nom} » n'est pas une date valable") from None


@dataclass
class Jour(Sorte):
    nullable: bool = True

    def _normaliser(self, valeur, nom):
        try:
            if not isinstance(valeur, str) or len(valeur) != 10:
                raise ValueError
            return datetime.date.fromisoformat(valeur).isoformat()
        except ValueError:
            raise _invalide(f"« {nom} » doit être un jour AAAA-MM-JJ") from None


@dataclass
class Heure(Sorte):
    nullable: bool = True

    def _normaliser(self, valeur, nom):
        try:
            if not isinstance(valeur, str) or len(valeur) != 5:
                raise ValueError
            return datetime.time.fromisoformat(valeur).strftime("%H:%M")
        except ValueError:
            raise _invalide(f"« {nom} » doit être une heure HH:MM") from None


@dataclass
class Elements(Sorte):
    def _normaliser(self, valeur, nom):
        try:
            return setlists.valider_elements(valeur)
        except setlists.SetlistInvalide as erreur:
            raise _invalide(str(erreur)) from None


@dataclass
class OrdreLecture(Sorte):
    nullable: bool = True

    def _normaliser(self, valeur, nom):
        if not isinstance(valeur, list) or len(valeur) > 5000:
            raise _invalide("« ordre_lecture » doit être une liste de numéros de pages")
        for index in valeur:
            if isinstance(index, bool) or not isinstance(index, int) or index < 0:
                raise _invalide("« ordre_lecture » doit être une liste de numéros de pages")
        return valeur


# Réglages d'une page qu'une tablette peut changer (§5.3, §6.4.1) ; les valeurs « _auto » viennent
# de l'analyse du serveur.
CLES_PAGE = ("rotation", "rognage", "coupure")
PAGE_VIERGE = {"rotation": 0, "rognage": None, "rognage_auto": None, "coupure": None, "coupure_auto": None}


def _nombre(valeur):
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)


def _normaliser_page(reglages, quoi):
    if not isinstance(reglages, dict) or not reglages:
        raise _invalide(f"{quoi} : réglages de page attendus")
    resultat = {}
    for cle, valeur in reglages.items():
        if cle == "rotation":
            if valeur not in (0, 90, 180, 270) or isinstance(valeur, bool):
                raise _invalide(f"{quoi} : rotation 0, 90, 180 ou 270")
        elif cle == "rognage":
            if valeur is not None and not (
                isinstance(valeur, list)
                and len(valeur) == 4
                and all(_nombre(v) and 0 <= v <= 1 for v in valeur)
                and valeur[0] < valeur[2]
                and valeur[1] < valeur[3]
            ):
                raise _invalide(f"{quoi} : rognage [x0, y0, x1, y1] entre 0 et 1")
        elif cle == "coupure":
            if valeur is not None and not (_nombre(valeur) and 0 <= valeur <= 1):
                raise _invalide(f"{quoi} : coupure entre 0 et 1")
        else:
            raise _invalide(f"{quoi} : réglage « {cle} » non modifiable par une tablette")
        resultat[cle] = valeur
    return resultat


@dataclass
class Pages(Sorte):
    """{"2": {"rotation": 90}} : seulement les pages et les réglages changés (§6.4.2)."""

    def _normaliser(self, valeur, nom):
        if not isinstance(valeur, dict) or not valeur:
            raise _invalide("« pages » doit donner des réglages par numéro de page")
        resultat = {}
        for index, reglages in valeur.items():
            if not isinstance(index, str) or not index.isdigit() or str(int(index)) != index:
                raise _invalide(f"« pages » : numéro de page « {index} » illisible")
            resultat[index] = _normaliser_page(reglages, f"page {index}")
        return resultat


@dataclass
class Spec:
    """Ce qu'une tablette peut écrire pour un type (§6.4.1)."""

    champs: dict
    obligatoires: tuple = ()
    identite: tuple = ()  # champs fixés à la création
    proprietaire: str = None  # champ « utilisateur » à vérifier contre le jeton
    creation: bool = True
    suppression: bool = True
    uuid_deterministe: object = None  # fonction(valeurs résolues) -> uuid attendu


SPECS = {
    "annotation": Spec(
        champs={
            "utilisateur": Compte(),
            "partie": Ref(Partie),
            "page": Entier(0, 100_000),
            "type": Choix(tuple(Annotation.Type.values)),
            "donnees": ObjetJson(),
            "cree_le_client": DateHeure(),
        },
        obligatoires=("utilisateur", "partie", "page", "type", "donnees"),
        identite=("utilisateur", "partie"),
        proprietaire="utilisateur",
    ),
    "favori": Spec(
        champs={"utilisateur": Compte(), "oeuvre": Ref(Oeuvre)},
        obligatoires=("utilisateur", "oeuvre"),
        identite=("utilisateur", "oeuvre"),
        proprietaire="utilisateur",
        uuid_deterministe=lambda v: identifiants.uuid_favori(v["utilisateur"], v["oeuvre"]),
    ),
    # « Archivé pour moi dans cette formation » (§4.1) : mêmes règles qu'un favori.
    "morceau_archive": Spec(
        champs={"utilisateur": Compte(), "ensemble": Ref(Ensemble), "oeuvre": Ref(Oeuvre)},
        obligatoires=("utilisateur", "ensemble", "oeuvre"),
        identite=("utilisateur", "ensemble", "oeuvre"),
        proprietaire="utilisateur",
        uuid_deterministe=lambda v: identifiants.uuid_morceau_archive(v["utilisateur"], v["ensemble"], v["oeuvre"]),
    ),
    "choix_partie": Spec(
        champs={
            "utilisateur": Compte(),
            "oeuvre": Ref(Oeuvre),
            "ensemble": Ref(Ensemble, nullable=True),
            "partie": Ref(Partie, nullable=True),
        },
        obligatoires=("utilisateur", "oeuvre"),
        identite=("utilisateur", "oeuvre", "ensemble"),
        proprietaire="utilisateur",
        uuid_deterministe=lambda v: identifiants.uuid_choix_partie(v["utilisateur"], v["oeuvre"], v.get("ensemble")),
    ),
    "lecture": Spec(
        champs={
            "utilisateur": Compte(),
            "partie": Ref(Partie),
            "derniere_position": Entier(0, 100_000),
            "minutage": ObjetJson(nullable=True),
        },
        obligatoires=("utilisateur", "partie"),
        identite=("utilisateur", "partie"),
        proprietaire="utilisateur",
        uuid_deterministe=lambda v: identifiants.uuid_lecture(v["utilisateur"], v["partie"]),
    ),
    "setlist": Spec(
        champs={
            "titre": Texte(200, vide_permis=False),
            "ensemble": Ref(Ensemble, nullable=True, souple=True),
            "type": Choix(tuple(Setlist.Type.values)),
            "date": Jour(),
            "heure": Heure(),
            "lieu": Texte(200),
            "notes": Texte(10_000),
            "elements": Elements(),
            "proprietaire": Compte(nullable=True),  # à la création seulement (_creer, _modifier)
            "deposee_par": Compte(nullable=True, souple=True),  # reçu tel quel du NAS (_donnees_setlist), jamais choisi
        },
        obligatoires=("titre",),
    ),
    "partie": Spec(
        champs={"pages": Pages(), "ordre_lecture": OrdreLecture(), "rognage_independant": Booleen()},
        creation=False,
        suppression=False,
    ),
}
TYPES_ECRITS = tuple(SPECS)


@dataclass
class Changement:
    """Un changement reçu, vérifié et mis en forme canonique."""

    type: str
    uuid: str
    id_changement: str
    supprime: bool
    base_revision: int
    modifie_le: datetime.datetime
    age_ms: int
    donnees: dict
    base: dict
    brut: dict = field(repr=False, default=None)


CLES_CHANGEMENT = {"type", "uuid", "id_changement", "supprime", "base_revision", "modifie_le", "age_ms", "donnees", "base"}


def valider_forme(brut):
    """Étape 1 (§6.4.3), sans la base : forme du changement, type, champs et valeurs. Lève Refus."""
    if not isinstance(brut, dict):
        raise _invalide("un changement est un objet JSON")
    inconnues = set(brut) - CLES_CHANGEMENT
    if inconnues:
        raise _invalide(f"clé « {sorted(inconnues)[0]} » inconnue")
    type_objet = brut.get("type")
    if type_objet not in SPECS:
        raise _invalide(f"le type « {type_objet} » ne s'écrit pas depuis une tablette")
    spec = SPECS[type_objet]
    identifiant = _uuid(brut.get("uuid"), "« uuid »")
    id_changement = _uuid(brut.get("id_changement"), "« id_changement »")
    supprime = brut.get("supprime", False)
    if not isinstance(supprime, bool):
        raise _invalide("« supprime » vaut vrai ou faux")
    if supprime and not spec.suppression:
        raise _invalide(f"un objet « {type_objet} » ne se supprime pas depuis une tablette")
    base_revision = brut.get("base_revision")
    if base_revision is None:
        base_revision = 0
    elif isinstance(base_revision, bool) or not isinstance(base_revision, int) or base_revision < 0:
        raise _invalide("« base_revision » doit être un nombre entier positif ou null")
    modifie_le = brut.get("modifie_le")
    if modifie_le is not None:
        try:
            modifie_le = lire_date_heure(modifie_le)
        except ValueError:
            raise _invalide("« modifie_le » n'est pas une date valable") from None
    age_ms = brut.get("age_ms")
    if age_ms is not None and (isinstance(age_ms, bool) or not isinstance(age_ms, int) or age_ms < 0):
        raise _invalide("« age_ms » doit être un nombre entier positif ou null")

    donnees_recues = brut.get("donnees") or {}
    base_recue = brut.get("base") or {}
    if not isinstance(donnees_recues, dict) or not isinstance(base_recue, dict):
        raise _invalide("« donnees » et « base » sont des objets JSON")
    valeurs, base = {}, {}
    for nom, valeur in donnees_recues.items():
        if nom not in spec.champs:
            raise _invalide(f"le champ « {nom} » ne s'écrit pas depuis une tablette")
        valeurs[nom] = spec.champs[nom].normaliser(valeur, nom)
    for nom, valeur in base_recue.items():
        if nom not in valeurs:
            raise _invalide(f"« base » donne « {nom} », qui n'est pas dans « donnees »")
        if nom == "pages":
            if not isinstance(valeur, dict):
                raise _invalide("« base » : « pages » doit donner des réglages par numéro de page")
            base[nom] = {
                index: _normaliser_page(reglages, f"base de la page {index}")
                for index, reglages in valeur.items()
                if index in valeurs["pages"]
            }
        else:
            base[nom] = spec.champs[nom].normaliser(valeur, nom)
    return Changement(
        type=type_objet,
        uuid=identifiant,
        id_changement=id_changement,
        supprime=supprime,
        base_revision=base_revision,
        modifie_le=modifie_le,
        age_ms=age_ms,
        donnees=valeurs,
        base=base,
        brut=brut,
    )


# ---------------------------------------------------------------------------
# Envoi (§6.4) : traitement
# ---------------------------------------------------------------------------


@dataclass
class Contexte:
    utilisateur: object
    appareil: object
    via: str
    maintenant: datetime.datetime
    horloge_envoi: datetime.datetime
    restitution: bool = False  # envoi marqué « restitution » par une tablette (§6.4.1, §6.5)
    reportees: int = 0  # corrections faites sur une feuille double coupée depuis, reportées sur ses pages

    @property
    def regard(self):
        """Ce que voit ce compte (relu : seuls un refus et la setlist d'un autre le demandent)."""
        return droits.Regard(self.utilisateur, tablette=self.appareil is not None)

    @property
    def nom_source(self):
        """Nom de l'appareil (« version de … »), ou « <compte>, site web » pour le lecteur web (setlists.nom_source)."""
        return setlists.nom_source(appareil=self.appareil, via=self.via, par=self.utilisateur)

    def date_du(self, changement):
        """
        Date d'un changement (§6.4.4), plafonnée à l'heure du serveur. Sans horloge_envoi, « modifie_le »
        est déjà une heure du NAS (date qu'il avait donnée à la tablette) : elle est prise telle quelle.
        """
        if changement.age_ms is not None:
            date = self.maintenant - datetime.timedelta(milliseconds=changement.age_ms)
        elif changement.modifie_le is not None and self.horloge_envoi is not None:
            date = changement.modifie_le + (self.maintenant - self.horloge_envoi)
        elif changement.modifie_le is not None:
            date = changement.modifie_le
        else:
            date = self.maintenant
        return min(date, self.maintenant)


@dataclass
class Issue:
    """Ce qu'est devenu un changement (avant sérialisation de la réponse)."""

    statut: str
    ligne: object = None
    message: str = ""
    ecrit: bool = False  # une écriture a eu lieu (nouvelle révision)
    contenu: bool = False  # le contenu ou l'état « supprimé » a changé
    cree: bool = False
    pertes: list = field(default_factory=list)  # ce que des comptes ne voient plus dans d'autres setlists à venir
    remplacee: dict = None  # la version de la sauvegarde, remplacée par celle qu'une tablette rend après une restauration


def _message_contrat(code):
    """Le message (ce qui s'est passé) d'un code de contrats/erreurs.json."""
    if not hasattr(_message_contrat, "messages"):
        try:
            with open(settings.PARTITIONS_CONTRATS / "erreurs.json", encoding="utf-8") as flux:
                contrat = json.load(flux)
            _message_contrat.messages = {
                erreur["code"]: erreur["message"] for erreur in contrat["reponses"] + contrat["par_changement"]
            }
        except (OSError, ValueError, KeyError):  # pragma: no cover - contrat absent
            _message_contrat.messages = {}
    return _message_contrat.messages.get(code, "Cette modification n'a pas été acceptée.")


def _resoudre_compte(profil_uuid):
    profil = Profil.objects.filter(uuid=profil_uuid).select_related("utilisateur").first()
    return profil.utilisateur if profil is not None else None


def _resoudre(changement, spec, ctx, *, restitution=False):
    """
    Remplace chaque référence reçue par l'objet désigné (dans la transaction). Lève Refus :
    « proprietaire » si la personne n'est pas celle du jeton (sauf restitution : un autre compte de son
    cercle est accepté, sa tablette n'a jamais rien reçu des autres), « parent_efface » si un parent a été effacé (purgé) ; une référence
    « souple » absente devient None.
    """
    resolus = {}
    for nom, valeur in changement.donnees.items():
        sorte = spec.champs[nom]
        if valeur is None or not isinstance(sorte, (Ref, Compte)):
            continue
        if isinstance(sorte, Compte):
            compte = _resoudre_compte(valeur)
            if nom == spec.proprietaire:
                permis = compte is not None and (compte.pk == ctx.utilisateur.pk or restitution and compte.pk in ctx.regard.cercle)
                if not permis:
                    raise Refus("proprietaire", "cet élément appartient à un autre compte")
            elif compte is None and not sorte.souple:
                raise _invalide(f"« {nom} » : compte inconnu")
            resolus[nom] = compte
        else:
            objet = sorte.modele.objects.filter(uuid=valeur).first()
            if objet is None and not sorte.souple:
                raise Refus("parent_efface")  # le message du contrat dit tout ; le détail garde le changement
            resolus[nom] = objet
    return resolus


def _valeur_modele(nom, valeur, resolus, sorte):
    """La valeur à écrire dans le champ du modèle pour une valeur canonique reçue."""
    if valeur is None:
        return None
    if isinstance(sorte, (Ref, Compte)):
        return resolus.get(nom)
    if isinstance(sorte, DateHeure):
        return lire_date_heure(valeur)
    if isinstance(sorte, Jour):
        return datetime.date.fromisoformat(valeur)
    if isinstance(sorte, Heure):
        return datetime.time.fromisoformat(valeur)
    return copy.deepcopy(valeur)


# --- Unités de fusion : un champ, ou une page pour « pages » (§6.4.3, étape 6) ---


@dataclass
class Unite:
    nom: str  # « titre », « pages/2 »...
    champ: str
    recu: object
    a_base: bool
    base: object
    serveur: object
    index: int = None


def _page_serveur(ligne, index):
    pages = ligne.pages or []
    page = pages[index] if index < len(pages) else PAGE_VIERGE
    return {**PAGE_VIERGE, **page}


def _unites(changement, ligne, serveur):
    """Découpe les valeurs reçues en unités de fusion, avec base et valeur serveur."""
    unites = []
    for nom, valeur in changement.donnees.items():
        if nom == "pages":
            nb_pages = ligne.fichier.nb_pages
            for index_texte, reglages in valeur.items():
                index = int(index_texte)
                if index >= nb_pages:
                    raise _invalide(f"la page {index} n'existe pas (la partie en a {nb_pages})")
                page = _page_serveur(ligne, index)
                base_page = changement.base.get("pages", {}).get(index_texte)
                a_base = base_page is not None and all(cle in base_page for cle in reglages)
                unites.append(
                    Unite(
                        nom=f"pages/{index}",
                        champ="pages",
                        recu=reglages,
                        a_base=a_base,
                        base={cle: base_page[cle] for cle in reglages} if a_base else None,
                        serveur={cle: page[cle] for cle in reglages},
                        index=index,
                    )
                )
        else:
            if nom == "ordre_lecture" and valeur is not None:
                nb_pages = ligne.fichier.nb_pages
                if any(index >= nb_pages for index in valeur):
                    raise _invalide(f"« ordre_lecture » cite une page au-delà de la dernière ({nb_pages})")
            unites.append(
                Unite(
                    nom=nom,
                    champ=nom,
                    recu=valeur,
                    a_base=nom in changement.base,
                    base=changement.base.get(nom),
                    serveur=serveur.get(nom),
                )
            )
    return unites


def _appliquer_unite(ligne, unite, spec, resolus):
    if unite.champ == "pages":
        pages = copy.deepcopy(ligne.pages or [])
        while len(pages) <= unite.index:
            pages.append(dict(PAGE_VIERGE))
        pages[unite.index] = {**PAGE_VIERGE, **pages[unite.index], **unite.recu}
        ligne.pages = pages
        return
    sorte = spec.champs[unite.champ]
    attribut = unite.champ
    setattr(ligne, attribut, _valeur_modele(unite.champ, unite.recu, resolus, sorte))


def _verifier_choix(ligne_ou_valeurs, resolus):
    """Un choix de partie désigne une partie de la même œuvre (ou aucune : tacet)."""
    partie = resolus.get("partie", getattr(ligne_ou_valeurs, "partie", None))
    oeuvre = resolus.get("oeuvre", getattr(ligne_ou_valeurs, "oeuvre", None))
    if partie is not None and oeuvre is not None and partie.oeuvre_id != oeuvre.pk:
        raise _invalide("la partie choisie n'appartient pas à cette œuvre")


def _ranger_si_parent_a_la_corbeille(ligne, ctx):
    """Un objet actif dont un parent est à la corbeille rejoint le lot de ce parent (§6.4.3)."""
    if ligne.supprime:
        return
    parent = corbeille.parent_a_la_corbeille(ligne)
    if parent is not None:
        corbeille.mettre_dans_le_lot(ligne, parent.lot_suppression or uuidlib.uuid4(), quand=ctx.maintenant)


# --- Création (uuid inconnu, §6.4.3 étape 3) ---


def _restitution(changement, ctx):
    """
    Restitution après une restauration de la base (§6.4.1, exception ; §6.5 ; §12.3 règle 8 c) : un
    envoi d'une tablette marqué « restitution », d'un type restituable, et une création entière (ni
    suppression ni modification). L'appelant ne l'utilise que pour un uuid inconnu du NAS (pas même
    une pierre tombale) : tout uuid connu garde la règle du propriétaire.
    """
    return (
        ctx.restitution
        and ctx.appareil is not None
        and changement.type in TYPES_RESTITUABLES
        and not changement.supprime
        and not changement.base_revision
        and not changement.base
    )


def _creer(changement, spec, ctx, date):
    if changement.supprime:
        return Issue(STATUT_APPLIQUE)  # suppression d'un objet inconnu : rien n'est créé
    if not spec.creation:
        raise Refus("objet_efface")
    restitution = _restitution(changement, ctx)
    if changement.base_revision or changement.base:
        if ctx.restitution and changement.type in TYPES_RESTITUABLES:
            raise Refus("proprietaire", "cet élément appartient à un autre compte")
        # Modification (champs changés seulement) d'un objet effacé définitivement, corbeille vidée :
        # le recréer avec ces seuls champs perdrait les autres. La tablette le renvoie en entier, comme
        # une création (§6.4.3 étape 3, §12.3 règle 4), et l'uuid fourni est alors repris.
        raise Refus("objet_efface", "la tablette va le renvoyer en entier")
    manquants = [nom for nom in spec.obligatoires if nom not in changement.donnees]
    if manquants:
        raise _invalide(f"création incomplète : « {manquants[0]} » manque")
    resolus = _resoudre(changement, spec, ctx, restitution=restitution)
    if spec.uuid_deterministe is not None:
        attendu = spec.uuid_deterministe(changement.donnees)
        if str(attendu) != changement.uuid:
            raise _invalide("l'uuid ne correspond pas à ses références (§4.0.4)")
    modele = MODELES_PAR_TYPE[changement.type]
    ligne = modele(uuid=changement.uuid)
    for nom, valeur in changement.donnees.items():
        setattr(ligne, nom, _valeur_modele(nom, valeur, resolus, spec.champs[nom]))
    if changement.type == "choix_partie":
        _verifier_choix(ligne, resolus)
    if changement.type == "setlist":
        _donner_un_proprietaire(ligne, ctx)
    _ranger_si_parent_a_la_corbeille(ligne, ctx)
    ligne.dernier_changement = changement.id_changement
    rendue = restitution and spec.proprietaire and getattr(ligne, f"{spec.proprietaire}_id") != ctx.utilisateur.pk
    if rendue and changement.modifie_le is None and changement.age_ms is None:
        # Copie rendue sans date (la tablette l'avait reçue avant de garder les dates du NAS) : la dater
        # d'aujourd'hui la ferait passer pour plus récente que la correction que son auteur a peut-être
        # sur sa tablette. Sans date, elle ne gagne jamais contre lui (_plus_recent).
        ligne.save(contenu=False)
    else:
        ligne.save(contenu=date)
    if rendue:
        _tracer_restitution(ligne, changement, ctx)
    return Issue(STATUT_APPLIQUE, ligne, ecrit=True, contenu=True, cree=True)


def _donner_un_proprietaire(setlist, ctx):
    """
    Par défaut le compte du jeton. Après une restauration du NAS, la tablette d'un simple utilisateur rend aussi la
    setlist d'un autre, qu'elle avait reçue : elle reste à son auteur, mais ce compte a pu l'écrire lui-même. Notée
    déposée par lui, elle n'ouvre que ce qu'il voit, jusqu'à ce que l'auteur ou un administrateur la rende ou
    l'enregistre (§4.7). Celle qu'il ne pouvait pas avoir est à lui.
    """
    moi = ctx.utilisateur
    if setlist.proprietaire is None:
        setlist.proprietaire = moi
    if setlist.proprietaire != moi and not droits.est_administrateur(moi):
        if droits.recoit_une_setlist(moi, setlist.ensemble, setlist.proprietaire):
            setlist.deposee_par = moi
        else:
            setlist.proprietaire, setlist.deposee_par = moi, None
    elif setlist.deposee_par == setlist.proprietaire:
        setlist.deposee_par = None


NOMS_RESTITUES = {
    "annotation": "Annotation de « {compte} » restituée",
    "favori": "Favori de « {compte} » restitué",
    "choix_partie": "Choix de partie de « {compte} » restitué",
    "lecture": "Position de lecture de « {compte} » restituée",
    "morceau_archive": "Morceau archivé de « {compte} » restitué",
}


def _tracer_restitution(ligne, changement, ctx):
    """Chaque objet rendu au NAS pour un autre compte a sa ligne « creer » dans l'historique (§6.5)."""
    proprietaire = getattr(ligne, SPECS[changement.type].proprietaire)
    historique.tracer(
        "creer",
        ligne,
        par=ctx.utilisateur,
        via=ctx.via,
        appareil=ctx.appareil,
        resume=(
            NOMS_RESTITUES[changement.type].format(compte=setlists.nom_du_compte(proprietaire))
            + f" par « {ctx.appareil.nom} » après une restauration de la base."
        ),
        details={
            "restitution": True,
            "restituee_par": ctx.appareil.nom,
            "proprietaire": str(proprietaire.profil.uuid),
            "id_changement": changement.id_changement,
        },
    )


# --- Modification d'une ligne connue (§6.4.3 étapes 4 à 7) ---


def _etat_serveur(ligne):
    if not ligne.supprime:
        return "actif"
    return "directe" if ligne.suppression_directe else "cascade"


def _plus_recent(date, ligne):
    """La date du changement est-elle strictement plus récente que le contenu du serveur ?"""
    return ligne.modifie_le_contenu is None or date > ligne.modifie_le_contenu


def _modifier(ligne, changement, spec, ctx, date):
    a_un_autre = changement.type == "setlist" and not droits.peut_modifier_setlist(ctx.utilisateur, ligne)
    confirmee = titre_retrouve = False
    if changement.type == "setlist":  # une setlist ne change jamais de propriétaire depuis une tablette (§4.7)
        # Rendue ou modifiée par son auteur ou un administrateur : confirmée, sauf si sa copie dit elle-même qu'un
        # autre l'a déposée (jamais confirmée avant une seconde restauration).
        jamais_confirmee = changement.donnees.get("deposee_par") is not None
        confirmee = ligne.deposee_par_id is not None and not (a_un_autre or jamais_confirmee or changement.supprime)
        for valeurs in (changement.donnees, changement.base):
            valeurs.pop("proprietaire", None)
            valeurs.pop("deposee_par", None)
        titre_retrouve = _reprendre_les_titres(changement, ligne, ctx, a_un_autre)
    serveur = donnees(ligne)
    # Auteur de la version actuelle d'une setlist, lu AVANT toute écriture et toute trace de ce
    # changement (sa propre ligne « restaurer » ne doit pas lui donner le nom de la tablette).
    auteur_serveur = setlists.auteur_version(ligne) if changement.type == "setlist" else None
    for nom in spec.identite:
        if nom in changement.donnees and changement.donnees[nom] != serveur[nom]:
            if nom == spec.proprietaire:
                raise Refus("proprietaire", "cet élément appartient à un autre compte")
            raise _invalide(f"« {nom} » ne change pas après la création")
    resolus = _resoudre(changement, spec, ctx)
    unites = _unites(changement, ligne, serveur)
    etat = _etat_serveur(ligne)

    # Étape 4 : rien de neuf (une suppression reçue n'égale qu'une suppression directe).
    meme_etat = changement.supprime == ligne.supprime and (not changement.supprime or etat == "directe")
    if meme_etat and all(unite.recu == unite.serveur for unite in unites):
        if not (confirmee or titre_retrouve):
            return Issue(STATUT_APPLIQUE, ligne)
        # Révision neuve : elle-même, et ce qu'elle ouvre de nouveau (signaux.py), repartent vers les tablettes.
        ligne.dernier_changement = changement.id_changement
        if confirmee:
            ligne.deposee_par = None
            _tracer_la_confirmation(ligne, ctx)
        ligne.save(contenu=False)
        return Issue(STATUT_APPLIQUE, ligne, ecrit=True)

    if a_un_autre and _rendue_apres_une_restauration(ligne, changement, unites, resolus, spec, ctx, date):
        for unite in unites:
            _appliquer_unite(ligne, unite, spec, resolus)
        ligne.deposee_par, ligne.dernier_changement = ctx.utilisateur, changement.id_changement
        ligne.save(contenu=date)
        return Issue(STATUT_APPLIQUE, ligne, ecrit=True, contenu=True, remplacee=serveur)
    if a_un_autre:
        return _setlist_d_un_autre(ligne, changement, unites, resolus, spec, ctx, date, serveur)

    # Étape 5 : personne n'a modifié l'objet depuis la version de base de la tablette.
    conflit = ligne.revision > changement.base_revision
    type_objet = changement.type

    # Que devient l'état « supprimé » ?
    suppression_refusee = False
    perte_totale = False  # annotation effacée : la modification reçue n'est pas gardée
    nouvel_etat = etat
    restauree = False
    serveur_perdant = False  # la suppression reçue l'emporte sur une modification du serveur
    if changement.supprime:
        if etat == "actif":
            if not conflit or type_objet in ("annotation", "favori", "morceau_archive"):
                nouvel_etat = "directe"
                serveur_perdant = conflit and type_objet == "annotation"
            elif type_objet == "setlist":
                suppression_refusee = True
            elif _plus_recent(date, ligne):  # choix de partie, lecture : la plus récente gagne
                nouvel_etat = "directe"
                serveur_perdant = True
            else:
                suppression_refusee = True
        elif etat == "cascade":
            nouvel_etat = "directe"  # la personne l'a effacé : la restauration du parent ne le rendra pas
    elif etat == "directe":
        if type_objet == "partie":
            # Une tablette ou le lecteur web ne règle que les pages d'une partie (§6.4.1) : jamais il ne
            # la sort de la corbeille. La sortir seule laisserait ses annotations, choix et lectures
            # dans un lot dont la tête n'est plus à la corbeille : introuvables et jamais restaurables.
            # La modification est fusionnée sur la ligne supprimée, comme pour une cascade ; seule
            # corbeille.restaurer() rend la partie, avec tout son lot (§4.0.5).
            pass
        elif not conflit or type_objet in ("setlist", "favori", "choix_partie", "lecture", "morceau_archive"):
            nouvel_etat = "actif"
            restauree = True
        else:  # annotation effacée pendant qu'on la modifiait : la suppression gagne
            perte_totale = True

    # Fusion des champs.
    appliquees, perdues, gagnees = [], [], []
    if not suppression_refusee and not perte_totale:
        recu_s_applique = not conflit or (
            restauree and type_objet in ("favori", "choix_partie", "lecture", "morceau_archive")
        )
        for unite in unites:
            if recu_s_applique or (unite.a_base and unite.serveur == unite.base):
                if unite.recu != unite.serveur:
                    appliquees.append(unite)
            elif unite.serveur == unite.recu:
                continue
            elif _plus_recent(date, ligne):  # conflit sur ce champ : la date la plus récente gagne
                appliquees.append(unite)
                gagnees.append(unite)
            else:  # égalité ou plus ancien : le serveur garde la sienne
                perdues.append(unite)

    est_conflit = bool(perdues) or suppression_refusee or perte_totale
    avant = {"donnees": serveur, "supprime": ligne.supprime}
    instantane = _instantane_setlist(ligne) if type_objet == "setlist" else None

    for unite in appliquees:
        _appliquer_unite(ligne, unite, spec, resolus)
    if type_objet == "choix_partie" and appliquees:
        _verifier_choix(ligne, resolus)

    if nouvel_etat != etat:
        if nouvel_etat == "directe":
            ligne.supprime = True
            ligne.supprime_le = ctx.maintenant
            ligne.lot_suppression = uuidlib.uuid4()
            ligne.suppression_directe = True
        elif nouvel_etat == "actif":
            ligne.supprime = False
            ligne.supprime_le = None
            ligne.lot_suppression = None
            ligne.suppression_directe = False
            _ranger_si_parent_a_la_corbeille(ligne, ctx)

    confirmee = confirmee and not est_conflit  # sa version a perdu : personne n'a relu celle qui reste
    if confirmee:
        ligne.deposee_par = None
    contenu_change = bool(appliquees) or nouvel_etat != etat
    ligne.dernier_changement = changement.id_changement
    avant_pertes = _avant_les_pertes(ligne, instantane) if type_objet == "setlist" and etat == "actif" else None
    if contenu_change:
        ancienne = ligne.modifie_le_contenu
        ligne.save(contenu=max(ancienne, date) if ancienne else date)
    else:
        # Rien n'a changé (le changement a perdu) : on note seulement son id, pour qu'un renvoi
        # ne refasse pas le même conflit (§6.4.3, étape 2).
        ligne.save(contenu=False)

    issue = Issue(STATUT_CONFLIT if est_conflit else STATUT_APPLIQUE, ligne, ecrit=True, contenu=contenu_change)
    if avant_pertes is not None:
        issue.pertes = avant_pertes.pertes()

    if confirmee:
        _tracer_la_confirmation(ligne, ctx)
    # Traces : le perdant est toujours noté (§6.4.3, étape 6).
    if restauree and type_objet == "setlist":
        historique.tracer(
            "restaurer",
            ligne,
            par=ctx.utilisateur,
            via=ctx.via,
            appareil=ctx.appareil,
            resume=f"Setlist « {ligne.titre} » restaurée par une modification de « {ctx.nom_source} ».",
            details={"id_changement": changement.id_changement},
        )
    copie = None
    if type_objet == "setlist" and (perdues or gagnees):
        copie = _copier_setlist_perdante(ligne, instantane, unites, resolus, spec, perdues, changement, ctx, auteur_serveur)
    if est_conflit or gagnees or serveur_perdant:
        _tracer_conflit(ligne, changement, ctx, date, avant, perdues, gagnees, suppression_refusee, perte_totale, copie)
        issue.message = _message_conflit(type_objet, perdues, suppression_refusee, perte_totale, copie)
    if not issue.message and appliquees and ligne.supprime and not changement.supprime:
        # Modification gardée sur une ligne à la corbeille (partie, ou dépendant d'un parent supprimé).
        issue.message = (
            f"{_nom_pour(ligne, ctx, majuscule=True)} est à la corbeille : la modification est gardée "
            "avec elle et reviendra si on la restaure."
        )
    return issue


# --- Setlists : la version perdante devient une nouvelle setlist (§6.4.3, étape 6) ---

ATTRIBUTS_SETLIST = setlists.ATTRIBUTS


def _instantane_setlist(ligne):
    return setlists.instantane_setlist(ligne)


def _copier_setlist_perdante(ligne, instantane, unites, resolus, spec, perdues, changement, ctx, auteur_serveur):
    """
    Recrée la version perdante complète sous un nouvel uuid : « <titre> (version de <source>) »,
    même formation, même date. Si la tablette a perdu, c'est sa version (version de base du serveur +
    tous les champs reçus) ; si le serveur a perdu, c'est la version qu'il avait avant, et la source
    est son auteur (setlists.auteur_version, lu avant les traces de ce changement).
    """
    version = dict(instantane)
    if perdues:
        for unite in unites:
            version[unite.champ] = _valeur_modele(unite.champ, unite.recu, resolus, spec.champs[unite.champ])
        source = ctx.nom_source
    else:
        source = auteur_serveur or setlists.nom_source()
    deja = Historique.objects.filter(
        action="conflit", objet_uuid=ligne.uuid, details__id_changement=changement.id_changement
    ).first()
    if deja is not None and deja.details.get("copie"):
        return Setlist.objects.filter(uuid=deja.details["copie"]).first()  # renvoi : pas de seconde copie
    return setlists.garder_version(
        version,
        source=source,
        origine=ligne,
        nom_origine=_nom_pour(ligne, ctx),
        par=ctx.utilisateur,
        via=ctx.via,
        appareil=ctx.appareil,
        details={"id_changement": changement.id_changement},
    )


def _reprendre_les_titres(changement, ligne, ctx, a_un_autre):
    """
    « Pas dans vos groupes », ce qu'une tablette a reçu à la place du titre d'une partition cachée (serialiser_pour),
    n'est jamais une saisie : le titre du NAS y revient avant de comparer, quel que soit le compte (il a pu devenir
    administrateur depuis). De même, dans la setlist d'un autre, pour un titre reçu avant d'être caché. À l'inverse, si
    c'est le NAS qui n'a que « Pas dans vos groupes » (setlist rendue par qui ne voyait pas la partition), le vrai titre y
    est remis, et la réponse est True.
    """
    def recues(elements):
        return [e for e in elements or [] if e["type"] == "fichier"]

    recus, retrouve = changement.donnees.get("elements"), False
    if not a_un_autre:
        connus = {e["import"]: e["titre"] for e in recues(recus) if e.get("titre") not in (None, droits.TITRE_CACHEE)}
        ligne.elements = copy.deepcopy(ligne.elements)
        for element in recues(ligne.elements):
            if element.get("titre") == droits.TITRE_CACHEE and element["import"] in connus:
                element["titre"], retrouve = connus[element["import"]], True
    masque = {"titre": droits.TITRE_CACHEE}
    du_nas = {e["import"]: {"titre": e["titre"]} if "titre" in e else {} for e in recues(ligne.elements)}
    for elements in (recus, changement.base.get("elements")):
        lisibles = ctx.regard.elements_lisibles(elements) if a_un_autre else elements
        for element, lisible in zip(recues(elements), recues(lisibles)):
            if lisible.get("titre") == droits.TITRE_CACHEE or (a_un_autre and du_nas.get(element["import"]) == masque):
                element.pop("titre", None)
                element.update(du_nas.get(element["import"], masque))
    return retrouve


def _rendue_apres_une_restauration(ligne, changement, unites, resolus, spec, ctx, date):
    """
    La tablette d'un simple utilisateur rend-elle la setlist d'un autre, telle que le NAS la lui avait donnée après la
    sauvegarde restaurée (§12.3 règle 8 b) ? Ce n'est pas une modification de sa part : pas de copie à son nom, la setlist
    retrouve cette version, déposée par lui comme une setlist absente de la sauvegarde (§4.7). On la reconnaît à sa date,
    donnée par le NAS (ni « age_ms » ni « horloge_envoi »), au plus tôt celle de la version du NAS, que personne n'a relue
    ni changée depuis la restauration.
    """
    if ctx.appareil is None or changement.supprime or ligne.supprime:
        return False
    if changement.modifie_le is None or changement.age_ms is not None or ctx.horloge_envoi is not None:
        return False
    if ligne.deposee_par_id is None and ligne.revision > int(Reglage.lire(Reglage.REVISION_RESTAURATION) or 0):
        return False
    if ligne.modifie_le_contenu is not None and date < ligne.modifie_le_contenu:
        return False
    ensembles = {ligne.ensemble}
    ensembles.update(_valeur_modele(u.champ, u.recu, resolus, spec.champs[u.champ]) for u in unites if u.champ == "ensemble")
    return all(droits.recoit_une_setlist(ctx.utilisateur, ensemble, ligne.proprietaire) for ensemble in ensembles)


def _setlist_d_un_autre(ligne, changement, unites, resolus, spec, ctx, date, serveur):
    """
    Un simple utilisateur a changé ou supprimé, sur sa tablette, la setlist de quelqu'un d'autre (§4.7) : elle
    reste comme elle est (« conflit », jamais « refuse » : la tablette reprend la version du NAS), et ce qu'il
    a écrit n'est pas perdu : sa version devient une setlist à lui, « <titre> (version de <source>) ».
    """
    if changement.supprime and ligne.supprime:
        return Issue(STATUT_APPLIQUE, ligne)  # déjà à la corbeille : ce qu'il demandait
    avant = {"donnees": serveur, "supprime": ligne.supprime}
    perdues = [] if changement.supprime else [unite for unite in unites if unite.recu != unite.serveur]
    copie = None
    if perdues:
        modele = ligne
        if ligne.revision > changement.base_revision and not ctx.regard.est_visible(ligne):
            modele = Setlist()  # changée depuis qu'il ne la voit plus : sa version n'a que ce qu'il a écrit
        regard, version = ctx.regard, _instantane_setlist(modele) | {"proprietaire": ctx.utilisateur, "deposee_par": None}
        version["elements"] = regard.elements_lisibles(version["elements"])
        for unite in unites:
            if unite.champ == "elements":
                unite.recu = regard.elements_lisibles(unite.recu)
        copie = _copier_setlist_perdante(ligne, version, unites, resolus, spec, perdues, changement, ctx, None)
        message = (
            "Cette setlist est celle d'une autre personne : elle n'a pas changé. Votre version est gardée dans la "
            f"setlist « {copie.titre} », qui est à vous."
        )
    elif changement.supprime:
        message = "Cette setlist est celle d'une autre personne : elle n'a pas été supprimée."
    else:
        message = "Cette setlist est celle d'une autre personne, qui l'a mise à la corbeille."
    # La setlist n'est pas touchée, pas même sa révision : après une restauration, la tablette de l'auteur doit encore la
    # trouver telle que dans la sauvegarde (§12.3 règle 8 b). Le renvoi du même changement se lit dans la trace (_deja_trace).
    _tracer_conflit(ligne, changement, ctx, date, avant, perdues, [], changement.supprime, False, copie)
    return Issue(STATUT_CONFLIT, ligne, message=message, ecrit=True)


def _nom_pour(ligne, ctx, *, majuscule=False):
    """L'objet, nommé dans un message ou une trace que cette personne lira : sans titre si elle ne le voit pas (plus)."""
    if ctx.regard.est_visible(ligne):
        return corbeille.nom_objet(ligne, majuscule=majuscule)
    singulier, _pluriel, genre = corbeille.NOMS[ligne.TYPE_SYNCHRO]
    return f"{'U' if majuscule else 'u'}n{'e' if genre == 'f' else ''} {singulier} d'un groupe que ce compte ne voit pas"


def _tracer_conflit(ligne, changement, ctx, date, avant, perdues, gagnees, suppression_refusee, perte_totale, copie):
    nom = _nom_pour(ligne, ctx)
    if perdues or suppression_refusee or perte_totale:
        gagnant = "serveur"
        phrase = f"la version du NAS a été gardée ; celle de « {ctx.nom_source} » est notée dans le détail"
    else:
        gagnant = "recu"
        phrase = f"la version de « {ctx.nom_source} », plus récente, a été gardée ; celle du NAS est notée dans le détail"
    if copie is not None:
        phrase += f" et dans la setlist « {copie.titre} »"
    historique.tracer(
        "conflit",
        ligne,
        par=ctx.utilisateur,
        via=ctx.via,
        appareil=ctx.appareil,
        resume=f"Conflit de synchronisation sur {nom} : {phrase}.",
        details={
            "id_changement": changement.id_changement,
            "gagnant": gagnant,
            "champs_perdus": [unite.nom for unite in perdues],
            "champs_gagnes": [unite.nom for unite in gagnees],
            "suppression_refusee": suppression_refusee,
            "modification_effacee": perte_totale,
            "serveur": avant,
            "recu": {
                "supprime": changement.supprime,
                "donnees": changement.donnees,
                "base": changement.base,
                "base_revision": changement.base_revision,
                "date": texte_date_heure(date),
            },
            "copie": str(copie.uuid) if copie is not None else None,
        },
    )


def _message_conflit(type_objet, perdues, suppression_refusee, perte_totale, copie):
    if perte_totale:
        if type_objet == "annotation":
            return "Cette annotation avait été effacée entre-temps : la modification n'a pas été gardée."
        return "Cet élément avait été supprimé entre-temps : la modification n'a pas été gardée."
    if suppression_refusee:
        return "Cet élément a été modifié ailleurs entre-temps : il n'a pas été supprimé."
    if copie is not None and perdues:
        return f"Une version plus récente était déjà sur le NAS ; la vôtre est gardée dans la setlist « {copie.titre} »."
    if copie is not None:
        return f"Votre version a été gardée ; l'autre est gardée dans la setlist « {copie.titre} »."
    if perdues:
        return "Une version plus récente était déjà sur le NAS : elle a été gardée."
    return ""


# --- Un changement ---


def _traiter(brut, ctx, bilan):
    uuid_recu = brut.get("uuid") if isinstance(brut, dict) else None
    id_recu = brut.get("id_changement") if isinstance(brut, dict) else None
    try:
        changement = valider_forme(brut)
    except Refus as refus:
        return _refuser(refus, uuid_recu, id_recu, None, brut, ctx, bilan)

    modele = MODELES_PAR_TYPE[changement.type]
    spec = SPECS[changement.type]
    date = ctx.date_du(changement)
    detail = None
    try:
        with transaction.atomic():
            ligne = modele.objects.filter(uuid=changement.uuid).first()
            # Le propriétaire se vérifie sur la ligne existante (§6.4.1), avant tout le reste. Seul le renvoi
            # identique d'une restitution déjà appliquée (même id_changement, réponse perdue) y échappe.
            renvoi_restitution = (
                ligne is not None and _restitution(changement, ctx)
                and str(ligne.dernier_changement) == changement.id_changement
            )
            if ligne is not None and spec.proprietaire and not renvoi_restitution:
                if getattr(ligne, f"{spec.proprietaire}_id") != ctx.utilisateur.pk:
                    raise Refus("proprietaire", "cet élément appartient à un autre compte")
            if ligne is None:
                issue = _creer(changement, spec, ctx, date)
            elif ligne.dernier_changement is not None and str(ligne.dernier_changement) == changement.id_changement:
                issue = Issue(STATUT_APPLIQUE, ligne)  # étape 2 : renvoi d'un changement déjà appliqué
            elif changement.type == "setlist" and _deja_trace(ligne, changement):
                issue = Issue(STATUT_APPLIQUE, ligne)  # renvoi après un autre changement : déjà fait
            else:
                issue = _modifier(ligne, changement, spec, ctx, date)
            if issue.contenu and changement.type == "setlist" and issue.ligne is not None:
                _tracer_setlist(issue, changement, ctx)
            if issue.contenu and changement.type == "annotation" and ctx.appareil is not None:
                _reporter_sur_les_pages_coupees(issue.ligne, changement, ctx)
    except Refus as refus:
        return _refuser(refus, changement.uuid, changement.id_changement, modele, brut, ctx, bilan)
    except Exception:  # une erreur sur un changement ne bloque jamais les autres (§6.4.3)
        detail = secrets.token_hex(2).upper()
        journal.exception("Changement %s refusé : erreur serveur (détail n° %s)", changement.uuid, detail)
        refus = Refus("erreur_serveur", f"détail n° {detail}")
        return _refuser(refus, changement.uuid, changement.id_changement, modele, brut, ctx, bilan, tracer=False)

    resultat = {"uuid": changement.uuid, "id_changement": changement.id_changement, "statut": issue.statut}
    ligne = relire(modele, uuid=changement.uuid)
    if ligne is not None:
        resultat["revision"] = ligne.revision
    resultat["message"] = issue.message
    if ligne is not None:
        a_un_autre = changement.type == "setlist" and not droits.peut_modifier_setlist(ctx.regard, ligne)
        resultat["objet"] = _version_du_nas(ligne, ctx) if a_un_autre else serialiser(ligne)
    if issue.ecrit:
        bilan.setdefault(changement.type, 0)
        bilan[changement.type] += 1
    if issue.statut == STATUT_CONFLIT:
        bilan["_conflits"] = bilan.get("_conflits", 0) + 1
    return resultat


def _version_du_nas(ligne, ctx):
    """
    La version du NAS jointe à un changement qui n'a pas été pris : une pierre tombale nue si ce compte ne voit pas
    (ou plus) l'objet. Un changement ACCEPTÉ rend toujours l'objet entier, même caché depuis : une tablette retouchée
    pendant l'aller-retour repart de cette réponse, et un objet vide lui ferait perdre les autres champs.
    """
    regard = ctx.regard
    return serialiser_pour(regard, ligne) if regard.est_visible(ligne) else nue(ligne)


def _deja_trace(ligne, changement):
    """Ce changement de setlist a-t-il déjà été appliqué (trace dans l'historique) ?"""
    return Historique.objects.filter(objet_uuid=ligne.uuid, details__id_changement=changement.id_changement).exists()


def _tracer_setlist(issue, changement, ctx):
    """Chaque écriture d'une setlist par une tablette a sa ligne d'historique (avec son id)."""
    ligne, suite = issue.ligne, ""
    if ligne.deposee_par_id is not None and (issue.cree or issue.remplacee is not None):
        action = "creer" if issue.cree else "modifier"
        quoi = f"de {setlists.nom_du_compte(ligne.proprietaire)} rendue au NAS"
        suite = setlists.CE_QU_OUVRE_UNE_DEPOSEE.format(deposant=setlists.nom_du_compte(ligne.deposee_par))
    elif issue.cree:
        action, quoi = "creer", "créée"
    elif ligne.supprime:
        action, quoi = "corbeille", "mise à la corbeille"
    else:
        action, quoi = "modifier", "modifiée"
    historique.tracer(
        action,
        ligne,
        par=ctx.utilisateur,
        via=ctx.via,
        appareil=ctx.appareil,
        resume=f"Setlist « {ligne.titre} » {quoi} depuis « {ctx.nom_source} ».{suite}",
        details={
            "id_changement": changement.id_changement,
            "champs": sorted(changement.donnees),
            **({"avant": issue.remplacee} if issue.remplacee is not None else {}),
        },
    )
    if issue.pertes:
        _tracer_les_pertes(issue, ctx)


def _avant_les_pertes(ligne, instantane):
    """
    À lire avant d'enregistrer une setlist changée (« instantane » : ce qu'elle était) : elle montrait peut-être un
    morceau d'une AUTRE setlist à venir (§4.7). Une tablette ne peut rien demander, l'historique le dira.
    """
    meme_formation = not ligne.supprime and ligne.ensemble == instantane["ensemble"]
    quittent = pertes.qui_quittent(instantane["elements"], ligne.elements if meme_formation else ())
    return pertes.Avant(None, quittent, ligne)


def _tracer_les_pertes(issue, ctx):
    """Une ligne à part, sans compte : elle nomme des morceaux et des personnes, seul un administrateur la lit (§4.7)."""
    ligne = issue.ligne
    quoi = "mise à la corbeille" if ligne.supprime else "modifiée"
    ailleurs = "d'une autre setlist" if len(issue.pertes) == 1 else f"de {len(issue.pertes)} autres setlists"
    historique.tracer(
        "perte",
        ligne,
        par=None,
        via=ctx.via,
        appareil=ctx.appareil,
        resume=f"La setlist « {ligne.titre} », {quoi} depuis « {ctx.nom_source} », montrait des morceaux {ailleurs} à "
        f"venir. {pertes.pour_l_historique(issue.pertes)} Pour rendre ce qui manque, mettez-le au répertoire de la "
        "formation concernée.",
        details={"setlists_a_venir": [pertes.en_clair(perte) for perte in issue.pertes]},
    )


def _tracer_la_confirmation(ligne, ctx):
    setlists.tracer_la_confirmation(ligne, par=ctx.utilisateur, via=ctx.via, appareil=ctx.appareil)


def _refuser(refus, uuid_recu, id_recu, modele, brut, ctx, bilan, tracer=True):
    message = _message_contrat(refus.code)
    if refus.precision:
        message = f"{message} ({refus.precision})"
    resultat = {
        "uuid": uuid_recu if isinstance(uuid_recu, str) else None,
        "id_changement": id_recu if isinstance(id_recu, str) else None,
        "statut": STATUT_REFUSE,
        "erreur": refus.code,
        "message": message,
    }
    if modele is None and isinstance(brut, dict) and isinstance(brut.get("type"), str):
        modele = MODELES_PAR_TYPE.get(brut["type"])  # refus de forme : le type reçu, s'il existe
    try:
        uuid_lisible = resultat["uuid"] is not None and bool(uuidlib.UUID(resultat["uuid"]))
    except ValueError:
        uuid_lisible = False
    if not uuid_lisible:
        modele = None  # uuid illisible : aucune ligne à renvoyer ni à désigner dans l'historique
    ligne = None
    if modele is not None:
        # La réponse contient toujours la version serveur, quand elle existe (§6.4.3).
        ligne = relire(modele, uuid=resultat["uuid"])
    if ligne is not None:
        resultat["revision"] = ligne.revision
        resultat["objet"] = _version_du_nas(ligne, ctx)
    bilan["_refus"] = bilan.get("_refus", 0) + 1
    if tracer:
        # Les données refusées sont gardées dans l'historique (parent effacé : §6.4.3, étape 3).
        objet = modele(uuid=resultat["uuid"]) if modele is not None and resultat["uuid"] else None
        historique.tracer(
            "rejet",
            objet,
            par=ctx.utilisateur,
            via=ctx.via,
            appareil=ctx.appareil,
            resume=f"Modification venue de « {ctx.nom_source} » refusée : {message}",
            details={"erreur": refus.code, "changement": brut if isinstance(brut, dict) else repr(brut)[:2000]},
        )
    return resultat


def _lire_horloge(horloge_envoi):
    if horloge_envoi is None:
        return None
    if isinstance(horloge_envoi, datetime.datetime):
        return horloge_envoi if horloge_envoi.tzinfo else None
    try:
        return lire_date_heure(horloge_envoi)
    except ValueError:
        return None


def appliquer_changements(changements, *, utilisateur, appareil, via, horloge_envoi, restitution=False):
    """
    Applique les changements envoyés par une tablette (via="tablette", appareil = l'Appareil du
    jeton) ou par le lecteur web (via="web", appareil=None), dans l'ordre, une transaction par
    changement (§6.4.3), et renvoie {"resultats": [...]} au format de la réponse de POST /api/v1/synchro.

    restitution : l'envoi porte la marque « restitution » (§6.4, corps de la requête) : une tablette
    rend au NAS, après une restauration de la base, des objets d'un autre compte dont elle a gardé la
    seule copie. Seule exception à la règle du propriétaire (§6.4.1) : création d'une annotation, d'un
    favori, d'un choix de partie, d'une lecture ou d'un morceau archivé d'un autre compte existant, pour un uuid inconnu du
    NAS, tracée « creer » dans l'historique. Ignorée sans appareil (lecteur web).

    horloge_envoi : l'heure de la tablette au moment de l'envoi (texte ISO ou datetime), qui sert à
    dater les changements sans « age_ms » et à mesurer le décalage d'horloge de l'appareil (§6.4.4).
    Lève RequeteTropGrosse au-delà de 200 changements, ValueError si « changements » n'est pas une liste.
    """
    if not isinstance(changements, list):
        raise ValueError("« changements » doit être une liste.")
    if len(changements) > NOMBRE_MAX_CHANGEMENTS:
        raise RequeteTropGrosse(f"Au plus {NOMBRE_MAX_CHANGEMENTS} changements par envoi.")
    if utilisateur is None or not getattr(utilisateur, "pk", None):
        raise ValueError("Un envoi est toujours fait au nom d'un compte.")
    if via not in historique.VIAS:
        raise ValueError(f"via inconnu : « {via} ».")
    maintenant = timezone.now()
    horloge = _lire_horloge(horloge_envoi)
    if appareil is not None and horloge is not None:
        decalage = round((maintenant - horloge).total_seconds())
        if appareil.decalage_horloge_s != decalage:
            appareil.decalage_horloge_s = decalage
            appareil.save(update_fields=["decalage_horloge_s"])
    contexte = Contexte(utilisateur, appareil, via, maintenant, horloge, restitution=bool(restitution) and appareil is not None)
    bilan = {}
    resultats = [_traiter(brut, contexte, bilan) for brut in changements]
    _tracer_bilan(contexte, bilan)
    return {"resultats": resultats}


def _reporter_sur_les_pages_coupees(ligne, changement, ctx):
    """
    Une tablette restée hors ligne écrit, corrige ou efface une annotation sur une feuille double, coupée en deux
    depuis (§4.1, §5.6.8). Le musicien ne voit plus que les pages coupées :
    - pas encore recopiée : le worker la recopie (tâche « couper_pages_doubles ») ;
    - déjà recopiée, et personne n'a touché à la copie : la copie suit (corrigée, effacée, rendue) ;
    - copie corrigée ou effacée par quelqu'un entre-temps : elle reste comme elle est, et l'historique garde
      l'autre. Rien ne se perd : l'ancienne version a la correction.
    Dans la transaction du changement : les deux sont écrits, ou aucun. Une correction faite sur le site, où l'on ouvre
    une ancienne version exprès, ne concerne qu'elle.
    """
    partie = ligne.partie
    nouvelle = partie.remplacee_par
    if nouvelle is None or not transposition.est_coupee(nouvelle.pages) or transposition.est_coupee(partie.pages):
        return
    if nouvelle.pk < partie.pk:
        return  # une version coupée plus ancienne, remise en premier : pas la découpe de ces feuilles
    placee = transposition.transposer_annotation(ligne.type, ligne.page, ligne.donnees, nouvelle.pages)
    # Effacée (pas seulement partie à la corbeille avec l'ancienne version), ou déplacée sur une moitié non montrée.
    efface = ligne.suppression_directe or placee is None
    copie = Annotation.objects.filter(uuid=identifiants.uuid_annotation_coupee(nouvelle.uuid, ligne.uuid)).first()
    if copie is None:
        if not efface and not ligne.supprime:
            _planifier_la_recopie(partie, ctx)
        return
    voulu = {} if efface else {"page": placee[0], "type": ligne.type, "donnees": placee[1]}
    if efface == copie.suppression_directe and all(getattr(copie, nom) == valeur for nom, valeur in voulu.items()):
        return
    if not identifiants.copie_intacte(copie):
        _tracer_correction_gardee_a_part(copie, partie, voulu, changement, ctx)
        return
    date = texte_date_heure(ligne.modifie_le_contenu or ctx.maintenant)
    suivi = {
        "type": "annotation", "uuid": str(copie.uuid), "id_changement": str(identifiants.changement_du_nas(efface)),
        "supprime": efface, "base_revision": copie.revision, "modifie_le": date, "donnees": voulu,
    }  # fmt: skip
    fait = appliquer_changements([suivi], utilisateur=copie.utilisateur, appareil=None, via="systeme", horloge_envoi=None)
    if fait["resultats"][0]["statut"] == STATUT_APPLIQUE:
        ctx.reportees += 1


def _planifier_la_recopie(partie, ctx):
    parametres = {
        "oeuvre": str(partie.oeuvre.uuid), "parties": [str(partie.uuid)], "par": ctx.utilisateur.pk, "via": "systeme",
    }  # fmt: skip
    if not Tache.objects.filter(type="couper_pages_doubles", etat=Tache.Etat.ATTENTE, parametres=parametres).exists():
        taches.planifier("couper_pages_doubles", parametres)


def _tracer_correction_gardee_a_part(copie, partie, voulu, changement, ctx):
    historique.tracer(
        "conflit",
        copie,
        par=ctx.utilisateur,
        via=ctx.via,
        appareil=ctx.appareil,
        resume=(
            f"Annotation de « {partie} » changée à deux endroits : celle des pages coupées en deux a été gardée ; "
            f"celle de « {ctx.nom_source} », faite sur la feuille entière, reste dans « Anciennes versions »."
        ),
        details={
            "id_changement": changement.id_changement,
            "gagnant": "serveur",
            "annotation_de_la_feuille": changement.uuid,
            "serveur": {"supprime": copie.supprime, "donnees": donnees(copie)},
            "recu": {"supprime": not voulu, "donnees": voulu},
        },
    )


def _tracer_bilan(ctx, bilan):
    """Une ligne d'historique par envoi qui a écrit quelque chose (le détail des conflits est à part)."""
    ecrits = {cle: nombre for cle, nombre in bilan.items() if not cle.startswith("_")}
    if not bilan.get("_conflits") and not bilan.get("_refus") and (not ecrits or ctx.via == "systeme"):
        return  # copies faites par le worker : celui qui les demande l'écrit dans l'historique
    if ctx.appareil is not None:
        resume = f"La tablette « {ctx.appareil.nom} » a envoyé {corbeille.compter(ecrits) or 'des changements'}"
    elif ctx.via == "systeme":
        resume = f"Le NAS a enregistré {corbeille.compter(ecrits) or 'des changements'}"
    else:
        resume = f"Le lecteur web a enregistré {corbeille.compter(ecrits) or 'des changements'}"
    remarques = []
    if bilan.get("_conflits"):
        remarques.append(f"{bilan['_conflits']} conflit{'s' if bilan['_conflits'] > 1 else ''}")
    if bilan.get("_refus"):
        remarques.append(f"{bilan['_refus']} refus")
    if ctx.reportees:
        remarques.append(f"{ctx.reportees} reportée{'s' if ctx.reportees > 1 else ''} sur les pages coupées en deux")
    if remarques:
        resume += f" ({', '.join(remarques)})"
    historique.tracer(
        "synchro",
        None,
        par=ctx.utilisateur,
        via=ctx.via,
        appareil=ctx.appareil,
        resume=resume + ".",
        details={"ecrits": ecrits, "conflits": bilan.get("_conflits", 0), "refus": bilan.get("_refus", 0)},
    )

