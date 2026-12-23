"""
Lectures pour le connecteur Claude : ce que les outils (mcp_outils.py) renvoient, mis en forme
pour Claude (dictionnaires JSON, noms et dates lisibles, uuid pour chaque objet).

Rien n'est écrit ici. Les règles métier viennent des fonctions partagées :
- « ma partie » : bibliotheque.correspondance.ma_partie (§7.2) ;
- libellés : Partie.libelle_affiche et bibliotheque.libelles (§15, contrats/libelles.json) ;
- ordre de lecture : bibliotheque.ordre_lecture (« 1-3, 1-2, 4 ») ;
- imports : importation.services (est_sur, progression, nom_affiche...).

Les comptes « concernés » par une setlist : les membres de sa formation (un pupitre actif) ; sans
formation, son propriétaire ; sans propriétaire, tous les comptes. L'autre compte, qui ne joue pas
dans cette formation, n'est jamais compté comme « sans partie ».
"""
import datetime

from django.contrib.auth import get_user_model
from django.utils import timezone

from bibliotheque import correspondance, libelles, normalisation, ordre_lecture
from bibliotheque.models import Instrument, MorceauArchive, Oeuvre, Partie, Pupitre, Repertoire, Setlist, Transposition

# Statuts de répertoire qui comptent pour « Il me manque » : le répertoire joué ou en cours d'étude.
STATUTS_ACTIFS = (Repertoire.Statut.ACTUEL, Repertoire.Statut.A_TRAVAILLER)
JOURS_ALERTE_SETLIST = 7  # alerte « pas de partie » pendant les 7 jours qui précèdent (§8.3)


# ---------------------------------------------------------------------------
# Petits formats
# ---------------------------------------------------------------------------


def quand(moment):
    """« 2026-12-21 19:15 » (heure de Paris), ou None."""
    return timezone.localtime(moment).strftime("%Y-%m-%d %H:%M") if moment else None


def jour(date):
    return date.isoformat() if date else None


def heure(valeur):
    return valeur.strftime("%H:%M") if valeur else None


def duree(secondes):
    """275 -> « 4 min 35 » ; None -> None."""
    if secondes is None:
        return None
    minutes, reste = divmod(int(secondes), 60)
    if minutes >= 60:
        heures, minutes = divmod(minutes, 60)
        return f"{heures} h {minutes:02d}"
    return f"{minutes} min {reste:02d}" if reste else f"{minutes} min"


def aujourdhui():
    return timezone.localdate()


# ---------------------------------------------------------------------------
# Comptes
# ---------------------------------------------------------------------------


def comptes():
    """Les comptes actifs (deux au plus), dans l'ordre de création."""
    return list(get_user_model().objects.filter(is_active=True).select_related("profil").order_by("pk"))


def nom_compte(utilisateur):
    if utilisateur is None:
        return None
    profil = getattr(utilisateur, "profil", None)
    return (profil.nom_affiche if profil is not None else "") or utilisateur.get_username()


def comptes_designes(texte, en_plus=()):
    """
    Les comptes qui portent cet identifiant, ce nom affiché (sans tenir compte de la casse) ou cet uuid de
    profil, parmi les comptes actifs et « en_plus » (ceux, même désactivés, qu'un pupitre désigne encore).
    """
    texte = (texte or "").strip().lower()
    if not texte:
        return []
    trouves = []
    for compte in {compte.pk: compte for compte in [*comptes(), *en_plus]}.values():
        profil = getattr(compte, "profil", None)
        candidats = {compte.get_username().lower()}
        if profil is not None:
            candidats |= {profil.nom_affiche.lower(), str(profil.uuid)}
        if texte in candidats:
            trouves.append(compte)
    return trouves


def trouver_compte(texte):
    """Le premier compte désigné ainsi (comptes_designes), ou None."""
    return next(iter(comptes_designes(texte)), None)


def comptes_concernes(setlist):
    """Comptes dont on cherche la partie pour cette setlist (voir l'en-tête du module)."""
    tous = comptes()
    if setlist.ensemble_id:
        membres = set(
            Pupitre.objets_actifs.filter(ensemble_id=setlist.ensemble_id).values_list("utilisateur_id", flat=True)
        )
        return [compte for compte in tous if compte.pk in membres]
    if setlist.proprietaire_id:
        return [compte for compte in tous if compte.pk == setlist.proprietaire_id]
    return tous


