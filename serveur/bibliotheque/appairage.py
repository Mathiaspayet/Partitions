"""
Appairage et adresses (architecture §6.6) : fonctions pures de référence.

Mêmes règles dans le noyau Kotlin (PolitiqueAdresses, lecture du QR, preuve d'identité) ; cas communs
dans contrats/adresses.json et contrats/appairage.json. Le module synchro (codes, jetons, vue
/api/v1/identite) et la validation de PARTITIONS_ADRESSES s'appuient sur ces fonctions.

Tout est analysé à la main, sans bibliothèque d'URL : les analyseurs d'URL des trois langages ne
sont pas d'accord entre eux sur les cas limites (« 192.168.1 », « 0x7f.1 », ports « 0080 »…).
"""
import base64
import binascii
import hashlib
import hmac
import re

# ---------------------------------------------------------------------------
# Politique des adresses
# ---------------------------------------------------------------------------

SCHEMAS = ("http", "https")
_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
_IPV4_PARTIE = re.compile(r"^(0|[1-9][0-9]{0,2})$")
_IPV6 = re.compile(r"^[0-9a-f:.]+$")


def _caracteres_valides(texte):
    """Seulement de l'ASCII visible : ni espace, ni caractère de contrôle, ni accent."""
    return all(0x21 <= ord(caractere) <= 0x7E for caractere in texte)


def _ipv4(hote):
    """(a, b, c, d) si l'hôte est une IPv4 écrite strictement (4 nombres de 0 à 255, sans zéro en tête)."""
    parties = hote.split(".")
    if len(parties) != 4 or not all(_IPV4_PARTIE.match(partie) for partie in parties):
        return None
    nombres = tuple(int(partie) for partie in parties)
    return nombres if all(nombre <= 255 for nombre in nombres) else None


def _ipv4_privee(octets):
    """10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16 ou 169.254.0.0/16 (réseau local, liaison locale)."""
    a, b = octets[0], octets[1]
    return a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168) or (a == 169 and b == 254)


def _nom_valide(hote):
    """Nom DNS : étiquettes [a-z0-9-] de 1 à 63 caractères, sans tiret au bord, 253 caractères au plus."""
    if len(hote) > 253:
        return False
    etiquettes = hote.split(".")
    if not all(_LABEL.match(etiquette) for etiquette in etiquettes):
        return False
    # Un dernier niveau tout en chiffres ressemble à une IPv4 : il doit alors en être une, stricte.
    return not etiquettes[-1].isdigit()


def analyser_adresse(texte):
    """
    Découpe une adresse « schema://hote[:port][/chemin] » ; renvoie {"schema", "hote", "port",
    "chemin", "genre"} (genre : ipv4, ipv6 ou nom ; schéma et hôte en minuscules ; port entier ou
    None ; chemin sans « / » final) ou None si l'adresse est mal formée.
    """
    if not isinstance(texte, str) or not texte or not _caracteres_valides(texte):
        return None
    schema, separateur, reste = texte.partition("://")
    schema = schema.lower()
    if not separateur or schema not in SCHEMAS:
        return None
    if "?" in reste or "#" in reste:
        return None  # une adresse de serveur n'a ni paramètres ni ancre
    autorite, barre, chemin = reste.partition("/")
    chemin = (barre + chemin).rstrip("/")
    if not autorite or "@" in autorite:
        return None  # pas d'identifiants dans l'adresse
    port = None
    if autorite.startswith("["):
        fin = autorite.find("]")
        if fin < 0:
            return None
        hote, suite = autorite[1:fin].lower(), autorite[fin + 1:]
        if not hote or not _IPV6.match(hote) or hote.count(":") < 2:
            return None
        genre = "ipv6"
        if suite:
            if not suite.startswith(":"):
                return None
            port = suite[1:]
    else:
        hote, deux_points, port_texte = autorite.partition(":")
        hote = hote.lower()
        if deux_points:
            port = port_texte
        if _ipv4(hote):
            genre = "ipv4"
        elif _nom_valide(hote):
            genre = "nom"
        else:
            return None
    if port is not None:
        if not port.isdigit() or len(port) > 5 or not 1 <= int(port) <= 65535:
            return None
        port = int(port)
    return {"schema": schema, "hote": hote, "port": port, "chemin": chemin, "genre": genre}


def adresse_autorisee(texte):
    """
    Politique des adresses (§6.6) : https toujours (adresse bien formée) ; http seulement vers une
    IPv4 privée (10/8, 172.16/12, 192.168/16, 169.254/16) ou un nom en « .local ».
    """
    adresse = analyser_adresse(texte)
    if adresse is None:
        return False
    if adresse["schema"] == "https":
        return True
    if adresse["genre"] == "ipv4":
        return _ipv4_privee(_ipv4(adresse["hote"]))
    if adresse["genre"] == "nom":
        etiquettes = adresse["hote"].split(".")
        return len(etiquettes) >= 2 and etiquettes[-1] == "local"
    return False


