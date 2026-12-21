"""
Enregistrement des setlists (architecture §5.4 et §9) : seul point d'entrée des écritures d'une
setlist pour le web, Claude et le worker. Les tablettes passent par bibliotheque.echanges, qui
utilise la même validation des éléments (valider_elements).

    enregistrer_setlist({"titre": "Concert de printemps", "ensemble": harmonie, "date": "2027-04-12",
                         "elements": [{"type": "oeuvre", "oeuvre": "<uuid>"}]}, par=compte, via="web")
    enregistrer_setlist({"uuid": "<uuid>", "lieu": "Salle B"}, par=compte, via="claude")  # modification

Une setlist se met à la corbeille par bibliotheque.corbeille.mettre_a_la_corbeille().
"""
import datetime
import uuid

from django.contrib.auth import get_user_model
from django.db import transaction

from . import historique
from .models import Ensemble, Profil, Setlist

CHAMPS = ("titre", "ensemble", "type", "date", "heure", "lieu", "notes", "elements", "proprietaire")
TYPES_ELEMENTS = ("oeuvre", "pause", "texte", "fichier")

# Clés permises dans chaque type d'élément (§5.4) : clé -> (type Python, longueur maximale).
CLES_ELEMENTS = {
    "oeuvre": {"oeuvre": ("uuid", None), "note": (str, 500), "enchainer": (bool, None)},
    "pause": {"texte": (str, 200)},
    "texte": {"texte": (str, 1000)},
    "fichier": {"import": ("uuid", None), "titre": (str, 200)},
}
# Clés obligatoires en plus de « cle » et « type ».
CLES_OBLIGATOIRES = {"oeuvre": ("oeuvre",), "pause": (), "texte": ("texte",), "fichier": ("import",)}

NOMBRE_MAX_ELEMENTS = 500
LONGUEURS = {"titre": 200, "lieu": 200, "notes": 10000}


class SetlistInvalide(ValueError):
    """Données de setlist refusées ; le message, en français, dit ce qui ne va pas."""


# ---------------------------------------------------------------------------
# Éléments (§5.4)
# ---------------------------------------------------------------------------


def _uuid_texte(valeur, quoi):
    try:
        return str(uuid.UUID(str(valeur)))
    except (TypeError, ValueError, AttributeError):
        raise SetlistInvalide(f"{quoi} : « {valeur} » n'est pas un identifiant valable.") from None


def valider_elements(elements, *, completer_cles=False):
    """
    Vérifie la liste des éléments d'une setlist (§5.4) et la renvoie sous forme canonique (uuid en
    minuscules). Lève SetlistInvalide. Avec completer_cles, un élément sans « cle » en reçoit une
    (« e1 », « e2 »... non encore prise) ; les tablettes, elles, doivent toujours l'envoyer.
    """
    if not isinstance(elements, list):
        raise SetlistInvalide("Les éléments d'une setlist forment une liste.")
    if len(elements) > NOMBRE_MAX_ELEMENTS:
        raise SetlistInvalide(f"Une setlist a au plus {NOMBRE_MAX_ELEMENTS} éléments.")
    prises = {element.get("cle") for element in elements if isinstance(element, dict)}
    numero = 0
    resultat, vues = [], set()
    for position, element in enumerate(elements, start=1):
        if not isinstance(element, dict):
            raise SetlistInvalide(f"Élément n° {position} : ce n'est pas un objet.")
        element = dict(element)
        cle = element.get("cle")
        if cle is None and completer_cles:
            numero += 1
            while f"e{numero}" in prises:
                numero += 1
            cle = f"e{numero}"
            prises.add(cle)
            element["cle"] = cle
        if not isinstance(cle, str) or not cle or len(cle) > 50:
            raise SetlistInvalide(f"Élément n° {position} : la clé « cle » manque ou n'est pas un texte court.")
        if cle in vues:
            raise SetlistInvalide(f"Élément n° {position} : la clé « {cle} » est déjà prise par un autre élément.")
        vues.add(cle)
        type_element = element.get("type")
        if type_element not in TYPES_ELEMENTS:
            raise SetlistInvalide(f"Élément n° {position} : type « {type_element} » inconnu.")
        permises = CLES_ELEMENTS[type_element]
        canonique = {"cle": cle, "type": type_element}
        for nom, valeur in element.items():
            if nom in ("cle", "type"):
                continue
            if nom not in permises:
                raise SetlistInvalide(f"Élément n° {position} : champ « {nom} » inconnu pour un élément « {type_element} ».")
            sorte, longueur = permises[nom]
            if sorte == "uuid":
                valeur = _uuid_texte(valeur, f"Élément n° {position}")
            elif sorte is bool:
                if not isinstance(valeur, bool):
                    raise SetlistInvalide(f"Élément n° {position} : « {nom} » vaut vrai ou faux.")
            elif not isinstance(valeur, str) or len(valeur) > longueur:
                raise SetlistInvalide(f"Élément n° {position} : « {nom} » est un texte d'au plus {longueur} caractères.")
            canonique[nom] = valeur
        for nom in CLES_OBLIGATOIRES[type_element]:
            if nom not in canonique:
                raise SetlistInvalide(f"Élément n° {position} : le champ « {nom} » manque.")
        resultat.append(canonique)
    return resultat


