"""
Les droits (architecture §4.7) : le seul endroit qui décide qui voit quoi et qui supprime quoi.

Deux rôles, dans comptes.EtatCompte (compte sans cette ligne : simple utilisateur sans formation) :
- un ADMINISTRATEUR voit et gère tout, sauf les objets personnels (annotations, favoris, choix de partie,
  lectures, morceaux archivés) des comptes qui ne partagent pas avec lui ;
- un UTILISATEUR voit les formations cochées pour lui, ce qu'elles jouent et ce qu'il a ajouté ; il ne
  supprime que ce qu'il a ajouté. Corriger la fiche d'un morceau qu'il voit lui reste permis.

    droits.visibles(compte, Oeuvre).filter(supprime=False)     # ce que ce compte voit (corbeille comprise)
    droits.verifier_suppression(compte, partie)                # lève ActionInterdite, message en français
    regard = droits.Regard(compte)                             # plusieurs questions d'affilée : lit une seule fois

Les droits viennent du rôle, jamais du « mode jeu » ni d'un bouton masqué. Ce module lit les comptes
sans importer l'appli comptes ; le rôle, les cases et le partage se changent par comptes.services.
"""
from contextlib import contextmanager
from functools import cached_property, wraps

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q

from . import revisions
from .models import (
    Annotation,
    ChoixPartie,
    Ensemble,
    Favori,
    Fichier,
    Historique,
    Instrument,
    Lecture,
    MorceauArchive,
    Oeuvre,
    Partie,
    Profil,
    Pupitre,
    Repertoire,
    Setlist,
)

# À chacun : visibles dans le cercle de partage seulement, même pour un administrateur. Chacun avec ce qu'il désigne.
CIBLES = {
    Annotation: {"partie": Partie},
    ChoixPartie: {"oeuvre": Oeuvre, "ensemble": Ensemble},
    Favori: {"oeuvre": Oeuvre},
    Lecture: {"partie": Partie},
    MorceauArchive: {"ensemble": Ensemble, "oeuvre": Oeuvre},
}
PERSONNELS = tuple(CIBLES)

TITRE_CACHEE = "Pas dans vos groupes"  # un morceau, ou une partition reçue, qu'on ne voit pas dans une setlist qu'on voit


class ActionInterdite(PermissionDenied):
    """Ce compte n'a pas le droit de faire cela ; le message, en français, dit pourquoi et quoi faire."""


class AccesReserve(ActionInterdite):
    """Une page réservée à l'administrateur (à montrer comme une page « accès refusé »)."""


# ---------------------------------------------------------------------------
# Rôle et cercle
# ---------------------------------------------------------------------------


def _etat(compte):
    """La ligne EtatCompte d'un compte actif, relue à chaque fois, ou None."""
    pk = getattr(compte, "pk", None)
    if pk is None:
        return None
    EtatCompte = apps.get_model("comptes", "EtatCompte")
    return EtatCompte.objects.filter(utilisateur_id=pk, utilisateur__is_active=True).first()


def est_administrateur(compte):
    """Faux pour None, un visiteur, un compte désactivé ou un compte sans rôle."""
    etat = _etat(compte)
    return etat is not None and etat.administrateur


def cercle(compte):
    """Les comptes (pk) qui partagent leurs annotations avec celui-ci, lui compris."""
    return Regard(compte).cercle


def comptes_visibles(compte):
    """Les comptes actifs à proposer dans une liste : son cercle, ou tous pour un administrateur."""
    regard = Regard(compte)
    actifs = get_user_model().objects.filter(is_active=True).order_by("date_joined", "id")
    return actifs if regard.administrateur else actifs.filter(pk__in=regard.cercle)


def auteur(par):
    """Le compte à inscrire dans « cree_par » : par, ou None (système, visiteur)."""
    return par if getattr(par, "is_authenticated", False) else None


def administrateur_requis(vue):
    """Décorateur : connexion demandée, puis page réservée à l'administrateur (403)."""

    @login_required
    @wraps(vue)
    def controlee(request, *args, **kwargs):
        if not est_administrateur(request.user):
            raise AccesReserve("Cette page est réservée à l'administrateur.")
        return vue(request, *args, **kwargs)

    return controlee


# ---------------------------------------------------------------------------
# Ce qu'un compte voit
# ---------------------------------------------------------------------------


def _cites(listes_d_elements):
    """({uuid d'œuvres}, {uuid d'imports}) cités par ces listes d'éléments de setlist (§5.4)."""
    oeuvres, imports = set(), set()
    for elements in listes_d_elements:
        for element in elements or []:
            if element.get("type") == "oeuvre" and element.get("oeuvre"):
                oeuvres.add(str(element["oeuvre"]))
            elif element.get("type") == "fichier" and element.get("import"):
                imports.add(str(element["import"]))
    return oeuvres, imports


