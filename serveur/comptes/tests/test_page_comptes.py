"""
Page Comptes de l'administrateur et « Qui voit cette formation ? » (architecture §8.2) : rôle, groupes visibles,
partage des annotations, désactivation. Les règles sont dans comptes.services (test_services.py) ; ici, ce que
la page envoie et ce qu'elle répond.
"""
import datetime
import re

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from bibliotheque import droits, echanges
from bibliotheque.models import Annotation, Historique, Reglage, Repertoire, Setlist
from bibliotheque.tests.outils import (
    MOT_DE_PASSE, creer_compte, creer_ensemble, creer_fichier, creer_oeuvre, creer_partie, creer_pupitre,
)
from comptes.forms import NOMBRE_MAX_COMPTES, TROP_DE_COMPTES
from comptes.models import EtatCompte


class Page(TestCase):
    url = reverse("comptes:comptes")

    def setUp(self):
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha", administrateur=False)
        for compte, nom in ((self.camille, "Camille"), (self.sacha, "Sacha")):
            compte.profil.nom_affiche = nom
            compte.profil.save()
        self.harmonie = creer_ensemble("Harmonie de démonstration", cree_par=self.camille)
        self.quatuor = creer_ensemble("Quatuor", cree_par=self.camille)
        droits.ouvrir_formation(self.sacha, self.harmonie)
        self.client.force_login(self.camille)

    def formulaire(self, compte):
        """Ce qu'envoie la carte du compte telle que la page la montre."""
        page = self.client.get(self.url).content.decode()
        carte = page[page.index(f'id="compte-{compte.pk}"'):]
        carte = carte[carte.index('class="formulaire droits-compte'):carte.index("</form>")]
        champs = {}
        for balise in re.findall(r"<input[^>]*>", carte):
            nom, valeur = (re.search(rf'{attribut}="([^"]*)"', balise).group(1) for attribut in ("name", "value"))
            if nom != "csrfmiddlewaretoken" and ("hidden" in balise or "checked" in balise):
                champs.setdefault(nom, []).append(valeur)
        return champs

    def formations(self, compte):
        return set(EtatCompte.de(compte).formations.all())

    def concert(self, dans=7):
        setlist = Setlist(titre="Concert d'été", ensemble=self.harmonie, date=timezone.localdate() + datetime.timedelta(days=dans))
        setlist.save()
        return setlist


class ApresUneRestaurationTests(Page):
    """Une sauvegarde peut rouvrir un groupe fermé depuis (§10.3) : on le dit jusqu'à ce que ce soit vérifié."""

    def test_bandeau_jusqu_a_la_confirmation(self):
        self.assertNotContains(self.client.get(self.url), "sauvegarde a été restaurée")
        Reglage.ecrire(Reglage.COMPTES_A_VERIFIER, "2026-12-21")
        self.assertContains(self.client.get(reverse("web:accueil")), "Vérifiez la page Comptes")
        self.assertContains(self.client.get(self.url), "Une sauvegarde a été restaurée le 21 décembre 2026.")
        self.client.post(self.url, {"action": "comptes_verifies"})
        self.assertNotContains(self.client.get(self.url), "sauvegarde a été restaurée")
        self.assertNotContains(self.client.get(reverse("web:accueil")), "Vérifiez la page Comptes")

    def test_rien_pour_un_simple_utilisateur(self):
        Reglage.ecrire(Reglage.COMPTES_A_VERIFIER, "2026-12-21")
        self.client.force_login(self.sacha)
        self.assertNotContains(self.client.get(reverse("web:accueil")), "Vérifiez la page Comptes")
        self.client.post(self.url, {"action": "comptes_verifies"})
        self.assertEqual(Reglage.lire(Reglage.COMPTES_A_VERIFIER), "2026-12-21")


class IdentifiantsTests(Page):
    def test_aucun_identifiant_en_double(self):
        """Une étiquette mènerait sinon au champ caché d'une autre carte (mot de passe provisoire)."""
        ids = re.findall(r'\sid="([^"]+)"', self.client.get(self.url).content.decode())
        self.assertEqual({i for i in ids if ids.count(i) > 1}, set())


