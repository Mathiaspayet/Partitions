"""
Modèles partagés de la bibliothèque (architecture §4.0 et §4.1).

Les modèles « synchronisables » (Profil, Instrument, Ensemble, Pupitre, Oeuvre, Repertoire, Partie,
ChoixPartie, Lecture, Setlist, Annotation, Favori, MorceauArchive) sont copiés sur les tablettes. Leurs règles :
- chaque écriture reçoit une révision neuve dans la même transaction (Synchronisable.save) ;
- jamais de QuerySet.update(), bulk_create(), bulk_update() ni delete() (ils lèvent
  NotImplementedError) : un save() par objet, ou revisions.enregistrer_tous() ;
- jamais de Model.delete() hors de corbeille.vider_corbeille() : supprimer = mettre à la corbeille ;
- toutes les clés étrangères sont on_delete=PROTECT : rien n'est effacé implicitement ;
- les contraintes d'unicité ne portent que sur les objets non supprimés.
"""
import uuid

from django.conf import settings
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

from . import identifiants, libelles, normalisation
from .revisions import ActifsManager, SynchronisableManager, effacement_est_autorise, prochaine

# ---------------------------------------------------------------------------
# Valeurs communes
# ---------------------------------------------------------------------------


class Transposition(models.TextChoices):
    """Transposition d'une partie ou d'un pupitre (communes à Partie et Pupitre)."""

    AUCUNE = "", "—"
    UT = "ut", "Ut"
    SIB = "sib", "Si♭"
    MIB = "mib", "Mi♭"
    FA = "fa", "Fa"
    LA = "la", "La"
    RE = "re", "Ré"
    SOL = "sol", "Sol"
    REB = "reb", "Ré♭"
    LAB = "lab", "La♭"
    MI = "mi", "Mi"
    AUTRE = "autre", "Autre"


class Cle(models.TextChoices):
    AUCUNE = "", "—"
    SOL = "sol", "Clé de sol"
    FA = "fa", "Clé de fa"
    UT3 = "ut3", "Clé d'ut 3"
    UT4 = "ut4", "Clé d'ut 4"
    PERCUSSION = "percussion", "Percussion"
    TABLATURE = "tablature", "Tablature"


# Une couleur par compte (douze au plus) : distinctes, et assez foncées pour se lire sur du blanc.
COULEURS_PROFIL = (
    "#1F4E79", "#8E2C48", "#2E6B3A", "#7A4B12", "#5B3A8C", "#0E6B6B",
    "#A3480F", "#3F51B5", "#66661A", "#9C2F7A", "#4A4A4A", "#B02A2A",
)  # fmt: skip


def champ_cree_par():
    """
    Le compte qui a ajouté l'objet (§4.7) : un simple utilisateur ne supprime que ce qu'il a ajouté. Vide :
    inconnu, seul un administrateur peut le supprimer. Jamais envoyé aux tablettes. Posé par les écritures
    partagées (web.ecritures, importation.services, connecteur), recopié par une nouvelle version d'une partie.
    """
    return models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+", editable=False
    )


# ---------------------------------------------------------------------------
# Compteur des révisions et classe de base
# ---------------------------------------------------------------------------


class Compteur(models.Model):
    """Une seule ligne (id = 1) : la dernière révision attribuée (§4.0.1)."""

    valeur = models.BigIntegerField(default=0)

    class Meta:
        verbose_name = "compteur des révisions"

    def __str__(self):
        return f"Révision {self.valeur}"


