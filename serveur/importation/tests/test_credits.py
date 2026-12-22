"""Lignes de crédit et mentions légales d'un en-tête (architecture §5.6.2). Noms et titres inventés."""
from django.test import SimpleTestCase

from importation.credits import (
    est_mention_legale,
    est_un_groupe,
    est_une_formation_connue,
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

    def test_arrangeur_au_nom_en_minuscule(self):
        # Une particule, un nom sans capitale après « by » ou un signe de trop : c'est toujours l'arrangeur.
        self.verifier({
            "Arr. van der Linden": {"arrangeur": "van der Linden"},
            "Arr. d'Arvor": {"arrangeur": "d'Arvor"},
            "Arr by jean duroc": {"arrangeur": "jean duroc"},
            "arr. (2004) Jean Duroc": {"arrangeur": "Jean Duroc"},
            "arr. 2004 Jean Duroc": {"arrangeur": "Jean Duroc"},
            "arr, Jean Duroc": {"arrangeur": "Jean Duroc"},
            "Arr. por Juan Marchal": {"arrangeur": "Juan Marchal"},
            "Arr. pour harmonie: Jean Duroc": {"arrangeur": "Jean Duroc"},
            "Transcription pour harmonie : Jean Duroc": {"arrangeur": "Jean Duroc"},
            "Arrangement pour harmonie de Jean Duroc": {"arrangeur": "Jean Duroc"},
            "Arr. pour harmonie": {"arrangeur": ""},  # le nom est à la ligne suivante
        })

    def test_autres_langues(self):
        self.verifier({
            "Arreglo: Juan Marchal": {"arrangeur": "Juan Marchal"},
            "Arreglos de Juan Marchal": {"arrangeur": "Juan Marchal"},
            "Arreglado por Juan Marchal": {"arrangeur": "Juan Marchal"},
            "Trascrizione di Pietro Galli": {"arrangeur": "Pietro Galli"},
            "Arrangiato da Pietro Galli": {"arrangeur": "Pietro Galli"},
            "Riduzione di Pietro Galli": {"arrangeur": "Pietro Galli"},
            "Bearbeitet von Hans Weber": {"arrangeur": "Hans Weber"},
            "Instrumentierung: Hans Weber": {"arrangeur": "Hans Weber"},
            "Música por Juan Marchal": {"compositeur": "Juan Marchal"},
            "Compuesto por Juan Marchal": {"compositeur": "Juan Marchal"},
            "Musica originale di Pietro Galli": {"compositeur": "Pietro Galli"},
            "Composto da Pietro Galli": {"compositeur": "Pietro Galli"},
            "Komponiert von Hans Weber": {"compositeur": "Hans Weber"},
            "Komposition: Hans Weber": {"compositeur": "Hans Weber"},
            "Composition : Léo Marchal": {"compositeur": "Léo Marchal"},
            "Musique originale de Léo Marchal": {"compositeur": "Léo Marchal"},
            "Musica e testi di Pietro Galli": {"auteurs": "Pietro Galli"},
            "Letra y música de Juan Marchal": {"auteurs": "Juan Marchal"},
            "Text und Musik: Hans Weber": {"auteurs": "Hans Weber"},
            "Letra de Juan Marchal": {"parolier": "Juan Marchal"},
        })

    def test_compose_et_arrange_par_la_meme_personne(self):
        for texte in ("Composed and arranged by Jean Duroc", "Musique et arrangement : Jean Duroc",
                      "Composé et arrangé par Jean Duroc", "Musik und Arrangement: Jean Duroc"):
            with self.subTest(texte):
                self.assertEqual(roles(texte), {"compositeur_arrangeur": "Jean Duroc"})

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

    def test_origine_qui_peut_etre_un_titre(self):
        # L'œuvre d'origine est nommée : « Selections from Harbour Story » est peut-être le titre, à la
        # taille de trancher. Sans nom, « Main theme from the motion picture » n'en est jamais un.
        for texte in ("Selections from Harbour Story", "Excerpts from Harbour Story", "Extraits de Marinella",
                      "Main Theme from Harbour Story", "Musique du film Le Phare", "Bande originale du Phare",
                      "Thème principal du Phare", "Music by Moonlight", "Music by the Sea"):
            with self.subTest(texte):
                self.assertTrue(lire_credit(texte)["douteux"])
        for texte in ("Main theme from the motion picture", "From the motion picture", "Thème principal du film",
                      "Musique du film", "Music by Ada Fontaine", "Performed by The Paper Boats", "Arr. Duroc"):
            with self.subTest(texte):
                self.assertFalse(lire_credit(texte)["douteux"])

    def test_un_titre_n_est_pas_un_credit(self):
        for texte in ("Marche des Volontaires", "Musique de nuit", "Arrivée au port", "Paroles, paroles",
                      "Themes from Silver Valley", "La musique", "Petite musique de nuit", "Composition n° 3",
                      "Arrow Rock", "Le texte perdu", "Louis Ganne", "Music!", "Le temps des arrangements",
                      "Arrangement facile", "Musica da camera", "Música por la noche", "Composition"):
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
        for texte in ("Otto Brandt (1871-1932)", "J. S. Marchal (1685-1750)", "P. Marchal", "N. Rivière", "P.I. Marchal",
                      "P. I. Marchal", "Page / Lamarre", "Page & Lamarre", "von Brandt", "van der Linden", "d'Arvor",
                      "de la Tour", "Orchestre du port", "traditionnel", "trad.", "anonyme", "traditionnel breton"):
            self.assertTrue(ressemble_a_un_nom(texte), texte)
        for texte in ("p. 3", "P. 12", "Page 2/3", "Page 1 sur 2", "No. 7", "Nr. 5", "Op. 12", "Page suivante", "al Coda",
                      "D.C. al Fine", "da Capo", "Solo / Tutti", "Arrangement facile", "Musique de nuit", "de 1931",
                      "(1871-1932)"):
            self.assertFalse(ressemble_a_un_nom(texte), texte)
        for texte in ("Voix 5", "Part 7", "Page 2", "COUPLET 1", "12", "A", "- 3 -", "= 120", "n° 4", "Refrain",
                      "ef lyrjcs by Ott", "2031.0001"):
            self.assertFalse(ressemble_a_un_nom(texte), texte)


    def test_est_un_groupe(self):
        for texte in ("Les Rameurs", "The Rowers", "Harmonie de Valbrune", "Fanfare du port"):
            self.assertTrue(est_un_groupe(texte), texte)
        for texte in ("Louis Ganne", "Lamarre", "Traditionnel"):
            self.assertFalse(est_un_groupe(texte), texte)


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

    def test_autres_formulations(self):
        # Chaque vendeur a la sienne, dans chaque langue : une copie ou une reproduction interdite, un
        # exemplaire accordé à quelqu'un, un numéro de commande.
        for texte in (
            "Photocopie interdite", "Reproduction strictement interdite", "Ne pas photocopier",
            "Toute copie ou diffusion de cette partition est strictement interdite",
            "Exemplaire personnel de l'harmonie du village, commande numéro 0000000",
            "Riproduzione vietata", "Copia concessa in licenza alla banda del paese", "Vietata la riproduzione",
            "Prohibida la reproducción", "Ejemplar autorizado para la banda del pueblo", "Pedido n° 0000000",
            "Fotokopieren verboten", "Bitte nicht kopieren", "Lizenziert für den Musikverein Dorf",
            "Jede Vervielfältigung ist strengstens untersagt", "Alle Rechte vorbehalten", "Eigentum des Verlages",
            "Authorized for use by the Village Band only", "Unauthorized copying is strictly prohibited",
            "Tous droits d'exécution réservés", "Tout droit d'arrangement réservé", "Order no. 0000000",
        ):
            with self.subTest(texte):
                self.assertTrue(est_mention_legale(texte))

    def test_ce_qui_n_en_est_pas_une(self):
        for texte in ("Marche des Volontaires", "Louis Ganne", "Clarinette en Si♭ 1", "La licorne",
                      "Arranged by Jean Duroc", "The Commander", "Le droit chemin", "Commandos en marche",
                      "Licence to Dream", "The Fishing License", "Illegal Love", "Tout droit", "All Right Tonight",
                      "Tout droit devant", "Tout droit dans la nuit", "La commande de la reine", "Jeux interdits",
                      "Le fruit défendu", "Amor prohibido", "Verbotene Liebe", "Vietnam Blues", "Commandé par l'amour",
                      "Love is Illegal", "The Order of the Night", "Copie conforme", "Alle Rechte und Pflichten",
                      "Eigentum der Nacht", "Playing Forbidden Games", "Reproduction", "Personal Song"):
            with self.subTest(texte):
                self.assertFalse(est_mention_legale(texte))


class NomsDouteuxTests(SimpleTestCase):
    def test_edition_exclusive(self):
        for texte in ("Edición exclusiva para el Orfeón del Pinar", "EDICIÓ EXCLUSIVA PER A L'ORFEÓ DEL PINAR",
                      "Édition exclusive pour l'Harmonie de Valbrune", "Exklusive Ausgabe für den Musikverein Lindau",
                      "Edizione esclusiva per la Banda di Montalto"):
            self.assertTrue(est_mention_legale(texte), texte)
        for texte in ("Exclusive Rights Music", "Une édition de printemps", "Edition Lindau"):
            self.assertFalse(est_mention_legale(texte), texte)

    def test_esperluette_lue_euro(self):
        self.assertEqual(nettoyer_noms("Bernard Audret € Rose Lenoir"), "Bernard Audret, Rose Lenoir")
        self.assertEqual(roles("Words € Music by Ada Fontaine € Paul Rivière"), {"auteurs": "Ada Fontaine, Paul Rivière"})
        self.assertEqual(roles("* Music by Ada Fontaine"), {"compositeur": "Ada Fontaine"})

    def test_tampon_d_une_formation(self):
        formations = ["Harmonie L'Écho du Vallon", "Les Rameurs"]
        for texte in ("L'Écho du Vallon", "Echo du Valion", "HARMONIE L'ECHO DU VALLON", "Les Rameurs"):
            self.assertTrue(est_une_formation_connue(texte, formations), texte)
        for texte in ("Rose Vallon", "Harmonie", "Ada Fontaine", "L'écho de la mer", ""):
            self.assertFalse(est_une_formation_connue(texte, formations), texte)
        self.assertFalse(est_une_formation_connue("Union musicale", ["Union musicale de Lindau"]))  # que des mots communs

    def test_un_tampon_mal_lu_n_est_pas_un_nom(self):
        """Là où on attend un nom, un tampon à moitié lu suffit : même début, même petit mot, même allure."""
        formations = ["La Colombe du Rivage", "Big Band Duroc", "Orchestre des Marins"]
        self.assertTrue(est_une_formation_connue("Colombe du riuaae", formations, tampon=True))
        self.assertFalse(est_une_formation_connue("Colombe du riuaae", formations))  # peut-être un titre
        for texte in ("Colombe Rivoire", "Jean Duroc", "Chant des marins", "Jean du Rivage"):
            self.assertFalse(est_une_formation_connue(texte, formations, tampon=True), texte)

    def test_un_patronyme_n_est_pas_la_formation(self):
        """Une formation porte souvent un nom de famille ou de lieu : lui seul ne la désigne pas."""
        for formation, texte in (
                ("Big Band Duroc", "Jean Duroc"), ("Quintette Marchal", "Lise Marchal"), ("Les Rameurs", "Jean Rameur"),
                ("Trio Martin", "Luc Martin"), ("Harmonie du Vallon", "Jean Vallon"), ("Harmonie du Vallon", "Vallon"),
                ("Orchestre des Marins", "Chant des marins"), ("Duo Lise Marchal", "Lise Marchal"),
                ("Harmonie Sainte-Cécile", "Cécile Saintonge"), ("Harmonie du Vallon", "Marche de l'Harmonie du Vallon")):
            self.assertFalse(est_une_formation_connue(texte, [formation]), texte)
        for formation, texte in (
                ("Big Band Duroc", "BIG BAND DUROC"), ("Quintette Marchal", "Quintette Marchai"), ("Les Rameurs", "Rameurs"),
                ("Harmonie du Vallon", "Harmonie du Valion - Mairie"), ("Harmonie Sainte-Cécile", "Sainte Cécile")):
            self.assertTrue(est_une_formation_connue(texte, [formation]), texte)
