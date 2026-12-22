"""
Rangement de Bibliothèque/ après une validation (règle d'or n° 3 : l'arborescence se lit sans l'appli).

- SFI-02 : une nouvelle version d'une partie (cahier des charges B2) prenait « (2) » pendant que
  l'ancienne gardait le nom standard. Désormais la validation planifie « renommer_fichiers », qui range
  l'ancienne version sous « <Titre> (<Compositeur>)/Anciennes versions/ » et donne le nom standard à la
  version courante.
- SFI-03 : un compositeur complété par l'import (œuvre existante sans compositeur) coupait le dossier
  de l'œuvre en deux. La validation planifie aussi le rangement dans ce cas.
- CF-SRV-02 : la corbeille vidée rend sa place à une ancienne version redevenue courante.
- CF-SRV-03 : une correction de la fiche faite pendant la validation est gardée, et les PDF la suivent.
"""
import csv
import io
from unittest import mock

from django.test import TestCase

from bibliotheque import corbeille, fichiers
from bibliotheque.models import Fichier, Oeuvre, Partie, Tache
from exploitation import rangement, verification
from importation import services
from importation.models import Import
from importation.tests.test_services_outils import (
    ImportsDEssai,
    oeuvre_proposee,
    pdf_partie,
    proposition,
    segment_propose,
)
from web import ecritures


class Validations(ImportsDEssai):
    def valider(self, contenu, nom, prop):
        imp = self.import_a_verifier(contenu, nom, proposition_=prop)
        services.valider(imp, None, par=None, via="web")
        imp.refresh_from_db()
        return imp

    def rangements_en_attente(self):
        return list(Tache.objects.filter(type="renommer_fichiers", etat=Tache.Etat.ATTENTE))

    def sur_le_disque(self, chemin_rel):
        return (self.bibliotheque / chemin_rel).is_file()


class AvecUneVersion(Validations):
    DOSSIER = "Bibliothèque/Défilé (Jean Martin)"
    STANDARD = f"{DOSSIER}/Défilé - Clarinette en Sib 1.pdf"
    ANCIENNE = f"{DOSSIER}/Anciennes versions/Défilé - Clarinette en Sib 1.pdf"

    def setUp(self):
        super().setUp()
        self.valider(
            pdf_partie(2, graine=51),
            "Defile.pdf",
            proposition(oeuvres=[oeuvre_proposee("o1", titre="Défilé", compositeur="Jean Martin")], segments=[segment_propose(0, 1)]),
        )
        self.oeuvre = Oeuvre.objets_actifs.get(titre="Défilé")
        self.v1 = Partie.objets_actifs.get(oeuvre=self.oeuvre)
        self.assertEqual(self.v1.fichier.chemin, self.STANDARD)
        Tache.objects.filter(type="renommer_fichiers").delete()

    def nouvelle_version(self, graine=52, partie=None):
        partie = partie or self.v1
        return self.valider(
            pdf_partie(2, graine=graine),
            f"Defile v{graine}.pdf",
            proposition(
                oeuvres=[oeuvre_proposee("o1", titre="Défilé", compositeur="Jean Martin", existante=str(self.oeuvre.uuid))],
                segments=[segment_propose(0, 1, remplace=str(partie.uuid))],
            ),
        )


