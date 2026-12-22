"""
Écritures sur le NAS (architecture §3) : SEUL module qui crée, déplace ou efface des fichiers dans la
bibliothèque et dans les sauvegardes.

Règles (testées) :
- Jamais d'écrasement : on écrit d'abord un fichier caché « .<nom>.<aléa>.partitions-partiel » dans
  le dossier final (ouverture exclusive), fsync, puis os.link(partiel, final). os.link échoue si le
  nom existe déjà : on essaie alors « nom (2) », « nom (3) »... Enfin on retire le partiel.
- os.replace et os.rename vers un nom final sont interdits ici, sauf dans remplacer_index()
  (index-bibliotheque.csv est régénéré, ce n'est pas une donnée reçue).
- Un fichier existant de Originaux/ n'est jamais ouvert en écriture, déplacé ni effacé.
- Chaque fichier et dossier créé est redonné au compte du NAS (PARTITIONS_PUID/PGID) quand l'appli
  tourne en root. Jamais de chmod (il ferait sortir le fichier des ACL de Synology).
- Seules suppressions permises (§3.6) : nos propres partiels, les vieilles sauvegardes, le cache et
  les fichiers temporaires, une arrivée une fois sa copie vérifiée dans Originaux/.

Les chemins « relatifs » sont relatifs à la racine de la bibliothèque (PARTITIONS_BIBLIOTHEQUE),
par exemple « Bibliothèque/Africa (Toto)/Africa - Trompette en Sib 2.pdf ».
"""
import fnmatch
import hashlib
import os
import re
import secrets
import shutil
import string
import unicodedata
from datetime import datetime
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.db import transaction
from django.utils import timezone

# ---------------------------------------------------------------------------
# Arborescence (§3.1)
# ---------------------------------------------------------------------------

DOSSIER_A_IMPORTER = "À importer"
DOSSIER_ERREURS = "À importer/_erreurs"
DOSSIER_BIBLIOTHEQUE = "Bibliothèque"
# Sous-dossier d'une œuvre pour les anciennes versions de ses parties (§3.1, rangement).
DOSSIER_ANCIENNES_VERSIONS = "Anciennes versions"
DOSSIER_ORIGINAUX = "Originaux"
DOSSIER_EXPORTS = "Exports"
DOSSIER_ANNOTES = "Exports/Annotés"
DOSSIER_LIVRETS = "Exports/Livrets"
DOSSIER_FEUILLES = "Exports/Feuilles"
DOSSIER_CORBEILLE = "Corbeille"
NOM_INDEX = "index-bibliotheque.csv"

# Dossiers créés par le worker au démarrage s'ils manquent (§3.2).
DOSSIERS_DE_BASE = (
    DOSSIER_A_IMPORTER,
    DOSSIER_ERREURS,
    DOSSIER_BIBLIOTHEQUE,
    DOSSIER_ORIGINAUX,
    DOSSIER_EXPORTS,
    DOSSIER_ANNOTES,
    DOSSIER_LIVRETS,
    DOSSIER_FEUILLES,
    DOSSIER_CORBEILLE,
)

SUFFIXE_PARTIEL = ".partitions-partiel"

# Parcours (§3.3) : fichiers et dossiers jamais pris en compte.
NOMS_IGNORES = ("._*", ".DS_Store", "Thumbs.db", "desktop.ini", "~$*", "*.tmp", "*.part", "*" + SUFFIXE_PARTIEL)
PREFIXES_DOSSIERS_IGNORES = ("@", "#", ".", "_")
EXTENSIONS_IMPORT = (".pdf", ".jpg", ".jpeg", ".png", ".heic", ".heif")

# Sauvegardes de la base qui peuvent être effacées : hors des 14 plus récentes et datées d'au moins
# 14 jours avant la plus récente (§3.6 a, exploitation.sauvegardes.supprimer_anciennes).
MOTIF_SAUVEGARDE = re.compile(r"^partitions_base_\d{4}-\d{2}-\d{2}_\d{2}h\d{2}m\d{2}\.(sqlite3|json)$")

