"""
Données de démonstration, pour développer et essayer le site sans vraies partitions.

    python manage.py donnees_demo

Crée deux comptes administrateurs qui partagent leurs annotations (camille et sacha, mot de passe
« partitions-demo »), trois formations (une
harmonie, un big band, un groupe pop) avec leurs pupitres, seize œuvres du domaine public avec leurs
parties (PDF dessinés par reportlab : titre, compositeur, nom de la partie, portées), les répertoires
et trois setlists. Les PDF sont écrits dans la bibliothèque par bibliotheque.fichiers (jamais
d'écrasement).

La commande refuse de tourner sur une vraie installation (PARTITIONS_DONNEES défini) sauf avec
--forcer, et ne fait rien si les données de démonstration sont déjà là.
"""
import datetime
import io
import random

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from bibliotheque import droits, fichiers, historique
from bibliotheque.models import (
    ChoixPartie,
    Ensemble,
    Fichier,
    Instrument,
    Oeuvre,
    Partie,
    Profil,
    Pupitre,
    Repertoire,
    Setlist,
)
from comptes.services import changer_compte

MOT_DE_PASSE = "partitions-demo"
COMPTES = (
    # identifiant, nom affiché, couleur
    ("camille", "Camille", "#1F4E79"),
    ("sacha", "Sacha", "#8E2C48"),
)

# Parties de chaque type de formation : (type, instrument, pupitre, libellé forcé ou "").
PARTIES_HARMONIE = (
    ("conducteur", None, "", ""),
    ("partie", "Flûte", "", ""),
    ("partie", "Clarinette", "1", ""),
    ("partie", "Clarinette", "2", ""),
    ("partie", "Saxophone alto", "", ""),
    ("partie", "Trompette", "1 & 2", ""),
    ("partie", "Trombone", "", ""),
    ("partie", "Tuba", "", ""),
    ("partie", "Percussions", "", ""),
)
PARTIES_BIG_BAND = (
    ("partie", "Saxophone alto", "1", ""),
    ("partie", "Saxophone alto", "2", ""),
    ("partie", "Saxophone ténor", "1", ""),
    ("partie", "Trompette", "1", ""),
    ("partie", "Trompette", "2", ""),
    ("partie", "Trombone", "1", ""),
    ("partie", "Piano", "", ""),
    ("partie", "Contrebasse", "", ""),
    ("partie", "Batterie", "", ""),
)
PARTIES_POP = (
    ("lead_sheet", None, "", ""),
    ("grille", None, "", ""),
    ("partie", "Clavier", "", ""),
    ("partie", "Guitare basse", "", ""),
    ("partie", "Batterie", "", ""),
)

# Œuvres du domaine public : (titre, compositeur, tonalité, durée en secondes, année, formation, parties).
OEUVRES = (
    ("Marche de Radetzky", "Johann Strauss I", "Ré majeur", 180, 1848, "harmonie", PARTIES_HARMONIE),
    ("Le Beau Danube bleu", "Johann Strauss II", "Ré majeur", 570, 1867, "harmonie", PARTIES_HARMONIE),
    ("Pomp and Circumstance n° 1", "Edward Elgar", "Ré majeur", 330, 1901, "harmonie", PARTIES_HARMONIE),
    ("The Washington Post", "John Philip Sousa", "Fa majeur", 150, 1889, "harmonie",
     tuple(p for p in PARTIES_HARMONIE if p[1] != "Trompette")),  # aucune partie de trompette
    ("The Liberty Bell", "John Philip Sousa", "Fa majeur", 210, 1893, "harmonie", PARTIES_HARMONIE),
    ("Carmen, prélude", "Georges Bizet", "La majeur", 140, 1875, "harmonie", PARTIES_HARMONIE),
    ("L'Arlésienne, farandole", "Georges Bizet", "Ré mineur", 200, 1872, "harmonie", PARTIES_HARMONIE),
    ("Maple Leaf Rag", "Scott Joplin", "La♭ majeur", 190, 1899, "big_band", PARTIES_BIG_BAND),
    ("The Entertainer", "Scott Joplin", "Do majeur", 240, 1902, "big_band", PARTIES_BIG_BAND),
    ("King Porter Stomp", "Jelly Roll Morton", "La♭ majeur", 200, 1923, "big_band", PARTIES_BIG_BAND),
    ("Jelly Roll Blues", "Jelly Roll Morton", "Si♭ majeur", 185, 1915, "big_band", PARTIES_BIG_BAND),
    ("Greensleeves", "Traditionnel", "La mineur", 200, None, "pop", PARTIES_POP),
    ("Scarborough Fair", "Traditionnel", "Ré mineur", 190, None, "pop", PARTIES_POP),
    ("Amazing Grace", "John Newton", "Sol majeur", 230, 1779, "pop", PARTIES_POP),
    ("When the Saints Go Marching In", "Traditionnel", "Fa majeur", 160, None, "pop", PARTIES_POP),
    ("House of the Rising Sun", "Traditionnel", "La mineur", 270, None, "pop", PARTIES_POP),
)

