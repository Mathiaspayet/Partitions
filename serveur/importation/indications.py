"""
Les indications jointes à un fichier envoyé par Claude (architecture §5.2.1) : le titre, le compositeur,
l'instrument... qu'il a lus dans le nom du dossier ou du fichier, ou sur la page, et la formation pour laquelle
il envoie.

Import.indications garde ce qui a été donné, puis ce que l'analyse en a fait :
    {"valeurs": {champ: valeur}, "ensemble": uuid ou None, "verifie": True, "une_partie": True,
     "completes": [champs pris dans les indications],
     "ecarts": [{"champ", "lu", "indique", "propose", "debut", "fin"}]}      ({} : aucune indication)
(« verifie » et « une_partie » seulement s'ils sont vrais ; « propose » : « lu » ou « indique ».)

La règle, appliquée en un seul endroit (appliquer(), appelée à la fin de
services.completer_proposition()) :
  - la page n'a rien donné, ou sa lecture est peu sûre : l'indication complète la proposition ;
  - la page a été lue avec confiance et dit autre chose : c'est elle qui reste proposée, et les deux
    valeurs sont montrées à la vérification (écart) ;
  - dans les deux cas, l'import n'est jamais « sûr » (a_confirmer(), lu par services.est_sur()) : une
    indication ne valide rien, la personne vérifie. Une indication que la page confirme ne change rien.
Trois exceptions, demandées par Claude :
  - « verifie » (il a regardé la page) : ce qu'il donne l'emporte, même sur une lecture confiante ; une valeur
    vide efface ce qui a été mal lu ; un champ absent garde la lecture ;
  - « une_partie » : tout le fichier est une seule partie, quoi qu'en ait fait le découpage automatique ;
  - « libelle » : le nom affiché de la partie, jamais écrit sur la page, donc pris tel quel.
"""
from bibliotheque import instruments, libelles, normalisation, textes
from bibliotheque.models import Cle, Ensemble, Oeuvre, Partie, Transposition

from . import proposition as rapprochement

CHAMPS_OEUVRE = ("titre", "compositeur", "arrangeur")
CHAMPS_PARTIE = ("type", "instrument", "transposition", "cle", "pupitre")
CHAMPS = CHAMPS_OEUVRE + CHAMPS_PARTIE + ("libelle",)
DRAPEAUX = ("verifie", "une_partie")
JAMAIS_VIDES = {"titre": "un morceau a toujours un titre", "type": "une partie a toujours un type"}
TYPES_SANS_INSTRUMENT = {Partie.Type.CONDUCTEUR.value, Partie.Type.PAROLES.value}
PROPRES_A_UNE_PARTIE = {"instrument", "pupitre"}
LIBELLES = {
    "titre": "Titre",
    "compositeur": "Compositeur",
    "arrangeur": "Arrangeur",
    "type": "Type",
    "instrument": "Instrument",
    "transposition": "Transposition",
    "cle": "Clé",
    "pupitre": "Pupitre",
    "libelle": "Libellé",
    "decoupage": "Découpage",
}
LONGUEUR_TEXTE = 300
LONGUEUR_LIBELLE = 200  # comme services.verifier_proposition()
LONGUEUR_PUPITRE = 20
# Au-dessus : lu sur la page avec confiance (même seuil que les étiquettes douteuses, §14). Un titre tiré
# du nom du fichier vaut 0,4 ; lu sur la page, 0,8 et plus (importation/decoupage.py).
SEUIL_LECTURE = 0.6
# Confiance d'une valeur venue d'une indication : bien sous le seuil de la validation en masse.
CONFIANCE_INDICATION = 0.6
SEGMENTS_CITES = 8  # dans l'écart de découpage : au-delà, le nombre suffit


class IndicationRefusee(ValueError):
    """Une indication qu'on ne peut pas garder ; le message dit pourquoi et quoi faire."""


# ---------------------------------------------------------------------------
# À la réception : vérifier et garder
# ---------------------------------------------------------------------------


