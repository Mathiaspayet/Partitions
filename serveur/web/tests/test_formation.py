"""
Page d'une formation et haut de la fiche d'un morceau : parties de la famille en boutons, sélecteur retenu par
formation, morceaux en cours puis archivés, archivage personnel et « Annuler », gestion selon les droits.
"""
import datetime

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from bibliotheque import corbeille, droits
from bibliotheque.models import ChoixPartie, Favori, Historique, MorceauArchive, Pupitre, Repertoire
from bibliotheque.tests.outils import (
    creer_compte, creer_ensemble, creer_oeuvre, creer_partie, creer_pupitre, instrument,
)
from bibliotheque.setlists import enregistrer_setlist
from web.repertoire import COOKIE_INSTRUMENTS

HTMX = {"HTTP_HX_REQUEST": "true"}


class Base(TestCase):
    """Camille joue le saxophone alto 1 à l'harmonie et la clarinette au big band ; Sacha, la flûte."""

    def setUp(self):
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha", administrateur=False)
        self.harmonie = creer_ensemble("Harmonie de démonstration", type="harmonie")
        self.big_band = creer_ensemble("Big band du jeudi", type="big_band")
        droits.ouvrir_formation(self.sacha, self.harmonie, relever=False)
        self.pupitre = creer_pupitre(self.harmonie, self.camille, "Saxophone alto", transposition="mib", pupitre="1")
        creer_pupitre(self.big_band, self.camille, "Clarinette", transposition="sib")
        creer_pupitre(self.harmonie, self.sacha, "Flûte", transposition="ut")
        self.bolero = self.morceau("Boléro")
        self.carmen = self.morceau("Carmen", statut="a_travailler")
        self.adresse = reverse("web:ensemble", args=[self.harmonie.uuid])
        self.client.force_login(self.camille)

    def morceau(self, titre, statut="actuel"):
        oeuvre = creer_oeuvre(titre, compositeur="Anonyme")
        creer_partie(oeuvre, type="conducteur", ordre=0)
        for rang, (nom, transposition, pupitre) in enumerate(
            [("Flûte", "ut", ""), ("Clarinette", "sib", "1"), ("Saxophone alto", "mib", "1"),
             ("Saxophone alto", "mib", "2"), ("Saxophone ténor", "sib", ""), ("Tuba", "ut", "")], 1,
        ):
            creer_partie(oeuvre, nom, transposition=transposition, pupitre=pupitre, ordre=rang)
        Repertoire(ensemble=self.harmonie, oeuvre=oeuvre, statut=statut).save()
        return oeuvre

    def partie(self, oeuvre, nom, pupitre=""):
        return oeuvre.parties.get(instrument__nom=nom, pupitre=pupitre)

    def morceaux(self, reponse=None):
        return (reponse or self.client.get(self.adresse)).context["morceaux"]

    def libelles(self, morceau):
        return [partie["libelle"] for partie in morceau["parties"]]

    def archiver(self, oeuvre, archive="1", **autres):
        entetes = autres.pop("entetes", HTMX)
        return self.client.post(
            self.adresse, {"action": "archiver_morceau", "oeuvre": str(oeuvre.uuid), "archive": archive, **autres}, **entetes
        )


