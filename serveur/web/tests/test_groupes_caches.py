"""
Une formation cachée ne laisse aucune trace (architecture §4.7). Toutes les adresses du site, de l'API des tablettes
et du lecteur sont ouvertes avec le compte et la tablette de quelqu'un qui ne doit pas la voir : aucune réponse ne
contient un nom, un titre, un uuid ou une empreinte de ce qui lui est caché, et rien n'y change.

Une adresse ajoutée au serveur sans être décrite dans ADRESSES fait échouer ces essais : c'est voulu.
"""
import datetime
import io
import itertools
import json
import uuid

import pypdf
from django.test import TestCase
from django.urls import get_resolver, reverse
from django.urls.resolvers import URLResolver
from django.utils import timezone

from bibliotheque import corbeille, droits, historique
from bibliotheque.models import (
    Annotation,
    ChoixPartie,
    Ensemble,
    Favori,
    Lecture,
    MorceauArchive,
    Oeuvre,
    Partie,
    Repertoire,
    Setlist,
    Tache,
)
from bibliotheque.setlists import enregistrer_setlist
from bibliotheque.tests.outils import DossiersTemporaires, creer_compte, creer_ensemble, creer_oeuvre, creer_partie, creer_pupitre
from comptes.services import changer_compte
from importation.models import Import
from synchro.models import Appareil
from synchro.tests.outils import AvecTablette, contenu, entete_jeton, ranger_pdf
from web import ecritures, exports

MARQUE = "cachottier"  # dans tous les textes de ce qui est caché, et nulle part ailleurs
AUTRE_MOT = "zorbalade"  # aussi dans les titres cachés : ce qu'on tape dans une recherche se réaffiche

SHA = "sha256"

# Adresse (nom, ou chemin d'une adresse sans nom) -> ce qu'il faut pour l'ouvrir : un genre d'objet par argument.
ADRESSES = {
    "web:accueil": (), "web:bibliotheque": (), "web:oeuvre": ("oeuvre",), "web:oeuvre_decoupe": ("oeuvre",),
    "web:ajouter_a_une_setlist": ("oeuvre",),
    "web:livret_oeuvre": ("oeuvre", "profil"), "web:partie_remplacer": ("partie",), "web:exporter_annote": ("partie",),
    "web:telecharger": ("tache",), "web:ensembles": (), "web:ensemble": ("ensemble",), "web:acces_formation": ("ensemble",),
    "web:setlists": (), "web:setlist": ("setlist",), "web:livret": ("setlist", "profil"), "web:feuille_setlist": ("setlist",),
    "web:manquants": (), "web:mon_compte": (), "web:plus": (), "web:mode": (), "web:apparence": (), "web:manifeste": (), "web:reglages": (), "web:corbeille": (),
    "web:historique": (), "web:aide": (), "web:styles": (), "web:aide_sujet": ("sujet",),
    "comptes:comptes": (), "comptes:connexion": (), "comptes:deconnexion": (), "comptes:premiere_connexion": (),
    "comptes:changer_mot_de_passe": (), "comptes:reinitialiser": ("compte",),
    "importation:liste": (), "importation:sections": (), "importation:deposer": (), "importation:groupe": (),
    "importation:groupe_terminer": ("import",), "importation:etats": (), "importation:explorer": (), "importation:valider_sures": (),
    "importation:chercher_oeuvres": (), "importation:parties_oeuvre": ("oeuvre",), "importation:verifier": ("import",),
    "importation:page": ("import", "page"), "importation:pdf": ("import",), "importation:enregistrer": ("import",),
    "importation:valider": ("import",), "importation:ecarter": ("import",), "importation:reprendre": ("import",),
    "synchro:tablettes": (), "synchro:ajouter_tablette": (), "synchro:etat_code": (), "synchro:installer_appli": (),
    "synchro:telecharger_appli": (), "synchro:revoquer": ("appareil",), "synchro:renommer": ("appareil",),
    "api:appairage": (), "api:identite": (), "api:moi": (), "api:synchro": (), "api:fichier": (SHA,), "api:miniature": (SHA, "page"),
    "api:imports": (), "api:application": (), "api:application_apk": (), "api:journal": (), "api:introuvable": ("chemin",),
    "lecteur:partie": ("partie",), "lecteur:setlist": ("setlist",), "lecteur:api_annotations": (), "lecteur:api_synchro": (),
    "lecteur:symboles": (), "lecteur:police": (),
    "fichiers:pdf": (SHA,), "fichiers:miniature": (SHA, "page"), "fichiers:import_pdf": ("import",),
    # Claude : réservé à l'administrateur, sauf ses adresses publiques, qui ne parlent pas de la bibliothèque.
    "connecteur:mcp": (), "/mcp/": (), "/.well-known/oauth-protected-resource": (), "connecteur:ressource": (),
    "connecteur:serveur": (), "connecteur:enregistrer": (), "connecteur:autoriser": (), "connecteur:jeton": (),
    "connecteur:connexions": (), "connecteur:retirer": ("compte",), "connecteur:effacer_inutilises": (),
    "connecteur:fermer_envoi": ("compte",), "connecteur:envois": (),
    "exploitation:etat": (), "exploitation:sauvegardes": (), "exploitation:sante": (),
}  # fmt: skip


def adresses(motifs=None, espace="", debut="/"):
    """La clé dans ADRESSES de chaque adresse du serveur."""
    for motif in motifs if motifs is not None else get_resolver().url_patterns:
        if isinstance(motif, URLResolver):
            yield from adresses(motif.url_patterns, motif.namespace or espace, debut + str(motif.pattern))
        else:
            yield f"{espace}:{motif.name}" if motif.name else debut + str(motif.pattern)


