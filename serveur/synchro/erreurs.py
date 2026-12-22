"""
Réponses d'erreur de l'API des tablettes (architecture §6.1 et §15).

Corps d'une erreur : {"erreur": "<code>", "message": "<phrase>", "detail": "<n° court>"}.
Le code vient de la liste fermée contrats/erreurs.json (le message aussi : « ce qui s'est passé »).
Le numéro court (« detail ») est écrit dans le journal du conteneur avec la cause : c'est lui que la
personne peut citer (« détail n° 4F2A »).

Une requête mal formée (corps illisible, champ manquant, défi mal formé, type de fichier refusé…)
n'a pas de code dans la liste fermée : elle reçoit {"message", "detail"} sans « erreur », comme les
réponses JSON de l'import (§8.2). L'appli n'a rien à décider sur ces cas : c'est un défaut de l'appli
ou de la requête, que le journal permet de retrouver.
"""
import json
import logging
import secrets

from django.conf import settings
from django.http import JsonResponse

journal = logging.getLogger("partitions.api")

# Message de secours si contrats/erreurs.json est illisible (ne devrait jamais arriver dans l'image).
MESSAGE_PAR_DEFAUT = "La demande n'a pas abouti."


def numero_detail():
    """Numéro court affiché à la personne et écrit dans le journal (« 4F2A »)."""
    return secrets.token_hex(2).upper()


def _contrat():
    """{code: {"statut_http", "message", "action"}} lu une fois dans contrats/erreurs.json."""
    if not hasattr(_contrat, "valeur"):
        try:
            with open(settings.PARTITIONS_CONTRATS / "erreurs.json", encoding="utf-8") as flux:
                contenu = json.load(flux)
            _contrat.valeur = {erreur["code"]: erreur for erreur in contenu["reponses"]}
        except (OSError, ValueError, KeyError):  # pragma: no cover - contrat absent de l'image
            journal.exception("contrats/erreurs.json est illisible")
            _contrat.valeur = {}
    return _contrat.valeur


def erreurs_contrat():
    """
    Toute la liste fermée, réponses ET refus par changement (§6.4) : {code: {"statut_http"?,
    "message", "action"}}. Le lecteur web s'en sert pour afficher les messages (jamais un code brut).
    """
    if not hasattr(erreurs_contrat, "valeur"):
        try:
            with open(settings.PARTITIONS_CONTRATS / "erreurs.json", encoding="utf-8") as flux:
                contenu = json.load(flux)
            erreurs_contrat.valeur = {
                erreur["code"]: erreur for erreur in contenu["reponses"] + contenu.get("par_changement", [])
            }
        except (OSError, ValueError, KeyError):  # pragma: no cover - contrat absent de l'image
            journal.exception("contrats/erreurs.json est illisible")
            erreurs_contrat.valeur = {}
    return erreurs_contrat.valeur


def codes_connus():
    """Les codes de réponse de la liste fermée."""
    return set(_contrat())


def statut_du_code(code):
    """Statut HTTP d'un code de la liste fermée (KeyError si le code n'y est pas)."""
    return _contrat()[code]["statut_http"]


def message_du_code(code):
    return _contrat().get(code, {}).get("message", MESSAGE_PAR_DEFAUT)


def reponse_json(donnees, statut=200, entetes=None):
    """Réponse JSON de l'API : UTF-8 lisible et jamais mise en cache (§6.1)."""
    reponse = JsonResponse(donnees, status=statut, json_dumps_params={"ensure_ascii": False})
    reponse["Cache-Control"] = "no-store"
    for nom, valeur in (entetes or {}).items():
        reponse[nom] = valeur
    return reponse


def reponse_erreur(code, *, cause="", entetes=None, niveau=logging.INFO):
    """
    Erreur de la liste fermée : {"erreur", "message", "detail"} avec le statut du contrat.
    « cause » (technique, jamais un secret) part au journal avec le numéro court.
    """
    if code not in _contrat():
        raise ValueError(f"Code d'erreur hors de contrats/erreurs.json : « {code} ».")
    detail = numero_detail()
    journal.log(niveau, "API %s (détail n° %s)%s", code, detail, f" : {cause}" if cause else "")
    return reponse_json(
        {"erreur": code, "message": message_du_code(code), "detail": detail},
        statut=statut_du_code(code),
        entetes=entetes,
    )


def reponse_sans_code(message, statut, *, cause="", entetes=None, niveau=logging.INFO, exc_info=False):
    """Refus sans code de la liste fermée (requête mal formée…) : {"message", "detail"}."""
    detail = numero_detail()
    journal.log(niveau, "API %s (détail n° %s) : %s", statut, detail, cause or message, exc_info=exc_info)
    return reponse_json({"message": message, "detail": detail}, statut=statut, entetes=entetes)