# Noms de fichiers (§3.1).
CARACTERES_INTERDITS = '\\/:*?"<>|'
LONGUEUR_MAX_NOM = 120  # caractères, par élément du chemin
OCTETS_MAX_NOM = 200  # en UTF-8 (les disques acceptent 255 octets par nom)
NOMS_RESERVES_WINDOWS = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
NOMBRE_MAX_SUFFIXES = 10000


class EcritureInterdite(Exception):
    """Une écriture que les règles d'or interdisent (original existant, hors racine...)."""


# ---------------------------------------------------------------------------
# Racines et chemins
# ---------------------------------------------------------------------------


def racine_bibliotheque():
    return Path(settings.PARTITIONS_BIBLIOTHEQUE)


def racine_sauvegardes():
    return Path(settings.PARTITIONS_SAUVEGARDES)


def _racines_autorisees():
    return (racine_bibliotheque(), racine_sauvegardes())


def _racine(racine):
    """La racine demandée (bibliothèque par défaut) ; refuse toute autre racine."""
    if racine is None:
        return racine_bibliotheque()
    racine = Path(racine)
    if racine not in _racines_autorisees():
        raise EcritureInterdite(f"Écriture refusée : {racine} n'est ni la bibliothèque ni le dossier des sauvegardes.")
    return racine


def nfc(texte):
    return unicodedata.normalize("NFC", str(texte))


def _parties_relatives(chemin_rel):
    """Découpe un chemin relatif en éléments NFC ; refuse « .. », un chemin absolu ou vide."""
    texte = nfc(chemin_rel).replace("\\", "/")
    if texte.startswith("/"):
        raise EcritureInterdite(f"Chemin refusé : « {chemin_rel} » doit être relatif à la racine.")
    parties = [partie for partie in PurePosixPath(texte).parts if partie not in ("", ".")]
    if not parties or any(partie == ".." for partie in parties):
        raise EcritureInterdite(f"Chemin refusé : « {chemin_rel} ».")
    return parties


def chemin_absolu(chemin_rel, *, racine=None):
    """
    Le chemin absolu RÉEL d'un chemin relatif à la racine (sans le créer).

    La base garde les chemins en NFC, mais un dossier ou un fichier créé depuis un Mac est souvent
    écrit en NFD sur le disque, et Linux compare les noms octet par octet : chaque élément est donc
    retrouvé tel qu'il est écrit sur le disque (_element_existant). Le premier élément qui n'existe
    pas, et ceux qui suivent, sont donnés en NFC : c'est sous cette forme qu'ils seraient créés.
    Un chemin réel du disque ne doit jamais être remis en NFC avant d'être relu.
    """
    courant = _racine(racine)
    parties = _parties_relatives(chemin_rel)
    for index, partie in enumerate(parties):
        trouve = _element_existant(courant, partie)
        if trouve is None:
            return courant.joinpath(*parties[index:])
        courant = trouve
    return courant


def relatif(chemin_abs, *, racine=None):
    """
    Le chemin relatif (texte, séparateur « / ») d'un chemin absolu situé sous la racine, en NFC :
    c'est la forme gardée en base, que chemin_absolu() sait relire même si le disque l'écrit en NFD.
    """
    return nfc(Path(chemin_abs).relative_to(_racine(racine)).as_posix())


def _verifier_sous_racine(chemin_abs, racine):
    reel_racine = os.path.realpath(racine)
    reel = os.path.realpath(chemin_abs)
    if os.path.commonpath([reel_racine, reel]) != reel_racine:
        raise EcritureInterdite(f"Écriture refusée : {chemin_abs} est en dehors de {racine}.")


def est_sous_originaux(chemin_abs):
    """Vrai si le chemin est dans Originaux/ de la bibliothèque."""
    racine = racine_bibliotheque()
    try:
        parties = Path(chemin_abs).relative_to(racine).parts
    except ValueError:
        return False
    return bool(parties) and nfc(parties[0]) == DOSSIER_ORIGINAUX


def _est_notre_partiel(chemin):
    nom = Path(chemin).name
    return nom.startswith(".") and nom.endswith(SUFFIXE_PARTIEL)


