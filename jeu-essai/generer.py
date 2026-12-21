#!/usr/bin/env python3
"""
Générateur du jeu d'essai de la reconnaissance des partitions (architecture §13).

Usage (depuis la racine du dépôt, avec le Python du serveur) :

    python jeu-essai/generer.py            # régénère tout
    python jeu-essai/generer.py classeur-30 pop-grille   # seulement ces fichiers

Produit :
- jeu-essai/pdf/<nom>.pdf        les PDF « vectoriels » (commités) ;
- jeu-essai/verite/<nom>.json    la vérité attendue : segments au format §5.2, type de chaque page ;
- jeu-essai/autres/              une photo HEIC, un PDF corrompu, un PDF protégé par mot de passe.

Besoin : LilyPond 2.24 (partitions), reportlab (pages de garde, listes d'instrumentation, grilles,
paroles), pypdf, pypdfium2, Pillow, pillow-heif.

Tout est tiré au hasard avec une graine fixe : deux exécutions donnent les mêmes partitions (les
octets des PDF peuvent varier légèrement selon la version de LilyPond, la vérité jamais).

Les étiquettes d'instrument viennent d'une liste écrite à la main ci-dessous, volontairement
distincte des synonymes de la base : formes complètes (« 1st B♭ Clarinet »), langues mélangées,
abréviations. Le bémol y est écrit « ♭ » et devient le glyphe \\flat de la police musicale de
LilyPond, comme sur les vraies parties.
"""
import io
import json
import random
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

RACINE = Path(__file__).resolve().parent
DOSSIER_PDF = RACINE / "pdf"
DOSSIER_VERITE = RACINE / "verite"
DOSSIER_AUTRES = RACINE / "autres"

VERSION_LILYPOND = "2.24.0"

# ---------------------------------------------------------------------------------------------
# Données écrites à la main
# ---------------------------------------------------------------------------------------------

# (étiquette imprimée, instrument attendu, transposition, pupitre, clé attendue, clé musicale)
# La clé musicale sert à écrire la musique : "sol", "fa" ou "percussion".
ETIQUETTES_HARMONIE_FR = [
    ("Petite Flûte en Ut", "Piccolo", "ut", "", "sol", "sol"),
    ("Flûtes 1 & 2", "Flûte", "ut", "1 & 2", "sol", "sol"),
    ("Hautbois", "Hautbois", "ut", "", "sol", "sol"),
    ("Clarinette Mi♭", "Petite clarinette", "mib", "", "sol", "sol"),
    ("1re Clarinette en Si♭", "Clarinette", "sib", "1", "sol", "sol"),
    ("2e Clarinette en Si♭", "Clarinette", "sib", "2", "sol", "sol"),
    ("3e Clarinette en Si♭", "Clarinette", "sib", "3", "sol", "sol"),
    ("Clarinette basse Si♭", "Clarinette basse", "sib", "", "sol", "sol"),
    ("Saxophone alto 1 Mi♭", "Saxophone alto", "mib", "1", "sol", "sol"),
    ("Saxophone alto 2 Mi♭", "Saxophone alto", "mib", "2", "sol", "sol"),
    ("Saxophone ténor Si♭", "Saxophone ténor", "sib", "", "sol", "sol"),
    ("Saxophone baryton Mi♭", "Saxophone baryton", "mib", "", "sol", "sol"),
    ("Trompette 1 en Si♭", "Trompette", "sib", "1", "sol", "sol"),
    ("Trompette 2 en Si♭", "Trompette", "sib", "2", "sol", "sol"),
    ("Cor en Fa 1 & 3", "Cor", "fa", "1 & 3", "sol", "sol"),
    ("Trombone 1 (Ut) clé de Fa", "Trombone", "ut", "1", "fa", "fa"),
    ("Trombone 2 en Si♭", "Trombone", "sib", "2", "sol", "sol"),
    ("Basse Si♭", "Euphonium", "sib", "", "sol", "sol"),
    ("Timbales", "Timbales", "ut", "", "fa", "fa"),
]

ETIQUETTES_HARMONIE_EN = [
    ("Flute 1", "Flûte", "ut", "1", "sol", "sol"),
    ("Oboe", "Hautbois", "ut", "", "sol", "sol"),
    ("1st B♭ Clarinet", "Clarinette", "sib", "1", "sol", "sol"),
    ("2nd B♭ Clarinet", "Clarinette", "sib", "2", "sol", "sol"),
    ("B♭ Bass Clarinet", "Clarinette basse", "sib", "", "sol", "sol"),
    ("Bassoon", "Basson", "ut", "", "fa", "fa"),
    ("E♭ Alto Saxophone 1", "Saxophone alto", "mib", "1", "sol", "sol"),
    ("B♭ Tenor Saxophone", "Saxophone ténor", "sib", "", "sol", "sol"),
    ("1st Trumpet in B♭", "Trompette", "sib", "1", "sol", "sol"),
    ("Tpt. 2 B♭", "Trompette", "sib", "2", "sol", "sol"),
    ("Horn in F 1 & 2", "Cor", "fa", "1 & 2", "sol", "sol"),
    ("Tbn. 3", "Trombone", "ut", "3", "fa", "fa"),
    ("Euphonium B♭ T.C.", "Euphonium", "sib", "", "sol", "sol"),
    ("Bass in E♭ T.C.", "Tuba", "mib", "", "sol", "sol"),
    ("Timpani", "Timbales", "ut", "", "fa", "fa"),
    ("Snare Drum", "Caisse claire", "", "", "percussion", "percussion"),
]

ETIQUETTES_HARMONIE_DE = [
    ("Flöte 1", "Flûte", "ut", "1", "sol", "sol"),
    ("1. Klarinette in B", "Clarinette", "sib", "1", "sol", "sol"),
    ("2. Klarinette in B", "Clarinette", "sib", "2", "sol", "sol"),
    ("Altsaxophon in Es", "Saxophone alto", "mib", "", "sol", "sol"),
    ("Tenorhorn in B", "Baryton", "sib", "", "sol", "sol"),
    ("1. Trompete in B", "Trompette", "sib", "1", "sol", "sol"),
    ("Flügelhorn in B", "Bugle", "sib", "", "sol", "sol"),
    ("Waldhorn in F 2", "Cor", "fa", "2", "sol", "sol"),
    ("Posaune 1", "Trombone", "ut", "1", "fa", "fa"),
    ("Tuba in C", "Tuba", "ut", "", "fa", "fa"),
    ("Schlagzeug", "Batterie", "", "", "percussion", "percussion"),
]

