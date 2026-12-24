"""
Les droits et le mode jeu sur le site (architecture §4.7 et §8.2) : ce qu'un simple utilisateur voit, ce qui lui
est refusé et comment, la setlist d'un autre, les exports annotés, « Mon compte », le bouton « Mode jeu ».
"""
import datetime
import json
import re
import uuid

from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import get_resolver, reverse
from django.urls.resolvers import URLResolver

from bibliotheque import corbeille, droits
from bibliotheque.models import Annotation, Ensemble, Favori, Oeuvre, Partie, Pupitre, Reglage, Repertoire, Setlist, Tache
from bibliotheque.setlists import enregistrer_setlist
from bibliotheque.tests.outils import (
    MOT_DE_PASSE,
    DossiersTemporaires,
    creer_compte,
    creer_ensemble,
    creer_oeuvre,
    creer_partie,
    creer_pupitre,
    instrument,
)
from importation.models import Import
from synchro.models import Appareil


class Base(DossiersTemporaires, TestCase):
    """Camille est administratrice ; Sacha, simple utilisateur, voit l'harmonie et n'a encore rien ajouté."""

    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha", administrateur=False)
        self.camille.profil.nom_affiche = "Camille"
        self.camille.profil.save()
        self.harmonie = creer_ensemble("Harmonie de démonstration", cree_par=self.camille)
        droits.ouvrir_formation(self.sacha, self.harmonie)
        self.marche = creer_oeuvre("Marche", cree_par=self.camille)
        self.partie = creer_partie(self.marche, "Trompette", cree_par=self.camille)
        self.ligne = Repertoire(ensemble=self.harmonie, oeuvre=self.marche, statut="actuel", cree_par=self.camille)
        self.ligne.save()
        self.setlist = enregistrer_setlist(
            {"titre": "Concert", "ensemble": self.harmonie, "date": "2099-06-21",
             "elements": [{"type": "oeuvre", "oeuvre": str(self.marche.uuid)}]},
            par=self.camille, via="web",
        )  # fmt: skip
        self.client.force_login(self.sacha)

    def envoyer(self, vue, *arguments, htmx=False, **donnees):
        adresse = reverse(vue, args=arguments)
        entetes = {"HTTP_HX_REQUEST": "true"} if htmx else {}
        return self.client.post(adresse, donnees, HTTP_REFERER=f"http://testserver{adresse}", **entetes)

    def assertRefuse(self, reponse, texte, retour):
        """Formulaire refusé : on revient à la page, avec un message qui dit pourquoi."""
        self.assertRedirects(reponse, retour, fetch_redirect_response=False)
        messages = [str(message) for message in get_messages(reponse.wsgi_request)]
        self.assertTrue(any(texte in message for message in messages), messages)


# --------------------------------------------------------------------------- toutes les adresses

RESERVEE = 403  # page « Accès refusé »
AUTRE = 404  # quelque chose qui n'est pas à lui : comme si elle n'existait pas

