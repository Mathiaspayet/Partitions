"""Formulaires des comptes : connexion (avec verrouillage), premier et second compte, mots de passe."""
import re

from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm, UserCreationForm
from django.core.exceptions import ValidationError

from . import creation_compte, reseau, verrouillage

NOMBRE_MAX_COMPTES = 2  # deux comptes au plus, mêmes droits (§8.2)
COULEUR = re.compile(r"^#[0-9A-Fa-f]{6}$")


class FormulaireConnexion(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Identifiant ou mot de passe incorrect. Vérifiez la saisie (majuscules comprises), puis réessayez.",
        "verrouille": (
            "Trop d'essais ratés : la connexion est bloquée pour %(minutes)s minute(s). "
            "Réessayez ensuite, ou demandez à l'autre compte de réinitialiser votre mot de passe."
        ),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Identifiant"
        self.fields["username"].widget.attrs.update({"autocapitalize": "none", "autocorrect": "off"})
        self.fields["password"].label = "Mot de passe"

    def clean(self):
        identifiant = self.cleaned_data.get("username") or ""
        ip = reseau.adresse_ip(self.request)
        minutes = verrouillage.minutes_restantes(identifiant, ip)
        if minutes:
            raise ValidationError(self.error_messages["verrouille"], code="verrouille", params={"minutes": minutes})
        try:
            donnees = super().clean()
        except ValidationError:
            verrouillage.noter_echec(identifiant, ip)
            raise
        if self.user_cache is not None:  # vraie connexion réussie (pas un formulaire vide)
            verrouillage.effacer(identifiant, ip)
        return donnees


class _ChampsCompte(forms.Form):
    """Nom affiché et couleur d'un compte (utilisés sur les tablettes et dans les setlists)."""

    nom_affiche = forms.CharField(
        label="Nom affiché",
        max_length=100,
        required=False,
        help_text="Le prénom qui apparaîtra sur les tablettes et dans les setlists. Par défaut : l'identifiant.",
    )


class FormulairePremierCompte(UserCreationForm):
    """Création du premier compte, à la première visite.

    Depuis l'extérieur, le code de création écrit dans le journal de l'appli est demandé en plus.
    """

    nom_affiche = _ChampsCompte.base_fields["nom_affiche"]
    code = forms.CharField(
        label="Code de création",
        max_length=40,
        help_text="Écrit dans le journal du conteneur partitions-app (voir ci-dessus).",
        widget=forms.TextInput(attrs={"autocomplete": "off", "autocapitalize": "characters"}),
    )

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username",)
        labels = {"username": "Identifiant"}
        help_texts = {"username": "Le nom qui sert à vous connecter (lettres, chiffres, sans espace)."}

    def __init__(self, *args, code_requis=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].label = "Mot de passe"
        self.fields["password2"].label = "Confirmation du mot de passe"
        self.fields["password1"].help_text = "Au moins 10 caractères, pas uniquement des chiffres."
        self.fields["password2"].help_text = "Tapez le même mot de passe."
        if code_requis:
            self.order_fields(["code", "username", "nom_affiche", "password1", "password2"])
        else:
            del self.fields["code"]
            self.order_fields(["username", "nom_affiche", "password1", "password2"])

    def clean_code(self):
        saisi = self.cleaned_data.get("code", "")
        if not creation_compte.est_bon(saisi):
            raise ValidationError("Ce code n'est pas le bon. Recopiez celui du journal de partitions-app.")
        return saisi


class FormulaireSecondCompte(forms.Form):
    """Ajout du second compte par le premier (page Comptes)."""

    identifiant = forms.CharField(
        label="Identifiant",
        max_length=150,
        widget=forms.TextInput(attrs={"autocapitalize": "none", "autocorrect": "off", "autocomplete": "off"}),
    )
    nom_affiche = _ChampsCompte.base_fields["nom_affiche"]
    couleur = forms.CharField(
        label="Couleur",
        initial="#8E2C48",
        max_length=7,
        widget=forms.TextInput(attrs={"type": "color"}),
        help_text="Couleur de ses annotations et de son nom sur les tablettes.",
    )
    mot_de_passe = forms.CharField(
        label="Mot de passe provisoire",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="À communiquer à la personne : elle devra en choisir un autre à sa première connexion.",
    )

    def clean_identifiant(self):
        identifiant = self.cleaned_data["identifiant"].strip()
        modele = get_user_model()
        champ = modele._meta.get_field(modele.USERNAME_FIELD)
        for validateur in champ.validators:
            validateur(identifiant)
        if modele.objects.filter(**{f"{modele.USERNAME_FIELD}__iexact": identifiant}).exists():
            raise ValidationError("Cet identifiant est déjà pris. Choisissez-en un autre.")
        return identifiant

    def clean_couleur(self):
        couleur = self.cleaned_data["couleur"]
        if not COULEUR.match(couleur):
            raise ValidationError("Choisissez une couleur au format #RRVVBB.")
        return couleur.upper()

    def clean(self):
        donnees = super().clean()
        if get_user_model().objects.count() >= NOMBRE_MAX_COMPTES:
            raise ValidationError("Partitions accepte deux comptes au plus : les deux existent déjà.")
        mot_de_passe = donnees.get("mot_de_passe")
        if mot_de_passe:
            utilisateur = get_user_model()(username=donnees.get("identifiant") or "")
            try:
                password_validation.validate_password(mot_de_passe, utilisateur)
            except ValidationError as erreur:
                self.add_error("mot_de_passe", erreur)
        return donnees


class FormulaireMotDePasseProvisoire(forms.Form):
    """Réinitialisation du mot de passe de l'autre compte (mot de passe oublié)."""

    mot_de_passe = forms.CharField(
        label="Nouveau mot de passe provisoire",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="La personne devra en choisir un autre à sa prochaine connexion.",
    )

    def __init__(self, *args, utilisateur=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.utilisateur = utilisateur

    def clean_mot_de_passe(self):
        mot_de_passe = self.cleaned_data["mot_de_passe"]
        password_validation.validate_password(mot_de_passe, self.utilisateur)
        return mot_de_passe


class FormulaireNouveauMotDePasse(SetPasswordForm):
    """Choix de son propre mot de passe (obligatoire après un mot de passe provisoire)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].label = "Nouveau mot de passe"
        self.fields["new_password1"].help_text = "Au moins 10 caractères, pas uniquement des chiffres."
        self.fields["new_password2"].label = "Confirmation"
        self.fields["new_password2"].help_text = "Tapez le même mot de passe."


class FormulaireChangerMotDePasse(FormulaireNouveauMotDePasse):
    """Changement volontaire de son mot de passe : l'ancien est demandé d'abord."""

    ancien = forms.CharField(
        label="Mot de passe actuel",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "autofocus": True}),
    )
    field_order = ["ancien", "new_password1", "new_password2"]

    def clean_ancien(self):
        ancien = self.cleaned_data["ancien"]
        if not self.user.check_password(ancien):
            raise ValidationError("Ce n'est pas votre mot de passe actuel. Vérifiez la saisie, puis réessayez.")
        return ancien
