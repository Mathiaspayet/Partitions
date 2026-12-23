"""
Imports et groupes cachés (architecture §4.7) : un simple utilisateur ne voit que ses imports, on ne lui propose
que les œuvres et les formations qu'il voit, et le double d'une partition cachée se dit sans titre.
"""
import json
import uuid

from django.test import TestCase
from django.urls import reverse

from bibliotheque import corbeille, droits
from bibliotheque.models import Oeuvre, Partie, Reglage, Tache
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie
from connecteur.models import LienDrive
from importation import services, taches
from importation.models import Import
from importation.tests.test_services_outils import (
    ImportsDEssai,
    oeuvre_proposee,
    pdf_partie,
    proposition,
    segment_propose,
)
from synchro.tests.outils import AvecTablette
from web import ecritures

CACHE = "Zarzuela introuvable"  # titre du morceau que joue seulement le groupe caché
GROUPE = "Fanfare invisible"
JSON = {"HTTP_ACCEPT": "application/json"}


class Base(AvecTablette, ImportsDEssai):
    """Camille est administratrice et joue dans la fanfare ; Sacha, simple utilisateur, ne voit que l'harmonie."""

    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha", administrateur=False)
        self.harmonie = creer_ensemble("Harmonie de démonstration", cree_par=self.camille)
        self.fanfare = creer_ensemble(GROUPE, cree_par=self.camille)
        droits.ouvrir_formation(self.sacha, self.harmonie)
        self.cachee = creer_oeuvre(CACHE, compositeur="Compositeur masqué", cree_par=self.camille)
        self.partie = creer_partie(self.cachee, "Trompette", cree_par=self.camille)
        ecritures.mettre_au_repertoire(self.fanfare, self.cachee, "actuel", par=self.camille)
        self.client.force_login(self.sacha)

    def assertRienDeCache(self, reponse, statut=200):
        self.assertEqual(reponse.status_code, statut)
        texte = reponse.content.decode()
        for trace in (CACHE, "Compositeur masqué", GROUPE, str(self.cachee.uuid), str(self.partie.uuid), str(self.fanfare.uuid)):
            self.assertNotIn(trace, texte)

    def poster(self, nom, donnees, *arguments):
        return self.client.post(reverse(nom, args=arguments), data=json.dumps(donnees), content_type="application/json", **JSON)


class ListeTests(Base, TestCase):
    def test_ses_imports_seulement(self):
        self.import_a_verifier(
            pdf_partie(1, graine=3), "Cachee.pdf", utilisateur=self.camille,
            proposition_=proposition(oeuvres=[oeuvre_proposee(titre=CACHE)], segments=[segment_propose(0, 0)]),
        )  # fmt: skip
        self.import_a_verifier(pdf_partie(1, graine=4), "Depot.pdf", source=Import.Source.DEPOT)  # dossier de dépôt : à l'administrateur
        mien = self.import_a_verifier(pdf_partie(1, graine=5), "Mienne.pdf", utilisateur=self.sacha)
        for nom in ("importation:liste", "importation:sections"):
            page = self.client.get(reverse(nom))
            self.assertRienDeCache(page)
            self.assertEqual([ligne["imp"] for ligne in page.context["a_verifier"]], [mien])
            self.assertNotContains(page, "Depot.pdf")
        self.client.force_login(self.camille)
        self.assertEqual(len(self.client.get(reverse("importation:liste")).context["a_verifier"]), 3)

    def test_dossiers_du_nas_et_liens_drive(self):
        Tache.objects.create(type="importer_dossier", parametres={"chemin": "/volume1/musique/Fanfare invisible"}, etat=Tache.Etat.EN_COURS)
        LienDrive.objects.create(utilisateur=self.camille, identifiant="abc123", nom=f"{CACHE}.pdf", etat=LienDrive.Etat.ATTENTE)
        self.assertRienDeCache(self.client.get(reverse("importation:liste")))
        self.client.force_login(self.camille)
        page = self.client.get(reverse("importation:liste"))
        self.assertContains(page, GROUPE)
        self.assertEqual(page.context["google_drive"]["en_attente"], 1)

    def test_etats(self):
        autre = self.import_a_verifier(pdf_partie(1, graine=6), utilisateur=self.camille)
        mien = self.import_a_verifier(pdf_partie(1, graine=7), utilisateur=self.sacha)
        reponse = self.client.get(reverse("importation:etats"), {"uuid": [str(autre.uuid), str(mien.uuid)]}, **JSON)
        self.assertEqual([imp["uuid"] for imp in reponse.json()["imports"]], [str(mien.uuid)])


