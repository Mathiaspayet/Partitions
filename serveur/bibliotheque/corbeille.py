"""
Corbeille (architecture §4.0.5).

Supprimer ne fait jamais disparaître une ligne : l'objet reçoit « supprime=True » et devient une
« pierre tombale » que les tablettes tirent comme le reste. Chaque mise à la corbeille tire un
numéro de lot (lot_suppression) partagé par l'objet et tous ses dépendants : restaurer l'objet,
c'est restaurer tout le lot, annotations comprises.

    mettre_a_la_corbeille(oeuvre, par=compte, via="web")   # l'œuvre, ses parties, annotations...
    restaurer(oeuvre, par=compte, via="web")               # tout revient, avec de nouvelles révisions
    vider_corbeille(par=compte)                            # action humaine explicite, définitive

Seule vider_corbeille() efface réellement des lignes, dans le bloc revisions.effacement_autorise().
Les fichiers PDF ne sont jamais effacés : ils sont déplacés dans « Corbeille/ » du NAS (§3.2).
"""
import logging
import uuid

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from . import droits, fichiers, historique, revisions
from .taches import gestionnaire, planifier_rangement
from .models import (
    MODELES_SYNCHRONISABLES,
    Annotation,
    ChoixPartie,
    Ensemble,
    Favori,
    Fichier,
    Lecture,
    MorceauArchive,
    Oeuvre,
    Partie,
    Pupitre,
    Reglage,
    Repertoire,
    Setlist,
)

journal = logging.getLogger("partitions.corbeille")

# Les objets affichés dans la page Corbeille : ce sont leurs lots que vider_corbeille() efface.
MODELES_AFFICHES = (Oeuvre, Partie, Ensemble, Setlist)

# Parents « en cascade » de chaque modèle : mettre un parent à la corbeille y met aussi l'enfant
# (§4.0.5). Sert à restaurer les parents d'abord, et aux échanges (§6.4.3, étape 3) pour ranger un
# objet reçu d'une tablette dans le lot de son parent à la corbeille. Une setlist n'a pas de parent :
# sa formation n'est qu'une référence (purgée, elle devient null).
PARENTS = {
    Partie: ("oeuvre",),
    Repertoire: ("ensemble", "oeuvre"),
    Pupitre: ("ensemble",),
    ChoixPartie: ("partie", "oeuvre", "ensemble"),
    Lecture: ("partie",),
    Annotation: ("partie",),
    Favori: ("oeuvre",),
    MorceauArchive: ("ensemble", "oeuvre"),
}

# Noms affichés (historique, messages) : singulier, pluriel, genre.
NOMS = {
    "utilisateur": ("profil", "profils", "m"),
    "instrument": ("instrument", "instruments", "m"),
    "ensemble": ("formation", "formations", "f"),
    "pupitre": ("pupitre", "pupitres", "m"),
    "oeuvre": ("œuvre", "œuvres", "f"),
    "repertoire": ("ligne de répertoire", "lignes de répertoire", "f"),
    "partie": ("partie", "parties", "f"),
    "choix_partie": ("choix de partie", "choix de partie", "m"),
    "lecture": ("reprise de lecture", "reprises de lecture", "f"),
    "setlist": ("setlist", "setlists", "f"),
    "annotation": ("annotation", "annotations", "f"),
    "favori": ("favori", "favoris", "m"),
    "morceau_archive": ("morceau archivé", "morceaux archivés", "m"),
}


# Ordre des types dans les phrases (« 2 parties, 3 annotations et 1 favori ») : le plus parlant d'abord.
ORDRE_DES_PHRASES = (
    "oeuvre", "partie", "annotation", "ensemble", "pupitre", "repertoire", "setlist", "choix_partie",
    "lecture", "favori", "morceau_archive", "instrument", "utilisateur",
)


class CorbeilleBloquee(Exception):
    """La corbeille n'a pas pu être vidée : rien n'a été effacé (la transaction est annulée)."""


# ---------------------------------------------------------------------------
# Petits outils
# ---------------------------------------------------------------------------


