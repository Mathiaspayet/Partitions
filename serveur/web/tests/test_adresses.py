"""
Adresses réservées (architecture §8.1) et pages du socle : chaque nom existe, commence par le bon
préfixe, s'ouvre une fois connecté et renvoie vers la connexion sinon.
"""
import re
import uuid
from pathlib import Path

from django.contrib.staticfiles import finders
from django.template import Context, Template
from django.test import TestCase, override_settings
from django.urls import resolve, reverse

from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie, creer_pupitre

U1 = uuid.UUID("11111111-1111-4111-8111-111111111111")
U2 = uuid.UUID("22222222-2222-4222-8222-222222222222")

# nom réservé -> (arguments, préfixe attendu)
NOMS_RESERVES = {
    "web:accueil": ((), "/"),
    "web:bibliotheque": ((), "/bibliotheque/"),
    "web:oeuvre": ((U1,), "/oeuvres/"),
    "web:partie_remplacer": ((U1,), "/parties/"),
    "web:ensembles": ((), "/formations/"),
    "web:ensemble": ((U1,), "/formations/"),
    "web:setlists": ((), "/setlists/"),
    "web:setlist": ((U1,), "/setlists/"),
    "web:livret": ((U1, U2), "/setlists/"),
    "web:livret_oeuvre": ((U1, U2), "/oeuvres/"),
    "web:exporter_annote": ((U1,), "/parties/"),
    "web:feuille_setlist": ((U1,), "/setlists/"),
    "web:manquants": ((), "/"),
    "web:reglages": ((), "/reglages/"),
    "web:corbeille": ((), "/corbeille/"),
    "web:historique": ((), "/historique/"),
    "web:aide": ((), "/aide/"),
    "web:aide_sujet": (("importer",), "/aide/"),
    "comptes:connexion": ((), "/comptes/"),
    "comptes:deconnexion": ((), "/comptes/"),
    "comptes:premiere_connexion": ((), "/comptes/"),
    "comptes:comptes": ((), "/comptes/"),
    "importation:liste": ((), "/import/"),
    "importation:verifier": ((U1,), "/import/"),
    "importation:deposer": ((), "/import/"),
    "importation:explorer": ((), "/import/"),
    "synchro:tablettes": ((), "/tablettes/"),
    "synchro:ajouter_tablette": ((), "/tablettes/"),
    "synchro:revoquer": ((U1,), "/tablettes/"),
    "synchro:installer_appli": ((), "/tablettes/"),
    "lecteur:partie": ((U1,), "/lecteur/"),
    "lecteur:setlist": ((U1,), "/lecteur/"),
    "connecteur:connexions": ((), "/oauth/"),
    "exploitation:etat": ((), "/etat/"),
    "exploitation:sante": ((), "/sante/"),
    "exploitation:sauvegardes": ((), "/etat/"),
}

# Pages ouvertes sans connexion (santé, connexion et comptes) : les autres renvoient vers la connexion.
PAGES_PUBLIQUES = {"exploitation:sante"} | {nom for nom in NOMS_RESERVES if nom.startswith("comptes:")}
# Pages réelles (les autres mènent à « Bientôt disponible » tant que leur module ne les a pas écrites).
PAGES_REELLES = PAGES_PUBLIQUES | {nom for nom in NOMS_RESERVES if nom.startswith("web:")}


def est_provisoire(nom, arguments):
    """Vrai tant que le module propriétaire n'a pas remplacé la page provisoire par sa propre vue."""
    from web.vues_socle import bientot

    return resolve(reverse(nom, args=arguments)).func is bientot


PREFIXES_DES_AUTRES = ("/comptes/", "/import/", "/tablettes/", "/api/", "/lecteur/", "/fichiers/", "/etat/", "/sante/", "/oauth/")


