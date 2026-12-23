"""changer_compte (§4.4) : rôle, activité, formations visibles et partage, et la commande de secours."""
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from bibliotheque import corbeille, droits
from bibliotheque.models import Historique
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_pupitre
from comptes.models import EtatCompte
from comptes.services import ChangementRefuse, administrateurs_actifs, changer_compte
from connecteur.models import ClientOAuth, CodeOAuth, Envoi, JetonOAuth, LienDrive


class Comptes(TestCase):
    def setUp(self):
        self.admin = creer_compte("administrateur")
        self.camille = creer_compte("camille", administrateur=False)
        self.sacha = creer_compte("sacha", administrateur=False)

    def etat(self, compte):
        return EtatCompte.objects.get(utilisateur=compte)

    def formations(self, compte):
        return {ensemble.nom for ensemble in self.etat(compte).formations.all()}


class RoleTests(Comptes):
    def test_promouvoir_puis_retrograder(self):
        avant = self.etat(self.camille).revision_droits
        phrases = changer_compte(self.camille, par=self.admin, administrateur=True)
        self.assertEqual(phrases, ["devient administrateur"])
        self.assertTrue(droits.est_administrateur(self.camille))
        apres = self.etat(self.camille).revision_droits
        self.assertGreater(apres, avant)
        ligne = Historique.objects.get(action="changer_compte")
        self.assertEqual(ligne.resume, "Compte de camille : devient administrateur.")
        self.assertEqual((ligne.utilisateur, ligne.objet_uuid), (self.admin, self.camille.profil.uuid))
        self.assertEqual(changer_compte(self.camille, par=self.admin, administrateur=False), ["devient utilisateur"])
        self.assertFalse(droits.est_administrateur(self.camille))
        self.assertGreater(self.etat(self.camille).revision_droits, apres)

    def test_rien_a_changer(self):
        avant = self.etat(self.camille).revision_droits
        self.assertEqual(
            changer_compte(self.camille, par=self.admin, administrateur=False, actif=True, formations=[], partage_avec=[]), []
        )
        self.assertEqual(changer_compte(self.camille, par=self.admin), [])
        self.assertEqual(self.etat(self.camille).revision_droits, avant)
        self.assertFalse(Historique.objects.filter(action="changer_compte").exists())

    def test_reserve_a_un_administrateur(self):
        for compte in (self.camille, self.sacha):
            with self.assertRaises(droits.ActionInterdite):
                changer_compte(compte, par=self.camille, administrateur=True)
        self.assertFalse(droits.est_administrateur(self.camille))

    def test_jamais_son_propre_role_ni_sa_propre_activite(self):
        changer_compte(self.camille, par=self.admin, administrateur=True)
        for changement, message in (({"administrateur": False}, "votre propre rôle"), ({"actif": False}, "votre propre compte")):
            with self.assertRaisesMessage(ChangementRefuse, message):
                changer_compte(self.admin, par=self.admin, **changement)
        self.assertTrue(droits.est_administrateur(self.admin))
        # Ses formations et son partage, eux, se changent.
        self.assertTrue(changer_compte(self.admin, par=self.admin, partage_avec=[self.sacha]))

    def test_toujours_un_administrateur_actif(self):
        for changement in ({"administrateur": False}, {"actif": False}):
            with self.assertRaisesMessage(ChangementRefuse, "au moins un administrateur"):
                changer_compte(self.admin, par=None, **changement)
            self.assertEqual(list(administrateurs_actifs()), [self.admin])
        # Un autre administrateur, mais désactivé, ne compte pas.
        changer_compte(self.camille, par=self.admin, administrateur=True, actif=False)
        with self.assertRaises(ChangementRefuse):
            changer_compte(self.admin, par=None, administrateur=False)
        changer_compte(self.camille, par=self.admin, actif=True)
        changer_compte(self.admin, par=self.camille, administrateur=False)
        self.assertEqual(list(administrateurs_actifs()), [self.camille])

    def test_retrograder_garde_ses_formations(self):
        """Un administrateur voyait tout sans case cochée : devenu utilisateur, il garde ce qui le concerne."""
        cochee, pupitre, creee, ancienne, _autre = (
            creer_ensemble(nom) for nom in ("Cochée", "Pupitre", "Créée", "Pupitre retiré", "Autre")
        )
        creee.cree_par = self.camille
        creee.save()
        changer_compte(self.camille, par=self.admin, administrateur=True, formations=[cochee])
        creer_pupitre(pupitre, self.camille, "Tuba")
        corbeille.mettre_a_la_corbeille(creer_pupitre(ancienne, self.camille, "Tuba"), par=self.admin, via="web")
        phrases = changer_compte(self.camille, par=self.admin, administrateur=False)
        self.assertEqual(self.formations(self.camille), {"Cochée", "Pupitre", "Créée"})
        self.assertEqual(
            phrases, ["devient utilisateur", "voit la formation « Créée »", "voit la formation « Pupitre »"]
        )
        # Des cases données avec le changement de rôle font foi.
        changer_compte(self.camille, par=self.admin, administrateur=True)
        changer_compte(self.camille, par=self.admin, administrateur=False, formations=[cochee])
        self.assertEqual(self.formations(self.camille), {"Cochée"})