def nom_objet(objet, *, majuscule=False):
    """« l'œuvre « Africa » », « la setlist « Concert » », « le favori »... (phrases de l'historique)."""
    type_synchro = objet.TYPE_SYNCHRO
    singulier, _pluriel, genre = NOMS.get(type_synchro, (type_synchro, type_synchro, "m"))
    if singulier[0] in "aeiouéœ":
        article = "l'"
    else:
        article = "la " if genre == "f" else "le "
    texte = f"{article}{singulier}"
    titre = {"oeuvre": "titre", "setlist": "titre", "ensemble": "nom", "instrument": "nom"}.get(type_synchro)
    if titre:
        texte += f" « {getattr(objet, titre)} »"
    elif type_synchro == "partie":
        texte += f" « {objet} »"
    return texte[0].upper() + texte[1:] if majuscule else texte


def accord(objet, masculin, feminin):
    """Accorde un participe avec le type de l'objet : accord(oeuvre, "restauré", "restaurée")."""
    return feminin if NOMS.get(objet.TYPE_SYNCHRO, ("", "", "m"))[2] == "f" else masculin


def compter(nombres):
    """{"annotation": 1, "partie": 2} -> « 2 parties et 1 annotation » (ORDRE_DES_PHRASES)."""
    morceaux = []
    for type_synchro in ORDRE_DES_PHRASES:
        nombre = nombres.get(type_synchro, 0)
        if nombre:
            singulier, pluriel, _genre = NOMS[type_synchro]
            morceaux.append(f"{nombre} {singulier if nombre == 1 else pluriel}")
    if not morceaux:
        return ""
    if len(morceaux) == 1:
        return morceaux[0]
    return ", ".join(morceaux[:-1]) + " et " + morceaux[-1]


def lignes_du_lot(lot):
    """Toutes les lignes (tous modèles synchronisables) d'un lot de suppression."""
    lignes = []
    for modele in MODELES_SYNCHRONISABLES:
        lignes.extend(modele.objects.filter(lot_suppression=lot).order_by("revision"))
    return lignes


def _dependants(objet):
    """Les dépendants encore actifs d'un objet (§4.0.5), dans l'ordre parents d'abord."""
    if isinstance(objet, Oeuvre):
        return [
            *Partie.objets_actifs.filter(oeuvre=objet),
            *Repertoire.objets_actifs.filter(oeuvre=objet),
            *Favori.objets_actifs.filter(oeuvre=objet),
            *MorceauArchive.objets_actifs.filter(oeuvre=objet),
            *ChoixPartie.objets_actifs.filter(oeuvre=objet),
            *Lecture.objets_actifs.filter(partie__oeuvre=objet),
            *Annotation.objets_actifs.filter(partie__oeuvre=objet),
        ]
    if isinstance(objet, Partie):
        return [
            *Annotation.objets_actifs.filter(partie=objet),
            *ChoixPartie.objets_actifs.filter(partie=objet),
            *Lecture.objets_actifs.filter(partie=objet),
        ]
    if isinstance(objet, Ensemble):
        return [
            *Pupitre.objets_actifs.filter(ensemble=objet),
            *Repertoire.objets_actifs.filter(ensemble=objet),
            *ChoixPartie.objets_actifs.filter(ensemble=objet),
            *MorceauArchive.objets_actifs.filter(ensemble=objet),
        ]
    return []  # Setlist, annotation, favori... : rien ne dépend d'eux.


def tete_du_lot(lot):
    """
    La tête d'un lot de suppression : la ligne mise directement à la corbeille (celle que la page
    Corbeille affiche et que restaurer() reçoit), ou None si plus aucune ligne de ce lot n'est
    supprimée directement. Un lot sans tête est un lot orphelin : ses lignes ne sont plus
    restaurables depuis l'interface (cela ne doit jamais arriver, §4.0.5).
    """
    if lot is None:
        return None
    for modele in MODELES_SYNCHRONISABLES:
        tete = modele.objects.filter(lot_suppression=lot, supprime=True, suppression_directe=True).first()
        if tete is not None:
            return tete
    return None