class PartiesTests(Base):
    def test_ma_partie_puis_toute_ma_famille(self):
        page = self.client.get(self.adresse)
        bolero = self.morceaux(page)["en_cours"][0]
        self.assertEqual(self.libelles(bolero), ["Alto 1", "Alto 2", "Ténor"])
        self.assertEqual([p["mienne"] for p in bolero["parties"]], [True, False, False])
        self.assertEqual(bolero["total"], 7)
        # Chaque bouton ouvre le lecteur, qui saura ramener ici.
        for nom, pupitre in (("Saxophone alto", "1"), ("Saxophone alto", "2"), ("Saxophone ténor", "")):
            lecture = reverse("lecteur:partie", args=[self.partie(self.bolero, nom, pupitre).uuid])
            self.assertContains(page, f'href="{lecture}?formation={self.harmonie.uuid}"')
        self.assertNotContains(page, reverse("lecteur:partie", args=[self.partie(self.bolero, "Tuba").uuid]))
        self.assertContains(page, "Toutes (7)", count=2)
        self.assertContains(page, "Vous jouez : Saxophone alto en Mi♭ 1")

    def test_une_partie_remplacee_ou_a_la_corbeille_n_a_pas_de_bouton(self):
        ancienne, tenor = self.partie(self.bolero, "Saxophone alto", "2"), self.partie(self.bolero, "Saxophone ténor")
        ancienne.remplacee_par = creer_partie(self.bolero, "Saxophone alto", transposition="mib", pupitre="2", ordre=9)
        ancienne.save()
        corbeille.mettre_a_la_corbeille(tenor, par=self.camille, via="web")
        parties = self.morceaux()["en_cours"][0]["parties"]
        self.assertEqual([p["libelle"] for p in parties], ["Alto 1", "Alto 2"])
        self.assertEqual(parties[1]["uuid"], str(ancienne.remplacee_par.uuid))

    def test_sans_partie_pour_moi_ou_tacet(self):
        for pupitre in ("1", "2"):
            corbeille.mettre_a_la_corbeille(self.partie(self.bolero, "Saxophone alto", pupitre), par=self.camille, via="web")
        ChoixPartie(utilisateur=self.camille, oeuvre=self.carmen, partie=None).save()
        page = self.client.get(self.adresse)
        bolero, carmen = self.morceaux(page)["en_cours"]
        self.assertEqual((bolero["ma_partie"], bolero["tacet"], self.libelles(bolero)), (None, False, ["Ténor"]))
        self.assertEqual((carmen["ma_partie"], carmen["tacet"]), (None, True))
        self.assertContains(page, "Pas de partie pour vous", count=1)
        self.assertContains(page, "Vous ne jouez pas ce morceau", count=1)
        # Le titre mène alors à la fiche.
        self.assertContains(page, f'<a class="titre" href="{reverse("web:oeuvre", args=[self.bolero.uuid])}?formation={self.harmonie.uuid}">')

    def test_ma_partie_choisie_dans_un_autre_morceau(self):
        """Un choix fait à la main peut désigner la partie d'un autre morceau : elle s'ouvre comme les autres."""
        medley = creer_partie(creer_oeuvre("Pot-pourri"), "Saxophone alto", transposition="mib")
        ChoixPartie(utilisateur=self.camille, oeuvre=self.bolero, partie=medley).save()
        ChoixPartie(utilisateur=self.camille, oeuvre=self.carmen, partie=medley).save()  # la même pour deux morceaux
        for morceau in self.morceaux()["en_cours"]:
            self.assertEqual(morceau["ma_partie"], str(medley.uuid))
            self.assertEqual(morceau["parties"][0]["uuid"], str(medley.uuid))
            self.assertEqual(morceau["vignette"], medley.fichier.sha256)

    def test_repertoire_vide(self):
        page = self.client.get(reverse("web:ensemble", args=[self.big_band.uuid]))
        self.assertContains(page, "Répertoire vide")
        self.assertNotContains(page, "choix-instruments")

    def test_le_nombre_de_requetes_ne_depend_pas_du_nombre_de_morceaux(self):
        self.client.get(self.adresse)  # ce qui se garde en mémoire (réglages, types de contenu)
        avant = self.compter()
        for numero in range(6):
            self.morceau(f"Morceau {numero}")
        self.assertEqual(self.compter(), avant)

    def compter(self):
        with CaptureQueriesContext(connection) as requetes:
            self.client.get(self.adresse)
        return len(requetes)