class Synchronisable(models.Model):
    """
    Base des objets copiés sur les tablettes (§4.0).

    save(contenu=...) :
      - True (défaut) : modification de contenu, modifie_le_contenu = maintenant (web, Claude, worker) ;
      - une date : modification venue d'une tablette, à la date calculée (§6.4.4) ;
      - False : enregistrement technique ou restauration, modifie_le_contenu ne change pas.
    """

    # Nom du type dans l'API des tablettes (§6.2) et dans l'historique.
    TYPE_SYNCHRO = None

    uuid = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    revision = models.BigIntegerField(default=0, db_index=True)
    modifie_le = models.DateTimeField(auto_now=True)
    modifie_le_contenu = models.DateTimeField(null=True, blank=True)
    supprime = models.BooleanField(default=False, db_index=True)
    supprime_le = models.DateTimeField(null=True, blank=True)
    lot_suppression = models.UUIDField(null=True, blank=True, db_index=True)
    suppression_directe = models.BooleanField(default=False)
    dernier_changement = models.UUIDField(null=True, blank=True)

    objects = SynchronisableManager()
    objets_actifs = ActifsManager()

    class Meta:
        abstract = True

    # Champs recalculés à chaque enregistrement (ajoutés à update_fields).
    champs_calcules = ()

    def preparer_creation(self):
        """Appelé avant la première écriture (uuid déterministe, par exemple)."""

    def preparer_enregistrement(self):
        """Appelé avant chaque écriture (champs calculés)."""

    def save(self, *args, contenu=True, **kwargs):
        if self._state.adding:
            self.preparer_creation()
        self.preparer_enregistrement()
        if contenu is True:
            self.modifie_le_contenu = timezone.now()
        elif contenu:
            self.modifie_le_contenu = contenu
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            champs = set(update_fields) | {"revision", "modifie_le"} | set(self.champs_calcules)
            if contenu:
                champs.add("modifie_le_contenu")
            kwargs["update_fields"] = champs
        ancienne_revision = self.revision
        try:
            with transaction.atomic():
                self.revision = prochaine()
                super().save(*args, **kwargs)
        except BaseException:
            self.revision = ancienne_revision
            raise

    def delete(self, *args, **kwargs):
        if not effacement_est_autorise():
            raise NotImplementedError(
                f"{type(self).__name__}.delete() est interdit : utilisez "
                "bibliotheque.corbeille.mettre_a_la_corbeille() (architecture §4.0.5)."
            )
        return super().delete(*args, **kwargs)


def _profil_uuid(utilisateur):
    """L'uuid du Profil d'un compte : c'est lui qui désigne la personne dans la synchro (§6.2)."""
    return utilisateur.profil.uuid


# ---------------------------------------------------------------------------
# Personnes, instruments, formations
# ---------------------------------------------------------------------------


class Profil(Synchronisable):
    TYPE_SYNCHRO = "utilisateur"

    utilisateur = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="profil")
    nom_affiche = models.CharField("nom affiché", max_length=100)
    couleur = models.CharField(max_length=7, default=COULEURS_PROFIL[0])

    class Meta:
        verbose_name = "profil"

    def __str__(self):
        return self.nom_affiche


class Instrument(Synchronisable):
    TYPE_SYNCHRO = "instrument"

    class Famille(models.TextChoices):
        BOIS = "bois", "Bois"
        CUIVRES = "cuivres", "Cuivres"
        PERCUSSIONS = "percussions", "Percussions"
        CLAVIERS = "claviers", "Claviers"
        CORDES = "cordes", "Cordes"
        RYTHMIQUE = "rythmique", "Rythmique"
        VOIX = "voix", "Voix"
        AUTRE = "autre", "Autre"

    nom = models.CharField(max_length=100)
    famille = models.CharField(max_length=20, choices=Famille.choices, default=Famille.AUTRE)
    # Famille de pupitres (« Saxophones ») : les instruments montrés ensemble dans une formation
    # (bibliotheque.familles, contrats/familles.json). Vide : l'instrument forme son propre groupe.
    groupe = models.CharField(max_length=50, blank=True, default="")
    transposition_defaut = models.CharField(max_length=10, choices=Transposition.choices, blank=True, default="")
    cle_defaut = models.CharField(max_length=12, choices=Cle.choices, blank=True, default="")
    # Formes normalisées (contrats/normalisation.json) : « cl », « clarinet », « klarinette »...
    synonymes = models.JSONField(default=list, blank=True)
    ordre = models.IntegerField(default=0)  # ordre de conducteur
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["ordre", "nom"]
        constraints = [
            models.UniqueConstraint(fields=["nom"], condition=Q(supprime=False), name="instrument_nom_unique"),
        ]

    def __str__(self):
        return self.nom


