"""
Les indications jointes à un fichier envoyé par Claude (titre, instrument... lus dans un nom de dossier ou
de fichier) : elles complètent ce que la page ne dit pas, ne remplacent jamais ce qu'elle dit, et
n'autorisent aucune validation sans vérification.
"""
from django.test import TestCase
from django.urls import reverse

from bibliotheque.models import Ensemble, Instrument, Oeuvre, Partie
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie

from importation import indications, services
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

    def test_autres_refus(self):
        cas = [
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
        self.assertContains(page, "une seule œuvre")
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