class AjouterTests(Page):
    """Le rôle, les groupes et le partage se choisissent à la création : sinon, personne ne pense à y revenir."""

    def ajouter(self, **champs):
        donnees = {
            "action": "ajouter", "identifiant": "dominique", "nom_affiche": "Dominique", "couleur": "#2E7D32",
            "mot_de_passe": "provisoire-2026-ok", "role": "utilisateur", **champs,
        }  # fmt: skip
        page = self.client.post(self.url, donnees, follow=True)
        return get_user_model().objects.get(username="dominique"), page

    def tirees(self, compte):
        """Les annotations qui partent sur les tablettes de ce compte."""
        return {objet["uuid"] for objet in echanges.tirer(0, compte=compte)["objets"] if objet["type"] == "annotation"}

    def annoter(self, compte):
        partie = creer_partie(creer_oeuvre("Marche", cree_par=self.camille), "Trompette", fichier=creer_fichier())
        self.client.post(reverse("web:ensemble", args=[self.harmonie.uuid]), {"action": "ajouter_oeuvre", "oeuvre": str(partie.oeuvre.uuid)})
        annotation = Annotation(utilisateur=compte, partie=partie, page=0, type="texte", donnees={"x": 0.1, "y": 0.1, "texte": "piano"})
        annotation.save()
        return str(annotation.uuid)

    def test_avec_partage(self):
        page = self.client.get(self.url).content.decode()
        ajout = page[page.index('id="ajouter"'):]
        self.assertIn("Camille (vous)", ajout)
        self.assertIn("Laissez vide pour un proche qui garde les siennes", ajout)
        annotation = self.annoter(self.camille)
        dominique, page = self.ajouter(formations=[self.harmonie.pk], partage_avec=[self.camille.pk])
        self.assertContains(page, "Dominique partage ses annotations avec Camille.")
        self.assertEqual({e.utilisateur for e in EtatCompte.de(dominique).partage_avec.all()}, {self.camille})
        self.assertEqual({e.utilisateur for e in EtatCompte.de(self.camille).partage_avec.all()}, {dominique})
        self.assertEqual(self.formations(dominique), {self.harmonie})
        self.assertFalse(EtatCompte.de(dominique).administrateur)
        # Dans les deux sens, jusque sur les tablettes.
        self.assertIn(annotation, self.tirees(dominique))
        self.assertIn(self.annoter(dominique), self.tirees(self.camille))

    def test_sans_partage(self):
        annotation = self.annoter(self.camille)
        dominique, page = self.ajouter(formations=[self.harmonie.pk])
        self.assertContains(page, "Dominique ne partage ses annotations avec personne.")
        self.assertFalse(EtatCompte.de(dominique).partage_avec.exists())
        self.assertFalse(EtatCompte.de(self.camille).partage_avec.exists())
        self.assertNotIn(annotation, self.tirees(dominique))
        self.assertNotIn(self.annoter(dominique), self.tirees(self.camille))
        # Son instrument lui sera demandé dans le groupe ; l'administrateur peut le faire pour lui.
        self.assertContains(page, "Gérer la formation")

    def test_un_administrateur(self):
        dominique, page = self.ajouter(role="administrateur")
        self.assertTrue(EtatCompte.de(dominique).administrateur)
        self.assertContains(page, "Dominique est administrateur")

    def test_un_refus_se_voit(self):
        """L'erreur est à 2 000 px du haut de la page : le message dit que rien n'est créé, l'adresse y ramène."""
        page = self.client.get(self.url).content.decode()
        self.assertIn(f'<form method="post" action="{self.url}#ajouter"', page[page.index('id="ajouter"'):])
        donnees = {"action": "ajouter", "identifiant": "sacha", "couleur": "#2E7D32", "mot_de_passe": "provisoire-2026-ok"}
        page = self.client.post(self.url, donnees)
        self.assertEqual([str(m) for m in page.context["messages"]],
                         ["Le compte n'est pas créé : corrigez ce qui est en rouge, puis recommencez."])
        self.assertContains(page, "Cet identifiant est déjà pris.")
        # Un groupe supprimé pendant que la page était ouverte : le refus s'explique, lui aussi, près des cases.
        page = self.client.post(self.url, donnees | {"identifiant": "dominique", "formations": ["99999"]})
        ajout = page.content.decode()
        ajout = ajout[ajout.index('id="ajouter"'):]
        self.assertRegex(ajout, r'(?s)<fieldset class="[^"]*groupes-visibles en-erreur">.*class="erreurs-champ"')
        self.assertFalse(get_user_model().objects.filter(username="dominique").exists())

    def test_trop_de_comptes(self):
        for numero in range(NOMBRE_MAX_COMPTES - 2):
            creer_compte(f"compte-{numero}", administrateur=False)
        page = self.client.post(self.url, {"identifiant": "dominique", "couleur": "#2E7D32", "mot_de_passe": "provisoire-2026-ok"})
        self.assertEqual([str(m) for m in page.context["messages"]], [f"Le compte n'est pas créé. {TROP_DE_COMPTES}"])

    def test_la_reponse_mene_au_nouveau_compte(self):
        dominique, page = self.ajouter()
        self.assertEqual(page.redirect_chain, [(f"{self.url}#compte-{dominique.pk}", 302)])

    def test_un_formulaire_refuse_garde_les_choix(self):
        page = self.client.post(self.url, {
            "action": "ajouter", "identifiant": "dominique", "couleur": "#2E7D32", "mot_de_passe": "court",
            "role": "administrateur", "partage_avec": [self.camille.pk],
        }).content.decode()  # fmt: skip
        ajout = page[page.index('id="ajouter"'):]
        self.assertRegex(ajout, r'value="administrateur"[^>]*checked')
        self.assertRegex(ajout, rf'name="partage_avec"[^>]*value="{self.camille.pk}"[^>]*checked')
        self.assertFalse(get_user_model().objects.filter(username="dominique").exists())


