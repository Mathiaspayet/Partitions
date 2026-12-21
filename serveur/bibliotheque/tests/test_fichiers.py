"""
Écritures sur le NAS (architecture §3) : jamais d'écrasement, originaux intouchables, liste fermée
des suppressions, noms de fichiers sûrs. Tout se passe dans des dossiers temporaires.
"""
import ast
import inspect
import io
import os
from datetime import datetime, timezone as tz
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from bibliotheque import fichiers
from bibliotheque.fichiers import EcritureInterdite

from .outils import DossiersTemporaires


def contenu(chemin):
    return Path(chemin).read_bytes()


def partiels_sous(dossier):
    return [chemin for chemin in Path(dossier).rglob("*") if chemin.name.endswith(fichiers.SUFFIXE_PARTIEL)]


class EcritureSansEcrasementTests(DossiersTemporaires, SimpleTestCase):
    def test_ecrit_un_nouveau_fichier_et_cree_les_dossiers(self):
        final = fichiers.ecrire_nouveau("Bibliothèque/Africa (Toto)/Africa - Trompette 1.pdf", b"%PDF-1")
        self.assertEqual(final, "Bibliothèque/Africa (Toto)/Africa - Trompette 1.pdf")
        self.assertEqual(contenu(self.bibliotheque / final), b"%PDF-1")
        self.assertEqual(partiels_sous(self.bibliotheque), [])

    def test_nom_pris_donne_un_suffixe_et_ne_remplace_jamais(self):
        chemin = "Bibliothèque/Essai/Essai.pdf"
        premier = fichiers.ecrire_nouveau(chemin, b"premier")
        deuxieme = fichiers.ecrire_nouveau(chemin, b"deuxieme")
        troisieme = fichiers.ecrire_nouveau(chemin, b"troisieme")
        self.assertEqual(premier, "Bibliothèque/Essai/Essai.pdf")
        self.assertEqual(deuxieme, "Bibliothèque/Essai/Essai (2).pdf")
        self.assertEqual(troisieme, "Bibliothèque/Essai/Essai (3).pdf")
        self.assertEqual(contenu(self.bibliotheque / premier), b"premier")
        self.assertEqual(contenu(self.bibliotheque / deuxieme), b"deuxieme")

    def test_nom_deja_pris_en_forme_nfd_compte_comme_pris(self):
        dossier = self.bibliotheque / "Bibliothèque"
        dossier.mkdir()
        nfd = "Ete\u0301.pdf"  # « Été.pdf » écrit à la façon d'un Mac
        (dossier / nfd).write_bytes(b"mac")
        final = fichiers.ecrire_nouveau("Bibliothèque/Eté.pdf", b"nouveau")
        self.assertEqual(final, "Bibliothèque/Eté (2).pdf")
        self.assertEqual(contenu(dossier / nfd), b"mac")

    def test_accepte_octets_objet_fichier_et_iterable(self):
        a = fichiers.ecrire_nouveau("Exports/a.bin", b"abc")
        b = fichiers.ecrire_nouveau("Exports/b.bin", io.BytesIO(b"def"))
        c = fichiers.ecrire_nouveau("Exports/c.bin", iter([b"g", b"h", b"i"]))
        self.assertEqual([contenu(self.bibliotheque / x) for x in (a, b, c)], [b"abc", b"def", b"ghi"])

    def test_echec_en_cours_d_ecriture_ne_laisse_ni_partiel_ni_fichier(self):
        def blocs():
            yield b"debut"
            raise OSError("disque plein")

        with self.assertRaises(OSError):
            fichiers.ecrire_nouveau("Bibliothèque/Essai/Coupé.pdf", blocs())
        self.assertFalse((self.bibliotheque / "Bibliothèque/Essai/Coupé.pdf").exists())
        self.assertEqual(partiels_sous(self.bibliotheque), [])

    def test_le_partiel_est_cache_et_dans_le_dossier_final(self):
        vus = []
        vrai_link = os.link

        def espion(source, cible):
            vus.append((Path(source), Path(cible)))
            return vrai_link(source, cible)

        with mock.patch.object(fichiers.os, "link", side_effect=espion):
            fichiers.ecrire_nouveau("Bibliothèque/Essai/Essai.pdf", b"x")
        source, cible = vus[0]
        self.assertEqual(source.parent, cible.parent)
        self.assertTrue(source.name.startswith(".Essai.pdf."))
        self.assertTrue(source.name.endswith(fichiers.SUFFIXE_PARTIEL))

    def test_chemins_refuses(self):
        for chemin in ("../dehors.pdf", "Bibliothèque/../../dehors.pdf", "/etc/passwd", "", "."):
            with self.subTest(chemin=chemin), self.assertRaises(EcritureInterdite):
                fichiers.ecrire_nouveau(chemin, b"x")
        self.assertFalse((self.dossier_temporaire / "dehors.pdf").exists())

    def test_racine_autre_que_bibliotheque_ou_sauvegardes_refusee(self):
        with self.assertRaises(EcritureInterdite):
            fichiers.ecrire_nouveau("a.txt", b"x", racine=self.donnees)
        final = fichiers.ecrire_nouveau("a.txt", b"x", racine=self.sauvegardes)
        self.assertEqual(contenu(self.sauvegardes / final), b"x")

    def test_lien_symbolique_vers_l_exterieur_refuse(self):
        dehors = self.dossier_temporaire / "dehors"
        dehors.mkdir()
        (self.bibliotheque / "Exports").symlink_to(dehors, target_is_directory=True)
        with self.assertRaises(EcritureInterdite):
            fichiers.ecrire_nouveau("Exports/fuite.pdf", b"x")
        self.assertEqual(list(dehors.iterdir()), [])

    def test_un_fichier_a_la_place_d_un_dossier_est_refuse(self):
        (self.bibliotheque / "Bibliothèque").write_bytes(b"pas un dossier")
        with self.assertRaises(EcritureInterdite):
            fichiers.ecrire_nouveau("Bibliothèque/Essai.pdf", b"x")

    def test_creer_arborescence(self):
        fichiers.creer_arborescence()
        for dossier in fichiers.DOSSIERS_DE_BASE:
            self.assertTrue((self.bibliotheque / dossier).is_dir(), dossier)
        fichiers.creer_arborescence()  # deux fois : rien ne change

    def test_nouveau_partiel_puis_publier(self):
        partiel = fichiers.nouveau_partiel("partitions_base_2026-12-21_08h45m03.sqlite3", racine=self.sauvegardes)
        partiel.write_bytes(b"base")
        final = fichiers.publier_partiel(partiel, "partitions_base_2026-12-21_08h45m03.sqlite3", racine=self.sauvegardes)
        self.assertEqual(final, "partitions_base_2026-12-21_08h45m03.sqlite3")
        self.assertFalse(partiel.exists())
        self.assertEqual(contenu(self.sauvegardes / final), b"base")

    def test_copier_ne_touche_pas_a_la_source(self):
        source = self.dossier_temporaire / "nas" / "scan.pdf"
        source.parent.mkdir()
        source.write_bytes(b"scan")
        final = fichiers.copier(source, "À importer/scan.pdf")
        self.assertEqual(contenu(source), b"scan")
        self.assertEqual(contenu(self.bibliotheque / final), b"scan")

    def test_remplacer_index_est_la_seule_reecriture(self):
        fichiers.remplacer_index("titre;compositeur\n")
        fichiers.remplacer_index("titre;compositeur\nAfrica;Toto\n")
        index = self.bibliotheque / fichiers.NOM_INDEX
        self.assertEqual(index.read_bytes(), "titre;compositeur\nAfrica;Toto\n".encode("utf-8-sig"))
        self.assertEqual(partiels_sous(self.bibliotheque), [])

    def test_sha256_fichier(self):
        final = fichiers.ecrire_nouveau("Exports/a.bin", b"abc")
        self.assertEqual(
            fichiers.sha256_fichier(self.bibliotheque / final),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )


class OriginauxTests(DossiersTemporaires, SimpleTestCase):
    """Recette n° 8 : un fichier de Originaux/ n'est jamais modifié, déplacé ni effacé."""

    def setUp(self):
        super().setUp()
        self.relatif = fichiers.ecrire_nouveau("Originaux/2026-12/scan.pdf", b"original")
        self.original = self.bibliotheque / self.relatif

    def test_ecrire_au_meme_nom_donne_un_autre_fichier(self):
        final = fichiers.ecrire_nouveau(self.relatif, b"autre")
        self.assertEqual(final, "Originaux/2026-12/scan (2).pdf")
        self.assertEqual(contenu(self.original), b"original")

    def test_verifier_ecriture_refuse_un_original_existant(self):
        with self.assertRaises(EcritureInterdite):
            fichiers.verifier_ecriture(self.original)
        fichiers.verifier_ecriture(self.original.with_name("pas-encore-la.pdf"))  # nouveau nom : permis
        fichiers.verifier_ecriture(self.bibliotheque / "Bibliothèque" / "x.pdf")

    def test_deplacer_un_original_refuse(self):
        with self.assertRaises(EcritureInterdite):
            fichiers.deplacer(self.relatif, "Bibliothèque/scan.pdf")
        with self.assertRaises(EcritureInterdite):
            fichiers.deplacer(self.original, "Corbeille/scan.pdf")
        self.assertEqual(contenu(self.original), b"original")
        self.assertFalse((self.bibliotheque / "Bibliothèque/scan.pdf").exists())

    def test_aucune_suppression_permise_sur_un_original(self):
        with self.assertRaises(EcritureInterdite):
            fichiers.supprimer_sauvegarde(self.original)
        with self.assertRaises(EcritureInterdite):
            fichiers.supprimer_technique(self.original)
        with self.assertRaises(EcritureInterdite):
            fichiers.supprimer_arrivee(self.original, empreinte_verifiee=fichiers.sha256_fichier(self.original))
        self.assertEqual(contenu(self.original), b"original")

    def test_original_ecrit_en_nfd_aussi_protege(self):
        self.assertTrue(fichiers.est_sous_originaux(self.bibliotheque / "Originaux" / "x.pdf"))
        self.assertFalse(fichiers.est_sous_originaux(self.bibliotheque / "Bibliothèque" / "Originaux"))
        self.assertFalse(fichiers.est_sous_originaux(self.dossier_temporaire / "Originaux" / "x.pdf"))


