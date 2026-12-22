"""Formulaires de l'import (dépôt sans JavaScript, choix d'un dossier du NAS)."""
from django import forms


class EnvoiMultiple(forms.ClearableFileInput):
    allow_multiple_selected = True


class FichiersMultiples(forms.FileField):
    """Champ qui accepte plusieurs fichiers (recette de la documentation de Django)."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", EnvoiMultiple())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        if isinstance(data, (list, tuple)):
            return [super(FichiersMultiples, self).clean(fichier, initial) for fichier in data]
        return super().clean(data, initial)


class DepotFormulaire(forms.Form):
    """
    Dépôt classique, pour un navigateur sans JavaScript : tous les fichiers partent dans une seule
    requête. Avec JavaScript, la page envoie un fichier par requête (§8.2) et ce formulaire ne sert
    qu'à dessiner la zone de dépôt.
    """

    fichiers = FichiersMultiples(label="Fichiers", required=False)
    une_seule_partition = forms.BooleanField(
        label="Ces photos forment une seule partition",
        required=False,
        help_text="Cochez si vous avez photographié les pages d'une même partie : elles seront réunies dans un seul PDF, dans l'ordre des noms de fichiers.",
    )