class DroitsTests(Page):
    def test_ouvrir_et_fermer_un_groupe(self):
        champs = self.formulaire(self.sacha)
        self.assertEqual(champs["formations"], [str(self.harmonie.pk)])
        champs["formations"] = [str(self.quatuor.pk)]
        reponse = self.client.post(self.url, champs, follow=True)
        self.assertEqual(self.formations(self.sacha), {self.quatuor})
        self.assertContains(reponse, "Sacha voit la formation « Quatuor », ne voit plus la formation « Harmonie de démonstration ».")

    def test_enregistrer_sans_rien_changer_n_ecrit_rien(self):
        """Une formation ouverte ailleurs pendant que la page était affichée n'est pas refermée."""
        champs = self.formulaire(self.sacha)
        droits.ouvrir_formation(self.sacha, self.quatuor)
        self.assertContains(self.client.post(self.url, champs, follow=True), "Rien n&#x27;a changé.")
        self.assertEqual(self.formations(self.sacha), {self.harmonie, self.quatuor})
        champs["formations"] = []  # décocher l'harmonie, sans toucher à l'autre
        self.client.post(self.url, champs)
        self.assertEqual(self.formations(self.sacha), {self.quatuor})

    def test_role_et_partage(self):
        champs = self.formulaire(self.sacha) | {"role": ["administrateur"], "partage_avec": [str(self.camille.pk)]}
        reponse = self.client.post(self.url, champs, follow=True)
        self.assertContains(reponse, "Sacha devient administrateur, partage ses annotations avec Camille.")
        self.assertTrue(droits.est_administrateur(self.sacha))
        self.assertIn(self.sacha.pk, droits.cercle(self.camille))
        # Retour en arrière : sans toucher aux cases, il retrouve son harmonie.
        self.client.post(self.url, self.formulaire(self.sacha) | {"role": ["utilisateur"]})
        self.assertFalse(droits.est_administrateur(self.sacha))
        self.assertEqual(self.formations(self.sacha), {self.harmonie})

    def test_retirer_un_groupe_avant_un_concert_demande_confirmation(self):
        self.concert()
        champs = self.formulaire(self.sacha) | {"formations": []}
        reponse = self.client.post(self.url, champs)
        self.assertTemplateUsed(reponse, "comptes/confirmer.html")
        self.assertContains(reponse, "Concert d&#x27;été")
        self.assertEqual(self.formations(self.sacha), {self.harmonie})  # rien d'écrit avant l'accord
        self.assertFalse(Historique.objects.filter(action="changer_compte").exists())
        self.client.post(self.url, champs | {"confirme": "1"})
        self.assertEqual(self.formations(self.sacha), set())

    def test_pas_de_question_pour_la_setlist_personnelle_d_un_autre(self):
        """Un administrateur la voit sur le site, jamais sur ses tablettes : il ne perd rien en changeant de rôle."""
        droits.ouvrir_formation(self.camille, self.harmonie)
        for compte in (self.camille, self.sacha):
            EtatCompte.objects.filter(utilisateur=compte).update(administrateur=True)
        dominique = creer_compte("dominique", administrateur=False)
        Setlist(titre="Bœuf de Dominique", proprietaire=dominique, date=timezone.localdate()).save()
        champs = self.formulaire(self.sacha) | {"role": ["utilisateur"]}
        self.assertRedirects(self.client.post(self.url, champs), f"{self.url}#compte-{self.sacha.pk}", fetch_redirect_response=False)
        self.assertFalse(EtatCompte.de(self.sacha).administrateur)

    def test_ce_qu_un_autre_perdrait_est_dit_aussi(self):
        """Le quatuor fermé à Sacha, sa setlist n'ouvre plus la Valse à Dominique : elle est dans la même page (§4.7)."""
        dominique = creer_compte("dominique", administrateur=False)
        droits.ouvrir_formation(self.sacha, self.quatuor)
        droits.ouvrir_formation(dominique, self.harmonie)
        valse = creer_oeuvre("Valse", cree_par=self.camille)
        Repertoire(ensemble=self.quatuor, oeuvre=valse).save()
        concert = self.concert()
        concert.proprietaire = self.sacha
        concert.elements = [{"cle": "a" * 32, "type": "oeuvre", "oeuvre": str(valse.uuid)}]
        concert.save()
        champs = self.formulaire(self.sacha) | {"formations": [self.harmonie.pk]}
        reponse = self.client.post(self.url, champs)
        self.assertContains(reponse, "« Valse » ne sera plus visible pour Sacha et dominique.")
        self.assertContains(reponse, "au répertoire d&#x27;une formation")
        self.assertEqual(self.formations(self.sacha), {self.harmonie, self.quatuor})
        # Le remède que dit la page : au répertoire de l'harmonie, le même geste ne demande plus rien.
        Repertoire(ensemble=self.harmonie, oeuvre=valse).save()
        self.client.post(self.url, champs)
        self.assertEqual(self.formations(self.sacha), {self.harmonie})

    def test_pas_de_question_pour_un_concert_passe(self):
        self.concert(dans=-1)
        self.client.post(self.url, self.formulaire(self.sacha) | {"formations": []})
        self.assertEqual(self.formations(self.sacha), set())

    def test_son_propre_role_reste(self):
        """Ni sur la page, ni par une requête faite à la main : il doit toujours rester un administrateur."""
        self.assertNotIn("role", self.formulaire(self.camille))
        reponse = self.client.post(
            self.url, {"action": "droits", "compte": self.camille.pk, "role": "utilisateur", "vu_role": "administrateur"}, follow=True
        )
        self.assertContains(reponse, "Vous ne pouvez pas changer votre propre rôle")
        self.assertTrue(droits.est_administrateur(self.camille))

    def test_demandes_faussees(self):
        for donnees, statut in (
            ({"action": "droits", "compte": "abc"}, 404),
            ({"action": "droits", "compte": "99999"}, 404),
            ({"action": "effacer", "compte": self.sacha.pk}, 400),
        ):
            with self.subTest(donnees=donnees):
                self.assertEqual(self.client.post(self.url, donnees).status_code, statut)
        reponse = self.client.post(self.url, {"action": "droits", "compte": self.sacha.pk, "formations": "99999"}, follow=True)
        self.assertContains(reponse, "Rien n&#x27;est enregistré : un groupe ou un compte de la liste n&#x27;existe plus.")
        self.assertEqual(self.formations(self.sacha), {self.harmonie})


