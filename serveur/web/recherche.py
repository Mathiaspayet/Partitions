"""
Recherche de la bibliothèque (web:bibliotheque, B5) : texte, filtres, tri.

La recherche se fait sans tenir compte des accents ni des majuscules (contrats/normalisation.json) :
chaque mot tapé doit se trouver dans le titre, le sous-titre, le compositeur, l'arrangeur, le parolier,
le genre, la tonalité, l'éditeur, la référence ou les étiquettes. Une bibliothèque de quelques milliers
d'œuvres se filtre en mémoire ; seule la page affichée (48 œuvres) reçoit sa vignette et « ma partie »,
sauf pour le filtre « Où j'ai une partie », qui la calcule pour toutes les œuvres filtrées, sans objet
Django (web.correspondances). Moins d'une seconde pour 2000 œuvres de 25 parties.
"""
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from django.db.models import Count, Q

from bibliotheque import droits
from bibliotheque.libelles import NOMS_TRANSPOSITION
from bibliotheque.models import Ensemble, Favori, Instrument, Oeuvre, Partie, Repertoire
from bibliotheque.normalisation import ARTICLES, normaliser

from .correspondances import TACET, Correspondances

TRIS = {
    "titre": "Titre",
    "compositeur": "Compositeur",
    "recent": "Derniers ajouts",
    "duree": "Durée",
}
# Le même tri, dit à côté du nombre d'œuvres quand ce n'est pas celui d'habitude : le menu est dans les filtres repliés.
TRIS_DITS = {"compositeur": "par compositeur", "recent": "derniers ajouts d'abord", "duree": "par durée"}
PAR_PAGE = 48
APOSTROPHES = "'’ʼ`´"


def _uuid_lu(valeur):
    """L'uuid écrit dans l'adresse, ou « » (aucun filtre) s'il est illisible : jamais une page d'erreur."""
    try:
        return str(uuid.UUID((valeur or "").strip()))
    except ValueError:
        return ""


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
            formation=_uuid_lu(donnees.get("formation")),
            statut=(donnees.get("statut") or "").strip(),
            genre=(donnees.get("genre") or "").strip(),
            instrument=_uuid_lu(donnees.get("instrument")),
            mes_parties=donnees.get("mes_parties") in ("1", "on", "oui", "true"),
            favoris=donnees.get("favoris") in ("1", "on", "oui", "true"),
            tri=tri if tri in TRIS else "titre",
        )

    @property
    def actifs(self):
        """Vrai si au moins un filtre est posé (pour proposer « Tout effacer »)."""
        return bool(self.texte or self.formation or self.genre or self.instrument or self.mes_parties or self.favoris)

    @property
    def tri_dit(self):
        return TRIS_DITS.get(self.tri, "")


@dataclass
class Resultat:
    oeuvre: Oeuvre
    vignette: Partie | None = None
    ma_partie: Partie | None = None
    tacet: bool = False
    nb_parties: int = 0
    favori: bool = False
    statuts: list = field(default_factory=list)

    @property
    def titre(self):
        """(article, reste) : l'article s'écrit en clair, le mot qui range le morceau en gras."""
        return separer_article(self.oeuvre.titre)

    @property
    def libelle(self):
        """« Clarinette 1 » : la transposition n'est écrite que si ce n'est pas celle, habituelle, de l'instrument."""
        partie, instrument = self.ma_partie, self.ma_partie.instrument
        if partie.libelle or instrument is None or partie.transposition != instrument.transposition_defaut:
            return partie.libelle_affiche
        return partie.libelle_affiche.replace(f" en {NOMS_TRANSPOSITION.get(partie.transposition)}", "", 1)


def separer_article(titre):
    """« La balançoire » -> (« La », « balançoire ») ; « L'homme à la valise » -> (« L' », « homme à la valise »)."""
    trouve = re.match(rf"\s*([^\W\d_]+)(\s+|[{APOSTROPHES}]\s*)(?=\S)", titre)
    if trouve is None or normaliser(trouve[1]) not in ARTICLES:
        return "", titre
    return trouve[0].lstrip(), titre[trouve.end():]


