"""
Ce qu'une personne voit d'un répertoire (architecture §8.3), présenté comme dans l'appli :

- page d'une formation : une vignette (ou une ligne) par morceau, ceux en cours puis ceux qu'elle a archivés pour elle.
  La toucher ouvre sa partie ; les autres de sa famille d'instruments sont en boutons (règle partagée §7.4,
  bibliotheque.familles), et ce qui ne tient pas passe derrière « +n » ;
- fiche d'un morceau : les mêmes boutons, les autres instruments à part, et les formations qui le jouent, où
  elle peut l'archiver.

Lecture seule, sauf basculer_archive() (qui passe par web.ecritures). Les parties sont lues en dictionnaires, sans
objet Django : une harmonie a facilement 300 morceaux de 25 parties.
"""
import re
import uuid as uuidlib
from collections import Counter
from urllib.parse import quote, unquote

from django.db.models import Q
from django.urls import reverse

from bibliotheque import correspondance, droits, familles
from bibliotheque.correspondance import TACET
from bibliotheque.models import Ensemble, Favori, Instrument, MorceauArchive, Partie, Pupitre, Repertoire
from bibliotheque.normalisation import ARTICLES, normaliser

from . import ecritures
from .recherche import APOSTROPHES, separer_article

# Le choix du sélecteur, retenu par formation sur l'appareil (cookie limité à l'adresse de la formation).
COOKIE_INSTRUMENTS = "partitions_instruments"
DUREE_COOKIE = 365 * 24 * 3600
LONGUEUR_CHOIX = 60  # le nom d'une famille a au plus 50 caractères

# En vignettes ou en liste : retenu de la même façon, pour toutes les formations à la fois.
COOKIE_AFFICHAGE = "partitions_affichage"
VIGNETTES, LISTE = "vignettes", "liste"

# Écran large, plusieurs parties par morceau : une colonne de boutons par instrument (formation.css). En rem.
PLACE_COLONNES = {"etroit": 24, "large": 38}  # tablette debout ; ordinateur (1300 px et plus)
LARGEUR_COLONNE = 5.75

PEU_DE_MORCEAUX = 8  # de grandes vignettes, deux colonnes sur un téléphone et quatre ailleurs : tout tient à l'écran

_CHAMPS_PARTIE = {
    "uuid": "uuid",
    "type": "type",
    "instrument": "instrument__uuid",
    "transposition": "transposition",
    "cle": "cle",
    "pupitre": "pupitre",
    "ordre": "ordre",
    "libelle": "libelle",
    "tonalite": "tonalite",
    "sha256": "fichier__sha256",
}


# ---------------------------------------------------------------------------
# D'où vient la personne : la fiche d'un morceau et le lecteur ramènent à la page de la formation
# ---------------------------------------------------------------------------


def formation_d_origine(request):
    """
    La formation dont la page a ouvert cette fiche ou ce lecteur (?formation=<uuid>) ; None si l'uuid est illisible,
    inconnu, à la corbeille ou caché à ce compte. Jamais une adresse reçue telle quelle : elle mènerait n'importe où.
    """
    try:
        identifiant = uuidlib.UUID(request.GET.get("formation", ""))
    except ValueError:
        return None
    return droits.visibles(request.user, Ensemble).filter(uuid=identifiant, supprime=False).first()


def suite_d_origine(origine):
    """Ce qui s'ajoute à l'adresse d'une fiche ou du lecteur pour garder cette origine."""
    return f"?formation={origine.uuid}" if origine is not None else ""


def adresse_du_morceau(ensemble, oeuvre):
    """La page de la formation, là où est ce morceau."""
    return f"{reverse('web:ensemble', args=[ensemble.uuid])}#morceau-{oeuvre.uuid}"


# ---------------------------------------------------------------------------
# Ce que l'appareil retient : les instruments montrés, les vignettes ou la liste
# ---------------------------------------------------------------------------