class LectureCommune:
    """
    Ce que plusieurs Regard d'une même opération lisent une seule fois (Regard(…, commun=…)) : rôles, formations
    visibles, partages, setlists en service, et ce que montrent celles de chaque auteur. Le coût suit ainsi le nombre
    de comptes, et non son carré. À jeter dès que quelque chose est écrit.
    """

    def __init__(self):
        self._montrees = {}

    @cached_property
    def etats(self):
        """{pk d'un compte: son EtatCompte}, comptes désactivés compris."""
        return {e.utilisateur_id: e for e in apps.get_model("comptes", "EtatCompte").objects.select_related("utilisateur")}

    def _par_etat(self, champ):
        etats, valeurs = apps.get_model("comptes", "EtatCompte").objects.filter(**{f"{champ}__isnull": False}), {}
        for pk, valeur in etats.values_list("pk", champ):
            valeurs.setdefault(pk, set()).add(valeur)
        return valeurs

    @cached_property
    def formations(self):
        """{pk d'un EtatCompte: {pk des formations cochées}}"""
        return self._par_etat("formations")

    @cached_property
    def partages(self):
        """{pk d'un EtatCompte: {pk des comptes avec qui il partage}}, sans lui-même."""
        return self._par_etat("partage_avec__utilisateur")

    @cached_property
    def setlists(self):
        """
        [(pk de la formation, garants, {uuid d'œuvres}, {uuid d'imports})] des setlists en service. Garants :
        (pk du propriétaire, pk de qui l'a déposée en son nom). Sans l'un ou l'autre : None, qui voit tout.
        """
        lignes = Setlist.objets_actifs.values_list("ensemble", "proprietaire", "deposee_par", "elements")
        return [(ensemble, tuple(garants), *_cites([elements])) for ensemble, *garants, elements in lignes]

    def ouvre_tout(self, garants):
        """La setlist d'un administrateur, ou sans propriétaire, ouvre tout ce qu'elle cite, sauf déposée par un utilisateur."""
        return all(pk is None or pk in self.etats and self.etats[pk].administrateur for pk in garants)

    def ouvertes(self, garants, citees, recues):
        """Ce qu'une setlist ouvre à ceux qui la reçoivent : parmi ce qu'elle cite, ce que voient tous ses garants."""
        for pk in garants:
            if not self.ouvre_tout((pk,)):
                montrees = self.montrees(pk)
                citees, recues = citees & montrees[0], recues & montrees[1]
        return citees, recues

    def montrees(self, auteur_id):
        """({uuid d'œuvres}, {uuid d'imports}) que les setlists de ce simple utilisateur, ou déposées par lui, ouvrent aux autres."""
        if auteur_id not in self.etats:
            return set(), set()  # compte sans rôle : il ne voit rien
        if auteur_id not in self._montrees:
            oeuvres, imports = set(), set()
            for _ensemble, garants, citees, recues in self.setlists:
                if auteur_id in garants:
                    oeuvres |= citees
                    imports |= recues
            etat = self.etats[auteur_id]
            regard = Regard(etat.utilisateur, etat=etat, commun=self)
            self._montrees[auteur_id] = regard._sans_setlist_d_utilisateur(oeuvres, imports)
        return self._montrees[auteur_id]

    def receveurs(self, ensemble_id, auteur_id):
        """
        Les simples utilisateurs (EtatCompte) qui reçoivent une setlist rangée dans cette formation, ou, sans formation,
        de cet auteur. Désactivés compris : un compte réactivé garde le curseur de sa tablette.
        """
        cases, cle = (self.partages, auteur_id) if ensemble_id is None else (self.formations, ensemble_id)
        return {etat for etat in self.etats.values() if not etat.administrateur and cle in cases.get(etat.pk, ())}


