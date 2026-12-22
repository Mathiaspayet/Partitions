#!/usr/bin/env python3
"""
Contrôle des fonctions d'Android et de Java appelées par l'APK publié (architecture §12.12).

    python3 ci/controler_api_android.py <APK> <mapping.txt de R8> [api-versions.xml]

L'appli s'installe dès Android 9 (API_MIN), mais elle est compilée avec les fonctions du dernier Android, et le
noyau avec celles de Java 21. Une fonction plus récente que la tablette se compile, passe tous les tests (JVM,
Robolectric, émulateur récent) et ferme l'appli chez les musiciens (NoSuchMethodError) : c'était le cas de
LocalDate.ofInstant, absente avant Android 14. On relit donc l'APK :

- chaque appel, champ ou classe de Java et d'Android est cherché dans api-versions.xml, le fichier du SDK qui
  dit depuis quelle version chacun existe (héritage compris). Ce que R8 a remplacé lui-même n'y est plus ;
- mapping.txt donne la fonction d'origine de chaque instruction, même intégrée dans une autre ;
- un appel trop récent dans une fonction de l'appli ou du noyau (PAQUET) est refusé, sauf si cette fonction lit
  elle-même Build.VERSION.SDK_INT. Les bibliothèques ne sont pas jugées : elles se gardent souvent d'une
  fonction à l'autre.

Sans le troisième argument, api-versions.xml est pris dans la plateforme la plus récente de $ANDROID_HOME. Rien
n'est installé ni lancé : bibliothèque standard de Python, quelques secondes. Codes de sortie : 0 si tout va
bien, 1 avec un message « ::error:: » (affiché par GitHub) par problème sinon.
"""
import os
import re
import struct
import sys
import xml.etree.ElementTree as ElementTree
import zipfile
from collections import defaultdict
from pathlib import Path

API_MIN = 28  # minSdk de android/app/build.gradle.kts (vérifié par les tests)
PAQUET = "fr.partitions."
ANDROID = {29: "10", 30: "11", 31: "12", 32: "12L", 33: "13", 34: "14", 35: "15", 36: "16", 37: "17"}

SDK_INT = ("Landroid/os/Build$VERSION;", "SDK_INT")
# Petites classes où R8 déplace les appels trop récents (« ApiModelOutline ») ou répétés (« Outline ») de tout le
# monde : c'est la fonction qui les appelle qui compte.
RELAIS = re.compile(r"\$\$ExternalSynthetic(?:ApiModel)?Outline")

# Longueur de chaque instruction DEX, en unités de 2 octets (1 par défaut).
LONGUEURS = [1] * 256
for _debut, _fin, _longueur in (
    (0x02, 0x02, 2), (0x03, 0x03, 3), (0x05, 0x05, 2), (0x06, 0x06, 3), (0x08, 0x08, 2), (0x09, 0x09, 3),
    (0x13, 0x13, 2), (0x14, 0x14, 3), (0x15, 0x16, 2), (0x17, 0x17, 3), (0x18, 0x18, 5), (0x19, 0x1A, 2),
    (0x1B, 0x1B, 3), (0x1C, 0x1C, 2), (0x1F, 0x20, 2), (0x22, 0x23, 2), (0x24, 0x26, 3), (0x29, 0x29, 2),
    (0x2A, 0x2C, 3), (0x2D, 0x3D, 2), (0x44, 0x6D, 2), (0x6E, 0x72, 3), (0x74, 0x78, 3), (0x90, 0xAF, 2),
    (0xD0, 0xE2, 2), (0xFA, 0xFB, 4), (0xFC, 0xFD, 3), (0xFE, 0xFF, 2),
):  # fmt: skip
    LONGUEURS[_debut : _fin + 1] = [_longueur] * (_fin - _debut + 1)
CLASSES = {0x1C, 0x1F, 0x20, 0x22, 0x23, 0x24}  # const-class, check-cast, instance-of, new-instance, new-array…
CHAMPS = range(0x52, 0x6E)  # iget… sput
METHODES = {*range(0x6E, 0x73), *range(0x74, 0x79)}  # invoke-…