def parents_de(objet):
    """Les parents « en cascade » d'un objet (déjà chargés), sans les valeurs nulles."""
    parents = []
    for champ in PARENTS.get(type(objet), ()):
        parent = getattr(objet, champ)
        if parent is not None:
            parents.append(parent)
    return parents


def parent_a_la_corbeille(objet):
    """Le premier parent de l'objet qui est à la corbeille, ou None (§6.4.3, étape 3)."""
    for parent in parents_de(objet):
        if parent.supprime:
            return parent
    return None


# ---------------------------------------------------------------------------
# Mise à la corbeille
# ---------------------------------------------------------------------------


def mettre_dans_le_lot(objet, lot, *, quand=None):
    """
    Range un objet (en mémoire, pas encore enregistré) dans un lot existant, comme dépendant :
    supprime=True, suppression_directe=False. La restauration du lot le rendra.
    """
    objet.supprime = True
    objet.supprime_le = quand or timezone.now()
    objet.lot_suppression = lot
    objet.suppression_directe = False


def supprimer_directement(objet, *, contenu=True, quand=None):
    """
    Met à la corbeille un objet SANS ses dépendants, dans un lot à lui (suppression directe) et
    l'enregistre. Sert aux petits objets (annotation gommée, favori retiré...) et aux échanges.
    Renvoie le lot. À appeler dans une transaction.
    """
    lot = uuid.uuid4()
    objet.supprime = True
    objet.supprime_le = quand or timezone.now()
    objet.lot_suppression = lot
    objet.suppression_directe = True
    objet.save(contenu=contenu)
    return lot


def deplacer_dans_la_corbeille(objet, *, contenu=True, quand=None):
    """
    Cœur de mettre_a_la_corbeille(), sans historique : l'objet et ses dépendants actifs reçoivent le
    même lot neuf (révisions neuves). Renvoie (lot, {type: nombre de dépendants}).
    À appeler dans une transaction.
    """
    quand = quand or timezone.now()
    dependants = _dependants(objet)
    lot = supprimer_directement(objet, contenu=contenu, quand=quand)
    nombres = {}
    for dependant in dependants:
        mettre_dans_le_lot(dependant, lot, quand=quand)
        # Une cascade n'est pas une modification de contenu du dépendant.
        dependant.save(contenu=False)
        nombres[dependant.TYPE_SYNCHRO] = nombres.get(dependant.TYPE_SYNCHRO, 0) + 1
    return lot, nombres


def mettre_a_la_corbeille(objet, *, par, via, appareil=None):
    """
    Met un objet à la corbeille avec ses dépendants (§4.0.5) et renvoie le numéro de lot.

    - Œuvre : ses parties, répertoires, favoris, morceaux archivés, choix de partie, lectures, annotations ;
    - Partie : ses annotations, choix de partie et lectures ;
    - Formation : ses pupitres, répertoires, choix de partie et morceaux archivés ;
    - Setlist et petits objets : rien d'autre.
    Les dépendants déjà à la corbeille gardent leur propre lot. Un objet déjà à la corbeille n'est
    pas touché (son lot est renvoyé).

    « par » doit en avoir le droit (droits.verifier_suppression), sinon ActionInterdite et rien n'est écrit ;
    par=None : l'appli elle-même.
    """
    with transaction.atomic():
        objet = type(objet).objects.get(pk=objet.pk)
        if objet.supprime:
            return objet.lot_suppression
        if par is not None:
            droits.verifier_suppression(par, objet)
        lot, nombres = deplacer_dans_la_corbeille(objet)
        avec = compter(nombres)
        resume = f"{nom_objet(objet, majuscule=True)} {accord(objet, 'mis', 'mise')} à la corbeille"
        resume += f", avec {avec}." if avec else "."
        historique.tracer(
            "corbeille",
            objet,
            par=par,
            via=via,
            appareil=appareil,
            resume=resume,
            details={"lot": str(lot), "dependants": nombres},
        )
    return lot


# ---------------------------------------------------------------------------
# Restauration
# ---------------------------------------------------------------------------


