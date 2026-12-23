"""
Banc d'essai de la synchronisation : il rejoue les scénarios de contrats/synchro/*.json.

- Banc : charge l'état initial d'un scénario (comptes, appareils, objets), fixe l'heure du serveur,
  exécute les étapes (envois, tirages, corbeille, écritures web, sauvegarde et restauration de la
  base) et vérifie ce qui est attendu.
- TabletteSimulee : un modèle de référence, en Python, des règles du moteur de synchro de la tablette
  (architecture §12.3 et §6.3) : file d'envoi, accusés et rebasage, tirage qui ne touche pas aux
  lignes en attente, réinitialisation avec garde-fou, réconciliation après une restauration. Le
  noyau Kotlin rejoue les mêmes scénarios contre un vrai serveur.

Le format des scénarios est décrit dans contrats/synchro/LISEZMOI.md. Ce module ne contient pas de
test ; il sert aux autres (test_echanges_scenarios, test_echanges_tablettes...).
"""
import contextlib
import copy
import datetime
import json
import uuid as uuidlib
from dataclasses import dataclass, field
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core import serializers
from django.db import connection, transaction
from django.utils import timezone

from bibliotheque import corbeille, echanges, parties, revisions, setlists
from bibliotheque.models import (
    MODELES_PAR_TYPE,
    MODELES_SYNCHRONISABLES,
    Annotation,
    Compteur,
    Ensemble,
    Fichier,
    Historique,
    Instrument,
    Oeuvre,
    Partie,
    Profil,
    Reglage,
)
from synchro.models import Appareil

from .outils import creer_compte

DOSSIER_SCENARIOS = Path(settings.PARTITIONS_CONTRATS) / "synchro"

# Références de chaque type (§6.2) : champ -> modèle désigné, ou « compte » (uuid du Profil).
REFERENCES = {
    "pupitre": {"ensemble": Ensemble, "utilisateur": "compte", "instrument": Instrument},
    "repertoire": {"ensemble": Ensemble, "oeuvre": Oeuvre},
    "partie": {"oeuvre": Oeuvre, "instrument": Instrument, "remplacee_par": Partie},
    "choix_partie": {"utilisateur": "compte", "oeuvre": Oeuvre, "ensemble": Ensemble, "partie": Partie},
    "lecture": {"utilisateur": "compte", "partie": Partie},
    "setlist": {"ensemble": Ensemble, "proprietaire": "compte"},
    "annotation": {"utilisateur": "compte", "partie": Partie},
    "favori": {"utilisateur": "compte", "oeuvre": Oeuvre},
    "morceau_archive": {"utilisateur": "compte", "ensemble": Ensemble, "oeuvre": Oeuvre},
}

# Types qu'une tablette peut créer elle-même (§6.4.1) : les autres viennent du NAS.
TYPES_CREES_PAR_TABLETTE = ("annotation", "favori", "choix_partie", "lecture", "setlist", "morceau_archive")
TYPES_ECRITS_PAR_TABLETTE = (*TYPES_CREES_PAR_TABLETTE, "partie")

# revision_base d'une ligne dont la base n'a plus de numéro fiable (réconciliation après une restauration,
# §12.3 règle 8 b) : envoyée avec base_revision 0, le NAS fusionne champ par champ ; les champs modifiés
# depuis donnees_base partent avec leur base, les autres sans base (tranchés par la date).
REVISION_INCONNUE = 0


def lister_fichiers():
    return sorted(DOSSIER_SCENARIOS.glob("*.json"))


def charger_fichier(chemin):
    with open(chemin, encoding="utf-8") as flux:
        return json.load(flux)


def lire_date(texte):
    return echanges.lire_date_heure(texte)


def aller_retour_json(valeur):
    """Comme sur le réseau : seulement ce que JSON sait transporter."""
    return json.loads(json.dumps(valeur, ensure_ascii=False))


def sous_ensemble(attendu, obtenu):
    """
    Vrai si chaque clé de « attendu » a la même valeur dans « obtenu », récursivement : un objet attendu
    peut omettre des clés ; une liste attendue a la même longueur, élément par élément.
    """
    if isinstance(attendu, dict):
        return isinstance(obtenu, dict) and all(
            cle in obtenu and sous_ensemble(valeur, obtenu[cle]) for cle, valeur in attendu.items()
        )
    if isinstance(attendu, list):
        return (
            isinstance(obtenu, list)
            and len(attendu) == len(obtenu)
            and all(sous_ensemble(a, o) for a, o in zip(attendu, obtenu, strict=True))
        )
    return attendu == obtenu and type(attendu) is type(obtenu)


def _formater(valeur, n):
    """Remplace « {n} » dans les textes d'un modèle d'objet (séries)."""
    if isinstance(valeur, str):
        return valeur.replace("{n}", str(n)).replace("{n12}", f"{n:012d}")
    if isinstance(valeur, dict):
        return {cle: _formater(v, n) for cle, v in valeur.items()}
    if isinstance(valeur, list):
        return [_formater(v, n) for v in valeur]
    return valeur


class Horloge:
    """L'heure du serveur pendant un scénario : timezone.now() est remplacée par cette valeur."""

    def __init__(self, depart):
        self.maintenant = depart

    def avancer(self, secondes):
        self.maintenant += datetime.timedelta(seconds=secondes)

    @contextlib.contextmanager
    def active(self):
        with mock.patch.object(timezone, "now", lambda: self.maintenant):
            yield


# ---------------------------------------------------------------------------
# Tablette simulée (§12.3)
# ---------------------------------------------------------------------------


@dataclass
class LigneLocale:
    type: str
    uuid: str
    donnees: dict
    supprime: bool = False
    revision_base: int = None  # dernière version serveur connue (None : jamais acquittée ; 0 : inconnue)
    donnees_base: dict = None
    version_locale: int = 0
    version_envoyee: int = 0
    auteur: str = None  # uuid du Profil de l'auteur
    modifie_le: datetime.datetime = None  # horloge de la tablette ; du NAS si ecoule_ms est None (date_du_nas)
    ecoule_ms: int = None  # « elapsedRealtime » au moment de la modification
    boot: int = 0
    ids: dict = field(default_factory=dict)  # version locale -> id_changement

    @property
    def en_attente(self):
        return self.version_locale > self.version_envoyee

    @property
    def date_du_nas(self):
        """La version de cette ligne porte la date donnée par le NAS (modifie_le_contenu, §12.3 règle 3)."""
        return self.modifie_le is not None and self.ecoule_ms is None

    def dater_du_nas(self, objet):
        if objet.get("modifie_le_contenu") is not None:
            self.modifie_le = echanges.lire_date_heure(objet["modifie_le_contenu"])
            self.ecoule_ms = None