class Illisible(Exception):
    """Un des trois fichiers n'est pas celui attendu : rien n'a pu être contrôlé."""


# --- Lecture de l'APK (DEX) ---------------------------------------------------------------------


def _uleb(b, o):
    resultat = decalage = 0
    while True:
        octet = b[o]
        o += 1
        resultat |= (octet & 0x7F) << decalage
        decalage += 7
        if octet < 0x80:
            return resultat, o


class Dex:
    """Un fichier DEX : ses classes, ses références vers des champs et des méthodes, et son code."""

    def __init__(self, b):
        if b[:4] != b"dex\n":
            raise Illisible("L'APK contient un fichier de classes illisible (ce n'est pas du DEX).")
        self.b = b
        (n_ch, o_ch, n_ty, o_ty, n_pr, o_pr, n_cha, o_cha, n_me, o_me, self._n, self._o) = struct.unpack_from("<12I", b, 56)
        chaines = []
        for p in struct.unpack_from(f"<{n_ch}I", b, o_ch):
            p = _uleb(b, p)[1]
            chaines.append(b[p : b.index(0, p)].decode("utf-8", "replace"))
        self.types = [chaines[i] for i in struct.unpack_from(f"<{n_ty}I", b, o_ty)]
        signatures = []
        for i in range(n_pr):
            _, retour, liste = struct.unpack_from("<III", b, o_pr + 12 * i)
            signatures.append("(" + "".join(self._liste(liste)) + ")" + self.types[retour])
        self.champs, self.methodes = [], []
        for i in range(n_cha):
            classe, _, nom = struct.unpack_from("<HHI", b, o_cha + 8 * i)
            self.champs.append((self.types[classe], chaines[nom]))
        for i in range(n_me):
            classe, signature, nom = struct.unpack_from("<HHI", b, o_me + 8 * i)
            self.methodes.append((self.types[classe], chaines[nom] + signatures[signature]))
        # R8 signe chaque DEX : la même empreinte est en tête de son mapping.txt.
        self.empreintes = {m for c in chaines if c.startswith("~~R8{") for m in re.findall(r'"pg-map-id":"(\w+)"', c)}

    def _liste(self, o):
        if not o:
            return []
        (n,) = struct.unpack_from("<I", self.b, o)
        return [self.types[i] for i in struct.unpack_from(f"<{n}H", self.b, o + 4)]

    def classes(self):
        """(nom, classe mère, interfaces, [(méthode, position de son code ou 0)]) de chaque classe."""
        b = self.b
        for i in range(self._n):
            classe, _, mere, interfaces, _, _, o, _ = struct.unpack_from("<8I", b, self._o + 32 * i)
            methodes = []
            if o:
                compte = []
                for _ in range(4):
                    n, o = _uleb(b, o)
                    compte.append(n)
                for _ in range(2 * (compte[0] + compte[1])):  # les champs
                    _, o = _uleb(b, o)
                for n in compte[2:]:
                    numero = 0
                    for _ in range(n):
                        ecart, o = _uleb(b, o)
                        _, o = _uleb(b, o)
                        code, o = _uleb(b, o)
                        numero += ecart
                        methodes.append((self.methodes[numero], code))
            yield self.types[classe], self.types[mere] if mere != 0xFFFFFFFF else None, self._liste(interfaces), methodes

    def references(self, code):
        """[(position, genre, (classe, membre))] des instructions qui nomment une classe, un champ ou une méthode."""
        (n,) = struct.unpack_from("<I", self.b, code + 12)
        mots = struct.unpack_from(f"<{n}H", self.b, code + 16)
        trouvees, i = [], 0
        while i < n:
            mot = mots[i]
            instruction = mot & 0xFF
            if instruction == 0 and mot:  # tables de « switch » et de tableaux, après le code
                if mot == 0x100:
                    i += 4 + 2 * mots[i + 1]
                elif mot == 0x200:
                    i += 2 + 4 * mots[i + 1]
                else:
                    i += 4 + (mots[i + 1] * (mots[i + 2] | mots[i + 3] << 16) + 1) // 2
                continue
            if instruction in CLASSES:
                trouvees.append((i, "classe", (self.types[mots[i + 1]].lstrip("["), "")))
            elif instruction in CHAMPS:
                trouvees.append((i, "champ", self.champs[mots[i + 1]]))
            elif instruction in METHODES:
                trouvees.append((i, "methode", self.methodes[mots[i + 1]]))
            i += LONGUEURS[instruction]
        return trouvees

    def numeros_de_ligne(self, code):
        """[(position, numéro de ligne)] : ce que mapping.txt sait traduire. Vide s'il n'y en a pas."""
        b = self.b
        (o,) = struct.unpack_from("<I", b, code + 8)
        if not o:
            return []
        ligne, o = _uleb(b, o)
        n, o = _uleb(b, o)
        for _ in range(n):
            _, o = _uleb(b, o)
        position, lignes = 0, []
        while True:
            operation = b[o]
            o += 1
            if operation == 0:
                return lignes
            if operation == 1:
                ecart, o = _uleb(b, o)
                position += ecart
            elif operation == 2:
                debut = o
                ecart, o = _uleb(b, o)
                if b[o - 1] & 0x40:  # nombre négatif
                    ecart -= 1 << 7 * (o - debut)
                ligne += ecart
            elif operation in (3, 4, 5, 6, 9):  # variables locales, nom de fichier
                for _ in range({3: 3, 4: 4}.get(operation, 1)):
                    _, o = _uleb(b, o)
            elif operation >= 10:
                ligne += (operation - 10) % 15 - 4
                position += (operation - 10) // 15
                lignes.append((position, ligne))