def restaurer_lot(objet, *, vus=None):
    """
    Cœur de restaurer(), sans historique : remet en service toutes les lignes du lot de l'objet
    (nouvelles révisions, modifie_le_contenu inchangé). Les parents encore à la corbeille dans un
    AUTRE lot sont restaurés d'abord (avec leur lot) : sinon une partie reviendrait sous une œuvre
    invisible. Renvoie {type: nombre de lignes restaurées}. À appeler dans une transaction.
    """
    vus = set() if vus is None else vus
    lot = objet.lot_suppression
    if lot is not None:
        if lot in vus:
            return {}
        vus.add(lot)
        lignes = lignes_du_lot(lot)
    else:  # ancienne pierre tombale sans lot : seulement l'objet
        lignes = [objet]

    nombres = {}
    # 1. Les parents d'abord (lots différents encore à la corbeille).
    for ligne in lignes:
        for parent in parents_de(ligne):
            if parent.supprime and parent.lot_suppression != lot:
                for cle, nombre in restaurer_lot(parent, vus=vus).items():
                    nombres[cle] = nombres.get(cle, 0) + nombre

    # 2. Puis le lot lui-même.
    for ligne in lignes:
        ligne.refresh_from_db()
        if not ligne.supprime:
            continue
        ligne.supprime = False
        ligne.supprime_le = None
        ligne.lot_suppression = None
        ligne.suppression_directe = False
        try:
            with transaction.atomic():
                ligne.save(contenu=False)
        except IntegrityError:
            # Un homonyme actif a été créé entre-temps (contrainte d'unicité) : la ligne reste à la
            # corbeille plutôt que d'en écraser une autre.
            journal.warning("Restauration impossible (doublon actif) : %s %s", ligne.TYPE_SYNCHRO, ligne.uuid)
            ligne.refresh_from_db()
            continue
        nombres[ligne.TYPE_SYNCHRO] = nombres.get(ligne.TYPE_SYNCHRO, 0) + 1
        if isinstance(ligne, Partie):
            _remettre_fichier(ligne)
    return nombres


def _remettre_fichier(partie):
    """Le fichier d'une partie restaurée qui avait été rangé dans Corbeille/ redevient « présent »."""
    fichier = Fichier.objects.get(pk=partie.fichier_id)
    if fichier.etat == Fichier.Etat.CORBEILLE:
        fichier.etat = Fichier.Etat.OK
        fichier.save(update_fields=["etat"])


def restaurer(objet, *, par, via, appareil=None):
    """
    Sort un objet de la corbeille avec tout son lot (§4.0.5) : œuvre, parties, annotations (même
    celles faites hors ligne entre-temps, rangées dans le lot). Renvoie le nombre de lignes restaurées.
    Même droit que pour supprimer, parents rappelés compris (droits.verifier_restauration), sinon ActionInterdite.
    """
    with transaction.atomic():
        objet = type(objet).objects.get(pk=objet.pk)
        if not objet.supprime:
            return 0
        if par is not None:
            droits.verifier_restauration(par, objet)
        nombres = restaurer_lot(objet)
        total = sum(nombres.values())
        autres = dict(nombres)
        autres[objet.TYPE_SYNCHRO] = autres.get(objet.TYPE_SYNCHRO, 1) - 1
        avec = compter(autres)
        resume = f"{nom_objet(objet, majuscule=True)} {accord(objet, 'sorti', 'sortie')} de la corbeille"
        resume += f", avec {avec}." if avec else "."
        historique.tracer(
            "restaurer",
            objet,
            par=par,
            via=via,
            appareil=appareil,
            resume=resume,
            details={"restaurees": nombres},
        )
    return total


# ---------------------------------------------------------------------------
# Vider la corbeille
# ---------------------------------------------------------------------------


def _references():
    """(modèle, champ) de chaque clé étrangère entre modèles synchronisables."""
    references = []
    for modele in MODELES_SYNCHRONISABLES:
        for champ in modele._meta.concrete_fields:
            if champ.is_relation and champ.related_model in MODELES_SYNCHRONISABLES:
                references.append((modele, champ))
    return references


