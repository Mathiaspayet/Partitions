"""
Le dictionnaire des instruments (architecture §4.2 et §9) : chercher, proposer les noms proches, créer
ou modifier.

La reconnaissance des étiquettes (importation/etiquettes.py) lit ce dictionnaire : le nom et les
synonymes d'un instrument, comparés sous leur forme normalisée (contrats/normalisation.json). Une même
forme ne désigne donc jamais deux instruments : enregistrer() refuse un doublon en nommant l'instrument
qui la porte déjà, même s'il est désactivé.

Un instrument n'est jamais effacé d'ici : on le désactive (il n'est plus proposé ni reconnu ; les
parties et les pupitres qui l'utilisent restent).
"""
from django.db import transaction
from django.db.models import Max

from . import historique, normalisation
from .models import Cle, Instrument, Transposition
from .taches import planifier_rangement

# Au-delà, la reconnaissance ignore le mot (importation.etiquettes.LONGUEUR_MAX_SYNONYME) : un test
# vérifie que les deux valeurs restent égales.
MOTS_MAX = 4
SYNONYMES_MAX = 40
ORDRE_MAX = 100_000
MOTS_DU_CONDUCTEUR = {"conducteur", "conductor", "direction", "full", "score", "partition", "partitur", "partitura"}
CHAMPS = ("nom", "famille", "groupe", "transposition_defaut", "cle_defaut", "synonymes", "ordre", "actif")
# Champs dont dépendent le libellé des parties, donc le nom de leurs fichiers (§3.1).
CHAMPS_DU_LIBELLE = {"nom", "transposition_defaut", "cle_defaut"}


class InstrumentRefuse(ValueError):
    """Un instrument qui ne peut pas être enregistré ainsi ; le message dit pourquoi et quoi faire."""


# ---------------------------------------------------------------------------
# Chercher
# ---------------------------------------------------------------------------


def formes(instrument):
    """Toutes les formes normalisées qui désignent cet instrument : son nom et ses synonymes."""
    valeurs = [instrument.nom, *(instrument.synonymes or [])]
    return {forme for forme in (normalisation.normaliser(valeur) for valeur in valeurs) if forme}


def par_forme():
    """{forme normalisée: Instrument} des instruments proposés : les noms, puis les synonymes qui n'en sont pas."""
    connus = list(_dictionnaire(False))
    trouves = {}
    for instrument in connus:
        trouves.setdefault(normalisation.normaliser(instrument.nom), instrument)
    for instrument in connus:
        for forme in formes(instrument):
            trouves.setdefault(forme, instrument)
    return trouves


def mot_d_etiquette(forme):
    """
    Vrai si cette forme normalisée n'est faite que de mots que toutes les étiquettes portent (« solo », « 1st »,
    « sib », « partie de », « clé de sol », « conducteur ») : comme nom d'instrument, elle serait lue partout.
    Des initiales (« g c », « b d ») n'en sont pas, même quand chaque lettre est aussi une note.
    """
    from importation import etiquettes

    mots = forme.split()
    if len(mots) > 1 and all(len(mot) == 1 and mot.isalpha() for mot in mots):
        return False
    courants = {
        *etiquettes.MOTS_NEUTRES, *etiquettes.MOTS_SOLO, *etiquettes.MOTS_EN, *etiquettes.LIAISONS,
        *etiquettes.PUPITRES, *etiquettes.NOTES_SURES, *etiquettes.NOTES_APRES_EN, *MOTS_DU_CONDUCTEUR, "cle", "clef",
    }  # fmt: skip
    return all(mot in courants for mot in mots) or tuple(mots) in {ecriture for ecriture, _cle in etiquettes.CLES_ECRITES}


def chercher(texte, *, avec_inactifs=False):
    """L'instrument qui porte ce nom, sinon celui dont c'est un synonyme (formes normalisées), ou None."""
    cherche = normalisation.normaliser(texte or "")
    if not cherche:
        return None
    instruments = list(_dictionnaire(avec_inactifs))
    par_nom = [i for i in instruments if normalisation.normaliser(i.nom) == cherche]
    return next(iter(par_nom or [i for i in instruments if cherche in formes(i)]), None)


def proches(texte, *, limite=6):
    """
    Les noms d'instruments qui ressemblent à ce texte : un mot commun d'au moins trois lettres
    (« saxophone » : les saxophones), sinon presque la même écriture (faute de frappe). Sert à proposer un
    choix, jamais à choisir. Liste vide si rien ne ressemble.
    """
    from rapidfuzz import fuzz

    cherche = normalisation.normaliser(texte or "")
    if not cherche:
        return []
    mots = {mot for mot in cherche.split() if len(mot) >= 3}
    notes = []
    for instrument in _dictionnaire(False):
        ecritures = formes(instrument)
        score = max(fuzz.ratio(cherche, forme) for forme in ecritures)
        mot_commun = any(mots & set(forme.split()) for forme in ecritures)
        if mot_commun or score >= 75:
            notes.append((score, instrument.nom))
    notes.sort(key=lambda note: -note[0])  # tri stable : à égalité, l'ordre du conducteur
    return [nom for _score, nom in notes[:limite]]


