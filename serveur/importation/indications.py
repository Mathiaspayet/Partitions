"""
Les indications jointes à un fichier envoyé par Claude (architecture §5.2) : le titre, le compositeur,
l'instrument... qu'il a lus dans le nom du dossier ou du fichier, et la formation pour laquelle il envoie.

Import.indications garde ce qui a été donné, puis ce que l'analyse en a fait :
    {"valeurs": {champ: valeur}, "ensemble": uuid ou None,
     "completes": [champs pris dans les indications],
     "ecarts": [{"champ", "lu", "indique", "debut", "fin"}]}      ({} : aucune indication)

La règle, appliquée en un seul endroit (appliquer(), appelée à la fin de
services.completer_proposition()) :
  - la page n'a rien donné, ou sa lecture est peu sûre : l'indication complète la proposition ;
  - la page a été lue avec confiance et dit autre chose : c'est elle qui reste proposée, et les deux
    valeurs sont montrées à la vérification (écart) ;
  - dans les deux cas, l'import n'est jamais « sûr » (a_confirmer(), lu par services.est_sur()) : une
    indication ne valide rien, la personne vérifie.
"""
import uuid as uuid_module

from bibliotheque import instruments, normalisation, textes
from bibliotheque.models import Cle, Ensemble, Oeuvre, Partie, Transposition

from . import proposition as rapprochement

CHAMPS_OEUVRE = ("titre", "compositeur", "arrangeur")
CHAMPS_PARTIE = ("type", "instrument", "transposition", "cle", "pupitre")
CHAMPS = CHAMPS_OEUVRE + CHAMPS_PARTIE
LIBELLES = {
    "titre": "Titre",
    "compositeur": "Compositeur",
    "arrangeur": "Arrangeur",
    "type": "Type",
    "instrument": "Instrument",
    "transposition": "Transposition",
    "cle": "Clé",
    "pupitre": "Pupitre",
}
LONGUEUR_TEXTE = 300
LONGUEUR_PUPITRE = 20
# Au-dessus : lu sur la page avec confiance (même seuil que les étiquettes douteuses, §14). Un titre tiré
# du nom du fichier vaut 0,4 ; lu sur la page, 0,8 et plus (importation/decoupage.py).
SEUIL_LECTURE = 0.6
# Confiance d'une valeur venue d'une indication : bien sous le seuil de la validation en masse.
CONFIANCE_INDICATION = 0.6


class IndicationRefusee(ValueError):
    """Une indication qu'on ne peut pas garder ; le message dit pourquoi et quoi faire."""


# ---------------------------------------------------------------------------
# À la réception : vérifier et garder
# ---------------------------------------------------------------------------


def verifier(valeurs):
    """Les indications d'un fichier, contrôlées et nettoyées (les vides sont retirées). Lève IndicationRefusee."""
    if valeurs is None:
        return {}
    if not isinstance(valeurs, dict):
        raise IndicationRefusee(f"Les indications sont un objet JSON avec, au choix : {', '.join(CHAMPS)}.")
    valeurs = textes.sans_demi_caracteres(valeurs)
    inconnues = sorted(str(champ) for champ in valeurs if champ not in CHAMPS)
    if inconnues:
        raise IndicationRefusee(f"Indication inconnue : {', '.join(inconnues)}. Possibles : {', '.join(CHAMPS)}.")
    propres = {}
    for champ in CHAMPS:
        valeur = valeurs.get(champ)
        if valeur is None:
            continue
        if not isinstance(valeur, str):
            raise IndicationRefusee(f"L'indication « {champ} » est un texte.")
        valeur = _verifier_une(champ, " ".join(valeur.split()))
        if valeur:
            propres[champ] = valeur
    return propres