class DeplacerTests(DossiersTemporaires, TestCase):
    def test_deplacer_dans_la_bibliotheque(self):
        source = fichiers.ecrire_nouveau("À importer/scan.pdf", b"scan")
        recu = []
        final = fichiers.deplacer(source, "Bibliothèque/Essai/scan.pdf", mise_a_jour=recu.append)
        self.assertEqual(final, "Bibliothèque/Essai/scan.pdf")
        self.assertEqual(recu, [final])
        self.assertFalse((self.bibliotheque / source).exists())
        self.assertEqual(contenu(self.bibliotheque / final), b"scan")

    def test_destination_prise_donne_un_suffixe(self):
        fichiers.ecrire_nouveau("Bibliothèque/scan.pdf", b"deja")
        source = fichiers.ecrire_nouveau("À importer/scan.pdf", b"nouveau")
        final = fichiers.deplacer(source, "Bibliothèque/scan.pdf")
        self.assertEqual(final, "Bibliothèque/scan (2).pdf")
        self.assertEqual(contenu(self.bibliotheque / "Bibliothèque/scan.pdf"), b"deja")

    def test_echec_de_la_base_laisse_la_source_en_place(self):
        source = fichiers.ecrire_nouveau("À importer/scan.pdf", b"scan")

        def mise_a_jour(_final):
            raise RuntimeError("base verrouillée")

        with self.assertRaises(RuntimeError):
            fichiers.deplacer(source, "Bibliothèque/scan.pdf", mise_a_jour=mise_a_jour)
        self.assertEqual(contenu(self.bibliotheque / source), b"scan")
        self.assertFalse((self.bibliotheque / "Bibliothèque/scan.pdf").exists())

    def test_deplacer_une_arrivee_copie_verifie_puis_efface_l_arrivee(self):
        arrivee = self.donnees / "arrivees" / "1d2c" / "photo.jpg"
        arrivee.parent.mkdir(parents=True)
        arrivee.write_bytes(b"photo")
        final = fichiers.deplacer(arrivee, "Originaux/2026-12/photo.jpg")
        self.assertEqual(contenu(self.bibliotheque / final), b"photo")
        self.assertFalse(arrivee.exists())
        self.assertFalse(arrivee.parent.exists())  # dossier <uuid> vide retiré

    def test_deplacer_depuis_ailleurs_refuse(self):
        dehors = self.dossier_temporaire / "nas" / "scan.pdf"
        dehors.parent.mkdir()
        dehors.write_bytes(b"scan")
        with self.assertRaises(EcritureInterdite):
            fichiers.deplacer(dehors, "Bibliothèque/scan.pdf")
        self.assertEqual(contenu(dehors), b"scan")

    def test_source_introuvable(self):
        with self.assertRaises(FileNotFoundError):
            fichiers.deplacer("À importer/absent.pdf", "Bibliothèque/absent.pdf")