def choix_retenu(request):
    """Le dernier choix fait sur cet appareil pour cette formation ("" : aucun)."""
    return unquote(request.COOKIES.get(COOKIE_INSTRUMENTS, ""))[:LONGUEUR_CHOIX]


def affichage_retenu(request):
    """VIGNETTES (d'habitude) ou LISTE. Lu par le serveur : la page arrive d'emblée dans le bon affichage."""
    return LISTE if request.COOKIES.get(COOKIE_AFFICHAGE) == LISTE else VIGNETTES


def _retenir(request, reponse, nom, valeur, chemin):
    reponse.set_cookie(
        nom, quote(valeur), max_age=DUREE_COOKIE, path=chemin, secure=request.is_secure(), httponly=True, samesite="Lax"
    )


def retenir_choix(request, reponse, choix, chemin):
    """Une valeur inconnue ne gêne pas : familles.groupes_choisis la lit comme « Mes instruments »."""
    _retenir(request, reponse, COOKIE_INSTRUMENTS, choix[:LONGUEUR_CHOIX], chemin)
    return reponse


def retenir_affichage(request, reponse, affichage):
    _retenir(
        request, reponse, COOKIE_AFFICHAGE, LISTE if affichage == LISTE else VIGNETTES, reverse("web:ensembles")
    )
    return reponse


def _selecteur(choix, miens, presents):
    """[(valeur, libellé)] et la valeur en cours. Sans aucun pupitre, « Mes instruments » n'aurait pas de sens."""
    # Une seule famille : son nom suffit, et il tient dans la bande d'un téléphone.
    options = [(familles.MES_INSTRUMENTS, miens[0] if len(miens) == 1 else "Mes instruments")] if miens else []
    options += [(groupe, groupe) for groupe in presents if miens != [groupe]]  # sinon : la même liste deux fois
    options.append((familles.TOUS, "Tous"))
    valeurs = [valeur for valeur, _libelle in options]
    return options, choix if choix in valeurs else valeurs[0] if miens else familles.TOUS


# ---------------------------------------------------------------------------
# Données des règles partagées
# ---------------------------------------------------------------------------


def _instruments():
    return familles.donnees_instruments(Instrument.objects.all())


def _donnees_parties(parties):
    """[(pk de l'œuvre, données)] ; « sha256 » en plus des champs des règles, pour l'image du morceau."""
    for pk, *valeurs in parties.values_list("oeuvre", *_CHAMPS_PARTIE.values()):
        donnees = dict(zip(_CHAMPS_PARTIE, valeurs, strict=True))
        donnees["uuid"] = str(donnees["uuid"])
        donnees["instrument"] = str(donnees["instrument"]) if donnees["instrument"] else None
        yield pk, donnees


def _parties_en_service(oeuvres):
    """{pk de l'œuvre: [données de ses parties en service]}."""
    resultat = {}
    lignes = Partie.objets_actifs.filter(oeuvre__in=oeuvres, remplacee_par__isnull=True).order_by("ordre", "id")
    for pk, donnees in _donnees_parties(lignes):
        resultat.setdefault(pk, []).append(donnees)
    return resultat


def _ajouter_parties_d_ailleurs(parties, trouvees):
    """Une partie choisie à la main peut appartenir à un autre morceau (rare) : elle s'ajoute aux siennes."""
    ailleurs = [
        (pk, uuid)
        for pk, uuid in trouvees.items()
        if uuid not in (None, TACET) and all(p["uuid"] != uuid for p in parties.get(pk, []))
    ]
    if ailleurs:
        lues = _donnees_parties(Partie.objets_actifs.filter(uuid__in={uuid for _pk, uuid in ailleurs}))
        connues = {donnees["uuid"]: donnees for _pk, donnees in lues}
        for pk, uuid in ailleurs:
            if uuid in connues:
                parties.setdefault(pk, []).append(connues[uuid])


