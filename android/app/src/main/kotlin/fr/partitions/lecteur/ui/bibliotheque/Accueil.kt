package fr.partitions.lecteur.ui.bibliotheque

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.layout.SubcomposeLayout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.R
import fr.partitions.lecteur.donnees.Formation
import fr.partitions.lecteur.donnees.MaPartie
import fr.partitions.lecteur.donnees.MorceauFormation
import fr.partitions.lecteur.donnees.PartieBouton
import fr.partitions.lecteur.donnees.PartieResume
import fr.partitions.lecteur.donnees.SetlistResume
import fr.partitions.lecteur.ui.composants.BoutonSecondaire
import fr.partitions.lecteur.ui.composants.BoutonTexte
import fr.partitions.lecteur.ui.composants.Carte
import fr.partitions.lecteur.ui.composants.ChampRecherche
import fr.partitions.lecteur.ui.composants.Chargement
import fr.partitions.lecteur.ui.composants.ENTRE_GROUPES
import fr.partitions.lecteur.ui.composants.EcranVide
import fr.partitions.lecteur.ui.composants.Rangee
import fr.partitions.lecteur.ui.composants.decouperEnPages
import fr.partitions.lecteur.ui.composants.hauteurTexte
import fr.partitions.lecteur.ui.composants.margeBasse
import fr.partitions.lecteur.ui.composants.margeCartes
import fr.partitions.lecteur.ui.navigation.Navigateur
import fr.partitions.lecteur.ui.navigation.RouteLecture
import fr.partitions.lecteur.ui.navigation.RouteOeuvre
import fr.partitions.lecteur.ui.navigation.RouteSetlist
import fr.partitions.lecteur.ui.setlists.ElementEtat
import fr.partitions.lecteur.ui.setlists.EtatSetlistHorsLigne
import fr.partitions.lecteur.ui.setlists.Marque
import fr.partitions.lecteur.ui.setlists.texteEtat
import fr.partitions.lecteur.ui.setlists.texteMarque
import fr.partitions.lecteur.ui.theme.AccentFormation
import fr.partitions.lecteur.ui.theme.Graisses
import fr.partitions.lecteur.ui.theme.LocalFormes
import fr.partitions.lecteur.ui.theme.LocalNuancier
import fr.partitions.lecteur.ui.theme.chiffres
import fr.partitions.lecteur.ui.theme.ecranBas
import fr.partitions.lecteur.ui.theme.ecranEtroit
import fr.partitions.lecteur.ui.theme.estEink
import java.time.LocalDate

/** Un titre posé sur la table commence un peu après le bord des cartes, à l'aplomb de leur arrondi. */
private val RETRAIT_DATE = 4.dp
private val RETRAIT_TITRE = 2.dp

private val INTERIEUR_CARTE = 18.dp
private val ECART_PAGES = 12.dp

/**
 * Le haut de l'accueil : la date, et de quoi chercher dans toute la bibliothèque. Sur un téléphone, une loupe ; `cherche` :
 * elle a été touchée, le champ prend la place de la date. Même hauteur dans les deux cas : rien ne bouge dessous.
 */
@Composable
internal fun HautAccueil(date: LocalDate, cherche: Boolean, recherche: String, surRecherche: (String) -> Unit, surCherche: (Boolean) -> Unit, modifier: Modifier = Modifier) {
    val marge = margeCartes
    val champ: @Composable (Modifier) -> Unit = { m -> ChampRecherche(recherche, surRecherche, m, indication = stringResource(R.string.accueil_recherche)) }
    Row(modifier.fillMaxWidth().heightIn(min = 64.dp), verticalAlignment = Alignment.CenterVertically) {
        if (ecranEtroit && cherche) {
            val focus = remember { FocusRequester() }
            IconButton({ surCherche(false) }, Modifier.padding(start = 4.dp)) {
                Icon(painterResource(R.drawable.ic_retour), contentDescription = stringResource(R.string.accueil_fermer_recherche))
            }
            champ(Modifier.weight(1f).padding(start = 4.dp, end = marge).focusRequester(focus))
            LaunchedEffect(focus) { focus.requestFocus() }
            return@Row
        }
        Text(
            Formats.dateDuJour(date), style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.weight(1f).padding(start = marge + RETRAIT_DATE, end = 12.dp).semantics { heading() },
        )
        if (ecranEtroit) {
            IconButton({ surCherche(true) }, Modifier.padding(end = marge - 12.dp).testTag("chercher")) {
                Icon(painterResource(R.drawable.ic_recherche), contentDescription = stringResource(R.string.accueil_recherche))
            }
        } else {
            champ(Modifier.width(320.dp).padding(top = 8.dp, bottom = 8.dp, end = marge))
        }
    }
}