class MemeReponseTests(Base, TestCase):
    """La liste, la page de vérification et « Valider les imports sûrs » disent la même chose à un simple utilisateur."""

    def verifier(self, imp, *, sur, titre):
        self.assertEqual([i.pk for i in services.imports_surs(compte=self.sacha)], [imp.pk] if sur else [])
        for compte in (self.sacha, self.camille):
            self.client.force_login(compte)
            liste = self.client.get(reverse("importation:liste"))
            self.assertEqual((liste.context["a_verifier"][0]["titre"], liste.context["nb_surs"]), (titre, int(sur)), compte)
            verification = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
            self.assertEqual(verification.context["donnees"]["import"]["sur"], sur, compte)

    def test_import_rattache_a_un_morceau_qu_il_voit(self):
        marche = creer_oeuvre("Marche connue", cree_par=self.camille)
        trompette = creer_partie(marche, "Trompette", cree_par=self.sacha)
        ecritures.mettre_au_repertoire(self.harmonie, marche, "actuel", par=self.camille)
        rattache = {"oeuvres": [oeuvre_proposee(titre="", existante=str(marche.uuid))]}
        imp = self.import_a_verifier(
            utilisateur=self.sacha, proposition_=proposition(**rattache, segments=[segment_propose(0, 1, confiance=1.0)])
        )
        self.verifier(imp, sur=True, titre="Marche connue")
        # La même partition remplacerait la trompette : jamais sûr, à regarder d'abord.
        imp.proposition = proposition(**rattache, segments=[segment_propose(0, 1, confiance=1.0, remplace=str(trompette.uuid))])
        imp.save()
        self.verifier(imp, sur=False, titre="Marche connue")