ETIQUETTES_HARMONIE_IT = [
    ("Flauto I", "Flûte", "ut", "1", "sol", "sol"),
    ("Clarinetto I in Si♭", "Clarinette", "sib", "1", "sol", "sol"),
    ("Clarinetto II in Si♭", "Clarinette", "sib", "2", "sol", "sol"),
    ("Sax contralto in Mi♭", "Saxophone alto", "mib", "", "sol", "sol"),
    ("Tromba I in Si♭", "Trompette", "sib", "1", "sol", "sol"),
    ("Corno in Fa I", "Cor", "fa", "1", "sol", "sol"),
    ("Trombone II", "Trombone", "ut", "2", "fa", "fa"),
    ("Flicorno baritono in Si♭", "Baryton", "sib", "", "sol", "sol"),
    ("Timpani", "Timbales", "ut", "", "fa", "fa"),
    ("Gran cassa e Piatti", "Grosse caisse", "", "", "percussion", "percussion"),
]

# Classeur scanné : 30 morceaux pour la même partie, étiquettes de 30 éditeurs différents.
ETIQUETTES_TROMPETTE_2 = [
    "Trompette en Si♭ 2", "2e Trompette Si♭", "Trumpet 2 in B♭", "2nd B♭ Trumpet", "Trompete 2 in B",
    "Tromba II in Si♭", "Trompette 2 en Si♭", "2. Trompete in B", "Trompette Si♭ 2", "B♭ Trumpet 2",
    "Tpt. 2 B♭", "Trompeta 2 en Si♭", "Trompette en Si♭ 2", "Seconda Tromba in Si♭", "Trompette 2 Si♭",
    "2nd Trumpet in B♭", "Trompette en Si♭ II", "Trp. 2 Si♭", "Trompette 2 (Si♭)", "Trumpet in B♭ 2",
    "Deuxième trompette en Si♭", "Tromba 2 in Si♭", "2e Trompette en Si♭", "Trompete in B 2",
    "Trompette en Si♭ 2", "Trumpet II in B♭", "Trompette Si♭ 2", "2. Trompete in B", "Trompette en Si♭ 2",
    "2nd Trumpet B♭",
]

TITRES = [
    "Marche des Volontaires", "Le Pont des Arts", "Ouverture en Ré", "Valse des Lilas", "Sambre et Meuse",
    "Fanfare pour un matin", "Les Cadets de Gascogne", "Suite provençale", "Hymne à la joie",
    "Défilé de printemps", "Polka des Mineurs", "Rhapsodie d'automne", "Les Gars de la Marine",
    "Promenade en barque", "Choral et Fugue", "Le Carillon de Vendôme", "Danse paysanne", "Retraite aux flambeaux",
    "Air de la Montagne", "Galop final", "Sérénade pour les bois", "Le Petit Train", "Prélude festif",
    "Trois Chansons d'Auvergne", "Marche lorraine", "La Fête au village", "Nocturne", "Barcarolle",
    "Paso doble du Sud", "Grand Défilé", "Concerto pour trompette", "Mosaïque de chansons", "La Belle Époque",
    "Souvenir de Lisbonne",
]

COMPOSITEURS = [
    "Louis Ganne", "Gabriel Parès", "Émile Waldteufel", "Robert Planquette", "Jacques Offenbach",
    "Léo Delibes", "Charles Gounod", "Georges Bizet", "Henri Kling", "Paul Wachs", "Camille Saint-Saëns",
    "John Philip Sousa", "Julius Fučík", "Carl Teike", "Franz von Suppé", "Gustave Wettge", "André Messager",
    "Édouard Lalo", "Victor Turine", "Florentin Pépin",
]

ARRANGEURS = ["arr. Jean Martin", "arr. Pierre Lenoir", "arrangement : Marie Dubois", "arr. Paul Durand", "", ""]

# ---------------------------------------------------------------------------------------------
# Musique tirée au hasard
# ---------------------------------------------------------------------------------------------

NOTES_SOL = ["c'", "d'", "e'", "f'", "g'", "a'", "b'", "c''", "d''", "e''", "f''", "g''"]
NOTES_FA = ["c,", "d,", "e,", "f,", "g,", "a,", "b,", "c", "d", "e", "f", "g", "a"]
NOTES_PERCU = ["c'", "e'", "g'", "b'"]
ARMURES = ["\\key c \\major", "\\key f \\major", "\\key bes \\major", "\\key ees \\major", "\\key g \\major",
           "\\key d \\minor", "\\key aes \\major"]
METRIQUES = {
    "4/4": [["4", "4", "4", "4"], ["2", "4", "4"], ["8", "8", "4", "4", "4"], ["4.", "8", "2"], ["2", "2"],
            ["4", "8", "8", "4", "4"], ["8", "8", "8", "8", "2"], ["1"]],
    "3/4": [["4", "4", "4"], ["2", "4"], ["8", "8", "4", "4"], ["2."], ["4.", "8", "4"]],
    "2/4": [["4", "4"], ["8", "8", "4"], ["2"], ["8", "8", "8", "8"], ["4.", "8"]],
    "6/8": [["4.", "4."], ["4", "8", "4", "8"], ["8", "8", "8", "4."], ["2."]],
}
MESURE_ENTIERE = {"4/4": "1", "3/4": "2.", "2/4": "2", "6/8": "2."}
TEMPOS = ["Allegro", "Moderato", "Allegretto", "Tempo di marcia", "Andante", "Vivace", "Maestoso"]
NUANCES = ["\\p", "\\mp", "\\mf", "\\f", "\\ff"]


