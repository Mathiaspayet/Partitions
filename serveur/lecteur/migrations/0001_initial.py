"""Migration initiale vide : l'application « lecteur » n'a pas encore de modèle.

Les migrations du module lecteur commencent donc à 0002 (règle commune du socle).
"""
from django.db import migrations


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = []
