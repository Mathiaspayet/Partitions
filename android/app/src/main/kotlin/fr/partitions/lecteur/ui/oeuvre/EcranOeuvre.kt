package fr.partitions.lecteur.ui.oeuvre

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.donnees.FicheOeuvre
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.PartieBouton
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.ui.bibliotheque.BoutonMaPartie
import fr.partitions.lecteur.ui.bibliotheque.CarreFormation
import fr.partitions.lecteur.ui.bibliotheque.FormationAccueil
import fr.partitions.lecteur.ui.bibliotheque.ImageTitre
import fr.partitions.lecteur.ui.bibliotheque.MiniatureTitre
import fr.partitions.lecteur.ui.bibliotheque.MonPupitre
import fr.partitions.lecteur.ui.bibliotheque.MorceauDeFormation
import fr.partitions.lecteur.ui.bibliotheque.SourceBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.aere
import fr.partitions.lecteur.ui.bibliotheque.basculerFavori
import fr.partitions.lecteur.ui.bibliotheque.changerArchive
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.bibliotheque.direAbsente
import fr.partitions.lecteur.ui.composants.BlocCarte
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Carte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.ENTRE_GROUPES
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.Feuille
import fr.partitions.lecteur.ui.composants.Interrupteur
import fr.partitions.lecteur.ui.composants.ListeInegale
import fr.partitions.lecteur.ui.composants.LocalMargeBasse
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.RangeeInterrupteur
import fr.partitions.lecteur.ui.composants.TitreGroupe
import fr.partitions.lecteur.ui.composants.hauteurTexte
import fr.partitions.lecteur.ui.composants.margeBasse
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteEditionSetlist
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.setlists.ChoixSetlist
import fr.partitions.lecteur.ui.setlists.ajouterASetlist
import fr.partitions.lecteur.ui.setlists.setlistsProposees
import fr.partitions.lecteur.ui.theme.AccentFormation
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import fr.partitions.lecteur.ui.theme.feuille
import fr.partitions.lecteur.ui.theme.titreGroupe
import fr.partitions.lecteur.ui.theme.titreRangee
import fr.partitions.lecteur.ui.theme.valeurRangee
import fr.partitions.noyau.modeles.DonneesOeuvre
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

/** Une valeur lue (pour distinguer « pas encore lu » de « lu : rien »). */
private class Lu<T>(val valeur: T)

/**
 * Les parties dans l'ordre de la fiche : ma partie d'abord, puis l'ordre du NAS, les anciennes
 * versions (remplacées) à la fin.
 */
fun partiesOrdonnees(fiche: FicheOeuvre): List<PartieResume> {
    val mienne = (fiche.resume.maPartie as? MaPartie.Partie)?.uuid
    return fiche.parties.sortedWith(compareBy({ it.uuid != mienne }, { it.remplacee }, { it.ordre }, { it.libelle }))
}

/** Un groupe de parties de la fiche ; `famille` null : toutes ensemble. */
data class GroupeParties(val famille: String?, val parties: List<PartieResume>, val autres: Boolean = false)

/**
 * Les parties en deux groupes, comme dans la liste de la formation : ma famille d'instruments (« Saxophones »), ma
 * partie en tête, puis les autres. Un seul groupe si je n'ai qu'une partie dans ma famille, ou rien à séparer.
 */
fun groupesDeParties(fiche: FicheOeuvre): List<GroupeParties> {
    val parties = partiesOrdonnees(fiche)
    val mienne = (fiche.resume.maPartie as? MaPartie.Partie)?.uuid
    val (famille, autres) = parties.partition { !it.remplacee && (it.uuid == mienne || it.uuid in fiche.partiesDeMaFamille) }
    if (famille.size < 2 || autres.isEmpty() || fiche.mesFamilles.isEmpty()) return listOf(GroupeParties(null, parties))
    return listOf(GroupeParties(fiche.mesFamilles.joinToString(", "), famille), GroupeParties(null, autres, autres = true))
}