class SelecteurTests(Base):
    def choisir(self, valeur, adresse=None):
        return self.client.get(adresse or self.adresse, {"instruments": valeur})

    def test_options(self):
        morceaux = self.morceaux()
        self.assertEqual(
            morceaux["options"],
            [("mes", "Mes instruments (Saxophones)"), ("Flûtes", "Flûtes"), ("Clarinettes", "Clarinettes"),
             ("Basses", "Basses"), ("tous", "Tous")],
        )
        self.assertEqual(morceaux["choix"], "mes")

    def test_le_choix_est_retenu_pour_cette_formation_sur_cet_appareil(self):
        reponse = self.choisir("Clarinettes")
        self.assertRedirects(reponse, self.adresse)
        cookie = reponse.cookies[COOKIE_INSTRUMENTS]
        self.assertEqual((cookie["path"], cookie["samesite"], cookie["httponly"]), (self.adresse, "Lax", True))
        page = self.client.get(self.adresse)
        self.assertEqual(self.morceaux(page)["choix"], "Clarinettes")
        # Ma partie reste devant : c'est elle que j'ouvre le plus souvent.
        self.assertEqual(self.libelles(self.morceaux(page)["en_cours"][0]), ["Saxophone alto 1", "Clarinette 1"])
        self.assertContains(page, '<option value="Clarinettes" selected>')
        # Après un archivage aussi, sans recharger la page.
        self.assertEqual(self.morceaux(self.archiver(self.bolero))["choix"], "Clarinettes")

    def test_tous(self):
        self.choisir("tous")
        page = self.client.get(self.adresse)
        self.assertEqual(len(self.morceaux(page)["en_cours"][0]["parties"]), 7)
        self.assertNotContains(page, "Toutes (7)")

    def test_une_valeur_inconnue_ou_un_cookie_abime_vaut_mes_instruments(self):
        for valeur in ("Ukulélés", "x" * 5000, "é;\r\nSet-Cookie: a=b", ""):
            self.assertRedirects(self.choisir(valeur), self.adresse)
            morceaux = self.morceaux()
            self.assertEqual(morceaux["choix"], "mes")
            self.assertEqual(self.libelles(morceaux["en_cours"][0]), ["Alto 1", "Alto 2", "Ténor"])

    def test_sans_pupitre_tout_est_montre(self):
        for pupitre in Pupitre.objets_actifs.filter(utilisateur=self.camille):
            corbeille.mettre_a_la_corbeille(pupitre, par=self.camille, via="web")
        morceaux = self.morceaux()
        self.assertEqual(morceaux["choix"], "tous")
        self.assertNotIn("mes", [valeur for valeur, _ in morceaux["options"]])
        self.assertEqual(len(morceaux["en_cours"][0]["parties"]), 7)


INVITATION = "Dites ce que vous jouez ici, et Partitions ouvrira votre partie."


class SansPupitreTests(Base):
    """Un compte neuf n'a pas de pupitre : la page le dit une fois, avec le bouton, au lieu d'accuser chaque morceau."""

    def setUp(self):
        super().setUp()
        self.dominique = creer_compte("dominique", administrateur=False)
        droits.ouvrir_formation(self.dominique, self.harmonie, relever=False)
        self.client.force_login(self.dominique)

    def test_invitation_en_haut_de_la_page(self):
        page = self.client.get(self.adresse)
        self.assertContains(page, INVITATION, count=1)
        texte = page.content.decode()
        self.assertLess(texte.index(INVITATION), texte.index('id="repertoire"'))
        self.assertContains(page, "Choisir mon instrument")
        self.assertNotContains(page, "Pas de partie pour vous")
        self.assertFalse(page.context.get("ouvrir_pupitre"))
        self.assertTrue(self.client.get(self.adresse, {"pupitre": "1"}).context["ouvrir_pupitre"])

    def test_apres_le_choix(self):
        """Son premier pupitre le ramène en haut de la page : ses morceaux, avec sa partie."""
        donnees = {"action": "pupitre", "utilisateur": self.dominique.pk, "instrument": instrument("Tuba").pk, "principal": "on"}
        reponse = self.client.post(self.adresse + "?pupitre=1", donnees)
        self.assertRedirects(reponse, self.adresse)
        page = self.client.get(self.adresse)
        self.assertNotContains(page, INVITATION)
        self.assertEqual(self.morceaux(page)["en_cours"][0]["ma_partie"], str(self.partie(self.bolero, "Tuba").uuid))

    def test_les_autres_n_ont_pas_l_invitation(self):
        for compte in (self.camille, self.sacha):
            self.client.force_login(compte)
            self.assertNotContains(self.client.get(self.adresse), INVITATION)
        # Un administrateur gère des groupes où il ne joue pas : rien à lui demander, sauf en mode jeu.
        self.client.force_login(self.camille)
        for pupitre in Pupitre.objets_actifs.filter(utilisateur=self.camille, ensemble=self.harmonie):
            corbeille.mettre_a_la_corbeille(pupitre, par=self.camille, via="web")
        self.assertNotContains(self.client.get(self.adresse), INVITATION)
        self.client.cookies["mode"] = "jeu"
        self.assertContains(self.client.get(self.adresse), INVITATION)

    def test_un_administrateur_sans_aucun_pupitre(self):
        """« … choisira son instrument en ouvrant le groupe » (page Comptes) est vrai aussi pour un administrateur."""
        lou = creer_compte("lou")
        self.client.force_login(lou)
        page = self.client.get(self.adresse)
        self.assertFalse(page.context["mode_jeu"])
        self.assertContains(page, INVITATION, count=1)
        self.assertContains(page, "Choisir mon instrument")
        # Dès qu'il joue quelque part, il gère les autres groupes sans qu'on le lui redemande.
        creer_pupitre(self.big_band, lou, "Tuba")
        self.assertNotContains(self.client.get(self.adresse), INVITATION)

    def test_nouvelle_formation(self):
        for compte in (self.dominique, self.camille):
            self.client.force_login(compte)
            page = self.client.post(reverse("web:ensembles"), {"nom": f"Trio de {compte.username}", "type": "autre", "couleur": "#1F3A5F"}, follow=True)
            self.assertContains(page, "créée. Dites maintenant ce que vous y jouez.")
            self.assertContains(page, INVITATION)

    def test_accueil(self):
        page = self.client.get(reverse("web:accueil"))
        self.assertContains(page, "Choisir mon instrument")
        self.assertNotContains(page, "Pas de pupitre pour vous")

    def test_setlist(self):
        setlist = enregistrer_setlist(
            {"titre": "Concert", "ensemble": self.harmonie, "elements": [{"type": "oeuvre", "oeuvre": str(self.bolero.uuid)}]},
            par=self.camille, via="web",
        )  # fmt: skip
        page = self.client.get(reverse("web:setlist", args=[setlist.uuid]))
        self.assertContains(page, "Dites ce que vous jouez dans « Harmonie de démonstration »")
        self.assertContains(page, f'href="{self.adresse}?pupitre=1"')
        self.assertNotContains(page, "Pas de partie pour")
        self.assertNotContains(page, "importez-la")


class ArchivageTests(Base):
    def titres(self, liste):
        return [morceau["oeuvre"].titre for morceau in liste]

    def test_archiver_puis_annuler_d_un_toucher(self):
        reponse = self.archiver(self.bolero)
        self.assertTemplateUsed(reponse, "web/formations/_morceaux.html")
        self.assertTemplateNotUsed(reponse, "web/formations/detail.html")
        self.assertEqual(self.titres(self.morceaux(reponse)["en_cours"]), ["Carmen"])
        self.assertEqual(self.titres(self.morceaux(reponse)["archives"]), ["Boléro"])
        self.assertContains(reponse, "« Boléro » est archivé pour vous.")
        self.assertContains(reponse, 'hx-swap-oob="innerHTML:#bandeau-annuler"')
        self.assertContains(reponse, '<input type="hidden" name="annulation" value="1">')
        annulation = self.archiver(self.bolero, "0", annulation="1")
        self.assertEqual(self.titres(self.morceaux(annulation)["en_cours"]), ["Boléro", "Carmen"])
        self.assertContains(annulation, "« Boléro » est de nouveau en cours.")
        self.assertNotContains(annulation, "Annuler")  # pas d'annulation de l'annulation
        self.assertFalse(MorceauArchive.objets_actifs.exists())
        self.assertEqual(Historique.objects.filter(action="archiver_morceau", utilisateur=self.camille).count(), 2)

    def test_la_zone_rechargee_reste_en_place(self):
        """Une réponse ne remplace que le contenu : celle d'un second toucher, déjà parti, retrouve la zone. Et
        chacune dit quand elle a été lue, pour que morceaux.js garde la plus récente."""
        fiche = reverse("web:oeuvre", args=[self.bolero.uuid])
        archiver = {"action": "archiver_morceau", "archive": "1"}
        for adresse, zone, donnees in (
            (self.adresse, "repertoire", archiver | {"oeuvre": str(self.bolero.uuid)}),
            (self.adresse, "repertoire", {"action": "favori", "favori": "1", "oeuvre": str(self.bolero.uuid)}),
            (fiche, "au-repertoire", archiver | {"ensemble": str(self.harmonie.uuid)}),
        ):
            with self.subTest(zone=zone, action=donnees["action"]):
                self.assertRegex(
                    self.client.get(adresse).content.decode(),
                    rf'id="{zone}"[^>]* hx-target="#{zone}">',
                )
                avant = self.client.post(adresse, donnees, **HTMX)
                apres = self.client.post(adresse, donnees, **HTMX)
                self.assertNotContains(apres, f'id="{zone}"')
                self.assertEqual(apres["HX-Reswap"], "innerHTML")
                self.assertGreater(int(apres["Partitions-Lu-A"]), int(avant["Partitions-Lu-A"]))

    def test_les_archives_viennent_apres_un_separateur(self):
        self.archiver(self.bolero)
        contenu = self.client.get(self.adresse).content.decode()
        reperes = ["En cours (1)", f'id="morceau-{self.carmen.uuid}"', 'id="archives"', "Archivés (1)",
                   f'id="morceau-{self.bolero.uuid}"', "Remettre en cours", 'id="gestion"']
        positions = [contenu.index(repere) for repere in reperes]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("1 archivé", contenu)

    def test_archiver_ne_vaut_que_pour_moi_et_pour_cette_formation(self):
        Repertoire(ensemble=self.big_band, oeuvre=self.bolero).save()
        self.archiver(self.bolero)
        self.assertEqual(self.titres(self.morceaux(self.client.get(reverse("web:ensemble", args=[self.big_band.uuid])))["archives"]), [])
        self.client.force_login(self.sacha)
        self.assertEqual(self.titres(self.morceaux()["en_cours"]), ["Boléro", "Carmen"])
        self.assertEqual(Repertoire.objets_actifs.get(ensemble=self.harmonie, oeuvre=self.bolero).statut, "actuel")

    def test_sans_javascript(self):
        reponse = self.archiver(self.bolero, entetes={})
        self.assertRedirects(reponse, f"{self.adresse}#morceau-{self.bolero.uuid}", fetch_redirect_response=False)
        self.assertContains(self.client.get(self.adresse), "« Boléro » est archivé pour vous.")

    def test_tout_archive(self):
        self.archiver(self.bolero)
        self.archiver(self.carmen)
        self.assertContains(self.client.get(self.adresse), "Vous avez archivé tous les morceaux de cette formation.")

    def test_un_morceau_retire_du_repertoire_entre_temps(self):
        ligne = Repertoire.objets_actifs.get(ensemble=self.harmonie, oeuvre=self.bolero)
        corbeille.mettre_a_la_corbeille(ligne, par=self.camille, via="web")
        reponse = self.archiver(self.bolero)
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("n'est plus au répertoire", reponse.json()["message"])
        self.assertFalse(MorceauArchive.objects.exists())

    def test_favori_depuis_la_liste(self):
        donnees = {"action": "favori", "oeuvre": str(self.bolero.uuid), "favori": "1"}
        reponse = self.client.post(self.adresse, donnees, **HTMX)
        self.assertTrue(self.morceaux(reponse)["en_cours"][0]["favori"])
        self.assertContains(reponse, 'aria-pressed="true"', count=1)
        self.assertTrue(Favori.objets_actifs.filter(utilisateur=self.camille, oeuvre=self.bolero).exists())

    def test_compteurs_de_la_liste_des_formations(self):
        self.assertContains(self.client.get(reverse("web:ensembles")), "2 œuvres au répertoire")
        self.archiver(self.bolero)
        self.assertContains(self.client.get(reverse("web:ensembles")), "1 en cours, 1 archivé<")