class Base(AvecTablette, DossiersTemporaires, TestCase):
    """
    Sacha, simple utilisateur, voit l'harmonie. Camille, administratrice, joue aussi dans une fanfare que Sacha ne voit pas.
    Un morceau est joué par les deux : sa fiche ne doit pas nommer la fanfare.
    """

    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha", administrateur=False)
        # Le nom de Camille n'est pas un secret : elle joue aussi dans l'harmonie, et ses setlists la nomment.
        for compte, nom in ((self.camille, "Camille"), (self.sacha, "Sacha")):
            compte.profil.nom_affiche = nom
            compte.profil.save()
        self.monter_ce_qui_se_voit()
        self.monter_ce_qui_est_cache()
        self.jeton, _ = self.appairer(self.sacha, nom="Tablette de Sacha")
        self.jeton_camille, _ = self.appairer(self.camille, nom=f"Tablette {MARQUE}")
        self.tablettes = [Appareil.objects.get(utilisateur=compte) for compte in (self.sacha, self.camille)]
        self.client.force_login(self.sacha)
        self.traces = self.traces_a_chercher()

    def annoter(self, compte, partie, texte):
        annotation = Annotation(utilisateur=compte, partie=partie, page=0, type="texte", donnees={"texte": texte, "x": 0.1, "y": 0.1})
        annotation.save()
        return annotation

    def dans_les_jours(self, **champs):
        """Une setlist de la semaine prochaine : elle passe partout (accueil, « Il me manque », tablettes)."""
        return enregistrer_setlist({"date": (timezone.localdate() + datetime.timedelta(days=5)).isoformat(), **champs}, par=self.camille, via="web")

    def monter_ce_qui_se_voit(self):
        self.harmonie = creer_ensemble("Harmonie de démonstration", cree_par=self.camille)
        droits.ouvrir_formation(self.sacha, self.harmonie)
        creer_pupitre(self.harmonie, self.sacha, "Trompette")
        self.marche = creer_oeuvre("Marche", compositeur="Anonyme", cree_par=self.camille)
        self.trompette = creer_partie(self.marche, "Trompette", cree_par=self.camille, fichier=ranger_pdf(self.bibliotheque, "Bibliothèque/Marche.pdf"))
        ecritures.mettre_au_repertoire(self.harmonie, self.marche, "actuel", par=self.camille)
        self.concert = self.dans_les_jours(titre="Concert", ensemble=self.harmonie, elements=[{"type": "oeuvre", "oeuvre": str(self.marche.uuid)}])
        self.annoter(self.sacha, self.trompette, "Respirer")
        self.mon_import = Import.objects.create(utilisateur=self.sacha, source="web", nom_origine="Valse.pdf", etat=Import.Etat.A_VERIFIER, nb_pages=1)
        self.mon_export = Tache.objects.create(
            type="exporter_annote", etat=Tache.Etat.TERMINEE, resultat={"chemin": "Exports/a.pdf", "oeuvres": [str(self.marche.uuid)]},
            parametres={"partie": str(self.trompette.uuid), "utilisateur": self.sacha.pk, "par": self.sacha.pk},
        )  # fmt: skip

    def monter_ce_qui_est_cache(self):
        self.fanfare = creer_ensemble(f"Fanfare {AUTRE_MOT} {MARQUE}", description=f"Le jeudi {MARQUE}", cree_par=self.camille)
        self.pupitre = creer_pupitre(self.fanfare, self.camille, "Trompette")
        self.cachee = creer_oeuvre(
            f"{AUTRE_MOT.title()} {MARQUE}", compositeur=f"Compositeur {MARQUE}", arrangeur=f"Arrangeur {MARQUE}", genre=f"Genre {MARQUE}",
            notes=f"Notes {MARQUE}", etiquettes=[f"étiquette {MARQUE}"], cree_par=self.camille,
        )  # fmt: skip
        self.partie = creer_partie(
            self.cachee, "Trompette", libelle=f"Trompette {MARQUE}", cree_par=self.camille,
            fichier=ranger_pdf(self.bibliotheque, f"Bibliothèque/{MARQUE}.pdf", _pdf_unique()),
        )  # fmt: skip
        self.sans_partie = creer_oeuvre(f"Polka {MARQUE}", cree_par=self.camille)  # manquante : alertes et « Il me manque »
        self.jetee = creer_oeuvre(f"Jetée {MARQUE}", cree_par=self.camille)
        for oeuvre in (self.cachee, self.marche, self.sans_partie, self.jetee):
            ecritures.mettre_au_repertoire(self.fanfare, oeuvre, "actuel", par=self.camille)
        corbeille.mettre_a_la_corbeille(self.jetee, par=self.camille, via="web")
        self.jetee.refresh_from_db()
        self.ligne = Repertoire.objects.get(ensemble=self.fanfare, oeuvre=self.marche)
        self.recu = Import.objects.create(
            utilisateur=self.camille, source="web", nom_origine=f"{MARQUE}.pdf", etat=Import.Etat.A_VERIFIER, nb_pages=1, message=f"Message {MARQUE}",
            proposition={"oeuvres": [{"cle": "o1", "titre": f"Reçue {MARQUE}"}], "segments": [{"oeuvre": "o1", "debut": 0, "fin": 0}], "ensembles": []},
        )  # fmt: skip
        elements = [{"type": "oeuvre", "oeuvre": str(o.uuid)} for o in (self.cachee, self.sans_partie)]
        elements.append({"type": "fichier", "import": str(self.recu.uuid), "titre": f"Reçue {MARQUE}"})
        self.bal = self.dans_les_jours(titre=f"Bal {MARQUE}", ensemble=self.fanfare, lieu=f"Salle {MARQUE}", elements=elements)
        self.a_elle = self.dans_les_jours(titre=f"Travail {MARQUE}", elements=elements)  # personnelle, à Camille
        # Camille ne partage pas avec Sacha : ce qu'elle a fait sur le morceau commun ne se voit pas non plus.
        self.annotation = self.annoter(self.camille, self.trompette, f"Annotation {MARQUE}")
        personnels = [
            Favori(utilisateur=self.camille, oeuvre=self.marche),
            ChoixPartie(utilisateur=self.camille, oeuvre=self.marche, ensemble=self.harmonie, partie=self.trompette),
            Lecture(utilisateur=self.camille, partie=self.trompette),
            MorceauArchive(utilisateur=self.camille, ensemble=self.harmonie, oeuvre=self.marche),
        ]
        for objet in personnels:
            objet.save()
        self.export = Tache.objects.create(
            type="exporter_annote", etat=Tache.Etat.TERMINEE, resultat={"chemin": f"Exports/{MARQUE}.pdf", "oeuvres": [str(self.cachee.uuid)]},
            parametres={"partie": str(self.partie.uuid), "utilisateur": self.camille.pk, "par": self.camille.pk},
        )  # fmt: skip
        Tache.objects.create(type="importer_dossier", etat=Tache.Etat.EN_COURS, parametres={"chemin": f"/volume1/{MARQUE}"})
        historique.tracer("essai", self.cachee, par=self.camille, via="web", resume=f"Historique {MARQUE}")
        self.caches = [
            self.fanfare, self.pupitre, self.cachee, self.partie, self.sans_partie, self.jetee, self.ligne, self.recu, self.bal,
            self.a_elle, self.annotation, *personnels, self.camille.profil,
        ]  # fmt: skip

    def traces_a_chercher(self):
        return {MARQUE, self.partie.fichier.sha256, *(str(objet.uuid) for objet in [*self.caches, self.tablettes[1]])}

    def pierres_tombales(self):
        """Un objet à la corbeille part sur les tablettes sans contenu, même jamais vu : seul son uuid (§6.2)."""
        return {str(uuid_) for modele in (Oeuvre, Repertoire) for uuid_ in modele.objects.filter(supprime=True).values_list("uuid", flat=True)}

    # -- demander et contrôler ------------------------------------------------

    def objets(self):
        """genre -> (ce que Sacha voit, ce qui lui est caché), pour remplir les adresses."""
        return {
            "oeuvre": (self.marche.uuid, self.cachee.uuid, self.jetee.uuid), "partie": (self.trompette.uuid, self.partie.uuid),
            "ensemble": (self.harmonie.uuid, self.fanfare.uuid), "setlist": (self.concert.uuid, self.bal.uuid, self.a_elle.uuid),
            "profil": (self.sacha.profil.uuid, self.camille.profil.uuid), "compte": (self.sacha.pk, self.camille.pk),
            "import": (self.mon_import.uuid, self.recu.uuid), "tache": (self.mon_export.pk, self.export.pk),
            "appareil": tuple(tablette.uuid for tablette in self.tablettes), "page": (0,), "sujet": ("demarrer",), "chemin": ("oeuvres",),
            SHA: (self.trompette.fichier.sha256, self.partie.fichier.sha256),
        }  # fmt: skip

    def ouvrir(self, cle, arguments):
        """(chemin, en-têtes) : les adresses de l'API se demandent avec le jeton de la tablette de Sacha."""
        chemin = reverse(cle, args=arguments) if ":" in cle else cle
        return chemin, entete_jeton(self.jeton) if cle.startswith("api:") else {}

    def assertSansTrace(self, reponse, demande):
        """Ni dans la page, ni dans les en-têtes. Ce que la demande a elle-même envoyé peut lui être répété."""
        entetes = " ".join(f"{nom}: {valeur}" for nom, valeur in reponse.items() if nom != "Content-Length")
        texte = f"{entetes}\n{contenu(reponse).decode('utf-8', 'replace')}".lower()
        demande = str(demande).lower()
        # La tablette sait à qui est la setlist d'une formation visible : l'uuid du profil, sans le profil lui-même.
        permises = self.pierres_tombales() | {str(self.camille.profil.uuid)} if "/api/v1/synchro" in demande else set()
        trouvees = [trace for trace in self.traces - permises if trace in texte and trace not in demande]
        if trouvees:
            debut = texte.index(trouvees[0])
            self.fail(f"{demande} : {trouvees} dans « {texte[max(0, debut - 200):debut + 100]} »")