# Chaque adresse du site -> ce qu'un simple utilisateur obtient en l'ouvrant (GET). 405 : formulaire (POST) seulement.
ADRESSES = {
    "web:accueil": 200,
    "web:bibliotheque": 200,
    "web:oeuvre": 200,
    "web:oeuvre_decoupe": 302,  # rien à couper
    "web:ajouter_a_une_setlist": 200,  # ses setlists seulement (test_ajouter_a_une_setlist)
    "web:livret_oeuvre": 200,
    "web:partie_remplacer": 403,  # sa partie, oui ; celle d'un autre, non : la page dit à qui le demander
    "web:exporter_annote": 200,
    "web:telecharger": AUTRE,
    "web:ensembles": 200,
    "web:ensemble": 200,
    "web:acces_formation": RESERVEE,
    "web:setlists": 200,
    "web:setlist": 200,
    "web:livret": 200,
    "web:feuille_setlist": 200,
    "web:manquants": 200,
    "web:mon_compte": 200,
    "web:plus": 200,
    "web:mode": 302,  # l'accueil ; le bouton lui-même (POST) reste à l'administrateur
    "web:apparence": 302,  # « Mon compte » ; le choix lui-même (POST) est à tout le monde
    "web:manifeste": 200,
    "web:reglages": 302,  # vers « Mon compte »
    "web:corbeille": 200,
    "web:historique": 200,
    "web:aide": 200,
    "web:styles": 200,
    "web:aide_sujet": 200,
    "comptes:comptes": RESERVEE,
    "comptes:connexion": 302,
    "comptes:deconnexion": 200,
    "comptes:premiere_connexion": 302,
    "comptes:changer_mot_de_passe": 200,
    "comptes:reinitialiser": RESERVEE,
    "importation:liste": 200,
    "importation:sections": 200,
    "importation:deposer": 200,
    "importation:groupe": 405,
    "importation:groupe_terminer": 405,
    "importation:etats": 200,
    "importation:explorer": RESERVEE,
    "importation:valider_sures": 405,
    "importation:chercher_oeuvres": 200,
    "importation:parties_oeuvre": 200,
    "importation:verifier": AUTRE,  # sauf si une setlist qu'il voit la joue (test_droits_imports)
    "importation:page": 404,  # pas de fichier dans cet essai
    "importation:pdf": 404,
    "importation:enregistrer": 405,
    "importation:valider": 405,
    "importation:ecarter": 405,
    "importation:reprendre": 405,
    "synchro:tablettes": 200,
    "synchro:ajouter_tablette": 200,
    "synchro:etat_code": 286,
    "synchro:installer_appli": 200,
    "synchro:telecharger_appli": 302,
    "synchro:revoquer": AUTRE,
    "synchro:renommer": 405,
    "lecteur:partie": 200,
    "lecteur:setlist": 200,
    "lecteur:api_annotations": 400,
    "lecteur:api_synchro": 405,
    "lecteur:symboles": 200,
    "lecteur:police": 200,
    "connecteur:connexions": RESERVEE,
    "connecteur:retirer": RESERVEE,
    "connecteur:effacer_inutilises": RESERVEE,
    "connecteur:fermer_envoi": RESERVEE,
    "exploitation:etat": RESERVEE,
    "exploitation:sauvegardes": RESERVEE,
    "exploitation:sante": 200,
}
# Hors du site : les tablettes (jeton), Claude (OAuth) et les PDF par empreinte ont leurs propres tests.
AILLEURS = ("api:", "fichiers:", "connecteur:mcp", "connecteur:None", "connecteur:ressource", "connecteur:serveur",
            "connecteur:enregistrer", "connecteur:autoriser", "connecteur:jeton", "connecteur:envois")  # fmt: skip


def noms_des_adresses(motifs=None, espace=""):
    for motif in motifs if motifs is not None else get_resolver().url_patterns:
        if isinstance(motif, URLResolver):
            yield from noms_des_adresses(motif.url_patterns, motif.namespace or espace)
        else:
            yield f"{espace}:{motif.name}"


class ToutesLesAdressesTests(Base):
    """Une page ajoutée au site sans dire qui l'ouvre fait échouer ce test : c'est voulu."""

    def setUp(self):
        super().setUp()
        self.appareil = Appareil.objects.create(utilisateur=self.camille, nom="Tablette de Camille", jeton_empreinte="e" * 64)
        self.imp = Import.objects.create(
            utilisateur=self.camille, source="web", nom_origine="Autre.pdf", etat=Import.Etat.A_VERIFIER,
        )  # fmt: skip
        self.tache = Tache.objects.create(
            type="exporter_annote", etat=Tache.Etat.TERMINEE, resultat={"chemin": "Exports/a.pdf"},
            parametres={"partie": str(self.partie.uuid), "utilisateur": self.camille.pk, "par": self.camille.pk},
        )  # fmt: skip

    def arguments(self, nom):
        profil = self.sacha.profil.uuid
        particuliers = {
            "web:livret_oeuvre": (self.marche.uuid, profil), "web:livret": (self.setlist.uuid, profil),
            "web:telecharger": (self.tache.pk,), "web:aide_sujet": ("demarrer",),
            "comptes:reinitialiser": (self.camille.pk,), "connecteur:retirer": (1,), "connecteur:fermer_envoi": (1,),
            "importation:page": (self.imp.uuid, 1), "importation:parties_oeuvre": (self.marche.uuid,),
            "web:oeuvre": (self.marche.uuid,), "web:oeuvre_decoupe": (self.marche.uuid,),
            "web:ajouter_a_une_setlist": (self.marche.uuid,),
            "web:partie_remplacer": (self.partie.uuid,), "web:exporter_annote": (self.partie.uuid,), "lecteur:partie": (self.partie.uuid,),
            "web:ensemble": (self.harmonie.uuid,), "web:acces_formation": (self.harmonie.uuid,),
            "web:setlist": (self.setlist.uuid,), "web:feuille_setlist": (self.setlist.uuid,), "lecteur:setlist": (self.setlist.uuid,),
            "synchro:revoquer": (self.appareil.uuid,), "synchro:renommer": (self.appareil.uuid,),
        }  # fmt: skip
        if nom in particuliers:
            return particuliers[nom]
        if nom.startswith("importation:") and nom.split(":")[1] in (
            "groupe_terminer", "verifier", "pdf", "enregistrer", "valider", "ecarter", "reprendre",
        ):  # fmt: skip
            return (self.imp.uuid,)
        return ()

    def test_la_table_dit_tout_le_site(self):
        noms = {nom for nom in noms_des_adresses() if not nom.startswith(AILLEURS)}
        self.assertEqual(noms, set(ADRESSES))

    def test_ce_qu_un_simple_utilisateur_ouvre(self):
        for nom, attendu in ADRESSES.items():
            with self.subTest(nom=nom):
                reponse = self.client.get(reverse(nom, args=self.arguments(nom)))
                self.assertEqual(reponse.status_code, attendu)

    def test_les_adresses_reservees_refusent_aussi_les_formulaires(self):
        """Et l'administrateur, lui, n'y est pas refusé."""
        for nom, attendu in ADRESSES.items():
            if attendu != RESERVEE or nom == "web:partie_remplacer":
                continue
            with self.subTest(nom=nom):
                adresse = reverse(nom, args=self.arguments(nom))
                self.assertEqual(self.client.post(adresse).status_code, RESERVEE)
                chez_camille = self.client_class()
                chez_camille.force_login(self.camille)
                self.assertNotEqual(chez_camille.get(adresse).status_code, RESERVEE)