/**
 * L'accueil : la prochaine setlist à la une, les morceaux ouverts récemment, mes formations (dans la colonne, sur un grand
 * écran), les setlists suivantes, et ce qui est reçu mais pas rangé. Rien à montrer dans une partie : elle n'y est pas.
 */
@Composable
internal fun Accueil(lu: Lu, setlists: SetlistsAccueil, navigateur: Navigateur, surRubrique: (String) -> Unit) {
    // Sur une liseuse, chaque changement de l'écran est un rafraîchissement : l'accueil attend l'état hors ligne des
    // setlists montrées et s'affiche une seule fois, complet.
    if (estEink && !setlists.etatsLus) {
        Chargement()
        return
    }
    if (lu.oeuvres.isEmpty() && lu.setlists.isEmpty() && lu.recues.isEmpty()) {
        EcranVide(stringResource(R.string.bibliotheque_vide_titre), stringResource(R.string.bibliotheque_vide_message))
        return
    }
    val une = setlists.une
    val recents = remember(lu) { morceauxRecents(lu) }
    val formations = if (navigationEnColonne) emptyList() else lu.formations.filter { it.mienne }.ifEmpty { lu.formations }
    if (une == null && recents.isEmpty() && formations.isEmpty() && setlists.suivantes.isEmpty() && lu.recues.isEmpty()) {
        EcranVide(stringResource(R.string.accueil_rien_titre), stringResource(R.string.accueil_rien_message))
        return
    }
    val marge = margeCartes
    val formation = lu.formations.associate { it.formation.uuid to it.formation }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val largeur = maxWidth
        val cartes = Modifier.padding(horizontal = marge)
        // Le premier titre est déjà loin de la date ; et une vignette a l'écart d'un rang sous elle.
        val apresVignettes = recents.isNotEmpty() || une == null
        val sections = buildList<Pair<String, @Composable () -> Unit>> {
            if (une != null) add("une" to { ALaUne(une, setlists.etats[une.uuid], setlists.aujourdHui, formation[une.ensemble], lu.parties, navigateur, largeur - marge * 2, cartes) })
            if (recents.isNotEmpty()) add("reprendre" to {
                TitreAccueil(stringResource(R.string.accueil_reprendre), marge, serre = une == null)
                Reprendre(recents, largeur, marge, navigateur)
            })
            if (formations.isNotEmpty()) add("formations" to {
                TitreAccueil(stringResource(if (formations.first().mienne) R.string.bibliotheque_mes_formations else R.string.accueil_onglet_formations), marge, serre = apresVignettes)
                CartesFormations(formations, largeur - marge * 2, cartes) { surRubrique(Rubriques.formation(it)) }
            })
            if (setlists.suivantes.isNotEmpty()) add("setlists" to {
                TitreAccueil(stringResource(R.string.bibliotheque_setlists_a_venir), marge, stringResource(R.string.accueil_toutes), serre = apresVignettes && formations.isEmpty()) { surRubrique(Rubriques.SETLISTS) }
                Carte(cartes) {
                    for (s in setlists.suivantes) RangeeSetlist(s, setlists.etats[s.uuid], setlists.aujourdHui, formation[s.ensemble]) { navigateur.aller(RouteSetlist(s.uuid)) }
                }
            })
            // Une seule rangée, qui dit tout : pas de titre au-dessus.
            if (lu.recues.isNotEmpty()) add("recues" to {
                Carte(cartes.padding(top = ENTRE_GROUPES)) {
                    Rangee(
                        stringResource(R.string.accueil_plus_recues), Modifier.testTag("rappel-recues"), icone = R.drawable.accueil_recues,
                        valeur = pluralStringResource(R.plurals.accueil_recues_a_ranger, lu.recues.size, lu.recues.size),
                    ) { surRubrique(Rubriques.RECUES) }
                }
            })
        }
        // Au téléphone la date a déjà de l'air sous elle ; le champ de recherche, lui, toucherait la carte.
        val haut = Modifier.padding(top = if (ecranEtroit) 0.dp else 8.dp).testTag("accueil")
        // Une liseuse trop basse pour une section entière défile quand même, sans élan.
        if (estEink && !ecranBas) {
            PagesAccueil(sections, haut)
        } else {
            Column(Modifier.fillMaxSize().then(defilementVertical()).margeBasse().padding(bottom = 24.dp).then(haut)) {
                for ((cle, section) in sections) key(cle) { section() }
            }
        }
    }
}