class Ensemble(Synchronisable):
    """Une formation : harmonie, big band, groupe pop..."""

    TYPE_SYNCHRO = "ensemble"

    class Type(models.TextChoices):
        HARMONIE = "harmonie", "Harmonie"
        ORCHESTRE = "orchestre", "Orchestre"
        BIG_BAND = "big_band", "Big band"
        POP_ROCK = "pop_rock", "Pop / rock"
        JAZZ = "jazz", "Jazz"
        CHORALE = "chorale", "Chorale"
        MUSIQUE_CHAMBRE = "musique_chambre", "Musique de chambre"
        AUTRE = "autre", "Autre"

    nom = models.CharField(max_length=150)
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.AUTRE)
    couleur = models.CharField(max_length=7, default="#1F4E79")
    description = models.TextField(blank=True)
    archive = models.BooleanField(default=False)  # toute la formation ; un morceau : MorceauArchive
    cree_par = champ_cree_par()

    class Meta:
        ordering = ["nom"]
        verbose_name = "formation"

    def __str__(self):
        return self.nom


class Pupitre(Synchronisable):
    """Ce que joue une personne dans une formation (« Trompette en Si♭ 2 »)."""

    TYPE_SYNCHRO = "pupitre"

    ensemble = models.ForeignKey(Ensemble, on_delete=models.PROTECT, related_name="pupitres")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pupitres")
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, related_name="pupitres")
    transposition = models.CharField(max_length=10, choices=Transposition.choices, blank=True, default="")
    cle = models.CharField(max_length=12, choices=Cle.choices, blank=True, default="")
    pupitre = models.CharField(max_length=20, blank=True)  # « 1 », « 2 », « 1 & 2 », « solo », vide
    principal = models.BooleanField(default=False)

    def __str__(self):
        return libelles.libelle_auto(
            {"type": "partie", "transposition": self.transposition, "cle": self.cle, "pupitre": self.pupitre},
            {"nom": self.instrument.nom, "cle_defaut": self.instrument.cle_defaut},
        )


# ---------------------------------------------------------------------------
# Œuvres, répertoires, fichiers, parties
# ---------------------------------------------------------------------------


class Oeuvre(Synchronisable):
    TYPE_SYNCHRO = "oeuvre"

    titre = models.CharField(max_length=300)
    sous_titre = models.CharField(max_length=300, blank=True)
    compositeur = models.CharField(max_length=200, blank=True)
    arrangeur = models.CharField(max_length=200, blank=True)
    parolier = models.CharField(max_length=200, blank=True)
    genre = models.CharField(max_length=100, blank=True)
    tonalite = models.CharField(max_length=50, blank=True)
    tempo = models.CharField(max_length=50, blank=True)  # « ♩ = 120 », « Allegro »
    duree_secondes = models.PositiveIntegerField(null=True, blank=True)
    annee = models.IntegerField(null=True, blank=True)
    editeur = models.CharField(max_length=200, blank=True)
    reference = models.CharField(max_length=100, blank=True)
    niveau = models.CharField(max_length=50, blank=True)
    etiquettes = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True)
    titre_tri = models.CharField(max_length=300, blank=True, db_index=True, editable=False)
    cree_par = champ_cree_par()

    champs_calcules = ("titre_tri",)

    class Meta:
        ordering = ["titre_tri", "titre"]
        verbose_name = "œuvre"

    def preparer_enregistrement(self):
        self.titre_tri = normalisation.titre_tri(self.titre)

    def __str__(self):
        return f"{self.titre} ({self.compositeur})" if self.compositeur else self.titre


