"""
De quand est une partition reçue ? Sert à choisir entre deux versions d'une même partie (architecture §4.1).

Deux dates, montrées toutes les deux quand on les a, car aucune ne suffit :
- celle du fichier, notée à la réception dans Import.originaux (« date ») : fichier déposé dans « À importer », lu dans
  un dossier du NAS, ou annoncé par le navigateur. Pour un fichier téléchargé, c'est le jour du téléchargement. Celle
  du jour même de la réception ne dit rien : elle n'est pas montrée ;
- celle de la création écrite dans le PDF. C'est la seule connue pour un fichier reçu avant cette règle.
À défaut : le jour de la réception. On ne compare jamais une date de fichier à une date de PDF (verification.js).

Rien n'est jamais trié ni choisi d'après ces dates : elles sont montrées, la personne décide.
"""
import datetime as dt
import functools
import logging
import re
from dataclasses import dataclass

from django.utils import timezone
from django.utils.formats import date_format

from bibliotheque import fichiers

from .models import Import

logger = logging.getLogger(__name__)

PREMIERE_DATE = dt.date(1990, 1, 1)  # avant : une horloge jamais réglée (1970, 1980), pas une date


@dataclass(frozen=True)
class DateFichier:
    recu: dt.date
    fichier: dt.date | None = None
    pdf: dt.date | None = None

    @property
    def connue(self):
        """Faux si l'on ne sait que le jour de la réception."""
        return bool(self.fichier or self.pdf)

    @property
    def texte(self):
        phrases = []
        if self.fichier:
            phrases.append(f"fichier du {date_format(self.fichier, 'j F Y')}")
        if self.pdf and self.pdf != self.fichier:
            phrases.append(f"PDF créé le {date_format(self.pdf, 'j F Y')}")
        return ", ".join(phrases) or f"reçu le {date_format(self.recu, 'j F Y')}"

    def pour_page(self):
        """Pour verification.js : le texte, et chaque date connue à part, pour ne comparer que ce qui se compare."""
        return {
            "texte": self.texte,
            "fichier": self.fichier.isoformat() if self.fichier else None,
            "pdf": self.pdf.isoformat() if self.pdf else None,
        }


def noter(horodatage):
    """La date d'un fichier (secondes, comme st_mtime) à garder dans Import.originaux : {} si elle n'est pas croyable."""
    try:
        quand = dt.datetime.fromtimestamp(float(horodatage), tz=dt.timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return {}
    if quand.date() < PREMIERE_DATE or quand > timezone.now() + dt.timedelta(days=1):
        return {}
    return {"date": quand.replace(microsecond=0).isoformat().replace("+00:00", "Z")}


def du_navigateur(millisecondes):
    """« File.lastModified » (millisecondes, en texte) en secondes, ou None."""
    try:
        return int(millisecondes) / 1000
    except (TypeError, ValueError, OverflowError):
        return None


def de_l_arrivee(etat_disque, imp):
    """
    L'horodatage que porte un fichier reçu (services.recevoir l'a posé sur l'arrivée), ou None : sans date annoncée,
    c'est l'heure de l'envoi, qui n'est pas une date de la partition.
    """
    return etat_disque.st_mtime if etat_disque.st_mtime < imp.cree_le.timestamp() - 60 else None


def _jour_note(original):
    try:
        return timezone.localtime(dt.datetime.fromisoformat(original["date"])).date()
    except (KeyError, TypeError, ValueError):
        return None


@functools.lru_cache(maxsize=2000)
def _jour_du_pdf(sha256, chemin):
    """Le jour écrit dans un PDF de Originaux/, ou None (un original ne change jamais : lu une fois)."""
    import pypdfium2 as pdfium

    from bibliotheque.miniatures import _verrou_pdfium

    try:
        with _verrou_pdfium:
            document = pdfium.PdfDocument(str(fichiers.chemin_absolu(chemin)))
            try:
                ecrite = document.get_metadata_value("CreationDate")  # pas ModDate : un simple réenregistrement la change
            finally:
                document.close()
    except Exception as erreur:  # noqa: BLE001 - absent, protégé ou abîmé : on ne sait pas, rien de plus
        logger.info("Date du PDF %s illisible : %s", sha256[:12], erreur)
        return None
    trouve = re.match(r"(?:D:)?(\d{4})(\d{2})(\d{2})", ecrite or "")
    try:
        jour = dt.date(*map(int, trouve.groups())) if trouve else None
    except ValueError:
        return None
    return jour if jour is not None and PREMIERE_DATE <= jour <= timezone.localdate() else None


def de_l_import(imp):
    """La DateFichier d'un import (celle de la photo la plus récente si plusieurs forment la partition)."""
    recu = timezone.localtime(imp.cree_le).date()
    originaux = imp.originaux or []
    notes = [jour for jour in map(_jour_note, originaux) if jour is not None]
    fichier = max(notes) if notes and max(notes) < recu else None
    pdf = None
    if len(originaux) == 1 and str(originaux[0].get("chemin", "")).lower().endswith(".pdf"):
        pdf = _jour_du_pdf(originaux[0].get("sha256") or "", originaux[0]["chemin"])
    return DateFichier(recu, fichier, pdf)


def des_fichiers(liste):
    """{Fichier.pk: DateFichier} pour ces fichiers de la bibliothèque, d'après l'import dont chacun vient."""
    liste = list(liste)
    imports = Import.objects.only("originaux", "cree_le").in_bulk({f.import_origine_id for f in liste} - {None})
    return {
        fichier.pk: (
            de_l_import(imports[fichier.import_origine_id])
            if fichier.import_origine_id in imports
            else DateFichier(timezone.localtime(fichier.cree_le).date())
        )
        for fichier in liste
    }