# --------------------------------------------------------------------------- comment un refus se dit


class RefusTests(Base):
    def test_page_reservee(self):
        reponse = self.client.get(reverse("exploitation:etat"))
        self.assertTemplateUsed(reponse, "403.html")
        self.assertContains(reponse, "réservée à l&#x27;administrateur", status_code=403)
        self.assertContains(reponse, reverse("web:accueil"), status_code=403)

    def test_formulaire_retour_a_la_page_avec_le_message(self):
        fiche = reverse("web:oeuvre", args=[self.marche.uuid])
        self.assertRefuse(self.envoyer("web:oeuvre", self.marche.uuid, action="corbeille"), "ajouté par quelqu'un d'autre", fiche)
        self.marche.refresh_from_db()
        self.assertFalse(self.marche.supprime)

    def test_jamais_de_renvoi_vers_un_autre_site(self):
        reponse = self.client.post(
            reverse("web:oeuvre", args=[self.marche.uuid]), {"action": "corbeille"}, HTTP_REFERER="https://ailleurs.example/piege"
        )
        self.assertRedirects(reponse, reverse("web:accueil"), fetch_redirect_response=False)

    def test_htmx_un_message_que_la_page_affiche(self):
        reponse = self.envoyer("web:setlist", self.setlist.uuid, htmx=True, action="ajouter", type="pause")
        self.assertEqual(reponse.status_code, 403)
        self.assertIn("message", json.loads(reponse.content))
        self.setlist.refresh_from_db()
        self.assertEqual(len(self.setlist.elements), 1)


# --------------------------------------------------------------------------- ce qu'il peut et ne peut pas changer


