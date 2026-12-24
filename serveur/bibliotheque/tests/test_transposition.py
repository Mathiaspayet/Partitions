"""De la feuille double à ses deux pages (architecture §5.3, §5.5) : calculs, puis parties et annotations."""
import copy
import uuid

from django.test import SimpleTestCase, TestCase

from bibliotheque import corbeille, echanges, parties, transposition
from bibliotheque.identifiants import uuid_annotation_coupee
from bibliotheque.models import Annotation, Historique, Partie, Tache
from importation import pages_doubles

from .outils import creer_compte, creer_fichier, creer_oeuvre, creer_partie

GAUCHE, DROITE = [0.0, 0.0, 0.48, 1.0], [0.48, 0.0, 1.0, 1.0]


def page(feuille, boite, **reglages):
    return {**parties.page_vierge(), **reglages, "decoupe": {"page": feuille, "boite": boite}}


# Feuille 0 : moitié gauche blanche, non montrée ; feuille 1 coupée ; feuille 2 entière (portrait).
PAGES = [page(0, DROITE), page(1, GAUCHE), page(1, DROITE), page(2, [0.0, 0.0, 1.0, 1.0])]


def trait(*points, **valeurs):
    return {"points": [[x, y, 1.0] for x, y in points], "couleur": "#000000", "epaisseur": 0.003, "opacite": 1.0, **valeurs}


