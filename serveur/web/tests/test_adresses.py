"""
Adresses réservées (architecture §8.1) et pages du socle : chaque nom existe, commence par le bon
préfixe, s'ouvre une fois connecté et renvoie vers la connexion sinon.
"""
import re
import uuid
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.template import Context, Template
from django.test import TestCase, override_settings
from django.urls import resolve, reverse

from bibliotheque.tests.outils import creer_compte, creer_oeuvre, creer_partie
from web.tests.test_couleurs import contraste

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
    "web:ajouter_a_une_setlist": ((U1,), "/oeuvres/"),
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


def morceau(contenu, classe):
    """Le menu <nav class="…"> de la page."""
    debut = contenu.index(f'<nav class="{classe}"')
    return contenu[debut : contenu.index("</nav>", debut)]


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


def feuille_de_style(nom="web/partitions.css"):
    return Path(finders.find(nom)).read_text(encoding="utf-8")


def variables(nuit=False):
    """Les variables de couleur de la charte : {nom: "#rrggbb"}, telles que la nuit (nuit.css) les redéfinit."""
    couleurs = dict(re.findall(r"^  --([a-z0-9-]+): (#[0-9a-f]{6});", feuille_de_style(), re.M))
    if nuit:
        couleurs.update(re.findall(r"^  --([a-z0-9-]+): (#[0-9a-f]{6});", feuille_de_style("web/nuit.css"), re.M))
    return couleurs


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

    def test_accueil_sans_carte_de_demarrage(self):
        """Une bibliothèque vide propose d'importer ; l'accueil n'affiche plus de liste d'étapes à cocher."""
        page = self.client.get(reverse("web:accueil"))
        self.assertNotContains(page, "Pour bien démarrer")
        self.assertContains(page, "Votre bibliothèque est vide")
        self.assertContains(page, reverse("importation:deposer"))
        creer_partie(creer_oeuvre("Africa"), "Trompette")
        self.assertContains(self.client.get(reverse("web:accueil")), "Africa")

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
        """Une seule dans les onglets, une seule dans la barre du téléphone, où « Plus » mène à ce qu'elle ne montre pas."""
        for nom, onglet, barre in (
            ("importation:liste", "importation:liste", "web:plus"),
            ("web:setlists", "web:setlists", "web:setlists"),
            ("web:bibliotheque", "web:bibliotheque", "web:bibliotheque"),
            ("web:accueil", None, "web:accueil"),
            ("web:aide", None, "web:plus"),
        ):
            with self.subTest(nom=nom):
                contenu = self.client.get(reverse(nom)).content.decode()
                onglets, bas = morceau(contenu, "navigation-principale"), morceau(contenu, "barre-bas")
                self.assertEqual(re.findall(r'<a href="([^"]+)" aria-current="page"', bas), [reverse(barre)])
                self.assertEqual(re.findall(r'<a href="([^"]+)" aria-current="page"', onglets), [reverse(onglet)] if onglet else [])

    def test_ce_qu_un_ipad_debout_n_affiche_pas_est_dans_plus(self):
        """Tablettes et Réglages y laissent leur place à « Plus » : il porte alors la marque de la page en cours."""
        for nom in ("synchro:tablettes", "web:reglages"):
            onglets = morceau(self.client.get(reverse(nom)).content.decode(), "navigation-principale")
            for adresse, classe in ((nom, "nav-large"), ("web:plus", "nav-plus")):
                self.assertIn(f'<li class="{classe}"><a href="{reverse(adresse)}" aria-current="page"', onglets)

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
        # Toutes les couleurs de la feuille de style y sont, avec leur rôle ; rien n'y cite une variable disparue.
        definies = set(re.findall(r"^  --([a-z0-9-]+):", feuille_de_style(), re.M))
        self.assertLessEqual({"papier", "surface", "encre", "accent", "page-vignette", "voile"}, {nom for nom, _ in page.context["couleurs"]})
        self.assertTrue(all(role for _, role in page.context["couleurs"]))
        citees = set(re.findall(r"--([a-z][a-z0-9-]+)", re.sub(r'style="--f-clair[^"]*"', "", contenu)))
        self.assertLessEqual(citees, definies)

    def test_pages_des_comptes_connecte(self):
        for nom in ("comptes:comptes", "comptes:changer_mot_de_passe", "comptes:deconnexion"):
            with self.subTest(nom=nom):
                self.assertEqual(self.client.get(reverse(nom)).status_code, 200)