def _abreger(libelle, instrument, instruments):
    """« Saxophone alto 1 + solo (alto) » -> « Alto 1 + solo » : l'instrument en court, et pas deux fois."""
    nom, court = instrument["nom"], familles.nom_court(instrument, instruments)
    if not re.match(rf"{re.escape(nom)}(?!\w)", libelle, re.IGNORECASE):
        return libelle
    return re.sub(rf"\s*\((?:{re.escape(nom)}|{re.escape(court)})\)$", "", court + libelle[len(nom) :], flags=re.IGNORECASE)


def libelles_courts(parties):
    """{pk: « Baryton »} pour des Partie prises une à une (les lignes d'une setlist), avec les mots de leurs boutons."""
    instruments, courts = _instruments(), {}
    for partie in parties:
        instrument = str(partie.instrument.uuid) if partie.instrument_id else None
        donnees = {
            "type": partie.type, "instrument": instrument, "transposition": partie.transposition,
            "cle": partie.cle, "pupitre": partie.pupitre, "libelle": partie.libelle,
        }
        court = familles.libelles_courts([donnees], instruments)[0]
        courts[partie.pk] = _abreger(court, instruments[instrument], instruments) if instrument in instruments else court
    return courts


def _parties_montrees(parties, instruments, *choix):
    """
    familles.parties_montrees, où un libellé écrit à la main (la règle partagée ne le change jamais) suit les autres :
    « Alto 1 + solo » à côté de « Alto 2 » et de « Baryton ». Deux libellés semblables restent entiers. « entier » : le vrai.
    """
    montrees = familles.parties_montrees(parties, instruments, *choix)
    donnees = {p["uuid"]: p for p in parties}
    a_abreger = [instruments.get(donnees[p["uuid"]]["instrument"]) for p in montrees["parties"]]
    if len({familles.groupe_de(instrument) for instrument in a_abreger if instrument}) != 1:
        a_abreger = [None] * len(a_abreger)
    courts = [
        _abreger(p["libelle"], instrument, instruments) if instrument and donnees[p["uuid"]]["libelle"] else p["libelle"]
        for p, instrument in zip(montrees["parties"], a_abreger, strict=True)
    ]
    for p, court in zip(montrees["parties"], courts, strict=True):
        p["entier"] = p["libelle"]
        p["libelle"] = court if courts.count(court) == 1 else p["entier"]
    return montrees


def _miens(utilisateur, instruments, ensemble=None):
    """(mes familles, mes instruments) dans cette formation (§7.4)."""
    pupitres = Pupitre.objets_actifs.filter(utilisateur=utilisateur).select_related(
        "ensemble", "instrument", "utilisateur__profil"
    )
    donnees = [correspondance.donnees_pupitre(pupitre) for pupitre in pupitres]
    if not donnees:
        return [], []
    ici = (donnees, instruments, donnees[0]["utilisateur"], str(ensemble.uuid) if ensemble else None)
    return familles.mes_groupes(*ici), familles.mes_instruments(*ici)


# ---------------------------------------------------------------------------
# Page d'une formation : le haut
# ---------------------------------------------------------------------------

_MOTS_VIDES = {*ARTICLES, "de", "du", "d", "et", "en", "au", "aux"}


def sigle(nom):
    """Dans le carré d'une formation ({% sigle %}) : « Harmonie de démonstration » -> « HD », « Quintette » -> « QU »."""
    mots = [mot for mot in normaliser(nom).split() if mot not in _MOTS_VIDES] or normaliser(nom).split()
    lettres = "".join(mot[0] for mot in mots[:2]) if len(mots) > 1 else "".join(mots)[:2]
    return lettres.upper()


