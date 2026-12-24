"""
Tests des pages et des petites API JSON de l'import (importation/views.py, architecture §8.1, §8.2).

La reconnaissance (importation.analyse et importation.decoupage) est remplacée par des doublures ;
le worker est simulé en appelant directement les gestionnaires de importation/taches.py.
"""
import json
from datetime import datetime
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bibliotheque import droits, fichiers
from bibliotheque.models import Historique, Partie, Reglage, Tache
from bibliotheque.setlists import enregistrer_setlist
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie

from importation import services, taches
from importation.models import Import
from importation.tests.test_services_outils import (
    ImportsDEssai,
    analyse_ecrite,
    jpeg,
    oeuvre_proposee,
    pdf_partie,
    proposition,
    reconnaissance_simulee,
    segment_propose,
)
from web import ecritures

JSON = {"HTTP_ACCEPT": "application/json"}


def envoi(nom, contenu, type_mime="application/pdf"):
    return SimpleUploadedFile(nom, contenu, content_type=type_mime)


class VuesDEssai(ImportsDEssai):
    def setUp(self):
        super().setUp()
        self.compte = creer_compte()
        self.client.force_login(self.compte)

    def poster_json(self, nom_url, donnees=None, *arguments):
        return self.client.post(
            reverse(nom_url, args=arguments), data=json.dumps(donnees or {}), content_type="application/json", **JSON
        )


# ---------------------------------------------------------------------------
# Connexion
# ---------------------------------------------------------------------------


class ConnexionTests(ImportsDEssai, TestCase):
    def test_pages_redirigent_vers_la_connexion(self):
        for nom in ("importation:liste", "importation:deposer", "importation:explorer"):
            with self.subTest(nom=nom):
                reponse = self.client.get(reverse(nom))
                self.assertEqual(reponse.status_code, 302)
                self.assertIn("connexion", reponse["Location"])

    def test_api_sans_session_repond_401(self):
        imp = self.import_a_verifier()
        demandes = [
            ("post", reverse("importation:deposer"), {"fichier": envoi("a.pdf", pdf_partie(1))}),
            ("post", reverse("importation:enregistrer", args=[imp.uuid]), {}),
            ("post", reverse("importation:valider", args=[imp.uuid]), {}),
            ("get", reverse("importation:etats"), {}),
            ("get", reverse("importation:chercher_oeuvres"), {}),
        ]
        for methode, adresse, donnees in demandes:
            with self.subTest(adresse=adresse):
                reponse = getattr(self.client, methode)(adresse, donnees, **JSON)
                self.assertEqual(reponse.status_code, 401)
                self.assertEqual(reponse.json()["erreur"], "session_expiree")
                self.assertIn("reconnectez-vous", reponse.json()["message"])
        self.assertEqual(Import.objects.count(), 1)


# ---------------------------------------------------------------------------
# Liste des imports
# ---------------------------------------------------------------------------


class ListeTests(VuesDEssai, TestCase):
    def test_liste_vide(self):
        reponse = self.client.get(reverse("importation:liste"))
        self.assertContains(reponse, "<h2>Aucun import</h2>")
        self.assertNotContains(reponse, "every 3s")

    def test_liste_par_sections(self):
        a_verifier = self.import_a_verifier(nom="Marche.pdf")
        en_analyse = Import.objects.create(source=Import.Source.DEPOT, nom_origine="Valse.pdf", etat=Import.Etat.ANALYSE, nb_pages=4)
        Tache.objects.create(type="analyser_import", parametres={"import": str(en_analyse.uuid)}, etat=Tache.Etat.EN_COURS, resultat={"fait": 1, "total": 4})
        Import.objects.create(source=Import.Source.WEB, nom_origine="abime.pdf", etat=Import.Etat.ERREUR, message="« abime.pdf » est abîmé.")
        Import.objects.create(source=Import.Source.WEB, nom_origine="double.pdf", etat=Import.Etat.ECARTE)

        reponse = self.client.get(reverse("importation:liste"))

        self.assertContains(reponse, "Marche des Volontaires")  # titre proposé, pas le nom du fichier
        self.assertContains(reponse, reverse("importation:verifier", args=[a_verifier.uuid]))
        self.assertContains(reponse, "Valse.pdf")
        self.assertContains(reponse, "« abime.pdf » est abîmé.")
        self.assertContains(reponse, "double.pdf")
        self.assertContains(reponse, "Derniers imports traités")
        self.assertContains(reponse, 'hx-trigger="every 3s"', msg_prefix="La liste se recharge pendant l'analyse.")
        self.assertContains(reponse, "Valider les imports sûrs (1)")
        sections = reponse.context["a_verifier"], reponse.context["en_cours"], reponse.context["erreurs"], reponse.context["recents"]
        self.assertEqual([len(section) for section in sections], [1, 1, 1, 1])
        self.assertEqual(reponse.context["en_cours"][0]["progression"]["etape"], "analyse")

    def test_date_de_reception_sur_la_ligne(self):
        imp = self.import_a_verifier(nom="Marche.pdf")
        Import.objects.filter(pk=imp.pk).update(cree_le=datetime(2026, 3, 14, 17, 5, tzinfo=timezone.get_current_timezone()))
        self.assertContains(self.client.get(reverse("importation:liste")), "2 pages · 14 mars · Marche.pdf")

    def test_fragment_des_sections(self):
        self.import_a_verifier()
        reponse = self.client.get(reverse("importation:sections"))
        self.assertTemplateUsed(reponse, "importation/_sections.html")
        self.assertNotContains(reponse, "<html")
        self.assertContains(reponse, 'id="sections-import"')

    def test_import_dossier_en_cours_affiche(self):
        Tache.objects.create(type="importer_dossier", parametres={"chemin": "/volume1/musique/Harmonie"}, etat=Tache.Etat.EN_COURS, resultat={"fait": 3, "total": 10})
        reponse = self.client.get(reverse("importation:liste"))
        self.assertContains(reponse, "/volume1/musique/Harmonie")
        self.assertTrue(reponse.context["actualiser"])


