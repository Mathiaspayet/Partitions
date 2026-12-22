"""
Ce que la page d'une setlist (et le livret, le tableau de bord, la feuille) savent d'elle (§8.3).

Pour chaque élément (§5.4) et pour chacun des deux comptes : la partie trouvée (§7.2, dans le
contexte de la formation de la setlist), ou « tacet », « pas de partie »... avec les mêmes états et
motifs que la tablette (bibliotheque.navigation.preparer_setlist) ; les manques de chaque compte ;
la durée totale et cumulée (somme des duree_secondes) ; l'état de chaque tablette (Appareil.etat).
"""
import datetime

from django.contrib.auth import get_user_model
from django.utils import timezone

from bibliotheque import navigation
from bibliotheque.models import Fichier, Oeuvre, Setlist

from .correspondances import TACET, Correspondances

# États d'un élément pour un compte, tels que la tablette les nomme (contrats/setlist.json).
ETATS_MANQUE = ("sans_partie", "fichier_manquant")
CLASSES_ETAT = {
    "partie": "succes",
    "tacet": "",
    "sans_partie": "attention",
    "fichier_manquant": "danger",
    "corbeille": "attention",
    "supprimee": "danger",
    "recue_absente": "attention",
}


def comptes():
    """Les comptes (deux au plus), dans l'ordre de création, avec leur profil."""
    return list(get_user_model().objects.filter(is_active=True).select_related("profil").order_by("pk"))


def oeuvres_des_elements(elements):
    """{uuid texte: Oeuvre} des œuvres citées (à la corbeille comprises ; les purgées manquent)."""
    uuids = {element.get("oeuvre") for element in elements if element.get("type") == "oeuvre" and element.get("oeuvre")}
    return {str(oeuvre.uuid): oeuvre for oeuvre in Oeuvre.objects.filter(uuid__in=uuids)}


def morceaux_pour(compte, elements, *, oeuvres, correspondances, ensemble):
    """navigation.preparer_setlist() vu du serveur pour un compte (un PDF « disponible » = présent sur le NAS)."""
    ma_partie, parties = {}, {}
    for uuid_oeuvre, oeuvre in oeuvres.items():
        trouvee = correspondances.partie(compte, oeuvre, ensemble)
        if trouvee is None or trouvee == TACET:
            ma_partie[uuid_oeuvre] = trouvee
            continue
        ma_partie[uuid_oeuvre] = str(trouvee.uuid)
        parties[str(trouvee.uuid)] = {
            "libelle": trouvee.libelle_affiche,
            "nb_pages": trouvee.fichier.nb_pages,
            "ordre_lecture": trouvee.ordre_lecture,
            "disponible": trouvee.fichier.etat == Fichier.Etat.OK,
            "objet": trouvee,
        }
    morceaux = navigation.preparer_setlist(
        elements,
        oeuvres={u: {"titre": o.titre, "supprime": o.supprime} for u, o in oeuvres.items()},
        ma_partie=ma_partie,
        parties=parties,
        recues={},
    )
    for morceau in morceaux:
        morceau["objet_partie"] = parties.get(morceau["partie"], {}).get("objet") if morceau["partie"] else None
    return morceaux


def _etat_tablettes(setlist):
    from synchro.models import Appareil

    tablettes = []
    for appareil in Appareil.objects.filter(actif=True).select_related("utilisateur__profil").order_by("nom"):
        etat = appareil.etat if isinstance(appareil.etat, dict) else {}
        ligne = next(
            (s for s in etat.get("setlists") or [] if isinstance(s, dict) and s.get("uuid") == str(setlist.uuid)),
            None,
        )
        if ligne is None:
            statut, texte = "inconnu", "pas encore synchronisée" if appareil.derniere_synchro_reussie is None else "pas encore vue par la tablette"
        else:
            try:
                manquants = int(ligne.get("manquants") or 0)
            except (TypeError, ValueError):
                manquants = 0
            if manquants:
                statut, texte = "manquants", f"{manquants} fichier{'s' if manquants > 1 else ''} manquant{'s' if manquants > 1 else ''}"
            else:
                statut, texte = "prete", "prête"
        tablettes.append({"appareil": appareil, "statut": statut, "texte": texte})
    return tablettes


