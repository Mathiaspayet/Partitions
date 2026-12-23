"""
Le calcul des droits quand beaucoup de comptes ont des setlists (§4.7) : ce que montrent les setlists de chacun n'est
lu qu'une fois par opération (droits.LectureCommune), et le résultat est celui de la règle, appliquée mot à mot.
"""
import random
import uuid

from django.db import connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from bibliotheque import droits
from bibliotheque.models import Oeuvre, Partie, Repertoire, Setlist
from comptes.models import EtatCompte
from comptes.services import changer_compte
from importation.models import Import

from .outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie


def element(objet):
    if isinstance(objet, Oeuvre):
        return {"cle": uuid.uuid4().hex, "type": "oeuvre", "oeuvre": str(objet.uuid)}
    return {"cle": uuid.uuid4().hex, "type": "fichier", "import": str(objet.uuid), "titre": objet.nom_origine}


class Regle:
    """La règle du §4.7 telle qu'elle est écrite, sans souci du coût : une question, un compte, un objet."""

    def __init__(self, etats, setlists):
        self.etats, self.setlists = etats, setlists

    def est_administrateur(self, compte_pk):
        return compte_pk in self.etats and self.etats[compte_pk].administrateur

    def recoit(self, etat, setlist):
        if setlist.ensemble_id is not None:
            return etat.formations.filter(pk=setlist.ensemble_id).exists()
        return etat.partage_avec.filter(utilisateur=setlist.proprietaire_id).exists()

    def sans_aide(self, etat, objet):
        """Par ses formations, par un administrateur, ou parce qu'il l'a ajouté."""
        moi = etat.utilisateur_id
        if isinstance(objet, Oeuvre):
            lignes = Repertoire.objects.filter(oeuvre=objet, supprime=False).values_list("ensemble", flat=True)
            if objet.cree_par_id == moi or Partie.objects.filter(oeuvre=objet, cree_par=moi, supprime=False).exists():
                return True
            if set(lignes) & set(etat.formations.values_list("pk", flat=True)):
                return True
        elif objet.utilisateur_id == moi:
            return True
        return any(
            self.cite(s, objet) and self.recoit(etat, s) and (s.proprietaire_id is None or self.est_administrateur(s.proprietaire_id))
            for s in self.setlists
        )

    def cite(self, setlist, objet):
        return any(str(objet.uuid) in (e.get("oeuvre"), e.get("import")) for e in setlist.elements)

    def voit(self, compte, objet):
        etat = self.etats.get(compte.pk)
        if etat is None or not compte.is_active:
            return False
        if etat.administrateur or self.sans_aide(etat, objet):
            return True
        for setlist in self.setlists:
            auteur = self.etats.get(setlist.proprietaire_id)
            if setlist.proprietaire_id != compte.pk and self.cite(setlist, objet) and self.recoit(etat, setlist):
                if auteur is not None and self.sans_aide(auteur, objet):
                    return True
        return False