class ChangementsTests(Base):
    def test_rien_de_ce_qu_un_autre_a_ajoute_ne_part(self):
        """La demande d'origine : « ne peut pas supprimer des choses qu'il n'a pas ajoutées »."""
        fiche, formation = reverse("web:oeuvre", args=[self.marche.uuid]), reverse("web:ensemble", args=[self.harmonie.uuid])
        pupitre = creer_pupitre(self.harmonie, self.camille, "Clarinette")
        for nom, objet, retour, donnees in (
            ("web:oeuvre", self.marche, fiche, {"action": "corbeille"}),
            ("web:oeuvre", self.marche, fiche, {"action": "corbeille_partie", "partie": self.partie.uuid}),
            ("web:oeuvre", self.marche, fiche, {"action": "repertoire", "ensemble": self.harmonie.uuid, "statut": ""}),
            ("web:ensemble", self.harmonie, formation, {"action": "corbeille"}),
            ("web:ensemble", self.harmonie, formation, {"action": "statut", "ligne": self.ligne.uuid, "statut": ""}),
            ("web:ensemble", self.harmonie, formation, {"action": "retirer_pupitre", "pupitre": pupitre.uuid}),
        ):
            with self.subTest(nom=nom, donnees=donnees):
                self.assertRefuse(self.envoyer(nom, objet.uuid, **donnees), "", retour)
        for modele in (Oeuvre, Partie, Repertoire, Ensemble, Pupitre, Setlist):
            self.assertFalse(modele.objects.filter(supprime=True).exists(), modele)
        # Et les boutons ne sont pas proposés.
        page = self.client.get(fiche).content.decode()
        self.assertNotIn('value="corbeille"', page)
        self.assertNotIn('value="corbeille_partie"', page)
        self.assertNotIn('value="corbeille"', self.client.get(formation).content.decode())

    def test_ce_qu_il_a_ajoute_est_a_lui(self):
        """« … créer ses groupes et les supprimer comme il veut »."""
        self.client.post(reverse("web:ensembles"), {"nom": "Mon quatuor", "type": "pop_rock", "couleur": "#1F4E79"})
        quatuor = Ensemble.objets_actifs.get(nom="Mon quatuor")
        self.assertEqual(quatuor.cree_par, self.sacha)
        self.assertTrue(droits.est_visible(self.sacha, quatuor))
        page = self.client.get(reverse("web:ensemble", args=[quatuor.uuid]))
        self.assertContains(page, 'value="corbeille"')
        self.envoyer("web:ensemble", quatuor.uuid, action="corbeille")
        quatuor.refresh_from_db()
        self.assertTrue(quatuor.supprime)
        # Dans « Corbeille », il retrouve le sien, et le remet.
        page = self.client.get(reverse("web:corbeille"))
        self.assertContains(page, "Mon quatuor")
        self.envoyer("web:corbeille", action="restaurer", type="ensemble", uuid=quatuor.uuid)
        quatuor.refresh_from_db()
        self.assertFalse(quatuor.supprime)

    def test_corbeille_seulement_la_sienne_et_jamais_videe(self):
        corbeille.mettre_a_la_corbeille(self.marche, par=self.camille, via="web")
        page = self.client.get(reverse("web:corbeille"))
        self.assertNotContains(page, "Marche")
        self.assertNotContains(page, "Vider la corbeille")
        adresse = reverse("web:corbeille")
        self.assertRefuse(self.envoyer("web:corbeille", action="restaurer", type="oeuvre", uuid=self.marche.uuid), "", adresse)
        self.marche.refresh_from_db()
        self.assertTrue(self.marche.supprime)
        self.assertRefuse(
            self.envoyer("web:corbeille", action="vider", lots=str(self.marche.lot_suppression)), "Seul l'administrateur", adresse
        )
        self.assertFalse(Tache.objects.filter(type="vider_corbeille").exists())

    def test_modifier_une_formation_d_un_autre(self):
        adresse = reverse("web:ensemble", args=[self.harmonie.uuid])
        for donnees in ({"action": "modifier", "nom": "Rebaptisée", "type": "harmonie"}, {"action": "archiver", "archive": "1"}):
            with self.subTest(donnees=donnees):
                self.assertRefuse(self.envoyer("web:ensemble", self.harmonie.uuid, **donnees), "", adresse)
        self.harmonie.refresh_from_db()
        self.assertEqual((self.harmonie.nom, self.harmonie.archive), ("Harmonie de démonstration", False))

    def test_pupitre_pour_soi_seulement(self):
        clarinette = instrument("Clarinette").pk
        adresse = reverse("web:ensemble", args=[self.harmonie.uuid])
        donnees = {"action": "pupitre", "instrument": clarinette}
        self.envoyer("web:ensemble", self.harmonie.uuid, utilisateur=self.sacha.pk, **donnees)
        self.assertEqual(Pupitre.objets_actifs.get(ensemble=self.harmonie).utilisateur, self.sacha)
        self.assertNotContains(self.client.get(adresse), ">Camille</option>")
        reponse = self.envoyer("web:ensemble", self.harmonie.uuid, utilisateur=self.camille.pk, **donnees)
        self.assertRedirects(reponse, adresse, fetch_redirect_response=False)
        self.assertFalse(Pupitre.objets_actifs.filter(utilisateur=self.camille).exists())

    def test_remplacer_le_pdf_d_un_autre(self):
        page = self.client.get(reverse("web:partie_remplacer", args=[self.partie.uuid]))
        self.assertContains(page, "administrateur", status_code=403)
        self.assertNotContains(self.client.get(reverse("web:oeuvre", args=[self.marche.uuid])), "remplacer/")
        reponse = self.client.post(reverse("web:partie_remplacer", args=[self.partie.uuid]), {})
        self.assertEqual(reponse.status_code, 302)
        self.assertFalse(Import.objects.exists())