class DroitsTests(Base):
    """Sacha est simple utilisateur : il voit l'harmonie, pas le big band."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.sacha)

    def test_une_formation_cachee_n_existe_pas(self):
        self.assertEqual(self.client.get(reverse("web:ensemble", args=[self.big_band.uuid])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("web:ensembles")), "Big band du jeudi")

    def test_les_boutons_impossibles_sont_absents(self):
        page = self.client.get(self.adresse)
        for texte in ("Modifier la formation", "Archiver la formation", "Mettre à la corbeille", "Retirer du répertoire",
                      "Qui voit cette formation"):
            self.assertNotContains(page, texte)
        self.assertContains(page, 'name="action" value="retirer_pupitre"', count=1)  # le sien, pas celui de Camille
        self.assertEqual([compte.username for compte in page.context["formulaire_pupitre"].fields["utilisateur"].queryset], ["sacha"])

    def test_et_refuses_par_le_serveur(self):
        for donnees in (
            {"action": "archiver", "archive": "1"},
            {"action": "modifier", "nom": "Autre nom", "type": "harmonie"},
        ):
            self.client.post(self.adresse, donnees)
            self.harmonie.refresh_from_db()
            self.assertEqual((self.harmonie.nom, self.harmonie.archive), ("Harmonie de démonstration", False))
        self.assertContains(self.client.get(self.adresse), "seul l&#x27;administrateur peut modifier sa fiche")
        reponse = self.client.post(self.adresse, {"action": "pupitre", "utilisateur": self.camille.pk, "instrument": instrument("Tuba").pk})
        self.assertEqual(reponse.status_code, 302)  # refus de droit : retour à la page, avec le message (web.middleware)
        self.assertFalse(Pupitre.objets_actifs.filter(instrument__nom="Tuba").exists())

    def test_le_statut_d_un_morceau_ajoute_par_un_autre(self):
        """Il vaut pour toute la formation : refusé, sur les deux pages ; le sien change librement."""
        fiche = reverse("web:oeuvre", args=[self.bolero.uuid])
        ligne = Repertoire.objets_actifs.get(ensemble=self.harmonie, oeuvre=self.bolero)
        for adresse, donnees in (
            (self.adresse, {"action": "statut", "ligne": str(ligne.uuid)}),
            (self.adresse, {"action": "ajouter_oeuvre", "oeuvre": str(self.bolero.uuid)}),
            (fiche, {"action": "repertoire", "ensemble": str(self.harmonie.uuid)}),
        ):
            self.client.post(adresse, {**donnees, "statut": "a_travailler"})
            ligne.refresh_from_db()
            self.assertEqual(ligne.statut, "actuel")
            self.assertContains(self.client.get(self.adresse), "peut changer son statut")
        self.assertNotContains(self.client.get(fiche), 'value="repertoire"')
        self.assertNotContains(self.client.get(self.adresse), 'name="action" value="statut"')
        ligne.cree_par = self.sacha
        ligne.save()
        self.client.post(self.adresse, {"action": "statut", "ligne": str(ligne.uuid), "statut": "a_travailler"})
        ligne.refresh_from_db()
        self.assertEqual(ligne.statut, "a_travailler")

    def test_ce_qu_il_peut_faire(self):
        self.client.post(self.adresse, {"action": "pupitre", "utilisateur": self.sacha.pk, "instrument": instrument("Piccolo").pk})
        self.assertTrue(Pupitre.objets_actifs.filter(utilisateur=self.sacha, instrument__nom="Piccolo").exists())
        self.archiver(self.bolero)
        self.assertTrue(MorceauArchive.objets_actifs.filter(utilisateur=self.sacha, oeuvre=self.bolero).exists())

    def test_seules_ses_oeuvres_sont_proposees_au_repertoire(self):
        cachee, sienne = creer_oeuvre("Cachée"), creer_oeuvre("Sienne", cree_par=self.sacha)
        page = self.client.get(self.adresse)
        self.assertEqual([oeuvre.titre for oeuvre in page.context["oeuvres_a_ajouter"]], ["Sienne"])
        self.client.post(self.adresse, {"action": "ajouter_oeuvre", "oeuvre": str(cachee.uuid)})
        self.assertFalse(Repertoire.objets_actifs.filter(oeuvre=cachee).exists())
        self.client.post(self.adresse, {"action": "ajouter_oeuvre", "oeuvre": str(sienne.uuid)})
        self.assertContains(self.client.get(self.adresse), '<option value="retirer">', count=1)  # la sienne seulement

    def test_un_administrateur_voit_qui_voit_la_formation(self):
        self.client.force_login(self.camille)
        page = self.client.get(self.adresse)
        self.assertEqual([compte.username for compte in page.context["vue_par"]], ["camille", "sacha"])
        self.assertContains(page, "Qui voit cette formation ?")
        self.assertContains(page, f'href="{reverse("web:acces_formation", args=[self.harmonie.uuid])}"')


class AvantUnConcertTests(Base):
    """Retirer un morceau, ou jeter la formation : dit d'abord ce que quelqu'un perdrait dans une setlist à venir (§4.7)."""

    def setUp(self):
        super().setUp()
        self.sacha.profil.nom_affiche = "Sacha"
        self.sacha.profil.save()
        self.fiche = reverse("web:oeuvre", args=[self.bolero.uuid])
        ligne = Repertoire.objets_actifs.get(oeuvre=self.bolero)
        self.gestes = {
            self.adresse: {"action": "statut", "ligne": str(ligne.uuid), "statut": "retirer"},
            self.fiche: {"action": "repertoire", "ensemble": str(self.harmonie.uuid), "statut": "retirer"},
        }

    def concert(self, *oeuvres, par=None):
        return enregistrer_setlist(
            {
                "titre": "Concert d'été", "ensemble": self.harmonie, "date": timezone.localdate() + datetime.timedelta(days=7),
                "elements": [{"type": "oeuvre", "oeuvre": str(oeuvre.uuid)} for oeuvre in oeuvres],
            },
            par=par or self.sacha, via="web",
        )  # fmt: skip

    def au_repertoire(self):
        return Repertoire.objets_actifs.filter(ensemble=self.harmonie, oeuvre=self.bolero).exists()

    def test_retirer_un_morceau(self):
        self.concert(self.bolero, self.carmen)
        for adresse, champs in self.gestes.items():
            with self.subTest(adresse):
                page = self.client.post(adresse, champs)
                self.assertTemplateUsed(page, "comptes/confirmer.html")
                self.assertContains(page, "Concert d&#x27;été")
                self.assertContains(page, "« Boléro » ne sera plus visible pour Sacha.")
                self.assertContains(page, "laissez-le au répertoire")
                self.assertNotContains(page, "Carmen")
                self.assertContains(page, f'href="{adresse}?annuler=1#')  # une autre adresse : le lien quitte la page
                self.assertTrue(self.au_repertoire())
        # Le bouton renvoie les champs que montre la page.
        accord = dict(page.context["champs"]) | {"confirme": "1"}
        self.assertEqual(accord, self.gestes[self.fiche] | {"confirme": "1"})
        self.assertRedirects(self.client.post(self.fiche, accord), self.fiche + "#repertoire", fetch_redirect_response=False)
        self.assertFalse(self.au_repertoire())

    def test_retirer_sans_question(self):
        """Personne n'y perd rien : le morceau n'est pas dans la setlist, ou la setlist l'ouvre de toute façon."""
        for cas, preparer in (("autre morceau", lambda: self.concert(self.carmen)), ("setlist d'un administrateur", lambda: self.concert(self.bolero, par=self.camille))):
            for adresse, champs in self.gestes.items():
                with self.subTest(cas, adresse=adresse):
                    preparer()
                    self.assertEqual(self.client.post(adresse, champs).status_code, 302)
                    self.assertFalse(self.au_repertoire())
                    corbeille.restaurer(Repertoire.objects.get(oeuvre=self.bolero), par=self.camille, via="web")

    def test_jeter_la_formation(self):
        self.concert(self.bolero, self.carmen)
        page = self.client.post(self.adresse, {"action": "corbeille"})
        self.assertContains(page, "« Boléro » et « Carmen » ne seront plus visibles pour Sacha.")
        self.assertContains(page, "Archiver la formation")
        self.harmonie.refresh_from_db()
        self.assertFalse(self.harmonie.supprime)
        self.assertRedirects(self.client.post(self.adresse, {"action": "corbeille", "confirme": "1"}), reverse("web:ensembles"))
        self.harmonie.refresh_from_db()
        self.assertTrue(self.harmonie.supprime)


