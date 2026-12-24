"""
Les pages d'aide citent les vrais libellés : dans aide/*.md, le **gras** sert aux boutons, menus et titres
tels qu'ils s'affichent (site web, lecteur web, tablette). Un libellé changé dans le code sans l'être dans
l'aide laisserait la personne chercher un bouton introuvable (WG-05, WG-06).

Contrôle simple, volontairement : chaque texte en gras doit exister mot pour mot (un « … » final est
ignoré) dans un gabarit, un script ou un module Python du serveur, ou dans l'appli Android ; sinon il est
dans HORS_CODE, avec la raison. Il ne vérifie pas que le bouton est sur la page dite. Les trois pages qui
décrivent la tablette écran par écran sont contrôlées de plus près par LibellesAideTest (Android).
"""
import html
import re
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

from web import aide

SERVEUR = Path(settings.BASE_DIR)
ANDROID = SERVEUR.parent / "android" / "app" / "src" / "main"

# Textes en gras qui ne sont pas des libellés de Partitions.
HORS_CODE = {
    "mot sur lequel on insiste": {
        "votre", "à part", "pas encore rangée", "export annoté", "reprendre vos annotations", "remplacer son PDF",
        "tout de suite", "clavier", "avancer", "reculer", "sa base", "sans", "entre 9 h et 19 h",
        "datée d'avant la panne", "rien ne doit vous surprendre", "2 secondes",
        "tout ce qu'il faut pour jouer, même sans réseau",
    },
    "alerte décrite (sa phrase exacte contient un nom ou un nombre)": {
        "Pas de partie pour quelqu'un", "Tâche en erreur", "Fichier manquant ou altéré", "Sauvegarde trop ancienne",
        "PDF sans partie", "Adresse refusée", "Appli trop ancienne",
    },
    "Android": {"Paramètres", "Bluetooth", "Autoriser cette source", "Installer", "Partager"},
    "iPad et iPhone": {"Réglages > Luminosité et affichage > Verrouillage automatique", "Livres", "Sur l'écran d'accueil"},
    "DSM et guide d'installation": {"File Station", "Dossiers", "Après une panne de disque", "Nettoyer"},
}


def normaliser(texte):
    return re.sub(r"\s+", " ", html.unescape(texte)).strip().removesuffix("…").strip()


def chaines(source):
    return [texte.replace('\\"', '"') for texte in re.findall(r'"((?:[^"\\\n]|\\.)*)"', source)]


def libelles_du_serveur():
    """Textes affichés par les gabarits, chaînes des scripts et des modules Python (hors tests)."""
    textes = set()
    for fichier in SERVEUR.rglob("*"):
        relatif = fichier.relative_to(SERVEUR)
        if fichier.suffix not in (".html", ".py", ".js", ".mjs") or {"tests", ".local", "staticfiles"} & set(relatif.parts):
            continue
        source = fichier.read_text(encoding="utf-8")
        morceaux = chaines(source)
        if fichier.suffix == ".html":
            source = re.sub(r"\{#.*?#\}", "", source)
            morceaux += re.split(r"<[^>]*>|\{%.*?%\}|\{\{.*?\}\}", source, flags=re.DOTALL)
        for morceau in morceaux:
            # « Télécharger l'appli (12 Mo) », « Couper avant cette page (C) » : sans la parenthèse finale,
            # coupée par une variable du gabarit ou réduite à un raccourci clavier.
            textes.update({normaliser(morceau), normaliser(re.sub(r"\s\((?:[A-Z]\))?$", "", morceau.strip()))})
    return textes - {""}


def libelles_de_la_tablette():
    textes = set()
    for fichier in (ANDROID / "res" / "values").glob("*.xml"):
        source = fichier.read_text(encoding="utf-8")
        for morceau in re.findall(r"<(?:string|item)[^>]*>(.*?)</(?:string|item)>", source, flags=re.DOTALL):
            textes.add(normaliser(morceau.replace("\\'", "'")))
    for fichier in (ANDROID / "kotlin").rglob("*.kt"):
        textes.update(normaliser(morceau) for morceau in chaines(fichier.read_text(encoding="utf-8")))
    return textes - {""}


def gras(texte):
    return [normaliser(g) for g in re.findall(r"\*\*(.+?)\*\*", re.sub(r"\s+", " ", texte))]


@skipUnless(ANDROID.is_dir(), "code de l'appli Android absent (essai dans l'image)")
class LibellesAide(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.libelles = libelles_du_serveur() | libelles_de_la_tablette()
        cls.gras = {f.stem: gras(f.read_text(encoding="utf-8")) for f in sorted(aide.dossier().glob("*.md"))}

    def test_chaque_libelle_en_gras_existe_dans_le_code(self):
        connus = self.libelles.union(*HORS_CODE.values())
        introuvables = [f"{page}.md : « {g} »" for page, textes in self.gras.items() for g in textes if g not in connus]
        self.maxDiff = None
        self.assertEqual(introuvables, [], "Libellés cités dans l'aide mais absents du code (sinon : HORS_CODE)")

    def test_aucune_exception_inutile(self):
        """Une exception qui ne sert plus cacherait une faute plus tard."""
        cites = set().union(*self.gras.values())
        self.assertEqual({g for textes in HORS_CODE.values() for g in textes if g not in cites}, set())

    def test_le_controle_voit_un_libelle_qui_n_existe_pas(self):
        self.assertGreater(sum(len(textes) for textes in self.gras.values()), 150)
        for present in ("Afficher un code", "Télécharger l'appli", "Couper avant cette page", "Commencer", "Tout est reçu."):
            self.assertIn(present, self.libelles)
        for absent in ("Affichez un code", "Envoyer le fichier", "principal dans cette formation", "Reçues (non rangées)"):
            self.assertNotIn(absent, self.libelles)
