"""
Appairage (architecture §6.6) : codes (alphabet, normalisation, 10 minutes, une seule fois, un nouveau
code annule l'ancien), limites d'essais (5 par adresse et 10 minutes -> 429 ; 20 toutes adresses ->
codes annulés et « appairage_bloque »), code à distance (16 caractères, seulement en https), preuve
d'identité (vecteurs de contrats/appairage.json).
"""
import json
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bibliotheque import appairage as regles
from bibliotheque.models import Historique
from synchro import services
from synchro.models import Appareil, CodeAppairage, EssaiAppairage

from .outils import AvecTablette, Silencieux, creer_compte, defi


def appairer(client, code, ip="192.168.1.30", **champs):
    return client.post(
        reverse("api:appairage"), {"code": code, **champs}, content_type="application/json", REMOTE_ADDR=ip
    )


class CodesTests(Silencieux, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")

    def test_code_tire_dans_l_alphabet_et_seule_l_empreinte_est_gardee(self):
        code, objet = services.creer_code(self.camille)
        self.assertEqual(len(code), 8)
        self.assertTrue(set(code) <= set(regles.ALPHABET))
        self.assertEqual(objet.code_empreinte, regles.empreinte(code))
        self.assertNotIn(code, json.dumps(list(CodeAppairage.objects.values()), default=str), "Le code en clair n'est jamais gardé.")
        self.assertAlmostEqual((objet.expire_le - timezone.now()).total_seconds(), 600, delta=5)

    def test_un_nouveau_code_annule_les_codes_non_utilises_du_meme_compte(self):
        sacha = creer_compte("sacha")
        premier, _objet = services.creer_code(self.camille)
        autre_compte, _objet = services.creer_code(sacha)
        second, _objet = services.creer_code(self.camille)
        self.assertEqual(appairer(self.client, premier).json()["erreur"], "code_expire")
        self.assertEqual(appairer(self.client, second).status_code, 201)
        self.assertEqual(appairer(self.client, autre_compte).status_code, 201, "Les codes de l'autre compte restent valables.")

    def test_saisie_toleree(self):
        """Minuscules, espaces et tirets d'un clavier ou d'un correcteur, O lu 0, I et L lus 1."""
        with mock.patch.object(services, "tirer_code", return_value="01ABCD1E"):
            services.creer_code(self.camille)
        reponse = appairer(self.client, "o\u2011lab\u00a0cdie", nom="  Tablette   du salon  ")
        self.assertEqual(reponse.status_code, 201, reponse.content)
        self.assertEqual(reponse.json()["appareil"]["nom"], "Tablette du salon")

    def test_code_invalide_ou_mal_forme(self):
        services.creer_code(self.camille)
        for saisi in ("ZZZZ-ZZZZ", "trop court", "", None, 12345678, "ABCD-EFGU"):
            with self.subTest(saisi=saisi):
                reponse = appairer(self.client, saisi, ip=f"10.0.0.{len(str(saisi))}")
                self.assertEqual(reponse.status_code, 422)
                corps = reponse.json()
                self.assertEqual(corps["erreur"], "code_invalide")
                self.assertTrue(corps["message"])
                self.assertRegex(corps["detail"], r"^[0-9A-F]{4}$")

    def test_code_expire_apres_dix_minutes(self):
        code, objet = services.creer_code(self.camille)
        CodeAppairage.objects.filter(pk=objet.pk).update(expire_le=timezone.now() - timedelta(seconds=1))
        reponse = appairer(self.client, code)
        self.assertEqual((reponse.status_code, reponse.json()["erreur"]), (422, "code_expire"))
        self.assertFalse(Appareil.objects.exists())

    def test_compte_desactive(self):
        code, _objet = services.creer_code(self.camille)
        self.camille.is_active = False
        self.camille.save()
        self.assertEqual(appairer(self.client, code).json()["erreur"], "code_expire")

    def test_nom_par_defaut_et_champs_bornes(self):
        code, _objet = services.creer_code(self.camille)
        reponse = appairer(self.client, code, nom="", modele="M" * 500, version_app="9" * 80)
        appareil = Appareil.objects.get(uuid=reponse.json()["appareil"]["uuid"])
        self.assertEqual(appareil.nom, f"Tablette de {self.camille.profil.nom_affiche}")
        self.assertEqual(len(appareil.modele), 200)
        self.assertEqual(len(appareil.version_app), 50)

    def test_corps_illisible(self):
        reponse = self.client.post(reverse("api:appairage"), "pas du json", content_type="application/json")
        self.assertEqual(reponse.status_code, 400)
        self.assertNotIn("erreur", reponse.json(), "Pas de code inventé hors de contrats/erreurs.json.")
        self.assertIn("message", reponse.json())
        liste = self.client.post(reverse("api:appairage"), "[1, 2]", content_type="application/json")
        self.assertEqual(liste.status_code, 400)

    def test_deux_tablettes_meme_code(self):
        """Le code ne sert qu'une fois, même si deux tablettes l'envoient presque en même temps."""
        code, _objet = services.creer_code(self.camille)
        # La seconde tablette a lu le code « valable » juste avant que la première ne le prenne.
        with mock.patch.object(services, "etat_code", side_effect=lambda o: "valable"):
            self.assertEqual(appairer(self.client, code).status_code, 201)
            seconde = appairer(self.client, code, ip="192.168.1.31")
        self.assertEqual(seconde.json()["erreur"], "code_expire")
        self.assertEqual(Appareil.objects.count(), 1)


class LimitesEssaisTests(Silencieux, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")

    def test_cinq_essais_rates_par_adresse_puis_429(self):
        code, _objet = services.creer_code(self.camille)
        for _numero in range(5):
            self.assertEqual(appairer(self.client, "AAAA-AAAA", ip="192.168.1.50").status_code, 422)
        bloque = appairer(self.client, code, ip="192.168.1.50")
        self.assertEqual(bloque.status_code, 429)
        self.assertEqual(bloque.json()["erreur"], "trop_d_essais")
        self.assertTrue(1 <= int(bloque["Retry-After"]) <= 601)
        # Pendant le blocage, les essais ne sont plus notés (la table ne grossit pas sous une attaque).
        self.assertEqual(EssaiAppairage.objects.filter(ip="192.168.1.50").count(), 5)
        # Le bon code reste utilisable depuis une autre adresse.
        self.assertEqual(appairer(self.client, code, ip="192.168.1.51").status_code, 201)

    def test_la_fenetre_de_dix_minutes_glisse(self):
        for _numero in range(5):
            appairer(self.client, "AAAA-AAAA", ip="192.168.1.50")
        EssaiAppairage.objects.update(quand=timezone.now() - timedelta(minutes=11))
        code, _objet = services.creer_code(self.camille)
        self.assertEqual(appairer(self.client, code, ip="192.168.1.50").status_code, 201)

    def test_derriere_le_proxy_aucun_essai_n_est_compte(self):
        """
        L'appairage ne répond qu'au réseau de la maison (§6.6) : derrière le proxy de DSM, refus 403 avant
        tout essai ; les essais comptés (5 par adresse) sont ceux des appareils de la maison, à leur adresse.
        """
        for _numero in range(6):
            reponse = self.client.post(
                reverse("api:appairage"), {"code": "AAAA-AAAA"}, content_type="application/json",
                REMOTE_ADDR="192.168.1.2", HTTP_X_REAL_IP="203.0.113.7",
            )
            self.assertEqual((reponse.status_code, reponse.json()["erreur"]), (403, "appairage_hors_maison"))
        self.assertFalse(EssaiAppairage.objects.exists())
        for _numero in range(5):
            self.assertEqual(appairer(self.client, "AAAA-AAAA", ip="192.168.1.40").status_code, 422)
        self.assertEqual(set(EssaiAppairage.objects.values_list("ip", flat=True)), {"192.168.1.40"})
        self.assertEqual(appairer(self.client, "AAAA-AAAA", ip="192.168.1.40").status_code, 429)
        self.assertEqual(appairer(self.client, "AAAA-AAAA", ip="192.168.1.41").status_code, 422)

    def test_vingt_echecs_toutes_adresses_annulent_les_codes(self):
        code, _objet = services.creer_code(self.camille)
        for numero in range(20):
            appairer(self.client, "AAAA-AAAA", ip=f"10.1.{numero}.1")
        self.assertEqual(Historique.objects.filter(action="appairage_bloque").count(), 1)
        trace = Historique.objects.get(action="appairage_bloque")
        self.assertEqual(trace.details["codes_annules"], 1)
        self.assertEqual(appairer(self.client, code, ip="10.2.0.1").json()["erreur"], "code_expire")
        # Les échecs suivants n'écrivent pas une ligne d'historique chacun (aucun code à annuler).
        appairer(self.client, "AAAA-AAAA", ip="10.2.0.2")
        self.assertEqual(Historique.objects.filter(action="appairage_bloque").count(), 1)


class IdentiteTests(AvecTablette, TestCase):
    def test_vecteurs_du_contrat(self):
        """La preuve rendue par le serveur est celle de contrats/appairage.json."""
        with open(settings.PARTITIONS_CONTRATS / "appairage.json", encoding="utf-8") as flux:
            contrat = json.load(flux)
        camille = creer_compte("camille")
        for cas in contrat["preuves"]:
            with self.subTest(cas=cas["nom"]):
                appareil, _cree = Appareil.objects.get_or_create(
                    jeton_empreinte=regles.empreinte(cas["entree"]["jeton"]),
                    defaults={"utilisateur": camille, "nom": cas["nom"]},
                )
                self.assertEqual(appareil.jeton_empreinte, cas["attendu"]["empreinte_jeton"])
                reponse = self.client.post(
                    reverse("api:identite"),
                    {"appareil": str(appareil.uuid), "defi": cas["entree"]["defi"]},
                    content_type="application/json",
                )
                self.assertEqual(reponse.status_code, 200)
                self.assertEqual(reponse.json(), {"preuve": cas["attendu"]["preuve"]})
                self.assertEqual(reponse["Cache-Control"], "no-store")

    def test_appareil_revoque(self):
        jeton, donnees = self.appairer(creer_compte("camille"))
        appareil = Appareil.objects.get(uuid=donnees["appareil"]["uuid"])
        services.revoquer(appareil, par=None)
        reponse = self.client.post(
            reverse("api:identite"), {"appareil": str(appareil.uuid), "defi": defi()}, content_type="application/json"
        )
        self.assertEqual(reponse.status_code, 404, "Une tablette révoquée ne peut plus prouver qu'elle parle au bon NAS.")

    def test_defis_mal_formes(self):
        with open(settings.PARTITIONS_CONTRATS / "appairage.json", encoding="utf-8") as flux:
            contrat = json.load(flux)
        _jeton, donnees = self.appairer(creer_compte("camille"))
        for cas in contrat["defis_invalides"]:
            with self.subTest(cas=cas["nom"]):
                reponse = self.client.post(
                    reverse("api:identite"),
                    {"appareil": donnees["appareil"]["uuid"], "defi": cas["entree"]},
                    content_type="application/json",
                )
                self.assertEqual(reponse.status_code, 400)

    def test_appareil_inconnu(self):
        for valeur in ("pas-un-uuid", "8f0c2b1e-0000-4000-8000-000000000000", None):
            with self.subTest(valeur=valeur):
                reponse = self.client.post(
                    reverse("api:identite"), {"appareil": valeur, "defi": defi()}, content_type="application/json"
                )
                self.assertEqual(reponse.status_code, 404)

    def test_seulement_au_reseau_local(self):
        """
        La preuve ne sert qu'aux adresses http, toujours locales (§6.6). Rendue à travers le proxy de
        DSM, elle se relaierait : un faux NAS sur un Wi-Fi étranger la demanderait au vrai NAS par
        https, la rendrait à la tablette, puis recevrait son jeton en clair.
        """
        _jeton, donnees = self.appairer(creer_compte("camille"))
        corps = {"appareil": donnees["appareil"]["uuid"], "defi": defi()}
        a_travers_le_proxy = {
            "REMOTE_ADDR": "172.17.0.1",
            "HTTP_X_REAL_IP": "203.0.113.7",
            "HTTP_X_FORWARDED_FOR": "203.0.113.7",
            "HTTP_X_FORWARDED_PROTO": "https",
        }
        for nom, entetes in (
            ("proxy de DSM", a_travers_le_proxy),
            ("proxy, adresse relayée locale", {**a_travers_le_proxy, "HTTP_X_REAL_IP": "192.168.1.30"}),
            ("seulement X-Forwarded-Proto", {"REMOTE_ADDR": "192.168.1.30", "HTTP_X_FORWARDED_PROTO": "https"}),
            ("adresse publique directe", {"REMOTE_ADDR": "203.0.113.7"}),
        ):
            with self.subTest(nom):
                reponse = self.client.post(reverse("api:identite"), corps, content_type="application/json", **entetes)
                self.assertEqual(reponse.status_code, 404)
                self.assertNotIn("preuve", reponse.json())
        for adresse in ("192.168.1.30", "172.17.0.1", "10.0.2.2", "127.0.0.1"):
            with self.subTest(adresse=adresse):
                reponse = self.client.post(
                    reverse("api:identite"), corps, content_type="application/json", REMOTE_ADDR=adresse
                )
                self.assertEqual(reponse.status_code, 200)
                self.assertIn("preuve", reponse.json())


class AppairageALaMaisonTests(Silencieux, TestCase):
    """
    Constat SEC-01 (§6.6) : le code d'appairage est un secret court qui peut circuler en clair en http.
    Seul le réseau de la maison peut le racheter, comme /identite : un faux NAS sur un Wi-Fi étranger qui
    relaierait le code par https (à travers le proxy de DSM) n'obtient rien, et le code reste valable.
    """

    A_TRAVERS_LE_PROXY = {
        "REMOTE_ADDR": "172.17.0.1",
        "HTTP_X_REAL_IP": "203.0.113.7",
        "HTTP_X_FORWARDED_FOR": "203.0.113.7",
        "HTTP_X_FORWARDED_PROTO": "https",
    }

    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")

    def test_refuse_hors_de_la_maison_sans_consommer_le_code(self):
        code, objet = services.creer_code(self.camille)
        for nom, entetes in (
            ("proxy de DSM", self.A_TRAVERS_LE_PROXY),
            ("proxy, adresse relayée locale", {**self.A_TRAVERS_LE_PROXY, "HTTP_X_REAL_IP": "192.168.1.30"}),
            ("seulement X-Forwarded-Proto", {"REMOTE_ADDR": "192.168.1.30", "HTTP_X_FORWARDED_PROTO": "https"}),
            ("adresse publique directe", {"REMOTE_ADDR": "203.0.113.7"}),
        ):
            with self.subTest(nom):
                reponse = self.client.post(
                    reverse("api:appairage"), {"code": code, "nom": "Tablette", "adresse": "https://partitions.exemple.org"},
                    content_type="application/json", **entetes,
                )
                self.assertEqual(reponse.status_code, 403)
                corps = reponse.json()
                self.assertEqual(corps["erreur"], "appairage_hors_maison")
                self.assertEqual(corps["message"], "Ce code court ne marche qu'avec l'adresse locale du NAS, à la maison.")
                self.assertNotIn("jeton", corps)
        objet.refresh_from_db()
        self.assertFalse(objet.utilise)
        self.assertFalse(EssaiAppairage.objects.exists())
        self.assertFalse(Appareil.objects.exists())
        self.assertFalse(Historique.objects.filter(action="appairage_bloque").exists())
        # Le même code, tapé à la maison (adresse locale, en direct) : la tablette est reliée.
        reponse = appairer(self.client, code, ip="192.168.1.30")
        self.assertEqual(reponse.status_code, 201, reponse.content)
        self.assertEqual(Appareil.objects.count(), 1)

    def test_adresses_de_la_maison_acceptees(self):
        for adresse in ("192.168.1.30", "10.0.2.2", "172.17.0.5", "127.0.0.1"):
            with self.subTest(adresse=adresse):
                code, _objet = services.creer_code(self.camille)
                self.assertEqual(appairer(self.client, code, ip=adresse).status_code, 201)


# Une demande arrivée par le proxy inversé de DSM, en https, depuis Internet.
PAR_HTTPS = {
    "REMOTE_ADDR": "172.17.0.1",
    "HTTP_X_REAL_IP": "203.0.113.7",
    "HTTP_X_FORWARDED_FOR": "203.0.113.7",
    "HTTP_X_FORWARDED_PROTO": "https",
}


@override_settings(PARTITIONS_ADRESSES=["https://partitions.exemple.fr", "http://192.168.1.10:8050"])
class CodeADistanceTests(Silencieux, TestCase):
    """
    §6.6 : hors de la maison, un second secret, long (16 caractères, 80 bits), accepté seulement en https.
    Le code court reste réservé à la maison ; les deux appartiennent au même CodeAppairage.
    """

    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")

    def par_https(self, code, ip="203.0.113.7", **champs):
        entetes = {**PAR_HTTPS, "HTTP_X_REAL_IP": ip, "HTTP_X_FORWARDED_FOR": ip}
        return self.client.post(reverse("api:appairage"), {"code": code, **champs}, content_type="application/json", **entetes)

    def test_un_code_a_distance_accompagne_le_code_de_la_maison(self):
        codes = services.creer_codes(self.camille)
        self.assertEqual(len(codes.maison), 8)
        self.assertEqual(len(codes.distant), 16)
        self.assertTrue(set(codes.distant) <= set(regles.ALPHABET))
        objet = CodeAppairage.objects.get()
        self.assertEqual(objet, codes.objet)
        self.assertEqual(objet.code_empreinte, regles.empreinte(codes.maison))
        self.assertEqual(objet.code_distant_empreinte, regles.empreinte(codes.distant))
        en_base = json.dumps(list(CodeAppairage.objects.values()), default=str)
        self.assertNotIn(codes.maison, en_base)
        self.assertNotIn(codes.distant, en_base, "Aucun des deux codes n'est gardé en clair.")
        self.assertAlmostEqual((objet.expire_le - timezone.now()).total_seconds(), 600, delta=5)

    def test_sans_adresse_https_pas_de_code_a_distance(self):
        for adresses in (["http://192.168.1.10:8050"], [], ["https://partitions exemple.fr", "http://192.168.1.10:8050"]):
            with self.subTest(adresses=adresses), override_settings(PARTITIONS_ADRESSES=adresses):
                codes = services.creer_codes(self.camille)
                self.assertIsNone(codes.distant)
                self.assertIsNone(codes.objet.code_distant_empreinte)
                self.assertEqual(appairer(self.client, codes.maison).status_code, 201, "Tout reste comme avant à la maison.")

    def test_relier_hors_de_la_maison(self):
        codes = services.creer_codes(self.camille)
        reponse = self.par_https(regles.afficher_code(codes.distant).lower(), nom="Téléphone de Camille", version_app="60")
        self.assertEqual(reponse.status_code, 201, reponse.content)
        donnees = reponse.json()
        self.assertTrue(donnees["jeton"])
        self.assertEqual(donnees["adresses"], ["https://partitions.exemple.fr", "http://192.168.1.10:8050"])
        appareil = Appareil.objects.get()
        self.assertEqual((appareil.nom, appareil.utilisateur), ("Téléphone de Camille", self.camille))
        trace = Historique.objects.get(action="appairer")
        self.assertIn("par l'adresse en https", trace.resume)
        self.assertTrue(trace.details["a_distance"])
        essai = EssaiAppairage.objects.get()
        self.assertEqual((essai.ip, essai.reussi, essai.distant), ("203.0.113.7", True, True))

    def test_a_la_maison_la_trace_ne_parle_pas_de_distance(self):
        self.assertEqual(appairer(self.client, services.creer_codes(self.camille).maison).status_code, 201)
        trace = Historique.objects.get(action="appairer")
        self.assertNotIn("https", trace.resume)
        self.assertFalse(trace.details["a_distance"])

    def test_se_servir_de_l_un_consomme_les_deux(self):
        codes = services.creer_codes(self.camille)
        self.assertEqual(self.par_https(codes.distant).status_code, 201)
        self.assertEqual(appairer(self.client, codes.maison).json()["erreur"], "code_expire")
        codes = services.creer_codes(self.camille)
        self.assertEqual(appairer(self.client, codes.maison, ip="192.168.1.31").status_code, 201)
        self.assertEqual(self.par_https(codes.distant).json()["erreur"], "code_expire")
        self.assertEqual(Appareil.objects.count(), 2)

    def test_un_nouveau_code_annule_les_deux_anciens(self):
        premiers = services.creer_codes(self.camille)
        seconds = services.creer_codes(self.camille)
        self.assertEqual(self.par_https(premiers.distant).json()["erreur"], "code_expire")
        self.assertEqual(appairer(self.client, premiers.maison).json()["erreur"], "code_expire")
        self.assertEqual(self.par_https(seconds.distant).status_code, 201)

    def test_meme_duree_que_le_code_de_la_maison(self):
        codes = services.creer_codes(self.camille)
        CodeAppairage.objects.update(expire_le=timezone.now() - timedelta(seconds=1))
        reponse = self.par_https(codes.distant)
        self.assertEqual((reponse.status_code, reponse.json()["erreur"]), (422, "code_expire"))
        self.assertFalse(Appareil.objects.exists())

    def test_compte_desactive(self):
        codes = services.creer_codes(self.camille)
        self.camille.is_active = False
        self.camille.save()
        self.assertEqual(self.par_https(codes.distant).json()["erreur"], "code_expire")

    def test_en_http_le_code_long_est_refuse_sans_etre_consomme(self):
        codes = services.creer_codes(self.camille)
        for nom, entetes in (
            ("à la maison, en direct", {"REMOTE_ADDR": "192.168.1.30"}),
            ("proxy en http", {**PAR_HTTPS, "HTTP_X_FORWARDED_PROTO": "http"}),
            ("proxy qui ne dit pas https", {"REMOTE_ADDR": "172.17.0.1", "HTTP_X_REAL_IP": "203.0.113.7"}),
            ("adresse publique directe", {"REMOTE_ADDR": "203.0.113.7"}),
        ):
            with self.subTest(nom):
                reponse = self.client.post(
                    reverse("api:appairage"), {"code": codes.distant}, content_type="application/json", **entetes
                )
                self.assertEqual((reponse.status_code, reponse.json()["erreur"]), (403, "appairage_sans_https"))
                self.assertIn("https://", reponse.json()["message"])
                self.assertNotIn("jeton", reponse.json())
        self.assertFalse(EssaiAppairage.objects.exists(), "Ce n'est pas un essai de code : rien n'est compté.")
        codes.objet.refresh_from_db()
        self.assertFalse(codes.objet.utilise)
        self.assertEqual(self.par_https(codes.distant).status_code, 201, "Le code sert toujours, en https.")

    def test_le_code_court_reste_refuse_en_https(self):
        codes = services.creer_codes(self.camille)
        reponse = self.par_https(codes.maison)
        self.assertEqual((reponse.status_code, reponse.json()["erreur"]), (403, "appairage_hors_maison"))
        self.assertFalse(EssaiAppairage.objects.exists())
        self.assertEqual(appairer(self.client, codes.maison).status_code, 201)

    def test_les_deux_empreintes_ne_se_confondent_pas(self):
        """Le code long d'un compte ne se cherche que parmi les codes longs, le court que parmi les courts."""
        codes = services.creer_codes(self.camille)
        CodeAppairage.objects.update(code_empreinte=regles.empreinte(codes.distant), code_distant_empreinte=regles.empreinte(codes.maison))
        self.assertEqual(self.par_https(codes.distant).json()["erreur"], "code_invalide")
        self.assertEqual(appairer(self.client, codes.maison).json()["erreur"], "code_invalide")

    def test_code_mal_forme_depuis_internet(self):
        for saisi in ("", None, "ABCD-EFGH-JKMN", "x" * 5000, 42):
            with self.subTest(saisi=str(saisi)[:20]):
                reponse = self.par_https(saisi, ip="203.0.113.9")
                self.assertEqual((reponse.status_code, reponse.json()["erreur"]), (422, "code_invalide"))
        self.assertFalse(EssaiAppairage.objects.filter(distant=False).exists())

    def test_deux_appareils_les_deux_codes_en_meme_temps(self):
        """L'un avec le code long, l'autre avec le court, presque en même temps : un seul l'emporte."""
        codes = services.creer_codes(self.camille)
        with mock.patch.object(services, "etat_code", side_effect=lambda o: "valable"):
            self.assertEqual(self.par_https(codes.distant).status_code, 201)
            second = appairer(self.client, codes.maison)
        self.assertEqual(second.json()["erreur"], "code_expire")
        self.assertEqual(Appareil.objects.count(), 1)

    def test_essais_rates_limites_par_adresse_reelle(self):
        codes = services.creer_codes(self.camille)
        for _numero in range(5):
            self.assertEqual(self.par_https("AAAA-AAAA-AAAA-AAAA").json()["erreur"], "code_invalide")
        bloque = self.par_https(codes.distant)
        self.assertEqual((bloque.status_code, bloque.json()["erreur"]), (429, "trop_d_essais"))
        self.assertTrue(1 <= int(bloque["Retry-After"]) <= 601)
        self.assertEqual(EssaiAppairage.objects.count(), 5, "Pendant le blocage, rien n'est plus noté.")
        self.assertEqual(self.par_https(codes.distant, ip="203.0.113.8").status_code, 201, "Une autre adresse n'est pas gênée.")

    def test_internet_n_annule_jamais_les_codes_en_cours(self):
        """N'importe qui sur Internet peut envoyer des codes faux : cela n'empêche personne d'ajouter une tablette."""
        codes = services.creer_codes(self.camille)
        for numero in range(60):
            self.assertEqual(self.par_https("AAAA-AAAA-AAAA-AAAA", ip=f"203.0.113.{numero}").status_code, 422)
        self.assertFalse(Historique.objects.filter(action="appairage_bloque").exists())
        codes.objet.refresh_from_db()
        self.assertEqual(services.etat_code(codes.objet), "valable")
        # À la maison, 19 essais ratés de plus n'atteignent pas la limite de 20 : ceux d'Internet n'y comptent pas.
        for numero in range(19):
            appairer(self.client, "AAAA-AAAA", ip=f"10.1.{numero}.1")
        self.assertFalse(Historique.objects.filter(action="appairage_bloque").exists())
        self.assertEqual(appairer(self.client, codes.maison, ip="10.2.0.1").status_code, 201)

    def test_internet_ne_bloque_jamais_un_appairage_a_la_maison(self):
        """Même adresse des deux côtés (box qui revient sur sa propre adresse publique) : deux comptes séparés."""
        codes = services.creer_codes(self.camille)
        for _numero in range(6):
            self.par_https("AAAA-AAAA-AAAA-AAAA", ip="192.168.1.30")
        self.assertEqual(self.par_https(codes.distant, ip="192.168.1.30").status_code, 429)
        self.assertEqual(appairer(self.client, codes.maison, ip="192.168.1.30").status_code, 201)
        # Et dans l'autre sens : cinq fautes de frappe à la maison n'empêchent pas de passer par l'https.
        codes = services.creer_codes(self.camille)
        for _numero in range(5):
            appairer(self.client, "AAAA-AAAA", ip="192.168.1.40")
        self.assertEqual(appairer(self.client, codes.maison, ip="192.168.1.40").status_code, 429)
        self.assertEqual(self.par_https(codes.distant, ip="192.168.1.40").status_code, 201)

    def test_un_robot_ne_remplit_pas_la_base(self):
        """Au-delà d'un nombre d'essais ratés venus d'Internet en 10 minutes, on répond sans plus rien écrire."""
        with mock.patch.object(services, "ESSAIS_DISTANTS_GARDES", 12):
            for numero in range(20):
                self.assertEqual(self.par_https("AAAA-AAAA-AAAA-AAAA", ip=f"198.51.100.{numero}").json()["erreur"], "code_invalide")
            self.assertEqual(EssaiAppairage.objects.count(), 12)
            codes = services.creer_codes(self.camille)
            self.assertEqual(self.par_https(codes.distant).status_code, 201, "Le bon code passe toujours.")


@override_settings(PARTITIONS_ADRESSES=["192.168.1.10:8050", "HTTPS://Partitions.Exemple.org/", "http://192.168.1.10:8050/", "ftp://x"])
class AdressesTests(Silencieux, TestCase):
    def test_adresses_normalisees_sans_doublon_et_filtrees(self):
        self.assertEqual(services.adresses_tablettes(), ["http://192.168.1.10:8050", "https://partitions.exemple.org"])
        self.assertEqual(services.adresse_locale(), "http://192.168.1.10:8050")

    def test_bilan_des_adresses(self):
        bilan = services.bilan_adresses()
        self.assertEqual(bilan["acceptees"], ["http://192.168.1.10:8050", "https://partitions.exemple.org"])
        self.assertEqual(len(bilan["problemes"]), 1)
        self.assertIn("« ftp://x »", bilan["problemes"][0])
        self.assertIn("relancez l'installation", bilan["problemes"][0])
        cas = {
            "https seulement": (["https://partitions.exemple.org"], ["réseau de la maison"]),
            "http seulement": (["http://192.168.1.10:8050"], ["Aucune adresse en https"]),
            "nom public en http": (["http://partitions.exemple.org", "https://partitions.exemple.org", "http://10.0.0.2:8050"], ["nom public"]),
            "les deux, en ordre": (["https://partitions.exemple.org", "http://10.0.0.2:8050"], []),
        }
        for nom, (adresses, attendus) in cas.items():
            with self.subTest(nom), override_settings(PARTITIONS_ADRESSES=adresses):
                problemes = services.bilan_adresses()["problemes"]
                self.assertEqual(len(problemes), len(attendus), problemes)
                for attendu, probleme in zip(attendus, problemes, strict=True):
                    self.assertIn(attendu, probleme)

    def test_sans_adresse(self):
        with override_settings(PARTITIONS_ADRESSES=[], MODE_DEVELOPPEMENT=True):
            self.assertEqual(services.bilan_adresses(), {"acceptees": [], "problemes": []}, "Poste de développement.")
        with override_settings(PARTITIONS_ADRESSES=[], MODE_DEVELOPPEMENT=False):
            (probleme,) = services.bilan_adresses()["problemes"]
            self.assertIn("les tablettes ne peuvent pas être appairées", probleme)
        with override_settings(PARTITIONS_ADRESSES=["pas une adresse"], MODE_DEVELOPPEMENT=True):
            problemes = services.bilan_adresses()["problemes"]
            self.assertEqual(len(problemes), 2, "L'adresse invalide, puis l'absence d'adresse utilisable.")

    def test_relue_au_demarrage_de_l_appli(self):
        # config/wsgi.py appelle signaler_adresses() juste après le chargement de Django (gunicorn).
        with self.assertLogs("partitions.appairage", level="INFO") as journal:
            import importlib

            import config.wsgi

            importlib.reload(config.wsgi)
        texte = "\n".join(journal.output)
        self.assertIn("WARNING:partitions.appairage:L'adresse « ftp://x »", texte)
        self.assertIn("INFO:partitions.appairage:Adresses données aux tablettes, dans l'ordre : http://192.168.1.10:8050, https://partitions.exemple.org", texte)

    def test_adresse_locale_a_defaut_de_http(self):
        self.assertEqual(services.adresse_locale(["https://partitions.exemple.org"]), "https://partitions.exemple.org")
        self.assertEqual(services.adresse_locale([]), "")

    def test_adresse_distante_la_premiere_en_https(self):
        self.assertEqual(services.adresse_distante(), "https://partitions.exemple.org")
        self.assertEqual(services.adresse_distante(["http://192.168.1.10:8050", "https://b.exemple.fr", "https://a.exemple.fr"]), "https://b.exemple.fr")
        self.assertEqual(services.adresse_distante(["http://192.168.1.10:8050"]), "")

    def test_sans_https_le_bilan_dit_que_l_ajout_ne_marche_qu_a_la_maison(self):
        with override_settings(PARTITIONS_ADRESSES=["http://192.168.1.10:8050"]):
            (probleme,) = services.bilan_adresses()["problemes"]
        self.assertIn("ne se relient et ne se synchronisent qu'à la maison", probleme)