class FichiersStatiquesTests(TestCase):
    def test_fichiers_du_socle(self):
        for chemin in (
            "web/partitions.css",
            "web/nuit.css",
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

    def test_le_css_ne_choisit_pas_la_nuit_lui_meme(self):
        """Les couleurs de nuit sont dans nuit.css, branchée d'après le choix fait sur l'appareil (test_apparence)."""
        for nom in ("web/partitions.css", "web/nuit.css", "web/pages.css", "web/gestion.css", "web/formation.css", "lecteur/lecteur.css", "lecteur/nuit.css"):
            with self.subTest(feuille=nom):
                self.assertNotIn("prefers-color-scheme", feuille_de_style(nom))
        self.assertIn("prefers-reduced-motion", feuille_de_style())

    @override_settings(WHITENOISE_AUTOREFRESH=False)
    def test_police_du_site(self):
        """La police est servie par le NAS (jamais par un site tiers), avec sa licence, et demandée dès l'en-tête."""
        police = settings.STATIC_URL + "web/polices/instrument-sans.woff2"
        reponse = self.client.get(police)
        self.assertEqual((reponse.status_code, reponse["Content-Type"]), (200, "font/woff2"))
        self.assertIn("immutable", reponse["Cache-Control"])
        self.assertEqual(b"".join(reponse.streaming_content)[:4], b"wOF2")
        licence = Path(finders.find("web/polices/OFL.txt")).read_text(encoding="utf-8")
        self.assertIn("SIL OPEN FONT LICENSE", licence.upper())
        self.assertIn('url("polices/instrument-sans.woff2")', feuille_de_style())
        self.assertIn("font-display: swap", feuille_de_style())
        self.assertNotRegex(feuille_de_style(), r"url\([\"']?(https?:)?//")
        page = self.client.get(reverse("comptes:connexion"), follow=True)
        self.assertContains(page, f'<link rel="preload" href="{police}" as="font" type="font/woff2" crossorigin>', html=True)

    def test_barre_du_navigateur_et_manifeste_accordes(self):
        """La barre du navigateur prolonge la table : l'en-tête y est posé, sans fond à lui, et le téléphone n'en a pas."""
        page = self.client.get(reverse("comptes:connexion"), follow=True)
        self.assertContains(page, f'content="{variables()["papier"]}" media="(prefers-color-scheme: light)"')
        self.assertContains(page, f'content="{variables(nuit=True)["papier"]}" media="(prefers-color-scheme: dark)"')
        manifeste = self.client.get(reverse("web:manifeste")).json()
        self.assertEqual((manifeste["theme_color"], manifeste["background_color"]), (variables()["papier"], variables()["papier"]))

    def test_textes_lisibles_le_jour_et_la_nuit(self):
        """Contraste AA : 4,5 pour un texte, 3 pour une icône ou le bord d'un champ."""
        for nuit in (False, True):
            c = variables(nuit)
            textes = [(encre, fond) for encre in ("encre", "encre-2", "accent") for fond in ("papier", "surface", "surface-2")]
            textes += [("sur-accent", "accent-fond"), ("sur-accent", "accent-fond-survol"), ("sur-sigle", "sigle"), ("sur-danger", "danger-fond")]
            textes += [("partie-texte", "partie-fond"), ("accent", "accent-doux")]
            textes += [(etat, fond) for etat in ("danger", "succes", "attention") for fond in ("surface", f"{etat}-doux")]
            signes = [(signe, fond) for signe in ("encre-3", "trait-champ", "etoile") for fond in ("papier", "surface")]
            for seuil, paires in ((4.5, textes), (3, signes)):
                for devant, fond in paires:
                    with self.subTest(nuit=nuit, devant=devant, fond=fond):
                        self.assertGreaterEqual(contraste(c[devant], c[fond]), seuil)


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