class TabletteSimulee:
    """
    Modèle de référence du moteur de synchro d'une tablette (§12.3, §6.3, §6.5). Les appels au
    serveur passent par les mêmes fonctions que l'API (echanges.tirer, echanges.appliquer_changements),
    avec un aller-retour JSON.
    """

    def __init__(self, banc, nom, appareil, compte, *, decalage_s=0, age_ms=True, limite=500):
        self.banc = banc
        self.nom = nom
        self.appareil = appareil
        self.compte = compte
        self.profil = str(compte.profil.uuid)
        self.decalage = datetime.timedelta(seconds=decalage_s)
        self.avec_age_ms = age_ms
        self.limite = limite
        self.lignes = {}
        self.curseur = 0
        self.epoque = None
        self.seuil = None
        self.rejets = []
        self.journal = []
        self.boot = 0
        self.debut_boot = banc.horloge.maintenant
        self.effacees_localement = set()  # uuids d'annotations effacées par la personne
        self.garde_fou = False  # le dernier tirage complet n'a rien retiré (§6.3 étape 5)
        self.revision_restauration = 0  # compteur de la sauvegarde restaurée, publié par le NAS (§6.5)

    # --- horloges de la tablette ---

    def heure(self):
        return self.banc.horloge.maintenant + self.decalage

    def ecoule_ms(self):
        return int((self.banc.horloge.maintenant - self.debut_boot).total_seconds() * 1000)

    def redemarrer(self):
        """Redémarrage : BOOT_COUNT change, elapsedRealtime repart de zéro."""
        self.boot += 1
        self.debut_boot = self.banc.horloge.maintenant

    # --- modifications locales (hors ligne) ---

    def _toucher(self, ligne):
        ligne.version_locale += 1
        ligne.modifie_le = self.heure()
        ligne.ecoule_ms = self.ecoule_ms()
        ligne.boot = self.boot

    def creer(self, type_objet, identifiant, donnees):
        ligne = LigneLocale(type=type_objet, uuid=identifiant, donnees=copy.deepcopy(donnees), auteur=self.profil)
        self._toucher(ligne)
        self.lignes[identifiant] = ligne
        return ligne

    def modifier(self, identifiant, donnees):
        ligne = self.lignes[identifiant]
        for cle, valeur in donnees.items():
            if cle == "pages" and isinstance(valeur, dict):  # {"2": {"rotation": 90}}
                pages = copy.deepcopy(ligne.donnees["pages"])
                for index, reglages in valeur.items():
                    pages[int(index)] = {**pages[int(index)], **reglages}
                ligne.donnees["pages"] = pages
            else:
                ligne.donnees[cle] = copy.deepcopy(valeur)
        self._toucher(ligne)
        return ligne

    def supprimer(self, identifiant):
        ligne = self.lignes[identifiant]
        ligne.supprime = True
        if ligne.type == "annotation":
            self.effacees_localement.add(identifiant)
        self._toucher(ligne)
        return ligne

    # --- envoi ---

    @staticmethod
    def _ecrit(type_objet, cle):
        return type_objet != "partie" or cle in echanges.SPECS["partie"].champs

    @staticmethod
    def _page(pages, index):
        return pages[index] if isinstance(pages, list) and index < len(pages) else {}

    def _meme_contenu(self, type_objet, a, b):
        """Même contenu pour tout ce qu'une tablette écrit ? (Pages : réglage par réglage.)"""
        for cle in set(a) | set(b):
            if not self._ecrit(type_objet, cle):
                continue
            x, y = a.get(cle), b.get(cle)
            if cle == "pages" and (isinstance(x, list) or isinstance(y, list)):
                for index in range(max(len(x or []), len(y or []))):
                    if any(self._page(x, index).get(k) != self._page(y, index).get(k) for k in echanges.CLES_PAGE):
                        return False
            elif x != y:
                return False
        return True

    def _diff(self, ligne):
        """
        Les champs modifiés depuis la version de base, et leurs valeurs de base (§12.3, règle 3). Base
        de révision inconnue (REVISION_INCONNUE) : les autres champs écrits partent aussi, sans base.
        """
        if ligne.revision_base is None or ligne.donnees_base is None:
            donnees = copy.deepcopy(ligne.donnees)
            if ligne.type == "partie":
                donnees = {k: v for k, v in donnees.items() if k in echanges.SPECS["partie"].champs}
            return donnees, None
        sans_base = ligne.revision_base == REVISION_INCONNUE
        donnees, base = {}, {}
        for cle, valeur in ligne.donnees.items():
            if not self._ecrit(ligne.type, cle):
                continue
            ancienne = ligne.donnees_base.get(cle)
            if cle == "pages" and isinstance(valeur, list):
                pages, pages_base = {}, {}
                for index, page in enumerate(valeur):
                    page_base = self._page(ancienne, index)
                    changes = [k for k in echanges.CLES_PAGE if page.get(k) != page_base.get(k)]
                    envoyes = echanges.CLES_PAGE if sans_base else changes
                    if envoyes:
                        pages[str(index)] = {k: page.get(k) for k in envoyes}
                    if changes:
                        pages_base[str(index)] = {k: page_base.get(k) for k in changes}
                if pages:
                    donnees["pages"] = pages
                if pages_base:
                    base["pages"] = pages_base
                continue
            if valeur == ancienne:
                if sans_base:
                    donnees[cle] = copy.deepcopy(valeur)
                continue
            donnees[cle], base[cle] = copy.deepcopy(valeur), copy.deepcopy(ancienne)
        return donnees, base

    def changement(self, ligne):
        donnees, base = self._diff(ligne)
        identifiant = ligne.ids.setdefault(ligne.version_locale, str(uuidlib.uuid4()))
        age = None
        if self.avec_age_ms and ligne.boot == self.boot and ligne.ecoule_ms is not None:
            age = self.ecoule_ms() - ligne.ecoule_ms
        changement = {
            "type": ligne.type,
            "uuid": ligne.uuid,
            "id_changement": identifiant,
            "supprime": ligne.supprime,
            "base_revision": ligne.revision_base,
            "modifie_le": echanges.texte_date_heure(ligne.modifie_le),
            "age_ms": age,
            "donnees": donnees,
        }
        if base is not None:
            changement["base"] = base
        return changement

    def file(self):
        """Les changements en attente que ce jeton peut envoyer (§12.3, règle 9)."""
        return [
            ligne
            for ligne in self.lignes.values()
            if ligne.en_attente and (ligne.type == "setlist" or ligne.auteur in (None, self.profil))
        ]

    def _lots(self):
        """
        Les lots de 200 à envoyer, avec leur « horloge_envoi ». Une ligne rejouée avec la date que le NAS lui
        avait donnée part à part, sans horloge : le NAS prend la date telle quelle (§6.4.4), au lieu de la
        décaler comme une heure de la tablette.
        """
        file, lots = self.file(), []
        for du_nas in (False, True):
            lignes = [ligne for ligne in file if ligne.date_du_nas == du_nas]
            for debut in range(0, len(lignes), echanges.NOMBRE_MAX_CHANGEMENTS):
                horloge = None if du_nas else echanges.texte_date_heure(self.heure())
                lots.append((lignes[debut : debut + echanges.NOMBRE_MAX_CHANGEMENTS], horloge))
        return lots

    def envoyer(self, *, perdre_reponse=False, pendant=None):
        """
        Envoie toute la file (par lots de 200). Avec perdre_reponse, la réponse n'arrive jamais
        (coupure) ; « pendant » est appelé entre l'arrivée au serveur et l'accusé (modification locale
        pendant l'envoi).
        """
        resultats = []
        for lot, horloge in self._lots():
            changements = [self.changement(ligne) for ligne in lot]
            envois = {
                ligne.uuid: (ligne.version_locale, copy.deepcopy(ligne.donnees_base), aller_retour_json(changement))
                for ligne, changement in zip(lot, changements)
            }
            corps = aller_retour_json({"horloge_envoi": horloge, "changements": changements})
            with self.banc.horloge.active():
                reponse = echanges.appliquer_changements(
                    corps["changements"],
                    utilisateur=self.compte,
                    appareil=self.appareil,
                    via="tablette",
                    horloge_envoi=corps["horloge_envoi"],
                )
            reponse = aller_retour_json(reponse)
            if pendant is not None:
                pendant()
            if perdre_reponse:
                continue  # coupure : la tablette ne sait pas que ses changements sont arrivés
            for resultat in reponse["resultats"]:
                self._accuser(resultat, *envois[resultat["uuid"]])
            resultats.extend(reponse["resultats"])
        return resultats

    def _accuser(self, resultat, version_envoyee, base_envoyee, changement):
        """Accusé de réception d'un changement (§12.3, règle 4)."""
        ligne = self.lignes.get(resultat["uuid"])
        if ligne is None:
            return
        if resultat["statut"] == echanges.STATUT_REFUSE:
            if resultat.get("erreur") == "erreur_serveur":
                # Panne passagère du NAS : la ligne reste en attente, même id_changement, renvoyée à la
                # prochaine synchro ; jamais dans les rejets (une réinitialisation l'effacerait).
                self.journal.append(f"erreur : {ligne.type} {ligne.uuid} gardé, renvoyé à la prochaine synchro")
                return
            if (
                resultat.get("erreur") == "objet_efface"
                and ligne.type in TYPES_CREES_PAR_TABLETTE
                and self._ecrivable(ligne)
                and ligne.revision_base is not None
            ):
                # Modification d'un objet effacé du NAS : la ligne reste en attente et repartira en
                # entier comme une création, avec un nouvel id_changement (§12.3, règle 4).
                ligne.revision_base = None
                ligne.donnees_base = None
                ligne.ids.pop(ligne.version_locale, None)
                return
            self.rejets.append(resultat)
            ligne.version_envoyee = max(ligne.version_envoyee, version_envoyee)
            return
        objet = resultat.get("objet")
        if objet is None:  # suppression d'un objet inconnu du serveur : plus rien à garder
            if ligne.version_locale == version_envoyee:
                del self.lignes[ligne.uuid]
            return
        if ligne.version_locale == version_envoyee:
            ligne.donnees = copy.deepcopy(objet["donnees"])
            ligne.supprime = objet["supprime"]
            ligne.version_envoyee = version_envoyee
            if ligne.supprime:
                del self.lignes[ligne.uuid]
                return
            ligne.dater_du_nas(objet)
        else:
            ligne.donnees = self._rebaser(ligne, objet["donnees"], base_envoyee, changement)
            ligne.version_envoyee = version_envoyee
        ligne.revision_base = objet["revision"]
        ligne.donnees_base = copy.deepcopy(objet["donnees"])

    def _rebaser(self, ligne, serveur, base_envoyee, changement):
        """
        Rebasage (§12.3, règle 4) : sur la version du NAS, on ne repose que ce que la personne a changé
        DEPUIS L'ENVOI (valeur envoyée, sinon celle de la base d'alors) ; les pages réglage par réglage.
        """
        envoyees = changement["donnees"]
        resultat = copy.deepcopy(serveur)
        for cle, locale in ligne.donnees.items():
            if cle == "pages" and ligne.type == "partie" and isinstance(locale, list):
                resultat["pages"] = self._rebaser_pages(
                    locale, serveur.get("pages"), (base_envoyee or {}).get("pages"), envoyees.get("pages")
                )
                continue
            a_l_envoi = envoyees[cle] if cle in envoyees else (base_envoyee or {}).get(cle)
            if locale != a_l_envoi:
                resultat[cle] = copy.deepcopy(locale)
        return resultat

    def _rebaser_pages(self, locales, serveur, base, envoyees):
        serveur = serveur or []
        pages = []
        for index in range(max(len(serveur), len(locales))):
            if isinstance(envoyees, dict):
                envoyee = envoyees.get(str(index))
            elif isinstance(envoyees, list):
                envoyee = envoyees[index] if index < len(envoyees) else None
            else:
                envoyee = None
            page = copy.deepcopy(self._page(serveur, index))
            for cle in echanges.CLES_PAGE:
                locale = self._page(locales, index).get(cle)
                a_l_envoi = envoyee[cle] if envoyee is not None and cle in envoyee else self._page(base, index).get(cle)
                if locale != a_l_envoi:
                    page[cle] = copy.deepcopy(locale)
            pages.append(page)
        return pages

    # --- tirage ---

    def _tirer_page(self, depuis, complet=False):
        with self.banc.horloge.active():
            return aller_retour_json(echanges.tirer(depuis, self.limite, complet, compte=self.compte))

    def _prendre(self, objet, *, forcer=False):
        """Une ligne tirée (§12.3, règle 5)."""
        ligne = self.lignes.get(objet["uuid"])
        if ligne is not None and ligne.en_attente:
            return
        if ligne is not None and not forcer and ligne.revision_base is not None and objet["revision"] <= ligne.revision_base:
            return
        if objet["supprime"]:
            self.lignes.pop(objet["uuid"], None)
            return
        auteur = objet["donnees"].get("utilisateur") if objet["type"] != "setlist" else None
        self.lignes[objet["uuid"]] = nouvelle = LigneLocale(
            type=objet["type"],
            uuid=objet["uuid"],
            donnees=copy.deepcopy(objet["donnees"]),
            revision_base=objet["revision"],
            donnees_base=copy.deepcopy(objet["donnees"]),
            auteur=auteur,
        )
        nouvelle.dater_du_nas(objet)

    def tirer(self):
        """Tire jusqu'à « encore = false » ; passe en réinitialisation si le serveur le demande."""
        pages = 0
        while True:
            page = self._tirer_page(self.curseur)
            pages += 1
            if page["reinitialiser"]:
                return pages + self.reinitialiser()
            for objet in page["objets"]:
                self._prendre(objet)
            self.curseur = max(self.curseur, page["revision"])
            self.seuil = page["seuil"]
            if not page["encore"]:
                return pages

    def _tirage_complet(self):
        """Mode complet (§6.3) : renvoie {uuid: objet} de tout ce qui existe sur le serveur."""
        while True:
            vus, recus, depuis, seuil = set(), {}, 0, None
            recommencer = False
            while True:
                page = self._tirer_page(depuis, complet=True)
                self.revision_restauration = page.get("revision_restauration") or 0  # §6.5 ; absent : 0
                if seuil is None:
                    seuil = page["seuil"]
                elif page["seuil"] != seuil:  # le seuil a changé : on recommence (§6.3, 4)
                    recommencer = True
                    break
                for objet in page["objets"]:
                    vus.add(objet["uuid"])
                    recus[objet["uuid"]] = objet
                depuis = page["revision"]
                if not page["encore"]:
                    break
            if not recommencer:
                return recus, depuis, seuil

    def _retirer_absents(self, presents, *, peut_garder, confirme=False):
        """
        Retire les lignes absentes du serveur, avec le garde-fou des 50 % des parties (§6.3, 5) : s'il
        se déclenche, rien n'est retiré et garde_fou se lève ; il retombe dès qu'un retrait a lieu
        (tirage complet normal, ou retrait confirmé par la personne).
        """
        a_retirer = [
            ligne.uuid
            for ligne in self.lignes.values()
            if ligne.uuid not in presents and not ligne.en_attente and not peut_garder(ligne)
        ]
        parties_locales = [ligne for ligne in self.lignes.values() if ligne.type == "partie"]
        parties_retirees = [u for u in a_retirer if self.lignes[u].type == "partie"]
        if not confirme and parties_locales and len(parties_retirees) * 2 > len(parties_locales):
            self.journal.append("garde-fou : rien n'a été retiré")
            self.garde_fou = True
            return 0
        for identifiant in a_retirer:
            del self.lignes[identifiant]
        self.garde_fou = False
        return len(a_retirer)

    def reinitialiser(self, *, confirme=False):
        """Réinitialisation (§6.3) : tirage complet, puis retrait de ce qui n'existe plus."""
        recus, revision, seuil = self._tirage_complet()
        for objet in recus.values():
            self._prendre(objet)
        self._retirer_absents(set(recus), peut_garder=lambda ligne: False, confirme=confirme)
        for ligne in self.lignes.values():
            if ligne.uuid not in recus and ligne.en_attente and ligne.revision_base is not None:
                # Gardée parce qu'en attente, mais effacée du serveur : renvoyée comme création.
                ligne.revision_base = None
                ligne.donnees_base = None
                ligne.ids.pop(ligne.version_locale, None)  # nouvel id_changement
        self.curseur = revision
        self.seuil = seuil
        return 1

    @staticmethod
    def _plus_recente(ligne, objet):
        """
        La ligne porte une date du NAS, et l'objet reçu est plus ancien (ou sans date : copie rendue par une
        tablette qui ne la connaissait pas) ? Les deux dates viennent de l'horloge du NAS.
        """
        if not ligne.date_du_nas:
            return False
        recue = objet.get("modifie_le_contenu")
        return recue is None or ligne.modifie_le > echanges.lire_date_heure(recue)

    def _rejouer(self, ligne, revision_base, donnees_base):
        """
        La ligne repart (nouvelle version, nouvel id_changement) en gardant la date de sa dernière
        modification réelle, pas celle de la réconciliation (§6.4.4).
        """
        if ligne.modifie_le is None:
            self._toucher(ligne)
        else:
            ligne.version_locale += 1
        ligne.revision_base = revision_base
        ligne.donnees_base = donnees_base

    def reconcilier(self, epoque):
        """
        Réconciliation après une restauration de la base du NAS (§12.3, règle 8 b ; même règle que
        MoteurSynchro.prendreReconciliation). M = compteur de la sauvegarde restaurée, publié par le NAS
        (0 s'il ne le publie pas) : une version acquittée en b > M a été perdue. Pour le reste, on compare
        les contenus, jamais les révisions. Renvoie les résultats des renvois.
        """
        recus, revision, seuil = self._tirage_complet()
        m = self.revision_restauration
        rejetes = {rejet.get("id_changement") for rejet in self.rejets}
        for identifiant, objet in recus.items():
            ligne = self.lignes.get(identifiant)
            if objet["type"] not in TYPES_ECRITS_PAR_TABLETTE or ligne is None:
                self._prendre(objet, forcer=True)
                continue
            if not self._ecrivable(ligne):
                if not ligne.en_attente:
                    self._prendre(objet, forcer=True)
                continue
            perdue = ligne.revision_base is not None and ligne.revision_base > m
            if ligne.en_attente:
                if (
                    perdue
                    and ligne.donnees_base is not None
                    and not self._meme_contenu(ligne.type, ligne.donnees_base, objet["donnees"])
                ):
                    if objet["revision"] <= m:  # pas retouché depuis la restauration : base = version reçue
                        ligne.revision_base, ligne.donnees_base = objet["revision"], copy.deepcopy(objet["donnees"])
                    else:
                        ligne.revision_base = REVISION_INCONNUE
                    ligne.ids.pop(ligne.version_locale, None)  # nouvel id_changement
                continue
            propre = ligne.ids.get(ligne.version_locale) is not None and ligne.ids[ligne.version_locale] not in rejetes
            if self._meme_contenu(ligne.type, ligne.donnees, objet["donnees"]) or not perdue:
                self._prendre(objet, forcer=True)
            elif objet["revision"] <= m:
                # La version acquittée (donnees_base), pas un changement refusé depuis (gardé dans les rejets).
                if ligne.donnees_base is not None:
                    ligne.donnees = copy.deepcopy(ligne.donnees_base)
                self._rejouer(ligne, objet["revision"], copy.deepcopy(objet["donnees"]))
            elif propre or self._plus_recente(ligne, objet):
                # Dernière version acceptée de CETTE tablette, ou version reçue plus récente que celle du NAS
                # (copie périmée rendue par une autre tablette) : elle repart, le NAS tranche par la date.
                self._rejouer(ligne, REVISION_INCONNUE, copy.deepcopy(ligne.donnees))
            else:
                self._prendre(objet, forcer=True)  # version tirée d'un autre appareil : celle du NAS fait foi
        for ligne in list(self.lignes.values()):
            if ligne.uuid in recus or ligne.supprime:
                continue
            if ligne.type in TYPES_CREES_PAR_TABLETTE and self._ecrivable(ligne):
                # Absente du serveur : renvoyée comme création (base_revision null, nouvel id).
                self._rejouer(ligne, None, None)
        resultats = self.envoyer()
        restitues, a_refaire = self._restituer(set(recus))
        resultats += restitues
        # Une restauration ne retire de la tablette que ce que personne ne peut recréer depuis une tablette
        # (œuvres, parties…) : jamais une annotation, un favori, un choix ou une lecture, quel qu'en soit l'auteur.
        self._retirer_absents(set(recus), peut_garder=lambda ligne: ligne.type in TYPES_CREES_PAR_TABLETTE)
        self.curseur = revision
        self.seuil = seuil
        if not a_refaire:  # panne passagère sur une restitution : l'époque reste, la synchro suivante la refait
            self.epoque = epoque
        return resultats

    def _restituer(self, presents):
        """
        Restitution (§6.4.1 exception, §6.5, §12.3 règle 8 c ; même règle que MoteurSynchro.restituer) : les
        lignes d'un autre compte que le NAS restauré n'a plus, et qu'aucun rejet ne retient, repartent comme
        créations entières, nouvel id_changement, dans un envoi à part marqué « restitution », datées de la date
        que le NAS leur avait donnée (sans horloge_envoi : prise telle quelle). Un rejet « parent_efface » ne
        retient pas : le parent est peut-être revenu avec une autre sauvegarde. Renvoie (résultats, à refaire).
        """
        retenues = {rejet["uuid"] for rejet in self.rejets if rejet.get("erreur") != "parent_efface"}
        lignes = [
            ligne
            for ligne in self.lignes.values()
            if ligne.type in echanges.TYPES_RESTITUABLES
            and not self._ecrivable(ligne)
            and ligne.uuid not in presents
            and not ligne.supprime
            and not ligne.en_attente
            and ligne.uuid not in retenues
        ]
        resultats, a_refaire = [], False
        for debut in range(0, len(lignes), echanges.NOMBRE_MAX_CHANGEMENTS):
            changements = [
                {"type": ligne.type, "uuid": ligne.uuid, "id_changement": str(uuidlib.uuid4()), "supprime": False,
                 "base_revision": None, "age_ms": None, "donnees": copy.deepcopy(ligne.donnees),
                 "modifie_le": echanges.texte_date_heure(ligne.modifie_le) if ligne.date_du_nas else None}
                for ligne in lignes[debut : debut + echanges.NOMBRE_MAX_CHANGEMENTS]
            ]
            corps = aller_retour_json({"horloge_envoi": None, "changements": changements, "restitution": True})
            with self.banc.horloge.active():
                reponse = echanges.appliquer_changements(
                    corps["changements"],
                    utilisateur=self.compte,
                    appareil=self.appareil,
                    via="tablette",
                    horloge_envoi=corps["horloge_envoi"],
                    restitution=corps["restitution"] is True,
                )
            for resultat in aller_retour_json(reponse)["resultats"]:
                ligne = self.lignes.get(resultat["uuid"])
                if ligne is None:
                    continue
                if resultat.get("erreur") == "erreur_serveur":
                    a_refaire = True
                    self.journal.append(f"erreur : {ligne.type} {ligne.uuid} gardé, rendu à la prochaine synchro")
                elif resultat.get("objet") is not None:
                    self._prendre(resultat["objet"], forcer=True)  # acceptée, ou déjà connue du NAS (même effacée)
                elif resultat["statut"] == echanges.STATUT_REFUSE:
                    # Refus sans version (parent effacé…) : la ligne reste. Déjà noté : pas de second rejet.
                    if not any(r["uuid"] == ligne.uuid and r.get("erreur") == resultat.get("erreur") for r in self.rejets):
                        self.rejets.append(resultat)
                resultats.append(resultat)
        return resultats, a_refaire

    def _ecrivable(self, ligne):
        return ligne.type == "setlist" or ligne.auteur in (None, self.profil)

    # --- cycle complet ---

    def _debut(self):
        """GET /moi (époque) et réconciliation si elle a changé ; renvoie les résultats des renvois."""
        with self.banc.horloge.active():
            epoque = Reglage.lire(Reglage.EPOQUE)
            revision_serveur = revisions.valeur_actuelle()
        resultats = []
        if self.epoque is not None and (epoque != self.epoque or revision_serveur < self.curseur):
            resultats = self.reconcilier(epoque)  # écrit elle-même la nouvelle époque (sauf restitution à refaire)
        else:
            self.epoque = epoque
        return resultats

    def synchroniser(self):
        """GET /moi (époque), envoi de la file, tirage jusqu'au bout (§12.3, règle 2)."""
        resultats = self._debut()
        resultats += self.envoyer()
        self.tirer()
        return resultats

    def confirmer_retrait(self):
        """
        Bouton du garde-fou (§6.3, 5) : envoi de la file, puis tirage complet qui retire cette fois ce qui
        n'existe plus sur le NAS, même au-delà de la moitié des parties. Rien sans garde-fou levé.
        """
        if not self.garde_fou:
            return []
        resultats = self._debut()
        resultats += self.envoyer()
        if self.garde_fou:
            self.reinitialiser(confirme=True)
        return resultats


