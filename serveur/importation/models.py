"""Modèle Import (architecture §4.2) : un fichier (ou un groupe de photos) reçu à importer."""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Import(models.Model):
    class Source(models.TextChoices):
        WEB = "web", "Appli web"
        DEPOT = "depot", "Dossier de dépôt"
        DOSSIER = "dossier", "Dossier du NAS"
        APPLI = "appli", "Tablette"
        CLAUDE = "claude", "Claude"

    class Etat(models.TextChoices):
        RECU = "recu", "Reçu"
        ANALYSE = "analyse", "Analyse en cours"
        A_VERIFIER = "a_verifier", "À vérifier"
        VALIDE = "valide", "Validé"
        ECARTE = "ecarte", "Écarté"
        ERREUR = "erreur", "Erreur"

    # Fourni par la tablette (envoi rejoué sans doublon) ou tiré par le serveur.
    uuid = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="imports"
    )
    source = models.CharField(max_length=10, choices=Source.choices)
    nom_origine = models.CharField(max_length=500)
    # [{"chemin", "sha256", "taille"}], chemins relatifs à la bibliothèque, dans Originaux/.
    originaux = models.JSONField(default=list, blank=True)
    # PDF analysé : l'original, ou sa conversion rangée à côté.
    chemin_pdf = models.CharField(max_length=1000, blank=True)
    nb_pages = models.PositiveIntegerField(null=True, blank=True)
    etat = models.CharField(max_length=12, choices=Etat.choices, default=Etat.RECU, db_index=True)
    analyse = models.JSONField(null=True, blank=True)  # §5.1
    proposition = models.JSONField(null=True, blank=True)  # §5.2
    # Ce que Claude a lu dans le nom du dossier ou du fichier, et ce que l'analyse en a fait
    # (importation/indications.py) ; {} : rien.
    indications = models.JSONField(default=dict, blank=True)
    doublon_de = models.ForeignKey(
        "bibliotheque.Fichier", on_delete=models.SET_NULL, null=True, blank=True, related_name="doublons"
    )
    # Import écarté parce qu'un autre import a déjà reçu le même fichier (même empreinte d'original) :
    # ses parties sont celles que la tablette doit retrouver (doublon_parties, §12.11).
    doublon_import = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="doublons_recus"
    )
    # Fourni par la tablette (§12.11) : uuid de la partie à créer si l'import en donne une seule.
    uuid_partie = models.UUIDField(null=True, blank=True)
    oeuvres = models.JSONField(default=list, blank=True)  # uuids des œuvres créées ou complétées
    parties = models.JSONField(default=list, blank=True)  # uuids des parties créées
    message = models.TextField(blank=True)
    cree_le = models.DateTimeField(default=timezone.now, db_index=True)
    analyse_le = models.DateTimeField(null=True, blank=True)
    valide_le = models.DateTimeField(null=True, blank=True)
    valide_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-cree_le", "-id"]

    def __str__(self):
        return self.nom_origine