/**
 * L'accueil d'une liseuse : il ne défile pas, il se tourne, et aucune section n'est coupée. Mesurées et rangées dans la même image :
 * un seul rafraîchissement (§12.9). Tout tient en une page le plus souvent : alors, pas de boutons.
 */
@Composable
private fun PagesAccueil(sections: List<Pair<String, @Composable () -> Unit>>, modifier: Modifier) {
    var page by rememberSaveable { mutableIntStateOf(0) }
    val reserve = hauteurBoutonsPage
    SubcomposeLayout(modifier.fillMaxSize()) { place ->
        val libre = place.copy(minWidth = place.maxWidth, minHeight = 0, maxHeight = Constraints.Infinity)
        val mesurees = sections.map { (cle, section) -> subcompose(cle) { Column { section() } }.first().measure(libre) }
        val hauteurs = mesurees.map { it.height.toFloat() }
        val pages = decouperEnPages(hauteurs, place.maxHeight.toFloat()).takeIf { it.size <= 1 } ?: decouperEnPages(hauteurs, place.maxHeight - reserve.toPx())
        val ici = page.coerceIn(0, pages.lastIndex)
        val boutons = if (pages.size > 1) subcompose("boutons") { BoutonsPages(ici, pages.size) { page = it } }.first().measure(libre) else null
        layout(place.maxWidth, place.maxHeight) {
            var y = 0
            for (i in pages[ici]) {
                mesurees[i].placeRelative(0, y)
                y += mesurees[i].height
            }
            boutons?.placeRelative(0, place.maxHeight - boutons.height)
        }
    }
}

@Composable
private fun BoutonsPages(ici: Int, nombre: Int, surPage: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = margeCartes, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        BoutonSecondaire(stringResource(R.string.bibliotheque_page_precedente), { surPage(ici - 1) }, actif = ici > 0)
        Text(stringResource(R.string.bibliotheque_page_sur, ici + 1, nombre), style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center, modifier = Modifier.weight(1f))
        BoutonSecondaire(stringResource(R.string.bibliotheque_page_suivante), { surPage(ici + 1) }, actif = ici < nombre - 1)
    }
}

/** Le titre d'une partie de l'accueil, et ce qui mène au reste. */
@Composable
private fun TitreAccueil(titre: String, marge: Dp, action: String? = null, serre: Boolean = false, surAction: () -> Unit = {}) {
    // Avec ou sans bouton, le titre est à la même distance de ce qui l'entoure.
    Row(
        Modifier.fillMaxWidth().padding(start = marge + RETRAIT_TITRE, end = (marge - 20.dp).coerceAtLeast(0.dp), top = if (serre) 0.dp else 11.dp).heightIn(min = 48.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(titre, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f).semantics { heading() })
        if (action != null) BoutonTexte(action, surAction, Modifier.testTag("toutes-setlists"))
    }
}