def _pdf_unique():
    """Un vrai PDF d'une page, d'empreinte différente des autres."""
    ecrivain, sortie = pypdf.PdfWriter(), io.BytesIO()
    ecrivain.add_blank_page(200, 300)
    ecrivain.write(sortie)
    return sortie.getvalue()


# --------------------------------------------------------------------------- toutes les adresses


class ToutesLesAdressesTests(Base):
    # Recherches et filtres : ce qui pourrait faire sortir quelque chose de caché.
    def requetes(self):
        cachee, fanfare, camille = self.cachee.uuid, self.fanfare, self.camille
        return {
            "web:bibliotheque": [
                {"q": AUTRE_MOT}, {"q": "polka"}, {"formation": fanfare.uuid}, {"ensemble": fanfare.pk}, {"formation": fanfare.pk},
                {"favoris": "1"}, {"mes_parties": "1"}, {"sans_partie": "1"}, {"tri": "recent"},
            ],
            "web:manquants": [{"compte": camille.pk}, {"utilisateur": camille.pk}, {"ensemble": fanfare.pk}],
            "web:setlists": [{"ensemble": fanfare.pk}, {"formation": fanfare.uuid}, {"passees": "1"}],
            "web:historique": [{"objet": cachee}, {"compte": camille.pk}, {"via": "web"}, {"q": "essai"}],
            "web:ensemble": [{"instruments": "tous"}, {"instruments": "Saxophones"}],
            "importation:etats": [{"uuid": [str(self.recu.uuid), str(self.mon_import.uuid)]}],
            "importation:chercher_oeuvres": [{"q": AUTRE_MOT}, {"q": "polka"}],
            "importation:explorer": [{"chemin": "/volume1"}],
            "lecteur:api_annotations": [{"partie": self.trompette.uuid}, {"partie": self.partie.uuid}],
            "lecteur:partie": [{"formation": fanfare.uuid}], "web:ajouter_a_une_setlist": [{"formation": fanfare.uuid}],
            "api:imports": [{"uuids": f"{self.recu.uuid},{self.mon_import.uuid}"}],
            "web:mode": [{"mode": "admin"}], "web:apparence": [{"apparence": "sombre"}], "api:synchro": [{"depuis": "0", "complet": "1"}, {"depuis": "5", "limite": "3"}],
        }  # fmt: skip

    # Formulaires : (adresse, valeurs). Chacun vise quelque chose de caché, ou répond par une liste.
    def formulaires(self):
        oeuvre, fanfare, partie, moi, elle = self.cachee.uuid, self.fanfare.uuid, self.partie.uuid, self.sacha.pk, self.camille.pk
        return {
            "web:bibliotheque": [{}, {"titre": ""}],
            "web:oeuvre": [
                {}, {"action": "modifier"}, {"action": "partie", "partie": partie}, {"action": "favori", "favori": "1"},
                {"action": "ordre_parties", "ordre": partie}, {"action": "deplacer_partie", "partie": partie},
                {"action": "reprendre_annotations", "partie": partie}, {"action": "couper_pages_doubles", "partie": partie},
                {"action": "feuille_entiere", "partie": partie}, {"action": "corbeille_partie", "partie": partie}, {"action": "corbeille"},
                {"action": "choix", "compte": elle, "partie": "tacet"}, {"action": "choix", "compte": moi, "partie": partie},
                {"action": "choix", "compte": moi, "ensemble": fanfare, "partie": "tacet"},
                {"action": "archiver_morceau", "ensemble": fanfare, "archive": "1"},
                {"action": "repertoire", "ensemble": fanfare, "statut": "actuel"}, {"action": "repertoire", "ensemble": fanfare, "statut": "retirer"},
            ],
            "web:ajouter_a_une_setlist": [
                {}, {"action": "ajouter", "setlist": self.bal.uuid}, {"action": "ajouter", "setlist": self.a_elle.uuid},
                {"action": "annuler", "setlist": self.bal.uuid, "cle": self.bal.elements[0]["cle"]},
                {"action": "creer", "titre": "Essai", "type": "concert", "ensemble": fanfare},
            ],
            "web:ensembles": [{}, {"nom": ""}],
            "web:ensemble": [
                {}, {"action": "modifier"}, {"action": "archiver", "archive": "1"}, {"action": "corbeille"},
                {"action": "archiver_morceau", "oeuvre": oeuvre, "archive": "1"}, {"action": "favori", "oeuvre": oeuvre, "favori": "1"},
                {"action": "pupitre", "utilisateur": elle}, {"action": "pupitre", "utilisateur": moi},
                {"action": "retirer_pupitre", "pupitre": self.pupitre.uuid}, {"action": "ajouter_oeuvre", "oeuvre": oeuvre},
                {"action": "statut", "ligne": self.ligne.uuid, "statut": "retirer"},
            ],
            "web:setlists": [{}, {"titre": "", "ensemble": self.fanfare.pk}],
            "web:setlist": [
                {}, {"action": "modifier", "titre": "", "ensemble": self.fanfare.pk}, {"action": "ajouter", "type": "oeuvre", "oeuvre": oeuvre},
                {"action": "retirer", "cle": "x"}, {"action": "ordre", "ordre": "[]"}, {"action": "corbeille"}, {"action": "dupliquer"},
            ],
            "web:corbeille": [
                {"action": "restaurer", "type": "oeuvre", "uuid": self.jetee.uuid}, {"action": "vider", "lots": self.jetee.lot_suppression},
            ],
            "web:livret": [{}, {"annotations": "1"}], "web:livret_oeuvre": [{}, {"annotations": "1"}], "web:exporter_annote": [{}],
            "web:partie_remplacer": [{}], "web:feuille_setlist": [{}], "web:mon_compte": [{"action": "profil"}], "web:mode": [{"mode": "admin"}],
            "web:apparence": [{"apparence": "sombre"}],
            "web:acces_formation": [{"comptes": moi, "vus": ""}], "web:reglages": [{"action": "seuil"}],
            "comptes:comptes": [{"action": "droits", "compte": moi, "formations": self.fanfare.pk}],
            "comptes:reinitialiser": [{"mot_de_passe": "essai"}],
            "importation:groupe_terminer": [{}], "importation:valider_sures": [{}], "importation:enregistrer": [{}], "importation:valider": [{}],
            "importation:ecarter": [{}], "importation:reprendre": [{}], "importation:explorer": [{"chemin": "/volume1"}], "importation:deposer": [{}],
            "synchro:revoquer": [{}], "synchro:renommer": [{"nom": "Autre"}], "synchro:ajouter_tablette": [{}],
            "exploitation:etat": [{"action": "relancer", "tache": self.export.pk}], "exploitation:sauvegardes": [{"action": "sauvegarder"}],
            "connecteur:retirer": [{}], "connecteur:effacer_inutilises": [{}], "connecteur:fermer_envoi": [{}], "connecteur:mcp": [{}], "/mcp/": [{}],
            "connecteur:enregistrer": [{}], "connecteur:autoriser": [{}], "connecteur:jeton": [{}], "connecteur:envois": [{}],
            "api:journal": [{}], "api:identite": [{}], "api:appairage": [{"code": "ABCDEFGH"}], "api:synchro": [{}], "lecteur:api_synchro": [{}],
        }  # fmt: skip


    def etat_de_ce_qui_est_cache(self):
        lignes = {str(objet): type(objet).objects.filter(pk=objet.pk).values().get() for objet in [*self.caches, self.tablettes[1], self.export]}
        return lignes | {modele.__name__: modele.objects.count() for modele in (Partie, Oeuvre, Ensemble, Repertoire, Annotation)}

    def test_la_table_dit_toutes_les_adresses(self):
        self.assertEqual(set(adresses()), set(ADRESSES))

    def test_aucune_page_n_en_garde_la_trace(self):
        objets, requetes = self.objets(), self.requetes()
        demandes = 0
        for cle in adresses():
            for arguments in itertools.product(*(objets[genre] for genre in ADRESSES[cle])):
                chemin, entetes = self.ouvrir(cle, arguments)
                for donnees in ({}, *requetes.get(cle, [])):
                    for htmx in ({}, {"HTTP_HX_REQUEST": "true"}):
                        with self.subTest(cle=cle, arguments=arguments, donnees=donnees, htmx=bool(htmx)):
                            reponse = self.client.get(chemin, donnees, **entetes, **htmx)
                            demandes += 1
                            if cle == "comptes:deconnexion":
                                self.client.force_login(self.sacha)
                            self.assertSansTrace(reponse, (chemin, donnees))
                            if set(map(str, arguments)) & self.traces:
                                self.assertNotEqual(reponse.status_code, 200)
        self.assertGreater(demandes, 150)

    def test_sans_aucun_groupe_les_pages_disent_a_qui_demander(self):
        droits.fermer_formation(self.sacha, self.harmonie)
        self.assertContains(self.client.get("/formations/"), "demandez à l'administrateur de vous l'ouvrir", html=False)
        self.client.force_login(creer_compte("nouvelle", administrateur=False))
        self.assertContains(self.client.get("/bibliotheque/"), "dès que l'administrateur vous l'ouvre", html=False)
        self.client.force_login(self.camille)
        self.assertNotContains(self.client.get("/formations/"), "demandez à l'administrateur")

    def test_aucun_formulaire_n_y_touche(self):
        """Une page trafiquée ne fait rien sortir, et ne change rien à ce qui est caché."""
        objets, avant = self.objets(), self.etat_de_ce_qui_est_cache()
        formulaires = self.formulaires()
        self.assertLessEqual(set(formulaires), set(ADRESSES))
        for cle in adresses():
            if cle in ("comptes:deconnexion", "comptes:changer_mot_de_passe", "comptes:connexion"):
                continue  # la session elle-même
            for arguments in itertools.product(*(objets[genre] for genre in ADRESSES[cle])):
                chemin, entetes = self.ouvrir(cle, arguments)
                en_json = cle.startswith(("api:", "importation:", "lecteur:api")) and cle != "importation:deposer"
                for donnees in formulaires.get(cle, [{}]):
                    with self.subTest(cle=cle, arguments=arguments, donnees=donnees):
                        if en_json:
                            reponse = self.client.post(chemin, json.dumps(donnees, default=str), content_type="application/json", **entetes)
                        else:
                            reponse = self.client.post(chemin, donnees, follow=True, HTTP_REFERER=f"http://testserver{chemin}")
                        self.assertSansTrace(reponse, (chemin, donnees))
                        if set(map(str, arguments)) & self.traces:
                            self.assertNotEqual(reponse.status_code, 200)
        self.assertEqual(self.etat_de_ce_qui_est_cache(), avant)

    def test_le_mot_cherche_existe_bien(self):
        """Témoin : les mêmes adresses, ouvertes par l'administratrice, montrent ce qui est caché à Sacha."""
        self.client.force_login(self.camille)
        for chemin in ("/", "/bibliotheque/", "/formations/", "/setlists/", "/il-me-manque/", "/import/", "/historique/", "/corbeille/", "/comptes/"):
            self.assertIn(MARQUE, self.client.get(chemin).content.decode().lower(), chemin)
        self.assertIn(MARQUE, json.dumps(self.api("GET", "synchro", self.jeton_camille).json(), ensure_ascii=False).lower())

    # -- synchronisation ------------------------------------------------------

    def test_tirage_de_la_tablette(self):
        """Tirage complet ou reprise : ce qui est à la corbeille est nu, le reste ne parle que de l'harmonie."""
        for requete in ("depuis=0", "depuis=0&complet=1"):
            reponse = self.api("GET", "synchro", self.jeton, requete=requete)
            self.assertSansTrace(reponse, "/api/v1/synchro")
            objets = {objet["uuid"]: objet for objet in reponse.json()["objets"]}
            self.assertIn(str(self.marche.uuid), objets)
            for valeur in self.pierres_tombales() & set(objets):
                self.assertEqual((objets[valeur]["supprime"], objets[valeur]["donnees"]), (True, {}))

    def test_envoi_qui_vise_ce_qui_est_cache(self):
        """Une tablette trafiquée, ou d'avant un accès retiré : la réponse ne dit rien, et rien ne change."""
        avant = self.etat_de_ce_qui_est_cache()
        changements = [
            {
                "type": objet.TYPE_SYNCHRO, "uuid": str(objet.uuid), "id_changement": str(uuid.uuid4()), "supprime": supprime, "base_revision": 1,
                "modifie_le": "2026-12-21T20:15:03Z", "age_ms": 0, "donnees": {"titre": "Autre"}, "base": {},
            }
            for objet in self.caches if hasattr(objet, "TYPE_SYNCHRO") for supprime in (False, True)
        ]  # fmt: skip
        for chemin, entetes in (("/api/v1/synchro", entete_jeton(self.jeton)), ("/lecteur/api/synchro", {})):
            for changement in changements:
                with self.subTest(chemin=chemin, type=changement["type"], supprime=changement["supprime"]):
                    corps = {"protocole": 1, "epoque": None, "depuis": 0, "changements": [changement], "etat": {}}
                    reponse = self.client.post(chemin, json.dumps(corps), content_type="application/json", **entetes)
                    self.assertEqual(reponse.status_code, 200, reponse.content)
                    self.assertSansTrace(reponse, changement)
        # Rien n'a changé, sauf la révision d'une setlist : elle dit à la tablette de reprendre la version du NAS (§6.4.3).
        apres = self.etat_de_ce_qui_est_cache()
        for etat in (avant, apres):
            for setlist in (self.bal, self.a_elle):
                for champ in ("revision", "modifie_le", "dernier_changement"):
                    etat[str(setlist)].pop(champ)
        self.assertEqual({cle: valeur for cle, valeur in apres.items() if valeur != avant[cle]}, {})
        # Ce que l'envoi a laissé chez elle (historique, version gardée d'une setlist) ne dit rien non plus.
        gardees = Setlist.objets_actifs.filter(proprietaire=self.sacha)
        self.assertEqual({setlist.titre for setlist in gardees}, {"Autre (version de Tablette de Sacha)"})
        for chemin in ("/historique/", "/setlists/", *(f"/setlists/{setlist.uuid}/" for setlist in gardees)):
            self.assertSansTrace(self.client.get(chemin), chemin)
        self.assertSansTrace(self.api("GET", "synchro", self.jeton), "/api/v1/synchro")


