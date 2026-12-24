"""
Logique des pages : correspondances en masse (mêmes réponses que §7.2), tableau de bord, recherche,
« Il me manque », aide (Markdown sûr) et remplacement d'une partie par une nouvelle version.
"""
import datetime
import hashlib
import io
import shutil
from pathlib import Path

from django.conf import settings
from django.http import QueryDict
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from pypdf import PdfReader

from bibliotheque import correspondance, droits
from bibliotheque.models import ChoixPartie, Fichier, Partie, Repertoire, Tache
from bibliotheque.setlists import enregistrer_setlist
from bibliotheque.tests.outils import (
    DossiersTemporaires,
    creer_compte,
    creer_ensemble,
    creer_oeuvre,
    creer_partie,
    creer_pupitre,
)
from web import aide, ecritures, manquants, recherche, remplacements, tableau
from web.correspondances import TACET, Correspondances
from web.models import DemandeRemplacement

CONTRATS = Path(settings.PARTITIONS_CONTRATS)


class Donnees(TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha")
        self.harmonie = creer_ensemble("Harmonie")
        self.bigband = creer_ensemble("Big band")
        creer_pupitre(self.harmonie, self.camille, "Clarinette", transposition="sib", pupitre="1")
        creer_pupitre(self.bigband, self.camille, "Saxophone alto", transposition="mib")
        creer_pupitre(self.harmonie, self.sacha, "Trompette", transposition="sib", pupitre="2")
        self.africa = creer_oeuvre("Africa", compositeur="Toto")
        self.clarinette = creer_partie(self.africa, "Clarinette", transposition="sib", pupitre="1")
        self.saxo = creer_partie(self.africa, "Saxophone alto", transposition="mib")
        self.trompette1 = creer_partie(self.africa, "Trompette", transposition="sib", pupitre="1")
        self.libertango = creer_oeuvre("Libertango", genre="Tango")
        creer_partie(self.libertango, "Trompette", transposition="sib")


class CorrespondancesTests(Donnees):
    def test_memes_reponses_que_ma_partie(self):
        ecritures.choisir_partie(self.sacha, self.africa, self.bigband, None, par=self.sacha)
        ecritures.choisir_partie(self.camille, self.libertango, None, None, par=self.camille)
        lot = Correspondances()
        for compte in (self.camille, self.sacha):
            for oeuvre in (self.africa, self.libertango):
                for ensemble in (None, self.harmonie, self.bigband):
                    with self.subTest(compte=compte.username, oeuvre=oeuvre.titre, ensemble=ensemble):
                        attendu = correspondance.ma_partie(compte, oeuvre, ensemble)
                        trouve = lot.partie(compte, oeuvre, ensemble)
                        if attendu in (None, correspondance.TACET):
                            self.assertEqual(trouve == TACET, attendu == correspondance.TACET)
                            if attendu is None:
                                self.assertIsNone(trouve)
                        else:
                            self.assertEqual(trouve.pk, attendu.pk)

    def test_choix_suit_la_version_en_cours(self):
        nouvelle = creer_partie(self.africa, "Clarinette", transposition="sib", pupitre="1")
        self.clarinette.remplacee_par = nouvelle
        self.clarinette.save()
        choix = ecritures.choisir_partie(self.camille, self.africa, self.harmonie, self.clarinette, par=self.camille)
        self.assertEqual(choix.partie, nouvelle)
        self.assertEqual(Correspondances([self.africa]).partie(self.camille, self.africa, self.harmonie), nouvelle)
        self.assertEqual(ChoixPartie.objects.count(), 1)


class TableauTests(Donnees):
    def test_alerte_pendant_les_7_jours_qui_precedent(self):
        aujourd_hui = timezone.localdate()
        for jours, titre in ((2, "Concert proche"), (20, "Concert lointain")):
            enregistrer_setlist(
                {"titre": titre, "ensemble": self.harmonie, "date": aujourd_hui + datetime.timedelta(days=jours),
                 "elements": [{"type": "oeuvre", "oeuvre": str(self.libertango.uuid)}, {"type": "oeuvre", "oeuvre": str(self.africa.uuid)}]},
                par=self.camille, via="web",
            )
        alertes = tableau.alertes_setlists(aujourd_hui=aujourd_hui)
        textes = [a["texte"] for a in alertes]
        # Seule la setlist des 7 prochains jours alerte : Camille n'a pas Libertango, Sacha (trompette 2) pas Africa.
        self.assertEqual(len(alertes), 2, textes)
        self.assertTrue(all("Concert proche" in texte for texte in textes))
        self.assertIn("pas de partie pour camille sur 1 morceau", textes[0])
        self.assertEqual(tableau.jour_texte(aujourd_hui, aujourd_hui), "aujourd'hui")
        self.assertEqual(tableau.jour_texte(aujourd_hui + datetime.timedelta(days=1), aujourd_hui), "demain")

    def test_alertes_de_ceux_qui_jouent_et_que_l_on_voit(self):
        """Une dizaine de comptes : on n'est prévenu que pour les membres de la formation, et ceux de son cercle."""
        enregistrer_setlist(
            {"titre": "Concert proche", "ensemble": self.harmonie, "date": timezone.localdate() + datetime.timedelta(days=2),
             "elements": [{"type": "oeuvre", "oeuvre": str(self.libertango.uuid)}, {"type": "oeuvre", "oeuvre": str(self.africa.uuid)}]},
            par=self.camille, via="web",
        )  # fmt: skip
        noa, lou = (creer_compte(nom, administrateur=False) for nom in ("noa", "lou"))
        creer_pupitre(self.harmonie, noa, "Tuba")
        for compte in (noa, lou):
            droits.ouvrir_formation(compte, self.harmonie)

        def alertes(pour):
            return [alerte["compte"].username for alerte in tableau.alertes_setlists(pour=pour)]

        self.assertCountEqual(alertes(self.camille), ["camille", "sacha", "noa"])  # Lou n'y joue pas : jamais citée
        self.assertEqual(alertes(noa), ["noa"])
        self.assertEqual(alertes(lou), [])
        droits.fermer_formation(noa, self.harmonie)
        self.assertEqual(alertes(noa), [])


class RechercheTests(Donnees):
    def test_texte_sans_accents_et_filtres(self):
        resultats = recherche.chercher(recherche.Criteres(texte="toto afri"), self.camille)
        self.assertEqual([r.oeuvre for r in resultats], [self.africa])
        self.assertEqual(resultats[0].ma_partie, self.clarinette)
        self.assertEqual(resultats[0].nb_parties, 3)
        resultats = recherche.chercher(recherche.Criteres(genre="tango"), self.camille)
        self.assertEqual([r.oeuvre for r in resultats], [self.libertango])
        resultats = recherche.chercher(recherche.Criteres(mes_parties=True), self.camille)
        self.assertEqual([r.oeuvre for r in resultats], [self.africa])
        ecritures.changer_favori(self.camille, self.libertango, True, par=self.camille)
        resultats = recherche.chercher(recherche.Criteres(favoris=True), self.camille)
        self.assertEqual([r.oeuvre for r in resultats], [self.libertango])

    def test_formation_et_statut(self):
        ecritures.mettre_au_repertoire(self.harmonie, self.libertango, "a_travailler", par=self.camille)
        criteres = recherche.Criteres.depuis({"formation": str(self.harmonie.uuid), "statut": "a_travailler"})
        self.assertEqual([r.oeuvre for r in recherche.chercher(criteres, self.camille)], [self.libertango])

    def test_apostrophes(self):
        """« l'homme », « homme », « lhomme », « jveux » : l'apostrophe, droite ou courbe, ne gêne jamais."""
        homme = creer_oeuvre("L'homme à la valise")
        silence = creer_oeuvre("J’veux du silence")
        for texte, attendues in (
            ("l'homme", [homme]), ("l’homme", [homme]), ("homme", [homme]), ("lhomme valise", [homme]),
            ("jveux", [silence]), ("j'veux", [silence]), ("veux silence", [silence]), ("jhomme", []),
        ):  # fmt: skip
            with self.subTest(texte=texte):
                trouvees = recherche.chercher(recherche.Criteres(texte=texte), self.camille)
                self.assertEqual([r.oeuvre for r in trouvees], attendues)

    def test_article_allege(self):
        for titre, attendu in (
            ("La balançoire", ("La ", "balançoire")),
            ("L'homme à la valise", ("L'", "homme à la valise")),
            ("L’Escapade", ("L’", "Escapade")),
            ("The Last Countdown", ("The ", "Last Countdown")),
            ("J’veux du silence", ("", "J’veux du silence")),
            ("Laura", ("", "Laura")),
            ("La", ("", "La")),
            ("", ("", "")),
        ):
            with self.subTest(titre=titre):
                self.assertEqual(recherche.separer_article(titre), attendu)
                self.assertEqual("".join(recherche.separer_article(titre)), titre)  # rien ne se perd à l'affichage

    def test_libelle_court(self):
        """La transposition habituelle de l'instrument ne se redit pas ; une autre, si, et un libellé saisi reste tel quel."""

        def libelle(**champs):
            for champ, valeur in champs.items():
                setattr(self.clarinette, champ, valeur)
            return recherche.Resultat(self.africa, self.clarinette, self.clarinette, False, 3, False).libelle

        self.assertEqual(libelle(), "Clarinette 1")
        self.assertEqual(libelle(transposition="la"), "Clarinette en La 1")
        self.assertEqual(libelle(transposition="sib", libelle="Petite clarinette en Si♭"), "Petite clarinette en Si♭")

    def test_filtres_poses(self):
        def poses(adresse, compte=None):
            donnees = QueryDict(adresse)
            choix = recherche.choix_des_filtres(compte or self.camille)
            trouves = recherche.filtres_poses(recherche.Criteres.depuis(donnees), choix, donnees)
            return [(filtre["libelle"], filtre["parametres"]) for filtre in trouves]

        self.assertEqual(poses("q=afr&tri=duree"), [])  # le texte et le tri se voient déjà dans la bande
        self.assertEqual(poses("q=afr&genre=Tango&tri=titre&page=2&favoris="), [("Tango", "q=afr")])
        self.assertEqual(poses("statut=actuel"), [])  # sans formation, un statut ne filtre rien
        formation = f"formation={self.harmonie.uuid}"
        self.assertEqual(
            poses(f"{formation}&statut=a_travailler&favoris=1&mes_parties=1"),
            [
                ("Harmonie", "favoris=1&mes_parties=1"),
                ("À travailler", f"{formation}&favoris=1&mes_parties=1"),
                ("Où j'ai une partie", f"{formation}&statut=a_travailler&favoris=1"),
                ("Mes favoris", f"{formation}&statut=a_travailler&mes_parties=1"),
            ],
        )
        # Une formation que la personne ne voit pas n'est pas nommée (§4.7).
        self.assertEqual(poses(formation, creer_compte("noa", administrateur=False)), [("Formation inconnue", "")])
        self.assertEqual(poses("instrument=11111111-1111-4111-8111-111111111111"), [("Instrument inconnu", "")])


class ManquantsTests(Donnees):
    def test_repertoire_et_setlists_a_venir(self):
        ecritures.mettre_au_repertoire(self.harmonie, self.libertango, "actuel", par=self.camille)
        ecritures.mettre_au_repertoire(self.harmonie, self.africa, "actuel", par=self.camille)
        sans = creer_oeuvre("Sans parties")
        enregistrer_setlist(
            {"titre": "Bal", "ensemble": self.bigband, "date": timezone.localdate() + datetime.timedelta(days=3),
             "elements": [{"type": "oeuvre", "oeuvre": str(sans.uuid)}]},
            par=self.camille, via="web",
        )
        donnees = manquants.oeuvres_manquantes(self.camille)
        titres = [ligne["oeuvre"].titre for ligne in donnees["lignes"]]
        self.assertEqual(titres, ["Sans parties", "Libertango"])  # la setlist datée d'abord
        self.assertFalse(donnees["sans_pupitre"])

    def titres_manquants(self, compte):
        return [ligne["oeuvre"].titre for ligne in manquants.oeuvres_manquantes(compte)["lignes"]]

    def test_morceau_archive_pour_moi(self):
        """Archivé : plus à numériser pour cette personne, dans cette formation ; jamais ignoré avant un concert."""
        sacha = creer_compte()
        for compte in (self.camille, sacha):
            creer_pupitre(self.harmonie, compte, "Tuba")
        ecritures.mettre_au_repertoire(self.harmonie, self.libertango, "actuel", par=self.camille)
        ecritures.archiver_morceau(self.camille, self.harmonie, self.libertango, True, par=self.camille)
        self.assertEqual(self.titres_manquants(self.camille), [])
        self.assertEqual(self.titres_manquants(sacha), ["Libertango"])
        ecritures.archiver_morceau(self.camille, self.harmonie, self.libertango, False, par=self.camille)
        self.assertEqual(self.titres_manquants(self.camille), ["Libertango"])
        ecritures.archiver_morceau(self.camille, self.harmonie, self.libertango, True, par=self.camille)
        enregistrer_setlist(
            {"titre": "Bal", "ensemble": self.harmonie, "date": timezone.localdate() + datetime.timedelta(days=3),
             "elements": [{"type": "oeuvre", "oeuvre": str(self.libertango.uuid)}]},
            par=self.camille, via="web",
        )
        self.assertEqual(self.titres_manquants(self.camille), ["Libertango"])

    def test_sans_pupitre(self):
        self.assertTrue(manquants.oeuvres_manquantes(creer_compte())["sans_pupitre"])


class AideTests(SimpleTestCase):
    def test_les_18_sujets_existent(self):
        self.assertEqual(len(aide.SUJETS), 18)
        self.assertEqual(len({slug for slug, _titre in aide.SUJETS}), 18)
        for sujet in aide.sujets():
            with self.subTest(sujet=sujet["slug"]):
                self.assertTrue(sujet["existe"])
                page = aide.page(sujet["slug"])
                self.assertTrue(page["titre"])
                self.assertIn("<p>", page["html"])
        # Aucun fichier d'aide oublié dans la liste (il serait invisible sur le web).
        fichiers = {chemin.stem for chemin in aide.dossier().glob("*.md")}
        self.assertEqual(fichiers, {slug for slug, _titre in aide.SUJETS})

    def test_liens_entre_sujets_valides(self):
        """Chaque lien « autre-sujet.md » d'une page d'aide mène à un sujet qui existe."""
        import re

        slugs = {slug for slug, _titre in aide.SUJETS}
        for slug in slugs:
            texte = (aide.dossier() / f"{slug}.md").read_text(encoding="utf-8")
            for cible in re.findall(r"\]\(([^)\s]+)\)", texte):
                with self.subTest(sujet=slug, lien=cible):
                    self.assertTrue(cible.endswith(".md") and cible[:-3] in slugs, cible)

    @staticmethod
    def _texte(slug):
        return " ".join((aide.dossier() / f"{slug}.md").read_text(encoding="utf-8").split())

    def test_tablette_pleine(self):
        """CO-02 : quoi faire quand la place manque, avec les libellés de l'appli (Réglages, Tablette)."""
        self.assertIn(("tablette-pleine", "La tablette est pleine"), aide.SUJETS)
        texte = self._texte("tablette-pleine")
        for attendu in (
            "Place insuffisante",  # le message que la tablette affiche
            "**Libérer de la place**",
            "**Partitions gardées**",
            "**Mes parties**",
            "setlist à venir",
            "favori",
            "30 derniers jours",
            "annotations restent",
            "**Effacer la tablette**",
            "Ne désinstallez jamais",
        ):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, texte)
        # On y arrive depuis les pages où l'on cherche : réglages de la tablette et pannes.
        self.assertIn("(tablette-pleine.md)", self._texte("reglages-tablette"))
        self.assertIn("(tablette-pleine.md)", self._texte("probleme"))

    def test_lecture_sur_la_tablette(self):
        """CO-03 : l'écran de lecture de la tablette, menu par menu, avec les vrais libellés."""
        self.assertIn(("lecture", "Lire une partition sur la tablette"), aide.SUJETS)
        texte = self._texte("lecture")
        for attendu in (
            "**Page**",
            "**Tourner cette page d'un quart de tour**",
            "**Rogner cette page…**",
            "**Ordre de lecture…**",
            "1-3, 1-2, 4",
            "Déplacer la coupure de la demi-page",
            "**Aller à**",
            "**Parties**",
            "**Toutes les parties**",
            "**Filage**",
            "favoris",
        ):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, texte)
        # « Tourner la page » est le bouton du lecteur web : sur la tablette, il n'existe pas.
        self.assertNotIn("**Tourner la page**", self._texte("reglages-tablette"))
        self.assertIn("(lecture.md)", self._texte("reglages-tablette"))
        self.assertIn("(lecture.md)", self._texte("pedale"))

    def test_pedale_deconnectee_en_scene(self):
        """
        Pédale déconnectée en scène avec « En scène, pédale seulement » : le toucher reprend le relais tant
        que le voyant est allumé (architecture §12.6/§12.7, SCN-02). Une pédale connectée qui ne répond
        plus, elle, laisse le toucher inerte : il faut d'abord quitter la scène.
        """
        texte = self._texte("pedale")
        debut = texte.index("Pédale déconnectée")
        passage = texte[debut : debut + 600]
        self.assertIn("pédale seulement", passage)
        self.assertIn("le toucher reprend le relais", passage)
        self.assertNotIn("toucher l'écran ne tourne plus rien", passage)
        source = (aide.dossier() / "pedale.md").read_text(encoding="utf-8")
        self.assertIn("## La pédale ne tourne plus les pages", source)
        section = source[source.index("## La pédale ne tourne plus les pages") :]
        self.assertIn("**Quitter la scène**", section)
        self.assertIn("**Apprendre pas à pas**", texte)
        self.assertIn("**Essai**", texte)

    def test_markdown_sur(self):
        titre, html = aide.rendre(
            "# Titre\n\nTexte **gras** et *italique* avec `code` <script>alert(1)</script>.\n\n"
            "- un [lien](scene.md)\n- [externe](javascript:alert(1))\n- [site](https://example.org)\n\n"
            "1. premier\n2. second\n\n> Conseil\n\n## Sous-titre"
        )
        self.assertEqual(titre, "Titre")
        self.assertIn("<strong>gras</strong>", html)
        self.assertIn("<em>italique</em>", html)
        self.assertIn("<code>code</code>", html)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn('href="/aide/scene/"', html)
        self.assertNotIn("javascript:", html)
        self.assertIn('href="https://example.org" rel="noopener" target="_blank"', html)
        self.assertIn("<ol><li>premier</li><li>second</li></ol>", html)
        self.assertIn('class="alerte info"', html)
        self.assertIn("<h2>Sous-titre</h2>", html)

    def test_liste_numerotee_qui_reprend(self):
        _titre, html = aide.rendre("1. premier\n2. second\n\nUn paragraphe.\n\n3. troisième\n4. quatrième")
        self.assertIn("<ol><li>premier</li><li>second</li></ol>", html)
        self.assertIn('<ol start="3"><li>troisième</li><li>quatrième</li></ol>', html)

    def test_sujet_refuse(self):
        self.assertIsNone(aide.page("../settings"))
        self.assertIsNone(aide.page("inconnu"))