class Regard:
    """
    Ce que voit un compte, lu une seule fois : à garder le temps d'une page ou d'un tirage, pas davantage.
    tablette=True : ce qui part sur SES tablettes. Les profils et les pupitres y sont limités au cercle, et un
    administrateur n'y reçoit pas les setlists personnelles des comptes hors de son cercle.
    commun : la LectureCommune des autres Regard de la même opération, s'il y en a.
    """

    def __init__(self, compte, *, tablette=False, etat=None, commun=None):
        if isinstance(compte, Regard):  # sans pk, il ne verrait rien : c'est regard_de() qu'il fallait
            raise TypeError("Regard d'un Regard : utiliser droits.regard_de().")
        self.compte = compte
        self.commun = commun or LectureCommune()
        self.tablette = tablette
        self.etat = etat or _etat(compte)
        self.moi = compte.pk if self.etat is not None else None
        self.administrateur = self.etat is not None and self.etat.administrateur

    @cached_property
    def cercle(self):
        if getattr(self.compte, "pk", None) is None:
            return set()
        if self.etat is None:
            return {self.compte.pk}
        return {self.moi, *self.commun.partages.get(self.etat.pk, ())}

    @cached_property
    def formations(self):
        """pk des formations visibles d'un simple utilisateur (celles à la corbeille comprises)."""
        return set(self.commun.formations.get(self.etat.pk, ())) if self.etat is not None else set()

    def _setlists_recues(self):
        """(garants, œuvres, imports) des setlists d'une formation visible, et de celles, sans formation, de mon cercle."""
        for ensemble, garants, oeuvres, imports in self.commun.setlists:
            if garants[0] in self.cercle if ensemble is None else ensemble in self.formations:
                yield garants, oeuvres, imports

    @cached_property
    def _ouvertures(self):
        """
        ({uuid d'œuvres}, {uuid d'imports}) que m'ouvrent les setlists des AUTRES : celles d'une formation visible,
        et celles, sans formation, d'un membre du cercle. Jamais les miennes : une copie garderait ouvert un
        groupe qu'on vient de fermer. Celle d'un simple utilisateur n'ouvre que ce qu'il voit lui-même
        (_sans_setlist_d_utilisateur) : fermer un groupe à quelqu'un le ferme aussi dans ses setlists. Celle qu'un
        simple utilisateur a déposée au nom d'un autre (Setlist.deposee_par), que ce qu'ils voient tous les deux.
        """
        oeuvres, imports = set(), set()
        for garants, citees, recues in self._setlists_recues():
            if garants[0] != self.moi:
                citees, recues = self.commun.ouvertes(garants, citees, recues)
                oeuvres |= citees
                imports |= recues
        return oeuvres, imports

    def _sans_setlist_d_utilisateur(self, oeuvres, imports):
        """
        Parmi ces uuid, ceux que ce simple utilisateur voit sans l'aide d'une setlist d'utilisateur, la sienne ou
        celle d'un autre : par ses formations (répertoire, setlists d'un administrateur), par la setlist sans
        formation d'un administrateur de son cercle, et par ce qu'il a ajouté.
        """
        ouvertes, recues = set(), set()
        for garants, citees, lues in self._setlists_recues():
            if self.commun.ouvre_tout(garants):
                ouvertes |= citees
                recues |= lues
        vues = Oeuvre.objects.filter(self._oeuvres(ouvertes & oeuvres), uuid__in=oeuvres).values_list("uuid", flat=True)
        Import = apps.get_model("importation", "Import")
        lus = Import.objects.filter(utilisateur=self.moi, uuid__in=imports).values_list("uuid", flat=True) if imports else ()
        return {str(uuid) for uuid in vues}, (imports & recues) | {str(uuid) for uuid in lus}

    @cached_property
    def _imports_caches(self):
        """{uuid} des partitions reçues que le NAS connaît et que ce compte ne voit pas."""
        Import = apps.get_model("importation", "Import")
        vus = self.visibles(Import).order_by().values("pk")
        return {str(uuid) for uuid in Import.objects.exclude(pk__in=vus).values_list("uuid", flat=True)}

    def elements_lisibles(self, elements):
        """
        Les éléments d'une setlist (§5.4), une partition reçue que ce compte ne voit pas y perdant son titre. Celle que
        le NAS n'a pas encore reçue garde le sien : seule la tablette qui l'a la connaît.
        """
        elements = list(elements or [])
        if self.administrateur or not any(e.get("type") == "fichier" for e in elements):
            return elements
        return [
            {**e, "titre": TITRE_CACHEE} if e.get("type") == "fichier" and e.get("import") in self._imports_caches else e
            for e in elements
        ]

    def visibles(self, modele):
        """QuerySet de ce que ce compte voit, objets à la corbeille compris (filtrer supprime=False au besoin)."""
        condition = self._condition(modele)
        return modele.objects.none() if self.etat is None else modele.objects.filter(condition)

    def est_visible(self, objet):
        return objet.pk is not None and self.visibles(type(objet)).filter(pk=objet.pk).exists()

    def _condition(self, modele):
        if modele in CIBLES:
            return self._personnels(modele)
        if modele is Instrument:
            return Q()
        if modele is Profil:
            return Q() if self.administrateur and not self.tablette else Q(utilisateur__in=self.cercle)
        if modele is Pupitre:
            condition = Q() if self.administrateur else Q(ensemble__in=self.formations)
            return condition & Q(utilisateur__in=self.cercle) if self.tablette else condition
        if modele is Setlist:
            if self.administrateur:
                if not self.tablette:
                    return Q()
                return Q(ensemble__isnull=False) | Q(proprietaire__isnull=True) | Q(proprietaire__in=self.cercle)
            return (
                Q(ensemble__in=self.formations)
                | Q(proprietaire=self.moi)
                | Q(ensemble__isnull=True, proprietaire__in=self.cercle)
            )
        autres = {
            Ensemble: lambda: Q(pk__in=self.formations),
            Repertoire: lambda: Q(ensemble__in=self.formations),
            Oeuvre: self._oeuvres,
            Partie: lambda: Q(cree_par=self.moi) | Q(oeuvre__in=self._requete_oeuvres()),
            Fichier: lambda: Q(pk__in=Partie.objects.filter(self._condition(Partie)).values("fichier")),
            Historique: lambda: Q(utilisateur=self.moi),
            apps.get_model("importation", "Import"): lambda: Q(utilisateur=self.moi) | Q(uuid__in=self._ouvertures[1]),
            apps.get_model("synchro", "Appareil"): lambda: Q(utilisateur=self.moi),
        }
        if modele not in autres:
            raise TypeError(f"{modele.__name__} n'a pas de règle de visibilité : l'ajouter dans bibliotheque.droits.")
        return Q() if self.administrateur else autres[modele]()

    def _personnels(self, modele):
        """Les miens, toujours ; ceux de mon cercle, sur ce que je vois (une annotation dirait qu'une partie existe)."""
        if self.administrateur or self.cercle == {self.moi}:
            return Q(utilisateur__in=self.cercle)
        partages = Q(utilisateur__in=self.cercle)
        for champ, cible in CIBLES[modele].items():
            visible = Q(**{f"{champ}__in": cible.objects.filter(self._condition(cible)).values("pk")})
            if modele._meta.get_field(champ).null:
                visible |= Q(**{f"{champ}__isnull": True})
            partages &= visible
        return Q(utilisateur=self.moi) | partages

    def pierres_tombales(self, modele):
        """
        Les objets à la corbeille que ce compte ne voit pas (ou plus) : sa tablette en a peut-être une copie à
        retirer. À envoyer NUS, sans leur contenu. Jamais les objets personnels des autres.
        """
        pierres = modele.objects.filter(supprime=True)
        if modele in CIBLES:
            pierres = pierres.filter(utilisateur__in=self.cercle)
        return pierres.exclude(pk__in=self.visibles(modele).values("pk"))

    def _oeuvres(self, ouvertes=None):
        return (
            Q(pk__in=Repertoire.objets_actifs.filter(ensemble__in=self.formations).values("oeuvre"))
            | Q(uuid__in=self._ouvertures[0] if ouvertes is None else ouvertes)
            | Q(cree_par=self.moi)
            | Q(pk__in=Partie.objets_actifs.filter(cree_par=self.moi).values("oeuvre"))
        )

    def _requete_oeuvres(self):
        return Oeuvre.objects.filter(self._oeuvres()).values("pk")


