"""Petites fabriques communes aux tests (comptes, œuvres, parties, dossiers temporaires)."""
import hashlib
import shutil
import tempfile
from pathlib import Path

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import override_settings

from bibliotheque.models import Ensemble, Fichier, Instrument, Oeuvre, Partie, Pupitre

MOT_DE_PASSE = "un-mot-de-passe-solide-2026"

_numero = 0


def suivant():
    global _numero
    _numero += 1
    return _numero


def creer_compte(identifiant=None, mot_de_passe=MOT_DE_PASSE, *, administrateur=True, partage_avec=()):
    """
    Un compte (son Profil est créé tout seul), administrateur par défaut : la plupart des tests ne parlent
    pas des droits. administrateur=False : simple utilisateur, sans aucune formation ouverte
    (droits.ouvrir_formation). partage_avec : les comptes qui voient ses annotations, et lui les leurs.
    """
    compte = get_user_model().objects.create_user(identifiant or f"compte{suivant()}", password=mot_de_passe)
    EtatCompte = apps.get_model("comptes", "EtatCompte")
    etat = EtatCompte.objects.create(utilisateur=compte, administrateur=administrateur)
    etat.partage_avec.set([EtatCompte.objects.get_or_create(utilisateur=autre)[0] for autre in partage_avec])
    return compte


def instrument(nom):
    return Instrument.objets_actifs.get(nom=nom)


def creer_fichier(nb_pages=1):
    """Une ligne Fichier (sans fichier sur le disque) d'empreinte unique."""
    numero = suivant()
    return Fichier.objects.create(
        sha256=hashlib.sha256(f"fichier {numero}".encode()).hexdigest(),
        chemin=f"Bibliothèque/Essai/Essai {numero}.pdf",
        taille=1000,
        mtime=0.0,
        nb_pages=nb_pages,
    )


def creer_oeuvre(titre=None, **champs):
    oeuvre = Oeuvre(titre=titre or f"Œuvre {suivant()}", **champs)
    oeuvre.save()
    return oeuvre


def creer_partie(oeuvre, nom_instrument=None, **champs):
    partie = Partie(
        oeuvre=oeuvre,
        fichier=champs.pop("fichier", None) or creer_fichier(),
        instrument=instrument(nom_instrument) if nom_instrument else None,
        **champs,
    )
    partie.save()
    return partie


def creer_ensemble(nom=None, **champs):
    ensemble = Ensemble(nom=nom or f"Formation {suivant()}", **champs)
    ensemble.save()
    return ensemble


def creer_pupitre(ensemble, utilisateur, nom_instrument, **champs):
    pupitre = Pupitre(ensemble=ensemble, utilisateur=utilisateur, instrument=instrument(nom_instrument), **champs)
    pupitre.save()
    return pupitre


class DossiersTemporaires:
    """
    Mixin de test : bibliothèque, sauvegardes et données dans des dossiers temporaires,
    effacés à la fin (jamais serveur/.local, jamais un vrai NAS).
    """

    def setUp(self):
        super().setUp()
        self.dossier_temporaire = Path(tempfile.mkdtemp(prefix="partitions-test-"))
        self.bibliotheque = self.dossier_temporaire / "bibliotheque"
        self.sauvegardes = self.dossier_temporaire / "sauvegardes"
        self.donnees = self.dossier_temporaire / "donnees"
        for dossier in (self.bibliotheque, self.sauvegardes, self.donnees):
            dossier.mkdir()
        self._reglages = override_settings(
            PARTITIONS_BIBLIOTHEQUE=self.bibliotheque,
            PARTITIONS_SAUVEGARDES=self.sauvegardes,
            PARTITIONS_DONNEES=self.donnees,
        )
        self._reglages.enable()
        self.addCleanup(self._reglages.disable)
        self.addCleanup(shutil.rmtree, self.dossier_temporaire, ignore_errors=True)