class SetlistDUnAutreTests(Base):
    def test_en_lecture_seule_avec_dupliquer(self):
        page = self.client.get(reverse("web:setlist", args=[self.setlist.uuid]))
        self.assertContains(page, "Dupliquer")
        for absent in ('value="corbeille"', 'value="ajouter"', 'value="retirer"', 'value="modifier"'):
            self.assertNotContains(page, absent)
        self.envoyer("web:setlist", self.setlist.uuid, action="dupliquer", titre="Ma version", date="2099-06-22")
        copie = Setlist.objets_actifs.get(titre="Ma version")
        self.assertEqual((copie.proprietaire, len(copie.elements)), (self.sacha, 1))
        self.assertContains(self.client.get(reverse("web:setlist", args=[copie.uuid])), 'value="corbeille"')

    def test_aucune_action_ne_la_change(self):
        cle = self.setlist.elements[0]["cle"]
        avant = (self.setlist.revision, self.setlist.titre, self.setlist.elements)
        for donnees in (
            {"action": "corbeille"}, {"action": "retirer", "cle": cle}, {"action": "element", "cle": cle, "note": "x"},
            {"action": "modifier", "titre": "À moi", "type": "concert"}, {"action": "ordre", "ordre": "[]", "avant": "[]"},
            {"action": "ajouter", "type": "pause"},
        ):  # fmt: skip
            with self.subTest(donnees=donnees):
                self.assertRefuse(
                    self.envoyer("web:setlist", self.setlist.uuid, **donnees), "dupliquer", reverse("web:setlist", args=[self.setlist.uuid])
                )
        self.setlist.refresh_from_db()
        self.assertEqual((self.setlist.revision, self.setlist.titre, self.setlist.elements), avant)
        self.assertFalse(self.setlist.supprime)


class SetlistAConfirmerTests(Base):
    """Après une restauration du NAS, la tablette de Sacha a rendu la setlist de Camille (Setlist.deposee_par, §4.7)."""

    def setUp(self):
        super().setUp()
        self.solo = creer_oeuvre("Solo", cree_par=self.camille)
        self.setlist.elements = [*self.setlist.elements, {"cle": "s", "type": "oeuvre", "oeuvre": str(self.solo.uuid)}]
        self.setlist.deposee_par = self.sacha
        self.setlist.save()
        self.adresse = reverse("web:setlist", args=[self.setlist.uuid])

    def test_pour_qui_la_lit_seulement(self):
        page = self.client.get(self.adresse)
        self.assertContains(page, "elle attend d'être confirmée")
        self.assertNotContains(page, "Solo")
        self.assertNotContains(page, 'value="confirmer"')
        self.assertNotContains(self.client.get(reverse("web:setlists")), "À confirmer")
        self.envoyer("web:setlist", self.setlist.uuid, action="confirmer")
        self.assertEqual(Setlist.objects.get().deposee_par, self.sacha)

    def test_son_auteur_la_confirme(self):
        self.client.force_login(self.camille)
        self.assertContains(self.client.get(reverse("web:setlists")), "À confirmer")
        page = self.client.get(self.adresse)
        self.assertContains(page, "Setlist à confirmer.")
        self.assertContains(page, "celle que vous aviez faite")
        reponse = self.client.post(self.adresse, {"action": "confirmer"}, follow=True)
        self.assertContains(reponse, "Setlist confirmée")
        self.assertNotContains(reponse, 'value="confirmer"')
        self.client.force_login(self.sacha)
        self.assertContains(self.client.get(self.adresse), "Solo")


# --------------------------------------------------------------------------- ce qui reste à chacun