class ActiviteTests(Comptes):
    def test_desactiver_puis_reactiver_sans_rien_perdre(self):
        harmonie = creer_ensemble("Harmonie")
        changer_compte(self.camille, par=self.admin, formations=[harmonie], partage_avec=[self.sacha])
        self.assertEqual(changer_compte(self.camille, par=self.admin, actif=False), ["est désactivé"])
        self.assertFalse(get_user_model().objects.get(pk=self.camille.pk).is_active)
        self.assertEqual(changer_compte(self.camille, par=self.admin, actif=True), ["est réactivé"])
        self.assertEqual(self.formations(self.camille), {"Harmonie"})
        self.assertEqual(droits.cercle(self.camille), {self.camille.pk, self.sacha.pk})


class FormationsTests(Comptes):
    def setUp(self):
        super().setUp()
        self.harmonie, self.big_band, self.quatuor = (creer_ensemble(nom) for nom in ("Harmonie", "Big band", "Quatuor"))

    def test_cocher_et_decocher(self):
        changer_compte(self.camille, par=self.admin, formations=[self.harmonie, self.quatuor])
        avant = self.etat(self.camille).revision_droits
        phrases = changer_compte(self.camille, par=self.admin, formations=[self.big_band, self.quatuor])
        self.assertEqual(phrases, ["voit la formation « Big band »", "ne voit plus la formation « Harmonie »"])
        self.assertEqual(self.formations(self.camille), {"Big band", "Quatuor"})
        self.assertGreater(self.etat(self.camille).revision_droits, avant)

    def test_la_case_d_une_formation_a_la_corbeille_est_gardee(self):
        """La page ne montre que les formations en service : enregistrer ne doit pas décocher les autres."""
        changer_compte(self.camille, par=self.admin, formations=[self.harmonie, self.quatuor])
        corbeille.mettre_a_la_corbeille(self.quatuor, par=self.admin, via="web")
        self.assertEqual(changer_compte(self.camille, par=self.admin, formations=[self.harmonie]), [])
        self.assertEqual(changer_compte(self.camille, par=self.admin, formations=[]), ["ne voit plus la formation « Harmonie »"])
        self.quatuor.refresh_from_db()
        corbeille.restaurer(self.quatuor, par=self.admin, via="web")
        self.assertEqual(self.formations(self.camille), {"Quatuor"})
        corbeille.mettre_a_la_corbeille(self.quatuor, par=self.admin, via="web")
        self.quatuor.refresh_from_db()
        self.assertEqual(changer_compte(self.sacha, par=self.admin, formations=[self.quatuor]), [])

    def test_cases_d_un_administrateur(self):
        """Gardées pour plus tard, sans faire refaire un tirage complet : il voyait déjà tout."""
        avant = self.etat(self.admin).revision_droits
        changer_compte(self.admin, par=self.admin, formations=[self.harmonie])
        self.assertEqual(self.formations(self.admin), {"Harmonie"})
        self.assertEqual(self.etat(self.admin).revision_droits, avant)


class PartageTests(Comptes):
    def test_dans_les_deux_sens(self):
        avant = self.etat(self.sacha).revision_droits
        self.assertEqual(
            changer_compte(self.camille, par=self.admin, partage_avec=[self.sacha, self.camille]),
            ["partage ses annotations avec sacha"],
        )
        self.assertEqual(droits.cercle(self.sacha), {self.camille.pk, self.sacha.pk})
        # Les tablettes des DEUX comptes doivent recevoir les annotations de l'autre.
        apres = self.etat(self.sacha).revision_droits
        self.assertGreater(apres, avant)
        self.assertGreater(self.etat(self.camille).revision_droits, avant)
        self.assertEqual(
            changer_compte(self.sacha, par=self.admin, partage_avec=[]), ["ne partage plus ses annotations avec camille"]
        )
        self.assertEqual(droits.cercle(self.camille), {self.camille.pk})
        self.assertGreater(self.etat(self.sacha).revision_droits, apres)

    def test_les_autres_partages_ne_bougent_pas(self):
        changer_compte(self.camille, par=self.admin, partage_avec=[self.sacha, self.admin])
        avant = self.etat(self.admin).revision_droits
        changer_compte(self.camille, par=self.admin, partage_avec=[self.admin])
        self.assertEqual(droits.cercle(self.camille), {self.camille.pk, self.admin.pk})
        self.assertEqual(self.etat(self.admin).revision_droits, avant)


