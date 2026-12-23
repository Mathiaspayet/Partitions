package fr.partitions.lecteur.ui.oeuvre

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.donnees.FicheOeuvre
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.ui.bibliotheque.BoutonArchiver
import fr.partitions.lecteur.ui.bibliotheque.BoutonFavori
import fr.partitions.lecteur.ui.bibliotheque.BoutonRemettreEnCours
import fr.partitions.lecteur.ui.bibliotheque.EnTeteSection
import fr.partitions.lecteur.ui.bibliotheque.Etiquette
import fr.partitions.lecteur.ui.bibliotheque.FormationAccueil
import fr.partitions.lecteur.ui.bibliotheque.Miniature
import fr.partitions.lecteur.ui.bibliotheque.MonPupitre
import fr.partitions.lecteur.ui.bibliotheque.MorceauDeFormation
import fr.partitions.lecteur.ui.bibliotheque.OPACITE_ABSENTE
import fr.partitions.lecteur.ui.bibliotheque.SourceBibliotheque
import fr.partitions.lecteur.ui.bibliotheque.basculerFavori
import fr.partitions.lecteur.ui.bibliotheque.changerArchive
import fr.partitions.lecteur.ui.bibliotheque.defilementVertical
import fr.partitions.lecteur.ui.bibliotheque.hauteurLigne
import fr.partitions.lecteur.ui.composants.BoutonPrincipal
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.EcranAvecBarre
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.ListeInegale
import fr.partitions.lecteur.ui.composants.hauteurTexte
import fr.partitions.lecteur.ui.etat.TirerPourSynchroniser
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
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
                else -> ContenuFiche(fiche, route.ensemble, formations, pupitres, navigateur)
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
        val large = maxWidth >= 840.dp || (ecranBas && !ecranEtroit)
        if (large) {
            Row(Modifier.fillMaxSize()) {
                Column(Modifier.weight(0.42f).fillMaxHeight().then(defilementVertical()).padding(bottom = 16.dp)) {
                    EnTeteFiche(fiche, ensemble, formations, pupitres, navigateur)
                }
                VerticalDivider(color = LocalNuancier.current.ligne, thickness = LocalNuancier.current.bordure)
                Column(Modifier.weight(0.58f).fillMaxHeight()) {
                    ListeParties(fiche, groupes, ensemble, navigateur, Modifier.weight(1f))
                }
            }
        } else if (ecranEtroit && !estEink) {
            // Téléphone tenu droit : la fiche et ses parties défilent ensemble.
            Column(Modifier.fillMaxSize().then(defilementVertical()).padding(bottom = 16.dp)) {
                EnTeteFiche(fiche, ensemble, formations, pupitres, navigateur)
                ListeParties(fiche, groupes, ensemble, navigateur, entiere = true)
            }
        } else {
            Column(Modifier.fillMaxSize()) {
                // Beaucoup de formations ou un texte très agrandi : le haut défile, la liste garde sa place.
                Column(Modifier.heightIn(max = hauteurEnTete).then(defilementVertical())) {
                    EnTeteFiche(fiche, ensemble, formations, pupitres, navigateur)
                }
                ListeParties(fiche, groupes, ensemble, navigateur, Modifier.weight(1f))
            }
        }
    }
}

/** Les informations de l'œuvre, le favori et la carte « Ma partie ». */
@Composable
private fun EnTeteFiche(
    fiche: FicheOeuvre,
    ensemble: String?,
    formations: List<FormationAccueil>,
    pupitres: List<MonPupitre>,
    navigateur: Navigateur,
) {
    val conteneur = LocalConteneur.current
    val portee = rememberCoroutineScope()
    val actions = remember(conteneur) { ActionsOeuvre(conteneur) }
    val o = fiche.resume
    val d = fiche.donnees
    val noms = formations.associate { it.formation.uuid to it.formation.nom }
    val infos = listOfNotNull(
        d.arrangeur.takeIf { it.isNotBlank() }?.let { stringResource(R.string.oeuvre_arrangement, it) },
        d.parolier.takeIf { it.isNotBlank() }?.let { stringResource(R.string.oeuvre_paroles, it) },
        listOfNotNull(
            d.genre.takeIf { it.isNotBlank() },
            d.tonalite.takeIf { it.isNotBlank() }?.let { stringResource(R.string.oeuvre_tonalite, it) },
            d.tempo.takeIf { it.isNotBlank() }?.let { stringResource(R.string.oeuvre_tempo, it) },
            d.dureeSecondes?.takeIf { it > 0 }?.let { stringResource(R.string.oeuvre_duree, it / 60, it % 60) },
            d.annee?.toString(),
        ).takeIf { it.isNotEmpty() }?.joinToString(" · "),
        listOfNotNull(d.editeur.takeIf { it.isNotBlank() }, d.reference.takeIf { it.isNotBlank() }).takeIf { it.isNotEmpty() }?.joinToString(" · "),
    )
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        for (ligne in infos) {
            Text(ligne, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.testTag("favori")) {
            BoutonFavori(o.favori, { basculerFavori(conteneur, portee, o.uuid, !o.favori) })
            Text(
                stringResource(if (o.favori) R.string.oeuvre_dans_favoris else R.string.oeuvre_pas_favori),
                style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.clickable { basculerFavori(conteneur, portee, o.uuid, !o.favori) },
            )
        }
    }
    CarteMaPartie(fiche, ensemble, noms[ensemble], pupitres, navigateur) { action ->
        when (action) {
            ActionCarte.TACET -> ecrire(conteneur, portee, "Le choix « je ne joue pas ce morceau »") { actions.tacet(o.uuid, ensemble) }
            ActionCarte.JE_JOUE -> ecrire(conteneur, portee, "Le choix « je joue ce morceau »") { actions.annulerTacet(o.uuid, ensemble) }
        }
    }
    Repertoires(fiche, formations.filter { it.formation.uuid in o.formations }.sortedBy { it.formation.uuid != ensemble })
}

