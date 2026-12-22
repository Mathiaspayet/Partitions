"""
Un faux Google Drive local (aucun test ici), en vrai https : il remplace connecteur.drive.RESEAU, donc tout
le reste du téléchargement (adresse construite, redirections, contrôles, taille, signature) est celui de
l'appli. Sert aussi à l'essai de bout en bout :

    with FauxGoogle() as google:
        google.fichiers["<identifiant>"] = google.fichier(contenu, nom="…")
        with mock.patch.object(drive, "RESEAU", google.reseau): ...
"""
import datetime
import ssl
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from connecteur import drive

HOTES = ["drive.google.com", "drive.usercontent.google.com", "doc-0k-1c-docs.googleusercontent.com"]
PAGE_CONNEXION = b"<!DOCTYPE html><html><head><title>Google Drive: Sign-in</title></head><body>Sign in</body></html>"
PAGE_LIMITE = b"<!DOCTYPE html><html><head><title>Google Drive - Quota exceeded</title></head><body>Too many users</body></html>"


def certificat(hotes, dossier):
    """Un certificat auto-signé pour ces hôtes ; renvoie son chemin (certificat et clé dans le même fichier)."""
    cle = ec.generate_private_key(ec.SECP256R1())
    nom = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Faux Google des tests")])
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(nom)
        .issuer_name(nom)
        .public_key(cle.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(maintenant - datetime.timedelta(days=1))
        .not_valid_after(maintenant + datetime.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(hote) for hote in hotes]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(cle, hashes.SHA256())
    )
    chemin = Path(dossier) / "faux-google.pem"
    chemin.write_bytes(
        cle.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        + cert.public_bytes(serialization.Encoding.PEM)
    )
    return chemin


class ReseauLocal(drive.Reseau):
    """Tous les hôtes mènent au faux Google, et lui seul est permis ; le certificat reste vérifié."""

    def __init__(self, port, certificat):
        self.port = port
        self.certificat = certificat
        self.demandes = []  # hôtes résolus, dans l'ordre

    def contexte(self):
        return ssl.create_default_context(cafile=str(self.certificat))

    def adresses(self, hote):
        self.demandes.append(hote)
        return ["127.0.0.1"]

    def permise(self, ip):
        return ip == "127.0.0.1"


class FauxGoogle:
    def __init__(self, hotes=None):
        self.fichiers = {}  # identifiant -> fonction(gestionnaire HTTP)
        self.recues = []  # (hôte, chemin, en-têtes) de chaque demande
        self._dossier = tempfile.TemporaryDirectory(prefix="partitions-faux-google-")
        self.certificat = certificat(hotes or HOTES, self._dossier.name)

    def __enter__(self):
        faux = self

        class Gestionnaire(BaseHTTPRequestHandler):
            def do_GET(self):
                faux.recues.append((self.headers.get("Host"), self.path, dict(self.headers)))
                identifiant = parse_qs(urlsplit(self.path).query).get("id", [""])[0]
                faux.fichiers.get(identifiant, FauxGoogle.absent)(self)

            def log_message(self, *arguments):
                pass

        class Serveur(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass  # le client coupe exprès (fichier trop gros, certificat refusé)

        self.serveur = Serveur(("127.0.0.1", 0), Gestionnaire)
        contexte = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        contexte.load_cert_chain(self.certificat)
        self.serveur.socket = contexte.wrap_socket(self.serveur.socket, server_side=True, do_handshake_on_connect=False)
        self.fil = threading.Thread(target=self.serveur.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.fil.start()
        self.reseau = ReseauLocal(self.serveur.server_address[1], self.certificat)
        return self

    def __exit__(self, *_):
        self.serveur.shutdown()
        self.serveur.server_close()
        self.fil.join(timeout=5)
        self._dossier.cleanup()

    # Réponses possibles ---------------------------------------------------

    @staticmethod
    def reponse(contenu, *, statut=200, genre="application/octet-stream", nom=None, annonce=None, entetes=None):
        """Une réponse complète ; « annonce » : une taille annoncée différente de la vraie (0 : aucune)."""

        def repondre(gestionnaire):
            gestionnaire.send_response(statut)
            gestionnaire.send_header("Content-Type", genre)
            if annonce != 0:
                gestionnaire.send_header("Content-Length", str(annonce or len(contenu)))
            if nom is not None:
                gestionnaire.send_header("Content-Disposition", f"attachment; filename=\"fichier\"; filename*=UTF-8''{quote(nom)}")
            for cle, valeur in (entetes or {}).items():
                gestionnaire.send_header(cle, valeur)
            gestionnaire.end_headers()
            gestionnaire.wfile.write(contenu)
            gestionnaire.close_connection = True

        return repondre

    @staticmethod
    def fichier(contenu, nom=None):
        return FauxGoogle.reponse(contenu, nom=nom)

    @staticmethod
    def redirection(vers, statut=302):
        return FauxGoogle.reponse(b"", statut=statut, entetes={"Location": vers})

    @staticmethod
    def absent(gestionnaire):
        FauxGoogle.reponse(b"<html>Not Found</html>", statut=404, genre="text/html")(gestionnaire)

    non_partage = staticmethod(lambda gestionnaire: FauxGoogle.reponse(PAGE_CONNEXION, genre="text/html; charset=utf-8")(gestionnaire))
    limite = staticmethod(lambda gestionnaire: FauxGoogle.reponse(PAGE_LIMITE, genre="text/html; charset=utf-8")(gestionnaire))
