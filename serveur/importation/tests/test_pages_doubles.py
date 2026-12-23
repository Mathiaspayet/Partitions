"""Couper les pages doubles des parties déjà rangées (importation/pages_doubles.py, architecture §5.6.8)."""
import errno
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from bibliotheque import corbeille, fichiers, parties, transposition
from bibliotheque.models import Annotation, ChoixPartie, Fichier, Historique, Partie, Tache
from bibliotheque.tests.outils import creer_compte, creer_fichier, creer_partie
from exploitation import execution, rangement, verification
from importation import pages_doubles, services

from .outils_pages_doubles import numeros_montres, pdf_feuilles, scanner
from .test_services_outils import ImportsDEssai, analyse_ecrite, oeuvre_proposee, proposition, segment_propose

PETIT = (595, 420)  # carnet de défilé : un A5 en paysage, une seule page


class PagesDoublesTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.camille, self.sacha = creer_compte("camille"), creer_compte("sacha")
        # Hautbois : la feuille n'est pas reconnue double ; euphonium : la page 1 est à droite d'un blanc.
        self.flute = self.ranger("Flûte", [(1, 2), (3, 4)], doubles=[0, 1])
        self.oeuvre = self.flute.oeuvre
        self.hautbois = self.ranger("Hautbois", [(1, 2)], doubles=[])
        self.euphonium = self.ranger("Euphonium", [(None, 1), (2, 3)], doubles=[1])
        self.cor = self.ranger("Cor", [7], doubles=[])  # A4 en portrait
        self.carnet = self.ranger("Trompette", ["traverse"], doubles=[], taille=PETIT)

    def ranger(self, instrument, feuilles, *, doubles, oeuvre="Marche", rotations=None, taille=None, penchee=None):
        """Une partie rangée telle quelle, comme avant que l'appli sache couper."""
        options = {"taille": taille} if taille else {}
        contenu = pdf_feuilles(feuilles, **options)
        if penchee:
            contenu = scanner(contenu, penchee)
        analyse = analyse_ecrite(
            len(feuilles), {i: {"page_double": i in doubles, "rotation": (rotations or {}).get(i, 0)} for i in range(len(feuilles))}
        )
        existante = getattr(self, "oeuvre", None) if oeuvre == "Marche" else None
        imp = self.import_a_verifier(
            contenu, f"{instrument}.pdf", analyse=analyse,
            proposition_=proposition(
                oeuvres=[oeuvre_proposee(titre=oeuvre, existante=str(existante.uuid) if existante else None)],
                segments=[segment_propose(0, len(feuilles) - 1, instrument=instrument, transposition="", cle="", pupitre="", couper=False)],
            ),
        )  # fmt: skip
        services.valider(imp, None, par=self.camille, via="web")
        imp.refresh_from_db()
        return Partie.objects.select_related("fichier", "oeuvre").get(uuid=imp.parties[0])

    def annoter(self, compte, partie, page, x, y=0.5):
        annotation = Annotation(
            utilisateur=compte, partie=partie, page=page, type="trait",
            donnees={"points": [[x, y, 1.0], [x + 0.02, y, 1.0]], "couleur": "#000000", "epaisseur": 0.003, "opacite": 1.0},
        )  # fmt: skip
        annotation.save()
        return annotation

    def couper(self, choisies=None, **options):
        """Le clic, puis le worker. Renvoie la tâche finie."""
        tache = pages_doubles.demander(
            self.oeuvre, choisies or pages_doubles.a_couper(self.oeuvre), par=self.camille, via=options.get("via", "web")
        )
        return self.tourner(tache)

    def tourner(self, tache):
        with self.assertLogs("exploitation.execution"):
            execution.executer(tache)
        tache.refresh_from_db()
        return tache

    def montre(self, partie):
        return numeros_montres(fichiers.chemin_absolu(partie.fichier.chemin).read_bytes())

    def actuelle(self, partie):
        partie.refresh_from_db()
        return partie.remplacee_par or partie

    # -- lesquelles ? ------------------------------------------------------------------------------

    def test_les_parties_proposees(self):
        self.assertEqual(pages_doubles.a_couper(self.oeuvre), [self.flute, self.hautbois, self.euphonium])

    def test_une_oeuvre_sans_feuille_reconnue_n_est_ni_proposee_ni_ouverte(self):
        """Des parties en petit format paysage : aucun bouton, et aucun PDF lu pour le savoir."""
        seule = self.ranger("Trompette", ["traverse"], doubles=[], oeuvre="Défilé", taille=PETIT)
        with mock.patch.object(pages_doubles, "_tailles") as tailles, CaptureQueriesContext(connection) as requetes:
            self.assertEqual(pages_doubles.a_couper(seule.oeuvre), [])
        tailles.assert_not_called()
        self.assertLessEqual(len(requetes), 2)
        # Une partie sans import (déposée autrement) ne gêne pas.
        creer_partie(seule.oeuvre, "Basson", fichier=creer_fichier())
        self.assertEqual(pages_doubles.a_couper(seule.oeuvre), [])

    def test_demander_deux_fois(self):
        proposees = pages_doubles.a_couper(self.oeuvre)
        tache = pages_doubles.demander(self.oeuvre, proposees, par=self.camille, via="web")
        self.assertEqual(pages_doubles.demander(self.oeuvre, proposees, par=self.camille, via="web"), tache)
        self.assertEqual(pages_doubles.demander(self.oeuvre, [self.flute], par=self.camille, via="web"), tache)
        self.assertEqual(pages_doubles.en_cours(self.oeuvre), tache)
        self.assertNotEqual(pages_doubles.demander(self.oeuvre, [self.cor], par=self.camille, via="web"), tache)
        with self.assertRaises(pages_doubles.DecoupeImpossible):
            pages_doubles.demander(self.oeuvre, [], par=self.camille, via="web")

    # -- couper --------------------------------------------------------------------------------------

    def test_toute_l_oeuvre(self):
        avant = {p.pk: fichiers.chemin_absolu(p.fichier.chemin).read_bytes() for p in (self.flute, self.hautbois, self.euphonium)}
        choix = ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, partie=self.flute)
        choix.save()
        self.flute.ordre_lecture = [0, 1, 0]
        self.flute.save()
        self.annoter(self.camille, self.flute, 1, 0.7)
        self.annoter(self.sacha, self.flute, 0, 0.2)
        tache = self.couper()
        self.assertEqual(tache.etat, Tache.Etat.TERMINEE, tache.message)
        self.assertEqual(
            tache.message, "3 parties coupées en deux : 5 feuilles, 9 pages. Une moitié de feuille était blanche : elle n'a pas été "
            "gardée. 2 annotations recopiées sur les pages coupées."
        )
        flute = self.actuelle(self.flute)
        self.assertEqual(self.montre(flute), [[1], [2], [3], [4]])
        self.assertEqual(self.montre(self.actuelle(self.hautbois)), [[1], [2]])
        self.assertEqual(self.montre(self.actuelle(self.euphonium)), [[1], [2], [3]])
        self.assertEqual((self.actuelle(self.cor), self.actuelle(self.carnet)), (self.cor, self.carnet))
        self.assertEqual(flute.ordre_lecture, [0, 1, 2, 3, 0, 1])
        self.assertEqual(flute.fichier.import_origine, self.flute.fichier.import_origine)
        choix.refresh_from_db()
        self.assertEqual(choix.partie, flute)
        self.assertEqual(
            set(Annotation.objets_actifs.filter(partie=flute).values_list("utilisateur__username", "page")), {("camille", 3), ("sacha", 0)}
        )
        # Les feuilles entières sont intactes, dans « Anciennes versions » après le rangement.
        self.assertEqual(Tache.objects.filter(type="renommer_fichiers").count(), 1)
        rangement.ranger_fichiers()
        for partie in (self.flute, self.hautbois, self.euphonium):
            partie.fichier.refresh_from_db()
            self.assertIn("/Anciennes versions/", partie.fichier.chemin)
            self.assertEqual(fichiers.chemin_absolu(partie.fichier.chemin).read_bytes(), avant[partie.pk])
        flute.fichier.refresh_from_db()
        self.assertTrue(flute.fichier.chemin.endswith("/Marche - Flûte.pdf"), flute.fichier.chemin)
        # Plus rien à proposer, et la vérification de la bibliothèque n'a rien à redire.
        self.assertEqual(pages_doubles.a_couper(self.oeuvre), [])
        with self.assertNoLogs("partitions.verification", "WARNING"):
            verification.verifier_bibliotheque()
        self.assertFalse(Fichier.objects.exclude(etat=Fichier.Etat.OK).exists())

    def test_une_seule_partie(self):
        self.couper([self.hautbois])
        self.assertEqual(self.montre(self.actuelle(self.hautbois)), [[1], [2]])
        self.assertEqual(self.actuelle(self.flute), self.flute)

    def test_une_partie_que_rien_ne_reconnait_mais_demandee(self):
        """Claude (ou la validation d'un import) nomme la partie : toutes ses pages en paysage sont coupées."""
        seule = self.ranger("Basson", [(1, 2)], doubles=[], oeuvre="Valse")
        self.assertEqual(pages_doubles.a_couper(seule.oeuvre), [])
        self.tourner(pages_doubles.demander(seule.oeuvre, [seule], par=self.camille, via="claude"))
        self.assertEqual(self.montre(self.actuelle(seule)), [[1], [2]])

    def test_rien_a_couper(self):
        tache = self.couper([self.carnet])
        self.assertEqual(self.actuelle(self.carnet), self.carnet)
        self.assertIn("Aucune partie coupée. Trompette : laissée entière, aucune bande blanche", tache.message)

    def test_un_conducteur_a3_scanne_de_travers_reste_entier(self):
        """Du même format que les feuilles doubles, donc étudié ; ses portées traversent : pas une note coupée."""
        conducteur = self.ranger("Tuba", ["conducteur"], doubles=[], penchee=0.7)
        proposees = pages_doubles.a_couper(self.oeuvre)
        self.assertIn(conducteur, proposees)
        tache = self.couper(proposees)
        self.assertIn("3 parties coupées en deux : 5 feuilles, 9 pages", tache.message)
        self.assertIn("Tuba : laissée entière, aucune bande blanche n'y sépare deux pages (la musique traverse", tache.message)
        self.assertEqual(self.actuelle(conducteur), conducteur)

    def test_une_partie_nommee_d_un_autre_format(self):
        """Désignée avec une partie reconnue : chacune suit sa règle, et la raison donnée est la vraie."""
        tuba = self.ranger("Tuba", [(5, 6)], doubles=[], taille=(842, 595))
        demandees = [self.flute, tuba, self.cor, self.carnet]
        simple = pages_doubles.demander(self.oeuvre, demandees, par=self.camille, via="web")
        nommee = pages_doubles.demander(self.oeuvre, demandees, par=self.camille, via="claude", nommees=True)
        self.assertNotEqual(simple, nommee)
        self.assertEqual(pages_doubles.demander(self.oeuvre, demandees, par=self.camille, via="claude", nommees=True), nommee)
        self.tourner(simple)
        self.assertEqual(self.actuelle(tuba), tuba)
        self.assertIn("Tuba : laissée entière, ses feuilles n'ont pas le format des pages doubles de ce morceau", simple.message)
        self.assertIn("Cor : laissée entière, aucune de ses pages n'est en largeur", simple.message)
        self.tourner(nommee)
        self.assertEqual(self.montre(self.actuelle(tuba)), [[5], [6]])
        self.assertIn("1 partie coupée en deux : 1 feuille, 2 pages", nommee.message)
        self.assertIn("Trompette : laissée entière, aucune bande blanche", nommee.message)

    def test_relancee_rien_en_double(self):
        self.annoter(self.camille, self.flute, 0, 0.7)
        proposees = pages_doubles.a_couper(self.oeuvre)
        self.couper(proposees)
        parties_, fichiers_, annotations = Partie.objects.count(), Fichier.objects.count(), Annotation.objects.count()
        tache = self.couper(proposees)
        self.assertEqual(tache.message, "3 parties déjà coupées.")
        self.assertEqual((Partie.objects.count(), Fichier.objects.count(), Annotation.objects.count()), (parties_, fichiers_, annotations))

    def test_arret_apres_l_ecriture_du_pdf(self):
        """Coupure de courant entre le PDF et la base : le second essai retrouve le fichier du premier."""
        tache = pages_doubles.demander(self.oeuvre, [self.flute], par=self.camille, via="web")
        with mock.patch.object(parties, "remplacer_partie", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            pages_doubles.executer(tache)
        self.assertEqual(self.actuelle(self.flute), self.flute)
        self.tourner(tache)
        self.assertEqual(self.montre(self.actuelle(self.flute)), [[1], [2], [3], [4]])
        pdf = [c for c in fichiers.chemin_absolu("Bibliothèque").rglob("*.pdf") if "Flûte" in fichiers.nfc(c.name)]
        self.assertEqual(len(pdf), 2)

    def test_arret_au_milieu_des_annotations(self):
        """Le worker s'arrête quand un compte est fait et pas l'autre : il reprend ce qui manque."""
        self.annoter(self.camille, self.flute, 0, 0.2)
        self.annoter(self.sacha, self.flute, 0, 0.7)
        tache = pages_doubles.demander(self.oeuvre, pages_doubles.a_couper(self.oeuvre), par=self.camille, via="web")
        vraie, appels = parties.reprendre_annotations, []

        def reprendre(partie, **options):
            appels.append(partie)
            if len(appels) == 2:
                raise KeyboardInterrupt
            return vraie(partie, **options)

        with mock.patch.object(parties, "reprendre_annotations", side_effect=reprendre), self.assertRaises(KeyboardInterrupt):
            pages_doubles.executer(tache)
        self.tourner(tache)
        copies = Annotation.objets_actifs.filter(partie=self.actuelle(self.flute))
        self.assertEqual(sorted(copies.values_list("utilisateur__username", "page")), [("camille", 0), ("sacha", 1)])
        self.assertEqual(self.montre(self.actuelle(self.euphonium)), [[1], [2], [3]])

    def test_corbeille_ou_remplacement_entre_temps(self):
        tache = pages_doubles.demander(self.oeuvre, pages_doubles.a_couper(self.oeuvre), par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(self.flute, par=self.camille, via="web")
        autre = parties.remplacer_partie(self.hautbois, creer_fichier(), par=self.camille, via="web")
        self.tourner(tache)
        self.assertIn("1 partie coupée en deux", tache.message)
        self.assertIn("Flûte : laissée entière, à la corbeille", tache.message)
        self.flute.refresh_from_db()
        self.assertIsNone(self.flute.remplacee_par)
        self.assertEqual(self.actuelle(self.hautbois), autre)

    def test_corbeille_pendant_la_fabrication(self):
        vrai = services.verifier_rendu

        def jeter(contenu, description):
            corbeille.mettre_a_la_corbeille(Partie.objects.get(pk=self.flute.pk), par=self.camille, via="web")
            vrai(contenu, description)

        with mock.patch.object(services, "verifier_rendu", side_effect=jeter):
            tache = self.couper([self.flute])
        self.assertIn("a changé pendant la découpe", tache.message)
        self.flute.refresh_from_db()
        self.assertIsNone(self.flute.remplacee_par)

    def test_disque_plein(self):
        """La tâche échoue avec un message clair, rien n'est créé, et elle sera réessayée."""
        tache = pages_doubles.demander(self.oeuvre, [self.flute], par=self.camille, via="web")
        plein = OSError(errno.ENOSPC, "No space left on device")
        with mock.patch.object(services, "_ecrire_partie", side_effect=plein), self.assertLogs("exploitation.execution", "ERROR"):
            execution.executer(tache)
        self.assertEqual(tache.etat, Tache.Etat.ATTENTE)
        self.assertIn("Le disque du NAS est plein", tache.message)
        self.assertEqual(self.actuelle(self.flute), self.flute)

    def test_un_pdf_absent_n_arrete_pas_les_autres(self):
        proposees = pages_doubles.a_couper(self.oeuvre)
        fichiers.chemin_absolu(self.flute.fichier.chemin).unlink()
        tache = self.couper(proposees)
        self.assertIn("2 parties coupées en deux", tache.message)
        self.assertIn("Le PDF de « Flûte » est introuvable sur le NAS", tache.message)
        pages_doubles._tailles.cache_clear()
        self.assertEqual(pages_doubles.a_couper(self.oeuvre), [self.flute])  # encore à faire quand il reviendra

    def test_une_feuille_mise_a_l_envers_par_une_ancienne_analyse(self):
        """Rotation 180 écrite par l'analyse d'alors : relue. Choisie par quelqu'un : gardée."""
        timbales = self.ranger("Timbales", [(5, 6)], doubles=[0], rotations={0: 180})
        with mock.patch.object(services, "sens_relu", return_value=0) as relire:
            self.couper([timbales])
        relire.assert_called_once()
        coupee = self.actuelle(timbales)
        self.assertEqual((self.montre(coupee), coupee.pages[0]["rotation"]), ([[5], [6]], 0))
        self.flute.pages = [{**page, "rotation": 180} for page in self.flute.pages]
        self.flute.save()
        with mock.patch.object(services, "sens_relu") as relire:
            self.couper([self.flute])
        relire.assert_not_called()
        self.assertEqual(self.montre(self.actuelle(self.flute)), [[2], [1], [4], [3]])

    def test_moitie_blanche_annotee(self):
        self.annoter(self.camille, self.euphonium, 0, 0.2)
        self.couper([self.euphonium])
        coupee = self.actuelle(self.euphonium)
        self.assertEqual(self.montre(coupee), [[], [1], [2], [3]])
        self.assertEqual(Annotation.objets_actifs.get(partie=coupee).page, 0)

    def test_deux_parties_du_meme_pdf(self):
        """« Flûte 1 » et « Flûte 2 » partagent un fichier : les pages coupées aussi."""
        autre = creer_partie(self.oeuvre, "Flûte", fichier=self.flute.fichier, pupitre="2", pages=self.flute.pages)
        self.assertIn(autre, pages_doubles.a_couper(self.oeuvre))
        self.couper([self.flute, autre])
        self.assertEqual(self.actuelle(self.flute).fichier, self.actuelle(autre).fichier)

    # -- revenir -------------------------------------------------------------------------------------

    def test_revenir_a_la_feuille_entiere(self):
        self.annoter(self.camille, self.flute, 0, 0.2)
        choix = ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, partie=self.flute)
        choix.save()
        self.couper([self.flute])
        coupee = self.actuelle(self.flute)
        self.assertEqual(pages_doubles.feuille_entiere_de(coupee), self.flute)
        self.assertIsNone(pages_doubles.feuille_entiere_de(self.flute))
        self.assertEqual(pages_doubles.revenir(coupee, par=self.camille, via="web"), self.flute)
        self.flute.refresh_from_db()
        coupee.refresh_from_db()
        choix.refresh_from_db()
        self.assertEqual((self.flute.remplacee_par, choix.partie, coupee.supprime), (None, self.flute, True))
        self.assertEqual(Annotation.objets_actifs.filter(partie=self.flute).count(), 1)
        self.assertTrue(Historique.objects.filter(resume__startswith="Retour à la feuille entière").exists())
        with self.assertRaises(pages_doubles.DecoupeImpossible):
            pages_doubles.revenir(coupee, par=self.camille, via="web")
        # Et recouper marche, avec le même PDF, même une fois la corbeille vidée.
        self.assertIn(self.flute, pages_doubles.a_couper(self.oeuvre))
        with self.captureOnCommitCallbacks(execute=True):
            corbeille.vider_corbeille(par=self.camille)
        self.couper([self.flute])
        encore = self.actuelle(self.flute)
        self.assertEqual(self.montre(encore), [[1], [2], [3], [4]])
        self.assertEqual(encore.fichier.etat, Fichier.Etat.OK)
        self.assertEqual(Annotation.objets_actifs.filter(partie=encore).count(), 1)

    def test_pas_de_retour_pour_une_partie_coupee_des_l_import(self):
        creee = creer_partie(
            self.oeuvre, "Basson", fichier=creer_fichier(nb_pages=1),
            pages=[{**parties.page_vierge(), "decoupe": {"page": 0, "boite": [0.5, 0.0, 1.0, 1.0]}}],
        )  # fmt: skip
        self.assertTrue(transposition.est_coupee(creee.pages))
        self.assertIsNone(pages_doubles.feuille_entiere_de(creee))
