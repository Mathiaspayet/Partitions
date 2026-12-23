"""
Données : qui a ajouté chaque œuvre, chaque partie et chaque formation (cree_par), d'après les imports et
l'historique.

- œuvre : le compte de l'import qui l'a créée (sinon celui qui l'a validé), à défaut la ligne « creer » de
  l'historique ;
- partie : le compte de l'import qui l'a rangée ; une nouvelle version garde l'auteur de la première ;
- formation : la ligne « creer » de l'historique ;
- ligne de répertoire : laissée vide.

Vide : inconnu, seul un administrateur pourra supprimer. Sans révision : ce champ n'est jamais envoyé aux
tablettes. Rejouable : seuls les champs vides sont remplis.
"""
from django.conf import settings
from django.db import migrations


def _createurs(Historique, type_objet):
    """{uuid (texte): compte} d'après la plus ancienne ligne « creer » qui nomme un compte."""
    createurs = {}
    lignes = Historique.objects.filter(action="creer", objet_type=type_objet, utilisateur__isnull=False)
    for uuid, utilisateur in lignes.order_by("quand", "id").values_list("objet_uuid", "utilisateur_id"):
        createurs.setdefault(str(uuid), utilisateur)
    return createurs


def _des_imports(Import):
    """({œuvre créée: compte}, {partie: compte}), uuid en texte, d'après les imports validés, les plus anciens d'abord."""
    oeuvres, parties = {}, {}
    champs = ("utilisateur_id", "valide_par_id", "oeuvres", "parties", "proposition")
    for depose_par, valide_par, uuids, rangees, proposition in (
        Import.objects.filter(etat="valide").order_by("valide_le", "id").values_list(*champs).iterator()
    ):
        auteur = depose_par or valide_par
        if auteur is None:
            continue
        completees = {
            str(oeuvre.get("existante"))
            for oeuvre in ((proposition or {}).get("oeuvres") or [])
            if isinstance(oeuvre, dict) and oeuvre.get("existante")
        }
        for uuid in uuids or []:
            if str(uuid) not in completees:
                oeuvres.setdefault(str(uuid), auteur)
        for uuid in rangees or []:
            parties.setdefault(str(uuid), auteur)
    return oeuvres, parties


def remplir_les_auteurs(apps, schema_editor):
    Ensemble = apps.get_model("bibliotheque", "Ensemble")
    Historique = apps.get_model("bibliotheque", "Historique")
    Oeuvre = apps.get_model("bibliotheque", "Oeuvre")
    Partie = apps.get_model("bibliotheque", "Partie")
    Import = apps.get_model("importation", "Import")

    oeuvres, parties = _des_imports(Import)
    for uuid, auteur in _createurs(Historique, "oeuvre").items():
        oeuvres.setdefault(uuid, auteur)
    formations = _createurs(Historique, "ensemble")
    for modele, auteurs in ((Oeuvre, oeuvres), (Ensemble, formations)):
        for pk, uuid in list(modele.objects.filter(cree_par__isnull=True).values_list("pk", "uuid")):
            if str(uuid) in auteurs:
                modele.objects.filter(pk=pk).update(cree_par_id=auteurs[str(uuid)])

    # {nouvelle version: ancienne} : on remonte à la première version.
    lignes = list(Partie.objects.values_list("pk", "uuid", "remplacee_par_id", "cree_par_id"))
    uuids = {pk: str(uuid) for pk, uuid, _suivante, _auteur in lignes}
    precedentes = {suivante: pk for pk, _uuid, suivante, _auteur in lignes if suivante}
    for pk, _uuid, _suivante, deja in lignes:
        if deja is not None:
            continue
        premiere, vues = pk, {pk}
        while precedentes.get(premiere) and precedentes[premiere] not in vues:
            premiere = precedentes[premiere]
            vues.add(premiere)
        auteur = parties.get(uuids[premiere])
        if auteur is not None:
            Partie.objects.filter(pk=pk).update(cree_par_id=auteur)


class Migration(migrations.Migration):
    dependencies = [
        ("bibliotheque", "0005_groupes_et_morceaux_archives"),
        ("importation", "0003_import_indications"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(remplir_les_auteurs, migrations.RunPython.noop),
    ]
