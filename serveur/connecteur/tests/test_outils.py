"""
Chaque outil MCP (architecture §14), appelé comme Claude l'appelle (mcp_outils.appeler), sur une
petite bibliothèque d'essai : deux comptes, une harmonie, une œuvre avec une partie de clarinette
(un vrai PDF dans une bibliothèque temporaire) et des imports à vérifier.
"""
import ast
import datetime
import hashlib
import inspect
import io
import json
from pathlib import Path
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from PIL import Image

from bibliotheque import droits, fichiers, setlists
from bibliotheque.models import Fichier, Historique, Oeuvre, Partie, Repertoire, Setlist, Tache
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie, creer_pupitre
from importation import services
from importation.models import Import
from importation.tests.outils_recette import exiger_tesseract
from importation.tests.test_services_outils import (
    ImportsDEssai,
    analyse_ecrite,
    oeuvre_proposee,
    pdf_partie,
    proposition,
    segment_propose,
)

from .. import images, lectures, mcp_outils
from .aides import AppelOutils

JPEG = b"\xff\xd8\xff"


class BibliothequeDEssai(ImportsDEssai, AppelOutils):
    """Mixin : la petite bibliothèque d'essai."""

    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha")
        self.compte = self.camille
        self.harmonie = creer_ensemble("Harmonie municipale")
        creer_pupitre(self.harmonie, self.camille, "Clarinette", transposition="sib", pupitre="1")
        creer_pupitre(self.harmonie, self.sacha, "Trompette", transposition="sib")
        self.marche = creer_oeuvre("Marche des Volontaires", compositeur="Louis Ganne", duree_secondes=275)
        self.fichier = self.fichier_reel(pdf_partie(2))
        self.clarinette = creer_partie(
            self.marche, "Clarinette", fichier=self.fichier, transposition="sib", cle="sol", pupitre="1"
        )
        Repertoire(ensemble=self.harmonie, oeuvre=self.marche, statut=Repertoire.Statut.ACTUEL).save()
        self.valse = creer_oeuvre("Valse lente", compositeur="Léo Delibes")

    def fichier_reel(self, contenu, nom="Essai.pdf"):
        """Un PDF écrit dans la bibliothèque temporaire, avec sa ligne Fichier."""
        chemin = fichiers.ecrire_nouveau(f"Bibliothèque/Essai/{nom}", contenu)
        return Fichier.objects.create(
            sha256=hashlib.sha256(contenu).hexdigest(),
            chemin=chemin,
            taille=len(contenu),
            mtime=0.0,
            nb_pages=services.verifier_lisible(fichiers.chemin_absolu(chemin)),
        )

    def setlist(self, titre="Concert de printemps", jours=3, **champs):
        donnees = {
            "titre": titre,
            "ensemble": self.harmonie,
            "date": timezone.localdate() + datetime.timedelta(days=jours),
            "elements": [{"type": "oeuvre", "oeuvre": str(self.marche.uuid)}],
            **champs,
        }
        return setlists.enregistrer_setlist(donnees, par=self.camille, via="web")

    def lignes_claude(self, action=None):
        lignes = Historique.objects.filter(via="claude")
        return lignes.filter(action=action) if action else lignes


# ---------------------------------------------------------------------------
# Vue d'ensemble, œuvres, parties
# ---------------------------------------------------------------------------


class EtatBibliothequeTests(BibliothequeDEssai, TestCase):
    def test_vue_d_ensemble(self):
        self.import_a_verifier()  # proposition sûre (confiance 0,95)
        self.import_a_verifier(
            pdf_partie(2, graine=7), nom="Douteux.pdf", proposition_=proposition(segments=[segment_propose(0, 1, confiance=0.4)])
        )
        self.setlist()
        etat = self.outil("etat_bibliotheque")
        self.assertEqual(etat["connecte"], "camille")
        self.assertEqual(etat["comptes"], ["camille", "sacha"])
        self.assertEqual(etat["compteurs"]["oeuvres"], 2)
        self.assertEqual(etat["compteurs"]["parties"], 1)
        self.assertEqual(etat["compteurs"]["oeuvres_sans_partie"], 1)
        self.assertEqual(etat["imports"]["a_verifier"], 2)
        self.assertEqual(etat["imports"]["surs"], 1)
        self.assertEqual(etat["prochaines_setlists"][0]["titre"], "Concert de printemps")
        self.assertEqual(etat["prochaines_setlists"][0]["sans_partie"], {"camille": 0, "sacha": 1})
        self.assertTrue(any("pas de partie pour sacha sur 1 morceau" in alerte for alerte in etat["alertes"]))
        self.assertTrue(any("2 import(s) à vérifier" in ligne and "1 sûr(s)" in ligne for ligne in etat["a_faire"]))

    def test_compte_sans_pupitre_et_fichier_altere(self):
        creer_compte("troisieme")
        Fichier.objects.filter(pk=self.fichier.pk).update(etat=Fichier.Etat.ALTERE)
        etat = self.outil("etat_bibliotheque")
        self.assertTrue(any("troisieme n'a aucun pupitre" in ligne for ligne in etat["a_faire"]))
        self.assertTrue(any("altéré" in alerte for alerte in etat["alertes"]))


class ChercherOeuvresTests(BibliothequeDEssai, TestCase):
    def test_par_texte_tolerant(self):
        for texte in ("marche", "Volontaires", "volontiares", "ganne", "MARCHE DES"):
            with self.subTest(texte=texte):
                trouvees = self.outil("chercher_oeuvres", texte=texte)["oeuvres"]
                self.assertEqual(trouvees[0]["titre"], "Marche des Volontaires")
        resultat = self.outil("chercher_oeuvres", texte="zzz introuvable")
        self.assertEqual(resultat["total"], 0)
        self.assertIn("Aucune œuvre", resultat["remarque"])

    def test_sans_critere_par_ordre_alphabetique_avec_limite(self):
        resultat = self.outil("chercher_oeuvres", limite=1)
        self.assertEqual(resultat["total"], 2)
        self.assertEqual([o["titre"] for o in resultat["oeuvres"]], ["Marche des Volontaires"])
        self.assertIn("Seules les 1", resultat["remarque"])
        self.assertEqual(resultat["oeuvres"][0]["parties"], 1)
        self.assertEqual(resultat["oeuvres"][0]["formations"], [{"nom": "Harmonie municipale", "statut": "actuel"}])
        self.assertIn("limite", self.erreur("chercher_oeuvres", limite=0))

    def test_par_formation_statut_et_instrument(self):
        par_nom = self.outil("chercher_oeuvres", ensemble="harmonie municipale")
        par_uuid = self.outil("chercher_oeuvres", ensemble=str(self.harmonie.uuid))
        self.assertEqual([o["titre"] for o in par_nom["oeuvres"]], ["Marche des Volontaires"])
        self.assertEqual(par_nom["oeuvres"], par_uuid["oeuvres"])
        self.assertEqual(self.outil("chercher_oeuvres", statut="a_travailler")["total"], 0)
        # Archiver est personnel : ce n'est plus un statut du répertoire.
        self.assertIn("valeurs permises", self.erreur("chercher_oeuvres", statut="archive"))
        self.assertEqual(self.outil("chercher_oeuvres", statut="actuel")["total"], 1)
        self.assertEqual(self.outil("chercher_oeuvres", instrument="clarinettes")["total"], 1)
        self.assertEqual(self.outil("chercher_oeuvres", instrument="Trompette")["total"], 0)
        self.assertIn("inconnu", self.erreur("chercher_oeuvres", instrument="Hélicon à pistons"))
        self.assertIn("inconnue", self.erreur("chercher_oeuvres", ensemble="Big band fantôme"))
        self.assertIn("valeurs permises", self.erreur("chercher_oeuvres", statut="joue"))

    def test_les_oeuvres_a_la_corbeille_sont_exclues(self):
        from bibliotheque import corbeille

        corbeille.mettre_a_la_corbeille(self.valse, par=self.camille, via="web")
        self.assertEqual(self.outil("chercher_oeuvres", texte="valse")["total"], 0)

    def test_grande_bibliotheque(self):
        """CC-03 : à la limite maximale, ne pas conseiller de l'augmenter ; « decalage » montre la suite."""
        for numero in range(99):
            creer_oeuvre(f"Pièce {numero:03d}")
        au_maximum = self.outil("chercher_oeuvres", limite=mcp_outils.LIMITE_RECHERCHE_MAX)
        self.assertEqual((au_maximum["total"], len(au_maximum["oeuvres"])), (101, 100))
        self.assertNotIn("augmenter", au_maximum["remarque"])
        self.assertIn("préciser la recherche", au_maximum["remarque"])
        self.assertIn("decalage=100", au_maximum["remarque"])
        self.assertIn("augmenter « limite »", self.outil("chercher_oeuvres", limite=20)["remarque"])
        suite = self.outil("chercher_oeuvres", limite=100, decalage=100)
        self.assertEqual([o["titre"] for o in suite["oeuvres"]], ["Valse lente"])
        self.assertNotIn("remarque", suite)
        self.assertIn("decalage", self.erreur("chercher_oeuvres", decalage=-1))


