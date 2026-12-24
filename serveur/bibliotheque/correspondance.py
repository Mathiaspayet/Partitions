"""
« Ma partie » (architecture §7.1 et §7.2) : quelle partie d'une œuvre ouvrir pour une personne.

Le cœur est écrit en fonctions pures sur des dictionnaires (mêmes champs que les « donnees » de la
synchro, §6.2, plus « uuid » et « supprime ») : c'est exactement ce que font le noyau Kotlin et le
lecteur web, avec les mêmes cas de test (contrats/correspondance.json, égalités comprises).
Les fonctions correspond() et ma_partie() appliquent ce cœur aux objets de la base.

Précisions (inscrites aussi dans le contrat) :
- transposition « effective » d'un pupitre : la sienne, sinon la transposition par défaut de son
  instrument, sinon « ut » (instrument non transpositeur) ;
- pupitres : « 1 & 2 », « 1+2 », « 1/2 », « 1-2 », « I-II », « 1 et 2 » valent l'ensemble {1, 2} ;
  un pupitre est « exact » s'il est égal à celui de la partie, « combiné » s'il est contenu dans
  celui de la partie (« 1 » dans « 1 & 2 »), « vide » si l'un des deux est vide ;
- pupitre de la personne sans numéro : la première partie (rang_numero), pas la première arrivée ;
- un choix de partie qui désigne une partie remplacée mène à sa dernière version ; un choix qui
  désigne une partie à la corbeille est ignoré.
"""
import re

TACET = "tacet"  # « je ne joue pas ce morceau »

TYPES_INSTRUMENT = ("partie", "tablature")
TYPES_SANS_INSTRUMENT = ("grille", "lead_sheet", "paroles")

_ROMAINS = {"i": "1", "ii": "2", "iii": "3", "iv": "4"}
_ORDINAL = re.compile(r"^(\d+)(?:st|nd|rd|th|er|re|e|eme|ème|°|o|a)?\.?$")
_SEPARATEURS = re.compile(r"\s*(?:&|\+|/|-|,|\bet\b|\band\b|\bund\b|\s)\s*")

# Rangs du critère 3 (§7.2).
EXACT, COMBINE, VIDE, AUTRE = 0, 1, 2, 3


# ---------------------------------------------------------------------------
# Règles pures (dictionnaires)
# ---------------------------------------------------------------------------


def ensemble_pupitres(texte):
    """« 1 & 2 » -> {"1", "2"} ; « I-II » -> {"1", "2"} ; « solo » -> {"solo"} ; « » -> set()."""
    texte = (texte or "").strip().lower()
    if not texte:
        return frozenset()
    elements = set()
    for morceau in _SEPARATEURS.split(texte):
        morceau = morceau.strip()
        if not morceau:
            continue
        if morceau in _ROMAINS:
            morceau = _ROMAINS[morceau]
        else:
            ordinal = _ORDINAL.match(morceau)
            if ordinal:
                morceau = str(int(ordinal.group(1)))
        elements.add(morceau)
    return frozenset(elements)


def categorie_pupitre(pupitre_partie, pupitre_personne):
    """EXACT, COMBINE, VIDE, ou AUTRE (incompatible)."""
    partie = ensemble_pupitres(pupitre_partie)
    personne = ensemble_pupitres(pupitre_personne)
    if not partie or not personne:
        return VIDE
    if partie == personne:
        return EXACT
    if personne < partie:
        return COMBINE
    return AUTRE


def transposition_effective(pupitre, instruments):
    """La transposition du pupitre, sinon celle par défaut de son instrument, sinon « ut »."""
    if pupitre.get("transposition"):
        return pupitre["transposition"]
    instrument = instruments.get(pupitre.get("instrument")) or {}
    return instrument.get("transposition_defaut") or "ut"


def est_candidate(partie):
    """Ni à la corbeille, ni remplacée, ni conducteur."""
    return not partie.get("supprime") and not partie.get("remplacee_par") and partie.get("type") != "conducteur"


def est_partie_instrument(partie):
    return partie.get("type") in TYPES_INSTRUMENT or bool(partie.get("instrument"))


def correspond_donnees(partie, pupitre, instruments):
    """§7.1 : la partie peut-elle être celle de ce pupitre ?"""
    if not est_candidate(partie) or pupitre.get("supprime"):
        return False
    transposition = transposition_effective(pupitre, instruments)
    if est_partie_instrument(partie):
        if not partie.get("instrument") or partie.get("instrument") != pupitre.get("instrument"):
            return False
        if partie.get("transposition") and partie["transposition"] != transposition:
            return False
        if categorie_pupitre(partie.get("pupitre"), pupitre.get("pupitre")) == AUTRE:
            return False
        cle_partie, cle_pupitre = partie.get("cle") or "", pupitre.get("cle") or ""
        return not cle_partie or not cle_pupitre or cle_partie == cle_pupitre
    if partie.get("type") in TYPES_SANS_INSTRUMENT:
        return not partie.get("transposition") or partie["transposition"] == transposition
    return False


