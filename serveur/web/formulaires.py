"""
Formulaires des pages web. Ils ne font que vérifier la saisie : l'écriture passe toujours par
web.ecritures ou par les fonctions partagées (§9), jamais par form.save().
"""
from django import forms
from django.contrib.auth import get_user_model

from bibliotheque import ordre_lecture
from bibliotheque.models import Cle, Ensemble, Instrument, Oeuvre, Partie, Profil, Repertoire, Setlist, Transposition

COULEUR = forms.TextInput(attrs={"type": "color", "class": "couleur"})


class FormulaireOeuvre(forms.ModelForm):
    etiquettes_texte = forms.CharField(
        label="Étiquettes", required=False, help_text="Séparées par des virgules : marche, Noël, bis…"
    )

    class Meta:
        model = Oeuvre
        fields = [
            "titre", "sous_titre", "compositeur", "arrangeur", "parolier", "genre", "tonalite", "tempo",
            "duree_secondes", "annee", "editeur", "reference", "niveau", "notes",
        ]
        labels = {
            "titre": "Titre", "sous_titre": "Sous-titre", "compositeur": "Compositeur", "arrangeur": "Arrangeur",
            "parolier": "Parolier", "genre": "Genre", "tonalite": "Tonalité", "tempo": "Tempo",
            "duree_secondes": "Durée (secondes)", "annee": "Année", "editeur": "Éditeur", "reference": "Référence",
            "niveau": "Niveau", "notes": "Notes",
        }
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["etiquettes_texte"].initial = ", ".join(self.instance.etiquettes or [])

    def champs(self):
        """Les valeurs à écrire (dictionnaire pour ecritures.modifier / creer_oeuvre)."""
        valeurs = {nom: self.cleaned_data[nom] for nom in self.Meta.fields}
        etiquettes = [e.strip() for e in self.cleaned_data.get("etiquettes_texte", "").split(",") if e.strip()]
        valeurs["etiquettes"] = list(dict.fromkeys(etiquettes))
        return valeurs


class FormulaireNouvelleOeuvre(forms.Form):
    titre = forms.CharField(label="Titre", max_length=200)
    compositeur = forms.CharField(label="Compositeur", max_length=200, required=False)


class FormulaireEnsemble(forms.ModelForm):
    class Meta:
        model = Ensemble
        fields = ["nom", "type", "couleur", "description"]
        labels = {"nom": "Nom", "type": "Type de formation", "couleur": "Couleur", "description": "Description"}
        widgets = {"couleur": COULEUR, "description": forms.Textarea(attrs={"rows": 2})}

    def champs(self):
        return {nom: self.cleaned_data[nom] for nom in self.Meta.fields}


def _comptes():
    return get_user_model().objects.filter(is_active=True).select_related("profil").order_by("pk")


class ChoixCompte(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        profil = getattr(obj, "profil", None)
        return getattr(profil, "nom_affiche", "") or obj.get_username()


class FormulairePupitre(forms.Form):
    utilisateur = ChoixCompte(label="Qui", queryset=get_user_model().objects.none())
    instrument = forms.ModelChoiceField(label="Instrument", queryset=Instrument.objets_actifs.none())
    transposition = forms.ChoiceField(label="Transposition", choices=Transposition.choices, required=False,
                                      help_text="Laissez « — » pour celle de l'instrument.")
    cle = forms.ChoiceField(label="Clé", choices=Cle.choices, required=False)
    pupitre = forms.CharField(label="Pupitre", max_length=20, required=False, help_text="1, 2, solo…")
    principal = forms.BooleanField(label="Instrument principal dans cette formation", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["utilisateur"].queryset = _comptes()
        self.fields["instrument"].queryset = Instrument.objets_actifs.filter(actif=True).order_by("ordre", "nom")


class FormulaireSetlist(forms.ModelForm):
    ensemble = forms.ModelChoiceField(label="Formation", queryset=Ensemble.objets_actifs.none(), required=False,
                                      empty_label="Aucune (setlist libre)")

    class Meta:
        model = Setlist
        fields = ["titre", "type", "ensemble", "date", "heure", "lieu", "notes"]
        labels = {"titre": "Titre", "type": "Type", "date": "Date", "heure": "Heure", "lieu": "Lieu", "notes": "Notes"}
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "heure": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ensemble"].queryset = Ensemble.objets_actifs.order_by("archive", "nom")

    def donnees(self):
        """Les champs au format d'enregistrer_setlist (§9)."""
        d = self.cleaned_data
        return {
            "titre": d["titre"],
            "type": d["type"],
            "ensemble": d["ensemble"],
            "date": d["date"],
            "heure": d["heure"],
            "lieu": d["lieu"] or "",
            "notes": d["notes"] or "",
        }


class FormulairePartie(forms.ModelForm):
    ordre_lecture_texte = forms.CharField(
        label="Ordre de lecture", required=False,
        help_text="Pages dans l'ordre où on les joue, reprises comprises : « 1-3, 2, 4 ». Vide : dans l'ordre.",
    )

    class Meta:
        model = Partie
        fields = ["type", "instrument", "transposition", "cle", "pupitre", "tonalite", "libelle", "notes"]
        labels = {
            "type": "Type", "instrument": "Instrument", "transposition": "Transposition", "cle": "Clé",
            "pupitre": "Pupitre", "tonalite": "Tonalité", "libelle": "Libellé affiché", "notes": "Notes",
        }
        help_texts = {"libelle": "Vide : calculé tout seul (« Clarinette en Si♭ 1 »)."}
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["instrument"].queryset = Instrument.objets_actifs.order_by("ordre", "nom")
        self.fields["instrument"].required = False
        if self.instance and self.instance.pk and self.instance.ordre_lecture:
            self.fields["ordre_lecture_texte"].initial = ordre_lecture.ecrire(self.instance.ordre_lecture)

    def clean_ordre_lecture_texte(self):
        texte = self.cleaned_data.get("ordre_lecture_texte", "").strip()
        if not texte:
            return None
        try:
            return ordre_lecture.lire(texte, self.instance.fichier.nb_pages)
        except ordre_lecture.ErreurOrdreLecture as erreur:
            raise forms.ValidationError(erreur.message) from erreur

    def champs(self):
        valeurs = {nom: self.cleaned_data[nom] for nom in self.Meta.fields}
        valeurs["ordre_lecture"] = self.cleaned_data["ordre_lecture_texte"]
        return valeurs


class FormulaireProfil(forms.ModelForm):
    class Meta:
        model = Profil
        fields = ["nom_affiche", "couleur"]
        labels = {"nom_affiche": "Nom affiché", "couleur": "Couleur"}
        help_texts = {"couleur": "Repère votre compte sur les pages et les tablettes."}
        widgets = {"couleur": COULEUR}


class FormulaireRemplacement(forms.Form):
    fichier = forms.FileField(
        label="Nouveau PDF (ou photo)",
        help_text="La version actuelle est gardée : vos annotations restent attachées à l'ancienne version.",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png,.heic,.heif"}),
    )


STATUTS_REPERTOIRE = Repertoire.Statut.choices
