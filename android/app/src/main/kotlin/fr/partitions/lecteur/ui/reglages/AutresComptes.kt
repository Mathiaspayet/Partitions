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

/** Les réglages qui parlent « de l'autre compte », ou « des autres comptes » s'il y en a plusieurs. */
object TextesAutresComptes {
    private fun de(autres: Int?) = if ((autres ?: 1) > 1) "des autres comptes" else "de l'autre compte"

    fun voir(autres: Int?) = "Annotations ${de(autres)}"

    fun garder(autres: Int?) = "Parties ${de(autres)}"
}