class PersonnelTests(Base):
    def test_historique_de_ses_seules_actions(self):
        self.client.post(reverse("web:oeuvre", args=[self.marche.uuid]), {"action": "favori", "favori": "1"})
        self.assertTrue(Favori.objets_actifs.filter(utilisateur=self.sacha).exists())
        page = self.client.get(reverse("web:historique"))
        self.assertContains(page, "ajoutée aux favoris")
        self.assertNotContains(page, "« Concert »")
        self.assertNotContains(page, 'name="compte"')
        # Demander l'historique d'un autre compte ne le montre pas.
        self.assertNotContains(self.client.get(reverse("web:historique"), {"compte": self.camille.pk}), "« Concert »")

    def test_les_changements_d_un_morceau_sont_les_siens(self):
        """Corrigé par quelqu'un d'autre : la page ne prétend pas que rien n'a changé."""
        fiche, historique = reverse("web:oeuvre", args=[self.marche.uuid]), {"objet": str(self.marche.uuid)}
        self.assertContains(self.client.get(fiche), '<span class="titre">Vos changements</span>')
        self.client.force_login(self.camille)
        self.assertContains(self.client.get(fiche), '<span class="titre">Voir les changements</span>')
        self.envoyer("web:oeuvre", self.marche.uuid, action="modifier", titre="Marche lente")
        self.assertContains(self.client.get(reverse("web:historique"), historique), "Fiche de « Marche » modifiée")
        self.client.force_login(self.sacha)
        page = self.client.get(reverse("web:historique"), historique)
        self.assertNotContains(page, "<h2>Aucun changement</h2>")
        self.assertContains(page, "<h2>Aucun changement de votre part</h2>")
        self.assertContains(page, "L'administrateur voit aussi ceux des autres.")

    def test_changer_son_mot_de_passe_ramene_d_ou_l_on_vient(self):
        """Fil d'Ariane et « Annuler » : « Mon compte », sauf pour l'administrateur, qui vient des réglages."""
        adresse = reverse("comptes:changer_mot_de_passe")
        compte, comptes = reverse("web:mon_compte"), reverse("comptes:comptes")

        def liens():
            contenu = self.client.get(adresse).content.decode()
            debut = contenu.index('class="fil"')
            trouves = re.findall(r'<a [^>]*href="(/[^"]*)"', contenu[debut:contenu.index("</form>", debut)])
            for lien in trouves:
                self.assertEqual(self.client.get(lien).status_code, 200, lien)
            return trouves

        self.assertEqual(liens(), [compte, compte])
        self.client.force_login(self.camille)
        self.assertEqual(liens(), [reverse("web:reglages"), comptes, comptes])
        self.client.cookies["mode"] = "jeu"
        self.assertEqual(liens(), [compte, compte])

    def test_le_livret_d_un_autre_compte(self):
        """Choisir un compte dont on ne partage pas les annotations n'existe pas pour un simple utilisateur…"""
        for nom, objet in (("web:livret", self.setlist), ("web:livret_oeuvre", self.marche)):
            self.assertEqual(self.client.get(reverse(nom, args=[objet.uuid, self.camille.profil.uuid])).status_code, 404)
        # … et un administrateur l'a, mais sans les annotations.
        self.client.force_login(self.camille)
        adresse = reverse("web:livret", args=[self.setlist.uuid, self.sacha.profil.uuid])
        self.assertNotContains(self.client.get(adresse), 'name="annotations"')
        self.client.post(adresse, {"annotations": "1"})
        self.assertFalse(Tache.objects.get(type="livret_setlist").parametres["annotations"])

    def test_telecharger_l_export_annote_d_un_autre(self):
        exports = self.bibliotheque / "Exports"
        exports.mkdir()
        (exports / "annote.pdf").write_bytes(b"%PDF-1.4")
        Annotation(partie=self.partie, utilisateur=self.sacha, page=0, type="texte", donnees={"texte": "x", "x": 0.1, "y": 0.1}).save()
        tache = Tache.objects.create(
            type="exporter_annote", etat=Tache.Etat.TERMINEE, resultat={"chemin": "Exports/annote.pdf"},
            parametres={"partie": str(self.partie.uuid), "utilisateur": self.sacha.pk, "par": self.sacha.pk},
        )  # fmt: skip
        adresse = reverse("web:telecharger", args=[tache.pk])
        self.assertEqual(self.client.get(adresse).status_code, 200)
        self.client.force_login(self.camille)  # administratrice, sans partage : ses annotations restent à lui
        self.assertEqual(self.client.get(adresse).status_code, 404)

    def test_mon_compte_et_le_seuil_de_la_bibliotheque(self):
        page = self.client.get(reverse("web:mon_compte"))
        for lien in ("web:corbeille", "web:historique", "synchro:tablettes", "comptes:changer_mot_de_passe"):
            self.assertContains(page, reverse(lien))
        for reserve in ("comptes:comptes", "exploitation:etat", "connecteur:connexions"):
            self.assertNotContains(page, f'"{reverse(reserve)}"')
        self.client.post(reverse("web:mon_compte"), {"action": "profil", "nom_affiche": "Sacha D.", "couleur": "#1F4E79"})
        self.sacha.profil.refresh_from_db()
        self.assertEqual(self.sacha.profil.nom_affiche, "Sacha D.")
        seuil = Reglage.lire("seuil_validation_masse", None)
        self.assertEqual(self.envoyer("web:reglages", action="seuil", seuil="60").status_code, 403)
        self.assertEqual(Reglage.lire("seuil_validation_masse", None), seuil)


# --------------------------------------------------------------------------- mode jeu