def musique(rng, cle, nb_mesures, metrique, armure, tempo=True):
    """Une voix LilyPond de nb_mesures mesures tirées au hasard (avec silences, nuances, liaisons)."""
    notes = {"sol": NOTES_SOL, "fa": NOTES_FA, "percussion": NOTES_PERCU}[cle]
    clef = {"sol": "\\clef treble", "fa": "\\clef bass", "percussion": "\\clef percussion"}[cle]
    morceaux = [clef, armure if cle != "percussion" else "", f"\\time {metrique}"]
    if tempo:
        morceaux.append(f'\\tempo "{rng.choice(TEMPOS)}"')
    position = rng.randrange(len(notes))
    mesure = 0
    while mesure < nb_mesures:
        if mesure and mesure % rng.choice([8, 12, 16]) == 0:
            morceaux.append("\\mark \\default")
        if mesure > 2 and rng.random() < 0.06 and nb_mesures - mesure > 6:
            duree = rng.randint(2, 6)
            morceaux.append(f"R{MESURE_ENTIERE[metrique]}*{duree}")
            mesure += duree
            continue
        rythme = rng.choice(METRIQUES[metrique])
        elements = []
        for i, duree in enumerate(rythme):
            if rng.random() < 0.08:
                elements.append(f"r{duree}")
                continue
            position = max(0, min(len(notes) - 1, position + rng.choice([-2, -1, -1, 0, 1, 1, 2])))
            note = f"{notes[position]}{duree}"
            if i == 0 and rng.random() < 0.12:
                note += rng.choice(NUANCES)
            elements.append(note)
        if len(elements) >= 2 and rng.random() < 0.25 and not elements[0].startswith("r") \
                and not elements[-1].startswith("r"):
            elements[0] += "("
            elements[-1] += ")"
        morceaux.append(" ".join(elements) + " |")
        mesure += 1
    morceaux.append('\\bar "|."')
    return "\\compressMMRests { " + " ".join(m for m in morceaux if m) + " }"


def lily_texte(texte):
    """Texte d'étiquette -> markup LilyPond : « ♭ » devient le glyphe \\flat collé à la note."""
    morceaux = texte.split("♭")
    sortie = []
    for i, morceau in enumerate(morceaux):
        if morceau:
            sortie.append('"' + morceau.replace('"', '\\"') + '"')
        if i < len(morceaux) - 1:
            sortie.append("\\raise #0.6 \\fontsize #-2 \\flat")
    return "\\concat { " + " ".join(sortie) + " }"


# ---------------------------------------------------------------------------------------------
# En-têtes LilyPond (plusieurs mises en page, comme chez des éditeurs différents)
# ---------------------------------------------------------------------------------------------

STYLES_ENTETE = {
    # Instrument seul en haut à gauche, titre centré dessous, compositeur et arrangeur à droite.
    "gauche_dessus": r"""\markup \column {
      \fill-line { \line { \bold \large \fromproperty #'header:instrument } \null }
      \vspace #0.6
      \fill-line { \huge \bold \fromproperty #'header:title }
      \fill-line { \null \fromproperty #'header:composer }
      \fill-line { \null \fromproperty #'header:arranger }
      \vspace #1.2 }""",
    # Titre en haut, puis instrument à gauche sur la ligne du compositeur.
    "gauche_compositeur": r"""\markup \column {
      \fill-line { \huge \bold \fromproperty #'header:title }
      \vspace #0.8
      \fill-line { \line { \bold \fromproperty #'header:instrument } \fromproperty #'header:composer }
      \fill-line { \null \fromproperty #'header:arranger }
      \vspace #1.2 }""",
    # Instrument encadré, sur la même ligne que le titre.
    "encadre": r"""\markup \column {
      \fill-line { \line { \box \bold \fromproperty #'header:instrument }
                   \huge \bold \fromproperty #'header:title
                   \null }
      \vspace #0.4
      \fill-line { \null \fromproperty #'header:composer }
      \fill-line { \null \fromproperty #'header:arranger }
      \vspace #1.2 }""",
}

# En-tête courant des pages suivantes : « instrument … numéro » (numéro à gauche sur les pages paires
# pour la moitié des styles, comme dans un livre).
ENTETE_COURANT = {
    "simple": (
        r"""\markup \fill-line { \unless \on-first-page-of-part \fromproperty #'header:instrument
                                  \unless \on-first-page-of-part \fromproperty #'page:page-number-string }""",
        r"""\markup \fill-line { \unless \on-first-page-of-part \fromproperty #'header:instrument
                                  \unless \on-first-page-of-part \fromproperty #'page:page-number-string }""",
    ),
    "livre": (
        r"""\markup \fill-line { \unless \on-first-page-of-part \fromproperty #'header:instrument
                                  \unless \on-first-page-of-part \fromproperty #'page:page-number-string }""",
        r"""\markup \fill-line { \unless \on-first-page-of-part \fromproperty #'page:page-number-string
                                  \unless \on-first-page-of-part \fromproperty #'header:instrument }""",
    ),
}


@dataclass
class PartieLy:
    """Une partie (ou un conducteur) à graver par LilyPond, dans un \\bookpart."""
    etiquette: str
    titre: str
    compositeur: str
    arrangeur: str
    nb_pages: int
    cle: str = "sol"
    style: str = "gauche_dessus"
    courant: str = "simple"
    premiere_page: int = 1  # numéro imprimé de la première page (1 = repart à 1)
    conducteur: list = field(default_factory=list)  # [(nom, nom court, clé)] pour un conducteur
    lead_sheet: bool = False
    tablature: int = 0  # 6 ou 4 cordes
    paroles: bool = False
    editeur: str = ""


