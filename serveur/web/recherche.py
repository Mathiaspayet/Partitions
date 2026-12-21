"""
Recherche de la bibliothèque (web:bibliotheque, B5) : texte, filtres, tri.

La recherche se fait sans tenir compte des accents ni des majuscules (contrats/normalisation.json) :
chaque mot tapé doit se trouver dans le titre, le sous-titre, le compositeur, l'arrangeur, le parolier,
le genre, la tonalité, l'éditeur, la référence ou les étiquettes. Une bibliothèque de quelques milliers
d'œuvres se filtre en mémoire en quelques millisecondes.
"""
from dataclasses import dataclass, field

from django.db.models import Count, Q

from bibliotheque.models import Ensemble, Favori, Instrument, Oeuvre, Partie, Repertoire
from bibliotheque.normalisation import normaliser

from .correspondances import TACET, Correspondances

TRIS = {
    "titre": "Titre",
    "compositeur": "Compositeur",
    "recent": "Derniers ajouts",
    "duree": "Durée",
}
PAR_PAGE = 48


@dataclass
class Criteres:
    texte: str = ""
    formation: str = ""  # uuid d'un Ensemble
    statut: str = ""  # statut de répertoire dans cette formation
    genre: str = ""
    instrument: str = ""  # uuid d'un Instrument
    mes_parties: bool = False
    favoris: bool = False
    tri: str = "titre"

    @classmethod
    def depuis(cls, donnees):
        tri = donnees.get("tri") or "titre"
        return cls(
            texte=(donnees.get("q") or "").strip()[:200],
            formation=(donnees.get("formation") or "").strip(),
            statut=(donnees.get("statut") or "").strip(),
            genre=(donnees.get("genre") or "").strip(),
            instrument=(donnees.get("instrument") or "").strip(),
            mes_parties=donnees.get("mes_parties") in ("1", "on", "oui", "true"),
            favoris=donnees.get("favoris") in ("1", "on", "oui", "true"),
            tri=tri if tri in TRIS else "titre",
        )

    @property
    def actifs(self):
        """Vrai si au moins un filtre est posé (pour proposer « Tout effacer »)."""
        return bool(self.texte or self.formation or self.genre or self.instrument or self.mes_parties or self.favoris)


@dataclass
class Resultat:
    oeuvre: Oeuvre
    vignette: Partie | None = None
    ma_partie: Partie | None = None
    tacet: bool = False
    nb_parties: int = 0
    favori: bool = False
    statuts: list = field(default_factory=list)


def texte_de(oeuvre):
    morceaux = [
        oeuvre.titre, oeuvre.sous_titre, oeuvre.compositeur, oeuvre.arrangeur, oeuvre.parolier, oeuvre.genre,
        oeuvre.tonalite, oeuvre.editeur, oeuvre.reference, " ".join(str(e) for e in oeuvre.etiquettes or []),
    ]  # fmt: skip
    return normaliser(" ".join(m for m in morceaux if m))


def chercher(criteres, utilisateur):
    """Renvoie la liste des Resultat (toutes les pages), triée."""
    oeuvres = Oeuvre.objets_actifs.all()
    if criteres.formation:
        lignes = Repertoire.objets_actifs.filter(ensemble__uuid=criteres.formation)
        if criteres.statut:
            lignes = lignes.filter(statut=criteres.statut)
        oeuvres = oeuvres.filter(pk__in=lignes.values("oeuvre_id"))
    if criteres.genre:
        oeuvres = oeuvres.filter(genre__iexact=criteres.genre)
    if criteres.instrument:
        oeuvres = oeuvres.filter(
            pk__in=Partie.objets_actifs.filter(instrument__uuid=criteres.instrument, remplacee_par__isnull=True).values("oeuvre_id")
        )
    if criteres.favoris:
        oeuvres = oeuvres.filter(pk__in=Favori.objets_actifs.filter(utilisateur=utilisateur).values("oeuvre_id"))
    oeuvres = list(oeuvres.annotate(nb=Count("parties", filter=Q(parties__supprime=False, parties__remplacee_par__isnull=True))))

    if criteres.texte:
        mots = normaliser(criteres.texte).split()
        oeuvres = [o for o in oeuvres if all(mot in texte_de(o) for mot in mots)]

    correspondances = Correspondances(oeuvres)
    favoris = set(Favori.objets_actifs.filter(utilisateur=utilisateur).values_list("oeuvre_id", flat=True))
    premieres = {}
    for partie in (
        Partie.objets_actifs.filter(oeuvre_id__in=[o.pk for o in oeuvres], remplacee_par__isnull=True)
        .select_related("fichier", "instrument")
        .order_by("oeuvre_id", "ordre", "id")
    ):
        premieres.setdefault(partie.oeuvre_id, partie)

    resultats = []
    for oeuvre in oeuvres:
        trouvee = correspondances.partie(utilisateur, oeuvre)
        ma_partie = trouvee if trouvee not in (None, TACET) else None
        if criteres.mes_parties and ma_partie is None:
            continue
        resultats.append(
            Resultat(
                oeuvre=oeuvre,
                vignette=ma_partie or premieres.get(oeuvre.pk),
                ma_partie=ma_partie,
                tacet=trouvee == TACET,
                nb_parties=oeuvre.nb,
                favori=oeuvre.pk in favoris,
            )
        )

    if criteres.tri == "compositeur":
        resultats.sort(key=lambda r: (normaliser(r.oeuvre.compositeur) or "~", r.oeuvre.titre_tri))
    elif criteres.tri == "recent":
        resultats.sort(key=lambda r: -r.oeuvre.pk)
    elif criteres.tri == "duree":
        resultats.sort(key=lambda r: (r.oeuvre.duree_secondes is None, r.oeuvre.duree_secondes or 0, r.oeuvre.titre_tri))
    else:
        resultats.sort(key=lambda r: (r.oeuvre.titre_tri, r.oeuvre.pk))
    return resultats


def choix_des_filtres():
    """Les listes des menus de filtres : formations, genres, instruments (ceux qui ont des parties)."""
    genres = sorted(
        {g.strip() for g in Oeuvre.objets_actifs.exclude(genre="").values_list("genre", flat=True) if g.strip()},
        key=normaliser,
    )
    instruments = Instrument.objets_actifs.filter(
        pk__in=Partie.objets_actifs.filter(remplacee_par__isnull=True).values("instrument_id")
    ).order_by("ordre", "nom")
    return {
        "formations": Ensemble.objets_actifs.order_by("archive", "nom"),
        "genres": genres,
        "instruments": instruments,
        "statuts": Repertoire.Statut.choices,
        "tris": TRIS,
    }