class SuppressionsPermisesTests(DossiersTemporaires, SimpleTestCase):
    """Liste fermée du §3.6 : partiels, vieilles sauvegardes, cache et tmp, arrivées vérifiées."""

    def test_supprimer_partiels_ne_retire_que_nos_partiels(self):
        dossier = self.bibliotheque / "Bibliothèque" / "Essai"
        dossier.mkdir(parents=True)
        notre = dossier / f".Essai.pdf.Ab12Cd34{fichiers.SUFFIXE_PARTIEL}"
        notre.write_bytes(b"")
        autre = dossier / "Essai.pdf"
        autre.write_bytes(b"x")
        ressemblant = dossier / f"visible{fichiers.SUFFIXE_PARTIEL}"  # pas caché : pas à nous
        ressemblant.write_bytes(b"x")
        synology = self.bibliotheque / "@eaDir" / f".a{fichiers.SUFFIXE_PARTIEL}"
        synology.parent.mkdir()
        synology.write_bytes(b"x")
        self.assertEqual(fichiers.supprimer_partiels(self.bibliotheque), 1)
        self.assertFalse(notre.exists())
        self.assertTrue(autre.exists() and ressemblant.exists() and synology.exists())

    def test_supprimer_sauvegarde_selon_le_nom(self):
        bonne = self.sauvegardes / "partitions_base_2026-12-01_03h00m00.sqlite3"
        bonne.write_bytes(b"x")
        fichiers.supprimer_sauvegarde(bonne)
        self.assertFalse(bonne.exists())
        refusees = [
            self.sauvegardes / "partitions_base_2026-12-01.sqlite3",
            self.sauvegardes / "notes.txt",
            self.sauvegardes / "sous" / "partitions_base_2026-12-01_03h00m00.sqlite3",
            self.bibliotheque / "partitions_base_2026-12-01_03h00m00.sqlite3",
        ]
        for chemin in refusees:
            chemin.parent.mkdir(exist_ok=True)
            chemin.write_bytes(b"x")
            with self.subTest(chemin=chemin), self.assertRaises(EcritureInterdite):
                fichiers.supprimer_sauvegarde(chemin)
            self.assertTrue(chemin.exists())

    def test_supprimer_technique_cache_et_tmp_seulement(self):
        cache = self.donnees / "cache" / "miniatures" / "ab"
        cache.mkdir(parents=True)
        (cache / "1-200.jpg").write_bytes(b"x")
        tmp = self.donnees / "tmp" / "travail.pdf"
        tmp.parent.mkdir()
        tmp.write_bytes(b"x")
        fichiers.supprimer_technique(cache)
        fichiers.supprimer_technique(tmp)
        self.assertFalse(cache.exists() or tmp.exists())
        base = self.donnees / "partitions.sqlite3"
        base.write_bytes(b"x")
        for chemin in (self.donnees / "cache", self.donnees / "tmp", base, self.donnees / "cache" / ".." / "partitions.sqlite3"):
            with self.subTest(chemin=chemin), self.assertRaises(EcritureInterdite):
                fichiers.supprimer_technique(chemin)
        self.assertTrue(base.exists())

    def test_supprimer_arrivee_exige_l_empreinte_de_la_copie(self):
        arrivee = self.donnees / "arrivees" / "9f8e" / "scan.pdf"
        arrivee.parent.mkdir(parents=True)
        arrivee.write_bytes(b"scan")
        with self.assertRaises(EcritureInterdite):
            fichiers.supprimer_arrivee(arrivee, empreinte_verifiee="0" * 64)
        self.assertTrue(arrivee.exists())
        fichiers.supprimer_arrivee(arrivee, empreinte_verifiee=fichiers.sha256_fichier(arrivee))
        self.assertFalse(arrivee.exists())

    def test_supprimer_arrivee_hors_arrivees_refuse(self):
        a_plat = self.donnees / "arrivees" / "scan.pdf"
        a_plat.parent.mkdir()
        a_plat.write_bytes(b"x")
        with self.assertRaises(EcritureInterdite):
            fichiers.supprimer_arrivee(a_plat, empreinte_verifiee=fichiers.sha256_fichier(a_plat))
        self.assertTrue(a_plat.exists())


