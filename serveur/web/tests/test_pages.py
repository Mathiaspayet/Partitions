"""
Pages web (§8.1, §8.3) : chaque page s'ouvre, et chaque action écrit par les fonctions partagées
(révision, historique, corbeille) sans jamais rien effacer.
"""
import json
import re

from django.test import TestCase
from django.urls import reverse

from bibliotheque.models import ChoixPartie, Favori, Historique, Oeuvre, Partie, Pupitre, Reglage, Repertoire, Setlist, Tache
from bibliotheque.setlists import enregistrer_setlist
from bibliotheque.tests.outils import (
    DossiersTemporaires,
    creer_compte,
    creer_ensemble,
    creer_oeuvre,
    creer_partie,
    creer_pupitre,
    instrument,
)


class Base(DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha")
        self.client.force_login(self.camille)
        self.harmonie = creer_ensemble("Harmonie")
        creer_pupitre(self.harmonie, self.camille, "Clarinette", transposition="sib", pupitre="1")
        creer_pupitre(self.harmonie, self.sacha, "Trompette", transposition="sib", pupitre="2")
        self.oeuvre = creer_oeuvre("Africa", compositeur="Toto", duree_secondes=300, genre="Pop")
        self.clarinette = creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1")
        self.trompette = creer_partie(self.oeuvre, "Trompette", transposition="sib", pupitre="2")
        self.oeuvre_sans = creer_oeuvre("Libertango")

    def setlist(self, elements=None):
        return enregistrer_setlist(
            {
                "titre": "Concert de printemps",
                "ensemble": self.harmonie,
                "date": "2099-04-04",
                "elements": elements
                or [
                    {"type": "oeuvre", "oeuvre": str(self.oeuvre.uuid), "note": "Reprise au signe"},
                    {"type": "pause", "texte": "Entracte"},
                    {"type": "oeuvre", "oeuvre": str(self.oeuvre_sans.uuid)},
                ],
            },
            par=self.camille,
            via="web",
        )


class OuvertureDesPagesTests(Base):
    def test_toutes_les_pages_s_ouvrent(self):
        setlist = self.setlist()
        profil = self.camille.profil
        adresses = [
            reverse("web:accueil"),
            reverse("web:bibliotheque"),
            reverse("web:bibliotheque") + "?q=afr&tri=compositeur&mes_parties=1",
            reverse("web:oeuvre", args=[self.oeuvre.uuid]),
            reverse("web:partie_remplacer", args=[self.clarinette.uuid]),
            reverse("web:exporter_annote", args=[self.clarinette.uuid]),
            reverse("web:livret_oeuvre", args=[self.oeuvre.uuid, profil.uuid]),
            reverse("web:ensembles"),
            reverse("web:ensemble", args=[self.harmonie.uuid]),
            reverse("web:setlists"),
            reverse("web:setlist", args=[setlist.uuid]),
            reverse("web:livret", args=[setlist.uuid, self.sacha.profil.uuid]),
            reverse("web:manquants"),
            reverse("web:reglages"),
            reverse("web:corbeille"),
            reverse("web:historique"),
            reverse("web:aide"),
            reverse("web:aide_sujet", args=["scene"]),
        ]
        for adresse in adresses:
            with self.subTest(adresse=adresse):
                self.assertEqual(self.client.get(adresse).status_code, 200)

    def test_bibliotheque_recherche_et_partiel_htmx(self):
        page = self.client.get(reverse("web:bibliotheque"), {"q": "toto"})
        self.assertContains(page, "Africa")
        self.assertNotContains(page, "Libertango")
        self.assertContains(page, f"/fichiers/{self.clarinette.fichier.sha256}/pages/0.jpg?largeur=400")
        partiel = self.client.get(reverse("web:bibliotheque"), {"q": "liber"}, HTTP_HX_REQUEST="true")
        self.assertTemplateUsed(partiel, "web/bibliotheque/_resultats.html")
        self.assertTemplateNotUsed(partiel, "web/base.html")
        self.assertContains(partiel, "Libertango")

    def test_filtre_statut_toujours_present(self):
        """Le filtre « Statut au répertoire » existe toujours ; il est désactivé tant qu'aucune formation n'est choisie."""
        page = self.client.get(reverse("web:bibliotheque")).content.decode()
        statut = re.search(r'<select name="statut"[^>]*>', page)
        self.assertIsNotNone(statut)
        self.assertIn("disabled", statut.group(0))
        self.assertIn("Choisissez d'abord une formation", page)
        page = self.client.get(reverse("web:bibliotheque"), {"formation": str(self.harmonie.uuid)}).content.decode()
        statut = re.search(r'<select name="statut"[^>]*>', page)
        self.assertNotIn("disabled", statut.group(0))
        self.assertNotIn("Choisissez d'abord une formation", page)

    def test_fiche_montre_ma_partie(self):
        page = self.client.get(reverse("web:oeuvre", args=[self.oeuvre.uuid]))
        self.assertEqual(page.context["ma_partie"], self.clarinette)
        self.assertContains(page, "Ma partie")
        self.assertContains(page, reverse("lecteur:partie", args=[self.clarinette.uuid]))

    def test_uuid_illisible_ou_inconnu(self):
        adresse = reverse("web:oeuvre", args=[self.oeuvre.uuid])
        self.assertEqual(self.client.post(adresse, {"action": "corbeille_partie", "partie": "pas-un-uuid"}).status_code, 404)
        self.assertEqual(self.client.post(adresse, {"action": "inconnue"}).status_code, 400)

    def test_aide_inconnue(self):
        self.assertEqual(self.client.get(reverse("web:aide_sujet", args=["inconnu"])).status_code, 404)


class FicheOeuvreTests(Base):
    def adresse(self):
        return reverse("web:oeuvre", args=[self.oeuvre.uuid])

    def test_modifier_la_fiche(self):
        revision = self.oeuvre.revision
        donnees = {
            "action": "modifier", "titre": "Africa", "compositeur": "Toto", "genre": "Pop rock",
            "duree_secondes": "295", "etiquettes_texte": "bis, pop, bis",
        }
        self.assertRedirects(self.client.post(self.adresse(), donnees), self.adresse())
        self.oeuvre.refresh_from_db()
        self.assertEqual(self.oeuvre.genre, "Pop rock")
        self.assertEqual(self.oeuvre.etiquettes, ["bis", "pop"])
        self.assertGreater(self.oeuvre.revision, revision)
        ligne = Historique.objects.filter(objet_uuid=self.oeuvre.uuid, action="modifier").latest("id")
        self.assertEqual(ligne.details["avant"]["genre"], "Pop")

    def test_fiche_invalide_reaffichee(self):
        page = self.client.post(self.adresse(), {"action": "modifier", "titre": ""})
        self.assertEqual(page.status_code, 400)
        self.assertTrue(page.context["ouvrir_fiche"])

    def test_modifier_une_partie_et_son_ordre_de_lecture(self):
        self.clarinette.fichier.nb_pages = 4
        self.clarinette.fichier.save()
        prefixe = f"p{self.clarinette.pk}"
        donnees = {
            "action": "partie", "partie": str(self.clarinette.uuid), f"{prefixe}-type": "partie",
            f"{prefixe}-instrument": str(instrument("Clarinette").pk), f"{prefixe}-transposition": "sib",
            f"{prefixe}-cle": "", f"{prefixe}-pupitre": "1", f"{prefixe}-tonalite": "", f"{prefixe}-libelle": "",
            f"{prefixe}-notes": "", f"{prefixe}-ordre_lecture_texte": "1-3, 2, 4",
        }
        self.client.post(self.adresse(), donnees)
        self.clarinette.refresh_from_db()
        self.assertEqual(self.clarinette.ordre_lecture, [0, 1, 2, 1, 3])
        donnees[f"{prefixe}-ordre_lecture_texte"] = "9"
        page = self.client.post(self.adresse(), donnees)
        self.assertEqual(page.status_code, 400)
        self.assertEqual(page.context["partie_ouverte"], self.clarinette.pk)

    def test_choix_de_partie_tacet_puis_automatique(self):
        adresse = self.adresse()
        commun = {"action": "choix", "compte": self.camille.pk, "ensemble": str(self.harmonie.uuid)}
        self.client.post(adresse, commun | {"partie": str(self.trompette.uuid)})
        choix = ChoixPartie.objets_actifs.get(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=self.harmonie)
        self.assertEqual(choix.partie, self.trompette)
        self.client.post(adresse, commun | {"partie": "tacet"})
        choix.refresh_from_db()
        self.assertIsNone(choix.partie)
        self.client.post(adresse, commun | {"partie": "auto"})
        choix.refresh_from_db()
        self.assertTrue(choix.supprime)  # à la corbeille, jamais effacé
        self.client.post(adresse, commun | {"partie": str(self.clarinette.uuid)})
        self.assertEqual(ChoixPartie.objects.filter(oeuvre=self.oeuvre).count(), 1)  # réactivé, pas doublé

    def test_favori_et_repertoire(self):
        self.client.post(self.adresse(), {"action": "favori", "favori": "1"})
        self.assertTrue(Favori.objets_actifs.filter(utilisateur=self.camille, oeuvre=self.oeuvre).exists())
        self.client.post(self.adresse(), {"action": "favori", "favori": "0"})
        self.assertFalse(Favori.objets_actifs.filter(utilisateur=self.camille, oeuvre=self.oeuvre).exists())
        self.client.post(self.adresse(), {"action": "repertoire", "ensemble": str(self.harmonie.uuid), "statut": "a_travailler"})
        self.assertEqual(Repertoire.objets_actifs.get(oeuvre=self.oeuvre).statut, "a_travailler")
        self.client.post(self.adresse(), {"action": "repertoire", "ensemble": str(self.harmonie.uuid), "statut": "retirer"})
        self.assertFalse(Repertoire.objets_actifs.filter(oeuvre=self.oeuvre).exists())
        self.client.post(self.adresse(), {"action": "repertoire", "ensemble": str(self.harmonie.uuid), "statut": "actuel"})
        self.assertEqual(Repertoire.objects.filter(oeuvre=self.oeuvre).count(), 1)

    def test_corbeille_puis_restauration(self):
        self.client.post(self.adresse(), {"action": "corbeille_partie", "partie": str(self.trompette.uuid)})
        self.trompette.refresh_from_db()
        self.assertTrue(self.trompette.supprime)
        reponse = self.client.post(self.adresse(), {"action": "corbeille"})
        self.assertRedirects(reponse, reverse("web:bibliotheque"))
        self.assertTrue(Oeuvre.objects.get(pk=self.oeuvre.pk).supprime)
        self.assertEqual(self.client.get(self.adresse()).status_code, 404)
        page = self.client.get(reverse("web:corbeille"))
        self.assertContains(page, "Africa")
        self.client.post(reverse("web:corbeille"), {"action": "restaurer", "type": "oeuvre", "uuid": str(self.oeuvre.uuid)})
        self.assertFalse(Oeuvre.objects.get(pk=self.oeuvre.pk).supprime)
        self.assertTrue(Partie.objects.get(pk=self.trompette.pk).supprime)  # mise à la corbeille à part : reste

    def test_vider_la_corbeille_planifie_la_tache_avec_les_lots_vus(self):
        self.client.post(self.adresse(), {"action": "corbeille"})
        lots = self.client.get(reverse("web:corbeille")).context["lots"]
        self.assertEqual(len(lots), 1)
        self.client.post(reverse("web:corbeille"), {"action": "vider", "lots": lots + ["00000000-0000-4000-8000-000000000000"]})
        tache = Tache.objects.get(type="vider_corbeille")
        self.assertEqual(tache.parametres, {"par": self.camille.pk, "lots": lots})
        self.assertFalse(Oeuvre.objects.get(pk=self.oeuvre.pk).supprime is False)  # rien n'est effacé par la page

    def test_remplacer_sans_fichier(self):
        page = self.client.post(reverse("web:partie_remplacer", args=[self.clarinette.uuid]), {})
        self.assertEqual(page.status_code, 200)
        self.assertTrue(page.context["formulaire"].errors)


class FormationsTests(Base):
    def test_creer_une_formation(self):
        reponse = self.client.post(reverse("web:ensembles"), {"nom": "Big band", "type": "big_band", "couleur": "#8E2C48"})
        ensemble = self.harmonie.__class__.objets_actifs.get(nom="Big band")
        self.assertRedirects(reponse, reverse("web:ensemble", args=[ensemble.uuid]))
        self.assertTrue(Historique.objects.filter(objet_uuid=ensemble.uuid, action="creer").exists())

    def test_pupitres_et_repertoire(self):
        adresse = reverse("web:ensemble", args=[self.harmonie.uuid])
        self.client.post(adresse, {"action": "pupitre", "utilisateur": self.camille.pk, "instrument": instrument("Saxophone alto").pk,
                                   "transposition": "mib", "cle": "", "pupitre": "", "principal": "on"})
        pupitre = Pupitre.objets_actifs.get(utilisateur=self.camille, instrument__nom="Saxophone alto")
        self.assertTrue(pupitre.principal)
        self.client.post(adresse, {"action": "retirer_pupitre", "pupitre": str(pupitre.uuid)})
        pupitre.refresh_from_db()
        self.assertTrue(pupitre.supprime)
        self.client.post(adresse, {"action": "ajouter_oeuvre", "oeuvre": str(self.oeuvre_sans.uuid), "statut": "actuel"})
        ligne = Repertoire.objets_actifs.get(ensemble=self.harmonie, oeuvre=self.oeuvre_sans)
        page = self.client.get(adresse)
        self.assertContains(page, "Libertango")
        self.assertContains(page, "pas de partie")
        self.client.post(adresse, {"action": "statut", "ligne": str(ligne.uuid), "statut": "archive"})
        ligne.refresh_from_db()
        self.assertEqual(ligne.statut, "archive")

    def test_archiver(self):
        adresse = reverse("web:ensemble", args=[self.harmonie.uuid])
        self.client.post(adresse, {"action": "archiver", "archive": "1"})
        self.harmonie.refresh_from_db()
        self.assertTrue(self.harmonie.archive)


class SetlistsTests(Base):
    def test_creer_une_setlist(self):
        reponse = self.client.post(reverse("web:setlists"), {"titre": "Bal", "type": "concert", "ensemble": "", "date": "2099-07-14"})
        setlist = Setlist.objets_actifs.get(titre="Bal")
        self.assertRedirects(reponse, reverse("web:setlist", args=[setlist.uuid]))
        self.assertEqual(setlist.proprietaire, self.camille)

    def test_page_d_une_setlist(self):
        setlist = self.setlist()
        page = self.client.get(reverse("web:setlist", args=[setlist.uuid]))
        self.assertContains(page, "Reprise au signe")
        self.assertContains(page, "Entracte")
        self.assertContains(page, "Pas de partie")  # Libertango, pour les deux comptes
        self.assertEqual(page.context["etat"]["duree_totale"], 300)
        self.assertContains(page, reverse("web:livret", args=[setlist.uuid, self.sacha.profil.uuid]))

    def test_ajouter_ordonner_modifier_retirer(self):
        setlist = self.setlist()
        adresse = reverse("web:setlist", args=[setlist.uuid])
        partiel = self.client.post(adresse, {"action": "ajouter", "type": "texte", "texte": "Présentation"}, HTTP_HX_REQUEST="true")
        self.assertTemplateUsed(partiel, "web/setlists/_elements.html")
        setlist.refresh_from_db()
        cles = [e["cle"] for e in setlist.elements]
        self.assertEqual(len(cles), 4)
        nouvel_ordre = [cles[3], cles[0], cles[1], cles[2]]
        self.client.post(adresse, {"action": "ordre", "ordre": json.dumps(nouvel_ordre)}, HTTP_HX_REQUEST="true")
        setlist.refresh_from_db()
        self.assertEqual([e["cle"] for e in setlist.elements], nouvel_ordre)
        self.client.post(adresse, {"action": "element", "cle": cles[0], "note": "", "enchainer": "1"})
        setlist.refresh_from_db()
        element = next(e for e in setlist.elements if e["cle"] == cles[0])
        self.assertEqual(element, {"cle": cles[0], "type": "oeuvre", "oeuvre": str(self.oeuvre.uuid), "enchainer": True})
        self.client.post(adresse, {"action": "descendre", "cle": cles[3]})
        self.client.post(adresse, {"action": "retirer", "cle": cles[1]})
        setlist.refresh_from_db()
        self.assertEqual([e["cle"] for e in setlist.elements], [cles[0], cles[3], cles[2]])
        self.assertGreaterEqual(Historique.objects.filter(objet_uuid=setlist.uuid, action="modifier").count(), 4)

    def test_ordre_perime_refuse(self):
        """La liste affichée n'est plus celle du NAS : le glisser-déposer est refusé, avec ce qu'il faut faire."""
        setlist = self.setlist()
        avant, revision = list(setlist.elements), setlist.revision
        adresse = reverse("web:setlist", args=[setlist.uuid])
        reponse = self.client.post(adresse, {"action": "ordre", "ordre": '["e1"]'}, HTTP_HX_REQUEST="true")
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("rechargez la page, puis refaites le déplacement", reponse.json()["message"])
        reponse = self.client.post(adresse, {"action": "ordre", "ordre": '["e1"]'}, follow=True)
        self.assertContains(reponse, "cette setlist a changé ailleurs")
        setlist.refresh_from_db()
        self.assertEqual((setlist.elements, setlist.revision), (avant, revision))

    def test_erreur_lisible_en_htmx(self):
        setlist = self.setlist()
        reponse = self.client.post(
            reverse("web:setlist", args=[setlist.uuid]), {"action": "ajouter", "type": "oeuvre", "oeuvre": ""}, HTTP_HX_REQUEST="true"
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("Choisissez une œuvre", reponse.json()["message"])

    def test_oeuvres_de_meme_titre_proposees_sans_confusion(self):
        """Deux arrangements d'un même morceau : chaque proposition « Ajouter l'œuvre » est unique."""
        harmonie = creer_oeuvre("Amazing Grace", compositeur="John Newton", arrangeur="F. Dupont")
        jazz = creer_oeuvre("Amazing Grace", compositeur="John Newton", arrangeur="F. Dupont")
        sans_arrangeur = creer_oeuvre("Amazing Grace", compositeur="John Newton")
        setlist = self.setlist()
        page = self.client.get(reverse("web:setlist", args=[setlist.uuid]))
        options = re.findall(r'<option value="([^"]*)" data-uuid="([^"]+)"', page.content.decode())
        valeurs = [valeur for valeur, _ in options]
        self.assertEqual(len(valeurs), len(set(valeurs)), valeurs)
        par_uuid = {u: v for v, u in options}
        for oeuvre in (harmonie, jazz, sans_arrangeur):
            self.assertTrue(par_uuid[str(oeuvre.uuid)].startswith("Amazing Grace (John Newton)"))
        self.assertIn("arr. F. Dupont", par_uuid[str(harmonie.uuid)])
        # Dans la liste des morceaux aussi, l'arrangeur distingue les deux arrangements.
        setlist = self.setlist([{"type": "oeuvre", "oeuvre": str(harmonie.uuid)}, {"type": "oeuvre", "oeuvre": str(sans_arrangeur.uuid)}])
        elements = self.client.get(reverse("web:setlist", args=[setlist.uuid])).content.decode()
        elements = elements[elements.index('id="elements"'):elements.index('id="titre-ajouter"')]
        self.assertEqual(elements.count("arr. F. Dupont"), 1)

    def test_feuille_a4(self):
        setlist = self.setlist()
        reponse = self.client.get(reverse("web:feuille_setlist", args=[setlist.uuid]))
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertTrue(reponse.content.startswith(b"%PDF"))

    def test_livret_planifie_une_tache_sans_doublon(self):
        setlist = self.setlist()
        adresse = reverse("web:livret", args=[setlist.uuid, self.sacha.profil.uuid])
        self.client.post(adresse, {"annotations": "1"})
        self.client.post(adresse, {"annotations": "1"})
        tache = Tache.objects.get(type="livret_setlist")
        self.assertEqual(
            tache.parametres, {"setlist": str(setlist.uuid), "utilisateur": self.sacha.pk, "par": self.camille.pk, "annotations": True}
        )
        page = self.client.get(adresse, HTTP_HX_REQUEST="true")
        self.assertTemplateUsed(page, "web/exports/_taches.html")
        self.assertContains(page, "every 2s")
        self.assertContains(page, 'id="bouton-fabriquer"')
        self.assertContains(page, "Fabrication en cours…")
        # Le PDF est prêt : le fragment rechargé remet aussi le bouton « Fabriquer le PDF » (hors de la liste).
        tache = Tache.objects.get(type="livret_setlist")
        tache.etat = Tache.Etat.TERMINEE
        tache.resultat = {"chemin": "Exports/Livrets/essai.pdf", "resume": "ok"}
        tache.save()
        page = self.client.get(adresse, HTTP_HX_REQUEST="true").content.decode()
        self.assertNotIn("every 2s", page)
        bouton = re.search(r'<button[^>]*id="bouton-fabriquer"[^>]*>', page)
        self.assertIsNotNone(bouton, page)
        self.assertIn('hx-swap-oob="true"', bouton.group(0))
        self.assertNotIn("disabled", bouton.group(0))
        self.assertIn("Fabriquer le PDF", page)
        # Page complète : un seul bouton (pas de copie « hors bande »).
        complete = self.client.get(adresse).content.decode()
        self.assertEqual(complete.count('id="bouton-fabriquer"'), 1)
        self.assertNotIn("hx-swap-oob", complete)


class DiversTests(Base):
    def test_reglages_profil_et_seuil(self):
        self.client.post(reverse("web:reglages"), {"action": "profil", "nom_affiche": "Camille D.", "couleur": "#1F4E79"})
        self.camille.profil.refresh_from_db()
        self.assertEqual(self.camille.profil.nom_affiche, "Camille D.")
        self.client.post(reverse("web:reglages"), {"action": "seuil", "seuil": "85"})
        self.assertEqual(Reglage.lire("seuil_validation_masse"), 0.85)
        self.client.post(reverse("web:reglages"), {"action": "seuil", "seuil": "20"})
        self.assertEqual(Reglage.lire("seuil_validation_masse"), 0.85)

    def test_historique_filtre_par_objet(self):
        self.client.post(reverse("web:oeuvre", args=[self.oeuvre.uuid]), {"action": "favori", "favori": "1"})
        page = self.client.get(reverse("web:historique"), {"q": "favoris"})
        self.assertContains(page, "ajoutée aux favoris")
        page = self.client.get(reverse("web:historique"), {"objet": "illisible"})
        self.assertEqual(page.status_code, 200)

    def test_il_me_manque(self):
        Repertoire(ensemble=self.harmonie, oeuvre=self.oeuvre_sans, statut="actuel").save()
        page = self.client.get(reverse("web:manquants"))
        self.assertContains(page, "Libertango")
        self.assertNotContains(page, "Africa")
