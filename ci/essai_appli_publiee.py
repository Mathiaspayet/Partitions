#!/usr/bin/env python3
"""
Essai de l'appli PUBLIÉE (variante release, compactée par R8) sur un émulateur, contre le vrai serveur.

Tous les autres essais de l'appli portent sur la variante debug, que R8 ne touche pas. Une classe, un
constructeur ou une ressource retirés à tort par le compactage ne feraient donc planter que l'appli des
musiciens. Ici, on installe l'APK tel qu'il est publié et on le parcourt comme un musicien : premier
lancement, liaison au NAS, pédale, première synchronisation, lecture, annotation, setlist, réglages,
aide, appareil photo, arrière-plan, relance sans réseau, puis geste de la tête.

Utilisation (un émulateur étant démarré, `adb` dans le PATH ou dans $ANDROID_HOME) :
  python ci/essai_appli_publiee.py --apk app-release.apk --mapping mapping.txt

Le Python utilisé doit avoir les dépendances du serveur (requirements.txt) ; ce script n'a besoin que de
la bibliothèque standard.

- Les écrans sont lus par `uiautomator dump` (textes et descriptions), touchés par `input`. Les textes
  cherchés viennent des ressources de l'appli (res/values/textes_*.xml) : changer un texte ne casse pas
  l'essai.
- Chaque attente porte sur une condition, avec un délai ; l'arrêt de l'appli est vu tout de suite. Ce
  qu'un émulateur lent fait de travers (toucher perdu, écran illisible, fenêtre d'erreur d'une autre
  appli) est rattrapé, et dit dans le journal.
- Après chaque étape : le processus vit, et logcat ne contient ni plantage, ni blocage, ni classe,
  méthode ou sérialiseur introuvable.
- En cas d'échec, tout est écrit dans le journal du job (rien à télécharger) : l'étape, les textes à
  l'écran, un aperçu de l'image, logcat avec les noms d'origine (mapping.txt), la fin du journal du
  serveur.

Ce script refuse de tourner sur autre chose qu'un émulateur : il réinstalle l'appli, ce qui effacerait
les annotations d'une vraie tablette.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import signal
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from urllib.parse import urlencode

DEPOT = Path(__file__).resolve().parent.parent
RESSOURCES = DEPOT / "android" / "app" / "src" / "main" / "res" / "values"
SCRIPT_SERVEUR = DEPOT / "ci" / "serveur_de_test.sh"

PAQUET = "fr.partitions.lecteur"
ACTIVITE = f"{PAQUET}/.ActivitePrincipale"

# Un code d'essai, dans une base jetable, valable une heure (serveur_de_test.sh).
CODE = "HJKM-NPQR"
# L'ordinateur qui porte l'émulateur, vu de l'émulateur.
HOTE_VU_DE_L_EMULATEUR = "10.0.2.2"

# Codes de touches d'Android.
TOUCHE_ACCUEIL, TOUCHE_RETOUR, TOUCHE_PAGE_PRECEDENTE, TOUCHE_PAGE_SUIVANTE = 3, 4, 92, 93

# Données de démonstration (serveur, commande donnees_demo) : ce que Camille doit voir.
COMPTE = "Camille"
OEUVRE = "Marche de Radetzky"  # sa partie de clarinette 1 a trois pages
PAGES = 3
SETLIST = "Concert de printemps"

# Textes écrits dans le code Kotlin ou dans l'aide, donc absents des ressources. Le test
# test_essai_appli_publiee.py vérifie que chacun est toujours dans son fichier.
KOTLIN = "android/app/src/main/kotlin/fr/partitions/lecteur/"
TEXTES_DU_CODE = {
    "Tourne-page": KOTLIN + "ui/reglages/EcranReglages.kt",
    "Synchronisation": KOTLIN + "ui/reglages/EcranReglages.kt",
    "À propos": KOTLIN + "ui/reglages/EcranReglages.kt",
    "Aide": KOTLIN + "ui/reglages/EcranReglages.kt",
    "Bien démarrer": "aide/demarrer.md",
    "Utiliser une pédale tourne-page": "aide/pedale.md",
    "Une pédale Bluetooth": "aide/pedale.md",
    "Chargement…": KOTLIN + "ui/composants/Etats.kt",
    "Pendant la lecture": "aide/pedale.md",
}

# Ce qui trahit un compactage trop agressif, écrit par le processus de l'appli même sans plantage.
ERREURS_DE_COMPACTAGE = re.compile(
    r"\b(ClassNotFoundException|NoClassDefFoundError|NoSuchMethodError|NoSuchMethodException|NoSuchFieldError"
    r"|NoSuchFieldException|AbstractMethodError|IncompatibleClassChangeError|IllegalAccessError|VerifyError"
    r"|InstantiationException|ExceptionInInitializerError|UnsatisfiedLinkError|SerializationException"
    r"|MissingFieldException|Resources\$NotFoundException|MissingResourceException|KotlinReflectionNotSupportedError"
    r"|KotlinReflectionInternalError)\b"
    r"|Could not (?:instantiate|create Worker)"
)
# R8 renomme aussi les exceptions des bibliothèques (« kotlinx.serialization.SerializationException »
# devient « v25 ») : leurs noms du jour sont lus dans mapping.txt.
EXCEPTIONS_RENOMMEES = re.compile(
    r"^(?:kotlinx\.serialization\..*Exception|kotlin\..*Reflection\w*Error|androidx\.navigation\..*Exception"
    r"|com\.google\.firebase\.components\.\w+Exception)$"
)
# Liste fermée de ce qui est normal : des bibliothèques AndroidX demandent à Android s'il a telle classe
# ou telle méthode, absente de certains appareils. La classe manquante est alors une classe du SYSTÈME,
# jamais une classe de l'APK. Chaque ligne tolérée est quand même écrite dans le journal.
TOLEREES = re.compile(
    r"(?:ClassNotFoundException|NoClassDefFoundError|NoSuch(?:Method|Field)(?:Exception|Error)): "
    r"(?:Failed resolution of: L|Didn't find class \"|No (?:\w+ )?(?:method|field) \S+(?: of type \S+)? in class L)?"
    r"(?:android[./]|com[./]android[./]|androidx[./]window[./](?:extensions|sidecar)[./]|(?:javax?|sun|libcore|dalvik)[./])"
)
LIGNE_LOGCAT = re.compile(r"^\d\d-\d\d \d\d:\d\d:\d\d\.\d+\s+(\d+)\s+(\d+)\s+([VDIWEF])\s+(.*?)\s*: ?(.*)$")
# « Load /data/app/…/base.apk!/lib/x86_64/libink.so using ns clns-4 from class loader (caller=…): ok »
CHARGEMENT = re.compile(r"\bnativeloader\s*: Load (\S+\.so) using .*?: (.*)$")
DEPART_PROCESSUS = re.compile(rf"Start proc (\d+):{re.escape(PAQUET)}/")


class Echec(Exception):
    """L'appli n'a pas fait ce qu'un musicien attend."""


class Plantage(Echec):
    """L'appli s'est arrêtée, bloquée, ou a perdu une classe au compactage."""


def dire(texte: str = "") -> None:
    print(texte, flush=True)


# ---------------------------------------------------------------------------------------------
# Les textes de l'appli
# ---------------------------------------------------------------------------------------------


def normaliser(texte: str) -> str:
    """Espaces insécables et retours à la ligne ramenés à des espaces simples."""
    return re.sub(r"\s+", " ", texte.replace("\u00a0", " ").replace("\u202f", " ")).strip()


class Textes:
    """Les textes affichés, lus dans les ressources de l'appli : `t("aide_titre")`."""

    def __init__(self, dossier: Path = RESSOURCES):
        self.par_nom: dict[str, str] = {}
        for fichier in sorted(dossier.glob("textes_*.xml")):
            for element in ET.parse(fichier).getroot().iter("string"):
                self.par_nom[element.get("name", "")] = "".join(element.itertext())
        if not self.par_nom:
            raise SystemExit(f"Aucun texte trouvé dans {dossier}.")

    def __call__(self, nom: str, *valeurs: object) -> str:
        brut = self.par_nom[nom]
        echappes = {"n": "\n", "t": "\t"}
        brut = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), brut)
        brut = re.sub(r"\\(.)", lambda m: echappes.get(m.group(1), m.group(1)), brut)
        suivante = iter(valeurs)

        def valeur(m: re.Match) -> str:
            if m.group(0) == "%%":
                return "%"
            return str(valeurs[int(m.group(1)) - 1]) if m.group(1) else str(next(suivante))

        # Comme Android : un texte sans valeur n'est pas mis en forme (« 100 % » reste tel quel).
        return normaliser(re.sub(r"%(?:(\d+)\$)?[sd]|%%", valeur, brut) if valeurs else brut)