class Repertoire(Synchronisable):
    """Une œuvre au répertoire d'une formation. Archiver un morceau est personnel : voir MorceauArchive."""

    TYPE_SYNCHRO = "repertoire"

    class Statut(models.TextChoices):
        ACTUEL = "actuel", "Actuel"
        A_TRAVAILLER = "a_travailler", "À travailler"

    ensemble = models.ForeignKey(Ensemble, on_delete=models.PROTECT, related_name="repertoire")
    oeuvre = models.ForeignKey(Oeuvre, on_delete=models.PROTECT, related_name="repertoires")
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.ACTUEL)
    cree_par = champ_cree_par()

    class Meta:
        verbose_name = "répertoire"
        constraints = [
            models.UniqueConstraint(
                fields=["ensemble", "oeuvre"], condition=Q(supprime=False), name="repertoire_unique"
            ),
        ]


class Fichier(models.Model):
    """Un PDF de la bibliothèque (non synchronisé seul : il voyage avec sa Partie)."""

    class Etat(models.TextChoices):
        OK = "ok", "Présent"
        MANQUANT = "manquant", "Manquant"
        ALTERE = "altere", "Altéré"
        CORBEILLE = "corbeille", "À la corbeille"

    sha256 = models.CharField(max_length=64, unique=True)
    chemin = models.CharField(max_length=1000, unique=True)  # relatif à PARTITIONS_BIBLIOTHEQUE
    taille = models.BigIntegerField()
    mtime = models.FloatField()  # os.stat().st_mtime
    nb_pages = models.PositiveIntegerField()
    etat = models.CharField(max_length=12, choices=Etat.choices, default=Etat.OK)
    cree_le = models.DateTimeField(default=timezone.now)
    import_origine = models.ForeignKey(
        "importation.Import", on_delete=models.PROTECT, null=True, blank=True, related_name="fichiers"
    )

    def __str__(self):
        return self.chemin

    @property
    def chemin_absolu(self):
        """Le chemin réel sur le disque (un dossier écrit en NFD depuis un Mac est retrouvé, §3.1)."""
        from bibliotheque import fichiers

        return fichiers.chemin_absolu(self.chemin)


class Partie(Synchronisable):
    TYPE_SYNCHRO = "partie"

    class Type(models.TextChoices):
        PARTIE = "partie", "Partie"
        CONDUCTEUR = "conducteur", "Conducteur"
        GRILLE = "grille", "Grille"
        LEAD_SHEET = "lead_sheet", "Lead sheet"
        PAROLES = "paroles", "Paroles"
        TABLATURE = "tablature", "Tablature"
        AUTRE = "autre", "Autre"

    oeuvre = models.ForeignKey(Oeuvre, on_delete=models.PROTECT, related_name="parties")
    # Ne change jamais après la création (une nouvelle version = une nouvelle Partie, §4.1).
    fichier = models.ForeignKey(Fichier, on_delete=models.PROTECT, related_name="parties")
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.PARTIE)
    instrument = models.ForeignKey(
        Instrument, on_delete=models.PROTECT, null=True, blank=True, related_name="parties"
    )
    transposition = models.CharField(max_length=10, choices=Transposition.choices, blank=True, default="")
    cle = models.CharField(max_length=12, choices=Cle.choices, blank=True, default="")
    pupitre = models.CharField(max_length=20, blank=True)
    tonalite = models.CharField(max_length=50, blank=True)
    libelle = models.CharField(max_length=200, blank=True)  # vide = libellé automatique
    ordre = models.IntegerField(default=0)
    pages = models.JSONField(default=list, blank=True)  # §5.3
    ordre_lecture = models.JSONField(null=True, blank=True)  # §5.3, null = ordre naturel
    rognage_independant = models.BooleanField(default=False)
    remplacee_par = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="versions_precedentes"
    )
    notes = models.TextField(blank=True)
    cree_par = champ_cree_par()

    class Meta:
        ordering = ["ordre", "id"]

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        instance._fichier_initial = instance.__dict__.get("fichier_id")
        return instance

    def preparer_enregistrement(self):
        initial = getattr(self, "_fichier_initial", None)
        if not self._state.adding and initial is not None and self.fichier_id != initial:
            raise ValueError(
                "Le fichier d'une partie ne change jamais : une nouvelle version se fait par "
                "bibliotheque.parties.remplacer_partie() (architecture §4.1)."
            )

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self._fichier_initial = self.fichier_id

    def libelle_auto(self):
        instrument = None
        if self.instrument_id:
            instrument = {"nom": self.instrument.nom, "cle_defaut": self.instrument.cle_defaut}
        return libelles.libelle_auto(
            {
                "type": self.type,
                "transposition": self.transposition,
                "cle": self.cle,
                "pupitre": self.pupitre,
                "tonalite": self.tonalite,
            },
            instrument,
        )

    @property
    def libelle_affiche(self):
        """Le libellé saisi, sinon le libellé automatique (« Clarinette en Si♭ 1 »)."""
        return self.libelle or self.libelle_auto()

    def __str__(self):
        return f"{self.oeuvre.titre} – {self.libelle_affiche}"