def verifier_ecriture(chemin_abs):
    """
    Refuse d'ouvrir en écriture, de remplacer, de déplacer ou d'effacer un fichier EXISTANT de
    Originaux/ (recette n° 8 du cahier des charges). Seuls nos propres partiels y échappent.
    """
    if est_sous_originaux(chemin_abs) and os.path.lexists(chemin_abs) and not _est_notre_partiel(chemin_abs):
        raise EcritureInterdite(
            f"Écriture refusée : {chemin_abs} est un original. Un fichier reçu n'est jamais modifié."
        )


# ---------------------------------------------------------------------------
# Noms de fichiers (§3.1)
# ---------------------------------------------------------------------------


def nom_de_fichier(texte, *, longueur_max=LONGUEUR_MAX_NOM, defaut="Sans titre"):
    """
    Un nom d'élément de chemin sûr pour le NAS, Windows et macOS :
    caractères \\/:*?"<>| remplacés par « - », ♭ écrit « b » et ♯ « # », caractères de contrôle
    retirés, espaces réduites, espaces et points retirés en fin (et en tête, avec @ # _ qui
    rendraient le dossier invisible au parcours), au plus 120 caractères, forme Unicode NFC.
    """
    texte = nfc(texte or "").replace("♭", "b").replace("♯", "#")
    texte = "".join(
        "-" if caractere in CARACTERES_INTERDITS else caractere
        for caractere in texte
        if unicodedata.category(caractere)[0] != "C"
    )
    texte = " ".join(texte.split())
    texte = texte.lstrip(" .@#_").rstrip(" .")
    if len(texte) > longueur_max:
        texte = texte[:longueur_max].rstrip(" .")
    while len(texte.encode("utf-8")) > OCTETS_MAX_NOM:
        texte = texte[:-1].rstrip(" .")
    if not texte:
        texte = defaut
    if texte.split(".")[0].upper() in NOMS_RESERVES_WINDOWS:
        texte = f"{texte}-"
    return nfc(texte)


def _nom_avec_extension(base, extension):
    """« base.ext » de 120 caractères au plus en tout (l'extension est gardée)."""
    propre = "".join(caractere for caractere in nfc(extension or "") if caractere.isalnum())[:10]
    extension = f".{propre}" if propre else ""
    return nom_de_fichier(base, longueur_max=LONGUEUR_MAX_NOM - len(extension)) + extension


def nom_dossier_oeuvre(titre, compositeur=""):
    """« <Titre> (<Compositeur>) », ou « <Titre> » seul si le compositeur est vide."""
    titre = (titre or "").strip()
    compositeur = (compositeur or "").strip()
    return nom_de_fichier(f"{titre} ({compositeur})" if compositeur else titre)


def nom_fichier_partie(titre, libelle):
    """« <Titre> - <Libellé de la partie>.pdf »."""
    titre = (titre or "").strip() or "Sans titre"
    libelle = (libelle or "").strip()
    return _nom_avec_extension(f"{titre} - {libelle}" if libelle else titre, ".pdf")


def chemin_partie(titre, compositeur, libelle):
    """Chemin standard d'une partie : « Bibliothèque/<Titre> (<Compositeur>)/<Titre> - <Libellé>.pdf »."""
    return f"{DOSSIER_BIBLIOTHEQUE}/{nom_dossier_oeuvre(titre, compositeur)}/{nom_fichier_partie(titre, libelle)}"


def chemin_ancienne_version(titre, compositeur, libelle):
    """
    Chemin d'une ancienne version de partie (remplacée, cahier des charges B2) :
    « Bibliothèque/<Titre> (<Compositeur>)/Anciennes versions/<Titre> - <Libellé>.pdf ». Le nom standard
    reste ainsi à la version courante.
    """
    return (
        f"{DOSSIER_BIBLIOTHEQUE}/{nom_dossier_oeuvre(titre, compositeur)}/{DOSSIER_ANCIENNES_VERSIONS}/"
        f"{nom_fichier_partie(titre, libelle)}"
    )