def _lots_affiches(choisis=None):
    """
    Les lots des objets affichés dans la corbeille (œuvres, parties, formations, setlists). Avec
    « choisis » (les lots que la personne a vus en cliquant sur « Vider »), seulement ceux-là : ce qui
    a été mis à la corbeille ensuite n'est pas effacé.
    """
    lots, sans_lot = set(), {}
    for modele in MODELES_AFFICHES:
        for pk, lot in modele.objects.filter(supprime=True, suppression_directe=True).values_list(
            "pk", "lot_suppression"
        ):
            if lot is None:
                if choisis is None:
                    sans_lot.setdefault(modele, set()).add(pk)
            elif choisis is None or lot in choisis:
                lots.add(lot)
    return lots, sans_lot


def lots_a_vider():
    """Les lots que vider_corbeille() effacerait maintenant (à passer à la tâche « vider_corbeille »)."""
    return sorted(str(lot) for lot in _lots_affiches()[0])


def _a_purger(lots, sans_lot):
    """
    Les lignes à effacer, par modèle : celles des lots, plus toutes les lignes qui désignent une
    ligne effacée (pierres tombales comprises), de proche en proche. Deux références sont traitées à
    part (jamais effacées pour autant) : la formation d'une setlist (mise à null) et l'ancienne
    version d'une partie (remplacee_par redirigé), qui restent actives.
    Renvoie ({modèle: set(pk)}, [setlists à détacher], [parties à rediriger]).
    """
    purge = {modele: set() for modele in MODELES_SYNCHRONISABLES}
    if lots:
        for modele in MODELES_SYNCHRONISABLES:
            purge[modele].update(modele.objects.filter(lot_suppression__in=lots).values_list("pk", flat=True))
    for modele, pks in sans_lot.items():
        purge[modele].update(pks)

    references = _references()
    a_detacher, a_rediriger = set(), set()
    nouveau = True
    while nouveau:
        nouveau = False
        for modele, champ in references:
            cibles = purge[champ.related_model]
            if not cibles:
                continue
            for pk, supprime in (
                modele.objects.filter(**{f"{champ.attname}__in": list(cibles)})
                .exclude(pk__in=list(purge[modele]))
                .values_list("pk", "supprime")
            ):
                if modele is Setlist and champ.name == "ensemble" and not supprime:
                    a_detacher.add(pk)
                elif modele is Partie and champ.name == "remplacee_par" and not supprime:
                    a_rediriger.add(pk)
                else:
                    purge[modele].add(pk)
                    nouveau = True
    return purge, a_detacher, a_rediriger


def _ranger_fichiers(parties_a_purger):
    """
    Hors transaction : déplace dans Corbeille/ les fichiers des parties effacées qu'aucune autre
    partie n'utilise (jamais d'effacement). Renvoie (pk des fichiers rangés, pk de tous les fichiers
    marqués « corbeille ») : un fichier déjà absent du disque est marqué sans être compté comme rangé.
    """
    ranges, marques = [], []
    fichiers_ids = set(Partie.objects.filter(pk__in=parties_a_purger).values_list("fichier_id", flat=True))
    encore_utilises = set(
        Partie.objects.filter(fichier_id__in=fichiers_ids).exclude(pk__in=parties_a_purger).values_list(
            "fichier_id", flat=True
        )
    )
    for fichier in Fichier.objects.filter(pk__in=fichiers_ids - encore_utilises):
        marques.append(fichier.pk)
        if fichier.chemin.startswith(fichiers.DOSSIER_CORBEILLE + "/"):
            ranges.append(fichier.pk)
            continue
        nom = fichier.chemin.rsplit("/", 1)[-1]

        def mise_a_jour(chemin_final, fichier=fichier):
            fichier.chemin = chemin_final
            fichier.etat = Fichier.Etat.CORBEILLE
            fichier.save(update_fields=["chemin", "etat"])

        ancien = fichier.chemin
        try:
            fichiers.deplacer(fichier.chemin, f"{fichiers.DOSSIER_CORBEILLE}/{nom}", mise_a_jour=mise_a_jour)
        except FileNotFoundError:
            # Fichier déjà absent du disque (signalé par la vérification) : on garde sa ligne.
            journal.warning("Fichier introuvable en vidant la corbeille : %s", fichier.chemin)
            fichier.etat = Fichier.Etat.CORBEILLE
            fichier.save(update_fields=["etat"])
            continue
        ranges.append(fichier.pk)
        _retirer_dossier_devenu_vide(ancien)
    return ranges, marques