def _verifier_une(champ, valeur):
    if not valeur:
        return ""
    if champ in CHAMPS_OEUVRE:
        if len(valeur) > LONGUEUR_TEXTE:
            raise IndicationRefusee(f"L'indication « {champ} » a au plus {LONGUEUR_TEXTE} caractères : raccourcissez-la.")
        return valeur
    if champ == "instrument":
        instrument = instruments.chercher(valeur)
        if instrument is None:
            proches = instruments.proches(valeur)
            suite = (
                "choisissez parmi " + ", ".join(f"« {nom} »" for nom in proches)
                if proches
                else "lister_instruments donne la liste, enregistrer_instrument en ajoute un"
            )
            raise IndicationRefusee(f"L'instrument « {valeur} » n'est pas dans le dictionnaire : {suite}.")
        return instrument.nom
    if champ == "pupitre":
        from .etiquettes import normaliser_pupitre

        pupitre = normaliser_pupitre(valeur)
        if len(pupitre) > LONGUEUR_PUPITRE:
            raise IndicationRefusee(f"L'indication « pupitre » a au plus {LONGUEUR_PUPITRE} caractères (« 1 », « 1 & 2 », « solo »).")
        return pupitre
    permises = {"type": Partie.Type, "transposition": Transposition, "cle": Cle}[champ].values
    if valeur not in permises:
        raise IndicationRefusee(f"L'indication « {champ} » vaut « {valeur} » ; possibles : {', '.join(v for v in permises if v)}.")
    return valeur


def a_garder(valeurs, ensemble=None):
    """Le contenu de Import.indications à la réception ({} s'il n'y a rien). Lève IndicationRefusee."""
    propres = verifier(valeurs)
    if not propres and ensemble is None:
        return {}
    return {"valeurs": propres, "ensemble": str(ensemble.uuid) if ensemble is not None else None}


# ---------------------------------------------------------------------------
# À l'analyse : compléter, ou noter l'écart
# ---------------------------------------------------------------------------


def appliquer(imp, proposition, *, lue, analyse=None):
    """
    Applique les indications de l'import à la proposition complétée et la renvoie ; ce qui en a été fait est
    noté dans imp.indications (à enregistrer par l'appelant). « lue » : la proposition du découpage avant
    d'être complétée (ce que les pages ont vraiment donné) ; « analyse » : l'analyse des pages (§5.1).
    """
    donnees = imp.indications or {}
    if not donnees:
        return proposition
    valeurs = _encore_valables(donnees.get("valeurs") or {})
    bilan = _Bilan()
    gardes = [segment for segment in proposition["segments"] if not segment.get("ecarte")]
    utilisees = {segment.get("oeuvre") for segment in gardes}
    oeuvres = [oeuvre for oeuvre in proposition["oeuvres"] if oeuvre.get("cle") in utilisees]
    oeuvres_lues = {oeuvre.get("cle"): oeuvre for oeuvre in lue.get("oeuvres") or []}
    for oeuvre in oeuvres:
        _indiquer_oeuvre(oeuvre, oeuvres_lues.get(oeuvre["cle"]) or {}, valeurs, bilan, seule=len(oeuvres) == 1)
    pages = (analyse or {}).get("pages") or []
    for segment in gardes:
        _indiquer_partie(segment, pages, valeurs, bilan, seule=len(gardes) == 1)
    if bilan.completes:
        for segment in gardes:
            oeuvre = next((o for o in oeuvres if o["cle"] == segment.get("oeuvre")), None)
            segment["remplace"] = rapprochement.partie_remplacee(oeuvre["existante"], segment) if oeuvre else None
    ensemble = donnees.get("ensemble")
    if ensemble and Ensemble.objets_actifs.filter(uuid=ensemble).exists() and ensemble not in proposition["ensembles"]:
        proposition["ensembles"] = [*proposition["ensembles"], ensemble]
    imp.indications = {**donnees, "completes": bilan.completes, "ecarts": bilan.ecarts}
    return proposition


class _Bilan:
    def __init__(self):
        self.completes = []
        self.ecarts = []

    def complete(self, champ):
        if champ not in self.completes:
            self.completes.append(champ)

    def ecart(self, champ, lu, indique, segment=None):
        segment = segment or {}
        self.ecarts.append(
            {"champ": champ, "lu": lu, "indique": indique, "debut": segment.get("debut"), "fin": segment.get("fin")}
        )


def _encore_valables(valeurs):
    """Un instrument désactivé entre l'envoi et l'analyse n'est plus proposé."""
    if valeurs.get("instrument") and instruments.chercher(valeurs["instrument"]) is None:
        return {champ: valeur for champ, valeur in valeurs.items() if champ in CHAMPS_OEUVRE}
    return valeurs


