"""
Les indications jointes à un fichier envoyé par Claude (titre, instrument... lus dans un nom de dossier ou
de fichier) : elles complètent ce que la page ne dit pas, ne remplacent jamais ce qu'elle dit, et
n'autorisent aucune validation sans vérification.

Sauf avec « verifie » (Claude a regardé la page) : ce qui est indiqué l'emporte alors, « une_partie » empêche
le découpage, et « libelle » nomme la partie. La personne vérifie toujours.
"""
import copy
import json

from django.test import TestCase
from django.urls import reverse

from bibliotheque.models import Ensemble, Instrument, Oeuvre, Partie
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie

from connecteur import apercu, lectures
from importation import decoupage, indications, services
from importation.models import Import

from .test_services_outils import (
    ImportsDEssai,
    analyse_ecrite,
    oeuvre_proposee,
    pdf_partie,
    proposition,
    reconnaissance_simulee,
    segment_propose,
)


def etiquette(nom="Saxophone alto", confiance=0.95, **valeurs):
    return {"nom": nom, "transposition": "mib", "cle": "sol", "pupitre": "1", "confiance": confiance, **valeurs}


def segment_vide(debut, fin, **valeurs):
    return segment_propose(debut, fin, **{"instrument": None, "transposition": "", "cle": "", "pupitre": "", "confiance": 0.0, **valeurs})


def oeuvre_du_fichier(titre="AFRICA SAX ALTO 1", **valeurs):
    """L'œuvre proposée quand aucune page n'a donné de titre : le nom du fichier."""
    return oeuvre_proposee(titre=titre, compositeur="", confiance={"titre": 0.4, "compositeur": 0.0}, **valeurs)


def ecarts_et_propose(imp):
    """Chaque écart gardé, avec ce que la proposition contient maintenant (« lu », « indique » ou « autre »)."""
    montres = (indications.pour_affichage(imp) or {"ecarts": []})["ecarts"]
    return [(ecart, montre["propose"]) for ecart, montre in zip(imp.indications["ecarts"], montres, strict=True)]


class VerifierTests(TestCase):
    def test_valeurs_propres(self):
        propres = indications.verifier(
            {"titre": "  Africa ", "compositeur": "TOTO", "instrument": "sax. alto", "pupitre": "1/2", "transposition": "mib", "type": "partie"}
        )
        self.assertEqual(
            propres,
            {"titre": "Africa", "compositeur": "TOTO", "instrument": "Saxophone alto", "pupitre": "1 & 2", "transposition": "mib", "type": "partie"},
        )
        self.assertEqual(indications.verifier(None), {})
        self.assertEqual(indications.verifier({"titre": "", "instrument": None}), {})

    def test_instrument_inconnu_refuse_avec_les_choix_proches(self):
        with self.assertRaises(indications.IndicationRefusee) as refus:
            indications.verifier({"instrument": "Saxophonne alto"})
        self.assertIn("« Saxophone alto »", str(refus.exception))
        self.assertIn("Saxophonne alto", str(refus.exception))
        with self.assertRaises(indications.IndicationRefusee) as refus:
            indications.verifier({"instrument": "Theremin"})
        self.assertIn("lister_instruments", str(refus.exception))

    def test_un_demi_caractere_est_retire(self):
        """Un texte coupé au milieu d'un emoji ne s'écrit pas en UTF-8 : gardé, il rendrait la page Import illisible."""
        propres = indications.verifier({"titre": "Africa \ud83c", "compositeur": "\udfb5 Toto", "arrangeur": "\ud800"})
        self.assertEqual(propres, {"titre": "Africa", "compositeur": "Toto"})
        self.assertEqual(indications.verifier({"titre": "Africa \U0001f3b5"}), {"titre": "Africa \U0001f3b5"})  # un emoji entier reste
        with self.assertRaises(indications.IndicationRefusee) as refus:
            indications.verifier({"instrument": "Theremin \ud83c"})
        str(refus.exception).encode()
        with self.assertRaises(indications.IndicationRefusee) as refus:
            indications.verifier({"\ud83c": "x"})
        str(refus.exception).encode()

    def test_verifie_une_partie_et_libelle(self):
        propres = indications.verifier(
            {"titre": "Africa", "verifie": True, "une_partie": True, "libelle": "  Percussions  (cymbales, triangle) "}
        )
        self.assertEqual(
            propres, {"titre": "Africa", "libelle": "Percussions (cymbales, triangle)", "verifie": True, "une_partie": True}
        )
        # Faux, ou absent : comme si rien n'était écrit.
        self.assertEqual(indications.verifier({"titre": "Africa", "verifie": False, "une_partie": None}), {"titre": "Africa"})

    def test_une_valeur_vide_n_efface_que_si_la_page_a_ete_regardee(self):
        vides = {"arrangeur": "", "pupitre": "  ", "instrument": "", "transposition": "", "cle": "", "compositeur": None}
        self.assertEqual(indications.verifier({"titre": "Africa", **vides}), {"titre": "Africa"})
        self.assertEqual(
            indications.verifier({"titre": "Africa", **vides, "verifie": True}),
            {"titre": "Africa", "arrangeur": "", "pupitre": "", "instrument": "", "transposition": "", "cle": "", "verifie": True},
        )
        for champ in ("titre", "type"):  # un morceau a un titre, une partie a un type
            with self.subTest(champ=champ), self.assertRaises(indications.IndicationRefusee) as refus:
                indications.verifier({champ: "", "verifie": True})
            self.assertIn(champ, str(refus.exception))

    def test_ce_qui_est_garde(self):
        self.assertEqual(indications.a_garder({"titre": "Africa"}), {"valeurs": {"titre": "Africa"}, "ensemble": None})
        self.assertEqual(
            indications.a_garder({"titre": "Africa", "verifie": True, "une_partie": True}),
            {"valeurs": {"titre": "Africa"}, "ensemble": None, "verifie": True, "une_partie": True},
        )
        self.assertEqual(indications.a_garder({"une_partie": True}), {"valeurs": {}, "ensemble": None, "une_partie": True})
        # « J'ai vérifié », sans dire quoi : rien à garder.
        self.assertEqual(indications.a_garder({"verifie": True}), {})

    def test_autres_refus(self):
        cas = [
            ({"verifie": "oui"}, "true"),
            ({"une_partie": 1}, "true"),
            ({"libelle": "x" * 201}, "200"),
            ({"libelle": ["x"]}, "texte"),
            ("ce texte", "objet"),
            ({"tempo": "120"}, "tempo"),
            ({"type": "chanson"}, "conducteur"),
            ({"transposition": "do"}, "sib"),
            ({"cle": "ut"}, "ut3"),
            ({"titre": 12}, "texte"),
            ({"titre": "x" * 301}, "300"),
            ({"pupitre": "près du piano, à droite de la scène"}, "20"),
        ]
        for valeurs, attendu in cas:
            with self.subTest(valeurs=valeurs):
                with self.assertRaises(indications.IndicationRefusee) as refus:
                    indications.verifier(valeurs)
                self.assertIn(attendu, str(refus.exception))


class EnvoisDeClaude(ImportsDEssai):
    """Mixin : des fichiers envoyés par Claude avec des indications, et leur analyse écrite à la main."""

    def recevoir_avec(self, valeurs, nom="AFRICA-SAX ALTO 1.pdf", *, dossier="123-AFRICA-TOTO", pages=1, graine=1, ensemble=None):
        imp = services.recevoir(
            pdf_partie(pages, graine=graine), nom, source=Import.Source.CLAUDE, utilisateur=creer_compte(),
            dossier=dossier, indications=indications.a_garder(valeurs, ensemble),
        )  # fmt: skip
        services.traiter_arrivee(imp)
        imp.refresh_from_db()
        return imp

    def analyser(self, imp, oeuvres, segments, etiquettes=None):
        """L'analyse, avec ce que les pages ont donné (etiquettes : {page: étiquette lue})."""
        analyse = analyse_ecrite(imp.nb_pages, {page: {"instrument": lue} for page, lue in (etiquettes or {}).items()})
        with reconnaissance_simulee(analyse, proposition(oeuvres=oeuvres, segments=segments)):
            services.analyser(imp)
        imp.refresh_from_db()
        return imp

    def analyser_pour_de_vrai(self, imp, par_page):
        """L'analyse, avec le vrai découpage des pages écrites à la main ({page: ce qui y a été lu})."""
        analyse = analyse_ecrite(imp.nb_pages, par_page)
        lue = decoupage.proposer(analyse, services.nom_affiche(imp), oeuvres_connues=services.oeuvres_connues())
        with reconnaissance_simulee(analyse, lue):
            services.analyser(imp)
        imp.refresh_from_db()
        return imp

    def corriger(self, imp, segment=None, oeuvre=None):
        """La personne corrige la première partie, ou la première œuvre, et la page l'enregistre toute seule."""
        corrigee = copy.deepcopy(imp.proposition)
        corrigee["segments"][0].update(segment or {})
        corrigee["oeuvres"][0].update(oeuvre or {})
        return self.enregistrer(imp, corrigee)

    def enregistrer(self, imp, corrigee):
        reponse = self.client.post(
            reverse("importation:enregistrer", args=[imp.uuid]), json.dumps({"proposition": corrigee}), content_type="application/json"
        )
        self.assertEqual(reponse.status_code, 200, reponse.content)
        imp.refresh_from_db()
        return reponse.json()