def _retirer_dossier_devenu_vide(ancien):
    """
    Après le rangement d'un PDF dans Corbeille/ : son dossier de Bibliothèque/, s'il est resté vide, est
    retiré, puis ses parents devenus vides (§3.6 f). Un dossier qui contient encore quoi que ce soit
    (autre PDF, fichier caché, @eaDir) reste ; Bibliothèque/ elle-même n'est jamais retirée. Le vidage
    de la corbeille n'échoue jamais pour ça.
    """
    dossier = fichiers.nfc(ancien).rsplit("/", 1)[0] if "/" in ancien else ""
    if not dossier.startswith(fichiers.DOSSIER_BIBLIOTHEQUE + "/"):
        return []
    try:
        retires = fichiers.retirer_dossier_vide(dossier)
    except (OSError, fichiers.EcritureInterdite) as erreur:
        journal.warning("Dossier vide %s non retiré après le vidage de la corbeille : %s", dossier, erreur)
        return []
    for retire in retires:
        journal.info("Dossier vide retiré après le vidage de la corbeille : %s", retire)
    return retires


def _ordre_des_parties(pks):
    """Les parties à effacer, par vagues : une ancienne version avant celle qui la remplace."""
    restantes = set(pks)
    while restantes:
        remplacantes = set(
            Partie.objects.filter(pk__in=list(restantes), remplacee_par_id__in=list(restantes)).values_list(
                "remplacee_par_id", flat=True
            )
        )
        vague = restantes - remplacantes
        if not vague:  # pragma: no cover - un cycle de versions est impossible
            raise CorbeilleBloquee("Les versions de parties forment une boucle : rien n'a été effacé.")
        yield vague
        restantes = remplacantes


def _effacer(modele, pks):
    """Efface des lignes par paquets (limite de variables de SQLite)."""
    pks = sorted(pks)
    for debut in range(0, len(pks), 500):
        modele.objects.filter(pk__in=pks[debut : debut + 500]).delete()


def _resume_vidage(nombres, nb_fichiers):
    resume = f"Corbeille vidée : effacement définitif de {compter(nombres)}"
    if nb_fichiers:
        pluriel = "s" if nb_fichiers > 1 else ""
        resume += f" ; {nb_fichiers} fichier{pluriel} PDF rangé{pluriel} dans le dossier « Corbeille » du NAS"
    return resume + "."


