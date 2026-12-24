"""
Ce que la page d'une setlist (et le livret, le tableau de bord, la feuille) savent d'elle (§8.3).

Pour chaque élément (§5.4) et pour chaque compte concerné : la partie trouvée (§7.2, dans le
contexte de la formation de la setlist), ou « tacet », « pas de partie »... avec les mêmes états et
motifs que la tablette (bibliotheque.navigation.preparer_setlist) ; les manques de chaque compte ;
la durée totale et cumulée (somme des duree_secondes) ; l'état de chaque tablette (Appareil.etat).

Les comptes « concernés » par une setlist : les membres de sa formation (un pupitre actif) ; sans
formation, son propriétaire ; sans propriétaire, tous les comptes. Quelqu'un qui ne joue pas dans cette
formation n'est jamais compté comme « sans partie ».

Une setlist que je vois peut citer un morceau, ou une partition reçue, que je ne vois pas (§4.7) : il y garde
sa place et sa note, sous le titre « Pas dans vos groupes ». Rien d'autre n'en est montré, nulle part (page,
lecteur, livret, feuille).
"""
import datetime

from django.contrib.auth import get_user_model
from django.utils import timezone

from bibliotheque import droits, navigation
from bibliotheque.models import Fichier, Oeuvre, Pupitre, Setlist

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


TITRE_CACHEE = droits.TITRE_CACHEE

# Les éléments que le lecteur sait montrer (navigation.preparer_setlist ignore les autres).
TYPES_CONNUS = ("oeuvre", "fichier", "pause", "texte")


def se_lit(setlist):
    """Au moins un élément à montrer ; sinon, pas de bouton « Lire » : le lecteur n'aurait rien à ouvrir."""
    return any(element.get("type") in TYPES_CONNUS for element in setlist.elements or [])


def comptes():
    """Les comptes actifs, dans l'ordre de création, avec leur profil."""
    return list(get_user_model().objects.filter(is_active=True).select_related("profil").order_by("pk"))


def comptes_concernes(setlist, tous=None):
    """Les comptes dont on cherche la partie pour cette setlist (voir l'en-tête du module)."""
    tous = comptes() if tous is None else tous
    if setlist.ensemble_id:
        membres = set(
            Pupitre.objets_actifs.filter(ensemble_id=setlist.ensemble_id).values_list("utilisateur_id", flat=True)
        )
        return [compte for compte in tous if compte.pk in membres]
    if setlist.proprietaire_id:
        return [compte for compte in tous if compte.pk == setlist.proprietaire_id]
    return tous


def trier(oeuvres, regard):
    """
    Ces œuvres (QuerySet, corbeille comprise) pour ce Regard : (celles qu'il voit, celles qu'il ne voit pas).
    Une œuvre cachée ET à la corbeille n'est dans aucune des deux listes : pour lui, elle est supprimée.
    """
    toutes = list(oeuvres)
    if regard is None or regard.administrateur:
        return toutes, []
    vues = set(regard.visibles(Oeuvre).filter(pk__in=[o.pk for o in toutes]).values_list("pk", flat=True))
    return [o for o in toutes if o.pk in vues], [o for o in toutes if o.pk not in vues and not o.supprime]


def est_cachee(oeuvre):
    return oeuvre is not None and oeuvre.pk is None


def elements_lisibles(elements, regard=None):
    """Les éléments d'une setlist, sans le titre d'une partition reçue que « regard » ne voit pas."""
    return list(elements or []) if regard is None else regard.elements_lisibles(elements)


def oeuvres_des_elements(elements, regard=None):
    """
    {uuid texte: Oeuvre} des œuvres citées (à la corbeille comprises ; les purgées manquent). Celles que
    « regard » ne voit pas y sont remplacées par une fiche vide, au titre « Pas dans vos groupes » (est_cachee).
    """
    uuids = {element.get("oeuvre") for element in elements if element.get("type") == "oeuvre" and element.get("oeuvre")}
    vues, cachees = trier(Oeuvre.objects.filter(uuid__in=uuids), regard)
    return {str(o.uuid): o for o in vues} | {str(o.uuid): Oeuvre(uuid=o.uuid, titre=TITRE_CACHEE) for o in cachees}


def morceaux_pour(compte, elements, *, oeuvres, correspondances, ensemble):
    """navigation.preparer_setlist() vu du serveur pour un compte (un PDF « disponible » = présent sur le NAS)."""
    ma_partie, parties = {}, {}
    for uuid_oeuvre, oeuvre in oeuvres.items():
        trouvee = None if est_cachee(oeuvre) else correspondances.partie(compte, oeuvre, ensemble)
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


def _etat_tablettes(setlist, regard):
    """Les tablettes que « regard » voit, et où cette setlist arrive (inutile d'attendre les autres)."""
    from synchro.models import Appareil

    appareils = Appareil.objects if regard is None else regard.visibles(Appareil)
    recue, tablettes = {}, []
    for appareil in appareils.filter(actif=True).select_related("utilisateur__profil").order_by("nom"):
        compte = appareil.utilisateur
        if compte.pk not in recue:
            recue[compte.pk] = droits.est_visible(compte, setlist, tablette=True)
        if not recue[compte.pk]:
            continue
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