// --- À la une ---------------------------------------------------------------------------------------------------------

/**
 * La prochaine setlist : quand, où, les pages de ses morceaux dans l'ordre, « Jouer la setlist » et ce qui manque. Toucher la
 * carte ouvre la setlist. Elle prend la couleur de sa formation. Sur un écran large, ou trop bas pour les empiler, les
 * pages sont à droite du texte. `largeur` : celle de la carte.
 */
@Composable
private fun ALaUne(
    setlist: SetlistResume, etat: EtatSetlistHorsLigne?, aujourdHui: LocalDate, formation: Formation?, parties: Map<String, PartieResume>, navigateur: Navigateur, largeur: Dp, modifier: Modifier,
) = AccentFormation(formation?.couleur) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    val forme = LocalFormes.current.carte
    val morceaux = etat?.elements?.filter { it.numero != null }
    // L'état se calcule un instant après le reste : la place des pages est gardée, « Jouer la setlist » ne bouge pas.
    val avecPages = morceaux?.isNotEmpty() ?: (setlist.nbMorceaux > 0)
    val aCote = avecPages && !estEink && (largeur >= 840.dp || ecranBas)
    // Une liseuse ne fait pas défiler de côté : elle montre ce qui tient, et dit combien il y en a en tout.
    val visibles = if (estEink) ((largeur - INTERIEUR_CARTE * 2 + ECART_PAGES) / (PETITE_PAGE.width + ECART_PAGES)).toInt().coerceAtLeast(1) else Int.MAX_VALUE

    val texte: @Composable (Modifier) -> Unit = { m ->
        Column(m) {
            setlist.date?.let {
                Text(Formats.quand(it, setlist.heure, aujourdHui), style = MaterialTheme.typography.bodyMedium, fontWeight = Graisses.FORT, color = schema.primary)
            }
            Text(
                setlist.titre.ifBlank { stringResource(R.string.setlists_sans_titre) }, style = MaterialTheme.typography.headlineLarge,
                maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 2.dp, bottom = 3.dp),
            )
            val ou = listOfNotNull(formation?.nom, setlist.lieu.trim().ifEmpty { null }, morceaux?.size?.takeIf { it > visibles }?.let { nombreMorceaux(it) }).joinToString(" · ")
            if (ou.isNotEmpty()) Text(ou, style = MaterialTheme.typography.bodyMedium, color = schema.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
    }
    val actions: @Composable (Modifier) -> Unit = { m ->
        val premier = etat?.premier
        ActionsALaUne(m, {
            BoutonJouer(premier != null) { navigateur.aller(RouteLecture(setlist = setlist.uuid, element = premier?.cle)) }
        }) { EtatALaUne(etat, vide = morceaux?.isEmpty() == true) }
    }
    Surface(
        color = schema.surface, shape = forme, border = if (estEink) BorderStroke(n.bordure, n.cadre) else null,
        modifier = modifier.fillMaxWidth().clip(forme)
            .clickable(onClickLabel = stringResource(R.string.bibliotheque_voir_setlist)) { navigateur.aller(RouteSetlist(setlist.uuid)) }.testTag("carte-du-jour"),
    ) {
        if (aCote) {
            Row(Modifier.padding(vertical = INTERIEUR_CARTE), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.width(largeur * 0.32f).padding(start = INTERIEUR_CARTE + 2.dp)) {
                    texte(Modifier)
                    actions(Modifier.padding(top = 14.dp))
                }
                PagesSetlist(morceaux.orEmpty(), visibles, parties, Modifier.weight(1f))
            }
        } else {
            Column(Modifier.padding(vertical = INTERIEUR_CARTE)) {
                texte(Modifier.padding(horizontal = INTERIEUR_CARTE))
                if (avecPages) PagesSetlist(morceaux.orEmpty(), visibles, parties, Modifier.padding(top = 16.dp))
                actions(Modifier.padding(start = INTERIEUR_CARTE, end = INTERIEUR_CARTE, top = 16.dp))
            }
        }
    }
}

