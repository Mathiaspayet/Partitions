#!/usr/bin/env python3
"""
« Faux Claude » : refait, contre un vrai serveur Partitions, ce que fait Claude quand on ajoute le
connecteur (comme triphotos, ci/faux_claude.py). Il découvre où se connecter, s'enregistre, se fait
autoriser par la personne (connectée à Partitions), reçoit un jeton, puis utilise les outils sans
rien changer à la bibliothèque (lectures, et une écriture qui ne change rien).

Toutes les requêtes passent comme à travers le proxy inversé du NAS (en-tête X-Forwarded-Proto).
Aucune bibliothèque à installer : seulement Python. Lancé par connecteur/tests/test_faux_claude.py,
ou à la main contre un serveur qui tourne :

    python3 faux_claude.py http://127.0.0.1:8050 <identifiant> <mot de passe>
"""
import base64
import hashlib
import html
import http.client
import json
import re
import secrets
import sys
from urllib.parse import parse_qs, urlencode, urlsplit

RETOUR = "https://claude.ai/api/mcp/auth_callback"
OUTILS_ATTENDUS = {
    "etat_bibliotheque", "chercher_oeuvres", "voir_oeuvre", "modifier_oeuvre", "modifier_partie",
    "lister_ensembles", "voir_ensemble", "enregistrer_ensemble", "enregistrer_pupitre", "modifier_repertoire",
    "lister_imports", "voir_import", "voir_entetes",
    "voir_page", "lire_texte_page", "corriger_import", "valider_imports", "ecarter_import", "lister_setlists",
    "voir_setlist", "enregistrer_setlist", "manquants", "historique",
    "lister_instruments", "enregistrer_instrument",
    "importer_liens", "lister_liens", "preparer_envoi", "couper_pages_doubles",
}  # fmt: skip


class Echec(AssertionError):
    pass