class NouvelleVersionTests(AvecUneVersion, TestCase):
    def test_la_validation_planifie_le_rangement(self):
        self.nouvelle_version()
        (tache,) = self.rangements_en_attente()
        self.assertIn("nouvelle version", tache.parametres["raison"])

    def test_le_nom_standard_designe_la_version_courante(self):
        self.nouvelle_version()
        self.v1.refresh_from_db()
        courante = self.v1.remplacee_par
        self.assertIsNotNone(courante)

        bilan = rangement.ranger_fichiers()
        self.assertEqual(bilan["deplaces"], 2, bilan)
        courante.fichier.refresh_from_db()
        self.v1.fichier.refresh_from_db()
        self.assertEqual(courante.fichier.chemin, self.STANDARD)
        self.assertEqual(self.v1.fichier.chemin, self.ANCIENNE)
        self.assertTrue(self.sur_le_disque(self.STANDARD))
        self.assertTrue(self.sur_le_disque(self.ANCIENNE))
        # Rien n'est perdu, rien n'est écrasé : chaque fichier garde son contenu (même empreinte).
        for fichier in (courante.fichier, self.v1.fichier):
            self.assertEqual(fichiers.sha256_fichier(self.bibliotheque / fichier.chemin), fichier.sha256)
        # Un second passage ne bouge plus rien.
        self.assertEqual(rangement.ranger_fichiers()["deplaces"], 0)

    def test_trois_versions(self):
        self.nouvelle_version(52)
        self.v1.refresh_from_db()
        v2 = self.v1.remplacee_par
        self.nouvelle_version(53, partie=v2)
        rangement.ranger_fichiers()
        v2.refresh_from_db()
        v3 = v2.remplacee_par
        chemins = {partie: Fichier.objects.get(pk=partie.fichier_id).chemin for partie in (self.v1, v2, v3)}
        self.assertEqual(chemins[v3], self.STANDARD)
        self.assertTrue(chemins[self.v1].startswith(f"{self.DOSSIER}/Anciennes versions/"))
        self.assertTrue(chemins[v2].startswith(f"{self.DOSSIER}/Anciennes versions/"))
        self.assertEqual(len(set(chemins.values())), 3)
        self.assertEqual(rangement.ranger_fichiers()["deplaces"], 0)

    def test_un_fichier_encore_utilise_par_une_partie_courante_garde_son_nom(self):
        """Les mêmes pages servent aussi à « Clarinette 2 » (partie courante) : le fichier garde ce nom-là."""
        clarinette_2 = Partie(
            oeuvre=self.oeuvre, fichier=self.v1.fichier, instrument=self.v1.instrument, transposition="sib",
            cle="sol", pupitre="2", ordre=self.v1.ordre + 10, pages=self.v1.pages,
        )  # fmt: skip
        clarinette_2.save()
        self.nouvelle_version()
        rangement.ranger_fichiers()
        self.v1.fichier.refresh_from_db()
        self.assertEqual(self.v1.fichier.chemin, f"{self.DOSSIER}/Défilé - Clarinette en Sib 2.pdf")
        self.assertFalse((self.bibliotheque / self.DOSSIER / "Anciennes versions").exists())

    def test_l_index_garde_le_statut_ancienne_version_avec_le_nouveau_chemin(self):
        self.nouvelle_version()
        rangement.ranger_fichiers()
        texte, _nombre = verification.contenu_index()
        lignes = list(csv.DictReader(io.StringIO(texte), delimiter=";"))
        statuts = {ligne["chemin"]: ligne["statut"] for ligne in lignes}
        self.assertEqual(statuts, {self.STANDARD: "à jour", self.ANCIENNE: "ancienne version"})