def regard_de(compte):
    """Le Regard d'un compte, ou celui déjà lu qu'on donne (plusieurs questions d'affilée sur une page)."""
    return compte if isinstance(compte, Regard) else Regard(compte)


def visibles(compte, modele, *, tablette=False):
    """Ce que ce compte voit d'un modèle (QuerySet, corbeille comprise)."""
    return Regard(compte, tablette=tablette).visibles(modele)


def est_visible(compte, objet, *, tablette=False):
    return Regard(compte, tablette=tablette).est_visible(objet)


# ---------------------------------------------------------------------------
# Ce qu'un compte peut supprimer, restaurer, remplacer
# ---------------------------------------------------------------------------


def _presents(modele, lot):
    """Les objets en service, ou partis à la corbeille avec ce lot (restauration)."""
    if lot is None:
        return modele.objets_actifs.all()
    return modele.objects.filter(Q(supprime=False) | Q(lot_suppression=lot))


def _apports_des_autres(moi, oeuvre, lot):
    """Vrai si quelqu'un d'autre (ou un inconnu) a ajouté quelque chose à cette œuvre."""
    return (
        _presents(Partie, lot).filter(oeuvre=oeuvre).exclude(cree_par=moi).exists()
        or _presents(Repertoire, lot).filter(oeuvre=oeuvre).exclude(cree_par=moi).exists()
        or _presents(Annotation, lot).filter(partie__oeuvre=oeuvre).exclude(utilisateur=moi).exists()
        or any(
            element.get("type") == "oeuvre" and element.get("oeuvre") == str(oeuvre.uuid)
            for elements in Setlist.objets_actifs.exclude(proprietaire=moi).values_list("elements", flat=True)
            for element in elements or []
        )
    )


def _formation_a_moi(regard, ensemble):
    return ensemble.cree_par_id == regard.moi and ensemble.pk in regard.formations