class CalculsTests(SimpleTestCase):
    def transposer(self, genre, feuille, donnees, pages=PAGES):
        avant = copy.deepcopy(donnees)
        resultat = transposition.transposer_annotation(genre, feuille, donnees, pages)
        self.assertEqual(donnees, avant, "l'annotation d'origine ne change jamais")
        return resultat

    def test_pages_coupees_ou_non(self):
        self.assertTrue(transposition.est_coupee(PAGES))
        for pages in (None, [], [parties.page_vierge()], [{**parties.page_vierge(), "decoupe": None}]):
            self.assertFalse(transposition.est_coupee(pages))
        for abimee in ({"page": -1, "boite": GAUCHE}, {"page": True, "boite": GAUCHE}, {"page": 0, "boite": [0, 0, 0, 1]}, {"page": 0}, 3):
            self.assertIsNone(transposition.decoupe_de({"decoupe": abimee}), abimee)

    def test_ordre_de_lecture(self):
        self.assertIsNone(transposition.transposer_ordre(None, PAGES))
        self.assertEqual(transposition.transposer_ordre([0, 1, 1, 2, 0], PAGES), [0, 1, 2, 1, 2, 3, 0])

    def test_reglages_d_une_personne(self):
        anciennes = [
            {**parties.page_vierge(), "coupure": 0.4},
            {**parties.page_vierge(), "rognage": [0.04, 0.1, 0.94, 0.9]},
            {**parties.page_vierge(), "rognage": [0.1, 0.1, 0.9, 0.9], "coupure": 0.6},
        ]
        nouvelles = transposition.transposer_reglages(anciennes, PAGES)
        self.assertEqual(nouvelles[0]["coupure"], 0.4)
        self.assertEqual(nouvelles[1]["rognage"], [round(0.04 / 0.48, 4), 0.1, 1.0, 0.9])
        self.assertEqual(nouvelles[2]["rognage"], [0.0, 0.1, round((0.94 - 0.48) / 0.52, 4), 0.9])
        self.assertEqual((nouvelles[3]["rognage"], nouvelles[3]["coupure"]), ([0.1, 0.1, 0.9, 0.9], 0.6))
        self.assertEqual([p["decoupe"] for p in nouvelles], [p["decoupe"] for p in PAGES])
        # Un rognage qui ne montrait que la page de gauche ne réduit pas celle de droite à un filet.
        anciennes[1]["rognage"] = [0.02, 0.1, 0.5, 0.9]
        self.assertIsNone(transposition.transposer_reglages(anciennes, PAGES)[2]["rognage"])
        # Feuille que l'analyse avait mise à l'envers et qu'on a relue : la coupure se retourne avec elle.
        anciennes[1] = {**parties.page_vierge(), "rotation": 180, "coupure": 0.3}
        self.assertEqual(transposition.transposer_reglages(anciennes, PAGES)[1]["coupure"], 0.7)

    def test_trait_sur_la_bonne_page_a_la_meme_place(self):
        index, donnees = self.transposer("trait", 1, trait((0.12, 0.2), (0.24, 0.4)))
        self.assertEqual(index, 1)
        self.assertEqual(donnees["points"], [[0.25, 0.2, 1.0], [0.5, 0.4, 1.0]])
        self.assertAlmostEqual(donnees["epaisseur"], 0.003 / 0.48, places=6)  # même épaisseur sur le papier
        self.assertEqual((donnees["couleur"], donnees["opacite"]), ("#000000", 1.0))
        index, donnees = self.transposer("surligneur", 1, trait((0.74, 0.2), (0.74, 0.4)))
        self.assertEqual((index, donnees["points"][0]), (2, [0.5, 0.2, 1.0]))
        # Une feuille restée entière garde tout.
        entier = trait((0.1, 0.2), (0.9, 0.4))
        self.assertEqual(self.transposer("trait", 2, entier), (3, entier))

    def test_trait_a_cheval_sur_la_moitie_qui_en_contient_le_plus(self):
        """Peu de points à gauche mais presque toute la longueur : c'est la longueur qui compte."""
        index, donnees = self.transposer("trait", 1, trait((0.08, 0.5), (0.48, 0.5), (0.49, 0.5), (0.5, 0.5), (0.51, 0.5)))
        self.assertEqual(index, 1)
        self.assertEqual(donnees["points"], [[round(0.08 / 0.48, 5), 0.5, 1.0], [1.0, 0.5, 1.0]])
        index, donnees = self.transposer("trait", 1, trait((0.40, 0.2), (0.88, 0.2)))
        self.assertEqual(index, 2)
        self.assertEqual(donnees["points"], [[0.0, 0.2, 1.0], [round(0.4 / 0.52, 5), 0.2, 1.0]])
        for x, y, _pression in donnees["points"]:
            self.assertTrue(0 <= x <= 1 and 0 <= y <= 1)

    def test_point_seul(self):
        self.assertEqual(self.transposer("trait", 1, trait((0.24, 0.3)))[1]["points"], [[0.5, 0.3, 1.0]])

    def test_texte_et_symbole(self):
        index, donnees = self.transposer("texte", 1, {"x": 0.74, "y": 0.2, "texte": "rit.", "taille": 0.026, "couleur": "#000000"})
        self.assertEqual((index, donnees["x"], donnees["y"], donnees["taille"], donnees["texte"]), (2, 0.5, 0.2, 0.05, "rit."))
        index, donnees = self.transposer("symbole", 1, {"x": 0.24, "y": 0.9, "symbole": "ff", "taille": 0.024, "couleur": "#000000"})
        self.assertEqual((index, donnees["x"], donnees["taille"]), (1, 0.5, 0.05))

    def test_lien(self):
        lien = {"x": 0.46, "y": 0.8, "largeur": 0.052, "hauteur": 0.03, "cible_page": 1, "cible_y": 0.35, "libelle": "D.S."}
        index, donnees = self.transposer("lien", 1, lien)
        # Son milieu est à droite de la pliure ; il mène à la première page de la feuille visée, même hauteur.
        self.assertEqual((index, donnees["x"], donnees["largeur"], donnees["hauteur"]), (2, 0.0, 0.1, 0.03))
        self.assertEqual((donnees["cible_page"], donnees["cible_y"], donnees["libelle"]), (1, 0.35, "D.S."))
        self.assertEqual(self.transposer("lien", 1, {**lien, "cible_page": 2})[1]["cible_page"], 3)
        self.assertIsNone(self.transposer("lien", 1, {**lien, "cible_page": 9}))

    def test_sur_une_moitie_non_montree(self):
        """Rien ne la montre sur la version coupée : elle reste sur l'ancienne."""
        self.assertIsNone(self.transposer("trait", 0, trait((0.1, 0.2), (0.2, 0.2))))
        self.assertIsNone(self.transposer("trait", 0, trait((0.1, 0.2))))
        self.assertIsNone(self.transposer("symbole", 0, {"x": 0.2, "y": 0.2, "symbole": "ff", "taille": 0.04}))
        self.assertIsNone(self.transposer("trait", 8, trait((0.6, 0.2), (0.7, 0.2))))
        for abime in ({}, {"points": []}, {"points": [["a", 1]]}, None):
            self.assertIsNone(self.transposer("trait", 1, abime))

    def test_feuille_tournee(self):
        """Lue à 90° : la pliure est horizontale dans le repère de la page, les hauteurs changent d'échelle."""
        haut = page(0, [0.0, 0.0, 1.0, 0.5], rotation=90)
        bas = page(0, [0.0, 0.5, 1.0, 1.0], rotation=90)
        index, donnees = self.transposer("trait", 0, trait((0.3, 0.6), (0.3, 0.8)), pages=[bas, haut])
        self.assertEqual((index, donnees["points"]), (0, [[0.3, 0.2, 1.0], [0.3, 0.6, 1.0]]))
        self.assertEqual(donnees["epaisseur"], 0.003)