/** Lance une écriture locale ; en cas d'échec, un message discret (jamais de fenêtre en scène). */
private fun ecrire(conteneur: Conteneur, portee: CoroutineScope, quoi: String, action: suspend () -> Unit) {
    portee.launch {
        try {
            action()
        } catch (e: Exception) {
            conteneur.gardien.signaler(Signalement("$quoi n'a pas pu être enregistré sur la tablette (${e.message ?: "erreur inconnue"}). Réessayez ; si cela recommence, relancez l'appli."))
        }
    }
}

/**
 * La fiche d'une œuvre (L8 bis) : ma partie d'abord (la lire, ou comprendre pourquoi il n'y en a
 * pas), toutes les parties disponibles, et les choix « toujours celle-ci », « je ne joue pas ce
 * morceau », favori. `route.ensemble` : la formation d'où l'on vient (ma partie de cette formation).
 */
@Composable
fun EcranOeuvre(route: RouteOeuvre, navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val source = remember(conteneur) { SourceBibliotheque(conteneur) }
    val lue by remember(route) { conteneur.bibliotheque.ficheOeuvre(route.oeuvre, route.ensemble).map { Lu(it) } }.collectAsState(initial = null)
    // null : la base n'a pas encore répondu. La fiche attend ses formations (« Au répertoire de »,
    // « Ces choix valent pour … ») et mes pupitres : sinon elle s'afficherait d'abord avec un message
    // faux (« toutes vos formations »), puis se corrigerait (second rafraîchissement sur liseuse, §12.9).
    val formationsLues by remember(source) { source.formations() }.collectAsState(initial = null)
    val pupitresLus by remember(source) { source.mesPupitres() }.collectAsState(initial = null)
    val formations = formationsLues
    val pupitres = pupitresLus
    val fiche = lue?.valeur
    EcranAvecBarre(
        titre = fiche?.resume?.titre ?: stringResource(R.string.oeuvre_titre),
        sousTitre = fiche?.let { f -> listOf(f.resume.compositeur, f.donnees.sousTitre).filter { it.isNotBlank() }.joinToString(" · ").ifBlank { null } },
        retour = navigateur::retour,
        modifier = Modifier.testTag("ecran:Œuvre"),
    ) {
        TirerPourSynchroniser(Modifier.fillMaxSize()) {
            when {
                lue == null || formations == null || pupitres == null -> Chargement()
                fiche == null -> EcranVide(
                    titre = stringResource(R.string.oeuvre_absente_titre),
                    message = stringResource(R.string.oeuvre_absente_message),
                    action = stringResource(R.string.oeuvre_retour),
                    surAction = navigateur::retour,
                )
                else -> AccentFormation(formations.firstOrNull { it.formation.uuid == route.ensemble }?.formation?.couleur) { ContenuFiche(fiche, route.ensemble, formations, pupitres, navigateur) }
            }
        }
    }
}

@Composable
private fun ContenuFiche(
    fiche: FicheOeuvre,
    ensemble: String?,
    formations: List<FormationAccueil>,
    pupitres: List<MonPupitre>,
    navigateur: Navigateur,
) {
    val groupes = remember(fiche) { groupesDeParties(fiche) }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val hauteurEnTete = maxHeight * 0.6f
        // Écran bas (téléphone couché) : deux colonnes aussi, sinon la fiche ne laisserait rien à la liste.
        if (!estEink && (maxWidth >= 840.dp || (ecranBas && !ecranEtroit))) {
            Row(Modifier.fillMaxSize()) {
                Column(Modifier.weight(0.42f).fillMaxHeight().then(defilementVertical()).padding(bottom = 16.dp).margeBasse()) {
                    EnTeteFiche(fiche, ensemble, formations, pupitres, navigateur)
                }
                LazyColumn(Modifier.weight(0.58f).fillMaxHeight().testTag("parties"), contentPadding = PaddingValues(bottom = 16.dp + LocalMargeBasse.current)) {
                    // Le premier titre est à la hauteur de la carte de gauche.
                    itemsIndexed(groupes) { i, g -> CarteParties(g, fiche, ensemble, navigateur, if (i == 0) Modifier.sansAir() else Modifier) }
                }
            }
        } else if (!estEink) {
            // La fiche et ses parties défilent ensemble.
            Column(Modifier.fillMaxSize().then(defilementVertical()).padding(bottom = 16.dp).margeBasse()) {
                EnTeteFiche(fiche, ensemble, formations, pupitres, navigateur)
                for (groupe in groupes) CarteParties(groupe, fiche, ensemble, navigateur)
            }
        } else {
            Column(Modifier.fillMaxSize()) {
                // Beaucoup de formations ou un texte très agrandi : le haut défile, la liste garde sa place.
                Column(Modifier.heightIn(max = hauteurEnTete).then(defilementVertical())) {
                    EnTeteFiche(fiche, ensemble, formations, pupitres, navigateur)
                }
                PagesParties(fiche, groupes, ensemble, navigateur, Modifier.weight(1f))
            }
        }
    }
}