def etat_setlist(setlist, *, pour=None, correspondances=None, avec_tablettes=True):
    """
    Tout ce que la page d'une setlist affiche à « pour » (compte ou Regard ; None : sans rien cacher) : les
    comptes concernés qu'il voit, ou lui-même s'il n'y en a aucun. Renvoie un dictionnaire :
    - elements : un dictionnaire par élément (cle, type, numero, titre, oeuvre, note, enchainer,
      duree, depuis_le_debut, comptes = [{compte, etat, motif, partie, libelle, classe, sans_pupitre}]) ;
      depuis_le_debut : durée cumulée, sur chaque pause et sur le dernier morceau avant elle ; None ailleurs ;
      au_moins : un morceau d'avant n'a pas de durée, elle est plus longue que ça ;
    - comptes : [{compte, manques (titres), nb_manques, tacets, sans_pupitre}] ; sans_pupitre : aucun pupitre dans
      cette formation (nulle part, sans formation) : c'est son instrument qui manque, pas ses parties ;
    - duree_totale, nb_sans_duree, tablettes.
    """
    regard = None if pour is None else droits.regard_de(pour)
    elements = elements_lisibles(setlist.elements, regard)
    oeuvres = oeuvres_des_elements(elements, regard)
    if correspondances is None:
        correspondances = Correspondances([oeuvre for oeuvre in oeuvres.values() if not est_cachee(oeuvre)])
    # Contexte du §7.2 : la formation de la setlist (même à la corbeille), sinon aucun.
    ensemble = setlist.ensemble if setlist.ensemble_id else None

    liste_comptes = comptes_concernes(setlist)
    if regard is not None:
        if not regard.administrateur:
            liste_comptes = [compte for compte in liste_comptes if compte.pk in regard.cercle]
        liste_comptes = liste_comptes or [compte for compte in comptes() if compte.pk == regard.moi]
    par_compte = [
        morceaux_pour(compte, elements, oeuvres=oeuvres, correspondances=correspondances, ensemble=ensemble)
        for compte in liste_comptes
    ]
    pupitres = Pupitre.objets_actifs.filter(utilisateur__in=liste_comptes)
    if ensemble is not None:
        pupitres = pupitres.filter(ensemble=ensemble)
    avec_pupitre = set(pupitres.values_list("utilisateur_id", flat=True))
    connus = [element for element in elements if element.get("type") in TYPES_CONNUS]

    lignes, cumul, sans_duree = [], 0, 0
    dernier, au_moins = None, False  # dernier : le dernier morceau depuis la pause précédente
    for index, element in enumerate(connus):
        oeuvre = oeuvres.get(element.get("oeuvre")) if element.get("type") == "oeuvre" else None
        duree = oeuvre.duree_secondes if oeuvre is not None and oeuvre.duree_secondes else None
        if element.get("type") == "oeuvre":
            if duree:
                cumul += duree
            else:
                sans_duree += 1
        au_moins = au_moins or (element["type"] in navigation.NUMEROTES and not duree)
        premier = par_compte[0][index] if par_compte else navigation.preparer_setlist(
            [element], oeuvres={}, ma_partie={}, parties={}, recues={}
        )[0]
        ligne = {
            "cle": element["cle"],
            "type": element["type"],
            "numero": premier["numero"],
            "total": premier["total"],
            "titre": premier["titre"] if element["type"] != "oeuvre" or oeuvre is not None else navigation.TITRE_SUPPRIMEE,
            "oeuvre": None if est_cachee(oeuvre) else oeuvre,
            "oeuvre_etat": _etat_oeuvre(oeuvre) if element["type"] == "oeuvre" else "",
            "note": element.get("note") or "",
            "enchainer": bool(element.get("enchainer")),
            "texte": element.get("texte") or "",
            "import": element.get("import"),
            "duree": duree,
            "depuis_le_debut": (cumul or None) if element["type"] == "pause" else None,
            "au_moins": au_moins,
            "comptes": [],
        }
        if element["type"] in ("oeuvre", "fichier") and not est_cachee(oeuvre):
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
                        "sans_pupitre": compte.pk not in avec_pupitre,
                    }
                )
        if element["type"] == "pause":
            # Au premier morceau, sa durée le dit déjà.
            if dernier is not None and dernier["duree"] and dernier["duree"] != cumul:
                dernier["depuis_le_debut"] = cumul
            dernier = None
        elif element["type"] == "oeuvre":
            dernier = ligne
        lignes.append(ligne)

    bilan_comptes = []
    for compte, morceaux in zip(liste_comptes, par_compte, strict=True):
        manques = [
            m for m, element in zip(morceaux, connus, strict=True)
            if m["etat"] in ETATS_MANQUE and not est_cachee(oeuvres.get(element.get("oeuvre")))
        ]
        bilan_comptes.append(
            {
                "compte": compte,
                "manques": manques,
                "nb_manques": len(manques),
                "tacets": sum(1 for m in morceaux if m["etat"] == "tacet"),
                "sans_pupitre": compte.pk not in avec_pupitre,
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
        "tablettes": _etat_tablettes(setlist, regard) if avec_tablettes else [],
    }


def _etat_oeuvre(oeuvre):
    if oeuvre is None:
        return "supprimee"
    return "cachee" if est_cachee(oeuvre) else ("corbeille" if oeuvre.supprime else "")


def setlists_a_venir(jours=None, *, pour=None, aujourd_hui=None):
    """
    Setlists actives datées d'aujourd'hui ou plus tard (dans les « jours » qui viennent si donné), parmi
    celles que « pour » (compte ou Regard) voit ; None : toutes.
    """
    aujourd_hui = aujourd_hui or timezone.localdate()
    setlists = Setlist.objets_actifs.all()
    if pour is not None:
        setlists = droits.regard_de(pour).visibles(Setlist).filter(supprime=False)
    setlists = setlists.filter(date__gte=aujourd_hui).select_related("ensemble").order_by("date", "heure", "titre")
    if jours is not None:
        setlists = setlists.filter(date__lte=aujourd_hui + datetime.timedelta(days=jours))
    return setlists
