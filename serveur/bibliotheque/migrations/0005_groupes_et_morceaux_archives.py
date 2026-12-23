"""
Données : familles de pupitres des instruments, et statut « archivé » du répertoire devenu personnel.

1. Instrument.groupe des instruments de la liste de départ, reconnus par leur nom, sinon par un synonyme (un
   instrument renommé garde son ancien nom en synonyme). Un groupe déjà rempli n'est jamais changé.
2. Chaque ligne de répertoire « archive » devient un MorceauArchive par compte ayant un pupitre dans la
   formation (aucun pupitre : par compte), et repasse à « actuel ». Une ligne partie à la corbeille avec son
   morceau ou sa formation donne des MorceauArchive du même lot : la restaurer rend aussi les archivages.
   Une ligne retirée du répertoire n'en donne aucun.

Chaque ligne écrite reçoit sa révision (§4.0.1). Rejouable : ce qui est déjà fait n'est pas refait.
"""
from django.conf import settings
from django.db import migrations

from bibliotheque.identifiants import uuid_morceau_archive
from bibliotheque.normalisation import normaliser

GROUPES = {
    "Flûtes": ("Piccolo", "Flûte", "Flûte alto", "Flûte à bec"),
    "Hautbois": ("Hautbois", "Cor anglais"),
    "Bassons": ("Basson", "Contrebasson"),
    "Clarinettes": (
        "Petite clarinette", "Clarinette", "Clarinette alto", "Clarinette basse", "Clarinette contrebasse",
    ),
    "Saxophones": (
        "Saxophone sopranino", "Saxophone soprano", "Saxophone alto", "Saxophone ténor", "Saxophone baryton",
        "Saxophone basse",
    ),
    "Trompettes": ("Cornet", "Bugle", "Trompette"),
    "Trombones": ("Trombone", "Trombone basse"),
    "Basses": ("Baryton", "Euphonium", "Tuba"),
    "Percussions": (
        "Timbales", "Caisse claire", "Grosse caisse", "Cymbales", "Triangle", "Tambourin", "Batterie", "Percussions",
        "Percussions latines", "Glockenspiel", "Xylophone", "Vibraphone", "Marimba", "Cloches tubulaires",
    ),
    "Voix": ("Chant", "Chœurs", "Soprano", "Mezzo-soprano", "Contralto"),
}  # fmt: skip


def enregistrer(Compteur, objet, **options):
    """L'écriture d'un modèle historique avec sa révision ; la migration entière est une transaction."""
    compteur, _ = Compteur.objects.get_or_create(id=1, defaults={"valeur": 0})
    compteur.valeur += 1
    compteur.save()
    objet.revision = compteur.valeur
    objet.save(**options)


def ranger_les_instruments(apps, schema_editor):
    Compteur = apps.get_model("bibliotheque", "Compteur")
    Instrument = apps.get_model("bibliotheque", "Instrument")

    par_nom = {normaliser(nom): groupe for groupe, noms in GROUPES.items() for nom in noms}
    for instrument in Instrument.objects.filter(groupe="").order_by("ordre", "id"):
        formes = [normaliser(instrument.nom), *(instrument.synonymes or [])]
        groupe = next((par_nom[forme] for forme in formes if forme in par_nom), None)
        if groupe is not None:
            instrument.groupe = groupe
            enregistrer(Compteur, instrument, update_fields=["groupe", "revision", "modifie_le"])


def rendre_les_archives_personnelles(apps, schema_editor):
    Compteur = apps.get_model("bibliotheque", "Compteur")
    MorceauArchive = apps.get_model("bibliotheque", "MorceauArchive")
    Profil = apps.get_model("bibliotheque", "Profil")
    Pupitre = apps.get_model("bibliotheque", "Pupitre")
    Repertoire = apps.get_model("bibliotheque", "Repertoire")

    profils = dict(Profil.objects.order_by("utilisateur_id").values_list("utilisateur_id", "uuid"))
    archivees = Repertoire.objects.filter(statut="archive").select_related("ensemble", "oeuvre").order_by("id")
    for ligne in list(archivees):
        if not (ligne.supprime and ligne.suppression_directe):
            pupitres = Pupitre.objects.filter(ensemble_id=ligne.ensemble_id)
            joueurs = {
                utilisateur
                for utilisateur, supprime, lot in pupitres.values_list("utilisateur_id", "supprime", "lot_suppression")
                if not supprime or (ligne.supprime and lot is not None and lot == ligne.lot_suppression)
            }
            for utilisateur in sorted(joueurs & set(profils)) or list(profils):
                uuid = uuid_morceau_archive(profils[utilisateur], ligne.ensemble.uuid, ligne.oeuvre.uuid)
                if not MorceauArchive.objects.filter(uuid=uuid).exists():
                    enregistrer(
                        Compteur,
                        MorceauArchive(
                            uuid=uuid,
                            utilisateur_id=utilisateur,
                            ensemble_id=ligne.ensemble_id,
                            oeuvre_id=ligne.oeuvre_id,
                            modifie_le_contenu=ligne.modifie_le_contenu,
                            supprime=ligne.supprime,
                            supprime_le=ligne.supprime_le,
                            lot_suppression=ligne.lot_suppression,
                        ),
                    )
        ligne.statut = "actuel"
        enregistrer(Compteur, ligne, update_fields=["statut", "revision", "modifie_le"])


class Migration(migrations.Migration):
    dependencies = [
        ("bibliotheque", "0004_groupe_archives_et_auteurs"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(ranger_les_instruments, migrations.RunPython.noop),
        migrations.RunPython(rendre_les_archives_personnelles, migrations.RunPython.noop),
    ]
