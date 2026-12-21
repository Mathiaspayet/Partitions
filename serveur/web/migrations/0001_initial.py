"""Migration initiale vide : l'application « web » n'a pas encore de modèle.

Les migrations du module web commencent donc à 0002 (règle commune du socle).
"""
from django.db import migrations


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = []
