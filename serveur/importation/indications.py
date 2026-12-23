"""
Les indications jointes à un fichier envoyé par Claude (architecture §5.2.1) : le titre, le compositeur,
l'instrument... qu'il a lus dans le nom du dossier ou du fichier, ou sur la page, et la formation pour laquelle
il envoie.

Import.indications garde ce qui a été donné, puis ce que l'analyse en a fait :
    {"valeurs": {champ: valeur}, "ensemble": uuid ou None, "verifie": True, "une_partie": True,
     "completes": [champs pris dans les indications],
     "ecarts": [{"champ", "lu", "indique", "debut", "fin"}]}      ({} : aucune indication)
(« verifie » et « une_partie » seulement s'ils sont vrais ; un écart d'œuvre a aussi « oeuvre », sa clé, et
celui du découpage « coupes », les pages des parties trouvées par l'appli.)
Laquelle des deux valeurs est proposée n'est pas gardé : la proposition se corrige après l'analyse, donc
pour_affichage() le lit dans la proposition actuelle.

La règle, appliquée en un seul endroit (appliquer(), appelée à la fin de
services.completer_proposition()) :
  - la page n'a rien donné, ou sa lecture est peu sûre : l'indication complète la proposition ;
  - la page a été lue avec confiance et dit autre chose : c'est elle qui reste proposée, et les deux
    valeurs sont montrées à la vérification (écart) ;
  - dans les deux cas, l'import n'est jamais « sûr » (a_confirmer(), lu par services.est_sur()) : une
    indication ne valide rien, la personne vérifie. Une indication que la page confirme ne change rien.
Trois exceptions, demandées par Claude :
  - « verifie » (il a regardé la page) : ce qu'il donne l'emporte, même sur une lecture confiante ; une valeur
    vide efface ce qui a été mal lu ; un champ absent garde la lecture. Ce qui ne peut pas être proposé (plusieurs
    parties, instrument désactivé depuis) est noté, même quand rien n'a été lu : jamais perdu sans rien dire ;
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
MORCEAUX_CITES = 8  # dans l'écart de découpage : au-delà, le nombre suffit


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
    verifie = bool(donnees.get("verifie"))
    valeurs, instrument_connu = _encore_valables(donnees.get("valeurs") or {}, verifie)
    pages = (analyse or {}).get("pages") or []
    bilan = _Bilan()
    oeuvres_lues = {oeuvre.get("cle"): oeuvre for oeuvre in lue.get("oeuvres") or []}
    # Rien trouvé à ranger (pages lues comme vides), mais Claude y a vu quelque chose : c'est une partie.
    vue = verifie and any(valeurs.values()) and not _gardes(proposition)
    reunie = bool(vue or donnees.get("une_partie")) and _reunir(imp, proposition, pages, oeuvres_lues, bilan)
    gardes = _gardes(proposition)
    oeuvres = _oeuvres_utilisees(proposition)
    for oeuvre in oeuvres:
        ou = None if len(oeuvres) == 1 else _etendue([segment for segment in gardes if segment.get("oeuvre") == oeuvre["cle"]])
        _indiquer_oeuvre(oeuvre, oeuvres_lues.get(oeuvre["cle"]) or {}, valeurs, bilan, ou=ou, verifie=verifie)
    for segment in gardes:
        _indiquer_partie(segment, pages, valeurs, bilan, seule=len(gardes) == 1 and instrument_connu, verifie=verifie)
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


def _gardes(proposition):
    """Les parties à ranger."""
    return [segment for segment in proposition.get("segments") or [] if not segment.get("ecarte")]


def _oeuvres_utilisees(proposition):
    """Les œuvres de ces parties."""
    utilisees = {segment.get("oeuvre") for segment in _gardes(proposition)}
    return [oeuvre for oeuvre in proposition.get("oeuvres") or [] if oeuvre.get("cle") in utilisees]


def _etendue(segments):
    return {"debut": min(segment["debut"] for segment in segments), "fin": max(segment["fin"] for segment in segments)}


class _Bilan:
    def __init__(self):
        self.completes = []
        self.ecarts = []
        self.changee = False  # vrai si la proposition n'est plus celle de la lecture

    def complete(self, champ):
        self.changee = True
        if champ not in self.completes:
            self.completes.append(champ)

    def ecart(self, champ, lu, indique, ou=None, *, pris=False, **plus):
        """« ou » : les pages concernées ({"debut", "fin"}, ou un segment) ; « pris » : la valeur indiquée est proposée."""
        self.changee = self.changee or pris
        ou = ou or {}
        self.ecarts.append({"champ": champ, "lu": lu, "indique": indique, "debut": ou.get("debut"), "fin": ou.get("fin"), **plus})


def _a_verifier(segment):
    """Une partie touchée par une indication ne passe plus pour sûre."""
    segment["confiance"] = min(float(segment.get("confiance") or 0), CONFIANCE_INDICATION)


# -- « une_partie » ----------------------------------------------------------------------------


def _reunir(imp, proposition, pages, oeuvres_lues, bilan):
    """
    Remplace le découpage par une seule partie de toutes les pages, dans une seule œuvre. Renvoie faux s'il était
    déjà ainsi. Les pages elles-mêmes (rotation, rognage...) sont dans l'analyse.
    """
    nb_pages = len(pages) or imp.nb_pages or 1
    segments, oeuvres = proposition["segments"], proposition["oeuvres"]
    gardes = _gardes(proposition)
    if len(segments) == len(gardes) == 1 and _coupes(proposition) == [[0, nb_pages - 1]]:
        return False
    toutes = {"debut": 0, "fin": nb_pages - 1}
    bilan.ecart(
        "decoupage", _decoupage_en_clair(proposition, nb_pages), f"une seule partie : {_pages(**toutes)}",
        pris=True, coupes=_coupes(proposition),
    )  # fmt: skip
    gardes = gardes or segments
    if gardes:
        base, cle = _segment_principal(gardes, pages), _oeuvre_principale(gardes, oeuvres_lues)
    else:  # pages lues comme vides
        from . import services

        minimale = services.proposition_minimale(imp)
        oeuvres = oeuvres or minimale["oeuvres"]
        base, cle = minimale["segments"][0], oeuvres[0]["cle"]
    proposition["oeuvres"] = [oeuvre for oeuvre in oeuvres if oeuvre["cle"] == cle]
    proposition["segments"] = [{**base, **toutes, "oeuvre": cle, "copie_de": None, "ecarte": False, "remplace": None}]
    return True


def _oeuvre_principale(segments, oeuvres_lues):
    """La première œuvre dont une page dit le titre ; sinon la première (son titre vient du nom du fichier)."""
    cles = list(dict.fromkeys(segment.get("oeuvre") for segment in segments))
    confiances = {cle: ((oeuvres_lues.get(cle) or {}).get("confiance") or {}).get("titre") or 0 for cle in cles}
    return next((cle for cle in cles if confiances[cle] > SEUIL_LECTURE), cles[0])


def _segment_principal(segments, pages):
    """
    Le morceau qui dit ce qu'est le fichier entier : le type le plus répandu (en pages ; à égalité, le premier),
    puis le premier de ce type où un instrument a été lu avec confiance, ou lu tout court.
    """
    pages_par_type = {}
    for segment in segments:
        pages_par_type[segment["type"]] = pages_par_type.get(segment["type"], 0) + segment["fin"] - segment["debut"] + 1
    principal = max(pages_par_type, key=pages_par_type.get)
    du_type = [segment for segment in segments if segment["type"] == principal]
    avec_instrument = [segment for segment in du_type if segment.get("instrument")]
    return next((segment for segment in avec_instrument if _lu_sur_la_page(segment, pages)), (avec_instrument or du_type)[0])


def _coupes(proposition):
    return [[segment["debut"], segment["fin"]] for segment in _gardes(proposition)]


def _decoupage_en_clair(proposition, nb_pages):
    """
    « 2 parties : page 1, pages 3 à 4 (écartée) ; page 2 laissée de côté ». Des morceaux ou des œuvres qui ne
    disent pas la même chose sont nommés : réunis, seul l'un d'eux reste proposé.
    """
    segments = proposition.get("segments") or []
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
    oeuvres = [
        f"« {oeuvre.get('titre') or 'sans titre'} »" + (f" – {oeuvre['compositeur']}" if oeuvre.get("compositeur") else "")
        for oeuvre in _oeuvres_utilisees(proposition)
    ]
    noms = [
        "" if segment.get("type") == "partie" and not segment.get("instrument") else _libelle_automatique(segment) for segment in segments
    ]
    differents = len(set(noms)) > 1
    cites = []
    for segment, nom in list(zip(segments, noms, strict=True))[:MORCEAUX_CITES]:
        precisions = [*([nom] if differents and nom else []), *(["écartée"] if segment.get("ecarte") else [])]
        cites.append(_pages(segment["debut"], segment["fin"]) + (f" ({', '.join(precisions)})" if precisions else ""))
    return "".join(
        [
            f"{len(segments)} partie{'s' if len(segments) > 1 else ''}",
            f" dans {len(oeuvres)} œuvres ({_quelques(oeuvres)})" if len(oeuvres) > 1 else "",
            f" : {', '.join(cites)}",
            "…" if len(segments) > MORCEAUX_CITES else "",
            f" ; {ecartees}" if ecartees else "",
        ]
    )


def _quelques(textes_):
    """Les premiers, puis « … »."""
    return ", ".join(textes_[:MORCEAUX_CITES]) + ("…" if len(textes_) > MORCEAUX_CITES else "")


def _pages(debut, fin):
    return f"page {debut + 1}" if debut == fin else f"pages {debut + 1} à {fin + 1}"


# -- Les valeurs -------------------------------------------------------------------------------


def _encore_valables(valeurs, verifie):
    """
    (valeurs, instrument connu ?). Entre l'envoi et l'analyse, l'instrument a pu être renommé (son nom actuel), ou
    désactivé (plus proposé) : ce qui a été vérifié sur la page se compare encore, le reste ne vaut plus rien.
    """
    if not valeurs.get("instrument"):
        return valeurs, True
    instrument = instruments.chercher(valeurs["instrument"])
    if instrument is not None:
        return {**valeurs, "instrument": instrument.nom}, True
    return (valeurs if verifie else {champ: valeur for champ, valeur in valeurs.items() if champ not in CHAMPS_PARTIE}), False


def _indiquer_oeuvre(oeuvre, lue, valeurs, bilan, *, ou, verifie):
    """« ou » : les pages de l'œuvre s'il y en a plusieurs (rien n'est alors changé, seulement comparé), sinon None."""
    changee, seule = False, ou is None
    for champ in CHAMPS_OEUVRE:
        if champ not in valeurs:
            continue
        indique, actuel = valeurs[champ], oeuvre.get(champ) or ""
        lu = lue.get(champ) or ""
        # Le découpage ne note pas de confiance pour l'arrangeur : lu sur la page, il l'a été comme le compositeur.
        confiance = (lue.get("confiance") or {}).get(champ, 0.8 if champ == "arrangeur" else 0) or 0
        sure = bool(lu) and confiance > SEUIL_LECTURE
        if verifie and seule:
            # Comparé à ce qui a été LU : la proposition a pu recevoir entre-temps le nom du dossier (services).
            contredit = bool(lu) and (sure or not indique) and not _meme(champ, lu, indique)
            if not contredit and actuel == indique:
                continue
            if contredit:
                bilan.ecart(champ, lu, indique, pris=True, oeuvre=oeuvre["cle"])
            else:
                bilan.complete(champ)
            oeuvre[champ] = indique
            oeuvre["confiance"][champ] = CONFIANCE_INDICATION
            changee = True
        elif sure:
            if not pareils(champ, lu, indique):
                bilan.ecart(champ, lu, indique, ou, oeuvre=oeuvre["cle"])
            elif seule and lu.isupper() and normalisation.normaliser(lu) == normalisation.normaliser(indique):
                oeuvre[champ] = indique  # mêmes lettres : des capitales d'imprimerie ne disent ni la casse ni les accents
        elif verifie:
            if not pareils(champ, actuel, indique):
                bilan.ecart(champ, "" if indique else lu, indique, ou, oeuvre=oeuvre["cle"])
        elif seule and actuel != indique:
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
    if verifie:
        _comparer_ce_qui_est_verifie(segment, indiquees, _lu_sur_la_page(segment, pages, seuil=0), bilan)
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


def _comparer_ce_qui_est_verifie(segment, indiquees, lue, bilan):
    """
    « verifie », sans pouvoir dire de quelle partie il s'agit (plusieurs, ou un instrument qui n'est plus proposé) :
    rien n'est changé, mais tout ce qui diffère est noté, même là où rien n'a été lu.
    """
    for champ, indique in indiquees.items():
        actuel = segment.get(champ) or ""
        if not pareils(champ, actuel, indique):
            # Pas lu sur une page : l'instrument vient du nom du fichier.
            bilan.ecart(champ, actuel if lue or not indique else "", indique, segment)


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
            bilan.ecart(champ, lu, voulue, segment, pris=True)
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
    if normalisation.normaliser(libelle) == normalisation.normaliser(_libelle_automatique(segment)):
        return  # l'appli l'écrit déjà ; gardé, il resterait faux une fois l'instrument corrigé
    segment["libelle"] = libelle
    bilan.complete("libelle")
    _a_verifier(segment)


def _libelle_automatique(segment):
    """Le libellé que l'appli compose (« Clarinette en Si♭ 1 »)."""
    instrument = instruments.chercher(segment["instrument"]) if segment.get("instrument") else None
    return libelles.libelle_auto(
        segment, {"nom": instrument.nom, "cle_defaut": instrument.cle_defaut} if instrument is not None else None
    )


def _lu_sur_la_page(segment, pages, *, seuil=SEUIL_LECTURE):
    """Vrai si une page de la partie porte, lu avec confiance, ce que la proposition a retenu (pas le nom du fichier)."""
    if segment.get("type") != "partie":
        return float(segment.get("confiance") or 0) > seuil
    for page in pages[segment["debut"] : segment["fin"] + 1]:
        etiquette = page.get("instrument") or {}
        if etiquette.get("nom") and etiquette["nom"] == segment.get("instrument"):
            if float(etiquette.get("confiance") or 0) > seuil:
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
    return _meme(champ, lu, indique)


def _meme(champ, a, b):
    """La même valeur, à la casse, aux accents et à l'écriture près ; un instrument renommé reste le même."""
    a, b = a or "", b or ""
    if a == b or not a or not b:
        return a == b
    if champ == "instrument":
        instrument = instruments.chercher(a)
        return instrument is not None and instrument == instruments.chercher(b)
    if champ == "pupitre":
        from .etiquettes import normaliser_pupitre

        return normaliser_pupitre(a) == normaliser_pupitre(b)
    if champ in CHAMPS_OEUVRE or champ == "libelle":
        return normalisation.normaliser(a) == normalisation.normaliser(b) != ""
    return False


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


def pour_affichage(imp, proposition=None):
    """
    Ce que la page de vérification et Claude montrent, ou None : {"verifie", "une_partie", "propose", "ecarts": [...],
    "completes": [...]}. « propose » d'un écart : ce que contient « proposition » (par défaut celle de l'import),
    telle qu'elle est MAINTENANT, corrections comprises : « lu », « indique », ou « autre » (« actuel » dit alors
    quoi, vide s'il n'y a plus rien). Celui du tout : le même s'il vaut pour chaque écart, sinon
    « selon_le_champ ». Une valeur complétée puis changée porte « corrige ».
    """
    donnees = imp.indications or {}
    if not (donnees.get("ecarts") or donnees.get("completes")):
        return None
    proposition = proposition or imp.proposition or {}
    ecarts = []
    for ecart in donnees.get("ecarts") or []:
        champ, debut, fin = ecart["champ"], ecart.get("debut"), ecart.get("fin")
        propose, actuel = _propose(ecart, proposition, imp.nb_pages or 1)
        ecarts.append(
            {
                "champ": LIBELLES[champ],
                "pages": _pages(debut, fin) if debut is not None else "",
                "lu": valeur_affichee(champ, ecart["lu"]),
                "indique": valeur_affichee(champ, ecart["indique"]),
                "propose": propose,
                **({"actuel": actuel} if propose == "autre" else {}),
            }
        )
    valeurs = donnees.get("valeurs") or {}
    completes = []
    for champ in CHAMPS:
        if champ in (donnees.get("completes") or []):
            complete = {"champ": LIBELLES[champ], "valeur": valeur_affichee(champ, valeurs.get(champ))}
            porteurs = _oeuvres_utilisees(proposition) if champ in CHAMPS_OEUVRE else _gardes(proposition)
            if champ in valeurs and not any(_meme(champ, porteur.get(champ), valeurs[champ]) for porteur in porteurs):
                complete["corrige"] = True
            completes.append(complete)
    proposes = {ecart["propose"] for ecart in ecarts}
    return {
        "verifie": bool(donnees.get("verifie")),
        "une_partie": bool(donnees.get("une_partie")),
        "propose": None if not proposes else proposes.pop() if proposes in ({"lu"}, {"indique"}) else "selon_le_champ",
        "ecarts": ecarts,
        "completes": completes,
    }


def _propose(ecart, proposition, nb_pages):
    """(« lu », « indique » ou « autre », et dans ce dernier cas la valeur actuelle) d'un écart dans cette proposition."""
    champ = ecart["champ"]
    if champ == "decoupage":
        coupes = _coupes(proposition)
        if coupes == [[0, nb_pages - 1]]:
            return "indique", ""
        return ("lu", "") if coupes == ecart.get("coupes") else ("autre", _decoupage_en_clair(proposition, nb_pages))
    valeurs = _valeurs_actuelles(ecart, proposition)
    if champ == "libelle" and any(_meme(champ, valeur, ecart["indique"]) for valeur in valeurs):
        return "indique", ""  # il ne nomme qu'une des parties : la personne a choisi laquelle
    for propose in ("indique", "lu"):
        if valeurs and all(_meme(champ, valeur, ecart[propose]) for valeur in valeurs):
            return propose, ""
    return "autre", _quelques([valeur_affichee(champ, valeur) for valeur in dict.fromkeys(valeurs) if valeur])


def _valeurs_actuelles(ecart, proposition):
    """Les valeurs de ce champ dans les parties de ces pages, ou dans l'œuvre dont parle l'écart."""
    champ = ecart["champ"]
    if champ in CHAMPS_OEUVRE:
        oeuvres = _oeuvres_utilisees(proposition)
        oeuvres = [oeuvre for oeuvre in oeuvres if oeuvre["cle"] == ecart.get("oeuvre")] or oeuvres
        # Rattachée à une œuvre de la bibliothèque, une partie est rangée sous le titre et les noms de celle-ci.
        uuids = {str(oeuvre["existante"]) for oeuvre in oeuvres if oeuvre.get("existante")}
        existantes = {str(oeuvre.uuid): oeuvre for oeuvre in Oeuvre.objects.filter(uuid__in=uuids)} if uuids else {}
        return [getattr(existantes.get(str(oeuvre.get("existante"))), champ, "") or oeuvre.get(champ) or "" for oeuvre in oeuvres]
    segments = _gardes(proposition)
    if ecart.get("debut") is not None:
        segments = [segment for segment in segments if segment["debut"] <= ecart["fin"] and ecart["debut"] <= segment["fin"]]
    return [segment.get(champ) or "" for segment in segments]