/** « Arr. Daniel Dubois · marche · en Fa · 3 min 05 » : ce que l'on sait du morceau, d'un trait. */
@Composable
private fun infos(d: DonneesOeuvre): String = listOfNotNull(
    d.arrangeur.takeIf { it.isNotBlank() }?.let { stringResource(R.string.oeuvre_arrangement, it) },
    d.parolier.takeIf { it.isNotBlank() }?.let { stringResource(R.string.oeuvre_paroles, it) },
    d.genre.takeIf { it.isNotBlank() },
    d.tonalite.takeIf { it.isNotBlank() }?.let { stringResource(R.string.oeuvre_tonalite, it) },
    d.tempo.takeIf { it.isNotBlank() }?.let { stringResource(R.string.oeuvre_tempo, it) },
    d.dureeSecondes?.takeIf { it > 0 }?.let { stringResource(R.string.oeuvre_duree, it / 60, it % 60) },
    d.annee?.toString(),
    d.editeur.takeIf { it.isNotBlank() },
    d.reference.takeIf { it.isNotBlank() },
).joinToString(" · ")

/** Ce que l'on sait du morceau, ma partie et mes choix, puis les formations qui le jouent. */
@Composable
private fun EnTeteFiche(
    fiche: FicheOeuvre,
    ensemble: String?,
    formations: List<FormationAccueil>,
    pupitres: List<MonPupitre>,
    navigateur: Navigateur,
) {
    val connu = infos(fiche.donnees)
    if (connu.isNotEmpty()) {
        Text(aere(connu), style = valeurRangee, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(start = margeCartes + 4.dp, end = margeCartes + 4.dp, bottom = 10.dp))
    }
    CarteMaPartie(fiche, ensemble, formations.firstOrNull { it.formation.uuid == ensemble }?.formation?.nom, pupitres, navigateur)
    Repertoires(fiche, formations.filter { it.formation.uuid in fiche.resume.formations }.sortedBy { it.formation.uuid != ensemble })
}

/** Les formations qui l'ont au répertoire ; pour chacune, en cours ou archivé pour moi, et le bouton pour changer. */
@Composable
private fun Repertoires(fiche: FicheOeuvre, formations: List<FormationAccueil>) {
    if (formations.isEmpty()) return
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val o = fiche.resume
    TitreGroupe(stringResource(R.string.oeuvre_repertoire))
    BoxWithConstraints(Modifier.padding(horizontal = margeCartes)) {
        // Peu de place (téléphone couché, texte agrandi) : elle va au nom, jamais coupé au milieu d'un mot.
        val echelle = LocalDensity.current.fontScale
        val sigle = maxWidth >= 240.dp * echelle
        val enToutesLettres = maxWidth >= 320.dp * echelle
        Carte {
            for (f in formations) {
                val uuid = f.formation.uuid
                val archive = uuid in o.archiveeDans
                Rangee(
                    f.formation.nom, Modifier.testTag("repertoire:$uuid"), valeur = stringResource(if (archive) R.string.oeuvre_archive_pour_moi else R.string.oeuvre_en_cours),
                    debut = if (sigle) ({ CarreFormation(f.formation, SIGLE) }) else null, largeurDebut = SIGLE,
                    fin = if (enScene) null else {
                        { BoutonArchive(archive, o.titre, enToutesLettres, uuid) { changerArchive(conteneur, MorceauDeFormation(o.uuid, o.titre, uuid, f.formation.nom), !archive) } }
                    },
                )
            }
        }
    }
}

