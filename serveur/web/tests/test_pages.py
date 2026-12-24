"""
Pages web (§8.1, §8.3) : chaque page s'ouvre, et chaque action écrit par les fonctions partagées
(révision, historique, corbeille) sans jamais rien effacer.
"""
import json
import re

from django.test import TestCase
from django.urls import reverse

from bibliotheque.models import ChoixPartie, Favori, Historique, Oeuvre, Partie, Pupitre, Reglage, Repertoire, Setlist, Tache
from bibliotheque.setlists import enregistrer_setlist
from bibliotheque.tests.outils import (
    DossiersTemporaires,
    creer_compte,
    creer_ensemble,
    creer_fichier,
    creer_oeuvre,
    creer_partie,
    creer_pupitre,
    instrument,
)


def ordre_affiche(html):
    """Les clés des éléments telles que la liste rendue les montre (attribut data-ordre-affiche de #elements)."""
    trouve = re.search(r'<section id="elements"[^>]*data-ordre-affiche="([^"]*)"', html)
    if trouve is None:
        raise AssertionError("La liste des éléments ne dit pas l'ordre qu'elle affiche (data-ordre-affiche).")
    return json.loads(trouve.group(1).replace("&quot;", '"'))


def ecritures_repertoire(formation, oeuvre, par):
    from web import ecritures

    ecritures.mettre_au_repertoire(formation, oeuvre, "actuel", par=par)


class Base(DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        # Les deux comptes d'aujourd'hui se partagent leurs annotations (§4.7) : sans partage, pas de livret annoté.
        self.sacha = creer_compte("sacha", partage_avec=[self.camille])
        self.client.force_login(self.camille)
        self.harmonie = creer_ensemble("Harmonie")
        creer_pupitre(self.harmonie, self.camille, "Clarinette", transposition="sib", pupitre="1")
        creer_pupitre(self.harmonie, self.sacha, "Trompette", transposition="sib", pupitre="2")
        self.oeuvre = creer_oeuvre("Africa", compositeur="Toto", duree_secondes=300, genre="Pop")
        self.clarinette = creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1")
        self.trompette = creer_partie(self.oeuvre, "Trompette", transposition="sib", pupitre="2")
        self.oeuvre_sans = creer_oeuvre("Libertango")

    def setlist(self, elements=None):
        return enregistrer_setlist(
            {
                "titre": "Concert de printemps",
                "ensemble": self.harmonie,
                "date": "2099-04-04",
                "elements": elements
                or [
                    {"type": "oeuvre", "oeuvre": str(self.oeuvre.uuid), "note": "Reprise au signe"},
                    {"type": "pause", "texte": "Entracte"},
                    {"type": "oeuvre", "oeuvre": str(self.oeuvre_sans.uuid)},
                ],
            },
            par=self.camille,
            via="web",
        )


class OuvertureDesPagesTests(Base):
    def test_toutes_les_pages_s_ouvrent(self):
        setlist = self.setlist()
        profil = self.camille.profil
        adresses = [
            reverse("web:accueil"),
            reverse("web:bibliotheque"),
            reverse("web:bibliotheque") + "?q=afr&tri=compositeur&mes_parties=1",
            reverse("web:oeuvre", args=[self.oeuvre.uuid]),
            reverse("web:partie_remplacer", args=[self.clarinette.uuid]),
            reverse("web:exporter_annote", args=[self.clarinette.uuid]),
            reverse("web:livret_oeuvre", args=[self.oeuvre.uuid, profil.uuid]),
            reverse("web:ensembles"),
            reverse("web:ensemble", args=[self.harmonie.uuid]),
            reverse("web:setlists"),
            reverse("web:setlist", args=[setlist.uuid]),
            reverse("web:livret", args=[setlist.uuid, self.sacha.profil.uuid]),
            reverse("web:manquants"),
            reverse("web:reglages"),
            reverse("web:corbeille"),
            reverse("web:historique"),
            reverse("web:aide"),
            reverse("web:aide_sujet", args=["scene"]),
        ]
        for adresse in adresses:
            with self.subTest(adresse=adresse):
                self.assertEqual(self.client.get(adresse).status_code, 200)

    def test_bibliotheque_recherche_et_partiel_htmx(self):
        page = self.client.get(reverse("web:bibliotheque"), {"q": "toto"})
        self.assertContains(page, "Africa")
        self.assertNotContains(page, "Libertango")
        self.assertContains(page, f"/fichiers/{self.clarinette.fichier.sha256}/pages/0.jpg?cadre=titre")
        self.assertContains(page, '<p id="bilan-recherche" aria-live="polite">1 morceau trouvé</p>', html=True)
        partiel = self.client.get(reverse("web:bibliotheque"), {"q": "liber"}, HTTP_HX_REQUEST="true")
        self.assertTemplateUsed(partiel, "web/bibliotheque/_resultats.html")
        self.assertTemplateNotUsed(partiel, "web/base.html")
        self.assertContains(partiel, "Libertango")
        # Le nombre trouvé et celui des filtres sont dans la bande, hors de la zone remplacée.
        self.assertContains(partiel, '<div hx-swap-oob="innerHTML:#bilan-recherche">1 morceau trouvé</div>', html=True)
        self.assertContains(partiel, 'hx-swap-oob="innerHTML:#nb-filtres"')
        self.assertNotContains(page, "hx-swap-oob")

    def test_bibliotheque_retour_du_navigateur(self):
        """Même adresse, deux réponses : « Retour » ne doit jamais montrer les résultats seuls, sans la page."""
        adresse = reverse("web:bibliotheque") + "?q=liber"
        for entetes in ({}, {"HTTP_HX_REQUEST": "true"}):
            self.assertIn("HX-Request", self.client.get(adresse, **entetes)["Vary"])
        # Page que htmx n'a plus en mémoire : il la redemande avec cet en-tête, et il lui faut tout.
        page = self.client.get(adresse, HTTP_HX_REQUEST="true", HTTP_HX_HISTORY_RESTORE_REQUEST="true")
        self.assertTemplateUsed(page, "web/base.html")
        self.assertContains(page, 'value="liber"')

    def test_bibliotheque_filtres_replies_et_poses(self):
        """Le panneau est replié : le bouton dit combien de filtres sont en place, et chacun se retire par un lien."""
        adresse = reverse("web:bibliotheque")
        page = self.client.get(adresse).content.decode()
        self.assertRegex(page, r'<div class="panneau-filtres" id="panneau-filtres" hidden>')
        self.assertNotIn("filtres-poses", page)
        self.assertRegex(page, r'<span id="nb-filtres">\s*</span>')
        for nom in ("q", "formation", "statut", "genre", "instrument", "tri", "mes_parties", "favoris"):
            self.assertIn(f'name="{nom}"', page)
        filtres = f"?q=afr&formation={self.harmonie.uuid}&statut=actuel&genre=&instrument=&tri=duree&mes_parties=1"
        ecritures_repertoire(self.harmonie, self.oeuvre, self.camille)
        page = self.client.get(adresse + filtres)
        self.assertContains(page, "1 morceau trouvé · par durée")
        self.assertRegex(page.content.decode(), r'(?s)<span id="nb-filtres">.*?>3<.*?</span>')
        self.assertContains(page, f'href="{adresse}?q=afr&amp;tri=duree&amp;mes_parties=1"')  # sans la formation ni son statut
        self.assertContains(page, f'href="{adresse}?q=afr&amp;formation={self.harmonie.uuid}&amp;tri=duree&amp;mes_parties=1"')
        self.assertContains(page, f'href="{adresse}?q=afr&amp;formation={self.harmonie.uuid}&amp;statut=actuel&amp;tri=duree"')

    def test_bibliotheque_vignette_sans_page_tacet_et_favori(self):
        Favori(utilisateur=self.camille, oeuvre=self.oeuvre).save()
        creer_partie(self.oeuvre_sans, "Trompette", transposition="sib")
        ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre_sans, partie=None).save()
        creer_oeuvre("La Balançoire")
        page = self.client.get(reverse("web:bibliotheque"))
        self.assertContains(page, '<a class="miniature" href="' + reverse("web:oeuvre", args=[self.oeuvre.uuid]))
        # La page montrée est la sienne : son libellé n'est pas redit sous le titre, seul le compositeur y est.
        self.assertNotContains(page, "Clarinette 1</span>")
        self.assertContains(page, "etoile-page", count=1)
        self.assertContains(page, '<a class="miniature tacet" href="' + reverse("web:oeuvre", args=[self.oeuvre_sans.uuid]))
        self.assertContains(page, "Tacet · 1 partie")
        self.assertContains(page, '<span class="article">La </span>Balançoire')
        self.assertContains(page, '<a class="miniature sans-page"', count=1)
        self.assertContains(page, "Pas encore de partie")

    def test_filtre_statut_toujours_present(self):
        """Le filtre « Statut au répertoire » existe toujours ; il est désactivé tant qu'aucune formation n'est choisie."""
        page = self.client.get(reverse("web:bibliotheque")).content.decode()
        statut = re.search(r'<select name="statut"[^>]*>', page)
        self.assertIsNotNone(statut)
        self.assertIn("disabled", statut.group(0))
        self.assertIn('<option value="">Par formation</option>', page)
        page = self.client.get(reverse("web:bibliotheque"), {"formation": str(self.harmonie.uuid)}).content.decode()
        statut = re.search(r'<select name="statut"[^>]*>', page)
        self.assertNotIn("disabled", statut.group(0))
        self.assertNotIn("Par formation", page)

    def test_fiche_montre_ma_partie(self):
        page = self.client.get(reverse("web:oeuvre", args=[self.oeuvre.uuid]))
        self.assertEqual(page.context["ma_partie"], self.clarinette)
        self.assertContains(page, "Ma partie")
        self.assertContains(page, reverse("lecteur:partie", args=[self.clarinette.uuid]))

    def test_uuid_illisible_ou_inconnu(self):
        adresse = reverse("web:oeuvre", args=[self.oeuvre.uuid])
        self.assertEqual(self.client.post(adresse, {"action": "corbeille_partie", "partie": "pas-un-uuid"}).status_code, 404)
        self.assertEqual(self.client.post(adresse, {"action": "inconnue"}).status_code, 400)

    def test_aide_inconnue(self):
        self.assertEqual(self.client.get(reverse("web:aide_sujet", args=["inconnu"])).status_code, 404)


