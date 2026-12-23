"""
Ce que quelqu'un ne verrait plus dans une setlist À VENIR (architecture §4.7), à montrer avant de l'écrire.

Changer un rôle, fermer un groupe, arrêter un partage, retirer un morceau d'un répertoire ou d'une AUTRE setlist qui le
montrait, jeter l'un d'eux ou une formation : la règle des droits peut alors enlever un morceau d'une setlist, chez la
personne concernée ou chez une autre. Personne ne doit l'apprendre sur scène :

    fait, pertes = essayer(lambda: ecritures.retirer_du_repertoire(ligne, par=par), par=par, confirme=False)
    if pertes:  # rien n'est écrit : montrer ces pertes, puis rappeler avec confirme=True après l'accord

Sans perte, le geste est fait tout de suite. Quand il ne touche que quelques morceaux (« morceaux », qui_quittent()),
seules les setlists à venir qui les citent sont lues : le plus souvent aucune, en une requête.

Une tablette ne peut rien demander : ce qu'elle a changé est écrit, et l'historique dit ce qui s'est perdu (Avant).
"""
from collections import namedtuple

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from . import droits
from .models import Oeuvre, Profil, Pupitre, Setlist
from .setlists import nom_du_compte

SETLIST_CACHEE = "Une setlist que vous ne voyez pas"
MORCEAU_CACHE = "un morceau que vous ne voyez pas"
MORCEAUX_NOMMES_MAX = 5

# Une setlist à venir : titre, date (None si on ne la voit pas), formation (son nom, ou « »), et ce qui n'y serait plus
# visible, et pour qui : (phrases).
Perte = namedtuple("Perte", "titre date formation phrases")


def essayer(geste, *, par, confirme, morceaux=None, setlist=None):
    """
    Fait geste() et renvoie (son résultat, []). Si quelqu'un y perd un morceau d'une setlist à venir et que « confirme »
    est faux, rien n'est écrit : renvoie (son résultat, [Perte, …]), dites comme « par » a le droit de les lire.

    morceaux : les seuls que le geste peut faire perdre (leurs uuid) ; None : tous. setlist : celle que le geste change
    ou jette ; ce qui s'y perd est voulu, et ne compte pas.
    """
    with transaction.atomic():
        avant = None if confirme else Avant(par, morceaux, setlist)
        resultat = geste()
        pertes = avant.pertes() if avant is not None else []
        if pertes:
            transaction.set_rollback(True)
    return resultat, pertes


def cites(elements):
    """Les uuid des œuvres et des partitions reçues citées par ces éléments (§5.4), dans l'ordre, une fois chacun."""
    return list(dict.fromkeys(e.get("oeuvre") or e.get("import") for e in elements or [] if e.get("type") in ("oeuvre", "fichier")))


def qui_quittent(elements, nouveaux=()):
    """
    Les morceaux qu'une setlist ne montrera plus à ceux qui la voyaient : ceux qui n'y sont plus, ou tous (sans
    « nouveaux ») si elle est jetée ou change de formation.
    """
    return set(cites(elements)) - set(cites(nouveaux))


def en_clair(perte):
    """La même chose sans mise en page (réponse à Claude)."""
    date = perte.date.isoformat() if perte.date else None
    return {"titre": perte.titre, "date": date, "formation": perte.formation or None, "consequence": " ".join(perte.phrases)}


def pour_l_historique(pertes):
    """« Répétition » (24/12/2026) : « Solo » n'est plus visible pour Camille et Sacha. (pertes d'un Avant sans « par »)"""
    return " ".join(f"« {perte.titre} » ({perte.date:%d/%m/%Y}) : {' '.join(perte.phrases)}" for perte in pertes)


def enumerer(morceaux):
    """« A, B et C »"""
    return " et ".join(filter(None, [", ".join(morceaux[:-1]), morceaux[-1]]))