def refus_de_suppression(compte, objet, *, lot=None):
    """
    None si ce compte peut mettre cet objet à la corbeille, sinon la phrase qui l'explique. « lot » : l'objet
    est déjà à la corbeille dans ce lot, et la question est de le restaurer (même règle).
    """
    regard = regard_de(compte)
    moi = regard.moi
    verbe = "restaurer" if lot else "supprimer"
    archiver = "" if lot else " Vous pouvez l'archiver pour vous."
    if moi is None:
        return f"Connectez-vous avec un compte actif pour {verbe}."
    if isinstance(objet, ChoixPartie):  # « revenir à l'automatique » pour quelqu'un de son cercle
        permis = regard.administrateur or objet.utilisateur_id in regard.cercle
        return None if permis else "Ce choix de partie est celui d'une autre personne : elle seule peut le changer."
    if isinstance(objet, PERSONNELS):
        permis = objet.utilisateur_id == moi
        return None if permis else "Cela appartient à une autre personne : elle seule peut le changer."
    if regard.administrateur:
        return None
    if isinstance(objet, Oeuvre):
        if objet.cree_par_id != moi:
            return f"Ce morceau a été ajouté par quelqu'un d'autre : seul l'administrateur peut le {verbe}.{archiver}"
        if _apports_des_autres(moi, objet, lot):
            return (
                "Quelqu'un d'autre se sert de ce morceau (partition, répertoire, annotation ou setlist) : seul "
                f"l'administrateur peut le {verbe}.{archiver}"
            )
        return None
    if isinstance(objet, Partie):
        if objet.cree_par_id != moi:
            return f"Cette partition a été ajoutée par quelqu'un d'autre : seul l'administrateur peut la {verbe}."
        if _presents(Annotation, lot).filter(partie=objet).exclude(utilisateur=moi).exists():
            return f"Quelqu'un d'autre a annoté cette partition : seul l'administrateur peut la {verbe}."
        return None
    if isinstance(objet, Ensemble):
        if _formation_a_moi(regard, objet):
            return None
        return f"Cette formation a été créée par quelqu'un d'autre : seul l'administrateur peut la {verbe}."
    if isinstance(objet, Repertoire):
        if objet.ensemble_id in regard.formations and (
            objet.cree_par_id == moi or _formation_a_moi(regard, objet.ensemble)
        ):
            return None
        quoi = "l'y remettre" if lot else "l'en retirer"
        return f"Ce morceau a été mis au répertoire par quelqu'un d'autre : seul l'administrateur peut {quoi}.{archiver}"
    if isinstance(objet, Pupitre):
        if objet.utilisateur_id == moi or _formation_a_moi(regard, objet.ensemble):
            return None
        return f"Ce pupitre est celui d'une autre personne : seul l'administrateur peut le {verbe}."
    if isinstance(objet, Setlist):
        if objet.proprietaire_id == moi:
            return None
        return f"Cette setlist est celle d'une autre personne : elle seule ou l'administrateur peut la {verbe}."
    return f"Seul l'administrateur peut {verbe} cela."


def peut_supprimer(compte, objet):
    """« Retirer » et mettre à la corbeille : même règle."""
    return refus_de_suppression(compte, objet) is None


def verifier_suppression(compte, objet):
    refus = refus_de_suppression(compte, objet)
    if refus:
        raise ActionInterdite(refus)


def _tetes_a_restaurer(objet):
    """
    Les objets mis DIRECTEMENT à la corbeille que restaurer(objet) remettrait en service : la tête de son
    lot, et celle du lot de chaque parent parti séparément (corbeille.restaurer_lot).
    """
    from . import corbeille  # la corbeille appelle ce module

    tetes, vus, a_voir = [], set(), [objet]
    while a_voir:
        courant = a_voir.pop()
        lot = courant.lot_suppression
        if lot is not None and lot in vus:
            continue
        vus.add(lot)
        tetes.append(corbeille.tete_du_lot(lot) or courant)
        lignes = corbeille.lignes_du_lot(lot) if lot is not None else [courant]
        for ligne in lignes:
            a_voir.extend(p for p in corbeille.parents_de(ligne) if p.supprime and p.lot_suppression != lot)
    return tetes


def refus_de_restauration(compte, objet):
    """
    Même règle que pour supprimer, sur tout ce qui reviendrait : restaurer sa partition ne doit pas faire
    revenir le morceau qu'un administrateur a supprimé.
    """
    regard = regard_de(compte)
    for tete in _tetes_a_restaurer(objet):
        refus = refus_de_suppression(regard, tete, lot=tete.lot_suppression)
        if refus:
            if tete.pk == objet.pk and type(tete) is type(objet):
                return refus
            # Sans le nommer : la personne n'a peut-être plus le droit de le voir.
            return (
                "Il faudrait aussi restaurer ce que quelqu'un d'autre a mis à la corbeille avec lui : demandez à "
                "l'administrateur."
            )
    return None