class CompositeurCompleteTests(Validations, TestCase):
    def setUp(self):
        super().setUp()
        self.valider(
            pdf_partie(1, graine=61),
            "Africa trompette.pdf",
            proposition(
                oeuvres=[oeuvre_proposee("o1", titre="Africa", compositeur="")],
                segments=[segment_propose(0, 0, instrument="Trompette")],
            ),
        )
        self.africa = Oeuvre.objets_actifs.get(titre="Africa")
        self.assertEqual(Partie.objets_actifs.get(oeuvre=self.africa).fichier.chemin.rsplit("/", 1)[0], "Bibliothèque/Africa")

    def rattacher(self, **champs):
        return self.valider(
            pdf_partie(1, graine=62),
            "Africa clarinette.pdf",
            proposition(
                oeuvres=[oeuvre_proposee("o1", titre="Africa", existante=str(self.africa.uuid), **champs)],
                segments=[segment_propose(0, 0)],
            ),
        )

    def test_compositeur_complete_un_seul_dossier_apres_rangement(self):
        self.rattacher(compositeur="Toto")
        self.africa.refresh_from_db()
        self.assertEqual(self.africa.compositeur, "Toto")
        (tache,) = self.rangements_en_attente()
        self.assertIn("complétée", tache.parametres["raison"])

        rangement.ranger_fichiers()
        dossiers = {
            fichier.chemin.rsplit("/", 1)[0]
            for fichier in Fichier.objects.filter(parties__oeuvre=self.africa).distinct()
        }
        self.assertEqual(dossiers, {"Bibliothèque/Africa (Toto)"})
        self.assertFalse((self.bibliotheque / "Bibliothèque" / "Africa").exists(), "L'ancien dossier, vide, est retiré.")

    def test_completer_le_genre_ne_planifie_rien(self):
        self.rattacher(compositeur="", genre="Pop", annee=1982)
        self.africa.refresh_from_db()
        self.assertEqual(self.africa.genre, "Pop")
        self.assertEqual(self.rangements_en_attente(), [])


class CorbeilleVideeTests(AvecUneVersion, TestCase):
    """
    CF-SRV-02 : une nouvelle version validée par erreur, jetée, puis la corbeille vidée. L'ancienne partie
    redevient la version courante (§4.0.5) : son PDF doit quitter « Anciennes versions/ » (règle d'or n° 3).
    """

    def test_l_ancienne_version_reprend_le_nom_standard(self):
        self.nouvelle_version()
        rangement.ranger_fichiers()
        Tache.objects.filter(type="renommer_fichiers").delete()
        self.v1.refresh_from_db()
        v2 = self.v1.remplacee_par
        corbeille.mettre_a_la_corbeille(v2, par=None, via="web")
        corbeille.vider_corbeille(par=None)
        self.v1.refresh_from_db()
        self.assertIsNone(self.v1.remplacee_par_id)
        (tache,) = self.rangements_en_attente()
        self.assertIn("redevenue", tache.parametres["raison"])

        rangement.ranger_fichiers()
        self.v1.fichier.refresh_from_db()
        self.assertEqual(self.v1.fichier.chemin, self.STANDARD)
        self.assertTrue(self.sur_le_disque(self.STANDARD))
        self.assertEqual(fichiers.sha256_fichier(self.bibliotheque / self.STANDARD), self.v1.fichier.sha256)
        self.assertFalse((self.bibliotheque / self.DOSSIER / "Anciennes versions").exists())

    def test_vider_autre_chose_ne_planifie_rien(self):
        autre = Oeuvre(titre="Autre")
        autre.save()
        corbeille.mettre_a_la_corbeille(autre, par=None, via="web")
        corbeille.vider_corbeille(par=None)
        self.assertEqual(self.rangements_en_attente(), [])


