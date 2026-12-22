#!/usr/bin/env python3
"""
Contrôle du contenu de l'APK publié (architecture §12.12), lancé par la CI sur l'APK release.

    python3 ci/controler_apk.py <APK> <mapping.txt de R8> <racine du dépôt>

L'APK publié est compacté par R8, qui retire ou renomme ce qu'il croit inutile. Or une partie de l'appli
n'est appelée que par son nom (manifeste, Room, WorkManager, ML Kit, routes) : R8 ne le voit pas, la
construction réussit, les tests passent (ils tournent en debug, sans R8) et l'appli tombe seulement chez
les musiciens. On relit donc l'APK lui-même :

- chaque classe nommée dans le manifeste est là, sous son vrai nom, avec son constructeur sans argument ;
- de même pour les classes que Room et WorkManager retrouvent par leur nom (CLASSES) ;
- chaque classe @Serializable de l'appli présente dans l'APK a encore son sérialiseur ;
- l'aide, les symboles, la police et les textes des erreurs sont ceux du dépôt, à l'octet près ;
- les bibliothèques natives (BIBLIOTHEQUES) sont là pour chaque type de processeur.

Rien n'est installé ni lancé : bibliothèque standard de Python, quelques secondes. Codes de sortie : 0 si
tout va bien, 1 avec un message « ::error:: » (affiché par GitHub) par problème sinon.
"""
import re
import struct
import sys
import zipfile
from pathlib import Path

REGLES = "android/app/proguard-rules.pro"

# Classes retrouvées par leur nom sans être dans le manifeste : nom -> (constructeur attendu, qui l'appelle).
CLASSES = {
    "fr.partitions.lecteur.donnees.BaseLecteur_Impl": ("()V", "Room, à l'ouverture de la base de la tablette"),
    "androidx.work.impl.WorkDatabase_Impl": ("()V", "WorkManager, à l'ouverture de sa propre base"),
    "androidx.work.OverwritingInputMerger": ("()V", "WorkManager, au départ de chaque tâche"),
    "fr.partitions.lecteur.synchro.TravailSynchro": (
        "(Landroid/content/Context;Landroidx/work/WorkerParameters;)V",
        "WorkManager, qui garde ce nom dans sa base d'une version à l'autre",
    ),
}

ABIS = ("arm64-v8a", "armeabi-v7a")
# Bibliothèque native -> à quoi elle sert. ONYX_64 : livrée par Onyx en 64 bits seulement.
BIBLIOTHEQUES = {
    "libink.so": "annotations au stylet (Jetpack Ink)",
    "libbarhopper_v3.so": "QR code de l'appairage (ML Kit)",
    "libface_detector_v2_jni.so": "geste de la tête (ML Kit)",
    "libimage_processing_util_jni.so": "caméra (CameraX)",
}
ONYX_64 = {"libonyx_pen_touch_reader.so": "stylet des liseuses Boox"}

# Attributs Android, par leur numéro (les noms peuvent être vidés du manifeste, pas les numéros).
NAME, VALUE, BACKUP_AGENT, FABRIQUE = 0x01010003, 0x01010024, 0x0101027F, 0x0101057A
COMPOSANTS = ("activity", "service", "receiver", "provider")
ABSTRAITE_OU_INTERFACE = 0x0400 | 0x0200
PUBLIC = 0x0001


# --- Lecture du manifeste binaire ---------------------------------------------------------------


def _chaines_xml(b, o):
    """Table des chaînes d'un XML binaire Android (UTF-8 ou UTF-16)."""
    _type, entete, _taille, n, _styles, drapeaux, debut, _ = struct.unpack_from("<HHIIIIII", b, o)
    chaines = []
    for x in struct.unpack_from(f"<{n}I", b, o + entete):
        p = o + debut + x
        if drapeaux & 0x100:  # UTF-8 : longueur en caractères puis en octets, sur 1 ou 2 octets chacune
            p += 2 if b[p] & 0x80 else 1
            longueur = b[p]
            p += 1
            if longueur & 0x80:
                longueur = (longueur & 0x7F) << 8 | b[p]
                p += 1
            chaines.append(b[p : p + longueur].decode("utf-8", "replace"))
        else:
            (longueur,) = struct.unpack_from("<H", b, p)
            p += 2
            if longueur & 0x8000:
                longueur = (longueur & 0x7FFF) << 16 | struct.unpack_from("<H", b, p)[0]
                p += 2
            chaines.append(b[p : p + 2 * longueur].decode("utf-16-le", "replace"))
    return chaines