class VoirOeuvreTests(BibliothequeDEssai, TestCase):
    def test_fiche_complete(self):
        self.setlist()
        fiche = self.outil("voir_oeuvre", uuid=str(self.marche.uuid))
        self.assertEqual(fiche["titre"], "Marche des Volontaires")
        self.assertEqual(fiche["duree"], "4 min 35")
        self.assertEqual(len(fiche["parties"]), 1)
        partie = fiche["parties"][0]
        self.assertEqual(partie["uuid"], str(self.clarinette.uuid))
        self.assertEqual(partie["instrument"], "Clarinette")
        self.assertEqual(partie["pages"], 2)
        self.assertEqual(fiche["formations"][0]["statut"], "actuel")
        self.assertEqual(fiche["setlists"][0]["titre"], "Concert de printemps")
        par_compte = {ligne["compte"]: ligne for ligne in fiche["ma_partie"]}
        self.assertEqual(par_compte["camille"]["contextes"][0]["partie"]["uuid"], str(self.clarinette.uuid))
        self.assertIsNone(par_compte["sacha"]["contextes"][0]["partie"])
        self.assertEqual(par_compte["sacha"]["contextes"][1]["formation"], "Harmonie municipale")

    def test_oeuvre_sans_partie_et_uuid_invente(self):
        fiche = self.outil("voir_oeuvre", uuid=str(self.valse.uuid))
        self.assertIn("à numériser", fiche["remarque"])
        self.assertIn("n'est pas un uuid", self.erreur("voir_oeuvre", uuid="marche-des-volontaires"))
        self.assertIn("Aucune œuvre", self.erreur("voir_oeuvre", uuid="00000000-0000-4000-8000-000000000000"))

    # CC-04 : la remarque dit la vérité sur la corbeille et sur « Il me manque ».

    def test_oeuvre_a_la_corbeille(self):
        from bibliotheque import corbeille

        corbeille.mettre_a_la_corbeille(self.marche, par=self.camille, via="web")
        fiche = self.outil("voir_oeuvre", uuid=str(self.marche.uuid))
        self.assertTrue(fiche["a_la_corbeille"])
        self.assertIn("Cette œuvre est à la corbeille avec sa partie", fiche["remarque"])
        self.assertIn("restaurer depuis la page Corbeille", fiche["remarque"])
        self.assertNotIn("Il me manque", fiche["remarque"])
        self.assertNotIn("numériser", fiche["remarque"])

    def test_parties_a_la_corbeille_seulement(self):
        from bibliotheque import corbeille

        corbeille.mettre_a_la_corbeille(self.clarinette, par=self.camille, via="web")
        fiche = self.outil("voir_oeuvre", uuid=str(self.marche.uuid))
        self.assertIn("Sa partie est à la corbeille", fiche["remarque"])
        self.assertIn("ou numériser de nouvelles parties", fiche["remarque"])

    def test_sans_partie_hors_de_tout_repertoire(self):
        fiche = self.outil("voir_oeuvre", uuid=str(self.valse.uuid))
        self.assertEqual(fiche["remarque"], "Aucune partie : cette œuvre est à numériser.")

    def test_sans_partie_au_repertoire_d_une_formation(self):
        Repertoire(ensemble=self.harmonie, oeuvre=self.valse, statut=Repertoire.Statut.ACTUEL).save()
        fiche = self.outil("voir_oeuvre", uuid=str(self.valse.uuid))
        self.assertIn("à numériser", fiche["remarque"])
        self.assertIn("elle apparaît dans « Il me manque » de camille et de sacha", fiche["remarque"])
        # Même calcul que l'outil manquants.
        self.assertIn("Valse lente", [o["titre"] for o in self.outil("manquants")["oeuvres"]])


class ModifierOeuvreTests(BibliothequeDEssai, TestCase):
    def test_modification_tracee(self):
        revision = self.marche.revision
        resultat = self.outil(
            "modifier_oeuvre",
            uuid=str(self.marche.uuid),
            champs={"arrangeur": "  Jean   Dupont ", "duree_secondes": "3:05", "etiquettes": ["marche", "défilé", "marche"]},
        )
        self.assertIn("arrangeur", resultat["fait"])
        self.marche.refresh_from_db()
        self.assertEqual(self.marche.arrangeur, "Jean Dupont")
        self.assertEqual(self.marche.duree_secondes, 185)
        self.assertEqual(self.marche.etiquettes, ["marche", "défilé"])
        self.assertGreater(self.marche.revision, revision)  # la tablette recevra le changement
        ligne = self.lignes_claude("modifier").get()
        self.assertEqual(ligne.utilisateur, self.camille)
        self.assertEqual(ligne.objet_uuid, self.marche.uuid)
        self.assertEqual(ligne.details["avant"]["duree_secondes"], 275)
        self.assertEqual(ligne.details["apres"]["duree_secondes"], 185)

    def test_rien_ne_change(self):
        revision = self.marche.revision
        resultat = self.outil("modifier_oeuvre", uuid=str(self.marche.uuid), champs={"compositeur": "Louis Ganne"})
        self.assertIn("Rien n'a changé", resultat["fait"])
        self.marche.refresh_from_db()
        self.assertEqual(self.marche.revision, revision)
        self.assertFalse(self.lignes_claude().exists())

    def test_refus(self):
        uuid = str(self.marche.uuid)
        self.assertIn("non modifiable", self.erreur("modifier_oeuvre", uuid=uuid, champs={"supprime": True}))
        self.assertIn("vide", self.erreur("modifier_oeuvre", uuid=uuid, champs={"titre": "  "}))
        self.assertIn("annee", self.erreur("modifier_oeuvre", uuid=uuid, champs={"annee": "vers 1900"}))
        self.assertIn("duree", self.erreur("modifier_oeuvre", uuid=uuid, champs={"duree_secondes": "long"}))
        self.assertIn("champs", self.erreur("modifier_oeuvre", uuid=uuid, champs={}))
        self.assertIn("300", self.erreur("modifier_oeuvre", uuid=uuid, champs={"titre": "x" * 301}))
        self.marche.refresh_from_db()
        self.assertEqual(self.marche.titre, "Marche des Volontaires")

    def test_titre_change_planifie_le_rangement(self):
        self.outil("modifier_oeuvre", uuid=str(self.marche.uuid), champs={"titre": "Marche des volontaires"})
        self.assertTrue(Tache.objects.filter(type="renommer_fichiers", etat=Tache.Etat.ATTENTE).exists())


