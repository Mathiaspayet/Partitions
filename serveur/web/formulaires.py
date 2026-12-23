"""
Formulaires des pages web. Ils ne font que vérifier la saisie : l'écriture passe toujours par
web.ecritures ou par les fonctions partagées (§9), jamais par form.save().
"""
from django import forms
from django.contrib.auth import get_user_model

from bibliotheque import droits, ordre_lecture
from bibliotheque.models import Cle, Ensemble, Instrument, Oeuvre, Partie, Profil, Repertoire, Setlist, Transposition

COULEUR = forms.TextInput(attrs={"type": "color", "class": "couleur"})


class AvecBase:
    """
    Fiche ouverte depuis un moment (§8.2) : chaque champ envoie aussi, dans un champ caché
    « initial-<nom> », la valeur affichée au chargement de la page (show_hidden_initial). base() relit
    ces valeurs : la fonction partagée (bibliotheque.fiches, setlists, parties) n'écrit que les champs
    que la personne a changés, et ce qu'une tablette, Claude ou l'autre compte a changé entre-temps reste.
    Fiches concernées : setlist, partie, œuvre, formation.
    """

    champs_base = ()

    def activer_base(self):
        for nom in self.champs_base:
            self.fields[nom].show_hidden_initial = True

    def valeur_de_base(self, nom):
        """La valeur affichée au chargement (convertie comme la saisie) ; KeyError si la page ne l'a pas envoyée."""
        champ = self.fields[nom]
        cle = self.add_initial_prefix(nom)
        if not self.is_bound or cle not in self.data:
            raise KeyError(nom)
        brute = champ.hidden_widget().value_from_datadict(self.data, self.files, cle)
        return champ.to_python(brute)

    def base(self):
        """{nom: valeur affichée au chargement} pour les champs que la page a envoyés (None : page ancienne)."""
        valeurs = {}
        for nom in self.champs_base:
            try:
                valeurs[nom] = self.valeur_de_base(nom)
            except KeyError:
                continue
            except forms.ValidationError:
                # Une valeur qu'on ne sait plus relire (formation ou instrument mis à la corbeille depuis) :
                # le champ est comparé à l'état du NAS comme s'il n'avait pas de base.
                continue
        return valeurs or None


class ChoixParUuid(forms.ModelChoiceField):
    """
    Choix d'un objet par son uuid (et non sa clé interne). La valeur de base peut désigner un objet qui
    n'est plus proposé (mis à la corbeille ou refermé entre-temps) : elle se relit quand même, pour la comparaison.
    """

    def __init__(self, *args, modele, **kwargs):
        self.modele = modele
        super().__init__(*args, to_field_name="uuid", **kwargs)

    def to_python_tolerant(self, valeur):
        if valeur in self.empty_values:
            return None
        objet = self.modele.objects.filter(uuid=valeur).first() if _uuid_valide(valeur) else None
        if objet is None:
            raise forms.ValidationError("inconnu")
        return objet


def _uuid_valide(valeur):
    import uuid

    try:
        uuid.UUID(str(valeur))
    except ValueError:
        return False
    return True