class Avant:
    """
    Ce que chaque compte actif voit des setlists à venir, lu avant le geste, et de quoi le nommer. par=None : pour
    l'historique, que seul un administrateur lira (tout y est nommé, au présent).
    """

    def __init__(self, par, morceaux=None, sauf=None):
        self.par, self.setlists, self.cites = par, [], {}
        if morceaux is not None and not morceaux:
            return
        a_venir = Setlist.objets_actifs.filter(date__gte=timezone.localdate()).select_related("ensemble")
        for setlist in a_venir.order_by("date", "heure", "titre", "pk"):
            concernes = [uuid for uuid in cites(setlist.elements) if morceaux is None or uuid in morceaux]
            if (morceaux is None or concernes) and (sauf is None or setlist.pk != sauf.pk):
                self.setlists.append(setlist)
                self.cites[setlist.pk] = concernes
        if sauf is not None and self.setlists:
            surs = droits.visibles_sans_autre_setlist(self.setlists, morceaux)
            restants = {pk: [uuid for uuid in uuids if uuid not in surs.get(pk, ())] for pk, uuids in self.cites.items()}
            self.cites = {pk: uuids for pk, uuids in restants.items() if uuids}
            self.setlists = [setlist for setlist in self.setlists if setlist.pk in self.cites]
        if not self.setlists:
            return  # le cas courant : rien d'autre à lire
        self.comptes = list(get_user_model().objects.filter(is_active=True).select_related("profil").order_by("pk"))
        self.vus, _administrateurs = self._lire()
        self._lire_les_noms()

    def _lire(self):
        """
        ({(pk du compte, pk d'une setlist qu'il voit): {uuid des morceaux qu'il y voit}}, {pk des administrateurs}).
        Sur ses tablettes : un administrateur n'y a jamais la setlist personnelle de qui ne partage pas avec lui.
        """
        commun, vus = droits.LectureCommune(), {}
        Import = apps.get_model("importation", "Import")
        uuids = {uuid for morceaux in self.cites.values() for uuid in morceaux}
        for compte in self.comptes:
            regard = droits.Regard(compte, tablette=True, etat=commun.etats.get(compte.pk), commun=commun)
            setlists = regard.visibles(Setlist).filter(pk__in=self.cites, supprime=False).values_list("pk", flat=True)
            oeuvres = regard.visibles(Oeuvre).filter(uuid__in=uuids, supprime=False).values_list("uuid", flat=True)
            imports = regard.visibles(Import).filter(uuid__in=uuids).values_list("uuid", flat=True)
            visibles = {str(uuid) for uuid in (*oeuvres, *imports)}
            for pk in setlists:
                vus[compte.pk, pk] = visibles.intersection(self.cites[pk])
        return vus, {pk for pk, etat in commun.etats.items() if etat.administrateur}

    def _lire_les_noms(self):
        """Avant le geste, et seulement ce que « par » a le droit de lire (§4.7, « Ne rien laisser deviner »)."""
        uuids = {uuid for morceaux in self.cites.values() for uuid in morceaux}
        regard = droits.Regard(self.par) if self.par is not None else None
        oeuvres = Oeuvre.objects.all() if regard is None else regard.visibles(Oeuvre)
        self.titres = {
            e["import"]: e.get("titre")
            for setlist in self.setlists
            for e in (setlist.elements if regard is None else regard.elements_lisibles(setlist.elements))
            if e.get("type") == "fichier" and e.get("titre") != droits.TITRE_CACHEE
        } | {str(uuid): titre for uuid, titre in oeuvres.filter(uuid__in=uuids).values_list("uuid", "titre")}
        if regard is None:
            self.lisibles, self.nommables = set(self.cites), {compte.pk for compte in self.comptes}
            return
        self.lisibles = set(regard.visibles(Setlist).filter(pk__in=self.cites).values_list("pk", flat=True))
        self.nommables = {*regard.visibles(Profil).values_list("utilisateur", flat=True)}
        self.nommables |= set(regard.visibles(Pupitre).filter(supprime=False).values_list("utilisateur", flat=True))

    def pertes(self):
        """[Perte], par date, à demander après le geste ; vide si personne ne perd rien."""
        if not self.setlists:
            return []
        apres, self.administrateurs = self._lire()
        pertes = {}  # deux setlists cachées à « par » se disent d'une seule phrase
        for setlist in self.setlists:
            entieres, perdants = [], {}  # comptes qui ne voient plus la setlist ; {uuid: [comptes qui ne le voient plus]}
            for compte in self.comptes:
                vus = self.vus.get((compte.pk, setlist.pk))
                if vus is None:
                    continue
                if (compte.pk, setlist.pk) not in apres:
                    entieres.append(compte)
                    continue
                for uuid in vus - apres[compte.pk, setlist.pk]:
                    perdants.setdefault(uuid, []).append(compte)
            if entieres or perdants:
                pertes[self._dire(setlist, entieres, perdants)] = True
        return list(pertes)

    def _dire(self, setlist, entieres, perdants):
        lisible = setlist.pk in self.lisibles
        administrateurs = [compte for compte in entieres if compte.pk in self.administrateurs]
        simples = [compte for compte in entieres if compte not in administrateurs]
        phrases = [self._phrase("Cette setlist", False, simples, lisible)] if simples else []
        if administrateurs:  # le site, lui, leur montre toutes les setlists
            phrases.append(self._phrase("Cette setlist", False, administrateurs, lisible, sur_tablette=True))
        ensemble = {}  # les morceaux perdus par les mêmes personnes se disent ensemble, dans l'ordre de la setlist
        for uuid in self.cites[setlist.pk]:
            if uuid in perdants:
                ensemble.setdefault(tuple(perdants[uuid]), []).append(self.titres.get(uuid))
        for comptes, titres in ensemble.items():
            phrases.append(self._phrase(self._nommer_les_morceaux(titres), len(titres) > 1, comptes, lisible))
        if not lisible:
            return Perte(SETLIST_CACHEE, None, "", tuple(phrases))
        return Perte(setlist.titre, setlist.date, setlist.ensemble.nom if setlist.ensemble_id else "", tuple(phrases))

    def _nommer_les_morceaux(self, titres):
        noms = [f"« {titre} »" if titre else MORCEAU_CACHE if self.par is not None else "une partition reçue" for titre in titres]
        if len(noms) > MORCEAUX_NOMMES_MAX + 1:
            noms = [*noms[:MORCEAUX_NOMMES_MAX], f"{len(noms) - MORCEAUX_NOMMES_MAX} autres morceaux"]
        phrase = enumerer(noms)
        return phrase[0].upper() + phrase[1:]

    def _phrase(self, quoi, pluriel, comptes, lisible, *, sur_tablette=False):
        """« Marche du soir » ne sera plus visible pour Dominique et Sacha."""
        moi = [compte for compte in comptes if self.par is not None and compte.pk == self.par.pk]
        nommes = [c for c in comptes if c not in moi and lisible and c.pk in self.nommables]
        autres = [c for c in comptes if c not in moi and c not in nommes]
        noms = [nom_du_compte(compte) for compte in nommes]
        if autres:
            noms.append("une autre personne" if len(autres) == 1 else f"{len(autres)} autres personnes")
        if moi:
            noms.append("vous")
        if self.par is None:
            verbe = "ne sont plus visibles" if pluriel else "n'est plus visible"
        else:
            verbe = "ne seront plus visibles" if pluriel else "ne sera plus visible"
        ou = f", sur {'vos' if noms == ['vous'] else 'ses' if len(comptes) == 1 else 'leurs'} tablettes" if sur_tablette else ""
        return f"{quoi} {verbe} pour {enumerer(noms)}{ou}."
