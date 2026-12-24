"""
Accueil (web:accueil, architecture §8.3 et W1) : ce qu'il faut savoir, et ce qu'on ouvre, en arrivant.

- la prochaine setlist et ce qui lui manque (pendant les 7 jours qui précèdent la date), les derniers morceaux, les
  formations, les setlists d'après ;
- pour l'administrateur, seulement ce qui demande quelque chose : imports à vérifier, tâches en erreur, fichiers altérés ou
  manquants, tablette incomplète, sauvegarde trop vieille.
"""
import datetime
from collections import Counter

from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from bibliotheque import droits
from bibliotheque.models import Ensemble, Fichier, MorceauArchive, Oeuvre, Partie, Pupitre, Reglage, Repertoire, Tache

from .correspondances import Correspondances
from .recherche import NB_PARTIES, Resultats
from .setlists_etat import (
    comptes_concernes, elements_lisibles, est_cachee, etat_setlist, morceaux_pour, oeuvres_des_elements, se_lit,
    setlists_a_venir,
)  # fmt: skip

JOURS_ALERTE = 7
DERNIERS_AJOUTS = 5  # une rangée de pages (.une-rangee, pages.css)
PAGES_A_LA_UNE = 12
SETLISTS_A_VENIR = 6  # avec celle à la une
AGE_MAX_SAUVEGARDE = datetime.timedelta(hours=36)  # le NAS est éteint la nuit : un jour et demi de marge


def jour_texte(date, aujourd_hui=None):
    """« aujourd'hui », « demain », « samedi 14 mars » (« samedi 14 mars 2028 » une autre année)."""
    aujourd_hui = aujourd_hui or timezone.localdate()
    if date == aujourd_hui:
        return "aujourd'hui"
    if date == aujourd_hui + datetime.timedelta(days=1):
        return "demain"
    texte = date_format(date, "l j F" if date.year == aujourd_hui.year else "l j F Y")
    return texte


def quand(setlist, aujourd_hui=None, *, court=False):
    """
    « Ce soir, 20 h 30 », « Demain, 18 h », « Samedi 14 mars, 20 h 30 ». « court » : le jour du mois est écrit à côté
    (_jour.html), il reste « Samedi, 20 h 30 ». L'année ne se dit que si l'on pourrait s'y tromper.
    """
    if setlist.date is None:
        return ""
    aujourd_hui = aujourd_hui or timezone.localdate()
    texte = jour_texte(setlist.date, aujourd_hui)
    if texte == "aujourd'hui" and setlist.heure and setlist.heure.hour >= 18:
        texte = "ce soir"
    elif texte not in ("aujourd'hui", "demain"):
        cette_annee = setlist.date.year == aujourd_hui.year or 0 < (setlist.date - aujourd_hui).days < 330
        if cette_annee:
            texte = date_format(setlist.date, "l" if court else "l j F")
    texte = texte[:1].upper() + texte[1:]
    if setlist.heure:
        texte += f", {setlist.heure.hour}\u00a0h" + (f"\u00a0{setlist.heure.minute:02}" if setlist.heure.minute else "")
    return texte


def alertes_setlists(*, pour=None, aujourd_hui=None):
    """
    Pour chaque setlist des 7 prochains jours que voit « pour » (compte ou Regard ; None : toutes) : les
    comptes concernés à qui il manque une partie. Quelqu'un qui n'y joue pas n'est jamais cité.
    Renvoie [{"setlist", "compte", "nombre", "texte", "adresse"}].
    """
    aujourd_hui = aujourd_hui or timezone.localdate()
    regard = None if pour is None else droits.regard_de(pour)
    setlists = list(setlists_a_venir(JOURS_ALERTE, pour=regard, aujourd_hui=aujourd_hui))
    if not setlists:
        return []
    oeuvres = {}
    for setlist in setlists:
        oeuvres.update(oeuvres_des_elements(setlist.elements or []))
    correspondances = Correspondances(oeuvres.values())
    alertes = []
    for setlist in setlists:
        concernes = {compte.pk for compte in comptes_concernes(setlist)}
        etat = etat_setlist(setlist, pour=regard, correspondances=correspondances, avec_tablettes=False)
        for bilan in etat["comptes"]:
            if bilan["compte"].pk not in concernes:
                continue
            nombre = bilan["nb_manques"]
            if not nombre:
                continue
            compte = bilan["compte"]
            nom = getattr(getattr(compte, "profil", None), "nom_affiche", "") or compte.get_username()
            quand = jour_texte(setlist.date, aujourd_hui)
            alertes.append(
                {
                    "setlist": setlist,
                    "compte": compte,
                    "nombre": nombre,
                    "texte": f"{setlist.titre} ({quand}) : pas de partie pour {nom} sur {nombre} morceau{'x' if nombre > 1 else ''}",
                    "adresse": reverse("web:setlist", args=[setlist.uuid]),
                }
            )
    return alertes


