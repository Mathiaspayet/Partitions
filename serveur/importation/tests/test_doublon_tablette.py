"""
Envoi de tablette doublon d'un import déjà validé (architecture §6.1, §12.11) : GET /api/v1/imports
renvoie dans doublon_parties les parties actives qui ont déjà ce fichier. Un Fichier de la bibliothèque
est un extrait réécrit : son empreinte n'est jamais celle de l'original, le doublon est donc presque
toujours un autre import, pas un Fichier.
"""
import uuid

from django.db import transaction
from django.test import TestCase

from bibliotheque import corbeille
from bibliotheque import parties as module_parties
from bibliotheque.models import Partie
from bibliotheque.tests.outils import creer_compte, creer_fichier
from synchro.tests.outils import AvecTablette

from importation import services
from importation.models import Import
from importation.tests.test_services_outils import ImportsDEssai, pdf_partie, proposition, segment_propose


class DoublonDUnImportValideTests(AvecTablette, ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha")
        self.contenu = pdf_partie(2, titre="Défilé", graine=41)
        # Camille importe « Defile.pdf » par le site et le valide : une partie.
        premier = self.recevoir_et_ranger(self.contenu, "Defile.pdf", utilisateur=self.camille)
        premier.proposition = proposition(segments=[segment_propose(0, 1)])
        premier.etat = Import.Etat.A_VERIFIER
        premier.save()
        services.executer_validation(premier, par=self.camille, via="web")
        premier.refresh_from_db()
        self.assertEqual(premier.etat, Import.Etat.VALIDE)
        self.premier = premier
        self.partie = Partie.objets_actifs.get(uuid=premier.parties[0])

    def envoi_de_sacha(self):
        """Sacha reçoit le même PDF par messagerie et le partage vers Partitions sur sa tablette."""
        imp = services.recevoir(self.contenu, "Defile.pdf", source=Import.Source.APPLI, utilisateur=self.sacha,
                                uuid=uuid.uuid4(), uuid_partie=uuid.uuid4())
        services.traiter_arrivee(imp)
        imp.refresh_from_db()
        return imp

    def etat_vu_par_la_tablette(self, imp):
        jeton, _donnees = self.appairer(self.sacha)
        reponse = self.api("GET", "imports", jeton, requete=f"uuids={imp.uuid}")
        self.assertEqual(reponse.status_code, 200, reponse.content)
        return reponse.json()["imports"][0]

    def test_doublon_parties_de_l_import_valide(self):
        imp = self.envoi_de_sacha()
        self.assertEqual(imp.etat, Import.Etat.ECARTE)
        self.assertIsNone(imp.doublon_de_id)
        self.assertEqual(imp.doublon_import, self.premier)
        etat = self.etat_vu_par_la_tablette(imp)
        self.assertEqual(etat["etat"], "ecarte")
        self.assertEqual(etat["doublon_parties"], [str(self.partie.uuid)])

    def test_nouvelle_version_suivie_et_corbeille_ignoree(self):
        imp = self.envoi_de_sacha()
        nouvelle = module_parties.remplacer_partie(self.partie, creer_fichier(nb_pages=2), par=self.camille, via="web")
        self.assertEqual(services.parties_du_doublon(imp), [str(nouvelle.uuid)], "La version courante.")
        with transaction.atomic():
            corbeille.deplacer_dans_la_corbeille(nouvelle)
        self.assertEqual(self.etat_vu_par_la_tablette(imp)["doublon_parties"], [])
