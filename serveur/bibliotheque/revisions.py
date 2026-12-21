"""
Révisions des objets synchronisables (architecture §4.0.1).

Chaque écriture d'un objet synchronisable (création, modification, mise à la corbeille,
restauration) reçoit une révision neuve, strictement plus grande que toutes celles déjà données,
DANS LA MÊME TRANSACTION que l'écriture de la ligne. Les tablettes tirent ensuite « tout ce qui a
une révision > N » : comme la révision et la ligne sont validées ensemble, une tablette ne peut
jamais rater une écriture.

Ce module contient aussi les garde-fous qui empêchent de contourner cette règle :
- le QuerySet des modèles synchronisables refuse update(), bulk_create(), bulk_update() et
  delete() (qui écriraient sans révision) ;
- Model.delete() n'est permis qu'à l'intérieur de effacement_autorise(), utilisé seulement par
  bibliotheque.corbeille.vider_corbeille().
"""
import contextlib
import contextvars

from django.db import connection, models, transaction

# Vrai seulement pendant bibliotheque.corbeille.vider_corbeille().
_effacement_autorise = contextvars.ContextVar("effacement_autorise", default=False)


def prochaine():
    """
    Tire la révision suivante (1, 2, 3...) et la renvoie.

    Doit être appelée dans un transaction.atomic() qui contient aussi l'écriture de la ligne :
    sinon RuntimeError. Une seule requête, atomique même entre deux processus :
    UPDATE ... SET valeur = valeur + 1 ... RETURNING valeur.
    """
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError(
            "prochaine() doit être appelée dans un transaction.atomic() qui contient aussi "
            "l'écriture de l'objet (architecture §4.0.1)."
        )
    with connection.cursor() as curseur:
        curseur.execute("UPDATE bibliotheque_compteur SET valeur = valeur + 1 WHERE id = 1 RETURNING valeur")
        ligne = curseur.fetchone()
        if ligne is None:
            # Ligne absente (base vidée par un test « TransactionTestCase ») : on la recrée, en
            # repartant au-dessus de toute révision encore présente.
            curseur.execute(
                "INSERT INTO bibliotheque_compteur (id, valeur) VALUES (1, %s) ON CONFLICT (id) DO NOTHING",
                [_plus_haute_revision(curseur)],
            )
            curseur.execute("UPDATE bibliotheque_compteur SET valeur = valeur + 1 WHERE id = 1 RETURNING valeur")
            ligne = curseur.fetchone()
    return ligne[0]


def _plus_haute_revision(curseur):
    from django.apps import apps

    plus_haute = 0
    for modele in apps.get_app_config("bibliotheque").get_models():
        if any(champ.name == "revision" for champ in modele._meta.concrete_fields) and hasattr(modele, "TYPE_SYNCHRO"):
            curseur.execute(f"SELECT MAX(revision) FROM {modele._meta.db_table}")  # noqa: S608 - nom de table
            valeur = curseur.fetchone()[0]
            plus_haute = max(plus_haute, valeur or 0)
    return plus_haute


def valeur_actuelle():
    """La dernière révision attribuée (0 si aucune)."""
    with connection.cursor() as curseur:
        curseur.execute("SELECT valeur FROM bibliotheque_compteur WHERE id = 1")
        ligne = curseur.fetchone()
    return ligne[0] if ligne else 0


def enregistrer_tous(objets, **options):
    """
    Enregistre plusieurs objets synchronisables dans UNE transaction, un save() par objet
    (chacun reçoit sa révision). Remplace bulk_create() et bulk_update(), interdits.
    Les options (par exemple contenu=False) sont passées à chaque save().
    """
    objets = list(objets)
    with transaction.atomic():
        for objet in objets:
            objet.save(**options)
    return objets


@contextlib.contextmanager
def effacement_autorise():
    """
    Permet Model.delete() et QuerySet.delete() sur les modèles synchronisables le temps du bloc.
    Réservé à bibliotheque.corbeille.vider_corbeille() (action humaine explicite, §4.0.5).
    """
    jeton = _effacement_autorise.set(True)
    try:
        yield
    finally:
        _effacement_autorise.reset(jeton)


def effacement_est_autorise():
    return _effacement_autorise.get()


class SynchronisableQuerySet(models.QuerySet):
    """QuerySet qui refuse toute écriture en masse (elle n'attribuerait pas de révision)."""

    def _refuser(self, quoi, remplacement):
        raise NotImplementedError(
            f"{quoi} est interdit sur un modèle synchronisable ({self.model.__name__}) : "
            f"utilisez {remplacement} (architecture §4.0.1)."
        )

    def update(self, **kwargs):
        self._refuser("QuerySet.update()", "un save() par objet, ou revisions.enregistrer_tous()")

    def bulk_create(self, *args, **kwargs):
        self._refuser("bulk_create()", "revisions.enregistrer_tous()")

    def bulk_update(self, *args, **kwargs):
        self._refuser("bulk_update()", "revisions.enregistrer_tous()")

    def delete(self):
        if effacement_est_autorise():
            return super().delete()
        self._refuser("QuerySet.delete()", "corbeille.mettre_a_la_corbeille()")

    # Les requêtes internes de Django (suppression en cascade) passent par _raw_delete : on ne
    # les bloque pas, elles ne sont atteintes que depuis un delete() déjà autorisé.


class SynchronisableManager(models.Manager.from_queryset(SynchronisableQuerySet)):
    """Gestionnaire « objects » : tous les objets, pierres tombales comprises."""


class ActifsManager(SynchronisableManager):
    """Gestionnaire « objets_actifs » : seulement les objets qui ne sont pas à la corbeille."""

    def get_queryset(self):
        return super().get_queryset().filter(supprime=False)