class NomsReservesTests(TestCase):
    def test_chaque_nom_reserve_existe_avec_son_prefixe(self):
        for nom, (arguments, prefixe) in NOMS_RESERVES.items():
            with self.subTest(nom=nom):
                adresse = reverse(nom, args=arguments)
                self.assertTrue(adresse.startswith(prefixe), adresse)
                if nom.startswith("web:"):
                    self.assertFalse(adresse.startswith(PREFIXES_DES_AUTRES), adresse)

    def test_espaces_reserves_aux_modules(self):
        """api (API des tablettes) et fichiers (PDF du lecteur) existent, vides pour l'instant."""
        from django.urls import get_resolver

        espaces = get_resolver().namespace_dict
        self.assertIn("api", espaces)
        self.assertIn("fichiers", espaces)
        self.assertTrue(espaces["api"][0].startswith("api/v1/"))
        self.assertEqual(espaces["fichiers"][0], "fichiers/")

    def test_pages_provisoires_connecte(self):
        self.client.force_login(creer_compte("camille"))
        for nom, (arguments, _prefixe) in NOMS_RESERVES.items():
            if nom in PAGES_REELLES or not est_provisoire(nom, arguments):
                continue  # page déjà remplacée par son module
            with self.subTest(nom=nom):
                page = self.client.get(reverse(nom, args=arguments))
                self.assertContains(page, "Bientôt disponible")
                self.assertContains(page, nom)

    def test_sans_connexion_tout_mene_a_la_connexion(self):
        creer_compte("camille")
        connexion = reverse("comptes:connexion")
        for nom, (arguments, _prefixe) in NOMS_RESERVES.items():
            if nom in PAGES_PUBLIQUES:
                continue
            with self.subTest(nom=nom):
                adresse = reverse(nom, args=arguments)
                # Vu d'Internet (à travers le proxy inversé) : la page d'installation de l'appli, ouverte
                # sans compte depuis la maison seulement (§8.1), demande elle aussi la connexion.
                reponse = self.client.get(adresse, HTTP_X_FORWARDED_FOR="203.0.113.7")
                self.assertRedirects(reponse, f"{connexion}?next={adresse}")


class PagesDuSocleTests(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.client.force_login(self.camille)

    def test_version_datee_en_bas_des_pages(self):
        # L'heure est celle de Paris, quel que soit le fuseau du commit ; une date illisible ne casse aucune page.
        for date, attendu in (
            ("2026-12-23T07:15:42Z", "version 23/12/2026 à 08:15 · a47deb2<"),
            ("2026-07-01T23:05:00+02:00", "version 01/07/2026 à 23:05 · a47deb2<"),
            ("", "version a47deb2<"),
            ("hier", "version a47deb2<"),
        ):
            with self.subTest(date=date), override_settings(BUILD_VERSION="a47deb2" + "0" * 33, BUILD_DATE=date):
                self.assertContains(self.client.get(reverse("web:accueil")), attendu)

    def test_sante_sans_connexion(self):
        self.client.logout()
        reponse = self.client.get(reverse("exploitation:sante"))
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.json()["base"], "ok")
        self.assertIn("version", reponse.json())
        self.assertIn("no-cache", reponse.headers["Cache-Control"])

    def test_accueil_pour_bien_demarrer(self):
        page = self.client.get(reverse("web:accueil"))
        self.assertContains(page, "Pour bien démarrer")
        self.assertContains(page, "Ajouter le second compte")
        self.assertContains(page, reverse("importation:deposer"))
        self.assertContains(page, "Ajouter le dossier à Hyper Backup")
        self.assertEqual(page.context["etapes_restantes"], 5)
        sacha = creer_compte("sacha")
        creer_pupitre(creer_ensemble("Harmonie"), sacha, "Trompette")
        creer_partie(creer_oeuvre("Africa"), "Trompette")
        page = self.client.get(reverse("web:accueil"))
        self.assertEqual(page.context["etapes_restantes"], 2)  # tablette et Hyper Backup
        self.assertContains(page, "Africa")
        # « C'est fait » coche l'étape Hyper Backup (rien ne permet de le vérifier depuis l'appli).
        self.client.post(reverse("web:accueil"), {"action": "hyper_backup"})
        self.assertEqual(self.client.get(reverse("web:accueil")).context["etapes_restantes"], 1)

    def test_gabarit_de_base(self):
        page = self.client.get(reverse("web:accueil"))
        contenu = page.content.decode()
        self.assertIn('name="csrf-token"', contenu)
        self.assertIn("X-CSRFToken", contenu)
        self.assertIn('id="i-bibliotheque"', contenu)  # sprite des icônes
        self.assertIn("vendor/htmx/htmx.min.js", contenu)
        self.assertIn("web/partitions.js", contenu)
        self.assertIn('id="dialogue-confirmation"', contenu)
        self.assertIn(reverse("comptes:deconnexion"), contenu)
        for rubrique in ("Bibliothèque", "Import", "Formations", "Setlists", "Tablettes", "Réglages"):
            self.assertIn(rubrique, contenu)
        self.assertIn(reverse("web:aide_sujet", args=["demarrer"]), contenu)  # « ? » vers le sujet de la page

    def test_rubrique_du_menu_mise_en_valeur(self):
        contenu = self.client.get(reverse("importation:liste")).content.decode()
        self.assertEqual(contenu.count('aria-current="page"'), 2)  # menu large et menu mobile
        self.assertRegex(contenu, r'<a href="/import/" aria-current="page"')

    def test_la_deconnexion_est_un_formulaire(self):
        contenu = self.client.get(reverse("web:accueil")).content.decode()
        formulaire = re.search(r'<form[^>]*action="%s"[^>]*>' % re.escape(reverse("comptes:deconnexion")), contenu)
        self.assertIsNotNone(formulaire)
        self.assertIn('method="post"', formulaire.group(0))

    def test_page_des_styles(self):
        page = self.client.get(reverse("web:styles"))
        self.assertEqual(page.status_code, 200)
        contenu = page.content.decode()
        for icone in page.context["icones"]:
            self.assertIn(f'href="#i-{icone}"', contenu)
        self.assertGreaterEqual(len(page.context["icones"]), 40)
        ids = re.findall(r'\sid="([^"]+)"', contenu)
        doublons = {element for element in ids if ids.count(element) > 1}
        self.assertEqual(doublons, set(), "chaque id est unique dans la page")

    def test_pages_des_comptes_connecte(self):
        for nom in ("comptes:comptes", "comptes:changer_mot_de_passe", "comptes:deconnexion"):
            with self.subTest(nom=nom):
                self.assertEqual(self.client.get(reverse(nom)).status_code, 200)


