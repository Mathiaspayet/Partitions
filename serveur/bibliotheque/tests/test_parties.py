"""
Nouvelle version d'une partie (architecture §4.1, §9) : parties.remplacer_partie, puis reprise de
ses annotations de l'ancienne version (parties.reprendre_annotations, CDC B2) et correction de
sa fiche (parties.modifier_partie).
"""
import uuid
from unittest import mock

from django.test import TestCase

from bibliotheque import corbeille, droits, parties
from bibliotheque.models import Annotation, ChoixPartie, Fichier, Historique, Partie, Tache

from .outils import creer_compte, creer_ensemble, creer_fichier, creer_oeuvre, creer_partie, instrument


class RemplacerPartieTests(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.oeuvre = creer_oeuvre("Africa")
        self.ancienne = creer_partie(
            self.oeuvre,
            "Trompette",
            fichier=creer_fichier(nb_pages=2),
            transposition="sib",
            pupitre="2",
            libelle="Trompette 2 (solo)",
            rognage_independant=True,
            pages=[{**parties.page_vierge(), "rotation": 90}, {**parties.page_vierge(), "coupure": 0.5}],
            ordre_lecture=[0, 1, 0, 1],
        )
        self.annotation = Annotation(utilisateur=self.camille, partie=self.ancienne, page=0, type="trait", donnees={})
        self.annotation.save()

    def remplacer(self, nb_pages=2, **options):
        return parties.remplacer_partie(self.ancienne, creer_fichier(nb_pages=nb_pages), par=self.camille, via="web", **options)

    def test_meme_nombre_de_pages(self):
        nouvelle = self.remplacer()
        self.ancienne.refresh_from_db()
        self.assertEqual(self.ancienne.remplacee_par, nouvelle)
        self.assertFalse(self.ancienne.supprime)
        for champ in ("oeuvre_id", "instrument_id", "transposition", "pupitre", "libelle", "rognage_independant"):
            self.assertEqual(getattr(nouvelle, champ), getattr(self.ancienne, champ), champ)
        self.assertEqual(nouvelle.pages, self.ancienne.pages)
        self.assertEqual(nouvelle.ordre_lecture, [0, 1, 0, 1])
        self.assertNotEqual(nouvelle.fichier_id, self.ancienne.fichier_id)
        # Les annotations restent sur l'ancienne version, intactes.
        self.annotation.refresh_from_db()
        self.assertEqual(self.annotation.partie, self.ancienne)
        ligne = Historique.objects.get(action="remplacer")
        self.assertEqual(ligne.objet_uuid, nouvelle.uuid)
        self.assertTrue(ligne.details["pages_recopiees"])

    def test_autre_nombre_de_pages(self):
        nouvelle = self.remplacer(nb_pages=3)
        self.assertEqual(nouvelle.pages, [parties.page_vierge()] * 3)
        self.assertIsNone(nouvelle.ordre_lecture)

    def test_sans_analyse_les_mesures_de_l_ancien_pdf_ne_passent_pas(self):
        """rognage_auto et coupure_auto décrivent un PDF : ceux de l'ancien ne disent rien du nouveau (§4.1)."""
        self.ancienne.pages = [{**page, "rognage_auto": [0.1, 0.1, 0.9, 0.9], "coupure_auto": 0.6} for page in self.ancienne.pages]
        self.ancienne.save()
        self.assertEqual(
            self.remplacer().pages, [{**parties.page_vierge(), "rotation": 90}, {**parties.page_vierge(), "coupure": 0.5}]
        )

    def test_uuid_et_pages_fournis(self):
        identifiant = uuid.uuid4()
        pages = [{**parties.page_vierge(), "rognage_auto": [0.1, 0.1, 0.9, 0.9]}] * 2
        nouvelle = self.remplacer(uuid=identifiant, pages=pages)
        self.assertEqual(nouvelle.uuid, identifiant)
        self.assertEqual(nouvelle.pages, pages)

    def test_les_choix_suivent_la_nouvelle_version(self):
        choix = ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=creer_ensemble(), partie=self.ancienne)
        choix.save()
        revision = choix.revision
        nouvelle = self.remplacer()
        choix.refresh_from_db()
        self.assertEqual(choix.partie, nouvelle)
        self.assertGreater(choix.revision, revision)

    def test_refus(self):
        nouvelle = self.remplacer()
        with self.assertRaises(parties.RemplacementImpossible):
            self.remplacer()  # l'ancienne est déjà remplacée
        with self.assertRaises(parties.RemplacementImpossible):
            parties.remplacer_partie(nouvelle, nouvelle.fichier, par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(nouvelle, par=self.camille, via="web")
        with self.assertRaises(parties.RemplacementImpossible):
            parties.remplacer_partie(nouvelle, creer_fichier(), par=self.camille, via="web")
        self.assertEqual(Partie.objects.filter(oeuvre=self.oeuvre).count(), 2)


TRAIT = {"points": [[0.1, 0.2, 1.0], [0.3, 0.2, 0.8]], "couleur": "#C62828", "epaisseur": 0.003, "opacite": 1.0}


class RemettreEnPremierTests(TestCase):
    """Une ancienne version redevient l'actuelle ; rien n'est effacé, et l'on peut revenir en arrière."""

    def setUp(self):
        self.camille = creer_compte("camille")
        self.oeuvre = creer_oeuvre("Africa")
        self.a = creer_partie(self.oeuvre, "Trompette", fichier=creer_fichier(nb_pages=2), cree_par=self.camille)
        self.b = self.remplacer(self.a)

    def remplacer(self, partie):
        return parties.remplacer_partie(partie, creer_fichier(nb_pages=2), par=self.camille, via="web")

    def remettre(self, partie, par=None):
        return parties.remettre_en_premier(partie, par=par or self.camille, via="web")

    def file(self):
        """Les versions de la plus ancienne à l'actuelle, en suivant remplacee_par ; échoue s'il y en a deux en premier."""
        suivante = {p.pk: p.remplacee_par_id for p in Partie.objects.filter(oeuvre=self.oeuvre)}
        (actuelle,) = [pk for pk, apres in suivante.items() if apres is None]
        ordre = [actuelle]
        while avant := [pk for pk, apres in suivante.items() if apres == ordre[0]]:
            (seule,) = avant  # deux versions remplacées par la même : une des deux disparaîtrait de la fiche
            ordre.insert(0, seule)
        self.assertEqual(len(ordre), len(suivante), "Toutes les versions restent dans la file.")
        return ordre

    def test_l_ancienne_redevient_l_actuelle_puis_retour(self):
        trait = Annotation(utilisateur=self.camille, partie=self.a, page=0, type="trait", donnees={})
        trait.save()
        recent = Annotation(utilisateur=self.camille, partie=self.b, page=1, type="trait", donnees={})
        recent.save()
        choix = ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, partie=self.b)
        choix.save()
        revisions = {p.pk: p.revision for p in (self.a, self.b)}

        self.assertEqual(self.remettre(self.a), self.a)
        self.assertEqual(self.file(), [self.b.pk, self.a.pk])
        for objet in (choix, trait, recent, self.a, self.b):
            objet.refresh_from_db()
        self.assertEqual(choix.partie, self.a)
        self.assertEqual((trait.partie, recent.partie), (self.a, self.b), "Chaque version garde ses annotations.")
        self.assertFalse(self.b.supprime)
        for partie in (self.a, self.b):  # les tablettes l'apprennent
            self.assertGreater(partie.revision, revisions[partie.pk])
        self.assertGreater(self.b.revision, self.a.revision, "Jamais de boucle, même reçu en deux fois.")
        ligne = Historique.objects.filter(action="remplacer").latest("id")
        self.assertEqual((ligne.objet_uuid, ligne.details["avant"]), (self.a.uuid, str(self.b.uuid)))
        self.assertIn("remise en premier", ligne.resume)
        self.assertTrue(Tache.objects.filter(type="renommer_fichiers").exists(), "Les noms des fichiers suivent.")

        self.remettre(self.b)
        self.assertEqual(self.file(), [self.a.pk, self.b.pk])

    def test_les_corrections_faites_depuis_restent(self):
        """Le nom, l'instrument et la place disent quelle partie c'est ; l'ordre de lecture appartient au PDF."""
        self.a.refresh_from_db()
        self.a.ordre_lecture = [0, 1, 0]
        self.a.save()
        parties.modifier_partie(
            self.b, {"libelle": "Bugle solo", "instrument": instrument("Bugle"), "ordre": 30, "ordre_lecture": [1]},
            par=self.camille, via="web",
        )  # fmt: skip
        remise = Partie.objects.get(pk=self.remettre(self.a).pk)
        self.assertEqual((remise.libelle, remise.instrument.nom, remise.ordre), ("Bugle solo", "Bugle", 30))
        self.assertEqual(remise.ordre_lecture, [0, 1, 0])

    def test_trois_versions_gardent_une_seule_file(self):
        c = self.remplacer(self.b)
        self.remettre(self.b)  # celle du milieu
        self.assertEqual(self.file(), [self.a.pk, c.pk, self.b.pk])
        self.remettre(self.a)  # la première
        self.assertEqual(self.file(), [c.pk, self.b.pk, self.a.pk])

    def test_refus(self):
        with self.assertRaisesMessage(parties.RemplacementImpossible, "déjà en premier"):
            self.remettre(self.b)
        # La partition d'un autre : comme pour « Remplacer le PDF ».
        with self.assertRaises(droits.ActionInterdite):
            self.remettre(self.a, par=creer_compte("sacha", administrateur=False))
        # Son PDF a disparu du NAS : plus personne ne pourrait lire la partie.
        for etat in (Fichier.Etat.MANQUANT, Fichier.Etat.OK):
            self.a.fichier.etat = etat
            self.a.fichier.save()
            if etat == Fichier.Etat.MANQUANT:
                with self.assertRaisesMessage(parties.RemplacementImpossible, "plus lisible sur le NAS (manquant)"):
                    self.remettre(self.a)
        corbeille.mettre_a_la_corbeille(self.a, par=self.camille, via="web")
        with self.assertRaisesMessage(parties.RemplacementImpossible, "corbeille"):
            self.remettre(self.a)
        self.assertEqual(self.file(), [self.a.pk, self.b.pk])

    def test_les_feuilles_entieres_ont_deja_leur_bouton(self):
        moities = [{**parties.page_vierge(), "decoupe": {"page": 0, "boite": [x, 0, x + 0.5, 1]}} for x in (0, 0.5)]
        with mock.patch.object(parties, "coupee_depuis", return_value=True):
            with self.assertRaisesMessage(parties.RemplacementImpossible, "Revenir aux feuilles entières"):
                self.remettre(self.a)
        # Pages coupées puis feuilles entières : les annotations n'iraient pas au bon endroit, rien n'est proposé.
        self.b.pages = moities
        self.b.save()
        Annotation(utilisateur=self.camille, partie=self.b, page=1, type="trait", donnees={}).save()
        c = parties.remplacer_partie(self.b, creer_fichier(nb_pages=1), par=self.camille, via="web")
        self.assertEqual(parties.annotations_a_reprendre(c, self.camille), [])
        self.assertEqual(parties.reprendre_annotations(c, par=self.camille)["reprises"], 0)