def peut_restaurer(compte, objet):
    return refus_de_restauration(compte, objet) is None


def verifier_restauration(compte, objet):
    refus = refus_de_restauration(compte, objet)
    if refus:
        raise ActionInterdite(refus)


def peut_remplacer(compte, partie):
    """
    Remplacer le PDF d'une partition la retire des listes de tout le monde : réservé à son auteur et à
    l'administrateur, à la demande ET à la validation d'un import. La découpe des pages doubles, qui ne perd
    rien (coupee=True), n'est pas concernée.
    """
    regard = regard_de(compte)
    return regard.administrateur or (regard.moi is not None and partie.cree_par_id == regard.moi)


def verifier_remplacement(compte, partie):
    if not peut_remplacer(compte, partie):
        raise ActionInterdite(
            "Cette partition a été ajoutée par quelqu'un d'autre : seul l'administrateur peut la remplacer. "
            "Vous pouvez en ajouter une autre à côté."
        )


# ---------------------------------------------------------------------------
# Formations, pupitres, setlists, imports
# ---------------------------------------------------------------------------


def peut_modifier_formation(compte, ensemble):
    """Fiche, archivage et membres d'une formation : l'administrateur, ou son créateur tant qu'il la voit."""
    regard = regard_de(compte)
    return regard.administrateur or (regard.moi is not None and _formation_a_moi(regard, ensemble))


def verifier_formation(compte, ensemble):
    if not peut_modifier_formation(compte, ensemble):
        raise ActionInterdite(
            "Cette formation a été créée par quelqu'un d'autre : seul l'administrateur peut modifier sa fiche ou l'archiver."
        )


PUPITRE_POUR_SOI = "Vous pouvez ajouter un pupitre pour vous seulement : pour quelqu'un d'autre, demandez à l'administrateur."


def peut_ajouter_pupitre(compte, ensemble, utilisateur):
    """
    Recevoir un pupitre ouvre la formation : un simple utilisateur n'en ajoute qu'à lui-même, dans une
    formation qu'il voit déjà.
    """
    regard = regard_de(compte)
    if regard.administrateur:
        return True
    return regard.moi is not None and utilisateur.pk == regard.moi and ensemble.pk in regard.formations


def verifier_pupitre(compte, ensemble, utilisateur):
    if not peut_ajouter_pupitre(compte, ensemble, utilisateur):
        if utilisateur.pk == compte.pk:
            raise ActionInterdite("Cette formation n'est pas ouverte pour vous : demandez à l'administrateur de vous l'ouvrir.")
        raise ActionInterdite(PUPITRE_POUR_SOI)


def peut_modifier_setlist(compte, setlist):
    """Un simple utilisateur lit et duplique la setlist d'un autre, il ne la change pas."""
    regard = regard_de(compte)
    return regard.administrateur or (regard.moi is not None and setlist.proprietaire_id == regard.moi)


def elements_a_garder(regard, setlist):
    """
    Les éléments de cette setlist que ce compte peut emporter (sa tablette, sa copie) : sans le titre des partitions
    reçues qu'il ne voit pas. La sienne reste comme elle est écrite : il la modifiera, et la rendrait abîmée au NAS.
    """
    return list(setlist.elements or []) if peut_modifier_setlist(regard, setlist) else regard.elements_lisibles(setlist.elements)


def recoit_une_setlist(compte, ensemble, proprietaire):
    """La tablette de ce simple utilisateur recevrait-elle une setlist de cette formation (ou None), de ce propriétaire ?"""
    regard = regard_de(compte)
    receveurs = regard.commun.receveurs(getattr(ensemble, "pk", None), getattr(proprietaire, "pk", None))
    return regard.etat is not None and regard.etat in receveurs


def visibles_sans_autre_setlist(setlists, uuids):
    """
    {pk d'une de ces setlists: ceux de ces morceaux (uuid) que voient à coup sûr tous ceux qui la voient, même si toutes
    les autres setlists disparaissaient} : tous si elle est à un administrateur, sinon les œuvres au répertoire de sa
    formation. Trois requêtes, pour ne pas relire ce que voit chaque compte quand personne ne peut rien perdre.
    """
    commun, repertoires = LectureCommune(), {}
    lignes = Repertoire.objets_actifs.filter(ensemble__in={s.ensemble_id for s in setlists}, oeuvre__uuid__in=uuids)
    for ensemble_id, uuid in lignes.values_list("ensemble", "oeuvre__uuid"):
        repertoires.setdefault(ensemble_id, set()).add(str(uuid))
    surs = {}
    for setlist in setlists:
        auteur = commun.etats.get(setlist.proprietaire_id)
        if commun.ouvre_tout((setlist.proprietaire_id, setlist.deposee_par_id)):
            surs[setlist.pk] = set(uuids)
        elif auteur is not None and setlist.ensemble_id in commun.formations.get(auteur.pk, ()):
            surs[setlist.pk] = repertoires.get(setlist.ensemble_id, set())
    return surs