class PropositionTests(Base, TestCase):
    """Reconnaissance, page de vérification et validation : les œuvres et formations qu'il voit, pas les autres."""

    def import_rattache(self):
        """Un import de Sacha que l'administratrice a rattaché au morceau caché, puis laissé à vérifier."""
        voulue = proposition(
            oeuvres=[oeuvre_proposee(titre="", existante=str(self.cachee.uuid), candidats=[
                {"uuid": str(self.cachee.uuid), "titre": CACHE, "compositeur": "Compositeur masqué", "score": 1.0}])],
            segments=[segment_propose(0, 1, remplace=str(self.partie.uuid))],
            ensembles=[str(self.fanfare.uuid), str(self.harmonie.uuid)],
        )  # fmt: skip
        return self.import_a_verifier(utilisateur=self.sacha, proposition_=voulue)

    def test_oeuvres_proches(self):
        self.assertIn(CACHE, [o["titre"] for o in services.oeuvres_connues()])
        self.assertIn(CACHE, [o["titre"] for o in services.oeuvres_connues(self.camille)])
        self.assertEqual(services.oeuvres_connues(self.sacha), [])
        self.assertTrue(services.candidats_oeuvre(CACHE))
        self.assertEqual(services.candidats_oeuvre(CACHE, compte=self.sacha), [])
        self.assertRienDeCache(self.client.get(reverse("importation:chercher_oeuvres"), {"q": "zarzuela"}, **JSON))
        self.assertEqual(self.client.get(reverse("importation:parties_oeuvre", args=[self.cachee.uuid]), **JSON).status_code, 404)

    def test_la_page_ne_montre_pas_ce_qui_est_cache(self):
        imp = self.import_rattache()
        page = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        self.assertRienDeCache(page)
        montree = page.context["donnees"]["proposition"]
        self.assertIsNone(montree["oeuvres"][0]["existante"])
        self.assertEqual(montree["ensembles"], [str(self.harmonie.uuid)])
        self.assertRienDeCache(self.client.get(reverse("importation:liste")))
        imp.refresh_from_db()  # rien n'est réécrit parce qu'une page a été ouverte
        self.assertEqual(imp.proposition["oeuvres"][0]["existante"], str(self.cachee.uuid))

    def test_demande_ecrite_a_la_main_refusee(self):
        """Ni rattachement, ni remplacement, ni formation cachés, à l'enregistrement comme à la validation."""
        imp = self.import_a_verifier(utilisateur=self.sacha)
        self.mienne = creer_oeuvre("Marche", cree_par=self.sacha)
        demandes = {
            "oeuvre": proposition(oeuvres=[oeuvre_proposee(existante=str(self.cachee.uuid))]),
            "partie": proposition(
                oeuvres=[oeuvre_proposee(existante=str(self.mienne.uuid))], segments=[segment_propose(0, 1, remplace=str(self.partie.uuid))],
            ),
            "formation": proposition(ensembles=[str(self.fanfare.uuid)]),
        }
        for nom, demande in demandes.items():
            for vue in ("importation:enregistrer", "importation:valider"):
                with self.subTest(nom=nom, vue=vue):
                    self.assertRienDeCache(self.poster(vue, {"proposition": demande}, imp.uuid), 422)
        self.assertFalse(Tache.objects.filter(type="valider_import").exists())

    def test_groupe_ferme_entre_la_demande_et_le_rangement(self):
        """Contrôlé encore dans le worker : la validation a pu attendre."""
        droits.ouvrir_formation(self.sacha, self.fanfare)
        imp = self.import_a_verifier(utilisateur=self.sacha)
        demande = proposition(oeuvres=[oeuvre_proposee(existante=str(self.cachee.uuid))])
        self.assertEqual(self.poster("importation:valider", {"proposition": demande}, imp.uuid).status_code, 200)
        droits.fermer_formation(self.sacha, self.fanfare)
        taches.valider_import(Tache.objects.get(type="valider_import"))
        imp.refresh_from_db()
        self.assertNotEqual(imp.etat, Import.Etat.VALIDE)
        self.assertEqual(self.cachee.parties.count(), 1)
        self.assertRienDeCache(self.client.get(reverse("importation:liste")))

    def test_valider_sans_rien_corriger_cree_une_oeuvre_a_lui(self):
        """Ce que propose la page est ce qui est rangé : une nouvelle œuvre, jamais dans celle qu'il ne voit pas."""
        Reglage.ecrire("import.seuil_validation_masse", 0.5)
        imp = self.import_a_verifier(utilisateur=self.sacha, proposition_=proposition(
            oeuvres=[oeuvre_proposee(titre="Marche", existante=str(self.cachee.uuid))], segments=[segment_propose(0, 1)]))  # fmt: skip
        self.client.post(reverse("importation:valider_sures"))
        taches.valider_import(Tache.objects.get(type="valider_import"))
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.VALIDE, imp.message)
        self.assertEqual(Oeuvre.objects.get(uuid=imp.oeuvres[0]).cree_par, self.sacha)
        self.assertEqual(self.cachee.parties.count(), 1)