class ChoixPartie(Synchronisable):
    """« Pour ce morceau, ma partie est celle-ci » ; partie nulle = « je ne joue pas » (tacet)."""

    TYPE_SYNCHRO = "choix_partie"

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="choix_parties")
    oeuvre = models.ForeignKey(Oeuvre, on_delete=models.PROTECT, related_name="choix_parties")
    ensemble = models.ForeignKey(
        Ensemble, on_delete=models.PROTECT, null=True, blank=True, related_name="choix_parties"
    )
    partie = models.ForeignKey(Partie, on_delete=models.PROTECT, null=True, blank=True, related_name="choix")

    class Meta:
        verbose_name = "choix de partie"
        constraints = [
            models.UniqueConstraint(
                fields=["utilisateur", "oeuvre", "ensemble"], condition=Q(supprime=False), name="choix_partie_unique"
            ),
            # Les NULL sont distincts pour SQLite : contrainte à part pour le choix « partout ».
            models.UniqueConstraint(
                fields=["utilisateur", "oeuvre"],
                condition=Q(supprime=False, ensemble__isnull=True),
                name="choix_partie_partout_unique",
            ),
        ]

    @staticmethod
    def uuid_pour(utilisateur, oeuvre, ensemble=None):
        return identifiants.uuid_choix_partie(
            _profil_uuid(utilisateur), oeuvre.uuid, ensemble.uuid if ensemble is not None else None
        )

    def preparer_creation(self):
        self.uuid = self.uuid_pour(self.utilisateur, self.oeuvre, self.ensemble)


class Lecture(Synchronisable):
    """Où en est une personne dans une partie (reprise de lecture, minutage)."""

    TYPE_SYNCHRO = "lecture"

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="lectures")
    partie = models.ForeignKey(Partie, on_delete=models.PROTECT, related_name="lectures")
    derniere_position = models.IntegerField(default=0)
    minutage = models.JSONField(null=True, blank=True)

    @staticmethod
    def uuid_pour(utilisateur, partie):
        return identifiants.uuid_lecture(_profil_uuid(utilisateur), partie.uuid)

    def preparer_creation(self):
        self.uuid = self.uuid_pour(self.utilisateur, self.partie)


class Setlist(Synchronisable):
    TYPE_SYNCHRO = "setlist"

    class Type(models.TextChoices):
        CONCERT = "concert", "Concert"
        REPETITION = "repetition", "Répétition"
        AUTRE = "autre", "Autre"

    titre = models.CharField(max_length=200)
    ensemble = models.ForeignKey(Ensemble, on_delete=models.PROTECT, null=True, blank=True, related_name="setlists")
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.CONCERT)
    date = models.DateField(null=True, blank=True)
    heure = models.TimeField(null=True, blank=True)
    lieu = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    elements = models.JSONField(default=list, blank=True)  # §5.4
    proprietaire = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="setlists"
    )
    # Le simple utilisateur dont la tablette l'a rendue au nom du propriétaire (§6.4.1) : elle n'ouvre que ce qu'il voit
    # lui-même, jusqu'à ce que le propriétaire ou un administrateur la rende ou l'enregistre. Jamais écrit par une tablette.
    deposee_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["date", "titre"]

    def __str__(self):
        return self.titre