# --------------------------------------------------------------------------- un accès retiré


class AccesRetireTests(Base):
    """
    Sacha jouait dans la fanfare : pupitre, favori, annotation, setlist à elle, exports. Une fois le groupe retiré, le
    site ne lui montre plus aucun titre, sauf dans les lignes de son propre historique (ce qu'elle a fait elle-même).
    """

    def monter_ce_qui_est_cache(self):
        super().monter_ce_qui_est_cache()
        droits.ouvrir_formation(self.sacha, self.fanfare)
        creer_pupitre(self.fanfare, self.sacha, "Trompette", principal=True)
        self.mon_annotation = self.annoter(self.sacha, self.partie, "Mon doigté")
        for objet in (
            Favori(utilisateur=self.sacha, oeuvre=self.cachee), Lecture(utilisateur=self.sacha, partie=self.partie),
            ChoixPartie(utilisateur=self.sacha, oeuvre=self.cachee, ensemble=self.fanfare, partie=self.partie),
            MorceauArchive(utilisateur=self.sacha, ensemble=self.fanfare, oeuvre=self.cachee),
        ):  # fmt: skip
            objet.save()
        elements = [{"type": "oeuvre", "oeuvre": str(o.uuid)} for o in (self.marche, self.cachee, self.sans_partie)]
        elements.append({"type": "fichier", "import": str(self.recu.uuid), "titre": f"Reçue {MARQUE}"})
        self.a_moi = enregistrer_setlist(
            {"titre": "Mon travail", "date": (timezone.localdate() + datetime.timedelta(days=4)).isoformat(), "ensemble": self.fanfare, "elements": elements},
            par=self.sacha, via="web",
        )  # fmt: skip
        self.mes_exports = [
            Tache.objects.create(
                type=type_, etat=Tache.Etat.TERMINEE, resultat={"chemin": f"Exports/{type_} {MARQUE}.pdf", "oeuvres": [str(self.cachee.uuid)]},
                parametres={**parametres, "utilisateur": self.sacha.pk, "par": self.sacha.pk},
            )
            for type_, parametres in (
                ("exporter_annote", {"partie": str(self.partie.uuid)}), ("exporter_livret", {"setlist": str(self.a_moi.uuid)}),
                ("feuille_setlist", {"setlist": str(self.a_moi.uuid)}),
            )
        ]  # fmt: skip
        droits.fermer_formation(self.sacha, self.fanfare)

    def traces_a_chercher(self):
        return {MARQUE}  # les uuid de ses propres objets restent dans ses objets ; aucun nom, lui, ne sort

    def objets(self):
        objets = super().objets()
        objets["setlist"] += (self.a_moi.uuid,)
        objets["tache"] += tuple(tache.pk for tache in self.mes_exports)
        return objets

    def test_plus_aucun_titre_sur_le_site(self):
        objets = self.objets()
        for cle in adresses():
            if cle in ("web:historique", "comptes:deconnexion", "api:synchro") or not ADRESSES[cle] and cle.startswith("connecteur:"):
                continue
            for arguments in itertools.product(*(objets[genre] for genre in ADRESSES[cle])):
                chemin, entetes = self.ouvrir(cle, arguments)
                with self.subTest(cle=cle, arguments=arguments):
                    self.assertSansTrace(self.client.get(chemin, **entetes), chemin)

    def test_ma_tablette_ne_garde_que_ce_que_dit_ma_setlist(self):
        """Ma setlist part telle qu'elle est écrite (masquée, elle reviendrait abîmée) ; tout le reste se tait."""
        objets = {o["uuid"]: o for o in self.api("GET", "synchro", self.jeton, requete="complet=1").json()["objets"]}
        elements = objets.pop(str(self.a_moi.uuid))["donnees"]["elements"]
        self.assertEqual(elements[-1]["titre"], f"Reçue {MARQUE}")
        self.assertNotIn(MARQUE, json.dumps([objets, elements[:-1]], ensure_ascii=False).lower())

    def test_ma_setlist_dit_quoi_faire(self):
        page = self.client.get(f"/setlists/{self.a_moi.uuid}/")
        self.assertContains(page, "Pas dans vos groupes", count=3)
        self.assertContains(page, "Marche")
        self.assertNotContains(page, str(self.cachee.uuid))
        lecteur = self.client.get(f"/lecteur/setlists/{self.a_moi.uuid}/")
        self.assertContains(lecteur, "Pas dans vos groupes")

    def test_ma_feuille_et_mon_livret_ne_le_disent_pas(self):
        def texte(octets):
            return " ".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(octets)).pages)

        feuille = texte(contenu(self.client.get(f"/setlists/{self.a_moi.uuid}/feuille/")))
        self.assertIn("Marche", feuille)
        self.assertEqual(feuille.count("Pas dans vos groupes"), 3)
        self.assertNotIn(MARQUE, feuille.lower())
        livret = exports.livret_setlist(str(self.a_moi.uuid), self.sacha, annotations=False)
        lu = texte((self.bibliotheque / livret["chemin"]).read_bytes())
        self.assertIn("Marche", lu)
        self.assertNotIn(MARQUE, (lu + json.dumps(livret, ensure_ascii=False)).lower())

    def test_mes_anciens_exports_ne_s_ouvrent_plus(self):
        for tache in self.mes_exports:
            self.assertEqual(self.client.get(f"/exports/{tache.pk}/").status_code, 404)

    def test_mes_annotations_restent_a_moi(self):
        """Rien n'est effacé : elles reviennent avec le groupe (règle d'or 5)."""
        self.assertEqual(self.client.get(f"/lecteur/parties/{self.partie.uuid}/").status_code, 404)
        self.assertFalse(Annotation.objects.get(pk=self.mon_annotation.pk).supprime)
        droits.ouvrir_formation(self.sacha, self.fanfare)
        reponse = self.client.get("/lecteur/api/annotations", {"partie": self.partie.uuid})
        self.assertEqual([o["uuid"] for o in reponse.json()["objets"]], [str(self.mon_annotation.uuid)])


class RouvrirParUneSetlistTests(Base):
    """Une setlist n'ouvre pas ce que son auteur ne voit plus : ni à lui, ni à ceux qui la voient (§4.7)."""

    def monter_ce_qui_est_cache(self):
        super().monter_ce_qui_est_cache()
        self.lou = creer_compte("lou", administrateur=False)
        droits.ouvrir_formation(self.lou, self.harmonie)
        droits.ouvrir_formation(self.sacha, self.fanfare)
        self.bal = enregistrer_setlist(
            {"titre": "Mon bal", "ensemble": self.fanfare, "elements": [{"type": "oeuvre", "oeuvre": str(self.cachee.uuid)}]},
            par=self.sacha, via="web",
        )  # fmt: skip

    def setUp(self):
        super().setUp()
        self.jetons = {self.sacha: self.jeton, self.lou: self.appairer(self.lou, nom="Tablette de Lou")[0]}

    def assertFermee(self):
        for compte, jeton in self.jetons.items():
            self.client.force_login(compte)
            self.assertEqual(self.client.get(reverse("web:oeuvre", args=[self.cachee.uuid])).status_code, 404, compte)
            self.assertEqual(self.client.get(f"/fichiers/{self.partie.fichier.sha256}.pdf").status_code, 404, compte)
            self.assertEqual(self.api("GET", "fichier", jeton, args=[self.partie.fichier.sha256]).status_code, 404, compte)
            tirage = self.api("GET", "synchro", jeton, requete="depuis=0&complet=1").json()["objets"]
            self.assertNotIn(MARQUE, json.dumps(tirage, ensure_ascii=False).lower(), compte)
        self.client.force_login(self.sacha)

    def modifier(self, setlist, **champs):
        page = self.client.get(f"/setlists/{setlist.uuid}/")
        donnees = {nom: valeur for nom, valeur in page.context["formulaire"].initial.items() if valeur is not None}
        donnees |= {"action": "modifier", "titre": setlist.titre, "type": setlist.type} | champs
        reponse = self.client.post(f"/setlists/{setlist.uuid}/", donnees, follow=True)
        setlist.refresh_from_db()
        return reponse

    def test_en_changeant_la_formation_de_sa_setlist(self):
        self.assertEqual(self.client.get(reverse("web:oeuvre", args=[self.cachee.uuid])).status_code, 200)
        droits.fermer_formation(self.sacha, self.fanfare)
        self.assertFermee()
        page = self.modifier(self.bal, ensemble=self.harmonie.uuid)
        self.assertEqual(self.bal.ensemble, self.harmonie)
        self.assertContains(page, "Pas dans vos groupes")
        self.assertFermee()

    def test_depuis_sa_tablette(self):
        droits.fermer_formation(self.sacha, self.fanfare)
        changement = {
            "type": "setlist", "uuid": str(self.bal.uuid), "id_changement": str(uuid.uuid4()), "supprime": False,
            "base_revision": self.bal.revision, "age_ms": 0,
            "donnees": {"ensemble": str(self.harmonie.uuid)}, "base": {"ensemble": str(self.fanfare.uuid)},
        }  # fmt: skip
        reponse = self.api("POST", "synchro", self.jeton, donnees={"changements": [changement]}).json()["resultats"][0]
        self.assertEqual(reponse["statut"], "applique", reponse)
        self.bal.refresh_from_db()
        self.assertEqual(self.bal.ensemble, self.harmonie)
        self.assertFermee()

    def test_en_la_dupliquant_avec_un_compte_qui_partage(self):
        changer_compte(self.sacha, par=self.camille, partage_avec=[self.lou])
        droits.fermer_formation(self.sacha, self.fanfare)
        self.client.post(f"/setlists/{self.bal.uuid}/", {"action": "dupliquer", "titre": "Copie"})
        copie = Setlist.objets_actifs.get(titre="Copie")
        self.assertIsNone(copie.ensemble)
        self.assertFermee()
        self.client.force_login(self.lou)
        self.client.post(f"/setlists/{copie.uuid}/", {"action": "dupliquer", "titre": "Copie de copie"})
        self.assertTrue(Setlist.objets_actifs.filter(titre="Copie de copie", proprietaire=self.lou).exists())
        self.assertFermee()

    def test_le_titre_d_une_partition_recue_ne_passe_pas_dans_une_copie(self):
        """Lou lit « Pas dans vos groupes » dans la setlist de Sacha : ni sa tablette ni sa copie n'en disent plus."""
        recue = {"type": "fichier", "import": str(self.recu.uuid), "titre": f"Reçue {MARQUE}"}
        enregistrer_setlist({"uuid": str(self.bal.uuid), "ensemble": self.harmonie, "elements": [recue]}, par=self.sacha, via="web")
        droits.fermer_formation(self.sacha, self.fanfare)
        for compte in (self.sacha, self.lou):
            self.client.force_login(compte)
            self.client.post(f"/setlists/{self.bal.uuid}/", {"action": "dupliquer", "titre": f"Copie de {compte}"})
        titres = {copie.titre: copie.elements[0]["titre"] for copie in Setlist.objets_actifs.filter(titre__startswith="Copie de ")}
        self.assertEqual(titres, {"Copie de sacha": f"Reçue {MARQUE}", "Copie de lou": "Pas dans vos groupes"})
        tirage = self.api("GET", "synchro", self.jetons[self.lou], requete="depuis=0&complet=1").json()["objets"]
        self.assertIn(str(self.bal.uuid), {objet["uuid"] for objet in tirage})
        self.assertNotIn(MARQUE, json.dumps(tirage, ensure_ascii=False).lower())

    def test_ceux_a_qui_elle_ouvrait_un_morceau_le_perdent_aussi(self):
        self.modifier(self.bal, ensemble=self.harmonie.uuid)
        self.client.force_login(self.lou)
        self.assertEqual(self.client.get(reverse("web:oeuvre", args=[self.cachee.uuid])).status_code, 200)
        curseur = self.api("GET", "synchro", self.jetons[self.lou], requete="depuis=0&complet=1").json()["revision"]
        droits.fermer_formation(self.sacha, self.fanfare)
        page = self.api("GET", "synchro", self.jetons[self.lou], requete=f"depuis={curseur}").json()
        self.assertEqual((page["reinitialiser"], page.get("motif")), (True, "droits"))
        self.assertFermee()


# --------------------------------------------------------------------------- l'administrateur et les annotations


class AnnotationsDesAutresTests(Base):
    """L'administratrice voit toutes les partitions, mais pas les annotations d'un compte qui ne partage pas avec elle."""

    def test_ni_sur_le_site_ni_sur_sa_tablette(self):
        self.client.force_login(self.camille)
        secrete = self.annoter(self.sacha, self.trompette, "Dièse oublié")
        traces = {str(secrete.uuid), "dièse oublié"}
        objets = self.objets()
        self.traces = traces
        for cle in adresses():
            if cle == "comptes:deconnexion" or not cle.startswith(("web:", "lecteur:", "importation:", "synchro:", "exploitation:", "comptes:")):
                continue
            for arguments in itertools.product(*(objets[genre] for genre in ADRESSES[cle])):
                chemin = reverse(cle, args=arguments)
                with self.subTest(cle=cle, arguments=arguments):
                    self.assertSansTrace(self.client.get(chemin), chemin)
        self.assertSansTrace(self.client.get("/lecteur/api/annotations", {"partie": self.trompette.uuid}), "annotations")
        self.assertSansTrace(self.api("GET", "synchro", self.jeton_camille), "tirage")