class ModifierPartieTests(BibliothequeDEssai, TestCase):
    def rangements_en_attente(self):
        return Tache.objects.filter(type="renommer_fichiers", etat=Tache.Etat.ATTENTE).count()

    def test_une_seule_tache_de_rangement_en_attente(self):
        """
        Chaque correction d'un nom (tonalité, pupitre...) demande de ranger les fichiers. Une seule tâche
        en attente suffit (elle range tout) : 30 corrections ne doivent pas en planifier 30, qui
        passeraient chacune sur toute la bibliothèque avant l'analyse des imports (CC-05).
        """
        uuid = str(self.clarinette.uuid)
        self.outil("modifier_partie", uuid=uuid, champs={"tonalite": "Ré majeur"})
        self.outil("modifier_partie", uuid=uuid, champs={"pupitre": "2"})
        self.assertEqual(self.rangements_en_attente(), 1)
        # Un titre changé ensuite ne demande pas une seconde tâche non plus.
        self.outil("modifier_oeuvre", uuid=str(self.marche.uuid), champs={"titre": "Marche des volontaires"})
        self.assertEqual(self.rangements_en_attente(), 1)

    def test_une_tache_deja_en_cours_ne_compte_pas(self):
        """Une tâche en cours a pu passer le fichier avant la correction : une nouvelle est planifiée."""
        uuid = str(self.clarinette.uuid)
        self.outil("modifier_partie", uuid=uuid, champs={"tonalite": "Ré majeur"})
        tache = Tache.objects.get(type="renommer_fichiers")
        tache.etat = Tache.Etat.EN_COURS
        tache.save()
        self.outil("modifier_partie", uuid=uuid, champs={"pupitre": "2"})
        self.assertEqual(self.rangements_en_attente(), 1)
        self.assertEqual(Tache.objects.filter(type="renommer_fichiers").count(), 2)

    def test_modification_tracee(self):
        uuid = str(self.clarinette.uuid)
        resultat = self.outil(
            "modifier_partie", uuid=uuid, champs={"instrument": "sax alto", "transposition": "mib", "pupitre": "2", "ordre_lecture": "1-2, 1"}
        )
        self.assertEqual(resultat["partie"]["instrument"], "Saxophone alto")
        self.assertEqual(resultat["partie"]["ordre_lecture"], "1-2, 1")
        self.clarinette.refresh_from_db()
        self.assertEqual(self.clarinette.instrument.nom, "Saxophone alto")
        self.assertEqual(self.clarinette.ordre_lecture, [0, 1, 0])
        ligne = self.lignes_claude("modifier").get()
        self.assertEqual(ligne.details["avant"]["instrument"], "Clarinette")
        self.assertEqual(ligne.details["apres"]["ordre_lecture"], "1-2, 1")
        # Retour à l'ordre naturel et au libellé automatique.
        self.outil("modifier_partie", uuid=uuid, champs={"ordre_lecture": "", "libelle": ""})
        self.clarinette.refresh_from_db()
        self.assertIsNone(self.clarinette.ordre_lecture)

    def test_refus(self):
        uuid = str(self.clarinette.uuid)
        self.assertIn("inconnue", self.erreur("modifier_partie", uuid=uuid, champs={"transposition": "si bémol"}))
        self.assertIn("inconnu", self.erreur("modifier_partie", uuid=uuid, champs={"type": "symphonie"}))
        self.assertIn("inconnu", self.erreur("modifier_partie", uuid=uuid, champs={"instrument": "Thérémine magique"}))
        self.assertIn("3", self.erreur("modifier_partie", uuid=uuid, champs={"ordre_lecture": "1-3"}))
        self.assertIn("non modifiable", self.erreur("modifier_partie", uuid=uuid, champs={"fichier": "x.pdf"}))
        self.assertFalse(self.lignes_claude().exists())

    def test_ordre_de_lecture_en_pages_a_partir_de_1(self):
        """
        Les consignes disent « pages à partir de 0 dans les outils » : ordre_lecture fait exception (il
        s'écrit comme dans l'appli, pages à partir de 1). Sans le dire, Claude annoncerait des pages
        décalées, ou décalerait un ordre de lecture à l'écriture (les reprises tomberaient faux sur scène).
        """
        from connecteur import mcp

        consigne = " ".join(mcp.INSTRUCTIONS.split())
        self.assertIn("sauf ordre_lecture", consigne)
        self.assertIn("pages à partir de 1, sans conversion", consigne)
        self.outil("modifier_partie", uuid=str(self.clarinette.uuid), champs={"ordre_lecture": "1-2, 1-2"})
        partie = self.outil("voir_oeuvre", uuid=str(self.marche.uuid))["parties"][0]
        self.assertEqual(partie["ordre_lecture"], "1-2, 1-2")
        self.assertIn("à partir de 1", partie["ordre_lecture_pages"])

    def reglages_poses(self):
        """Deux pages déjà réglées par une personne et mesurées par l'analyse."""
        page = {"rognage": [0.1, 0.1, 0.9, 0.9], "rognage_auto": [0.05, 0.05, 0.95, 0.95], "coupure": 0.4, "coupure_auto": 0.5}
        self.clarinette.pages = [{"rotation": 0, **page}, {"rotation": 180, **page}]
        self.clarinette.save()
        return page

    def test_tourner_toutes_les_pages(self):
        page, uuid = self.reglages_poses(), str(self.clarinette.uuid)
        revision = self.clarinette.revision
        resultat = self.outil("modifier_partie", uuid=uuid, champs={"rotation": 90})
        self.assertIn("modifiée : rotation", resultat["fait"])
        self.assertEqual(resultat["rotations"], [90, 90])
        self.clarinette.refresh_from_db()
        # Comme « Pivoter la page » du lecteur web : seule la rotation change, le rognage tourne avec la page.
        self.assertEqual(self.clarinette.pages, [{"rotation": 90, **page}] * 2)
        self.assertGreater(self.clarinette.revision, revision)  # la tablette recevra le changement
        ligne = self.lignes_claude("modifier").get()
        self.assertEqual((ligne.utilisateur, ligne.objet_uuid), (self.camille, self.clarinette.uuid))
        self.assertEqual(ligne.details, {"avant": {"rotation": {"0": 0, "1": 180}}, "apres": {"rotation": {"0": 90, "1": 90}}})
        self.assertIn("rotation : pages 1-2 à 90°", ligne.resume)
        self.assertEqual(self.rangements_en_attente(), 0)  # aucun nom de fichier ne change
        # Redemandée : c'est l'orientation finale, pas un quart de tour de plus.
        self.assertIn("Rien n'a changé", self.outil("modifier_partie", uuid=uuid, champs={"rotation": 90})["fait"])
        self.assertEqual(self.lignes_claude("modifier").count(), 1)

    def test_tourner_une_page_et_corriger_la_fiche(self):
        self.reglages_poses()
        resultat = self.outil("modifier_partie", uuid=str(self.clarinette.uuid), champs={"pupitre": "2", "rotation": {"1": 270}})
        self.assertIn("modifiée : pupitre, rotation", resultat["fait"])
        self.assertEqual(resultat["rotations"], [0, 270])
        self.clarinette.refresh_from_db()
        self.assertEqual((self.clarinette.pupitre, [page["rotation"] for page in self.clarinette.pages]), ("2", [0, 270]))
        resume = self.lignes_claude("modifier").filter(resume__contains="rotation").get().resume
        self.assertIn("rotation : page 2 à 270°", resume)

    def test_rotation_refusee(self):
        self.reglages_poses()
        uuid, avant = str(self.clarinette.uuid), self.clarinette.pages
        for valeur in (45, "90", True, None, -90, 90.0, [90], {}, {"0": 45}, {"0": None}, {"page 1": 90}, {"-1": 90}):
            with self.subTest(valeur=valeur):
                self.assertIn("0, 90, 180 ou 270", self.erreur("modifier_partie", uuid=uuid, champs={"rotation": valeur}))
        self.assertIn("de 0 à 1", self.erreur("modifier_partie", uuid=uuid, champs={"pupitre": "3", "rotation": {"2": 90}}))
        self.clarinette.refresh_from_db()
        self.assertEqual((self.clarinette.pages, self.clarinette.pupitre), (avant, "1"))
        self.assertFalse(self.lignes_claude().exists())

    def test_la_rotation_est_dans_la_description(self):
        from connecteur import mcp

        description = mcp_outils.OUTILS["modifier_partie"][0]["description"]
        self.assertIn("rotation (0, 90, 180 ou 270", description)
        self.assertIn("voir_page", description)
        # Et là où Claude lit d'abord ce qu'il peut corriger.
        self.assertIn("rotation des pages affichées couchées ou à l'envers", " ".join(mcp.INSTRUCTIONS.split()))


# ---------------------------------------------------------------------------
# Formations et répertoires
# ---------------------------------------------------------------------------


class EnsemblesTests(BibliothequeDEssai, TestCase):
    def test_lister_ensembles(self):
        formations = self.outil("lister_ensembles")["formations"]
        self.assertEqual(len(formations), 1)
        harmonie = formations[0]
        self.assertEqual(harmonie["nom"], "Harmonie municipale")
        self.assertEqual({m["compte"] for m in harmonie["membres"]}, {"camille", "sacha"})
        self.assertEqual(harmonie["repertoire"], {"actuel": 1, "a_travailler": 0})

    def test_voir_ensemble(self):
        self.setlist()
        fiche = self.outil("voir_ensemble", uuid=str(self.harmonie.uuid))
        self.assertEqual(fiche["repertoire"][0]["titre"], "Marche des Volontaires")
        self.assertEqual(fiche["repertoire"][0]["sans_partie_pour"], ["sacha"])
        self.assertEqual(fiche["setlists_a_venir"][0]["titre"], "Concert de printemps")
        self.assertEqual(self.outil("voir_ensemble", uuid="Harmonie municipale")["uuid"], str(self.harmonie.uuid))


class ModifierRepertoireTests(BibliothequeDEssai, TestCase):
    def test_ajouter_changer_retirer_remettre(self):
        arguments = {"ensemble": "Harmonie municipale", "oeuvre": str(self.valse.uuid)}
        self.assertIn("ajoutée", self.outil("modifier_repertoire", statut="a_travailler", **arguments)["fait"])
        ligne = Repertoire.objets_actifs.get(ensemble=self.harmonie, oeuvre=self.valse)
        self.assertEqual(ligne.statut, "a_travailler")
        self.assertIn("Rien n'a changé", self.outil("modifier_repertoire", statut="a_travailler", **arguments)["fait"])
        self.assertIn("passe à", self.outil("modifier_repertoire", statut="actuel", **arguments)["fait"])
        fait = self.outil("modifier_repertoire", statut="retirer", **arguments)["fait"]
        self.assertIn("retirée", fait)
        # La page Corbeille ne montre pas les lignes de répertoire : la réponse ne doit pas y envoyer.
        self.assertNotIn("corbeille", fait)
        self.assertIn("reste dans la bibliothèque", fait)
        self.assertIn("modifier_repertoire", fait)
        description = mcp_outils.OUTILS["modifier_repertoire"][0]["description"]
        self.assertNotIn("restaurable", description)
        ligne.refresh_from_db()
        self.assertTrue(ligne.supprime)  # mise à la corbeille, jamais effacée
        self.assertIn("rien à retirer", self.outil("modifier_repertoire", statut="retirer", **arguments)["fait"])
        # Remettre l'œuvre réactive la même ligne (§4.0.4).
        self.outil("modifier_repertoire", statut="a_travailler", **arguments)
        self.assertEqual(Repertoire.objects.filter(ensemble=self.harmonie, oeuvre=self.valse).count(), 1)
        ligne.refresh_from_db()
        self.assertFalse(ligne.supprime)
        self.assertEqual(ligne.statut, "a_travailler")
        actions = list(self.lignes_claude().order_by("id").values_list("action", flat=True))
        self.assertEqual(actions[0], "ajouter_repertoire")
        self.assertEqual(actions[-1], "ajouter_repertoire")
        self.assertEqual(len(actions), 4)

    def test_retirer_avant_un_concert_demande_l_accord(self):
        """Un simple utilisateur y perdrait le morceau : rien n'est fait avant l'accord de la personne (§4.7)."""
        dominique = creer_compte("dominique", administrateur=False)
        droits.ouvrir_formation(dominique, self.harmonie)
        concert = self.setlist(ensemble=self.harmonie)
        arguments = {"ensemble": "Harmonie municipale", "oeuvre": str(self.marche.uuid), "statut": "retirer"}
        # Setlist d'un administrateur : elle ouvre le morceau à elle seule, donc aucune question ; on le remet.
        self.assertIn("retirée", self.outil("modifier_repertoire", **arguments)["fait"])
        self.outil("modifier_repertoire", **arguments | {"statut": "actuel"})
        concert.proprietaire = dominique
        concert.save()

        reponse = self.outil("modifier_repertoire", **arguments)
        self.assertTrue(reponse["a_confirmer"])
        self.assertEqual(reponse["fait"], "Rien n'a été fait.")
        self.assertIn("confirmer=true", reponse["consigne"])
        self.assertEqual(
            reponse["setlists_a_venir"],
            [{
                "titre": concert.titre, "date": concert.date.isoformat(), "formation": "Harmonie municipale",
                "consequence": "« Marche des Volontaires » ne sera plus visible pour dominique.",
            }],
        )  # fmt: skip
        ligne = Repertoire.objects.get(ensemble=self.harmonie, oeuvre=self.marche)
        self.assertFalse(ligne.supprime)
        self.assertIn("retirée", self.outil("modifier_repertoire", confirmer=True, **arguments)["fait"])
        ligne.refresh_from_db()
        self.assertTrue(ligne.supprime)

    def test_refus(self):
        self.assertIn(
            "valeurs permises",
            self.erreur("modifier_repertoire", ensemble="Harmonie municipale", oeuvre=str(self.valse.uuid), statut="joue"),
        )
        self.assertIn(
            "inconnue", self.erreur("modifier_repertoire", ensemble="Fanfare", oeuvre=str(self.valse.uuid), statut="actuel")
        )

    def test_archiver_pour_la_personne_connectee(self):
        """« archive_pour_moi » : comme le bouton Archiver du site, pour elle seule ; le statut ne bouge pas."""
        arguments = {"ensemble": "Harmonie municipale", "oeuvre": str(self.marche.uuid)}
        self.assertIn("archivée pour camille", self.outil("modifier_repertoire", archive_pour_moi=True, **arguments)["fait"])
        self.assertEqual(Repertoire.objets_actifs.get(oeuvre=self.marche).statut, "actuel")
        self.assertEqual(self.lignes_claude("archiver_morceau").get().utilisateur, self.camille)
        self.assertEqual(self.archivee(), [True, True, True, 1])
        self.assertIn("Rien n'a changé", self.outil("modifier_repertoire", archive_pour_moi=True, **arguments)["fait"])
        self.assertEqual(self.lignes_claude("archiver_morceau").count(), 1)
        self.compte = self.sacha
        self.assertEqual(self.archivee(), [False, False, False, 0])
        self.compte = self.camille
        self.assertIn("en cours pour camille", self.outil("modifier_repertoire", archive_pour_moi=False, **arguments)["fait"])
        self.assertEqual(self.archivee(), [False, False, False, 0])

    def archivee(self):
        """Ce que disent les quatre outils de lecture, pour le compte connecté."""
        ensemble = self.outil("voir_ensemble", uuid=str(self.harmonie.uuid))
        fiche = self.outil("voir_oeuvre", uuid=str(self.marche.uuid))
        cherchee = self.outil("chercher_oeuvres", texte="Volontaires")["oeuvres"][0]
        lignes = (ensemble["repertoire"][0], fiche["formations"][0], cherchee["formations"][0])
        return [ligne.get("archive_pour_moi", False) for ligne in lignes] + [
            self.outil("lister_ensembles")["formations"][0]["archives_pour_moi"]
        ]

    def test_archiver_et_changer_le_statut_a_la_fois(self):
        fait = self.outil(
            "modifier_repertoire", ensemble="Harmonie municipale", oeuvre=str(self.valse.uuid), statut="a_travailler", archive_pour_moi=True
        )["fait"]
        self.assertIn("ajoutée au répertoire", fait)
        self.assertIn("archivée pour camille", fait)

    def test_archiver_refuse(self):
        arguments = {"ensemble": "Harmonie municipale", "oeuvre": str(self.valse.uuid)}
        self.assertIn("n'est pas au répertoire", self.erreur("modifier_repertoire", archive_pour_moi=True, **arguments))
        self.assertIn("l'un ou l'autre", self.erreur("modifier_repertoire", archive_pour_moi=True, statut="retirer", **arguments))
        self.assertIn("Donner « statut »", self.erreur("modifier_repertoire", **arguments))
        self.assertFalse(self.lignes_claude().exists())


# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------


def analyse_douteuse(nb_pages=2):
    """Page 0 bien lue ; page 1 : instrument lu avec une confiance basse (à regarder)."""
    return analyse_ecrite(
        nb_pages,
        {
            0: {
                "instrument": {"nom": "Clarinette", "transposition": "sib", "pupitre": "1", "cle": "sol", "texte": "Clarinette en Sib 1", "confiance": 0.92},
                "entete": "Clarinette en Sib 1 | Marche des Volontaires | Louis Ganne",
                "blocs": [{"zone": "entete", "texte": "Clarinette en Sib 1", "boite": [0.06, 0.04, 0.3, 0.06], "hauteur": 0.01, "confiance": 0.93, "source": "pdf"}],
                "titre": "Marche des Volontaires",
                "debut_probable": 0.9,
            },
            1: {"instrument": {"nom": "Clarinette", "texte": "Cl", "confiance": 0.3}},
        },
    )


class ImportsTests(BibliothequeDEssai, TestCase):
    def test_lister_imports(self):
        imp = self.import_a_verifier()
        valide = self.import_a_verifier(pdf_partie(2, graine=3), nom="Ancien.pdf", etat=Import.Etat.VALIDE)
        liste = self.outil("lister_imports")
        self.assertEqual(liste["total"], 1)
        resume = liste["imports"][0]
        self.assertEqual(resume["uuid"], str(imp.uuid))
        self.assertTrue(resume["sur"])
        self.assertEqual(self.outil("lister_imports", etat="valide")["imports"][0]["uuid"], str(valide.uuid))
        self.assertEqual(self.outil("lister_imports", etat="erreur")["total"], 0)
        self.assertIn("valeurs permises", self.erreur("lister_imports", etat="perdu"))

    def imports_nombreux(self):
        """52 imports à vérifier déposés il y a une semaine, puis 1 scanné hier (CC-02)."""
        il_y_a_une_semaine = timezone.now() - datetime.timedelta(days=7)
        contenu = pdf_partie(2)
        for numero in range(52):
            imp = self.import_a_verifier(contenu, nom=f"Archive {numero:02d}.pdf")
            imp.cree_le = il_y_a_une_semaine + datetime.timedelta(minutes=numero)
            imp.save(update_fields=["cree_le"])
        hier = timezone.localdate() - datetime.timedelta(days=1)
        scan = self.import_a_verifier(contenu, nom="Scan d'hier.pdf")
        scan.cree_le = timezone.make_aware(datetime.datetime.combine(hier, datetime.time(15, 0)))
        scan.save(update_fields=["cree_le"])
        return scan, hier

    def test_imports_d_hier_avec_plus_de_50_en_attente(self):
        scan, hier = self.imports_nombreux()
        # Sans paramètre : les 50 plus anciens (une file d'attente), et la remarque dit comment voir la suite.
        liste = self.outil("lister_imports")
        self.assertEqual((liste["total"], len(liste["imports"])), (53, 50))
        self.assertNotIn(str(scan.uuid), [i["uuid"] for i in liste["imports"]])
        self.assertIn("decalage=50", liste["remarque"])
        self.assertIn("depuis=", liste["remarque"])
        # « Range les partitions importées hier » : depuis=<hier> donne exactement celui d'hier.
        hier_seulement = self.outil("lister_imports", depuis=hier.isoformat())
        self.assertEqual([i["uuid"] for i in hier_seulement["imports"]], [str(scan.uuid)])
        self.assertEqual(hier_seulement["total"], 1)
        self.assertNotIn("remarque", hier_seulement)
        # decalage=50 : les 3 suivants, dont celui d'hier en dernier.
        suite = self.outil("lister_imports", decalage=50)
        self.assertEqual(len(suite["imports"]), 3)
        self.assertEqual(suite["imports"][-1]["uuid"], str(scan.uuid))
        self.assertEqual(suite["total"], 53)
        self.assertNotIn("remarque", suite)
        # Valeurs refusées, avec un message clair.
        self.assertIn("decalage", self.erreur("lister_imports", decalage=-1))
        self.assertIn("AAAA-MM-JJ", self.erreur("lister_imports", depuis="hier"))
        self.assertIn("Aucun import", self.outil("lister_imports", decalage=60)["remarque"])

    def test_voir_import(self):
        imp = self.import_a_verifier(analyse=analyse_douteuse())
        detail = self.outil("voir_import", uuid=str(imp.uuid))
        self.assertEqual(detail["proposition"]["segments"][0]["debut"], 0)
        self.assertEqual(detail["a_regarder"], [0, 1])
        self.assertEqual(detail["lecture_des_pages"][0]["instrument_lu"]["texte"], "Clarinette en Sib 1")
        self.assertEqual(detail["lecture_des_pages"][0]["titre"], "Marche des Volontaires")
        ferait = detail["ce_que_ferait_la_validation"]
        self.assertEqual(ferait["parties"], 1)
        self.assertEqual(ferait["oeuvres"][0]["parties"][0]["pages"], "p. 1 à 2")
        self.assertEqual(ferait["oeuvres"][0]["parties"][0]["libelle"], "Clarinette en Si♭ 1")
        # Aucun chemin du NAS ni de la bibliothèque dans la réponse.
        self.assertNotIn(str(self.dossier_temporaire), json.dumps(detail, ensure_ascii=False))


    def test_voir_import_page_a_deux_parties(self):
        analyse = analyse_douteuse()
        analyse["pages"][0]["seconde_partie"] = {"nom": "Saxophone baryton", "texte": "Eb Baritone Sax",
                                                 "titre": "Marche des Volontaires"}
        detail = self.outil("voir_import", uuid=str(self.import_a_verifier(analyse=analyse).uuid))
        self.assertIn("Eb Baritone Sax", detail["lecture_des_pages"][0]["seconde_partie"])
        self.assertNotIn("seconde_partie", detail["lecture_des_pages"][1])


