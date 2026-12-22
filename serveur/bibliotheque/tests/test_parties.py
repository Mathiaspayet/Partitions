"""
Nouvelle version d'une partie (architecture §4.1, §9) : parties.remplacer_partie, puis reprise de
ses annotations de l'ancienne version (parties.reprendre_annotations, CDC B2) et correction de
sa fiche (parties.modifier_partie).
"""
import uuid

from django.test import TestCase

from bibliotheque import corbeille, parties
from bibliotheque.models import Annotation, ChoixPartie, Historique, Partie

from .outils import creer_compte, creer_ensemble, creer_fichier, creer_oeuvre, creer_partie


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
