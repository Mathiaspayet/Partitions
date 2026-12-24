"""Parties montrées dans une formation (architecture §7.4) : contrat partagé avec Kotlin, et objets de la base."""
import json
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from bibliotheque import familles
from bibliotheque.models import Instrument

from .outils import creer_oeuvre, creer_partie


class FamillesContratTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = json.loads((Path(settings.PARTITIONS_CONTRATS) / "familles.json").read_text(encoding="utf-8"))
        cls.instruments = {element["uuid"]: element for element in cls.contrat["instruments"]}

    def cas(self, nom):
        for cas in self.contrat[nom]:
            with self.subTest(cas=cas.get("nom") or cas["instrument"]):
                yield cas

    def test_contrat_bien_rempli(self):
        for nom, minimum in (("noms_courts", 8), ("mes_groupes", 6), ("mes_instruments", 3), ("groupes_choisis", 6), ("parties_montrees", 30)):
            self.assertGreaterEqual(len(self.contrat[nom]), minimum, nom)
        noms = [cas["nom"] for cas in self.contrat["parties_montrees"]]
        self.assertEqual(len(noms), len(set(noms)))

    def test_noms_courts(self):
        for cas in self.cas("noms_courts"):
            self.assertEqual(familles.nom_court(self.instruments[cas["instrument"]], self.instruments), cas["attendu"])

    def test_groupes_presents(self):
        for cas in self.cas("groupes_presents"):
            self.assertEqual(familles.groupes_presents(cas["parties"], self.instruments), cas["attendu"])

    def test_mes_groupes(self):
        for cas in self.cas("mes_groupes"):
            self.assertEqual(
                familles.mes_groupes(cas["pupitres"], self.instruments, cas["utilisateur"], cas["ensemble"]), cas["attendu"]
            )

    def test_mes_instruments(self):
        for cas in self.cas("mes_instruments"):
            for pupitres in (cas["pupitres"], cas["pupitres"][::-1]):
                self.assertEqual(
                    familles.mes_instruments(pupitres, self.instruments, cas["utilisateur"], cas["ensemble"]), cas["attendu"]
                )

    def test_groupes_choisis(self):
        for cas in self.cas("groupes_choisis"):
            self.assertEqual(familles.groupes_choisis(cas["choix"], cas["miens"], cas["presents"]), cas["attendu"])

    def test_parties_montrees(self):
        for cas in self.cas("parties_montrees"):
            # Le résultat ne dépend pas de l'ordre dans lequel la base donne les parties.
            for parties in (cas["parties"], cas["parties"][::-1]):
                montrees = familles.parties_montrees(
                    parties, self.instruments, cas["groupes"], cas["ma_partie"], cas.get("mes_instruments", ())
                )
                self.assertEqual(montrees, cas["attendu"])

    def test_un_instrument_a_la_corbeille_ne_bloque_pas_les_noms_courts(self):
        autre = {"uuid": "x", "nom": "Bari", "groupe": "Saxophones", "ordre": 1}
        alto = next(i for i in self.instruments.values() if i["nom"] == "Saxophone alto")
        self.assertEqual(familles.nom_court(alto, {**self.instruments, "x": autre}), "Saxophone alto")
        self.assertEqual(familles.nom_court(alto, {**self.instruments, "x": {**autre, "supprime": True}}), "Alto")


class FamillesDeLaBaseTests(TestCase):
    def test_les_objets_de_la_base(self):
        oeuvre = creer_oeuvre("Africa")
        creer_partie(oeuvre, type="conducteur", ordre=0)
        creer_partie(oeuvre, "Trompette", pupitre="1", ordre=10)
        tenor = creer_partie(oeuvre, "Saxophone ténor", transposition="sib", ordre=20)
        alto = creer_partie(oeuvre, "Saxophone alto", transposition="mib", pupitre="1", ordre=30)
        instruments = familles.donnees_instruments(Instrument.objects.all())
        parties = [familles.donnees_partie(partie) for partie in oeuvre.parties.all()]
        self.assertEqual(familles.groupes_presents(parties, instruments), ["Saxophones", "Trompettes"])
        self.assertEqual(
            familles.parties_montrees(parties, instruments, ["Saxophones"], str(tenor.uuid)),
            {
                "ma_partie": str(tenor.uuid),
                "parties": [
                    {"uuid": str(tenor.uuid), "libelle": "Ténor", "mienne": True},
                    {"uuid": str(alto.uuid), "libelle": "Alto 1", "mienne": False},
                ],
                "total": 4,
            },
        )

    def test_familles_des_instruments_de_depart(self):
        groupes = {}
        for nom, groupe in Instrument.objects.values_list("nom", "groupe"):
            groupes.setdefault(groupe, []).append(nom)
        self.assertEqual(len(groupes["Saxophones"]), 6)
        self.assertEqual(len(groupes["Clarinettes"]), 5)
        self.assertIn("Cor", groupes[""])
        self.assertIn("Piano", groupes[""])
        # Une famille n'a jamais le nom d'un instrument qui n'en fait pas partie.
        for instrument in Instrument.objects.filter(groupe=""):
            self.assertNotIn(instrument.nom, groupes)