class FicheOeuvreTests(Base):
    def adresse(self):
        return reverse("web:oeuvre", args=[self.oeuvre.uuid])

    def test_modifier_la_fiche(self):
        revision = self.oeuvre.revision
        donnees = {
            "action": "modifier", "titre": "Africa", "compositeur": "Toto", "genre": "Pop rock",
            "duree_secondes": "295", "etiquettes_texte": "bis, pop, bis",
        }
        self.assertRedirects(self.client.post(self.adresse(), donnees), self.adresse())
        self.oeuvre.refresh_from_db()
        self.assertEqual(self.oeuvre.genre, "Pop rock")
        self.assertEqual(self.oeuvre.etiquettes, ["bis", "pop"])
        self.assertGreater(self.oeuvre.revision, revision)
        ligne = Historique.objects.filter(objet_uuid=self.oeuvre.uuid, action="modifier").latest("id")
        self.assertEqual(ligne.details["avant"]["genre"], "Pop")

    def test_reprendre_mes_annotations_de_l_ancienne_version(self):
        from bibliotheque import parties
        from bibliotheque.models import Annotation

        trait = {"points": [[0.1, 0.2, 1.0], [0.3, 0.2, 0.8]], "couleur": "#C62828", "epaisseur": 0.003, "opacite": 1.0}
        Annotation(utilisateur=self.camille, partie=self.trompette, page=0, type="trait", donnees=trait).save()
        nouvelle = parties.remplacer_partie(self.trompette, creer_fichier(), par=self.camille, via="web")
        page = self.client.get(self.adresse())
        self.assertContains(page, "Reprendre mon annotation de l'ancienne version")
        reponse = self.client.post(self.adresse(), {"action": "reprendre_annotations", "partie": str(nouvelle.uuid)}, follow=True)
        self.assertContains(reponse, "1 annotation reprise sur la nouvelle version.")
        self.assertEqual(Annotation.objets_actifs.filter(partie=nouvelle, utilisateur=self.camille).count(), 1)
        self.assertNotContains(reponse, "Reprendre mes")
        # Une seconde fois : rien n'est doublé.
        reponse = self.client.post(self.adresse(), {"action": "reprendre_annotations", "partie": str(nouvelle.uuid)}, follow=True)
        self.assertContains(reponse, "Rien à reprendre")
        self.assertEqual(Annotation.objets_actifs.filter(partie=nouvelle).count(), 1)
        # L'ancienne version n'est pas une cible possible.
        reponse = self.client.post(self.adresse(), {"action": "reprendre_annotations", "partie": str(self.trompette.uuid)})
        self.assertEqual(reponse.status_code, 404)

    def test_remettre_une_ancienne_version_en_premier(self):
        from bibliotheque import parties

        nouvelle = parties.remplacer_partie(self.trompette, creer_fichier(), par=self.camille, via="web")
        page = self.client.get(self.adresse())
        self.assertContains(page, "Versions précédentes (1)")
        self.assertContains(page, "En premier : reçu le ")
        self.assertContains(page, 'value="version_en_premier"', count=1)
        envoi = {"action": "version_en_premier", "partie": str(self.trompette.uuid)}
        reponse = self.client.post(self.adresse(), envoi, follow=True)
        self.assertRedirects(reponse, self.adresse() + f"#partie-{self.trompette.uuid}")
        self.assertContains(reponse, "cette version est de nouveau en premier")
        self.assertContains(reponse, f'id="partie-{self.trompette.uuid}"')
        self.assertNotContains(reponse, f'id="partie-{nouvelle.uuid}"')
        # Un PDF disparu du NAS ne se remet pas en premier, et la liste le dit.
        nouvelle.fichier.etat = "manquant"
        nouvelle.fichier.save()
        page = self.client.get(self.adresse())
        self.assertNotContains(page, 'value="version_en_premier"')
        self.assertContains(page, '<span class="texte-danger">Manquant</span>', html=True)
        # Double clic : rien ne change, et la page le dit.
        reponse = self.client.post(self.adresse(), envoi, follow=True)
        self.assertContains(reponse, "Cette version est déjà en premier.")

    def test_un_utilisateur_ne_change_pas_la_version_d_un_autre(self):
        from bibliotheque import parties

        parties.remplacer_partie(self.trompette, creer_fichier(), par=self.camille, via="web")
        self.client.force_login(creer_compte("alex", administrateur=False))
        adresse = self.adresse()
        reponse = self.client.get(adresse)
        if reponse.status_code == 200:  # morceau visible : la liste se lit, le bouton n'y est pas
            self.assertNotContains(reponse, "version_en_premier")
        reponse = self.client.post(adresse, {"action": "version_en_premier", "partie": str(self.trompette.uuid)})
        self.trompette.refresh_from_db()
        self.assertIsNotNone(self.trompette.remplacee_par_id)

    def test_reprendre_quand_les_pages_n_existent_plus(self):
        from bibliotheque import parties
        from bibliotheque.models import Annotation

        trait = {"points": [[0.1, 0.2, 1.0], [0.3, 0.2, 0.8]], "couleur": "#C62828", "epaisseur": 0.003, "opacite": 1.0}
        ancienne = creer_partie(self.oeuvre, "Cor", fichier=creer_fichier(nb_pages=3))
        Annotation(utilisateur=self.camille, partie=ancienne, page=2, type="trait", donnees=trait).save()
        nouvelle = parties.remplacer_partie(ancienne, creer_fichier(nb_pages=1), par=self.camille, via="web")
        # La page 3 n'existe plus : pas de bouton, et un envoi forcé explique pourquoi rien n'est repris.
        self.assertNotContains(self.client.get(self.adresse()), "de l'ancienne version</button>")
        reponse = self.client.post(self.adresse(), {"action": "reprendre_annotations", "partie": str(nouvelle.uuid)}, follow=True)
        self.assertContains(reponse, "repris : vos annotations sont sur des pages qui")
        self.assertFalse(Annotation.objets_actifs.filter(partie=nouvelle).exists())

    def test_reordonner_les_parties(self):
        flute = creer_partie(self.oeuvre, "Flûte", ordre=5)
        page = self.client.get(self.adresse())
        # Dans le menu de chaque partie : rien avant la première, rien après la dernière.
        self.assertContains(page, 'value="deplacer_partie"', count=4)
        self.assertEqual([p.pk for p in page.context["parties"]], [self.clarinette.pk, self.trompette.pk, flute.pk])
        # Monter la flûte : elle passe avant la trompette ; seules les parties déplacées sont réécrites.
        reponse = self.client.post(self.adresse(), {"action": "deplacer_partie", "partie": str(flute.uuid), "sens": "monter"})
        self.assertRedirects(reponse, self.adresse() + f"#partie-{flute.uuid}", fetch_redirect_response=False)
        ordre = list(Partie.objets_actifs.filter(oeuvre=self.oeuvre).order_by("ordre", "id").values_list("pk", flat=True))
        self.assertEqual(ordre, [self.clarinette.pk, flute.pk, self.trompette.pk])
        self.assertEqual(Historique.objects.filter(action="modifier", resume__startswith="Ordre des parties").count(), 2)
        # Déjà en tête : rien ne change.
        self.client.post(self.adresse(), {"action": "deplacer_partie", "partie": str(self.clarinette.uuid), "sens": "monter"})
        self.assertEqual(Historique.objects.filter(action="modifier", resume__startswith="Ordre des parties").count(), 2)
        # Ordre complet (glisser-déposer) ; une partie oubliée reste à la fin.
        self.client.post(self.adresse(), {"action": "ordre_parties", "ordre": [str(self.trompette.uuid), str(self.clarinette.uuid)]})
        ordre = list(Partie.objets_actifs.filter(oeuvre=self.oeuvre).order_by("ordre", "id").values_list("pk", flat=True))
        self.assertEqual(ordre, [self.trompette.pk, self.clarinette.pk, flute.pk])
        self.assertFalse(Tache.objects.filter(type="renommer_fichiers").exists(), "Aucun fichier partagé : rien à ranger.")
        self.assertEqual(self.client.post(self.adresse(), {"action": "deplacer_partie", "partie": "inconnue"}).status_code, 400)

    def test_ordre_d_un_fichier_partage_planifie_le_rangement(self):
        commune = creer_partie(self.oeuvre, "Trompette", fichier=self.trompette.fichier, pupitre="1", ordre=9)
        self.client.post(self.adresse(), {"action": "deplacer_partie", "partie": str(commune.uuid), "sens": "monter"})
        self.assertTrue(Tache.objects.filter(type="renommer_fichiers", etat=Tache.Etat.ATTENTE).exists())

    def test_fiche_invalide_reaffichee(self):
        page = self.client.post(self.adresse(), {"action": "modifier", "titre": ""})
        self.assertEqual(page.status_code, 400)
        self.assertTrue(page.context["ouvrir_fiche"])

    def test_modifier_une_partie_et_son_ordre_de_lecture(self):
        self.clarinette.fichier.nb_pages = 4
        self.clarinette.fichier.save()
        prefixe = f"p{self.clarinette.pk}"
        donnees = {
            "action": "partie", "partie": str(self.clarinette.uuid), f"{prefixe}-type": "partie",
            f"{prefixe}-instrument": str(instrument("Clarinette").pk), f"{prefixe}-transposition": "sib",
            f"{prefixe}-cle": "", f"{prefixe}-pupitre": "1", f"{prefixe}-tonalite": "", f"{prefixe}-libelle": "",
            f"{prefixe}-notes": "", f"{prefixe}-ordre_lecture_texte": "1-3, 2, 4",
        }
        self.client.post(self.adresse(), donnees)
        self.clarinette.refresh_from_db()
        self.assertEqual(self.clarinette.ordre_lecture, [0, 1, 2, 1, 3])
        donnees[f"{prefixe}-ordre_lecture_texte"] = "9"
        page = self.client.post(self.adresse(), donnees)
        self.assertEqual(page.status_code, 400)
        self.assertEqual(page.context["partie_ouverte"], self.clarinette.pk)

    def test_choix_de_partie_tacet_puis_automatique(self):
        adresse = self.adresse()
        commun = {"action": "choix", "compte": self.camille.pk, "ensemble": str(self.harmonie.uuid)}
        self.client.post(adresse, commun | {"partie": str(self.trompette.uuid)})
        choix = ChoixPartie.objets_actifs.get(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=self.harmonie)
        self.assertEqual(choix.partie, self.trompette)
        self.client.post(adresse, commun | {"partie": "tacet"})
        choix.refresh_from_db()
        self.assertIsNone(choix.partie)
        self.client.post(adresse, commun | {"partie": "auto"})
        choix.refresh_from_db()
        self.assertTrue(choix.supprime)  # à la corbeille, jamais effacé
        self.client.post(adresse, commun | {"partie": str(self.clarinette.uuid)})
        self.assertEqual(ChoixPartie.objects.filter(oeuvre=self.oeuvre).count(), 1)  # réactivé, pas doublé

    def test_favori_et_repertoire(self):
        self.client.post(self.adresse(), {"action": "favori", "favori": "1"})
        self.assertTrue(Favori.objets_actifs.filter(utilisateur=self.camille, oeuvre=self.oeuvre).exists())
        self.client.post(self.adresse(), {"action": "favori", "favori": "0"})
        self.assertFalse(Favori.objets_actifs.filter(utilisateur=self.camille, oeuvre=self.oeuvre).exists())
        self.client.post(self.adresse(), {"action": "repertoire", "ensemble": str(self.harmonie.uuid), "statut": "a_travailler"})
        self.assertEqual(Repertoire.objets_actifs.get(oeuvre=self.oeuvre).statut, "a_travailler")
        self.client.post(self.adresse(), {"action": "repertoire", "ensemble": str(self.harmonie.uuid), "statut": "retirer"})
        self.assertFalse(Repertoire.objets_actifs.filter(oeuvre=self.oeuvre).exists())
        self.client.post(self.adresse(), {"action": "repertoire", "ensemble": str(self.harmonie.uuid), "statut": "actuel"})
        self.assertEqual(Repertoire.objects.filter(oeuvre=self.oeuvre).count(), 1)

    def test_corbeille_puis_restauration(self):
        self.client.post(self.adresse(), {"action": "corbeille_partie", "partie": str(self.trompette.uuid)})
        self.trompette.refresh_from_db()
        self.assertTrue(self.trompette.supprime)
        reponse = self.client.post(self.adresse(), {"action": "corbeille"})
        self.assertRedirects(reponse, reverse("web:bibliotheque"))
        self.assertTrue(Oeuvre.objects.get(pk=self.oeuvre.pk).supprime)
        self.assertEqual(self.client.get(self.adresse()).status_code, 404)
        page = self.client.get(reverse("web:corbeille"))
        self.assertContains(page, "Africa")
        self.client.post(reverse("web:corbeille"), {"action": "restaurer", "type": "oeuvre", "uuid": str(self.oeuvre.uuid)})
        self.assertFalse(Oeuvre.objects.get(pk=self.oeuvre.pk).supprime)
        self.assertTrue(Partie.objects.get(pk=self.trompette.pk).supprime)  # mise à la corbeille à part : reste

    def test_vider_la_corbeille_planifie_la_tache_avec_les_lots_vus(self):
        self.client.post(self.adresse(), {"action": "corbeille"})
        lots = self.client.get(reverse("web:corbeille")).context["lots"]
        self.assertEqual(len(lots), 1)
        self.client.post(reverse("web:corbeille"), {"action": "vider", "lots": lots + ["00000000-0000-4000-8000-000000000000"]})
        tache = Tache.objects.get(type="vider_corbeille")
        self.assertEqual(tache.parametres, {"par": self.camille.pk, "lots": lots})
        self.assertFalse(Oeuvre.objects.get(pk=self.oeuvre.pk).supprime is False)  # rien n'est effacé par la page

    def test_remplacer_sans_fichier(self):
        page = self.client.post(reverse("web:partie_remplacer", args=[self.clarinette.uuid]), {})
        self.assertEqual(page.status_code, 200)
        self.assertTrue(page.context["formulaire"].errors)