def bookpart(rng, partie):
    """Texte LilyPond d'un \\bookpart."""
    metrique = rng.choice(list(METRIQUES))
    armure = rng.choice(ARMURES)
    titre = partie.titre.replace('"', '\\"')
    entete = [
        f"instrument = \\markup {lily_texte(partie.etiquette)}" if partie.etiquette else 'instrument = ""',
        f'title = "{titre}"',
        f'composer = "{partie.compositeur}"',
        f'arranger = "{partie.arrangeur}"',
        "tagline = ##f",
    ]
    if partie.editeur:
        entete.append(f'copyright = "{partie.editeur}"')
    impaire, paire = ENTETE_COURANT[partie.courant]
    papier = [
        f"page-count = {partie.nb_pages}",
        f"first-page-number = {partie.premiere_page}",
        f"bookTitleMarkup = {STYLES_ENTETE[partie.style]}",
        f"oddHeaderMarkup = {impaire}",
        f"evenHeaderMarkup = {paire}",
    ]
    if partie.conducteur:
        portees = []
        for i, (nom, court, cle) in enumerate(partie.conducteur):
            voix = musique(rng, cle, 8 * partie.nb_pages, metrique, armure, tempo=(i == 0))
            portees.append(
                f'\\new Staff \\with {{ instrumentName = "{nom}" shortInstrumentName = "{court}" }} {{ {voix} }}'
            )
        musique_ly = "\\new StaffGroup << " + "\n".join(portees) + " >>"
        papier.append(f"system-count = {2 * partie.nb_pages}")
        papier.append("indent = 25\\mm")
        papier.append("short-indent = 10\\mm")
        taille = "#(layout-set-staff-size 13)"
    elif partie.tablature:
        cordes = "#guitar-tuning" if partie.tablature == 6 else "#bass-tuning"
        voix = musique(rng, "sol" if partie.tablature == 6 else "fa", 34 * partie.nb_pages, "4/4",
                       "\\key c \\major")
        musique_ly = (f"\\new TabStaff \\with {{ stringTunings = {cordes} }} "
                      f"{{ \\transpose c c {voix.replace(chr(92) + 'clef treble', '').replace(chr(92) + 'clef bass', '')} }}")
        taille = ""
    elif partie.lead_sheet:
        nb = 30 * partie.nb_pages
        accords = " ".join(rng.choice(["c1", "a1:m", "f1", "g1:7", "d1:m", "e1:m", "bes1", "f1:maj7", "g1:sus4"])
                           for _ in range(nb))
        voix = musique(rng, "sol", nb, "4/4", "\\key c \\major")
        musique_ly = f"<< \\new ChordNames \\chordmode {{ {accords} }} \\new Staff {{ {voix} }} >>"
        taille = ""
    else:
        # Nombre de systèmes imposé : 7 ou 8 sur la première page, 9 sur les suivantes, la dernière
        # souvent incomplète (fin du morceau), comme sur de vraies parties.
        if partie.nb_pages == 1:
            systemes = rng.randint(5, 8)
        else:
            systemes = rng.randint(7, 8) + 9 * (partie.nb_pages - 2) + rng.randint(3, 9)
        papier.append(f"system-count = {systemes}")
        mesures_par_systeme = {"4/4": 4, "3/4": 5, "2/4": 6, "6/8": 4}[metrique]
        voix = musique(rng, partie.cle, systemes * mesures_par_systeme, metrique, armure)
        musique_ly = f"\\new Staff {{ {voix} }}"
        taille = ""
    return (
        "\\bookpart {\n"
        f"  \\paper {{ {' '.join(papier)} }}\n"
        f"  \\header {{ {' '.join(entete)} }}\n"
        f"  \\score {{ {musique_ly} \\layout {{ {taille} }} }}\n"
        "}\n"
    )


def graver(rng, parties):
    """Grave une liste de PartieLy en un seul PDF (polices partagées) ; renvoie les octets du PDF."""
    source = [
        f'\\version "{VERSION_LILYPOND}"',
        '#(set-default-paper-size "a4")',
        "\\paper { print-first-page-number = ##f oddFooterMarkup = \\markup \\fill-line { "
        "\\if \\on-first-page-of-part \\fromproperty #'header:copyright } evenFooterMarkup = \\markup \\null }",
    ]
    for partie in parties:
        source.append(bookpart(rng, partie))
    with tempfile.TemporaryDirectory(prefix="jeu-essai-") as dossier:
        chemin = Path(dossier) / "partition.ly"
        chemin.write_text("\n".join(source), encoding="utf-8")
        resultat = subprocess.run(
            ["lilypond", "-s", "-dno-point-and-click", "-o", str(Path(dossier) / "partition"), str(chemin)],
            capture_output=True, text=True,
        )
        if resultat.returncode != 0:
            raise RuntimeError(f"LilyPond a échoué :\n{resultat.stderr[-3000:]}")
        return (Path(dossier) / "partition.pdf").read_bytes()


# ---------------------------------------------------------------------------------------------
# Pages reportlab : garde, liste d'instrumentation, grilles, paroles
# ---------------------------------------------------------------------------------------------


def _canevas():
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    tampon = io.BytesIO()
    return tampon, canvas.Canvas(tampon, pagesize=A4, invariant=1), A4


def page_garde(titre, compositeur, arrangeur, formation="pour Harmonie", sous_titre="Conducteur et parties"):
    tampon, c, (largeur, hauteur) = _canevas()
    c.setLineWidth(2)
    c.rect(40, 40, largeur - 80, hauteur - 80)
    c.setLineWidth(0.5)
    c.rect(48, 48, largeur - 96, hauteur - 96)
    c.setFont("Times-Bold", 34)
    c.drawCentredString(largeur / 2, hauteur * 0.62, titre)
    c.setFont("Times-Italic", 18)
    c.drawCentredString(largeur / 2, hauteur * 0.55, formation)
    c.setFont("Times-Roman", 16)
    c.drawCentredString(largeur / 2, hauteur * 0.45, compositeur)
    if arrangeur:
        c.drawCentredString(largeur / 2, hauteur * 0.42, arrangeur)
    c.setFont("Helvetica", 12)
    c.drawCentredString(largeur / 2, hauteur * 0.25, sous_titre)
    c.drawCentredString(largeur / 2, 70, "Éditions du Jeu d'essai")
    c.showPage()
    c.save()
    return tampon.getvalue()


def sans_bemol(texte):
    """Les polices standard de reportlab n'ont pas le signe ♭ : on écrit « b » comme les éditeurs."""
    return texte.replace("♭", "b")


def page_liste(titre, lignes, entete="Instrumentation"):
    tampon, c, (largeur, hauteur) = _canevas()
    c.setFont("Helvetica-Bold", 20)
    c.drawCentredString(largeur / 2, hauteur - 90, entete)
    c.setFont("Helvetica", 12)
    c.drawCentredString(largeur / 2, hauteur - 112, titre)
    y = hauteur - 160
    for i, ligne in enumerate(lignes):
        x = 90 if i < 22 else 330
        if i == 22:
            y = hauteur - 160
        c.drawString(x, y, sans_bemol(ligne))
        y -= 22
    c.showPage()
    c.save()
    return tampon.getvalue()