# ---------------------------------------------------------------------------------------------
# adb
# ---------------------------------------------------------------------------------------------


class Adb:
    """Les commandes adb. Une liaison coupée un instant est reprise (la commande n'est pas partie)."""

    COUPURE = re.compile(r"device offline|device '.*' not found|no devices/emulators|protocol fault|error: closed", re.I)

    def __init__(self, commande: list[str]):
        self.commande = commande

    def lancer(self, *arguments: str, delai: float = 30, obligatoire: bool = False, octets: bool = False):
        for essai in range(6):
            try:
                r = subprocess.run([*self.commande, *arguments], capture_output=True, timeout=delai, check=False)
            except subprocess.TimeoutExpired:
                if obligatoire:
                    raise Echec(f"adb n'a pas répondu en {delai:.0f} s : {' '.join(arguments)}") from None
                return b"" if octets else ""
            erreur = r.stderr.decode("utf-8", "replace")
            if r.returncode and self.COUPURE.search(erreur) and essai < 5:
                time.sleep(1)
                continue
            break
        if obligatoire and r.returncode:
            sortie = r.stdout.decode("utf-8", "replace")
            raise Echec(f"adb {' '.join(arguments)} a échoué ({r.returncode}) : {(sortie + erreur).strip()[-1500:]}")
        return r.stdout if octets else r.stdout.decode("utf-8", "replace").replace("\r\n", "\n")

    def coquille(self, commande: str, **options) -> str:
        return self.lancer("shell", commande, **options)


def trouver_adb(demande: str | None) -> str:
    if demande:
        return demande
    for candidat in (shutil.which("adb"), Path(os.environ.get("ANDROID_HOME", "/nulle-part")) / "platform-tools" / "adb"):
        if candidat and Path(candidat).is_file():
            return str(candidat)
    raise SystemExit("adb introuvable : ni dans le PATH, ni dans $ANDROID_HOME/platform-tools.")


# ---------------------------------------------------------------------------------------------
# L'écran : arbre des textes (uiautomator) et image (screencap)
# ---------------------------------------------------------------------------------------------


class Noeud:
    """Un élément de l'écran, comme TalkBack le voit."""

    def __init__(self, element: ET.Element, parent: Noeud | None):
        self.parent = parent
        self.texte = normaliser(element.get("text", ""))
        self.description = normaliser(element.get("content-desc", ""))
        self.paquet = element.get("package", "")
        self.defilable = element.get("scrollable") == "true"
        # Un bouton grisé l'est sur l'élément qui se touche ; son texte, en dessous, reste « actif ».
        self.actif = element.get("enabled", "true") == "true" and (parent is None or parent.actif)
        # De même, c'est la ligne entière d'un interrupteur qui est cochée, pas son texte.
        self.coche = element.get("checked") == "true" or (parent is not None and parent.coche)
        self.identifiant = element.get("resource-id", "")
        nombres = [int(n) for n in re.findall(r"-?\d+", element.get("bounds", ""))]
        self.gauche, self.haut, self.droite, self.bas = nombres if len(nombres) == 4 else (0, 0, 0, 0)

    @property
    def centre(self) -> tuple[int, int]:
        return (self.gauche + self.droite) // 2, (self.haut + self.bas) // 2

    @property
    def surface(self) -> int:
        return max(0, self.droite - self.gauche) * max(0, self.bas - self.haut)


class Ecran:
    """Ce qui est affiché à un instant donné."""

    def __init__(self, xml: str):
        self.noeuds: list[Noeud] = []

        def parcourir(element: ET.Element, parent: Noeud | None) -> None:
            for enfant in element:
                if enfant.tag == "node":
                    noeud = Noeud(enfant, parent)
                    self.noeuds.append(noeud)
                    parcourir(enfant, noeud)

        parcourir(ET.fromstring(xml), None)

    def trouver(self, texte: str, contient: bool = False) -> Noeud | None:
        """L'élément visible qui porte ce texte (ou cette description) ; un bouton actif d'abord."""
        cherche = normaliser(texte)
        trouves = [
            n
            for n in self.noeuds
            if n.surface > 0
            and ((cherche in n.texte or cherche in n.description) if contient else cherche in (n.texte, n.description))
        ]
        return min(trouves, key=lambda n: not n.actif) if trouves else None

    def motif(self, motif: str) -> re.Match | None:
        for n in self.noeuds:
            if n.surface > 0 and (m := re.search(motif, n.texte)):
                return m
        return None

    def textes(self) -> list[str]:
        lignes = []
        for n in self.noeuds:
            for contenu in (n.texte, n.description and f"[{n.description}]"):
                if contenu:
                    lignes.append(contenu + ("" if n.actif else " (grisé)"))
        return lignes

    def sous_la_barre(self, noeud: Noeud, onglet: str) -> bool:
        """La barre du bas flotte sur la page : ce texte est-il dessous ? `onglet` : le nom de l'un de ses onglets."""
        barre = max((n for n in self.noeuds if n.texte == normaliser(onglet) and n.surface > 0), key=lambda n: n.haut, default=None)
        if barre is None or abs(noeud.haut - barre.haut) < 4:  # pas de barre, ou l'un de ses onglets
            return False
        # Au-dessus du nom de l'onglet, son icône et le bord de la barre : trois fois la hauteur du nom.
        return noeud.centre[1] > barre.haut - 3 * (barre.bas - barre.haut)

    def paquets(self) -> set[str]:
        return {n.paquet for n in self.noeuds if n.paquet}

    def zone_defilable(self) -> Noeud | None:
        return max((n for n in self.noeuds if n.defilable), key=lambda n: n.surface, default=None)


# Un pixel clair (papier) ou sombre (encre) : tables pour bytes.translate.
CLAIR = bytes(int(v >= 200) for v in range(256))
SOMBRE = bytes(int(v < 110) for v in range(256))