class FormationsTests(Base):
    def test_creer_une_formation(self):
        reponse = self.client.post(reverse("web:ensembles"), {"nom": "Big band", "type": "big_band", "couleur": "#8E2C48"})
        ensemble = self.harmonie.__class__.objets_actifs.get(nom="Big band")
        self.assertRedirects(reponse, reverse("web:ensemble", args=[ensemble.uuid]))
        self.assertTrue(Historique.objects.filter(objet_uuid=ensemble.uuid, action="creer").exists())

    def test_pupitres_et_repertoire(self):
        adresse = reverse("web:ensemble", args=[self.harmonie.uuid])
        self.client.post(adresse, {"action": "pupitre", "utilisateur": self.camille.pk, "instrument": instrument("Saxophone alto").pk,
                                   "transposition": "mib", "cle": "", "pupitre": "", "principal": "on"})
        pupitre = Pupitre.objets_actifs.get(utilisateur=self.camille, instrument__nom="Saxophone alto")
        self.assertTrue(pupitre.principal)
        self.client.post(adresse, {"action": "retirer_pupitre", "pupitre": str(pupitre.uuid)})
        pupitre.refresh_from_db()
        self.assertTrue(pupitre.supprime)
        self.client.post(adresse, {"action": "ajouter_oeuvre", "oeuvre": str(self.oeuvre_sans.uuid), "statut": "actuel"})
        ligne = Repertoire.objets_actifs.get(ensemble=self.harmonie, oeuvre=self.oeuvre_sans)
        page = self.client.get(adresse)
        self.assertContains(page, "Libertango")
        self.assertContains(page, "pas de partie")
        self.client.post(adresse, {"action": "statut", "ligne": str(ligne.uuid), "statut": "a_travailler"})
        ligne.refresh_from_db()
        self.assertEqual(ligne.statut, "a_travailler")
        # « archive » n'est plus un statut de la formation (chacun archive pour soi) : une vieille page est refusée.
        self.client.post(adresse, {"action": "statut", "ligne": str(ligne.uuid), "statut": "archive"})
        ligne.refresh_from_db()
        self.assertEqual(ligne.statut, "a_travailler")

    def test_archiver(self):
        adresse = reverse("web:ensemble", args=[self.harmonie.uuid])
        self.client.post(adresse, {"action": "archiver", "archive": "1"})
        self.harmonie.refresh_from_db()
        self.assertTrue(self.harmonie.archive)


