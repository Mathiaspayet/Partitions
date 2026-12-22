"""
Données des tests de bout en bout du lecteur web, ajoutées aux données de démonstration.

Lancé par serveur_essai.py (même environnement : base jetable), jamais sur une vraie installation.
Les identifiants fixes viennent de lecteur-donnees.json (lus aussi par les tests Playwright).

- « Marche d'essai » : contrats/pdf/partie-essai.pdf avec les réglages de pages d'essais.json
  (rognage et coupure automatiques), choisie comme partie de Camille ; annotations de Sacha
  (trait, texte, symbole, lien de saut vers la page 3) envoyées par la même fonction que la synchro.
- « Repères » : contrats/pdf/reperes.pdf (repère des annotations vérifié avec pdf.js).
- « Tailles mélangées » : contrats/pdf/tailles-mixtes.pdf (échelle commune, page tournée).
- « Pièce en tacet » : Camille ne la joue pas (choix « tacet »).
- Une setlist : Marche d'essai (→ enchaîner), Pièce en tacet, Entracte, texte, Tailles mélangées.
- « Tailles mélangées » a aussi une grille (sélecteur « Autres parties ») ; une partition reçue
  d'une tablette, pas encore rangée (PDF dans Originaux/), est l'élément « fichier » d'une seconde
  setlist (« Tailles mélangées » puis la partition reçue).
- « Partie qui part à la corbeille » : une partie de démonstration que l'essai met à la corbeille
  pendant qu'elle est ouverte dans le lecteur (elle ne sert à aucun autre essai).
- « Longue répétition » : 7 morceaux, chacun son PDF, soit plus de documents que le lecteur n'en
  garde en mémoire (4) : l'essai d'une coupure réseau en pleine setlist (constat WL-01).
"""
import json
import os
import sys
import uuid
from pathlib import Path

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
sys.path.insert(0, str(RACINE / "serveur"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.db import transaction  # noqa: E402

from bibliotheque import echanges, fichiers  # noqa: E402
from importation.models import Import  # noqa: E402
from bibliotheque.models import (  # noqa: E402
    ChoixPartie,
    Ensemble,
    Fichier,
    Instrument,
    Oeuvre,
    Partie,
    Setlist,
)

DONNEES = json.loads((ICI / "lecteur-donnees.json").read_text(encoding="utf-8"))
CONTRATS = Path(settings.PARTITIONS_CONTRATS)
ESSAIS = json.loads((CONTRATS / "pdf" / "essais.json").read_text(encoding="utf-8"))


def ranger_pdf(nom, titre, compositeur, libelle):
    """
    Copie un PDF de contrats/pdf/ (ou, pour nom=None, une partie de démonstration fabriquée) dans la
    bibliothèque, sans écraser, et crée son Fichier.
    """
    import pypdfium2 as pdfium

    if nom is None:
        from bibliotheque.management.commands.donnees_demo import pdf_de_partie

        contenu = pdf_de_partie(titre, compositeur or "Anonyme", libelle, 2, f"{titre}/{libelle}")
    else:
        contenu = (CONTRATS / "pdf" / nom).read_bytes()
    chemin = fichiers.ecrire_nouveau(fichiers.chemin_partie(titre, compositeur, libelle), contenu)
    absolu = fichiers.chemin_absolu(chemin)
    document = pdfium.PdfDocument(str(absolu))
    nb_pages = len(document)
    document.close()
    return Fichier.objects.create(
        sha256=fichiers.sha256_fichier(absolu),
        chemin=chemin,
        taille=absolu.stat().st_size,
        mtime=absolu.stat().st_mtime,
        nb_pages=nb_pages,
    )


def pages_essai(nom):
    return [{cle: valeur for cle, valeur in page.items() if cle != "taille"} for page in ESSAIS["fichiers"][nom]["pages"]]


def creer_partie(oeuvre_uuid, partie_uuid, titre, compositeur, nom_pdf, libelle, instrument, pages=None):
    with transaction.atomic():
        oeuvre = Oeuvre(uuid=uuid.UUID(oeuvre_uuid), titre=titre, compositeur=compositeur)
        oeuvre.save()
    fichier = ranger_pdf(nom_pdf, titre, compositeur, libelle)
    with transaction.atomic():
        partie = Partie(
            uuid=uuid.UUID(partie_uuid),
            oeuvre=oeuvre,
            fichier=fichier,
            instrument=instrument,
            libelle=libelle,
            pages=pages if pages is not None else [{"rotation": 0} for _ in range(fichier.nb_pages)],
        )
        partie.save()
    return oeuvre, partie


def main():
    modele = get_user_model()
    moi = modele.objects.get(username=DONNEES["moi"])
    autre = modele.objects.get(username=DONNEES["autre"])
    trompette = Instrument.objets_actifs.filter(nom="Trompette").first()
    clarinette = Instrument.objets_actifs.filter(nom="Clarinette").first()
    harmonie = Ensemble.objects.filter(nom="Harmonie de démonstration").first()

    oeuvre_essai, partie_essai = creer_partie(
        DONNEES["oeuvre_essai"], DONNEES["partie_essai"], "Marche d'essai", "Compositeur d'essai",
        "partie-essai.pdf", "Clarinette en Sib 1", clarinette, pages_essai("partie-essai.pdf"),
    )
    creer_partie(
        DONNEES["oeuvre_reperes"], DONNEES["partie_reperes"], "Repères", "", "reperes.pdf", "Repères", None,
    )
    oeuvre_mixte, _ = creer_partie(
        DONNEES["oeuvre_mixte"], DONNEES["partie_mixte"], "Tailles mélangées", "", "tailles-mixtes.pdf",
        "Clarinette en Sib 1", clarinette, pages_essai("tailles-mixtes.pdf"),
    )
    oeuvre_tacet, _ = creer_partie(
        DONNEES["oeuvre_tacet"], DONNEES["partie_tacet"], "Pièce en tacet", "", None,
        "Trompette en Sib 2", trompette,
    )
    creer_partie(
        DONNEES["oeuvre_corbeille"], DONNEES["partie_corbeille"], "Partie qui part à la corbeille", "", None,
        "Clarinette en Sib 1", clarinette,
    )

    # Choix de partie de Camille : la marche d'essai et les tailles mélangées partout, tacet sur la pièce.
    with transaction.atomic():
        ChoixPartie(utilisateur=moi, oeuvre=oeuvre_essai, ensemble=None, partie=partie_essai).save()
        ChoixPartie(utilisateur=moi, oeuvre=oeuvre_mixte, ensemble=None, partie=Partie.objects.get(uuid=DONNEES["partie_mixte"])).save()
        ChoixPartie(utilisateur=moi, oeuvre=oeuvre_tacet, ensemble=None, partie=None).save()
        Setlist(
            uuid=uuid.UUID(DONNEES["setlist"]),
            titre="Setlist d'essai",
            ensemble=harmonie,
            type=Setlist.Type.CONCERT,
            proprietaire=moi,
            elements=[
                {"cle": "e1", "type": "oeuvre", "oeuvre": DONNEES["oeuvre_essai"], "note": "", "enchainer": True},
                {"cle": "e2", "type": "oeuvre", "oeuvre": DONNEES["oeuvre_tacet"], "note": ""},
                {"cle": "e3", "type": "pause", "texte": "Entracte"},
                {"cle": "e4", "type": "texte", "texte": "Présentation des musiciens"},
                {"cle": "e5", "type": "oeuvre", "oeuvre": DONNEES["oeuvre_mixte"], "note": "Reprise au signe"},
            ],
        ).save()

    # Une grille pour « Tailles mélangées » (autre partie proposée par le sélecteur).
    fichier_grille = ranger_pdf(None, "Tailles mélangées", "", "Grille")
    with transaction.atomic():
        Partie(
            uuid=uuid.UUID(DONNEES["partie_grille"]),
            oeuvre=oeuvre_mixte,
            fichier=fichier_grille,
            type=Partie.Type.GRILLE,
            libelle="Grille",
            ordre=1,
            pages=[{"rotation": 0} for _ in range(fichier_grille.nb_pages)],
        ).save()

    # Une partition reçue d'une tablette, pas encore rangée : son PDF est dans Originaux/.
    chemin_recu = fichiers.ecrire_nouveau("Originaux/Essais/Scan du concert.pdf", (CONTRATS / "pdf" / "reperes.pdf").read_bytes())
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(fichiers.chemin_absolu(chemin_recu)))
    pages_recues = len(document)
    document.close()
    Import.objects.create(
        uuid=uuid.UUID(DONNEES["import_recu"]),
        utilisateur=moi,
        source=Import.Source.APPLI,
        nom_origine="Scan du concert.pdf",
        chemin_pdf=chemin_recu,
        nb_pages=pages_recues,
    )
    with transaction.atomic():
        Setlist(
            uuid=uuid.UUID(DONNEES["setlist_recue"]),
            titre="Répétition avec une partition reçue",
            ensemble=harmonie,
            type=Setlist.Type.REPETITION,
            proprietaire=moi,
            elements=[
                {"cle": "r1", "type": "oeuvre", "oeuvre": DONNEES["oeuvre_mixte"], "note": ""},
                {"cle": "r2", "type": "fichier", "import": DONNEES["import_recu"], "titre": "Scan du concert"},
            ],
        ).save()

    # Une longue setlist : 7 morceaux, chacun son PDF (fabriqué : contenu différent, empreinte différente).
    espace = uuid.UUID(DONNEES["setlist_longue"])
    elements = []
    for numero in range(1, 8):
        oeuvre, partie = creer_partie(
            str(uuid.uuid5(espace, f"oeuvre-{numero}")), str(uuid.uuid5(espace, f"partie-{numero}")),
            f"Morceau de répétition {numero}", "", None, "Clarinette en Sib 1", clarinette,
        )
        with transaction.atomic():
            ChoixPartie(utilisateur=moi, oeuvre=oeuvre, ensemble=None, partie=partie).save()
        elements.append({"cle": f"l{numero}", "type": "oeuvre", "oeuvre": str(oeuvre.uuid), "note": ""})
    with transaction.atomic():
        Setlist(
            uuid=espace,
            titre="Longue répétition",
            ensemble=harmonie,
            type=Setlist.Type.REPETITION,
            proprietaire=moi,
            elements=elements,
        ).save()

    # Annotations de l'autre compte, par la fonction d'échange de la synchronisation (via « web »).
    profil_autre = str(autre.profil.uuid)
    ids = DONNEES["annotations_autre"]

    def annotation(cle, page, type_annotation, donnees):
        return {
            "type": "annotation",
            "uuid": ids[cle],
            "id_changement": str(uuid.uuid4()),
            "supprime": False,
            "base_revision": None,
            "modifie_le": "2026-12-20T10:00:00Z",
            "donnees": {
                "utilisateur": profil_autre,
                "partie": DONNEES["partie_essai"],
                "page": page,
                "type": type_annotation,
                "donnees": donnees,
                "cree_le_client": "2026-12-20T10:00:00Z",
            },
        }

    changements = [
        annotation("trait", 0, "trait", {
            "points": [[0.15, 0.30, 1.0], [0.30, 0.27, 1.0], [0.45, 0.31, 1.0], [0.60, 0.27, 1.0]],
            "couleur": "#1565C0", "epaisseur": 0.004, "opacite": 1.0,
        }),
        annotation("texte", 0, "texte", {"x": 0.62, "y": 0.12, "texte": "rit.", "taille": 0.03, "couleur": "#C62828"}),
        annotation("symbole", 0, "symbole", {"x": 0.2, "y": 0.42, "symbole": "f", "taille": 0.05, "couleur": "#000000"}),
        annotation("lien", 0, "lien", {
            "x": 0.70, "y": 0.80, "largeur": 0.18, "hauteur": 0.05, "cible_page": 2, "cible_y": 0.1, "libelle": "Coda",
        }),
    ]
    resultat = echanges.appliquer_changements(
        changements, utilisateur=autre, appareil=None, via="web", horloge_envoi="2026-12-20T10:00:00Z"
    )
    refus = [r for r in resultat["resultats"] if r["statut"] != "applique"]
    if refus:
        raise SystemExit(f"Annotations d'essai refusées : {refus}")
    print("Données du lecteur ajoutées.")


if __name__ == "__main__":
    main()