# --- Lecture de api-versions.xml et de mapping.txt ----------------------------------------------


class Versions:
    """Depuis quelle version d'Android chaque classe et chaque membre existe (api-versions.xml du SDK)."""

    def __init__(self, chemin):
        def depuis(element, defaut):
            return int(float(element.get("since", defaut)))

        self.classes = {}
        for classe in ElementTree.parse(chemin).getroot().iter("class"):
            debut = depuis(classe, 1)
            parents = [(p.get("name"), depuis(p, debut)) for p in classe if p.tag in ("extends", "implements")]
            membres = {m.get("name"): depuis(m, debut) for m in classe if m.tag in ("method", "field")}
            self.classes[classe.get("name")] = (debut, parents, membres)
        if "java/lang/Object" not in self.classes:
            raise Illisible(f"{chemin} n'est pas un fichier api-versions.xml du SDK Android.")

    def de(self, classe, membre):
        """La version où ce membre apparaît (« » : la classe elle-même), parents compris ; None s'il est inconnu."""
        if classe not in self.classes:
            return None
        debut, parents, membres = self.classes[classe]
        if not membre:
            return debut
        trouvees = [membres[membre]] if membre in membres else []
        for parent, lien in parents:
            version = self.de(parent, membre)
            if version is not None:
                trouvees.append(max(version, lien))
        return max(debut, min(trouvees)) if trouvees else None


