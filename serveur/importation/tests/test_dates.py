"""
La date d'une partition reçue, montrée pour choisir entre deux versions (importation/dates.py, architecture §4.1).
"""
import datetime as dt
import io
import os
import time

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bibliotheque import fichiers
from bibliotheque.models import Fichier
from bibliotheque.tests.outils import creer_compte, creer_fichier, creer_oeuvre, creer_partie

from importation import dates, depot, dossier, services
from importation.models import Import
from importation.tests.test_services_outils import ImportsDEssai, jpeg, oeuvre_proposee, pdf_partie, proposition, segment_propose

JSON = {"HTTP_ACCEPT": "application/json"}
MARS_2015 = dt.datetime(2015, 3, 12, 14, 30, tzinfo=dt.timezone.utc).timestamp()


def pdf_date(creation, graine=1):
    """Un PDF qui porte cette date de création (« D:AAAAMMJJ… »), ou aucune."""
    import pypdf

    ecrivain = pypdf.PdfWriter(clone_from=io.BytesIO(pdf_partie(1, graine=graine)))
    ecrivain.metadata = {"/CreationDate": creation} if creation else {}
    sortie = io.BytesIO()
    ecrivain.write(sortie)
    return sortie.getvalue()


class NoterTests(TestCase):
    def test_une_date_croyable_seulement(self):
        self.assertEqual(dates.noter(MARS_2015), {"date": "2015-03-12T14:30:00Z"})
        for absurde in (None, "", "hier", 0, 315532800, time.time() + 10 * 86400, float("inf"), float("nan")):
            self.assertEqual(dates.noter(absurde), {}, absurde)

    def test_date_annoncee_par_le_navigateur(self):
        self.assertEqual(dates.du_navigateur(str(int(MARS_2015 * 1000))), MARS_2015)
        for absurde in (None, "", "abc", "9" * 400):
            self.assertEqual(dates.noter(dates.du_navigateur(absurde)), {}, absurde)


class DateDUnImportTests(ImportsDEssai, TestCase):
    def test_le_fichier_puis_le_pdf_puis_la_reception(self):
        pdf_ancien = pdf_date("D:20110506120000+02'00'")
        imp = self.recevoir_et_ranger(pdf_ancien, "a.pdf", horodatage=MARS_2015)
        self.assertEqual(dates.de_l_import(imp).texte, "fichier du 12 mars 2015, PDF créé le 6 mai 2011")
        # Daté du jour de sa réception (téléchargé à l'instant) : cela ne dit rien, seule la date du PDF compte.
        for horodatage in (None, time.time()):
            imp = self.recevoir_et_ranger(pdf_ancien, "a.pdf", horodatage=horodatage)
            self.assertEqual(dates.de_l_import(imp).texte, "PDF créé le 6 mai 2011")
        imp = self.recevoir_et_ranger(pdf_date(None), "b.pdf")
        date = dates.de_l_import(imp)
        self.assertEqual((date.recu, date.fichier, date.pdf, date.connue), (timezone.localdate(), None, None, False))
        self.assertRegex(date.pour_page()["texte"], r"^reçu le \d")

    def test_telecharge_la_veille(self):
        """La date du téléchargement ne cache pas celle du PDF : la page compare les PDF entre eux."""
        veille = time.time() - 86400
        imp = self.recevoir_et_ranger(pdf_date("D:20110506"), "a.pdf", horodatage=veille)
        page = dates.de_l_import(imp).pour_page()
        self.assertEqual(page["pdf"], "2011-05-06")
        self.assertEqual(page["fichier"], timezone.localtime(dt.datetime.fromtimestamp(veille, dt.timezone.utc)).date().isoformat())

    def test_pdf_a_la_date_absurde_ou_disparu(self):
        for numero, ecrite in enumerate(("D:19700101", "D:20159999", "D:20990101", "hier")):
            imp = self.recevoir_et_ranger(pdf_date(ecrite, graine=numero), "a.pdf")
            self.assertFalse(dates.de_l_import(imp).connue, ecrite)
        imp.originaux = [{"chemin": "Originaux/2026-01/absent.pdf", "sha256": "0" * 64, "taille": 1}]
        self.assertFalse(dates.de_l_import(imp).connue)

    def test_import_ancien_sans_date_notee(self):
        imp = self.import_a_verifier(pdf_date("D:20110506"))
        self.assertNotIn("date", imp.originaux[0])
        self.assertEqual(dates.de_l_import(imp).texte, "PDF créé le 6 mai 2011")

    def test_plusieurs_photos_la_plus_recente(self):
        groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=None)
        for rang in range(2):
            services.recevoir(jpeg(couleur=(rang * 90, 0, 0)), f"page{rang}.jpg", source=Import.Source.WEB, utilisateur=None,
                              groupe=str(groupe.uuid), horodatage=MARS_2015 + rang * 86400)
        services.traiter_arrivee(groupe)
        groupe.refresh_from_db()
        self.assertEqual(len(groupe.originaux), 2)
        self.assertEqual(dates.de_l_import(groupe).texte, "fichier du 13 mars 2015")

    def test_fichiers_de_la_bibliotheque(self):
        imp = self.recevoir_et_ranger(pdf_partie(1), "a.pdf", horodatage=MARS_2015)
        connu, sans_import = creer_fichier(), creer_fichier()
        Fichier.objects.filter(pk=connu.pk).update(import_origine=imp)
        connu.refresh_from_db()
        with self.assertNumQueries(1):
            recus = dates.des_fichiers([connu, sans_import])
        self.assertEqual(recus[connu.pk].texte, "fichier du 12 mars 2015, PDF créé le 1 janvier 2000")
        self.assertFalse(recus[sans_import.pk].connue)