def verifier(valeurs):
    """
    Les indications d'un fichier, contrôlées et nettoyées. Une valeur vide est retirée, sauf avec « verifie » :
    elle veut alors dire « rien ». Lève IndicationRefusee.
    """
    if valeurs is None:
        return {}
    if not isinstance(valeurs, dict):
        raise IndicationRefusee(f"Les indications sont un objet JSON avec, au choix : {', '.join(CHAMPS)}.")
    valeurs = textes.sans_demi_caracteres(valeurs)
    inconnues = sorted(str(champ) for champ in valeurs if champ not in CHAMPS + DRAPEAUX)
    if inconnues:
        raise IndicationRefusee(f"Indication inconnue : {', '.join(inconnues)}. Possibles : {', '.join(CHAMPS + DRAPEAUX)}.")
    drapeaux = {}
    for champ in DRAPEAUX:
        if not isinstance(valeurs.get(champ) or False, bool):
            raise IndicationRefusee(f"L'indication « {champ} » vaut true ou false, sans guillemets.")
        if valeurs.get(champ):
            drapeaux[champ] = True
    propres = {}
    for champ in CHAMPS:
        valeur = valeurs.get(champ)
        if valeur is None:
            continue
        if not isinstance(valeur, str):
            raise IndicationRefusee(f"L'indication « {champ} » est un texte.")
        valeur = _verifier_une(champ, " ".join(valeur.split()))
        if not valeur and "verifie" in drapeaux and champ in JAMAIS_VIDES:
            raise IndicationRefusee(f"« {champ} » est vide, mais {JAMAIS_VIDES[champ]} : donnez-le, ou retirez « {champ} ».")
        if valeur or "verifie" in drapeaux:
            propres[champ] = valeur
    return {**propres, **drapeaux}


def _verifier_une(champ, valeur):
    if not valeur:
        return ""
    if champ in CHAMPS_OEUVRE or champ == "libelle":
        longueur = LONGUEUR_LIBELLE if champ == "libelle" else LONGUEUR_TEXTE
        if len(valeur) > longueur:
            raise IndicationRefusee(f"L'indication « {champ} » a au plus {longueur} caractères : raccourcissez-la.")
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
    drapeaux = {champ: True for champ in DRAPEAUX if propres.pop(champ, False)}
    if not propres:
        drapeaux.pop("verifie", None)  # « j'ai vérifié », sans dire quoi
    if not propres and not drapeaux and ensemble is None:
        return {}
    return {"valeurs": propres, "ensemble": str(ensemble.uuid) if ensemble is not None else None, **drapeaux}


# ---------------------------------------------------------------------------
# À l'analyse : compléter, remplacer ce qui a été vérifié, ou noter l'écart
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
    verifie = bool(donnees.get("verifie"))
    pages = (analyse or {}).get("pages") or []
    bilan = _Bilan()
    reunie = bool(donnees.get("une_partie")) and _reunir(imp, proposition, len(pages) or imp.nb_pages or 1, bilan)
    gardes = [segment for segment in proposition["segments"] if not segment.get("ecarte")]
    utilisees = {segment.get("oeuvre") for segment in gardes}
    oeuvres = [oeuvre for oeuvre in proposition["oeuvres"] if oeuvre.get("cle") in utilisees]
    oeuvres_lues = {oeuvre.get("cle"): oeuvre for oeuvre in lue.get("oeuvres") or []}
    for oeuvre in oeuvres:
        lue_ici = oeuvres_lues.get(oeuvre["cle"]) or {}
        _indiquer_oeuvre(oeuvre, lue_ici, valeurs, bilan, seule=len(oeuvres) == 1, verifie=verifie)
    for segment in gardes:
        _indiquer_partie(segment, pages, valeurs, bilan, seule=len(gardes) == 1, verifie=verifie)
        if reunie:
            _a_verifier(segment)
    _indiquer_libelle(gardes, valeurs, bilan)
    if bilan.changee:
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

    @property
    def changee(self):
        """Vrai si la proposition n'est plus celle de la lecture."""
        return bool(self.completes) or any(ecart["propose"] == "indique" for ecart in self.ecarts)

    def complete(self, champ):
        if champ not in self.completes:
            self.completes.append(champ)

    def ecart(self, champ, lu, indique, segment=None, *, propose="lu"):
        segment = segment or {}
        self.ecarts.append(
            {
                "champ": champ, "lu": lu, "indique": indique, "propose": propose,
                "debut": segment.get("debut"), "fin": segment.get("fin"),
            }
        )  # fmt: skip


def _a_verifier(segment):
    """Une partie touchée par une indication ne passe plus pour sûre."""
    segment["confiance"] = min(float(segment.get("confiance") or 0), CONFIANCE_INDICATION)


# -- « une_partie » ----------------------------------------------------------------------------