class Navigateur:
    """Juste ce qu'il faut : cookies, aucun suivi automatique des redirections."""

    def __init__(self, base):
        self.base = urlsplit(base)
        self.cookies = {}

    def requete(self, methode, chemin, corps=None, entetes=None, formulaire=False):
        connexion = http.client.HTTPConnection(self.base.hostname, self.base.port, timeout=120)
        tout = {"X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.7"}
        if self.cookies:
            tout["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if formulaire:
            corps = urlencode(corps)
            tout["Content-Type"] = "application/x-www-form-urlencoded"
            tout["Origin"] = f"https://{self.base.netloc}"
        elif corps is not None and not isinstance(corps, (str, bytes)):
            corps = json.dumps(corps)
            tout["Content-Type"] = "application/json"
        tout.update(entetes or {})
        connexion.request(methode, chemin, body=corps, headers=tout)
        reponse = connexion.getresponse()
        texte = reponse.read().decode("utf-8")
        for cle, valeur in reponse.getheaders():
            if cle.lower() == "set-cookie":
                nom, _, reste = valeur.partition("=")
                self.cookies[nom.strip()] = reste.split(";", 1)[0]
        connexion.close()
        return reponse.status, {k.lower(): v for k, v in reponse.getheaders()}, texte


def verifier(condition, message, journal=print):
    if not condition:
        raise Echec(f"ÉCHEC : {message}")
    journal(f"  OK : {message}")


def jeton_csrf(page):
    trouve = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
    return trouve.group(1) if trouve else ""


class Session:
    """
    Claude branché sur Partitions (après connecter) : « rpc », « appel » (résultat MCP brut), « outil »
    (résultat lu, échec si l'outil répond une erreur) ; « personne » : le navigateur de la personne,
    connectée au site.
    """

    def __init__(self, claude, personne, acces, ok):
        self.claude, self.personne, self.acces, self.ok = claude, personne, acces, ok
        self._numero = iter(range(2, 10_000))

    def rpc(self, methode, params=None):
        statut, _, texte = self.claude.requete(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": next(self._numero), "method": methode, "params": params or {}},
            {"Authorization": f"Bearer {self.acces}"},
        )
        self.ok(statut == 200, f"{methode} répond")
        self.ok("/volume1" not in texte, f"{methode} : aucun chemin du NAS dans la réponse")
        return json.loads(texte)

    def appel(self, nom_outil, /, **arguments):
        return self.rpc("tools/call", {"name": nom_outil, "arguments": arguments})["result"]

    def outil(self, nom_outil, /, **arguments):
        resultat = self.appel(nom_outil, **arguments)
        self.ok(not resultat["isError"], f"outil {nom_outil} : {resultat['content'][0]['text'][:120]}")
        return json.loads(resultat["content"][0]["text"])

    def erreur(self, nom_outil, /, **arguments):
        """Le message d'un outil qui doit refuser."""
        resultat = self.appel(nom_outil, **arguments)
        self.ok(resultat["isError"], f"outil {nom_outil} refuse : {resultat['content'][0]['text'][:120]}")
        return resultat["content"][0]["text"]


def connecter(base, identifiant, mot_de_passe, journal=print):
    """
    Étapes 1 à 4 : découverte, enregistrement de Claude, connexion de la personne et autorisation,
    jetons. Renvoie une Session ; lève Echec au premier problème.
    """
    claude = Navigateur(base)  # les serveurs de Claude
    personne = Navigateur(base)  # le navigateur de la personne

    def ok(condition, message):
        verifier(condition, message, journal)

    # 1. Sans jeton, /mcp refuse et indique où se connecter.
    statut, entetes, _ = claude.requete("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"})
    ok(statut == 401, "/mcp refuse sans jeton (401)")
    adresse = re.search(r'resource_metadata="([^"]+)"', entetes.get("www-authenticate", ""))
    ok(adresse is not None, "la réponse indique l'adresse de découverte")
    _, _, texte = claude.requete("GET", urlsplit(adresse.group(1)).path)
    ressource = json.loads(texte)
    ok(ressource["resource"].startswith("https://") and ressource["resource"].endswith("/mcp"), "adresses en HTTPS")
    _, _, texte = claude.requete("GET", "/.well-known/oauth-authorization-server")
    serveur = json.loads(texte)
    ok(serveur["code_challenge_methods_supported"] == ["S256"], "PKCE S256 annoncé")
    chemin = {cle: urlsplit(serveur[cle]).path for cle in ("registration_endpoint", "authorization_endpoint", "token_endpoint")}

    # 2. Claude s'enregistre.
    statut, _, texte = claude.requete(
        "POST", chemin["registration_endpoint"], {"client_name": "Claude", "redirect_uris": [RETOUR]}
    )
    ok(statut == 201, "Claude s'enregistre")
    client_id = json.loads(texte)["client_id"]

    # 3. La personne se connecte à Partitions puis autorise Claude.
    verificateur = secrets.token_urlsafe(48)
    defi = base64.urlsafe_b64encode(hashlib.sha256(verificateur.encode()).digest()).rstrip(b"=").decode()
    parametres = {
        "client_id": client_id, "redirect_uri": RETOUR, "response_type": "code", "state": "etat-essai",
        "code_challenge": defi, "code_challenge_method": "S256", "scope": "partitions",
    }  # fmt: skip
    autoriser = chemin["authorization_endpoint"] + "?" + urlencode(parametres)
    statut, entetes, _ = personne.requete("GET", autoriser)
    connexion = urlsplit(entetes.get("location", "")).path
    ok(statut == 302 and connexion.endswith("/connexion/"), "autoriser Claude demande d'abord de se connecter")
    _, _, page = personne.requete("GET", connexion)
    statut, _, _ = personne.requete(
        "POST",
        connexion,
        {"csrfmiddlewaretoken": jeton_csrf(page), "username": identifiant, "password": mot_de_passe},
        formulaire=True,
    )
    ok(statut == 302, "connexion à Partitions")
    statut, _, page = personne.requete("GET", autoriser)
    ok(statut == 200 and "Autoriser Claude ?" in page, "page « Autoriser Claude ? »")
    statut, entetes, _ = personne.requete(
        "POST",
        chemin["authorization_endpoint"],
        {**parametres, "csrfmiddlewaretoken": jeton_csrf(page), "decision": "autoriser"},
        formulaire=True,
    )
    retour = urlsplit(entetes.get("location", ""))
    valeurs = parse_qs(retour.query)
    ok(
        statut == 302
        and f"{retour.scheme}://{retour.netloc}{retour.path}" == RETOUR
        and valeurs.get("state") == ["etat-essai"]
        and "code" in valeurs,
        "accord donné, code renvoyé à Claude",
    )

    # 4. Claude échange le code contre des jetons (avec le vérificateur PKCE).
    echange = {
        "grant_type": "authorization_code", "client_id": client_id, "code": valeurs["code"][0],
        "redirect_uri": RETOUR, "code_verifier": verificateur,
    }  # fmt: skip
    statut, _, texte = claude.requete("POST", chemin["token_endpoint"], echange, formulaire=True)
    ok(statut == 200, "jetons reçus")
    jetons = json.loads(texte)
    statut, _, _ = claude.requete("POST", chemin["token_endpoint"], echange, formulaire=True)
    ok(statut == 400, "le code ne sert qu'une fois")
    statut, _, texte = claude.requete(
        "POST",
        chemin["token_endpoint"],
        {"grant_type": "refresh_token", "refresh_token": jetons["refresh_token"]},
        formulaire=True,
    )
    ok(statut == 200, "jetons renouvelés")
    return Session(claude, personne, json.loads(texte)["access_token"], ok)