/** Le bouton et l'état côte à côte, ou l'un sous l'autre s'ils n'y tiennent pas. Sur un téléphone, le bouton remplit sa ligne. */
@Composable
private fun ActionsALaUne(modifier: Modifier, bouton: @Composable () -> Unit, etat: @Composable () -> Unit) {
    val remplir = ecranEtroit
    Layout({ Box { bouton() }; Box { etat() } }, modifier.fillMaxWidth()) { (b, e), place ->
        val libre = place.copy(minWidth = 0, minHeight = 0)
        val dit = e.measure(libre)
        val ecart = 12.dp.roundToPx()
        val reste = place.maxWidth - ecart - dit.width
        val naturelle = b.maxIntrinsicWidth(Constraints.Infinity).coerceAtMost(place.maxWidth)
        val aCote = naturelle <= reste
        val large = if (remplir) (if (aCote) reste else place.maxWidth) else maxOf(naturelle, 208.dp.roundToPx()).coerceAtMost(if (aCote) reste else place.maxWidth)
        val jouer = b.measure(libre.copy(minWidth = large, maxWidth = large))
        if (aCote) {
            val haut = maxOf(jouer.height, dit.height)
            layout(place.maxWidth, haut) {
                jouer.placeRelative(0, (haut - jouer.height) / 2)
                dit.placeRelative(jouer.width + ecart, (haut - dit.height) / 2)
            }
        } else {
            val dessous = jouer.height + 10.dp.roundToPx()
            layout(place.maxWidth, dessous + dit.height) {
                jouer.placeRelative(0, 0)
                dit.placeRelative(if (remplir) (place.maxWidth - dit.width) / 2 else 0, dessous)
            }
        }
    }
}

private val PETITE_PAGE = DpSize(104.dp, 118.dp)
private val GRANDE_PAGE = DpSize(132.dp, 150.dp)

/** Les pages de la setlist, numérotées : elles défilent de côté, sauf sur liseuse (`visibles` : combien y tiennent). */
@Composable
private fun PagesSetlist(morceaux: List<ElementEtat>, visibles: Int, parties: Map<String, PartieResume>, modifier: Modifier = Modifier) {
    if (estEink) {
        BoxWithConstraints(modifier.fillMaxWidth().padding(horizontal = INTERIEUR_CARTE)) {
            val largeur = (maxWidth - ECART_PAGES * (visibles - 1)) / visibles
            Row(horizontalArrangement = Arrangement.spacedBy(ECART_PAGES)) {
                for (m in morceaux.take(visibles)) PageNumerotee(m, parties, DpSize(largeur, largeur * (PETITE_PAGE.height / PETITE_PAGE.width)))
            }
        }
        return
    }
    val page = if (ecranEtroit || ecranBas) PETITE_PAGE else GRANDE_PAGE
    val hauteur = page.height + ENTRE_PAGE_ET_NOM + hauteurTexte(MaterialTheme.typography.labelMedium)
    LazyRow(modifier.fillMaxWidth().height(hauteur), contentPadding = PaddingValues(horizontal = INTERIEUR_CARTE), horizontalArrangement = Arrangement.spacedBy(ECART_PAGES)) {
        items(morceaux, key = { it.cle }) { PageNumerotee(it, parties, page) }
    }
}

private val ENTRE_PAGE_ET_NOM = 8.dp