def _indiquer_oeuvre(oeuvre, lue, valeurs, bilan, *, seule):
    completes = False
    for champ in CHAMPS_OEUVRE:
        indique = valeurs.get(champ)
        if not indique:
            continue
        lu = lue.get(champ) or ""
        # Le découpage ne note pas de confiance pour l'arrangeur : lu sur la page, il l'a été comme le compositeur.
        confiance = (lue.get("confiance") or {}).get(champ, 0.8 if champ == "arrangeur" else 0) or 0
        if lu and confiance > SEUIL_LECTURE:
            if not _pareils(champ, lu, indique):
                bilan.ecart(champ, lu, indique)
        elif seule and oeuvre.get(champ) != indique:
            oeuvre[champ] = indique
            oeuvre["confiance"][champ] = CONFIANCE_INDICATION
            bilan.complete(champ)
            completes = True
    if completes:
        # Le même rapprochement que le découpage, avec le titre et les noms complétés (B7).
        connues = list(Oeuvre.objets_actifs.all())
        oeuvre["candidats"] = rapprochement.candidats_oeuvre(oeuvre["titre"], oeuvre["compositeur"], connues)
        existante = rapprochement.oeuvre_existante(oeuvre["candidats"])
        if existante and not rapprochement.arrangeur_compatible(oeuvre["arrangeur"], existante, connues):
            existante = None
        oeuvre["existante"] = existante


def _indiquer_partie(segment, pages, valeurs, bilan, *, seule):
    indiquees = {champ: valeurs[champ] for champ in CHAMPS_PARTIE if valeurs.get(champ)}
    if not indiquees:
        return
    if _lu_sur_la_page(segment, pages):
        ecarts = [
            champ for champ, indique in indiquees.items()
            if segment.get(champ) and not _pareils(champ, segment[champ], indique)
        ]  # fmt: skip
        for champ in ecarts:
            bilan.ecart(champ, segment[champ], indiquees[champ], segment)
        if "type" in ecarts or "instrument" in ecarts:
            return  # l'indication parle d'une autre partie : elle ne complète pas celle-ci
        a_completer = [champ for champ in indiquees if not segment.get(champ)]
    else:
        a_completer = [champ for champ in indiquees if segment.get(champ) != indiquees[champ]]
    if not seule or not a_completer:
        return
    for champ in a_completer:
        segment[champ] = indiquees[champ]
        bilan.complete(champ)
    if "instrument" in a_completer:
        instrument = instruments.chercher(segment["instrument"])
        for champ, defaut in (("transposition", instrument.transposition_defaut), ("cle", instrument.cle_defaut)):
            if champ not in indiquees and segment.get(champ) != defaut:
                segment[champ] = defaut
                bilan.complete(champ)
    segment["confiance"] = min(float(segment.get("confiance") or 0), CONFIANCE_INDICATION)


def _lu_sur_la_page(segment, pages):
    """Vrai si une page de la partie porte, lu avec confiance, ce que la proposition a retenu (pas le nom du fichier)."""
    if segment.get("type") != "partie":
        return float(segment.get("confiance") or 0) > SEUIL_LECTURE
    for page in pages[segment["debut"] : segment["fin"] + 1]:
        etiquette = page.get("instrument") or {}
        if etiquette.get("nom") and etiquette["nom"] == segment.get("instrument"):
            if float(etiquette.get("confiance") or 0) > SEUIL_LECTURE:
                return True
    return False


def _pareils(champ, lu, indique):
    """La page et l'indication disent la même chose (casse, accents et prénom mis à part)."""
    if champ == "titre":
        return rapprochement._ressemblance(lu, indique) >= rapprochement.SCORE_EXISTANTE
    if champ in ("compositeur", "arrangeur"):
        mots_lus, mots_indiques = (set(normalisation.normaliser(texte).split()) for texte in (lu, indique))
        return mots_lus <= mots_indiques or mots_indiques <= mots_lus
    if champ == "pupitre":
        from .etiquettes import normaliser_pupitre

        return normaliser_pupitre(lu) == normaliser_pupitre(indique)
    return lu == indique


