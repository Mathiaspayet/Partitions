"""
Rôle, formations visibles et cercle de partage des comptes.

Les comptes déjà là gardent exactement ce qu'ils avaient : tous administrateurs, toutes les formations
cochées, et tous en partage entre eux. Rejouable : s'il y a déjà un administrateur, rien n'est touché.
"""
from django.conf import settings
from django.db import migrations, models


def garder_les_droits_actuels(apps, schema_editor):
    EtatCompte = apps.get_model("comptes", "EtatCompte")
    Ensemble = apps.get_model("bibliotheque", "Ensemble")
    Compte = apps.get_model(settings.AUTH_USER_MODEL)

    if EtatCompte.objects.filter(administrateur=True).exists():
        return
    etats = [EtatCompte.objects.get_or_create(utilisateur=compte)[0] for compte in Compte.objects.order_by("pk")]
    formations = list(Ensemble.objects.all())
    for etat in etats:
        etat.administrateur = True
        etat.save(update_fields=["administrateur"])
        etat.formations.set(formations)
        # Modèle historique : le partage n'y est pas symétrique, chaque sens est écrit.
        etat.partage_avec.set([autre for autre in etats if autre.pk != etat.pk])


class Migration(migrations.Migration):
    dependencies = [
        ("bibliotheque", "0006_auteurs"),
        ("comptes", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="etatcompte",
            name="administrateur",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="etatcompte",
            name="formations",
            field=models.ManyToManyField(blank=True, related_name="+", to="bibliotheque.ensemble"),
        ),
        migrations.AddField(
            model_name="etatcompte",
            name="partage_avec",
            field=models.ManyToManyField(blank=True, to="comptes.etatcompte"),
        ),
        migrations.AddField(
            model_name="etatcompte",
            name="revision_droits",
            field=models.BigIntegerField(default=0),
        ),
        migrations.RunPython(garder_les_droits_actuels, migrations.RunPython.noop),
    ]
