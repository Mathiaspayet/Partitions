"""
python manage.py reinitialiser_mot_de_passe <identifiant> [--administrateur]

Mot de passe oublié et pas d'autre compte pour le réinitialiser : cette commande, lancée par le
Planificateur de tâches de DSM (voir le guide d'installation), donne au compte un mot de passe
provisoire, l'affiche, et débloque la connexion. La personne en choisit un autre à sa connexion.

--administrateur : sortie de secours quand plus personne ne peut gérer les comptes. Rend en plus à ce compte
le rôle d'administrateur, et le réactive s'il était désactivé.
"""
import secrets

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from comptes import verrouillage
from comptes.models import EtatCompte
from comptes.services import changer_compte

# Sans 0/O, 1/I/L : facile à recopier depuis un journal.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def mot_de_passe_provisoire():
    """Quatre groupes de 4 caractères, par exemple « K7QM-3XRA-9PZD-H4TB » (80 bits)."""
    brut = "".join(secrets.choice(ALPHABET) for _ in range(16))
    return "-".join(brut[debut : debut + 4] for debut in range(0, 16, 4))


class Command(BaseCommand):
    help = "Donne un mot de passe provisoire à un compte (mot de passe oublié)."

    def add_arguments(self, parser):
        parser.add_argument("identifiant", help="Identifiant du compte (celui qui sert à se connecter).")
        parser.add_argument(
            "--administrateur",
            action="store_true",
            help="Rend aussi à ce compte le rôle d'administrateur, et le réactive s'il était désactivé.",
        )

    def handle(self, *args, identifiant, administrateur=False, **options):
        modele = get_user_model()
        utilisateur = modele.objects.filter(**{f"{modele.USERNAME_FIELD}__iexact": identifiant}).first()
        if utilisateur is None:
            existants = ", ".join(modele.objects.values_list(modele.USERNAME_FIELD, flat=True)) or "aucun"
            raise CommandError(f"Aucun compte « {identifiant} ». Comptes existants : {existants}.")
        provisoire = mot_de_passe_provisoire()
        with transaction.atomic():
            utilisateur.set_password(provisoire)
            utilisateur.save(update_fields=["password"])
            etat = EtatCompte.de(utilisateur)
            etat.mot_de_passe_a_changer = True
            etat.save()
            verrouillage.effacer(utilisateur.get_username())
            if administrateur:
                changer_compte(utilisateur, par=None, administrateur=True, actif=True, via="systeme")
        if administrateur:
            self.stdout.write(f"Le compte « {utilisateur.get_username()} » est administrateur et actif.")
        self.stdout.write(
            f"Mot de passe provisoire du compte « {utilisateur.get_username()} » : {provisoire}\n"
            "Connectez-vous avec ce mot de passe : l'appli vous demandera aussitôt d'en choisir un autre."
        )
