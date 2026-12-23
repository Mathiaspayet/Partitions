"""
Outils MCP du dictionnaire des instruments (architecture §14) : le lire, y ajouter ou y corriger un
instrument. Les règles (doublons, synonymes, révision, historique) sont dans bibliotheque/instruments.py.

Chargé par connecteur/mcp_outils.py, qui tient la liste des outils.
"""
from bibliotheque import instruments
from bibliotheque.models import Cle, Instrument, Transposition

from .mcp_outils import BOOLEEN, ENTIER, TEXTE, UUID, VIA, ErreurOutil, _uuid, outil

# Nom du paramètre de l'outil -> champ du modèle.
PARAMETRES = {
    "nom": "nom",
    "famille": "famille",
    "groupe": "groupe",
    "transposition": "transposition_defaut",
    "cle": "cle_defaut",
    "synonymes": "synonymes",
    "ordre": "ordre",
    "actif": "actif",
}


def fiche(instrument):
    return {
        "uuid": str(instrument.uuid),
        "nom": instrument.nom,
        "famille": instrument.famille,
        "groupe": instrument.groupe,
        "transposition": instrument.transposition_defaut,
        "cle": instrument.cle_defaut,
        "synonymes": instrument.synonymes or [],
        "ordre": instrument.ordre,
        **({} if instrument.actif else {"actif": False}),
    }


@outil(
    "lister_instruments",
    "Lister les instruments",
    "Le dictionnaire des instruments, dans l'ordre du conducteur : uuid, nom, famille, groupe (« Saxophones » : les "
    "instruments dont l'appli montre les parties ensemble), transposition et clé par défaut, synonymes (formes simplifiées, sans accents, que l'import reconnaît dans un en-tête ou un nom de "
    "fichier). « texte » : seulement l'instrument de ce nom ou de ce synonyme, sinon ceux qui lui ressemblent.",
    {
        "texte": {**TEXTE, "description": "Nom ou abréviation cherchée (facultatif)."},
        "desactives": {**BOOLEEN, "description": "true : montrer aussi les instruments désactivés."},
    },
    lecture_seule=True,
)
def lister_instruments(utilisateur, texte="", desactives=False):
    if texte.strip():
        exact = instruments.chercher(texte, avec_inactifs=True)
        noms = [] if exact else instruments.proches(texte)
        trouves = [exact] if exact else [instruments.chercher(nom) for nom in noms]
        resultat = {"total": len(trouves), "instruments": [fiche(instrument) for instrument in trouves]}
        if not exact:
            resultat["remarque"] = (
                f"Aucun instrument ne s'appelle « {texte.strip()} » ; "
                + ("ceux-ci lui ressemblent." if trouves else "aucun ne lui ressemble (lister_instruments sans texte : la liste).")
            )
        return resultat
    lignes = Instrument.objets_actifs.order_by("ordre", "nom")
    if not desactives:
        lignes = lignes.filter(actif=True)
    lignes = list(lignes)
    return {"total": len(lignes), "instruments": [fiche(instrument) for instrument in lignes]}


@outil(
    "enregistrer_instrument",
    "Ajouter ou modifier un instrument",
    "Ajoute un instrument au dictionnaire (sans uuid : nom et famille obligatoires) ou en modifie un (avec son "
    "uuid : ne donner que ce qui change). L'import le reconnaît ensuite par son nom et ses synonymes, et il part "
    "sur les tablettes. Vérifier d'abord avec lister_instruments qu'il n'existe pas sous un autre nom : un nom ou "
    "un synonyme déjà pris est refusé. Ne pas deviner la transposition ni la clé : les demander à la personne si "
    "elles ne sont pas connues. Un instrument ne s'efface pas : actif=false le retire des choix.",
    {
        "uuid": {**UUID, "description": "uuid de l'instrument à modifier (absent : en créer un)."},
        "nom": {**TEXTE, "description": "Nom affiché, au singulier (« Flugabone »)."},
        "famille": {**TEXTE, "enum": Instrument.Famille.values},
        "groupe": {
            **TEXTE,
            "description": (
                "Instruments dont l'appli montre les parties ensemble, au pluriel (« Saxophones », « Clarinettes »). "
                "Reprendre un groupe de lister_instruments quand il convient ; « » : aucun, il reste seul avec son nom."
            ),
        },
        "transposition": {
            **TEXTE,
            "enum": Transposition.values,
            "description": "Transposition habituelle de ses parties (ut = en ut ; « » = sans objet, comme une percussion).",
        },
        "cle": {**TEXTE, "enum": Cle.values, "description": "Clé habituelle de ses parties."},
        "synonymes": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                f"Autres écritures à reconnaître (abréviations, autres langues), {instruments.MOTS_MAX} mots au plus "
                "chacune. Liste complète : elle remplace l'ancienne (l'ancien nom d'un instrument renommé y reste)."
            ),
        },
        "ordre": {**ENTIER, "description": "Place dans l'ordre du conducteur (absent à la création : après sa famille)."},
        "actif": {**BOOLEEN, "description": "false : ne plus le proposer ni le reconnaître."},
    },
)
def enregistrer_instrument(utilisateur, uuid=None, **donnees):
    valeurs = {PARAMETRES[nom]: valeur for nom, valeur in donnees.items()}
    existant = None
    if uuid:
        existant = Instrument.objects.filter(uuid=_uuid(uuid, "Instrument")).first()
        if existant is None:
            raise ErreurOutil("Aucun instrument n'a cet uuid (lister_instruments pour le retrouver).")
        if not valeurs:
            raise ErreurOutil("Donner au moins une valeur à changer (nom, famille, groupe, transposition, cle, synonymes, ordre, actif).")
    try:
        instrument, changes = instruments.enregistrer(existant, par=utilisateur, via=VIA, **valeurs)
    except instruments.InstrumentRefuse as erreur:
        raise ErreurOutil(str(erreur)) from None
    noms = {champ: nom for nom, champ in PARAMETRES.items()}
    if existant is None:
        fait = f"Instrument « {instrument.nom} » ajouté."
    elif changes:
        fait = f"Instrument « {instrument.nom} » modifié : {', '.join(noms[champ] for champ in changes)}."
    else:
        fait = "Rien n'a changé : l'instrument avait déjà ces valeurs."
    resultat = {"fait": fait, "instrument": fiche(instrument)}
    if existant is None and "transposition_defaut" not in valeurs:
        resultat["remarque"] = (
            "Transposition non précisée : ses parties sont considérées comme en ut. La demander à la personne si "
            "l'instrument transpose."
        )
    oubliees = _ecritures_non_reconnues(instrument) if instrument.actif else []
    if oubliees:
        resultat["non_reconnu_a_l_import"] = oubliees
        resultat["conseil"] = (
            "L'import ne retrouverait pas cet instrument sous ces écritures (trop longues, ou lues comme un autre "
            "instrument) : ajouter un synonyme plus court."
        )
    return resultat


def _ecritures_non_reconnues(instrument):
    """Son nom et ses synonymes que la lecture des étiquettes (§5.4) ne rend pas à cet instrument."""
    from importation.etiquettes import lire_etiquette

    return [
        ecriture
        for ecriture in [instrument.nom, *(instrument.synonymes or [])]
        if (lire_etiquette(ecriture) or {}).get("instrument") != instrument.nom
    ]