class IndicationsTests(EnvoisDeClaude, TestCase):
    def test_le_dossier_et_les_indications_sont_gardes_avec_l_import(self):
        imp = self.recevoir_avec({"titre": "Africa"})
        self.assertEqual(imp.nom_origine, "123-AFRICA-TOTO/AFRICA-SAX ALTO 1.pdf")
        self.assertEqual(services.nom_affiche(imp), "AFRICA-SAX ALTO 1.pdf")
        self.assertEqual(imp.indications["valeurs"], {"titre": "Africa"})
        # Le nom du dossier ne sort jamais de sa place : ni chemin, ni remontée.
        imp = self.recevoir_avec({}, dossier="../../etc", graine=2)
        self.assertEqual(imp.nom_origine.count("/"), 1)
        self.assertFalse(imp.nom_origine.startswith((".", "/")))

    def test_sans_indication_rien_ne_change(self):
        imp = self.recevoir_avec({}, dossier=None)
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette")})
        self.assertEqual(imp.indications, {})
        self.assertTrue(services.est_sur(imp))

    def test_completent_ce_que_la_page_ne_dit_pas(self):
        ensemble = creer_ensemble("Harmonie d'essai")
        imp = self.recevoir_avec(
            {"titre": "Africa", "compositeur": "Toto", "arrangeur": "Untel", "instrument": "Saxophone alto", "pupitre": "1"},
            ensemble=ensemble,
        )
        self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
        oeuvre, segment = imp.proposition["oeuvres"][0], imp.proposition["segments"][0]
        self.assertEqual((oeuvre["titre"], oeuvre["compositeur"], oeuvre["arrangeur"]), ("Africa", "Toto", "Untel"))
        self.assertEqual((segment["instrument"], segment["pupitre"]), ("Saxophone alto", "1"))
        # Transposition et clé non données : celles de l'instrument.
        self.assertEqual((segment["transposition"], segment["cle"]), ("mib", "sol"))
        self.assertEqual(imp.proposition["ensembles"], [str(ensemble.uuid)])
        self.assertEqual(imp.indications["ecarts"], [])
        self.assertEqual(
            set(imp.indications["completes"]),
            {"titre", "compositeur", "arrangeur", "instrument", "transposition", "cle", "pupitre"},
        )
        # Rien n'est validé, et rien ne peut l'être « d'un coup » : la page n'a rien confirmé.
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        self.assertLess(segment["confiance"], 0.9)
        self.assertFalse(services.est_sur(imp))
        self.assertFalse(services.est_sur(imp, seuil=0.0))
        self.assertFalse(Oeuvre.objects.exists())
        # La proposition complétée est valable telle quelle.
        services.verifier_proposition(imp.proposition, imp.nb_pages)

    def test_remplacent_une_lecture_peu_sure(self):
        imp = self.recevoir_avec({"instrument": "Saxophone alto", "titre": "Africa"})
        self.analyser(
            imp, [oeuvre_proposee(titre="Afrjca Tolo", confiance={"titre": 0.5, "compositeur": 0.8})],
            [segment_propose(0, 0, instrument="Alto (cordes)", transposition="ut", cle="ut3", pupitre="", confiance=0.4)],
            {0: etiquette("Alto (cordes)", 0.4)},
        )  # fmt: skip
        segment = imp.proposition["segments"][0]
        self.assertEqual((segment["instrument"], segment["transposition"], segment["cle"]), ("Saxophone alto", "mib", "sol"))
        self.assertEqual(imp.proposition["oeuvres"][0]["titre"], "Africa")
        self.assertEqual(imp.proposition["oeuvres"][0]["compositeur"], "Louis Ganne")  # lu, et rien d'indiqué
        self.assertEqual(imp.indications["ecarts"], [])

    def test_la_page_lue_avec_confiance_l_emporte_et_les_deux_valeurs_restent(self):
        imp = self.recevoir_avec({"titre": "Rosanna", "compositeur": "Toto", "instrument": "Saxophone alto", "pupitre": "1"})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0, pupitre="2")], {0: etiquette("Clarinette", 0.97)})
        oeuvre, segment = imp.proposition["oeuvres"][0], imp.proposition["segments"][0]
        self.assertEqual((oeuvre["titre"], oeuvre["compositeur"]), ("Marche des Volontaires", "Louis Ganne"))
        self.assertEqual((segment["instrument"], segment["pupitre"], segment["confiance"]), ("Clarinette", "2", 0.95))
        ecarts = {ecart["champ"]: (ecart["lu"], ecart["indique"]) for ecart in imp.indications["ecarts"]}
        self.assertEqual(ecarts["titre"], ("Marche des Volontaires", "Rosanna"))
        self.assertEqual(ecarts["compositeur"], ("Louis Ganne", "Toto"))
        self.assertEqual(ecarts["instrument"], ("Clarinette", "Saxophone alto"))
        # Tout était sûr sans l'indication : elle retire l'import de la validation en masse.
        self.assertFalse(services.est_sur(imp))
        self.assertNotIn(imp, services.imports_surs())
        imp.indications = {}
        self.assertTrue(services.est_sur(imp))

    def test_la_page_et_l_indication_disent_la_meme_chose(self):
        imp = self.recevoir_avec(
            {"titre": "MARCHE DES VOLONTAIRES", "compositeur": "GANNE", "instrument": "Clarinette", "transposition": "sib", "pupitre": "1"}
        )
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        self.assertEqual(imp.proposition["oeuvres"][0]["titre"], "Marche des Volontaires")
        self.assertEqual((imp.indications["ecarts"], imp.indications["completes"]), ([], []))
        self.assertTrue(services.est_sur(imp))

    def test_des_capitales_sans_accents_prennent_l_ecriture_indiquee(self):
        """Mêmes lettres : la page en capitales ne dit pas où sont les accents, l'indication si. Rien d'autre ne change."""
        cas = [
            ("LA FETE DU PRE", "La fête du pré", "La fête du pré"),
            ("La fete du pre", "La fête du pré", "La fete du pre"),  # la page a choisi son écriture
            ("LA FETE DU PRE", "La fête des prés", "LA FETE DU PRE"),  # d'autres lettres : la page l'emporte
        ]
        for graine, (lu, indique, attendu) in enumerate(cas, 60):
            with self.subTest(lu=lu, indique=indique):
                imp = self.recevoir_avec({"titre": indique}, graine=graine)
                self.analyser(imp, [oeuvre_proposee(titre=lu)], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
                self.assertEqual(imp.proposition["oeuvres"][0]["titre"], attendu)
                self.assertNotIn("titre", imp.indications["completes"])

    def test_plusieurs_parties_dans_le_fichier(self):
        """Une indication vaut pour un fichier d'une partie : elle n'est jamais étalée sur plusieurs."""
        imp = self.recevoir_avec({"instrument": "Saxophone alto"}, pages=2)
        self.analyser(
            imp, [oeuvre_proposee()], [segment_propose(0, 0), segment_vide(1, 1)], {0: etiquette("Clarinette", 0.97)}
        )
        self.assertEqual([s["instrument"] for s in imp.proposition["segments"]], ["Clarinette", None])
        self.assertEqual([(e["champ"], e["debut"]) for e in imp.indications["ecarts"]], [("instrument", 0)])

    def test_un_conducteur_indique(self):
        imp = self.recevoir_avec({"type": "conducteur"})
        self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
        self.assertEqual(imp.proposition["segments"][0]["type"], "conducteur")
        imp = self.recevoir_avec({"type": "conducteur"}, graine=2)
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        self.assertEqual(imp.proposition["segments"][0]["type"], "partie")
        self.assertEqual(imp.indications["ecarts"][0]["champ"], "type")

    def test_un_conducteur_lu_ne_recoit_pas_d_instrument(self):
        """« Saxophone alto 1 » indiqué, mais la page est un conducteur : deux documents différents, la personne tranche."""
        imp = self.recevoir_avec({"instrument": "Saxophone alto", "pupitre": "1"})
        self.analyser(imp, [oeuvre_proposee()], [segment_vide(0, 0, type="conducteur", confiance=0.95)])
        segment = imp.proposition["segments"][0]
        self.assertEqual((segment["type"], segment["instrument"], segment["pupitre"], segment["confiance"]), ("conducteur", None, "", 0.95))
        self.assertEqual(
            [(e["champ"], e["lu"], e["indique"]) for e in imp.indications["ecarts"]],
            [("type", "conducteur", "partie"), ("instrument", "", "Saxophone alto"), ("pupitre", "", "1")],
        )
        self.assertEqual(imp.indications["completes"], [])
        self.assertFalse(services.est_sur(imp))
        self.client.force_login(creer_compte("lea"))
        page = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        self.assertContains(page, "« Conducteur »")
        self.assertContains(page, "rien lu sur la page")
        self.assertNotContains(page, "«  »")

    def test_un_conducteur_peu_sur_devient_la_partie_indiquee(self):
        imp = self.recevoir_avec({"instrument": "Saxophone alto", "pupitre": "1"})
        self.analyser(imp, [oeuvre_proposee()], [segment_vide(0, 0, type="conducteur", confiance=0.4)])
        segment = imp.proposition["segments"][0]
        self.assertEqual((segment["type"], segment["instrument"], segment["pupitre"]), ("partie", "Saxophone alto", "1"))
        self.assertIn("type", imp.indications["completes"])

    def test_un_conducteur_indique_retire_l_instrument_mal_lu(self):
        imp = self.recevoir_avec({"type": "conducteur"})
        self.analyser(
            imp, [oeuvre_proposee()],
            [segment_propose(0, 0, instrument="Alto (cordes)", transposition="ut", cle="ut3", pupitre="2", confiance=0.4)],
            {0: etiquette("Alto (cordes)", 0.4)},
        )  # fmt: skip
        segment = imp.proposition["segments"][0]
        self.assertEqual(
            [segment[champ] for champ in ("type", "instrument", "transposition", "cle", "pupitre")], ["conducteur", None, "", "", ""]
        )

    def test_un_compositeur_venu_de_claude_se_verifie(self):
        """Rien de ce que Claude indique n'est validé d'un coup, même quand la page a donné tout le reste."""
        imp = self.recevoir_avec({"compositeur": "Louis Ganne"})
        self.analyser(imp, [oeuvre_proposee(compositeur="", confiance={"titre": 0.95})], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        self.assertEqual(imp.indications["completes"], ["compositeur"])
        self.assertFalse(services.est_sur(imp))
        self.assertNotIn(imp, services.imports_surs())

    def test_une_oeuvre_de_la_bibliotheque_est_retrouvee_par_le_titre_indique(self):
        africa = creer_oeuvre("Africa", compositeur="Toto")
        partie = creer_partie(africa, "Saxophone alto", transposition="mib", cle="sol", pupitre="1")
        imp = self.recevoir_avec({"titre": "Africa", "compositeur": "TOTO", "instrument": "Saxophone alto", "pupitre": "1"})
        self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
        self.assertEqual(imp.proposition["oeuvres"][0]["existante"], str(africa.uuid))
        self.assertEqual(imp.proposition["segments"][0]["remplace"], str(partie.uuid))
        # Un autre arrangeur indiqué : peut-être un autre arrangement, la personne choisit.
        imp = self.recevoir_avec({"titre": "Africa", "compositeur": "TOTO", "arrangeur": "Untel"}, graine=2)
        self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
        self.assertIsNone(imp.proposition["oeuvres"][0]["existante"])
        self.assertEqual(imp.proposition["oeuvres"][0]["candidats"][0]["uuid"], str(africa.uuid))

    def test_ce_qui_a_disparu_depuis_l_envoi_est_ignore(self):
        ensemble = creer_ensemble("Formation partie")
        imp = self.recevoir_avec({"instrument": "Saxophone alto"}, ensemble=ensemble)
        Instrument.objects.filter(nom="Saxophone alto").first()
        sax = Instrument.objects.get(nom="Saxophone alto")
        sax.actif = False
        sax.save()
        ensemble.supprime = True
        ensemble.save()
        self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
        self.assertIsNone(imp.proposition["segments"][0]["instrument"])
        self.assertEqual(imp.proposition["ensembles"], [])

    def test_analyse_impossible_les_indications_servent_a_la_main(self):
        imp = self.recevoir_avec({"titre": "Africa", "instrument": "Saxophone alto", "pupitre": "1"})
        with reconnaissance_simulee(None, None, erreur=RuntimeError("panne")), self.assertLogs("importation.services", "ERROR"):
            with self.assertRaises(RuntimeError):
                services.analyser(imp)
        compte = creer_compte("lea")
        self.client.force_login(compte)
        page = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        propose = page.context["donnees"]["proposition"]
        self.assertEqual(propose["oeuvres"][0]["titre"], "Africa")
        self.assertEqual(propose["segments"][0]["instrument"], "Saxophone alto")

    def test_les_deux_valeurs_sont_montrees_a_la_verification(self):
        imp = self.recevoir_avec({"titre": "Rosanna", "instrument": "Saxophone alto", "arrangeur": "Untel"})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        self.client.force_login(creer_compte("lea"))
        page = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        for texte in ("Rosanna", "Marche des Volontaires", "Clarinette", "Saxophone alto", "indiqué par Claude"):
            self.assertContains(page, texte)
        self.assertContains(page, "Arrangeur")
        liste = self.client.get(reverse("importation:liste"))
        self.assertContains(liste, "ne dit pas la même chose")
        self.assertNotContains(liste, "Confiance bonne")

    def test_les_parties_d_un_dossier_vont_dans_une_seule_oeuvre(self):
        """
        Un sous-dossier par morceau, un PDF par instrument, tous analysés avant la première validation :
        une seule œuvre, pas une par fichier.
        """
        compte = creer_compte("lea")
        imports = []
        for numero, instrument in enumerate(("Saxophone alto", "Clarinette", "Tuba"), start=1):
            imp = self.recevoir_avec(
                {"titre": "Africa", "compositeur": "Toto", "instrument": instrument}, f"AFRICA-{instrument}.pdf", graine=numero
            )
            self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
            imports.append(imp)
        services.valider(imports[0], None, par=compte, via="claude")
        # La page de vérification des suivants montre déjà l'œuvre créée entre-temps, et dit la règle.
        self.client.force_login(compte)
        page = self.client.get(reverse("importation:verifier", args=[imports[1].uuid]))
        africa = Oeuvre.objects.get()
        self.assertEqual(page.context["donnees"]["proposition"]["oeuvres"][0]["existante"], str(africa.uuid))
        self.assertContains(page, "un seul morceau")
        for imp in imports[1:]:
            services.valider(imp, None, par=compte, via="claude")
        self.assertEqual(Oeuvre.objects.count(), 1)
        self.assertEqual(Partie.objects.filter(oeuvre__titre="Africa").count(), 3)
        # Un autre dossier au même titre reste une autre œuvre (autre arrangement) : la personne choisit.
        autre = self.recevoir_avec({"titre": "Africa", "compositeur": "Toto", "instrument": "Cor"}, "AFRICA-COR.pdf", dossier="456-AFRICA", graine=9)
        self.analyser(autre, [oeuvre_du_fichier(existante=None)], [segment_vide(0, 0)])
        autre.proposition["oeuvres"][0]["existante"] = None
        services.valider(autre, autre.proposition, par=compte, via="claude")
        self.assertEqual(Oeuvre.objects.count(), 2)

    def test_une_oeuvre_differente_du_meme_dossier_reste_a_part(self):
        compte = creer_compte("lea")
        for numero, titre in enumerate(("Africa", "Rosanna"), start=1):
            imp = self.recevoir_avec({"titre": titre, "instrument": "Tuba"}, f"{titre}.pdf", graine=numero)
            self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
            services.valider(imp, None, par=compte, via="web")
        self.assertEqual(set(Oeuvre.objects.values_list("titre", flat=True)), {"Africa", "Rosanna"})
        self.assertFalse(Ensemble.objects.exists())


class VerifieTests(EnvoisDeClaude, TestCase):
    """« verifie » : Claude a regardé la page, ce qu'il donne l'emporte sur une lecture confiante mais fausse."""

    def ecarts(self, imp):
        return {ecart["champ"]: (ecart["lu"], ecart["indique"], propose) for ecart, propose in ecarts_et_propose(imp)}

    def test_ce_qui_est_donne_l_emporte_sur_une_lecture_confiante(self):
        imp = self.recevoir_avec(
            {"titre": "Rosanna", "compositeur": "Toto", "instrument": "Saxophone alto", "pupitre": "1", "verifie": True}
        )
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0, pupitre="2")], {0: etiquette("Clarinette", 0.97)})
        oeuvre, segment = imp.proposition["oeuvres"][0], imp.proposition["segments"][0]
        self.assertEqual((oeuvre["titre"], oeuvre["compositeur"]), ("Rosanna", "Toto"))
        self.assertEqual((segment["instrument"], segment["pupitre"]), ("Saxophone alto", "1"))
        # Transposition non donnée : celle de la clarinette n'a plus de sens, c'est celle de l'instrument vérifié.
        self.assertEqual((segment["transposition"], segment["cle"]), ("mib", "sol"))
        # Les deux valeurs restent, avec celle qui est proposée.
        self.assertEqual(
            self.ecarts(imp),
            {
                "titre": ("Marche des Volontaires", "Rosanna", "indique"),
                "compositeur": ("Louis Ganne", "Toto", "indique"),
                "instrument": ("Clarinette", "Saxophone alto", "indique"),
                "pupitre": ("2", "1", "indique"),
            },
        )
        self.assertFalse(services.est_sur(imp, seuil=0.0))
        self.assertNotIn(imp, services.imports_surs(seuil=0.0))
        services.verifier_proposition(imp.proposition, imp.nb_pages)

    def test_sans_verifie_la_page_l_emporte_toujours(self):
        imp = self.recevoir_avec({"titre": "Rosanna", "instrument": "Saxophone alto"})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        self.assertEqual(imp.proposition["oeuvres"][0]["titre"], "Marche des Volontaires")
        self.assertEqual(imp.proposition["segments"][0]["instrument"], "Clarinette")
        self.assertEqual({valeurs[2] for valeurs in self.ecarts(imp).values()}, {"lu"})

    def test_un_champ_vide_efface_ce_qui_a_ete_mal_lu(self):
        """Un tampon pris pour l'arrangeur, un « 1 » inventé."""
        imp = self.recevoir_avec({"arrangeur": "", "pupitre": "", "compositeur": "", "verifie": True})
        self.analyser(
            imp, [oeuvre_proposee(arrangeur="Musique Municipale")], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)}
        )
        oeuvre, segment = imp.proposition["oeuvres"][0], imp.proposition["segments"][0]
        self.assertEqual((oeuvre["arrangeur"], oeuvre["compositeur"], segment["pupitre"]), ("", "", ""))
        self.assertEqual((oeuvre["titre"], segment["instrument"], segment["transposition"]), ("Marche des Volontaires", "Clarinette", "sib"))
        self.assertEqual(
            self.ecarts(imp),
            {
                "compositeur": ("Louis Ganne", "", "indique"),
                "arrangeur": ("Musique Municipale", "", "indique"),
                "pupitre": ("1", "", "indique"),
            },
        )
        self.assertFalse(services.est_sur(imp, seuil=0.0))

    def test_effacer_une_lecture_peu_sure_se_voit_aussi(self):
        imp = self.recevoir_avec({"pupitre": "", "instrument": "Clarinette", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0, confiance=0.4)], {0: etiquette("Clarinette", 0.4)})
        self.assertEqual(imp.proposition["segments"][0]["pupitre"], "")
        self.assertEqual(self.ecarts(imp), {"pupitre": ("1", "", "indique")})
        self.assertFalse(services.est_sur(imp, seuil=0.0))

    def test_un_champ_absent_garde_la_lecture(self):
        imp = self.recevoir_avec({"transposition": "ut", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0, pupitre="2")], {0: etiquette("Clarinette", 0.97)})
        segment = imp.proposition["segments"][0]
        self.assertEqual((segment["instrument"], segment["transposition"], segment["cle"], segment["pupitre"]), ("Clarinette", "ut", "sol", "2"))
        self.assertEqual(self.ecarts(imp), {"transposition": ("sib", "ut", "indique")})
        self.assertEqual(imp.proposition["oeuvres"][0]["compositeur"], "Louis Ganne")

    def test_une_tonalite_ecrite_sur_la_page_survit_au_changement_d_instrument(self):
        """« Trompette en Ut » lue sur un cornet : l'instrument est faux, la tonalité n'est pas celle d'office de la trompette."""
        imp = self.recevoir_avec({"instrument": "Cornet", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0, instrument="Trompette", transposition="ut")], {0: etiquette("Trompette", 0.97)})
        segment = imp.proposition["segments"][0]
        self.assertEqual((segment["instrument"], segment["transposition"]), ("Cornet", "ut"))

    def test_ce_que_la_page_confirme_ne_change_rien(self):
        imp = self.recevoir_avec(
            {"titre": "Marche des Volontaires", "compositeur": "Louis Ganne", "arrangeur": "", "instrument": "Clarinette",
             "transposition": "sib", "pupitre": "1", "verifie": True}
        )  # fmt: skip
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        self.assertEqual((imp.indications["ecarts"], imp.indications["completes"]), ([], []))
        self.assertTrue(services.est_sur(imp))

    def test_la_moindre_retouche_retire_l_import_des_surs(self):
        """« Ganne » devient « Louis Ganne », un accent : c'est l'écriture vérifiée, et la personne le voit."""
        cas = [
            ({"compositeur": "Louis Ganne"}, {"compositeur": "Ganne"}, "compositeur"),
            ({"titre": "La fête du pré"}, {"titre": "La fete du pre"}, "titre"),
            ({"titre": "La fête du pré"}, {"titre": "LA FETE DU PRE"}, "titre"),
        ]
        for graine, (donne, lu, champ) in enumerate(cas, 70):
            with self.subTest(lu=lu):
                imp = self.recevoir_avec({**donne, "verifie": True}, graine=graine)
                self.analyser(imp, [oeuvre_proposee(**lu)], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
                self.assertEqual(imp.proposition["oeuvres"][0][champ], donne[champ])
                self.assertIn(champ, [*imp.indications["completes"], *self.ecarts(imp)])
                self.assertFalse(services.est_sur(imp, seuil=0.0))

    def test_une_partie_prise_pour_une_tablature(self):
        imp = self.recevoir_avec({"type": "partie", "instrument": "Tuba", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_vide(0, 0, type="tablature", confiance=0.85)])
        segment = imp.proposition["segments"][0]
        tuba = Instrument.objects.get(nom="Tuba")
        self.assertEqual(
            (segment["type"], segment["instrument"], segment["transposition"], segment["cle"]),
            ("partie", "Tuba", tuba.transposition_defaut, tuba.cle_defaut),
        )
        self.assertEqual(self.ecarts(imp)["type"], ("tablature", "partie", "indique"))

    def test_un_conducteur_pris_pour_une_partie(self):
        imp = self.recevoir_avec({"type": "conducteur", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        segment = imp.proposition["segments"][0]
        self.assertEqual(
            [segment[champ] for champ in ("type", "instrument", "transposition", "cle", "pupitre")], ["conducteur", None, "", "", ""]
        )
        # Ce que le type retire se voit aussi.
        self.assertEqual(
            self.ecarts(imp),
            {"type": ("partie", "conducteur", "indique"), "instrument": ("Clarinette", "", "indique"), "pupitre": ("1", "", "indique")},
        )

    def test_une_partie_prise_pour_un_conducteur(self):
        """L'instrument suffit à dire « une partie », comme sans « verifie »."""
        imp = self.recevoir_avec({"instrument": "Saxophone alto", "pupitre": "1", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_vide(0, 0, type="conducteur", confiance=0.95)])
        segment = imp.proposition["segments"][0]
        self.assertEqual((segment["type"], segment["instrument"], segment["pupitre"], segment["transposition"]), ("partie", "Saxophone alto", "1", "mib"))
        # « Aucun instrument » (un vrai conducteur) ne veut pas dire « une partie ».
        imp = self.recevoir_avec({"instrument": "", "verifie": True}, graine=2)
        self.analyser(imp, [oeuvre_proposee()], [segment_vide(0, 0, type="conducteur", confiance=0.95)])
        self.assertEqual(imp.proposition["segments"][0]["type"], "conducteur")
        self.assertTrue(services.est_sur(imp))

    def test_plusieurs_parties_la_lecture_reste_proposee(self):
        """Rien n'est étalé sur plusieurs parties : l'écart dit que c'est la lecture qui est proposée."""
        imp = self.recevoir_avec({"titre": "Rosanna", "instrument": "Saxophone alto", "pupitre": "", "verifie": True}, pages=2)
        self.analyser(
            imp, [oeuvre_proposee()], [segment_propose(0, 0), segment_propose(1, 1, instrument="Tuba", pupitre="")],
            {0: etiquette("Clarinette", 0.97), 1: etiquette("Tuba", 0.97)},
        )  # fmt: skip
        self.assertEqual([(s["instrument"], s["pupitre"]) for s in imp.proposition["segments"]], [("Clarinette", "1"), ("Tuba", "")])
        self.assertEqual(
            [(e["champ"], e["debut"], propose) for e, propose in ecarts_et_propose(imp)],
            [("titre", None, "indique"), ("instrument", 0, "lu"), ("pupitre", 0, "lu"), ("instrument", 1, "lu")],
        )
        self.assertEqual(imp.proposition["oeuvres"][0]["titre"], "Rosanna")  # une seule œuvre : son titre est vérifié

    def test_l_oeuvre_et_la_partie_existantes_sont_cherchees_avec_ce_qui_est_verifie(self):
        africa = creer_oeuvre("Africa", compositeur="Toto")
        partie = creer_partie(africa, "Saxophone alto", transposition="mib", cle="sol", pupitre="1")
        marche = creer_oeuvre("Marche des Volontaires", compositeur="Louis Ganne")
        valeurs = {"titre": "Africa", "compositeur": "Toto", "instrument": "Saxophone alto", "pupitre": "1", "verifie": True}
        imp = self.recevoir_avec(valeurs)
        self.analyser(
            imp, [oeuvre_proposee(existante=str(marche.uuid))], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)}
        )
        self.assertEqual(imp.proposition["oeuvres"][0]["existante"], str(africa.uuid))
        self.assertEqual(imp.proposition["segments"][0]["remplace"], str(partie.uuid))
        # Un remplacement proposé d'après une lecture fausse disparaît avec elle.
        imp = self.recevoir_avec({"pupitre": "2", "verifie": True}, graine=2)
        self.analyser(
            imp, [oeuvre_proposee(titre="Africa", compositeur="Toto", existante=str(africa.uuid))],
            [segment_propose(0, 0, instrument="Saxophone alto", transposition="mib", remplace=str(partie.uuid))],
            {0: etiquette("Saxophone alto", 0.97)},
        )  # fmt: skip
        self.assertEqual(imp.proposition["oeuvres"][0]["existante"], str(africa.uuid))
        self.assertIsNone(imp.proposition["segments"][0]["remplace"])

    def test_la_page_verifier_et_claude_disent_ce_qui_est_propose(self):
        imp = self.recevoir_avec({"titre": "Rosanna", "pupitre": "", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        affichage = indications.pour_affichage(imp)
        self.assertEqual(
            affichage["ecarts"],
            [
                {"champ": "Titre", "pages": "", "lu": "Marche des Volontaires", "indique": "Rosanna", "propose": "indique"},
                {"champ": "Pupitre", "pages": "page 1", "lu": "1", "indique": "", "propose": "indique"},
            ],
        )
        self.assertTrue(affichage["verifie"])
        self.assertEqual(lectures.ce_que_ferait(imp)["indications"], affichage)
        self.client.force_login(creer_compte("lea"))
        page = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        self.assertContains(page, "Claude a regardé la page")
        self.assertContains(page, "Ce qu'a indiqué Claude est proposé", html=False)
        self.assertContains(page, "rien d'après Claude")
        self.assertNotContains(page, "La valeur lue sur la page est proposée")
        self.assertNotContains(page, "lu dans le nom du dossier")
        self.assertNotContains(page, "«  »")
        self.assertContains(self.client.get(reverse("importation:liste")), "ne dit pas la même chose")

    def test_valide_puis_range_sous_le_nom_verifie(self):
        compte = creer_compte("lea")
        imp = self.recevoir_avec({"titre": "Rosanna", "compositeur": "Toto", "instrument": "Saxophone alto", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        services.valider(imp, None, par=compte, via="web")
        partie = Partie.objects.get()
        self.assertEqual((partie.oeuvre.titre, partie.instrument.nom, partie.transposition), ("Rosanna", "Saxophone alto", "mib"))
        self.assertEqual(partie.fichier.chemin, "Bibliothèque/Rosanna (Toto)/Rosanna - Saxophone alto en Mib 1.pdf")

    def analyser_final(self, verifie, graine):
        """« Suite alpine/Final.pdf » : le titre lu est aussi le nom du fichier, l'appli lui préfère celui du dossier."""
        imp = self.recevoir_avec({"titre": "Suite alpine", "verifie": verifie}, "Final.pdf", dossier="Suite alpine", graine=graine)
        lue = {"debut_probable": 0.9, "titre": "Final", "compositeur": "Louis Ganne", "instrument": etiquette("Clarinette", 0.97)}
        return self.analyser_pour_de_vrai(imp, {0: lue})

    def test_un_titre_confirme_par_le_nom_du_dossier_mais_pas_par_la_page(self):
        """Claude dit comme le dossier, mais la page dit autre chose : l'écart se voit, et l'import n'est pas « sûr »."""
        for graine, verifie in enumerate((True, False), 80):
            with self.subTest(verifie=verifie):
                imp = self.analyser_final(verifie, graine)
                self.assertEqual(imp.proposition["oeuvres"][0]["titre"], "Suite alpine")
                self.assertEqual(self.ecarts(imp), {"titre": ("Final", "Suite alpine", "indique")})
                self.assertFalse(services.est_sur(imp, seuil=0.0))

    def test_l_oeuvre_retrouvee_avec_le_titre_mal_lu_ne_reste_pas_rattachee(self):
        final = creer_oeuvre("Final", compositeur="Louis Ganne")
        imp = self.analyser_final(True, 1)
        self.assertIsNone(imp.proposition["oeuvres"][0]["existante"])
        self.assertEqual(self.ecarts(imp)["titre"][2], "indique")
        # Sans « verifie » elle le reste : la partie serait rangée sous « Final », et c'est ce qui est dit.
        imp = self.analyser_final(False, 2)
        self.assertEqual(imp.proposition["oeuvres"][0]["existante"], str(final.uuid))
        self.assertEqual(self.ecarts(imp)["titre"][2], "lu")

    def test_plusieurs_parties_ce_que_la_page_n_a_pas_donne_se_voit_aussi(self):
        """Une partie de deux pages coupée en deux, « une_partie » oublié : le pupitre vérifié n'est pas perdu sans rien dire."""
        lue = {"debut_probable": 0.9, "titre": "Marche des Volontaires", "instrument": etiquette("Clarinette", 0.97, pupitre="")}
        valeurs = {"titre": "Marche des Volontaires", "instrument": "Clarinette", "pupitre": "2"}
        imp = self.recevoir_avec({**valeurs, "verifie": True}, pages=2)
        self.analyser_pour_de_vrai(imp, {0: lue, 1: lue})
        self.assertEqual([(s["instrument"], s["pupitre"]) for s in imp.proposition["segments"]], [("Clarinette", ""), ("Clarinette", "")])
        self.assertEqual(
            [(e["champ"], e["lu"], e["indique"], e["debut"], propose) for e, propose in ecarts_et_propose(imp)],
            [("pupitre", "", "2", 0, "lu"), ("pupitre", "", "2", 1, "lu")],
        )
        self.assertFalse(services.est_sur(imp, seuil=0.0))
        # Sans « verifie », rien ne change.
        imp = self.recevoir_avec(valeurs, pages=2, graine=2)
        self.analyser_pour_de_vrai(imp, {0: lue, 1: lue})
        self.assertEqual((imp.indications["ecarts"], imp.indications["completes"]), ([], []))

    def test_plusieurs_parties_un_instrument_tire_du_nom_du_fichier(self):
        """Aucune page ne le porte : ce n'est pas « lu sur la page », et ce n'est pas non plus ce que Claude a vu."""
        imp = self.recevoir_avec({"instrument": "Tuba", "verifie": True}, "Clarinette.pdf", dossier=None, pages=2)
        self.analyser_pour_de_vrai(imp, {page: {"debut_probable": 0.9, "titre": "Marche des Volontaires"} for page in (0, 1)})
        self.assertEqual([s["instrument"] for s in imp.proposition["segments"]], ["Clarinette", "Clarinette"])
        self.assertEqual(
            [(e["champ"], e["lu"], e["indique"], propose) for e, propose in ecarts_et_propose(imp)], [("instrument", "", "Tuba", "autre")] * 2
        )
        self.assertEqual([e["actuel"] for e in indications.pour_affichage(imp)["ecarts"]], ["Clarinette", "Clarinette"])

    def test_plusieurs_oeuvres_un_compositeur_non_lu_se_voit_aussi(self):
        imp = self.recevoir_avec({"compositeur": "Toto", "arrangeur": "", "verifie": True}, pages=3)
        self.analyser(
            imp, [oeuvre_proposee(compositeur=""), oeuvre_proposee("o2", "Coda", compositeur="Toto")],
            [segment_propose(0, 1), segment_propose(2, 2, oeuvre="o2")], {0: etiquette("Clarinette", 0.97), 2: etiquette("Clarinette", 0.97)},
        )  # fmt: skip
        self.assertEqual(
            indications.pour_affichage(imp)["ecarts"],
            [{"champ": "Compositeur", "pages": "pages 1 à 2", "lu": "", "indique": "Toto", "propose": "lu"}],
        )
        self.assertFalse(services.est_sur(imp, seuil=0.0))

    def test_un_instrument_desactive_depuis_l_envoi_ne_fait_pas_un_import_sur(self):
        """Il ne se propose plus, mais Claude a vu autre chose que l'appli : les valeurs restent comparées."""
        sax = Instrument.objects.get(nom="Saxophone alto")
        valeurs = {"type": "partie", "instrument": "Saxophone alto", "pupitre": "2", "transposition": "mib"}
        for graine, verifie in enumerate((True, False), 90):
            with self.subTest(verifie=verifie):
                imp = self.recevoir_avec({**valeurs, "verifie": verifie}, graine=graine)
                sax.actif = False
                sax.save()
                self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
                segment = imp.proposition["segments"][0]
                self.assertEqual((segment["instrument"], segment["transposition"], segment["pupitre"]), ("Clarinette", "sib", "1"))
                self.assertEqual(services.est_sur(imp), not verifie)
                self.assertEqual(
                    self.ecarts(imp),
                    {
                        "instrument": ("Clarinette", "Saxophone alto", "lu"),
                        "transposition": ("sib", "mib", "lu"),
                        "pupitre": ("1", "2", "lu"),
                    } if verifie else {},
                )  # fmt: skip
                sax.actif = True
                sax.save()

    def test_une_page_lue_comme_vide(self):
        """Claude y a vu une partie : elle est proposée avec ce qu'il a donné, au lieu de rien."""
        valeurs = {"titre": "Africa", "instrument": "Tuba", "libelle": "Basse du fond", "verifie": True}
        vide = {"type": "vide", "portees": None}
        imp = self.recevoir_avec(valeurs)
        self.analyser_pour_de_vrai(imp, {0: vide})
        [segment], [oeuvre] = imp.proposition["segments"], imp.proposition["oeuvres"]
        self.assertEqual((segment["debut"], segment["fin"], segment["instrument"], segment["libelle"]), (0, 0, "Tuba", "Basse du fond"))
        self.assertEqual(oeuvre["titre"], "Africa")
        self.assertEqual(self.ecarts(imp), {"decoupage": ("aucune partie : page 1 laissée de côté", "une seule partie : page 1", "indique")})
        self.assertFalse(services.est_sur(imp, seuil=0.0))
        services.verifier_proposition(imp.proposition, imp.nb_pages)
        # Sans « verifie », ou s'il n'a fait qu'effacer : rien à ranger, comme avant.
        for graine, autres in enumerate(({**valeurs, "verifie": False}, {"arrangeur": "", "verifie": True}), 2):
            with self.subTest(autres=autres):
                imp = self.recevoir_avec(autres, graine=graine)
                self.analyser_pour_de_vrai(imp, {0: vide})
                self.assertEqual(imp.proposition["segments"], [])


class PropositionCorrigeeTests(EnvoisDeClaude, TestCase):
    """L'encadré et voir_import disent ce que la proposition contient maintenant, pas ce qu'elle contenait à l'analyse."""

    def setUp(self):
        super().setUp()
        self.compte = creer_compte("lea")
        self.client.force_login(self.compte)

    def montre(self, imp):
        return [
            {cle: ecart[cle] for cle in ("champ", "propose", "actuel") if cle in ecart} for ecart in indications.pour_affichage(imp)["ecarts"]
        ]

    def test_la_personne_remet_ce_qui_etait_lu(self):
        imp = self.recevoir_avec({"instrument": "Saxophone alto", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        adresse = reverse("importation:verifier", args=[imp.uuid])
        self.assertContains(self.client.get(adresse), "Ce qu'a indiqué Claude est proposé")
        self.corriger(imp, {"instrument": "Clarinette", "transposition": "sib", "confiance": 1})
        page = self.client.get(adresse)
        self.assertNotContains(page, "Ce qu'a indiqué Claude est proposé")
        self.assertContains(page, "La valeur lue sur la page est proposée")
        ferait = lectures.ce_que_ferait(imp)
        self.assertEqual((ferait["indications"]["propose"], ferait["indications"]["ecarts"][0]["propose"]), ("lu", "lu"))
        self.assertFalse(ferait["sur"])  # la personne a tranché ; elle valide elle-même

    def test_la_personne_choisit_autre_chose(self):
        imp = self.recevoir_avec({"titre": "Rosanna", "instrument": "Saxophone alto", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        self.corriger(imp, {"instrument": "Tuba", "transposition": "", "cle": "fa"})
        self.assertEqual(
            self.montre(imp), [{"champ": "Titre", "propose": "indique"}, {"champ": "Instrument", "propose": "autre", "actuel": "Tuba"}]
        )
        self.assertEqual(indications.pour_affichage(imp)["propose"], "selon_le_champ")
        self.assertContains(self.client.get(reverse("importation:verifier", args=[imp.uuid])), "Proposé : <strong>« Tuba »</strong>")

    def test_une_valeur_effacee_ou_une_oeuvre_choisie(self):
        africa = creer_oeuvre("Africa", compositeur="Toto")
        imp = self.recevoir_avec({"titre": "Rosanna", "pupitre": "2", "verifie": True})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        # L'œuvre choisie donne son titre à ce qui sera rangé.
        self.corriger(imp, {"pupitre": ""}, {"existante": str(africa.uuid)})
        self.assertEqual(
            self.montre(imp), [{"champ": "Titre", "propose": "autre", "actuel": "Africa"}, {"champ": "Pupitre", "propose": "autre", "actuel": ""}]
        )
        self.assertContains(self.client.get(reverse("importation:verifier", args=[imp.uuid])), "Proposé : rien")

    def test_le_decoupage_refait_a_la_main(self):
        imp = self.recevoir_avec({"une_partie": True}, pages=3)
        coupee = [segment_propose(0, 0), segment_propose(1, 2, instrument="Tuba", transposition="", pupitre="")]
        self.analyser(imp, [oeuvre_proposee()], coupee, {0: etiquette("Clarinette", 0.97)})
        self.assertEqual(self.montre(imp), [{"champ": "Découpage", "propose": "indique"}])
        self.enregistrer(imp, proposition(segments=[{**coupee[0], "pupitre": "3"}, coupee[1]]))
        self.assertEqual(self.montre(imp), [{"champ": "Découpage", "propose": "lu"}])  # les mêmes coupures, même corrigées
        self.enregistrer(imp, proposition(segments=[segment_propose(0, 1), segment_propose(2, 2)]))
        self.assertEqual(
            self.montre(imp), [{"champ": "Découpage", "propose": "autre", "actuel": "2 parties : pages 1 à 2, page 3"}]
        )

    def test_ce_qui_etait_complete_puis_corrige(self):
        imp = self.recevoir_avec({"titre": "Africa", "instrument": "Saxophone alto"})
        self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
        adresse = reverse("importation:verifier", args=[imp.uuid])
        self.assertNotContains(self.client.get(adresse), "corrigé depuis")
        self.corriger(imp, {"instrument": "Tuba", "transposition": "", "cle": "fa"})
        completes = {complete["champ"]: complete for complete in indications.pour_affichage(imp)["completes"]}
        self.assertEqual(completes["Titre"], {"champ": "Titre", "valeur": "Africa"})
        self.assertEqual(completes["Instrument"], {"champ": "Instrument", "valeur": "Saxophone alto", "corrige": True})
        self.assertContains(self.client.get(adresse), "Instrument « Saxophone alto » (corrigé depuis)")

    def test_un_instrument_renomme_reste_le_meme(self):
        """La proposition montre son nom actuel : ce n'est pas une correction."""
        imp = self.recevoir_avec({"instrument": "Saxophone alto", "verifie": True})
        autre = self.recevoir_avec({"instrument": "Saxophone alto"}, graine=2)
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        self.analyser(autre, [oeuvre_du_fichier()], [segment_vide(0, 0)])
        sax = Instrument.objects.get(nom="Saxophone alto")
        sax.nom, sax.synonymes = "Saxo alto", [*sax.synonymes, "Saxophone alto"]
        sax.save()
        self.assertEqual(lectures.ce_que_ferait(imp)["indications"]["propose"], "indique")
        self.assertFalse(any("corrige" in complete for complete in lectures.ce_que_ferait(autre)["indications"]["completes"]))

    def test_un_ecart_note_avant_ce_calcul_se_montre_aussi(self):
        """Écarts d'une version plus ancienne : ni « coupes », ni œuvre concernée."""
        imp = self.recevoir_avec({"titre": "Rosanna"})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        imp.indications["ecarts"] = [{"champ": "titre", "lu": "Marche des Volontaires", "indique": "Rosanna", "debut": None, "fin": None}]
        self.assertEqual(self.montre(imp), [{"champ": "Titre", "propose": "lu"}])

    def analyse_impossible(self, verifie, graine):
        """L'import en erreur, et la proposition de secours corrigée par la personne (le JavaScript met la confiance à 1)."""
        imp = self.recevoir_avec(
            {"titre": "Africa", "compositeur": "Toto", "instrument": "Tuba", "libelle": "Basse du fond", "verifie": verifie}, graine=graine
        )
        with reconnaissance_simulee(None, None, erreur=RuntimeError("panne")), self.assertLogs("importation.services", "ERROR"):
            with self.assertRaises(RuntimeError):
                services.analyser(imp)
        corrigee = self.client.get(reverse("importation:verifier", args=[imp.uuid])).context["donnees"]["proposition"]
        corrigee["segments"][0].update(pupitre="2", confiance=1)
        return imp, corrigee

    def test_la_validation_demandee_apres_une_analyse_impossible_garde_aussi_la_trace(self):
        """Si elle échoue, l'import attend de nouveau, avec cette proposition."""
        imp, corrigee = self.analyse_impossible(True, 1)
        services.demander_validation(Import.objects.get(pk=imp.pk), corrigee, par=self.compte, via="web")
        imp.refresh_from_db()
        self.assertIn("libelle", imp.indications["completes"])

    def test_apres_une_analyse_impossible_ce_qui_vient_de_claude_reste_dit(self):
        """La page complète la proposition de secours ; corrigée puis reprise sans analyse, elle garde la trace."""
        creer_oeuvre("Africa", compositeur="Toto")
        for graine, verifie in enumerate((True, False), 1):
            with self.subTest(verifie=verifie):
                imp, corrigee = self.analyse_impossible(verifie, graine)
                self.assertFalse(self.enregistrer(imp, corrigee)["sur"])
                self.client.post(reverse("importation:reprendre", args=[imp.uuid]))
                imp.refresh_from_db()
                self.assertEqual((imp.etat, imp.proposition["segments"][0]["pupitre"]), (Import.Etat.A_VERIFIER, "2"))
                self.assertIn("libelle", imp.indications["completes"])
                self.assertFalse(services.est_sur(imp, seuil=0.0))
                self.assertContains(self.client.get(reverse("importation:verifier", args=[imp.uuid])), "Libellé « Basse du fond »")


class UnePartieTests(EnvoisDeClaude, TestCase):
    """« une_partie » : tout le fichier est une seule partie, quoi qu'en ait fait le découpage automatique."""

    def decoupage(self, imp):
        return [(ecart["lu"], ecart["indique"], propose) for ecart, propose in ecarts_et_propose(imp) if ecart["champ"] == "decoupage"]

    def test_une_partie_de_deux_pages_coupee_en_deux(self):
        imp = self.recevoir_avec({"une_partie": True}, pages=2)
        self.analyser(
            imp, [oeuvre_proposee(), oeuvre_proposee("o2", "Trio", compositeur="")],
            [segment_propose(0, 0), segment_vide(1, 1, oeuvre="o2")], {0: etiquette("Clarinette", 0.97)},
        )  # fmt: skip
        [segment], [oeuvre] = imp.proposition["segments"], imp.proposition["oeuvres"]
        self.assertEqual((segment["debut"], segment["fin"], segment["oeuvre"]), (0, 1, oeuvre["cle"]))
        self.assertEqual((segment["instrument"], segment["pupitre"], oeuvre["titre"]), ("Clarinette", "1", "Marche des Volontaires"))
        self.assertEqual(self.decoupage(imp), [(
            "2 parties dans 2 œuvres (« Marche des Volontaires » – Louis Ganne, « Trio ») : page 1 (Clarinette en Si♭ 1), page 2",
            "une seule partie : pages 1 à 2", "indique",
        )])
        self.assertFalse(services.est_sur(imp, seuil=0.0))
        services.verifier_proposition(imp.proposition, imp.nb_pages)

    def test_un_conducteur_en_morceaux_avec_des_pages_ecartees_et_blanches(self):
        imp = self.recevoir_avec({"une_partie": True}, pages=6)
        analyse = {2: {"type": "vide", "portees": None}}
        with reconnaissance_simulee(
            analyse_ecrite(6, analyse),
            proposition(segments=[
                segment_propose(0, 0), segment_vide(1, 1, type="conducteur", confiance=0.95),
                segment_vide(3, 4, type="conducteur", confiance=0.95),
                segment_vide(5, 5, type="conducteur", ecarte=True, copie_de=1),
            ]),
        ):  # fmt: skip
            services.analyser(imp)
        imp.refresh_from_db()
        [segment] = imp.proposition["segments"]
        self.assertEqual((segment["debut"], segment["fin"], segment["ecarte"], segment["copie_de"]), (0, 5, False, None))
        # Trois pages de conducteur, une page prise pour une partie : c'est un conducteur, donc sans instrument.
        self.assertEqual((segment["type"], segment["instrument"], segment["pupitre"]), ("conducteur", None, ""))
        self.assertEqual(
            self.decoupage(imp),
            [(
                "4 parties : page 1 (Clarinette en Si♭ 1), page 2 (Conducteur), pages 4 à 5 (Conducteur), page 6 (Conducteur, écartée) ; "
                "page 3 laissée de côté",
                "une seule partie : pages 1 à 6", "indique",
            )],
        )

    def test_le_titre_lu_sur_une_page_suivante_est_garde(self):
        """La première page ne dit pas le titre : le nom du fichier ne passe pas avant ce qui est lu sur la deuxième."""
        marche = creer_oeuvre("Marche des Volontaires", compositeur="Louis Ganne")
        partie = creer_partie(marche, "Clarinette", transposition="sib", cle="sol", pupitre="1")
        imp = self.recevoir_avec({"une_partie": True}, "scan 0012.pdf", dossier=None, pages=2)
        self.analyser_pour_de_vrai(
            imp,
            {
                0: {"debut_probable": 0.9},
                1: {
                    "debut_probable": 0.9, "titre": "Marche des Volontaires", "compositeur": "Louis Ganne",
                    "instrument": etiquette("Clarinette", 0.97, transposition="sib"),
                },
            },
        )  # fmt: skip
        [segment], [oeuvre] = imp.proposition["segments"], imp.proposition["oeuvres"]
        self.assertEqual((oeuvre["titre"], oeuvre["compositeur"], oeuvre["existante"]), ("Marche des Volontaires", "Louis Ganne", str(marche.uuid)))
        self.assertEqual((segment["oeuvre"], segment["debut"], segment["fin"], segment["remplace"]), (oeuvre["cle"], 0, 1, str(partie.uuid)))
        self.assertEqual(
            self.decoupage(imp)[0][0],
            "2 parties dans 2 œuvres (« Scan 0012 », « Marche des Volontaires » – Louis Ganne) : page 1, page 2 (Clarinette en Si♭ 1)",
        )

    def test_l_instrument_lu_avec_confiance_passe_avant_une_lecture_douteuse(self):
        imp = self.recevoir_avec({"une_partie": True}, "scan.pdf", dossier=None, pages=2)
        self.analyser_pour_de_vrai(
            imp,
            {
                0: {
                    "debut_probable": 0.9, "titre": "Marche des Volontaires",
                    "instrument": etiquette("Alto (cordes)", 0.45, transposition="", cle="ut3", pupitre=""),
                },
                1: {"debut_probable": 0.9, "instrument": etiquette("Saxophone alto", 0.97)},
            },
        )  # fmt: skip
        [segment] = imp.proposition["segments"]
        self.assertEqual((segment["instrument"], segment["transposition"], segment["pupitre"]), ("Saxophone alto", "mib", "1"))
        # L'autre lecture n'est pas perdue sans rien dire.
        self.assertEqual(self.decoupage(imp)[0][0], "2 parties : page 1 (Alto (cordes)), page 2 (Saxophone alto en Mi♭ 1)")

    def test_deja_une_seule_partie_rien_ne_change(self):
        imp = self.recevoir_avec({"une_partie": True}, pages=2)
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 1)], {0: etiquette("Clarinette", 0.97)})
        self.assertEqual((imp.indications["ecarts"], imp.indications["completes"]), ([], []))
        # « couper » vide : l'appli décide elle-même s'il y a des pages doubles à couper (§5.6.8).
        self.assertEqual(imp.proposition["segments"], [{**segment_propose(0, 1), "couper": None}])
        self.assertTrue(services.est_sur(imp))

    def test_une_derniere_page_blanche_reste_dans_la_partie(self):
        imp = self.recevoir_avec({"une_partie": True}, pages=3)
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 1)], {0: etiquette("Clarinette", 0.97)})
        self.assertEqual([(s["debut"], s["fin"]) for s in imp.proposition["segments"]], [(0, 2)])
        self.assertEqual(self.decoupage(imp)[0][0], "1 partie : pages 1 à 2 ; page 3 laissée de côté")

    def test_un_fichier_lu_comme_vide(self):
        imp = self.recevoir_avec({"une_partie": True, "titre": "Africa", "instrument": "Tuba"}, pages=2)
        vides = {0: {"type": "vide", "portees": None}, 1: {"type": "vide", "portees": None}}
        for oeuvres in ([oeuvre_du_fichier()], []):
            with self.subTest(oeuvres=len(oeuvres)):
                with reconnaissance_simulee(analyse_ecrite(2, vides), proposition(oeuvres=oeuvres, segments=[])):
                    imp.etat = Import.Etat.ANALYSE
                    services.analyser(imp)
                imp.refresh_from_db()
                [segment], [oeuvre] = imp.proposition["segments"], imp.proposition["oeuvres"]
                self.assertEqual((segment["debut"], segment["fin"], segment["instrument"], oeuvre["titre"]), (0, 1, "Tuba", "Africa"))
                self.assertEqual(self.decoupage(imp)[0][0], "aucune partie : pages 1 à 2 laissées de côté")
                services.verifier_proposition(imp.proposition, imp.nb_pages)

    def test_avec_verifie_tout_s_applique_a_la_partie_reunie(self):
        """Sans « une_partie », ces valeurs ne seraient que comparées (plusieurs parties)."""
        imp = self.recevoir_avec(
            {"type": "conducteur", "titre": "Rosanna", "compositeur": "", "libelle": "Conducteur réduit", "verifie": True, "une_partie": True},
            pages=3,
        )
        self.analyser(
            imp, [oeuvre_proposee(), oeuvre_proposee("o2", "Coda")], [segment_propose(0, 1), segment_propose(2, 2, oeuvre="o2")],
            {0: etiquette("Clarinette", 0.97)},
        )  # fmt: skip
        [segment], [oeuvre] = imp.proposition["segments"], imp.proposition["oeuvres"]
        self.assertEqual((oeuvre["titre"], oeuvre["compositeur"]), ("Rosanna", ""))
        self.assertEqual((segment["type"], segment["instrument"], segment["libelle"]), ("conducteur", None, "Conducteur réduit"))
        self.assertEqual((segment["debut"], segment["fin"]), (0, 2))

    def test_sans_verifie_la_page_garde_la_main_sur_le_reste(self):
        imp = self.recevoir_avec({"une_partie": True, "titre": "Rosanna", "arrangeur": "Untel"}, pages=2)
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0), segment_propose(1, 1)], {0: etiquette("Clarinette", 0.97)})
        [oeuvre] = imp.proposition["oeuvres"]
        self.assertEqual((oeuvre["titre"], oeuvre["arrangeur"]), ("Marche des Volontaires", "Untel"))
        self.assertEqual([(e["champ"], propose) for e, propose in ecarts_et_propose(imp)], [("decoupage", "indique"), ("titre", "lu")])
        self.client.force_login(creer_compte("lea"))
        page = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        self.assertContains(page, "Découpage : <strong>« 2 parties : page 1, page 2 »</strong> d'après la lecture automatique")
        self.assertContains(page, "une seule partie : pages 1 à 2")
        self.assertContains(page, "Partitions et Claude ne sont pas d'accord sur ce fichier")  # il n'a pas dit avoir lu la page
        self.assertNotContains(page, "La page ne dit pas la même chose")
        self.assertNotContains(page, "Claude a regardé la page")

    def test_les_reglages_des_pages_et_l_uuid_de_la_tablette_sont_gardes(self):
        imp = services.recevoir(
            pdf_partie(2), "Marche.pdf", source=Import.Source.CLAUDE, utilisateur=creer_compte(),
            uuid_partie="6f1c1a52-0d3a-4a53-9d0b-0e4f0c3f1a77", indications=indications.a_garder({"une_partie": True}),
        )  # fmt: skip
        services.traiter_arrivee(imp)
        imp.refresh_from_db()
        analyse = analyse_ecrite(2, {1: {"rotation": 90, "rognage": [0.1, 0.1, 0.9, 0.9], "coupure": 0.5, "seconde_partie": {"nom": "Tuba"}}})
        with reconnaissance_simulee(analyse, proposition(segments=[segment_propose(0, 0), segment_propose(1, 1)])):
            services.analyser(imp)
        imp.refresh_from_db()
        self.assertEqual(imp.analyse["pages"][1]["seconde_partie"], {"nom": "Tuba"})  # tout signal d'une page reste
        services.valider(imp, None, par=creer_compte("lea"), via="web")
        partie = Partie.objects.get()
        self.assertEqual(str(partie.uuid), "6f1c1a52-0d3a-4a53-9d0b-0e4f0c3f1a77")
        self.assertEqual(partie.fichier.nb_pages, 2)
        self.assertEqual((partie.pages[1]["rotation"], partie.pages[1]["rognage_auto"], partie.pages[1]["coupure_auto"]), (90, [0.1, 0.1, 0.9, 0.9], 0.5))

    def test_la_partie_existante_est_celle_du_fichier_entier(self):
        marche = creer_oeuvre("Marche des Volontaires", compositeur="Louis Ganne")
        partie = creer_partie(marche, "Clarinette", transposition="sib", cle="sol", pupitre="1")
        autre = creer_partie(marche, "Tuba", transposition="", cle="", pupitre="")
        imp = self.recevoir_avec({"une_partie": True}, pages=2)
        self.analyser(
            imp, [oeuvre_proposee(existante=str(marche.uuid))],
            [segment_propose(0, 0), segment_propose(1, 1, instrument="Tuba", remplace=str(autre.uuid))], {0: etiquette("Clarinette", 0.97)},
        )  # fmt: skip
        self.assertEqual([s["remplace"] for s in imp.proposition["segments"]], [str(partie.uuid)])

    def test_analyse_impossible_ou_relancee(self):
        imp = self.recevoir_avec({"une_partie": True, "verifie": True, "titre": "Africa"}, pages=2)
        with reconnaissance_simulee(None, None, erreur=RuntimeError("panne")), self.assertLogs("importation.services", "ERROR"):
            with self.assertRaises(RuntimeError):
                services.analyser(imp)
        self.client.force_login(creer_compte("lea"))
        page = self.client.get(reverse("importation:verifier", args=[imp.uuid]))
        self.assertEqual([(s["debut"], s["fin"]) for s in page.context["donnees"]["proposition"]["segments"]], [(0, 1)])
        self.assertNotContains(page, "Découpage")
        # Relancée, l'analyse retrouve les mêmes indications.
        imp.refresh_from_db()
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0), segment_propose(1, 1)])
        self.assertEqual(len(imp.proposition["segments"]), 1)
        self.assertEqual(imp.proposition["oeuvres"][0]["titre"], "Africa")


