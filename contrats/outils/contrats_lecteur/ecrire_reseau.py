"""Contrats contrats/adresses.json et contrats/appairage.json (§6.6) ; attendus écrits à la main,
sauf les empreintes et preuves, calculées ici avec hashlib/hmac (bibliothèque standard)."""
import base64
import hashlib
import hmac
import sys

from formater import ecrire

AUTORISEES = [
    ("https://partitions.exemple.org", "nom de domaine en https"),
    ("https://partitions.exemple.org:8443/partitions", "port et chemin"),
    ("https://203.0.113.7", "IPv4 publique en https"),
    ("https://[2001:db8::1]:8050", "IPv6 en https"),
    ("https://127.0.0.1:8050", "https : toujours, quel que soit l'hôte"),
    ("HTTPS://Partitions.Exemple.ORG", "schéma et hôte sans casse"),
    ("http://192.168.1.20:8050", "réseau domestique"),
    ("http://192.168.0.1", "sans port"),
    ("http://10.0.0.5:8050", "10.0.0.0/8"),
    ("http://10.255.255.255", "bord haut de 10.0.0.0/8"),
    ("http://172.16.0.1", "bord bas de 172.16.0.0/12"),
    ("http://172.31.255.254", "bord haut de 172.16.0.0/12"),
    ("http://169.254.12.34", "liaison locale"),
    ("http://nas.local:8050", "nom en .local (mDNS)"),
    ("http://DS1522.LOCAL:8050/", "majuscules et « / » final"),
    ("http://mon-nas.maison.local", "sous-domaine en .local"),
    ("http://192.168.1.20:08050", "port avec zéro en tête"),
    ("http://192.168.1.20:65535", "port maximal"),
]
REFUSEES = [
    ("http://172.15.255.255", "juste sous 172.16.0.0/12"),
    ("http://172.32.0.1", "juste au-dessus de 172.16.0.0/12"),
    ("http://192.169.1.1", "pas 192.168"),
    ("http://169.253.1.1", "pas 169.254"),
    ("http://127.0.0.1:8050", "boucle locale : pas en http"),
    ("http://8.8.8.8", "IPv4 publique en http"),
    ("http://partitions.exemple.org", "nom public en http"),
    ("http://localhost:8050", "localhost n'est pas en .local"),
    ("http://local", "« local » seul"),
    ("http://.local", "étiquette vide"),
    ("http://nas.local.", "point final"),
    ("http://nas_1.local", "souligné interdit dans un nom"),
    ("http://-nas.local", "tiret en bord d'étiquette"),
    ("http://[fe80::1]:8050", "IPv6 en http"),
    ("http://192.168.1", "IPv4 incomplète"),
    ("http://192.168.001.20", "zéro en tête dans une IPv4"),
    ("http://192.168.1.256", "octet au-delà de 255"),
    ("https://192.168.1", "IPv4 incomplète, même en https"),
    ("https://0x7f.0.0.1", "IPv4 en hexadécimal"),
    ("http://192.168.1.20:0", "port 0"),
    ("http://192.168.1.20:65536", "port trop grand"),
    ("http://192.168.1.20:", "port vide"),
    ("http://192.168.1.20:80a", "port non numérique"),
    ("http://192.168.1.20:080500", "port de 6 chiffres"),
    ("https://utilisateur:motdepasse@partitions.exemple.org", "identifiants dans l'adresse"),
    ("https://partitions.exemple.org/?jeton=1", "paramètres"),
    ("https://partitions.exemple.org/#ancre", "ancre"),
    ("ftp://192.168.1.20", "autre schéma"),
    ("192.168.1.20:8050", "sans schéma (voir normalisation)"),
    ("http:/192.168.1.20", "schéma mal écrit"),
    ("http://", "hôte vide"),
    ("http:// 192.168.1.20", "espace"),
    ("http://192.168.1.20 ", "espace final (voir normalisation)"),
    ("https://partitions.exémple.org", "caractère accentué"),
    ("https://[2001:db8::1", "crochet non fermé"),
    ("https://[2001:db8::1]x", "texte après l'IPv6"),
    ("", "vide"),
]
NORMALISATION = [
    (" 192.168.1.20:8050/ ", "http://192.168.1.20:8050", "« http:// » ajouté, espaces et « / » final retirés"),
    ("nas.local:8050", "http://nas.local:8050", None),
    ("HTTP://NAS.Local:08050//", "http://nas.local:8050", "schéma et hôte en minuscules, port sans zéro en tête, « / » finaux retirés"),
    ("https://Partitions.Exemple.org/Lecteur/", "https://partitions.exemple.org/Lecteur", "le chemin garde sa casse"),
    ("https://[2001:DB8::1]:8050", "https://[2001:db8::1]:8050", None),
    ("localhost:8050", "http://localhost:8050", "normalisée mais refusée ensuite par la politique"),
    ("ftp://192.168.1.20", None, "schéma inconnu"),
    ("192.168.1.20:99999", None, "port invalide"),
    ("   ", None, "vide"),
    ("http://nas local", None, "espace au milieu"),
]