def vider_corbeille(*, par, lots=None):
    """
    Vide la corbeille (action humaine explicite, §4.0.5) et renvoie le bilan
    {"lignes": {type: nombre}, "fichiers": n, "seuil": s}. « lots » (facultatif) : les numéros de lot
    affichés quand la personne a confirmé (lots_a_vider()) ; sans eux, toute la corbeille.

    1. Hors transaction : les fichiers des parties concernées sont déplacés dans Corbeille/ (§3.2) ;
       ils ne sont jamais effacés et leur ligne Fichier reste (état « corbeille »).
    2. Une seule transaction : setlists actives détachées d'une formation effacée, anciennes versions
       redirigées, seuil des révisions relevé (§6.3), puis effacement des lignes, dépendants d'abord.
       Si une clé étrangère PROTECT se déclenche, tout est annulé (CorbeilleBloquee).

    À appeler là où la bibliothèque est accessible en écriture : le worker, par la tâche
    « vider_corbeille » (ci-dessous) ; le conteneur « app » voit la bibliothèque en lecture seule.
    Réservé à un administrateur (relu ici : la tâche a pu attendre dans la file).
    """
    if par is not None and not droits.est_administrateur(par):
        raise droits.ActionInterdite("Seul l'administrateur peut vider la corbeille.")
    choisis = None if lots is None else {uuid.UUID(str(lot)) for lot in lots}
    lots, sans_lot = _lots_affiches(choisis)
    purge, _detacher, _rediriger = _a_purger(lots, sans_lot)
    if not any(purge.values()):
        return {"lignes": {}, "fichiers": 0, "seuil": int(Reglage.lire(Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE) or 0)}

    fichiers_ranges, fichiers_marques = _ranger_fichiers(purge[Partie])

    try:
        with transaction.atomic():
            # Recalcul dans la transaction (même lots) : rien de ce qui a changé entre-temps n'échappe.
            purge, a_detacher, a_rediriger = _a_purger(lots, sans_lot)
            maintenant = timezone.now()

            # Les fichiers rangés dont la partie a été restaurée entre-temps redeviennent présents.
            for fichier in Fichier.objects.filter(pk__in=fichiers_marques, etat=Fichier.Etat.CORBEILLE):
                if Partie.objects.filter(fichier=fichier).exclude(pk__in=list(purge[Partie])).exists():
                    fichier.etat = Fichier.Etat.OK
                    fichier.save(update_fields=["etat"])

            seuil = int(Reglage.lire(Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE) or 0)
            for modele, pks in purge.items():
                if pks:
                    plus_haute = max(modele.objects.filter(pk__in=list(pks)).values_list("revision", flat=True))
                    seuil = max(seuil, plus_haute)
            Reglage.ecrire(Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE, seuil)

            for setlist in Setlist.objects.filter(pk__in=list(a_detacher)):
                setlist.ensemble = None
                setlist.save(contenu=False)
            for partie in Partie.objects.filter(pk__in=list(a_rediriger)).select_related("remplacee_par"):
                # La version suivante est effacée : on saute à la suivante encore là, sinon plus rien.
                suivante = partie.remplacee_par
                while suivante is not None and suivante.pk in purge[Partie]:
                    suivante = suivante.remplacee_par
                partie.remplacee_par = suivante
                partie.save(contenu=False)
            if a_rediriger:
                # Son PDF est dans « Anciennes versions/ » : redevenue la version courante, elle reprend le
                # nom standard (règle d'or n° 3, §10.1). Le rangement ne fait rien s'il n'y a rien à faire.
                planifier_rangement("ancienne version redevenue courante")

            nombres = {}
            with revisions.effacement_autorise():
                for modele in reversed(MODELES_SYNCHRONISABLES):
                    pks = purge[modele]
                    if not pks:
                        continue
                    if modele is Partie:
                        for vague in _ordre_des_parties(pks):
                            _effacer(Partie, vague)
                    else:
                        _effacer(modele, pks)
                    nombres[modele.TYPE_SYNCHRO] = len(pks)

            historique.tracer(
                "vider_corbeille",
                None,
                par=par,
                via="web" if par is not None else "systeme",
                resume=_resume_vidage(nombres, len(fichiers_ranges)),
                details={"lignes": nombres, "fichiers": len(fichiers_ranges), "seuil": seuil, "quand": maintenant.isoformat()},
            )
    except ProtectedError as erreur:
        raise CorbeilleBloquee(
            "La corbeille n'a pas pu être vidée : un élément encore utilisé s'y rattache. Rien n'a été effacé."
        ) from erreur
    return {"lignes": nombres, "fichiers": len(fichiers_ranges), "seuil": seuil}


@gestionnaire("vider_corbeille")
def tache_vider_corbeille(tache):
    """
    Tâche du worker, planifiée par le bouton « Vider la corbeille » :
        planifier("vider_corbeille", {"par": compte.pk, "lots": lots_a_vider()})
    """
    parametres = tache.parametres or {}
    par = get_user_model().objects.filter(pk=parametres.get("par")).first() if parametres.get("par") else None
    return vider_corbeille(par=par, lots=parametres.get("lots"))
