"""
Enregistrement des setlists (architecture §5.4 et §9) : seul point d'entrée des écritures d'une
setlist pour le web, Claude et le worker. Les tablettes passent par bibliotheque.echanges, qui
utilise la même validation des éléments (valider_elements).

    enregistrer_setlist({"titre": "Concert de printemps", "ensemble": harmonie, "date": "2027-04-12",
                         "elements": [{"type": "oeuvre", "oeuvre": "<uuid>"}]}, par=compte, via="web")
    enregistrer_setlist({"uuid": "<uuid>", "lieu": "Salle B"}, par=compte, via="claude")  # modification
    # Fiche web : tous les champs du formulaire, avec les valeurs affichées au chargement de la page.
    enregistrer_setlist({"uuid": "<uuid>", **formulaire}, par=compte, via="web", base=valeurs_affichees)

Une setlist se met à la corbeille par bibliotheque.corbeille.mettre_a_la_corbeille().
"""
import copy
import datetime
import uuid

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from . import droits, historique
from .models import Ensemble, Historique, Profil, Setlist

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


class SetlistModifieeEntretemps(SetlistInvalide):
    """
    La setlist a changé depuis que celui qui écrit l'a lue (revision_attendue) : rien n'est écrit.
    « derniere » : la dernière ligne d'historique qui a changé son contenu (« creer » ou « modifier »),
    pour dire qui l'a changée, d'où et quand ; None si on ne la retrouve pas.
    """

    def __init__(self, setlist, derniere=None):
        self.setlist = setlist
        self.derniere = derniere
        super().__init__(
            f"La setlist « {setlist.titre} » a été modifiée entre-temps{self.origine()} : rien n'a été "
            "enregistré. Relisez-la, puis refaites le changement sur la version à jour."
        )

    def origine(self):
        """« (par Sacha, depuis le site web, le 22/12/2026 à 14:03) », ou « » si on ne sait pas."""
        ligne = self.derniere
        if ligne is None:
            return ""
        morceaux = []
        if ligne.utilisateur_id:
            morceaux.append(f"par {nom_du_compte(ligne.utilisateur)}")
        if ligne.appareil_id:
            morceaux.append(f"sur la tablette « {ligne.appareil.nom} »")
        else:
            morceaux.append({"web": "depuis le site web", "claude": "par Claude"}.get(ligne.via, f"({ligne.get_via_display()})"))
        morceaux.append(f"le {timezone.localtime(ligne.quand):%d/%m/%Y à %H:%M}")
        return " (" + ", ".join(morceaux) + ")"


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


def derniere_ecriture(setlist):
    """La dernière ligne d'historique qui a changé le contenu de la setlist (« creer » ou « modifier »)."""
    return (
        Historique.objects.filter(objet_uuid=setlist.uuid, action__in=("creer", "modifier"))
        .select_related("utilisateur__profil", "appareil")
        .order_by("-quand", "-id")
        .first()
    )


# Suite de la ligne d'historique d'une setlist rendue au NAS par quelqu'un d'autre que son auteur (Setlist.deposee_par).
CE_QU_OUVRE_UNE_DEPOSEE = (
    " Elle ne montre aux autres que les morceaux que {deposant} voit, jusqu'à ce que son auteur ou un administrateur la confirme."
)


def tracer_la_confirmation(setlist, *, par, via, appareil=None):
    """La setlist qu'un autre avait déposée (Setlist.deposee_par), rendue ou enregistrée à l'identique par qui en répond."""
    historique.tracer(
        "confirmer",
        setlist,
        par=par,
        via=via,
        appareil=appareil,
        resume=f"Setlist « {setlist.titre} » confirmée : elle montre de nouveau tous ses morceaux à ceux qui la voient.",
    )


