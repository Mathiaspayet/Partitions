"""
Télécharger un fichier de Google Drive partagé par lien (architecture §14), et rien d'autre.

Un lien reçu de Claude n'est JAMAIS suivi : lire_lien() en tire l'identifiant du fichier (et sa clé de
ressource), contrôle leur forme, et adresse() construit elle-même l'adresse de téléchargement, chez
Google, en https. Les défenses contre une demande détournée (SSRF), toutes ici :

  - liste fermée d'hôtes, au départ comme à chaque redirection (HOTES, HOTE_CONTENU), https et port 443
    seulement, REDIRECTIONS_MAX au plus, chacune contrôlée avant d'être suivie ;
  - le nom d'hôte est résolu au moment de se connecter et la connexion est ouverte vers l'adresse
    vérifiée : jamais une adresse du réseau local, de la machine elle-même ou réservée ;
  - certificat vérifié contre le nom d'hôte ; aucun cookie, aucun identifiant, aucun proxy ;
  - délais (connexion, lecture) et taille maximale appliqués pendant la lecture ; durée totale
    (DUREE_MAX_S) contrôlée à chaque lecture sur la prise, en-têtes et redirections compris ;
  - le contenu est reconnu à ses premiers octets (importation/signatures.py), pas au type annoncé.

Deux sortes d'échec : Passager (réseau, Google indisponible ou limite atteinte) se retente ; Refuse, non.
Les essais (tests, essai de bout en bout) remplacent RESEAU par un faux Google local : tout le reste, dont
les contrôles ci-dessus, est le même code.
"""
import http.client
import io
import ipaddress
import re
import socket
import ssl
import time
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlsplit

from importation import signatures

HOTE_DRIVE = "drive.google.com"
HOTE_TELECHARGEMENT = "drive.usercontent.google.com"
HOTES = {HOTE_DRIVE, HOTE_TELECHARGEMENT}
# Serveurs de contenu de Drive, vers lesquels Google redirige parfois (« doc-0k-1c-docs... »).
HOTE_CONTENU = re.compile(r"doc-[0-9a-z]{1,10}-[0-9a-z]{1,10}-docs\.googleusercontent\.com")
HOTE_CONNEXION = "accounts.google.com"  # redirigé vers la connexion : le fichier n'est pas partagé par lien
# Page « êtes-vous un robot ? » (www.google.com/sorry/…) : trop de demandes depuis cette adresse. Jamais demandée.
HOTE_LIMITE = re.compile(r"(?:[a-z0-9-]+\.)*google\.(?:com|[a-z]{2}|com?\.[a-z]{2})")
CHEMIN_LIMITE = re.compile(r"/sorry(?:/.*)?")

LONGUEUR_MAX_LIEN = 500
IDENTIFIANT = re.compile(r"[A-Za-z0-9_-]{10,100}")
CLE = re.compile(r"[A-Za-z0-9_-]{1,100}")
CHEMIN_FICHIER = re.compile(r"/file/(?:u/\d{1,2}/)?d/([^/]+)(?:/(?:view|preview|edit)?)?")
CHEMIN_DOSSIER = re.compile(r"/drive/(?:u/\d{1,2}/|mobile/)?folders/|/folderview|/embeddedfolderview")

REDIRECTIONS_MAX = 5
DELAI_CONNEXION_S = 15
DELAI_LECTURE_S = 30
DUREE_MAX_S = 15 * 60
TAILLE_PAGE_HTML = 64 * 1024
BLOC = 256 * 1024

MESSAGE_NON_PARTAGE = (
    "Google a répondu par une page web au lieu du fichier : il n'est sans doute pas partagé par lien. Dans Google "
    "Drive, demandez à son propriétaire « Partager », « Tous les utilisateurs disposant du lien », puis redonnez le lien."
)
MESSAGE_LIMITE = "Google limite les téléchargements de ce fichier (trop de demandes récentes)."
MESSAGE_LENT = "Le téléchargement était trop lent : il a été interrompu."
# Ce qu'écrivent les pages de limite de Google (demandées en anglais, voir _suivre), en minuscules.
TEXTES_LIMITE = (
    "quota exceeded", "too many users", "download quota", "automated queries", "unusual traffic", "<title>sorry",
    "trafic exceptionnel",
)  # fmt: skip


class LienRefuse(ValueError):
    """Le lien donné ne désigne pas un fichier de Google Drive ; le message dit pourquoi et quoi faire."""