class DoublonTests(Base, TestCase):
    """« Ce fichier est déjà dans la bibliothèque », sans dire lequel, quand le morceau lui est caché."""

    def setUp(self):
        super().setUp()
        self.contenu = pdf_partie(2, titre="Zarzuela", graine=41)

    def ranger_chez_camille(self):
        premier = self.recevoir_et_ranger(self.contenu, f"{CACHE}.pdf", utilisateur=self.camille)
        premier.proposition = proposition(oeuvres=[oeuvre_proposee(existante=str(self.cachee.uuid))], segments=[segment_propose(0, 1)])
        premier.etat = Import.Etat.A_VERIFIER
        premier.save()
        services.executer_validation(premier, par=self.camille, via="web")
        premier.refresh_from_db()
        self.assertEqual(premier.etat, Import.Etat.VALIDE, premier.message)
        return premier

    def envoi_de_sacha(self):
        imp = self.recevoir_et_ranger(self.contenu, "Reçue.pdf", source=Import.Source.APPLI, utilisateur=self.sacha,
                                      uuid=uuid.uuid4(), uuid_partie=uuid.uuid4())  # fmt: skip
        self.assertEqual(imp.etat, Import.Etat.ECARTE)
        return imp

    def test_deja_range_dans_un_groupe_cache(self):
        premier = self.ranger_chez_camille()
        imp = self.envoi_de_sacha()
        attendu = "dans un groupe que vous ne voyez pas. Demandez à l&#x27;administrateur de vous l&#x27;ouvrir."
        for adresse in (reverse("importation:liste"), reverse("importation:verifier", args=[imp.uuid])):
            page = self.client.get(adresse)
            self.assertRienDeCache(page)
            self.assertContains(page, attendu)
        etats = self.client.get(reverse("importation:etats"), {"uuid": [str(imp.uuid)]}, **JSON)
        self.assertRienDeCache(etats)
        self.assertIn("que vous ne voyez pas", etats.json()["imports"][0]["message"])
        reprise = self.client.post(reverse("importation:reprendre", args=[imp.uuid]), follow=True)
        self.assertRienDeCache(reprise)
        self.assertIn("que vous ne voyez pas", str(list(reprise.context["messages"])[0]))
        jeton, _ = self.appairer(self.sacha)
        vu = self.api("GET", "imports", jeton, requete=f"uuids={imp.uuid}").json()["imports"][0]
        self.assertEqual((vu["etat"], vu["doublon_parties"]), ("ecarte", []))

        # Le groupe lui est ouvert : le même message dit alors de quel morceau il s'agit.
        droits.ouvrir_formation(self.sacha, self.fanfare)
        self.assertContains(self.client.get(reverse("importation:verifier", args=[imp.uuid])), CACHE)
        vu = self.api("GET", "imports", jeton, requete=f"uuids={imp.uuid}").json()["imports"][0]
        self.assertEqual(vu["doublon_parties"], [str(uuid_) for uuid_ in premier.parties])

    def test_encore_a_verifier_chez_un_autre(self):
        autre = self.recevoir_et_ranger(self.contenu, f"{CACHE}.pdf", utilisateur=self.camille)
        imp = self.envoi_de_sacha()
        page = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        self.assertRienDeCache(page)
        self.assertContains(page, "envoyé par quelqu&#x27;un d&#x27;autre")
        self.assertNotContains(page, str(autre.uuid))

    def test_l_administrateur_lit_tout(self):
        self.ranger_chez_camille()
        imp = self.envoi_de_sacha()
        self.client.force_login(self.camille)
        self.assertContains(self.client.get(reverse("importation:verifier", args=[imp.uuid])), CACHE)


class OeuvresRangeesTests(Base, TestCase):
    def test_un_import_a_moi_range_dans_un_groupe_cache(self):
        """
        L'administratrice a rangé son fichier dans un morceau de la fanfare : sa partition y est, il voit donc ce
        morceau. Une fois cette partition à la corbeille, il sait seulement que son import a été rangé.
        """
        imp = self.import_a_verifier(utilisateur=self.sacha, proposition_=proposition(
            oeuvres=[oeuvre_proposee(titre="Marche", existante=str(self.cachee.uuid))], segments=[segment_propose(0, 1)]))  # fmt: skip
        services.executer_validation(imp, par=self.camille, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.VALIDE, imp.message)
        self.assertContains(self.client.get(reverse("importation:liste")), CACHE)
        corbeille.mettre_a_la_corbeille(Partie.objects.get(oeuvre=self.cachee, uuid__in=imp.parties), par=self.camille, via="web")
        for adresse in (reverse("importation:liste"), reverse("importation:verifier", args=[imp.uuid])):
            self.assertRienDeCache(self.client.get(adresse))
