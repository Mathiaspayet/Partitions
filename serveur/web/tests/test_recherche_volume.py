"""
Bibliothèque web sur une grande bibliothèque (constat WL-03) : la page ne doit préparer que les 48
œuvres affichées. Le nombre de requêtes SQL ne dépend pas du nombre d'œuvres, « ma partie » n'est
calculée en entier que pour la page (sauf le filtre « Où j'ai une partie », qui en a besoin pour
toutes, par un calcul allégé), et les résultats restent exactement ceux de l'ancien calcul
(bibliotheque.correspondance.ma_partie, œuvre par œuvre).
"""
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from bibliotheque import correspondance, revisions
from bibliotheque.models import ChoixPartie, Oeuvre, Partie
from bibliotheque.normalisation import normaliser
from bibliotheque.tests.outils import (
    MOT_DE_PASSE,
    creer_compte,
    creer_ensemble,
    creer_fichier,
    creer_oeuvre,
    creer_partie,
    creer_pupitre,
    instrument,
)
from web import ecritures, recherche
from web.correspondances import Correspondances

INSTRUMENTS = ["Clarinette", "Trompette", "Saxophone alto", "Flûte", "Trombone"]


def ancien_calcul(criteres, utilisateur):
    """
    Les résultats tels que les donnait l'ancienne recherche (toutes les œuvres, « ma partie » par
    bibliotheque.correspondance.ma_partie) : la référence des nouveaux.
    """
    favoris = set(ecritures_favoris(utilisateur))
    lignes = []
    for oeuvre in recherche_brute(criteres, utilisateur):
        trouvee = correspondance.ma_partie(utilisateur, oeuvre)
        ma_partie = trouvee if trouvee not in (None, correspondance.TACET) else None
        if criteres.mes_parties and ma_partie is None:
            continue
        actives = Partie.objets_actifs.filter(oeuvre=oeuvre, remplacee_par__isnull=True).order_by("ordre", "id")
        vignette = ma_partie or actives.first()
        lignes.append(
            {
                "oeuvre": oeuvre.pk,
                "ma_partie": ma_partie.pk if ma_partie else None,
                "vignette": vignette.pk if vignette else None,
                "tacet": trouvee == correspondance.TACET,
                "nb_parties": actives.count(),
                "favori": oeuvre.pk in favoris,
                "titre_tri": oeuvre.titre_tri,
                "compositeur": oeuvre.compositeur,
                "duree": oeuvre.duree_secondes,
            }
        )
    if criteres.tri == "compositeur":
        lignes.sort(key=lambda r: (normaliser(r["compositeur"]) or "~", r["titre_tri"]))
    elif criteres.tri == "recent":
        lignes.sort(key=lambda r: -r["oeuvre"])
    elif criteres.tri == "duree":
        lignes.sort(key=lambda r: (r["duree"] is None, r["duree"] or 0, r["titre_tri"]))
    else:
        lignes.sort(key=lambda r: (r["titre_tri"], r["oeuvre"]))
    return [{cle: ligne[cle] for cle in ("oeuvre", "ma_partie", "vignette", "tacet", "nb_parties", "favori")} for ligne in lignes]


def ecritures_favoris(utilisateur):
    from bibliotheque.models import Favori

    return Favori.objets_actifs.filter(utilisateur=utilisateur).values_list("oeuvre_id", flat=True)


def recherche_brute(criteres, utilisateur):
    """Les œuvres retenues par le texte et les filtres (sans « ma partie »), dans l'ordre de la base."""
    oeuvres = list(Oeuvre.objets_actifs.all())
    if criteres.texte:
        mots = normaliser(criteres.texte).split()
        oeuvres = [o for o in oeuvres if all(mot in recherche.texte_de(o) for mot in mots)]
    return oeuvres


def lignes(resultats):
    return [
        {
            "oeuvre": r.oeuvre.pk,
            "ma_partie": r.ma_partie.pk if r.ma_partie else None,
            "vignette": r.vignette.pk if r.vignette else None,
            "tacet": r.tacet,
            "nb_parties": r.nb_parties,
            "favori": r.favori,
        }
        for r in resultats
    ]