def enregistrer_setlist(donnees, *, par, via, appareil=None, base=None, revision_attendue=None):
    """
    Crée (sans « uuid ») ou modifie (avec « uuid ») une setlist et la renvoie.

    donnees : les champs de §6.2 à écrire, seulement ceux qui changent pour une modification.
    « ensemble » accepte une formation ou son uuid ; « proprietaire » un compte, son Profil ou l'uuid
    du Profil (à la création, défaut : le compte « par » ; ignoré si « par » n'est pas administrateur : ses
    setlists sont les siennes, §4.7) ; « date » un jour ou « AAAA-MM-JJ » ;
    « heure » une heure ou « HH:MM ». Lève SetlistInvalide (message en français) si quelque chose ne
    va pas, Setlist.DoesNotExist si l'uuid est inconnu.

    base (modification seulement, facultatif) : les valeurs que la personne avait sous les yeux, mêmes
    formats que « donnees » (une page web : les valeurs affichées au chargement du formulaire). Un
    champ dont la valeur envoyée est celle de « base » n'a pas été touché : il n'est pas écrit, même si
    une tablette ou Claude l'a changé entre-temps (sinon la page remettrait l'ancienne valeur). Un champ
    changé par la personne ET changé entre-temps par quelqu'un d'autre est un conflit (§6.4.3) : la
    valeur de la personne, la plus récente, est écrite, et la version qu'elle remplace est gardée dans
    une nouvelle setlist « <titre> (version de <auteur>) », notée dans l'historique (« conflit »).
    La setlist renvoyée porte alors cette copie dans l'attribut « version_gardee » (None sinon).

    revision_attendue (modification seulement, facultatif) : la révision de la setlist telle que celui qui
    écrit l'a lue (Claude : celle de voir_setlist ; une page web : celle d'où elle a calculé la nouvelle
    liste). Si la setlist a changé depuis, rien n'est écrit : SetlistModifieeEntretemps. La comparaison
    se fait dans la transaction de l'écriture : rien ne peut se glisser entre les deux.

    Enregistrée par son auteur ou un administrateur, même à l'identique, une setlist déposée par un autre après une
    restauration du NAS (Setlist.deposee_par) est confirmée. Jamais par le système (via « systeme ») : ranger une
    partition reçue change la setlist sans que personne l'ait relue.
    """
    donnees = dict(donnees)
    identifiant = donnees.pop("uuid", None)
    if par is not None and not droits.est_administrateur(par):
        donnees.pop("proprietaire", None)
    copie = None
    with transaction.atomic():
        if identifiant:
            setlist = Setlist.objects.get(uuid=_uuid_texte(identifiant, "Setlist"))
            if setlist.supprime:
                raise SetlistInvalide(
                    f"La setlist « {setlist.titre} » est à la corbeille : restaurez-la avant de la modifier."
                )
            if revision_attendue is not None and setlist.revision != revision_attendue:
                raise SetlistModifieeEntretemps(setlist, derniere_ecriture(setlist))
            creation = False
        else:
            setlist = Setlist()
            creation = True
            if "proprietaire" not in donnees and par is not None and getattr(par, "is_authenticated", False):
                donnees["proprietaire"] = par
        avant = {nom: _valeur_affichable(getattr(setlist, nom)) for nom in CHAMPS} if not creation else None
        if base is not None and not creation:
            donnees, conflits = _champs_changes_par_la_personne(setlist, donnees, base, avant)
            if conflits:
                copie = _garder_la_version_remplacee(setlist, conflits, donnees, par=par, via=via, appareil=appareil)
        setlist.version_gardee = copie
        appliquer_champs(setlist, donnees)
        apres = {nom: _valeur_affichable(getattr(setlist, nom)) for nom in CHAMPS}
        change = creation or avant != apres
        confirmee = setlist.deposee_par_id is not None and via != Historique.Via.SYSTEME
        confirmee = confirmee and par is not None and droits.peut_modifier_setlist(par, setlist)
        if confirmee:
            setlist.deposee_par = None
            tracer_la_confirmation(setlist, par=par, via=via, appareil=appareil)
        if change or confirmee:
            setlist.save(contenu=change)
        if not change:
            return setlist  # rien ne change pour qui la lit : ni nouvelle date, ni « modifiée » dans l'historique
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


def _comparable(setlist, nom, valeur, *, tolerant=False):
    """
    Une valeur de champ sous la forme où on la compare (celle de l'historique) : convertie et vérifiée
    comme à l'écriture. « tolerant » : une valeur de base qu'on ne sait plus convertir (formation
    passée à la corbeille entre-temps...) est comparée telle quelle.
    """
    if nom not in CHAMPS:
        raise SetlistInvalide(f"Champ inconnu : « {nom} ».")
    brouillon = Setlist(titre=setlist.titre or "?", ensemble_id=setlist.ensemble_id)
    try:
        appliquer_champs(brouillon, {nom: valeur}, completer_cles=True)
    except SetlistInvalide:
        if tolerant:
            return _valeur_affichable(valeur)
        raise
    return _valeur_affichable(getattr(brouillon, nom))


def _champs_changes_par_la_personne(setlist, donnees, base, actuels):
    """
    Garde de « donnees » les seuls champs que la personne a changés par rapport à « base » ; renvoie
    (champs à écrire, champs en conflit : changés aussi entre-temps sur le NAS, à une autre valeur).
    """
    retenus, conflits = {}, []
    for nom, valeur in donnees.items():
        if nom not in base:
            retenus[nom] = valeur
            continue
        voulu = _comparable(setlist, nom, valeur)
        vu = _comparable(setlist, nom, base[nom], tolerant=True)
        if voulu == vu:
            continue  # pas touché par la personne : la valeur actuelle du NAS reste
        retenus[nom] = valeur
        if actuels[nom] != vu and actuels[nom] != voulu:
            conflits.append(nom)
    return retenus, conflits


