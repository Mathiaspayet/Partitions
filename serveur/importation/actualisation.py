"""
Ce qui a changé dans la bibliothèque depuis l'analyse d'un import (architecture §5.2.1).

Plusieurs fichiers sont souvent analysés avant la première validation (un PDF par instrument, deux scans de la
même partie) : la proposition de chacun date alors d'avant l'œuvre ou la partie que les autres ont rangée, ou
d'avant un instrument renommé. actualiser() la remet à jour partout où elle est montrée ou utilisée (page de
vérification, Claude, « sûr », validation), pour donner le même résultat dans tous les ordres :

  - un instrument renommé porte son nom actuel (l'ancien reste un de ses synonymes) ;
  - une « nouvelle » œuvre rejoint celle qu'un fichier du même dossier vient de créer (_rejoindre) ;
  - une partie rangée depuis devient « nouvelle version de… », comme si l'import était analysé maintenant.

Le choix de la personne passe toujours avant. Ce qui lui est proposé est noté à côté du choix, dans la
proposition elle-même (MARQUE_OEUVRE, MARQUE_PARTIE), et revient avec elle : une marque sans choix veut dire
« vu, et refusé » (« Créer plutôt une nouvelle œuvre », « Non : une partie de plus »), et n'est plus proposée.
Une page ouverte trop tôt n'a pas de marque : rien n'y a été refusé. Un remplacement découvert après ce que la
personne a vu n'est jamais fait en silence (a_choisir) : la validation s'arrête et le demande.
"""
import uuid as uuid_module

from bibliotheque import instruments, normalisation
from bibliotheque.models import Instrument, Oeuvre, Partie

from . import indications
from . import proposition as rapprochement

MARQUE_OEUVRE = "existante_proposee"  # à côté de « existante »
MARQUE_PARTIE = "remplace_propose"  # à côté de « remplace »


def actualiser(imp, proposition):
    """La proposition (écrite par l'analyse, ou contrôlée) mise à jour : une copie, jamais modifiée sur place."""
    if not proposition:
        return proposition
    oeuvres = [dict(oeuvre) for oeuvre in proposition.get("oeuvres") or []]
    segments = [dict(segment) for segment in proposition.get("segments") or []]
    gardes = [segment for segment in segments if not segment.get("ecarte")]
    _renommer_les_instruments(segments)
    rejointes = _rejoindre(imp, oeuvres)
    for oeuvre in oeuvres:
        if oeuvre.get("existante"):
            oeuvre[MARQUE_OEUVRE] = str(oeuvre["existante"])
            _nouvelles_versions(
                imp, oeuvre, [segment for segment in gardes if segment.get("oeuvre") == oeuvre.get("cle")],
                rejointe=oeuvre.get("cle") in rejointes,
            )  # fmt: skip
    return {**proposition, "oeuvres": oeuvres, "segments": segments}


def reporter_marque(source, cible, marque):
    """Garde dans la proposition contrôlée (services.verifier_proposition) la marque reçue avec elle."""
    try:
        cible[marque] = str(uuid_module.UUID(str(source[marque])))
    except (KeyError, ValueError):
        pass


def a_choisir(avant, apres):
    """
    Ce qu'il faut répondre quand « apres » (actualiser(avant)) remplacerait des parties que « avant » ne
    remplaçait pas : un message, ou None. La personne n'a pas pu voir ce choix.
    """
    for ancien, nouveau in zip(avant["segments"], apres["segments"], strict=True):
        if nouveau.get("remplace") and nouveau["remplace"] != ancien.get("remplace"):
            partie = Partie.objects.filter(uuid=nouveau["remplace"]).select_related("oeuvre", "instrument").first()
            return (
                f"« {partie} » vient d'être rangée par un autre fichier, et celui-ci contient la même partie : il n'a pas "
                "été rangé. Rouvrez sa page de vérification et répondez à « Nouvelle version d'une partie existante ? » : "
                "la remplacer, ou une partie de plus."
            )
    return None


def instruments_inconnus(proposition):
    """Vrai si une partie à ranger (d'une proposition à jour) porte un instrument qui n'est plus proposé."""
    return bool(_plus_proposes([segment for segment in proposition["segments"] if not segment.get("ecarte")]))


# ---------------------------------------------------------------------------
# Les trois mises à jour
# ---------------------------------------------------------------------------