def etat_setlist(setlist, *, correspondances=None, avec_tablettes=True):
    """
    Tout ce que la page d'une setlist affiche. Renvoie un dictionnaire :
    - elements : un dictionnaire par élément (cle, type, numero, titre, oeuvre, note, enchainer,
      duree, cumul, comptes = [{compte, etat, motif, partie, libelle, classe}]) ;
    - comptes : [{compte, manques (titres), nb_manques, tacets}] ;
    - duree_totale, nb_sans_duree, tablettes.
    """
    elements = list(setlist.elements or [])
    oeuvres = oeuvres_des_elements(elements)
    if correspondances is None:
        correspondances = Correspondances(oeuvres.values())
    # Contexte du §7.2 : la formation de la setlist (même à la corbeille), sinon aucun.
    ensemble = setlist.ensemble if setlist.ensemble_id else None

    liste_comptes = comptes()
    par_compte = [
        morceaux_pour(compte, elements, oeuvres=oeuvres, correspondances=correspondances, ensemble=ensemble)
        for compte in liste_comptes
    ]
    connus = [element for element in elements if element.get("type") in ("oeuvre", "fichier", "pause", "texte")]

    lignes, cumul, sans_duree = [], 0, 0
    for index, element in enumerate(connus):
        oeuvre = oeuvres.get(element.get("oeuvre")) if element.get("type") == "oeuvre" else None
        duree = oeuvre.duree_secondes if oeuvre is not None and oeuvre.duree_secondes else None
        if element.get("type") == "oeuvre":
            if duree:
                cumul += duree
            else:
                sans_duree += 1
        premier = par_compte[0][index] if par_compte else navigation.preparer_setlist(
            [element], oeuvres={}, ma_partie={}, parties={}, recues={}
        )[0]
        ligne = {
            "cle": element["cle"],
            "type": element["type"],
            "numero": premier["numero"],
            "total": premier["total"],
            "titre": premier["titre"] if element["type"] != "oeuvre" or oeuvre is not None else navigation.TITRE_SUPPRIMEE,
            "oeuvre": oeuvre,
            "oeuvre_etat": "supprimee" if element["type"] == "oeuvre" and oeuvre is None else ("corbeille" if oeuvre is not None and oeuvre.supprime else ""),
            "note": element.get("note") or "",
            "enchainer": bool(element.get("enchainer")),
            "texte": element.get("texte") or "",
            "import": element.get("import"),
            "duree": duree,
            "cumul": cumul if element.get("type") == "oeuvre" else None,
            "comptes": [],
        }
        if element["type"] in ("oeuvre", "fichier"):
            for compte, morceaux in zip(liste_comptes, par_compte, strict=True):
                morceau = morceaux[index]
                ligne["comptes"].append(
                    {
                        "compte": compte,
                        "etat": morceau["etat"],
                        "motif": morceau["motif"],
                        "partie": morceau["objet_partie"],
                        "libelle": morceau["libelle"],
                        "classe": CLASSES_ETAT.get(morceau["etat"], ""),
                    }
                )
        lignes.append(ligne)

    bilan_comptes = []
    for compte, morceaux in zip(liste_comptes, par_compte, strict=True):
        manques = [m for m in morceaux if m["etat"] in ETATS_MANQUE]
        bilan_comptes.append(
            {
                "compte": compte,
                "manques": manques,
                "nb_manques": len(manques),
                "tacets": sum(1 for m in morceaux if m["etat"] == "tacet"),
                "morceaux": morceaux,
            }
        )
    return {
        "setlist": setlist,
        "elements": lignes,
        "comptes": bilan_comptes,
        "duree_totale": cumul,
        "nb_sans_duree": sans_duree,
        "nb_morceaux": sum(1 for ligne in lignes if ligne["type"] in navigation.NUMEROTES),
        "tablettes": _etat_tablettes(setlist) if avec_tablettes else [],
    }


def setlists_a_venir(jours=None, *, aujourd_hui=None):
    """Setlists actives datées d'aujourd'hui ou plus tard (dans les « jours » qui viennent si donné)."""
    aujourd_hui = aujourd_hui or timezone.localdate()
    setlists = Setlist.objets_actifs.filter(date__gte=aujourd_hui).select_related("ensemble").order_by("date", "heure", "titre")
    if jours is not None:
        setlists = setlists.filter(date__lte=aujourd_hui + datetime.timedelta(days=jours))
    return setlists