class FicheTests(Base):
    def setUp(self):
        super().setUp()
        self.fiche = reverse("web:oeuvre", args=[self.bolero.uuid])
        self.suite = f"?formation={self.harmonie.uuid}"

    def test_depuis_la_formation(self):
        page = self.client.get(self.fiche + self.suite)
        boutons = page.context["boutons"]
        self.assertEqual((boutons["titre"], self.libelles({"parties": boutons["miennes"]})), ("Saxophones", ["Alto 1", "Alto 2", "Ténor"]))
        self.assertEqual(self.libelles({"parties": boutons["autres"]}), ["Flûte", "Clarinette 1", "Tuba", "Conducteur"])
        self.assertContains(page, f'<a href="{self.adresse}#morceau-{self.bolero.uuid}">Harmonie de démonstration</a>')
        tuba = reverse("lecteur:partie", args=[self.partie(self.bolero, "Tuba").uuid])
        self.assertContains(page, f'href="{tuba}{self.suite}"')

    def test_depuis_la_bibliotheque(self):
        """Sans formation d'origine : toutes les familles de la personne, et le lecteur ramène à la fiche."""
        page = self.client.get(self.fiche)
        self.assertEqual(page.context["boutons"]["titre"], "Clarinettes, Saxophones")
        self.assertNotContains(page, "?formation=")
        self.assertContains(page, f'<a href="{reverse("web:bibliotheque")}">Bibliothèque</a>')

    def test_origine_illisible_ou_cachee(self):
        self.client.force_login(self.sacha)
        for origine in ("", "https://exemple.org/", "00000000-0000-4000-8000-000000000001", str(self.big_band.uuid)):
            self.assertIsNone(self.client.get(self.fiche, {"formation": origine}).context["origine"], origine)

    def test_archiver_depuis_la_fiche(self):
        donnees = {"action": "archiver_morceau", "ensemble": str(self.harmonie.uuid), "archive": "1"}
        reponse = self.client.post(self.fiche, donnees, **HTMX)
        self.assertTemplateUsed(reponse, "web/bibliotheque/_au_repertoire.html")
        self.assertContains(reponse, "Archivé pour vous")
        self.assertContains(reponse, "Remettre en cours")
        self.assertContains(reponse, "Annuler")
        self.assertEqual([m["oeuvre"].titre for m in self.morceaux()["archives"]], ["Boléro"])
        self.client.post(self.fiche + self.suite, {**donnees, "archive": "0"})
        self.assertEqual(self.morceaux()["archives"], [])

    def test_archiver_dans_une_formation_cachee_ou_qui_ne_le_joue_pas(self):
        donnees = {"action": "archiver_morceau", "ensemble": str(self.big_band.uuid), "archive": "1"}
        self.assertEqual(self.client.post(self.fiche, donnees, **HTMX).status_code, 400)  # pas à son répertoire
        self.client.force_login(self.sacha)
        self.assertEqual(self.client.post(self.fiche, donnees, **HTMX).status_code, 404)  # cachée
        self.assertFalse(MorceauArchive.objects.exists())

    def test_mode_jeu_le_reste_est_replie(self):
        """En mode jeu, la fiche s'arrête à ce qu'on joue ; tout le reste est dans « Modifier ce morceau », fermé."""
        entier = self.client.get(self.fiche).content.decode()
        self.assertNotIn("Modifier ce morceau", entier)
        for compte in (self.camille, self.sacha):
            self.client.force_login(compte)
            self.client.cookies["mode"] = "jeu"
            texte = self.client.get(self.fiche).content.decode()
            debut, reste = texte.split('<details class="section gestion" id="gestion">')
            fin = reste.index("<dialog")
            for haut in ("Lire ma partie", "Autres instruments", "Ajouter aux favoris", "Archiver"):
                self.assertIn(haut, debut, compte)
            for replie in ('id="titre-parties"', 'id="choix"', 'id="titre-repertoire"', 'id="titre-fiche"'):
                self.assertNotIn(replie, debut, compte)
                self.assertIn(replie, reste[:fin], compte)
            self.assertNotIn("Modifier la fiche", debut)

    def test_mode_jeu_bloc_ouvert_quand_il_le_faut(self):
        ouvert = '<details class="section gestion" id="gestion" open>'
        self.client.cookies["mode"] = "jeu"
        self.assertContains(self.client.get(reverse("web:oeuvre", args=[creer_oeuvre("Sans partie").uuid])), ouvert)
        partie = self.partie(self.bolero, "Tuba")
        refus = self.client.post(self.fiche, {"action": "partie", "partie": str(partie.uuid), f"p{partie.pk}-type": "inconnu"})
        self.assertContains(refus, ouvert, status_code=400)
        # Après un enregistrement, l'adresse mène à un endroit du bloc : morceaux.js le déplie.
        reponse = self.client.post(self.fiche, {"action": "corbeille_partie", "partie": str(partie.uuid)})
        self.assertRedirects(reponse, self.fiche + "#titre-parties")

    def test_un_enregistrement_garde_l_origine(self):
        reponse = self.client.post(self.fiche + self.suite, {"action": "favori", "favori": "1"})
        self.assertRedirects(reponse, self.fiche + self.suite)