def rang_numero(pupitre_partie):
    """
    Critère 6 : la partie sans pupitre (faite pour tous), puis « 1 », « 1 & 2 », « 2 », puis « solo ».
    Les textes se comparent par unités UTF-16, comme en Kotlin.
    """
    elements = ensemble_pupitres(pupitre_partie)
    numeros = [int(element) for element in elements if element.isdecimal()]
    autres = sorted(element.encode("utf-16-be") for element in elements if not element.isdecimal())
    return (0 if not elements else 1 if numeros else 2, min(numeros, default=0), len(numeros), autres)


def cle_de_classement(pupitre, partie, instruments):
    """Clé de tri des couples (pupitre, partie) : la plus petite gagne (§7.2, critères 1 à 9)."""
    transposition = transposition_effective(pupitre, instruments)
    instrument = instruments.get(pupitre.get("instrument")) or {}
    cle_partie = partie.get("cle") or ""
    rang_pupitre = categorie_pupitre(partie.get("pupitre"), pupitre.get("pupitre"))
    return (
        0 if pupitre.get("principal") else 1,
        0 if est_partie_instrument(partie) else 1,
        rang_pupitre,
        0 if partie.get("transposition") and partie["transposition"] == transposition else 1,
        0 if cle_partie and cle_partie == (pupitre.get("cle") or "") else 1,
        # Seulement si mon pupitre n'a pas de numéro ; sinon le critère 3 l'a suivi : ici, toutes à égalité.
        rang_numero(partie.get("pupitre") if rang_pupitre == VIDE else ""),
        partie.get("ordre") or 0,
        instrument.get("ordre") or 0,
        str(pupitre.get("uuid")).lower(),
        str(partie.get("uuid")).lower(),
    )


def _derniere_version(uuid_partie, parties_par_uuid):
    """Suit « remplacee_par » jusqu'à la version en cours (au plus 50 sauts)."""
    partie = parties_par_uuid.get(uuid_partie)
    for _ in range(50):
        if partie is None or not partie.get("remplacee_par"):
            return partie
        partie = parties_par_uuid.get(partie["remplacee_par"])
    return partie


def _choix(choix, utilisateur, oeuvre, ensemble):
    for element in choix:
        if (
            not element.get("supprime")
            and element.get("utilisateur") == utilisateur
            and element.get("oeuvre") == oeuvre
            and (element.get("ensemble") or None) == (ensemble or None)
        ):
            return element
    return None


def ma_partie_donnees(donnees, utilisateur, oeuvre, ensemble=None):
    """
    §7.2 sur des dictionnaires. donnees = {"instruments": [...], "parties": [...], "pupitres": [...],
    "choix": [...], "repertoires": [...]} (champs des « donnees » §6.2, plus « uuid » et « supprime »).
    Renvoie l'uuid de la partie, TACET (« tacet »), ou None si rien ne correspond.
    """
    instruments = {element["uuid"]: element for element in donnees.get("instruments", [])}
    parties = [partie for partie in donnees.get("parties", []) if partie.get("oeuvre") == oeuvre]
    parties_par_uuid = {partie["uuid"]: partie for partie in donnees.get("parties", [])}
    choix = donnees.get("choix", [])

    # 1 et 2 : choix mémorisé dans ce contexte, puis « partout ».
    contextes = [ensemble, None] if ensemble else [None]
    for contexte in contextes:
        element = _choix(choix, utilisateur, oeuvre, contexte)
        if element is None:
            continue
        if not element.get("partie"):
            return TACET
        choisie = _derniere_version(element["partie"], parties_par_uuid)
        if choisie is not None and not choisie.get("supprime"):
            return choisie["uuid"]

    # 3 : pupitres à considérer.
    pupitres = [
        pupitre
        for pupitre in donnees.get("pupitres", [])
        if pupitre.get("utilisateur") == utilisateur and not pupitre.get("supprime")
    ]
    if ensemble:
        pupitres = [pupitre for pupitre in pupitres if pupitre.get("ensemble") == ensemble]
    else:
        ensembles_oeuvre = {
            repertoire["ensemble"]
            for repertoire in donnees.get("repertoires", [])
            if repertoire.get("oeuvre") == oeuvre and not repertoire.get("supprime")
        }
        dans_repertoire = [pupitre for pupitre in pupitres if pupitre.get("ensemble") in ensembles_oeuvre]
        if dans_repertoire:
            pupitres = dans_repertoire

    couples = [
        (cle_de_classement(pupitre, partie, instruments), partie["uuid"])
        for pupitre in pupitres
        for partie in parties
        if correspond_donnees(partie, pupitre, instruments)
    ]
    if not couples:
        return None
    return min(couples)[1]


