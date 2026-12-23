"""
Setlist.deposee_par : le simple utilisateur dont la tablette a rendu au NAS, après une restauration, la setlist d'un
autre (architecture §4.7, §6.4.1). Vide partout au départ : rien ne change pour les setlists existantes.
"""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("bibliotheque", "0006_auteurs"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="setlist",
            name="deposee_par",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