class ReceptionTests(ImportsDEssai, TestCase):
    """Les chemins par lesquels un fichier arrive avec sa date."""

    def test_depose_dans_a_importer(self):
        chemin = self.bibliotheque / fichiers.DOSSIER_A_IMPORTER / "Marche.pdf"
        chemin.parent.mkdir(parents=True)
        chemin.write_bytes(pdf_partie(1))
        os.utime(chemin, (MARS_2015, MARS_2015))
        surveillance = depot.Surveillance()
        surveillance.passage(time.time())
        (imp,) = surveillance.passage(time.time())
        self.assertEqual(imp.originaux[0]["date"], "2015-03-12T14:30:00Z")

    def test_dossier_du_nas(self):
        source = self.dossier_temporaire / "Marche.pdf"
        source.write_bytes(pdf_partie(1))
        os.utime(source, (MARS_2015, MARS_2015))
        dossier._importer_fichier(source, "Marche.pdf", fichiers.sha256_fichier(source), "/volume1/musique", None)
        self.assertEqual(Import.objects.get().originaux[0]["date"], "2015-03-12T14:30:00Z")

    def test_envoi_par_le_site(self):
        self.client.force_login(creer_compte("camille"))
        for date, attendue in ((str(int(MARS_2015 * 1000)), "2015-03-12T14:30:00Z"), ("n'importe quoi", None)):
            fichier = SimpleUploadedFile("Marche.pdf", pdf_partie(1, graine=len(date)), content_type="application/pdf")
            reponse = self.client.post(reverse("importation:deposer"), {"fichier": fichier, "date": date}, **JSON)
            self.assertEqual(reponse.status_code, 201, reponse.content)
            imp = Import.objects.get(uuid=reponse.json()["import"]["uuid"])
            services.traiter_arrivee(imp)
            imp.refresh_from_db()
            if attendue:
                self.assertEqual(imp.originaux[0]["date"], attendue)
            else:
                self.assertNotIn("date", imp.originaux[0])


@override_settings(LANGUAGE_CODE="fr")
class VerificationTests(ImportsDEssai, TestCase):
    def test_les_deux_dates_sont_donnees_a_la_page(self):
        self.client.force_login(creer_compte("camille"))
        ancien = self.recevoir_et_ranger(pdf_partie(1), "a.pdf", horodatage=MARS_2015)
        oeuvre = creer_oeuvre("Marche des Volontaires")
        partie = creer_partie(oeuvre, "Clarinette")
        Fichier.objects.filter(pk=partie.fichier_id).update(import_origine=ancien)
        imp = self.import_a_verifier(
            pdf_date("D:20110506"),
            proposition_=proposition(
                oeuvres=[oeuvre_proposee("o1", existante=str(oeuvre.uuid))],
                segments=[segment_propose(0, 0, remplace=str(partie.uuid))],
            ),
        )
        page = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        self.assertEqual(page.context["donnees"]["import"]["date"], {"texte": "PDF créé le 6 mai 2011", "fichier": None, "pdf": "2011-05-06"})
        self.assertContains(page, "· PDF créé le 6 mai 2011</p>")
        reponse = self.client.get(reverse("importation:parties_oeuvre", args=[oeuvre.uuid]), **JSON).json()
        self.assertEqual(
            reponse["parties"][0]["date"],
            {"texte": "fichier du 12 mars 2015, PDF créé le 1 janvier 2000", "fichier": "2015-03-12", "pdf": "2000-01-01"},
        )