@Composable
private fun PageNumerotee(morceau: ElementEtat, parties: Map<String, PartieResume>, page: DpSize) {
    val schema = MaterialTheme.colorScheme
    val n = LocalNuancier.current
    Column(Modifier.width(page.width)) {
        when (val marque = morceau.marque) {
            Marque.PRETE, Marque.A_TELECHARGER, Marque.RECUE -> MiniatureTitre(morceau.partie?.let { parties[it] }?.sha256, page, absente = marque == Marque.A_TELECHARGER)
            // Pas de page à montrer : on dit pourquoi à sa place.
            else -> Box(Modifier.size(page).pointilles(n.bordFort, n.bordure, LocalFormes.current.page).padding(8.dp), contentAlignment = Alignment.Center) {
                Text(
                    texteMarque(marque).orEmpty(), style = MaterialTheme.typography.bodySmall, color = if (marque.probleme) n.attention else schema.onSurfaceVariant,
                    textAlign = TextAlign.Center, maxLines = 4, overflow = TextOverflow.Ellipsis,
                )
            }
        }
        Row(Modifier.padding(top = ENTRE_PAGE_ET_NOM), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            val style = MaterialTheme.typography.labelMedium
            Text(morceau.numero.toString(), style = style.chiffres, color = schema.onSurfaceVariant, maxLines = 1)
            Text(morceau.titre, style = style, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

/** « Jouer la setlist » : le bouton principal, avec son triangle. */
@Composable
private fun BoutonJouer(actif: Boolean, surClic: () -> Unit) {
    val schema = MaterialTheme.colorScheme
    Button(
        surClic, Modifier.fillMaxWidth().heightIn(min = 50.dp), enabled = actif, shape = LocalFormes.current.principal,
        // Éteint sur liseuse : cerné de gris, le texte en gris foncé ; un gris pâle ne s'y lit pas.
        colors = if (estEink) ButtonDefaults.buttonColors(disabledContainerColor = schema.surface, disabledContentColor = schema.onSurfaceVariant) else ButtonDefaults.buttonColors(),
        border = if (estEink) BorderStroke(LocalNuancier.current.bordure, if (actif) schema.outline else LocalNuancier.current.ligne) else null,
        elevation = ButtonDefaults.buttonElevation(0.dp, 0.dp, 0.dp, 0.dp, 0.dp),
        contentPadding = PaddingValues(start = 14.dp, end = 20.dp, top = 12.dp, bottom = 12.dp),
    ) {
        Icon(painterResource(R.drawable.accueil_jouer), contentDescription = null, modifier = Modifier.size(22.dp))
        Spacer(Modifier.width(7.dp))
        Text(stringResource(R.string.bibliotheque_jouer_setlist), style = MaterialTheme.typography.labelLarge.copy(fontSize = 16.sp, lineHeight = 21.sp), fontWeight = Graisses.FORT)
    }
}

/** « ✓ Prête hors ligne », en discret ; « 1 problème », qui demande un coup d'œil. */
@Composable
private fun EtatALaUne(etat: EtatSetlistHorsLigne?, vide: Boolean) {
    val schema = MaterialTheme.colorScheme
    val style = MaterialTheme.typography.bodyMedium
    val pret = etat == null || etat.prete
    Row(
        Modifier.heightIn(min = 24.dp).then(if (etat == null) Modifier.alpha(0f).clearAndSetSemantics {} else Modifier.testTag("etat-setlist")),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        if (pret && !vide) Icon(painterResource(R.drawable.accueil_coche), contentDescription = null, tint = schema.primary, modifier = Modifier.size(20.dp))
        Text(
            if (vide) nombreMorceaux(0) else etat?.let { texteEtat(it) } ?: stringResource(R.string.setlists_prete),
            style = style, fontWeight = if (pret) Graisses.CHOIX else Graisses.FORT, color = if (pret) schema.onSurfaceVariant else LocalNuancier.current.attention, maxLines = 1,
        )
    }
}

// --- Reprendre --------------------------------------------------------------------------------------------------------

/** Un morceau ouvert récemment, tel que sa vignette le montre : avec la partie qui était ouverte, pas forcément la mienne. */
private class MorceauRecent(val morceau: MorceauFormation, val partie: PartieResume, val plusieurs: Boolean, val couleur: String?)

private fun morceauxRecents(lu: Lu): List<MorceauRecent> {
    val oeuvres = lu.oeuvres.associateBy { it.uuid }
    val nbParties = lu.parties.values.filter { !it.remplacee }.groupingBy { it.oeuvre }.eachCount()
    return lu.recentes.distinctBy { it.partie.oeuvre }.mapNotNull { r ->
        val p = r.partie
        val o = oeuvres[p.oeuvre] ?: return@mapNotNull null
        val nombre = nbParties[o.uuid] ?: 1
        MorceauRecent(
            MorceauFormation(
                oeuvre = o.copy(maPartie = MaPartie.Partie(p.uuid), disponible = p.presente), archive = false,
                parties = listOf(PartieBouton(p.uuid, r.court, mienne = true, presente = p.presente)), nbParties = nombre, vitrine = p.sha256,
            ),
            partie = p,
            plusieurs = nombre > 1,
            couleur = lu.formations.firstOrNull { it.formation.uuid in o.formations }?.formation?.couleur,
        )
    }
}

/** Une rangée de vignettes, les mêmes que dans une formation ; chacune à la couleur de la sienne. Toucher rouvre la partie. */
@Composable
private fun Reprendre(recents: List<MorceauRecent>, largeur: Dp, marge: Dp, navigateur: Navigateur) {
    val conteneur = LocalConteneur.current
    val mesureur = rememberTextMeasurer()
    val mesures = mesuresVignettes(largeur, 0.dp, enCours = 0, archives = 0, plusieurs = false).let { m ->
        val une = (largeur - marge * 2 - m.gouttiere * (m.colonnes - 1)) / m.colonnes
        m.copy(largeur = une, marge = marge, page = une * PROPORTION_PAGE)
    }
    Row(Modifier.padding(start = marge)) {
        for (r in recents.take(mesures.colonnes)) key(r.partie.uuid) {
            val oeuvre = r.morceau.oeuvre
            val fiche = { navigateur.aller(RouteOeuvre(oeuvre.uuid, null)) }
            AccentFormation(r.couleur) {
                Box(Modifier.testTag("recente:${r.partie.uuid}")) {
                    VignetteMorceau(
                        r.morceau, plusieurs = r.plusieurs, jyJoue = false, mesures, mesureur, legende = null,
                        // Pas `rememberCoroutineScope` : la feuille du morceau se ferme avant que l'écriture soit finie.
                        ActionsMorceau(surPartie = {}, surFiche = fiche, surFavori = { basculerFavori(conteneur, conteneur.portee, oeuvre.uuid, !oeuvre.favori) }),
                        surOuvrir = { if (r.partie.presente) navigateur.aller(RouteLecture(partie = r.partie.uuid)) else fiche() },
                    )
                }
            }
        }
    }
}

/** La hauteur d'une page de « Reprendre » : assez pour le titre et quatre ou cinq portées. */
private const val PROPORTION_PAGE = 0.79f

// --- Mes formations ---------------------------------------------------------------------------------------------------

/** Mes formations, à un toucher : une carte chacune, deux par ligne sur un téléphone ; une seule carte et ses rangées si un nom n'y tient pas sans couper un mot. */
@Composable
private fun CartesFormations(formations: List<FormationAccueil>, largeur: Dp, modifier: Modifier, surChoix: (String) -> Unit) {
    val style = MaterialTheme.typography.titleSmall
    val mesureur = rememberTextMeasurer()
    val densite = LocalDensity.current
    val motLePlusLong = remember(formations, style, densite) {
        with(densite) { formations.flatMap { it.formation.nom.split(' ') }.maxOf { mesureur.measure(it, style).size.width }.toDp() }
    }
    val colonnes = (3 downTo 2).firstOrNull { c ->
        val carte = (largeur - ECART_CARTES * (c - 1)) / c
        c <= formations.size && carte >= 150.dp && carte - SIGLE - 11.dp - 13.dp * 2 > motLePlusLong
    }
    if (colonnes == null) {
        Carte(modifier) {
            for (f in formations) {
                Rangee(
                    f.formation.nom, Modifier.testTag("carte:${f.formation.uuid}"), valeur = nombreMorceaux(f.nbEnCours),
                    debut = { CarreFormation(f.formation, SIGLE) }, largeurDebut = SIGLE,
                ) { surChoix(f.formation.uuid) }
            }
        }
        return
    }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(ECART_CARTES)) {
        for (rang in formations.chunked(colonnes)) {
            Row(Modifier.height(IntrinsicSize.Max), horizontalArrangement = Arrangement.spacedBy(ECART_CARTES)) {
                for (f in rang) CarteFormation(f, style, Modifier.weight(1f).fillMaxHeight().testTag("carte:${f.formation.uuid}")) { surChoix(f.formation.uuid) }
                repeat(colonnes - rang.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
}

@Composable
private fun CarteFormation(f: FormationAccueil, style: TextStyle, modifier: Modifier, surClic: () -> Unit) {
    val n = LocalNuancier.current
    val forme = LocalFormes.current.carte
    Surface(
        color = MaterialTheme.colorScheme.surface, shape = forme, border = if (estEink) BorderStroke(n.bordure, n.cadre) else null,
        modifier = modifier.clip(forme).clickable(role = Role.Button, onClick = surClic),
    ) {
        Row(Modifier.heightIn(min = 72.dp).padding(horizontal = 13.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(11.dp)) {
            CarreFormation(f.formation, SIGLE)
            Column(Modifier.weight(1f)) {
                Text(f.formation.nom, style = style, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(nombreMorceaux(f.nbEnCours), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

private val ECART_CARTES = 10.dp
private val SIGLE = 40.dp

// --- Setlists à venir -------------------------------------------------------------------------------------------------

/**
 * Une setlist suivante : son titre, quand, et le carré de sa formation, qui évite d'en écrire le nom. Prête, une coche ; sinon
 * « 1 problème » à droite, ou sous le titre au téléphone, où la date n'aurait plus sa place.
 */
@Composable
private fun RangeeSetlist(setlist: SetlistResume, etat: EtatSetlistHorsLigne?, aujourdHui: LocalDate, formation: Formation?, surClic: () -> Unit) {
    val probleme = if (etat != null && !etat.prete) texteEtat(etat) else null
    val quand = setlist.date?.let { Formats.quand(it, setlist.heure, aujourdHui) } ?: Formats.jour(null, aujourdHui)
    val ou = setlist.lieu.trim().takeIf { it.isNotEmpty() && !ecranEtroit }
    Rangee(
        setlist.titre.ifBlank { stringResource(R.string.setlists_sans_titre) }, Modifier.testTag("setlist:${setlist.uuid}"),
        valeur = listOfNotNull(quand, ou, probleme?.takeIf { ecranEtroit }).joinToString(" · "), attention = probleme != null && ecranEtroit,
        debut = {
            if (formation != null) {
                // Son nom n'est écrit nulle part ici : TalkBack le dit.
                CarreFormation(formation, SIGLE, Modifier.semantics { contentDescription = formation.nom })
            } else {
                Box(Modifier.size(SIGLE), contentAlignment = Alignment.Center) { Icon(painterResource(R.drawable.accueil_setlists), contentDescription = null, modifier = Modifier.size(24.dp)) }
            }
        },
        largeurDebut = SIGLE,
        fin = {
            // La place de la coche est gardée : elle arrive un instant après le reste.
            Row(if (etat != null) Modifier.testTag("etat-setlist") else Modifier, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (probleme != null && !ecranEtroit) {
                    Text(probleme, style = MaterialTheme.typography.bodyMedium, fontWeight = Graisses.FORT, color = LocalNuancier.current.attention, maxLines = 1)
                } else {
                    Box(Modifier.size(20.dp)) {
                        if (etat != null && etat.prete) Icon(painterResource(R.drawable.accueil_coche), contentDescription = texteEtat(etat), tint = MaterialTheme.colorScheme.primary)
                    }
                }
                Icon(painterResource(R.drawable.bibliotheque_suite), contentDescription = null, tint = LocalNuancier.current.discret, modifier = Modifier.size(20.dp))
            }
        },
        surClic = surClic,
    )
}