class VoirEntetesTests(BibliothequeDEssai, TestCase):
    def test_debuts_et_pages_douteuses(self):
        imp = self.import_a_verifier(analyse=analyse_douteuse())
        resultat = self.appel("voir_entetes", uuid=str(imp.uuid))
        self.assertFalse(resultat["isError"])
        donnees = json.loads(resultat["content"][0]["text"])
        self.assertEqual([page["page"] for page in donnees["pages"]], [0, 1])
        self.assertEqual(donnees["pages"][0]["debut_du_segment"]["libelle_propose"], "Clarinette en Si♭ 1")
        self.assertEqual(donnees["pages"][0]["blocs_lus"][0]["texte"], "Clarinette en Sib 1")
        octets = self.images(resultat)
        self.assertEqual(len(octets), 2)
        for image in octets:
            self.assertTrue(image.startswith(JPEG))
            self.assertLessEqual(len(image), images.OCTETS_MAX_ENTETE)
        # Une légende avant chaque image.
        self.assertEqual([c["type"] for c in resultat["content"]], ["text", "text", "image", "text", "image"])
        # Bande calculée une fois, puis lue dans le cache.
        cache = list((Path(self.donnees) / "cache" / "entetes").glob("*/*.jpg"))
        self.assertEqual(len(cache), 2)
        self.assertEqual(self.images(self.appel("voir_entetes", uuid=str(imp.uuid))), octets)

    def test_bande_d_en_tete_de_1000_pixels(self):
        imp = self.import_a_verifier()
        image = Image.open(io.BytesIO(self.images(self.appel("voir_entetes", uuid=str(imp.uuid), pages=[0]))[0]))
        self.assertEqual(image.width, images.LARGEUR_ENTETE)
        self.assertLess(image.height, image.width / 2)  # une bande, pas la page entière

    def test_pages_choisies_et_limite(self):
        imp = self.import_a_verifier(pdf_partie(14), nom="Long.pdf")
        resultat = self.appel("voir_entetes", uuid=str(imp.uuid), pages=list(range(14)))
        donnees = json.loads(resultat["content"][0]["text"])
        self.assertEqual(len(self.images(resultat)), mcp_outils.ENTETES_MAX)
        self.assertEqual(donnees["pages_restantes"], [12, 13])
        self.assertIn("hors du document", self.erreur("voir_entetes", uuid=str(imp.uuid), pages=[14]))
        self.assertIn("debuts", self.erreur("voir_entetes", uuid=str(imp.uuid), pages="toutes"))

    def test_import_illisible(self):
        imp = Import.objects.create(source=Import.Source.WEB, nom_origine="Casse.pdf", etat=Import.Etat.ERREUR)
        self.assertIn("pas encore lisible", self.erreur("voir_entetes", uuid=str(imp.uuid)))


class VoirPageTests(BibliothequeDEssai, TestCase):
    def test_page_d_un_import_et_d_une_partie(self):
        imp = self.import_a_verifier()
        resultat = self.appel("voir_page", uuid=str(imp.uuid), page=1)
        self.assertFalse(resultat["isError"])
        image = self.images(resultat)[0]
        self.assertLessEqual(len(image), images.OCTETS_MAX_PAGE)
        self.assertEqual(Image.open(io.BytesIO(image)).width, 800)
        resultat = self.appel("voir_page", uuid=str(self.clarinette.uuid), page=0, largeur=400)
        donnees = json.loads(resultat["content"][0]["text"])
        self.assertEqual(donnees["libelle"], "Marche des Volontaires – Clarinette en Si♭ 1")
        self.assertEqual(Image.open(io.BytesIO(self.images(resultat)[0])).width, 400)

    def test_la_rotation_corrigee_se_voit(self):
        """Tourner par modifier_partie, puis regarder : l'image est la page d'avant tournée dans le sens horaire."""
        def page_montree():
            resultat = self.appel("voir_page", uuid=str(self.clarinette.uuid), page=0, largeur=400)
            image = Image.open(io.BytesIO(self.images(resultat)[0])).convert("L")
            return json.loads(resultat["content"][0]["text"])["rotation"], image

        rotation, droite = page_montree()
        self.assertEqual((rotation, droite.width < droite.height), (0, True))
        self.outil("modifier_partie", uuid=str(self.clarinette.uuid), champs={"rotation": {"0": 90}})
        rotation, tournee = page_montree()
        self.assertEqual((rotation, tournee.width > tournee.height), (90, True))

        def ecart(image, autre):
            autre = autre.resize(image.size)
            return sum(abs(a - b) for a, b in zip(image.tobytes(), autre.tobytes(), strict=True))

        horaire, inverse = droite.transpose(Image.Transpose.ROTATE_270), droite.transpose(Image.Transpose.ROTATE_90)
        self.assertLess(ecart(tournee, horaire), ecart(tournee, inverse))

    def test_refus(self):
        Fichier.objects.filter(pk=self.fichier.pk).update(etat=Fichier.Etat.MANQUANT)
        self.assertIn("ne peut pas être lu", self.erreur("voir_page", uuid=str(self.clarinette.uuid), page=0))
        self.assertIn("ne peut pas être lu", self.erreur("lire_texte_page", uuid=str(self.clarinette.uuid), page=0))
        Fichier.objects.filter(pk=self.fichier.pk).update(etat=Fichier.Etat.OK)
        self.assertIn("valeurs permises", self.erreur("voir_page", uuid=str(self.clarinette.uuid), page=0, largeur=5000))
        self.assertIn("hors du document", self.erreur("voir_page", uuid=str(self.clarinette.uuid), page=2))
        self.assertIn("Ni import ni partie", self.erreur("voir_page", uuid=str(self.marche.uuid), page=0))


class LireTextePageTests(BibliothequeDEssai, TestCase):
    def test_texte_du_pdf(self):
        imp = self.import_a_verifier(analyse=analyse_douteuse())
        texte = self.outil("lire_texte_page", uuid=str(imp.uuid), page=0)
        self.assertEqual(texte["source_texte"], "pdf")
        self.assertIn("Marche des Volontaires", texte["texte"])
        self.assertIn("Louis Ganne", texte["texte"])
        self.assertEqual(texte["entete_lu_par_l_analyse"], "Clarinette en Sib 1 | Marche des Volontaires | Louis Ganne")
        texte = self.outil("lire_texte_page", uuid=str(self.clarinette.uuid), page=1)
        self.assertIn("Clarinette en Sib 1", texte["texte"])

    def test_ocr_pleine_page_a_la_demande(self):
        exiger_tesseract(self)
        imp = self.import_a_verifier()
        texte = self.outil("lire_texte_page", uuid=str(imp.uuid), page=0, forcer_ocr=True)
        self.assertEqual(texte["source_texte"], "ocr_page")
        self.assertIn("Volontaires", texte["texte"])
        self.assertTrue(list((Path(self.donnees) / "cache" / "textes").glob("*/0-r0.json")))

    def test_couche_de_texte_jugee_fausse_par_l_analyse(self):
        from importation import ocr

        analyse = analyse_ecrite(2, {0: {"source_texte": "ocr", "qualite_texte_pdf": 0.2}})
        imp = self.import_a_verifier(analyse=analyse)
        # Le texte du PDF n'est pas repris : la page est relue (ici sans Tesseract, d'où le refus).
        with mock.patch.object(ocr, "tesseract_disponible", return_value=False):
            self.assertIn("Tesseract", self.erreur("lire_texte_page", uuid=str(imp.uuid), page=0))
        self.assertEqual(self.outil("lire_texte_page", uuid=str(imp.uuid), page=1)["source_texte"], "pdf")

    def test_sans_tesseract(self):
        from importation import ocr

        imp = self.import_a_verifier()
        with mock.patch.object(ocr, "tesseract_disponible", return_value=False):
            self.assertIn("Tesseract", self.erreur("lire_texte_page", uuid=str(imp.uuid), page=0, forcer_ocr=True))


class CorrigerImportTests(BibliothequeDEssai, TestCase):
    def test_correction_enregistree_et_tracee(self):
        imp = self.import_a_verifier(pdf_partie(3), nom="Deux parties.pdf")
        nouvelle = proposition(
            oeuvres=[oeuvre_proposee(existante=str(self.marche.uuid))],
            segments=[segment_propose(0, 0, instrument="Trompette", transposition="sib", pupitre=""), segment_propose(2, 2)],
        )
        resultat = self.outil("corriger_import", uuid=str(imp.uuid), proposition=nouvelle)
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)  # rien n'est encore rangé
        self.assertEqual(imp.proposition["segments"][0]["instrument"], "Trompette")
        ferait = resultat["ce_que_ferait_la_validation"]
        self.assertEqual(ferait["oeuvres"][0]["action"], "complète l'œuvre existante")
        self.assertEqual([p["pages"] for p in ferait["oeuvres"][0]["parties"]], ["p. 1", "p. 3"])
        self.assertEqual(ferait["oeuvres"][0]["parties"][0]["libelle"], "Trompette en Si♭")
        self.assertEqual(ferait["pages_ignorees"], ["p. 2"])
        self.assertTrue(self.lignes_claude("corriger_import").filter(objet_uuid=imp.uuid).exists())
        self.assertFalse(Partie.objects.filter(oeuvre=self.marche).exclude(pk=self.clarinette.pk).exists())

    def test_proposition_invalide(self):
        imp = self.import_a_verifier()
        message = self.erreur("corriger_import", uuid=str(imp.uuid), proposition=proposition(segments=[segment_propose(0, 5)]))
        self.assertTrue(message)
        imp.refresh_from_db()
        self.assertEqual(imp.proposition["segments"][0]["fin"], 1)
        self.assertFalse(self.lignes_claude().exists())