def _reunir(imp, proposition, nb_pages, bilan):
    """
    Remplace le découpage par une seule partie de toutes les pages, dans une seule œuvre : celle du début du
    fichier. Renvoie faux s'il était déjà ainsi. Les pages elles-mêmes (rotation, rognage...) sont dans l'analyse.
    """
    segments, oeuvres = proposition["segments"], proposition["oeuvres"]
    if len(segments) == 1 and (segments[0]["debut"], segments[0]["fin"]) == (0, nb_pages - 1) and not segments[0].get("ecarte"):
        return False
    toutes = {"debut": 0, "fin": nb_pages - 1}
    bilan.ecart(
        "decoupage", _decoupage_en_clair(segments, nb_pages), f"une seule partie : {_pages(**toutes)}", propose="indique"
    )
    gardes = [segment for segment in segments if not segment.get("ecarte")] or segments
    if gardes:
        base, cle = _segment_principal(gardes), gardes[0].get("oeuvre")
    else:  # pages lues comme vides
        from . import services

        minimale = services.proposition_minimale(imp)
        oeuvres = oeuvres or minimale["oeuvres"]
        base, cle = minimale["segments"][0], oeuvres[0]["cle"]
    proposition["oeuvres"] = [oeuvre for oeuvre in oeuvres if oeuvre["cle"] == cle]
    proposition["segments"] = [{**base, **toutes, "oeuvre": cle, "copie_de": None, "ecarte": False, "remplace": None}]
    return True


def _segment_principal(segments):
    """
    Le morceau qui dit ce qu'est le fichier entier : le type le plus répandu (en pages ; à égalité, le premier),
    puis le premier de ce type où un instrument a été lu.
    """
    pages_par_type = {}
    for segment in segments:
        pages_par_type[segment["type"]] = pages_par_type.get(segment["type"], 0) + segment["fin"] - segment["debut"] + 1
    principal = max(pages_par_type, key=pages_par_type.get)
    du_type = [segment for segment in segments if segment["type"] == principal]
    return next((segment for segment in du_type if segment.get("instrument")), du_type[0])


def _decoupage_en_clair(segments, nb_pages):
    """« 2 parties : page 1, pages 3 à 4 (écartée) ; page 2 laissée de côté »."""
    couvertes = {page for segment in segments for page in range(segment["debut"], segment["fin"] + 1)}
    ignorees = [page for page in range(nb_pages) if page not in couvertes]
    suites = []
    for page in ignorees:
        if suites and suites[-1][1] == page - 1:
            suites[-1][1] = page
        else:
            suites.append([page, page])
    ecartees = f"{', '.join(_pages(*suite) for suite in suites)} laissée{'s' if len(ignorees) > 1 else ''} de côté" if suites else ""
    if not segments:
        return f"aucune partie : {ecartees}"
    nb_oeuvres = len({segment.get("oeuvre") for segment in segments if not segment.get("ecarte")})
    cites = [
        _pages(segment["debut"], segment["fin"]) + (" (écartée)" if segment.get("ecarte") else "") for segment in segments[:SEGMENTS_CITES]
    ]
    return "".join(
        [
            f"{len(segments)} partie{'s' if len(segments) > 1 else ''}",
            f" dans {nb_oeuvres} œuvres" if nb_oeuvres > 1 else "",
            f" : {', '.join(cites)}",
            "…" if len(segments) > SEGMENTS_CITES else "",
            f" ; {ecartees}" if ecartees else "",
        ]
    )


def _pages(debut, fin):
    return f"page {debut + 1}" if debut == fin else f"pages {debut + 1} à {fin + 1}"


# -- Les valeurs -------------------------------------------------------------------------------


def _encore_valables(valeurs):
    """Entre l'envoi et l'analyse, l'instrument a pu être renommé (son nom actuel), ou désactivé (plus proposé)."""
    if not valeurs.get("instrument"):
        return valeurs
    instrument = instruments.chercher(valeurs["instrument"])
    if instrument is None:
        return {champ: valeur for champ, valeur in valeurs.items() if champ not in CHAMPS_PARTIE}
    return {**valeurs, "instrument": instrument.nom}