class Annotation(Synchronisable):
    TYPE_SYNCHRO = "annotation"

    class Type(models.TextChoices):
        TRAIT = "trait", "Trait"
        SURLIGNEUR = "surligneur", "Surligneur"
        TEXTE = "texte", "Texte"
        SYMBOLE = "symbole", "Symbole"
        LIEN = "lien", "Lien"

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="annotations")
    partie = models.ForeignKey(Partie, on_delete=models.PROTECT, related_name="annotations")
    page = models.IntegerField(default=0)  # 0 = première page
    type = models.CharField(max_length=12, choices=Type.choices)
    donnees = models.JSONField(default=dict)  # §5.5
    cree_le_client = models.DateTimeField(null=True, blank=True)


class Favori(Synchronisable):
    TYPE_SYNCHRO = "favori"

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="favoris")
    oeuvre = models.ForeignKey(Oeuvre, on_delete=models.PROTECT, related_name="favoris")

    @staticmethod
    def uuid_pour(utilisateur, oeuvre):
        return identifiants.uuid_favori(_profil_uuid(utilisateur), oeuvre.uuid)

    def preparer_creation(self):
        self.uuid = self.uuid_pour(self.utilisateur, self.oeuvre)


class MorceauArchive(Synchronisable):
    """
    « Pour moi, ce morceau n'est plus en cours dans cette formation » : personnel, comme un favori. Actif :
    archivé ; à la corbeille : remis en cours. Le morceau reste au répertoire, et ses PDF sur la tablette.
    """

    TYPE_SYNCHRO = "morceau_archive"

    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="morceaux_archives"
    )
    ensemble = models.ForeignKey(Ensemble, on_delete=models.PROTECT, related_name="morceaux_archives")
    oeuvre = models.ForeignKey(Oeuvre, on_delete=models.PROTECT, related_name="morceaux_archives")

    class Meta:
        verbose_name = "morceau archivé"
        constraints = [
            models.UniqueConstraint(
                fields=["utilisateur", "ensemble", "oeuvre"],
                condition=Q(supprime=False),
                name="morceau_archive_unique",
            ),
        ]

    @staticmethod
    def uuid_pour(utilisateur, ensemble, oeuvre):
        return identifiants.uuid_morceau_archive(_profil_uuid(utilisateur), ensemble.uuid, oeuvre.uuid)

    def preparer_creation(self):
        self.uuid = self.uuid_pour(self.utilisateur, self.ensemble, self.oeuvre)


# Tous les modèles synchronisables, dans l'ordre des dépendances (parents d'abord).
MODELES_SYNCHRONISABLES = (
    Profil, Instrument, Ensemble, Pupitre, Oeuvre, Repertoire, Partie, ChoixPartie, Lecture, Setlist, Annotation, Favori,
    MorceauArchive,
)
MODELES_PAR_TYPE = {modele.TYPE_SYNCHRO: modele for modele in MODELES_SYNCHRONISABLES}


# ---------------------------------------------------------------------------
# Historique, tâches, réglages
# ---------------------------------------------------------------------------


class Historique(models.Model):
    """Une action tracée : qui, quand, d'où (écrite par bibliotheque.historique.tracer)."""

    class Via(models.TextChoices):
        WEB = "web", "Web"
        TABLETTE = "tablette", "Tablette"
        CLAUDE = "claude", "Claude"
        DEPOT = "depot", "Dossier de dépôt"
        SYSTEME = "systeme", "Système"

    quand = models.DateTimeField(default=timezone.now, db_index=True)
    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    via = models.CharField(max_length=10, choices=Via.choices)
    appareil = models.ForeignKey(
        "synchro.Appareil", on_delete=models.SET_NULL, null=True, blank=True, related_name="historique"
    )
    action = models.CharField(max_length=50, db_index=True)
    objet_type = models.CharField(max_length=30, blank=True)
    objet_uuid = models.UUIDField(null=True, blank=True, db_index=True)
    resume = models.TextField()  # phrase en français
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-quand", "-id"]
        verbose_name = "ligne d'historique"

    def __str__(self):
        return self.resume