class GabaritsTests(SimpleTestCase):
    def test_un_commentaire_tient_sur_une_ligne(self):
        """Sur deux lignes, Django ne reconnaît pas {# … #} : il l'écrit dans la page."""
        gabarits = Path(settings.BASE_DIR).glob("*/templates/**/*.html")
        lignes = [(g.name, ligne) for g in gabarits for ligne in g.read_text(encoding="utf-8").splitlines()]
        self.assertGreater(len(lignes), 1000)
        self.assertEqual([ligne for ligne in lignes if ligne[1].count("{#") != ligne[1].count("#}")], [])


class RemplacementTests(DossiersTemporaires, TestCase):
    """« Remplacer le PDF » : le fichier passe par l'import (original gardé), puis devient la nouvelle version."""

    def setUp(self):
        super().setUp()
        from bibliotheque import fichiers

        fichiers.creer_arborescence()
        self.camille = creer_compte("camille")
        self.oeuvre = creer_oeuvre("Africa")
        contenu = (CONTRATS / "pdf" / "reperes.pdf").read_bytes()
        chemin = fichiers.ecrire_nouveau("Bibliothèque/Africa/Africa - Clarinette en Sib 1.pdf", contenu)
        fichier = Fichier.objects.create(
            sha256=hashlib.sha256(contenu).hexdigest(), chemin=chemin, taille=len(contenu), mtime=0.0,
            nb_pages=len(PdfReader(io.BytesIO(contenu)).pages),
        )
        self.partie = creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1", fichier=fichier, libelle="Ma clarinette")

    def executer_les_taches(self):
        from exploitation.execution import executer

        for _tour in range(8):
            attente = list(Tache.objects.filter(etat=Tache.Etat.ATTENTE).order_by("id"))
            if not attente:
                return
            for tache in attente:
                tache.etat = Tache.Etat.EN_COURS
                tache.save()
                with self.captureOnCommitCallbacks(execute=True):
                    executer(tache)

    def test_nouvelle_version_de_bout_en_bout(self):
        with open(CONTRATS / "pdf" / "partie-essai.pdf", "rb") as flux, self.captureOnCommitCallbacks(execute=True):
            demande = remplacements.demander(self.partie, flux, "clarinette corrigée.pdf", par=self.camille)
        self.assertEqual(demande.partie_uuid, self.partie.uuid)
        self.executer_les_taches()
        demande.refresh_from_db()
        self.assertEqual(demande.etat, DemandeRemplacement.Etat.TERMINEE, demande.message)
        self.partie.refresh_from_db()
        self.assertIsNotNone(self.partie.remplacee_par)
        self.assertFalse(self.partie.supprime)  # l'ancienne version reste, avec ses annotations
        nouvelle = self.partie.remplacee_par
        self.assertEqual(nouvelle.oeuvre, self.oeuvre)
        self.assertEqual(nouvelle.libelle, "Ma clarinette")
        originaux = list((self.bibliotheque / "Originaux").rglob("*.pdf"))
        self.assertEqual([p.name for p in originaux], ["clarinette corrigée.pdf"])
        self.assertEqual(list(remplacements.demandes_en_cours(self.oeuvre)), [])

    def test_partie_deja_remplacee(self):
        self.partie.remplacee_par = creer_partie(self.oeuvre, "Clarinette")
        self.partie.save()
        with self.assertRaises(remplacements.RemplacementRefuse):
            remplacements.demander(self.partie, io.BytesIO(b"%PDF"), "x.pdf", par=self.camille)
        self.assertEqual(Partie.objects.filter(oeuvre=self.oeuvre).count(), 2)
        shutil.rmtree(self.bibliotheque / "Originaux", ignore_errors=True)