def _plus_proposes(segments):
    """Les noms d'instruments de ces segments qui ne sont pas (ou plus) exactement ceux du dictionnaire."""
    noms = {segment["instrument"] for segment in segments if segment.get("instrument")}
    return noms - set(Instrument.objets_actifs.filter(actif=True, nom__in=noms).values_list("nom", flat=True)) if noms else noms


def _renommer_les_instruments(segments):
    anciens = _plus_proposes(segments)
    if not anciens:
        return
    connus = instruments.par_forme()
    for segment in segments:
        if segment.get("instrument") in anciens:
            instrument = connus.get(normalisation.normaliser(segment["instrument"]))
            if instrument is not None:
                segment["instrument"] = instrument.nom


def _rejoindre(imp, oeuvres):
    """
    Un sous-dossier par morceau, un fichier par instrument : tous sont analysés avant la première
    validation, et chacun propose donc de créer la même œuvre. Une « nouvelle » œuvre de même titre que celle
    créée ENTRE-TEMPS par un autre fichier du même dossier la rejoint au lieu d'en faire une seconde.
    Seulement pour les fichiers envoyés par Claude avec un dossier ; une œuvre qui existait déjà quand
    l'import est arrivé reste le choix de la personne, comme une œuvre qu'elle a détachée (MARQUE_OEUVRE).
    Renvoie les clés des œuvres rattachées ici.
    """
    from .models import Import

    dossier = (imp.nom_origine or "").rpartition("/")[0]
    libres = [oeuvre for oeuvre in oeuvres if not oeuvre.get("existante") and not oeuvre.get(MARQUE_OEUVRE)]
    if imp.source != Import.Source.CLAUDE or not dossier or not libres:
        return set()
    uuids = set()
    voisins = Import.objects.filter(
        source=Import.Source.CLAUDE, etat=Import.Etat.VALIDE, nom_origine__startswith=f"{dossier}/", valide_le__gte=imp.cree_le
    )
    for creees in voisins.exclude(pk=imp.pk).values_list("oeuvres", flat=True):
        uuids.update(uuid_module.UUID(str(valeur)) for valeur in creees or [])
    recentes = list(Oeuvre.objets_actifs.filter(uuid__in=uuids)) if uuids else []
    rejointes = set()
    for oeuvre in libres:
        memes = [recente for recente in recentes if meme_oeuvre(oeuvre, recente)]
        if len(memes) == 1:
            oeuvre["existante"] = str(memes[0].uuid)
            rejointes.add(oeuvre.get("cle"))
    return rejointes


def meme_oeuvre(proposee, oeuvre):
    """Même titre, et ni compositeur ni arrangeur différents (« oeuvre » : une Oeuvre, ou une autre œuvre proposée)."""

    def valeur(champ):
        return str((oeuvre.get(champ) if isinstance(oeuvre, dict) else getattr(oeuvre, champ)) or "")

    if normalisation.titre_tri(proposee.get("titre") or "") != normalisation.titre_tri(valeur("titre")):
        return False
    return all(
        not proposee.get(champ) or not valeur(champ) or indications.pareils(champ, str(proposee[champ]), valeur(champ))
        for champ in ("compositeur", "arrangeur")
    )


def _nouvelles_versions(imp, oeuvre, segments, *, rejointe):
    """
    Refait la question « nouvelle version d'une partie existante ? » là où sa réponse date : l'œuvre vient d'être
    rattachée, la partie à remplacer a déjà une nouvelle version, ou la même partie a été rangée depuis
    l'analyse. Une partie déjà là à l'analyse n'est pas reproposée : « une partie de plus » a pu être choisi.
    """
    depuis = imp.analyse_le or imp.cree_le
    for segment in segments:
        remplace, perime = segment.get("remplace"), False
        if remplace:
            perime = Partie.objets_actifs.filter(uuid=remplace, remplacee_par__isnull=False).exists()
        elif segment.get(MARQUE_PARTIE):
            continue  # vu, et « une partie de plus » choisi
        if not remplace or perime:
            candidate = rapprochement.partie_remplacee(oeuvre["existante"], segment)
            if candidate and (rejointe or perime or Partie.objects.filter(uuid=candidate, fichier__cree_le__gte=depuis).exists()):
                segment["remplace"] = candidate
        if segment.get("remplace"):
            segment[MARQUE_PARTIE] = str(segment["remplace"])