class Origines:
    """mapping.txt : le nom d'origine des classes, et la fonction d'origine de chaque instruction."""

    METHODE = re.compile(r"    (?:(\d+):(\d+):)?\S+ ([^\s(]+)\([^)]*\)(?::(\d+)(?::\d+)?)? -> (\S+)$")

    def __init__(self, chemin):
        self.classes, self.empreinte, self._chemin = {}, "", chemin
        with open(chemin, encoding="utf-8") as lignes:
            for ligne in lignes:
                if ligne.startswith("# pg_map_id: "):
                    self.empreinte = ligne.split()[2]
                elif ligne[0] not in " #":
                    origine, _, nom = ligne.rstrip().rstrip(":").partition(" -> ")
                    self.classes[nom] = origine

    def classe(self, descripteur):
        nom = descripteur[1:-1].replace("/", ".")
        return self.classes.get(nom, nom)

    def lire_methodes(self, methodes):
        """Retient les lignes de ces méthodes seulement (le fichier fait une centaine de mégaoctets)."""
        voulues = {(classe[1:-1].replace("/", "."), membre.split("(")[0]) for classe, membre in methodes}
        self._methodes, classe, origine = defaultdict(list), "", ""
        gardees = {classe for classe, _ in voulues}
        with open(self._chemin, encoding="utf-8") as lignes:
            for ligne in lignes:
                if ligne[0] not in " #":
                    origine, _, classe = ligne.rstrip().rstrip(":").partition(" -> ")
                elif classe in gardees and (trouve := self.METHODE.match(ligne)):
                    debut, fin, nom, numero, final = trouve.groups()
                    if (classe, final) in voulues:
                        nom = nom if "." in nom else f"{origine}.{nom}"
                        self._methodes[classe, final].append((int(debut or 0), int(fin or 1 << 30), nom, numero))

    def de(self, methode, ligne):
        """(fonction d'origine, sa ligne) d'une instruction. R8 en intègre souvent une dans une autre : la première
        ligne de mapping.txt qui convient est la fonction écrite, les suivantes celles où elle a été intégrée."""
        classe, nom = methode[0][1:-1].replace("/", "."), methode[1].split("(")[0]
        for debut, fin, origine, numero in self._methodes.get((classe, nom), ()):
            if debut <= ligne <= fin:
                return origine, numero
        return f"{self.classe(methode[0])}.{nom}", None


def api_versions_du_sdk():
    """api-versions.xml de la plateforme la plus récente du SDK : au moins celle qui a compilé l'appli."""
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
    trouves = [
        ([int(n) for n in re.findall(r"\d+", chemin.parts[-3])], chemin)
        for chemin in Path(sdk).glob("platforms/android-*/data/api-versions.xml")
        if sdk
    ]
    if not trouves:
        raise Illisible("api-versions.xml introuvable : ANDROID_HOME doit désigner un SDK Android avec une plateforme installée.")
    return max(trouves)[1]


# --- Le contrôle --------------------------------------------------------------------------------


def en_clair(classe, membre):
    """« java.time.LocalDate.ofInstant » à partir des noms internes."""
    nom = classe[1:-1].replace("/", ".").replace("$", ".")
    methode = membre.split("(")[0]
    return nom if not membre else f"{nom} (création)" if methode == "<init>" else f"{nom}.{methode}"


def message(fonction, ligne, reference, version):
    ou = f"{fonction}{f' (ligne {ligne})' if ligne and ligne != '0' else ''}"
    quoi = en_clair(*reference)
    if version is None:
        return (
            f"{ou} appelle {quoi}, qui n'existe dans aucune version d'Android (fonction de Java 21 seulement ?) : "
            f"l'appli tomberait sur toutes les tablettes. Remplacez-la par une fonction de Kotlin ou d'Android."
        )
    return (
        f"{ou} appelle {quoi}, qui n'existe qu'à partir d'Android {ANDROID.get(version, '?')} (API {version}) : l'appli "
        f"tomberait sur les tablettes plus anciennes, acceptées dès l'API {API_MIN}. Prenez une fonction plus ancienne, ou "
        f"appelez-la sous « if (Build.VERSION.SDK_INT >= {version}) » dans la même fonction."
    )


