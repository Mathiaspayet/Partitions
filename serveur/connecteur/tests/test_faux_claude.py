"""
Essai de bout en bout : le « faux Claude » (faux_claude.py) contre un vrai serveur HTTP lancé par
Django, avec une bibliothèque d'essai (une œuvre, une partie, deux imports à vérifier). Plus trois
parcours réels : une setlist changée sur le site pendant que Claude attend (CC-01), les imports
d'hier derrière plus de 50 imports en attente (CC-02), et une formation créée avec ses pupitres.
"""
import datetime

from django.test import LiveServerTestCase
from django.utils import timezone

from bibliotheque import setlists
from bibliotheque.models import Ensemble, Historique, Oeuvre, Setlist
from bibliotheque.tests.outils import MOT_DE_PASSE, creer_compte, creer_ensemble, creer_oeuvre, creer_pupitre
from importation.tests.test_services_outils import ImportsDEssai, pdf_partie

from ..models import JetonOAuth
from . import faux_claude


class FauxClaudeTests(ImportsDEssai, LiveServerTestCase):
    # Les instruments viennent d'une migration : les remettre après chaque test (base vidée).
    serialized_rollback = True

    def test_parcours_complet(self):
        camille = creer_compte("camille")
        harmonie = creer_ensemble("Harmonie")
        creer_pupitre(harmonie, camille, "Clarinette")
        creer_oeuvre("Marche des Volontaires", compositeur="Louis Ganne")
        self.import_a_verifier()
        self.import_a_verifier(pdf_partie(2, graine=5), nom="Autre.pdf")
        titres = list(Oeuvre.objects.values_list("titre", "revision"))
        lignes = []
        essayes = faux_claude.parcours(self.live_server_url, "camille", MOT_DE_PASSE, journal=lignes.append)
        self.assertGreaterEqual(essayes, 10)
        self.assertIn("  Faux Claude : tout est bon.", lignes)
        self.assertEqual(JetonOAuth.objects.get().utilisateur, camille)
        # Rien n'a changé dans la bibliothèque : seules la connexion et l'autorisation sont tracées.
        self.assertEqual(list(Oeuvre.objects.values_list("titre", "revision")), titres)
        self.assertEqual(list(Historique.objects.values_list("action", flat=True)), ["autoriser_claude"])

    def test_mauvais_mot_de_passe(self):
        creer_compte("camille")
        with self.assertRaises(faux_claude.Echec):
            faux_claude.parcours(self.live_server_url, "camille", "mauvais", journal=lambda _ligne: None)
        self.assertFalse(JetonOAuth.objects.exists())


class ParcoursEcrituresTests(ImportsDEssai, LiveServerTestCase):
    serialized_rollback = True

    def test_setlist_changee_sur_le_site_pendant_que_claude_attend(self):
        camille = creer_compte("camille")
        marche = creer_oeuvre("Marche des Volontaires")
        valse = creer_oeuvre("Valse lente")
        setlist = setlists.enregistrer_setlist(
            {"titre": "Fête de la musique", "elements": [{"type": "oeuvre", "oeuvre": str(marche.uuid)}]},
            par=camille, via="web",
        )
        lignes = []
        session = faux_claude.connecter(self.live_server_url, "camille", MOT_DE_PASSE, journal=lignes.append)
        faux_claude.parcours_setlist_changee_entre_temps(session, str(setlist.uuid), str(valse.uuid), journal=lignes.append)
        setlist = Setlist.objects.get(pk=setlist.pk)
        self.assertEqual([e["type"] for e in setlist.elements], ["oeuvre", "pause", "oeuvre"])
        self.assertEqual(setlist.elements[1]["texte"], "Pause du site")
        self.assertEqual(setlist.elements[2]["oeuvre"], str(valse.uuid))
        # Une seule écriture de Claude (la seconde), après celle du site : rien d'écrasé.
        ecritures = list(Historique.objects.filter(objet_uuid=setlist.uuid, action="modifier").order_by("id").values_list("via", flat=True))
        self.assertEqual(ecritures, ["web", "claude"])

    def test_nouvelle_formation_et_pupitres(self):
        creer_compte("camille")
        session = faux_claude.connecter(self.live_server_url, "camille", MOT_DE_PASSE, journal=lambda _ligne: None)
        fiche = faux_claude.parcours_nouvelle_formation(session, "Harmonie de l'Écluse", "camille")
        ensemble = Ensemble.objets_actifs.get()
        self.assertEqual((str(ensemble.uuid), ensemble.nom, ensemble.type), (fiche["uuid"], "Harmonie de l'Écluse", "harmonie"))
        self.assertEqual({ligne.via for ligne in Historique.objects.filter(objet_type__in=["ensemble", "pupitre"])}, {"claude"})

    def test_imports_d_hier_derriere_plus_de_50_en_attente(self):
        creer_compte("camille")
        contenu = pdf_partie(2)
        il_y_a_une_semaine = timezone.now() - datetime.timedelta(days=7)
        for numero in range(52):
            imp = self.import_a_verifier(contenu, nom=f"Archive {numero:02d}.pdf")
            imp.cree_le = il_y_a_une_semaine + datetime.timedelta(minutes=numero)
            imp.save(update_fields=["cree_le"])
        hier = timezone.localdate() - datetime.timedelta(days=1)
        scan = self.import_a_verifier(contenu, nom="Scan d'hier.pdf")
        scan.cree_le = timezone.make_aware(datetime.datetime.combine(hier, datetime.time(15, 0)))
        scan.save(update_fields=["cree_le"])
        lignes = []
        session = faux_claude.connecter(self.live_server_url, "camille", MOT_DE_PASSE, journal=lignes.append)
        d_hier = faux_claude.parcours_imports_d_hier(session, hier.isoformat(), journal=lignes.append)
        self.assertEqual([i["uuid"] for i in d_hier["imports"]], [str(scan.uuid)])