class VersionCoupeeTests(TestCase):
    """remplacer_partie et reprendre_annotations sur une version coupée."""

    def setUp(self):
        self.camille, self.sacha = creer_compte("camille"), creer_compte("sacha")
        self.oeuvre = creer_oeuvre("Marche")
        self.ancienne = creer_partie(
            self.oeuvre, "Hautbois", fichier=creer_fichier(nb_pages=3), ordre_lecture=[0, 1, 0],
            pages=[parties.page_vierge(), {**parties.page_vierge(), "coupure": 0.4}, parties.page_vierge()],
        )  # fmt: skip
        self.annoter(self.camille, 1, "trait", trait((0.12, 0.2), (0.24, 0.4)))
        self.annoter(self.camille, 1, "texte", {"x": 0.74, "y": 0.2, "texte": "rit.", "taille": 0.026, "couleur": "#000000"})
        self.annoter(self.sacha, 0, "trait", trait((0.6, 0.2), (0.7, 0.2)))
        self.annoter(self.sacha, 0, "trait", trait((0.1, 0.2), (0.2, 0.2)))  # sur la moitié blanche

    def annoter(self, compte, numero, genre, donnees, partie=None):
        annotation = Annotation(utilisateur=compte, partie=partie or self.ancienne, page=numero, type=genre, donnees=donnees)
        annotation.save()
        return annotation

    def couper(self):
        return parties.remplacer_partie(self.ancienne, creer_fichier(nb_pages=4), par=self.camille, via="web", pages=PAGES, coupee=True)

    def test_ordre_et_reglages_transposes(self):
        nouvelle = self.couper()
        self.assertEqual(nouvelle.ordre_lecture, [0, 1, 2, 0])
        self.assertEqual([p["coupure"] for p in nouvelle.pages], [None, 0.4, 0.4, None])
        self.assertEqual([p["decoupe"] for p in nouvelle.pages], [p["decoupe"] for p in PAGES])
        self.assertIn("coupées en deux : 3 feuilles, 4 pages", Historique.objects.get(action="remplacer").resume)

    def test_annotations_de_chaque_compte(self):
        nouvelle = self.couper()
        self.assertEqual(len(parties.annotations_a_reprendre(nouvelle, self.camille)), 2)
        self.assertEqual(len(parties.annotations_a_reprendre(nouvelle, self.sacha)), 1)
        self.assertEqual(parties.reprendre_annotations(nouvelle, par=self.camille, via="systeme"), {"reprises": 2, "hors_pages": 0})
        self.assertEqual(parties.reprendre_annotations(nouvelle, par=self.sacha, via="systeme"), {"reprises": 1, "hors_pages": 1})
        copies = {(a.utilisateur.username, a.page, a.type) for a in Annotation.objets_actifs.filter(partie=nouvelle)}
        self.assertEqual(copies, {("camille", 1, "trait"), ("camille", 2, "texte"), ("sacha", 0, "trait")})
        # Rien n'a bougé sur l'ancienne version.
        self.assertEqual(Annotation.objets_actifs.filter(partie=self.ancienne).count(), 4)
        # Relancée : rien en double, plus rien à proposer.
        for compte in (self.camille, self.sacha):
            self.assertEqual(parties.reprendre_annotations(nouvelle, par=compte), {"reprises": 0, "hors_pages": 0})
            self.assertEqual(parties.annotations_a_reprendre(nouvelle, compte), [])

    def test_une_copie_supprimee_ne_revient_pas_et_un_nouveau_trait_n_empeche_rien(self):
        nouvelle = self.couper()
        parties.reprendre_annotations(nouvelle, par=self.camille)
        copie = Annotation.objets_actifs.filter(partie=nouvelle, type="texte").get()
        copie.supprime = True
        copie.save()
        self.annoter(self.camille, 0, "trait", trait((0.5, 0.5), (0.6, 0.5)), partie=nouvelle)
        self.assertEqual(parties.annotations_a_reprendre(nouvelle, self.camille), [])
        # Une annotation arrivée après coup (tablette hors ligne) : elle seule est proposée, puis copiée.
        tardive = self.annoter(self.camille, 1, "symbole", {"x": 0.24, "y": 0.9, "symbole": "ff", "taille": 0.024})
        self.assertEqual(parties.annotations_a_reprendre(nouvelle, self.camille), [tardive])
        self.assertEqual(parties.reprendre_annotations(nouvelle, par=self.camille)["reprises"], 1)

    def test_une_autre_version_d_une_partie_coupee(self):
        """« decoupe » décrit un PDF : une copie de même longueur ne l'hérite pas, et ses pages se valent."""
        coupee = self.couper()
        self.annoter(self.camille, 3, "trait", trait((0.6, 0.2), (0.7, 0.2)), partie=coupee)
        suivante = parties.remplacer_partie(coupee, creer_fichier(nb_pages=4), par=self.camille, via="web")
        self.assertFalse(transposition.est_coupee(suivante.pages))
        self.assertEqual([p["coupure"] for p in suivante.pages], [None, 0.4, 0.4, None])
        parties.reprendre_annotations(suivante, par=self.camille)
        copie = Annotation.objets_actifs.get(partie=suivante)
        self.assertEqual((copie.page, copie.donnees["points"][0]), (3, [0.6, 0.2, 1.0]))

    # -- synchro ----------------------------------------------------------------------------------

    def envoyer(self, genre, identifiant, donnees, base=None, appareil=None):
        return echanges.appliquer_changements(
            [{"type": genre, "uuid": str(identifiant), "id_changement": str(uuid.uuid4()), "supprime": False,
              "base_revision": base, "modifie_le": "2026-12-21T10:00:00Z", "donnees": donnees}],
            utilisateur=self.camille, appareil=appareil, via="tablette" if appareil else "web", horloge_envoi="2026-12-21T10:00:00Z",
        )["resultats"][0]  # fmt: skip

    def test_un_appareil_n_efface_pas_decoupe(self):
        """Une ancienne appli règle une page sans connaître « decoupe » : la clé du serveur reste."""
        nouvelle = self.couper()
        resultat = self.envoyer("partie", nouvelle.uuid, {"pages": {"1": {"rognage": [0.1, 0.1, 0.9, 0.9]}}}, base=nouvelle.revision)
        self.assertEqual(resultat["statut"], "applique", resultat)
        nouvelle.refresh_from_db()
        self.assertEqual(nouvelle.pages[1]["rognage"], [0.1, 0.1, 0.9, 0.9])
        self.assertEqual([p["decoupe"] for p in nouvelle.pages], [p["decoupe"] for p in PAGES])
        # Et la clé part vers les tablettes telle quelle.
        self.assertEqual(echanges._donnees_partie(nouvelle)["pages"][2]["decoupe"], {"page": 1, "boite": DROITE})
        # Personne d'autre que le serveur ne la change.
        refus = self.envoyer("partie", nouvelle.uuid, {"pages": {"1": {"decoupe": None}}}, base=nouvelle.revision)
        self.assertEqual(refus["statut"], "refuse")

    def test_une_annotation_tardive_d_une_tablette_est_recopiee_par_le_worker(self):
        from synchro.models import Appareil

        nouvelle = self.couper()
        appareil = Appareil.objects.create(utilisateur=self.camille, nom="Tablette", jeton_empreinte="x" * 64)
        donnees = {
            "utilisateur": str(self.camille.profil.uuid), "partie": str(self.ancienne.uuid), "page": 1, "type": "trait",
            "donnees": trait((0.6, 0.6), (0.7, 0.6)), "cree_le_client": "2026-12-20T10:00:00Z",
        }  # fmt: skip
        for _ in range(2):
            self.assertEqual(self.envoyer("annotation", uuid.uuid4(), donnees, appareil=appareil)["statut"], "applique")
        tache = Tache.objects.get(type="couper_pages_doubles")  # une seule en attente
        self.assertEqual(tache.parametres["parties"], [str(self.ancienne.uuid)])
        # Sur la version actuelle, rien à recopier.
        Tache.objects.all().delete()
        self.envoyer("annotation", uuid.uuid4(), {**donnees, "partie": str(nouvelle.uuid)}, appareil=appareil)
        self.assertFalse(Tache.objects.exists())
        self.assertEqual(Partie.objets_actifs.count(), 2)

    # -- corrections d'une tablette restée hors ligne, après la découpe ---------------------------

    def corriger(self, annotation, donnees=None, *, supprime=False, page=None, tablette=True):
        """La tablette, qui n'a pas encore la version coupée, envoie une correction faite sur la feuille."""
        from synchro.models import Appareil

        appareil, _cree = Appareil.objects.get_or_create(utilisateur=self.camille, nom="Tablette", jeton_empreinte="x" * 64)
        annotation.refresh_from_db()
        contenu = {**({"donnees": donnees} if donnees else {}), **({"page": page} if page is not None else {})}
        resultat = echanges.appliquer_changements(
            [{"type": "annotation", "uuid": str(annotation.uuid), "id_changement": str(uuid.uuid4()), "supprime": supprime,
              "base_revision": annotation.revision, "donnees": contenu}],
            utilisateur=self.camille, appareil=appareil if tablette else None, via="tablette" if tablette else "web", horloge_envoi=None,
        )["resultats"][0]  # fmt: skip
        self.assertEqual(resultat["statut"], "applique", resultat)

    def coupee_et_copiee(self, genre="trait"):
        """(annotation de Camille sur la feuille, sa copie sur la version coupée, version coupée)."""
        nouvelle = self.couper()
        parties.reprendre_annotations(nouvelle, par=self.camille, via="systeme")
        annotation = Annotation.objects.get(partie=self.ancienne, utilisateur=self.camille, type=genre)
        return annotation, Annotation.objects.get(uuid=uuid_annotation_coupee(nouvelle.uuid, annotation.uuid)), nouvelle

    def test_une_correction_tardive_suit_sur_les_pages_coupees(self):
        annotation, copie, _nouvelle = self.coupee_et_copiee()
        revision = copie.revision
        self.corriger(annotation, trait((0.12, 0.6), (0.24, 0.8)))
        copie.refresh_from_db()
        self.assertEqual((copie.page, copie.donnees["points"][0][1], copie.supprime), (1, 0.6, False))
        self.assertGreater(copie.revision, revision)  # elle part vers les tablettes
        # Déplacée sur l'autre moitié : l'autre page.
        self.corriger(annotation, trait((0.6, 0.6), (0.7, 0.6)))
        copie.refresh_from_db()
        self.assertEqual(copie.page, 2)
        self.assertIn("1 reportée sur les pages coupées en deux", Historique.objects.filter(action="synchro").latest("id").resume)
        self.assertFalse(Tache.objects.exists())

    def test_remise_en_premier_la_version_coupee_garde_ses_feuilles_juste_avant_elle(self):
        """Feuilles → coupée → autre version ; on remet la coupée : autre version → feuilles → coupée."""
        annotation, copie, coupee = self.coupee_et_copiee()
        autre = parties.remplacer_partie(coupee, creer_fichier(nb_pages=4), par=self.camille, via="web")
        parties.remettre_en_premier(coupee, par=self.camille, via="web")
        for partie in (self.ancienne, coupee, autre):
            partie.refresh_from_db()
        self.assertEqual((autre.remplacee_par, self.ancienne.remplacee_par, coupee.remplacee_par), (self.ancienne, coupee, None))
        self.assertEqual(pages_doubles.feuille_entiere_de(coupee), self.ancienne)
        # Ce qu'une tablette hors ligne corrige sur la feuille arrive toujours sur les pages coupées.
        self.corriger(annotation, trait((0.12, 0.6), (0.24, 0.8)))
        copie.refresh_from_db()
        self.assertEqual(copie.donnees["points"][0][1], 0.6)

    def test_une_version_coupee_plus_ancienne_que_ses_feuilles_n_en_est_pas_la_decoupe(self):
        """Coupée dès l'import, remplacée par une copie entière des mêmes feuilles : on va de l'une à l'autre."""
        coupee = creer_partie(self.oeuvre, "Basson", fichier=creer_fichier(nb_pages=4), pages=copy.deepcopy(PAGES))
        entiere = parties.remplacer_partie(coupee, creer_fichier(nb_pages=3), par=self.camille, via="web")
        annotation = self.annoter(self.camille, 1, "trait", trait((0.12, 0.2), (0.24, 0.4)), partie=entiere)
        parties.remettre_en_premier(coupee, par=self.camille, via="web")
        coupee.refresh_from_db()
        self.assertIsNone(pages_doubles.feuille_entiere_de(coupee), "Revenir mettrait la version coupée à la corbeille.")
        # Rien n'est recopié d'office, mais chacun peut reprendre ses annotations, sur la bonne moitié.
        self.corriger(annotation, trait((0.12, 0.6), (0.24, 0.8)))
        self.assertFalse(Tache.objects.filter(type="couper_pages_doubles").exists())
        self.assertEqual(parties.annotations_a_reprendre(coupee, self.camille), [annotation])
        self.assertEqual(parties.reprendre_annotations(coupee, par=self.camille)["reprises"], 1)
        self.assertEqual(Annotation.objets_actifs.get(partie=coupee).page, 1)
        parties.remettre_en_premier(entiere, par=self.camille, via="web")
        entiere.refresh_from_db()
        self.assertIsNone(entiere.remplacee_par)

    def test_une_annotation_effacee_apres_coup_l_est_sur_les_pages_coupees(self):
        annotation, copie, nouvelle = self.coupee_et_copiee("texte")
        self.corriger(annotation, supprime=True)
        copie.refresh_from_db()
        self.assertTrue(copie.supprime and copie.suppression_directe)
        self.assertEqual(parties.annotations_a_reprendre(nouvelle, self.camille), [])
        # Rendue (« Annuler ») : la copie revient aussi.
        self.corriger(annotation, {**annotation.donnees, "texte": "a tempo"})
        copie.refresh_from_db()
        self.assertEqual((copie.supprime, copie.donnees["texte"]), (False, "a tempo"))

    def test_une_copie_retouchee_reste_comme_elle_est_et_c_est_trace(self):
        annotation, copie, _nouvelle = self.coupee_et_copiee()
        self.envoyer("annotation", copie.uuid, {"donnees": trait((0.5, 0.5), (0.6, 0.5))}, base=copie.revision)
        self.corriger(annotation, trait((0.12, 0.6), (0.24, 0.8)))
        self.corriger(annotation, supprime=True)
        copie.refresh_from_db()
        self.assertEqual((copie.supprime, copie.donnees["points"][0]), (False, [0.5, 0.5, 1.0]))
        conflits = Historique.objects.filter(action="conflit", objet_uuid=copie.uuid).order_by("id")
        self.assertEqual([c.details["recu"]["supprime"] for c in conflits], [False, True])
        self.assertIn("changée à deux endroits : celle des pages coupées en deux a été gardée", conflits[0].resume)
        self.assertIn("celle de « Tablette »", conflits[0].resume)

    def test_une_copie_effacee_par_quelqu_un_ne_revient_pas(self):
        annotation, copie, _nouvelle = self.coupee_et_copiee()
        echanges.appliquer_changements(
            [{"type": "annotation", "uuid": str(copie.uuid), "id_changement": str(uuid.uuid4()), "supprime": True, "base_revision": copie.revision}],
            utilisateur=self.camille, appareil=None, via="web", horloge_envoi=None,
        )  # fmt: skip
        self.corriger(annotation, trait((0.12, 0.6), (0.24, 0.8)))
        copie.refresh_from_db()
        self.assertTrue(copie.supprime)
        self.assertEqual(Historique.objects.filter(action="conflit", objet_uuid=copie.uuid).count(), 1)
        self.corriger(annotation, supprime=True)  # effacée des deux côtés : d'accord
        self.assertEqual(Historique.objects.filter(action="conflit", objet_uuid=copie.uuid).count(), 1)

    def test_une_correction_faite_expres_sur_l_ancienne_version(self):
        """Sur le site, on ouvre une ancienne version exprès : la version actuelle ne bouge pas."""
        annotation, copie, _nouvelle = self.coupee_et_copiee()
        self.corriger(annotation, supprime=True, tablette=False)
        copie.refresh_from_db()
        self.assertFalse(copie.supprime)

    def test_ancienne_version_a_la_corbeille(self):
        """Ses annotations y sont avec elle : cela n'efface pas leurs copies."""
        annotation, copie, _nouvelle = self.coupee_et_copiee()
        corbeille.mettre_a_la_corbeille(self.ancienne, par=self.camille, via="web")
        self.corriger(annotation, trait((0.12, 0.6), (0.24, 0.8)))
        copie.refresh_from_db()
        self.assertEqual((copie.supprime, copie.donnees["points"][0][1]), (False, 0.6))
