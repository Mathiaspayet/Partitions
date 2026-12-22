"""Lignes de crédit et mentions légales d'un en-tête (architecture §5.6.2). Noms et titres inventés."""
from django.test import SimpleTestCase

from importation.credits import (
    est_mention_legale,
    lire_credit,
    nettoyer_noms,
    ressemble_a_un_nom,
)


def roles(texte):
    """{rôle: nom} d'une ligne de crédit ; « avant » = le texte placé avant le premier rôle."""
    credit = lire_credit(texte)
    if credit is None:
        return None
    lus = {role: nom for role, nom in credit["roles"]}
    if credit["avant"]:
        lus["avant"] = credit["avant"]
    return lus


class LireCreditTests(SimpleTestCase):
    def verifier(self, cas):
        for texte, attendu in cas.items():
            with self.subTest(texte):
                self.assertEqual(roles(texte), attendu)

    def test_compositeur(self):
        self.verifier({
            "Music by Ada Fontaine": {"compositeur": "Ada Fontaine"},
            "Music composed by Otto Brandt (1871-1932)": {"compositeur": "Otto Brandt"},
            "Composed by Otto Brandt": {"compositeur": "Otto Brandt"},
            "Musique : Léo Marchal": {"compositeur": "Léo Marchal"},
            "MUSIQUE : Léo MARCHAL": {"compositeur": "Léo MARCHAL"},
            "Musique de Léo Marchal": {"compositeur": "Léo Marchal"},
            "Musica di Pietro Galli": {"compositeur": "Pietro Galli"},
            "Musik: Hans Weber": {"compositeur": "Hans Weber"},
            "Music by Vanel,": {"compositeur": "Vanel"},
            "MusicbyAda Fontaine": {"compositeur": "Ada Fontaine"},  # espaces perdues par l'OCR
        })

    def test_paroles_et_musique(self):
        self.verifier({
            "Words & Music by Ada Fontaine and Paul Rivière": {"auteurs": "Ada Fontaine, Paul Rivière"},
            "Words and music by Ada Fontaine": {"auteurs": "Ada Fontaine"},
            "Music and lyrics by Ada Fontaine": {"auteurs": "Ada Fontaine"},
            "Paroles et Musique: Léo Marchal": {"auteurs": "Léo Marchal"},
            "Paroles & Musique : Léo MARCHAL / Jean DUROC": {"auteurs": "Léo MARCHAL, Jean DUROC"},
            "Testo e musica di Pietro Galli": {"auteurs": "Pietro Galli"},
            "Lyrics by Ada Fontaine": {"parolier": "Ada Fontaine"},
            "Paroles : Jean Duroc - Musique : Léo Marchal": {"parolier": "Jean Duroc", "compositeur": "Léo Marchal"},
        })

    def test_role_sans_nom(self):
        # Le nom est à la ligne suivante : le rôle est rendu avec un nom vide.
        self.verifier({
            "Paroles & Musique :": {"auteurs": ""},
            "Music by": {"compositeur": ""},
            "Arrangement :": {"arrangeur": ""},
        })

    def test_arrangeur(self):
        self.verifier({
            "arr. Jean Duroc": {"arrangeur": "Jean Duroc"},
            "Arr : Jean Duroc": {"arrangeur": "Jean Duroc"},
            "Arr. : Jean Duroc": {"arrangeur": "Jean Duroc"},
            "Arranged by Jean Duroc": {"arrangeur": "Jean Duroc"},
            "arr. for band by Jean Duroc": {"arrangeur": "Jean Duroc"},
            "Arranged for concert band by Jean Duroc": {"arrangeur": "Jean Duroc"},
            "Arrgt : Jean Duroc": {"arrangeur": "Jean Duroc"},
            "arrt Duroc/Lin": {"arrangeur": "Duroc/Lin"},
            "Arrangement Duroc": {"arrangeur": "Duroc"},
            "ARRANGEMENT : O. D'ARVOR": {"arrangeur": "O. D'ARVOR"},
            "Bearb.: Hans Weber": {"arrangeur": "Hans Weber"},
            "Orchestration de Jean Duroc": {"arrangeur": "Jean Duroc"},
        })

    def test_deux_roles_sur_une_ligne(self):
        self.verifier({
            "Ada Fontaine / Arrgt Jean Duroc": {"avant": "Ada Fontaine", "arrangeur": "Jean Duroc"},
            "Ada Fontaine - arr. Jean Duroc": {"avant": "Ada Fontaine", "arrangeur": "Jean Duroc"},
            "Music by Ada Fontaine, arranged by Jean Duroc": {"compositeur": "Ada Fontaine", "arrangeur": "Jean Duroc"},
        })

    def test_interprete_et_origine(self):
        # Reconnus pour ne jamais en faire un titre ni un compositeur.
        self.verifier({
            "Performed by The Paper Boats": {"interprete": "The Paper Boats"},
            "Interprété par Lina Roche": {"interprete": "Lina Roche"},
            "Main theme from the motion picture": {"origine": "the motion picture"},
            "Introduction from the winter suite": {"origine": "the winter suite"},
            "Extrait du film Les Grands Chemins": {"origine": "film Les Grands Chemins"},
        })

    def test_un_titre_n_est_pas_un_credit(self):
        for texte in ("Marche des Volontaires", "Musique de nuit", "Arrivée au port", "Paroles, paroles",
                      "Themes from Silver Valley", "La musique", "Petite musique de nuit", "Composition n° 3",
                      "Arrow Rock", "Le texte perdu", "Louis Ganne", "Music!", "Le temps des arrangements"):
            with self.subTest(texte):
                self.assertIsNone(lire_credit(texte))

    def test_titre_douteux(self):
        # « Musique de … » en capitales peut être un titre : c'est à la taille de trancher.
        self.assertTrue(lire_credit("MUSIQUE DE NUIT")["douteux"])
        self.assertFalse(lire_credit("Musique : Léo Marchal")["douteux"])