def formations_du_menu(utilisateur, ensemble):
    """
    Le menu ouvert par le nom de la formation : [{"ensemble", "ici"}], celle de la page comprise. Un administrateur voit
    toutes les formations : ici, celles où il joue ou qu'il a créées, et « Toutes » pour les autres.
    """
    formations = droits.visibles(utilisateur, Ensemble).filter(Q(archive=False) | Q(pk=ensemble.pk), supprime=False).order_by("nom")
    if droits.est_administrateur(utilisateur):
        les_miennes = Pupitre.objets_actifs.filter(utilisateur=utilisateur).values("ensemble")
        formations = formations.filter(Q(pk__in=les_miennes) | Q(cree_par=utilisateur) | Q(pk=ensemble.pk))
    return [{"ensemble": f, "ici": f.pk == ensemble.pk} for f in formations]


# ---------------------------------------------------------------------------
# Page d'une formation : les morceaux
# ---------------------------------------------------------------------------


def _texte_cherche(oeuvre):
    """Ce que fouille la recherche de la page : seulement ce qu'on y lit, ou presque (sous-titre, arrangeur)."""
    texte = " ".join(t for t in (oeuvre.titre, oeuvre.sous_titre, oeuvre.compositeur, oeuvre.arrangeur) if t)
    # « J'veux du silence » se trouve aussi en tapant « jveux », « L'homme » en tapant « lhomme ».
    colle = texte.translate({ord(a): None for a in APOSTROPHES})
    return normaliser(texte) + (f" {normaliser(colle)}" if colle != texte else "")


def trouver(textes, demande):
    """
    [bool], un par texte de _texte_cherche : chaque mot demandé commence un mot du texte ; si rien ne va, il suffit
    qu'il y soit (« countdown » se trouve en tapant « down »). Même règle dans formation.mjs, pendant la frappe.
    """
    mots = normaliser(demande).split()
    for debut in (" ", ""):
        trouves = [all(f"{debut}{mot}" in f" {texte}" for mot in mots) for texte in textes]
        if any(trouves):
            return trouves
    return [False] * len(textes)


def _ajouter_apercus(morceaux):
    """L'image du morceau : la page de ma partie, sinon de la première montrée ({% vignette_titre %})."""
    voulues = {m["apercu"]["uuid"] for m in morceaux if m["apercu"]}
    pages = {
        str(uuid): {"pages": pages, "ordre_lecture": ordre}
        for uuid, pages, ordre in Partie.objets_actifs.filter(uuid__in=voulues).values_list("uuid", "pages", "ordre_lecture")
    }
    for m in morceaux:
        if m["apercu"]:
            m["apercu"] = {"sha256": m["apercu"]["sha256"], **pages.get(m["apercu"]["uuid"], {})}


def _colonnes(morceaux, instruments, depart=None):
    """
    Range chaque autre partie dans la colonne de son instrument (« colonne », un indice) et renvoie la largeur de ces
    colonnes : dans l'ordre de la rangée (§7.4, à partir de l'instrument de départ), les instruments rares (moins d'un
    morceau sur deux) à la fin. Un second pupitre du même instrument a sa propre colonne.
    """
    presences, lettres = Counter(), Counter()
    for m in morceaux:
        rangs = Counter()
        for partie in m["autres"]:
            if partie["variante"]:
                continue
            cle = (partie["instrument"], rangs[partie["instrument"]])
            rangs[partie["instrument"]] += 1
            presences[cle] += 1
            lettres[cle] = max(lettres[cle], len(partie["libelle"]))
            partie["colonne"] = cle

    def rang(cle):
        instrument = instruments.get(cle[0])
        ordre = (0, *familles.rang_instrument(instrument, depart)) if instrument else (1, 0, 0)
        return (presences[cle] * 2 < len(morceaux), ordre, cle[0] or "", cle[1])

    ordre = {cle: indice for indice, cle in enumerate(sorted(presences, key=rang))}
    for m in morceaux:
        for partie in m["autres"]:
            partie["colonne"] = ordre.get(partie["colonne"])
        # Dans la page, l'ordre du §7.4 (téléphone, vignettes, menu) ; les colonnes se placent par leur numéro.
        m["autres"].sort(key=lambda p: p["variante"])
    return [max(LARGEUR_COLONNE, round(0.5 * lettres[cle] + 1.5, 2)) for cle in ordre]


