"""
Fiches web ouvertes depuis un moment (§8.2) : la page de la setlist, la fiche d'une partie, celle d'une
œuvre et celle d'une formation envoient, avec leurs champs, les valeurs affichées à leur chargement
(champs cachés « initial-… »). Seuls les champs que la personne a changés s'écrivent ; ce qu'une
tablette, Claude ou l'autre compte a changé entre-temps reste.
"""
import json
import re
import uuid

from django.test import TestCase
from django.urls import reverse

from bibliotheque import echanges, ordre_lecture
from bibliotheque.models import Ensemble, Historique, Oeuvre, Partie, Pupitre, Repertoire, Setlist
from bibliotheque.setlists import enregistrer_setlist
from bibliotheque.tests.outils import DossiersTemporaires, creer_compte, creer_ensemble, creer_fichier, creer_oeuvre, creer_partie, instrument
from synchro.models import Appareil


def champs_du_formulaire(html, debut, fin="</form>"):
    """Les champs (nom → valeur) d'un formulaire de la page, comme le navigateur les enverrait."""
    morceau = html[html.index(debut):]
    morceau = morceau[: morceau.index(fin)]
    champs = {}
    for balise in re.findall(r"<input[^>]*>", morceau):
        nom = re.search(r'name="([^"]+)"', balise)
        if not nom or ('type="checkbox"' in balise and "checked" not in balise):
            continue
        valeur = re.search(r'value="([^"]*)"', balise)
        champs[nom.group(1)] = valeur.group(1) if valeur else ""
    for nom, contenu in re.findall(r'<textarea[^>]*name="([^"]+)"[^>]*>\n?(.*?)</textarea>', morceau, re.S):
        champs[nom] = contenu
    for nom, options in re.findall(r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', morceau, re.S):
        choisie = re.search(r'<option value="([^"]*)"[^>]*selected', options)
        champs[nom] = choisie.group(1) if choisie else ""
    return {nom: valeur.replace("&#x27;", "'").replace("&amp;", "&") for nom, valeur in champs.items()}


class Base(DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.client.force_login(self.camille)
        self.appareil = Appareil.objects.create(
            utilisateur=self.camille, nom="Tablette de Camille", jeton_empreinte=uuid.uuid4().hex * 2
        )

    def tablette(self, objet, type_objet, donnees, base):
        """Un changement envoyé par la tablette de Camille (même fonction que l'API v1)."""
        objet.refresh_from_db()
        resultat = echanges.appliquer_changements(
            [{"type": type_objet, "uuid": str(objet.uuid), "id_changement": str(uuid.uuid4()),
              "base_revision": objet.revision, "age_ms": 0, "donnees": donnees, "base": base}],
            utilisateur=self.camille, appareil=self.appareil, via="tablette", horloge_envoi=None,
        )["resultats"][0]
        self.assertEqual(resultat["statut"], "applique", resultat)


class SetlistOuverteDepuisUnMomentTests(Base):
    def setUp(self):
        super().setUp()
        self.harmonie = creer_ensemble("Harmonie")
        self.setlist = enregistrer_setlist(
            {"titre": "Concert de printemps", "ensemble": self.harmonie, "date": "2099-04-04", "heure": "20:00",
             "lieu": "Salle des fêtes", "notes": "Tenue noire\nArrivée 19 h"},
            par=self.camille, via="web",
        )
        self.adresse = reverse("web:setlist", args=[self.setlist.uuid])
        page = self.client.get(self.adresse).content.decode()
        self.formulaire = champs_du_formulaire(page, '<input type="hidden" name="action" value="modifier">')

    def test_la_page_transmet_les_valeurs_affichees(self):
        for nom in ("titre", "type", "ensemble", "date", "heure", "lieu", "notes"):
            self.assertIn(f"initial-{nom}", self.formulaire)
        self.assertEqual(self.formulaire["initial-lieu"], "Salle des fêtes")
        self.assertEqual(self.formulaire["initial-ensemble"], self.formulaire["ensemble"])

    def test_un_champ_change_par_une_tablette_reste(self):
        self.tablette(self.setlist, "setlist", {"lieu": "Église Saint-Martin"}, {"lieu": "Salle des fêtes"})
        envoye = {**self.formulaire, "heure": "20:30"}  # la page, ouverte avant, n'a changé que l'heure
        reponse = self.client.post(self.adresse, envoye)
        self.assertRedirects(reponse, self.adresse)
        self.setlist.refresh_from_db()
        self.assertEqual(self.setlist.lieu, "Église Saint-Martin")
        self.assertEqual(self.setlist.heure.strftime("%H:%M"), "20:30")
        self.assertEqual(self.setlist.notes, "Tenue noire\nArrivée 19 h")
        self.assertEqual(Setlist.objects.count(), 1)

    def test_rien_de_change(self):
        self.tablette(self.setlist, "setlist", {"lieu": "Église Saint-Martin"}, {"lieu": "Salle des fêtes"})
        self.setlist.refresh_from_db()
        revision = self.setlist.revision
        reponse = self.client.post(self.adresse, self.formulaire, follow=True)
        self.assertContains(reponse, "Rien n&#x27;a changé")
        self.setlist.refresh_from_db()
        self.assertEqual((self.setlist.revision, self.setlist.lieu), (revision, "Église Saint-Martin"))

    def test_conflit_annonce_la_version_gardee(self):
        self.tablette(self.setlist, "setlist", {"lieu": "Église Saint-Martin"}, {"lieu": "Salle des fêtes"})
        reponse = self.client.post(self.adresse, {**self.formulaire, "lieu": "Salle polyvalente"}, follow=True)
        self.setlist.refresh_from_db()
        self.assertEqual(self.setlist.lieu, "Salle polyvalente")
        copie = Setlist.objets_actifs.exclude(pk=self.setlist.pk).get()
        self.assertEqual(copie.lieu, "Église Saint-Martin")
        self.assertContains(reponse, "cette setlist a aussi été modifiée ailleurs")
        self.assertContains(reponse, f"« {copie.titre} »")

    def test_formation_mise_a_la_corbeille_entre_temps(self):
        """La formation affichée n'existe plus : le formulaire est refusé, avec le dialogue rouvert."""
        from bibliotheque import corbeille

        corbeille.mettre_a_la_corbeille(self.harmonie, par=self.camille, via="web")
        reponse = self.client.post(self.adresse, {**self.formulaire, "notes": "Changées"})
        self.assertEqual(reponse.status_code, 400)
        self.assertTrue(reponse.context["ouvrir_fiche"])
        self.assertContains(reponse, "data-ouvrir", status_code=400)
        self.assertContains(reponse, "Cette formation n&#x27;est plus proposée", status_code=400)
        self.assertContains(reponse, "Changées", status_code=400)  # la saisie revient avec le formulaire


class PartieOuverteDepuisUnMomentTests(Base):
    def setUp(self):
        super().setUp()
        self.oeuvre = creer_oeuvre("Africa", compositeur="Toto")
        self.partie = creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1", fichier=creer_fichier(nb_pages=4))
        self.adresse = reverse("web:oeuvre", args=[self.oeuvre.uuid])
        page = self.client.get(self.adresse).content.decode()
        self.formulaire = champs_du_formulaire(page, '<input type="hidden" name="action" value="partie">')
        self.assertEqual(self.formulaire["partie"], str(self.partie.uuid))
        self.prefixe = f"p{self.partie.pk}"

    def test_la_fiche_transmet_les_valeurs_affichees(self):
        self.assertIn(f"initial-{self.prefixe}-ordre_lecture_texte", self.formulaire)
        self.assertIn(f"initial-{self.prefixe}-pupitre", self.formulaire)
        self.assertEqual(self.formulaire[f"initial-{self.prefixe}-instrument"], self.formulaire[f"{self.prefixe}-instrument"])

    def test_l_ordre_de_lecture_d_une_tablette_reste(self):
        """La tablette enregistre une reprise pendant que la fiche est ouverte ; la page ne change que le pupitre."""
        self.tablette(self.partie, "partie", {"ordre_lecture": [0, 1, 2, 1, 2, 3]}, {"ordre_lecture": None})
        reponse = self.client.post(self.adresse, {**self.formulaire, f"{self.prefixe}-pupitre": "2"})
        self.assertRedirects(reponse, self.adresse + f"#partie-{self.partie.uuid}", fetch_redirect_response=False)
        self.partie.refresh_from_db()
        self.assertEqual(self.partie.pupitre, "2")
        self.assertEqual(self.partie.ordre_lecture, [0, 1, 2, 1, 2, 3])

    def test_les_reglages_de_pages_d_une_tablette_restent(self):
        self.tablette(self.partie, "partie", {"pages": {"0": {"rotation": 90}}}, {"pages": {"0": {"rotation": 0}}})
        self.client.post(self.adresse, {**self.formulaire, f"{self.prefixe}-notes": "Solo"})
        self.partie.refresh_from_db()
        self.assertEqual(self.partie.pages[0]["rotation"], 90)
        self.assertEqual(self.partie.notes, "Solo")

    def test_le_meme_champ_change_des_deux_cotes(self):
        self.tablette(self.partie, "partie", {"ordre_lecture": [0, 1, 0, 1]}, {"ordre_lecture": None})
        reponse = self.client.post(self.adresse, {**self.formulaire, f"{self.prefixe}-ordre_lecture_texte": "1-4, 4"}, follow=True)
        self.partie.refresh_from_db()
        self.assertEqual(self.partie.ordre_lecture, ordre_lecture.lire("1-4, 4", 4))
        conflit = Historique.objects.filter(objet_uuid=self.partie.uuid, action="conflit").latest("id")
        self.assertEqual(conflit.details["champs"], ["ordre_lecture"])
        self.assertEqual(conflit.details["serveur"]["ordre_lecture"], [0, 1, 0, 1])
        self.assertIn("ordre_lecture « 1-2, 1-2 »", conflit.resume)  # lisible sur la page Historique
        # La page dit ce qui s'est passé et où retrouver l'ancienne valeur.
        self.assertContains(reponse, "« Ordre de lecture » avait aussi été changé ailleurs")
        self.assertContains(reponse, "notée dans l&#x27;Historique")

    def test_rien_de_change(self):
        self.tablette(self.partie, "partie", {"ordre_lecture": [0, 1, 0, 1]}, {"ordre_lecture": None})
        self.partie.refresh_from_db()
        revision = self.partie.revision
        reponse = self.client.post(self.adresse, self.formulaire, follow=True)
        self.assertContains(reponse, "Rien n&#x27;a changé")
        self.partie.refresh_from_db()
        self.assertEqual((self.partie.revision, self.partie.ordre_lecture), (revision, [0, 1, 0, 1]))

    def test_ordre_des_parties_par_la_fonction_partagee(self):
        """Une partie ne s'écrit que par parties.modifier_partie (champs choisis), jamais par ecritures.modifier."""
        from unittest import mock

        from web import ecritures

        modifier = ecritures.modifier

        def surveiller(objet, *arguments, **options):
            self.assertNotIsInstance(objet, Partie, "une partie écrite par ecritures.modifier (save() complet)")
            return modifier(objet, *arguments, **options)

        seconde = creer_partie(self.oeuvre, "Trompette", fichier=creer_fichier(nb_pages=1))
        with mock.patch.object(ecritures, "modifier", surveiller):
            self.client.post(self.adresse, {"action": "ordre_parties", "ordre": [str(seconde.uuid), str(self.partie.uuid)]})
            self.client.post(self.adresse, {**self.formulaire, f"{self.prefixe}-notes": "Solo"})
        self.assertEqual(
            list(Partie.objets_actifs.filter(oeuvre=self.oeuvre).order_by("ordre").values_list("uuid", flat=True)),
            [seconde.uuid, self.partie.uuid],
        )
        ligne = Historique.objects.filter(objet_uuid=self.partie.uuid, action="modifier").latest("id")
        self.assertEqual(ligne.via, "web")


class OeuvreOuverteDepuisUnMomentTests(Base):
    """
    La fiche d'une œuvre restée ouverte pendant que Claude (modifier_oeuvre) corrige la même œuvre :
    l'enregistrer ne doit pas remettre les anciennes valeurs (K1).
    """

    def setUp(self):
        super().setUp()
        self.oeuvre = creer_oeuvre("Libertango", compositeur="Astor Piazzola")
        self.oeuvre.notes = "Solo de bandonéon\nau début"
        self.oeuvre.etiquettes = ["tango"]
        self.oeuvre.save()
        self.adresse = reverse("web:oeuvre", args=[self.oeuvre.uuid])
        page = self.client.get(self.adresse).content.decode()
        self.formulaire = champs_du_formulaire(page, '<input type="hidden" name="action" value="modifier">')
        # Le navigateur renvoie les fins de ligne d'une zone de texte en « \r\n ».
        self.formulaire["notes"] = self.formulaire["notes"].replace("\n", "\r\n")

    def claude(self, **champs):
        from connecteur import mcp_outils

        resultat = mcp_outils.appeler("modifier_oeuvre", {"uuid": str(self.oeuvre.uuid), "champs": champs}, self.camille)
        self.assertFalse(resultat["isError"], resultat)
        return json.loads(resultat["content"][0]["text"])

    def test_la_fiche_transmet_les_valeurs_affichees(self):
        for nom in ("titre", "compositeur", "notes", "etiquettes_texte", "duree_secondes"):
            self.assertIn(f"initial-{nom}", self.formulaire)
        self.assertEqual(self.formulaire["initial-compositeur"], "Astor Piazzola")

    def test_un_champ_corrige_par_claude_reste(self):
        self.claude(compositeur="Astor Piazzolla")
        reponse = self.client.post(self.adresse, {**self.formulaire, "arrangeur": "J. Dupont"}, follow=True)
        self.assertContains(reponse, "Fiche enregistrée.")
        self.oeuvre.refresh_from_db()
        self.assertEqual(self.oeuvre.compositeur, "Astor Piazzolla")
        self.assertEqual(self.oeuvre.arrangeur, "J. Dupont")
        self.assertEqual(self.oeuvre.notes, "Solo de bandonéon\nau début")
        self.assertFalse(Historique.objects.filter(objet_uuid=self.oeuvre.uuid, action="conflit").exists())

    def test_rien_de_change(self):
        self.claude(etiquettes=["tango", "bis"], duree_secondes=200)
        self.oeuvre.refresh_from_db()
        revision = self.oeuvre.revision
        reponse = self.client.post(self.adresse, self.formulaire, follow=True)
        self.assertContains(reponse, "Rien n&#x27;a changé")
        self.oeuvre.refresh_from_db()
        self.assertEqual((self.oeuvre.revision, self.oeuvre.etiquettes, self.oeuvre.duree_secondes), (revision, ["tango", "bis"], 200))

    def test_le_meme_champ_change_des_deux_cotes(self):
        """La valeur de la personne gagne ; celle de Claude est notée dans l'historique et la page le dit."""
        self.claude(titre="Libertango (Piazzolla)")
        reponse = self.client.post(self.adresse, {**self.formulaire, "titre": "Libertango !"}, follow=True)
        self.oeuvre.refresh_from_db()
        self.assertEqual(self.oeuvre.titre, "Libertango !")
        conflit = Historique.objects.filter(objet_uuid=self.oeuvre.uuid, action="conflit").get()
        self.assertEqual(conflit.details["champs"], ["titre"])
        self.assertEqual(conflit.details["serveur"]["titre"], "Libertango (Piazzolla)")
        self.assertEqual(conflit.details["recu"]["titre"], "Libertango !")
        historique = self.client.get(reverse("web:historique"))
        self.assertContains(historique, "titre « Libertango (Piazzolla) »")
        self.assertContains(reponse, "aussi été changé ailleurs")
        self.assertContains(reponse, "Titre")

    def test_une_page_sans_valeurs_affichees_ecrit_comme_avant(self):
        """Une page ouverte avant la mise à jour (sans champs « initial-… ») écrit encore ce qu'elle envoie."""
        sans_base = {nom: valeur for nom, valeur in self.formulaire.items() if not nom.startswith("initial-")}
        self.client.post(self.adresse, {**sans_base, "titre": "Libertango !"})
        self.oeuvre.refresh_from_db()
        self.assertEqual(self.oeuvre.titre, "Libertango !")


class FormationOuverteDepuisUnMomentTests(Base):
    """Deux pages de la même formation ouvertes (les deux comptes) : chacune ne change que ses champs (K1)."""

    def setUp(self):
        super().setUp()
        self.harmonie = creer_ensemble("Harmonie municipale")
        self.adresse = reverse("web:ensemble", args=[self.harmonie.uuid])
        page = self.client.get(self.adresse).content.decode()
        self.formulaire = champs_du_formulaire(page, '<input type="hidden" name="action" value="modifier">')

    def test_la_fiche_transmet_les_valeurs_affichees(self):
        for nom in ("nom", "type", "couleur", "description"):
            self.assertIn(f"initial-{nom}", self.formulaire)

    def test_pupitre_ajoute_pendant_la_mise_a_la_corbeille(self):
        """La formation, lue avant, part à la corbeille : aucun pupitre actif n'est écrit dedans."""
        from bibliotheque import corbeille
        from web import ecritures

        corbeille.mettre_a_la_corbeille(Ensemble.objects.get(pk=self.harmonie.pk), par=self.camille, via="web")
        self.assertFalse(self.harmonie.supprime)  # l'objet lu avant ne le sait pas
        with self.assertRaisesMessage(ecritures.EcritureRefusee, "corbeille"):
            ecritures.ajouter_pupitre(self.harmonie, self.camille, instrument("Tuba"), par=self.camille)
        self.assertFalse(Pupitre.objects.exists())

    def test_repertoire_pendant_la_mise_a_la_corbeille(self):
        """La formation ou l'œuvre, lue avant, part à la corbeille : aucune ligne active n'est écrite."""
        from bibliotheque import corbeille
        from web import ecritures

        oeuvre = creer_oeuvre("Valse du Moulin")
        autre = creer_ensemble("Fanfare du Pré")
        corbeille.mettre_a_la_corbeille(Oeuvre.objects.get(pk=oeuvre.pk), par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(Ensemble.objects.get(pk=autre.pk), par=self.camille, via="web")
        for formation, morceau in ((self.harmonie, oeuvre), (autre, creer_oeuvre("Marche du Lavoir"))):
            with self.assertRaisesMessage(ecritures.EcritureRefusee, "corbeille"):
                ecritures.mettre_au_repertoire(formation, morceau, "actuel", par=self.camille)
        self.assertFalse(Repertoire.objets_actifs.exists())

    def test_un_champ_change_sur_l_autre_page_reste(self):
        from django.test import Client

        sacha = creer_compte("sacha")
        autre = Client()
        autre.force_login(sacha)
        page = autre.get(self.adresse).content.decode()
        formulaire = champs_du_formulaire(page, '<input type="hidden" name="action" value="modifier">')
        autre.post(self.adresse, {**formulaire, "description": "Répétitions le jeudi\r\nà 20 h"})
        self.client.post(self.adresse, {**self.formulaire, "couleur": "#aa3300"})
        self.harmonie.refresh_from_db()
        self.assertEqual(self.harmonie.couleur, "#aa3300")
        self.assertEqual(self.harmonie.description, "Répétitions le jeudi\nà 20 h")
        self.assertEqual(self.harmonie.nom, "Harmonie municipale")