class NomsTests(SimpleTestCase):
    def test_nettoyer_noms(self):
        for texte, attendu in {
            "Otto Brandt (1871-1932)": "Otto Brandt",
            "Otto Brandt (*1964)": "Otto Brandt",
            "Otto Brandt (né en 1964)": "Otto Brandt",
            "Otto Brandt 1871 - 1932": "Otto Brandt",
            "| Léo MARCHAL": "Léo MARCHAL",
            "Léo Marchal,": "Léo Marchal",
            "Léo Marchal - Jean Duroc/": "Léo Marchal, Jean Duroc",
            "Léo Marchal & Jean-Paul Duroc": "Léo Marchal, Jean-Paul Duroc",
            "Marchal et Duroc": "Marchal et Duroc",  # noms de famille seuls : gardés comme ils sont écrits
            "Lina & the Boats": "Lina & the Boats",
            "Léo Marchal et son orchestre": "Léo Marchal et son orchestre",
            "Sam Rivers Jr.": "Sam Rivers Jr.",
            "O. D'ARVOR": "O. D'ARVOR",
            "Tradtiionnel Breton": "Traditionnel Breton",
            "Traditional": "Traditional",
            "": "",
            " - ": "",
        }.items():
            with self.subTest(texte):
                self.assertEqual(nettoyer_noms(texte), attendu)

    def test_ressemble_a_un_nom(self):
        for texte in ("Louis Ganne", "LÉO MARCHAL", "Traditionnel breton", "Vanel", "The Paper Boats", "O. D'ARVOR"):
            self.assertTrue(ressemble_a_un_nom(texte), texte)
        for texte in ("Voix 5", "Part 7", "Page 2", "COUPLET 1", "12", "A", "- 3 -", "= 120", "n° 4", "Refrain",
                      "ef lyrjcs by Ott", "2031.0001"):
            self.assertFalse(ressemble_a_un_nom(texte), texte)


class MentionsLegalesTests(SimpleTestCase):
    def test_mentions(self):
        for texte in (
            "Licensed to the Village Band - order date 2031-03-05 - licence key 0000000",
            "Playing this copy without a licence is illegal", "exclusively licensed to the Village Band",
            "under licence from Moulin Music", "Licence key: 0000000",
            "© 2031 Éditions du Moulin", "Copyright 2031 by Moulin Music", "(C) 2031 Moulin Music",
            "All Rights Reserved. International Copyright Secured.", "Tous droits réservés pour tous pays",
            "Used by kind permission of Moulin Music", "Photocopies interdites", "PHOTOCOPIES INTERDITES",
            "Partition achetée en ligne : un seul exemplaire imprimé",
            "Commissionata dalla banda del paese per la festa d'estate",
            "Commande de l'harmonie du village pour ses 100 ans", "Commissioned by the Village Band",
            "Œuvre commandée par l'harmonie du village", "www.moulin-music.example",
            "Authorised edition 2031: Moulin Music", "Tout droit de reproduction, d'exécution réservé",
        ):
            with self.subTest(texte):
                self.assertTrue(est_mention_legale(texte))

    def test_ce_qui_n_en_est_pas_une(self):
        for texte in ("Marche des Volontaires", "Louis Ganne", "Clarinette en Si♭ 1", "La licorne",
                      "Arranged by Jean Duroc", "The Commander", "Le droit chemin", "Commandos en marche",
                      "Licence to Dream", "The Fishing License", "Illegal Love", "Tout droit", "All Right Tonight"):
            with self.subTest(texte):
                self.assertFalse(est_mention_legale(texte))