class SetlistsTests(Base):
    def test_creer_une_setlist(self):
        reponse = self.client.post(reverse("web:setlists"), {"titre": "Bal", "type": "concert", "ensemble": "", "date": "2099-07-14"})
        setlist = Setlist.objets_actifs.get(titre="Bal")
        self.assertRedirects(reponse, reverse("web:setlist", args=[setlist.uuid]))
        self.assertEqual(setlist.proprietaire, self.camille)

    def test_page_d_une_setlist(self):
        setlist = self.setlist()
        page = self.client.get(reverse("web:setlist", args=[setlist.uuid]))
        self.assertContains(page, "Reprise au signe")
        self.assertContains(page, "Entracte")
        self.assertContains(page, "Pas de partie : vous, sacha<", count=1)  # Libertango : dit une fois pour les deux
        self.assertEqual(page.context["etat"]["duree_totale"], 300)
        self.assertContains(page, reverse("web:livret", args=[setlist.uuid, self.sacha.profil.uuid]))
        # La pause n'a pas de numéro : un pictogramme à la place (jamais un « . » seul).
        self.assertContains(page, '<span class="numero sans-numero"><svg', count=1)
        self.assertContains(page, "#i-pause")
        self.assertNotContains(page, '<span class="numero">.</span>')
        self.assertNotContains(page, '<span class="numero"></span>')

    def test_duree_cumulee_ecrite_aux_pauses(self):
        """« 9 min 30 · 18 min 10 depuis le début » : sur la pause et le dernier morceau avant elle, pas ailleurs."""
        ouverture, valse = creer_oeuvre("Ouverture", duree_secondes=520), creer_oeuvre("Valse", duree_secondes=570)

        def morceau(oeuvre):
            return {"type": "oeuvre", "oeuvre": str(oeuvre.uuid)}

        setlist = self.setlist([
            {"type": "pause", "texte": "Accord"},  # rien n'a encore été joué
            morceau(ouverture), morceau(valse), {"type": "pause", "texte": "Entracte"},
            morceau(self.oeuvre), {"type": "texte", "texte": "Discours"}, morceau(self.oeuvre_sans), {"type": "pause", "texte": "Bis"},
            morceau(ouverture),
        ])
        page = self.client.get(reverse("web:setlist", args=[setlist.uuid]))
        self.assertEqual(
            [ligne["depuis_le_debut"] for ligne in page.context["etat"]["elements"]],
            [None, None, 1090, 1090, None, None, None, 1390, None],
        )
        self.assertContains(page, '<span class="nombre">9 min 30</span><span><span class="nombre">18 min 10</span> depuis le début</span>', count=1)
        self.assertContains(page, "18 min 10</span> depuis le début", count=2)
        self.assertContains(page, "23 min 10</span> depuis le début", count=1)
        self.assertContains(page, "depuis le début", count=3)
        # Un seul morceau avant la pause : sa durée suffit, seule la pause le redit.
        page = self.client.get(reverse("web:setlist", args=[self.setlist().uuid]))
        self.assertContains(page, "5 min</span> depuis le début", count=1)

    def test_duree_cumulee_quand_une_duree_manque(self):
        """3 min, un morceau sans durée, 4 min : « au moins 7 min », comme l'en-tête dit « 1 sans durée »."""
        elements = [{"type": "oeuvre", "oeuvre": str(oeuvre.uuid)} for oeuvre in (
            creer_oeuvre("Ouverture", duree_secondes=180), self.oeuvre_sans, creer_oeuvre("Valse", duree_secondes=240),
        )]  # fmt: skip
        pause = {"type": "pause", "texte": "Entracte"}
        page = self.client.get(reverse("web:setlist", args=[self.setlist([elements[0], pause, *elements[1:], pause]).uuid]))
        self.assertContains(page, '<span class="nombre">3 min</span> depuis le début', count=1)
        self.assertNotContains(page, 'au moins <span class="nombre">3 min</span>')
        self.assertContains(page, 'au moins <span class="nombre">7 min</span> depuis le début', count=2)
        self.assertContains(page, "7 min, 1 sans durée")

    def test_lire_seulement_s_il_y_a_quelque_chose_a_montrer(self):
        """« Lire » sur une setlist vide ouvrait une page blanche ; le bouton suit la liste, sans recharger la page."""
        vide = {"titre": "Bal", "ensemble": self.harmonie, "date": "2099-07-14", "elements": []}
        setlist = enregistrer_setlist(vide, par=self.camille, via="web")
        adresse, lecteur = reverse("web:setlist", args=[setlist.uuid]), reverse("lecteur:setlist", args=[setlist.uuid])
        self.client.cookies["mode"] = "jeu"
        pages = [adresse, reverse("web:accueil"), reverse("web:setlists")]
        for page in pages:
            self.assertNotContains(self.client.get(page), lecteur)
        self.assertContains(self.client.get(adresse), 'id="lire-setlist"', count=1)  # la place du bouton est gardée
        # Un texte à lire en scène suffit ; la réponse remet aussi le bouton du haut de la page.
        reponse = self.client.post(adresse, {"action": "ajouter", "type": "texte", "texte": "Discours"}, HTTP_HX_REQUEST="true")
        self.assertContains(reponse, '<span id="lire-setlist" hx-swap-oob="true">', count=1)
        self.assertContains(reponse, lecteur)
        for page in pages[:2]:
            self.assertContains(self.client.get(page), lecteur)
        setlist.refresh_from_db()
        reponse = self.client.post(adresse, {"action": "retirer", "cle": setlist.elements[0]["cle"]}, HTTP_HX_REQUEST="true")
        self.assertContains(reponse, '<span id="lire-setlist" hx-swap-oob="true">', count=1)
        self.assertNotContains(reponse, lecteur)

    def test_ajouter_ordonner_modifier_retirer(self):
        setlist = self.setlist()
        adresse = reverse("web:setlist", args=[setlist.uuid])
        partiel = self.client.post(adresse, {"action": "ajouter", "type": "texte", "texte": "Présentation"}, HTTP_HX_REQUEST="true")
        self.assertTemplateUsed(partiel, "web/setlists/_elements.html")
        setlist.refresh_from_db()
        cles = [e["cle"] for e in setlist.elements]
        self.assertEqual(len(cles), 4)
        nouvel_ordre = [cles[3], cles[0], cles[1], cles[2]]
        # La page envoie l'ordre qu'elle affichait (data-ordre-affiche de la liste rendue) avec le nouvel ordre.
        affiche = ordre_affiche(partiel.content.decode())
        self.assertEqual(affiche, cles)
        self.client.post(adresse, {"action": "ordre", "ordre": json.dumps(nouvel_ordre), "avant": json.dumps(affiche)}, HTTP_HX_REQUEST="true")
        setlist.refresh_from_db()
        self.assertEqual([e["cle"] for e in setlist.elements], nouvel_ordre)
        self.client.post(adresse, {"action": "element", "cle": cles[0], "note": "", "enchainer": "1"})
        setlist.refresh_from_db()
        element = next(e for e in setlist.elements if e["cle"] == cles[0])
        self.assertEqual(element, {"cle": cles[0], "type": "oeuvre", "oeuvre": str(self.oeuvre.uuid), "enchainer": True})
        self.client.post(adresse, {"action": "descendre", "cle": cles[3]})
        self.client.post(adresse, {"action": "retirer", "cle": cles[1]})
        setlist.refresh_from_db()
        self.assertEqual([e["cle"] for e in setlist.elements], [cles[0], cles[3], cles[2]])
        self.assertGreaterEqual(Historique.objects.filter(objet_uuid=setlist.uuid, action="modifier").count(), 4)

    def test_ordre_perime_refuse(self):
        """La liste affichée n'est plus celle du NAS : le glisser-déposer est refusé, avec ce qu'il faut faire."""
        setlist = self.setlist()
        avant, revision = list(setlist.elements), setlist.revision
        adresse = reverse("web:setlist", args=[setlist.uuid])
        reponse = self.client.post(adresse, {"action": "ordre", "ordre": '["e1"]'}, HTTP_HX_REQUEST="true")
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("La liste à jour est maintenant affichée : refaites le déplacement", reponse.json()["message"])
        reponse = self.client.post(adresse, {"action": "ordre", "ordre": '["e1"]'}, follow=True)
        self.assertContains(reponse, "cette setlist a changé ailleurs")
        setlist.refresh_from_db()
        self.assertEqual((setlist.elements, setlist.revision), (avant, revision))

    def test_ordre_change_ailleurs_refuse(self):
        """
        WL-02 : la page est ouverte sur e1, e2, e3 ; une tablette remet e3 en tête (sans rien ajouter ni
        retirer). Un glisser-déposer sur la page restée ouverte ne doit pas remplacer en silence l'ordre de
        la tablette : rien n'est écrit, et la personne sait quoi faire (§8.3).
        """
        import uuid as uuidlib

        from bibliotheque import echanges
        from synchro.models import Appareil

        setlist = self.setlist()
        adresse = reverse("web:setlist", args=[setlist.uuid])
        affiche = ordre_affiche(self.client.get(adresse).content.decode())
        self.assertEqual(affiche, ["e1", "e2", "e3"])
        tablette = Appareil.objects.create(utilisateur=self.sacha, nom="Tablette de Sacha", jeton_empreinte=uuidlib.uuid4().hex * 2)
        setlist.refresh_from_db()
        par_cle = {e["cle"]: e for e in setlist.elements}
        de_la_tablette = [par_cle["e3"], par_cle["e1"], par_cle["e2"]]
        resultat = echanges.appliquer_changements(
            [{"type": "setlist", "uuid": str(setlist.uuid), "id_changement": str(uuidlib.uuid4()), "base_revision": setlist.revision,
              "age_ms": 0, "donnees": {"elements": de_la_tablette}, "base": {"elements": setlist.elements}}],
            utilisateur=self.sacha, appareil=tablette, via="tablette", horloge_envoi=None,
        )["resultats"][0]
        self.assertEqual(resultat["statut"], "applique", resultat)
        setlist.refresh_from_db()
        revision = setlist.revision
        reponse = self.client.post(
            adresse, {"action": "ordre", "ordre": json.dumps(["e1", "e3", "e2"]), "avant": json.dumps(affiche)}, HTTP_HX_REQUEST="true"
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("Pendant que la page était ouverte, cette setlist a changé ailleurs", reponse.json()["message"])
        self.assertIn("La liste à jour est maintenant affichée : refaites le déplacement", reponse.json()["message"])
        setlist.refresh_from_db()
        self.assertEqual([e["cle"] for e in setlist.elements], ["e3", "e1", "e2"], "l'ordre de la tablette est gardé")
        self.assertEqual(setlist.revision, revision)
        self.assertFalse(Historique.objects.filter(objet_uuid=setlist.uuid, via="web", action="modifier").exists())

    def test_ordre_sans_l_ordre_affiche_refuse(self):
        """Une requête qui ne dit pas ce que la page affichait ne peut pas être vérifiée : refusée."""
        setlist = self.setlist()
        adresse = reverse("web:setlist", args=[setlist.uuid])
        for avant in (None, "pas du JSON", json.dumps({"e1": 1})):
            donnees = {"action": "ordre", "ordre": json.dumps(["e3", "e1", "e2"])}
            if avant is not None:
                donnees["avant"] = avant
            reponse = self.client.post(adresse, donnees, HTTP_HX_REQUEST="true")
            self.assertEqual(reponse.status_code, 400)
            self.assertIn("votre déplacement n'est pas enregistré", reponse.json()["message"])
        setlist.refresh_from_db()
        self.assertEqual([e["cle"] for e in setlist.elements], ["e1", "e2", "e3"])

    def test_ordre_a_jour_enregistre(self):
        """La liste affichée est encore celle du NAS : le nouvel ordre s'écrit, avec ses notes, et la page est à jour."""
        setlist = self.setlist()
        adresse = reverse("web:setlist", args=[setlist.uuid])
        reponse = self.client.post(
            adresse, {"action": "ordre", "ordre": json.dumps(["e3", "e1", "e2"]), "avant": json.dumps(["e1", "e2", "e3"])},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(ordre_affiche(reponse.content.decode()), ["e3", "e1", "e2"])
        setlist.refresh_from_db()
        self.assertEqual([e["cle"] for e in setlist.elements], ["e3", "e1", "e2"])
        self.assertEqual(setlist.elements[1]["note"], "Reprise au signe")

    def test_erreur_lisible_en_htmx(self):
        setlist = self.setlist()
        reponse = self.client.post(
            reverse("web:setlist", args=[setlist.uuid]), {"action": "ajouter", "type": "oeuvre", "oeuvre": ""}, HTTP_HX_REQUEST="true"
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("Choisissez un morceau", reponse.json()["message"])

    def test_dupliquer_une_setlist(self):
        setlist = self.setlist()
        adresse = reverse("web:setlist", args=[setlist.uuid])
        page = self.client.get(adresse)
        self.assertContains(page, 'value="Concert de printemps (copie)"')
        reponse = self.client.post(adresse, {"action": "dupliquer", "titre": "Concert d'été", "date": "2099-07-01"})
        copie = Setlist.objets_actifs.get(titre="Concert d'été")
        self.assertRedirects(reponse, reverse("web:setlist", args=[copie.uuid]))
        self.assertNotEqual(copie.uuid, setlist.uuid)
        self.assertEqual(copie.elements, setlist.elements)
        self.assertEqual((copie.ensemble, copie.type, str(copie.date)), (self.harmonie, setlist.type, "2099-07-01"))
        self.assertEqual(copie.proprietaire, self.camille)
        setlist.refresh_from_db()
        self.assertEqual(str(setlist.date), "2099-04-04", "L'originale ne change pas.")
        self.assertTrue(Historique.objects.filter(objet_uuid=copie.uuid, action="creer").exists())
        # Titre laissé vide, date vide : « (copie) », sans date.
        self.client.post(adresse, {"action": "dupliquer", "titre": " ", "date": ""})
        sans_date = Setlist.objets_actifs.get(titre="Concert de printemps (copie)")
        self.assertIsNone(sans_date.date)
        # Un très long titre reste dans la limite de 200 caractères.
        from web.vues.setlists import titre_de_copie

        self.assertEqual(len(titre_de_copie("x" * 200)), 200)
        self.assertTrue(titre_de_copie("x" * 200).endswith(" (copie)"))

    def test_oeuvres_de_meme_titre_proposees_sans_confusion(self):
        """Deux arrangements d'un même morceau : chaque proposition « Ajouter un morceau » est unique."""
        harmonie = creer_oeuvre("Amazing Grace", compositeur="John Newton", arrangeur="F. Dupont")
        jazz = creer_oeuvre("Amazing Grace", compositeur="John Newton", arrangeur="F. Dupont")
        sans_arrangeur = creer_oeuvre("Amazing Grace", compositeur="John Newton")
        setlist = self.setlist()
        page = self.client.get(reverse("web:setlist", args=[setlist.uuid]))
        options = re.findall(r'<option value="([^"]*)" data-uuid="([^"]+)"', page.content.decode())
        valeurs = [valeur for valeur, _ in options]
        self.assertEqual(len(valeurs), len(set(valeurs)), valeurs)
        par_uuid = {u: v for v, u in options}
        for oeuvre in (harmonie, jazz, sans_arrangeur):
            self.assertTrue(par_uuid[str(oeuvre.uuid)].startswith("Amazing Grace (John Newton)"))
        self.assertIn("arr. F. Dupont", par_uuid[str(harmonie.uuid)])
        # Dans la liste des morceaux aussi, l'arrangeur distingue les deux arrangements.
        setlist = self.setlist([{"type": "oeuvre", "oeuvre": str(harmonie.uuid)}, {"type": "oeuvre", "oeuvre": str(sans_arrangeur.uuid)}])
        elements = self.client.get(reverse("web:setlist", args=[setlist.uuid])).content.decode()
        elements = elements[elements.index('id="elements"'):elements.index('id="choix-oeuvre"')]
        self.assertEqual(elements.count("arr. F. Dupont"), 1)

    def test_feuille_a4(self):
        setlist = self.setlist()
        reponse = self.client.get(reverse("web:feuille_setlist", args=[setlist.uuid]))
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertTrue(reponse.content.startswith(b"%PDF"))

    def test_livret_planifie_une_tache_sans_doublon(self):
        setlist = self.setlist()
        adresse = reverse("web:livret", args=[setlist.uuid, self.sacha.profil.uuid])
        self.client.post(adresse, {"annotations": "1"})
        self.client.post(adresse, {"annotations": "1"})
        tache = Tache.objects.get(type="livret_setlist")
        self.assertEqual(
            tache.parametres, {"setlist": str(setlist.uuid), "utilisateur": self.sacha.pk, "par": self.camille.pk, "annotations": True}
        )
        page = self.client.get(adresse, HTTP_HX_REQUEST="true")
        self.assertTemplateUsed(page, "web/exports/_taches.html")
        self.assertContains(page, "every 2s")
        self.assertContains(page, 'id="bouton-fabriquer"')
        self.assertContains(page, "Fabrication en cours…")
        # Le PDF est prêt : le fragment rechargé remet aussi le bouton « Fabriquer le PDF » (hors de la liste).
        tache = Tache.objects.get(type="livret_setlist")
        tache.etat = Tache.Etat.TERMINEE
        tache.resultat = {"chemin": "Exports/Livrets/essai.pdf", "resume": "ok"}
        tache.save()
        page = self.client.get(adresse, HTTP_HX_REQUEST="true").content.decode()
        self.assertNotIn("every 2s", page)
        bouton = re.search(r'<button[^>]*id="bouton-fabriquer"[^>]*>', page)
        self.assertIsNotNone(bouton, page)
        self.assertIn('hx-swap-oob="true"', bouton.group(0))
        self.assertNotIn("disabled", bouton.group(0))
        self.assertIn("Fabriquer le PDF", page)
        # Page complète : un seul bouton (pas de copie « hors bande »).
        complete = self.client.get(adresse).content.decode()
        self.assertEqual(complete.count('id="bouton-fabriquer"'), 1)
        self.assertNotIn("hx-swap-oob", complete)


class MoinsDeMotsTests(Base):
    """Une ligne dit le strict nécessaire : « Clarinette 1 », et rien que l'alerte du haut dise déjà."""

    def page(self, elements=None):
        return self.client.get(reverse("web:setlist", args=[self.setlist(elements).uuid]))

    def ligne(self, page, rang=0):
        return page.context["etat"]["elements"][rang]

    def test_partie_en_deux_mots(self):
        self.assertEqual(self.ligne(self.page())["ma_partie"], "Clarinette\u00a01")
        fiche = self.client.get(reverse("web:oeuvre", args=[self.oeuvre.uuid]))
        self.assertContains(fiche, "Auto : Clarinette 1</option>")
        self.assertContains(fiche, ">Clarinette en Si♭ 1</option>")  # à choisir, le nom entier

    def test_aucune_partie_dite_une_seule_fois(self):
        """Sacha n'a rien de toute la setlist : l'alerte du haut suffit. Il lui manque un morceau sur deux : sa ligne le dit."""
        self.trompette.supprime = True
        self.trompette.save()
        page = self.page([{"type": "oeuvre", "oeuvre": str(self.oeuvre.uuid)}])
        self.assertContains(page, "Pas de partie pour sacha")
        self.assertEqual(self.ligne(page)["parties"], [])
        creer_partie(self.oeuvre_sans, "Trompette", transposition="sib", pupitre="2")
        page = self.page([{"type": "oeuvre", "oeuvre": str(o.uuid)} for o in (self.oeuvre, self.oeuvre_sans)])
        self.assertEqual([p["qui"] for p in self.ligne(page)["parties"]], [[self.sacha]])

    def test_arrangeur_seulement_entre_deux_memes_titres(self):
        self.oeuvre.arrangeur = "Jean Martin"
        self.oeuvre.save()
        self.assertEqual(self.ligne(self.page())["arrangeur"], "")
        creer_oeuvre("Africa", arrangeur="Une autre plume")
        self.assertContains(self.page(), "arr. Jean Martin")

    def test_fiche_ma_partie_d_abord(self):
        self.client.force_login(self.sacha)
        page = self.client.get(reverse("web:oeuvre", args=[self.oeuvre.uuid]))
        self.assertEqual([bloc["compte"] for bloc in page.context["choix"]], [self.sacha, self.camille])
        self.assertContains(page, ">Ma partie</h2>", count=1)
        self.assertContains(page, ">Partie de camille</h2>", count=1)


class DiversTests(Base):
    def test_reglages_profil_et_seuil(self):
        self.client.post(reverse("web:reglages"), {"action": "profil", "nom_affiche": "Camille D.", "couleur": "#1F4E79"})
        self.camille.profil.refresh_from_db()
        self.assertEqual(self.camille.profil.nom_affiche, "Camille D.")
        self.client.post(reverse("web:reglages"), {"action": "seuil", "seuil": "85"})
        self.assertEqual(Reglage.lire("seuil_validation_masse"), 0.85)
        page = self.client.post(reverse("web:reglages"), {"action": "seuil", "seuil": "20"}, follow=True)
        self.assertEqual(Reglage.lire("seuil_validation_masse"), 0.85)
        self.assertEqual(page.redirect_chain[-1][0], reverse("web:reglages") + "#titre-import")  # le bas de la page, sur un téléphone
        self.assertContains(page, "Le seuil n&#x27;a pas changé : écrivez un pourcentage entre 50 et 100.")
        page = self.client.post(reverse("web:reglages"), {"action": "profil", "nom_affiche": "", "couleur": "bleu"})
        self.assertContains(page, "Rien n'est enregistré : corrigez ce qui est en rouge, puis recommencez.", count=1, status_code=400)

    def test_historique_filtre_par_objet(self):
        self.client.post(reverse("web:oeuvre", args=[self.oeuvre.uuid]), {"action": "favori", "favori": "1"})
        page = self.client.get(reverse("web:historique"), {"q": "favoris"})
        self.assertContains(page, "ajoutée aux favoris")
        page = self.client.get(reverse("web:historique"), {"objet": "illisible"})
        self.assertEqual(page.status_code, 200)

    def test_il_me_manque(self):
        Repertoire(ensemble=self.harmonie, oeuvre=self.oeuvre_sans, statut="actuel").save()
        page = self.client.get(reverse("web:manquants"))
        self.assertContains(page, "Libertango")
        self.assertNotContains(page, "Africa")