class FormulaireOeuvre(AvecBase, forms.ModelForm):
    etiquettes_texte = forms.CharField(
        label="Étiquettes", required=False, help_text="Séparées par des virgules : marche, Noël, bis…"
    )
    champs_base = (
        "titre", "sous_titre", "compositeur", "arrangeur", "parolier", "genre", "tonalite", "tempo",
        "duree_secondes", "annee", "editeur", "reference", "niveau", "notes", "etiquettes_texte",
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
        self.activer_base()

    @staticmethod
    def _etiquettes(texte):
        return list(dict.fromkeys(e.strip() for e in (texte or "").split(",") if e.strip()))

    def champs(self):
        """Les valeurs à écrire (dictionnaire pour ecritures.modifier / creer_oeuvre)."""
        valeurs = {nom: self.cleaned_data[nom] for nom in self.Meta.fields}
        valeurs["notes"] = _texte(valeurs["notes"])
        valeurs["etiquettes"] = self._etiquettes(self.cleaned_data.get("etiquettes_texte", ""))
        return valeurs

    def base(self):
        """Valeurs affichées au chargement, aux formats de champs()."""
        valeurs = super().base()
        if valeurs is None:
            return None
        if "etiquettes_texte" in valeurs:
            valeurs["etiquettes"] = self._etiquettes(valeurs.pop("etiquettes_texte"))
        if "notes" in valeurs:
            valeurs["notes"] = _texte(valeurs["notes"])
        return valeurs


class FormulaireNouvelleOeuvre(forms.Form):
    titre = forms.CharField(label="Titre", max_length=200)
    compositeur = forms.CharField(label="Compositeur", max_length=200, required=False)


class FormulaireEnsemble(AvecBase, forms.ModelForm):
    champs_base = ("nom", "type", "couleur", "description")

    class Meta:
        model = Ensemble
        fields = ["nom", "type", "couleur", "description"]
        labels = {"nom": "Nom", "type": "Type de formation", "couleur": "Couleur", "description": "Description"}
        widgets = {"couleur": COULEUR, "description": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.activer_base()

    def champs(self):
        valeurs = {nom: self.cleaned_data[nom] for nom in self.Meta.fields}
        valeurs["description"] = _texte(valeurs["description"])
        return valeurs

    def base(self):
        """Valeurs affichées au chargement, aux formats de champs()."""
        valeurs = super().base()
        if valeurs is not None and "description" in valeurs:
            valeurs["description"] = _texte(valeurs["description"])
        return valeurs


class ChoixCompte(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        profil = getattr(obj, "profil", None)
        return getattr(profil, "nom_affiche", "") or obj.get_username()


class FormulairePupitre(forms.Form):
    """pour : le compte connecté ; on ne lui propose que les comptes qu'il voit (§4.7)."""

    utilisateur = ChoixCompte(label="Qui", queryset=get_user_model().objects.none())
    instrument = forms.ModelChoiceField(label="Instrument", queryset=Instrument.objets_actifs.none())
    transposition = forms.ChoiceField(label="Transposition", choices=Transposition.choices, required=False,
                                      help_text="Laissez « — » pour celle de l'instrument.")
    cle = forms.ChoiceField(label="Clé", choices=Cle.choices, required=False)
    pupitre = forms.CharField(label="Pupitre", max_length=20, required=False, help_text="1, 2, solo…")
    principal = forms.BooleanField(label="Instrument principal dans cette formation", required=False)

    def __init__(self, *args, pour, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["utilisateur"].queryset = droits.comptes_visibles(pour).select_related("profil")
        self.fields["instrument"].queryset = Instrument.objets_actifs.filter(actif=True).order_by("ordre", "nom")


class FormulaireSetlist(AvecBase, forms.ModelForm):
    """
    pour : le compte connecté ; seules les formations qu'il voit lui sont proposées (§4.7). Sa setlist rangée
    dans une formation refermée depuis s'affiche « Aucune », et y reste tant qu'il n'en choisit pas une autre.
    """

    ensemble = ChoixParUuid(
        label="Formation", queryset=Ensemble.objets_actifs.none(), required=False,
        empty_label="Aucune (setlist libre)", modele=Ensemble,
        # Cas réel : l'autre compte a mis la formation à la corbeille pendant que la fiche était ouverte.
        error_messages={"invalid_choice": "Cette formation n'est plus proposée (elle a peut-être été mise à la "
                                          "corbeille entre-temps) : choisissez-en une autre, ou « Aucune »."},
    )
    champs_base = ("titre", "type", "ensemble", "date", "heure", "lieu", "notes")

    class Meta:
        model = Setlist
        fields = ["titre", "type", "ensemble", "date", "heure", "lieu", "notes"]
        labels = {"titre": "Titre", "type": "Type", "date": "Date", "heure": "Heure", "lieu": "Lieu", "notes": "Notes"}
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "heure": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, pour, **kwargs):
        super().__init__(*args, **kwargs)
        regard, self.formation_cachee = droits.Regard(pour), None
        self.fields["ensemble"].queryset = regard.visibles(Ensemble).filter(supprime=False).order_by("archive", "nom")
        if self.instance and self.instance.ensemble_id and "ensemble" not in (kwargs.get("initial") or {}):
            if regard.est_visible(self.instance.ensemble):
                self.initial["ensemble"] = str(self.instance.ensemble.uuid)  # les choix sont désignés par uuid
            else:
                self.initial["ensemble"], self.formation_cachee = None, self.instance.ensemble
        self.activer_base()

    def valeur_de_base(self, nom):
        if nom != "ensemble":
            return super().valeur_de_base(nom)
        cle = self.add_initial_prefix(nom)
        if not self.is_bound or cle not in self.data:
            raise KeyError(nom)
        return self.fields[nom].to_python_tolerant(self.data.get(cle))

    def base(self):
        """Valeurs affichées au chargement, aux formats d'enregistrer_setlist (comme donnees())."""
        valeurs = super().base()
        if valeurs is None:
            return None
        for nom in ("lieu", "notes"):
            if nom in valeurs:
                valeurs[nom] = _texte(valeurs[nom])
        if self.formation_cachee and self.cleaned_data.get("ensemble") is not None:
            valeurs["ensemble"] = self.formation_cachee  # affichée « Aucune » : la remplacer n'est pas un conflit
        return valeurs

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
            "notes": _texte(d["notes"]),
        }


def _texte(valeur):
    """Un texte saisi comme on l'enregistre : vide plutôt que None, fins de ligne « \\n » (le navigateur envoie « \\r\\n »)."""
    return (valeur or "").replace("\r\n", "\n")


class FormulairePartie(AvecBase, forms.ModelForm):
    champs_base = ("type", "instrument", "transposition", "cle", "pupitre", "tonalite", "libelle", "notes",
                   "ordre_lecture_texte")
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
        self.activer_base()

    def _lire_ordre(self, texte):
        texte = (texte or "").strip()
        if not texte:
            return None
        try:
            return ordre_lecture.lire(texte, self.instance.fichier.nb_pages)
        except ordre_lecture.ErreurOrdreLecture as erreur:
            raise forms.ValidationError(erreur.message) from erreur

    def clean_ordre_lecture_texte(self):
        return self._lire_ordre(self.cleaned_data.get("ordre_lecture_texte", ""))

    def valeur_de_base(self, nom):
        cle = self.add_initial_prefix(nom)
        if nom == "instrument":
            if not self.is_bound or cle not in self.data:
                raise KeyError(nom)
            valeur = self.data.get(cle)
            if valeur in ("", None):
                return None
            instrument = Instrument.objects.filter(pk=valeur).first() if str(valeur).isdigit() else None
            if instrument is None:
                raise forms.ValidationError("inconnu")
            return instrument
        if nom == "ordre_lecture_texte":
            if not self.is_bound or cle not in self.data:
                raise KeyError(nom)
            return self._lire_ordre(self.data.get(cle))
        return super().valeur_de_base(nom)

    def champs(self):
        """Les champs aux formats de parties.modifier_partie (§9)."""
        valeurs = {nom: self.cleaned_data[nom] for nom in self.Meta.fields}
        valeurs["notes"] = _texte(valeurs["notes"])
        valeurs["ordre_lecture"] = self.cleaned_data["ordre_lecture_texte"]
        return valeurs

    def base(self):
        """Valeurs affichées au chargement, aux formats de champs()."""
        valeurs = super().base()
        if valeurs is None:
            return None
        if "ordre_lecture_texte" in valeurs:
            valeurs["ordre_lecture"] = valeurs.pop("ordre_lecture_texte")
        if "notes" in valeurs:
            valeurs["notes"] = _texte(valeurs["notes"])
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