# ---------------------------------------------------------------------------
# Parties et œuvres
# ---------------------------------------------------------------------------


def nom_instrument(instrument):
    return instrument.nom if instrument is not None else None


def resume_partie(partie):
    """Une partie en quelques champs (uuid, libellé, instrument, pages...)."""
    resume = {
        "uuid": str(partie.uuid),
        "libelle": partie.libelle_affiche,
        "type": partie.type,
        "instrument": nom_instrument(partie.instrument),
        "transposition": partie.transposition,
        "cle": partie.cle,
        "pupitre": partie.pupitre,
        "tonalite": partie.tonalite,
        "pages": partie.fichier.nb_pages,
    }
    if partie.libelle:
        resume["libelle_automatique"] = partie.libelle_auto()
    if partie.ordre_lecture:
        resume["ordre_lecture"] = ordre_lecture.ecrire(partie.ordre_lecture)
        # Exception à la règle des outils (pages à partir de 0) : à lire et à écrire tel quel.
        resume["ordre_lecture_pages"] = "numéros de page à partir de 1, comme dans l'appli (sans conversion)"
    if partie.notes:
        resume["notes"] = partie.notes
    if partie.remplacee_par_id:
        resume["remplacee_par"] = str(partie.remplacee_par.uuid)
    if partie.supprime:
        resume["a_la_corbeille"] = True
    if partie.fichier.etat != "ok":
        resume["fichier"] = partie.fichier.get_etat_display()
    return resume


def resume_oeuvre(oeuvre, *, avec_formations=None):
    resume = {"uuid": str(oeuvre.uuid), "titre": oeuvre.titre}
    for champ in ("sous_titre", "compositeur", "arrangeur"):
        if getattr(oeuvre, champ):
            resume[champ] = getattr(oeuvre, champ)
    if oeuvre.supprime:
        resume["a_la_corbeille"] = True
    if avec_formations is not None:
        resume["formations"] = avec_formations
    return resume


CHAMPS_FICHE_OEUVRE = (
    "titre", "sous_titre", "compositeur", "arrangeur", "parolier", "genre", "tonalite", "tempo", "duree_secondes",
    "annee", "editeur", "reference", "niveau", "etiquettes", "notes",
)  # fmt: skip


def fiche_oeuvre(oeuvre):
    fiche = {"uuid": str(oeuvre.uuid)}
    for champ in CHAMPS_FICHE_OEUVRE:
        fiche[champ] = getattr(oeuvre, champ)
    if oeuvre.duree_secondes is not None:
        fiche["duree"] = duree(oeuvre.duree_secondes)
    if oeuvre.supprime:
        fiche["a_la_corbeille"] = True
    return fiche


def parties_courantes(oeuvre):
    """Les parties actives et à jour d'une œuvre (sans les anciennes versions)."""
    return list(
        Partie.objets_actifs.filter(oeuvre=oeuvre, remplacee_par__isnull=True)
        .select_related("instrument", "fichier", "remplacee_par")
        .order_by("ordre", "id")
    )


def ma_partie_texte(utilisateur, oeuvre, ensemble=None):
    """« ma partie » (§7.2) en clair : {"uuid", "libelle"}, « tacet » ou None (aucune ne correspond)."""
    trouvee = correspondance.ma_partie(utilisateur, oeuvre, ensemble)
    if trouvee is None:
        return None
    if trouvee == correspondance.TACET:
        return "tacet"
    return {"uuid": str(trouvee.uuid), "libelle": trouvee.libelle_affiche}


def pupitres_de(utilisateur, ensemble=None):
    """Les pupitres actifs d'un compte (dans une formation, ou partout), en clair."""
    pupitres = Pupitre.objets_actifs.filter(utilisateur=utilisateur).select_related("instrument", "ensemble")
    if ensemble is not None:
        pupitres = pupitres.filter(ensemble=ensemble)
    return list(pupitres.order_by("ensemble__nom", "-principal", "instrument__ordre"))