def elements_du_manifeste(b):
    """Les éléments du manifeste binaire : [(balise, {numéro d'attribut Android: texte})]."""
    chaines, numeros, elements = [], (), []
    o = struct.unpack_from("<HHI", b, 0)[1]
    while o < len(b):
        type_, entete, taille = struct.unpack_from("<HHI", b, o)
        if type_ == 0x0001:
            chaines = _chaines_xml(b, o)
        elif type_ == 0x0180:
            numeros = struct.unpack_from(f"<{(taille - entete) // 4}I", b, o + entete)
        elif type_ == 0x0102:
            _ns, balise, debut, pas, n = struct.unpack_from("<iiHHH", b, o + entete)
            attributs = {}
            for i in range(n):
                _ns, nom, _brut, _t, _z, genre, valeur = struct.unpack_from("<iiiHBBI", b, o + entete + debut + pas * i)
                if nom < len(numeros) and genre == 0x03:  # une chaîne
                    attributs[numeros[nom]] = chaines[valeur]
            elements.append((chaines[balise], attributs))
        o += taille
    return elements


def classes_du_manifeste(elements):
    """Les classes qu'Android ou une bibliothèque crée d'après le manifeste : {nom: qui l'appelle}."""
    classes = {}
    for balise, attributs in elements:
        nom, valeur = attributs.get(NAME, ""), attributs.get(VALUE, "")
        if balise in COMPOSANTS:
            classes[nom] = f"Android, <{balise}> du manifeste"
        elif balise == "application":
            for numero, role in ((NAME, "l'appli"), (BACKUP_AGENT, "sauvegarde"), (FABRIQUE, "fabrique des composants")):
                if attributs.get(numero):
                    classes[attributs[numero]] = f"Android, {role}"
        elif balise == "meta-data" and nom.startswith("com.google.firebase.components:"):
            classes[nom.split(":", 1)[1]] = "ML Kit, pour démarrer ses modules (QR code, geste de la tête)"
        elif balise == "meta-data" and nom.endswith(".DEFAULT_CONFIG_PROVIDER"):
            classes[valeur] = "CameraX, à l'ouverture de la caméra"
        elif balise == "meta-data" and valeur == "androidx.startup":
            classes[nom] = "androidx.startup, au lancement de l'appli"
    return classes


# --- Lecture des classes (DEX) ------------------------------------------------------------------


def _uleb(b, o):
    resultat = decalage = 0
    while True:
        octet = b[o]
        o += 1
        resultat |= (octet & 0x7F) << decalage
        if octet < 0x80:
            return resultat, o
        decalage += 7


def classes_du_dex(b):
    """{descripteur: (accès, {type d'un champ statique}, [(accès, nom de méthode, signature)])}."""
    if b[:4] != b"dex\n":
        raise ValueError("ce n'est pas un fichier DEX")
    (n_ch, o_ch, n_ty, o_ty, _, o_pr, _, o_cha, _, o_me, n_cl, o_cl) = struct.unpack_from("<12I", b, 56)

    def chaine(i):
        (p,) = struct.unpack_from("<I", b, o_ch + 4 * i)
        _, p = _uleb(b, p)
        return b[p : b.index(0, p)].decode("utf-8", "replace")

    types = [chaine(i) for i in struct.unpack_from(f"<{n_ty}I", b, o_ty)]

    def signature(i):
        _, retour, liste = struct.unpack_from("<III", b, o_pr + 12 * i)
        parametres = ()
        if liste:
            (n,) = struct.unpack_from("<I", b, liste)
            parametres = struct.unpack_from(f"<{n}H", b, liste + 4)
        return "(" + "".join(types[p] for p in parametres) + ")" + types[retour]

    classes = {}
    for i in range(n_cl):
        numero, acces, _, _, _, _, donnees, _ = struct.unpack_from("<8I", b, o_cl + 32 * i)
        statiques, methodes = set(), []
        if donnees:
            compte = []
            o = donnees
            for _ in range(4):
                n, o = _uleb(b, o)
                compte.append(n)
            for rang, n in enumerate(compte[:2]):
                k = 0
                for _ in range(n):
                    ecart, o = _uleb(b, o)
                    _, o = _uleb(b, o)
                    k += ecart
                    if rang == 0:
                        statiques.add(types[struct.unpack_from("<HHI", b, o_cha + 8 * k)[1]])
            for n in compte[2:]:
                k = 0
                for _ in range(n):
                    ecart, o = _uleb(b, o)
                    acces_methode, o = _uleb(b, o)
                    _, o = _uleb(b, o)
                    k += ecart
                    _, proto, nom = struct.unpack_from("<HHI", b, o_me + 8 * k)
                    methodes.append((acces_methode, chaine(nom), signature(proto)))
        classes[types[numero]] = (acces, statiques, methodes)
    return classes