def _dictionnaire(avec_inactifs):
    instruments = Instrument.objets_actifs.order_by("ordre", "nom")
    return instruments if avec_inactifs else instruments.filter(actif=True)


# ---------------------------------------------------------------------------
# Créer ou modifier
# ---------------------------------------------------------------------------


def enregistrer(instrument=None, *, par, via, **valeurs):
    """
    Crée un instrument (instrument=None : nom et famille obligatoires) ou change ceux de ses champs qui
    sont donnés (CHAMPS). « synonymes » est la liste complète : elle remplace l'ancienne. Un instrument
    renommé garde toujours son ancien nom comme synonyme : les partitions déjà nommées ainsi restent
    reconnues, et les imports qui attendent leur vérification gardent leur instrument. Pour l'enlever ensuite,
    donner de nouveau la liste des synonymes, sans changer le nom.

    La révision (tablettes) et l'historique sont écrits dans la même transaction (règle d'or 5). Renvoie
    (instrument, [champs changés]) ; aucun changement : rien n'est écrit. Lève InstrumentRefuse.
    """
    inconnus = set(valeurs) - set(CHAMPS)
    if inconnus:
        raise TypeError(f"Champs d'instrument inconnus : {', '.join(sorted(inconnus))}.")
    propres = {champ: _valeur(champ, valeur) for champ, valeur in valeurs.items()}
    with transaction.atomic():
        if instrument is None:
            return _creer(propres, par=par, via=via)
        return _modifier(Instrument.objects.get(pk=instrument.pk), propres, par=par, via=via)


def _creer(valeurs, *, par, via):
    if not valeurs.get("nom"):
        raise InstrumentRefuse("Pour créer un instrument, donnez son nom.")
    instrument = Instrument(**valeurs)
    _refuser_les_doublons(instrument)  # d'abord : il existe peut-être déjà
    _refuser_les_mots_d_etiquette(instrument)
    if not valeurs.get("famille"):
        raise InstrumentRefuse(
            f"Pour créer « {valeurs['nom']} », donnez sa famille : {', '.join(Instrument.Famille.values)}."
        )
    if "ordre" not in valeurs:
        instrument.ordre = _apres_la_famille(instrument.famille)
    instrument.save()
    historique.tracer(
        "creer",
        instrument,
        par=par,
        via=via,
        resume=f"Instrument « {instrument.nom} » ajouté au dictionnaire.",
        details={"apres": {champ: getattr(instrument, champ) for champ in CHAMPS}},
    )
    return instrument, list(CHAMPS)


def _modifier(instrument, valeurs, *, par, via):
    if instrument.supprime:
        raise InstrumentRefuse(f"L'instrument « {instrument.nom} » a été supprimé : il ne se modifie plus.")
    avant = {champ: getattr(instrument, champ) for champ in CHAMPS}
    formes_avant = formes(instrument)
    if not valeurs.get("nom", instrument.nom):
        raise InstrumentRefuse("Un instrument a toujours un nom : donnez-en un, ou ne changez pas le nom.")
    if not valeurs.get("famille", instrument.famille):
        raise InstrumentRefuse(f"Un instrument a toujours une famille : {', '.join(Instrument.Famille.values)}.")
    for champ, valeur in valeurs.items():
        setattr(instrument, champ, valeur)
    ancien_nom = normalisation.normaliser(avant["nom"])
    if ancien_nom != normalisation.normaliser(instrument.nom):
        if len(ancien_nom.split()) <= MOTS_MAX and ancien_nom not in (instrument.synonymes or []):
            instrument.synonymes = [*(instrument.synonymes or []), ancien_nom]
    changes = [champ for champ in CHAMPS if getattr(instrument, champ) != avant[champ]]
    if not changes:
        return instrument, []
    _refuser_les_doublons(instrument)
    _refuser_les_mots_d_etiquette(instrument, sauf=formes_avant)
    instrument.save()
    historique.tracer(
        "modifier",
        instrument,
        par=par,
        via=via,
        resume=f"Instrument « {instrument.nom} » modifié ({', '.join(changes)}).",
        details={
            "avant": {champ: avant[champ] for champ in changes},
            "apres": {champ: getattr(instrument, champ) for champ in changes},
        },
    )
    if CHAMPS_DU_LIBELLE & set(changes) and instrument.parties.exists():
        planifier_rangement(f"instrument « {instrument.nom} » modifié")
    return instrument, changes