def ma_partie_par_compte(oeuvre):
    """Pour chaque compte : sa partie sans contexte, puis dans chaque formation où l'œuvre est au répertoire."""
    ensembles = [
        ligne.ensemble
        for ligne in Repertoire.objets_actifs.filter(oeuvre=oeuvre).select_related("ensemble").order_by("ensemble__nom")
        if not ligne.ensemble.supprime
    ]
    resultat = []
    for compte in comptes():
        pupitres = pupitres_de(compte)
        if not pupitres:
            resultat.append(
                {"compte": nom_compte(compte), "remarque": "aucun pupitre : l'ajouter à ses formations (enregistrer_pupitre, ou dans l'appli)"}
            )
            continue
        contextes = [{"formation": None, "partie": ma_partie_texte(compte, oeuvre)}]
        formations_du_compte = {pupitre.ensemble_id for pupitre in pupitres}
        for ensemble in ensembles:
            if ensemble.pk in formations_du_compte:
                contextes.append({"formation": ensemble.nom, "partie": ma_partie_texte(compte, oeuvre, ensemble)})
        resultat.append({"compte": nom_compte(compte), "contextes": contextes})
    return resultat


def archives_de(utilisateur, ensemble):
    """pk des œuvres au répertoire de cette formation que cette personne a archivées pour elle."""
    siennes = MorceauArchive.objets_actifs.filter(utilisateur=utilisateur, ensemble=ensemble).values("oeuvre")
    lignes = Repertoire.objets_actifs.filter(ensemble=ensemble, oeuvre__supprime=False, oeuvre__in=siennes)
    return set(lignes.values_list("oeuvre_id", flat=True))


def formations_de(oeuvre, utilisateur):
    archives = set(
        MorceauArchive.objets_actifs.filter(utilisateur=utilisateur, oeuvre=oeuvre).values_list("ensemble_id", flat=True)
    )
    return [
        {
            "uuid": str(ligne.ensemble.uuid),
            "nom": ligne.ensemble.nom,
            "statut": ligne.statut,
            **({"archive_pour_moi": True} if ligne.ensemble_id in archives else {}),
        }
        for ligne in Repertoire.objets_actifs.filter(oeuvre=oeuvre).select_related("ensemble").order_by("ensemble__nom")
        if not ligne.ensemble.supprime
    ]


def _instruments_proposes():
    """Les instruments que proposent les listes de l'appli (actifs, dans l'ordre du conducteur)."""
    return list(Instrument.objets_actifs.filter(actif=True).order_by("ordre", "nom"))


def instruments_nommes(texte, en_plus=()):
    """
    Les instruments désignés par ce texte (normalisé) : celui qui porte ce nom ; sinon ceux dont c'est un
    synonyme, puis ceux dont le nom le contient en entier (« alto » : le saxophone d'après le dictionnaire,
    mais aussi « Alto (cordes) », « Clarinette alto »...). Plusieurs : le texte est ambigu, à la personne de
    choisir. Cherchés parmi ceux que propose l'appli et « en_plus » (déjà choisis, même désactivés depuis).
    """
    cherche = normalisation.normaliser(texte or "")
    if not cherche:
        return []
    instruments = {i.pk: i for i in [*_instruments_proposes(), *en_plus]}.values()
    par_nom = [i for i in instruments if normalisation.normaliser(i.nom) == cherche]
    if par_nom:
        return par_nom
    par_synonyme = [i for i in instruments if cherche in (i.synonymes or [])]
    if not par_synonyme:
        return []  # inconnu (« saxophone ») : instruments_proches propose
    contenu = [i for i in instruments if i not in par_synonyme and f" {cherche} " in f" {normalisation.normaliser(i.nom)} "]
    return par_synonyme + contenu


def instrument_par_nom(texte):
    """Un Instrument actif par son nom ou l'un de ses synonymes (normalisés), ou None (le premier s'il y en a plusieurs)."""
    return next(iter(instruments_nommes(texte)), None)