def _repartir(morceaux, largeurs, ecran):
    """
    Ce qui tient sur une ligne de cet écran : les autres parties montrées (« ecrans » de chacune), « +n » pour le reste,
    dans la première case libre du bout. Renvoie les colonnes, pour « grid-template-columns ».
    """
    place, nombre = PLACE_COLONNES[ecran], 0
    while nombre < len(largeurs) and (sum(largeurs[: nombre + 1]) <= place or not nombre):
        nombre += 1
    une_de_plus = sum(largeurs[:nombre]) + LARGEUR_COLONNE <= place
    gabarit = largeurs[:nombre]
    for m in morceaux:
        montrees = sorted(
            (p for p in m["autres"] if not p["variante"] and p["colonne"] < nombre), key=lambda p: p["colonne"]
        )
        case = montrees[-1]["colonne"] + 1 if montrees else 0
        if len(montrees) < len(m["autres"]) and case == nombre:
            if une_de_plus:
                gabarit = [*largeurs[:nombre], LARGEUR_COLONNE]
            else:
                case = montrees.pop()["colonne"]
        for partie in montrees:
            partie["ecrans"].append(ecran)
        m["plus"][ecran] = {"nombre": len(m["autres"]) - len(montrees), "case": case + 1}
    return " ".join(f"{largeur:g}rem" for largeur in gabarit)


def _autres_parties(montrees, donnees):
    """
    Toutes sauf la mienne. « variante » : « Alto 1 (solo alto) » quand l'alto a déjà une partie dans ce morceau ; elle
    va derrière « +n ».
    """
    cles = {p["uuid"]: donnees[p["uuid"]]["instrument"] or donnees[p["uuid"]]["type"] for p in montrees}
    deja = {cles[p["uuid"]] for p in montrees if "(" not in p["entier"]}
    return [
        {
            "uuid": p["uuid"], "libelle": p["libelle"], "instrument": cles[p["uuid"]], "colonne": None, "ecrans": [],
            "variante": "(" in p["entier"] and cles[p["uuid"]] in deja,
        }
        for p in montrees if not p["mienne"]
    ]  # fmt: skip