class ActiviteTests(Page):
    def test_desactiver_puis_reactiver(self):
        reponse = self.client.post(self.url, {"action": "desactiver", "compte": self.sacha.pk}, follow=True)
        self.assertContains(reponse, "Sacha est désactivé.")
        self.assertContains(reponse, "Réactiver le compte")
        self.assertFalse(self.client_class().login(username="sacha", password=MOT_DE_PASSE))
        self.client.post(self.url, {"action": "reactiver", "compte": self.sacha.pk})
        self.assertTrue(self.client_class().login(username="sacha", password=MOT_DE_PASSE))
        self.assertEqual(self.formations(self.sacha), {self.harmonie})

    def test_un_identifiant_desactive_se_reactive_au_lieu_d_echouer(self):
        self.client.post(self.url, {"action": "desactiver", "compte": self.sacha.pk})
        reponse = self.client.post(
            self.url, {"identifiant": "Sacha", "couleur": "#2A6F97", "mot_de_passe": "provisoire-2026-ok"}
        )
        self.assertContains(reponse, "Un compte désactivé porte déjà cet identifiant")
        self.assertContains(reponse, "Le compte « sacha » existe déjà, désactivé")

    def test_se_desactiver_soi_meme(self):
        reponse = self.client.post(self.url, {"action": "desactiver", "compte": self.camille.pk}, follow=True)
        self.assertContains(reponse, "Vous ne pouvez pas désactiver votre propre compte")