def instruments_proches(texte, limite=8):
    """
    Les noms d'instruments qui ressemblent à ce texte : d'abord ceux qui ont un mot commun d'au moins trois
    lettres (« saxophone » -> les saxophones), puis ceux qui s'écrivent presque pareil (faute de frappe) ;
    toute la liste si rien ne ressemble. Sert à proposer un choix, jamais à choisir.
    """
    from rapidfuzz import fuzz

    cherche = normalisation.normaliser(texte or "")
    mots = {mot for mot in cherche.split() if len(mot) >= 3}
    instruments = _instruments_proposes()
    notes = []
    for instrument in instruments:
        formes = [normalisation.normaliser(instrument.nom), *(instrument.synonymes or [])]
        score = max(fuzz.ratio(cherche, forme) for forme in formes)
        mot_commun = any(mots & set(forme.split()) for forme in formes)
        if mot_commun or score >= 75:
            notes.append((mot_commun, score, instrument.nom))
    notes.sort(key=lambda note: note[:2], reverse=True)  # tri stable : à égalité, l'ordre du conducteur
    return [nom for _mot, _score, nom in notes[:limite]] or [instrument.nom for instrument in instruments]


def libelle_pupitre(pupitre):
    """
    Le libellé de l'appli, suivi de ce qu'il passe sous silence : transposition « ut » ou « autre », clé
    habituelle de l'instrument, « principal ». Deux pupitres aux champs différents se lisent donc
    différemment, et la phrase d'une modification montre toujours ce qui a changé.
    """
    texte, precisions = str(pupitre), []
    if pupitre.transposition == Transposition.UT:
        precisions.append("en Ut")
    elif pupitre.transposition == Transposition.AUTRE:
        precisions.append("autre transposition")
    if pupitre.cle and (pupitre.cle not in libelles.NOMS_CLE or pupitre.cle == pupitre.instrument.cle_defaut):
        precisions.append(pupitre.get_cle_display().lower())
    if pupitre.principal:
        precisions.append("principal")
    return f"{texte} ({', '.join(precisions)})" if precisions else texte


def fiche_pupitre(pupitre):
    return {
        "uuid": str(pupitre.uuid),
        "compte": nom_compte(pupitre.utilisateur),
        "libelle": str(pupitre),
        "instrument": pupitre.instrument.nom,
        "transposition": pupitre.transposition,
        "cle": pupitre.cle,
        "pupitre": pupitre.pupitre,
        "principal": pupitre.principal,
    }


# ---------------------------------------------------------------------------
# Setlists
# ---------------------------------------------------------------------------


def elements_setlist(setlist, *, concernes=None):
    """
    Les éléments d'une setlist en clair, avec la partie trouvée pour chaque compte concerné, et les
    totaux : {"elements": [...], "duree_totale", "manquants": {compte: n}}.
    """
    concernes = comptes_concernes(setlist) if concernes is None else concernes
    uuids = [e.get("oeuvre") for e in setlist.elements or [] if e.get("type") == "oeuvre"]
    oeuvres = {str(o.uuid): o for o in Oeuvre.objects.filter(uuid__in=uuids)}
    ensemble = setlist.ensemble if setlist.ensemble_id and not setlist.ensemble.supprime else None
    elements, manquants = [], {nom_compte(c): 0 for c in concernes}
    cumul, numero = 0, 0
    for element in setlist.elements or []:
        type_element = element.get("type")
        sortie = {"cle": element.get("cle"), "type": type_element}
        if type_element == "oeuvre":
            numero += 1
            sortie["numero"] = numero
            oeuvre = oeuvres.get(element.get("oeuvre"))
            if element.get("note"):
                sortie["note"] = element["note"]
            if element.get("enchainer"):
                sortie["enchainer"] = True
            if oeuvre is None:
                sortie["oeuvre"] = {"uuid": element.get("oeuvre"), "titre": "(œuvre supprimée)"}
                elements.append(sortie)
                continue
            sortie["oeuvre"] = resume_oeuvre(oeuvre)
            for champ in ("tonalite", "tempo"):
                if getattr(oeuvre, champ):
                    sortie["oeuvre"][champ] = getattr(oeuvre, champ)
            if oeuvre.duree_secondes:
                cumul += oeuvre.duree_secondes
                sortie["duree"] = duree(oeuvre.duree_secondes)
                sortie["duree_cumulee"] = duree(cumul)
            if oeuvre.supprime:
                sortie["etat"] = "(à la corbeille)"
                elements.append(sortie)
                continue
            parties = {}
            for compte in concernes:
                trouvee = ma_partie_texte(compte, oeuvre, ensemble)
                if trouvee is None:
                    parties[nom_compte(compte)] = "pas de partie"
                    manquants[nom_compte(compte)] += 1
                elif trouvee == "tacet":
                    parties[nom_compte(compte)] = "tacet (ne joue pas ce morceau)"
                else:
                    parties[nom_compte(compte)] = trouvee["libelle"]
            sortie["parties"] = parties
        elif type_element in ("pause", "texte"):
            sortie["texte"] = element.get("texte", "")
        elif type_element == "fichier":
            sortie["import"] = element.get("import")
            sortie["titre"] = element.get("titre", "")
            sortie["etat"] = "partition reçue sur une tablette, pas encore rangée"
        elements.append(sortie)
    return {"elements": elements, "duree_totale": duree(cumul) if cumul else None, "manquants": manquants}