ADRESSES = {
    "version": 1,
    "description": (
        "Politique des adresses (architecture §6.6, PolitiqueAdresses.estAutorisee dans le noyau) et normalisation d'une "
        "adresse tapée à la main ou lue dans PARTITIONS_ADRESSES. Implémentation de référence : serveur/bibliotheque/appairage.py."
    ),
    "regles": [
        "Forme : schema://hote[:port][/chemin], seulement de l'ASCII visible (ni espace ni accent), schéma http ou https (sans casse), ni identifiants (@), ni paramètres (?), ni ancre (#).",
        "Hôte : IPv4 stricte (4 nombres de 0 à 255 sans zéro en tête), IPv6 entre crochets, ou nom DNS (étiquettes [a-z0-9-] de 1 à 63 caractères, sans tiret au bord, sans point final, 253 caractères au plus). Un nom dont la dernière étiquette est toute en chiffres est refusé (IPv4 mal écrite : « 192.168.1 », « 0x7f.0.0.1 »).",
        "Port : 1 à 5 chiffres, de 1 à 65535 ; « : » sans port est refusé.",
        "https : toujours autorisée si bien formée. http : seulement une IPv4 de 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16 ou 169.254.0.0/16, ou un nom d'au moins deux étiquettes dont la dernière est « local ». Jamais d'IPv6 ni de boucle locale en http.",
        "Normalisation : blancs Unicode retirés aux bords (comme str.strip, trim() de Kotlin et de JavaScript), « http:// » ajouté s'il n'y a pas de « :// », schéma et hôte en minuscules, port écrit sans zéro en tête, « / » finaux retirés ; null si l'adresse est mal formée. Une adresse normalisée peut encore être refusée par la politique.",
        "Le serveur valide PARTITIONS_ADRESSES au démarrage avec ces mêmes règles.",
    ],
    "politique": [{"nom": explication, "entree": adresse, "attendu": True} for adresse, explication in AUTORISEES]
    + [{"nom": explication, "entree": adresse, "attendu": False} for adresse, explication in REFUSEES],
    "normalisation": [
        dict({"nom": explication or entree.strip(), "entree": entree, "attendu": attendu}) for entree, attendu, explication in NORMALISATION
    ],
}

# --- Appairage ----------------------------------------------------------------------------------