class ProprietaireTests(DossiersTemporaires, SimpleTestCase):
    def test_rien_sans_puid_ou_hors_root(self):
        with mock.patch.object(fichiers.os, "chown") as chown:
            with override_settings(PARTITIONS_PUID=None, PARTITIONS_PGID=None):
                fichiers.ecrire_nouveau("Exports/a.bin", b"x")
            with override_settings(PARTITIONS_PUID=1026, PARTITIONS_PGID=100), mock.patch.object(
                fichiers.os, "geteuid", return_value=1000
            ):
                fichiers.ecrire_nouveau("Exports/b.bin", b"x")
        chown.assert_not_called()

    def test_en_root_chaque_dossier_et_fichier_cree_est_redonne(self):
        with override_settings(PARTITIONS_PUID=1026, PARTITIONS_PGID=100), mock.patch.object(
            fichiers.os, "geteuid", return_value=0
        ), mock.patch.object(fichiers.os, "chown") as chown:
            final = fichiers.ecrire_nouveau("Bibliothèque/Neuf/a.pdf", b"x")
        cibles = [Path(appel.args[0]) for appel in chown.call_args_list]
        self.assertIn(self.bibliotheque / "Bibliothèque", cibles)
        self.assertIn(self.bibliotheque / "Bibliothèque" / "Neuf", cibles)
        self.assertIn(self.bibliotheque / final, cibles)
        for appel in chown.call_args_list:
            self.assertEqual(appel.args[1:], (1026, 100))

    def test_jamais_de_chmod(self):
        source = inspect.getsource(fichiers)
        self.assertNotIn("chmod", source.replace("Jamais de chmod", ""))


