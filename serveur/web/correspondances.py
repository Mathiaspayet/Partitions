"""
« Ma partie » (§7.2) pour beaucoup d'œuvres d'un coup.

bibliotheque.correspondance.ma_partie() fait quelques requêtes à chaque appel : parfait pour une
œuvre, trop lent pour la bibliothèque entière, une setlist de 30 morceaux pour deux comptes ou la
liste « Il me manque ». Cette classe charge une seule fois tout ce qu'il faut, puis applique le même
cœur (bibliotheque.correspondance.ma_partie_donnees) œuvre par œuvre : les résultats sont exactement
ceux de ma_partie() (un test le vérifie).

    correspondances = Correspondances(oeuvres)          # None = toute la bibliothèque
    correspondances.partie(compte, oeuvre, ensemble)    # Partie, TACET ou None
    correspondances.uuid_partie(compte, oeuvre)         # uuid (texte), TACET ou None : sans objet Django
    correspondances.parties_de(compte, oeuvres)         # {pk de l'œuvre: Partie, TACET ou None}

Les parties sont lues en simples tuples (values_list), sans objet Django ni jointure : sur une
bibliothèque d'harmonie (2000 œuvres, 50 000 parties), c'est ce qui coûtait le plus (constat WL-03).
Les objets Partie ne sont construits qu'à la demande : parties_de() ne charge que ceux qu'il renvoie
(une requête) ; partie() charge à sa première réponse les parties de toutes les œuvres préparées.
"""
from django.db.models import CharField
from django.db.models.functions import Cast

from bibliotheque.correspondance import TACET, donnees_instrument, ma_partie_donnees
from bibliotheque.models import ChoixPartie, Instrument, Oeuvre, Partie, Profil, Pupitre, Repertoire

__all__ = ["TACET", "Correspondances"]

# Champs d'une partie utiles aux règles (§7.2), dans cet ordre.
CHAMPS_PARTIE = (
    "pk", "uuid", "oeuvre_id", "type", "instrument_id", "transposition", "cle", "pupitre", "ordre",
    "remplacee_par_id", "supprime",
)  # fmt: skip
_PK, _UUID, _OEUVRE, _TYPE, _INSTRUMENT, _TRANSPOSITION, _CLE, _PUPITRE, _ORDRE, _REMPLACEE_PAR, _SUPPRIME = range(11)
LIENS_OBJETS = ("oeuvre", "remplacee_par", "fichier", "instrument")


def _texte(valeur):
    return str(valeur) if valeur is not None else None


def _uuid_texte(brut):
    """uuid lu tel que la base le garde (32 chiffres hexadécimaux sous SQLite) -> forme « 8-4-4-4-12 »."""
    texte = str(brut).lower()
    if len(texte) != 32:
        return texte
    return f"{texte[:8]}-{texte[8:12]}-{texte[12:16]}-{texte[16:20]}-{texte[20:]}"


def _lignes_parties(parties):
    """Tuples CHAMPS_PARTIE ; l'uuid est lu en texte (le convertir en objet UUID coûte cher par milliers)."""
    champs = ("uuid_texte" if champ == "uuid" else champ for champ in CHAMPS_PARTIE)
    for ligne in parties.annotate(uuid_texte=Cast("uuid", CharField())).values_list(*champs):
        yield ligne[:_UUID] + (_uuid_texte(ligne[_UUID]),) + ligne[_UUID + 1 :]