def _garder_la_version_remplacee(setlist, conflits, donnees, *, par, via, appareil):
    """Conflit sur une fiche ouverte depuis un moment : la version du NAS remplacée est gardée (§6.4.3)."""
    instantane = instantane_setlist(setlist)
    source = auteur_version(setlist)
    copie = garder_version(
        instantane,
        source=source,
        origine=setlist,
        par=par,
        via=via,
        appareil=appareil,
        details={"champs": conflits},
    )
    serveur = {nom: _valeur_affichable(instantane[nom]) for nom in conflits}
    historique.tracer(
        "conflit",
        setlist,
        par=par,
        via=via,
        appareil=appareil,
        resume=(
            f"Conflit sur la setlist « {setlist.titre} » ({', '.join(conflits)}) : modifiée entre-temps depuis "
            f"« {source} » ; la nouvelle valeur a été gardée, l'ancienne est gardée dans la setlist « {copie.titre} »."
        ),
        details={
            "champs": conflits,
            "gagnant": "recu",
            "serveur": serveur,
            "recu": {nom: _valeur_affichable(donnees[nom]) for nom in conflits},
            "copie": str(copie.uuid),
        },
    )
    return copie


# ---------------------------------------------------------------------------
# Versions gardées après un conflit (§6.4.3, étape 6)
# ---------------------------------------------------------------------------

ATTRIBUTS = ("titre", "ensemble", "type", "date", "heure", "lieu", "notes", "elements", "proprietaire", "deposee_par")


def instantane_setlist(setlist):
    """Les champs d'une setlist (valeurs du modèle), pour garder une version complète."""
    return {attribut: copy.deepcopy(getattr(setlist, attribut)) for attribut in ATTRIBUTS}


def nom_source(*, appareil=None, via=None, par=None):
    """
    Le nom de qui écrit une version, pour « <titre> (version de <source>) » et les traces (§6.4.3) : le
    nom de l'appareil ; « Claude » pour un changement de Claude ; sinon (site et lecteur web) le nom
    affiché du compte suivi de « site web » (« Sacha, site web »), ou « site web » sans compte connu.
    Même règle dans le serveur simulé du noyau (ServeurSimule.nomSource).
    """
    if appareil is not None:
        return appareil.nom
    if via == Historique.Via.CLAUDE:
        return "Claude"
    nom = nom_du_compte(par)
    return f"{nom}, site web" if nom else "site web"


def nom_du_compte(compte):
    """Le nom affiché d'un compte (son Profil), ou son identifiant ; « » sans compte."""
    if compte is None:
        return ""
    profil = getattr(compte, "profil", None)
    return (getattr(profil, "nom_affiche", "") or compte.get_username() or "").strip()


def auteur_version(setlist):
    """
    Qui a écrit la version actuelle du contenu d'une setlist (nom_source de sa dernière écriture) : le
    nom de l'appareil, « Claude » ou « <compte>, site web ». Seules les écritures de contenu comptent
    (« creer », « modifier ») : ni une restauration, ni une mise à la corbeille, ni un rejet ou un
    conflit ne font de quelqu'un l'auteur d'une version.
    """
    derniere = derniere_ecriture(setlist)
    if derniere is None:
        return nom_source()
    return nom_source(appareil=derniere.appareil, via=derniere.via, par=derniere.utilisateur)


def garder_version(version, *, source, origine, par, via, nom_origine=None, appareil=None, details=None):
    """
    Recrée une version complète d'une setlist (« version » : instantane_setlist) sous un nouvel uuid :
    « <titre> (version de <source>) », même formation, même date. Trace sa création et la renvoie. « nom_origine » :
    comment la trace nomme la setlist d'origine, si la personne ne la voit pas.
    """
    suffixe = f" (version de {source})"
    titre = (version["titre"] or "Setlist")[: 200 - len(suffixe)] + suffixe
    copie = Setlist(**{**version, "titre": titre})
    copie.save()
    historique.tracer(
        "creer",
        copie,
        par=par,
        via=via,
        appareil=appareil,
        resume=f"Setlist « {copie.titre} » créée pour garder la version perdante d'un conflit sur {nom_origine or f'« {origine.titre} »'}.",
        details={"origine": str(origine.uuid), **(details or {})},
    )
    return copie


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