def chemin_original(nom_origine, quand=None):
    """« Originaux/AAAA-MM/<nom d'origine> » (le suffixe « (2) » est ajouté à l'écriture si besoin)."""
    quand = timezone.localtime(quand) if quand is not None else timezone.localtime()
    nom = Path(nfc(nom_origine or "")).name
    base, extension = os.path.splitext(nom)
    return f"{DOSSIER_ORIGINAUX}/{quand:%Y-%m}/{_nom_avec_extension(base or 'fichier', extension)}"


# ---------------------------------------------------------------------------
# Propriétaire, dossiers, synchronisation disque
# ---------------------------------------------------------------------------


def approprier(chemin):
    """Le fichier ou dossier créé appartient au compte du NAS (PUID:PGID), si l'appli tourne en root."""
    puid = settings.PARTITIONS_PUID
    if puid is None or os.geteuid() != 0:
        return
    pgid = settings.PARTITIONS_PGID if settings.PARTITIONS_PGID is not None else -1
    os.chown(chemin, puid, pgid, follow_symlinks=False)


def _fsync_dossier(dossier):
    try:
        descripteur = os.open(dossier, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descripteur)
    except OSError:
        pass
    finally:
        os.close(descripteur)


def _element_existant(parent, nom):
    """L'élément « nom » de « parent », qu'il soit écrit en NFC ou en NFD (Mac), ou None."""
    candidat = parent / nom
    if os.path.lexists(candidat):
        return candidat
    try:
        entrees = os.listdir(parent)
    except OSError:  # dossier absent, ou « parent » est un fichier
        return None
    cherche = nfc(nom)
    for entree in entrees:
        if nfc(entree) == cherche:
            return parent / entree
    return None


def creer_dossiers(dossier_rel, *, racine=None):
    """Crée les dossiers manquants un par un (os.mkdir + propriétaire) et renvoie le chemin absolu."""
    base = _racine(racine)
    if not base.is_dir():
        raise FileNotFoundError(f"La racine {base} n'existe pas.")
    courant = base
    for nom in _parties_relatives(dossier_rel):
        existant = _element_existant(courant, nom)
        if existant is None:
            existant = courant / nom
            try:
                os.mkdir(existant)
            except FileExistsError:
                pass
            else:
                approprier(existant)
        if not existant.is_dir():
            raise EcritureInterdite(f"{existant} existe déjà et n'est pas un dossier.")
        courant = existant
    _verifier_sous_racine(courant, base)
    return courant


def creer_arborescence(*, racine=None):
    """Crée s'ils manquent À importer/_erreurs, Bibliothèque, Originaux, Exports/... et Corbeille."""
    return [creer_dossiers(dossier, racine=racine) for dossier in DOSSIERS_DE_BASE]


def sha256_fichier(chemin, taille_bloc=1024 * 1024):
    """Empreinte SHA-256 (hexadécimal) d'un fichier, lu par blocs."""
    calcul = hashlib.sha256()
    with open(chemin, "rb") as fichier:
        for bloc in iter(lambda: fichier.read(taille_bloc), b""):
            calcul.update(bloc)
    return calcul.hexdigest()


# ---------------------------------------------------------------------------
# Écriture sans écrasement (§3.2)
# ---------------------------------------------------------------------------

_ALEA = string.ascii_letters + string.digits


def _chemin_partiel(dossier, nom):
    """« .<nom>.<8 caractères>.partitions-partiel » dans le dossier final."""
    court = nom.encode("utf-8")[:100].decode("utf-8", "ignore")
    alea = "".join(secrets.choice(_ALEA) for _ in range(8))
    return Path(dossier) / f".{court}.{alea}{SUFFIXE_PARTIEL}"


def _ouvrir_en_ecriture(chemin):
    """Ouverture EXCLUSIVE (échoue si le fichier existe) d'un nouveau fichier."""
    verifier_ecriture(chemin)
    return open(chemin, "xb")  # « x » : jamais un fichier existant


def nom_suffixe(nom, numero):
    """« Titre.pdf », 2 -> « Titre (2).pdf »."""
    if numero <= 1:
        return nom
    base, extension = os.path.splitext(nom)
    return f"{base} ({numero}){extension}"