# ---------------------------------------------------------------------------
# Conversion des champs
# ---------------------------------------------------------------------------


def _ensemble(valeur, actuel_id=None):
    """
    Une formation (ou son uuid) -> Ensemble, ou None. Une formation à la corbeille est refusée, sauf si
    c'est déjà celle de la setlist (actuel_id) : on peut toujours retoucher une setlist sans en changer
    la formation.
    """
    if valeur is None or valeur == "":
        return None
    if isinstance(valeur, Ensemble):
        ensemble = Ensemble.objects.filter(pk=valeur.pk).first()  # relue : son état peut avoir changé
    else:
        ensemble = Ensemble.objects.filter(uuid=_uuid_texte(valeur, "Formation")).first()
    if ensemble is None:
        raise SetlistInvalide("Cette formation n'existe pas (ou plus).")
    if ensemble.supprime and ensemble.pk != actuel_id:
        raise SetlistInvalide(f"La formation « {ensemble.nom} » est à la corbeille : restaurez-la d'abord.")
    return ensemble


def _compte(valeur):
    """Un compte (User), son Profil ou l'uuid de son Profil (§6.2) -> User, ou None."""
    if valeur is None or valeur == "":
        return None
    if isinstance(valeur, get_user_model()):
        return valeur
    if isinstance(valeur, Profil):
        return valeur.utilisateur
    identifiant = _uuid_texte(valeur, "Propriétaire")
    profil = Profil.objects.filter(uuid=identifiant).select_related("utilisateur").first()
    if profil is None:
        raise SetlistInvalide("Ce compte n'existe pas.")
    return profil.utilisateur


def _date(valeur):
    if valeur is None or valeur == "":
        return None
    if isinstance(valeur, datetime.datetime):
        raise SetlistInvalide("La date d'une setlist est un jour (AAAA-MM-JJ), sans heure.")
    if isinstance(valeur, datetime.date):
        return valeur
    try:
        return datetime.date.fromisoformat(str(valeur))
    except ValueError:
        raise SetlistInvalide(f"Date « {valeur} » illisible : écrivez-la AAAA-MM-JJ.") from None


def _heure(valeur):
    if valeur is None or valeur == "":
        return None
    if isinstance(valeur, datetime.time):
        return valeur.replace(second=0, microsecond=0)
    texte = str(valeur)
    try:
        heures, minutes = texte.split(":")[:2]
        return datetime.time(int(heures), int(minutes))
    except ValueError:
        raise SetlistInvalide(f"Heure « {valeur} » illisible : écrivez-la HH:MM.") from None


def _texte(nom, valeur):
    if valeur is None:
        valeur = ""
    if not isinstance(valeur, str):
        raise SetlistInvalide(f"« {nom} » est un texte.")
    valeur = valeur.strip() if nom == "titre" else valeur
    if len(valeur) > LONGUEURS[nom]:
        raise SetlistInvalide(f"« {nom} » a au plus {LONGUEURS[nom]} caractères.")
    return valeur


def appliquer_champs(setlist, donnees, *, completer_cles=True):
    """Écrit dans la setlist (en mémoire) les champs fournis, convertis et vérifiés."""
    inconnus = set(donnees) - set(CHAMPS)
    if inconnus:
        raise SetlistInvalide(f"Champ inconnu : « {sorted(inconnus)[0]} ».")
    for nom, valeur in donnees.items():
        if nom in ("titre", "lieu", "notes"):
            valeur = _texte(nom, valeur)
        elif nom == "type":
            if valeur not in Setlist.Type.values:
                raise SetlistInvalide(f"Type de setlist « {valeur} » inconnu.")
        elif nom == "ensemble":
            valeur = _ensemble(valeur, actuel_id=setlist.ensemble_id)
        elif nom == "proprietaire":
            valeur = _compte(valeur)
        elif nom == "date":
            valeur = _date(valeur)
        elif nom == "heure":
            valeur = _heure(valeur)
        elif nom == "elements":
            valeur = valider_elements(valeur, completer_cles=completer_cles)
        setattr(setlist, nom, valeur)
    if not setlist.titre:
        raise SetlistInvalide("Une setlist a toujours un titre.")
    return setlist