def verifier_setlist(compte, setlist):
    if not peut_modifier_setlist(compte, setlist):
        raise ActionInterdite(
            "Cette setlist est celle d'une autre personne : vous pouvez la lire, ou la dupliquer pour en faire la vôtre."
        )


def peut_traiter_import(compte, imp):
    """
    Corriger, valider, écarter ou reprendre un import : celui qui l'a envoyé, ou l'administrateur. Le voir est
    plus large : une partition reçue, citée par une setlist partagée, se lit avant d'être rangée.
    """
    regard = regard_de(compte)
    return regard.administrateur or (regard.moi is not None and imp.utilisateur_id == regard.moi)


def imports_a_traiter(compte):
    """Les imports que ce compte peut corriger, valider, écarter ou reprendre (même règle, en une requête)."""
    regard = regard_de(compte)
    imports = apps.get_model("importation", "Import").objects.all()
    return imports if regard.administrateur else imports.filter(utilisateur=regard.moi, utilisateur__isnull=False)


def verifier_import(compte, imp):
    if not peut_traiter_import(compte, imp):
        raise ActionInterdite("Cet import a été envoyé par quelqu'un d'autre : seul l'administrateur peut le traiter.")


# ---------------------------------------------------------------------------
# Ouvrir et fermer une formation
# ---------------------------------------------------------------------------


def relever_les_droits(etat):
    """Les tablettes de ce compte referont un tirage complet à leur prochaine synchronisation (§6.3)."""
    with transaction.atomic():
        etat.revision_droits = revisions.prochaine()
        etat.save(update_fields=["revision_droits"])


def revision_des_droits(compte):
    """La révision du dernier changement de ce que ce compte peut voir (0 : aucun)."""
    EtatCompte = apps.get_model("comptes", "EtatCompte")
    return EtatCompte.objects.filter(utilisateur_id=compte.pk).values_list("revision_droits", flat=True).first() or 0


def ouvrir_formation(compte, ensemble, *, relever=True):
    """
    Coche cette formation pour ce compte (créateur, pupitre reçu, page Comptes). Renvoie Vrai si elle était
    fermée. relever=False : formation toute neuve, ses objets arrivent par le tirage normal.
    """
    return _basculer(compte, ensemble, ouverte=True, relever=relever)


def fermer_formation(compte, ensemble):
    """Décoche cette formation ; rien n'est effacé, tout revient si on la rouvre."""
    return _basculer(compte, ensemble, ouverte=False, relever=True)


def _basculer(compte, ensemble, *, ouverte, relever):
    EtatCompte = apps.get_model("comptes", "EtatCompte")
    with transaction.atomic():
        etat, _ = EtatCompte.objects.get_or_create(utilisateur_id=compte.pk)
        if etat.formations.filter(pk=ensemble.pk).exists() == ouverte:
            return False
        changer = etat.formations.add if ouverte else etat.formations.remove
        if not relever or etat.administrateur:  # un administrateur voyait déjà tout
            changer(ensemble)
            return True
        with suivre_ses_setlists(etat):
            changer(ensemble)
        relever_les_droits(etat)
    return True


@contextmanager
def suivre_ses_setlists(etat, partage=()):
    """
    À mettre autour d'un changement de rôle, de formations ou de partage (« partage » : les pk des comptes avec qui
    il change) : les setlists de ces comptes n'ouvrent que ce qu'ils voient, les autres gagnent ou perdent donc des
    morceaux avec eux. Leurs tablettes feront aussi un tirage complet.
    """
    changes = {etat.utilisateur_id, *partage}

    def vues():
        commun = LectureCommune()
        autres = [e for e in commun.etats.values() if not e.administrateur and e.utilisateur_id not in changes]
        regards = {autre: Regard(autre.utilisateur, etat=autre, commun=commun) for autre in autres}
        return {autre: set(regard.visibles(Oeuvre).values_list("pk", flat=True)) for autre, regard in regards.items()}

    avec_setlist = Setlist.objets_actifs.filter(Q(proprietaire__in=changes) | Q(deposee_par__in=changes)).exists()
    avant = vues() if avec_setlist else {}
    yield
    for autre, oeuvres in (vues() if avec_setlist else {}).items():
        if oeuvres != avant.get(autre):
            relever_les_droits(autre)