class ReglesDuCodeTests(SimpleTestCase):
    """Les règles d'or vérifiées sur le code lui-même (analyse de l'arbre syntaxique)."""

    APPELS_EFFACEMENT = {("os", "unlink"), ("os", "remove"), ("os", "rmdir"), ("shutil", "rmtree")}
    APPELS_REMPLACEMENT = {("os", "replace"), ("os", "rename"), ("shutil", "move"), ("os", "renames")}

    @staticmethod
    def _appels_par_fonction(module):
        arbre = ast.parse(inspect.getsource(module))
        trouves = []
        for fonction in ast.walk(arbre):
            if not isinstance(fonction, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for noeud in ast.walk(fonction):
                if (
                    isinstance(noeud, ast.Call)
                    and isinstance(noeud.func, ast.Attribute)
                    and isinstance(noeud.func.value, ast.Name)
                ):
                    trouves.append((fonction.name, (noeud.func.value.id, noeud.func.attr)))
        return trouves

    def test_os_replace_seulement_dans_remplacer_index(self):
        for fonction, appel in self._appels_par_fonction(fichiers):
            if appel in self.APPELS_REMPLACEMENT:
                self.assertEqual(fonction, "remplacer_index", f"{appel} dans {fonction}")

    def test_effacements_seulement_dans_les_fonctions_prevues(self):
        permises = {
            "publier_partiel",  # retire le partiel une fois lié
            "ecrire_nouveau",  # retire le partiel en cas d'échec
            "_executer_mise_a_jour",  # retire le NOUVEAU lien si la base refuse
            "deplacer",  # retire la source une fois liée ailleurs
            "remplacer_index",
            "supprimer_partiels",
            "supprimer_sauvegarde",
            "supprimer_technique",
            "supprimer_arrivee",
            "retirer_dossier_vide",  # §3.6 f : os.rmdir d'un dossier vide de Bibliothèque/
            "supprimer_export",  # §3.6 g : un export remplacé par un plus récent, empreinte vérifiée
        }
        for fonction, appel in self._appels_par_fonction(fichiers):
            if appel in self.APPELS_EFFACEMENT:
                self.assertIn(fonction, permises, f"{appel} dans {fonction}")

    def test_aucun_autre_module_n_efface_ni_ne_renomme_sur_le_nas(self):
        """Seul fichiers.py touche au NAS ; miniatures.py ne remplace que dans le cache."""
        racine = Path(fichiers.__file__).resolve().parent.parent
        interdits = self.APPELS_EFFACEMENT | self.APPELS_REMPLACEMENT
        permis = {"bibliotheque/fichiers.py", "bibliotheque/miniatures.py"}
        for chemin in sorted(racine.rglob("*.py")):
            relatif = chemin.relative_to(racine).as_posix()
            if relatif in permis or "/tests/" in relatif or "/migrations/" in relatif or relatif.startswith(".local"):
                continue
            arbre = ast.parse(chemin.read_text(encoding="utf-8"))
            for noeud in ast.walk(arbre):
                if (
                    isinstance(noeud, ast.Call)
                    and isinstance(noeud.func, ast.Attribute)
                    and isinstance(noeud.func.value, ast.Name)
                    and (noeud.func.value.id, noeud.func.attr) in interdits
                ):
                    self.fail(f"{relatif}:{noeud.lineno} appelle {noeud.func.value.id}.{noeud.func.attr}")


class ParcoursTests(DossiersTemporaires, SimpleTestCase):
    def test_ignore_les_parasites_et_les_liens(self):
        a_importer = self.bibliotheque / "À importer"
        for chemin in (
            "b.pdf",
            "a.PDF",
            "sous/c.jpg",
            "sous/notes.txt",
            "._b.pdf",
            ".DS_Store",
            "Thumbs.db",
            "desktop.ini",
            "~$brouillon.pdf",
            "envoi.tmp",
            "envoi.part",
            f".x.pdf.Ab12Cd34{fichiers.SUFFIXE_PARTIEL}",
            "@eaDir/b.pdf/SYNOFILE_THUMB_M.jpg",
            "#recycle/vieux.pdf",
            ".cache/d.pdf",
            "_erreurs/e.pdf",
        ):
            fichier = a_importer / chemin
            fichier.parent.mkdir(parents=True, exist_ok=True)
            fichier.write_bytes(b"x")
        (a_importer / "lien.pdf").symlink_to(a_importer / "b.pdf")
        trouves = [p.relative_to(a_importer).as_posix() for p in fichiers.parcourir(a_importer)]
        self.assertEqual(trouves, ["a.PDF", "b.pdf", "sous/c.jpg", "sous/notes.txt"])
        filtres = [
            p.relative_to(a_importer).as_posix()
            for p in fichiers.parcourir(a_importer, extensions=fichiers.EXTENSIONS_IMPORT)
        ]
        self.assertEqual(filtres, ["a.PDF", "b.pdf", "sous/c.jpg"])

    def test_est_ignore_et_dossier_est_ignore(self):
        self.assertTrue(fichiers.est_ignore("THUMBS.DB"))
        self.assertFalse(fichiers.est_ignore("Africa.pdf"))
        self.assertTrue(fichiers.dossier_est_ignore("@eaDir"))
        self.assertTrue(fichiers.dossier_est_ignore("_erreurs"))
        self.assertFalse(fichiers.dossier_est_ignore("Africa (Toto)"))


class NomsTests(SimpleTestCase):
    """Noms de fichiers et de dossiers (§3.1)."""

    def test_caracteres_interdits_et_bemols(self):
        self.assertEqual(fichiers.nom_de_fichier('a/b\\c:d*e?f"g<h>i|j'), "a-b-c-d-e-f-g-h-i-j")
        self.assertEqual(fichiers.nom_de_fichier("Clarinette en Si♭"), "Clarinette en Sib")
        self.assertEqual(fichiers.nom_de_fichier("Fa♯"), "Fa#")

    def test_espaces_points_controle_et_debut_invisible(self):
        self.assertEqual(fichiers.nom_de_fichier("  Mon   titre\t. . "), "Mon titre")
        self.assertEqual(fichiers.nom_de_fichier("a\x00b\x1fc"), "abc")
        self.assertEqual(fichiers.nom_de_fichier("@eaDir"), "eaDir")
        self.assertEqual(fichiers.nom_de_fichier("._cache"), "cache")
        self.assertEqual(fichiers.nom_de_fichier("#recycle"), "recycle")
        self.assertEqual(fichiers.nom_de_fichier(""), "Sans titre")
        self.assertEqual(fichiers.nom_de_fichier(None), "Sans titre")
        self.assertEqual(fichiers.nom_de_fichier("..."), "Sans titre")

    def test_noms_reserves_de_windows(self):
        self.assertEqual(fichiers.nom_de_fichier("CON"), "CON-")
        self.assertEqual(fichiers.nom_de_fichier("com1.txt"), "com1.txt-")
        self.assertEqual(fichiers.nom_de_fichier("Concerto"), "Concerto")

    def test_longueur_et_octets(self):
        self.assertEqual(len(fichiers.nom_de_fichier("a" * 500)), fichiers.LONGUEUR_MAX_NOM)
        long_accents = fichiers.nom_de_fichier("é" * 150)
        self.assertLessEqual(len(long_accents.encode("utf-8")), fichiers.OCTETS_MAX_NOM)
        nom = fichiers.nom_fichier_partie("T" * 300, "Trompette 1")
        self.assertLessEqual(len(nom), fichiers.LONGUEUR_MAX_NOM)
        self.assertTrue(nom.endswith(".pdf"))

    def test_forme_nfc(self):
        self.assertEqual(fichiers.nom_de_fichier("Ete\u0301"), "Eté")

    def test_chemin_partie(self):
        self.assertEqual(
            fichiers.chemin_partie("Africa", "Toto", "Trompette en Si♭ 2"),
            "Bibliothèque/Africa (Toto)/Africa - Trompette en Sib 2.pdf",
        )
        self.assertEqual(fichiers.chemin_partie("Africa", "", "Conducteur"), "Bibliothèque/Africa/Africa - Conducteur.pdf")
        self.assertEqual(fichiers.chemin_partie("AC/DC: Live?", "", ""), "Bibliothèque/AC-DC- Live-/AC-DC- Live-.pdf")

    def test_chemin_original(self):
        quand = datetime(2026, 3, 5, 12, 0, tzinfo=tz.utc)
        self.assertEqual(fichiers.chemin_original("IMG_0001.HEIC", quand), "Originaux/2026-03/IMG_0001.HEIC")
        self.assertEqual(fichiers.chemin_original("../../etc/passwd", quand), "Originaux/2026-03/passwd")
        self.assertEqual(fichiers.chemin_original("", quand), "Originaux/2026-03/fichier")

    def test_nom_suffixe(self):
        self.assertEqual(fichiers.nom_suffixe("Titre.pdf", 1), "Titre.pdf")
        self.assertEqual(fichiers.nom_suffixe("Titre.pdf", 2), "Titre (2).pdf")
        self.assertEqual(fichiers.nom_suffixe("Titre", 3), "Titre (3)")

    def test_horodatage(self):
        quand = datetime(2026, 12, 21, 7, 45, 3, tzinfo=tz.utc)
        self.assertRegex(fichiers.horodatage(quand), r"^2026-12-21_\d{2}h45m03$")
        self.assertRegex(f"partitions_base_{fichiers.horodatage(quand)}.sqlite3", fichiers.MOTIF_SAUVEGARDE)