def morceaux_de_la_formation(utilisateur, ensemble, lignes, correspondances, choix="", demande=""):
    """
    lignes : les Repertoire de cette formation (avec leur œuvre), dans l'ordre d'affichage ; correspondances :
    web.correspondances.Correspondances de ces œuvres ; demande : la recherche écrite dans l'adresse. Renvoie :

    - "en_cours", "archives" : les morceaux ; "options", "choix" : le sélecteur ; "a_choisir" : un autre choix montrerait
      autre chose ; "famille" : ce que montre le choix en cours (« Saxophones ») ;
    - "avec_pupitre" (sans pupitre ici, « pas de partie pour moi » n'apprendrait rien : la page demande l'instrument) ;
    - "plusieurs" : au moins un morceau a une autre partie à montrer, d'où une ligne par morceau même sur un écran large ;
      "colonnes" : {écran: largeurs} de leurs boutons, alignés d'un morceau à l'autre ;
    - "peu" : assez peu de morceaux pour de grandes vignettes ; "aucun" : la recherche n'a rien trouvé ;
      "nb_archives" : combien d'archivés elle montre (tous, sans recherche).

    Un morceau : "oeuvre", "ligne", "article" et "titre", "archive", "favori", "ma_partie" (uuid ou None), "mon_libelle",
    "tacet", "apercu" (pour {% vignette_titre %}), "parties" ([{"uuid", "libelle", "mienne"}]), "autres" (sans la mienne,
    dans l'ordre du §7.4), "plus" (dans la liste d'un écran large, combien sont derrière « +n »), "total", "cherche",
    "masque".
    """
    instruments = _instruments()
    oeuvres = [ligne.oeuvre for ligne in lignes]
    parties = _parties_en_service([oeuvre.pk for oeuvre in oeuvres])
    trouvees = {oeuvre.pk: correspondances.uuid_partie(utilisateur, oeuvre, ensemble) for oeuvre in oeuvres}
    miens, mes_instruments = _miens(utilisateur, instruments, ensemble)
    presents = familles.groupes_presents([p for liste in parties.values() for p in liste], instruments)
    _ajouter_parties_d_ailleurs(parties, trouvees)
    groupes = familles.groupes_choisis(choix, miens, presents)
    archives = set(MorceauArchive.objets_actifs.filter(utilisateur=utilisateur, ensemble=ensemble).values_list("oeuvre", flat=True))
    favoris = set(Favori.objets_actifs.filter(utilisateur=utilisateur).values_list("oeuvre", flat=True))
    morceaux, departs = [], Counter()
    for ligne in lignes:
        oeuvre = ligne.oeuvre
        donnees = {p["uuid"]: p for p in parties.get(oeuvre.pk, [])}
        montrees = _parties_montrees(list(donnees.values()), instruments, groupes, trouvees[oeuvre.pk], mes_instruments)
        tacet = montrees["ma_partie"] == TACET
        mienne = None if tacet else montrees["ma_partie"]
        depart = familles.instrument_de_depart(donnees.get(mienne), instruments, groupes, mes_instruments)
        departs.update([depart["uuid"]] if depart else [])
        premiere = montrees["parties"][0]["uuid"] if montrees["parties"] else next(iter(donnees), None)
        article, titre = separer_article(oeuvre.titre)
        morceaux.append(
            {
                "oeuvre": oeuvre,
                "ligne": ligne,
                "article": article,
                "titre": titre,
                "archive": oeuvre.pk in archives,
                "favori": oeuvre.pk in favoris,
                "ma_partie": mienne,
                "mon_libelle": montrees["parties"][0]["libelle"] if mienne else "",
                "tacet": tacet,
                "apercu": donnees.get(premiere),
                "parties": montrees["parties"],
                "autres": _autres_parties(montrees["parties"], donnees),
                "plus": {},
                "total": montrees["total"],
                "cherche": _texte_cherche(oeuvre),
            }
        )
    _ajouter_apercus(morceaux)
    # Les colonnes sont les mêmes pour tous : qui joue deux instruments les a dans l'ordre de celui qu'il joue le plus.
    largeurs = _colonnes(morceaux, instruments, instruments[departs.most_common(1)[0][0]] if departs else None)
    colonnes = {ecran: _repartir(morceaux, largeurs, ecran) for ecran in PLACE_COLONNES}
    for m, trouve in zip(morceaux, trouver([m["cherche"] for m in morceaux], demande), strict=True):
        m["masque"] = not trouve
    options, valeur = _selecteur(choix, miens, presents)
    en_cours, ranges = ([m for m in morceaux if m["archive"] is archive] for archive in (False, True))
    return {
        "en_cours": en_cours,
        "archives": ranges,
        "options": options,
        "choix": valeur,
        "a_choisir": any(m["total"] > 1 for m in morceaux),
        "famille": {familles.TOUS: "Parties", familles.MES_INSTRUMENTS: ", ".join(miens)}.get(valeur, valeur),
        "avec_pupitre": Pupitre.objets_actifs.filter(utilisateur=utilisateur, ensemble=ensemble).exists(),
        "plusieurs": any(m["autres"] for m in morceaux),
        "colonnes": colonnes,
        "peu": len(en_cours) <= PEU_DE_MORCEAUX,
        "aucun": bool(morceaux) and all(m["masque"] for m in morceaux),
        "nb_archives": sum(not m["masque"] for m in ranges),
    }