def resume_setlist(setlist, *, avec_manquants=True):
    resume = {
        "uuid": str(setlist.uuid),
        "titre": setlist.titre,
        "formation": setlist.ensemble.nom if setlist.ensemble_id else None,
        "type": setlist.get_type_display(),
        "date": jour(setlist.date),
        "heure": heure(setlist.heure),
        "lieu": setlist.lieu or None,
        "morceaux": sum(1 for e in setlist.elements or [] if e.get("type") == "oeuvre"),
    }
    if setlist.proprietaire_id:
        resume["proprietaire"] = nom_compte(setlist.proprietaire)
    if avec_manquants:
        detail = elements_setlist(setlist)
        resume["duree_totale"] = detail["duree_totale"]
        resume["sans_partie"] = detail["manquants"]
    return resume


def setlists_a_venir(limite=None):
    """Setlists actives d'aujourd'hui ou plus tard, puis celles sans date."""
    datees = list(
        Setlist.objets_actifs.filter(date__gte=aujourdhui()).select_related("ensemble", "proprietaire__profil").order_by("date", "heure", "titre")
    )
    sans_date = list(
        Setlist.objets_actifs.filter(date__isnull=True).select_related("ensemble", "proprietaire__profil").order_by("titre")
    )
    toutes = datees + sans_date
    return toutes[:limite] if limite else toutes


def etat_tablettes(setlist):
    """Ce que chaque tablette active dit d'elle-même pour cette setlist (Appareil.etat, §6.1 PATCH /moi)."""
    from synchro.models import Appareil

    resultat = []
    for appareil in Appareil.objects.filter(actif=True).select_related("utilisateur__profil").order_by("nom"):
        etat = appareil.etat if isinstance(appareil.etat, dict) else {}
        ligne = {"tablette": appareil.nom, "compte": nom_compte(appareil.utilisateur)}
        trouvee = next(
            (s for s in etat.get("setlists") or [] if isinstance(s, dict) and s.get("uuid") == str(setlist.uuid)), None
        )
        if trouvee is None:
            ligne["etat"] = "inconnu (pas encore synchronisée depuis la création de la setlist)"
        else:
            manquants = trouvee.get("manquants") or 0
            ligne["etat"] = "prête" if not manquants else f"{manquants} fichier(s) manquant(s)"
        if appareil.derniere_synchro_reussie:
            ligne["derniere_synchro"] = quand(appareil.derniere_synchro_reussie)
        resultat.append(ligne)
    return resultat


def alertes_setlists():
    """« Concert de samedi : pas de partie pour Camille sur 2 morceaux », pour les 7 jours à venir."""
    limite = aujourdhui() + datetime.timedelta(days=JOURS_ALERTE_SETLIST)
    alertes = []
    for setlist in Setlist.objets_actifs.filter(date__gte=aujourdhui(), date__lte=limite).select_related("ensemble"):
        manquants = elements_setlist(setlist)["manquants"]
        for compte, nombre in manquants.items():
            if nombre:
                alertes.append(
                    f"{setlist.titre} ({setlist.date:%d/%m}) : pas de partie pour {compte} sur {nombre} "
                    f"morceau{'x' if nombre > 1 else ''} (voir_setlist {setlist.uuid})."
                )
    return alertes


# ---------------------------------------------------------------------------
# « Il me manque » (§8.3)
# ---------------------------------------------------------------------------