CODES = [
    ("K7QM-4XZP", "K7QM4XZP", "forme affichée"),
    ("k7qm4xzp", "K7QM4XZP", "minuscules"),
    (" k7qm 4xzp ", "K7QM4XZP", "espaces"),
    ("K7QM\u20134XZP", "K7QM4XZP", "tiret demi-cadratin (correcteur automatique)"),
    ("K7QM\u00a04XZP", "K7QM4XZP", "espace insécable"),
    ("K7QM\u22124XZP", "K7QM4XZP", "signe moins"),
    ("ABCD-EFGO", "ABCDEFG0", "O lu 0"),
    ("1ILo-0000", "11100000", "I et L lus 1, o lu 0"),
    ("K7QM-4XZ", None, "7 caractères"),
    ("K7QM-4XZPP", None, "9 caractères"),
    ("K7QM-4XZU", None, "U n'est pas dans l'alphabet"),
    ("K7QM_4XZP", None, "souligné non toléré"),
    ("K7QM.4XZP", None, "point non toléré"),
    ("K7QM-4XZÉ", None, "lettre accentuée"),
    ("ｋ7QM4XZP", None, "lettre pleine chasse : pas de majuscule hors ASCII"),
    ("", None, "vide"),
    ("ABCD-EFGH-JKMN-PQRS", None, "code à distance (16 caractères) : ce n'est pas un code de la maison"),
]
CODES_DISTANTS = [
    ("ABCD-EFGH-JKMN-PQRS", "ABCDEFGHJKMNPQRS", "forme affichée"),
    ("abcdefghjkmnpqrs", "ABCDEFGHJKMNPQRS", "minuscules, sans tiret"),
    (" abcd efgh jkmn pqrs ", "ABCDEFGHJKMNPQRS", "espaces"),
    ("ABCD\u2013EFGH\u2011JKMN\u00a0PQRS", "ABCDEFGHJKMNPQRS", "tirets et espace insécable d'un correcteur automatique"),
    ("OIL0-0000-1111-ZZZZ", "01100000" "1111ZZZZ", "O lu 0, I et L lus 1"),
    ("ABCD-EFGH-JKMN-PQR", None, "15 caractères"),
    ("ABCD-EFGH-JKMN-PQRST", None, "17 caractères"),
    ("ABCD-EFGH-JKMN-PQRU", None, "U n'est pas dans l'alphabet"),
    ("ABCD-EFGH", None, "code de la maison (8 caractères) : ce n'est pas un code à distance"),
    ("ABCD.EFGH.JKMN.PQRS", None, "point non toléré"),
    ("", None, "vide"),
]
LIEN_A = "partitions://appairer?v=1&code=K7QM4XZP&adresse=http%3A%2F%2F192.168.1.20%3A8050&adresse=https%3A%2F%2Fpartitions.exemple.org"
LIEN_DISTANT = (
    "partitions://appairer?v=1&code=K7QM4XZP&code_distant=ABCDEFGHJKMNPQRS"
    "&adresse=https%3A%2F%2Fpartitions.exemple.fr&adresse=http%3A%2F%2F192.168.1.10%3A8050"
)
LIENS = [
    ("lien produit par le serveur", LIEN_A,
     {"code": "K7QM4XZP", "adresses": ["http://192.168.1.20:8050", "https://partitions.exemple.org"], "refusees": []}),
    ("préfixe en majuscules, code en minuscules avec tiret",
     "PARTITIONS://Appairer?v=1&code=k7qm-4xzp&adresse=http%3A%2F%2Fnas.local%3A8050",
     {"code": "K7QM4XZP", "adresses": ["http://nas.local:8050"], "refusees": []}),
    ("adresse refusée par la politique, doublon après normalisation, paramètre inconnu ignoré",
     "partitions://appairer?v=1&code=K7QM4XZP&nom=Salon&adresse=http%3A%2F%2F8.8.8.8&adresse=http%3A%2F%2F192.168.1.20%3A8050%2F"
     "&adresse=HTTP%3A%2F%2F192.168.1.20%3A8050&adresse=192.168.1.21",
     {"code": "K7QM4XZP", "adresses": ["http://192.168.1.20:8050"], "refusees": ["http://8.8.8.8", "192.168.1.21"]}),
    ("sans adresse", "partitions://appairer?v=1&code=K7QM4XZP", {"code": "K7QM4XZP", "adresses": [], "refusees": []}),
    ("« + » n'est pas une espace", "partitions://appairer?v=1&code=K7QM4XZP&adresse=https%3A%2F%2Fa+b.exemple.org",
     {"code": "K7QM4XZP", "adresses": [], "refusees": ["https://a+b.exemple.org"]}),
    ("premier code et première version comptent", "partitions://appairer?code=K7QM4XZP&v=1&code=AAAAAAAA&v=2",
     {"code": "K7QM4XZP", "adresses": [], "refusees": []}),
    ("autre schéma", "https://appairer?v=1&code=K7QM4XZP", {"erreur": "lien_invalide"}),
    ("autre action", "partitions://ouvrir?v=1&code=K7QM4XZP", {"erreur": "lien_invalide"}),
    ("sans paramètres", "partitions://appairer", {"erreur": "lien_invalide"}),
    ("encodage invalide", "partitions://appairer?v=1&code=K7QM4XZP&adresse=http%3", {"erreur": "lien_invalide"}),
    ("octets qui ne sont pas de l'UTF-8", "partitions://appairer?v=1&code=K7QM4XZP&adresse=%FF", {"erreur": "lien_invalide"}),
    ("espace non encodée", "partitions://appairer?v=1&code=K7QM 4XZP", {"erreur": "lien_invalide"}),
    ("version 2", "partitions://appairer?v=2&code=K7QM4XZP", {"erreur": "version_inconnue"}),
    ("sans version", "partitions://appairer?code=K7QM4XZP", {"erreur": "version_inconnue"}),
    ("sans code", "partitions://appairer?v=1&adresse=http%3A%2F%2Fnas.local", {"erreur": "code_invalide"}),
    ("code invalide", "partitions://appairer?v=1&code=K7QM4XZU", {"erreur": "code_invalide"}),
    ("lien avec un code à distance, produit par le serveur", LIEN_DISTANT,
     {"code": "K7QM4XZP", "code_distant": "ABCDEFGHJKMNPQRS",
      "adresses": ["https://partitions.exemple.fr", "http://192.168.1.10:8050"], "refusees": []}),
    ("code à distance en minuscules avec tirets, placé avant le code",
     "partitions://appairer?code_distant=abcd-efgh-jkmn-pqrs&v=1&code=K7QM4XZP&adresse=https%3A%2F%2Fpartitions.exemple.fr",
     {"code": "K7QM4XZP", "code_distant": "ABCDEFGHJKMNPQRS", "adresses": ["https://partitions.exemple.fr"], "refusees": []}),
    ("code à distance illisible : ignoré, le reste du lien sert",
     "partitions://appairer?v=1&code=K7QM4XZP&code_distant=ABCDEFGH&adresse=http%3A%2F%2F192.168.1.10%3A8050",
     {"code": "K7QM4XZP", "adresses": ["http://192.168.1.10:8050"], "refusees": []}),
    ("code à distance vide : ignoré", "partitions://appairer?v=1&code=K7QM4XZP&code_distant=",
     {"code": "K7QM4XZP", "adresses": [], "refusees": []}),
    ("premier code à distance illisible : le second ne le remplace pas",
     "partitions://appairer?v=1&code=K7QM4XZP&code_distant=trop-court&code_distant=ABCDEFGHJKMNPQRS",
     {"code": "K7QM4XZP", "adresses": [], "refusees": []}),
    ("code à distance sans code de la maison", "partitions://appairer?v=1&code_distant=ABCDEFGHJKMNPQRS", {"erreur": "code_invalide"}),
    ("code de 16 caractères à la place du code de la maison", "partitions://appairer?v=1&code=ABCDEFGHJKMNPQRS", {"erreur": "code_invalide"}),
    ("code à distance mal encodé : tout le lien est abîmé", "partitions://appairer?v=1&code=K7QM4XZP&code_distant=%4",
     {"erreur": "lien_invalide"}),
]
# Un lien lu dit toujours s'il a un code à distance : null quand il n'y en a pas (ou qu'il est illisible).
LIENS = [
    (nom, lien, attendu if "erreur" in attendu else
     {"code": attendu["code"], "code_distant": attendu.get("code_distant"), "adresses": attendu["adresses"], "refusees": attendu["refusees"]})
    for nom, lien, attendu in LIENS
]
QR = [
    {"nom": "deux adresses", "entree": {"code": "K7QM4XZP", "adresses": ["http://192.168.1.20:8050", "https://partitions.exemple.org"]},
     "attendu": LIEN_A},
    {"nom": "chemin et caractères réservés", "entree": {"code": "ABCDEFGH", "adresses": ["https://exemple.org/a b~c_d.e-f"]},
     "attendu": "partitions://appairer?v=1&code=ABCDEFGH&adresse=https%3A%2F%2Fexemple.org%2Fa%20b~c_d.e-f"},
    {"nom": "aucune adresse", "entree": {"code": "ABCDEFGH", "adresses": []}, "attendu": "partitions://appairer?v=1&code=ABCDEFGH"},
    {"nom": "texte non ASCII encodé en UTF-8", "entree": {"code": "ABCDEFGH", "adresses": ["é"]},
     "attendu": "partitions://appairer?v=1&code=ABCDEFGH&adresse=%C3%A9"},
    {"nom": "IPv6 entre crochets", "entree": {"code": "ABCDEFGH", "adresses": ["https://[2001:db8::1]:8050"]},
     "attendu": "partitions://appairer?v=1&code=ABCDEFGH&adresse=https%3A%2F%2F%5B2001%3Adb8%3A%3A1%5D%3A8050"},
    {"nom": "code à distance, juste après le code",
     "entree": {"code": "K7QM4XZP", "code_distant": "ABCDEFGHJKMNPQRS", "adresses": ["https://partitions.exemple.fr", "http://192.168.1.10:8050"]},
     "attendu": LIEN_DISTANT},
    {"nom": "code à distance null : comme s'il n'y était pas",
     "entree": {"code": "K7QM4XZP", "code_distant": None, "adresses": ["http://192.168.1.10:8050"]},
     "attendu": "partitions://appairer?v=1&code=K7QM4XZP&adresse=http%3A%2F%2F192.168.1.10%3A8050"},
]