# ---------------------------------------------------------------------------
# Dépôt
# ---------------------------------------------------------------------------


class DepotWebTests(VuesDEssai, TestCase):
    def test_page_de_depot(self):
        reponse = self.client.get(reverse("importation:deposer"))
        self.assertContains(reponse, "data-depot")
        self.assertContains(reponse, "data-zone-depot")
        self.assertContains(reponse, 'name="fichiers"')
        self.assertContains(reponse, ".heic")
        self.assertContains(reponse, "importation/depot.js")

    @override_settings(PARTITIONS_BIBLIOTHEQUE_NAS="/volume1/partitions")
    def test_page_de_depot_donne_le_chemin_du_dossier_a_importer(self):
        self.assertContains(self.client.get(reverse("importation:deposer")), "/volume1/partitions/À importer")

    def test_envoi_d_un_fichier(self):
        reponse = self.client.post(reverse("importation:deposer"), {"fichier": envoi("Marche.pdf", pdf_partie(1))}, **JSON)
        self.assertEqual(reponse.status_code, 201)
        donnees = reponse.json()["import"]
        self.assertEqual(donnees["nom"], "Marche.pdf")
        self.assertEqual(donnees["etat"], "recu")
        imp = Import.objects.get(uuid=donnees["uuid"])
        self.assertEqual(imp.utilisateur, self.compte)
        self.assertEqual(imp.source, Import.Source.WEB)
        self.assertTrue(Tache.objects.filter(type="recevoir_arrivee", parametres__import=donnees["uuid"]).exists())

    def test_type_refuse(self):
        reponse = self.client.post(reverse("importation:deposer"), {"fichier": envoi("notes.docx", b"PK..", "application/octet-stream")}, **JSON)
        self.assertEqual(reponse.status_code, 415)
        self.assertIn("n'est ni un PDF ni une photo", reponse.json()["message"])
        self.assertNotIn("erreur", reponse.json(), "Pas de code inventé hors de contrats/erreurs.json.")
        self.assertEqual(Import.objects.count(), 0)

    @override_settings(PARTITIONS_TAILLE_MAX_FICHIER=1000)
    def test_fichier_trop_gros(self):
        reponse = self.client.post(reverse("importation:deposer"), {"fichier": envoi("gros.pdf", b"%PDF" + b"0" * 2000)}, **JSON)
        self.assertEqual(reponse.status_code, 413)
        self.assertEqual(reponse.json()["erreur"], "fichier_trop_gros")
        self.assertEqual(Import.objects.count(), 0)
        self.assertEqual(list((self.donnees / "tmp").iterdir()), [], "Le fichier partiel est retiré.")

    def test_depot_sans_javascript(self):
        reponse = self.client.post(
            reverse("importation:deposer"),
            {"fichiers": [envoi("a.pdf", pdf_partie(1, graine=1)), envoi("b.pdf", pdf_partie(1, graine=2))]},
        )
        self.assertRedirects(reponse, reverse("importation:liste"), fetch_redirect_response=False)
        self.assertEqual(Import.objects.count(), 2)
        suite = self.client.get(reponse["Location"])
        self.assertContains(suite, "2 fichiers reçus")

    def test_depot_sans_javascript_photos_d_une_seule_partition(self):
        reponse = self.client.post(
            reverse("importation:deposer"),
            {"fichiers": [envoi("IMG_2.jpg", jpeg(), "image/jpeg"), envoi("IMG_10.jpg", jpeg(), "image/jpeg")], "une_seule_partition": "on"},
        )
        self.assertRedirects(reponse, reverse("importation:liste"))
        imp = Import.objects.get()
        self.assertEqual(imp.nom_origine, "IMG_2.jpg (+ 1 photo)")
        self.assertTrue(Tache.objects.filter(type="recevoir_arrivee", parametres__import=str(imp.uuid)).exists())

    def test_depot_sans_fichier(self):
        reponse = self.client.post(reverse("importation:deposer"), {})
        self.assertRedirects(reponse, reverse("importation:deposer"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reponse["Location"]), "Aucun fichier n&#x27;a été reçu")

    def test_groupe_de_photos(self):
        reponse = self.client.post(reverse("importation:groupe"), **JSON)
        self.assertEqual(reponse.status_code, 201)
        groupe = reponse.json()["groupe"]
        for nom in ("IMG_1.jpg", "IMG_2.jpg"):
            envoye = self.client.post(reverse("importation:deposer"), {"fichier": envoi(nom, jpeg(), "image/jpeg"), "groupe": groupe}, **JSON)
            self.assertEqual(envoye.status_code, 200)
            self.assertEqual(envoye.json()["import"]["uuid"], groupe)
        self.assertFalse(Tache.objects.filter(type="recevoir_arrivee").exists(), "Rien ne part avant la fin du groupe.")

        fin = self.client.post(reverse("importation:groupe_terminer", args=[groupe]), **JSON)
        self.assertEqual(fin.status_code, 200)
        self.assertEqual(fin.json()["import"]["nom"], "IMG_1.jpg (+ 1 photo)")
        self.assertTrue(Tache.objects.filter(type="recevoir_arrivee", parametres__import=groupe).exists())
        # Groupe fermé : plus d'ajout ni de seconde fin.
        self.assertEqual(self.client.post(reverse("importation:groupe_terminer", args=[groupe]), **JSON).status_code, 409)
        tard = self.client.post(reverse("importation:deposer"), {"fichier": envoi("IMG_3.jpg", jpeg(), "image/jpeg"), "groupe": groupe}, **JSON)
        self.assertEqual(tard.status_code, 409)

    def test_groupe_d_un_autre_compte(self):
        """Un administrateur, lui, peut terminer le groupe d'un autre, comme tout import (bibliotheque.droits)."""
        self.client.force_login(creer_compte(administrateur=False))
        groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=self.compte)
        reponse = self.client.post(reverse("importation:groupe_terminer", args=[groupe.uuid]), **JSON)
        self.assertEqual(reponse.status_code, 404)  # il ne voit que les siens (§4.7)
        envoye = self.client.post(reverse("importation:deposer"), {"fichier": envoi("IMG_1.jpg", jpeg(), "image/jpeg"), "groupe": str(groupe.uuid)}, **JSON)
        self.assertEqual(envoye.status_code, 403)

    def test_etats_des_imports(self):
        a_verifier = self.import_a_verifier()
        en_analyse = Import.objects.create(source=Import.Source.WEB, nom_origine="Valse.pdf", etat=Import.Etat.ANALYSE, nb_pages=2)
        reponse = self.client.get(reverse("importation:etats"), {"uuid": [str(a_verifier.uuid), str(en_analyse.uuid), "pas-un-uuid"]}, **JSON)
        self.assertEqual(reponse.status_code, 200)
        par_uuid = {donnees["uuid"]: donnees for donnees in reponse.json()["imports"]}
        self.assertEqual(set(par_uuid), {str(a_verifier.uuid), str(en_analyse.uuid)})
        self.assertEqual(par_uuid[str(a_verifier.uuid)]["etat"], "a_verifier")
        self.assertNotIn("progression", par_uuid[str(a_verifier.uuid)])
        self.assertEqual(par_uuid[str(en_analyse.uuid)]["progression"]["etape"], "attente")


# ---------------------------------------------------------------------------
# Vérification
# ---------------------------------------------------------------------------


class VerificationTests(VuesDEssai, TestCase):
    def test_source_et_date_ecrites_sous_le_titre(self):
        """Lisibles au doigt : une bulle ne s'ouvre qu'à la souris. La date du PDF d'essai est fixe (reportlab)."""
        imp = self.import_a_verifier(nom="Marche.pdf")
        Import.objects.filter(pk=imp.pk).update(
            source=Import.Source.DEPOT, cree_le=datetime(2026, 3, 14, 17, 5, tzinfo=timezone.get_current_timezone())
        )
        reponse = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        self.assertContains(
            reponse,
            '<p class="sous-titre">2 pages · Marche.pdf<br>Pris dans « À importer » le 14 mars 2026 à 17:05 · PDF créé le 1 janvier 2000</p>',
            html=True,
        )

    def test_page_qui_porte_deux_parties(self):
        imp = self.import_a_verifier(nom="Marche.pdf")
        imp.analyse["pages"][0]["seconde_partie"] = {"nom": "Saxophone baryton", "texte": "Sax baryton", "titre": "Marche"}
        imp.save(update_fields=["analyse"])
        donnees = self.client.get(reverse("importation:verifier", args=[imp.uuid])).context["donnees"]
        self.assertEqual([page["deux_parties"] for page in donnees["pages"]], [True, False])

    def test_page_de_verification_et_ses_donnees(self):
        premier = self.import_a_verifier(nom="Marche.pdf")
        second = self.import_a_verifier(pdf_partie(1, graine=5), nom="Valse.pdf")
        reponse = self.client.get(reverse("importation:verifier", args=[premier.uuid]))
        self.assertContains(reponse, 'id="donnees-verification"')
        self.assertContains(reponse, "importation/verification.js")
        self.assertContains(reponse, "importation/libelles.js")
        donnees = reponse.context["donnees"]
        self.assertEqual(len(donnees["pages"]), 2)
        self.assertEqual(donnees["file"], {"rang": 1, "total": 2})
        self.assertEqual(donnees["urls"]["suivant"], reverse("importation:verifier", args=[second.uuid]))
        self.assertIn("__PAGE__", donnees["urls"]["miniature"])
        self.assertIn("__UUID__", donnees["urls"]["parties_oeuvre"])
        self.assertIn("Clarinette", [instrument["nom"] for instrument in donnees["instruments"]])
        self.assertIn(["sib", "Si♭"], donnees["choix"]["transpositions"])
        self.assertTrue(donnees["import"]["sur"])
        # Les données passent en JSON dans la page (json_script) : sérialisables telles quelles.
        json.dumps(donnees)

    def test_import_en_erreur_avec_un_pdf_lisible_se_corrige_a_la_main(self):
        imp = self.import_a_verifier(etat=Import.Etat.ERREUR, proposition_={}, message="L'analyse a échoué (détail n° 1A2B).")
        reponse = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        self.assertTrue(reponse.context["editable"])
        self.assertContains(reponse, "détail n° 1A2B")
        proposee = reponse.context["donnees"]["proposition"]
        self.assertEqual([(segment["debut"], segment["fin"]) for segment in proposee["segments"]], [(0, 1)])

    def test_etats_non_modifiables(self):
        en_analyse = Import.objects.create(source=Import.Source.WEB, nom_origine="Valse.pdf", etat=Import.Etat.ANALYSE, nb_pages=4)
        reponse = self.client.get(reverse("importation:verifier", args=[en_analyse.uuid]))
        self.assertFalse(reponse.context["editable"])
        self.assertContains(reponse, 'http-equiv="refresh"')

        ecarte = self.import_a_verifier(etat=Import.Etat.ECARTE)
        reponse = self.client.get(reverse("importation:verifier", args=[ecarte.uuid]))
        self.assertContains(reponse, "Cet import est écarté")
        self.assertContains(reponse, "Reprendre cet import")

        oeuvre = creer_oeuvre("Marche des Volontaires")
        valide = self.import_a_verifier(etat=Import.Etat.VALIDE, oeuvres=[str(oeuvre.uuid)])
        reponse = self.client.get(reverse("importation:verifier", args=[valide.uuid]))
        self.assertContains(reponse, "Cet import est validé")
        self.assertContains(reponse, reverse("web:oeuvre", args=[oeuvre.uuid]))

        en_validation = self.import_a_verifier()
        services.demander_validation(en_validation, None, par=self.compte, via="web")
        reponse = self.client.get(reverse("importation:verifier", args=[en_validation.uuid]))
        self.assertFalse(reponse.context["editable"])
        self.assertContains(reponse, "Rangement en cours")

    def test_import_inconnu(self):
        self.assertEqual(self.client.get(reverse("importation:verifier", args=["7c4b8f8e-0000-4000-8000-000000000000"])).status_code, 404)

    def test_images_des_pages(self):
        imp = self.import_a_verifier()
        reponse = self.client.get(reverse("importation:page", args=[imp.uuid, 1]), {"largeur": 400})
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Type"], "image/jpeg")
        self.assertIn("private", reponse["Cache-Control"])
        self.assertTrue(b"".join(reponse.streaming_content).startswith(b"\xff\xd8"))
        bande = self.client.get(reverse("importation:page", args=[imp.uuid, 0]), {"largeur": 800, "bande": "entete"})
        self.assertEqual(bande.status_code, 200)
        self.assertEqual(self.client.get(reverse("importation:page", args=[imp.uuid, 0]), {"largeur": 123}).status_code, 400)
        self.assertEqual(self.client.get(reverse("importation:page", args=[imp.uuid, 0]), {"bande": "pied"}).status_code, 400)
        self.assertEqual(self.client.get(reverse("importation:page", args=[imp.uuid, 9])).status_code, 404)
        sans_pdf = Import.objects.create(source=Import.Source.WEB, nom_origine="x.pdf", etat=Import.Etat.RECU)
        self.assertEqual(self.client.get(reverse("importation:page", args=[sans_pdf.uuid, 0])).status_code, 404)

    def test_pdf_de_l_import(self):
        contenu = pdf_partie(1, graine=3)
        imp = self.import_a_verifier(contenu, nom="Marche.pdf")
        reponse = self.client.get(reverse("importation:pdf", args=[imp.uuid]))
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertIn("inline", reponse["Content-Disposition"])
        self.assertEqual(b"".join(reponse.streaming_content), contenu)

    def test_enregistrer_la_proposition_corrigee(self):
        imp = self.import_a_verifier()
        corrigee = proposition(segments=[segment_propose(0, 0, instrument="Trompette", transposition="sib"), segment_propose(1, 1, pupitre="2")])
        reponse = self.poster_json("importation:enregistrer", {"proposition": corrigee}, imp.uuid)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(len(reponse.json()["proposition"]["segments"]), 2)
        imp.refresh_from_db()
        self.assertEqual(imp.proposition["segments"][0]["instrument"], "Trompette")

    def test_enregistrer_refuse_une_proposition_impossible(self):
        imp = self.import_a_verifier()
        hors_pages = proposition(segments=[segment_propose(0, 5)])
        reponse = self.poster_json("importation:enregistrer", {"proposition": hors_pages}, imp.uuid)
        self.assertEqual(reponse.status_code, 422)
        self.assertTrue(reponse.json()["message"])
        illisible = self.client.post(reverse("importation:enregistrer", args=[imp.uuid]), data="{pas du json", content_type="application/json", **JSON)
        self.assertEqual(illisible.status_code, 422)
        self.assertIn("rechargez la page", illisible.json()["message"])

    def test_valider_passe_au_suivant(self):
        premier = self.import_a_verifier(nom="Marche.pdf")
        second = self.import_a_verifier(pdf_partie(1, graine=5), nom="Valse.pdf")
        reponse = self.poster_json("importation:valider", {"proposition": premier.proposition}, premier.uuid)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.json(), {"suivant": reverse("importation:verifier", args=[second.uuid]), "a_suivre": True})
        tache = Tache.objects.get(type="valider_import")
        self.assertEqual(tache.parametres, {"import": str(premier.uuid), "par": self.compte.pk, "via": "web"})
        # Le second n'a plus de suivant : retour à la liste.
        fin = self.poster_json("importation:valider", {}, second.uuid)
        self.assertEqual(fin.json(), {"suivant": reverse("importation:liste"), "a_suivre": False})
        self.assertEqual(Tache.objects.filter(type="valider_import").count(), 2)

    def test_valider_sans_javascript(self):
        imp = self.import_a_verifier()
        reponse = self.client.post(reverse("importation:valider", args=[imp.uuid]))
        self.assertRedirects(reponse, reverse("importation:liste"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reponse["Location"]), "est validé")

    def test_valider_refuse_si_tout_est_ecarte(self):
        imp = self.import_a_verifier()
        tout_ecarte = proposition(segments=[segment_propose(0, 1, ecarte=True)])
        reponse = self.poster_json("importation:valider", {"proposition": tout_ecarte}, imp.uuid)
        self.assertEqual(reponse.status_code, 422)
        self.assertIn("Écartez plutôt l'import entier", reponse.json()["message"])
        self.assertFalse(Tache.objects.filter(type="valider_import").exists())

    def test_ecarter_puis_reprendre(self):
        imp = self.import_a_verifier()
        reponse = self.client.post(reverse("importation:ecarter", args=[imp.uuid]), {"suivant": "non"})
        self.assertRedirects(reponse, reverse("importation:liste"), fetch_redirect_response=False)
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.ECARTE)
        self.assertTrue(Historique.objects.filter(action="ecarter_import", objet_uuid=imp.uuid, utilisateur=self.compte).exists())
        self.assertTrue(fichiers.chemin_absolu(imp.originaux[0]["chemin"]).exists(), "L'original reste.")

        reponse = self.client.post(reverse("importation:reprendre", args=[imp.uuid]))
        self.assertRedirects(reponse, reverse("importation:verifier", args=[imp.uuid]), fetch_redirect_response=False)
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)

    def test_ecarter_en_json_donne_le_suivant(self):
        premier = self.import_a_verifier(nom="Marche.pdf")
        second = self.import_a_verifier(pdf_partie(1, graine=5), nom="Valse.pdf")
        reponse = self.poster_json("importation:ecarter", {}, premier.uuid)
        self.assertEqual(reponse.json(), {"suivant": reverse("importation:verifier", args=[second.uuid])})

    def test_reprendre_un_import_en_erreur_relance_l_analyse(self):
        imp = self.import_a_verifier(etat=Import.Etat.ERREUR, proposition_={})
        Import.objects.filter(pk=imp.pk).update(proposition=None)
        reponse = self.client.post(reverse("importation:reprendre", args=[imp.uuid]))
        self.assertRedirects(reponse, reverse("importation:liste"), fetch_redirect_response=False)
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        self.assertTrue(Tache.objects.filter(type="analyser_import", parametres__import=str(imp.uuid)).exists())

    def test_valider_les_imports_surs(self):
        sur = self.import_a_verifier(nom="Marche.pdf")
        douteux = self.import_a_verifier(
            pdf_partie(1, graine=5), nom="Valse.pdf", proposition_=proposition(segments=[segment_propose(0, 0, confiance=0.5)])
        )
        reponse = self.client.post(reverse("importation:valider_sures"))
        self.assertRedirects(reponse, reverse("importation:liste"), fetch_redirect_response=False)
        validees = {tache.parametres["import"] for tache in Tache.objects.filter(type="valider_import")}
        self.assertEqual(validees, {str(sur.uuid)})
        self.assertNotIn(str(douteux.uuid), validees)
        # Le seuil se règle : à 0,4, le second passe aussi.
        Reglage.ecrire(Reglage.SEUIL_VALIDATION_MASSE, 0.4)
        self.client.post(reverse("importation:valider_sures"))
        self.assertEqual(Tache.objects.filter(type="valider_import").count(), 2)

    def test_chercher_des_oeuvres(self):
        oeuvre = creer_oeuvre("Marche des Volontaires", compositeur="Louis Ganne")
        creer_oeuvre("Ave Maria")
        reponse = self.client.get(reverse("importation:chercher_oeuvres"), {"q": "marche volontaire"}, **JSON)
        trouvees = reponse.json()["oeuvres"]
        self.assertEqual(trouvees[0]["uuid"], str(oeuvre.uuid))
        self.assertNotIn("Ave Maria", [trouvee["titre"] for trouvee in trouvees])

    def test_parties_d_une_oeuvre(self):
        oeuvre = creer_oeuvre("Marche des Volontaires")
        partie = creer_partie(oeuvre, "Trompette", pupitre="1")
        reponse = self.client.get(reverse("importation:parties_oeuvre", args=[oeuvre.uuid]), **JSON)
        donnees = reponse.json()
        self.assertEqual(donnees["oeuvre"]["titre"], "Marche des Volontaires")
        self.assertEqual([p["uuid"] for p in donnees["parties"]], [str(partie.uuid)])
        self.assertEqual(donnees["parties"][0]["instrument"], "Trompette")


# ---------------------------------------------------------------------------
# Dossiers du NAS
# ---------------------------------------------------------------------------


class ExplorerTests(VuesDEssai, TestCase):
    @override_settings(PARTITIONS_PARTAGES=[])
    def test_sans_dossier_partage(self):
        reponse = self.client.get(reverse("importation:explorer"))
        self.assertContains(reponse, "Aucun dossier partagé n'est ouvert à Partitions")
        # Le .env est récrit par la tâche d'installation : c'est son option qu'il faut changer, pas le fichier.
        self.assertContains(reponse, "<code>--partages</code>")
        self.assertNotContains(reponse, "PARTITIONS_PARTAGES")

    def test_parcourir_et_importer(self):
        nas = self.dossier_temporaire / "nas"
        harmonie = nas / "volume1" / "musique" / "Harmonie"
        harmonie.mkdir(parents=True)
        (harmonie / "Marche.pdf").write_bytes(pdf_partie(1))
        with override_settings(
            PARTITIONS_RACINE_NAS=nas, PARTITIONS_PARTAGES=["/volume1/musique"], PARTITIONS_JETON_INTERNE="", MODE_DEVELOPPEMENT=True
        ):
            racine = self.client.get(reverse("importation:explorer"))
            self.assertContains(racine, "/volume1/musique")
            dedans = self.client.get(reverse("importation:explorer"), {"chemin": "/volume1/musique/Harmonie"})
            self.assertContains(dedans, "Marche.pdf")
            self.assertEqual([libelle for libelle, _chemin in dedans.context["fil"]], ["Dossiers partagés", "/volume1/musique", "Harmonie"])
            refus = self.client.get(reverse("importation:explorer"), {"chemin": "/volume1/prive"})
            self.assertContains(refus, "n&#x27;est pas dans les dossiers partagés")

            reponse = self.client.post(reverse("importation:explorer"), {"chemin": "/volume1/musique/Harmonie"})
            self.assertRedirects(reponse, reverse("importation:liste"), fetch_redirect_response=False)
            tache = Tache.objects.get(type="importer_dossier")
            self.assertEqual(tache.parametres["chemin"], "/volume1/musique/Harmonie")
            liste = self.client.get(reverse("importation:liste"))
            self.assertContains(liste, "La copie du dossier « /volume1/musique/Harmonie » a commencé")

            vide = self.client.post(reverse("importation:explorer"), {"chemin": "a/../b"})
            self.assertEqual(vide.status_code, 302)
            self.assertIn("chemin=a%2F..%2Fb", vide["Location"])


# ---------------------------------------------------------------------------
# Bout en bout : envoi -> worker -> vérification -> validation -> bibliothèque
# ---------------------------------------------------------------------------


class ParcoursCompletTests(VuesDEssai, TestCase):
    def executer(self, type_tache):
        """Ce que fait le worker : prend la tâche en attente et appelle son gestionnaire."""
        tache = Tache.objects.filter(type=type_tache, etat=Tache.Etat.ATTENTE).order_by("id").first()
        self.assertIsNotNone(tache, type_tache)
        gestionnaire = getattr(taches, type_tache)
        resultat = gestionnaire(tache)
        tache.etat = Tache.Etat.TERMINEE
        tache.resultat = resultat
        tache.save()
        return resultat

    def test_parcours_complet(self):
        contenu = pdf_partie(3)
        envoye = self.client.post(reverse("importation:deposer"), {"fichier": envoi("Marche.pdf", contenu)}, **JSON)
        uuid_import = envoye.json()["import"]["uuid"]

        self.executer("recevoir_arrivee")
        analyse = analyse_ecrite(3)
        rendue = {
            "oeuvres": [oeuvre_proposee()],
            "segments": [segment_propose(0, 1, instrument="Clarinette", confiance=0.7), segment_propose(2, 2, instrument="Trompette", confiance=0.6)],
        }
        with reconnaissance_simulee(analyse, rendue):
            self.executer("analyser_import")

        etat = self.client.get(reverse("importation:etats"), {"uuid": uuid_import}, **JSON).json()["imports"][0]
        self.assertEqual(etat["etat"], "a_verifier")
        page = self.client.get(reverse("importation:verifier", args=[uuid_import]))
        proposee = page.context["donnees"]["proposition"]
        self.assertEqual(len(proposee["segments"]), 2)

        # La personne corrige le pupitre de la trompette (enregistrement automatique), puis valide.
        proposee["segments"][1]["pupitre"] = "2"
        self.assertEqual(self.poster_json("importation:enregistrer", {"proposition": proposee}, uuid_import).status_code, 200)
        self.assertEqual(self.poster_json("importation:valider", {"proposition": proposee}, uuid_import).json()["a_suivre"], False)
        self.executer("valider_import")

        imp = Import.objects.get(uuid=uuid_import)
        self.assertEqual(imp.etat, Import.Etat.VALIDE)
        parties = Partie.objets_actifs.filter(fichier__import_origine=imp).select_related("instrument", "oeuvre")
        self.assertEqual(sorted((partie.instrument.nom, partie.pupitre) for partie in parties), [("Clarinette", "1"), ("Trompette", "2")])
        self.assertEqual({partie.oeuvre.titre for partie in parties}, {"Marche des Volontaires"})
        # Les PDF rangés sont lisibles sans l'appli (règle d'or n° 3), l'original intact (n° 1).
        for partie in parties:
            self.assertTrue(fichiers.chemin_absolu(partie.fichier.chemin).is_file())
            self.assertTrue(partie.fichier.chemin.startswith("Bibliothèque/Marche des Volontaires (Louis Ganne)/"))
        self.assertEqual(fichiers.chemin_absolu(imp.originaux[0]["chemin"]).read_bytes(), contenu)
        # La page de l'import le montre validé ; la liste le range dans les derniers imports.
        self.assertContains(self.client.get(reverse("importation:verifier", args=[uuid_import])), "Cet import est validé")
        self.assertContains(self.client.get(reverse("importation:liste")), "Derniers imports traités")

    def test_un_envoi_rejoue_par_la_tablette_ne_cree_pas_de_doublon(self):
        # Même contrat que l'API de la tablette : l'uuid fourni rend l'envoi idempotent.
        premier = services.recevoir(pdf_partie(1), "Marche.pdf", source=Import.Source.APPLI, utilisateur=self.compte, uuid="0b8a3c34-6f0e-4b8e-9b1a-2f4f9a8d1c11")
        second = services.recevoir(pdf_partie(1), "Marche.pdf", source=Import.Source.APPLI, utilisateur=self.compte, uuid="0b8a3c34-6f0e-4b8e-9b1a-2f4f9a8d1c11")
        self.assertEqual(premier.pk, second.pk)
        self.assertTrue(second.deja_recu)
        with mock.patch.object(services, "planifier") as planifier:
            services.recevoir(pdf_partie(1), "Marche.pdf", source=Import.Source.APPLI, utilisateur=self.compte, uuid=str(premier.uuid))
        planifier.assert_not_called()