# ---------------------------------------------------------------------------
# À la vérification et à la validation
# ---------------------------------------------------------------------------


def a_confirmer(imp):
    """
    Vrai si l'import ne peut pas passer pour « sûr » : la page et l'indication se contredisent, ou ce qui
    décide du rangement (titre, partie) ne vient que de l'indication.
    """
    donnees = imp.indications or {}
    return bool(donnees.get("ecarts") or {"titre", *CHAMPS_PARTIE} & set(donnees.get("completes") or ()))


def valeur_affichee(champ, valeur):
    """« sib » -> « Si♭ », « conducteur » -> « Conducteur »... ; les textes restent tels quels."""
    choix = {"type": Partie.Type, "transposition": Transposition, "cle": Cle}.get(champ)
    return str(choix(valeur).label) if choix is not None and valeur in choix.values else valeur


def pour_affichage(imp):
    """Ce que la page de vérification et Claude montrent : {"ecarts": [...], "completes": [...]}, ou None."""
    donnees = imp.indications or {}
    if not (donnees.get("ecarts") or donnees.get("completes")):
        return None
    ecarts = []
    for ecart in donnees.get("ecarts") or []:
        champ, debut, fin = ecart["champ"], ecart.get("debut"), ecart.get("fin")
        pages = ""
        if debut is not None:
            pages = f"page {debut + 1}" if debut == fin else f"pages {debut + 1} à {fin + 1}"
        ecarts.append(
            {
                "champ": LIBELLES[champ],
                "pages": pages,
                "lu": valeur_affichee(champ, ecart["lu"]),
                "indique": valeur_affichee(champ, ecart["indique"]),
            }
        )
    valeurs = donnees.get("valeurs") or {}
    completes = [
        {"champ": LIBELLES[champ], "valeur": valeur_affichee(champ, valeurs[champ]) if champ in valeurs else ""}
        for champ in CHAMPS
        if champ in (donnees.get("completes") or [])
    ]
    return {"ecarts": ecarts, "completes": completes}


def rattacher(imp, proposition):
    """
    Un sous-dossier par morceau, un fichier par instrument : tous sont analysés avant la première
    validation, et chacun propose donc de créer la même œuvre. À la validation, une « nouvelle » œuvre de
    même titre que celle créée ENTRE-TEMPS par un autre fichier du même dossier la rejoint au lieu d'en faire
    une seconde. Seulement pour les fichiers envoyés par Claude avec un dossier ; une œuvre qui existait déjà
    quand l'import est arrivé reste le choix de la personne.
    """
    from .models import Import

    dossier = (imp.nom_origine or "").rpartition("/")[0]
    if imp.source != Import.Source.CLAUDE or not dossier or not isinstance(proposition, dict):
        return proposition
    uuids = set()
    voisins = Import.objects.filter(
        source=Import.Source.CLAUDE, etat=Import.Etat.VALIDE, nom_origine__startswith=f"{dossier}/", valide_le__gte=imp.cree_le
    )
    for creees in voisins.exclude(pk=imp.pk).values_list("oeuvres", flat=True):
        uuids.update(uuid_module.UUID(str(valeur)) for valeur in creees or [])
    recentes = list(Oeuvre.objets_actifs.filter(uuid__in=uuids)) if uuids else []
    if not recentes:
        return proposition
    oeuvres = []
    for oeuvre in proposition.get("oeuvres") or []:
        if isinstance(oeuvre, dict) and not oeuvre.get("existante"):
            memes = [recente for recente in recentes if _meme_oeuvre(oeuvre, recente)]
            if len(memes) == 1:
                oeuvre = {**oeuvre, "existante": str(memes[0].uuid)}
        oeuvres.append(oeuvre)
    return {**proposition, "oeuvres": oeuvres}


def _meme_oeuvre(proposee, oeuvre):
    if normalisation.titre_tri(proposee.get("titre") or "") != normalisation.titre_tri(oeuvre.titre):
        return False
    return all(
        not proposee.get(champ) or not getattr(oeuvre, champ) or _pareils(champ, str(proposee[champ]), getattr(oeuvre, champ))
        for champ in ("compositeur", "arrangeur")
    )
