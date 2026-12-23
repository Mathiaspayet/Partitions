"""
Outil « couper_pages_doubles » (architecture §5.6.8, §14) : les feuilles où deux pages sont côte à côte
deviennent deux pages. Le travail est celui du site (importation/pages_doubles.py), fait par le worker.
"""
from bibliotheque import transposition
from bibliotheque.models import Fichier, Partie, Tache

from .mcp_outils import BOOLEEN, UUID, VIA, ErreurOutil, _oeuvre, _partie, outil

SUITE = "Fait par le worker en quelques secondes : relire voir_oeuvre (« pages_doubles ») pour le résultat."


def _ligne(partie):
    return {"uuid": str(partie.uuid), "libelle": partie.libelle_affiche, "feuilles": partie.fichier.nb_pages}


def _parties_nommees(oeuvre, valeurs):
    """Les parties demandées qui peuvent être coupées, et les autres avec la raison."""
    prets, refusees = [], []
    for valeur in dict.fromkeys(valeurs):
        partie = _partie(valeur)
        if partie.oeuvre_id != oeuvre.pk:
            raise ErreurOutil(f"« {partie} » n'est pas une partie de « {oeuvre.titre} » : voir_oeuvre donne ses parties.")
        raison = None
        if partie.supprime:
            raison = "à la corbeille : la restaurer d'abord sur le site"
        elif partie.remplacee_par_id is not None:
            raison = "ancienne version : donner la version actuelle (voir_oeuvre)"
        elif transposition.est_coupee(partie.pages):
            raison = "déjà coupée"
        elif partie.fichier.etat != Fichier.Etat.OK:
            raison = f"PDF {partie.fichier.get_etat_display().lower()} sur le NAS (page État)"
        if raison:
            refusees.append({"uuid": str(partie.uuid), "libelle": partie.libelle_affiche, "raison": raison})
        else:
            prets.append(partie)
    return prets, refusees


@outil(
    "couper_pages_doubles",
    "Couper les pages doubles en deux",
    "Pour des partitions au format A3 avec deux pages côte à côte sur chaque feuille : chaque feuille devient deux "
    "pages A4, dans une nouvelle version de la partie (sans perte ; l'ancienne reste, les annotations de chacun, "
    "l'ordre de lecture et les réglages suivent ; une moitié blanche n'est pas gardée). Sans « parties » : toutes "
    "celles de l'œuvre où l'appli a reconnu des pages doubles. « parties » : seulement celles-là, même si l'appli n'y "
    "a pas reconnu de page double (regarder d'abord avec voir_page que ce sont bien deux pages côte à côte, et pas une "
    "seule page en largeur). Au-delà d'une partie, le premier appel ne fait rien et répond ce qu'il ferait "
    "(a_confirmer) : le montrer à la personne, puis rappeler avec confirmer=true seulement après son accord. Une "
    "partition encore dans Import : « couper » = true dans son segment (corriger_import).",
    {
        "oeuvre": {**UUID, "description": "uuid de l'œuvre."},
        "parties": {"type": "array", "items": {"type": "string"}, "description": "uuid des parties à couper (facultatif)."},
        "confirmer": {**BOOLEEN, "description": "Accord explicite de la personne, obligatoire au-delà d'une partie."},
    },
    requis=["oeuvre"],
)
def couper_pages_doubles(utilisateur, oeuvre, parties=None, confirmer=False):
    from importation import pages_doubles

    objet = _oeuvre(oeuvre)
    if objet.supprime:
        raise ErreurOutil(f"« {objet.titre} » est à la corbeille : la restaurer d'abord sur le site.")
    refusees = []
    if parties:
        prets, refusees = _parties_nommees(objet, parties)
    else:
        prets = pages_doubles.a_couper(objet)
    if not prets:
        reponse = {"fait": "Rien à couper."}
        if refusees:
            reponse["refusees"] = refusees
        elif Partie.objets_actifs.filter(oeuvre=objet, remplacee_par__isnull=True).exists():
            reponse["remarque"] = (
                "Aucune page double reconnue dans les parties actuelles (ou déjà coupées). Si la personne en voit une, "
                "la regarder avec voir_page puis rappeler avec « parties »."
            )
        return reponse
    if len(prets) > 1 and not confirmer:
        return {
            "a_confirmer": True,
            "fait": "Rien n'a été fait.",
            "consigne": (
                "Montrer ce résumé à la personne. Après son accord explicite seulement, rappeler couper_pages_doubles "
                "avec les mêmes paramètres et confirmer=true."
            ),
            "oeuvre": objet.titre,
            "parties": [_ligne(partie) for partie in prets],
            **({"refusees": refusees} if refusees else {}),
        }
    tache = pages_doubles.demander(objet, prets, par=utilisateur, via=VIA, nommees=bool(parties))
    quoi = f"de « {prets[0].libelle_affiche} »" if len(prets) == 1 else f"de {len(prets)} parties"
    return {
        "fait": f"Découpe des pages doubles {quoi} (« {objet.titre} ») confiée au worker.",
        "tache": tache.pk,
        "parties": [_ligne(partie) for partie in prets],
        **({"refusees": refusees} if refusees else {}),
        "suite": SUITE,
    }


def etat_pour_fiche(oeuvre, courantes):
    """Ce que voir_oeuvre dit des pages doubles : la dernière découpe et les parties à couper, ou None."""
    from importation import pages_doubles

    resultat = {}
    tache = pages_doubles.en_cours(oeuvre) or pages_doubles.taches_de(oeuvre).first()
    if tache is not None:
        resultat["decoupe"] = {"etat": tache.get_etat_display(), "message": tache.message or None}
    if tache is None or tache.etat in (Tache.Etat.TERMINEE, Tache.Etat.ERREUR):
        doubles = pages_doubles.a_couper(oeuvre, courantes)
        if doubles:
            resultat["a_couper"] = [partie.libelle_affiche for partie in doubles]
            resultat["remarque"] = (
                "Deux pages côte à côte sur chaque feuille : proposer à la personne de les couper en deux "
                "(couper_pages_doubles)."
            )
    return resultat or None