class ResultatTests(TestCase):
    def tirer_au_sort(self, hasard):
        comptes = [creer_compte(administrateur=hasard.random() < 0.25) for _ in range(5)]
        etats = [EtatCompte.de(compte) for compte in comptes]
        formations = [creer_ensemble(f"Formation {i}") for i in range(3)]
        for etat in etats:
            etat.formations.add(*[f for f in formations if hasard.random() < 0.4])
            etat.partage_avec.add(*[autre for autre in etats if autre.pk != etat.pk and hasard.random() < 0.25])
        if hasard.random() < 0.3:
            comptes[0].is_active = False
            comptes[0].save()
        if hasard.random() < 0.3:
            etats[1].delete()  # un compte sans rôle

        def quelqu_un():
            return hasard.choice([*comptes, None])

        objets = []
        for i in range(8):
            oeuvre = creer_oeuvre(f"Morceau {i}", cree_par=quelqu_un() if hasard.random() < 0.3 else None)
            if hasard.random() < 0.3:
                creer_partie(oeuvre, "Trompette", cree_par=quelqu_un())
            if hasard.random() < 0.3:
                Repertoire(ensemble=hasard.choice(formations), oeuvre=oeuvre).save()
            objets.append(oeuvre)
        objets += [Import.objects.create(nom_origine=f"{i}.pdf", source="web", utilisateur=quelqu_un()) for i in range(3)]
        for i in range(7):
            setlist = Setlist(titre=f"Setlist {i}", ensemble=hasard.choice([*formations, None, None]), proprietaire=quelqu_un())
            setlist.elements = [element(objet) for objet in hasard.sample(objets, 4)]
            setlist.save()
        return comptes, objets

    def test_la_regle_est_appliquee_mot_a_mot(self):
        """Droits, formations, partages et setlists tirés au hasard (toujours les mêmes) ; lus seuls, puis ensemble."""
        for graine in range(12):
            with transaction.atomic():
                self.comparer(graine)
                transaction.set_rollback(True)  # le tirage suivant repart de rien

    def comparer(self, graine):
        comptes, objets = self.tirer_au_sort(random.Random(graine))
        etats = {etat.utilisateur_id: etat for etat in EtatCompte.objects.all()}
        regle = Regle(etats, list(Setlist.objets_actifs.all()))
        commun = droits.LectureCommune()
        for i, compte in enumerate(comptes):
            attendus = {objet for objet in objets if regle.voit(compte, objet)}
            for regard in (droits.Regard(compte), droits.Regard(compte, commun=commun)):
                vus = {objet for objet in objets if regard.est_visible(objet)}
                self.assertEqual(vus, attendus, f"tirage {graine}, compte {i}")


class CoutTests(TestCase):
    """Douze comptes en partage, chacun avec ses setlists : le cas le plus chargé (12 comptes au plus)."""

    @classmethod
    def setUpTestData(cls):
        hasard = random.Random(1)
        cls.admin = creer_compte("administrateur")
        cls.utilisateurs = [creer_compte(administrateur=False) for _ in range(11)]
        cls.formations = [creer_ensemble(f"Formation {i}") for i in range(3)]
        etats = [EtatCompte.de(compte) for compte in (cls.admin, *cls.utilisateurs)]
        for etat in etats:
            etat.partage_avec.add(*[autre for autre in etats if autre.pk != etat.pk])
            etat.formations.add(cls.formations[0], hasard.choice(cls.formations[1:]))
        cls.oeuvres = [creer_oeuvre(f"Morceau {i}", cree_par=cls.admin) for i in range(20)]
        for i, oeuvre in enumerate(cls.oeuvres[:15]):
            Repertoire(ensemble=cls.formations[i % 3], oeuvre=oeuvre).save()
        for i in range(30):
            setlist = Setlist(titre=f"Setlist {i}", ensemble=[*cls.formations, None][i % 4], proprietaire=etats[i % 12].utilisateur)
            setlist.elements = [element(oeuvre) for oeuvre in hasard.sample(cls.oeuvres, 6)]
            setlist.save()

    def assertAuPlus(self, nombre, geste):
        with CaptureQueriesContext(connection) as requetes:
            geste()
        self.assertLessEqual(len(requetes), nombre)

    def test_le_cout_suit_le_nombre_de_comptes_et_non_son_carre(self):
        """Ces nombres ne dépendent pas de celui des œuvres. Relu pour chaque lecteur, l'auteur coûtait dix fois plus."""
        self.assertAuPlus(40, lambda: Repertoire(ensemble=self.formations[0], oeuvre=self.oeuvres[-1]).save())
        self.assertAuPlus(80, lambda: droits.fermer_formation(self.utilisateurs[0], self.formations[0]))
        self.assertAuPlus(100, lambda: changer_compte(self.utilisateurs[1], par=self.admin, partage_avec=[]))
        self.assertAuPlus(20, lambda: list(droits.visibles(self.utilisateurs[2], Oeuvre)))
