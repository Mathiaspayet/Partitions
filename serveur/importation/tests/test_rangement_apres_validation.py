"""
Rangement de Bibliothèque/ après une validation (règle d'or n° 3 : l'arborescence se lit sans l'appli).

- SFI-02 : une nouvelle version d'une partie (cahier des charges B2) prenait « (2) » pendant que
  l'ancienne gardait le nom standard. Désormais la validation planifie « renommer_fichiers », qui range
  l'ancienne version sous « <Titre> (<Compositeur>)/Anciennes versions/ » et donne le nom standard à la
  version courante.
- SFI-03 : un compositeur complété par l'import (œuvre existante sans compositeur) coupait le dossier
  de l'œuvre en deux. La validation planifie aussi le rangement dans ce cas.
"""
import csv
import io

from django.test import TestCase

from bibliotheque import fichiers
from bibliotheque.models import Fichier, Oeuvre, Partie, Tache
from exploitation import rangement, verification
from importation import services
from importation.tests.test_services_outils import (
    ImportsDEssai,
    oeuvre_proposee,
    pdf_partie,
    proposition,
    segment_propose,
)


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


class NouvelleVersionTests(Validations, TestCase):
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