# Ordre des essais d'une tablette : (nom, code, code à distance, adresses, [(adresse, code envoyé)]).
HTTPS, HTTP = "https://partitions.exemple.fr", "http://192.168.1.10:8050"
COURT, LONG = "K7QM4XZP", "ABCDEFGHJKMNPQRS"
ESSAIS = [
    ("les https d'abord, avec le code à distance ; puis la maison, avec le code court", COURT, LONG, [HTTPS, HTTP],
     [(HTTPS, LONG), (HTTP, COURT)]),
    ("même ordre quand le lien donne la maison en premier", COURT, LONG, [HTTP, HTTPS], [(HTTPS, LONG), (HTTP, COURT)]),
    ("plusieurs adresses : l'ordre du lien est gardé dans chaque groupe", COURT, LONG,
     ["http://nas.local:8050", "https://a.exemple.fr", HTTP, "https://b.exemple.fr"],
     [("https://a.exemple.fr", LONG), ("https://b.exemple.fr", LONG), ("http://nas.local:8050", COURT), (HTTP, COURT)]),
    ("sans adresse https, le code à distance ne part jamais", COURT, LONG, [HTTP], [(HTTP, COURT)]),
    ("sans adresse de la maison, le code court ne part jamais", COURT, LONG, [HTTPS], [(HTTPS, LONG)]),
    ("sans code à distance (NAS sans accès extérieur) : la maison d'abord", COURT, None, [HTTPS, HTTP], [(HTTP, COURT), (HTTPS, COURT)]),
    ("code à distance seul (saisie à la main) : jamais en http", None, LONG, [HTTPS, HTTP], [(HTTPS, LONG)]),
    ("aucune adresse", COURT, LONG, [], []),
]