class MemesResultatsQueLAncienCalcul(TestCase):
    """Cas variés : versions, corbeille, tacet, choix d'une partie d'une autre œuvre, grille seule."""

    def setUp(self):
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha")
        self.harmonie = creer_ensemble("Harmonie")
        self.bigband = creer_ensemble("Big band")
        creer_pupitre(self.harmonie, self.camille, "Clarinette", transposition="sib", pupitre="1")
        creer_pupitre(self.bigband, self.camille, "Saxophone alto", transposition="mib")
        creer_pupitre(self.harmonie, self.sacha, "Trompette", transposition="sib", pupitre="2")
        self.africa = creer_oeuvre("Africa", compositeur="Toto", duree_secondes=300)
        creer_partie(self.africa, "Clarinette", transposition="sib", pupitre="1", ordre=2)
        creer_partie(self.africa, "Saxophone alto", transposition="mib", ordre=1)
        creer_partie(self.africa, "Trompette", transposition="sib", pupitre="1")
        self.libertango = creer_oeuvre("Libertango", genre="Tango", compositeur="Piazzolla")
        creer_partie(self.libertango, "Trompette", transposition="sib")
        # Une partie remplacée par une nouvelle version.
        self.valse = creer_oeuvre("Valse", compositeur="Strauss", duree_secondes=200)
        ancienne = creer_partie(self.valse, "Clarinette", transposition="sib", pupitre="1")
        nouvelle = creer_partie(self.valse, "Clarinette", transposition="sib", pupitre="1")
        ancienne.remplacee_par = nouvelle
        ancienne.save()
        # Une œuvre dont la seule partie est à la corbeille.
        self.vide = creer_oeuvre("Élégie")
        jetee = creer_partie(self.vide, "Clarinette", transposition="sib", pupitre="1")
        jetee.supprime = True
        jetee.save()
        # Tacet, et choix d'une partie d'une autre œuvre.
        self.marche = creer_oeuvre("Marche")
        creer_partie(self.marche, "Clarinette", transposition="sib", pupitre="1")
        ecritures.choisir_partie(self.camille, self.marche, None, None, par=self.camille)
        self.medley = creer_oeuvre("Medley", compositeur="Toto")
        creer_partie(self.medley, "Flûte")
        # (rare : arrivé par la synchro d'une tablette ; le site refuse de l'écrire lui-même)
        ChoixPartie(utilisateur=self.sacha, oeuvre=self.medley, ensemble=None, partie=Partie.objects.filter(oeuvre=self.libertango).first()).save()
        # Une grille seule.
        self.grille = creer_oeuvre("Blues en fa")
        creer_partie(self.grille, None, type=Partie.Type.GRILLE)
        ecritures.changer_favori(self.camille, self.libertango, True, par=self.camille)

    def test_memes_resultats_pour_chaque_tri_et_filtre(self):
        for compte in (self.camille, self.sacha):
            for tri in recherche.TRIS:
                for mes_parties in (False, True):
                    for texte in ("", "toto"):
                        criteres = recherche.Criteres(tri=tri, mes_parties=mes_parties, texte=texte)
                        with self.subTest(compte=compte.username, tri=tri, mes_parties=mes_parties, texte=texte):
                            self.assertEqual(lignes(recherche.chercher(criteres, compte)), ancien_calcul(criteres, compte))

    def test_une_page_se_lit_comme_la_liste_entiere(self):
        criteres = recherche.Criteres()
        resultats = recherche.chercher(criteres, self.camille)
        tout = lignes(resultats)
        self.assertEqual(len(resultats), len(tout))
        self.assertEqual(lignes(resultats[2:5]), tout[2:5])
        self.assertEqual(lignes([resultats[1]]), tout[1:2])