/** « Archiver » ou « Remettre » pour cette formation ; sans la place de l'écrire, son dessin (le même que dans la feuille d'un morceau). */
@Composable
private fun BoutonArchive(archive: Boolean, titre: String, enToutesLettres: Boolean, ensemble: String, surClic: () -> Unit) {
    val description = if (archive) stringResource(R.string.bibliotheque_remettre) else stringResource(R.string.bibliotheque_archiver_titre, titre)
    val modifier = Modifier.testTag((if (archive) "remettre:" else "archiver:") + ensemble)
    if (enToutesLettres) {
        BoutonTexte(stringResource(if (archive) R.string.oeuvre_remettre else R.string.bibliotheque_archiver), surClic, modifier.semantics { contentDescription = description })
    } else {
        IconButton(surClic, modifier) {
            Icon(painterResource(if (archive) R.drawable.bibliotheque_remettre else R.drawable.bibliotheque_archiver), contentDescription = description, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(24.dp))
        }
    }
}

private val SIGLE = 40.dp

/**
 * Ma partie : sa page et le bouton qui l'ouvre (le même que dans la feuille du morceau) ; sinon, ce qui manque. Puis mes deux
 * choix pour ce morceau, favori et ne pas le jouer, et l'ajouter à une setlist.
 */
@Composable
private fun CarteMaPartie(fiche: FicheOeuvre, ensemble: String?, nomFormation: String?, pupitres: List<MonPupitre>, navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val portee = rememberCoroutineScope()
    val actions = remember(conteneur) { ActionsOeuvre(conteneur) }
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val o = fiche.resume
    val tacet = o.maPartie == MaPartie.Tacet
    val ma = (o.maPartie as? MaPartie.Partie)?.uuid
    Carte(Modifier.padding(horizontal = margeCartes).testTag("ma-partie")) {
        if (ma != null) {
            BlocCarte {
                // La page est un plus : sur une liseuse et un téléphone couché, la place va aux parties.
                val partie = fiche.parties.firstOrNull { it.uuid == ma }
                if (o.disponible && !estEink && !ecranBas) {
                    Box(Modifier.padding(bottom = 12.dp).fillMaxWidth().height(150.dp).feuille()) { ImageTitre(partie?.sha256, 380.dp, Modifier.matchParentSize()) }
                }
                val libelle = partie?.libelle ?: stringResource(R.string.oeuvre_ma_partie)
                BoutonMaPartie(PartieBouton(ma, libelle, mienne = true, presente = o.disponible), Modifier.testTag("lire-ma-partie")) {
                    if (o.disponible) navigateur.aller(RouteLecture(partie = ma)) else direAbsente(conteneur, libelle)
                }
            }
        } else if (!tacet) {
            val mesPupitres = pupitres.filter { ensemble == null || it.ensemble == ensemble }.map { it.libelle }.distinct()
            Rangee(
                if (mesPupitres.isEmpty()) stringResource(R.string.oeuvre_aucune_partie) else stringResource(R.string.oeuvre_aucune_partie_pour, mesPupitres.joinToString(", ")),
                icone = R.drawable.ic_info, valeur = stringResource(R.string.oeuvre_choisir_explication).takeIf { fiche.parties.isNotEmpty() }, attention = true,
            )
        }
        Rangee(
            stringResource(R.string.bibliotheque_favori),
            Modifier.testTag("favori").toggleable(o.favori, role = Role.Switch) { basculerFavori(conteneur, portee, o.uuid, it) },
            // Dorée quand il l'est, comme partout ailleurs.
            debut = {
                Icon(
                    painterResource(if (o.favori) R.drawable.bibliotheque_etoile else R.drawable.bibliotheque_etoile_vide), contentDescription = null,
                    tint = if (o.favori) LocalNuancier.current.etoile else MaterialTheme.colorScheme.onSurface, modifier = Modifier.size(24.dp),
                )
            },
            fin = { Interrupteur(o.favori) },
        )
        if (!enScene) RangeeSetlist(o.uuid, o.titre) { navigateur.aller(RouteEditionSetlist(oeuvre = o.uuid, ensemble = ensemble)) }
        RangeeInterrupteur(
            stringResource(R.string.oeuvre_je_ne_joue_pas), tacet, Modifier.testTag("tacet"), icone = R.drawable.oeuvre_silence,
            valeur = if (nomFormation != null) stringResource(R.string.oeuvre_choix_formation, nomFormation) else stringResource(R.string.oeuvre_choix_partout),
        ) { pasJouer ->
            if (pasJouer) {
                ecrire(conteneur, portee, "Le choix « je ne joue pas ce morceau »") { actions.tacet(o.uuid, ensemble) }
            } else {
                ecrire(conteneur, portee, "Le choix « je joue ce morceau »") { actions.annulerTacet(o.uuid, ensemble) }
            }
        }
    }
}