def _indiquer_oeuvre(oeuvre, lue, valeurs, bilan, *, seule, verifie):
    changee = False
    for champ in CHAMPS_OEUVRE:
        if champ not in valeurs:
            continue
        indique = valeurs[champ]
        lu = lue.get(champ) or ""
        # Le découpage ne note pas de confiance pour l'arrangeur : lu sur la page, il l'a été comme le compositeur.
        confiance = (lue.get("confiance") or {}).get(champ, 0.8 if champ == "arrangeur" else 0) or 0
        if verifie and seule:
            if (oeuvre.get(champ) or "") == indique:
                continue
            if lu and (not indique or confiance > SEUIL_LECTURE) and normalisation.normaliser(lu) != normalisation.normaliser(indique):
                bilan.ecart(champ, lu, indique, propose="indique")
            else:
                bilan.complete(champ)
            oeuvre[champ] = indique
            oeuvre["confiance"][champ] = CONFIANCE_INDICATION
            changee = True
        elif lu and confiance > SEUIL_LECTURE:
            if not pareils(champ, lu, indique):
                bilan.ecart(champ, lu, indique)
            elif seule and lu.isupper() and normalisation.normaliser(lu) == normalisation.normaliser(indique):
                oeuvre[champ] = indique  # mêmes lettres : des capitales d'imprimerie ne disent ni la casse ni les accents
        elif seule and oeuvre.get(champ) != indique:
            oeuvre[champ] = indique
            oeuvre["confiance"][champ] = CONFIANCE_INDICATION
            bilan.complete(champ)
            changee = True
    if changee:
        # Le même rapprochement que le découpage, avec le titre et les noms complétés (B7).
        connues = list(Oeuvre.objets_actifs.all())
        oeuvre["candidats"] = rapprochement.candidats_oeuvre(oeuvre["titre"], oeuvre["compositeur"], connues)
        existante = rapprochement.oeuvre_existante(oeuvre["candidats"])
        if existante and not rapprochement.arrangeur_compatible(oeuvre["arrangeur"], existante, connues):
            existante = None
        oeuvre["existante"] = existante


def _indiquer_partie(segment, pages, valeurs, bilan, *, seule, verifie):
    indiquees = {champ: valeurs[champ] for champ in CHAMPS_PARTIE if champ in valeurs}
    if not indiquees:
        return
    une_partie = any(indiquees.get(champ) for champ in PROPRES_A_UNE_PARTIE)
    if segment.get("type") in TYPES_SANS_INSTRUMENT and "type" not in indiquees and une_partie:
        indiquees = {"type": "partie", **indiquees}  # « Saxophone alto 1 » veut dire : une partie, pas un conducteur
    if verifie and seule:
        _prendre_ce_qui_est_verifie(segment, indiquees, _lu_sur_la_page(segment, pages), bilan)
        return
    if _lu_sur_la_page(segment, pages):
        ecarts = [
            champ for champ, indique in indiquees.items()
            if segment.get(champ) and not pareils(champ, segment[champ], indique)
        ]  # fmt: skip
        if "type" in ecarts:  # deux documents différents : montrer tout ce que l'indication en disait
            ecarts += [champ for champ in indiquees if champ in PROPRES_A_UNE_PARTIE and indiquees[champ] and not segment.get(champ)]
        for champ in ecarts:
            bilan.ecart(champ, segment.get(champ) or "", indiquees[champ], segment)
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
    if "type" in a_completer and segment["type"] in TYPES_SANS_INSTRUMENT:
        # L'instrument mal lu était celui d'une partie : un conducteur n'en a pas.
        for champ in ("instrument", "transposition", "cle", "pupitre"):
            if champ not in indiquees:
                segment[champ] = None if champ == "instrument" else ""
    if "instrument" in a_completer:
        instrument = instruments.chercher(segment["instrument"])
        for champ, defaut in (("transposition", instrument.transposition_defaut), ("cle", instrument.cle_defaut)):
            if champ not in indiquees and segment.get(champ) != defaut:
                segment[champ] = defaut
                bilan.complete(champ)
    _a_verifier(segment)


