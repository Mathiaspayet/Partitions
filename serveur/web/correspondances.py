"""
« Ma partie » (§7.2) pour beaucoup d'œuvres d'un coup.

bibliotheque.correspondance.ma_partie() fait quelques requêtes à chaque appel : parfait pour une
œuvre, trop lent pour la bibliothèque entière, une setlist de 30 morceaux pour deux comptes ou la
liste « Il me manque ». Cette classe charge une seule fois tout ce qu'il faut, puis applique le même
cœur (bibliotheque.correspondance.ma_partie_donnees) œuvre par œuvre : les résultats sont exactement
ceux de ma_partie() (un test le vérifie).

    correspondances = Correspondances(oeuvres)          # None = toute la bibliothèque
    correspondances.partie(compte, oeuvre, ensemble)    # Partie, TACET ou None
"""
from bibliotheque.correspondance import TACET, donnees_instrument, ma_partie_donnees
from bibliotheque.models import ChoixPartie, Instrument, Partie, Profil, Pupitre, Repertoire

__all__ = ["TACET", "Correspondances"]


def _texte(valeur):
    return str(valeur) if valeur is not None else None


class Correspondances:
    def __init__(self, oeuvres=None):
        """oeuvres : objets Oeuvre (ou leurs pk) à préparer ; None = toutes les œuvres."""
        pks = None if oeuvres is None else {getattr(oeuvre, "pk", oeuvre) for oeuvre in oeuvres}

        parties = Partie.objects.select_related("oeuvre", "remplacee_par", "fichier", "instrument")
        choix = ChoixPartie.objets_actifs.select_related("oeuvre", "ensemble", "partie", "utilisateur__profil")
        repertoires = Repertoire.objets_actifs.select_related("ensemble", "oeuvre")
        if pks is not None:
            parties = parties.filter(oeuvre_id__in=pks)
            choix = choix.filter(oeuvre_id__in=pks)
            repertoires = repertoires.filter(oeuvre_id__in=pks)
        self._parties = {partie.pk: partie for partie in parties}
        self._choix = list(choix)

        # Une partie choisie peut appartenir à une autre œuvre (rare) : on la charge, avec ses versions.
        a_charger = {element.partie_id for element in self._choix if element.partie_id} - set(self._parties)
        while a_charger:
            nouvelles = list(Partie.objects.filter(pk__in=a_charger).select_related("oeuvre", "remplacee_par"))
            for partie in nouvelles:
                self._parties[partie.pk] = partie
            a_charger = {p.remplacee_par_id for p in nouvelles if p.remplacee_par_id} - set(self._parties)

        self._par_uuid = {str(partie.uuid): partie for partie in self._parties.values()}
        self._instruments = [donnees_instrument(instrument) for instrument in Instrument.objects.all()]
        self._profils = dict(Profil.objects.values_list("utilisateur_id", "uuid"))
        self._pupitres = [
            {
                "uuid": _texte(pupitre.uuid),
                "ensemble": _texte(pupitre.ensemble.uuid),
                "utilisateur": _texte(self._profils.get(pupitre.utilisateur_id)),
                "instrument": _texte(pupitre.instrument.uuid),
                "transposition": pupitre.transposition,
                "cle": pupitre.cle,
                "pupitre": pupitre.pupitre,
                "principal": pupitre.principal,
                "supprime": pupitre.supprime,
            }
            for pupitre in Pupitre.objets_actifs.select_related("ensemble", "instrument")
        ]

        # Données groupées par œuvre (uuid en texte).
        self._parties_par_oeuvre = {}
        for partie in self._parties.values():
            self._parties_par_oeuvre.setdefault(str(partie.oeuvre.uuid), []).append(self._donnees_partie(partie))
        self._choix_par_oeuvre = {}
        for element in self._choix:
            self._choix_par_oeuvre.setdefault(str(element.oeuvre.uuid), []).append(
                {
                    "utilisateur": _texte(self._profils.get(element.utilisateur_id)),
                    "oeuvre": str(element.oeuvre.uuid),
                    "ensemble": _texte(element.ensemble.uuid) if element.ensemble_id else None,
                    "partie": _texte(element.partie.uuid) if element.partie_id else None,
                    "supprime": element.supprime,
                }
            )
        self._repertoires_par_oeuvre = {}
        for repertoire in repertoires:
            self._repertoires_par_oeuvre.setdefault(str(repertoire.oeuvre.uuid), []).append(
                {"ensemble": str(repertoire.ensemble.uuid), "oeuvre": str(repertoire.oeuvre.uuid), "supprime": False}
            )
        # Parties choisies hors de leur œuvre : ajoutées aux données de chaque œuvre qui les choisit.
        self._extras_par_oeuvre = {}
        for element in self._choix:
            partie = element.partie
            oeuvre = str(element.oeuvre.uuid)
            while partie is not None and partie.oeuvre_id != element.oeuvre_id:
                self._extras_par_oeuvre.setdefault(oeuvre, {})[str(partie.uuid)] = self._donnees_partie(partie)
                partie = self._parties.get(partie.remplacee_par_id) if partie.remplacee_par_id else None

        self._cache = {}

    def _donnees_partie(self, partie):
        # remplacee_par est chargé avec la partie (select_related) : pas de requête ici.
        remplacee_par = partie.remplacee_par if partie.remplacee_par_id else None
        return {
            "uuid": str(partie.uuid),
            "oeuvre": str(partie.oeuvre.uuid),
            "type": partie.type,
            "instrument": self._uuid_instrument(partie.instrument_id),
            "transposition": partie.transposition,
            "cle": partie.cle,
            "pupitre": partie.pupitre,
            "ordre": partie.ordre,
            "remplacee_par": _texte(remplacee_par.uuid) if remplacee_par is not None else None,
            "supprime": partie.supprime,
        }

    def _uuid_instrument(self, pk):
        if not pk:
            return None
        if not hasattr(self, "_instruments_par_pk"):
            self._instruments_par_pk = dict(Instrument.objects.values_list("pk", "uuid"))
        return _texte(self._instruments_par_pk.get(pk))

    def profil(self, utilisateur):
        """uuid (texte) du Profil d'un compte : c'est lui qui désigne la personne dans les règles."""
        return _texte(self._profils.get(getattr(utilisateur, "pk", utilisateur)))

    def partie(self, utilisateur, oeuvre, ensemble=None):
        """§7.2 : Partie, TACET ou None (rien ne correspond)."""
        uuid_oeuvre = str(oeuvre.uuid)
        uuid_ensemble = str(ensemble.uuid) if ensemble is not None else None
        cle = (getattr(utilisateur, "pk", utilisateur), uuid_oeuvre, uuid_ensemble)
        if cle not in self._cache:
            parties = list(self._parties_par_oeuvre.get(uuid_oeuvre, []))
            parties.extend(self._extras_par_oeuvre.get(uuid_oeuvre, {}).values())
            donnees = {
                "instruments": self._instruments,
                "parties": parties,
                "pupitres": self._pupitres,
                "choix": self._choix_par_oeuvre.get(uuid_oeuvre, []),
                "repertoires": self._repertoires_par_oeuvre.get(uuid_oeuvre, []),
            }
            resultat = ma_partie_donnees(donnees, self.profil(utilisateur), uuid_oeuvre, uuid_ensemble)
            self._cache[cle] = resultat if resultat in (None, TACET) else self._par_uuid.get(resultat)
        return self._cache[cle]

    def a_un_pupitre(self, utilisateur, ensemble=None):
        """Vrai si le compte a au moins un pupitre (dans cette formation si elle est donnée)."""
        profil = self.profil(utilisateur)
        return any(
            p["utilisateur"] == profil and (ensemble is None or p["ensemble"] == str(ensemble.uuid))
            for p in self._pupitres
        )