def normaliser_adresse(texte):
    """
    Adresse tapée à la main ou lue dans PARTITIONS_ADRESSES -> forme canonique, ou None si elle est
    mal formée : espaces retirés aux bords, « http:// » ajouté s'il n'y a pas de schéma, schéma et
    hôte en minuscules, port sans zéro en tête, « / » final retiré.
    """
    if not isinstance(texte, str):
        return None
    texte = texte.strip()
    if "://" not in texte:
        texte = "http://" + texte
    adresse = analyser_adresse(texte)
    if adresse is None:
        return None
    hote = f"[{adresse['hote']}]" if adresse["genre"] == "ipv6" else adresse["hote"]
    port = f":{adresse['port']}" if adresse["port"] is not None else ""
    return f"{adresse['schema']}://{hote}{port}{adresse['chemin']}"


# ---------------------------------------------------------------------------
# Code d'appairage
# ---------------------------------------------------------------------------

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32 : ni I, ni L, ni O, ni U
LONGUEUR_CODE = 8  # le code de la maison (40 bits) : seulement en direct, sur le réseau de la maison
LONGUEUR_CODE_DISTANT = 16  # le code à distance (80 bits) : seulement en https
SEPARATEURS = " \t\u00a0\u202f-\u2010\u2011\u2013\u2014\u2212"  # espaces et tirets tolérés à la saisie
CONFUSIONS = {"O": "0", "I": "1", "L": "1"}


def normaliser_code(texte, longueur=LONGUEUR_CODE):
    """
    Code saisi -> 8 caractères de l'alphabet, ou None : lettres ASCII mises en majuscules, espaces et
    tirets de la liste fermée SEPARATEURS retirés, O lu 0, I et L lus 1.
    """
    if not isinstance(texte, str):
        return None
    code = []
    for caractere in texte:
        if caractere in SEPARATEURS:
            continue
        if "a" <= caractere <= "z":
            caractere = caractere.upper()
        code.append(CONFUSIONS.get(caractere, caractere))
    code = "".join(code)
    if len(code) != longueur or any(caractere not in ALPHABET for caractere in code):
        return None
    return code


def normaliser_code_distant(texte):
    """Code à distance saisi -> 16 caractères de l'alphabet, ou None (mêmes règles de saisie)."""
    return normaliser_code(texte, LONGUEUR_CODE_DISTANT)


def afficher_code(code):
    """Par groupes de quatre : « ABCDEFGH » -> « ABCD-EFGH », et de même pour les 16 caractères du code à distance."""
    return "-".join(code[debut:debut + 4] for debut in range(0, len(code), 4))


def empreinte(texte):
    """SHA-256 en hexadécimal minuscule (code d'appairage normalisé ou jeton), seul gardé en base."""
    return hashlib.sha256(texte.encode("ascii")).hexdigest()


# ---------------------------------------------------------------------------
# Lien du QR code
# ---------------------------------------------------------------------------

PREFIXE_LIEN = "partitions://appairer"
VERSION_LIEN = "1"
_NON_RESERVES = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def encoder(texte):
    """Encodage-pourcent (RFC 3986) : tout sauf les caractères non réservés, en UTF-8, hexadécimal majuscule."""
    return "".join(
        chr(octet) if chr(octet) in _NON_RESERVES else f"%{octet:02X}" for octet in texte.encode("utf-8")
    )


def decoder(texte):
    """Inverse d'encoder ; « + » reste un « + ». None si l'encodage est invalide."""
    octets = bytearray()
    index = 0
    while index < len(texte):
        caractere = texte[index]
        if caractere == "%":
            chiffres = texte[index + 1:index + 3]
            if len(chiffres) != 2 or not all(c in "0123456789abcdefABCDEF" for c in chiffres):
                return None
            octets.append(int(chiffres, 16))
            index += 3
        else:
            if ord(caractere) > 0x7E or ord(caractere) < 0x21:
                return None
            octets.append(ord(caractere))
            index += 1
    try:
        return octets.decode("utf-8")
    except UnicodeDecodeError:
        return None


def lien_qr(code, adresses, code_distant=None):
    """
    partitions://appairer?v=1&code=ABCDEFGH[&code_distant=<16 caractères>]&adresse=<encodée>&…
    (adresses dans l'ordre donné). Une appli qui ne connaît pas code_distant l'ignore.
    """
    parametres = [f"v={VERSION_LIEN}", f"code={code}"]
    if code_distant:
        parametres.append(f"code_distant={code_distant}")
    parametres += [f"adresse={encoder(adresse)}" for adresse in adresses]
    return PREFIXE_LIEN + "?" + "&".join(parametres)