def _lier_sans_ecraser(source, cible):
    """os.link(source, cible), ou « cible (2) », « (3) »... si le nom est pris. Renvoie le nom retenu."""
    dossier, nom = cible.parent, cible.name
    for numero in range(1, NOMBRE_MAX_SUFFIXES + 1):
        candidat = dossier / nom_suffixe(nom, numero)
        if _element_existant(dossier, candidat.name) is not None and not os.path.lexists(candidat):
            continue  # le même nom existe déjà sous une autre forme Unicode (NFD)
        try:
            os.link(source, candidat)
        except FileExistsError:
            continue
        return candidat
    raise EcritureInterdite(f"Aucun nom libre pour {cible} après {NOMBRE_MAX_SUFFIXES} essais.")


def _ecrire_flux(fichier, flux):
    if isinstance(flux, (bytes, bytearray, memoryview)):
        fichier.write(flux)
    elif hasattr(flux, "read"):
        shutil.copyfileobj(flux, fichier, 1024 * 1024)
    else:
        for bloc in flux:
            fichier.write(bloc)
    fichier.flush()
    os.fsync(fichier.fileno())


def _preparer_cible(chemin_rel, racine):
    base = _racine(racine)
    parties = _parties_relatives(chemin_rel)
    dossier = creer_dossiers("/".join(parties[:-1]), racine=base) if len(parties) > 1 else base
    cible = dossier / parties[-1]
    _verifier_sous_racine(dossier, base)
    return base, dossier, cible


def publier_partiel(partiel, chemin_rel, *, racine=None):
    """
    Met en place un partiel déjà écrit (et fsync) sous son nom final, sans jamais écraser :
    os.link avec la boucle de suffixes, propriétaire, puis retrait du partiel.
    Renvoie le chemin relatif final. Sert aussi aux sauvegardes de la base (racine des sauvegardes).
    """
    base, dossier, cible = _preparer_cible(chemin_rel, racine)
    partiel = Path(partiel)
    if partiel.parent != dossier and os.stat(partiel).st_dev != os.stat(dossier).st_dev:
        raise EcritureInterdite("Le partiel doit être sur le même disque que sa destination.")
    final = _lier_sans_ecraser(partiel, cible)
    approprier(final)
    os.unlink(partiel)
    _fsync_dossier(dossier)
    return relatif(final, racine=base)


def nouveau_partiel(chemin_rel, *, racine=None):
    """
    Chemin d'un partiel vide, prêt à être écrit par un autre outil (sqlite3 backup...), dans le
    dossier de destination ; à mettre en place ensuite par publier_partiel().
    """
    _base, dossier, cible = _preparer_cible(chemin_rel, racine)
    partiel = _chemin_partiel(dossier, cible.name)
    with _ouvrir_en_ecriture(partiel):
        pass
    approprier(partiel)
    return partiel


def ecrire_nouveau(chemin_rel, flux, *, racine=None):
    """
    Écrit un NOUVEAU fichier (bytes, objet fichier ou itérable de blocs) sans jamais écraser :
    si le nom est pris, « nom (2) », « nom (3) »... Renvoie le chemin relatif final.
    """
    _base, dossier, cible = _preparer_cible(chemin_rel, racine)
    partiel = _chemin_partiel(dossier, cible.name)
    try:
        with _ouvrir_en_ecriture(partiel) as fichier:
            _ecrire_flux(fichier, flux)
        return publier_partiel(partiel, chemin_rel, racine=racine)
    finally:
        if os.path.lexists(partiel):
            os.unlink(partiel)


def _executer_mise_a_jour(mise_a_jour, final_rel, final_abs):
    """Mise à jour de la base dans une transaction courte ; en cas d'échec, le nouveau lien est retiré."""
    if mise_a_jour is None:
        return
    try:
        with transaction.atomic():
            mise_a_jour(final_rel)
    except BaseException:
        os.unlink(final_abs)
        raise


def _dossier_arrivees():
    return Path(settings.PARTITIONS_DONNEES) / "arrivees"


def _est_sous(chemin, dossier):
    reel_dossier = os.path.realpath(dossier)
    return os.path.commonpath([reel_dossier, os.path.realpath(chemin)]) == reel_dossier