# ---------------------------------------------------------------------------
# Fiche d'un morceau
# ---------------------------------------------------------------------------


def parties_de_la_fiche(utilisateur, oeuvre, ma_partie, ensemble=None):
    """
    Les boutons de la fiche : {"titre": « Saxophones », "miennes": ma partie puis ma famille, "autres": le reste}.
    ma_partie : uuid, TACET ou None (Correspondances.uuid_partie) ; ensemble : la formation d'où vient la personne
    (sinon, ses instruments dans toutes ses formations). Sans aucun pupitre : tout est dans « miennes ».
    """
    instruments = _instruments()
    miens, mes_instruments = _miens(utilisateur, instruments, ensemble)
    parties = _parties_en_service([oeuvre.pk])
    _ajouter_parties_d_ailleurs(parties, {oeuvre.pk: ma_partie})
    siennes = parties.get(oeuvre.pk, [])
    montrees = _parties_montrees(siennes, instruments, miens or None, ma_partie, mes_instruments)["parties"]
    deja = {partie["uuid"] for partie in montrees}
    autres = _parties_montrees([p for p in siennes if p["uuid"] not in deja], instruments, None)["parties"]
    return {"titre": ", ".join(miens) if miens else "Parties", "miennes": montrees, "autres": autres}


def formations_de_la_fiche(utilisateur, oeuvre):
    """Les formations visibles qui ont ce morceau à leur répertoire : [{"ensemble", "ligne", "archive"}]."""
    visibles = droits.visibles(utilisateur, Ensemble).filter(supprime=False, archive=False)
    archives = set(MorceauArchive.objets_actifs.filter(utilisateur=utilisateur, oeuvre=oeuvre).values_list("ensemble", flat=True))
    lignes = Repertoire.objets_actifs.filter(oeuvre=oeuvre, ensemble__in=visibles).select_related("ensemble")
    return [
        {"ensemble": ligne.ensemble, "ligne": ligne, "archive": ligne.ensemble_id in archives}
        for ligne in lignes.order_by("ensemble__nom")
    ]


# ---------------------------------------------------------------------------
# Statut dans la formation (pour tous), archivage (pour soi)
# ---------------------------------------------------------------------------


def verifier_statut(par, ensemble, oeuvre):
    """Le statut d'un morceau vaut pour toute la formation : même règle que l'en retirer. En ajouter un est libre."""
    ligne = Repertoire.objets_actifs.filter(ensemble=ensemble, oeuvre=oeuvre).select_related("ensemble").first()
    if ligne is not None and not droits.peut_supprimer(par, ligne):
        raise droits.ActionInterdite(
            "Ce morceau a été mis au répertoire par quelqu'un d'autre : seul l'administrateur peut changer son statut. "
            "Vous pouvez l'archiver pour vous."
        )


def basculer_archive(utilisateur, ensemble, oeuvre, archive, *, annulation=False):
    """
    Archive ce morceau pour cette personne (ou le remet en cours) et renvoie de quoi afficher le bandeau :
    {"texte", "ensemble", "oeuvre", "archive": l'état que rendrait « Annuler », ou None après une annulation}.
    """
    if not Repertoire.objets_actifs.filter(ensemble=ensemble, oeuvre=oeuvre).exists():
        raise ecritures.EcritureRefusee(
            f"« {oeuvre.titre} » n'est plus au répertoire de « {ensemble.nom} » : rechargez la page."
        )
    ecritures.archiver_morceau(utilisateur, ensemble, oeuvre, archive, par=utilisateur)
    return {
        "texte": f"« {oeuvre.titre} » est {'archivé pour vous' if archive else 'de nouveau en cours'}.",
        "ensemble": ensemble,
        "oeuvre": oeuvre,
        "archive": None if annulation else not archive,
    }