class Tache(models.Model):
    """Travail confié au worker (bibliotheque.taches.planifier)."""

    class Etat(models.TextChoices):
        ATTENTE = "attente", "En attente"
        EN_COURS = "en_cours", "En cours"
        TERMINEE = "terminee", "Terminée"
        ERREUR = "erreur", "En erreur"

    type = models.CharField(max_length=40, db_index=True)
    parametres = models.JSONField(default=dict, blank=True)
    etat = models.CharField(max_length=10, choices=Etat.choices, default=Etat.ATTENTE, db_index=True)
    priorite = models.IntegerField(default=5)  # la plus grande passe en premier
    tentatives = models.IntegerField(default=0)
    # Pas avant cette heure (nouvel essai après un échec : 1 min, 10 min, 1 h ; §10.1).
    pas_avant = models.DateTimeField(null=True, blank=True)
    cree_le = models.DateTimeField(default=timezone.now)
    debut = models.DateTimeField(null=True, blank=True)
    fin = models.DateTimeField(null=True, blank=True)
    message = models.TextField(blank=True)
    resultat = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ["-priorite", "cree_le", "id"]
        indexes = [models.Index(fields=["etat", "priorite"], name="tache_a_prendre")]

    def __str__(self):
        return f"{self.type} ({self.get_etat_display()})"


class Reglage(models.Model):
    """Réglage de l'appli, valeur JSON. Clés réservées : voir RESERVES."""

    PLUS_ANCIENNE_REVISION_CONSERVEE = "plus_ancienne_revision_conservee"
    EPOQUE = "epoque"
    SEUIL_VALIDATION_MASSE = "seuil_validation_masse"
    VERSION_APP_MINIMALE = "version_app_minimale"
    # Compteur des révisions de la sauvegarde restaurée en dernier (§6.5) : toute révision plus grande
    # donnée avant la restauration a été perdue par elle. 0 : jamais de restauration.
    REVISION_RESTAURATION = "revision_restauration"
    # Jour (ISO) de la dernière restauration, tant qu'un administrateur n'a pas relu la page Comptes : la
    # sauvegarde a pu rouvrir un groupe fermé depuis, ou réactiver un compte (§10.3).
    COMPTES_A_VERIFIER = "comptes_a_verifier"

    # Valeur par défaut de chaque clé réservée (l'époque est tirée à l'installation).
    RESERVES = {
        PLUS_ANCIENNE_REVISION_CONSERVEE: 0,
        EPOQUE: None,
        SEUIL_VALIDATION_MASSE: 0.9,
        VERSION_APP_MINIMALE: 0,
        REVISION_RESTAURATION: 0,
        COMPTES_A_VERIFIER: None,
    }

    cle = models.CharField(max_length=100, unique=True)
    valeur = models.JSONField(null=True, blank=True)

    class Meta:
        verbose_name = "réglage"

    def __str__(self):
        return self.cle

    @classmethod
    def lire(cls, cle, defaut=None):
        ligne = cls.objects.filter(cle=cle).first()
        if ligne is not None:
            return ligne.valeur
        if cle == cls.EPOQUE:
            # Jamais d'époque vide : tirée et mémorisée au premier besoin.
            return cls.ecrire(cle, str(uuid.uuid4()))
        return cls.RESERVES.get(cle, defaut) if defaut is None else defaut

    @classmethod
    def ecrire(cls, cle, valeur):
        cls.objects.update_or_create(cle=cle, defaults={"valeur": valeur})
        return valeur
