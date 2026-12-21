"""
Nouvelle version d'une partie (architecture §4.1 et §9).

Le fichier d'une partie ne change jamais. « Remplacer le PDF » (web) ou l'option d'import
« nouvelle version de… » crée donc une NOUVELLE partie avec les mêmes champs :
- pages (rotation, rognage, coupure) et ordre de lecture sont recopiés si le nouveau PDF a le même
  nombre de pages, remis à zéro sinon ;
- l'ancienne reçoit remplacee_par et reste lisible dans « Anciennes versions », avec ses annotations ;
- les choix de partie (« ma partie pour ce morceau ») qui la visaient passent à la nouvelle.
"""
import copy

from django.db import transaction

from . import historique
from .models import ChoixPartie, Fichier, Partie

CHAMPS_RECOPIES = (
    "oeuvre_id",
    "type",
    "instrument_id",
    "transposition",
    "cle",
    "pupitre",
    "tonalite",
    "libelle",
    "ordre",
    "rognage_independant",
    "notes",
)


class RemplacementImpossible(ValueError):
    """Le remplacement est refusé ; le message, en français, dit pourquoi."""


def page_vierge():
    """Réglages d'une page sans rotation ni rognage (§5.3)."""
    return {"rotation": 0, "rognage": None, "rognage_auto": None, "coupure": None, "coupure_auto": None}


def remplacer_partie(ancienne, nouveau_fichier, *, par, via, uuid=None, pages=None, appareil=None):
    """
    Crée la nouvelle version de « ancienne » avec « nouveau_fichier » (un Fichier déjà rangé) et la
    renvoie. Facultatif : « uuid » de la nouvelle partie (import venu d'une tablette, §5.2) et
    « pages » (réglages trouvés par l'analyse du nouveau PDF, §5.3) ; sinon les pages sont recopiées
    ou remises à zéro selon le nombre de pages. Lève RemplacementImpossible.
    """
    with transaction.atomic():
        ancienne = Partie.objects.select_related("fichier", "oeuvre").get(pk=ancienne.pk)
        nouveau_fichier = Fichier.objects.get(pk=nouveau_fichier.pk)
        if ancienne.supprime:
            raise RemplacementImpossible("Cette partie est à la corbeille : restaurez-la avant de la remplacer.")
        if ancienne.remplacee_par_id is not None:
            raise RemplacementImpossible(
                "Cette partie a déjà été remplacée : remplacez plutôt sa version la plus récente."
            )
        if nouveau_fichier.pk == ancienne.fichier_id:
            raise RemplacementImpossible("Le nouveau PDF est le même que l'ancien : rien à remplacer.")

        meme_taille = nouveau_fichier.nb_pages == ancienne.fichier.nb_pages
        nouvelle = Partie(fichier=nouveau_fichier)
        for champ in CHAMPS_RECOPIES:
            setattr(nouvelle, champ, getattr(ancienne, champ))
        if pages is not None:
            nouvelle.pages = copy.deepcopy(pages)
        elif meme_taille and len(ancienne.pages or []) == nouveau_fichier.nb_pages:
            nouvelle.pages = copy.deepcopy(ancienne.pages)
        else:
            nouvelle.pages = [page_vierge() for _ in range(nouveau_fichier.nb_pages)]
        nouvelle.ordre_lecture = copy.deepcopy(ancienne.ordre_lecture) if meme_taille else None
        if uuid is not None:
            nouvelle.uuid = uuid
        nouvelle.save()

        ancienne.remplacee_par = nouvelle
        ancienne.save()

        choix_rediriges = 0
        for choix in ChoixPartie.objets_actifs.filter(partie=ancienne):
            choix.partie = nouvelle
            choix.save()
            choix_rediriges += 1

        historique.tracer(
            "remplacer",
            nouvelle,
            par=par,
            via=via,
            appareil=appareil,
            resume=f"Nouvelle version de la partie « {ancienne} » : l'ancienne reste dans « Anciennes versions ».",
            details={
                "ancienne": str(ancienne.uuid),
                "fichier_ancien": ancienne.fichier.sha256,
                "fichier_nouveau": nouveau_fichier.sha256,
                "pages_recopiees": pages is None and meme_taille,
                "choix_rediriges": choix_rediriges,
            },
        )
    return nouvelle