class ValiderImportsTests(BibliothequeDEssai, TestCase):
    def test_un_seul_import_est_confie_au_worker(self):
        imp = self.import_a_verifier()
        resultat = self.outil("valider_imports", uuids=[str(imp.uuid)])
        self.assertIn("confié", resultat["fait"])
        tache = Tache.objects.get(type="valider_import")
        self.assertEqual(tache.parametres, {"import": str(imp.uuid), "par": self.camille.pk, "via": "claude"})
        # Le worker range la partie ; la validation est tracée « via Claude ».
        services.executer_validation(imp, par=self.camille, via="claude")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.VALIDE)
        self.assertTrue(self.lignes_claude("valider_import").exists())

    def test_au_dela_d_un_import_il_faut_confirmer(self):
        premier = self.import_a_verifier()
        second = self.import_a_verifier(pdf_partie(2, graine=9), nom="Autre.pdf")
        ecarte = self.import_a_verifier(pdf_partie(2, graine=11), nom="Ecarte.pdf", etat=Import.Etat.ECARTE)
        uuids = [str(premier.uuid), str(second.uuid), str(ecarte.uuid)]
        resultat = self.outil("valider_imports", uuids=uuids)
        self.assertTrue(resultat["a_confirmer"])
        self.assertEqual(len(resultat["imports"]), 2)
        self.assertEqual(resultat["refuses"][0]["nom"], "Ecarte.pdf")
        self.assertFalse(Tache.objects.filter(type="valider_import").exists())  # rien n'a été fait
        resultat = self.outil("valider_imports", uuids=uuids, confirmer=True)
        self.assertEqual(len(resultat["imports"]), 2)
        self.assertEqual(Tache.objects.filter(type="valider_import").count(), 2)
        self.assertIn("raison", resultat["refuses"][0])

    def test_refus(self):
        self.assertIn("au moins un", self.erreur("valider_imports", uuids=[]))
        self.assertIn("Aucun import", self.erreur("valider_imports", uuids=["00000000-0000-4000-8000-000000000000"]))
        self.assertIn("chaque élément", self.erreur("valider_imports", uuids=[1, 2]))
        tout_ecarte = self.import_a_verifier(proposition_=proposition(segments=[segment_propose(0, 1, ecarte=True)]))
        resultat = self.outil("valider_imports", uuids=[str(tout_ecarte.uuid)])
        self.assertIn("Aucun import n'a pu", resultat["fait"])
        self.assertIn("Aucune partie à ranger", resultat["refuses"][0]["raison"])


class EcarterImportTests(BibliothequeDEssai, TestCase):
    def test_ecarter(self):
        imp = self.import_a_verifier()
        original = fichiers.chemin_absolu(imp.originaux[0]["chemin"])
        self.assertIn("écarté", self.outil("ecarter_import", uuid=str(imp.uuid))["fait"])
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.ECARTE)
        self.assertTrue(original.exists())  # l'original reste dans Originaux/
        self.assertTrue(self.lignes_claude("ecarter_import").exists())
        self.assertIn("déjà écarté", self.outil("ecarter_import", uuid=str(imp.uuid))["fait"])

    def test_pendant_la_validation(self):
        imp = self.import_a_verifier()
        services.demander_validation(imp, None, par=self.camille, via="web")
        self.assertIn("en cours", self.erreur("ecarter_import", uuid=str(imp.uuid)))


# ---------------------------------------------------------------------------
# Setlists
# ---------------------------------------------------------------------------


class SetlistsTests(BibliothequeDEssai, TestCase):
    def test_lister_et_voir(self):
        passee = self.setlist("Concert d'hiver", jours=-30)
        prochaine = self.setlist(heure="20:30", lieu="Salle des fêtes")
        a_venir = self.outil("lister_setlists")["setlists"]
        self.assertEqual([s["titre"] for s in a_venir], ["Concert de printemps"])
        self.assertEqual(a_venir[0]["heure"], "20:30")
        toutes = self.outil("lister_setlists", a_venir=False)["setlists"]
        self.assertEqual({s["uuid"] for s in toutes}, {str(passee.uuid), str(prochaine.uuid)})
        fiche = self.outil("voir_setlist", uuid=str(prochaine.uuid))
        element = fiche["elements"][0]
        self.assertEqual(element["oeuvre"]["titre"], "Marche des Volontaires")
        self.assertEqual(element["parties"], {"camille": "Clarinette en Si♭ 1", "sacha": "pas de partie"})
        self.assertEqual(element["duree_cumulee"], "4 min 35")
        self.assertEqual(fiche["sans_partie"], {"camille": 0, "sacha": 1})
        self.assertEqual(fiche["tablettes"], [])

    def setlists_passees(self, nombre=55):
        """« nombre » setlists passées ; la plus ancienne est « Concert de Noël 2024 » (CC-03)."""
        for numero in range(nombre - 1):
            self.setlist(f"Répétition n° {numero + 1}", jours=-(numero + 1))
        return self.setlist("Concert de Noël 2024", jours=-800, lieu="Église Saint-Martin")

    def test_beaucoup_de_setlists_passees(self):
        noel = self.setlists_passees()
        toutes = self.outil("lister_setlists", a_venir=False)
        self.assertEqual((toutes["total"], len(toutes["setlists"])), (55, 50))
        self.assertNotIn(str(noel.uuid), [s["uuid"] for s in toutes["setlists"]])
        # La coupure est dite, avec les moyens d'aller plus loin.
        self.assertIn("50 plus récentes", toutes["remarque"])
        self.assertIn("texte", toutes["remarque"])
        self.assertIn("decalage=50", toutes["remarque"])
        suite = self.outil("lister_setlists", a_venir=False, decalage=50)
        self.assertEqual(len(suite["setlists"]), 5)
        self.assertEqual(suite["setlists"][-1]["uuid"], str(noel.uuid))
        self.assertNotIn("remarque", suite)

    def test_retrouver_une_ancienne_setlist(self):
        noel = self.setlists_passees()
        # « Qu'est-ce qu'on avait joué au concert de Noël 2024 ? » : par le titre (accents, majuscules
        # ignorés), sans avoir à dire a_venir=false.
        for texte in ("Noël 2024", "noel", "saint martin"):
            with self.subTest(texte=texte):
                trouvees = self.outil("lister_setlists", texte=texte)
                self.assertEqual([s["uuid"] for s in trouvees["setlists"]], [str(noel.uuid)])
                self.assertEqual(trouvees["total"], 1)
        # Par les dates.
        jour = noel.date.isoformat()
        self.assertEqual([s["uuid"] for s in self.outil("lister_setlists", jusqu_a=jour)["setlists"]], [str(noel.uuid)])
        recentes = self.outil("lister_setlists", depuis=(timezone.localdate() - datetime.timedelta(days=3)).isoformat())
        self.assertEqual(recentes["total"], 3)
        self.assertIn("Aucune setlist", self.outil("lister_setlists", texte="Carnaval")["remarque"])
        self.assertIn("AAAA-MM-JJ", self.erreur("lister_setlists", depuis="Noël"))
        self.assertIn("decalage", self.erreur("lister_setlists", decalage=-1))
        # Par défaut, toujours seulement celles à venir.
        self.assertEqual(self.outil("lister_setlists")["total"], 0)

    def test_creer_puis_modifier(self):
        resultat = self.outil(
            "enregistrer_setlist",
            titre="Répétition de jeudi",
            ensemble="Harmonie municipale",
            type="repetition",
            date="2027-01-14",
            heure="20:00",
            oeuvres=[str(self.marche.uuid), str(self.valse.uuid)],
        )
        self.assertIn("créée", resultat["fait"])
        setlist = Setlist.objects.get(titre="Répétition de jeudi")
        self.assertEqual(setlist.proprietaire, self.camille)
        self.assertEqual(setlist.ensemble, self.harmonie)
        self.assertEqual([e["oeuvre"] for e in setlist.elements], [str(self.marche.uuid), str(self.valse.uuid)])
        self.assertTrue(all(e.get("cle") for e in setlist.elements))
        self.assertTrue(self.lignes_claude("creer").filter(objet_uuid=setlist.uuid).exists())
        # La fiche renvoyée donne la révision, à redonner pour la modifier ensuite.
        self.assertEqual(resultat["setlist"]["revision"], setlist.revision)
        # Modifier seulement la date, en gardant les éléments.
        resultat = self.outil("enregistrer_setlist", uuid=str(setlist.uuid), revision=setlist.revision, date="2027-01-21")
        self.assertIn("modifiée", resultat["fait"])
        setlist.refresh_from_db()
        self.assertEqual(setlist.date, datetime.date(2027, 1, 21))
        self.assertEqual(len(setlist.elements), 2)
        self.assertEqual(resultat["setlist"]["revision"], setlist.revision)
        # Remettre les éléments dans l'autre ordre, au format complet, avec une pause.
        elements = [setlist.elements[1], {"type": "pause", "texte": "Pause"}, setlist.elements[0]]
        self.outil("enregistrer_setlist", uuid=str(setlist.uuid), revision=setlist.revision, elements=elements)
        setlist.refresh_from_db()
        self.assertEqual([e["type"] for e in setlist.elements], ["oeuvre", "pause", "oeuvre"])
        self.assertIn(
            "Rien n'a changé",
            self.outil("enregistrer_setlist", uuid=str(setlist.uuid), revision=setlist.revision, date="2027-01-21")["fait"],
        )

    def test_refus(self):
        self.assertIn("titre", self.erreur("enregistrer_setlist", oeuvres=[str(self.marche.uuid)]))
        self.assertIn(
            "aucune œuvre active",
            self.erreur("enregistrer_setlist", titre="X", oeuvres=["00000000-0000-4000-8000-000000000000"]),
        )
        self.assertIn("pas un uuid", self.erreur("enregistrer_setlist", titre="X", oeuvres=["Marche des Volontaires"]))
        self.assertIn("AAAA-MM-JJ", self.erreur("enregistrer_setlist", titre="X", date="samedi"))
        self.assertIn("pas les deux", self.erreur("enregistrer_setlist", titre="X", oeuvres=[], elements=[]))
        setlist = self.setlist()
        self.assertIn("Rien à modifier", self.erreur("enregistrer_setlist", uuid=str(setlist.uuid)))
        self.assertIn("Aucune setlist", self.erreur("voir_setlist", uuid="00000000-0000-4000-8000-000000000000"))
        self.assertFalse(Setlist.objects.filter(titre="X").exists())