class GrandeBibliotheque(TestCase):
    """Le coût d'un affichage ne grandit pas avec la bibliothèque (constat WL-03)."""

    def setUp(self):
        self.camille = creer_compte("camille")
        self.harmonie = creer_ensemble("Harmonie")
        creer_pupitre(self.harmonie, self.camille, "Clarinette", transposition="sib", pupitre="1")
        self.fichier = creer_fichier()
        self.instruments = [instrument(nom) for nom in INSTRUMENTS]
        self.client.login(username="camille", password=MOT_DE_PASSE)

    def ajouter_oeuvres(self, nombre, parties=10):
        oeuvres = revisions.enregistrer_tous(Oeuvre(titre=f"Morceau {Oeuvre.objects.count() + i:04d}") for i in range(nombre))
        revisions.enregistrer_tous(
            Partie(
                oeuvre=oeuvre,
                fichier=self.fichier,
                instrument=self.instruments[k % len(self.instruments)],
                transposition="sib" if k % len(self.instruments) in (0, 1) else "",
                pupitre=str(k % 3 + 1),
                ordre=k,
            )
            for oeuvre in oeuvres
            for k in range(parties)
        )

    ADRESSES = [
        ("/bibliotheque/", {}),
        ("/bibliotheque/?page=2&tri=duree", {}),
        ("/bibliotheque/?tri=compositeur", {"HTTP_HX_REQUEST": "true"}),
        ("/bibliotheque/?mes_parties=1", {"HTTP_HX_REQUEST": "true"}),
        ("/bibliotheque/?mes_parties=1&page=2", {}),
    ]

    def requetes(self):
        nombres = {}
        for adresse, entetes in self.ADRESSES:
            self.client.get(adresse, **entetes)  # caches du premier passage (session, gabarits)
            with CaptureQueriesContext(connection) as capture:
                reponse = self.client.get(adresse, **entetes)
            self.assertEqual(reponse.status_code, 200, adresse)
            nombres[adresse] = len(capture.captured_queries)
        return nombres

    def test_meme_nombre_de_requetes_pour_60_et_300_oeuvres(self):
        self.ajouter_oeuvres(60)
        petite = self.requetes()
        self.ajouter_oeuvres(240)
        grande = self.requetes()
        self.assertEqual(grande, petite)
        for adresse, nombre in grande.items():
            self.assertLessEqual(nombre, 25, adresse)
        # Page suivante : seuls les résultats sont rechargés (htmx), l'adresse suit.
        reponse = self.client.get("/bibliotheque/?tri=duree")
        self.assertContains(reponse, 'hx-get="/bibliotheque/?tri=duree&amp;page=2" hx-target="#resultats"')
        reponse = self.client.get("/bibliotheque/?page=7")
        self.assertContains(reponse, "300 morceaux")
        self.assertContains(reponse, "Page 7 sur 7")
        self.assertContains(reponse, "Morceau 0299")
        self.assertNotContains(reponse, "Morceau 0287")

    def test_objets_construits_seulement_pour_la_page(self):
        """Les parties des œuvres hors de la page ne deviennent pas des objets Django (le plus coûteux)."""
        self.ajouter_oeuvres(300)
        construites = []
        origine = Partie.from_db.__func__

        def compter(cls, db, champs, valeurs):
            construites.append(1)
            return origine(cls, db, champs, valeurs)

        for adresse, entetes in self.ADRESSES:
            construites.clear()
            with mock.patch.object(Partie, "from_db", classmethod(compter)):
                reponse = self.client.get(adresse, **entetes)
            self.assertEqual(reponse.status_code, 200)
            # Au plus les 10 parties de chacune des 48 œuvres de la page (vignettes, ma partie).
            self.assertLessEqual(len(construites), recherche.PAR_PAGE * 10 + 10, adresse)

    def test_ma_partie_complete_seulement_pour_la_page(self):
        self.ajouter_oeuvres(120, parties=4)
        tailles = []

        class Espion(Correspondances):
            def __init__(self, oeuvres=None):
                tailles.append(None if oeuvres is None else len(list(oeuvres)))
                super().__init__(oeuvres)

        with mock.patch.object(recherche, "Correspondances", Espion):
            reponse = self.client.get("/bibliotheque/?page=2")
        self.assertContains(reponse, "Page 2 sur 3")
        self.assertTrue(tailles)
        self.assertTrue(all(taille is not None and taille <= recherche.PAR_PAGE for taille in tailles), tailles)
