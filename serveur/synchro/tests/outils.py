"""Outils communs aux tests de l'API des tablettes (appairage, jeton, PDF réels dans une bibliothèque temporaire)."""
import base64
import hashlib
import logging
import os
import shutil
from pathlib import Path

from django.conf import settings
from django.urls import reverse

from bibliotheque.models import Fichier
from bibliotheque.tests.outils import DossiersTemporaires, creer_compte  # noqa: F401 - réexportés
from synchro import services


def pdf_contrat(nom="reperes.pdf"):
    """Les octets d'un PDF d'essai de contrats/pdf/ (vrai PDF, plusieurs pages)."""
    return (Path(settings.PARTITIONS_CONTRATS) / "pdf" / nom).read_bytes()


def ranger_pdf(bibliotheque, chemin_rel, octets=None):
    """Écrit un PDF dans la bibliothèque temporaire et crée son Fichier (taille, date et empreinte justes)."""
    octets = pdf_contrat() if octets is None else octets
    chemin = Path(bibliotheque) / chemin_rel
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(octets)
    etat = os.stat(chemin)
    import pypdfium2

    document = pypdfium2.PdfDocument(str(chemin))
    try:
        nb_pages = len(document)
    finally:
        document.close()
    return Fichier.objects.create(
        sha256=hashlib.sha256(octets).hexdigest(),
        chemin=chemin_rel,
        taille=etat.st_size,
        mtime=etat.st_mtime,
        nb_pages=nb_pages,
    )


def entete_jeton(jeton):
    return {"HTTP_AUTHORIZATION": f"Bearer {jeton}"}


def defi(octets=None):
    """Un défi de 32 octets en base64 standard (44 caractères)."""
    return base64.b64encode(octets if octets is not None else os.urandom(32)).decode("ascii")


JOURNAUX = (
    "partitions.api",
    "partitions.appairage",
    "partitions.fichiers",
    "django.request",
    "django.security.csrf",
    "comptes.views",
)


class Silencieux:
    """Mixin : les refus normaux de l'API (401, 422…) ne remplissent pas la sortie des tests."""

    def setUp(self):
        super().setUp()
        for nom in JOURNAUX:
            journal = logging.getLogger(nom)
            ancien = journal.level
            journal.setLevel(logging.CRITICAL)
            self.addCleanup(journal.setLevel, ancien)


class AvecTablette(Silencieux):
    """Mixin : appairer() relie une tablette à un compte par la vraie API et renvoie (jeton, json)."""

    def appairer(self, compte, *, nom="Tablette d'essai", modele="Essai", version_app="57", ip="192.168.1.30"):
        code, _objet = services.creer_code(compte)
        reponse = self.client.post(
            reverse("api:appairage"),
            {"code": code, "nom": nom, "modele": modele, "version_app": version_app},
            content_type="application/json",
            REMOTE_ADDR=ip,
        )
        self.assertEqual(reponse.status_code, 201, reponse.content)
        donnees = reponse.json()
        return donnees["jeton"], donnees

    def api(self, methode, nom, jeton=None, *, args=(), donnees=None, requete="", **entetes):
        """Appelle l'API avec le jeton (corps JSON pour POST et PATCH)."""
        adresse = reverse(f"api:{nom}", args=args) + (f"?{requete}" if requete else "")
        if jeton is not None:
            entetes.update(entete_jeton(jeton))
        appel = getattr(self.client, methode.lower())
        if methode.upper() in ("POST", "PATCH") and not isinstance(donnees, (bytes, str)):
            return appel(adresse, donnees if donnees is not None else {}, content_type="application/json", **entetes)
        if donnees is not None:
            return appel(adresse, donnees, content_type="application/json", **entetes)
        return appel(adresse, **entetes)


def contenu(reponse):
    """Le corps d'une réponse, qu'elle soit diffusée par morceaux (fichiers) ou non."""
    if getattr(reponse, "streaming", False):
        return b"".join(reponse.streaming_content)
    return reponse.content


def copier_dans(source, destination):
    shutil.copyfile(source, destination)