class LibelleTests(EnvoisDeClaude, TestCase):
    LIBELLE = "Percussions (cymbales, triangle)"

    def test_pris_tel_quel_meme_sans_verifie(self):
        imp = self.recevoir_avec({"libelle": self.LIBELLE})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        self.assertEqual(imp.proposition["segments"][0]["libelle"], self.LIBELLE)
        self.assertEqual((imp.indications["completes"], imp.indications["ecarts"]), (["libelle"], []))
        self.assertFalse(services.est_sur(imp, seuil=0.0))
        self.assertEqual(lectures.ce_que_ferait(imp)["oeuvres"][0]["parties"][0]["libelle"], self.LIBELLE)
        self.client.force_login(creer_compte("lea"))
        self.assertContains(self.client.get(reverse("importation:verifier", args=[imp.uuid])), f"Libellé « {self.LIBELLE} »")
        services.valider(imp, None, par=None, via="web")
        partie = Partie.objects.get()
        self.assertEqual((partie.libelle, partie.fichier.chemin.rpartition("/")[2]), (self.LIBELLE, f"Marche des Volontaires - {self.LIBELLE}.pdf"))

    def test_inutile_s_il_dit_ce_que_l_appli_ecrit_deja(self):
        """Gardé, il resterait faux quand la personne corrige l'instrument."""
        imp = self.recevoir_avec({"libelle": "Clarinette en Si♭ 1"})
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0)], {0: etiquette("Clarinette", 0.97)})
        self.assertEqual(imp.proposition["segments"][0]["libelle"], "")
        self.assertEqual(imp.indications["completes"], [])
        self.assertTrue(services.est_sur(imp))

    def test_plusieurs_parties_il_n_est_a_aucune_et_c_est_dit(self):
        imp = self.recevoir_avec({"libelle": self.LIBELLE}, pages=2)
        self.analyser(imp, [oeuvre_proposee()], [segment_propose(0, 0), segment_propose(1, 1)], {0: etiquette("Clarinette", 0.97)})
        self.assertEqual([s["libelle"] for s in imp.proposition["segments"]], ["", ""])
        self.assertEqual([(e["champ"], e["lu"], e["indique"], propose) for e, propose in ecarts_et_propose(imp)], [("libelle", "", self.LIBELLE, "lu")])
        imp.proposition["segments"][1]["libelle"] = self.LIBELLE  # la personne l'a donné à la bonne partie
        self.assertEqual([propose for _ecart, propose in ecarts_et_propose(imp)], ["indique"])

    def test_deux_libelles_differents_font_deux_parties(self):
        """Même instrument, même œuvre : cymbales et caisse claire ne sont pas deux versions l'une de l'autre."""
        compte, imports = creer_compte("lea"), []
        for numero, libelle in enumerate((self.LIBELLE, "Percussions (caisse claire)", self.LIBELLE), start=1):
            imp = self.recevoir_avec({"titre": "Africa", "instrument": "Percussions", "libelle": libelle, "verifie": True}, f"{numero}.pdf", graine=numero)
            self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
            imports.append(imp)
        services.valider(imports[0], None, par=compte, via="web")
        services.valider(imports[1], None, par=compte, via="web")
        self.assertEqual((Oeuvre.objects.count(), Partie.objects.count()), (1, 2))
        with self.assertRaises(services.PropositionInvalide):  # le même libellé, lui, est la même partie : à choisir
            services.valider(imports[2], None, par=compte, via="web")

    def test_un_libelle_ecrit_autrement_ne_cache_pas_la_meme_partie(self):
        """Même instrument, même pupitre : c'est la même partie, la question « nouvelle version ? » reste posée."""
        compte, imports = creer_compte("lea"), []
        for numero, libelle in enumerate((None, "1re clarinette"), start=1):
            imp = self.recevoir_avec(
                {"titre": "Africa", "instrument": "Clarinette", "pupitre": "1", "libelle": libelle, "verifie": True}, f"{numero}.pdf", graine=numero
            )
            self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
            imports.append(imp)
        self.assertEqual(["a_choisir" in resume for resume in apercu.du_lot(imports)["imports"]], [False, True])
        services.valider(imports[0], None, par=compte, via="web")
        with self.assertRaises(services.PropositionInvalide):
            services.valider(imports[1], None, par=compte, via="web")
        self.assertEqual(Partie.objects.count(), 1)