def parcours(base, identifiant, mot_de_passe, journal=print):
    """Tout le parcours ; lève Echec au premier problème. Renvoie le nombre d'outils essayés."""
    session = connecter(base, identifiant, mot_de_passe, journal)
    claude, acces, ok = session.claude, session.acces, session.ok
    rpc, appel, outil = session.rpc, session.appel, session.outil

    # 5. Le protocole MCP et les outils.
    resultat = rpc(
        "initialize",
        {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "faux-claude", "version": "1"}},
    )["result"]
    ok(resultat["serverInfo"]["name"] == "partitions", "initialize : c'est bien Partitions")
    ok("etat_bibliotheque" in resultat["instructions"], "instructions données à Claude")
    outils = {o["name"] for o in rpc("tools/list")["result"]["tools"]}
    ok(outils == OUTILS_ATTENDUS, f"{len(outils)} outils proposés")

    etat = outil("etat_bibliotheque")
    ok("compteurs" in etat and "a_faire" in etat, f"état : {etat['compteurs']}")
    essayes = 1
    oeuvres = outil("chercher_oeuvres", limite=5)["oeuvres"]
    essayes += 1
    if oeuvres:
        fiche = outil("voir_oeuvre", uuid=oeuvres[0]["uuid"])
        fait = outil("modifier_oeuvre", uuid=fiche["uuid"], champs={"titre": fiche["titre"]})
        ok("Rien n'a changé" in fait["fait"], "une écriture qui ne change rien ne touche à rien")
        essayes += 2
        if fiche["parties"]:
            resultat = appel("voir_page", uuid=fiche["parties"][0]["uuid"], page=0, largeur=400)
            ok(not resultat["isError"] and resultat["content"][-1]["type"] == "image", "voir_page renvoie une image")
            essayes += 1
    formations = outil("lister_ensembles")["formations"]
    essayes += 1
    if formations:
        outil("voir_ensemble", uuid=formations[0]["uuid"])
        essayes += 1
    for setlist in outil("lister_setlists")["setlists"][:1]:
        outil("voir_setlist", uuid=setlist["uuid"])
        essayes += 1
    a_verifier = outil("lister_imports", etat="a_verifier")["imports"]
    essayes += 1
    if a_verifier:
        outil("voir_import", uuid=a_verifier[0]["uuid"])
        resultat = appel("voir_entetes", uuid=a_verifier[0]["uuid"])
        tailles = [len(base64.b64decode(c["data"])) for c in resultat["content"] if c["type"] == "image"]
        ok(not resultat["isError"] and tailles and max(tailles) <= 60 * 1024, f"voir_entetes : {len(tailles)} image(s) ≤ 60 Ko")
        essayes += 2
    if len(a_verifier) >= 2:
        reponse = outil("valider_imports", uuids=[imp["uuid"] for imp in a_verifier[:2]])
        ok(reponse.get("a_confirmer") is True, "valider plusieurs imports demande d'abord l'accord de la personne")
        essayes += 1
    outil("manquants")
    outil("historique", limite=5)
    essayes += 2
    resultat = appel("voir_oeuvre", uuid="pas-un-uuid")
    ok(resultat["isError"], "un uuid inventé est refusé")

    # 6. Une autre page web ne peut pas appeler /mcp avec le navigateur de la personne.
    statut, _, _ = claude.requete(
        "POST",
        "/mcp",
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"Authorization": f"Bearer {acces}", "Origin": "https://pirate.example"},
    )
    ok(statut == 403, "origine étrangère refusée")
    journal("  Faux Claude : tout est bon.")
    return essayes


def ajouter_pause_sur_le_site(session, setlist_uuid, texte):
    """La personne, sur la page de la setlist, ajoute une pause (comme avec le bouton « Pause »)."""
    adresse = f"/setlists/{setlist_uuid}/"
    statut, _, page = session.personne.requete("GET", adresse)
    session.ok(statut == 200, "page de la setlist ouverte sur le site")
    statut, _, _ = session.personne.requete(
        "POST",
        adresse,
        {"csrfmiddlewaretoken": jeton_csrf(page), "action": "ajouter", "type": "pause", "texte": texte},
        formulaire=True,
        entetes={"HX-Request": "true", "X-CSRFToken": jeton_csrf(page), "Referer": f"https://{session.personne.base.netloc}{adresse}"},
    )
    session.ok(statut == 200, f"pause « {texte} » ajoutée sur le site")