def _prendre_ce_qui_est_verifie(segment, indiquees, lue_avec_confiance, bilan):
    """« verifie » : chaque champ donné remplace la lecture ; ce qui en dépend et n'a pas été donné suit."""
    avant = {champ: segment.get(champ) or "" for champ in CHAMPS_PARTIE}
    voulues = {**avant, **indiquees}
    if voulues["type"] != avant["type"] and voulues["type"] in TYPES_SANS_INSTRUMENT:
        # L'instrument lu était celui d'une partie : un conducteur n'en a pas.
        voulues = {"type": voulues["type"], **{champ: indiquees.get(champ, "") for champ in CHAMPS_PARTIE if champ != "type"}}
    elif (voulues["type"], voulues["instrument"]) != (avant["type"], avant["instrument"]):
        # La tonalité et la clé d'office de l'instrument mal lu ne sont plus les bonnes ; celles que la page dit
        # elle-même (« Trompette en Ut ») restent.
        ancien, nouveau = (instruments.chercher(nom) if nom else None for nom in (avant["instrument"], voulues["instrument"]))
        for champ in ("transposition", "cle"):
            d_office = getattr(ancien, f"{champ}_defaut") if ancien else ""
            if champ not in indiquees and avant[champ] in ("", d_office):
                voulues[champ] = getattr(nouveau, f"{champ}_defaut") if nouveau else ""
    changes = [champ for champ in CHAMPS_PARTIE if voulues[champ] != avant[champ]]
    for champ in changes:
        lu, voulue = avant[champ], voulues[champ]
        if lu and (lue_avec_confiance or not voulue) and (champ in indiquees or champ in PROPRES_A_UNE_PARTIE):
            bilan.ecart(champ, lu, voulue, segment, propose="indique")
        elif voulue:
            bilan.complete(champ)
        segment[champ] = voulue or (None if champ == "instrument" else "")
    if changes:
        _a_verifier(segment)


def _indiquer_libelle(segments, valeurs, bilan):
    libelle = valeurs.get("libelle")
    if not libelle or not segments:
        return
    if len(segments) > 1:
        bilan.ecart("libelle", "", libelle)  # à aucune des parties : la personne choisit
        return
    [segment] = segments
    instrument = instruments.chercher(segment["instrument"]) if segment.get("instrument") else None
    automatique = libelles.libelle_auto(
        segment, {"nom": instrument.nom, "cle_defaut": instrument.cle_defaut} if instrument is not None else None
    )
    if normalisation.normaliser(libelle) == normalisation.normaliser(automatique):
        return  # l'appli l'écrit déjà ; gardé, il resterait faux une fois l'instrument corrigé
    segment["libelle"] = libelle
    bilan.complete("libelle")
    _a_verifier(segment)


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


def pareils(champ, lu, indique):
    """La page et l'indication disent la même chose (casse, accents et prénom mis à part)."""
    if not lu or not indique:
        return not lu and not indique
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
# À la vérification
# ---------------------------------------------------------------------------


def a_confirmer(imp):
    """
    Vrai si l'import ne peut pas passer pour « sûr » : la page et l'indication se contredisent, ou une valeur,
    même le compositeur seul (il décide du dossier et du rapprochement), ne vient que de l'indication.
    """
    donnees = imp.indications or {}
    return bool(donnees.get("ecarts") or donnees.get("completes"))


def valeur_affichee(champ, valeur):
    """« sib » -> « Si♭ », « conducteur » -> « Conducteur »... ; les textes, et le vide, restent tels quels."""
    if not valeur:
        return ""
    choix = {"type": Partie.Type, "transposition": Transposition, "cle": Cle}.get(champ)
    return str(choix(valeur).label) if choix is not None and valeur in choix.values else valeur


def pour_affichage(imp):
    """
    Ce que la page de vérification et Claude montrent, ou None : {"verifie", "propose", "ecarts": [...],
    "completes": [...]}. « propose » d'un écart : la valeur mise dans la proposition par l'analyse, « lu » ou
    « indique » ; celui du tout : le même s'il vaut pour chaque écart, sinon « selon_le_champ ».
    """
    donnees = imp.indications or {}
    if not (donnees.get("ecarts") or donnees.get("completes")):
        return None
    ecarts = []
    for ecart in donnees.get("ecarts") or []:
        champ, debut, fin = ecart["champ"], ecart.get("debut"), ecart.get("fin")
        ecarts.append(
            {
                "champ": LIBELLES[champ],
                "pages": _pages(debut, fin) if debut is not None else "",
                "lu": valeur_affichee(champ, ecart["lu"]),
                "indique": valeur_affichee(champ, ecart["indique"]),
                "propose": ecart.get("propose", "lu"),
            }
        )
    valeurs = donnees.get("valeurs") or {}
    completes = [
        {"champ": LIBELLES[champ], "valeur": valeur_affichee(champ, valeurs[champ]) if champ in valeurs else ""}
        for champ in CHAMPS
        if champ in (donnees.get("completes") or [])
    ]
    proposes = {ecart["propose"] for ecart in ecarts}
    return {
        "verifie": bool(donnees.get("verifie")),
        "propose": proposes.pop() if len(proposes) == 1 else "selon_le_champ" if proposes else None,
        "ecarts": ecarts,
        "completes": completes,
    }