FORMATIONS = {
    # clé : (nom, type, couleur, description, pupitres : (compte, instrument, pupitre, principal))
    "harmonie": (
        "Harmonie de démonstration",
        Ensemble.Type.HARMONIE,
        "#1F4E79",
        "Orchestre d'harmonie : marches, transcriptions classiques.",
        (("camille", "Clarinette", "1", True), ("sacha", "Trompette", "2", True)),
    ),
    "big_band": (
        "Big band du jeudi",
        Ensemble.Type.BIG_BAND,
        "#8E2C48",
        "Ragtime et premiers jazz, répétition le jeudi soir.",
        (("camille", "Saxophone alto", "1", False), ("sacha", "Trombone", "1", False)),
    ),
    "pop": (
        "Groupe pop",
        Ensemble.Type.POP_ROCK,
        "#2F6B3F",
        "Reprises acoustiques pour les fêtes.",
        (("camille", "Clavier", "", False), ("sacha", "Guitare basse", "", False)),
    ),
}


def pdf_de_partie(titre, compositeur, libelle, nb_pages, graine):
    """Un PDF A4 qui ressemble à une partie : en-tête (titre, compositeur, partie) et portées."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    hasard = random.Random(graine)
    # Les polices standard du PDF n'ont pas les signes « ♭ » et « ♯ » : on écrit « Sib », « Fa# ».
    libelle = libelle.replace("♭", "b").replace("♯", "#")
    tampon = io.BytesIO()
    page = canvas.Canvas(tampon, pagesize=A4, invariant=1)
    page.setTitle(f"{titre} - {libelle}")
    page.setAuthor(compositeur)
    largeur, hauteur = A4
    marge = 50
    for numero in range(1, nb_pages + 1):
        if numero == 1:
            page.setFont("Times-Bold", 22)
            page.drawCentredString(largeur / 2, hauteur - 70, titre)
            page.setFont("Times-Italic", 11)
            page.drawRightString(largeur - marge, hauteur - 95, compositeur)
            page.setFont("Helvetica-Bold", 12)
            page.drawString(marge, hauteur - 95, libelle)
            haut = hauteur - 135
        else:
            page.setFont("Helvetica", 9)
            page.drawString(marge, hauteur - 40, f"{libelle} – {titre}")
            haut = hauteur - 70
        interligne = 7.0
        y = haut
        while y > 90:
            # Portée de cinq lignes, barres de mesure et quelques notes.
            page.setLineWidth(0.6)
            for ligne in range(5):
                page.line(marge, y - ligne * interligne, largeur - marge, y - ligne * interligne)
            mesures = 4
            pas = (largeur - 2 * marge - 30) / mesures
            for mesure in range(mesures + 1):
                x = marge + 30 + mesure * pas
                page.line(x, y, x, y - 4 * interligne)
            page.line(marge, y, marge, y - 4 * interligne)
            for mesure in range(mesures):
                for temps in range(4):
                    x = marge + 30 + mesure * pas + (temps + 0.6) * pas / 4.4
                    hauteur_note = y - hasard.randint(0, 8) * interligne / 2
                    page.ellipse(x - 3.6, hauteur_note - 2.6, x + 3.6, hauteur_note + 2.6, stroke=0, fill=1)
                    page.setLineWidth(0.9)
                    page.line(x + 3.3, hauteur_note, x + 3.3, hauteur_note + 3.3 * interligne)
                    page.setLineWidth(0.6)
            y -= 9 * interligne + 12
        page.setFont("Helvetica", 9)
        page.drawCentredString(largeur / 2, 40, f"{numero}")
        page.setFillGray(0.55)
        page.drawRightString(largeur - marge, 40, "Partition de démonstration")
        page.setFillGray(0)
        page.showPage()
    page.save()
    return tampon.getvalue()


class Command(BaseCommand):
    help = "Crée des données de démonstration (comptes, formations, œuvres, parties en PDF, setlists)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--forcer",
            action="store_true",
            help="Accepter de tourner sur une vraie installation (PARTITIONS_DONNEES défini).",
        )

    def handle(self, *args, forcer=False, **options):
        if not settings.MODE_DEVELOPPEMENT and not forcer:
            raise CommandError(
                "Cette installation n'est pas un poste de développement : les données de démonstration "
                "iraient dans votre vraie bibliothèque. Relancez avec --forcer si c'est bien voulu."
            )
        modele = get_user_model()
        if modele.objects.filter(username=COMPTES[0][0]).exists() and Oeuvre.objects.filter(titre=OEUVRES[0][0]).exists():
            self.stdout.write("Les données de démonstration sont déjà là : rien à faire.")
            return
        autres = modele.objects.exclude(username__in=[compte[0] for compte in COMPTES])
        if autres.exists():
            raise CommandError(
                "Des comptes existent déjà : la démonstration a besoin "
                "d'une base neuve. Utilisez une autre base (PARTITIONS_DONNEES) pour l'essayer."
            )

        fichiers.creer_arborescence()
        comptes = self._comptes()
        instruments = {instrument.nom: instrument for instrument in Instrument.objets_actifs.all()}
        formations = self._formations(comptes, instruments)
        oeuvres = self._oeuvres(comptes["camille"], formations, instruments)
        self._setlists(comptes, formations, oeuvres)
        self._choix(comptes, formations, oeuvres)
        historique.tracer(
            "donnees_demo",
            None,
            par=None,
            via="systeme",
            resume=f"Données de démonstration créées : {len(oeuvres)} œuvres, {len(formations)} formations.",
        )
        self.stdout.write(self.style.SUCCESS(
            f"Données de démonstration créées : {len(oeuvres)} œuvres, "
            f"{Partie.objets_actifs.count()} parties, {len(formations)} formations, 3 setlists.\n"
            f"Comptes : {', '.join(compte[0] for compte in COMPTES)} (mot de passe « {MOT_DE_PASSE} »)."
        ))

    # -- étapes ---------------------------------------------------------------------------------

    def _comptes(self):
        modele = get_user_model()
        comptes = {}
        for identifiant, nom, couleur in COMPTES:
            with transaction.atomic():
                utilisateur, cree = modele.objects.get_or_create(username=identifiant)
                if cree:
                    utilisateur.set_password(MOT_DE_PASSE)
                    utilisateur.save(update_fields=["password"])
                profil = Profil.objects.get(utilisateur=utilisateur)
                profil.nom_affiche = nom
                profil.couleur = couleur
                profil.save()
            comptes[identifiant] = utilisateur
        for utilisateur in comptes.values():
            changer_compte(utilisateur, par=None, administrateur=True, partage_avec=comptes.values(), via="systeme")
        return comptes

    def _formations(self, comptes, instruments):
        formations = {}
        for cle, (nom, type_, couleur, description, pupitres) in FORMATIONS.items():
            with transaction.atomic():
                ensemble = Ensemble(
                    nom=nom, type=type_, couleur=couleur, description=description, cree_par=comptes["camille"]
                )
                ensemble.save()
                for compte in comptes.values():
                    droits.ouvrir_formation(compte, ensemble, relever=False)
                for compte, instrument, numero, principal in pupitres:
                    Pupitre(
                        ensemble=ensemble,
                        utilisateur=comptes[compte],
                        instrument=instruments[instrument],
                        pupitre=numero,
                        principal=principal,
                    ).save()
            formations[cle] = ensemble
        return formations

    def _oeuvres(self, auteur, formations, instruments):
        oeuvres = {}
        for rang, (titre, compositeur, tonalite, duree, annee, formation, parties) in enumerate(OEUVRES):
            with transaction.atomic():
                oeuvre = Oeuvre(
                    titre=titre,
                    compositeur=compositeur,
                    tonalite=tonalite,
                    duree_secondes=duree,
                    annee=annee,
                    genre={"harmonie": "Marche", "big_band": "Ragtime", "pop": "Folk"}[formation],
                    cree_par=auteur,
                )
                oeuvre.save()
                statut = Repertoire.Statut.A_TRAVAILLER if rang % 5 == 4 else Repertoire.Statut.ACTUEL
                Repertoire(ensemble=formations[formation], oeuvre=oeuvre, statut=statut, cree_par=auteur).save()
            for ordre, (type_, nom_instrument, numero, libelle) in enumerate(parties):
                instrument = instruments[nom_instrument] if nom_instrument else None
                transposition = ""
                if type_ == "lead_sheet":
                    transposition = "ut"
                partie = Partie(
                    oeuvre=oeuvre,
                    type=type_,
                    instrument=instrument,
                    transposition=transposition or (instrument.transposition_defaut if instrument else ""),
                    pupitre=numero,
                    tonalite=tonalite if type_ == "grille" else "",
                    libelle=libelle,
                    ordre=ordre * 10,
                    cree_par=auteur,
                )
                libelle_affiche = partie.libelle_auto() if not libelle else libelle
                nb_pages = 1 if type_ in ("grille", "lead_sheet") else 1 + (rang + ordre) % 3
                contenu = pdf_de_partie(titre, compositeur, libelle_affiche, nb_pages, f"{titre}/{libelle_affiche}")
                chemin = fichiers.ecrire_nouveau(
                    fichiers.chemin_partie(titre, compositeur, libelle_affiche), contenu
                )
                absolu = fichiers.chemin_absolu(chemin)
                with transaction.atomic():
                    fichier = Fichier.objects.create(
                        sha256=fichiers.sha256_fichier(absolu),
                        chemin=chemin,
                        taille=absolu.stat().st_size,
                        mtime=absolu.stat().st_mtime,
                        nb_pages=nb_pages,
                    )
                    partie.fichier = fichier
                    partie.pages = [
                        {"rotation": 0, "rognage": None, "rognage_auto": None, "coupure": None, "coupure_auto": None}
                        for _ in range(nb_pages)
                    ]
                    partie.save()
            oeuvres[titre] = oeuvre
        return oeuvres

    def _setlists(self, comptes, formations, oeuvres):
        aujourd_hui = timezone.localdate()

        def element(numero, titre, **autres):
            return {"cle": f"e{numero}", "type": "oeuvre", "oeuvre": str(oeuvres[titre].uuid), "note": "", **autres}

        setlists = (
            Setlist(
                titre="Concert de printemps",
                ensemble=formations["harmonie"],
                type=Setlist.Type.CONCERT,
                date=aujourd_hui + datetime.timedelta(days=12),
                heure=datetime.time(20, 0),
                lieu="Salle des fêtes",
                proprietaire=comptes["camille"],
                elements=[
                    element(1, "Marche de Radetzky"),
                    element(2, "Carmen, prélude", enchainer=True),
                    element(3, "L'Arlésienne, farandole"),
                    {"cle": "e4", "type": "pause", "texte": "Entracte"},
                    element(5, "Le Beau Danube bleu"),
                    element(6, "The Washington Post"),
                    element(7, "Pomp and Circumstance n° 1"),
                ],
            ),
            Setlist(
                titre="Répétition du jeudi",
                ensemble=formations["big_band"],
                type=Setlist.Type.REPETITION,
                date=aujourd_hui + datetime.timedelta(days=3),
                heure=datetime.time(20, 30),
                lieu="Local de répétition",
                proprietaire=comptes["sacha"],
                elements=[
                    element(1, "King Porter Stomp", note="Travailler le pont"),
                    element(2, "Maple Leaf Rag"),
                    element(3, "The Entertainer"),
                ],
            ),
            Setlist(
                titre="Fête de la musique",
                ensemble=formations["pop"],
                type=Setlist.Type.CONCERT,
                date=datetime.date(aujourd_hui.year if aujourd_hui < datetime.date(aujourd_hui.year, 6, 21)
                                   else aujourd_hui.year + 1, 6, 21),
                lieu="Place du marché",
                proprietaire=comptes["camille"],
                elements=[
                    {"cle": "e1", "type": "texte", "texte": "Présentation des musiciens"},
                    element(2, "When the Saints Go Marching In"),
                    element(3, "Greensleeves"),
                    element(4, "Scarborough Fair"),
                    element(5, "House of the Rising Sun"),
                    element(6, "Amazing Grace"),
                ],
            ),
        )
        for setlist in setlists:
            setlist.save()

    def _choix(self, comptes, formations, oeuvres):
        # Sacha ne joue pas « Amazing Grace » avec le groupe pop (tacet).
        ChoixPartie(
            utilisateur=comptes["sacha"], oeuvre=oeuvres["Amazing Grace"], ensemble=formations["pop"], partie=None
        ).save()