def texte_de(oeuvre):
    morceaux = [
        oeuvre.titre, oeuvre.sous_titre, oeuvre.compositeur, oeuvre.arrangeur, oeuvre.parolier, oeuvre.genre,
        oeuvre.tonalite, oeuvre.editeur, oeuvre.reference, " ".join(str(e) for e in oeuvre.etiquettes or []),
    ]  # fmt: skip
    texte = " ".join(m for m in morceaux if m)
    # « J'veux du silence » se trouve aussi en tapant « jveux », « L'homme » en tapant « lhomme ».
    colle = texte.translate({ord(a): None for a in APOSTROPHES})
    return normaliser(texte) + (f" {normaliser(colle)}" if colle != texte else "")


def _cle_de_tri(tri):
    """Clé de tri des œuvres : aucun tri ne dépend de « ma partie », on trie donc avant de la calculer."""
    if tri == "compositeur":
        return lambda o: (normaliser(o.compositeur) or "~", o.titre_tri)
    if tri == "recent":
        return lambda o: -o.pk
    if tri == "duree":
        return lambda o: (o.duree_secondes is None, o.duree_secondes or 0, o.titre_tri)
    return lambda o: (o.titre_tri, o.pk)


# À lire avec chaque œuvre donnée à Resultats (« nb »).
NB_PARTIES = Count("parties", filter=Q(parties__supprime=False, parties__remplacee_par__isnull=True))


class Resultats(Sequence):
    """
    Les œuvres trouvées, triées, comme une liste de Resultat (Paginator la découpe). Seule la tranche
    lue (une page de 48) est préparée : « ma partie », vignette et favori. Avant (constat WL-03), tout
    était préparé pour toute la bibliothèque à chaque page : 10 s pour 2000 œuvres.
    """

    def __init__(self, oeuvres, utilisateur, correspondances=None):
        self._oeuvres = oeuvres
        self._utilisateur = utilisateur
        self._correspondances = correspondances  # déjà préparée pour toutes (« Où j'ai une partie »)
        self._favoris = None

    def __len__(self):
        return len(self._oeuvres)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return self._preparer(self._oeuvres[index])
        return self._preparer([self._oeuvres[index]])[0]

    def __iter__(self):
        return iter(self._preparer(self._oeuvres))

    def _preparer(self, oeuvres):
        if not oeuvres:
            return []
        correspondances = self._correspondances or Correspondances(oeuvres)
        trouvees = correspondances.parties_de(self._utilisateur, oeuvres)
        if self._favoris is None:
            self._favoris = set(Favori.objets_actifs.filter(utilisateur=self._utilisateur).values_list("oeuvre_id", flat=True))
        # Vignette : ma partie, sinon la première partie de l'œuvre (seulement pour les œuvres de la tranche).
        sans_partie = [o.pk for o in oeuvres if trouvees[o.pk] in (None, TACET)]
        premieres = {}
        if sans_partie:
            for partie in (
                Partie.objets_actifs.filter(oeuvre_id__in=sans_partie, remplacee_par__isnull=True)
                .select_related("fichier", "instrument")
                .order_by("oeuvre_id", "ordre", "id")
            ):
                premieres.setdefault(partie.oeuvre_id, partie)
        resultats = []
        for oeuvre in oeuvres:
            trouvee = trouvees[oeuvre.pk]
            ma_partie = trouvee if trouvee not in (None, TACET) else None
            resultats.append(
                Resultat(
                    oeuvre=oeuvre,
                    vignette=ma_partie or premieres.get(oeuvre.pk),
                    ma_partie=ma_partie,
                    tacet=trouvee == TACET,
                    nb_parties=oeuvre.nb,
                    favori=oeuvre.pk in self._favoris,
                )
            )
        return resultats