class SetlistExistanteTests(BibliothequeDEssai, TestCase):
    """
    Modifier une setlist qui existe déjà ne perd rien : « oeuvres » garde la clé, la note et
    « enchaîner » des morceaux déjà là et refuse d'effacer pauses, textes et partitions reçues ; la
    liste de voir_setlist se renvoie telle quelle dans « elements » (aller-retour sans perte).
    """

    def setUp(self):
        super().setUp()
        self.recue = self.import_a_verifier()
        self.complete = setlists.enregistrer_setlist(
            {
                "titre": "Concert",
                "ensemble": self.harmonie,
                "date": timezone.localdate() + datetime.timedelta(days=3),
                "elements": [
                    {"cle": "a", "type": "oeuvre", "oeuvre": str(self.marche.uuid), "note": "reprise au signe", "enchainer": True},
                    {"cle": "b", "type": "pause", "texte": "Entracte"},
                    {"cle": "c", "type": "texte", "texte": "Présentation des musiciens"},
                    {"cle": "d", "type": "fichier", "import": str(self.recue.uuid), "titre": "Africa (reçue)"},
                ],
            },
            par=self.camille,
            via="web",
        )

    def test_oeuvres_refuse_d_effacer_pauses_textes_et_partitions_recues(self):
        message = self.erreur(
            "enregistrer_setlist", uuid=str(self.complete.uuid), revision=self.complete.revision,
            oeuvres=[str(self.marche.uuid), str(self.valse.uuid)],
        )
        self.assertIn("elements", message)
        self.assertIn("voir_setlist", message)
        self.complete.refresh_from_db()
        self.assertEqual([e["cle"] for e in self.complete.elements], ["a", "b", "c", "d"])

    def test_oeuvres_garde_cle_note_et_enchainer(self):
        setlist = setlists.enregistrer_setlist(
            {
                "titre": "Répétition",
                "elements": [
                    {"cle": "m", "type": "oeuvre", "oeuvre": str(self.marche.uuid), "note": "reprise", "enchainer": True},
                    {"cle": "e1", "type": "oeuvre", "oeuvre": str(self.valse.uuid)},
                ],
            },
            par=self.camille,
            via="web",
        )
        africa = creer_oeuvre("Africa")
        resultat = self.outil(
            "enregistrer_setlist", uuid=str(setlist.uuid), revision=setlist.revision, oeuvres=[str(africa.uuid), str(self.marche.uuid)]
        )
        self.assertIn("Valse lente", resultat["fait"])  # le morceau retiré est annoncé
        setlist.refresh_from_db()
        marche = setlist.elements[1]
        self.assertEqual(
            (marche["cle"], marche["note"], marche["enchainer"], marche["oeuvre"]), ("m", "reprise", True, str(self.marche.uuid))
        )
        nouvelle = setlist.elements[0]
        self.assertEqual(nouvelle["oeuvre"], str(africa.uuid))
        self.assertNotIn(nouvelle["cle"], ("m", "e1"))  # jamais la clé d'un élément retiré

    def test_aller_retour_de_voir_setlist(self):
        vue = self.outil("voir_setlist", uuid=str(self.complete.uuid))
        elements = vue["elements"] + [{"type": "oeuvre", "oeuvre": str(self.valse.uuid)}]
        self.outil("enregistrer_setlist", uuid=str(self.complete.uuid), revision=vue["revision"], elements=elements)
        self.complete.refresh_from_db()
        self.assertEqual([e["cle"] for e in self.complete.elements][:4], ["a", "b", "c", "d"])
        self.assertEqual(
            self.complete.elements[0],
            {"cle": "a", "type": "oeuvre", "oeuvre": str(self.marche.uuid), "note": "reprise au signe", "enchainer": True},
        )
        self.assertEqual(self.complete.elements[3], {"cle": "d", "type": "fichier", "import": str(self.recue.uuid), "titre": "Africa (reçue)"})
        self.assertEqual(self.complete.elements[4]["oeuvre"], str(self.valse.uuid))

    def test_une_oeuvre_effacee_deja_dans_la_setlist_reste_acceptee(self):
        fantome = "11111111-1111-4111-8111-111111111111"  # œuvre purgée de la corbeille
        setlist = setlists.enregistrer_setlist(
            {"titre": "Ancien programme", "elements": [{"cle": "a", "type": "oeuvre", "oeuvre": fantome},
                                                      {"cle": "b", "type": "oeuvre", "oeuvre": str(self.marche.uuid)}]},
            par=self.camille,
            via="web",
        )
        vue = self.outil("voir_setlist", uuid=str(setlist.uuid))
        self.assertEqual(vue["elements"][0]["oeuvre"]["titre"], "(œuvre supprimée)")
        self.outil(
            "enregistrer_setlist", uuid=str(setlist.uuid), revision=vue["revision"],
            elements=vue["elements"] + [{"type": "oeuvre", "oeuvre": str(self.valse.uuid)}],
        )
        setlist.refresh_from_db()
        self.assertEqual([e["oeuvre"] for e in setlist.elements], [fantome, str(self.marche.uuid), str(self.valse.uuid)])
        # Une œuvre inconnue qui n'y était pas reste refusée.
        self.assertIn(
            "aucune œuvre active",
            self.erreur(
                "enregistrer_setlist", uuid=str(setlist.uuid), revision=setlist.revision,
                elements=[{"type": "oeuvre", "oeuvre": "22222222-2222-4222-8222-222222222222"}],
            ),
        )

    # CC-01 : Claude ne remplace jamais en silence une setlist changée depuis sa lecture.

    def ajouter_pause_sur_le_web(self, texte="Entracte de Sacha"):
        """Sacha ajoute une pause sur le site (écriture avec base, comme la page de la setlist)."""
        actuelle = Setlist.objects.get(pk=self.complete.pk)
        return setlists.enregistrer_setlist(
            {"uuid": str(actuelle.uuid), "elements": actuelle.elements + [{"type": "pause", "texte": texte}]},
            par=self.sacha, via="web", base={"elements": actuelle.elements},
        )

    def test_lecture_perimee_refusee(self):
        vue = self.outil("voir_setlist", uuid=str(self.complete.uuid))
        self.assertEqual(vue["revision"], self.complete.revision)
        self.ajouter_pause_sur_le_web()
        message = self.erreur(
            "enregistrer_setlist", uuid=str(self.complete.uuid), revision=vue["revision"],
            elements=vue["elements"] + [{"type": "oeuvre", "oeuvre": str(self.valse.uuid)}],
        )
        self.assertIn("a été modifiée depuis votre lecture (par sacha, depuis le site web, le ", message)
        self.assertIn("rien n'a été enregistré", message)
        self.assertIn("voir_setlist", message)  # Claude sait quoi faire : relire, puis refaire
        self.complete.refresh_from_db()
        self.assertIn("Entracte de Sacha", [e.get("texte") for e in self.complete.elements], "la pause de Sacha reste")
        self.assertNotIn(str(self.valse.uuid), [e.get("oeuvre") for e in self.complete.elements])
        self.assertFalse(self.lignes_claude().exists(), "rien n'a été écrit par Claude")

    def test_relue_puis_modifiee(self):
        self.ajouter_pause_sur_le_web()
        vue = self.outil("voir_setlist", uuid=str(self.complete.uuid))
        resultat = self.outil(
            "enregistrer_setlist", uuid=str(self.complete.uuid), revision=vue["revision"],
            elements=vue["elements"] + [{"type": "oeuvre", "oeuvre": str(self.valse.uuid)}],
        )
        self.assertIn("modifiée", resultat["fait"])
        self.complete.refresh_from_db()
        self.assertEqual([e.get("texte") for e in self.complete.elements if e["type"] == "pause"], ["Entracte", "Entracte de Sacha"])
        self.assertEqual(self.complete.elements[-1]["oeuvre"], str(self.valse.uuid))

    def test_modifier_sans_revision_refuse(self):
        message = self.erreur("enregistrer_setlist", uuid=str(self.complete.uuid), lieu="Kiosque")
        self.assertIn("revision", message)
        self.assertIn("voir_setlist", message)
        self.assertIn("revision", mcp_outils.OUTILS["enregistrer_setlist"][0]["inputSchema"]["properties"])
        self.complete.refresh_from_db()
        self.assertEqual(self.complete.lieu, "")

    def test_elements_retires_annonces(self):
        vue = self.outil("voir_setlist", uuid=str(self.complete.uuid))
        sans = [e for e in vue["elements"] if e["cle"] not in ("b", "d")]
        resultat = self.outil("enregistrer_setlist", uuid=str(self.complete.uuid), revision=vue["revision"], elements=sans)
        self.assertIn("Retirés de la liste", resultat["fait"])
        self.assertIn("pause « Entracte »", resultat["fait"])
        self.assertIn("partition reçue « Africa (reçue) »", resultat["fait"])
        self.assertNotIn("Marche", resultat["fait"])