/** « Ajouter à une setlist » : la même liste que dans la feuille du morceau. Jamais en scène. */
@Composable
private fun RangeeSetlist(oeuvre: String, titre: String, surNouvelle: () -> Unit) {
    val conteneur = LocalConteneur.current
    var ouverte by rememberSaveable { mutableStateOf(false) }
    Rangee(
        stringResource(R.string.setlists_ajouter_a), Modifier.testTag("ajouter-a-setlist"), icone = R.drawable.bibliotheque_setlist_plus,
        fin = {
            // Dans la boîte du bout : sur tablette, le menu s'accroche à elle.
            Box {
                Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = null, tint = LocalNuancier.current.discret, modifier = Modifier.size(20.dp))
                if (ouverte) {
                    val setlists = setlistsProposees(oeuvre)
                    Feuille({ ouverte = false }, Modifier.testTag("feuille-setlists")) {
                        ChoixSetlist(setlists, surRetour = null, surNouvelle = { ouverte = false; surNouvelle() }) { s ->
                            ouverte = false
                            ajouterASetlist(conteneur, s, oeuvre, titre)
                        }
                    }
                }
            }
        },
        surClic = { ouverte = true },
    )
}

/** « 13 parties », « Saxophones · 6 parties » ou « Autres instruments · 7 parties ». */
@Composable
private fun titreDe(groupe: GroupeParties): String {
    val nombre = pluralStringResource(R.plurals.oeuvre_parties, groupe.parties.size, groupe.parties.size)
    return when {
        groupe.famille != null -> "${groupe.famille} · $nombre"
        groupe.autres -> stringResource(R.string.oeuvre_autres_parties, nombre)
        else -> nombre
    }
}

/** Un groupe de parties, dans sa carte. */
@Composable
private fun CarteParties(groupe: GroupeParties, fiche: FicheOeuvre, ensemble: String?, navigateur: Navigateur, modifier: Modifier = Modifier) = Column(modifier) {
    if (groupe.parties.isEmpty()) {
        Carte(Modifier.padding(horizontal = margeCartes).padding(top = ENTRE_GROUPES)) {
            Rangee(stringResource(R.string.oeuvre_aucune_partie_titre), icone = R.drawable.ic_info, valeur = stringResource(R.string.oeuvre_aucune_partie_message))
        }
        return@Column
    }
    TitreGroupe(titreDe(groupe))
    Carte(Modifier.padding(horizontal = margeCartes)) {
        for (p in groupe.parties) key(p.uuid) { RangeePartie(p, fiche, ensemble, navigateur) }
    }
}

/** Sans l'air qui sépare un groupe du précédent : il n'y en a pas. */
private fun Modifier.sansAir(): Modifier = layout { contenu, place ->
    val p = contenu.measure(place)
    val air = ENTRE_GROUPES.roundToPx()
    layout(p.width, p.height - air) { p.placeRelative(0, -air) }
}

/** Une ligne des pages d'une liseuse : le titre d'un groupe, ou une partie. */
private sealed interface LigneFiche {
    data class Titre(val groupe: GroupeParties) : LigneFiche
    data class Partie(val partie: PartieResume) : LigneFiche
}