def descripteur(nom):
    return "L" + nom.replace(".", "/") + ";"


# --- Les contrôles : chacun renvoie la liste des problèmes trouvés -------------------------------


def controler_constructeur(classes, nom, attendu, appelant):
    trouvee = classes.get(descripteur(nom))
    if trouvee is None:
        return [
            f"La classe {nom} n'est plus dans l'APK sous ce nom : R8 l'a retirée ou renommée. Elle est appelée par "
            f"son nom ({appelant}) : ajoutez une règle « -keep » étroite dans {REGLES}, ou retirez-la de la liste "
            f"si l'appli ne s'en sert plus."
        ]
    acces, _, methodes = trouvee
    if acces & ABSTRAITE_OU_INTERFACE or not any(
        nom_methode == "<init>" and signature == attendu and acces_methode & PUBLIC
        for acces_methode, nom_methode, signature in methodes
    ):
        return [
            f"La classe {nom} n'a plus son constructeur public {attendu} : R8 l'a retiré, car personne ne l'appelle "
            f"directement. Il est appelé par réflexion ({appelant}) : ajoutez dans {REGLES} une règle qui garde "
            f"« <init>(...) » de cette classe (une règle « -keep class » seule ne garde pas le constructeur)."
        ]
    return []


def classes_serialisables(racine):
    """Les classes et objets @Serializable de l'appli et du noyau : {(paquet, nom)}."""
    motif = re.compile(
        r"@Serializable\b(?:\([^)]*\))?\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:(?:data|enum|sealed|internal|private|public|value|abstract|open)\s+)*"
        r"(?:class|object|interface)\s+(\w+)"
    )
    trouvees = set()
    for module in ("app", "noyau"):
        for fichier in sorted((racine / "android" / module / "src" / "main").rglob("*.kt")):
            texte = fichier.read_text(encoding="utf-8")
            paquet = re.search(r"^package\s+([\w.]+)", texte, re.M)
            trouvees |= {(paquet.group(1), nom) for nom in motif.findall(texte)} if paquet else set()
    return trouvees


def controler_serialiseurs(classes, mapping, racine):
    """
    Une route ou un modèle est lu par le sérialiseur que sa classe donne (méthode « serializer » de son
    Companion, ou d'elle-même pour un objet), cherché par réflexion. Une classe que R8 a retirée parce que
    rien ne s'en sert n'est pas un problème. Renvoie (problèmes, nombre de classes contrôlées).
    """
    noms = {}
    for ligne in mapping.splitlines():
        trouve = re.match(r"(\S+) -> (\S+):$", ligne)
        if trouve:
            noms[trouve.group(1)] = trouve.group(2)
    rendu = descripteur(noms.get("kotlinx.serialization.KSerializer", "kotlinx.serialization.KSerializer"))
    par_nom = {}
    for origine in noms:
        if origine.startswith("fr.partitions."):
            par_nom.setdefault((origine.rsplit(".", 1)[0], re.split(r"[.$]", origine)[-1]), []).append(origine)
    problemes, controlees = [], 0
    for cle in sorted(classes_serialisables(racine)):
        for origine in par_nom.get(cle, []):
            trouvee = classes.get(descripteur(noms[origine]))
            if trouvee is None:
                continue
            controlees += 1
            candidates = [trouvee] + [classes[t] for t in trouvee[1] if t in classes]
            if not any(m[1] == "serializer" and m[2].endswith(")" + rendu) for c in candidates for m in c[2]):
                problemes.append(
                    f"La classe {origine} n'a plus son sérialiseur (« serializer() ») : l'écran ou l'échange avec le "
                    f"NAS qui s'en sert tomberait. Vérifiez les règles kotlinx.serialization de {REGLES}."
                )
    if not controlees:
        problemes.append(
            "Aucune classe @Serializable retrouvée dans l'APK : mapping.txt ne vient pas de cette construction, ou "
            "ci/controler_apk.py ne sait plus lire les sources."
        )
    return problemes, controlees


