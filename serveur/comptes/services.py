"""
Changer un compte (architecture §4.4) : rôle, activité, formations visibles, partage des annotations.

changer_compte() est la seule fonction qui écrit ces quatre réglages : la page Comptes, la page d'une
formation et la commande de secours passent par elle. Un compte n'est jamais effacé : on le désactive, ses
partitions et ses annotations restent.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q

from bibliotheque import droits, historique, pertes
from bibliotheque.models import Ensemble
from connecteur.acces import fermer_les_acces

from .models import EtatCompte


class ChangementRefuse(ValueError):
    """Le compte ne peut pas être changé ainsi ; le message, en français, dit pourquoi et quoi faire."""


def nom_compte(compte):
    profil = getattr(compte, "profil", None)
    return getattr(profil, "nom_affiche", "") or compte.get_username()


def administrateurs_actifs():
    return get_user_model().objects.filter(is_active=True, etat_compte__administrateur=True)


def changer_compte(compte, *, par, administrateur=None, actif=None, formations=None, partage_avec=None, via="web"):
    """
    Change ce qui est donné (None : ne pas toucher) et renvoie la liste des phrases qui disent ce qui a
    changé (vide : rien). Tout ou rien, dans une transaction.

    - par : l'administrateur qui agit, ou None pour la commande de secours ;
    - formations : toutes les formations cochées (celles à la corbeille gardent leur case) ;
    - partage_avec : tous les comptes en partage ; le partage est toujours dans les deux sens.

    Refuse (ChangementRefuse) de laisser l'appli sans administrateur actif, et de changer son propre rôle ou sa
    propre activité. Rétrograder sans donner « formations » garde les cases et ajoute les formations où la
    personne a un pupitre et celles qu'elle a créées : elle ne se retrouve jamais devant une page vide.
    Un compte qui n'est plus administrateur, ou plus actif, perd ses accès Claude.
    """
    if par is not None and not droits.est_administrateur(par):
        raise droits.ActionInterdite("Seul un administrateur peut changer un compte.")
    with transaction.atomic():
        compte = get_user_model().objects.select_related("profil").get(pk=compte.pk)
        etat = EtatCompte.de(compte)
        change_role = administrateur is not None and bool(administrateur) != etat.administrateur
        change_activite = actif is not None and bool(actif) != compte.is_active
        if par is not None and par.pk == compte.pk:
            if change_role:
                raise ChangementRefuse("Vous ne pouvez pas changer votre propre rôle : demandez-le à un autre administrateur.")
            if change_activite:
                raise ChangementRefuse(
                    "Vous ne pouvez pas désactiver votre propre compte : demandez-le à un autre administrateur."
                )
        phrases = []
        gagnes, perdus = [], []
        with droits.suivre_ses_setlists(etat, _partage_qui_change(etat, partage_avec)):
            if change_role:
                etat.administrateur = bool(administrateur)
                etat.save(update_fields=["administrateur"])
                phrases.append("devient administrateur" if etat.administrateur else "devient utilisateur")
                if not etat.administrateur and formations is None:
                    formations = _formations_a_garder(compte, etat)
            if change_activite:
                compte.is_active = bool(actif)
                compte.save(update_fields=["is_active"])
                phrases.append("est réactivé" if compte.is_active else "est désactivé")
            if (change_role or change_activite) and not administrateurs_actifs().exists():
                raise ChangementRefuse(
                    "Il faut toujours au moins un administrateur actif : donnez d'abord ce rôle à un autre compte."
                )

            ouvertes, fermees = _changer_les_formations(etat, formations) if formations is not None else ([], [])
            if partage_avec is not None:
                gagnes, perdus = _changer_le_partage(etat, partage_avec)
        phrases += [f"voit la formation « {ensemble.nom} »" for ensemble in ouvertes]
        phrases += [f"ne voit plus la formation « {ensemble.nom} »" for ensemble in fermees]
        phrases += [f"partage ses annotations avec {nom_compte(autre.utilisateur)}" for autre in gagnes]
        phrases += [f"ne partage plus ses annotations avec {nom_compte(autre.utilisateur)}" for autre in perdus]
        if not phrases:
            return []

        # Un administrateur voyait déjà toutes les formations : ses cases ne changent rien à ses tablettes.
        if change_role or gagnes or perdus or ((ouvertes or fermees) and not etat.administrateur):
            droits.relever_les_droits(etat)
        for autre in (*gagnes, *perdus):
            droits.relever_les_droits(autre)
        if (change_role or change_activite) and not (etat.administrateur and compte.is_active):
            if fermer_les_acces(compte):
                phrases.append("n'est plus relié à Claude")
        historique.tracer(
            "changer_compte",
            compte.profil,
            par=par,
            via=via,
            resume=f"Compte de {nom_compte(compte)} : {', '.join(phrases)}.",
            details={"administrateur": etat.administrateur, "actif": compte.is_active},
        )
    return phrases


def changer_avec_confirmation(demandes, *, par, confirme):
    """
    changer_compte() pour chaque demande [(compte, {réglages})], tout ou rien. Retirer un accès la veille d'un concert
    viderait une tablette de ses morceaux, celle de ce compte ou celle d'un autre (bibliotheque.pertes) : on le montre
    d'abord.

    Renvoie (changements, pertes) : [(compte, [phrases])] et [Perte]. S'il y a des pertes, rien n'est écrit : à
    redemander avec confirme=True après l'accord de la personne.
    """
    def changer():
        changements = [(compte, changer_compte(compte, par=par, **reglages)) for compte, reglages in demandes]
        return [(compte, phrases) for compte, phrases in changements if phrases]

    return pertes.essayer(changer, par=par, confirme=confirme)


def _formations_a_garder(compte, etat):
    return Ensemble.objets_actifs.filter(
        Q(pk__in=etat.formations.values("pk"))
        | Q(cree_par=compte)
        | Q(pupitres__utilisateur=compte, pupitres__supprime=False)
    ).distinct()


def _changer_les_formations(etat, formations):
    """([ouvertes], [fermées]), par ordre de nom ; une formation à la corbeille garde sa case."""
    voulues = {ensemble.pk for ensemble in formations if not ensemble.supprime}
    actuelles = set(etat.formations.filter(supprime=False).values_list("pk", flat=True))
    etat.formations.add(*(voulues - actuelles))
    etat.formations.remove(*(actuelles - voulues))
    par_pk = {ensemble.pk: ensemble for ensemble in Ensemble.objects.filter(pk__in=voulues ^ actuelles).order_by("nom")}
    return (
        [ensemble for pk, ensemble in par_pk.items() if pk in voulues],
        [ensemble for pk, ensemble in par_pk.items() if pk in actuelles],
    )


def _partage_qui_change(etat, comptes):
    """Les comptes (pk) ajoutés au partage de celui-ci, ou retirés ; aucun si comptes vaut None (ne pas y toucher)."""
    if comptes is None:
        return set()
    voulus = {compte.pk for compte in comptes if compte.pk != etat.utilisateur_id}
    return voulus ^ set(etat.partage_avec.values_list("utilisateur_id", flat=True))


def _changer_le_partage(etat, comptes):
    """([EtatCompte ajoutés], [EtatCompte retirés]) ; Django écrit les deux sens du partage."""
    voulus = {EtatCompte.de(compte).pk for compte in comptes if compte.pk != etat.utilisateur_id}
    actuels = set(etat.partage_avec.values_list("pk", flat=True))
    etat.partage_avec.add(*(voulus - actuels))
    etat.partage_avec.remove(*(actuels - voulus))
    changes = list(EtatCompte.objects.filter(pk__in=voulus ^ actuels).select_related("utilisateur__profil").order_by("utilisateur_id"))
    return [e for e in changes if e.pk in voulus], [e for e in changes if e.pk in actuels]
