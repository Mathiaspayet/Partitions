"""
Ce que quelqu'un ne verrait plus dans une setlist À VENIR (architecture §4.7), à montrer avant de l'écrire.

Changer un rôle, fermer un groupe, arrêter un partage, retirer un morceau d'un répertoire, jeter une formation : la
règle des droits peut alors enlever un morceau d'une setlist, chez la personne concernée ou chez une autre. Personne
ne doit l'apprendre sur scène :

    fait, pertes = essayer(lambda: ecritures.retirer_du_repertoire(ligne, par=par), par=par, confirme=False)
    if pertes:  # rien n'est écrit : montrer ces pertes, puis rappeler avec confirme=True après l'accord

Sans perte, le geste est fait tout de suite.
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


def essayer(geste, *, par, confirme):
    """
    Fait geste() et renvoie (son résultat, []). Si quelqu'un y perd un morceau d'une setlist à venir et que « confirme »
    est faux, rien n'est écrit : renvoie (son résultat, [Perte, …]), dites comme « par » a le droit de les lire.
    """
    with transaction.atomic():
        avant = None if confirme else _Avant(par)
        resultat = geste()
        pertes = avant.pertes() if avant is not None else []
        if pertes:
            transaction.set_rollback(True)
    return resultat, pertes


def en_clair(perte):
    """La même chose sans mise en page (réponse à Claude)."""
    date = perte.date.isoformat() if perte.date else None
    return {"titre": perte.titre, "date": date, "formation": perte.formation or None, "consequence": " ".join(perte.phrases)}


def enumerer(morceaux):
    """« A, B et C »"""
    return " et ".join(filter(None, [", ".join(morceaux[:-1]), morceaux[-1]]))


class _Avant:
    """Ce que chaque compte actif voit des setlists à venir, lu avant le geste, et de quoi le nommer."""

    def __init__(self, par):
        a_venir = Setlist.objets_actifs.filter(date__gte=timezone.localdate()).select_related("ensemble")
        self.setlists = list(a_venir.order_by("date", "heure", "titre", "pk"))
        if not self.setlists:
            return  # le cas courant : rien d'autre à lire
        self.par = par
        self.cites = {setlist.pk: self._morceaux(setlist) for setlist in self.setlists}
        self.comptes = list(get_user_model().objects.filter(is_active=True).select_related("profil").order_by("pk"))
        self.vus, _administrateurs = self._lire()
        self._lire_les_noms()

    @staticmethod
    def _morceaux(setlist):
        """Les uuid des œuvres et des partitions reçues citées, dans l'ordre, une fois chacun."""
        return list(dict.fromkeys(e.get("oeuvre") or e.get("import") for e in setlist.elements or [] if e.get("type") in ("oeuvre", "fichier")))

    def _lire(self):
        """
        ({(pk du compte, pk d'une setlist qu'il voit): {uuid des morceaux qu'il y voit}}, {pk des administrateurs}).
        Sur ses tablettes : un administrateur n'y a jamais la setlist personnelle de qui ne partage pas avec lui.
        """
        commun, vus = droits.LectureCommune(), {}
        Import = apps.get_model("importation", "Import")
        cites = {uuid for morceaux in self.cites.values() for uuid in morceaux}
        for compte in self.comptes:
            regard = droits.Regard(compte, tablette=True, etat=commun.etats.get(compte.pk), commun=commun)
            setlists = regard.visibles(Setlist).filter(pk__in=self.cites, supprime=False).values_list("pk", flat=True)
            oeuvres = regard.visibles(Oeuvre).filter(uuid__in=cites, supprime=False).values_list("uuid", flat=True)
            imports = regard.visibles(Import).filter(uuid__in=cites).values_list("uuid", flat=True)
            visibles = {str(uuid) for uuid in (*oeuvres, *imports)}
            for pk in setlists:
                vus[compte.pk, pk] = visibles.intersection(self.cites[pk])
        return vus, {pk for pk, etat in commun.etats.items() if etat.administrateur}

    def _lire_les_noms(self):
        """Avant le geste, et seulement ce que « par » a le droit de lire (§4.7, « Ne rien laisser deviner »)."""
        regard = droits.Regard(self.par)
        cites = {uuid for morceaux in self.cites.values() for uuid in morceaux}
        self.titres = {
            e["import"]: e.get("titre")
            for setlist in self.setlists
            for e in regard.elements_lisibles(setlist.elements)
            if e.get("type") == "fichier" and e.get("titre") != droits.TITRE_CACHEE
        } | {str(uuid): titre for uuid, titre in regard.visibles(Oeuvre).filter(uuid__in=cites).values_list("uuid", "titre")}
        self.lisibles = set(regard.visibles(Setlist).filter(pk__in=self.cites).values_list("pk", flat=True))
        self.nommables = {self.par.pk, *regard.visibles(Profil).values_list("utilisateur", flat=True)}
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
        phrases = [self._phrase("Cette setlist", False, comptes, lisible) for comptes in (simples, administrateurs) if comptes]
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
        noms = [f"« {titre} »" if titre else MORCEAU_CACHE for titre in titres]
        if len(noms) > MORCEAUX_NOMMES_MAX + 1:
            noms = [*noms[:MORCEAUX_NOMMES_MAX], f"{len(noms) - MORCEAUX_NOMMES_MAX} autres morceaux"]
        phrase = enumerer(noms)
        return phrase[0].upper() + phrase[1:]

    def _phrase(self, quoi, pluriel, comptes, lisible):
        """« Marche du soir » ne sera plus visible pour Dominique et Sacha."""
        nommes = [c for c in comptes if c.pk != self.par.pk and lisible and c.pk in self.nommables]
        autres = [c for c in comptes if c.pk != self.par.pk and c not in nommes]
        noms = [nom_du_compte(compte) for compte in nommes]
        if autres:
            noms.append("une autre personne" if len(autres) == 1 else f"{len(autres)} autres personnes")
        if len(nommes) + len(autres) < len(comptes):
            noms.append("vous")
        phrase = f"{quoi} ne {'seront plus visibles' if pluriel else 'sera plus visible'} pour {enumerer(noms)}"
        if comptes[0].pk in self.administrateurs:  # le site, lui, leur montre tout
            phrase += f", sur {'vos' if noms == ['vous'] else 'ses' if len(comptes) == 1 else 'leurs'} tablettes"
        return phrase + "."