class ReprendreAnnotationsTests(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha")
        self.oeuvre = creer_oeuvre("Africa")
        self.ancienne = creer_partie(self.oeuvre, "Trompette", fichier=creer_fichier(nb_pages=3))
        for page in (0, 1, 2):
            Annotation(utilisateur=self.camille, partie=self.ancienne, page=page, type="trait", donnees=TRAIT).save()
        Annotation(utilisateur=self.sacha, partie=self.ancienne, page=0, type="trait", donnees=TRAIT).save()
        effacee = Annotation(utilisateur=self.camille, partie=self.ancienne, page=0, type="trait", donnees=TRAIT)
        effacee.save()
        effacee.supprime = True
        effacee.save()

    def test_reprise_de_mes_annotations_seulement(self):
        nouvelle = parties.remplacer_partie(self.ancienne, creer_fichier(nb_pages=2), par=self.camille, via="web")
        # Proposées : seulement celles dont la page existe encore (pages 1 et 2 sur 3).
        self.assertEqual([a.page for a in parties.annotations_a_reprendre(nouvelle, self.camille)], [0, 1])
        bilan = parties.reprendre_annotations(nouvelle, par=self.camille, via="web")
        # La page 3 n'existe plus dans le nouveau PDF : son annotation reste sur l'ancienne version.
        self.assertEqual(bilan, {"reprises": 2, "hors_pages": 1})
        copies = Annotation.objets_actifs.filter(partie=nouvelle).order_by("page")
        self.assertEqual([(a.utilisateur, a.page, a.donnees) for a in copies], [(self.camille, 0, TRAIT), (self.camille, 1, TRAIT)])
        anciennes = set(Annotation.objects.filter(partie=self.ancienne).values_list("uuid", flat=True))
        self.assertFalse(anciennes & {a.uuid for a in copies}, "nouveaux uuid")
        self.assertTrue(all(a.revision > 0 for a in copies), "chaque copie reçoit sa révision")
        self.assertEqual(Annotation.objets_actifs.filter(partie=self.ancienne).count(), 4, "l'ancienne garde tout")
        trace = Historique.objects.filter(objet_uuid=nouvelle.uuid, action="modifier").get()
        self.assertIn("2 annotations reprises", trace.resume)
        self.assertIn("1 sur des pages absentes", trace.resume)
        # Une fois reprises (ou dès qu'on a annoté la nouvelle), plus rien à proposer : jamais de doublon.
        self.assertEqual(parties.annotations_a_reprendre(nouvelle, self.camille), [])
        self.assertEqual(parties.reprendre_annotations(nouvelle, par=self.camille), {"reprises": 0, "hors_pages": 0})
        self.assertEqual(Annotation.objets_actifs.filter(partie=nouvelle).count(), 2)
        # L'autre compte reprend les siennes de son côté.
        self.assertEqual(parties.reprendre_annotations(nouvelle, par=self.sacha)["reprises"], 1)

    def test_un_trait_ecrit_apres_la_proposition_n_empeche_pas_la_reprise(self):
        # Même règle que la tablette (§4.1) : la fiche propose la reprise, Camille note une respiration
        # depuis sa tablette, puis clique. Son trait reste, et ses anciennes annotations arrivent.
        nouvelle = parties.remplacer_partie(self.ancienne, creer_fichier(nb_pages=3), par=self.camille, via="web")
        self.assertEqual(len(parties.annotations_a_reprendre(nouvelle, self.camille)), 3)
        respiration = {**TRAIT, "points": [[0.5, 0.5, 1.0], [0.6, 0.5, 1.0]]}
        Annotation(utilisateur=self.camille, partie=nouvelle, page=0, type="trait", donnees=respiration).save()
        self.assertEqual(parties.annotations_a_reprendre(nouvelle, self.camille), [], "plus rien n'est proposé")
        self.assertEqual(parties.reprendre_annotations(nouvelle, par=self.camille), {"reprises": 3, "hors_pages": 0})
        miennes = Annotation.objets_actifs.filter(partie=nouvelle, utilisateur=self.camille)
        self.assertEqual(miennes.count(), 4)
        self.assertTrue(any(a.donnees == respiration for a in miennes), "le trait écrit entre-temps reste")
        # Un second clic (page restée ouverte) : les copies sont là, rien n'est doublé.
        self.assertEqual(parties.reprendre_annotations(nouvelle, par=self.camille), {"reprises": 0, "hors_pages": 0})
        self.assertEqual(miennes.count(), 4)

    def test_une_seule_copie_deja_arrivee_suffit_a_refuser(self):
        # La reprise faite sur la tablette arrive entre l'affichage de la fiche et le clic.
        nouvelle = parties.remplacer_partie(self.ancienne, creer_fichier(nb_pages=3), par=self.camille, via="web")
        Annotation(utilisateur=self.camille, partie=nouvelle, page=1, type="trait", donnees=TRAIT).save()
        self.assertEqual(parties.reprendre_annotations(nouvelle, par=self.camille), {"reprises": 0, "hors_pages": 0})
        self.assertEqual(Annotation.objets_actifs.filter(partie=nouvelle).count(), 1)

    def test_sans_version_precedente(self):
        self.assertIsNone(parties.version_precedente(self.ancienne))
        self.assertEqual(parties.annotations_a_reprendre(self.ancienne, self.camille), [])
        self.assertEqual(parties.reprendre_annotations(self.ancienne, par=self.camille), {"reprises": 0, "hors_pages": 0})

    def test_rien_a_proposer_si_toutes_sur_des_pages_absentes(self):
        # Ancienne version de 3 pages annotée en pages 2 et 3 seulement ; la nouvelle n'a qu'une page :
        # aucun bouton à proposer, et rien n'est copié si on insiste.
        ancienne = creer_partie(self.oeuvre, "Cor", fichier=creer_fichier(nb_pages=3))
        for page in (1, 2):
            Annotation(utilisateur=self.camille, partie=ancienne, page=page, type="trait", donnees=TRAIT).save()
        nouvelle = parties.remplacer_partie(ancienne, creer_fichier(nb_pages=1), par=self.camille, via="web")
        self.assertEqual(parties.annotations_a_reprendre(nouvelle, self.camille), [])
        self.assertEqual(parties.reprendre_annotations(nouvelle, par=self.camille), {"reprises": 0, "hors_pages": 2})
        self.assertFalse(Annotation.objets_actifs.filter(partie=nouvelle).exists())


class ModifierPartieTests(TestCase):
    """
    parties.modifier_partie : la fiche d'une partie corrigée depuis le web ou par Claude. Avec « base »
    (les valeurs affichées au chargement de la page), seuls les champs changés par la personne
    s'écrivent : l'ordre de lecture enregistré entre-temps par une tablette n'est pas effacé, et les
    réglages de pages ne sont jamais réécrits (enregistrement des seuls champs changés).
    """

    def setUp(self):
        self.dominique = creer_compte("dominique")
        self.oeuvre = creer_oeuvre("Marche")
        self.partie = creer_partie(self.oeuvre, "Trompette", fichier=creer_fichier(nb_pages=4), notes="")
        self.affiche = {"notes": "", "pupitre": "", "ordre_lecture": None}

    def test_l_ordre_de_lecture_d_une_tablette_reste(self):
        partie = Partie.objects.get(pk=self.partie.pk)
        partie.ordre_lecture = [0, 1, 2, 1, 2, 3]  # la tablette enregistre une reprise
        partie.save()
        changes = parties.modifier_partie(
            self.partie, {**self.affiche, "notes": "Reprise au signe"}, par=self.dominique, via="web", base=self.affiche
        )
        self.assertEqual(changes, ["notes"])
        self.partie.refresh_from_db()
        self.assertEqual(self.partie.ordre_lecture, [0, 1, 2, 1, 2, 3])
        self.assertEqual(self.partie.notes, "Reprise au signe")

    def test_les_pages_ne_sont_pas_reecrites(self):
        """Une partie lue avant un réglage de tablette ne remet pas les anciennes pages."""
        ancienne_vue = Partie.objects.get(pk=self.partie.pk)
        partie = Partie.objects.get(pk=self.partie.pk)
        partie.pages = [{**parties.page_vierge(), "rotation": 90}] + [parties.page_vierge() for _ in range(3)]
        partie.save()
        parties.modifier_partie(ancienne_vue, {"notes": "Solo"}, par=self.dominique, via="claude")
        self.partie.refresh_from_db()
        self.assertEqual(self.partie.pages[0]["rotation"], 90)
        self.assertEqual(self.partie.notes, "Solo")

    def test_tourner_des_pages(self):
        """« rotation » : l'angle final de quelques pages ; ce qu'une tablette vient de régler sur elles reste."""
        partie = Partie.objects.get(pk=self.partie.pk)
        partie.pages = [{**parties.page_vierge(), "rognage": [0.1, 0.1, 0.9, 0.9], "coupure": 0.4}, {**parties.page_vierge(), "rotation": 90}]
        partie.save()
        changes = parties.modifier_partie(self.partie, {"rotation": {0: 90, 1: 90, 3: 180}}, par=self.dominique, via="claude")
        self.assertEqual(changes, ["rotation"])
        self.partie.refresh_from_db()
        vierge = parties.page_vierge()
        self.assertEqual(
            self.partie.pages,
            [{**vierge, "rognage": [0.1, 0.1, 0.9, 0.9], "coupure": 0.4, "rotation": 90}, {**vierge, "rotation": 90}, vierge,
             {**vierge, "rotation": 180}],
        )  # fmt: skip
        self.assertGreater(self.partie.revision, partie.revision)
        ligne = Historique.objects.get(action="modifier", objet_uuid=self.partie.uuid)
        self.assertEqual(ligne.details, {"avant": {"rotation": {"0": 0, "3": 0}}, "apres": {"rotation": {"0": 90, "3": 180}}})
        self.assertIn("(rotation : page 1 à 90°, page 4 à 180°)", ligne.resume)
        self.assertEqual(parties.modifier_partie(self.partie, {"rotation": {0: 90}}, par=self.dominique, via="claude"), [])

    def test_tourner_une_page_impossible(self):
        for rotations in ({4: 90}, {-1: 90}, {0: 45}, {0: None}):
            with self.subTest(rotations=rotations), self.assertRaises(parties.ModificationImpossible):
                parties.modifier_partie(self.partie, {"rotation": rotations, "notes": "x"}, par=self.dominique, via="claude")
        self.partie.refresh_from_db()
        self.assertEqual((self.partie.pages, self.partie.notes), ([], ""))

    def test_le_meme_champ_change_des_deux_cotes(self):
        partie = Partie.objects.get(pk=self.partie.pk)
        partie.ordre_lecture = [0, 1, 0, 1]
        partie.save()
        parties.modifier_partie(
            self.partie, {**self.affiche, "ordre_lecture": [0, 1, 2, 3, 3]}, par=self.dominique, via="web", base=self.affiche
        )
        self.partie.refresh_from_db()
        self.assertEqual(self.partie.ordre_lecture, [0, 1, 2, 3, 3])
        conflit = Historique.objects.get(action="conflit", objet_uuid=self.partie.uuid)
        self.assertEqual(conflit.details["serveur"], {"ordre_lecture": [0, 1, 0, 1]})

    def test_refus(self):
        with self.assertRaises(parties.ModificationImpossible):
            parties.modifier_partie(self.partie, {"fichier": creer_fichier()}, par=self.dominique, via="web")
        corbeille.mettre_a_la_corbeille(self.partie, par=self.dominique, via="web")
        with self.assertRaises(parties.ModificationImpossible):
            parties.modifier_partie(self.partie, {"notes": "x"}, par=self.dominique, via="web")