class FicheChangeePendantLaValidationTests(Validations, TestCase):
    """
    CF-SRV-03 : la fiche de l'œuvre existante change (site, tablette, Claude) pendant que le worker découpe
    le fichier. La validation relit l'œuvre avant de la compléter : rien n'est écrasé ni ressuscité.
    """

    def setUp(self):
        super().setUp()
        self.oeuvre = Oeuvre(titre="Afrika")
        self.oeuvre.save()

    def valider_pendant(self, changement, moment="importation.services.verifier_rendu"):
        """« changement » tombe une fois, pendant la validation, après l'appel à « moment »."""
        imp = self.import_a_verifier(
            pdf_partie(2, graine=81),
            "Africa.pdf",
            proposition_=proposition(
                oeuvres=[oeuvre_proposee("o1", titre="Afrika", compositeur="Toto", existante=str(self.oeuvre.uuid))],
                segments=[segment_propose(0, 1)],
            ),
        )
        module, nom = moment.rsplit(".", 1)
        vraie = getattr(services if module.endswith("services") else fichiers, nom)
        restants = [changement]

        def enrobee(*args, **options):
            resultat = vraie(*args, **options)
            if restants:
                restants.pop()(Oeuvre.objects.get(pk=self.oeuvre.pk))
            return resultat

        with mock.patch(moment, side_effect=enrobee):
            services.executer_validation(imp, par=None, via="web")
        imp.refresh_from_db()
        self.oeuvre.refresh_from_db()
        return imp

    @staticmethod
    def corriger(oeuvre):
        ecritures.modifier(
            oeuvre, {"titre": "Africa", "notes": "Reprise 2 fois"}, par=None, resume="Fiche modifiée ({champs})."
        )

    def test_une_correction_pendant_le_decoupage_est_gardee(self):
        imp = self.valider_pendant(self.corriger)
        self.assertEqual(imp.etat, Import.Etat.VALIDE)
        self.assertEqual((self.oeuvre.titre, self.oeuvre.notes, self.oeuvre.compositeur), ("Africa", "Reprise 2 fois", "Toto"))
        rangement.ranger_fichiers()
        self.assertTrue(self.sur_le_disque("Bibliothèque/Africa (Toto)/Africa - Clarinette en Sib 1.pdf"))

    def test_une_correction_pendant_l_ecriture_est_gardee_et_les_pdf_suivent(self):
        """La correction tombe après le choix du nom des PDF : le rangement est planifié."""
        self.oeuvre.compositeur = "Toto"
        self.oeuvre.save()

        def corriger_puis_oublier_son_rangement(oeuvre):
            self.corriger(oeuvre)
            # Le rangement planifié par la page web a pu passer AVANT la fin de la validation.
            Tache.objects.filter(type="renommer_fichiers").delete()

        imp = self.valider_pendant(corriger_puis_oublier_son_rangement, "bibliotheque.fichiers.ecrire_nouveau")
        self.assertEqual(imp.etat, Import.Etat.VALIDE)
        self.assertEqual((self.oeuvre.titre, self.oeuvre.notes), ("Africa", "Reprise 2 fois"))
        self.assertEqual(len(self.rangements_en_attente()), 1)
        rangement.ranger_fichiers()
        self.assertTrue(self.sur_le_disque("Bibliothèque/Africa (Toto)/Africa - Clarinette en Sib 1.pdf"))
        self.assertFalse((self.bibliotheque / "Bibliothèque" / "Afrika (Toto)").exists())

    def test_une_oeuvre_jetee_n_est_pas_ressuscitee(self):
        def jeter(oeuvre):
            corbeille.mettre_a_la_corbeille(oeuvre, par=None, via="web")

        for moment in ("importation.services.verifier_rendu", "bibliotheque.fichiers.ecrire_nouveau"):
            with self.subTest(moment=moment):
                imp = self.valider_pendant(jeter, moment)
                self.assertTrue(self.oeuvre.supprime, "L'œuvre reste à la corbeille.")
                self.assertEqual(self.oeuvre.compositeur, "")
                self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
                self.assertIn("corbeille", imp.message)
                self.assertIn("Afrika", imp.message)
                self.assertEqual(Partie.objects.count(), 0)
                self.assertEqual(Fichier.objects.count(), 0)
                corbeille.restaurer(self.oeuvre, par=None, via="web")

        # L'œuvre est restaurée : la validation relancée reprend le PDF déjà écrit, sans doublon.
        imp = self.valider_pendant(lambda oeuvre: None)
        self.assertEqual(imp.etat, Import.Etat.VALIDE, imp.message)
        pdf = sorted(p.name for p in (self.bibliotheque / "Bibliothèque").rglob("*.pdf"))
        self.assertEqual(pdf, ["Afrika - Clarinette en Sib 1.pdf"])