class FichiersStatiquesTests(TestCase):
    def test_fichiers_du_socle(self):
        for chemin in (
            "web/partitions.css",
            "web/partitions.js",
            "web/icone.svg",
            "web/vendor/htmx/htmx.min.js",
            "web/vendor/sortable/Sortable.min.js",
        ):
            with self.subTest(chemin=chemin):
                self.assertIsNotNone(finders.find(chemin))

    def test_versions_des_bibliotheques_vendues(self):
        htmx = Path(finders.find("web/vendor/htmx/htmx.min.js")).read_text(encoding="utf-8")
        self.assertIn("2.0.11", htmx)
        sortable = Path(finders.find("web/vendor/sortable/Sortable.min.js")).read_text(encoding="utf-8")
        self.assertIn("1.15.7", sortable)

    def test_le_css_a_les_deux_themes(self):
        css = Path(finders.find("web/partitions.css")).read_text(encoding="utf-8")
        self.assertIn("prefers-color-scheme: dark", css)
        self.assertIn("prefers-reduced-motion", css)


class EtiquettesTests(TestCase):
    def rendre(self, texte, **contexte):
        return Template(texte).render(Context(contexte))

    def test_icone(self):
        self.assertEqual(
            self.rendre('{% icone "corbeille" 16 %}'),
            '<svg class="icone " width="16" height="16" aria-hidden="true" focusable="false"><use href="#i-corbeille"></use></svg>',
        )
        self.assertIn('aria-label="Supprimer"', self.rendre('{% icone "corbeille" titre="Supprimer" %}'))

    def test_taille_lisible_et_duree(self):
        self.assertEqual(self.rendre("{{ v|taille_lisible }}", v=512), "512 octets")
        self.assertEqual(self.rendre("{{ v|taille_lisible }}", v=1536), "1,5 Ko")
        self.assertEqual(self.rendre("{{ v|taille_lisible }}", v=5 * 1024**3), "5,0 Go")
        self.assertEqual(self.rendre("{{ v|duree }}", v=215), "3 min 35")
        self.assertEqual(self.rendre("{{ v|duree }}", v=180), "3 min")
        self.assertEqual(self.rendre("{{ v|duree }}", v=3725), "1 h 02")
        self.assertEqual(self.rendre("{{ v|duree }}", v=42), "42 s")
        self.assertEqual(self.rendre("{{ v|duree }}", v=None), "")