def controler(chemin_apk, chemin_mapping, chemin_versions):
    """(problèmes, bilan en une ligne)."""
    with zipfile.ZipFile(chemin_apk) as apk:
        dexs = [Dex(apk.read(nom)) for nom in apk.namelist() if re.fullmatch(r"classes\d*\.dex", nom)]
    versions, origines = Versions(chemin_versions), Origines(chemin_mapping)
    if any(dex.empreintes and origines.empreinte not in dex.empreintes for dex in dexs):
        raise Illisible("mapping.txt ne vient pas de la même construction que l'APK : refaites les deux ensemble.")

    ancetres, definies, codes = {}, set(), []
    for dex in dexs:
        for classe, mere, interfaces, methodes in dex.classes():
            ancetres[classe] = [t for t in (mere, *interfaces) if t]
            for methode, code in methodes:
                definies.add(methode)
                if code:
                    codes.append((methode, dex, code))

    connues = {}

    def chercher(genre, reference):
        """Une méthode de l'APK (son nom), ou la version d'Android où cette référence apparaît (None : jamais)."""
        if reference not in connues:
            classe, membre = reference
            a_voir, vues, trouvees = [classe], set(), []
            while a_voir:
                vue = a_voir.pop()
                if vue in vues:
                    continue
                vues.add(vue)
                if (vue, membre) in definies:
                    trouvees = [(vue, membre)]
                    break
                if vue in ancetres:
                    if not membre or (genre == "champ" and vue == classe):  # classe ou champ de l'APK
                        trouvees = [1]
                        break
                    a_voir += ancetres[vue]
                elif not vue.startswith("L"):  # tableau ou type simple
                    trouvees = [1]
                    break
                elif (version := versions.de(vue[1:-1], membre)) is not None:
                    trouvees.append(version)
            connues[reference] = min(trouvees) if trouvees else None
        return connues[reference]

    # Une première passe trouve, dans chaque méthode, les appels trop récents et les lectures de SDK_INT.
    recents, relais, gardes, fonctions = [], defaultdict(set), defaultdict(list), 0
    for methode, dex, code in codes:
        est_relais = RELAIS.search(origines.classe(methode[0]))
        fonctions += origines.classe(methode[0]).startswith(PAQUET)
        for position, genre, reference in dex.references(code):
            if reference == SDK_INT:
                gardes[methode].append(position)
                continue
            version = chercher(genre, reference)
            if isinstance(version, tuple):  # une méthode de l'APK : elle ne compte que si c'est un relais de R8
                if not RELAIS.search(origines.classe(version[0])):
                    continue
                reference, version = version, None
            elif version is not None and version <= API_MIN:
                continue
            if est_relais:
                relais[methode].add((reference, version))
            else:
                recents.append((methode, dex, code, position, reference, version))
    if not fonctions:
        raise Illisible(f"Aucune fonction de {PAQUET}* dans l'APK : mapping.txt ne vient pas de cette construction.")

    def cibles(reference, version):
        """Ce qu'un relais appelle au bout du compte ; tout autre appel : lui-même."""
        if reference not in definies:
            return {(reference, version)}
        return {cible for suivant in relais.get(reference, ()) for cible in cibles(*suivant)}

    # Puis mapping.txt dit à quelle fonction d'origine appartient chacun d'eux.
    origines.lire_methodes({r[0] for r in recents})
    problemes, permis = set(), 0
    for methode, dex, code, position, reference, version in recents:
        lignes = dex.numeros_de_ligne(code)

        def origine(p):
            return origines.de(methode, next((ligne for debut, ligne in reversed(lignes) if debut <= p), p))

        fonction, ligne = origine(position)
        if not fonction.startswith(PAQUET):
            continue
        for cible, depuis in cibles(reference, version):
            if any(origine(garde)[0] == fonction for garde in gardes[methode]):
                permis += 1
            else:
                problemes.add(message(fonction, ligne, cible, depuis))
    bilan = f"{fonctions} fonctions de l'appli relues, {permis} appel(s) récent(s) gardé(s) par la version d'Android"
    return sorted(problemes), bilan


def main(arguments):
    if len(arguments) not in (2, 3):
        print("Usage : python3 ci/controler_api_android.py <APK> <mapping.txt> [api-versions.xml]", file=sys.stderr)
        return 2
    for chemin in arguments:
        if not Path(chemin).is_file():
            print(f"::error::Fichier introuvable : {chemin}. L'APK release doit être construit avant ce contrôle, avec R8.")
            return 1
    try:
        problemes, bilan = controler(arguments[0], arguments[1], arguments[2] if len(arguments) == 3 else api_versions_du_sdk())
    except Illisible as erreur:
        print(f"::error::{erreur}")
        return 1
    for probleme in problemes:
        print(f"::error::{probleme}")
    if problemes:
        print(f"APK publié refusé : {len(problemes)} appel(s) qu'un Android accepté par l'appli ne connaît pas (architecture §12.12).")
        return 1
    print(f"Rien de trop récent pour Android 9 : {bilan}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