/** Les formations qui l'ont au répertoire ; pour chacune, en cours ou archivé pour moi, et le bouton pour changer. */
@Composable
private fun Repertoires(fiche: FicheOeuvre, formations: List<FormationAccueil>) {
    if (formations.isEmpty()) return
    val conteneur = LocalConteneur.current
    val enScene by conteneur.etatScene.modeScene.collectAsState()
    val o = fiche.resume
    Column(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 12.dp)) {
        Text(
            stringResource(R.string.oeuvre_repertoire).uppercase(),
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        for (f in formations) {
            val uuid = f.formation.uuid
            val archive = uuid in o.archiveeDans
            Row(
                Modifier.fillMaxWidth().heightIn(min = 52.dp).testTag("repertoire:$uuid"),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Column(Modifier.weight(1f)) {
                    Text(f.formation.nom, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text(
                        stringResource(if (archive) R.string.oeuvre_archive_pour_moi else R.string.oeuvre_en_cours),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                if (!enScene) {
                    val changer = { changerArchive(conteneur, MorceauDeFormation(o.uuid, o.titre, uuid, f.formation.nom), !archive) }
                    if (archive) {
                        BoutonRemettreEnCours(changer, Modifier.testTag("remettre:$uuid"))
                    } else {
                        BoutonArchiver(o.titre, changer, Modifier.testTag("archiver:$uuid"))
                    }
                }
            }
        }
    }
}

private enum class ActionCarte { TACET, JE_JOUE }

/**
 * La carte « Ma partie » : la lire si elle est sur la tablette ; sinon dire pourquoi (pas encore
 * copiée, tacet, aucune partie pour mon pupitre) et ce que la personne peut faire.
 */
@Composable
private fun CarteMaPartie(
    fiche: FicheOeuvre,
    ensemble: String?,
    nomFormation: String?,
    pupitres: List<MonPupitre>,
    navigateur: Navigateur,
    surAction: (ActionCarte) -> Unit,
) {
    val n = LocalNuancier.current
    val o = fiche.resume
    val ma = o.maPartie
    val partie = (ma as? MaPartie.Partie)?.let { m -> fiche.parties.firstOrNull { it.uuid == m.uuid } }
    val mesPupitres = pupitres.filter { ensemble == null || it.ensemble == ensemble }.map { it.libelle }.distinct()
    Surface(
        shape = MaterialTheme.shapes.medium,
        color = if (estEink) MaterialTheme.colorScheme.surface else n.accentFond,
        border = BorderStroke(n.bordure, if (estEink) MaterialTheme.colorScheme.onSurface else n.accentFond),
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp).testTag("ma-partie"),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.oeuvre_ma_partie).uppercase(), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            when {
                ma is MaPartie.Partie -> {
                    Text(partie?.libelle ?: stringResource(R.string.oeuvre_ma_partie), style = MaterialTheme.typography.titleLarge)
                    if (o.disponible) {
                        BoutonPrincipal(stringResource(R.string.oeuvre_lire_ma_partie), { navigateur.aller(RouteLecture(partie = ma.uuid)) })
                    } else {
                        Text(stringResource(R.string.oeuvre_pas_encore_copiee), style = MaterialTheme.typography.bodyMedium)
                    }
                    BoutonTexte(stringResource(R.string.oeuvre_je_ne_joue_pas), { surAction(ActionCarte.TACET) })
                }
                ma == MaPartie.Tacet -> {
                    Text(stringResource(R.string.oeuvre_tacet_titre), style = MaterialTheme.typography.titleLarge)
                    Text(stringResource(R.string.oeuvre_tacet_message), style = MaterialTheme.typography.bodyMedium)
                    BoutonSecondaire(stringResource(R.string.oeuvre_je_joue), { surAction(ActionCarte.JE_JOUE) })
                }
                else -> {
                    Text(
                        if (mesPupitres.isEmpty()) {
                            stringResource(R.string.oeuvre_aucune_partie)
                        } else {
                            stringResource(R.string.oeuvre_aucune_partie_pour, mesPupitres.joinToString(", "))
                        },
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(stringResource(R.string.oeuvre_choisir_explication), style = MaterialTheme.typography.bodyMedium)
                    BoutonTexte(stringResource(R.string.oeuvre_je_ne_joue_pas), { surAction(ActionCarte.TACET) })
                }
            }
            Text(
                if (nomFormation != null) stringResource(R.string.oeuvre_choix_formation, nomFormation) else stringResource(R.string.oeuvre_choix_partout),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

/** Une ligne de la liste des parties : le titre d'un groupe, ou une partie. */
private sealed interface LigneFiche {
    data class Titre(val groupe: GroupeParties) : LigneFiche
    data class Partie(val partie: PartieResume) : LigneFiche
}

/** « 13 parties », « Saxophones · 6 parties » ou « Autres instruments · 7 parties ». */
@Composable
private fun TitreGroupe(groupe: GroupeParties) {
    val nombre = pluralStringResource(R.plurals.oeuvre_parties, groupe.parties.size, groupe.parties.size)
    EnTeteSection(
        when {
            groupe.famille != null -> "${groupe.famille} · $nombre"
            groupe.autres -> stringResource(R.string.oeuvre_autres_parties, nombre)
            else -> nombre
        },
    )
}

/** La liste des parties de l'œuvre (par pages en e-ink). `entiere` : toutes les lignes, dans une fiche qui défile. */
@Composable
private fun ListeParties(
    fiche: FicheOeuvre,
    groupes: List<GroupeParties>,
    ensemble: String?,
    navigateur: Navigateur,
    modifier: Modifier = Modifier,
    entiere: Boolean = false,
) {
    val conteneur = LocalConteneur.current
    val portee = rememberCoroutineScope()
    val actions = remember(conteneur) { ActionsOeuvre(conteneur) }
    val mienne = (fiche.resume.maPartie as? MaPartie.Partie)?.uuid
    val vide = groupes.all { it.parties.isEmpty() }
    val ligne: @Composable (PartieResume) -> Unit = { p ->
        LignePartie(
            partie = p,
            mienne = p.uuid == mienne,
            surLire = { navigateur.aller(RouteLecture(partie = p.uuid)) },
            surChoisir = { ecrire(conteneur, portee, "Le choix de la partie") { actions.choisir(fiche.resume.uuid, ensemble, p.uuid) } },
        )
    }
    Column(modifier.fillMaxWidth()) {
        when {
            vide && entiere -> Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(stringResource(R.string.oeuvre_aucune_partie_titre), style = MaterialTheme.typography.titleMedium)
                Text(stringResource(R.string.oeuvre_aucune_partie_message), style = MaterialTheme.typography.bodyMedium)
            }
            vide -> EcranVide(stringResource(R.string.oeuvre_aucune_partie_titre), stringResource(R.string.oeuvre_aucune_partie_message))
            entiere -> for (groupe in groupes) {
                TitreGroupe(groupe)
                for (p in groupe.parties) {
                    key(p.uuid) {
                        ligne(p)
                        HorizontalDivider(color = LocalNuancier.current.ligne)
                    }
                }
            }
            else -> {
                val lignes = remember(groupes) { groupes.flatMap { g -> listOf(LigneFiche.Titre(g)) + g.parties.map { LigneFiche.Partie(it) } } }
                ListeInegale(
                    elements = lignes,
                    cle = {
                        when (it) {
                            is LigneFiche.Titre -> "titre:${it.groupe.autres}"
                            is LigneFiche.Partie -> it.partie.uuid
                        }
                    },
                    titre = { it is LigneFiche.Titre },
                    hauteur = {
                        when (it) {
                            is LigneFiche.Titre -> 58.dp
                            is LigneFiche.Partie -> hauteurPartie(it.partie)
                        }
                    },
                    modifier = Modifier.weight(1f).testTag("parties"),
                ) {
                    when (it) {
                        is LigneFiche.Titre -> TitreGroupe(it.groupe)
                        is LigneFiche.Partie -> ligne(it.partie)
                    }
                }
            }
        }
    }
}

/** La place manque en largeur ou en hauteur : les textes et le bouton d'une partie passent sur plusieurs lignes. */
private val petitEcran: Boolean
    @Composable get() = ecranEtroit || ecranBas

/** La hauteur d'une partie sur liseuse, imposée à sa ligne : les pages sont remplies d'avance. */
@Composable
private fun hauteurPartie(partie: PartieResume): Dp {
    val lignes = if (petitEcran) 2 else 1
    // « 3 pages » tient toujours sur une ligne ; « 3 pages · pas sur la tablette », non.
    val lignesDetail = if (partie.presente && !partie.remplacee) 1 else lignes
    val typo = MaterialTheme.typography
    val textes = hauteurTexte(typo.titleMedium) * lignes + hauteurTexte(typo.bodyMedium) * lignesDetail
    val bouton = hauteurTexte(typo.labelLarge) * lignes + 24.dp
    return max(hauteurLigne, max(textes, bouton) + 12.dp)
}

/** Une partie : miniature, libellé, pages ; grisée si pas sur la tablette ; « Toujours celle-ci ». */
@Composable
private fun LignePartie(partie: PartieResume, mienne: Boolean, surLire: () -> Unit, surChoisir: () -> Unit) {
    val absente = !partie.presente
    val petit = petitEcran
    val detail = listOfNotNull(
        pluralStringResource(R.plurals.oeuvre_pages, partie.nbPages, partie.nbPages).takeIf { partie.nbPages > 0 },
        stringResource(R.string.oeuvre_pas_sur_tablette).takeIf { absente },
        stringResource(R.string.oeuvre_ancienne_version).takeIf { partie.remplacee },
    ).joinToString(" · ")
    Row(
        Modifier
            .fillMaxWidth()
            .heightIn(min = if (estEink) hauteurPartie(partie) else hauteurLigne)
            .clickable(enabled = !absente, onClick = surLire)
            .padding(start = 16.dp, end = 8.dp, top = 6.dp, bottom = 6.dp)
            .testTag("partie:${partie.uuid}"),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Miniature(partie.sha256, Modifier.alpha(if (absente) OPACITE_ABSENTE else 1f))
        Column(Modifier.weight(1f).alpha(if (absente) OPACITE_ABSENTE else 1f)) {
            // Sur un téléphone, le numéro du pupitre (« Trompette en Si♭ 2 ») ne doit pas disparaître.
            Text(partie.libelle, style = MaterialTheme.typography.titleMedium, maxLines = if (!petit) 1 else if (estEink) 2 else 3, overflow = TextOverflow.Ellipsis)
            if (detail.isNotBlank()) {
                Text(detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = if (petit) 2 else 1, overflow = TextOverflow.Ellipsis)
            }
        }
        if (petit && !mienne && !partie.remplacee) {
            // La place manque pour « Toujours celle-ci » sur une ligne : le bouton se replie sur deux,
            // et le nom de la partie (« Trompette en Si♭ 2 ») reste lisible.
            // `Min` : la largeur de son mot le plus long, quelle que soit la taille de texte d'Android.
            BoutonTexte(stringResource(R.string.oeuvre_toujours_celle_ci), surChoisir, Modifier.width(IntrinsicSize.Min).testTag("choisir:${partie.uuid}"))
        } else if (mienne) {
            Etiquette(stringResource(R.string.oeuvre_ma_partie), ok = true, modifier = Modifier.padding(end = 8.dp))
        } else if (!partie.remplacee) {
            BoutonTexte(stringResource(R.string.oeuvre_toujours_celle_ci), surChoisir, Modifier.testTag("choisir:${partie.uuid}"))
        }
    }
}