def fichiers_attendus(racine):
    """Les fichiers du dépôt embarqués tels quels : {nom dans l'APK: fichier du dépôt}."""
    attendus = {f"assets/aide/{f.name}": f for f in sorted((racine / "aide").glob("*.md"))}
    attendus |= {
        f"assets/contrats/symboles/{f.name}": f for f in sorted((racine / "contrats" / "symboles").glob("*.svg"))
    }
    police = racine / "contrats" / "polices" / "NotoSans-Regular.ttf"
    attendus[f"assets/contrats/polices/{police.name}"] = police
    attendus["contrats/erreurs.json"] = racine / "contrats" / "erreurs.json"
    return attendus


def controler_fichiers(apk, attendus):
    presents, problemes = set(apk.namelist()), []
    for nom, source in attendus.items():
        if nom not in presents:
            problemes.append(f"Le fichier {nom} manque dans l'APK : voyez les copies de android/app et android/noyau (build.gradle.kts).")
        elif apk.read(nom) != source.read_bytes():
            problemes.append(f"Le fichier {nom} de l'APK n'est pas celui du dépôt : refaites la construction depuis zéro (./gradlew clean).")
    return problemes


def controler_bibliotheques(apk):
    presents, problemes = set(apk.namelist()), []
    for abi in ABIS:
        for nom, role in {**BIBLIOTHEQUES, **(ONYX_64 if abi == "arm64-v8a" else {})}.items():
            if f"lib/{abi}/{nom}" not in presents:
                problemes.append(
                    f"La bibliothèque lib/{abi}/{nom} manque dans l'APK : {role} ne marcherait plus sur ces tablettes. "
                    f"Voyez abiFilters et les dépendances ; si une mise à jour l'a renommée, corrigez la liste de ci/controler_apk.py."
                )
    return problemes


def controler(chemin_apk, chemin_mapping, racine):
    """Tous les contrôles : (problèmes, bilan en une ligne)."""
    with zipfile.ZipFile(chemin_apk) as apk:
        classes = {}
        for nom in apk.namelist():
            if re.fullmatch(r"classes\d*\.dex", nom):
                classes |= classes_du_dex(apk.read(nom))
        du_manifeste = classes_du_manifeste(elements_du_manifeste(apk.read("AndroidManifest.xml")))
        problemes = []
        if not any(nom.startswith("fr.partitions.") for nom in du_manifeste):
            problemes.append("Le manifeste de l'APK ne nomme aucune classe de l'appli : ci/controler_apk.py ne sait plus le lire.")
        for nom, appelant in du_manifeste.items():
            problemes += controler_constructeur(classes, nom, "()V", appelant)
        for nom, (attendu, appelant) in CLASSES.items():
            problemes += controler_constructeur(classes, nom, attendu, appelant)
        serialiseurs, controlees = controler_serialiseurs(classes, Path(chemin_mapping).read_text(encoding="utf-8"), racine)
        attendus = fichiers_attendus(racine)
        problemes += serialiseurs + controler_fichiers(apk, attendus) + controler_bibliotheques(apk)
    bilan = (
        f"{len(du_manifeste)} classes du manifeste et {len(CLASSES)} autres créées par leur nom, "
        f"{controlees} classes sérialisables, {len(attendus)} fichiers et les bibliothèques de {len(ABIS)} processeurs"
    )
    return problemes, bilan


def main(arguments):
    if len(arguments) != 3:
        print("Usage : python3 ci/controler_apk.py <APK> <mapping.txt> <racine du dépôt>", file=sys.stderr)
        return 2
    for chemin in arguments[:2]:
        if not Path(chemin).is_file():
            print(f"::error::Fichier introuvable : {chemin}. L'APK release doit être construit avant ce contrôle, avec R8.")
            return 1
    problemes, bilan = controler(arguments[0], arguments[1], Path(arguments[2]))
    for probleme in problemes:
        print(f"::error::{probleme}")
    if problemes:
        print(f"APK publié refusé : {len(problemes)} problème(s). Les tests en debug ne peuvent pas les voir (architecture §12.12).")
        return 1
    print(f"APK publié complet : {bilan}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