# ---------------------------------------------------------------------------
# Enregistrement
# ---------------------------------------------------------------------------


def enregistrer_setlist(donnees, *, par, via, appareil=None):
    """
    Crée (sans « uuid ») ou modifie (avec « uuid ») une setlist et la renvoie.

    donnees : les champs de §6.2 à écrire, seulement ceux qui changent pour une modification.
    « ensemble » accepte une formation ou son uuid ; « proprietaire » un compte, son Profil ou l'uuid
    du Profil (à la création, défaut : le compte « par ») ; « date » un jour ou « AAAA-MM-JJ » ;
    « heure » une heure ou « HH:MM ». Lève SetlistInvalide (message en français) si quelque chose ne
    va pas, Setlist.DoesNotExist si l'uuid est inconnu.
    """
    donnees = dict(donnees)
    identifiant = donnees.pop("uuid", None)
    with transaction.atomic():
        if identifiant:
            setlist = Setlist.objects.get(uuid=_uuid_texte(identifiant, "Setlist"))
            if setlist.supprime:
                raise SetlistInvalide(
                    f"La setlist « {setlist.titre} » est à la corbeille : restaurez-la avant de la modifier."
                )
            creation = False
        else:
            setlist = Setlist()
            creation = True
            if "proprietaire" not in donnees and par is not None and getattr(par, "is_authenticated", False):
                donnees["proprietaire"] = par
        avant = {nom: _valeur_affichable(getattr(setlist, nom)) for nom in CHAMPS} if not creation else None
        appliquer_champs(setlist, donnees)
        apres = {nom: _valeur_affichable(getattr(setlist, nom)) for nom in CHAMPS}
        if not creation and avant == apres:
            return setlist  # rien ne change : ni nouvelle révision, ni historique
        setlist.save()
        if creation:
            resume = f"Setlist « {setlist.titre} » créée."
            details = {"apres": apres}
        else:
            changes = [nom for nom in CHAMPS if avant[nom] != apres[nom]]
            resume = f"Setlist « {setlist.titre} » modifiée ({', '.join(changes)})."
            details = {"avant": {nom: avant[nom] for nom in changes}, "apres": {nom: apres[nom] for nom in changes}}
        historique.tracer(
            "creer" if creation else "modifier",
            setlist,
            par=par,
            via=via,
            appareil=appareil,
            resume=resume,
            details=details,
        )
    return setlist


def _valeur_affichable(valeur):
    """Une valeur de champ en JSON (pour comparer et pour l'historique)."""
    if valeur is None or isinstance(valeur, (str, int, bool, list, dict)):
        return valeur
    if isinstance(valeur, datetime.time):
        return valeur.strftime("%H:%M")
    if isinstance(valeur, datetime.date):
        return valeur.isoformat()
    if isinstance(valeur, Ensemble):
        return str(valeur.uuid)
    if isinstance(valeur, get_user_model()):
        return str(valeur.profil.uuid)
    return str(valeur)


def remplacer_fichier_recu(uuid_import, uuid_oeuvre, *, par=None, via="systeme"):
    """
    Une partition reçue sur une tablette vient d'être rangée en exactement une œuvre (§5.4) : dans
    chaque setlist active, l'élément « fichier » de cet import devient un élément « oeuvre » (même
    clé). Renvoie le nombre de setlists modifiées.
    """
    uuid_import = _uuid_texte(uuid_import, "Import")
    uuid_oeuvre = _uuid_texte(uuid_oeuvre, "Œuvre")
    modifiees = 0
    for setlist in Setlist.objets_actifs.all():
        elements = setlist.elements or []
        if not any(e.get("type") == "fichier" and e.get("import") == uuid_import for e in elements):
            continue
        nouveaux = [
            {"cle": e["cle"], "type": "oeuvre", "oeuvre": uuid_oeuvre}
            if e.get("type") == "fichier" and e.get("import") == uuid_import
            else e
            for e in elements
        ]
        enregistrer_setlist({"uuid": str(setlist.uuid), "elements": nouveaux}, par=par, via=via)
        modifiees += 1
    return modifiees