def _refuser_les_doublons(instrument):
    """Une forme ne désigne qu'un instrument : sinon la reconnaissance choisirait au hasard."""
    nom = normalisation.normaliser(instrument.nom)
    miennes = formes(instrument)
    for autre in Instrument.objets_actifs.exclude(pk=instrument.pk).order_by("ordre", "nom"):
        communes = sorted(miennes & formes(autre), key=lambda forme: (forme != nom, forme))
        if not communes:
            continue
        etat = "" if autre.actif else ", désactivé"
        quoi = f"« {instrument.nom} »" if communes[0] == nom else f"le synonyme « {communes[0]} »"
        raise InstrumentRefuse(
            f"L'instrument « {autre.nom} » (uuid {autre.uuid}{etat}) porte déjà {quoi} : rien n'a été enregistré. "
            + ("Utilisez cet instrument" if autre.actif else "Réactivez cet instrument")
            + (", ou choisissez un autre nom." if communes[0] == nom else ", ou retirez ce synonyme de la liste.")
        )


def _refuser_les_mots_d_etiquette(instrument, *, sauf=()):
    """« sauf » : ce que l'instrument porte déjà, pour qu'il reste modifiable."""
    genantes = sorted(forme for forme in formes(instrument) - set(sauf) if mot_d_etiquette(forme))
    if genantes:
        raise InstrumentRefuse(
            f"« {genantes[0]} » est un mot courant des étiquettes (pupitre, tonalité, solo, partie, conducteur…) : l'import "
            f"lirait « {instrument.nom} » à la place d'autres instruments. Rien n'a été enregistré : ajoutez-y un mot qui ne "
            "désigne que cet instrument, ou retirez-le."
        )


def _apres_la_famille(famille):
    """Juste après le dernier instrument de la même famille, dans l'ordre du conducteur ; sinon à la fin."""
    actifs = Instrument.objets_actifs
    dernier = actifs.filter(famille=famille).aggregate(ordre=Max("ordre"))["ordre"]
    if dernier is None:
        dernier = actifs.aggregate(ordre=Max("ordre"))["ordre"] or 0
    return dernier + 1


def _valeur(champ, valeur):
    if champ == "nom":
        nom = " ".join(str(valeur or "").split())
        if len(nom) > 100:
            raise InstrumentRefuse("Le nom d'un instrument a au plus 100 caractères : raccourcissez-le.")
        if nom and not normalisation.normaliser(nom):
            raise InstrumentRefuse(f"« {nom} » ne contient aucune lettre : écrivez le nom de l'instrument.")
        return nom
    if champ == "famille":
        return _choix("Famille", valeur, Instrument.Famille.values)
    if champ == "groupe":
        return _groupe(valeur)
    if champ == "transposition_defaut":
        return _choix("Transposition", valeur, Transposition.values)
    if champ == "cle_defaut":
        return _choix("Clé", valeur, Cle.values)
    if champ == "ordre":
        if not 0 <= int(valeur) <= ORDRE_MAX:
            raise InstrumentRefuse(f"« ordre » (place dans le conducteur) va de 0 à {ORDRE_MAX}.")
        return int(valeur)
    if champ == "synonymes":
        return _synonymes(valeur)
    return bool(valeur)


def _groupe(valeur):
    """Famille de pupitres (§4.2) : « saxophones » rejoint « Saxophones » déjà écrit, jamais un second groupe."""
    groupe = " ".join(str(valeur or "").split())
    if len(groupe) > Instrument._meta.get_field("groupe").max_length:
        raise InstrumentRefuse("Le nom d'un groupe d'instruments a au plus 50 caractères : raccourcissez-le.")
    if not groupe:
        return ""
    cherche = normalisation.normaliser(groupe)
    if not cherche:
        raise InstrumentRefuse(f"« {groupe} » ne contient aucune lettre : écrivez le nom du groupe (« Saxophones »).")
    connus = Instrument.objets_actifs.exclude(groupe="").order_by("ordre", "nom").values_list("groupe", flat=True)
    return next((connu for connu in connus if normalisation.normaliser(connu) == cherche), groupe)


def _choix(quoi, valeur, permises):
    valeur = str(valeur or "").strip()
    if valeur and valeur not in permises:
        raise InstrumentRefuse(f"{quoi} « {valeur} » inconnue. Valeurs possibles : {', '.join(v for v in permises if v)}.")
    return valeur


def _synonymes(valeurs):
    propres = []
    for valeur in valeurs or []:
        forme = normalisation.normaliser(valeur)
        if not forme:
            raise InstrumentRefuse(f"Le synonyme « {valeur} » ne contient aucune lettre : retirez-le de la liste.")
        if len(forme.split()) > MOTS_MAX:
            raise InstrumentRefuse(
                f"Le synonyme « {valeur} » a plus de {MOTS_MAX} mots : l'import ne le reconnaîtrait pas. Raccourcissez-le."
            )
        if forme not in propres:
            propres.append(forme)
    if len(propres) > SYNONYMES_MAX:
        raise InstrumentRefuse(f"Un instrument a au plus {SYNONYMES_MAX} synonymes : gardez les plus courants.")
    return propres