class ModeJeuTests(Base):
    NAVIGATION = ("web:accueil", "web:ensembles", "web:bibliotheque", "web:setlists", "importation:liste", "web:mon_compte")

    def navigation(self, page):
        texte = page.content.decode()
        debut = texte.index('class="navigation')
        return texte[debut:texte.index("</nav>", debut)]

    def test_un_simple_utilisateur_y_est_toujours(self):
        self.client.cookies["mode"] = "administration"  # le cookie ne donne aucun droit
        page = self.client.get(reverse("web:accueil"))
        self.assertTemplateUsed(page, "web/accueil_jeu.html")
        navigation = self.navigation(page)
        self.assertEqual(navigation.count("<a "), len(self.NAVIGATION))
        for nom in self.NAVIGATION:
            self.assertIn(f'href="{reverse(nom)}"', navigation)
        self.assertNotContains(page, reverse("web:mode"))
        self.assertEqual(self.client.post(reverse("web:mode"), {"mode": "administration"}).status_code, RESERVEE)
        self.assertEqual(self.client.get(reverse("exploitation:etat")).status_code, 403)

    def test_la_barre_du_telephone_est_la_meme_pour_tous(self):
        attendu = [reverse(nom) for nom in ("web:accueil", "web:ensembles", "web:setlists", "web:bibliotheque", "web:plus")]
        for compte, cookie in ((self.sacha, "administration"), (self.camille, "administration"), (self.camille, "jeu")):
            with self.subTest(compte=compte.username, cookie=cookie):
                self.client.force_login(compte)
                self.client.cookies["mode"] = cookie
                texte = self.client.get(reverse("web:setlists")).content.decode()
                debut = texte.index('<nav class="barre-bas"')
                self.assertEqual(re.findall(r'href="(/[^"]*)"', texte[debut:texte.index("</nav>", debut)]), attendu)

    def test_plus_montre_ce_que_le_role_permet(self):
        """Tout ce que la barre du téléphone ne montre pas s'atteint de là : rien ne reste sans chemin."""
        pour_tous = ["importation:liste", "synchro:tablettes", "web:corbeille", "web:mon_compte", "web:aide", "comptes:deconnexion"]
        for compte, cookie, en_plus, absents in (
            (self.sacha, "administration", [], ["web:reglages", "web:mode"]),
            (self.camille, "administration", ["web:reglages", "web:mode"], []),
            (self.camille, "jeu", ["web:mode"], ["web:reglages"]),
        ):
            with self.subTest(compte=compte.username, cookie=cookie):
                self.client.force_login(compte)
                self.client.cookies["mode"] = cookie
                texte = self.client.get(reverse("web:plus")).content.decode()
                texte = texte[texte.index("<main"):texte.index("</main>")]
                self.assertCountEqual(re.findall(r'(?:href|action)="(/[^"]*)"', texte), [reverse(nom) for nom in pour_tous + en_plus])
                for nom in absents:
                    self.assertNotIn(f'"{reverse(nom)}"', texte)
                self.assertIn("Ajouter" if cookie == "jeu" or compte == self.sacha else "Import", texte)

    def test_plus_dit_ce_qui_attend(self):
        """Le nombre d'imports à vérifier dans la page, un point sur « Plus » dans la barre ; les tablettes, les siennes."""
        page = self.client.get(reverse("web:plus"))
        self.assertNotContains(page, "à vérifier")
        self.assertContains(page, '<span class="valeur">Aucune</span>')
        Import.objects.create(utilisateur=self.sacha, source="web", nom_origine="Valse.pdf", etat=Import.Etat.A_VERIFIER)
        for compte in (self.sacha, self.camille):
            Appareil.objects.create(nom="Pupitre", utilisateur=compte, jeton_empreinte=compte.username)
        page = self.client.get(reverse("web:plus"))
        self.assertContains(page, '<span class="badge accent">1 à vérifier</span>', html=True)
        self.assertContains(page, '<span class="a-voir"></span>', html=True)
        self.assertContains(page, '<span class="valeur">1 reliée</span>')

    def test_l_administrateur_bascule_et_revient(self):
        self.client.force_login(self.camille)
        page = self.client.get(reverse("web:accueil"))
        self.assertTemplateUsed(page, "web/accueil.html")
        self.assertContains(page, "Mode jeu")
        reponse = self.client.post(reverse("web:mode"), {"mode": "jeu"})
        self.assertRedirects(reponse, reverse("web:accueil"))
        self.assertGreater(reponse.cookies["mode"]["max-age"], 300 * 24 * 3600)
        page = self.client.get(reverse("web:accueil"))
        self.assertTemplateUsed(page, "web/accueil_jeu.html")
        self.assertContains(page, "Administration")
        # Seule la présentation change : ses droits restent.
        self.assertEqual(self.client.get(reverse("exploitation:etat")).status_code, 200)
        self.assertContains(self.client.get(reverse("web:oeuvre", args=[self.marche.uuid])), 'value="corbeille"')
        self.client.post(reverse("web:mode"), {"mode": "administration"})
        self.assertTemplateUsed(self.client.get(reverse("web:accueil")), "web/accueil.html")
        self.assertEqual(self.client.post(reverse("web:mode"), {"mode": "autre"}).status_code, 400)

    def test_bouton_touche_apres_la_fin_de_la_session(self):
        """La connexion ramène à /mode/ (GET) : l'accueil, sans rien changer, au lieu d'une page blanche."""
        for compte, gabarit in ((self.camille, "web/accueil.html"), (self.sacha, "web/accueil_jeu.html")):
            with self.subTest(compte=compte.username):
                self.client.logout()
                reponse = self.client.post(reverse("web:mode"), {"mode": "jeu"})
                self.assertRedirects(reponse, f"{reverse('comptes:connexion')}?next={reverse('web:mode')}")
                connexion = {"username": compte.username, "password": MOT_DE_PASSE, "next": reverse("web:mode")}
                reponse = self.client.post(reverse("comptes:connexion"), connexion, follow=True)
                self.assertEqual((reponse.status_code, reponse.request["PATH_INFO"]), (200, reverse("web:accueil")))
                self.assertTemplateUsed(reponse, gabarit)
                self.assertNotIn("mode", self.client.cookies)

    def test_accueil_court(self):
        page = self.client.get(reverse("web:accueil"))
        self.assertContains(page, "Concert")
        self.assertContains(page, "Harmonie de démonstration")
        self.assertNotContains(page, "sauvegarde")

    def test_accueil_d_un_administrateur_en_mode_jeu(self):
        """Ce qu'il joue, pas ce que font les autres : il gère leurs groupes et leurs setlists en administration."""
        self.client.force_login(self.camille)
        trio = creer_ensemble("Trio de Sacha", cree_par=self.sacha)
        creer_pupitre(self.harmonie, self.camille, "Trompette")
        for proprietaire, titre in ((self.sacha, "Bœuf de Sacha"), (self.camille, "Révisions")):
            Setlist(titre=titre, proprietaire=proprietaire, date=datetime.date(2099, 1, 1)).save()
        page = self.client.get(reverse("web:accueil"))
        self.assertContains(page, "Bœuf de Sacha")
        self.assertContains(page, "setlist de sacha")
        self.assertNotContains(page, "setlist de Camille")
        self.assertContains(self.client.get(reverse("web:setlists")), "setlist de sacha", count=1)
        self.client.cookies["mode"] = "jeu"
        page = self.client.get(reverse("web:accueil"))
        self.assertContains(page, "Révisions")
        self.assertContains(page, "Concert")
        self.assertContains(page, "Harmonie de démonstration")
        self.assertNotContains(page, "Bœuf de Sacha")
        self.assertNotContains(page, "Trio de Sacha")
        self.assertContains(page, "Toutes les formations")
        # Sans pupitre nulle part, il n'aurait plus rien : toutes, comme pour un simple utilisateur.
        for pupitre in Pupitre.objets_actifs.filter(utilisateur=self.camille):
            corbeille.mettre_a_la_corbeille(pupitre, par=self.camille, via="web")
        self.harmonie.cree_par = None
        self.harmonie.save()
        self.assertContains(self.client.get(reverse("web:accueil")), trio.nom)

    def test_les_pages_ont_le_nom_du_menu(self):
        for compte in (self.sacha, self.camille):
            self.client.force_login(compte)
            self.client.cookies["mode"] = "jeu"
            self.assertContains(self.client.get(reverse("web:bibliotheque")), "<h1>Morceaux</h1>")
            self.assertContains(self.client.get(reverse("importation:liste")), "<h1>Ajouter</h1>")
            self.assertContains(self.client.get(reverse("importation:deposer")), ">Ajouter</a>")
            self.assertContains(self.client.get(reverse("web:oeuvre", args=[self.marche.uuid])), ">Morceaux</a>")
            for nom in ("importation:liste", "importation:deposer"):
                self.assertNotContains(self.client.get(reverse(nom)), reverse("importation:explorer"))
                self.assertNotContains(self.client.get(reverse(nom)), "Le dossier « À importer »")
        self.client.cookies["mode"] = "administration"
        self.assertContains(self.client.get(reverse("web:bibliotheque")), "<h1>Bibliothèque</h1>")
        self.assertContains(self.client.get(reverse("importation:liste")), "<h1>Import</h1>")
        self.assertContains(self.client.get(reverse("importation:deposer")), reverse("importation:explorer"))

    def test_aide_sans_les_coulisses(self):
        self.assertNotContains(self.client.get(reverse("web:aide")), reverse("web:styles"))

    def test_icone_de_l_ecran_d_accueil(self):
        self.client.logout()  # le navigateur demande le manifeste sans cookie
        reponse = self.client.get(reverse("web:manifeste"))
        self.assertEqual(reponse["Content-Type"], "application/manifest+json")
        manifeste = reponse.json()
        self.assertEqual((manifeste["display"], manifeste["start_url"], manifeste["scope"]), ("standalone", "/", "/"))
        self.assertEqual([icone["sizes"] for icone in manifeste["icons"]], ["192x192", "512x512"])
        page = self.client.get(reverse("comptes:connexion"))
        self.assertContains(page, 'rel="apple-touch-icon"')
        self.assertContains(page, f'rel="manifest" href="{reverse("web:manifeste")}"')

    def test_compte_inconnu_de_la_page_acces(self):
        self.client.force_login(self.camille)
        self.assertEqual(self.client.get(reverse("web:acces_formation", args=[uuid.uuid4()])).status_code, 404)
