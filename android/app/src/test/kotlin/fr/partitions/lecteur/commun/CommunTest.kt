package fr.partitions.lecteur.commun

import android.content.Intent
import android.net.Uri
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.noyau.navigation.Commande
import fr.partitions.noyau.tournepage.ActionPedale
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class CommunTest {
    @Test
    fun `chaque action de pedale donne la commande de navigation du noyau`() {
        val attendu = mapOf(
            ActionPedale.SUIVANTE to Commande.Suivante,
            ActionPedale.PRECEDENTE to Commande.Precedente,
            ActionPedale.MORCEAU_SUIVANT to Commande.MorceauSuivant,
            ActionPedale.MORCEAU_PRECEDENT to Commande.MorceauPrecedent,
            ActionPedale.RETOUR to Commande.Retour,
        )
        for ((action, commande) in attendu) {
            val c = CommandeLecture.depuis(action)
            assertEquals(SourceCommande.PEDALE, c.source)
            assertEquals(commande, c.versNavigation())
        }
    }

    @Test
    fun `le bus ne garde rien sans lecteur, et livre au lecteur qui ecoute`() = runBlocking {
        val bus = BusCommandes()
        val commande = CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.TOUCHER)
        assertFalse("personne n'écoute : la commande est perdue", bus.emettre(commande))
        val recue = async(Dispatchers.Unconfined, start = CoroutineStart.UNDISPATCHED) { bus.commandes.first() }
        assertTrue(bus.ecoute)
        assertTrue(bus.emettre(commande))
        assertEquals(commande, withTimeout(1_000) { recue.await() })
    }

    @Test
    fun `mode scene, gardien et memoire apres plantage`() = runBlocking {
        val essai = ConteneurEssai.creer()
        try {
            val c = essai.conteneur
            assertFalse(c.etatScene.charger())
            assertTrue(c.gardien.peutInterrompre())
            val montre = async(Dispatchers.Unconfined, start = CoroutineStart.UNDISPATCHED) { c.gardien.signalements.first() }
            c.gardien.signaler(Signalement("Synchronisation terminée."))
            assertEquals("Synchronisation terminée.", withTimeout(1_000) { montre.await() }.texte)

            c.etatScene.entrer()
            assertTrue(c.etatScene.modeScene.value)
            assertFalse(c.gardien.peutInterrompre())
            c.gardien.signaler(Signalement("Le NAS ne répond pas.", grave = true))
            // En scène : rien n'est montré, le message part au journal.
            assertTrue(c.base.journal().aEnvoyer(10).any { it.message.contains("Le NAS ne répond pas.") && it.niveau == "erreur" })
            assertTrue(c.reglages.actuels().modeScene)
            // Un « redémarrage » relit l'état gardé.
            val autre = fr.partitions.lecteur.commun.EtatScene(c.reglages)
            assertTrue(autre.charger())
            c.etatScene.sortir()
            assertFalse(c.reglages.actuels().modeScene)
        } finally {
            essai.fermer()
        }
    }

    @Test
    fun `partages recus et lien d'appairage`() {
        val pdf = Uri.parse("content://fichiers/partition.pdf")
        val image = Uri.parse("content://fichiers/photo.jpg")
        val un = Intent(Intent.ACTION_SEND).setType("application/pdf").putExtra(Intent.EXTRA_STREAM, pdf)
        assertEquals(PartageRecu(listOf(pdf), "application/pdf"), lirePartage(un))
        val plusieurs = Intent(Intent.ACTION_SEND_MULTIPLE).setType("image/*")
            .putParcelableArrayListExtra(Intent.EXTRA_STREAM, arrayListOf(pdf, image))
        assertEquals(listOf(pdf, image), lirePartage(plusieurs)!!.fichiers)
        assertNull(lirePartage(Intent(Intent.ACTION_SEND)))
        assertNull(lirePartage(Intent(Intent.ACTION_MAIN)))

        val lien = "partitions://appairer?v=1&code=ABCD2345&adresse=http%3A%2F%2F192.168.1.20%3A8050"
        assertEquals(lien, lireLienAppairage(Intent(Intent.ACTION_VIEW, Uri.parse(lien))))
        assertNull(lireLienAppairage(Intent(Intent.ACTION_VIEW, Uri.parse("https://exemple.invalid/appairer"))))
        assertNull(lireLienAppairage(Intent(Intent.ACTION_SEND, Uri.parse(lien))))

        val partages = Partages()
        partages.deposer(PartageRecu(listOf(pdf), "application/pdf"))
        partages.deposer(PartageRecu(listOf(image), "image/jpeg"))
        assertEquals(2, partages.prendre().size)
        assertTrue("rendus une seule fois", partages.prendre().isEmpty())
    }

    @Test
    fun `liseuses reconnues pour la preselection du profil`() {
        assertEquals(ProfilEcran.EINK, Appareil.profilPropose("ONYX"))
        assertEquals(ProfilEcran.EINK, Appareil.profilPropose("Bigme"))
        assertEquals(ProfilEcran.EINK, Appareil.profilPropose("meebook"))
        assertEquals(ProfilEcran.CLASSIQUE, Appareil.profilPropose("samsung"))
        assertEquals(ProfilEcran.CLASSIQUE, Appareil.profilPropose(null))
        assertTrue(Appareil.estOnyx("ONYX", "x"))
        assertTrue(Appareil.estOnyx("x", "onyx"))
        assertFalse(Appareil.estOnyx("Google", "google"))
    }
}
