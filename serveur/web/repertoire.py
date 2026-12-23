"""
Ce qu'une personne voit d'un répertoire (architecture §8.3), présenté comme dans l'appli :

- page d'une formation : ses morceaux en cours, puis ceux qu'elle a archivés pour elle, avec les parties de sa
  famille d'instruments en boutons (règle partagée §7.4, bibliotheque.familles) ;
- fiche d'un morceau : les mêmes boutons, les autres instruments à part, et les formations qui le jouent, où
  elle peut l'archiver.

Lecture seule, sauf basculer_archive() (qui passe par web.ecritures). Les parties sont lues en dictionnaires, sans
objet Django : une harmonie a facilement 300 morceaux de 25 parties.
"""
import uuid as uuidlib
from urllib.parse import quote, unquote

from django.urls import reverse

from bibliotheque import correspondance, droits, familles
from bibliotheque.correspondance import TACET
from bibliotheque.models import Ensemble, Favori, Instrument, MorceauArchive, Partie, Pupitre, Repertoire

from . import ecritures

# Le choix du sélecteur, retenu par formation sur l'appareil (cookie limité à l'adresse de la formation).
COOKIE_INSTRUMENTS = "partitions_instruments"
DUREE_COOKIE = 365 * 24 * 3600
LONGUEUR_CHOIX = 60  # le nom d'une famille a au plus 50 caractères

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
# Le choix du sélecteur
# ---------------------------------------------------------------------------


def choix_retenu(request):
    """Le dernier choix fait sur cet appareil pour cette formation ("" : aucun)."""
    return unquote(request.COOKIES.get(COOKIE_INSTRUMENTS, ""))[:LONGUEUR_CHOIX]


def retenir_choix(request, reponse, choix, chemin):
    """Une valeur inconnue ne gêne pas : familles.groupes_choisis la lit comme « Mes instruments »."""
    reponse.set_cookie(
        COOKIE_INSTRUMENTS, quote(choix[:LONGUEUR_CHOIX]), max_age=DUREE_COOKIE, path=chemin,
        secure=request.is_secure(), httponly=True, samesite="Lax",
    )
    return reponse


def _selecteur(choix, miens, presents):
    """[(valeur, libellé)] et la valeur en cours. Sans aucun pupitre, « Mes instruments » n'aurait pas de sens."""
    options = [(familles.MES_INSTRUMENTS, f"Mes instruments ({', '.join(miens)})")] if miens else []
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
    """[(pk de l'œuvre, données)] ; « sha256 » en plus des champs des règles, pour la miniature."""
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


def _mes_groupes(utilisateur, instruments, ensemble=None):
    pupitres = Pupitre.objets_actifs.filter(utilisateur=utilisateur).select_related(
        "ensemble", "instrument", "utilisateur__profil"
    )
    donnees = [correspondance.donnees_pupitre(pupitre) for pupitre in pupitres]
    if not donnees:
        return []
    return familles.mes_groupes(donnees, instruments, donnees[0]["utilisateur"], str(ensemble.uuid) if ensemble else None)


# ---------------------------------------------------------------------------
# Page d'une formation
# ---------------------------------------------------------------------------


def morceaux_de_la_formation(utilisateur, ensemble, lignes, correspondances, choix=""):
    """
    lignes : les Repertoire de cette formation (avec leur œuvre), dans l'ordre d'affichage ; correspondances :
    web.correspondances.Correspondances de ces œuvres. Renvoie {"en_cours", "archives", "options", "choix",
    "avec_pupitre" (sans pupitre ici, « pas de partie pour vous » n'apprendrait rien : la page demande l'instrument)} ;
    chaque morceau : {"oeuvre", "ligne", "archive", "favori", "ma_partie" (uuid ou None), "tacet", "vignette",
    "parties" ([{"uuid", "libelle", "mienne"}]), "total"}.
    """
    instruments = _instruments()
    oeuvres = [ligne.oeuvre for ligne in lignes]
    parties = _parties_en_service([oeuvre.pk for oeuvre in oeuvres])
    trouvees = {oeuvre.pk: correspondances.uuid_partie(utilisateur, oeuvre, ensemble) for oeuvre in oeuvres}
    miens = _mes_groupes(utilisateur, instruments, ensemble)
    presents = familles.groupes_presents([p for liste in parties.values() for p in liste], instruments)
    _ajouter_parties_d_ailleurs(parties, trouvees)
    groupes = familles.groupes_choisis(choix, miens, presents)
    archives = set(MorceauArchive.objets_actifs.filter(utilisateur=utilisateur, ensemble=ensemble).values_list("oeuvre", flat=True))
    favoris = set(Favori.objets_actifs.filter(utilisateur=utilisateur).values_list("oeuvre", flat=True))
    en_cours, ranges = [], []
    for ligne in lignes:
        oeuvre = ligne.oeuvre
        siennes = parties.get(oeuvre.pk, [])
        montrees = familles.parties_montrees(siennes, instruments, groupes, trouvees[oeuvre.pk])
        tacet = montrees["ma_partie"] == TACET
        mienne = None if tacet else montrees["ma_partie"]
        archive = oeuvre.pk in archives
        (ranges if archive else en_cours).append(
            {
                "oeuvre": oeuvre,
                "ligne": ligne,
                "archive": archive,
                "favori": oeuvre.pk in favoris,
                "ma_partie": mienne,
                "tacet": tacet,
                "vignette": next((p["sha256"] for p in siennes if p["uuid"] == mienne), None),
                "parties": montrees["parties"],
                "total": montrees["total"],
            }
        )
    options, valeur = _selecteur(choix, miens, presents)
    avec_pupitre = Pupitre.objets_actifs.filter(utilisateur=utilisateur, ensemble=ensemble).exists()
    return {"en_cours": en_cours, "archives": ranges, "options": options, "choix": valeur, "avec_pupitre": avec_pupitre}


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
    miens = _mes_groupes(utilisateur, instruments, ensemble)
    parties = _parties_en_service([oeuvre.pk])
    _ajouter_parties_d_ailleurs(parties, {oeuvre.pk: ma_partie})
    siennes = parties.get(oeuvre.pk, [])
    montrees = familles.parties_montrees(siennes, instruments, miens or None, ma_partie)["parties"]
    deja = {partie["uuid"] for partie in montrees}
    autres = familles.parties_montrees([p for p in siennes if p["uuid"] not in deja], instruments, None)["parties"]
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