def recevant(setlist):
    """
    Les comptes (EtatCompte) dont les tablettes reçoivent cette setlist, telle qu'elle est dans la base : à demander
    avant et après un changement de formation ou de propriétaire (signaux.py). Ceux qui ne la reçoivent plus en
    garderaient sinon une copie, avec son ancienne date.
    """
    commun = LectureCommune()
    regards = {etat: Regard(etat.utilisateur, tablette=True, etat=etat, commun=commun) for etat in commun.etats.values()}
    return {etat for etat, regard in regards.items() if regard.est_visible(setlist)}


def _avec_leurs_setlists(oeuvres, etats, commun):
    """Ces comptes, et ceux à qui leurs setlists ouvrent une de ces œuvres maintenant qu'ils la voient."""
    uuids, auteurs = {str(uuid) for uuid in oeuvres.values_list("uuid", flat=True)}, {etat.utilisateur_id for etat in etats}
    etats = set(etats)
    for ensemble, garants, citees, _imports in commun.setlists:
        if auteurs.intersection(garants) and uuids & citees:
            etats |= commun.receveurs(ensemble, garants[0])
    return etats


def _entrantes(oeuvres, etats, commun):
    """Parmi ces œuvres (QuerySet), celles qu'un de ces comptes au moins ne voit pas encore."""
    vues_de_tous, entrantes = {oeuvre.pk: oeuvre for oeuvre in oeuvres}, set()
    for etat in etats:
        if not vues_de_tous:
            break
        regard = Regard(etat.utilisateur, etat=etat, commun=commun)
        vues = set(regard.visibles(Oeuvre).filter(pk__in=vues_de_tous).values_list("pk", flat=True))
        entrantes.update(vues_de_tous.pop(pk) for pk in set(vues_de_tous) - vues)
    return entrantes


def oeuvres_qui_entrent(objet):
    """
    À demander AVANT d'enregistrer une ligne de répertoire, une setlist ou une partie : les œuvres qu'elle fait
    entrer dans ce que voit un simple utilisateur qui ne les voyait pas, à passer ensuite à faire_entrer().
    Branché une fois pour toutes les écritures (site, imports, tablettes, Claude, corbeille) : signaux.py.
    """
    if objet.supprime:
        return set()
    commun = LectureCommune()
    if isinstance(objet, Repertoire):
        oeuvres, etats = Oeuvre.objets_actifs.filter(pk=objet.oeuvre_id), commun.receveurs(objet.ensemble_id, None)
    elif isinstance(objet, Setlist):
        citees, _imports = _cites([objet.elements])
        etats = commun.receveurs(objet.ensemble_id, objet.proprietaire_id)
        garants = [commun.etats[pk] for pk in (objet.proprietaire_id, objet.deposee_par_id) if pk in commun.etats]
        simples = [garant for garant in garants if not garant.administrateur]
        for garant in simples:
            regard = Regard(garant.utilisateur, etat=garant, commun=commun)
            citees, _imports = regard._sans_setlist_d_utilisateur(citees, set())
        oeuvres = Oeuvre.objets_actifs.filter(uuid__in=citees)
        if simples:
            return _entrantes(oeuvres, etats, commun)
    elif isinstance(objet, Partie) and objet.cree_par_id is not None and objet.oeuvre.cree_par_id != objet.cree_par_id:
        etat = commun.etats.get(objet.cree_par_id)
        oeuvres = Oeuvre.objets_actifs.filter(pk=objet.oeuvre_id)
        etats = {etat} if etat is not None and not etat.administrateur else set()
    else:
        return set()
    return _entrantes(oeuvres, _avec_leurs_setlists(oeuvres, etats, commun), commun)


def faire_entrer(oeuvres):
    """
    Une œuvre ENTRE dans ce que joue une formation (répertoire, setlist) : révision neuve, sans changement de
    contenu, sur l'œuvre, ses parties, et ce qu'y ont écrit ceux qui partagent avec un simple utilisateur. Tout
    arrive par le tirage normal sur les tablettes de ceux qui ne la voyaient pas. Une œuvre qui en sort reste sur
    les tablettes jusqu'au prochain tirage complet.
    """
    pks = {oeuvre.pk for oeuvre in oeuvres}
    if not pks:
        return
    partageurs = apps.get_model("comptes", "EtatCompte").objects.filter(administrateur=False).values("partage_avec__utilisateur")
    with transaction.atomic():
        entrants = [*Oeuvre.objets_actifs.filter(pk__in=pks), *Partie.objets_actifs.filter(oeuvre__in=pks)]
        for modele, cibles in CIBLES.items():
            chemin = "oeuvre__in" if "oeuvre" in cibles else "partie__oeuvre__in"
            entrants.extend(modele.objets_actifs.filter(**{chemin: pks}, utilisateur__in=partageurs))
        for objet in entrants:
            objet.save(contenu=False, update_fields=())