def lire_lien_qr(lien):
    """
    Lien lu par la caméra -> {"code", "code_distant", "adresses", "refusees"} ou {"erreur":
    lien_invalide | version_inconnue | code_invalide}. « code_distant » vaut None s'il est absent ou
    illisible (le reste du lien sert quand même). Les adresses sont normalisées, sans doublon, dans
    l'ordre ; celles que la politique refuse sont rendues telles quelles dans « refusees ». Les
    paramètres inconnus sont ignorés ; pour v, code et code_distant, le premier compte.
    """
    if not isinstance(lien, str):
        return {"erreur": "lien_invalide"}
    debut, point_interrogation, requete = lien.partition("?")
    if not point_interrogation or debut.lower() != PREFIXE_LIEN:
        return {"erreur": "lien_invalide"}
    parametres = []
    for morceau in requete.split("&") if requete else []:
        nom, _, valeur = morceau.partition("=")
        nom, valeur = decoder(nom), decoder(valeur)
        if nom is None or valeur is None:
            return {"erreur": "lien_invalide"}
        parametres.append((nom, valeur))
    versions = [valeur for nom, valeur in parametres if nom == "v"]
    if not versions or versions[0] != VERSION_LIEN:
        return {"erreur": "version_inconnue"}
    codes = [valeur for nom, valeur in parametres if nom == "code"]
    code = normaliser_code(codes[0]) if codes else None
    if code is None:
        return {"erreur": "code_invalide"}
    codes_distants = [valeur for nom, valeur in parametres if nom == "code_distant"]
    code_distant = normaliser_code_distant(codes_distants[0]) if codes_distants else None
    adresses, refusees = [], []
    for nom, valeur in parametres:
        if nom != "adresse":
            continue
        adresse = normaliser_adresse(valeur) if "://" in valeur else None
        if adresse is None or not adresse_autorisee(adresse):
            refusees.append(valeur)
        elif adresse not in adresses:
            adresses.append(adresse)
    return {"code": code, "code_distant": code_distant, "adresses": adresses, "refusees": refusees}


def essais_appairage(code, code_distant, adresses):
    """
    Ce qu'une tablette essaie, dans l'ordre : [(adresse, code à envoyer)]. Avec un code à distance,
    d'abord les adresses https avec ce code, puis celles de la maison (http) avec le code court (une box
    ne sait pas toujours revenir sur sa propre adresse publique). Sans code à distance, la maison d'abord.

    Le code à distance n'est JAMAIS envoyé en http : il y circulerait en clair, et un faux NAS sur un
    Wi-Fi étranger n'aurait plus qu'à l'envoyer au vrai par https. Le code court n'est jamais envoyé en
    https quand il existe un code à distance : le NAS le refuserait.
    """
    en_https = [adresse for adresse in adresses if adresse.startswith("https://")]
    a_la_maison = [adresse for adresse in adresses if not adresse.startswith("https://")]
    if code_distant is None:
        return [(adresse, code) for adresse in a_la_maison + en_https]
    essais = [(adresse, code_distant) for adresse in en_https]
    if code is not None:
        essais += [(adresse, code) for adresse in a_la_maison]
    return essais


# ---------------------------------------------------------------------------
# Preuve d'identité (POST /api/v1/identite)
# ---------------------------------------------------------------------------

TAILLE_DEFI = 32
_BASE64 = re.compile(r"^[A-Za-z0-9+/]{43}=$")  # 32 octets en base64 standard : 43 caractères et un « = »


def decoder_defi(defi):
    """Défi en base64 standard (44 caractères, avec « = ») -> 32 octets ; None s'il est mal formé."""
    if not isinstance(defi, str) or not _BASE64.match(defi):
        return None
    try:
        octets = base64.b64decode(defi, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(octets) != TAILLE_DEFI or base64.b64encode(octets).decode("ascii") != defi:
        return None  # écriture non canonique (bits de remplissage non nuls)
    return octets


def preuve_identite(empreinte_jeton, defi):
    """
    HMAC-SHA256 en hexadécimal minuscule ; clé = SHA-256 du jeton en hexadécimal minuscule (les 64
    caractères ASCII, ce que le serveur garde), message = les 32 octets du défi décodé. ValueError
    si le défi est mal formé.
    """
    message = decoder_defi(defi)
    if message is None:
        raise ValueError("Défi mal formé : 32 octets en base64 standard attendus.")
    return hmac.new(empreinte_jeton.lower().encode("ascii"), message, hashlib.sha256).hexdigest()


def preuve_concorde(preuve_recue, empreinte_jeton, defi):
    """Vérification côté tablette, en temps constant."""
    try:
        attendue = preuve_identite(empreinte_jeton, defi)
    except ValueError:
        return False
    return isinstance(preuve_recue, str) and hmac.compare_digest(preuve_recue, attendue)