class AccesClaudeTests(Comptes):
    """Claude écrit au nom d'un administrateur : l'accès se ferme avec le rôle ou le compte."""

    def relier(self, compte, client):
        dans_une_heure = timezone.now() + timedelta(hours=1)
        nom = compte.username
        jeton = JetonOAuth.objects.create(
            client=client, utilisateur=compte, acces_hash=f"a-{nom}", acces_expire_le=dans_une_heure,
            rafraichissement_hash=f"r-{nom}", rafraichissement_expire_le=dans_une_heure,
        )
        CodeOAuth.objects.create(
            code_hash=f"c-{nom}", client=client, utilisateur=compte, redirect_uri="https://exemple.fr", code_challenge="x",
            expire_le=dans_une_heure,
        )
        Envoi.objects.create(
            jeton=jeton, utilisateur=compte, secret_hash=f"s-{nom}", expire_le=dans_une_heure, nombre_max=5, taille_max=1000
        )
        LienDrive.objects.create(identifiant=f"attendu-{nom}", utilisateur=compte)
        LienDrive.objects.create(identifiant=f"recu-{nom}", utilisateur=compte, etat=LienDrive.Etat.RECU)
        return jeton

    def test_fermes_avec_le_role(self):
        changer_compte(self.camille, par=self.admin, administrateur=True)
        a_elle, commun = ClientOAuth.objects.create(client_id="a-elle"), ClientOAuth.objects.create(client_id="commun")
        self.relier(self.camille, a_elle)
        autre = self.relier(self.admin, commun)
        JetonOAuth.objects.create(
            client=commun, utilisateur=self.camille, acces_hash="a2", acces_expire_le=autre.acces_expire_le,
            rafraichissement_hash="r2", rafraichissement_expire_le=autre.acces_expire_le,
        )
        phrases = changer_compte(self.camille, par=self.admin, administrateur=False)
        self.assertEqual(phrases, ["devient utilisateur", "n'est plus relié à Claude"])
        self.assertEqual(list(JetonOAuth.objects.all()), [autre])
        self.assertEqual([code.utilisateur for code in CodeOAuth.objects.all()], [self.admin])
        self.assertEqual([envoi.utilisateur for envoi in Envoi.objects.all()], [self.admin])
        self.assertEqual(list(ClientOAuth.objects.all()), [commun])
        etats = dict(LienDrive.objects.values_list("identifiant", "etat"))
        self.assertEqual(
            etats,
            {
                "attendu-camille": LienDrive.Etat.REFUSE,
                "recu-camille": LienDrive.Etat.RECU,
                "attendu-administrateur": LienDrive.Etat.ATTENTE,
                "recu-administrateur": LienDrive.Etat.RECU,
            },
        )
        self.assertIn("ne peut plus utiliser Claude", LienDrive.objects.get(identifiant="attendu-camille").message)

    def test_fermes_avec_le_compte_gardes_sinon(self):
        changer_compte(self.camille, par=self.admin, administrateur=True)
        self.relier(self.camille, ClientOAuth.objects.create(client_id="a-elle"))
        changer_compte(self.camille, par=self.admin, partage_avec=[self.sacha])
        self.assertEqual(JetonOAuth.objects.count(), 1)
        self.assertIn("n'est plus relié à Claude", changer_compte(self.camille, par=self.admin, actif=False))
        self.assertFalse(JetonOAuth.objects.exists())


class CommandeDeSecoursTests(Comptes):
    def lancer(self, *arguments):
        sortie = StringIO()
        call_command("reinitialiser_mot_de_passe", *arguments, stdout=sortie)
        return sortie.getvalue()

    def test_rend_le_role_et_reactive(self):
        """Plus personne ne peut gérer les comptes (l'administrateur est désactivé dans la base) : sortie de secours."""
        get_user_model().objects.filter(pk__in=(self.admin.pk, self.camille.pk)).update(is_active=False)
        texte = self.lancer("camille", "--administrateur")
        self.assertIn("Le compte « camille » est administrateur et actif.", texte)
        self.assertIn("Mot de passe provisoire du compte « camille »", texte)
        self.assertEqual(list(administrateurs_actifs()), [self.camille])
        self.assertTrue(self.etat(self.camille).mot_de_passe_a_changer)
        self.assertEqual(Historique.objects.get(action="changer_compte").via, "systeme")

    def test_sans_l_option_le_role_ne_change_pas(self):
        self.assertNotIn("administrateur", self.lancer("camille"))
        self.assertFalse(droits.est_administrateur(self.camille))

    def test_deja_administrateur(self):
        self.assertIn("est administrateur et actif", self.lancer("administrateur", "--administrateur"))
        self.assertFalse(Historique.objects.filter(action="changer_compte").exists())