class EchecTelechargement(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class Refuse(EchecTelechargement):
    """Inutile de réessayer tel quel."""


class Passager(EchecTelechargement):
    """Peut marcher plus tard : à retenter, un nombre de fois borné."""


# ---------------------------------------------------------------------------
# Le lien
# ---------------------------------------------------------------------------


def lire_lien(lien):
    """(identifiant, clé de ressource) du fichier désigné par un lien Google Drive. Lève LienRefuse."""
    lien = lien.strip() if isinstance(lien, str) else ""
    if not lien:
        raise LienRefuse("Aucun lien : donnez le lien de partage du fichier (https://drive.google.com/file/d/…).")
    if len(lien) > LONGUEUR_MAX_LIEN:
        raise LienRefuse("Ce lien est trop long pour être un lien de partage de Google Drive.")
    try:
        morceaux = urlsplit(lien)
        hote, port = (morceaux.hostname or "").lower(), morceaux.port
    except ValueError:
        raise LienRefuse("Ce lien est illisible : recopiez le lien de partage du fichier.") from None
    if morceaux.scheme != "https" or hote != HOTE_DRIVE or port not in (None, 443) or morceaux.username is not None:
        raise LienRefuse(
            "Seuls les liens de fichiers Google Drive sont téléchargés (https://drive.google.com/file/d/…). Pour un "
            "autre fichier, récupérez-le vous-même puis envoyez-le avec preparer_envoi."
        )
    if CHEMIN_DOSSIER.match(morceaux.path):
        raise LienRefuse(
            "C'est le lien d'un dossier : l'appli ne télécharge que des fichiers. Listez le contenu du dossier (avec "
            "votre accès à Google Drive), puis donnez le lien de chaque fichier, avec le nom de son sous-dossier dans « dossier »."
        )
    parametres = parse_qs(morceaux.query)
    dans_le_chemin = CHEMIN_FICHIER.fullmatch(morceaux.path)
    if dans_le_chemin:
        identifiant = dans_le_chemin.group(1)
    elif morceaux.path in ("/open", "/uc"):
        identifiant = parametres.get("id", [""])[0]
    else:
        identifiant = ""
    cle = parametres.get("resourcekey", [""])[0]
    if not IDENTIFIANT.fullmatch(identifiant) or (cle and not CLE.fullmatch(cle)):
        raise LienRefuse(
            "Ce lien ne désigne pas un fichier de Google Drive. Formes reconnues : https://drive.google.com/file/d/…/view, "
            "https://drive.google.com/open?id=… ou https://drive.google.com/uc?id=…"
        )
    return identifiant, cle


def adresse(identifiant, cle=""):
    """L'adresse de téléchargement, construite ici à partir de l'identifiant contrôlé."""
    if not IDENTIFIANT.fullmatch(identifiant) or (cle and not CLE.fullmatch(cle)):
        raise ValueError("Identifiant de fichier Google Drive mal formé.")
    parametres = {"id": identifiant, "export": "download", "confirm": "t"}
    if cle:
        parametres["resourcekey"] = cle
    return f"https://{HOTE_TELECHARGEMENT}/download?{urlencode(parametres)}"


# ---------------------------------------------------------------------------
# Le réseau
# ---------------------------------------------------------------------------


class Reseau:
    """Comment joindre un hôte de la liste. Remplacé dans les essais par un faux Google local."""

    port = 443

    def contexte(self):
        return ssl.create_default_context()

    def adresses(self, hote):
        """Les adresses IP de l'hôte, demandées au moment de se connecter."""
        return [ligne[4][0] for ligne in socket.getaddrinfo(hote, self.port, type=socket.SOCK_STREAM)]

    def permise(self, ip):
        """Vrai pour une adresse d'Internet ; faux pour le réseau local, la machine elle-même, les plages réservées."""
        try:
            valeur = ipaddress.ip_address(ip.split("%")[0])
        except ValueError:
            return False
        if valeur.version == 6:
            valeur = valeur.ipv4_mapped or valeur.sixtofour or valeur
        return valeur.is_global and not (valeur.is_multicast or valeur.is_reserved)


RESEAU = Reseau()


def _delai(limite, au_plus):
    """Combien de secondes attendre encore : au plus « au_plus », et jamais après « limite ». Lève Passager."""
    reste = limite - time.monotonic()
    if reste <= 0:
        raise Passager(MESSAGE_LENT)
    return min(reste, au_plus)


class _LectureBornee(io.RawIOBase):
    """
    Ce qui arrive sur la prise, sans jamais dépasser la limite de durée : http.client lit les en-têtes et le
    corps par ici, donc un serveur qui envoie un octet de temps en temps ne retient pas le worker.
    """

    def __init__(self, prise, limite):
        self.prise, self.limite = prise, limite
        self.brut = prise.makefile("rb", buffering=0)

    def readable(self):
        return True

    def readinto(self, tampon):
        self.prise.settimeout(_delai(self.limite, DELAI_LECTURE_S))
        try:
            return self.brut.readinto(tampon)
        except TimeoutError:
            _delai(self.limite, DELAI_LECTURE_S)  # la durée totale est épuisée : on le dit ainsi
            raise

    def close(self):
        self.brut.close()
        super().close()


class _Prise:
    """Ce que http.client demande d'une prise pour lire une réponse : makefile()."""

    def __init__(self, prise, limite):
        self.prise, self.limite = prise, limite

    def makefile(self, _mode):
        return io.BufferedReader(_LectureBornee(self.prise, self.limite))


class _Connexion(http.client.HTTPSConnection):
    """Une connexion https ouverte vers une adresse vérifiée (http.client résoudrait le nom une seconde fois)."""

    def __init__(self, hote, reseau, limite):
        super().__init__(hote, timeout=DELAI_CONNEXION_S, context=reseau.contexte())
        self.reseau = reseau
        self.limite = limite
        self.response_class = lambda prise, **options: http.client.HTTPResponse(_Prise(prise, limite), **options)

    def connect(self):
        ips = [ip for ip in dict.fromkeys(self.reseau.adresses(self.host)) if self.reseau.permise(ip)]
        if not ips:
            raise Refuse(
                f"L'adresse de {self.host} mène au réseau local au lieu de Google : rien n'a été téléchargé. Vérifiez "
                "le DNS du NAS (DSM, Panneau de configuration, Réseau)."
            )
        derniere = None
        for ip in ips[:8]:
            try:
                brute = socket.create_connection((ip, self.reseau.port), _delai(self.limite, DELAI_CONNEXION_S))
            except OSError as erreur:
                derniere = erreur
                continue
            self.sock = self._context.wrap_socket(brute, server_hostname=self.host)
            return  # chaque lecture règle ensuite son délai (_LectureBornee)
        raise derniere


def _controler_adresse(url):
    """Hôte et chemin d'une adresse à demander, si elle est permise. Lève Refuse, ou Passager (limite de Google)."""
    try:
        morceaux = urlsplit(url)
        hote, port = (morceaux.hostname or "").lower(), morceaux.port
    except ValueError:
        raise Refuse("Google a redirigé vers une adresse illisible : rien n'a été téléchargé.") from None
    if hote == HOTE_CONNEXION:
        raise Refuse(MESSAGE_NON_PARTAGE)
    if morceaux.scheme == "https" and HOTE_LIMITE.fullmatch(hote) and CHEMIN_LIMITE.fullmatch(morceaux.path):
        raise Passager(MESSAGE_LIMITE)
    connu = hote in HOTES or HOTE_CONTENU.fullmatch(hote)
    if morceaux.scheme != "https" or not connu or port not in (None, 443) or morceaux.username is not None:
        raise Refuse(
            "Google a redirigé vers une adresse inattendue : rien n'a été téléchargé. Récupérez ce fichier autrement, "
            "puis déposez-le dans la page Import."
        )
    return hote, (morceaux.path or "/") + (f"?{morceaux.query}" if morceaux.query else "")


# ---------------------------------------------------------------------------
# Le téléchargement
# ---------------------------------------------------------------------------


def telecharger(identifiant, cle, sortie, *, taille_max, rappel=None):
    """
    Écrit le fichier dans « sortie » (fichier binaire ouvert) et renvoie {"nom", "taille", "genre"} : le nom
    donné par Google (ou « »), les octets reçus et le type reconnu (importation/signatures.py).
    « rappel » est appelé entre deux blocs. Lève Refuse ou Passager.
    """
    limite = time.monotonic() + DUREE_MAX_S
    try:
        return _suivre(adresse(identifiant, cle), sortie, taille_max, limite, rappel)
    except EchecTelechargement:
        raise
    except ssl.SSLCertVerificationError:
        raise Passager("Le certificat du serveur de Google n'a pas pu être vérifié (date du NAS, réseau filtré ?).") from None
    except (OSError, http.client.HTTPException) as erreur:  # DNS, connexion, délai dépassé, réponse coupée
        raise Passager(f"Google Drive n'a pas répondu correctement ({type(erreur).__name__}).") from erreur


ENTETES = {
    "User-Agent": "Partitions",
    "Accept": "*/*",
    "Accept-Language": "en",  # sans elle, Google choisit la langue de ses pages d'erreur, reconnues à leur texte
    "Connection": "close",
}


def _suivre(url, sortie, taille_max, limite, rappel):
    for _etape in range(REDIRECTIONS_MAX + 1):
        hote, chemin = _controler_adresse(url)
        connexion = _Connexion(hote, RESEAU, limite)
        try:
            connexion.request("GET", chemin, headers=ENTETES)
            reponse = connexion.getresponse()
            if reponse.status in (301, 302, 303, 307, 308):
                url = urljoin(url, reponse.getheader("Location") or "")
                continue
            return _recevoir(reponse, sortie, taille_max, limite, rappel)
        finally:
            connexion.close()
    raise Refuse("Google a redirigé trop de fois : rien n'a été téléchargé. Vérifiez que le fichier est partagé par lien.")


def _recevoir(reponse, sortie, taille_max, limite, rappel):
    if reponse.status == 429 or reponse.status >= 500:
        raise Passager(MESSAGE_LIMITE if reponse.status == 429 else f"Google Drive est indisponible (erreur {reponse.status}).")
    if reponse.status != 200:
        _refuser_la_page(reponse.read(TAILLE_PAGE_HTML), reponse.status)
    if (reponse.getheader("Content-Encoding") or "identity").lower() != "identity":
        raise Passager("Google a envoyé le fichier sous une forme compressée inattendue.")
    annoncee = reponse.getheader("Content-Length") or ""
    annoncee = int(annoncee) if annoncee.isdigit() else None
    if annoncee is not None and annoncee > taille_max:
        raise Refuse(_trop_gros(taille_max))
    debut = b""
    while len(debut) < signatures.OCTETS_A_LIRE and len(debut) != annoncee:
        bloc = reponse.read1(signatures.OCTETS_A_LIRE - len(debut))
        if not bloc:
            break
        debut += bloc
    genre = signatures.reconnaitre(debut)
    if genre is None:
        if signatures.est_une_page_web(debut):
            _refuser_la_page(debut + reponse.read(TAILLE_PAGE_HTML), reponse.status)
        if not debut:
            raise Passager("Google a envoyé un fichier vide.")
        raise Refuse(
            "Ce fichier n'est ni un PDF ni une photo (JPEG, PNG, HEIC) : l'appli ne sait pas l'importer. Enregistrez-le "
            "en PDF dans Google Drive, puis donnez le lien du PDF."
        )
    taille = 0
    bloc = debut
    while bloc:
        taille += len(bloc)
        if taille > taille_max:
            raise Refuse(_trop_gros(taille_max))
        if time.monotonic() > limite:
            raise Passager(MESSAGE_LENT)
        try:
            sortie.write(bloc)
        except OSError as erreur:
            raise Passager("Le NAS n'a pas pu écrire ce fichier (disque plein ?).") from erreur
        if rappel is not None:
            rappel()
        bloc = reponse.read1(BLOC) if taille != annoncee else b""
    if annoncee is not None and taille < annoncee:
        raise Passager("Le téléchargement s'est interrompu avant la fin du fichier.")
    return {"nom": _nom_annonce(reponse.getheader("Content-Disposition") or ""), "taille": taille, "genre": genre}


def _trop_gros(taille_max):
    return (
        f"Ce fichier est trop gros pour être reçu (plus de {taille_max // (1024 * 1024)} Mo). Découpez-le en plusieurs "
        "fichiers, puis donnez leurs liens."
    )


def _refuser_la_page(contenu, statut):
    """Une page web (ou une erreur) à la place du fichier : limite de Google, fichier absent, ou pas partagé."""
    texte = contenu.decode("utf-8", "replace").lower()
    if any(marque in texte for marque in TEXTES_LIMITE):
        raise Passager(MESSAGE_LIMITE)
    if statut == 404:
        raise Refuse(
            "Google ne trouve pas ce fichier : il a été effacé, le lien est incomplet, ou il n'est pas partagé par lien. "
            "Vérifiez le lien et son partage (« Tous les utilisateurs disposant du lien »), puis redonnez-le."
        )
    raise Refuse(MESSAGE_NON_PARTAGE)


def _nom_annonce(disposition):
    """Le nom de fichier de l'en-tête Content-Disposition (forme UTF-8 d'abord), ou « »."""
    etendu = re.search(r"filename\*=UTF-8''([^;]+)", disposition, re.IGNORECASE)
    if etendu:
        return unquote(etendu.group(1), errors="replace").strip()
    simple = re.search(r'filename="([^"]*)"', disposition, re.IGNORECASE)
    if not simple:
        return ""
    # http.client lit les en-têtes en latin-1 ; Google y écrit de l'UTF-8.
    try:
        return simple.group(1).encode("latin-1").decode("utf-8").strip()
    except (UnicodeEncodeError, UnicodeDecodeError):
        return simple.group(1).strip()