def derniere_sauvegarde(maintenant=None):
    """{"date", "trop_vieille", "verifiee", "nombre"} d'après l'inventaire tenu par le worker, ou None."""
    from exploitation import sauvegardes

    maintenant = maintenant or timezone.now()
    try:
        inventaire = sauvegardes.inventaire()
    except Exception:  # noqa: BLE001 - un inventaire illisible ne doit pas casser l'accueil
        return None
    fichiers = inventaire.get("fichiers") or []
    if not fichiers:
        return {"date": None, "trop_vieille": True, "verifiee": None, "nombre": 0}
    derniere = fichiers[0]
    date = derniere.get("date")
    verification = derniere.get("verification") or {}
    return {
        "date": date,
        "trop_vieille": date is None or maintenant - date > AGE_MAX_SAUVEGARDE,
        "verifiee": verification.get("ok") if verification else None,
        "nombre": len(fichiers),
    }


def tablettes():
    from synchro.models import Appareil

    resultat = []
    for appareil in Appareil.objects.filter(actif=True).select_related("utilisateur__profil").order_by("nom"):
        etat = appareil.etat if isinstance(appareil.etat, dict) else {}
        manquants = 0
        for ligne in etat.get("setlists") or []:
            try:
                manquants += int((ligne or {}).get("manquants") or 0)
            except (TypeError, ValueError, AttributeError):
                continue
        resultat.append({"appareil": appareil, "manquants": manquants})
    return resultat


def presenter_formations(ensembles, utilisateur):
    """Pose sur chaque formation « mes_pupitres » (textes) et « nb_en_cours » (sans les morceaux que cette personne a archivés)."""
    pupitres = {}
    for pupitre in Pupitre.objets_actifs.filter(utilisateur=utilisateur).select_related("instrument"):
        pupitres.setdefault(pupitre.ensemble_id, []).append(str(pupitre))
    ranges = set(MorceauArchive.objets_actifs.filter(utilisateur=utilisateur).values_list("ensemble", "oeuvre"))
    en_cours = Counter(
        paire[0] for paire in Repertoire.objets_actifs.values_list("ensemble", "oeuvre") if paire not in ranges
    )
    for ensemble in ensembles:
        ensemble.mes_pupitres = pupitres.get(ensemble.pk, [])
        ensemble.nb_en_cours = en_cours[ensemble.pk]


def _ce_qu_on_joue(utilisateur, regard, alertes, aujourd_hui):
    """
    Le corps des deux accueils (_accueil.html) : la prochaine setlist et ses pages, celles d'après, les derniers morceaux
    ajoutés et les formations. Une setlist à qui il manque une partie y est toujours, même au-delà des premières.
    """
    vues = set(regard.visibles(Ensemble).filter(supprime=False).values_list("pk", flat=True))
    manques = {}
    for alerte in alertes:
        manques[alerte["setlist"].pk] = manques.get(alerte["setlist"].pk, 0) + alerte["nombre"]
    prochaines = []
    for setlist in setlists_a_venir(pour=regard, aujourd_hui=aujourd_hui).select_related("ensemble", "proprietaire__profil"):
        if len(prochaines) >= SETLISTS_A_VENIR and setlist.pk not in manques:
            continue
        setlist.formation = setlist.ensemble if setlist.ensemble_id in vues else None
        setlist.quand = quand(setlist, aujourd_hui, court=bool(prochaines))
        setlist.manques = manques.get(setlist.pk, 0)
        prochaines.append(setlist)
    if prochaines:
        prochaines[0].se_lit = se_lit(prochaines[0])
        prochaines[0].pages = pages_de(prochaines[0], utilisateur, regard)

    formations = list(regard.visibles(Ensemble).filter(supprime=False, archive=False).order_by("nom"))
    presenter_formations(formations, utilisateur)
    if regard.administrateur:
        formations = [e for e in formations if e.mes_pupitres or e.cree_par_id == utilisateur.pk] or formations
    formations.sort(key=lambda ensemble: not ensemble.mes_pupitres)  # celles où je joue d'abord
    derniers = regard.visibles(Oeuvre).filter(supprime=False).annotate(nb=NB_PARTIES).order_by("-id")[:DERNIERS_AJOUTS]
    return {
        "prochaines_setlists": prochaines,
        "formations": formations,
        "derniers_ajouts": Resultats(list(derniers), utilisateur)[:],
    }