def pages_grille(rng, titre, artiste, tonalite, nb_pages):
    tampon, c, (largeur, hauteur) = _canevas()
    sections = ["Intro", "Couplet", "Refrain", "Pont", "Couplet", "Refrain", "Solo", "Refrain", "Coda"]
    accords = ["G", "D", "Em", "C", "Am7", "D7", "Cmaj7", "Bm", "F#m7b5", "E7", "A", "Dsus4", "G/B", "C/E"]
    for page in range(nb_pages):
        y = hauteur - 70
        if page == 0:
            c.setFont("Helvetica-Bold", 26)
            c.drawCentredString(largeur / 2, y, titre)
            y -= 26
            c.setFont("Helvetica", 13)
            c.drawRightString(largeur - 60, y, artiste)
            c.drawString(60, y, f"Grille – Tonalité : {tonalite}")
            y -= 50
        else:
            c.setFont("Helvetica", 10)
            c.drawString(60, y, f"{titre} (suite)")
            c.drawRightString(largeur - 60, y, str(page + 1))
            y -= 40
        for section in sections[page * 5: page * 5 + 6]:
            c.setFont("Helvetica-Bold", 13)
            c.drawString(60, y, section)
            y -= 26
            for _rangee in range(2):
                c.setFont("Helvetica", 16)
                if rng.random() < 0.5:
                    texte = "|  " + "  |  ".join(rng.choice(accords) for _ in range(4)) + "  |"
                    c.drawString(80, y, texte)
                else:
                    for case in range(4):
                        x = 80 + case * 110
                        c.line(x, y - 8, x, y + 18)
                        c.drawString(x + 14, y, rng.choice(accords))
                    c.line(80 + 4 * 110, y - 8, 80 + 4 * 110, y + 18)
                y -= 36
            y -= 10
        c.showPage()
    c.save()
    return tampon.getvalue()


COUPLETS = [
    ["La nuit descend sur la ville endormie", "Les réverbères dansent sous la pluie",
     "Si tu savais comme le temps me dure", "Mi-figue, mi-raisin, je reste sur le mur",
     "La rue s'allume au rythme de nos pas", "Si je t'appelle, ne réponds pas"],
    ["Mi-temps d'un match qu'on ne jouera plus", "La radio chante des airs inconnus",
     "Si demain le soleil se lève encore", "La mer viendra laver tous nos remords",
     "Do, ré, mi, on chantait dans la cour", "Si loin déjà, ces refrains d'amour"],
    ["La la la, reprend le chœur des amis", "Si la fête est finie, tant pis",
     "Mi-chemin entre le rêve et le jour", "La vie s'en va, la vie fait des détours",
     "Sol mineur au piano du salon", "La dernière note, et puis s'en vont"],
]


def pages_paroles(rng, chansons):
    tampon, c, (largeur, hauteur) = _canevas()
    for titre, artiste in chansons:
        y = hauteur - 80
        c.setFont("Times-Bold", 24)
        c.drawCentredString(largeur / 2, y, titre)
        y -= 24
        c.setFont("Times-Italic", 13)
        c.drawRightString(largeur - 70, y, artiste)
        y -= 50
        for numero in range(3):
            c.setFont("Times-Bold", 13)
            c.drawString(80, y, "Refrain :" if numero == 1 else f"Couplet {numero + 1 if numero > 1 else 1}")
            y -= 22
            c.setFont("Times-Roman", 14)
            for ligne in rng.sample(COUPLETS[numero], 5):
                c.drawString(100, y, ligne)
                y -= 21
            y -= 18
        c.showPage()
    c.save()
    return tampon.getvalue()


# ---------------------------------------------------------------------------------------------
# Assemblage
# ---------------------------------------------------------------------------------------------


def assembler(morceaux):
    """Concatène des PDF (octets) en un seul, pages copiées telles quelles."""
    from pypdf import PdfReader, PdfWriter

    ecrivain = PdfWriter()
    for octets in morceaux:
        for page in PdfReader(io.BytesIO(octets)).pages:
            ecrivain.add_page(page)
    ecrivain.add_metadata({"/Producer": "jeu-essai Partitions", "/Title": "Jeu d'essai"})
    sortie = io.BytesIO()
    ecrivain.write(sortie)
    return sortie.getvalue()


def nb_pages(octets):
    from pypdf import PdfReader

    return len(PdfReader(io.BytesIO(octets)).pages)


