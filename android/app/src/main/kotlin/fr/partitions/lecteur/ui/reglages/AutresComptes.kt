package fr.partitions.lecteur.ui.reglages

import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.remember
import fr.partitions.lecteur.LocalConteneur
import fr.partitions.lecteur.donnees.LectureBibliotheque
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.combine

/**
 * Combien d'autres comptes partagent avec celui de la tablette : le NAS n'envoie que ceux-là (§5.7). Null tant que
 * la tablette n'a pas reçu son propre compte. Zéro : rien à voir ni à garder d'un autre, la question ne se pose pas.
 */
fun LectureBibliotheque.nombreAutresComptes(): Flow<Int?> = combine(moi(), profils()) { moi, profils ->
    if (profils.none { it.uuid == moi }) null else profils.size - 1
}

@Composable
fun nombreAutresComptes(): Int? {
    val conteneur = LocalConteneur.current
    return remember(conteneur) { conteneur.bibliotheque.nombreAutresComptes() }.collectAsState(initial = null).value
}

/** Les textes des réglages qui parlent « de l'autre compte », ou « des autres comptes » s'il y en a plusieurs. */
object TextesAutresComptes {
    private fun plusieurs(autres: Int?) = (autres ?: 1) > 1

    fun voir(autres: Int?) = if (plusieurs(autres)) "Voir les annotations des autres comptes" else "Voir les annotations de l'autre compte"

    fun garder(autres: Int?) = if (plusieurs(autres)) "Garder aussi les parties des autres comptes" else "Garder aussi les parties de l'autre compte"

    fun garderDetail(autres: Int?) =
        "Utile quand la tablette est partagée : les parties ${if (plusieurs(autres)) "de ceux qui partagent avec vous" else "de l'autre musicien"} sont copiées aussi."

    fun resumeAnnotations(autres: Int?) = when {
        autres == 0 -> ""
        plusieurs(autres) -> " · annotations des autres comptes visibles"
        else -> " · annotations de l'autre compte visibles"
    }

    fun resumePerimetre(autres: Int?) = when {
        autres == 0 -> ""
        plusieurs(autres) -> ", avec celles des autres comptes"
        else -> ", avec celles de l'autre compte"
    }
}