# ---------------------------------------------------------------------------
# Objets de la base
# ---------------------------------------------------------------------------


def _texte(valeur):
    return str(valeur) if valeur is not None else None


def donnees_instrument(instrument):
    return {
        "uuid": _texte(instrument.uuid),
        "nom": instrument.nom,
        "transposition_defaut": instrument.transposition_defaut,
        "cle_defaut": instrument.cle_defaut,
        "ordre": instrument.ordre,
    }


def donnees_partie(partie):
    return {
        "uuid": _texte(partie.uuid),
        "oeuvre": _texte(partie.oeuvre.uuid),
        "type": partie.type,
        "instrument": _texte(partie.instrument.uuid) if partie.instrument_id else None,
        "transposition": partie.transposition,
        "cle": partie.cle,
        "pupitre": partie.pupitre,
        "ordre": partie.ordre,
        "remplacee_par": _texte(partie.remplacee_par.uuid) if partie.remplacee_par_id else None,
        "supprime": partie.supprime,
    }


def donnees_pupitre(pupitre):
    return {
        "uuid": _texte(pupitre.uuid),
        "ensemble": _texte(pupitre.ensemble.uuid),
        "utilisateur": _texte(pupitre.utilisateur.profil.uuid),
        "instrument": _texte(pupitre.instrument.uuid),
        "transposition": pupitre.transposition,
        "cle": pupitre.cle,
        "pupitre": pupitre.pupitre,
        "principal": pupitre.principal,
        "supprime": pupitre.supprime,
    }


def correspond(partie, pupitre):
    """§7.1 pour une Partie et un Pupitre de la base."""
    instruments = {
        _texte(instrument.uuid): donnees_instrument(instrument)
        for instrument in {partie.instrument, pupitre.instrument}
        if instrument is not None
    }
    return correspond_donnees(donnees_partie(partie), donnees_pupitre(pupitre), instruments)


def ma_partie(utilisateur, oeuvre, ensemble=None):
    """
    §7.2 : la Partie à ouvrir pour ce compte, cette œuvre et ce contexte (ensemble de la setlist ou
    du répertoire parcouru, sinon None). Renvoie une Partie, TACET, ou None (rien ne correspond :
    on n'ouvre jamais une autre partie d'office).
    """
    from .models import ChoixPartie, Instrument, Partie, Pupitre, Repertoire

    parties = list(
        Partie.objects.filter(oeuvre=oeuvre).select_related("oeuvre", "instrument", "remplacee_par")
    )
    choix = list(
        ChoixPartie.objets_actifs.filter(utilisateur=utilisateur, oeuvre=oeuvre).select_related(
            "oeuvre", "ensemble", "partie"
        )
    )
    # Une partie choisie peut appartenir à une autre œuvre (rare) : on l'ajoute avec ses versions.
    connues = {partie.pk for partie in parties}
    for element in choix:
        partie = element.partie
        while partie is not None and partie.pk not in connues:
            parties.append(partie)
            connues.add(partie.pk)
            partie = partie.remplacee_par
    pupitres = list(
        Pupitre.objets_actifs.filter(utilisateur=utilisateur).select_related("ensemble", "instrument", "utilisateur__profil")
    )
    repertoires = list(Repertoire.objets_actifs.filter(oeuvre=oeuvre).select_related("ensemble"))
    ids_instruments = {partie.instrument_id for partie in parties} | {pupitre.instrument_id for pupitre in pupitres}
    instruments = Instrument.objects.filter(pk__in=[pk for pk in ids_instruments if pk])

    profil = _texte(utilisateur.profil.uuid)
    donnees = {
        "instruments": [donnees_instrument(instrument) for instrument in instruments],
        "parties": [donnees_partie(partie) for partie in parties],
        "pupitres": [donnees_pupitre(pupitre) for pupitre in pupitres],
        "choix": [
            {
                "utilisateur": profil,
                "oeuvre": _texte(oeuvre.uuid),
                "ensemble": _texte(element.ensemble.uuid) if element.ensemble_id else None,
                "partie": _texte(element.partie.uuid) if element.partie_id else None,
                "supprime": element.supprime,
            }
            for element in choix
        ],
        "repertoires": [
            {"ensemble": _texte(repertoire.ensemble.uuid), "oeuvre": _texte(oeuvre.uuid), "supprime": repertoire.supprime}
            for repertoire in repertoires
        ],
    }
    resultat = ma_partie_donnees(donnees, profil, _texte(oeuvre.uuid), _texte(ensemble.uuid) if ensemble else None)
    if resultat is None or resultat == TACET:
        return resultat
    return next(partie for partie in parties if _texte(partie.uuid) == resultat)
