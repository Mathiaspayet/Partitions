"""Demandes « Remplacer le PDF » d'une partie (web.models.DemandeRemplacement)."""
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("web", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="DemandeRemplacement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("import_uuid", models.UUIDField(unique=True)),
                ("partie_uuid", models.UUIDField(db_index=True)),
                ("oeuvre_uuid", models.UUIDField(db_index=True)),
                (
                    "etat",
                    models.CharField(
                        choices=[
                            ("attente", "En préparation"),
                            ("validation", "Rangement en cours"),
                            ("terminee", "Terminé"),
                            ("echec", "À reprendre"),
                        ],
                        default="attente",
                        max_length=12,
                    ),
                ),
                ("message", models.TextField(blank=True)),
                ("cree_le", models.DateTimeField(default=django.utils.timezone.now)),
                ("modifie_le", models.DateTimeField(auto_now=True)),
                (
                    "par",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"verbose_name": "demande de remplacement", "ordering": ["-cree_le", "-id"]},
        ),
    ]