def manquants_de(utilisateur):
    """
    Œuvres du répertoire (actuel ou à travailler) des formations où la personne a un pupitre, et des
    setlists à venir ou sans date qui la concernent, pour lesquelles aucune partie ne correspond à ses
    pupitres (§7.2 ; un « tacet » choisi n'est pas un manque). C'est la liste de numérisation : la
    même que la page « Il me manque » (web.manquants.oeuvres_manquantes, qui fixe les règles), dans le
    même ordre (setlists les plus proches d'abord, puis par titre), seulement mise en forme ici.
    """
    from web.manquants import oeuvres_manquantes

    resultat = []
    for ligne in oeuvres_manquantes(utilisateur, aujourd_hui=aujourdhui())["lignes"]:
        oeuvre = ligne["oeuvre"]
        manque = {
            **resume_oeuvre(oeuvre),
            "formations": [ensemble.nom for ensemble in ligne["ensembles"]],
            "setlists": [s.titre + (f" ({s.date:%d/%m/%Y})" if s.date else "") for s in ligne["setlists"]],
            "pupitres": [libelle_pupitre(p) for p in ligne["pupitres_concernes"]],
            "parties_existantes": [p.libelle_affiche for p in parties_courantes(oeuvre)],
        }
        for cle in ("formations", "setlists", "pupitres"):
            if not manque[cle]:
                del manque[cle]
        resultat.append(manque)
    return resultat


# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------


def page_texte(index):
    """« p. 3 » pour l'index 2 (les pages sont numérotées à partir de 0 dans les outils)."""
    return f"p. {index + 1}"


def pages_texte(debut, fin):
    return page_texte(debut) if debut == fin else f"p. {debut + 1} à {fin + 1}"


def libelle_segment(segment):
    """Le libellé qu'aura la partie (contrats/libelles.json), comme la page de vérification."""
    if segment.get("libelle"):
        return segment["libelle"]
    instrument = None
    if segment.get("instrument"):
        trouve = Instrument.objets_actifs.filter(nom=segment["instrument"]).first()
        instrument = {"nom": segment["instrument"], "cle_defaut": trouve.cle_defaut if trouve else ""}
    return libelles.libelle_auto(
        {
            "type": segment.get("type") or "partie",
            "transposition": segment.get("transposition") or "",
            "cle": segment.get("cle") or "",
            "pupitre": segment.get("pupitre") or "",
            "tonalite": segment.get("tonalite") or "",
        },
        instrument,
    )


def ce_que_ferait(imp, proposition=None):
    """
    Ce que la validation rangera, en clair : les œuvres créées ou complétées, les parties (libellé,
    pages, confiance), les copies écartées, les pages ignorées, les formations où l'œuvre entrera au
    répertoire et les nouvelles versions.
    """
    from importation import actualisation, indications, services

    proposition = actualisation.actualiser(imp, proposition if proposition is not None else imp.proposition or {})
    segments = proposition.get("segments") or []
    gardes = [s for s in segments if not s.get("ecarte")]
    utilisees = {s.get("oeuvre") for s in gardes}
    oeuvres = []
    for oeuvre in proposition.get("oeuvres") or []:
        if oeuvre.get("cle") not in utilisees:
            continue
        parties = [s for s in gardes if s.get("oeuvre") == oeuvre.get("cle")]
        ligne = {"cle": oeuvre.get("cle")}
        if oeuvre.get("existante"):
            existante = Oeuvre.objects.filter(uuid=oeuvre["existante"]).first()
            ligne["action"] = "complète l'œuvre existante"
            ligne["oeuvre"] = resume_oeuvre(existante) if existante else {"uuid": oeuvre["existante"]}
        else:
            ligne["action"] = "crée l'œuvre"
            ligne["oeuvre"] = {"titre": oeuvre.get("titre"), "compositeur": oeuvre.get("compositeur") or None}
            if oeuvre.get("arrangeur"):
                ligne["oeuvre"]["arrangeur"] = oeuvre["arrangeur"]
        ligne["parties"] = []
        for segment in parties:
            partie = {
                "libelle": libelle_segment(segment),
                "pages": pages_texte(segment["debut"], segment["fin"]),
                "confiance": segment.get("confiance"),
            }
            if services.faut_couper(imp.analyse, segment):
                partie["pages_doubles"] = "coupées en deux"
            if segment.get("remplace"):
                ancienne = Partie.objects.filter(uuid=segment["remplace"]).select_related("oeuvre", "instrument").first()
                partie["nouvelle_version_de"] = str(ancienne) if ancienne else segment["remplace"]
            ligne["parties"].append(partie)
        oeuvres.append(ligne)
    couvertes = set()
    for segment in segments:
        couvertes.update(range(segment["debut"], segment["fin"] + 1))
    ignorees = [index for index in range(imp.nb_pages or 0) if index not in couvertes]
    resume = {
        "import": {"uuid": str(imp.uuid), "nom": services.nom_affiche(imp), "pages": imp.nb_pages},
        "oeuvres": oeuvres,
        "parties": len(gardes),
        "confiance_min": min((float(s.get("confiance") or 0) for s in gardes), default=None),
        "sur": services.est_sur(imp),
    }
    indiquees = indications.pour_affichage(imp, proposition)
    if indiquees:
        resume["indications"] = indiquees
    ecartes = [s for s in segments if s.get("ecarte")]
    if ecartes:
        resume["parties_ecartees"] = [
            {"pages": pages_texte(s["debut"], s["fin"]), "libelle": libelle_segment(s), "copie_de": s.get("copie_de")}
            for s in ecartes
        ]
    if ignorees:
        resume["pages_ignorees"] = [page_texte(index) for index in ignorees]
    formations = []
    for valeur in proposition.get("ensembles") or []:
        from bibliotheque.models import Ensemble

        ensemble = Ensemble.objects.filter(uuid=valeur).first()
        formations.append(ensemble.nom if ensemble else valeur)
    if formations:
        resume["ajout_au_repertoire_de"] = formations
    return resume