/** Les parties par pages, sur liseuse : ni carte ni cadre, un trait entre deux parties. */
@Composable
private fun PagesParties(fiche: FicheOeuvre, groupes: List<GroupeParties>, ensemble: String?, navigateur: Navigateur, modifier: Modifier) {
    if (groupes.all { it.parties.isEmpty() }) return EcranVide(stringResource(R.string.oeuvre_aucune_partie_titre), stringResource(R.string.oeuvre_aucune_partie_message), modifier)
    val lignes = remember(groupes) { groupes.flatMap { g -> listOf(LigneFiche.Titre(g)) + g.parties.map { LigneFiche.Partie(it) } } }
    val hauteurTitre = ENTRE_GROUPES + hauteurTexte(titreGroupe) + 8.dp
    ListeInegale(
        elements = lignes,
        titre = { it is LigneFiche.Titre },
        hauteur = { if (it is LigneFiche.Titre) hauteurTitre else hauteurPartie },
        modifier = modifier.testTag("parties"),
    ) {
        when (it) {
            is LigneFiche.Titre -> TitreGroupe(titreDe(it.groupe))
            is LigneFiche.Partie -> RangeePartie(it.partie, fiche, ensemble, navigateur, Modifier.padding(horizontal = max(margeCartes - 18.dp, 0.dp)).height(hauteurPartie))
        }
    }
}

/** La hauteur d'une partie sur liseuse, imposée à sa ligne : les pages sont remplies d'avance. */
private val hauteurPartie: Dp
    @Composable get() {
        val lignes = if (ecranEtroit) 2 else 1
        return max(68.dp, hauteurTexte(titreRangee) * lignes + hauteurTexte(valeurRangee) * lignes + 22.dp)
    }

/**
 * Une partie : le haut de sa page (un nuage si elle n'est pas sur l'appareil), son nom, et un rond, plein pour la mienne.
 * Toucher la ligne l'ouvre ; toucher le rond en fait ma partie pour ce morceau.
 */
@Composable
private fun RangeePartie(partie: PartieResume, fiche: FicheOeuvre, ensemble: String?, navigateur: Navigateur, modifier: Modifier = Modifier) {
    val conteneur = LocalConteneur.current
    val portee = rememberCoroutineScope()
    val actions = remember(conteneur) { ActionsOeuvre(conteneur) }
    val mienne = partie.uuid == (fiche.resume.maPartie as? MaPartie.Partie)?.uuid
    val valeur = listOfNotNull(
        stringResource(R.string.oeuvre_ma_partie).takeIf { mienne },
        stringResource(R.string.oeuvre_ancienne_version).takeIf { partie.remplacee },
        // Une page, le cas ordinaire, ne se dit pas.
        pluralStringResource(R.plurals.oeuvre_pages, partie.nbPages, partie.nbPages).takeIf { partie.presente && partie.nbPages > 1 },
        stringResource(R.string.oeuvre_pas_copiee).takeIf { !partie.presente },
    ).joinToString(" · ").ifEmpty { null }
    Rangee(
        partie.libelle,
        modifier.testTag("partie:${partie.uuid}"),
        valeur = valeur, actif = partie.presente,
        debut = { MiniatureTitre(partie.sha256, PAGE_PARTIE, absente = !partie.presente) }, largeurDebut = PAGE_PARTIE.width,
        fin = if (partie.remplacee) null else {
            {
                RondMaPartie(mienne, partie) {
                    ecrire(conteneur, portee, "Le choix de la partie") { actions.choisir(fiche.resume.uuid, ensemble, partie.uuid) }
                }
            }
        },
        surClic = { navigateur.aller(RouteLecture(partie = partie.uuid)) },
    )
}

private val PAGE_PARTIE = DpSize(60.dp, 46.dp)

/** « Toujours celle-ci » : plein, c'est la partie que l'appli m'ouvre pour ce morceau. */
@Composable
private fun RondMaPartie(mienne: Boolean, partie: PartieResume, surChoisir: () -> Unit) {
    val rond = LocalFormes.current.puce
    val encre = if (mienne) MaterialTheme.colorScheme.primary else LocalNuancier.current.bordFort
    val description = stringResource(if (mienne) R.string.oeuvre_ma_partie else R.string.oeuvre_toujours_celle_ci)
    Box(
        Modifier.size(LocalMinimumInteractiveComponentSize.current)
            .then(if (mienne) Modifier else Modifier.clip(rond).selectable(false, role = Role.RadioButton, onClick = surChoisir).testTag("choisir:${partie.uuid}"))
            .semantics { contentDescription = description },
        contentAlignment = Alignment.Center,
    ) {
        Box(Modifier.size(22.dp).border(2.dp, encre, rond), contentAlignment = Alignment.Center) {
            if (mienne) Box(Modifier.size(11.dp).background(encre, rond))
        }
    }
}