class Correspondances:
    def __init__(self, oeuvres=None):
        """oeuvres : objets Oeuvre (ou leurs pk) à préparer ; None = toutes les œuvres."""
        pks = None if oeuvres is None else {getattr(oeuvre, "pk", oeuvre) for oeuvre in oeuvres}
        self._portee = pks

        lignes = Partie.objects.all()
        choix = ChoixPartie.objets_actifs.values_list("utilisateur_id", "oeuvre_id", "ensemble__uuid", "partie_id", "supprime")
        repertoires = Repertoire.objets_actifs.values_list("ensemble__uuid", "oeuvre_id")
        if pks is not None:
            lignes = lignes.filter(oeuvre_id__in=pks)
            choix = choix.filter(oeuvre_id__in=pks)
            repertoires = repertoires.filter(oeuvre_id__in=pks)
        self._lignes = {ligne[_PK]: ligne for ligne in _lignes_parties(lignes)}
        self._choix = list(choix)

        # Une partie choisie peut appartenir à une autre œuvre (rare) : on la charge, avec ses versions.
        self._hors_portee = set()
        a_charger = {element[3] for element in self._choix if element[3]} - set(self._lignes)
        while a_charger:
            nouvelles = list(_lignes_parties(Partie.objects.filter(pk__in=a_charger)))
            for ligne in nouvelles:
                self._lignes[ligne[_PK]] = ligne
                self._hors_portee.add(ligne[_PK])
            a_charger = {ligne[_REMPLACEE_PAR] for ligne in nouvelles if ligne[_REMPLACEE_PAR]} - set(self._lignes)

        # uuid (texte) des parties, des œuvres et des instruments, par clé primaire.
        self._uuid_partie = {pk: ligne[_UUID] for pk, ligne in self._lignes.items()}
        versions_absentes = {ligne[_REMPLACEE_PAR] for ligne in self._lignes.values() if ligne[_REMPLACEE_PAR]} - set(self._uuid_partie)
        if versions_absentes:
            self._uuid_partie.update((pk, str(u)) for pk, u in Partie.objects.filter(pk__in=versions_absentes).values_list("pk", "uuid"))
        self._pk_partie = {uuid: pk for pk, uuid in self._uuid_partie.items() if pk in self._lignes}
        ids_oeuvres = {ligne[_OEUVRE] for ligne in self._lignes.values()}
        uuids_oeuvres = Oeuvre.objects.values_list("pk", "uuid")
        if pks is not None:
            uuids_oeuvres = uuids_oeuvres.filter(pk__in=ids_oeuvres | pks)
        self._uuid_oeuvre = {pk: str(u) for pk, u in uuids_oeuvres}
        instruments = list(Instrument.objects.all())
        self._instruments = [donnees_instrument(instrument) for instrument in instruments]
        self._instruments_par_pk = {instrument.pk: str(instrument.uuid) for instrument in instruments}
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
        for ligne in self._lignes.values():
            self._parties_par_oeuvre.setdefault(self._uuid_oeuvre[ligne[_OEUVRE]], []).append(self._donnees_partie(ligne))
        self._choix_par_oeuvre = {}
        for utilisateur_id, oeuvre_id, ensemble, partie_id, supprime in self._choix:
            oeuvre = self._uuid_oeuvre[oeuvre_id]
            self._choix_par_oeuvre.setdefault(oeuvre, []).append(
                {
                    "utilisateur": _texte(self._profils.get(utilisateur_id)),
                    "oeuvre": oeuvre,
                    "ensemble": _texte(ensemble),
                    "partie": self._uuid_partie.get(partie_id) if partie_id else None,
                    "supprime": supprime,
                }
            )
        self._repertoires_par_oeuvre = {}
        for ensemble, oeuvre_id in repertoires:
            oeuvre = self._uuid_oeuvre[oeuvre_id]
            self._repertoires_par_oeuvre.setdefault(oeuvre, []).append({"ensemble": str(ensemble), "oeuvre": oeuvre, "supprime": False})
        # Parties choisies hors de leur œuvre : ajoutées aux données de chaque œuvre qui les choisit.
        self._extras_par_oeuvre = {}
        for _utilisateur, oeuvre_id, _ensemble, partie_id, _supprime in self._choix:
            ligne = self._lignes.get(partie_id) if partie_id else None
            oeuvre = self._uuid_oeuvre[oeuvre_id]
            while ligne is not None and ligne[_OEUVRE] != oeuvre_id:
                self._extras_par_oeuvre.setdefault(oeuvre, {})[ligne[_UUID]] = self._donnees_partie(ligne)
                ligne = self._lignes.get(ligne[_REMPLACEE_PAR]) if ligne[_REMPLACEE_PAR] else None

        self._cache = {}
        self._objets = {}  # pk -> Partie, construits à la demande
        self._tous_charges = False

    def _donnees_partie(self, ligne):
        return {
            "uuid": ligne[_UUID],
            "oeuvre": self._uuid_oeuvre[ligne[_OEUVRE]],
            "type": ligne[_TYPE],
            "instrument": self._instruments_par_pk.get(ligne[_INSTRUMENT]) if ligne[_INSTRUMENT] else None,
            "transposition": ligne[_TRANSPOSITION],
            "cle": ligne[_CLE],
            "pupitre": ligne[_PUPITRE],
            "ordre": ligne[_ORDRE],
            "remplacee_par": self._uuid_partie.get(ligne[_REMPLACEE_PAR]) if ligne[_REMPLACEE_PAR] else None,
            "supprime": ligne[_SUPPRIME],
        }

    def profil(self, utilisateur):
        """uuid (texte) du Profil d'un compte : c'est lui qui désigne la personne dans les règles."""
        return _texte(self._profils.get(getattr(utilisateur, "pk", utilisateur)))

    def uuid_partie(self, utilisateur, oeuvre, ensemble=None):
        """§7.2 : uuid (texte) de la partie, TACET ou None, sans construire d'objet Django."""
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
            self._cache[cle] = ma_partie_donnees(donnees, self.profil(utilisateur), uuid_oeuvre, uuid_ensemble)
        return self._cache[cle]

    def partie(self, utilisateur, oeuvre, ensemble=None):
        """§7.2 : Partie, TACET ou None (rien ne correspond)."""
        resultat = self.uuid_partie(utilisateur, oeuvre, ensemble)
        if resultat in (None, TACET):
            return resultat
        pk = self._pk_partie.get(resultat)
        if pk is not None and pk not in self._objets and not self._tous_charges:
            self._charger_tout()
        return self._objets.get(pk)

    def parties_de(self, utilisateur, oeuvres, ensemble=None):
        """{pk de l'œuvre: Partie, TACET ou None} ; seules les parties renvoyées deviennent des objets (une requête)."""
        resultats = {oeuvre.pk: self.uuid_partie(utilisateur, oeuvre, ensemble) for oeuvre in oeuvres}
        voulues = {self._pk_partie.get(r) for r in resultats.values() if r not in (None, TACET)} - {None} - set(self._objets)
        if voulues:
            for partie in Partie.objects.select_related(*LIENS_OBJETS).filter(pk__in=voulues):
                self._objets[partie.pk] = partie
        return {
            pk: r if r in (None, TACET) else self._objets.get(self._pk_partie.get(r))
            for pk, r in resultats.items()
        }

    def _charger_tout(self):
        """Les objets Partie de toutes les œuvres préparées (et des parties choisies hors de leur œuvre)."""
        parties = Partie.objects.select_related(*LIENS_OBJETS)
        if self._portee is not None:
            parties = parties.filter(oeuvre_id__in=self._portee)
        for partie in parties:
            self._objets.setdefault(partie.pk, partie)
        manquantes = self._hors_portee - set(self._objets)
        if manquantes:
            for partie in Partie.objects.select_related(*LIENS_OBJETS).filter(pk__in=manquantes):
                self._objets.setdefault(partie.pk, partie)
        self._tous_charges = True

    def a_un_pupitre(self, utilisateur, ensemble=None):
        """Vrai si le compte a au moins un pupitre (dans cette formation si elle est donnée)."""
        profil = self.profil(utilisateur)
        return any(
            p["utilisateur"] == profil and (ensemble is None or p["ensemble"] == str(ensemble.uuid))
            for p in self._pupitres
        )