class SetlistQuiEnTroueUneAutreTests(BibliothequeDEssai, TestCase):
    """
    « Valse lente » n'est à aucun répertoire : la vieille setlist de Camille, administratrice, la montre à l'harmonie, et
    Dominique l'a reprise dans la sienne, à venir (architecture §4.7).
    """

    def setUp(self):
        super().setUp()
        self.dominique = creer_compte("dominique", administrateur=False)
        droits.ouvrir_formation(self.dominique, self.harmonie)
        elements = [{"cle": "m", "type": "oeuvre", "oeuvre": str(self.marche.uuid)}, {"cle": "v", "type": "oeuvre", "oeuvre": str(self.valse.uuid)}]
        self.vieille = self.setlist("Concert d'hiver", jours=-60, elements=elements)
        self.demain = self.setlist("Répétition", jours=1, elements=elements)
        self.demain.proprietaire = self.dominique
        self.demain.save()

    def enregistrer(self, **valeurs):
        vue = self.outil("voir_setlist", uuid=str(self.vieille.uuid))
        return self.outil("enregistrer_setlist", uuid=str(self.vieille.uuid), revision=vue["revision"], **valeurs)

    def test_demande_l_accord(self):
        autre = creer_ensemble("Quintette")
        for cas, valeurs in (
            ("éléments", {"elements": self.vieille.elements[:1]}),
            ("œuvres", {"oeuvres": [str(self.marche.uuid)]}),
            ("formation", {"ensemble": autre.nom}),
        ):
            with self.subTest(cas):
                reponse = self.enregistrer(**valeurs)
                self.assertTrue(reponse["a_confirmer"])
                self.assertEqual(reponse["fait"], "Rien n'a été fait.")
                self.assertIn("rappeler enregistrer_setlist avec les mêmes valeurs et confirmer=true", reponse["consigne"])
                self.assertEqual(
                    reponse["setlists_a_venir"],
                    [{
                        "titre": "Répétition", "date": self.demain.date.isoformat(), "formation": "Harmonie municipale",
                        "consequence": "« Valse lente » ne sera plus visible pour dominique.",
                    }],
                )  # fmt: skip
                self.assertEqual(Setlist.objects.get(pk=self.vieille.pk).revision, self.vieille.revision)
        reponse = self.enregistrer(elements=self.vieille.elements[:1], confirmer=True)
        self.assertIn("Retirés de la liste : morceau « Valse lente »", reponse["fait"])
        self.assertEqual(len(Setlist.objects.get(pk=self.vieille.pk).elements), 1)

    def test_sans_perte_aucune_question(self):
        self.assertIn("modifiée", self.enregistrer(elements=self.vieille.elements[1:])["fait"])  # au répertoire
        self.assertIn("modifiée", self.enregistrer(lieu="Kiosque")["fait"])
        # La setlist à venir elle-même : retirer un morceau est le geste demandé.
        reponse = self.outil(
            "enregistrer_setlist", uuid=str(self.demain.uuid), revision=self.demain.revision, elements=self.demain.elements[:1]
        )
        self.assertIn("modifiée", reponse["fait"])

    def test_setlist_a_confirmer_annoncee(self):
        """Rendue par la tablette de Dominique au nom de Camille : l'enregistrer la confirme, Claude le dit avant (§4.7)."""
        self.assertNotIn("remarque", self.outil("voir_setlist", uuid=str(self.vieille.uuid)))
        self.vieille.deposee_par = self.dominique
        self.vieille.save()
        remarque = self.outil("voir_setlist", uuid=str(self.vieille.uuid))["remarque"]
        self.assertIn("à confirmer : rendue au NAS par une tablette de dominique", remarque)
        self.assertNotIn("remarque", self.enregistrer(titre=self.vieille.titre)["setlist"])
        self.vieille.refresh_from_db()
        self.assertIsNone(self.vieille.deposee_par)


# ---------------------------------------------------------------------------
# Il me manque, historique
# ---------------------------------------------------------------------------


class ManquantsTests(BibliothequeDEssai, TestCase):
    def test_il_me_manque(self):
        self.setlist()
        self.assertEqual(self.outil("manquants")["oeuvres"], [])  # camille a sa partie
        resultat = self.outil("manquants", utilisateur="sacha")
        self.assertEqual(resultat["compte"], "sacha")
        self.assertEqual(resultat["total"], 1)
        manque = resultat["oeuvres"][0]
        self.assertEqual(manque["titre"], "Marche des Volontaires")
        self.assertEqual(manque["formations"], ["Harmonie municipale"])
        self.assertEqual(manque["parties_existantes"], ["Clarinette en Si♭ 1"])
        self.assertTrue(manque["setlists"][0].startswith("Concert de printemps"))

    def test_compte_sans_pupitre_ou_inconnu(self):
        creer_compte("troisieme")
        self.assertIn("aucun pupitre", self.outil("manquants", utilisateur="troisieme")["remarque"])
        self.assertIn("Comptes : camille, sacha", self.erreur("manquants", utilisateur="dominique"))

    def test_meme_liste_que_la_page_il_me_manque(self):
        """Une seule liste de numérisation : l'outil et la page web disent la même chose (§14, W8)."""
        from web import manquants as page

        # Formation archivée : son répertoire ne compte plus.
        ancien = creer_ensemble("Ancien big band", archive=True)
        creer_pupitre(ancien, self.camille, "Clarinette", transposition="sib")
        Repertoire(ensemble=ancien, oeuvre=creer_oeuvre("Vieux standard"), statut=Repertoire.Statut.ACTUEL).save()
        # Setlist sans formation d'un autre compte : ne concerne que lui.
        setlists.enregistrer_setlist(
            {"titre": "Récital de Sacha", "date": timezone.localdate() + datetime.timedelta(days=2),
             "proprietaire": self.sacha, "elements": [{"type": "oeuvre", "oeuvre": str(creer_oeuvre("Morceau de Sacha").uuid)}]},
            par=self.sacha, via="web",
        )
        # Setlist sans date de la formation : comptée, comme dans lister_setlists.
        setlists.enregistrer_setlist(
            {"titre": "Projet", "ensemble": self.harmonie,
             "elements": [{"type": "oeuvre", "oeuvre": str(creer_oeuvre("Morceau sans date").uuid)}]},
            par=self.camille, via="web",
        )
        # Setlist sans formation ni propriétaire : concerne tout le monde.
        setlists.enregistrer_setlist(
            {"titre": "Fête de la musique", "date": timezone.localdate() + datetime.timedelta(days=5), "proprietaire": None,
             "elements": [{"type": "oeuvre", "oeuvre": str(creer_oeuvre("Pour tous").uuid)}]},
            par=self.camille, via="web",
        )
        for compte, attendus in (
            (self.camille, ["Pour tous", "Morceau sans date"]),
            (self.sacha, ["Morceau de Sacha", "Pour tous", "Marche des Volontaires", "Morceau sans date"]),
        ):
            with self.subTest(compte=compte.username):
                outil = [ligne["titre"] for ligne in self.outil("manquants", utilisateur=compte.username)["oeuvres"]]
                web = [ligne["oeuvre"].titre for ligne in page.oeuvres_manquantes(compte)["lignes"]]
                self.assertEqual(outil, web)
                self.assertEqual(outil, attendus)
        projet = next(
            ligne for ligne in self.outil("manquants", utilisateur="sacha")["oeuvres"] if ligne["titre"] == "Morceau sans date"
        )
        self.assertEqual(projet["setlists"], ["Projet"])
        self.assertEqual(projet["formations"], ["Harmonie municipale"])


class HistoriqueTests(BibliothequeDEssai, TestCase):
    def test_historique(self):
        self.outil("modifier_oeuvre", uuid=str(self.marche.uuid), champs={"genre": "Marche"})
        self.outil("modifier_oeuvre", uuid=str(self.valse.uuid), champs={"genre": "Valse"})
        actions = self.outil("historique")["actions"]
        self.assertEqual(actions[0]["via"], "Claude")
        self.assertEqual(actions[0]["qui"], "camille")
        self.assertIn("Valse lente", actions[0]["resume"])
        seule = self.outil("historique", objet=str(self.marche.uuid))
        self.assertEqual(seule["total"], 1)
        self.assertEqual(self.outil("historique", limite=1)["remarque"][:9], "Seules le")
        demain = (timezone.localdate() + datetime.timedelta(days=1)).isoformat()
        self.assertEqual(self.outil("historique", depuis=demain)["total"], 0)
        self.assertIn("limite", self.erreur("historique", limite=500))
        self.assertIn("AAAA-MM-JJ", self.erreur("historique", depuis="hier"))


# ---------------------------------------------------------------------------
# Règles d'or
# ---------------------------------------------------------------------------


class ReglesTests(TestCase):
    def test_aucune_ecriture_directe_ni_suppression(self):
        """Les outils n'écrivent que par les fonctions partagées (§9) : jamais update(), bulk_create(), delete()."""
        interdits = {"bulk_create", "bulk_update", "delete", "unlink", "remove", "rmtree", "rename"}
        for module in (mcp_outils, lectures, images):
            arbre = ast.parse(inspect.getsource(module))
            appels = set()
            for noeud in ast.walk(arbre):
                if isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Attribute):
                    nom = noeud.func.attr
                    # « x.update(...) » sur un dictionnaire ou un ensemble est permis ; sur une requête
                    # (« ....filter(...).update(...) », « Modele.objects.update(...) »), jamais.
                    sur_requete = isinstance(noeud.func.value, ast.Call) or (
                        isinstance(noeud.func.value, ast.Attribute) and noeud.func.value.attr in ("objects", "objets_actifs")
                    )
                    if nom in interdits or (nom == "update" and sur_requete):
                        appels.add(nom)
            with self.subTest(module=module.__name__):
                self.assertFalse(appels)
                self.assertNotIn("os.replace", inspect.getsource(module))

    def test_aucun_outil_ne_vide_la_corbeille_ni_n_efface(self):
        noms = set(mcp_outils.OUTILS)
        for mot in ("supprimer", "effacer", "vider", "purger", "corbeille", "compte", "tablette", "appareil"):
            self.assertFalse([nom for nom in noms if mot in nom], mot)

    def test_les_oeuvres_creees_par_les_tests_sont_synchronisables(self):
        # Garde-fou : Oeuvre et Partie restent des modèles synchronisables (révision à chaque écriture).
        self.assertTrue(hasattr(Oeuvre, "revision") and hasattr(Partie, "revision"))