def telechargements_en_cours():
    """Les fichiers de Google Drive demandés et pas encore reçus (connecteur/liens.py), ou None."""
    from .models import LienDrive

    en_attente = LienDrive.objects.filter(etat=LienDrive.Etat.ATTENTE).count()
    refuses = LienDrive.objects.filter(etat=LienDrive.Etat.REFUSE).count()
    if not (en_attente or refuses):
        return None
    return {"en_attente": en_attente, "refuses": refuses, "detail": "lister_liens"}


def resume_import(imp):
    """Un import en quelques champs, pour les listes."""
    from importation import services
    from importation.models import Import

    resume = {
        "uuid": str(imp.uuid),
        "nom": services.nom_affiche(imp),
        "etat": imp.etat,
        "etat_affiche": imp.get_etat_display(),
        "source": imp.get_source_display(),
        "recu_le": quand(imp.cree_le),
        "pages": imp.nb_pages,
    }
    if services.sous_dossier(imp):
        resume["sous_dossier"] = services.sous_dossier(imp)
    if imp.utilisateur_id:
        resume["par"] = nom_compte(imp.utilisateur)
    if imp.message:
        resume["message"] = imp.message
    if imp.doublon_de_id:
        resume["doublon"] = services.description_doublon({"fichier": imp.doublon_de, "import": None})
    if imp.etat in (Import.Etat.RECU, Import.Etat.ANALYSE):
        resume["avancement"] = services.progression(imp)
    if imp.etat == Import.Etat.A_VERIFIER and imp.proposition:
        gardes = [s for s in imp.proposition.get("segments") or [] if not s.get("ecarte")]
        titres = []
        utilisees = {s.get("oeuvre") for s in gardes}
        for oeuvre in imp.proposition.get("oeuvres") or []:
            if oeuvre.get("cle") in utilisees:
                titres.append(oeuvre.get("titre") or "(sans titre)")
        resume["oeuvres_proposees"] = titres
        resume["parties_proposees"] = len(gardes)
        resume["confiance_min"] = min((float(s.get("confiance") or 0) for s in gardes), default=None)
        resume["sur"] = services.est_sur(imp)
        if (imp.indications or {}).get("ecarts"):
            resume["page_et_indications_en_desaccord"] = True
    if imp.etat in (Import.Etat.A_VERIFIER, Import.Etat.ERREUR) and services.validation_en_cours(imp):
        resume["validation_en_cours"] = True
    if imp.etat == Import.Etat.VALIDE:
        resume["valide_le"] = quand(imp.valide_le)
        resume["oeuvres_creees"] = [
            resume_oeuvre(o) for o in Oeuvre.objects.filter(uuid__in=imp.oeuvres or []).order_by("titre_tri")
        ]
        resume["parties_creees"] = len(imp.parties or [])
    return resume