def sha(texte):
    return hashlib.sha256(texte.encode("ascii")).hexdigest()


JETONS = ["0123456789abcdefghijklmnopqrstuvwxyzABCDEFG", "jeton-d-essai_qui-n-ouvre-rien-du-tout-0000"]
DEFIS = [bytes(range(32)), bytes([0xFF] * 32), bytes((7 * i + 3) % 256 for i in range(32))]
PREUVES = []
for jeton in JETONS:
    for defi in DEFIS:
        defi64 = base64.b64encode(defi).decode("ascii")
        empreinte_jeton = sha(jeton)
        PREUVES.append({
            "nom": f"jeton {JETONS.index(jeton) + 1}, défi {DEFIS.index(defi) + 1}",
            "entree": {"jeton": jeton, "defi": defi64},
            "attendu": {"empreinte_jeton": empreinte_jeton,
                        "preuve": hmac.new(empreinte_jeton.encode("ascii"), defi, hashlib.sha256).hexdigest()},
        })
DEFIS_INVALIDES = [
    ("trop court", base64.b64encode(bytes(31)).decode("ascii")),
    ("trop long", base64.b64encode(bytes(33)).decode("ascii")),
    ("sans « = » final", base64.b64encode(bytes(32)).decode("ascii")[:-1]),
    ("base64 « URL » (- et _)", base64.urlsafe_b64encode(bytes([0xFB, 0xFF] * 16)).decode("ascii")),
    ("caractère hors alphabet", "!" + base64.b64encode(bytes(32)).decode("ascii")[1:]),
    ("bits de remplissage non nuls", base64.b64encode(bytes(32)).decode("ascii")[:42] + "B="),
    ("vide", ""),
]