def deplacer(src, dst_rel, *, racine=None, mise_a_jour=None):
    """
    Déplace un fichier vers « dst_rel » sans jamais écraser (suffixe « (2) » si besoin) et renvoie
    le chemin relatif final.

    - src dans la racine (chemin relatif ou absolu) : os.link vers la destination, mise à jour de la
      base (mise_a_jour(chemin_rel_final), dans une transaction courte), puis os.unlink(src). Si la
      mise à jour échoue, le nouveau lien est retiré et src reste en place.
    - src dans <DONNEES>/arrivees/ (autre disque) : copie vers un partiel, fsync, os.link, empreinte
      vérifiée, mise à jour de la base, puis seulement l'arrivée est effacée (§3.4, §3.6 c).
    - ailleurs (dossiers du NAS sous /nas) : refusé, utiliser copier().
    Un original (Originaux/) n'est jamais déplacé.
    """
    base = _racine(racine)
    src = Path(src)
    # Un chemin absolu est un chemin réel du disque (venu de parcourir()) : jamais remis en NFC, sinon
    # un nom écrit depuis un Mac (NFD) ne serait plus trouvé. Un chemin relatif vient de la base (NFC)
    # et chemin_absolu() le retrouve sur le disque, quelle que soit sa forme.
    source = src if src.is_absolute() else chemin_absolu(src.as_posix(), racine=base)
    if not os.path.isfile(source) or os.path.islink(source):
        raise FileNotFoundError(f"Fichier à déplacer introuvable : {source}")
    verifier_ecriture(source)

    if _est_sous(source, base):
        _base, dossier, cible = _preparer_cible(dst_rel, base)
        final = _lier_sans_ecraser(source, cible)
        final_rel = relatif(final, racine=base)
        _executer_mise_a_jour(mise_a_jour, final_rel, final)
        os.unlink(source)
        _fsync_dossier(dossier)
        _fsync_dossier(source.parent)
        return final_rel

    if _est_sous(source, _dossier_arrivees()):
        empreinte = sha256_fichier(source)
        with open(source, "rb") as flux:
            final_rel = ecrire_nouveau(dst_rel, flux, racine=base)
        final = chemin_absolu(final_rel, racine=base)
        if sha256_fichier(final) != empreinte:  # pragma: no cover - disque défaillant
            raise OSError(f"La copie de {source} vers {final} n'a pas la même empreinte : arrivée gardée.")
        _executer_mise_a_jour(mise_a_jour, final_rel, final)
        supprimer_arrivee(source, empreinte_verifiee=empreinte)
        return final_rel

    raise EcritureInterdite(
        f"Déplacement refusé : {source} n'est ni dans la bibliothèque ni une arrivée. Utilisez copier()."
    )


def copier(src_absolu, dst_rel, *, racine=None):
    """Copie un fichier (par exemple d'un dossier du NAS) sans toucher à la source. Renvoie le chemin final."""
    source = Path(src_absolu)
    if not source.is_file():
        raise FileNotFoundError(f"Fichier à copier introuvable : {source}")
    with open(source, "rb") as flux:
        return ecrire_nouveau(dst_rel, flux, racine=racine)


def remplacer_index(contenu):
    """
    Seule exception à la règle « jamais d'écrasement » : index-bibliotheque.csv est régénéré
    (partiel puis os.replace). « contenu » : texte (écrit en UTF-8 avec BOM) ou octets.
    """
    base = racine_bibliotheque()
    cible = base / NOM_INDEX
    if isinstance(contenu, str):
        contenu = contenu.encode("utf-8-sig")
    partiel = _chemin_partiel(base, NOM_INDEX)
    try:
        with _ouvrir_en_ecriture(partiel) as fichier:
            _ecrire_flux(fichier, contenu)
        approprier(partiel)
        os.replace(partiel, cible)  # seule utilisation permise de os.replace dans ce module
    finally:
        if os.path.lexists(partiel):
            os.unlink(partiel)
    _fsync_dossier(base)
    return NOM_INDEX


# ---------------------------------------------------------------------------
# Parcours (§3.3)
# ---------------------------------------------------------------------------