class SimpleUtilisateurTests(Page):
    def test_rien_de_la_page_ne_lui_est_ouvert(self):
        """Aucun chemin ne mène à changer ses propres droits, ni le mot de passe d'un autre."""
        self.client.force_login(self.sacha)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        for adresse, donnees in (
            (self.url, {"action": "droits", "compte": self.sacha.pk, "role": "administrateur"}),
            (self.url, {"identifiant": "nouveau", "couleur": "#2A6F97", "mot_de_passe": "provisoire-2026-ok"}),
            (self.url, {"action": "desactiver", "compte": self.camille.pk}),
            (reverse("comptes:reinitialiser", args=[self.camille.pk]), {"mot_de_passe": "provisoire-2026-ok"}),
            (reverse("web:acces_formation", args=[self.quatuor.uuid]), {"comptes": self.sacha.pk}),
        ):
            with self.subTest(adresse=adresse, donnees=donnees):
                self.assertEqual(self.client.post(adresse, donnees).status_code, 403)
        self.camille.refresh_from_db()
        self.assertTrue(self.camille.is_active)
        self.assertTrue(self.camille.check_password(MOT_DE_PASSE))
        self.assertFalse(droits.est_administrateur(self.sacha))
        self.assertEqual(self.formations(self.sacha), {self.harmonie})


class QuiVoitCetteFormationTests(Page):
    def setUp(self):
        super().setUp()
        self.adresse = reverse("web:acces_formation", args=[self.harmonie.uuid])

    def test_cocher_et_decocher(self):
        page = self.client.get(self.adresse)
        self.assertContains(page, f'value="{self.sacha.pk}" checked')
        self.assertContains(page, "Ils voient tout : Camille<")
        self.client.post(self.adresse, {"vus": self.sacha.pk})
        self.assertEqual(self.formations(self.sacha), set())
        reponse = self.client.post(self.adresse, {"comptes": self.sacha.pk}, follow=True)
        self.assertContains(reponse, "Sacha voit la formation « Harmonie de démonstration ».")
        self.assertEqual(self.formations(self.sacha), {self.harmonie})

    def test_le_pupitre_est_rappele(self):
        creer_pupitre(self.harmonie, self.sacha, "Trompette")
        self.assertContains(self.client.get(self.adresse), '<span class="valeur">Trompette</span>')

    def test_confirmation_avant_un_concert(self):
        self.concert()
        reponse = self.client.post(self.adresse, {"vus": self.sacha.pk})
        self.assertContains(reponse, "Concert d&#x27;été")
        self.assertEqual(self.formations(self.sacha), {self.harmonie})
        self.client.post(self.adresse, {"vus": self.sacha.pk, "confirme": "1"})
        self.assertEqual(self.formations(self.sacha), set())

    def test_le_lien_est_sur_la_page_de_la_formation(self):
        formation = reverse("web:ensemble", args=[self.harmonie.uuid])
        self.assertContains(self.client.get(formation), self.adresse)
        self.client.force_login(self.sacha)
        self.assertNotContains(self.client.get(formation), self.adresse)