# ---------------------------------------------------------------------------
# Droits (§4.7)
# ---------------------------------------------------------------------------


class ImportsDUnAutreTests(VuesDEssai, TestCase):
    """Un simple utilisateur traite ses imports, et ne remplace que ses partitions (bibliotheque.droits)."""

    def setUp(self):
        super().setUp()
        self.admin = self.compte
        self.compte = creer_compte(administrateur=False)
        self.client.force_login(self.compte)

    def test_celui_d_un_autre_ne_se_voit_pas(self):
        imp = self.import_a_verifier(utilisateur=self.admin)
        self.assertEqual(self.client.get(reverse("importation:verifier", args=[imp.uuid])).status_code, 404)
        for nom in ("enregistrer", "valider", "ecarter", "reprendre"):
            with self.subTest(nom=nom):
                self.assertEqual(self.poster_json(f"importation:{nom}", {"proposition": imp.proposition}, imp.uuid).status_code, 404)

    def test_celui_que_joue_une_setlist_ouverte_se_lit_sans_se_traiter(self):
        imp = self.import_a_verifier(utilisateur=self.admin)
        harmonie = creer_ensemble("Harmonie de démonstration")
        droits.ouvrir_formation(self.compte, harmonie)
        enregistrer_setlist(
            {"titre": "Concert", "ensemble": harmonie, "elements": [{"type": "fichier", "import": str(imp.uuid), "titre": "Reçue"}]},
            par=self.admin, via="web",
        )  # fmt: skip
        page = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        self.assertFalse(page.context["editable"])
        self.assertNotContains(page, reverse("importation:valider", args=[imp.uuid]))
        for nom in ("enregistrer", "valider", "ecarter", "reprendre"):
            with self.subTest(nom=nom):
                reponse = self.poster_json(f"importation:{nom}", {"proposition": imp.proposition}, imp.uuid)
                self.assertEqual(reponse.status_code, 403)
                self.assertIn("quelqu'un d'autre", reponse.json()["message"])
        # Ni un par un, ni « Valider les imports sûrs ».
        self.assertNotContains(self.client.get(reverse("importation:liste")), "Valider les imports sûrs")
        self.client.post(reverse("importation:valider_sures"))
        self.assertFalse(Tache.objects.filter(type="valider_import").exists())
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)

    def test_le_sien_se_valide_et_ce_qui_est_range_est_a_lui(self):
        imp = self.import_a_verifier(utilisateur=self.compte)
        self.assertTrue(self.client.get(reverse("importation:verifier", args=[imp.uuid])).context["editable"])
        self.assertEqual(self.poster_json("importation:valider", {"proposition": imp.proposition}, imp.uuid).status_code, 200)
        taches.valider_import(Tache.objects.get(type="valider_import"))
        partie = Partie.objects.get()
        self.assertEqual((partie.cree_par, partie.oeuvre.cree_par), (self.compte, self.compte))

    def test_remplacer_la_partition_d_un_autre(self):
        """La page range la sienne à côté ; une demande écrite à la main est refusée, et rien n'est rangé."""
        oeuvre = creer_oeuvre("Marche des Volontaires", cree_par=self.admin)
        ancienne = creer_partie(oeuvre, "Clarinette", cree_par=self.admin)
        harmonie = creer_ensemble("Harmonie de démonstration")
        ecritures.mettre_au_repertoire(harmonie, oeuvre, "actuel", par=self.admin)
        droits.ouvrir_formation(self.compte, harmonie)  # sinon il ne verrait pas ce morceau (§4.7)
        imp = self.import_a_verifier(utilisateur=self.compte)
        proposition = imp.proposition
        proposition["oeuvres"][0]["existante"] = str(oeuvre.uuid)
        proposition["segments"][0]["remplace"] = str(ancienne.uuid)
        imp.save()
        montree = self.client.get(reverse("importation:verifier", args=[imp.uuid])).context["donnees"]["proposition"]
        self.assertIsNone(montree["segments"][0]["remplace"])
        self.assertEqual(self.client.get(reverse("importation:parties_oeuvre", args=[oeuvre.uuid]), **JSON).json()["parties"], [])
        reponse = self.poster_json("importation:valider", {"proposition": proposition}, imp.uuid)
        self.assertEqual(reponse.status_code, 422)
        self.assertIn("seul l'administrateur peut la remplacer", reponse.json()["message"])
        ancienne.refresh_from_db()
        self.assertIsNone(ancienne.remplacee_par)