def est_ignore(nom):
    """Vrai pour les fichiers parasites du NAS, des Mac, de Windows et nos partiels."""
    nom_min = nom.lower()
    return any(fnmatch.fnmatchcase(nom_min, motif.lower()) for motif in NOMS_IGNORES)


def dossier_est_ignore(nom):
    """Vrai pour @eaDir, #recycle, les dossiers cachés et ceux qui commencent par « _ » (_erreurs)."""
    return nom.startswith(PREFIXES_DOSSIERS_IGNORES)


def parcourir(racine, *, extensions=None, ignorer=None):
    """
    Tous les fichiers sous « racine », sous-dossiers compris, dans un ordre stable, sauf les dossiers
    et fichiers ignorés (§3.3) et les liens symboliques. Avec extensions (par exemple
    EXTENSIONS_IMPORT), seuls ces types de fichiers (casse indifférente). Avec ignorer (fonction qui
    reçoit le chemin d'un sous-dossier), les sous-dossiers pour lesquels elle répond vrai ne sont pas
    parcourus (par exemple le dossier de Partitions vu dans un dossier partagé, §10.1).
    """
    if extensions is not None:
        extensions = tuple(extension.lower() for extension in extensions)
    for dossier, sous_dossiers, fichiers in os.walk(racine):
        sous_dossiers[:] = sorted(
            nom
            for nom in sous_dossiers
            if not dossier_est_ignore(nom) and not (ignorer is not None and ignorer(Path(dossier) / nom))
        )
        for nom in sorted(fichiers):
            if est_ignore(nom):
                continue
            chemin = Path(dossier) / nom
            if chemin.is_symlink() or not chemin.is_file():
                continue
            if extensions is not None and not nom.lower().endswith(extensions):
                continue
            yield chemin


# ---------------------------------------------------------------------------
# Suppressions permises (liste fermée du §3.6)
# ---------------------------------------------------------------------------


def supprimer_partiels(racine):
    """(d) Efface nos propres fichiers « .*.partitions-partiel » sous la racine. Renvoie leur nombre."""
    nombre = 0
    for dossier, sous_dossiers, fichiers in os.walk(racine):
        sous_dossiers[:] = [nom for nom in sous_dossiers if not nom.startswith(("@", "#"))]
        for nom in fichiers:
            chemin = Path(dossier) / nom
            if _est_notre_partiel(chemin) and not chemin.is_symlink():
                os.unlink(chemin)
                nombre += 1
    return nombre


def supprimer_sauvegarde(chemin):
    """(a) Efface une ancienne sauvegarde de la base (nom partitions_base_<date>.sqlite3 ou .json)."""
    chemin = Path(chemin)
    if chemin.parent != racine_sauvegardes() or not MOTIF_SAUVEGARDE.match(chemin.name):
        raise EcritureInterdite(f"Suppression refusée : {chemin} n'est pas une sauvegarde de la base.")
    os.unlink(chemin)


def supprimer_technique(chemin):
    """(b) Efface un élément de <DONNEES>/cache ou <DONNEES>/tmp (fichier ou dossier)."""
    chemin = Path(chemin)
    donnees = Path(settings.PARTITIONS_DONNEES)
    autorises = (donnees / "cache", donnees / "tmp")
    if chemin in autorises or not any(_est_sous(chemin, dossier) for dossier in autorises):
        raise EcritureInterdite(f"Suppression refusée : {chemin} n'est pas dans le cache ni dans tmp.")
    if chemin.is_dir() and not chemin.is_symlink():
        shutil.rmtree(chemin)
    elif os.path.lexists(chemin):
        os.unlink(chemin)


def supprimer_arrivee(chemin, *, empreinte_verifiee):
    """
    (c) Efface un fichier reçu dans <DONNEES>/arrivees/<uuid>/ une fois sa copie vérifiée dans
    Originaux/ (empreinte_verifiee = SHA-256 de la copie), puis son dossier <uuid> s'il est vide.
    """
    chemin = Path(chemin)
    arrivees = _dossier_arrivees()
    if not _est_sous(chemin, arrivees) or chemin.parent == arrivees:
        raise EcritureInterdite(f"Suppression refusée : {chemin} n'est pas une arrivée.")
    if sha256_fichier(chemin) != empreinte_verifiee:
        raise EcritureInterdite(f"Suppression refusée : la copie de {chemin} n'a pas été vérifiée.")
    os.unlink(chemin)
    try:
        os.rmdir(chemin.parent)
    except OSError:
        pass