# ---------------------------------------------------------------------------
# Banc : état initial, étapes, vérifications
# ---------------------------------------------------------------------------


class Banc:
    """Rejoue un scénario de contrats/synchro dans la base de test, à heure fixée."""

    def __init__(self, scenario, cas):
        self.scenario = scenario
        self.cas = cas
        self.horloge = Horloge(lire_date(scenario["maintenant"]))
        self.comptes = {}
        self.appareils = {}
        self.tablettes = {}
        self.marques = {}
        self.sauvegarde = None
        self.dernier_tirage = None
        self.pannes = 0  # changements que le NAS refusera encore en « erreur_serveur » (étape « panne »)
        # Règle d'or n° 5, contrôle final (verifier_aucune_annotation_perdue) : les annotations suivies
        # (uuid -> d'où elle vient), celles qu'une personne a effacées, et celles qui ne vivaient que sur
        # le NAS quand une sauvegarde plus ancienne a été restaurée (aucune copie n'existait ailleurs).
        self.annotations_suivies = {}
        self.annotations_effacees = set()
        self.annotations_perdues_avec_la_base = set()

    # --- état initial ---

    def charger(self):
        etat = self.scenario.get("etat_initial", {})
        with self.horloge.active():
            for compte in etat.get("comptes", []):
                # Comme les deux comptes d'aujourd'hui : administrateurs, et leurs annotations en partage.
                utilisateur = creer_compte(compte["nom"], partage_avec=self.comptes.values())
                profil = utilisateur.profil
                profil.uuid = compte["profil"]
                if "nom_affiche" in compte:
                    profil.nom_affiche = compte["nom_affiche"]
                profil.save(contenu=False)
                self.comptes[compte["nom"]] = utilisateur
            for appareil in etat.get("appareils", []):
                self.appareils[appareil["nom"]] = Appareil.objects.create(
                    uuid=appareil.get("uuid") or uuidlib.uuid4(),
                    utilisateur=self.comptes[appareil["compte"]],
                    nom=appareil["nom"],
                    jeton_empreinte=uuidlib.uuid4().hex * 2,
                )
            for description in etat.get("objets", []):
                self.creer_objet(description)
                self._suivre_objet_cree(description, "état initial du NAS")
            for serie in etat.get("series", []):
                for n in range(1, serie["nombre"] + 1):
                    description = {"type": serie["type"], "donnees": _formater(serie["donnees"], n)}
                    if serie.get("bourrage_octets"):  # gros objets (limite de 2 Mo d'un tirage)
                        description["donnees"]["donnees"] = {
                            **description["donnees"].get("donnees", {}),
                            "bourrage": "x" * serie["bourrage_octets"],
                        }
                    if "uuid" in serie:
                        description["uuid"] = _formater(serie["uuid"], n)
                    self.creer_objet(description)
            for tablette in etat.get("tablettes", []):
                self.tablettes[tablette["nom"]] = TabletteSimulee(
                    self,
                    tablette["nom"],
                    self.appareils[tablette["appareil"]],
                    self.comptes[tablette["compte"]],
                    decalage_s=tablette.get("decalage_s", 0),
                    age_ms=tablette.get("age_ms", True),
                    limite=tablette.get("limite", 500),
                )

    def _reference(self, type_objet, champ, valeur):
        modele = REFERENCES.get(type_objet, {}).get(champ)
        if modele is None or valeur is None:
            return valeur
        if modele == "compte":
            if valeur in self.comptes:
                return self.comptes[valeur]
            return Profil.objects.select_related("utilisateur").get(uuid=valeur).utilisateur
        if modele is Instrument:
            try:
                uuidlib.UUID(str(valeur))
            except ValueError:
                return Instrument.objects.get(nom=valeur)
        return modele.objects.get(uuid=valeur)

    def creer_objet(self, description):
        type_objet = description["type"]
        modele = MODELES_PAR_TYPE[type_objet]
        objet = modele()
        if description.get("uuid"):
            objet.uuid = description["uuid"]
        for champ, valeur in description.get("donnees", {}).items():
            if type_objet == "partie" and champ == "fichier":
                sha = valeur["sha256"]
                objet.fichier = Fichier.objects.create(
                    sha256=sha,
                    chemin=f"Bibliothèque/Essai/{sha[:12]}.pdf",
                    taille=valeur.get("taille", 1000),
                    mtime=0.0,
                    nb_pages=valeur.get("nb_pages", 1),
                )
                if "pages" not in description["donnees"]:
                    objet.pages = [dict(echanges.PAGE_VIERGE) for _ in range(valeur.get("nb_pages", 1))]
                continue
            valeur = self._reference(type_objet, champ, valeur)
            if type_objet == "setlist" and champ == "date" and valeur:
                valeur = datetime.date.fromisoformat(valeur)
            elif type_objet == "setlist" and champ == "heure" and valeur:
                valeur = datetime.time.fromisoformat(valeur)
            elif champ == "cree_le_client" and valeur:
                valeur = lire_date(valeur)
            setattr(objet, champ, valeur)
        if description.get("supprime"):
            objet.supprime = True
            objet.supprime_le = self.horloge.maintenant
            objet.lot_suppression = description.get("lot") or uuidlib.uuid4()
            objet.suppression_directe = description.get("suppression_directe", True)
        contenu = description.get("modifie_le_contenu")
        date = lire_date(contenu) if contenu else self.horloge.maintenant - datetime.timedelta(hours=1)
        with self.horloge.active():
            objet.save(contenu=date)
        return objet

    # --- étapes ---

    def executer(self):
        self.charger()
        with self._pannes_possibles():
            for numero, etape in enumerate(self.scenario.get("etapes", []), start=1):
                with self.cas.subTest(etape=numero, action=etape.get("action")):
                    self.executer_etape(etape)
        self.verifier_final(self.scenario.get("attendu_final", {}))
        if self.tablettes:
            self.verifier_aucune_annotation_perdue()

    @contextlib.contextmanager
    def _pannes_possibles(self):
        """
        Étape « panne » : les N changements suivants (création ou modification) lèvent une erreur
        imprévue dans le vrai echanges.py, qui répond « refuse » « erreur_serveur » et l'écrit dans le
        journal des erreurs (capté ici pour ne pas salir la sortie des tests).
        """
        if not any(etape.get("action") == "panne" for etape in self.scenario.get("etapes", [])):
            yield
            return
        banc = self

        def en_panne(fonction):
            def remplacante(*args, **kwargs):
                if banc.pannes > 0:
                    banc.pannes -= 1
                    raise RuntimeError("panne simulée par le banc")
                return fonction(*args, **kwargs)

            return remplacante

        with mock.patch.object(echanges, "_creer", en_panne(echanges._creer)), mock.patch.object(
            echanges, "_modifier", en_panne(echanges._modifier)
        ), self.cas.assertLogs("partitions.synchro", "ERROR"):
            yield

    def _objet(self, etape):
        modele = MODELES_PAR_TYPE[etape["type"]]
        return modele.objects.get(uuid=etape["uuid"])

    def _depuis(self, valeur):
        return self.resoudre_symboles(valeur)

    def compte_de(self, etape):
        """Le compte qui tire : celui de l'étape, sinon le premier du scénario (ils voient tous tout)."""
        return self.comptes[etape["compte"]] if etape.get("compte") else next(iter(self.comptes.values()))

    def executer_etape(self, etape):
        action = etape["action"]
        if "tablette" in etape:
            return self.etape_tablette(self.tablettes[etape["tablette"]], etape)
        compte = self.comptes.get(etape.get("compte")) if etape.get("compte") else None
        if action == "avancer":
            self.horloge.avancer(etape["secondes"])
        elif action == "marquer":
            self.marques[etape["nom"]] = revisions.valeur_actuelle()
        elif action == "envoyer":
            self.etape_envoyer(etape)
        elif action == "tirer":
            with self.horloge.active():
                reponse = aller_retour_json(
                    echanges.tirer(
                        self._depuis(etape.get("depuis", 0)), etape.get("limite", 500), etape.get("complet", False),
                        compte=self.compte_de(etape),
                    )  # fmt: skip
                )
            self.dernier_tirage = reponse
            self.verifier_tirage(reponse, etape.get("attendu", {}))
        elif action == "tirer_tout":
            self.etape_tirer_tout(etape)
        elif action == "mettre_a_la_corbeille":
            if etape.get("type") == "annotation":
                self.annotations_effacees.add(etape["uuid"])
            with self.horloge.active():
                corbeille.mettre_a_la_corbeille(self._objet(etape), par=compte, via="web")
        elif action == "restaurer":
            with self.horloge.active():
                corbeille.restaurer(self._objet(etape), par=compte, via="web")
        elif action == "vider_corbeille":
            a_la_corbeille = {str(u) for u in Annotation.objects.filter(supprime=True).values_list("uuid", flat=True)}
            with self.horloge.active():
                bilan = corbeille.vider_corbeille(par=compte)
            restantes = {str(u) for u in Annotation.objects.values_list("uuid", flat=True)}
            self.annotations_effacees |= a_la_corbeille - restantes  # vidée par une personne
            if "attendu" in etape:
                self.cas.assertTrue(sous_ensemble(etape["attendu"], bilan), (etape["attendu"], bilan))
        elif action == "ecrire":
            self.etape_ecrire(etape, compte)
        elif action == "creer":
            self.creer_objet(etape)
            self._suivre_objet_cree(etape, "créée sur le NAS")
        elif action == "remplacer_partie":
            fichier = Fichier.objects.create(
                sha256=etape["fichier"]["sha256"],
                chemin=f"Bibliothèque/Essai/{etape['fichier']['sha256'][:12]}.pdf",
                taille=1000,
                mtime=0.0,
                nb_pages=etape["fichier"].get("nb_pages", 1),
            )
            with self.horloge.active():
                parties.remplacer_partie(
                    self._objet({"type": "partie", "uuid": etape["uuid"]}), fichier, par=compte, via="web",
                    uuid=etape.get("nouvel_uuid"),
                )
        elif action == "panne":
            self.pannes = etape["nombre"]
        elif action == "sauvegarder":
            self.sauvegarde = self._sauvegarder()
        elif action == "restaurer_sauvegarde":
            sur_les_tablettes = self._annotations_sur_les_tablettes()
            for identifiant, tablette in sur_les_tablettes.items():
                self.annotations_suivies.setdefault(identifiant, f"sur {tablette} avant la restauration")
            self._restaurer_sauvegarde(ancien_nas=etape.get("ancien_nas", False))
            sur_le_nas = {str(u) for u in Annotation.objects.values_list("uuid", flat=True)}
            self.annotations_perdues_avec_la_base |= set(self.annotations_suivies) - set(sur_les_tablettes) - sur_le_nas
        elif action == "verifier":
            self.verifier_final(etape)
        else:  # pragma: no cover - faute de frappe dans un scénario
            raise AssertionError(f"Action inconnue : {action}")

    def resoudre_symboles(self, valeur):
        """
        « actuelle:<uuid> » : révision actuelle de l'objet sur le serveur ; « marque:<nom> » : valeur
        du compteur notée par l'étape « marquer » (les révisions dépendent de chaque serveur).
        """
        if isinstance(valeur, str):
            if valeur.startswith("marque:"):
                return self.marques[valeur.split(":", 1)[1]]
            if valeur.startswith("actuelle:"):
                identifiant = valeur.split(":", 1)[1]
                for modele in MODELES_SYNCHRONISABLES:
                    ligne = modele.objects.filter(uuid=identifiant).first()
                    if ligne is not None:
                        return ligne.revision
                raise AssertionError(f"objet {identifiant} introuvable")
            return valeur
        if isinstance(valeur, dict):
            return {cle: self.resoudre_symboles(v) for cle, v in valeur.items()}
        if isinstance(valeur, list):
            return [self.resoudre_symboles(v) for v in valeur]
        return valeur

    def etape_envoyer(self, etape):
        appareil = self.appareils.get(etape.get("appareil")) if etape.get("appareil") else None
        compte = self.comptes[etape["compte"]]
        corps = aller_retour_json(self.resoudre_symboles(etape["corps"]))
        avant = {}
        for changement in corps.get("changements", []):
            modele = MODELES_PAR_TYPE.get(changement.get("type"))
            if modele is not None:
                ligne = modele.objects.filter(uuid=changement.get("uuid")).first()
                avant[changement.get("uuid")] = ligne.revision if ligne else None
        with self.horloge.active():
            reponse = aller_retour_json(
                echanges.appliquer_changements(
                    corps["changements"],
                    utilisateur=compte,
                    appareil=appareil,
                    via=etape.get("via", "tablette" if appareil else "web"),
                    horloge_envoi=corps.get("horloge_envoi"),
                )
            )
        for changement in corps.get("changements", []):
            if changement.get("type") != "annotation":
                continue
            if changement.get("supprime"):
                self.annotations_effacees.add(changement["uuid"])
            elif Annotation.objects.filter(uuid=changement["uuid"]).exists():
                self.annotations_suivies.setdefault(changement["uuid"], f"envoyée par {etape.get('appareil') or 'le lecteur web'}")
        attendu = etape.get("attendu", {})
        resultats = reponse["resultats"]
        if "resultats" in attendu:
            self.cas.assertEqual(len(resultats), len(attendu["resultats"]), resultats)
            for obtenu, voulu in zip(resultats, attendu["resultats"], strict=True):
                self.verifier_resultat(obtenu, voulu, avant)
        if "decalage_horloge_s" in attendu:
            appareil.refresh_from_db()
            self.cas.assertEqual(appareil.decalage_horloge_s, attendu["decalage_horloge_s"])

    def verifier_resultat(self, obtenu, voulu, avant):
        for cle in ("uuid", "statut", "erreur", "id_changement"):
            if cle in voulu:
                self.cas.assertEqual(obtenu.get(cle), voulu[cle], obtenu)
        if "objet" in voulu:
            if voulu["objet"] is None:
                self.cas.assertNotIn("objet", obtenu, obtenu)
            else:
                self.cas.assertIn("objet", obtenu, obtenu)
                self.cas.assertTrue(sous_ensemble(voulu["objet"], obtenu["objet"]), (voulu["objet"], obtenu["objet"]))
                self.cas.assertEqual(obtenu["revision"], obtenu["objet"]["revision"])
        if "revision_inchangee" in voulu:
            inchangee = avant.get(obtenu["uuid"]) == obtenu.get("revision")
            self.cas.assertEqual(inchangee, voulu["revision_inchangee"], obtenu)
        if "message_contient" in voulu:
            self.cas.assertIn(voulu["message_contient"], obtenu["message"])
        if obtenu["statut"] != echanges.STATUT_APPLIQUE:
            self.cas.assertTrue(obtenu["message"], "un conflit ou un refus a toujours un message")

    def verifier_tirage(self, reponse, attendu):
        for cle in ("encore", "reinitialiser", "seuil"):
            if cle in attendu:
                self.cas.assertEqual(reponse[cle], attendu[cle], {k: v for k, v in reponse.items() if k != "objets"})
        if "revision" in attendu:
            voulu = attendu["revision"]
            if voulu == "plafond":
                voulu = reponse["revision_serveur"]
            elif voulu == "dernier_objet":
                voulu = reponse["objets"][-1]["revision"]
            self.cas.assertEqual(reponse["revision"], voulu)
        if "nombre" in attendu:
            self.cas.assertEqual(len(reponse["objets"]), attendu["nombre"])
        if "par_type" in attendu:
            self._verifier_par_type(reponse["objets"], attendu["par_type"])
        if "uuids" in attendu:
            self.cas.assertEqual([o["uuid"] for o in reponse["objets"] if o["uuid"] in attendu["uuids"]], attendu["uuids"])
        if "objets" in attendu:
            par_uuid = {o["uuid"]: o for o in reponse["objets"]}
            for voulu in attendu["objets"]:
                self.cas.assertIn(voulu["uuid"], par_uuid)
                self.cas.assertTrue(sous_ensemble(voulu, par_uuid[voulu["uuid"]]), (voulu, par_uuid[voulu["uuid"]]))
        if "absents" in attendu:
            presents = {o["uuid"] for o in reponse["objets"]}
            for identifiant in attendu["absents"]:
                self.cas.assertNotIn(identifiant, presents)
        revisions_vues = [o["revision"] for o in reponse["objets"]]
        self.cas.assertEqual(revisions_vues, sorted(revisions_vues), "objets triés par révision")
        self.cas.assertTrue(all(r <= reponse["revision_serveur"] for r in revisions_vues))

    def _verifier_par_type(self, objets, par_type):
        compte = {}
        for objet in objets:
            compte[objet["type"]] = compte.get(objet["type"], 0) + 1
        for type_objet, nombre in par_type.items():
            self.cas.assertEqual(compte.get(type_objet, 0), nombre, f"type {type_objet}")

    def etape_tirer_tout(self, etape):
        depuis = self._depuis(etape.get("depuis", 0))
        objets, pages, uuids = [], 0, []
        while True:
            with self.horloge.active():
                page = aller_retour_json(
                    echanges.tirer(depuis, etape.get("limite", 500), etape.get("complet", False), compte=self.compte_de(etape))
                )
            pages += 1
            self.cas.assertFalse(page["reinitialiser"])
            self.cas.assertGreaterEqual(page["revision"], depuis, "le curseur n'avance jamais à reculons")
            objets.extend(page["objets"])
            uuids.extend(o["uuid"] for o in page["objets"])
            depuis = page["revision"]
            for action in etape.get("pendant", []):  # écritures pendant le tirage
                if action.get("apres_page") == pages:
                    self.executer_etape(action)
            if not page["encore"]:
                break
            self.cas.assertLess(pages, 1000)
        attendu = etape.get("attendu", {})
        if "pages" in attendu:
            self.cas.assertEqual(pages, attendu["pages"])
        if "par_type" in attendu:
            self._verifier_par_type(objets, attendu["par_type"])
        if attendu.get("uuids_distincts"):
            self.cas.assertEqual(len(uuids), len(set(uuids)))
        if "contient" in attendu:
            vus = set(uuids)
            for identifiant in attendu["contient"]:
                self.cas.assertIn(identifiant, vus)

    def etape_ecrire(self, etape, compte):
        """Une écriture faite sur le site web (ou par Claude), à l'heure du serveur."""
        with self.horloge.active():
            if etape["type"] == "setlist":
                setlists.enregistrer_setlist({"uuid": etape["uuid"], **etape["donnees"]}, par=compte, via="web")
                return
            objet = self._objet(etape)
            for champ, valeur in etape["donnees"].items():
                setattr(objet, champ, self._reference(etape["type"], champ, valeur))
            objet.save()

    def etape_tablette(self, tablette, etape):
        action = etape["action"]
        if action == "creer":
            tablette.creer(etape["type"], etape["uuid"], etape["donnees"])
            if etape["type"] == "annotation":
                self.annotations_suivies.setdefault(etape["uuid"], f"créée sur {tablette.nom}")
        elif action == "modifier":
            tablette.modifier(etape["uuid"], etape["donnees"])
        elif action == "supprimer":
            if tablette.supprimer(etape["uuid"]).type == "annotation":
                self.annotations_effacees.add(etape["uuid"])
        elif action == "synchroniser":
            resultats = tablette.synchroniser()
            self._verifier_resultats_tablette(resultats, etape.get("attendu", {}))
        elif action == "envoyer":
            pendant = None
            if etape.get("pendant"):
                def pendant():
                    for locale in etape["pendant"]:
                        self.etape_tablette(tablette, locale)
            resultats = tablette.envoyer(perdre_reponse=etape.get("perdre_reponse", False), pendant=pendant)
            self._verifier_resultats_tablette(resultats, etape.get("attendu", {}))
        elif action == "tirer":
            tablette.tirer()
        elif action == "redemarrer":
            tablette.redemarrer()
        elif action == "confirmer_retrait":
            resultats = tablette.confirmer_retrait()
            self._verifier_resultats_tablette(resultats, etape.get("attendu", {}))
        elif action == "verifier":
            self.verifier_tablette(tablette, etape)
        else:  # pragma: no cover
            raise AssertionError(f"Action de tablette inconnue : {action}")

    def _verifier_resultats_tablette(self, resultats, attendu):
        if "statuts" in attendu:
            obtenus = {}
            for resultat in resultats:
                obtenus[resultat["statut"]] = obtenus.get(resultat["statut"], 0) + 1
            self.cas.assertEqual(obtenus, attendu["statuts"], resultats)
        for voulu in attendu.get("resultats", []):
            trouve = [r for r in resultats if r["uuid"] == voulu["uuid"]]
            self.cas.assertTrue(trouve, voulu)
            self.verifier_resultat(trouve[-1], voulu, {})

    def verifier_tablette(self, tablette, etape):
        for voulu in etape.get("objets", []):
            ligne = tablette.lignes.get(voulu["uuid"])
            self.cas.assertIsNotNone(ligne, f"{voulu['uuid']} absent de la tablette {tablette.nom}")
            if "donnees" in voulu:
                self.cas.assertTrue(sous_ensemble(voulu["donnees"], ligne.donnees), (voulu, ligne.donnees))
            if "en_attente" in voulu:
                self.cas.assertEqual(ligne.en_attente, voulu["en_attente"])
        for identifiant in etape.get("absents", []):
            self.cas.assertNotIn(identifiant, tablette.lignes)
        if "rejets" in etape:
            self.cas.assertEqual(len(tablette.rejets), etape["rejets"], tablette.rejets)
        if "en_attente" in etape:
            self.cas.assertEqual(len(tablette.file()), etape["en_attente"])
        if "nombre" in etape:
            for type_objet, nombre in etape["nombre"].items():
                self.cas.assertEqual(sum(1 for l in tablette.lignes.values() if l.type == type_objet), nombre, type_objet)
        if "journal_contient" in etape:
            self.cas.assertTrue(any(etape["journal_contient"] in ligne for ligne in tablette.journal), tablette.journal)
        if "curseur" in etape:
            self.cas.assertEqual(tablette.curseur, revisions.valeur_actuelle() if etape["curseur"] == "serveur" else etape["curseur"])
        if "garde_fou" in etape:
            self.cas.assertEqual(tablette.garde_fou, etape["garde_fou"], tablette.journal)

    # --- vérifications finales ---

    def verifier_final(self, attendu):
        for voulu in attendu.get("objets", []):
            modele = MODELES_PAR_TYPE[voulu["type"]]
            ligne = echanges.relire(modele, uuid=voulu["uuid"])
            self.cas.assertIsNotNone(ligne, f"{voulu['type']} {voulu['uuid']} absent du serveur")
            obtenu = echanges.serialiser(ligne)
            obtenu["suppression_directe"] = ligne.suppression_directe
            self.cas.assertTrue(sous_ensemble({k: v for k, v in voulu.items() if k != "type"}, obtenu), (voulu, obtenu))
        for absent in attendu.get("absents", []):
            modele = MODELES_PAR_TYPE[absent["type"]]
            self.cas.assertFalse(modele.objects.filter(uuid=absent["uuid"]).exists(), absent)
        for compte in attendu.get("compter", []):
            modele = MODELES_PAR_TYPE[compte["type"]]
            requete = modele.objects.all()
            if "supprime" in compte:
                requete = requete.filter(supprime=compte["supprime"])
            if "titre_contient" in compte:
                requete = requete.filter(titre__contains=compte["titre_contient"])
            self.cas.assertEqual(requete.count(), compte["nombre"], compte)
        for voulu in attendu.get("historique", []):
            requete = Historique.objects.filter(action=voulu["action"])
            if "objet_uuid" in voulu:
                requete = requete.filter(objet_uuid=voulu["objet_uuid"])
            if "nombre" in voulu:
                self.cas.assertEqual(requete.count(), voulu["nombre"], voulu)
            else:
                self.cas.assertTrue(requete.exists(), voulu)
            if "details_contient" in voulu:
                self.cas.assertTrue(
                    any(voulu["details_contient"] in json.dumps(h.details, ensure_ascii=False) for h in requete), voulu
                )
        if "seuil" in attendu:
            seuil = int(Reglage.lire(Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE) or 0)
            if attendu["seuil"] == "positif":
                self.cas.assertGreater(seuil, 0)
            else:
                self.cas.assertEqual(seuil, attendu["seuil"])
        for nom, verification in attendu.get("tablettes", {}).items():
            self.verifier_tablette(self.tablettes[nom], verification)

    def _suivre_objet_cree(self, description, origine):
        if description.get("type") == "annotation" and description.get("uuid") and not description.get("supprime"):
            self.annotations_suivies.setdefault(description["uuid"], origine)

    def _annotations_sur_les_tablettes(self):
        """uuid -> nom d'une tablette qui en a une copie (pas effacée), quel qu'en soit l'auteur."""
        presentes = {}
        for tablette in self.tablettes.values():
            for ligne in tablette.lignes.values():
                if ligne.type == "annotation" and not ligne.supprime:
                    presentes.setdefault(ligne.uuid, tablette.nom)
        return presentes

    def verifier_aucune_annotation_perdue(self):
        """
        Règle d'or n° 5, à la fin de chaque scénario. Toute annotation suivie (créée sur une tablette,
        envoyée ou créée sur le NAS, ou présente sur une tablette, de n'importe quel auteur, juste avant
        une restauration de la base) et qu'aucune personne n'a effacée doit être : sur le NAS (active,
        ou dans le lot d'un parent à la corbeille dont la tête est encore là), ou en attente d'envoi sur
        une tablette, ou gardée dans les rejets d'une tablette avec sa ligne « rejet » dans l'historique.
        Seule exception : une annotation qui ne vivait que sur le NAS quand une sauvegarde plus ancienne
        a été restaurée (aucune copie nulle part). Même contrôle dans le banc Kotlin (aucuneAnnotationPerdue).
        """
        for identifiant, origine in sorted(self.annotations_suivies.items()):
            if identifiant in self.annotations_effacees or identifiant in self.annotations_perdues_avec_la_base:
                continue
            serveur = Annotation.objects.filter(uuid=identifiant).first()
            if serveur is not None and not serveur.supprime:
                continue
            if serveur is not None and not serveur.suppression_directe:
                # Supprimée en cascade : sauve seulement si la tête de son lot est encore à la
                # corbeille (sinon le lot est orphelin et l'annotation introuvable).
                self.cas.assertIsNotNone(
                    corbeille.tete_du_lot(serveur.lot_suppression),
                    f"annotation {identifiant} ({origine}) dans un lot sans tête à la corbeille",
                )
                continue
            en_attente = any(
                identifiant in tablette.lignes and tablette.lignes[identifiant].en_attente for tablette in self.tablettes.values()
            )
            rejetee = any(
                any(r["uuid"] == identifiant for r in tablette.rejets) for tablette in self.tablettes.values()
            ) and Historique.objects.filter(action="rejet", objet_uuid=identifiant).exists()
            ailleurs = sorted(t.nom for t in self.tablettes.values() if identifiant in t.lignes)
            self.cas.assertTrue(
                en_attente or rejetee,
                f"annotation {identifiant} ({origine}) perdue : sur le NAS {serveur and 'à la corbeille' or 'absente'}, "
                f"sur les tablettes {ailleurs or 'nulle part'}, ni en attente ni dans les rejets",
            )

    # --- sauvegarde et restauration de la base (§10.3) ---

    def _sauvegarder(self):
        objets = []
        for modele in (Compteur, Fichier, *MODELES_SYNCHRONISABLES):
            objets.extend(modele.objects.all())
        return serializers.serialize("json", objets)

    def _restaurer_sauvegarde(self, ancien_nas=False):
        """
        Remet la base dans l'état de la sauvegarde, avec une nouvelle époque (§6.5, §10.3). Les comptes
        et leurs profils, les appareils et l'historique ne bougent pas (simplification du banc).
        Comme sauvegardes.restaurer(), avec sa vraie fonction _reprendre_compteur : le compteur reprend au
        plus grand des deux (jamais un numéro redonné) et M, celui de la sauvegarde, est publié
        (Reglage « revision_restauration »). ancien_nas : un NAS d'avant ce correctif, qui recopiait le
        compteur tel quel et ne publiait pas M (la tablette doit s'en sortir aussi).
        """
        from exploitation import sauvegardes  # le banc rejoue la vraie reprise du compteur

        ancien_compteur = revisions.valeur_actuelle()
        with transaction.atomic(), revisions.effacement_autorise():
            for modele in reversed(MODELES_SYNCHRONISABLES):
                if modele is Profil:
                    continue
                if modele is Partie:
                    while Partie.objects.exists():  # une ancienne version avant celle qui la remplace
                        remplacantes = set(
                            Partie.objects.exclude(remplacee_par=None).values_list("remplacee_par_id", flat=True)
                        )
                        Partie.objects.exclude(pk__in=remplacantes).delete()
                    continue
                modele.objects.all().delete()
            Fichier.objects.all().delete()
            for objet in serializers.deserialize("json", self.sauvegarde):
                if isinstance(objet.object, Profil):
                    continue
                objet.save()
            Reglage.ecrire(Reglage.EPOQUE, str(uuidlib.uuid4()))
            if ancien_nas:
                Reglage.ecrire(Reglage.REVISION_RESTAURATION, 0)
            else:
                connection.ensure_connection()
                sauvegardes._reprendre_compteur(connection.connection, ancien_compteur)