def donnees_accueil(utilisateur):
    """
    L'accueil de l'administrateur : ce qui attend quelque chose de lui, puis ce qu'on joue. Ce qui va bien ne se dit pas
    (sauvegarde du jour, tablettes à jour) : les pages « Sauvegardes » et « Tablettes » sont là pour ça.
    """
    from importation.models import Import

    aujourd_hui = timezone.localdate()
    sauvegarde = derniere_sauvegarde()
    return {
        "imports_a_verifier": Import.objects.filter(etat=Import.Etat.A_VERIFIER).count(),
        "imports_en_erreur": Import.objects.filter(etat=Import.Etat.ERREUR).count(),
        "taches_en_erreur": Tache.objects.filter(etat=Tache.Etat.ERREUR).count(),
        "fichiers_manquants": Fichier.objects.filter(etat=Fichier.Etat.MANQUANT).count(),
        "fichiers_alteres": Fichier.objects.filter(etat=Fichier.Etat.ALTERE).count(),
        "tablettes_incompletes": [ligne for ligne in tablettes() if ligne["manquants"]],
        "sauvegarde": sauvegarde,
        "sauvegarde_a_voir": not sauvegarde or sauvegarde["trop_vieille"] or sauvegarde["verifiee"] is False,
        "alerte_disque": _alerte_disque(),
        "comptes_a_verifier": bool(Reglage.lire(Reglage.COMPTES_A_VERIFIER)),
    } | _ce_qu_on_joue(utilisateur, droits.Regard(utilisateur), alertes_setlists(aujourd_hui=aujourd_hui), aujourd_hui)


def pages_de(setlist, utilisateur, regard):
    """
    Les premiers morceaux d'une setlist, en petites pages numérotées : [{"numero", "titre", "partie", "page", "oeuvre", "tacet"}].
    « partie » est la mienne (objet Partie), ou None ; un morceau que je ne vois pas garde sa place, sans rien d'autre (§4.7).
    « page » est celle qu'on montre : la mienne ; si je ne joue rien dans cette setlist, la première de chaque morceau.
    """
    elements = elements_lisibles(setlist.elements, regard)
    oeuvres = oeuvres_des_elements(elements, regard)
    correspondances = Correspondances([oeuvre for oeuvre in oeuvres.values() if not est_cachee(oeuvre)])
    morceaux = morceaux_pour(utilisateur, elements, oeuvres=oeuvres, correspondances=correspondances, ensemble=setlist.ensemble)
    cles = {element["cle"]: element.get("oeuvre") for element in elements}
    pages = []
    for morceau in morceaux:
        if not morceau["numero"] or len(pages) == PAGES_A_LA_UNE:
            continue
        oeuvre = oeuvres.get(cles.get(morceau["cle"]))
        pages.append(
            {
                "numero": morceau["numero"],
                "titre": morceau["titre"],
                "partie": morceau["objet_partie"] if morceau["etat"] == "partie" else None,
                "page": morceau["objet_partie"] if morceau["etat"] == "partie" else None,
                "oeuvre": oeuvre if oeuvre is not None and not est_cachee(oeuvre) and not oeuvre.supprime else None,
                "tacet": morceau["etat"] == "tacet",
            }
        )
    if not any(page["partie"] or page["tacet"] for page in pages):
        premieres = {}
        citees = [page["oeuvre"].pk for page in pages if page["oeuvre"]]
        for partie in (
            Partie.objets_actifs.filter(oeuvre__in=citees, remplacee_par__isnull=True)
            .select_related("fichier", "instrument")
            .order_by("oeuvre_id", "ordre", "id")
        ):
            premieres.setdefault(partie.oeuvre_id, partie)
        for page in pages:
            page["page"] = premieres.get(page["oeuvre"].pk) if page["oeuvre"] else None
    return pages


def donnees_accueil_jeu(utilisateur):
    """
    L'accueil court du mode jeu. Un administrateur y trouve ce qu'il joue, pas ce que font les autres : les setlists de ses
    tablettes, et les formations où il a un pupitre ou qu'il a créées (toutes, s'il n'en a aucune).
    """
    aujourd_hui = timezone.localdate()
    regard = droits.Regard(utilisateur, tablette=True)
    alertes = [a for a in alertes_setlists(pour=regard, aujourd_hui=aujourd_hui) if a["compte"].pk == utilisateur.pk]
    return _ce_qu_on_joue(utilisateur, regard, alertes, aujourd_hui)


def _alerte_disque():
    """Disque du NAS presque plein, mesuré en direct (SFI-05) : None s'il reste de la place."""
    from exploitation.outils import alerte_disque

    return alerte_disque()
