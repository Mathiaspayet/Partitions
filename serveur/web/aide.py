"""
Aide en ligne (web:aide, web:aide_sujet, §8.2) : les fichiers Markdown du dossier aide/ du dépôt
(réglage PARTITIONS_AIDE), affichés tels quels dans le site et dans l'appli.

Le rendu est fait ici, sans bibliothèque externe, et n'accepte qu'un Markdown simple : titres (#),
paragraphes, listes à puces et numérotées, **gras**, *italique*, `code`, liens [texte](adresse) et
citations (>). Tout le texte est échappé : aucun HTML du fichier n'est recopié.
Un lien vers « autre-sujet.md » mène à la page d'aide de ce sujet.
"""
import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.urls import reverse
from django.utils.html import escape

# Les 18 sujets de §8.2 (architecture §12.4, « Aide intégrée »), dans l'ordre de lecture conseillé.
# L'appli range les siens dans le même ordre (SourceAide.ORDRE, vérifié par un test Android).
SUJETS = (
    ("demarrer", "Bien démarrer"),
    ("importer", "Importer des partitions"),
    ("verifier", "Vérifier un import"),
    ("formations", "Formations et pupitres"),
    ("setlists", "Préparer une setlist"),
    ("tablettes", "Relier une tablette"),
    ("reglages-tablette", "Régler la tablette"),
    ("lecture", "Lire une partition sur la tablette"),
    ("liseuse", "Sur une liseuse (e-ink)"),
    ("annotations", "Annoter une partition"),
    ("pedale", "Utiliser une pédale tourne-page"),
    ("scene", "Le mode scène"),
    ("mise-a-jour", "Mettre à jour l'appli"),
    ("tablette-pleine", "La tablette est pleine"),
    ("tablette-cassee", "Tablette perdue ou cassée"),
    ("ipad", "Sur iPad, iPhone ou ordinateur"),
    ("sauvegardes", "Sauvegardes"),
    ("probleme", "En cas de problème"),
)
_SLUG = re.compile(r"^[a-z0-9-]+$")


def dossier():
    return Path(settings.PARTITIONS_AIDE)


def sujets():
    """[{"slug", "titre", "existe"}] des sujets, dans l'ordre de la page d'aide."""
    return [{"slug": slug, "titre": titre, "existe": (dossier() / f"{slug}.md").is_file()} for slug, titre in SUJETS]


def page(slug):
    """{"slug", "titre", "html"} d'un sujet, ou None s'il n'existe pas."""
    if not _SLUG.match(slug or ""):
        return None
    chemin = dossier() / f"{slug}.md"
    if not chemin.is_file():
        return None
    statut = chemin.stat()
    return _page(str(chemin), statut.st_mtime_ns, statut.st_size)


@lru_cache(maxsize=64)
def _page(chemin, _mtime, _taille):
    texte = Path(chemin).read_text(encoding="utf-8")
    titre, html = rendre(texte)
    slug = Path(chemin).stem
    return {"slug": slug, "titre": titre or dict(SUJETS).get(slug, slug), "html": html}


# ---------------------------------------------------------------------------
# Rendu Markdown (sous-ensemble sûr)
# ---------------------------------------------------------------------------

_LIEN = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_GRAS = re.compile(r"\*\*(.+?)\*\*")
_ITALIQUE = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
_CODE = re.compile(r"`([^`]+)`")


def _adresse(cible):
    """Adresse d'un lien : sujet d'aide (« scene.md »), page du site (« /reglages/ ») ou https."""
    if cible.endswith(".md") and _SLUG.match(cible[:-3]):
        return reverse("web:aide_sujet", args=[cible[:-3]])
    if cible.startswith("/") and not cible.startswith("//"):
        return cible
    if cible.startswith("https://"):
        return cible
    return None


def en_ligne(texte):
    """Mise en forme dans une ligne : code, liens, gras, italique (sur du texte déjà échappé)."""
    morceaux = []

    def garder(html):
        morceaux.append(html)
        return f"\x00{len(morceaux) - 1}\x00"

    texte = _CODE.sub(lambda m: garder(f"<code>{escape(m.group(1))}</code>"), texte)

    def lien(m):
        adresse = _adresse(m.group(2))
        if adresse is None:
            return garder(escape(m.group(1)))
        externe = ' rel="noopener" target="_blank"' if adresse.startswith("https://") else ""
        return garder(f'<a href="{escape(adresse)}"{externe}>{en_ligne(m.group(1))}</a>')

    texte = _LIEN.sub(lien, texte)
    texte = escape(texte)
    texte = _GRAS.sub(r"<strong>\1</strong>", texte)
    texte = _ITALIQUE.sub(r"<em>\1</em>", texte)
    return re.sub(r"\x00(\d+)\x00", lambda m: morceaux[int(m.group(1))], texte)


def rendre(texte):
    """(titre du premier « # », HTML du reste)."""
    titre, html, paragraphe, liste, citation = "", [], [], None, []
    debut_liste = 1

    def fermer_paragraphe():
        if paragraphe:
            html.append(f"<p>{en_ligne(' '.join(paragraphe))}</p>")
            paragraphe.clear()

    def fermer_liste():
        nonlocal liste
        if liste:
            balise, elements = liste
            # Une liste numérotée qui reprend après un paragraphe (« 4. … ») garde son numéro.
            ouverture = f'<ol start="{debut_liste}">' if balise == "ol" and debut_liste != 1 else f"<{balise}>"
            html.append(ouverture + "".join(f"<li>{en_ligne(e)}</li>" for e in elements) + f"</{balise}>")
        liste = None

    def fermer_citation():
        if citation:
            html.append(f'<div class="alerte info"><p class="sans-marge">{en_ligne(" ".join(citation))}</p></div>')
            citation.clear()

    def fermer_tout():
        fermer_paragraphe()
        fermer_liste()
        fermer_citation()

    for brute in texte.replace("\r\n", "\n").split("\n"):
        ligne = brute.strip()
        if not ligne:
            fermer_tout()
            continue
        entete = re.match(r"^(#{1,4})\s+(.*)$", ligne)
        puce = re.match(r"^[-*]\s+(.*)$", ligne)
        numero = re.match(r"^\d{1,3}[.)]\s+(.*)$", ligne)
        if entete:
            fermer_tout()
            niveau = len(entete.group(1))
            if niveau == 1 and not titre:
                titre = entete.group(2).strip()
                continue
            niveau = max(2, min(niveau, 4))
            html.append(f"<h{niveau}>{en_ligne(entete.group(2).strip())}</h{niveau}>")
        elif puce or numero:
            fermer_paragraphe()
            fermer_citation()
            balise = "ul" if puce else "ol"
            if liste is None or liste[0] != balise:
                fermer_liste()
                liste = (balise, [])
                debut_liste = int(re.match(r"^\d+", ligne).group()) if numero else 1
            liste[1].append((puce or numero).group(1))
        elif ligne.startswith(">"):
            fermer_paragraphe()
            fermer_liste()
            citation.append(ligne.lstrip(">").strip())
        elif liste is not None and brute.startswith(("  ", "\t")):
            liste[1][-1] += " " + ligne  # suite d'un élément de liste
        else:
            fermer_liste()
            fermer_citation()
            paragraphe.append(ligne)
    fermer_tout()
    return titre, "\n".join(html)
