"""Import.doublon_import : l'import qui avait déjà reçu le même fichier (doublon_parties, §12.11)."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importation", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="import",
            name="doublon_import",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="doublons_recus",
                to="importation.import",
            ),
        ),
    ]