APPAIRAGE = {
    "version": 1,
    "description": (
        "Appairage d'une tablette (architecture §6.6) : normalisation et empreinte des codes, lien du QR code, ordre des essais, preuve d'identité "
        "(POST /api/v1/identite). Implémentation de référence : serveur/bibliotheque/appairage.py."
    ),
    "regles": [
        "Code : 8 caractères de l'alphabet Crockford « 0123456789ABCDEFGHJKMNPQRSTVWXYZ » (ni I, L, O, U), tirés par secrets.choice, affichés « ABCD-EFGH ».",
        "Code à distance (facultatif) : 16 caractères du même alphabet, tirés de la même façon, affichés « ABCD-EFGH-JKMN-PQRS » ; même saisie, mais il doit rester exactement 16 caractères. Il n'existe que si le NAS a une adresse https. Les deux codes appartiennent à la même demande : se servir de l'un consomme l'autre.",
        "Saisie : lettres ASCII a-z mises en majuscules (rien d'autre n'est converti) ; retirés : espace, tabulation, U+00A0, U+202F, « - », U+2010, U+2011, U+2013, U+2014, U+2212 ; puis O → 0, I → 1, L → 1 ; il doit rester exactement 8 caractères de l'alphabet, sinon le code est invalide (aucun appel au serveur).",
        "Empreinte (seule gardée en base) : SHA-256 de la forme normalisée (ASCII), en hexadécimal minuscule. Même calcul pour le jeton.",
        "Lien du QR : « partitions://appairer?v=1&code=<code normalisé>&code_distant=<code à distance normalisé>&adresse=<…>&adresse=<…> » (code_distant absent s'il n'y en a pas) : adresses dans l'ordre de PARTITIONS_ADRESSES, encodées en pourcent (RFC 3986 : tout sauf A-Z a-z 0-9 - . _ ~, octets UTF-8, hexadécimal majuscule).",
        "Lecture du lien : la partie avant « ? » doit valoir « partitions://appairer » (sans casse), sinon lien_invalide ; paramètres séparés par « & », nom et valeur décodés (« + » reste « + » ; « % » mal formé, caractère hors ASCII visible ou octets non UTF-8 : lien_invalide) ; premier v ≠ \"1\" ou absent : version_inconnue ; premier code absent ou invalide : code_invalide ; premier code_distant absent ou illisible : null, sans erreur (une appli qui ne le connaît pas l'ignore) ; paramètres inconnus ignorés.",
        "Adresses du lien : chacune doit contenir « :// » et être bien formée puis autorisée (adresses.json), après normalisation ; doublons retirés (le premier gardé) ; les autres sont rendues telles quelles dans « refusees ». Aucune adresse valable n'est pas une erreur : la tablette propose alors la saisie manuelle.",
        "Essais de la tablette : avec un code à distance, d'abord chaque adresse https avec ce code, puis chaque adresse http (la maison) avec le code court ; sans code à distance, les adresses http puis les https, avec le code court. Le code à distance n'est JAMAIS envoyé en http ; le code court n'est jamais envoyé en https quand il existe un code à distance.",
        "Preuve d'identité : défi = 32 octets aléatoires en base64 standard (44 caractères dont un « = » final, écriture canonique) ; preuve = HMAC-SHA256(clé = empreinte du jeton en hexadécimal minuscule, prise comme 64 octets ASCII ; message = les 32 octets du défi décodé), en hexadécimal minuscule. Défi mal formé : 400 côté serveur, jamais envoyé par la tablette. La tablette compare en temps constant.",
    ],
    "codes": [{"nom": explication, "entree": entree, "attendu": attendu} for entree, attendu, explication in CODES],
    "codes_distants": [{"nom": explication, "entree": entree, "attendu": attendu} for entree, attendu, explication in CODES_DISTANTS],
    "empreintes_code": [
        {"nom": code, "entree": code, "attendu": {"affiche": f"{code[:4]}-{code[4:]}", "empreinte": sha(code)}}
        for code in ("K7QM4XZP", "00000000", "ZZZZZZZZ", "ABCDEFG0")
    ],
    "empreintes_code_distant": [
        {"nom": code, "entree": code,
         "attendu": {"affiche": "-".join(code[debut:debut + 4] for debut in range(0, 16, 4)), "empreinte": sha(code)}}
        for code in ("ABCDEFGHJKMNPQRS", "0000000000000000", "ZZZZZZZZZZZZZZZZ", "K7QM4XZPK7QM4XZP")
    ],
    "qr": QR,
    "liens": [{"nom": nom, "entree": lien, "attendu": attendu} for nom, lien, attendu in LIENS],
    "essais": [
        {"nom": nom, "entree": {"code": code, "code_distant": distant, "adresses": adresses},
         "attendu": [{"adresse": adresse, "code": envoye} for adresse, envoye in attendu]}
        for nom, code, distant, adresses, attendu in ESSAIS
    ],
    "preuves": PREUVES,
    "defis_invalides": [{"nom": nom, "entree": defi, "attendu": {"erreur": "defi_invalide"}} for nom, defi in DEFIS_INVALIDES],
}

ecrire(sys.argv[1], ADRESSES)
ecrire(sys.argv[2], APPAIRAGE)
print(len(AUTORISEES) + len(REFUSEES), len(NORMALISATION), "/", len(CODES) + len(CODES_DISTANTS), len(ESSAIS), len(QR), len(LIENS), len(PREUVES), len(DEFIS_INVALIDES))