class Verite:
    """Vérité attendue d'un fichier (format des segments du §5.2, plus le type de chaque page)."""

    def __init__(self, nom):
        self.nom = nom
        self.oeuvres = []
        self.segments = []
        self.types = []

    def oeuvre(self, titre, compositeur, arrangeur=""):
        for existante in self.oeuvres:
            if existante["titre"] == titre:
                return existante["cle"]
        cle = f"o{len(self.oeuvres) + 1}"
        self.oeuvres.append({"cle": cle, "titre": titre, "compositeur": compositeur,
                             "arrangeur": arrangeur.replace("arr. ", "").replace("arrangement : ", "")})
        return cle

    def page_seule(self, type_page):
        self.types.append(type_page)

    def segment(self, nb, type_segment, oeuvre, etiquette="", instrument=None, transposition="",
                pupitre="", cle="", copie_de=None, type_pages=None):
        debut = len(self.types)
        self.segments.append({
            "debut": debut, "fin": debut + nb - 1, "oeuvre": oeuvre, "type": type_segment,
            "instrument": instrument, "transposition": transposition, "cle": cle, "pupitre": pupitre,
            "copie_de": copie_de, "etiquette": etiquette,
        })
        self.types.extend([type_pages or type_segment] * nb)
        return len(self.segments) - 1

    def ecrire(self, total):
        if total != len(self.types):
            raise RuntimeError(f"{self.nom} : {total} pages produites, {len(self.types)} attendues")
        donnees = {
            "fichier": f"{self.nom}.pdf",
            "nb_pages": total,
            "oeuvres": self.oeuvres,
            "segments": self.segments,
            "types_pages": self.types,
            "pages_non_couvertes": [
                {"page": i, "type": t} for i, t in enumerate(self.types)
                if not any(s["debut"] <= i <= s["fin"] for s in self.segments)
            ],
        }
        DOSSIER_VERITE.mkdir(exist_ok=True)
        (DOSSIER_VERITE / f"{self.nom}.json").write_text(
            json.dumps(donnees, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )


def ecrire_pdf(nom, octets, verite):
    DOSSIER_PDF.mkdir(exist_ok=True)
    (DOSSIER_PDF / f"{nom}.pdf").write_bytes(octets)
    verite.ecrire(nb_pages(octets))
    print(f"{nom}.pdf : {nb_pages(octets)} pages, {len(octets) // 1024} Ko")


def parties_harmonie(rng, verite, etiquettes, titre, compositeur, arrangeur, pages_par_partie,
                     numeros, styles, doublon=None, editeur=""):
    """
    Liste de PartieLy + vérité pour les parties séparées d'une harmonie. La partie de rang
    « doublon » est imprimée deux fois (exemplaire en double : mêmes pages, copiées à l'assemblage) ;
    renvoie (parties, ordre) où ordre donne, dans l'ordre du PDF, l'index de la partie gravée.
    """
    oeuvre = verite.oeuvre(titre, compositeur, arrangeur)
    parties = []
    ordre = []
    page_globale = len(verite.types) + 1
    rang_page = 0
    for rang, (etiquette, instrument, transposition, pupitre, cle, cle_musique) in enumerate(etiquettes):
        nb = pages_par_partie[rang_page]
        premiere = 1 if numeros[rang_page] == "reprise" else page_globale
        parties.append(PartieLy(
            etiquette=etiquette, titre=titre, compositeur=compositeur, arrangeur=arrangeur, nb_pages=nb,
            cle=cle_musique, style=styles[len(parties) % len(styles)],
            courant=rng.choice(list(ENTETE_COURANT)), premiere_page=premiere, editeur=editeur,
        ))
        premier_index = verite.segment(nb, "partie", oeuvre, etiquette, instrument, transposition, pupitre, cle)
        ordre.append(len(parties) - 1)
        page_globale += nb
        rang_page += 1
        if doublon == rang:
            verite.segment(nb, "partie", oeuvre, etiquette, instrument, transposition, pupitre, cle,
                           copie_de=premier_index)
            ordre.append(len(parties) - 1)
            page_globale += nb
            rang_page += 1
    return parties, ordre


def pages_dans_ordre(octets, parties, ordre, decalage=0):
    """Réordonne (et duplique) les pages d'un PDF gravé : une partie = ses pages, dans l'ordre donné."""
    from pypdf import PdfReader, PdfWriter

    lecteur = PdfReader(io.BytesIO(octets))
    debuts = []
    page = decalage
    for partie in parties:
        debuts.append(page)
        page += partie.nb_pages
    ecrivain = PdfWriter()
    for index in range(decalage):
        ecrivain.add_page(lecteur.pages[index])
    for index in ordre:
        for k in range(parties[index].nb_pages):
            ecrivain.add_page(lecteur.pages[debuts[index] + k])
    sortie = io.BytesIO()
    ecrivain.write(sortie)
    return sortie.getvalue()


# ---------------------------------------------------------------------------------------------
# Les fichiers du jeu d'essai
# ---------------------------------------------------------------------------------------------


def harmonie_40p():
    """Page de garde, liste d'instrumentation, conducteur de 4 pages, 20 parties de 1 à 3 pages."""
    rng = random.Random(4001)
    nom = "harmonie-40p"
    verite = Verite(nom)
    titre, compositeur, arrangeur = "Marche des Volontaires", "Louis Ganne", "arr. Jean Martin"
    oeuvre = verite.oeuvre(titre, compositeur, arrangeur)
    garde = page_garde(titre, compositeur, arrangeur)
    verite.page_seule("garde")
    liste = page_liste(titre, ["1 Conducteur"] + [f"{rng.choice([1, 2, 3, 4])} {e[0]}" for e in ETIQUETTES_HARMONIE_FR])
    verite.page_seule("garde")
    conducteur = PartieLy(
        etiquette="Conducteur", titre=titre, compositeur=compositeur, arrangeur=arrangeur, nb_pages=4,
        conducteur=[("Flûte", "Fl.", "sol"), ("Hautbois", "Htb.", "sol"), ("Clarinette 1", "Cl. 1", "sol"),
                    ("Clarinette 2", "Cl. 2", "sol"), ("Saxophone alto", "Sax. A.", "sol"),
                    ("Trompette 1", "Tp. 1", "sol"), ("Cor en Fa", "Cor", "sol"), ("Trombone", "Tbn.", "fa"),
                    ("Tuba", "Tba.", "fa"), ("Percussion", "Perc.", "percussion")],
    )
    verite.segment(4, "conducteur", oeuvre, "Conducteur")
    # 20 parties : 19 étiquettes, la 6e (2e clarinette) en double ; 34 pages en tout.
    pages = [1, 1, 2, 3, 2, 2, 2, 1, 2, 2, 1, 2, 3, 2, 1, 2, 1, 2, 1, 1]
    assert len(pages) == 20 and sum(pages) == 34 and pages[5] == pages[6]
    numeros = ["reprise" if i % 2 == 0 else "suite" for i in range(20)]
    parties, ordre = parties_harmonie(rng, verite, ETIQUETTES_HARMONIE_FR, titre, compositeur, arrangeur, pages,
                                      numeros, ["gauche_dessus", "gauche_compositeur", "encadre"], doublon=5,
                                      editeur="Éditions du Jeu d'essai – JE 1042")
    musique_pdf = pages_dans_ordre(graver(rng, [conducteur] + parties), parties, ordre, decalage=4)
    ecrire_pdf(nom, assembler([garde, liste, musique_pdf]), verite)


def harmonie_langue(nom, graine, etiquettes, titre, compositeur, arrangeur, entete_conducteur, conducteur_portees,
                    garde_formation):
    """Harmonie aux étiquettes dans une autre langue : garde, conducteur au début, parties de 1 à 4 pages."""
    rng = random.Random(graine)
    verite = Verite(nom)
    oeuvre = verite.oeuvre(titre, compositeur, arrangeur)
    garde = page_garde(titre, compositeur, arrangeur, formation=garde_formation, sous_titre="Score and parts")
    verite.page_seule("garde")
    conducteur = PartieLy(etiquette=entete_conducteur, titre=titre, compositeur=compositeur, arrangeur=arrangeur,
                          nb_pages=2, conducteur=conducteur_portees, style="gauche_compositeur")
    verite.segment(2, "conducteur", oeuvre, entete_conducteur)
    pages = [rng.choice([1, 1, 2, 2, 3, 4]) for _ in etiquettes]
    numeros = [rng.choice(["reprise", "suite"]) for _ in etiquettes]
    parties, _ordre = parties_harmonie(rng, verite, etiquettes, titre, compositeur, arrangeur, pages, numeros,
                                       ["gauche_compositeur", "gauche_dessus", "encadre"])
    musique_pdf = graver(rng, [conducteur] + parties)
    ecrire_pdf(nom, assembler([garde, musique_pdf]), verite)


def harmonie_anglaise():
    harmonie_langue(
        "harmonie-anglaise", 4002, ETIQUETTES_HARMONIE_EN, "Liberty Parade", "John Philip Sousa", "arr. Paul Durand",
        "Full Score",
        [("Flute", "Fl.", "sol"), ("Clarinet 1", "Cl. 1", "sol"), ("Clarinet 2", "Cl. 2", "sol"),
         ("Alto Saxophone", "A. Sx.", "sol"), ("Trumpet 1", "Tpt. 1", "sol"), ("Horn in F", "Hn.", "sol"),
         ("Trombone", "Tbn.", "fa"), ("Tuba", "Tba.", "fa")],
        "Concert Band",
    )


def harmonie_allemande():
    harmonie_langue(
        "harmonie-allemande", 4003, ETIQUETTES_HARMONIE_DE, "Frühlingsmarsch", "Carl Teike", "",
        "Partitur",
        [("Flöte", "Fl.", "sol"), ("Klarinette 1", "Kl. 1", "sol"), ("Altsaxophon", "A.-Sax.", "sol"),
         ("Trompete 1", "Trp. 1", "sol"), ("Flügelhorn", "Flgh.", "sol"), ("Tenorhorn", "Tenh.", "sol"),
         ("Posaune", "Pos.", "fa"), ("Tuba", "Tb.", "fa")],
        "für Blasorchester",
    )


def harmonie_italienne():
    harmonie_langue(
        "harmonie-italienne", 4004, ETIQUETTES_HARMONIE_IT, "Marcia Trionfale", "Giuseppe Verdi", "arr. Pierre Lenoir",
        "Partitura",
        [("Flauto", "Fl.", "sol"), ("Clarinetto I", "Cl. I", "sol"), ("Sax contralto", "Sax c.", "sol"),
         ("Tromba I", "Tr. I", "sol"), ("Corno in Fa", "Cor.", "sol"), ("Trombone", "Trb.", "fa"),
         ("Flicorno baritono", "Fl. b.", "sol"), ("Tuba", "Tba.", "fa")],
        "per Banda",
    )


def classeur_30():
    """30 morceaux différents pour la même partie (Trompette en Si♭ 2), 60 pages."""
    rng = random.Random(4005)
    nom = "classeur-30"
    verite = Verite(nom)
    pages = [2] * 30
    for _ in range(8):  # quelques morceaux d'une page et de trois pages, toujours 60 en tout
        i, j = rng.sample(range(30), 2)
        if pages[i] > 1 and pages[j] < 3:
            pages[i] -= 1
            pages[j] += 1
    assert sum(pages) == 60
    parties = []
    for rang in range(30):
        titre = TITRES[rang]
        compositeur = COMPOSITEURS[rang % len(COMPOSITEURS)]
        arrangeur = rng.choice(ARRANGEURS)
        oeuvre = verite.oeuvre(titre, compositeur, arrangeur)
        etiquette = ETIQUETTES_TROMPETTE_2[rang]
        parties.append(PartieLy(
            etiquette=etiquette, titre=titre, compositeur=compositeur, arrangeur=arrangeur, nb_pages=pages[rang],
            style=rng.choice(list(STYLES_ENTETE)), courant=rng.choice(list(ENTETE_COURANT)),
        ))
        verite.segment(pages[rang], "partie", oeuvre, etiquette, "Trompette", "sib", "2", "sol")
    ecrire_pdf(nom, graver(rng, parties), verite)


def harmonie_mono():
    """Une seule partie de 3 pages, étiquette abrégée."""
    rng = random.Random(4006)
    nom = "harmonie-mono"
    verite = Verite(nom)
    titre, compositeur = "Défilé de printemps", "Gabriel Parès"
    oeuvre = verite.oeuvre(titre, compositeur)
    partie = PartieLy(etiquette="Sax. A. Mi♭ 2", titre=titre, compositeur=compositeur, arrangeur="", nb_pages=3,
                      style="gauche_dessus", courant="livre")
    verite.segment(3, "partie", oeuvre, "Sax. A. Mi♭ 2", "Saxophone alto", "mib", "2", "sol")
    ecrire_pdf(nom, graver(rng, [partie]), verite)


def pop_grille():
    """Trois grilles d'accords (une chanson sur deux pages)."""
    rng = random.Random(4007)
    nom = "pop-grille"
    verite = Verite(nom)
    morceaux = []
    for titre, artiste, tonalite, nb in (("Sur la route", "Les Vagabonds", "Sol", 1),
                                         ("Summer Nights", "The Boardwalk Band", "Ré", 2),
                                         ("Café du Port", "Marine et les Mouettes", "La", 1)):
        oeuvre = verite.oeuvre(titre, artiste)
        morceaux.append(pages_grille(rng, titre, artiste, tonalite, nb))
        verite.segment(nb, "grille", oeuvre)
    ecrire_pdf(nom, assembler(morceaux), verite)


def pop_lead_sheet():
    rng = random.Random(4008)
    nom = "pop-lead-sheet"
    verite = Verite(nom)
    parties = []
    for titre, artiste, nb in (("Blue Avenue", "Sam Porter", 1), ("Le Vent du Large", "Hélène Garnier", 2)):
        oeuvre = verite.oeuvre(titre, artiste)
        parties.append(PartieLy(etiquette="", titre=titre, compositeur=artiste, arrangeur="", nb_pages=nb,
                                lead_sheet=True, style="gauche_compositeur"))
        verite.segment(nb, "lead_sheet", oeuvre)
    ecrire_pdf(nom, graver(rng, parties), verite)


def pop_paroles():
    rng = random.Random(4009)
    nom = "pop-paroles"
    verite = Verite(nom)
    chansons = [("La Ville endormie", "Les Lampadaires"), ("Si loin déjà", "Margot Lenoir")]
    for titre, artiste in chansons:
        verite.segment(1, "paroles", verite.oeuvre(titre, artiste))
    ecrire_pdf(nom, pages_paroles(rng, chansons), verite)


def pop_tablature():
    rng = random.Random(4010)
    nom = "pop-tablature"
    verite = Verite(nom)
    parties = []
    for titre, artiste, nb, cordes in (("Riff du Lundi", "Les Cordes Sensibles", 2, 6), ("Groove 72", "Basse Ville", 1, 4)):
        oeuvre = verite.oeuvre(titre, artiste)
        parties.append(PartieLy(etiquette="", titre=titre, compositeur=artiste, arrangeur="", nb_pages=nb,
                                tablature=cordes, style="gauche_compositeur"))
        verite.segment(nb, "tablature", oeuvre)
    ecrire_pdf(nom, graver(rng, parties), verite)


def etiquette_illisible():
    """Une partie dont l'étiquette ne veut rien dire : attendu instrument null, confiance < 0,6."""
    rng = random.Random(4011)
    nom = "etiquette-illisible"
    verite = Verite(nom)
    titre, compositeur = "Choral et Fugue", "Henri Kling"
    oeuvre = verite.oeuvre(titre, compositeur)
    partie = PartieLy(etiquette="Xkrw Pzlt Qvm", titre=titre, compositeur=compositeur, arrangeur="", nb_pages=2)
    verite.segment(2, "partie", oeuvre, "Xkrw Pzlt Qvm")
    ecrire_pdf(nom, graver(rng, [partie]), verite)


def rendre_pages(octets, ppp):
    """Images en niveaux de gris (Pillow) de toutes les pages d'un PDF."""
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(octets)
    try:
        return [document[i].render(scale=ppp / 72, grayscale=True).to_pil().convert("L") for i in range(len(document))]
    finally:
        document.close()


def scan_couche_ocr_fausse():
    """Une partie scannée (images) avec une couche de texte invisible fausse, comme certains scanners."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    rng = random.Random(4012)
    nom = "scan-couche-ocr-fausse"
    verite = Verite(nom)
    titre, compositeur = "Le Carillon de Vendôme", "Florentin Pépin"
    oeuvre = verite.oeuvre(titre, compositeur)
    partie = PartieLy(etiquette="Cor en Fa 2", titre=titre, compositeur=compositeur, arrangeur="", nb_pages=2,
                      style="gauche_dessus")
    verite.segment(2, "partie", oeuvre, "Cor en Fa 2", "Cor", "fa", "2", "sol")
    images = rendre_pages(graver(rng, [partie]), 150)
    tampon = io.BytesIO()
    c = canvas.Canvas(tampon, pagesize=A4, invariant=1)
    largeur, hauteur = A4
    bruit = "lI1|!¦;:_~^°¤§"
    for image in images:
        jpeg = io.BytesIO()
        image.save(jpeg, "JPEG", quality=70)
        jpeg.seek(0)
        c.drawImage(ImageReader(jpeg), 0, 0, largeur, hauteur)
        texte = c.beginText()
        texte.setTextRenderMode(3)  # invisible
        texte.setFont("Helvetica", 12)
        for ligne in range(40):
            texte.setTextOrigin(40, hauteur - 40 - ligne * 19)
            texte.textOut("".join(rng.choice(bruit + "aeo") for _ in range(rng.randint(8, 50))))
        c.drawText(texte)
        c.showPage()
    c.save()
    ecrire_pdf(nom, tampon.getvalue(), verite)


def autres_fichiers():
    """Photo HEIC d'une partie, PDF corrompu, PDF protégé par mot de passe (dans autres/)."""
    import pillow_heif
    from PIL import Image, ImageFilter
    from pypdf import PdfReader, PdfWriter

    DOSSIER_AUTRES.mkdir(exist_ok=True)
    rng = random.Random(4013)
    titre, compositeur = "Polka des Mineurs", "Julius Fučík"
    partie = PartieLy(etiquette="Trompette 1 en Si♭", titre=titre, compositeur=compositeur, arrangeur="",
                      nb_pages=1, style="gauche_dessus")
    octets = graver(rng, [partie])
    page = rendre_pages(octets, 150)[0]
    # Photo : la feuille posée sur une table grise, un peu tournée, un peu floue.
    fond = Image.new("L", (int(page.width * 1.12), int(page.height * 1.08)), 110)
    feuille = page.rotate(1.3, expand=True, fillcolor=110, resample=Image.BICUBIC)
    fond.paste(feuille, ((fond.width - feuille.width) // 2, (fond.height - feuille.height) // 2))
    photo = fond.filter(ImageFilter.GaussianBlur(0.6)).convert("RGB")
    pillow_heif.register_heif_opener()
    photo.save(DOSSIER_AUTRES / "photo-partie.heic", format="HEIF", quality=70)
    (DOSSIER_AUTRES / "photo-partie.json").write_text(json.dumps({
        "fichier": "photo-partie.heic", "nb_pages": 1,
        "oeuvres": [{"cle": "o1", "titre": titre, "compositeur": compositeur, "arrangeur": ""}],
        "segments": [{"debut": 0, "fin": 0, "oeuvre": "o1", "type": "partie", "instrument": "Trompette",
                      "transposition": "sib", "cle": "sol", "pupitre": "1", "copie_de": None,
                      "etiquette": "Trompette 1 en Si♭"}],
        "types_pages": ["partie"], "pages_non_couvertes": [],
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    # PDF corrompu : un vrai PDF coupé au tiers.
    (DOSSIER_AUTRES / "corrompu.pdf").write_bytes(octets[: len(octets) // 3])
    # PDF protégé par un mot de passe d'ouverture.
    ecrivain = PdfWriter()
    for p in PdfReader(io.BytesIO(octets)).pages:
        ecrivain.add_page(p)
    ecrivain.encrypt(user_password="secret", owner_password="secret-proprietaire", algorithm="RC4-128")
    sortie = io.BytesIO()
    ecrivain.write(sortie)
    (DOSSIER_AUTRES / "protege.pdf").write_bytes(sortie.getvalue())
    print("autres/ : photo-partie.heic, corrompu.pdf, protege.pdf")


FICHIERS = {
    "harmonie-40p": harmonie_40p,
    "harmonie-anglaise": harmonie_anglaise,
    "harmonie-allemande": harmonie_allemande,
    "harmonie-italienne": harmonie_italienne,
    "classeur-30": classeur_30,
    "harmonie-mono": harmonie_mono,
    "pop-grille": pop_grille,
    "pop-lead-sheet": pop_lead_sheet,
    "pop-paroles": pop_paroles,
    "pop-tablature": pop_tablature,
    "etiquette-illisible": etiquette_illisible,
    "scan-couche-ocr-fausse": scan_couche_ocr_fausse,
    "autres": autres_fichiers,
}


def main(noms):
    for nom in noms or FICHIERS:
        if nom not in FICHIERS:
            sys.exit(f"Fichier inconnu : {nom} (connus : {', '.join(FICHIERS)})")
        FICHIERS[nom]()
    total = sum(f.stat().st_size for f in DOSSIER_PDF.glob("*.pdf"))
    print(f"Total des PDF : {total / 1024 / 1024:.2f} Mo")
    if total > 5 * 1024 * 1024:
        sys.exit("Les PDF du jeu d'essai dépassent 5 Mo : réduire.")


if __name__ == "__main__":
    main(sys.argv[1:])