DOSSIERS_EXPORTS_REMPLACABLES = (DOSSIER_LIVRETS, DOSSIER_ANNOTES, DOSSIER_FEUILLES)


def supprimer_export(chemin_rel, *, empreinte):
    """
    (g) Efface un PDF fabriqué par l'appli dans Exports/Livrets, Exports/Annotés ou Exports/Feuilles,
    remplacé par une fabrication plus récente du même document (même livret, même export, même
    feuille ; §3.6 g). « empreinte » est le SHA-256 noté par la tâche qui l'a fabriqué : un fichier
    modifié depuis (ou remplacé à la main) n'est jamais effacé. Renvoie True s'il est effacé, False
    s'il n'est déjà plus là ; lève EcritureInterdite sinon.
    """
    parties = _parties_relatives(chemin_rel)
    dossier = "/".join(parties[:-1])
    if dossier not in DOSSIERS_EXPORTS_REMPLACABLES or not parties[-1].lower().endswith(".pdf"):
        raise EcritureInterdite(f"Suppression refusée : {chemin_rel} n'est pas un export de l'appli.")
    chemin = chemin_absolu(chemin_rel)
    if not os.path.lexists(chemin):
        return False
    if os.path.islink(chemin) or not os.path.isfile(chemin):
        raise EcritureInterdite(f"Suppression refusée : {chemin_rel} n'est pas un fichier ordinaire.")
    if not empreinte or sha256_fichier(chemin) != empreinte:
        raise EcritureInterdite(f"Suppression refusée : {chemin_rel} a changé depuis sa fabrication, il est gardé.")
    os.unlink(chemin)
    _fsync_dossier(chemin.parent)
    return True


def retirer_dossier_vide(dossier_rel):
    """
    (f) Retire un dossier de Bibliothèque/ resté vide après un rangement (tâche renommer_fichiers) ou
    le vidage de la corbeille (son dernier PDF parti dans Corbeille/), puis ses parents devenus vides, sans jamais remonter jusqu'à Bibliothèque/ elle-même. os.rmdir
    refuse un dossier qui contient quoi que ce soit (même un fichier caché ou un @eaDir) : un dossier
    non vide n'est jamais touché. Renvoie la liste des dossiers retirés (chemins relatifs).
    """
    bibliotheque = racine_bibliotheque() / DOSSIER_BIBLIOTHEQUE
    dossier = chemin_absolu(dossier_rel)
    if not _est_sous(dossier, bibliotheque) or os.path.realpath(dossier) == os.path.realpath(bibliotheque):
        raise EcritureInterdite(f"Suppression refusée : {dossier_rel} n'est pas un sous-dossier de Bibliothèque/.")
    retires = []
    while dossier != bibliotheque and _est_sous(dossier, bibliotheque):
        if os.path.islink(dossier) or not os.path.isdir(dossier):
            break
        try:
            os.rmdir(dossier)
        except OSError:
            break  # pas vide (ou verrouillé) : il reste, et ses parents aussi
        retires.append(relatif(dossier))
        dossier = dossier.parent
        _fsync_dossier(dossier)
    return retires


def nom_pris(chemin_rel, *, racine=None):
    """Vrai si « chemin_rel » existe déjà, sous n'importe quelle forme Unicode (comme à l'écriture)."""
    courant = _racine(racine)
    for nom in _parties_relatives(chemin_rel):
        courant = _element_existant(courant, nom)
        if courant is None:
            return False
    return True


def horodatage(quand=None):
    """« 2026-12-21_08h45m03 » (noms des sauvegardes)."""
    quand = timezone.localtime(quand) if quand is not None else timezone.localtime()
    return datetime.strftime(quand, "%Y-%m-%d_%Hh%Mm%S")
