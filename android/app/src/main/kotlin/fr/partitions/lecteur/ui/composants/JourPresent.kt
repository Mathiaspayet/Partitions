package fr.partitions.lecteur.ui.composants

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.lifecycle.compose.LifecycleResumeEffect
import fr.partitions.lecteur.LocalConteneur
import kotlinx.coroutines.delay
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

private fun jour(instant: Instant): LocalDate = instant.atZone(ZoneId.systemDefault()).toLocalDate()

/**
 * L'instant présent, pour un écran qui dit « Ce soir », « Demain » ou « À jour ». Relu à chaque retour au premier plan et
 * au passage de minuit : une appli laissée ouverte la veille du concert dit le bon jour quand on rallume la tablette.
 * Il ne change que si le jour a changé : revenir dix minutes plus tard ne redessine rien (liseuse, §12.9).
 */
@Composable
fun instantDuJour(): Instant {
    val horloges = LocalConteneur.current.horloges
    var instant by remember(horloges) { mutableStateOf(horloges.maintenant()) }
    fun relire() {
        val maintenant = horloges.maintenant()
        if (jour(maintenant) != jour(instant)) instant = maintenant
    }
    LifecycleResumeEffect(horloges) {
        relire()
        onPauseOrDispose { }
    }
    LaunchedEffect(horloges) {
        while (true) {
            val maintenant = horloges.maintenant()
            val minuit = jour(maintenant).plusDays(1).atStartOfDay(ZoneId.systemDefault()).toInstant()
            delay(Duration.between(maintenant, minuit).toMillis() + 1_000)
            relire()
        }
    }
    return instant
}

/** Le jour d'aujourd'hui, tenu à jour comme [instantDuJour]. */
@Composable
fun jourPresent(): LocalDate = jour(instantDuJour())
