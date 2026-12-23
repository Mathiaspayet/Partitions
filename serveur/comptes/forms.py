"""Formulaires des comptes : connexion (avec verrouillage), premier compte, ajout d'un utilisateur, mots de passe."""
import re

from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm, UserCreationForm
from django.core.exceptions import ValidationError

from bibliotheque.models import COULEURS_PROFIL, Ensemble, Profil

from . import creation_compte, reseau, verrouillage
from .services import nom_compte

NOMBRE_MAX_COMPTES = 12  # comptes actifs (§8.2) : un compte ne s'efface pas, il se désactive
TROP_DE_COMPTES = (
    f"Partitions accepte {NOMBRE_MAX_COMPTES} comptes actifs au plus : désactivez d'abord un compte qui ne sert plus."
)
COULEUR = re.compile(r"^#[0-9A-Fa-f]{6}$")


class FormulaireConnexion(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Identifiant ou mot de passe incorrect. Vérifiez la saisie (majuscules comprises), puis réessayez.",
        "verrouille": (
            "Trop d'essais ratés : la connexion est bloquée pour %(minutes)s minute(s). "
            "Réessayez ensuite, ou demandez à l'administrateur de réinitialiser votre mot de passe."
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


def comptes_actifs():
    return get_user_model().objects.filter(is_active=True)


def couleur_libre():
    """La première couleur de la palette qu'aucun compte ne porte (ses annotations se reconnaissent)."""
    prises = {couleur.upper() for couleur in Profil.objects.values_list("couleur", flat=True)}
    return next((couleur for couleur in COULEURS_PROFIL if couleur.upper() not in prises), COULEURS_PROFIL[0])


ROLES = (("utilisateur", "Utilisateur"), ("administrateur", "Administrateur (voit et gère tout)"))


class FormulaireNouveauCompte(forms.Form):
    """Ajout d'un utilisateur par l'administrateur (page Comptes)."""

    compte_desactive = None  # l'identifiant demandé est celui d'un compte désactivé : la page propose de le réactiver

    identifiant = forms.CharField(
        label="Identifiant",
        max_length=150,
        widget=forms.TextInput(attrs={"autocapitalize": "none", "autocorrect": "off", "autocomplete": "off"}),
    )
    nom_affiche = _ChampsCompte.base_fields["nom_affiche"]
    couleur = forms.CharField(
        label="Couleur",
        initial=couleur_libre,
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
    role = forms.ChoiceField(label="Rôle", choices=ROLES, initial=ROLES[0][0], required=False, widget=forms.RadioSelect)
    formations = forms.ModelMultipleChoiceField(
        label="Groupes visibles",
        queryset=Ensemble.objets_actifs.order_by("archive", "nom"),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    partage_avec = forms.ModelMultipleChoiceField(
        label="Partage ses annotations avec",
        queryset=get_user_model().objects.filter(is_active=True).select_related("profil").order_by("date_joined", "id"),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, par=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["partage_avec"].label_from_instance = lambda compte: f"{nom_compte(compte)}{' (vous)' if compte == par else ''}"

    def clean_identifiant(self):
        identifiant = self.cleaned_data["identifiant"].strip()
        modele = get_user_model()
        champ = modele._meta.get_field(modele.USERNAME_FIELD)
        for validateur in champ.validators:
            validateur(identifiant)
        existant = modele.objects.filter(**{f"{modele.USERNAME_FIELD}__iexact": identifiant}).first()
        if existant is not None and not existant.is_active:
            self.compte_desactive = existant
            raise ValidationError(
                "Un compte désactivé porte déjà cet identifiant. Réactivez-le (bouton juste au-dessus), ou choisissez-en un autre."
            )
        if existant is not None:
            raise ValidationError("Cet identifiant est déjà pris. Choisissez-en un autre.")
        return identifiant

    def clean_couleur(self):
        couleur = self.cleaned_data["couleur"]
        if not COULEUR.match(couleur):
            raise ValidationError("Choisissez une couleur au format #RRVVBB.")
        return couleur.upper()

    def clean(self):
        donnees = super().clean()
        if comptes_actifs().count() >= NOMBRE_MAX_COMPTES:
            raise ValidationError(TROP_DE_COMPTES)
        mot_de_passe = donnees.get("mot_de_passe")
        if mot_de_passe:
            utilisateur = get_user_model()(username=donnees.get("identifiant") or "")
            try:
                password_validation.validate_password(mot_de_passe, utilisateur)
            except ValidationError as erreur:
                self.add_error("mot_de_passe", erreur)
        return donnees


class FormulaireMotDePasseProvisoire(forms.Form):
    """Réinitialisation du mot de passe de quelqu'un par l'administrateur (mot de passe oublié)."""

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


class FormulaireDroits(forms.Form):
    """
    Rôle, groupes visibles et partage des annotations d'un compte (sa carte, page Comptes).

    Les champs « vu_… » disent ce que la page montrait à son ouverture : seul ce que la personne a changé est
    écrit. Une formation créée ou ouverte ailleurs entre-temps reste, et rétrograder un administrateur sans
    toucher aux cases garde ses formations (comptes.services.changer_compte).
    """

    role = forms.ChoiceField(choices=ROLES, required=False)
    formations = forms.ModelMultipleChoiceField(queryset=Ensemble.objets_actifs.all(), required=False)
    partage_avec = forms.ModelMultipleChoiceField(queryset=get_user_model().objects.all(), required=False)
    vu_role = forms.ChoiceField(choices=ROLES, required=False)
    vu_formations = forms.CharField(required=False)
    vu_partage = forms.CharField(required=False)

    def _voulus(self, champ, vus, actuels):
        """Ce qui est coché maintenant, plus ce que la personne a coché, moins ce qu'elle a décoché. None : rien changé."""
        coches = {objet.pk for objet in self.cleaned_data[champ]}
        vus = {int(pk) for pk in self.cleaned_data[vus].split(",") if pk.isdigit()}
        return None if coches == vus else (set(actuels) | (coches - vus)) - (vus - coches)

    def reglages(self, etat):
        """Les arguments de changer_compte, pour ce qui a changé seulement."""
        role, reglages = self.cleaned_data["role"], {}
        if role and role != self.cleaned_data["vu_role"]:
            reglages["administrateur"] = role == "administrateur"
        formations = self._voulus("formations", "vu_formations", etat.formations.filter(supprime=False).values_list("pk", flat=True))
        if formations is not None:
            reglages["formations"] = list(Ensemble.objets_actifs.filter(pk__in=formations))
        partage = self._voulus("partage_avec", "vu_partage", etat.partage_avec.values_list("utilisateur_id", flat=True))
        if partage is not None:
            reglages["partage_avec"] = list(get_user_model().objects.filter(pk__in=partage).exclude(pk=etat.utilisateur_id))
        return reglages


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