def parcours_setlist_changee_entre_temps(session, setlist_uuid, oeuvre_uuid, journal=print):
    """
    CC-01 : Claude lit la setlist, la personne y ajoute une pause sur le site pendant que Claude attend
    son accord, puis Claude écrit sur sa lecture périmée : refusé, rien n'est perdu ; relue, l'écriture
    passe et garde la pause.
    """
    lue = session.outil("voir_setlist", uuid=setlist_uuid)
    session.ok(isinstance(lue.get("revision"), int), "voir_setlist donne la révision lue")
    ajouter_pause_sur_le_site(session, setlist_uuid, "Pause du site")
    message = session.erreur(
        "enregistrer_setlist", uuid=setlist_uuid, revision=lue["revision"],
        elements=lue["elements"] + [{"type": "oeuvre", "oeuvre": oeuvre_uuid}],
    )
    session.ok("voir_setlist" in message and "rien n'a été enregistré" in message, "écriture sur une lecture périmée refusée")
    relue = session.outil("voir_setlist", uuid=setlist_uuid)
    session.ok("Pause du site" in [e.get("texte") for e in relue["elements"]], "la pause ajoutée sur le site est toujours là")
    fait = session.outil(
        "enregistrer_setlist", uuid=setlist_uuid, revision=relue["revision"],
        elements=relue["elements"] + [{"type": "oeuvre", "oeuvre": oeuvre_uuid}],
    )
    elements = fait["setlist"]["elements"]
    session.ok(
        "Pause du site" in [e.get("texte") for e in elements]
        and oeuvre_uuid in [(e.get("oeuvre") or {}).get("uuid") for e in elements if e["type"] == "oeuvre"],
        "relue puis modifiée : le morceau est ajouté et la pause gardée",
    )
    return fait


def parcours_imports_d_hier(session, hier, journal=print):
    """CC-02 : « Range les partitions importées hier » quand plus de 50 imports attendent."""
    tous = session.outil("lister_imports")
    session.ok(len(tous["imports"]) < tous["total"] and "decalage=" in tous.get("remarque", ""), "liste coupée, la suite est indiquée")
    d_hier = session.outil("lister_imports", depuis=hier)
    suite = session.outil("lister_imports", decalage=len(tous["imports"]))
    session.ok(len(suite["imports"]) == tous["total"] - len(tous["imports"]), "decalage donne la suite")
    return d_hier


def parcours_nouvelle_formation(session, nom, compte):
    """
    « Crée le groupe … » : la formation, puis ce que la personne y joue ; une seconde demande n'en crée pas
    une autre ; un instrument imprécis est refusé avec les choix ; la page Formations du site montre le tout.
    """
    fait = session.outil("enregistrer_ensemble", nom=nom, type="harmonie")
    uuid = fait["formation"]["uuid"]
    encore = session.outil("enregistrer_ensemble", nom=nom.upper())
    session.ok(encore["formation"]["uuid"] == uuid and "existe déjà" in encore["fait"], "redemandée, elle n'est pas créée deux fois")
    message = session.erreur("enregistrer_pupitre", ensemble=uuid, compte=compte, instrument="saxophone")
    session.ok("Saxophone alto" in message and "Saxophone ténor" in message, "instrument imprécis : les choix sont donnés")
    pupitre = session.outil("enregistrer_pupitre", ensemble=uuid, compte=compte, instrument="sax alto", pupitre="1")["pupitre"]
    session.outil("enregistrer_pupitre", ensemble=uuid, compte=compte, instrument="Saxophone alto", uuid=pupitre["uuid"], pupitre="2")
    en_trop = session.outil("enregistrer_pupitre", ensemble=uuid, compte=compte, instrument="Clarinette")["pupitre"]
    session.outil("enregistrer_pupitre", ensemble=uuid, compte=compte, instrument="Clarinette", retirer=True)
    fiche = session.outil("voir_ensemble", uuid=uuid)
    session.ok([p["libelle"] for p in fiche["pupitres"]] == ["Saxophone alto 2"], "la fiche a le seul pupitre gardé")
    session.ok(en_trop["uuid"] not in json.dumps(fiche), "le pupitre retiré n'y est plus")
    statut, _, page = session.personne.requete("GET", "/formations/")
    session.ok(statut == 200 and html.escape(nom) in page, "page Formations : la formation y est")
    session.ok("Saxophone alto 2" in page and "Clarinette" not in page, "page Formations : son pupitre aussi")
    return fiche


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__)
        sys.exit(2)
    try:
        parcours(*sys.argv[1:4])
    except Echec as erreur:
        print(f"  {erreur}", file=sys.stderr)
        sys.exit(1)