class Image:
    """L'image de l'écran (`screencap` sans argument : en-tête, puis les pixels RVBA)."""

    def __init__(self, donnees: bytes):
        if len(donnees) < 16:
            raise ValueError("image vide")
        self.largeur, self.hauteur = struct.unpack_from("<II", donnees)
        taille = self.largeur * self.hauteur * 4
        if not taille or len(donnees) - taille not in (12, 16):
            raise ValueError(f"image inattendue ({self.largeur} x {self.hauteur}, {len(donnees)} octets)")
        # Le vert suffit pour dire clair ou sombre.
        self.pixels = donnees[len(donnees) - taille + 1 :: 4]

    def zone(self, gauche: float, haut: float, droite: float, bas: float) -> bytes:
        """Les pixels d'un rectangle donné en fractions de l'écran."""
        x0, x1 = int(self.largeur * gauche), int(self.largeur * droite)
        return b"".join(
            self.pixels[y * self.largeur + x0 : y * self.largeur + x1]
            for y in range(int(self.hauteur * haut), int(self.hauteur * bas))
        )

    def page(self) -> bytes:
        """La partition : le milieu de l'écran, sans la barre d'outils ni le repère de page."""
        return self.zone(0.08, 0.22, 0.92, 0.9)

    def apercu(self, colonnes: int = 76) -> list[str]:
        """L'image en caractères, pour le journal du job : « @ » pour l'encre, vide pour le papier."""
        niveaux = " .:-=+*#%@"
        pas = max(1, self.largeur // colonnes)
        lignes = []
        for y in range(0, self.hauteur - 2 * pas + 1, 2 * pas):
            ligne = ""
            for x in range(0, self.largeur - pas + 1, pas):
                somme = nombre = 0
                for dy in range(0, 2 * pas, max(1, pas // 3)):
                    debut = (y + dy) * self.largeur + x
                    morceau = self.pixels[debut : debut + pas]
                    somme += sum(morceau)
                    nombre += len(morceau)
                ligne += niveaux[min(9, (255 - somme // max(1, nombre)) * 10 // 256)]
            lignes.append(ligne.rstrip())
        return lignes


def part(zone: bytes, table: bytes) -> float:
    return zone.translate(table).count(1) / max(1, len(zone))


def places_dans_l_apk(apk: Path, nom: str) -> list[tuple[int, int]]:
    """Où commence et finit, dans l'APK, chaque bibliothèque de ce nom (une par processeur)."""
    places = []
    with zipfile.ZipFile(apk) as z, apk.open("rb") as f:
        for x in z.infolist():
            if x.filename.startswith("lib/") and nom in x.filename and x.compress_type == zipfile.ZIP_STORED:
                f.seek(x.header_offset + 26)  # longueurs du nom et du complément, dans l'en-tête local
                debut = x.header_offset + 30 + sum(struct.unpack("<HH", f.read(4)))
                places.append((debut, debut + x.file_size))
    return places


def difference(a: bytes, b: bytes) -> float:
    """La part des pixels qui ont changé de camp (papier ou encre) entre deux images."""
    if len(a) != len(b):
        return 1.0
    xor = int.from_bytes(a.translate(SOMBRE), "big") ^ int.from_bytes(b.translate(SOMBRE), "big")
    return xor.bit_count() / max(1, len(a))


# ---------------------------------------------------------------------------------------------
# logcat
# ---------------------------------------------------------------------------------------------


class Journal:
    """logcat, suivi en continu dans un fichier : rien n'est perdu, et le relire est immédiat."""

    TAMPONS = "main,system,crash"

    def __init__(self, adb: Adb, fichier: Path, renommees: set[str] = frozenset()):
        self.adb = adb
        self.fichier = fichier
        noms = "|".join(map(re.escape, sorted(renommees)))
        self.renommees = re.compile(rf"^(?:Caused by: )?(?:{noms})(?::|$)") if noms else None
        self.processus: subprocess.Popen | None = None
        self.position = 0
        self.reste = ""
        self.lignes: list[str] = []
        self.pids: set[int] = set()
        self.tolerees: list[str] = []

    def demarrer(self) -> None:
        self.adb.lancer("logcat", "-b", self.TAMPONS, "-c")
        self.fichier.touch()
        self.relancer()

    def relancer(self) -> None:
        if self.processus is not None and self.processus.poll() is None:
            return
        depuis = []
        if self.lignes and (m := re.match(r"\d\d-\d\d \d\d:\d\d:\d\d\.\d+", self.lignes[-1])):
            depuis = ["-T", m.group(0)]
        with self.fichier.open("ab") as sortie:
            self.processus = subprocess.Popen(
                [*self.adb.commande, "logcat", "-b", self.TAMPONS, "-v", "threadtime", *depuis],
                stdout=sortie,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )

    def arreter(self) -> None:
        if self.processus is not None and self.processus.poll() is None:
            self.processus.terminate()
            try:
                self.processus.wait(5)
            except subprocess.TimeoutExpired:
                self.processus.kill()

    def lire(self) -> list[str]:
        """Les lignes arrivées depuis la dernière lecture."""
        with self.fichier.open("rb") as f:
            f.seek(self.position)
            octets = f.read()
        self.position += len(octets)
        morceaux = (self.reste + octets.decode("utf-8", "replace")).split("\n")
        self.reste = morceaux.pop()
        nouvelles = [m.rstrip("\r") for m in morceaux]
        self.lignes += nouvelles
        self.relancer()
        return nouvelles

    def anomalies(self) -> list[str]:
        """Les lignes nouvelles qui montrent un plantage, un blocage ou une classe perdue de l'appli."""
        trouvees = []
        for ligne in self.lire():
            if m := DEPART_PROCESSUS.search(ligne):
                self.pids.add(int(m.group(1)))
            if f"ANR in {PAQUET}" in ligne or f">>> {PAQUET} <<<" in ligne:
                trouvees.append(ligne)
                continue
            if not (m := LIGNE_LOGCAT.match(ligne)) or int(m.group(1)) not in self.pids:
                continue
            message = m.group(5)
            if "FATAL EXCEPTION" in message or "Fatal signal" in message:
                trouvees.append(ligne)
            elif ERREURS_DE_COMPACTAGE.search(message) or (self.renommees and self.renommees.match(message)):
                (self.tolerees if TOLEREES.search(message) else trouvees).append(ligne)
        return trouvees

    def de_l_appli(self) -> list[str]:
        """Les lignes de l'appli, et celles du système qui parlent d'elle."""
        gardees = []
        for ligne in self.lignes:
            m = LIGNE_LOGCAT.match(ligne)
            if (m and int(m.group(1)) in self.pids) or PAQUET in ligne:
                gardees.append(ligne)
        return gardees


class Retraceur:
    """Rend les noms d'origine d'une trace compactée, avec le mapping.txt de la même construction."""

    def __init__(self, mapping: Path, outil: str | None = None):
        self.mapping = mapping
        self.outil = outil or self.chercher_outil()
        self.classes: dict[str, str] = {}  # nom du jour -> nom d'origine
        with mapping.open(encoding="utf-8") as f:
            for ligne in f:
                if ligne[0] not in " #" and (m := re.match(r"^(\S+) -> (\S+):$", ligne)):
                    self.classes[m.group(2)] = m.group(1)

    @staticmethod
    def chercher_outil() -> str | None:
        sdk = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or "/nulle-part")
        outils = sorted(sdk.glob("cmdline-tools/*/bin/retrace"))
        return str(outils[-1]) if outils else shutil.which("retrace")

    def renommees(self) -> set[str]:
        """Les noms du jour des exceptions qui trahissent un compactage trop agressif."""
        return {jour for jour, origine in self.classes.items() if jour != origine and EXCEPTIONS_RENOMMEES.match(origine)}

    def __call__(self, lignes: list[str]) -> list[str]:
        if not lignes:
            return lignes
        if self.outil:
            try:
                r = subprocess.run(
                    [self.outil, str(self.mapping)],
                    input="\n".join(lignes) + "\n",
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=False,
                )
                if r.returncode == 0 and r.stdout.strip():
                    lignes = [x for x in r.stdout.rstrip("\n").split("\n") if not x.startswith("Waiting for stack-trace")]
                else:
                    dire(f"(retrace a échoué : {r.stderr.strip()[-300:]})")
            except (OSError, subprocess.TimeoutExpired) as e:
                dire(f"(retrace n'a pas pu être lancé : {e})")
        return self.noms_de_classes(lignes)

    def noms_de_classes(self, lignes: list[str]) -> list[str]:
        """Au moins les noms de classes : si l'outil manque, et pour les « Caused by » qu'il laisse."""
        exception = re.compile(r"((?:: |Caused by: ))([\w$.]+)(?=:|$)")
        appel = re.compile(r"(\bat )([\w$.]+)(\.[\w$<>]+\()")

        def origine(m: re.Match) -> str:
            return m.group(1) + self.classes.get(m.group(2), m.group(2)) + (m.group(3) if m.re is appel else "")

        return [appel.sub(origine, exception.sub(origine, ligne)) for ligne in lignes]


# ---------------------------------------------------------------------------------------------
# Le NAS
# ---------------------------------------------------------------------------------------------


class Serveur:
    """Le vrai serveur Django, avec une base neuve de démonstration (ci/serveur_de_test.sh)."""

    def __init__(self, dossier: Path, python: str = sys.executable):
        self.dossier = dossier
        self.python = python
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.journal = dossier.parent / "serveur.log"
        self.processus: subprocess.Popen | None = None

    @property
    def adresse(self) -> str:
        return f"http://{HOTE_VU_DE_L_EMULATEUR}:{self.port}"

    @property
    def lien(self) -> str:
        """Le lien du QR code de la page Tablettes (contrat : contrats/appairage.json)."""
        return "partitions://appairer?" + urlencode({"v": 1, "code": CODE.replace("-", ""), "adresse": self.adresse})

    def demarrer(self) -> None:
        self.dossier.mkdir(parents=True, exist_ok=True)
        environnement = {**os.environ, "DOSSIER": str(self.dossier), "PYTHON": self.python}
        with self.journal.open("ab") as sortie:
            self.processus = subprocess.Popen(
                ["bash", str(SCRIPT_SERVEUR), str(self.port), CODE],
                stdout=sortie,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                env=environnement,
                start_new_session=True,
            )
        limite = time.monotonic() + 120
        while time.monotonic() < limite and self.processus.poll() is None:
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.5).close()
                return
            except OSError:
                time.sleep(0.25)
        raise Echec("Le serveur d'essai n'a pas démarré :\n" + "\n".join(self.fin_du_journal(60)))

    def arreter(self) -> None:
        if self.processus is None or self.processus.poll() is not None:
            return
        for signal_envoye in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(self.processus.pid, signal_envoye)
            except ProcessLookupError:
                break
            try:
                self.processus.wait(10)
                break
            except subprocess.TimeoutExpired:
                continue

    def lire(self, requete: str, *valeurs: object) -> list[tuple]:
        """Une lecture dans la base du serveur, sans jamais y écrire."""
        base = sqlite3.connect(f"file:{self.dossier}/donnees/base.sqlite3?mode=ro", uri=True, timeout=10)
        try:
            return base.execute(requete, valeurs).fetchall()
        finally:
            base.close()

    def annotations(self) -> set[str]:
        return {uuid for (uuid,) in self.lire("SELECT uuid FROM bibliotheque_annotation")}

    def erreurs_de_la_tablette(self) -> list[str]:
        """Ce que l'appli a noté comme erreur et envoyé au NAS : elle n'écrit pas dans logcat."""
        requete = "SELECT quand, message FROM synchro_journalappareil WHERE niveau = 'erreur' ORDER BY id"
        return [f"{quand} {message}" for quand, message in self.lire(requete)]

    def synchros_terminees(self) -> int:
        """
        Combien de synchronisations l'appli a menées au bout. Chacune se termine par l'envoi de son journal,
        puis par cette question : « y a-t-il une version plus récente de l'appli ? ».
        """
        return self.journal.read_text("utf-8", "replace").count('"GET /api/v1/application HTTP')

    def demandes_recues(self) -> int:
        """Tout ce que le NAS a reçu : zéro veut dire que le réseau de l'émulateur ne passe pas."""
        return len(re.findall(r'"[A-Z]+ /\S* HTTP/', self.journal.read_text("utf-8", "replace")))

    def erreurs_du_serveur(self) -> list[str]:
        lignes = self.journal.read_text("utf-8", "replace").splitlines()
        return [ligne for ligne in lignes if re.search(r'" 5\d\d \d+$|^Traceback', ligne)]

    def fin_du_journal(self, lignes: int = 40) -> list[str]:
        return self.journal.read_text("utf-8", "replace").splitlines()[-lignes:] if self.journal.is_file() else []


# ---------------------------------------------------------------------------------------------
# L'appli, telle qu'un musicien la touche
# ---------------------------------------------------------------------------------------------


class Appli:
    FICHIER_ECRAN = "/data/local/tmp/ecran-essai.xml"

    def __init__(self, adb: Adb, journal: Journal, fin: float, delais: float = 1):
        self.adb = adb
        self.journal = journal
        self.fin = fin  # heure (time.monotonic) à ne pas dépasser, tout compris
        self.delais = delais  # multiplie les délais (essais de ce script : un échec se voit sans attendre)
        self.pid: int | None = None  # le processus attendu ; None : l'appli n'a pas à tourner
        self.dernier_ecran: Ecran | None = None
        self.largeur, self.hauteur = 0, 0
        self.onglet = ""  # un onglet de la barre du bas (Ecran.sous_la_barre)

    # --- Lire l'écran ---

    def lire(self) -> Ecran | None:
        """L'écran du moment ; None si uiautomator n'a pas pu le lire (animation en cours, par exemple)."""
        f = self.FICHIER_ECRAN
        sortie = self.adb.coquille(f"rm -f {f}; uiautomator dump {f} 2>&1; cat {f} 2>/dev/null", delai=45)
        debut, fin = sortie.find("<?xml"), sortie.rfind("</hierarchy>")
        if debut < 0 or fin < 0:
            return None
        try:
            ecran = Ecran(sortie[debut : fin + len("</hierarchy>")])
        except ET.ParseError:
            return None
        if ecran.noeuds:
            self.dernier_ecran = ecran
        return ecran

    def image(self) -> Image:
        return Image(self.adb.lancer("exec-out", "screencap", octets=True))

    # --- Santé ---

    def verifier(self) -> None:
        """Le processus vit, c'est le même, et logcat ne montre rien d'anormal. Lève Plantage sinon."""
        pid = self.pid_courant()
        anomalies = self.journal.anomalies()
        if not anomalies and pid != self.pid:
            time.sleep(2)  # la trace peut arriver juste après la mort du processus
            anomalies = self.journal.anomalies()
        if anomalies:
            raise Plantage("logcat montre une erreur de l'appli :\n  " + "\n  ".join(anomalies[:6]))
        if pid != self.pid:
            raise Plantage(
                f"l'appli s'est arrêtée toute seule (processus {self.pid}, maintenant "
                f"{'aucun' if pid is None else pid}), sans trace dans logcat"
            )

    def pid_courant(self) -> int | None:
        # « fin » : la commande est allée au bout. Un émulateur trop chargé pour répondre n'est pas une
        # appli arrêtée.
        for _ in range(3):
            nombres = self.adb.coquille(f"pidof {PAQUET}; echo fin").split()
            if nombres and nombres[-1] == "fin":
                break
            time.sleep(1)
        else:
            raise Echec("l'émulateur ne répond plus : impossible de savoir si l'appli tourne encore")
        pid = int(nombres[0]) if nombres[0].isdigit() else None
        if pid is not None:
            self.journal.pids.add(pid)
        return pid

    def lancer(self) -> None:
        """Comme un toucher sur l'icône de l'appli."""
        self.adb.coquille(
            f"am start -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -n {ACTIVITE}", obligatoire=True, delai=60
        )
        self.attendre_processus()

    def attendre_processus(self) -> None:
        limite = time.monotonic() + 30
        while (pid := self.pid_courant()) is None:
            if anomalies := self.journal.anomalies():
                raise Plantage("l'appli plante au démarrage :\n  " + "\n  ".join(anomalies[:6]))
            if time.monotonic() > limite:
                raise Echec("l'appli n'a pas démarré")
            time.sleep(0.3)
        self.pid = pid

    def arreter_de_force(self) -> None:
        self.pid = None
        self.adb.coquille(f"am force-stop {PAQUET}", obligatoire=True)

    # --- Attendre ---

    def attendre(self, quoi: str, condition, delai: float = 30):
        """Relit l'écran jusqu'à ce que `condition(ecran)` rende une valeur ; échoue après `delai` secondes."""
        limite = min(time.monotonic() + delai * self.delais, self.fin)
        illisibles = 0
        while True:
            ecran = self.lire()
            if ecran is None:
                illisibles += 1
            elif resultat := condition(ecran):
                return resultat
            self.verifier()  # d'abord : si c'est l'appli qui est bloquée, l'essai échoue ici
            if ecran is not None:
                self.ecarter_fenetre_d_erreur(ecran)
            if time.monotonic() > limite:
                if self.fin <= time.monotonic():
                    raise Echec(f"l'essai dépasse sa durée maximale en attendant {quoi}")
                precision = f" (écran illisible {illisibles} fois)" if illisibles else ""
                raise Echec(f"{quoi} n'est pas apparu en {delai:.0f} s{precision}")
            time.sleep(0.2)

    def ecarter_fenetre_d_erreur(self, ecran: Ecran) -> None:
        """
        « System UI isn't responding » : au démarrage, un émulateur lent peut l'afficher par-dessus tout,
        pour une autre appli que la nôtre. On touche « Wait » (ou « Close app »), comme une personne.
        """
        boutons = {n.identifiant: n for n in ecran.noeuds if n.identifiant.startswith("android:id/aerr_") and n.surface > 0}
        bouton = boutons.get("android:id/aerr_wait") or boutons.get("android:id/aerr_close")
        if bouton is not None:
            dire(f"    (fenêtre d'erreur d'Android écartée : {' / '.join(ecran.textes()[:4])})")
            self.toucher(*bouton.centre)

    def attendre_vrai(self, quoi: str, condition, delai: float = 30):
        """Comme `attendre`, pour une condition qui ne lit pas les textes de l'écran."""
        limite = min(time.monotonic() + delai * self.delais, self.fin)
        while not (resultat := condition()):
            self.verifier()
            if time.monotonic() > limite:
                raise Echec(f"{quoi} : rien au bout de {delai:.0f} s")
            time.sleep(0.5)
        return resultat

    def voir(self, texte: str, delai: float = 30, contient: bool = False, defiler: bool = True) -> Noeud:
        """
        Attend un texte ; s'il n'est pas là, ou s'il est sous la barre du bas (le toucher ouvrirait un onglet),
        fait défiler l'écran jusqu'en bas, puis jusqu'en haut.
        """
        etat = {"lectures": 0, "sens": 1, "avant": None}

        def condition(ecran: Ecran) -> Noeud | None:
            zone = ecran.zone_defilable() if defiler else None
            noeud = ecran.trouver(texte, contient)
            if noeud and (zone is None or not ecran.sous_la_barre(noeud, self.onglet)):
                return noeud
            etat["lectures"] += 1
            if zone is None or etat["lectures"] < 2 or ecran.paquets() != {PAQUET}:
                return None
            textes = ecran.textes()
            if textes == etat["avant"]:
                if noeud:
                    return noeud  # la page ne va pas plus loin
                etat["sens"] = -etat["sens"]
            etat["avant"] = textes
            x = (zone.gauche + zone.droite) // 2
            loin, pres = zone.haut + (zone.bas - zone.haut) * 3 // 4, zone.haut + (zone.bas - zone.haut) // 4
            depart, arrivee = (loin, pres) if etat["sens"] > 0 else (pres, loin)
            self.adb.coquille(f"input swipe {x} {depart} {x} {arrivee} 500")
            return None

        return self.attendre(f"« {texte} »", condition, delai)

    # --- Toucher ---

    def toucher(self, x: int, y: int) -> None:
        self.adb.coquille(f"input tap {x} {y}", obligatoire=True)

    def toucher_fraction(self, x: float, y: float) -> None:
        self.toucher(int(self.largeur * x), int(self.hauteur * y))

    def touche(self, code: int) -> None:
        """Une vraie touche de clavier : c'est ce qu'envoie une pédale Bluetooth."""
        self.adb.coquille(f"input keyevent {code}", obligatoire=True)

    def toucher_texte(self, texte: str, puis, quoi: str, delai: float = 30):
        """
        Touche `texte`, puis attend `puis(ecran)`. Si, plusieurs secondes après, le texte est toujours là,
        le touche de nouveau, où qu'il soit : sur un émulateur lent, un toucher donné pendant que l'écran se
        dessine peut se perdre, ou tomber à côté si l'écran a bougé entre sa lecture et le toucher (un
        bandeau qui arrive pendant la synchronisation). Un musicien toucherait aussi une seconde fois.
        """
        noeud = self.voir(texte)
        if not noeud.actif:
            noeud = self.attendre(f"« {texte} » actif", lambda e: (n := e.trouver(texte)) and n.actif and n)
        self.toucher(*noeud.centre)
        etat = {"dernier": time.monotonic()}

        def condition(ecran: Ecran):
            if resultat := puis(ecran):
                return resultat
            encore = ecran.trouver(texte)
            if encore and encore.actif and time.monotonic() - etat["dernier"] > min(8, delai * self.delais / 3):
                dire(f"    (« {texte} » touché une seconde fois : le premier toucher n'a rien donné)")
                self.toucher(*encore.centre)
                etat["dernier"] = time.monotonic()
            return None

        return self.attendre(quoi, condition, delai)


def montre(texte: str, contient: bool = False):
    """Condition d'attente : ce texte est affiché."""
    return lambda ecran: ecran.trouver(texte, contient)


# ---------------------------------------------------------------------------------------------
# Le parcours du musicien
# ---------------------------------------------------------------------------------------------


class Parcours:
    def __init__(self, appli: Appli, serveur: Serveur, apk: Path, textes: Textes):
        self.appli = appli
        self.adb = appli.adb
        self.serveur = serveur
        self.apk = apk
        self.t = textes
        appli.onglet = textes("accueil_onglet_accueil")
        self.etape = "préparation"
        self.durees: list[tuple[str, float]] = []

    ETAPES = (
        ("Installation de l'APK", "installer"),
        ("Premier lancement", "premier_lancement"),
        ("Liaison au NAS par le lien du QR code", "relier"),
        ("Réglages du premier lancement", "choisir_reglages"),
        ("Apprentissage de la pédale", "apprendre_pedale"),
        ("Première synchronisation", "premiere_synchro"),
        ("Bibliothèque", "bibliotheque"),
        ("Lecture, page rendue et pédale", "lire_partition"),
        ("Annotation, reçue par le NAS", "annoter"),
        ("Setlist", "jouer_setlist"),
        ("Réglages", "reglages"),
        ("Lecture d'un QR code (appareil photo)", "scanner"),
        ("Encre du stylet (Jetpack Ink)", "verifier_encre"),
        ("Aide", "aide"),
        ("Arrière-plan et retour", "arriere_plan"),
        ("Rien d'anormal noté par l'appli ni par le NAS", "bilan_du_nas"),
        ("Arrêt forcé puis relance, NAS éteint", "relancer_sans_nas"),
        ("Geste de la tête (caméra frontale)", "geste_de_la_tete"),
    )

    def suivre(self) -> None:
        for numero, (nom, methode) in enumerate(self.ETAPES, 1):
            self.etape = f"{numero}/{len(self.ETAPES)} {nom}"
            dire(f"[{self.etape}]")
            depart = time.monotonic()
            getattr(self, methode)()
            self.appli.verifier()
            duree = time.monotonic() - depart
            self.durees.append((nom, duree))
            dire(f"    réussi en {duree:.0f} s")

    # --- Préparation ---

    def installer(self) -> None:
        a = self.adb
        # Selon la version d'Android, l'émulateur se reconnaît à l'une ou l'autre de ces propriétés.
        proprietes = a.coquille("getprop ro.boot.qemu; getprop ro.kernel.qemu; getprop ro.hardware").split()
        if not {"1", "ranchu", "goldfish"} & set(proprietes):
            raise Echec("ce n'est pas un émulateur : l'essai refuse d'installer l'appli (il l'effacerait d'abord)")
        # Rien ne doit couvrir l'appli : ni « Affichage en plein écran » d'Android, ni les fenêtres
        # d'erreur des autres applis de l'émulateur (celles de l'appli se voient dans logcat).
        a.coquille("settings put secure immersive_mode_confirmations confirmed; settings put global hide_error_dialogs 1")
        # L'écran ne doit pas s'éteindre pendant une longue attente (une minute, par défaut).
        a.coquille("settings put system screen_off_timeout 1800000; svc power stayon true")
        # Comme une tablette à la maison : en Wi-Fi seulement. Sur le réseau mobile simulé, l'appli laisserait,
        # à raison, les partitions attendre le Wi-Fi (architecture §12.4).
        a.coquille("svc data disable")
        self.regler_ecran()
        memoire = a.coquille("getprop dalvik.vm.heapgrowthlimit; getprop dalvik.vm.heapsize; grep MemTotal /proc/meminfo")
        dire(f"    mémoire : {' / '.join(memoire.split()) or 'inconnue'}")  # utile si l'appli en manque
        a.coquille("input keyevent 224; wm dismiss-keyguard")
        if PAQUET in a.coquille(f"pm list packages {PAQUET}"):
            a.lancer("uninstall", PAQUET, delai=60)
        a.lancer("install", str(self.apk), delai=180, obligatoire=True)
        infos = a.coquille(f"dumpsys package {PAQUET}")
        nom, code = re.search(r"versionName=(\S+)", infos), re.search(r"versionCode=(\d+)", infos)
        if not nom or not code:
            raise Echec("Android ne connaît pas l'appli après l'installation")
        self.version = f"Version {nom.group(1)} ({code.group(1)})"
        if re.search(r"(?:pkgFlags|flags)=\[[^\]]*\bDEBUGGABLE\b", infos):
            raise Echec("l'APK installé est débogable : ce n'est pas la variante publiée")
        abi = re.search(r"primaryCpuAbi=(\S+)", infos)
        dire(f"    {self.version}, architecture {abi.group(1) if abi else 'inconnue'}")

    def regler_ecran(self) -> None:
        """Un écran de tablette en portrait (640 dp de large), quel que soit l'émulateur."""
        m = re.search(r"Physical size: (\d+)x(\d+)", self.adb.coquille("wm size"))
        if not m:
            raise Echec("la taille de l'écran de l'émulateur est introuvable")
        largeur, hauteur = int(m.group(1)), int(m.group(2))
        facteur = 2 if largeur < 640 else 1  # Android n'accepte pas beaucoup plus que le double
        self.appli.largeur, self.appli.hauteur = largeur * facteur, hauteur * facteur
        densite = max(120, min(self.appli.largeur, self.appli.hauteur) * 160 // 640)
        self.adb.coquille(f"wm size {self.appli.largeur}x{self.appli.hauteur}; wm density {densite}")
        dire(f"    écran {self.appli.largeur} x {self.appli.hauteur}, {densite} ppp")

    # --- Premier lancement (architecture §12.11) ---

    def premier_lancement(self) -> None:
        t, appli = self.t, self.appli
        appli.lancer()
        appli.voir(t("premierlancement_bienvenue_relier"), delai=90)
        appli.toucher_texte(t("premierlancement_commencer"), montre(t("appairage_relier")), "l'écran de liaison au NAS")

    def relier(self) -> None:
        """Le lien du QR code, ouvert comme le fait l'appareil photo d'Android, pré-remplit l'écran."""
        t, appli = self.t, self.appli
        self.adb.coquille(f"am start -a android.intent.action.VIEW -d '{self.serveur.lien}' {PAQUET}", obligatoire=True, delai=60)
        appli.attendre("l'adresse du NAS pré-remplie par le lien", montre(self.serveur.adresse))
        relier = (t("appairage_relier"), montre(t("premierlancement_deja_relie")), "« Cette tablette est reliée au NAS »", 45)
        try:
            appli.toucher_texte(*relier)
        except Plantage:
            raise
        except Echec:
            if self.serveur.demandes_recues():
                raise
            self.relancer_le_wifi()
            try:
                appli.toucher_texte(*relier)
            except Plantage:
                raise
            except Echec as e:
                raise Echec(f"{e} ; le NAS n'a reçu aucune demande de l'émulateur, même après avoir relancé son Wi-Fi") from e
        tablettes = self.serveur.lire("SELECT nom FROM synchro_appareil")
        if len(tablettes) != 1:
            raise Echec(f"le NAS connaît {len(tablettes)} tablette(s) au lieu d'une")

    def relancer_le_wifi(self) -> None:
        """
        Il arrive que le Wi-Fi simulé démarre sans rien laisser passer : l'appli dit, à raison, que le NAS ne
        répond pas. Une seule relance, et seulement si le NAS n'a rien reçu : un défaut de l'appli reste un échec.
        """
        essai = self.adb.coquille(f"ping -c 2 -W 2 {HOTE_VU_DE_L_EMULATEUR}").strip().splitlines()
        dire(f"::warning::Le NAS n'a reçu aucune demande : Wi-Fi de l'émulateur relancé (ping : {essai[-1] if essai else 'aucune réponse'})")
        self.adb.coquille("svc wifi disable; sleep 3; svc wifi enable")

    def choisir_reglages(self) -> None:
        t, appli = self.t, self.appli
        continuer = t("premierlancement_continuer")
        appli.toucher_texte(continuer, montre(t("premierlancement_liseuse_non")), "la question de la liseuse")
        appli.toucher(*appli.voir(t("premierlancement_liseuse_non")).centre)
        appli.toucher_texte(continuer, montre(t("premierlancement_etape_perimetre")), "le choix des partitions gardées")
        appli.toucher_texte(continuer, montre(t("premierlancement_npd_question")), "l'étape « Ne pas déranger »")
        plus_tard = t("premierlancement_plus_tard")
        appli.toucher_texte(plus_tard, montre(t("premierlancement_batterie_question")), "l'étape « Batterie »")
        appli.toucher_texte(plus_tard, montre(t("premierlancement_pedale_question")), "l'étape « Pédale »")

    def apprendre_pedale(self) -> None:
        t, appli = self.t, self.appli
        appli.toucher_texte(t("premierlancement_pedale_apprendre"), montre(t("tournepage_pedale_pas_a_pas")), "l'écran de la pédale")
        appli.toucher_texte(t("tournepage_pedale_pas_a_pas"), montre(t("tournepage_assistant_etape", 1)), "la 1re étape de l'assistant")
        appli.touche(TOUCHE_PAGE_SUIVANTE)
        appli.attendre("la 2e étape de l'assistant", montre(t("tournepage_assistant_etape", 2)))
        appli.touche(TOUCHE_PAGE_PRECEDENTE)
        appli.attendre("« Votre pédale est prête »", montre(t("tournepage_assistant_pret")))
        appli.toucher_texte(t("tournepage_assistant_terminer"), montre(t("tournepage_pedale_touches")), "les touches apprises")
        appli.touche(TOUCHE_RETOUR)
        appli.attendre("le retour au premier lancement", montre(t("premierlancement_pedale_question")))

    def premiere_synchro(self) -> None:
        t, appli = self.t, self.appli
        ouvrir = t("synchro_ouvrir_bibliotheque")
        appli.toucher_texte(t("premierlancement_vers_synchro"), montre(ouvrir), "la fin de la première synchronisation", 120)
        appli.voir(t("synchro_terminee_titre"), delai=10)
        appli.toucher_texte(ouvrir, montre(t("accueil_onglet_plus")), "la bibliothèque")

    # --- Bibliothèque et lecture ---

    def bibliotheque(self) -> None:
        """« Plus » dit à qui est la tablette, et que la synchronisation est faite."""
        a_jour = self.t("accueil_synchro_a_jour", "").strip()
        self.ouvrir_plus()
        self.appli.voir(COMPTE)
        self.appli.attendre(f"« {a_jour} »", lambda e: e.motif(rf"^{re.escape(a_jour)} \d"), 45)
        self.montrer_oeuvre()

    def montrer_oeuvre(self) -> None:
        """« Morceaux » (barre du bas), jusqu'à la ligne de l'œuvre (en faisant défiler la liste)."""
        appli, rubrique = self.appli, self.t("accueil_onglet_morceaux")
        appli.toucher(*appli.voir(rubrique).centre)
        try:
            appli.voir(OEUVRE)
        except Plantage:
            raise
        except Echec:
            dire(f"    (« {rubrique} » touché une seconde fois : « {OEUVRE} » n'est pas dans la liste)")
            appli.toucher(*appli.voir(rubrique).centre)
            appli.voir(OEUVRE, delai=60)

    def ouvrir_lecteur(self, texte: str) -> None:
        """
        Touche `texte`, qui ouvre le lecteur. Il s'ouvre avec sa barre d'outils, posée sur le repère
        « p. 1/3 » (Android ne voit pas un texte entièrement couvert) : on la cache pour voir la page.
        """
        self.appli.toucher_texte(texte, montre(self.t("lecture_fermer")), "le lecteur", 45)
        self.basculer_barre(visible=False)

    def basculer_barre(self, visible: bool) -> None:
        """Montre ou cache la barre du lecteur, par un toucher au milieu de la page."""
        fermer = self.t("lecture_fermer")
        etat = {"dernier": float("-inf")}

        def condition(ecran: Ecran) -> bool:
            if bool(ecran.trouver(fermer)) == visible:
                return True
            if time.monotonic() - etat["dernier"] > 8:
                self.appli.toucher_fraction(0.5, 0.6)
                etat["dernier"] = time.monotonic()
            return False

        self.appli.attendre("la barre du lecteur" if visible else "la page sans la barre du lecteur", condition)

    def ouvrir_oeuvre(self) -> int:
        """Ouvre ma partie de l'œuvre ; rend la page affichée (celle où l'on s'était arrêté)."""
        self.ouvrir_lecteur(OEUVRE)
        repere = self.appli.attendre("le repère de page du lecteur", lambda e: e.motif(rf"\bp\. (\d+)/{PAGES}$"))
        return int(repere.group(1))

    def attendre_page(self, page: int, pages: int = PAGES) -> None:
        self.appli.attendre(f"la page {page}", montre(self.t("lecture_page_sur", page, pages), contient=True), 20)

    def page_rendue(self) -> bytes:
        """Attend une vraie partition à l'écran : du papier clair et de l'encre, pas une page vide."""
        etat = {"mesure": ""}

        def rendue():
            try:
                zone = self.appli.image().page()
            except ValueError as e:
                etat["mesure"] = str(e)
                return None
            clair, sombre = part(zone, CLAIR), part(zone, SOMBRE)
            etat["mesure"] = f"{clair:.1%} de papier, {sombre:.2%} d'encre"
            return zone if clair > 0.5 and sombre > 0.004 else None

        try:
            zone = self.appli.attendre_vrai("la page n'est pas dessinée", rendue, 20)
        except Plantage:
            raise
        except Echec as e:
            raise Echec(f"{e} ({etat['mesure']})") from None
        dire(f"    page dessinée : {etat['mesure']}")
        return zone

    def tourner(self, touche: int, page: int) -> bytes:
        self.appli.touche(touche)
        self.attendre_page(page)
        return self.page_rendue()

    def lire_partition(self) -> None:
        if (page := self.ouvrir_oeuvre()) != 1:
            raise Echec(f"la partition s'ouvre à la page {page}, pas à la première")
        self.page_rendue()
        # La pédale, dans les deux sens ; l'image doit changer avec la page.
        page_2 = self.tourner(TOUCHE_PAGE_SUIVANTE, 2)
        page_1 = self.tourner(TOUCHE_PAGE_PRECEDENTE, 1)
        ecart = difference(page_1, page_2)
        if ecart < 0.002:
            raise Echec(f"les pages 1 et 2 ont la même image ({ecart:.2%} de différence)")
        # Et le doigt, sur le bord droit.
        self.appli.toucher_fraction(0.9, 0.6)
        self.attendre_page(2)

    def annoter(self) -> None:
        """Un trait au doigt, enregistré, puis reçu par le NAS quand on ferme la partition."""
        t, appli = self.t, self.appli
        avant = self.serveur.annotations()
        self.basculer_barre(visible=True)
        annuler = t("annotations_annuler")
        appli.toucher_texte(t("lecture_annoter"), montre(t("annotations_aide_stylo")), "la barre des annotations")
        l, h = appli.largeur, appli.hauteur
        self.adb.coquille(f"input swipe {l * 3 // 10} {h * 6 // 10} {l * 7 // 10} {h * 7 // 10} 600", obligatoire=True)
        appli.attendre("le trait enregistré (« Annuler » devient actif)", lambda e: (n := e.trouver(annuler)) and n.actif, 20)
        fini = lambda e: not e.trouver(t("annotations_aide_stylo"))  # noqa: E731
        appli.toucher_texte(t("annotations_terminer"), fini, "la fin des annotations")
        self.fermer_partition()
        nouvelles = appli.attendre_vrai("l'annotation n'arrive pas au NAS", lambda: self.serveur.annotations() - avant, 45)
        dire(f"    {len(nouvelles)} annotation reçue par le NAS")

    def fermer_partition(self) -> None:
        self.basculer_barre(visible=True)
        fermer = self.t("lecture_fermer")
        self.appli.toucher_texte(fermer, lambda e: not e.trouver(fermer) and not e.motif(r"\bp\. \d+/\d+$"), "la sortie du lecteur")

    # --- Les autres écrans ---

    def jouer_setlist(self) -> None:
        t, appli = self.t, self.appli
        appli.toucher_texte(t("accueil_onglet_setlists"), montre(t("setlists_nouvelle")), "la liste des setlists")
        appli.toucher_texte(SETLIST, montre(t("setlists_jouer")), "la setlist")
        appli.voir(t("setlists_prete"), delai=10, defiler=False)
        self.ouvrir_lecteur(t("setlists_jouer"))
        repere = appli.attendre("le premier morceau", lambda e: e.motif(r"^1/(\d+)\b"))
        self.page_rendue()
        # La pédale enchaîne sur le morceau suivant après la dernière page.
        for _ in range(PAGES + 1):
            page = appli.attendre("le repère de la setlist", lambda e: e.motif(r"^(\d+)/\d+\b.*"))
            if page.group(1) != "1":
                break
            appli.touche(TOUCHE_PAGE_SUIVANTE)
            appli.attendre("la page suivante", lambda e, vue=page: (m := e.motif(r"^(\d+)/\d+\b.*")) and m.group(0) != vue.group(0))
        appli.attendre("le deuxième morceau", montre(f"2/{repere.group(1)}", contient=True), 10)
        self.fermer_partition()
        self.revenir_a_la_bibliotheque()

    def revenir_a_la_bibliotheque(self) -> None:
        """Le geste « retour », jusqu'à la bibliothèque (cinq fois au plus)."""
        # La barre du bas n'existe que là ; « Bibliothèque » pourrait être cité ailleurs.
        ici = montre(self.t("accueil_onglet_plus"))
        # Pendant « Chargement… », la barre est déjà là, mais pas ce qu'on va y chercher.
        charge = montre("Chargement…")
        for _ in range(5):
            ecran = self.appli.attendre("un écran de l'appli", lambda e: e if PAQUET in e.paquets() and not charge(e) else None)
            if ici(ecran):
                return
            self.appli.touche(TOUCHE_RETOUR)
            avant = ecran.textes()
            self.appli.attendre("l'écran d'avant", lambda e, avant=avant: e.textes() != avant, 15)
        self.appli.attendre("la bibliothèque", ici, 10)

    def ouvrir_plus(self) -> None:
        """« Plus » (barre du bas) : la synchronisation, les réglages, l'aide."""
        self.appli.toucher_texte(self.t("accueil_onglet_plus"), montre("Synchronisation"), "la page « Plus »")

    def reglages(self) -> None:
        appli = self.appli
        self.ouvrir_plus()
        appli.toucher_texte("À propos", montre(self.version), f"« {self.version} »")
        appli.touche(TOUCHE_RETOUR)
        appli.attendre("la page « Plus »", montre(self.t("accueil_onglet_plus")))

    def scanner(self) -> None:
        """L'aperçu de l'appareil photo et la lecture des QR codes (CameraX et ML Kit)."""
        t, appli = self.t, self.appli
        appli.toucher_texte("Synchronisation", montre(t("etat_synchroniser")), "la page « Synchronisation »")
        appli.toucher_texte(t("etat_relier"), montre(t("appairage_relier")), "l'écran de liaison au NAS")
        if self.adb.coquille("pm has-feature android.hardware.camera.any").strip() == "false":
            dire("::warning::Cet émulateur n'a pas d'appareil photo : la lecture d'un QR code n'a pas été essayée.")
            self.revenir_a_la_bibliotheque()
            return
        # L'autorisation, comme si la personne l'avait donnée : la fenêtre est celle d'Android, pas la nôtre.
        self.adb.coquille(f"pm grant {PAQUET} android.permission.CAMERA", obligatoire=True)
        appli.verifier()
        fermer = t("appairage_scanner_fermer")
        appli.toucher_texte(t("appairage_scanner"), montre(fermer), "l'aperçu de l'appareil photo")
        # Une caméra qui ne démarre pas ne fait pas planter l'appli (la saisie à la main reste possible) :
        # il faut donc une preuve qu'Android l'a bien ouverte pour elle.
        try:
            appli.attendre_vrai("l'appareil photo ne s'ouvre pas", self.camera_ouverte, 60)
        except Plantage:
            raise
        except Echec:
            if self.nombre_de_cameras() != 0:
                raise
            dire("::warning::Android annonce un appareil photo, mais n'en a aucun à donner : lecture d'un QR code non essayée.")
            self.revenir_a_la_bibliotheque()
            return
        dire("    appareil photo ouvert par l'appli")
        # ML Kit ne charge sa bibliothèque native qu'à la première image.
        self.verifier_bibliotheque("libbarhopper", "le lecteur de QR codes")
        appli.toucher_texte(fermer, montre(t("appairage_scanner")), "la fermeture de l'appareil photo")
        self.revenir_a_la_bibliotheque()

    def camera_ouverte(self) -> bool:
        etat = self.adb.coquille("dumpsys media.camera")
        return bool(re.search(rf"CONNECT device .*{re.escape(PAQUET)}|Client Package Name: {re.escape(PAQUET)}", etat))

    def nombre_de_cameras(self) -> int | None:
        m = re.search(r"Number of camera devices: (\d+)", self.adb.coquille("dumpsys media.camera"))
        return int(m.group(1)) if m else None

    def verifier_bibliotheque(self, nom: str, role: str) -> None:
        """
        L'appli attrape l'erreur quand une de ses bibliothèques natives ne se charge pas, et continue sans
        elle : rien à l'écran ne le dirait. Deux preuves possibles : la bibliothèque est dans la mémoire de
        l'appli, ou Android a noté son chargement dans logcat (« nativeloader » ; celui d'Android 14 ne le fait
        pas). Si l'une des deux se lit et que la bibliothèque n'y est pas, c'est un échec ; si aucune ne se lit,
        on ne peut rien conclure.
        """
        chargements = lambda: [m.groups() for x in self.appli.journal.de_l_appli() if (m := CHARGEMENT.search(x))]  # noqa: E731
        preuve = lambda: [r for so, r in chargements() if nom in so] or (["ok"] if self.en_memoire(nom) else [])  # noqa: E731
        try:
            reponse = self.appli.attendre_vrai(f"{role} ne démarre pas ({nom} n'est jamais chargée)", preuve, 20)
        except Plantage:
            raise
        except Echec:
            if any(PAQUET in so for so, _ in chargements()) or self.en_memoire(nom) is not None:
                raise
            dire(f"::warning::Ni logcat ni la mémoire de l'appli ne se lisent : rien ne prouve que {role} démarre ({nom}).")
            return
        if "ok" not in reponse:
            raise Echec(f"{role} ne démarre pas : Android n'a pas pu charger {nom} ({reponse[0]})")
        dire(f"    {role} : {nom} chargée")

    def en_memoire(self, nom: str) -> bool | None:
        """La bibliothèque est-elle chargée par l'appli ? None si sa mémoire ne se lit pas (il faut un émulateur « root »)."""
        cartes = [x.split(maxsplit=5) for x in self.adb.coquille(f"su 0 cat /proc/{self.appli.pid_courant()}/maps").splitlines()]
        cartes = [x for x in cartes if len(x) == 6 and PAQUET in x[5]]
        if not cartes:
            return None
        # Android lit les bibliothèques sans les sortir de l'APK : la mémoire dit alors « base.apk » et un endroit.
        places = places_dans_l_apk(self.apk, nom)
        return any(nom in x[5] or any(debut <= int(x[2], 16) < fin for debut, fin in places) for x in cartes)

    def verifier_encre(self) -> None:
        """
        Le trait de l'étape « Annotation » est passé par Jetpack Ink. S'il ne démarre pas, l'appli dessine le
        trait elle-même : l'annotation arrive au NAS, mais l'écriture perd sa réactivité.
        """
        self.verifier_bibliotheque("libink.so", "l'encre du stylet")

    def aide(self) -> None:
        appli = self.appli
        self.ouvrir_plus()
        appli.toucher_texte("Aide", montre("Bien démarrer"), "la liste des sujets d'aide")
        appli.toucher_texte("Utiliser une pédale tourne-page", montre("Une pédale Bluetooth", contient=True), "la page d'aide")
        appli.voir("Pendant la lecture")
        self.revenir_a_la_bibliotheque()

    def arriere_plan(self) -> None:
        appli = self.appli
        avant = self.serveur.synchros_terminees()
        appli.touche(TOUCHE_ACCUEIL)
        appli.attendre("l'écran d'accueil d'Android", lambda e: e.noeuds and PAQUET not in e.paquets())
        time.sleep(1.5)  # une appli qui revient en moins de 0,7 s n'est pas partie (ProcessLifecycleOwner)
        appli.lancer()
        appli.attendre("la bibliothèque, au retour", montre(self.t("accueil_onglet_plus")))
        # Au retour, l'appli se synchronise, et envoie ce qu'elle a noté dans son journal depuis la dernière
        # fois : sans cette attente, l'étape suivante pourrait ne pas voir une erreur toute récente.
        appli.attendre_vrai("la synchronisation du retour ne se termine pas", lambda: self.serveur.synchros_terminees() > avant, 60)

    def bilan_du_nas(self) -> None:
        if erreurs := self.serveur.erreurs_de_la_tablette():
            raise Echec("l'appli a noté des erreurs dans son journal, envoyé au NAS :\n  " + "\n  ".join(erreurs[:10]))
        if erreurs := self.serveur.erreurs_du_serveur():
            raise Echec("le serveur a répondu par une erreur interne :\n  " + "\n  ".join(erreurs[:10]))

    def relancer_sans_nas(self) -> None:
        """Le NAS est éteint : la tablette garde tout, et la pédale marche encore (règle d'or 4)."""
        t, appli = self.t, self.appli
        self.serveur.arreter()
        appli.arreter_de_force()
        appli.lancer()
        appli.attendre("le bandeau « NAS éteint »", montre(t("bibliotheque_nas_injoignable")), 90)
        self.ouvrir_plus()
        appli.voir(COMPTE)
        self.montrer_oeuvre()
        page = self.ouvrir_oeuvre()
        self.page_rendue()
        if page < PAGES:
            self.tourner(TOUCHE_PAGE_SUIVANTE, page + 1)
        else:
            self.tourner(TOUCHE_PAGE_PRECEDENTE, page - 1)

    def geste_de_la_tete(self) -> None:
        """
        Le lecteur avec la caméra frontale et la recherche de visages de ML Kit : R8 en avait retiré une
        pièce, et l'appli plantait en ouvrant une partition. En dernier : la caméra reste allumée ensuite.
        """
        t, appli = self.t, self.appli
        self.fermer_partition()
        self.revenir_a_la_bibliotheque()
        if self.adb.coquille("pm has-feature android.hardware.camera.front").strip() == "false":
            dire("::warning::Cet émulateur n'a pas de caméra frontale : le geste de la tête n'a pas été essayé.")
            return
        self.adb.coquille(f"pm grant {PAQUET} android.permission.CAMERA", obligatoire=True)
        self.ouvrir_plus()
        appli.toucher_texte("Tourne-page", montre(t("tournepage_pedale_pas_a_pas")), "la rubrique « Tourne-page »")
        reglage = t("tournepage_tete_reglage")
        appli.toucher_texte(reglage, lambda e: (n := e.trouver(reglage)) and n.coche, "le geste de la tête activé")
        self.revenir_a_la_bibliotheque()
        self.montrer_oeuvre()
        self.ouvrir_lecteur(OEUVRE)
        # Une caméra frontale qui ne part pas ne fait pas planter l'appli : la pédale et le doigt suffisent.
        try:
            appli.attendre("« Caméra active » dans le lecteur", montre(t("tournepage_camera_active")), 45)
        except Plantage:
            raise
        except Echec:
            if (self.nombre_de_cameras() or 0) >= 2:
                raise
            dire("::warning::Android annonce une caméra frontale, mais n'en a pas à donner : geste de la tête essayé sans image.")
            return
        self.verifier_bibliotheque("libface_detector", "la recherche de visages")

    # --- Quand ça échoue ---

    def expliquer(self, echec: BaseException, retracer: Retraceur) -> None:
        """Tout ce qu'il faut pour comprendre, dans le journal du job."""
        journal = self.appli.journal
        cause = str(echec) or type(echec).__name__
        premiere = cause.splitlines()[0]
        dire()
        dire(f"::error::Appli publiée : échec à l'étape « {self.etape} » : {premiere}")
        dire(cause)

        def section(titre: str, contenu) -> None:
            dire(f"::group::{titre}")
            try:
                for ligne in contenu() or ["(rien)"]:
                    dire(ligne)
            except Exception as e:  # noqa: BLE001 : un diagnostic incomplet vaut mieux qu'aucun.
                dire(f"(illisible : {type(e).__name__} {e})")
            dire("::endgroup::")

        def ecran_du_moment() -> list[str]:
            ecran = self.appli.lire()
            if ecran and ecran.noeuds:
                return [f"Applis à l'écran : {', '.join(sorted(ecran.paquets()))}", *ecran.textes()]
            ancien = self.appli.dernier_ecran
            return ["(écran illisible maintenant ; dernier écran lu :)", *(ancien.textes() if ancien else [])]

        def lignes_logcat() -> list[str]:
            time.sleep(1)
            journal.lire()
            return journal.de_l_appli()

        def erreurs() -> list[str]:
            """Les traces de l'appli : ses lignes d'erreur et d'avertissement, plantages compris."""
            lignes = lignes_logcat()
            graves = [x for x in lignes if (m := LIGNE_LOGCAT.match(x)) and m.group(3) in "EF" or "System.err" in x]
            return retracer(graves[-250:])

        if isinstance(echec, Plantage):
            section("Trace du plantage (noms d'origine)", erreurs)
        section("Textes à l'écran", ecran_du_moment)
        section("Aperçu de l'écran", lambda: self.appli.image().apercu())
        if not isinstance(echec, Plantage):
            section("Erreurs de l'appli dans logcat (noms d'origine)", erreurs)
        section("Fin de logcat, appli seulement (noms d'origine)", lambda: retracer(lignes_logcat()[-250:]))
        if any(f"ANR in {PAQUET}" in ligne for ligne in journal.lignes):
            commande = "su 0 sh -c 'head -n 120 $(ls -t /data/anr/anr_* | head -n 1)'"
            section("Appli bloquée : ce que faisait chaque fil", lambda: retracer(self.adb.coquille(commande).splitlines()))
        section(
            "Pourquoi l'appli s'est arrêtée, d'après Android",
            lambda: self.adb.coquille(f"dumpsys activity exit-info {PAQUET}").splitlines()[:60],
        )
        section("Fenêtres", lambda: self.adb.coquille("dumpsys window | grep -E 'mCurrentFocus|mFocusedApp|mResumeActivity'").splitlines())
        section("Fin du journal du serveur", self.serveur.fin_du_journal)
        section("Erreurs notées par l'appli et reçues par le NAS", self.serveur.erreurs_de_la_tablette)


def lire_arguments(arguments: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Essaie l'APK publié sur un émulateur, contre le vrai serveur.")
    p.add_argument("--apk", type=Path, required=True, help="l'APK release (avec x86_64 pour l'émulateur)")
    p.add_argument("--mapping", type=Path, required=True, help="le mapping.txt de la même construction (noms d'origine des traces)")
    p.add_argument("--adb", help="la commande adb (par défaut : celle du PATH ou de $ANDROID_HOME)")
    p.add_argument("--retrace", help="la commande retrace (par défaut : celle du SDK)")
    p.add_argument("--python", default=sys.executable, help="l'interpréteur qui a les dépendances du serveur")
    p.add_argument("--duree-max", type=float, default=1200, help="durée maximale de l'essai, en secondes")
    p.add_argument("--delais", type=float, default=1, help="multiplie le délai de chaque attente (pour éprouver ce script)")
    return p.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    options = lire_arguments(arguments)
    for fichier in (options.apk, options.mapping):
        if not fichier.is_file():
            dire(f"::error::Fichier introuvable : {fichier}. L'appli publiée n'a pas été construite, ou pas compactée.")
            return 2
    depart = time.monotonic()
    textes = Textes()
    dossier = Path(tempfile.mkdtemp(prefix="partitions-appli-publiee-"))
    adb = Adb([trouver_adb(options.adb)])
    retracer = Retraceur(options.mapping, options.retrace)
    journal = Journal(adb, dossier / "logcat.txt", retracer.renommees())
    serveur = Serveur(dossier / "serveur", options.python)
    parcours = Parcours(Appli(adb, journal, depart + options.duree_max, options.delais), serveur, options.apk, textes)
    try:
        adb.lancer("wait-for-device", delai=120, obligatoire=True)
        journal.demarrer()
        serveur.demarrer()
        dire(f"Serveur d'essai prêt ({time.monotonic() - depart:.0f} s), vu de l'émulateur : {serveur.adresse}")
        parcours.suivre()
    except Exception as e:  # noqa: BLE001 : quelle que soit la cause, elle doit être dans le journal du job.
        parcours.expliquer(e, retracer)
        if not isinstance(e, Echec):
            raise
        return 1
    finally:
        serveur.arreter()
        journal.arreter()
        shutil.rmtree(dossier, ignore_errors=True)
    if journal.tolerees:
        dire("::group::Classes d'Android absentes de cet appareil (normal : rien ne manque dans l'APK)")
        dire("\n".join(journal.tolerees[:40]))
        dire("::endgroup::")
    dire(f"Appli publiée : les {len(parcours.ETAPES)} étapes ont réussi en {time.monotonic() - depart:.0f} s.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