def chercher(criteres, utilisateur):
    """
    Les Resultat de toutes les pages, triés (Resultats : seule la page lue est préparée), parmi les œuvres que
    la personne voit (§4.7). Une formation qu'elle ne voit pas ne filtre rien : aucun résultat.
    """
    regard = droits.Regard(utilisateur)
    oeuvres = regard.visibles(Oeuvre).filter(supprime=False)
    if criteres.formation:
        lignes = regard.visibles(Repertoire).filter(supprime=False, ensemble__uuid=criteres.formation)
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
    oeuvres = list(oeuvres.annotate(nb=NB_PARTIES))

    if criteres.texte:
        mots = normaliser(criteres.texte).split()
        oeuvres = [o for o in oeuvres if all(mot in texte_de(o) for mot in mots)]
    oeuvres.sort(key=_cle_de_tri(criteres.tri))

    correspondances = None
    if criteres.mes_parties:
        # « Où j'ai une partie » a besoin de « ma partie » pour toutes les œuvres filtrées : calcul
        # allégé (uuid seulement, sans objet Django) ; la page n'en construira que 48.
        correspondances = Correspondances(oeuvres)
        oeuvres = [o for o in oeuvres if correspondances.uuid_partie(utilisateur, o) not in (None, TACET)]
    return Resultats(oeuvres, utilisateur, correspondances)


def choix_des_filtres(utilisateur):
    """Les listes des menus de filtres, d'après ce que la personne voit : formations, genres, instruments."""
    regard = droits.Regard(utilisateur)
    oeuvres = regard.visibles(Oeuvre).filter(supprime=False)
    genres = sorted(
        {g.strip() for g in oeuvres.exclude(genre="").values_list("genre", flat=True) if g.strip()},
        key=normaliser,
    )
    instruments = Instrument.objets_actifs.filter(
        pk__in=regard.visibles(Partie).filter(supprime=False, remplacee_par__isnull=True).values("instrument_id")
    ).order_by("ordre", "nom")
    return {
        "formations": regard.visibles(Ensemble).filter(supprime=False).order_by("archive", "nom"),
        "genres": genres,
        "instruments": instruments,
        "statuts": Repertoire.Statut.choices,
        "tris": TRIS,
    }


def filtres_poses(criteres, choix, parametres):
    """
    Les filtres en place (sans le texte ni le tri), à montrer quand le panneau est replié : une liste de
    {"libelle", "parametres"}, où « parametres » est l'adresse sans ce filtre-là. choix : choix_des_filtres() ;
    parametres : QueryDict de la page. Une formation ou un instrument que la personne ne voit pas n'est pas nommé.
    """

    def nomme(objets, identifiant, inconnu):
        return next((objet.nom for objet in objets if str(objet.uuid) == identifiant), inconnu)

    poses = []

    def ajouter(libelle, *noms):
        reste = parametres.copy()
        inutiles = [n for n, valeur in parametres.items() if not valeur or (n, valeur) == ("tri", "titre")]
        for nom in ("page", *noms, *inutiles):
            reste.pop(nom, None)
        poses.append({"libelle": libelle, "parametres": reste.urlencode()})

    if criteres.formation:
        ajouter(nomme(choix["formations"], criteres.formation, "Formation inconnue"), "formation", "statut")
        if criteres.statut:
            ajouter(dict(choix["statuts"]).get(criteres.statut, criteres.statut), "statut")
    if criteres.genre:
        ajouter(criteres.genre, "genre")
    if criteres.instrument:
        ajouter(nomme(choix["instruments"], criteres.instrument, "Instrument inconnu"), "instrument")
    if criteres.mes_parties:
        ajouter("Où j'ai une partie", "mes_parties")
    if criteres.favoris:
        ajouter("Mes favoris", "favoris")
    return poses
