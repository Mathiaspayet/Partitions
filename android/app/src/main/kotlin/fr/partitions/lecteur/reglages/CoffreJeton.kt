package fr.partitions.lecteur.reglages

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Le jeton de la tablette (§6.6), chiffré sur le disque.
 *
 * Pourquoi pas EncryptedSharedPreferences ? Cette bibliothèque (androidx.security-crypto) est
 * dépréciée. On fait donc directement ce qu'elle faisait : une clé AES-256 qui ne quitte jamais le
 * Keystore Android ([CleKeystore]), et le jeton chiffré en AES-GCM dans un petit fichier privé
 * (`filesDir/jeton.bin`), écrit d'un coup (AtomicFile : jamais de fichier à moitié écrit).
 *
 * Si la clé est perdue (restauration sur un autre appareil, Keystore réinitialisé), [jeton] renvoie
 * null : la tablette demande de la ré-appairer. RIEN d'autre n'est effacé (annotations, file d'envoi).
 *
 * `fournisseurCle` est remplaçable pour les tests (le Keystore Android n'existe pas sous Robolectric).
 */
class CoffreJeton(
    fichier: File,
    private val fournisseurCle: () -> SecretKey = { CleKeystore.cle() },
    private val journal: (String) -> Unit = {},
) {
    private val fichierAtomique = AtomicFile(fichier)
    private val verrou = Any()

    @Volatile
    private var memoire: String? = null

    @Volatile
    private var lu = false

    /** Le jeton, ou null (jamais appairée, ou clé perdue : il faut ré-appairer). */
    fun jeton(): String? {
        if (lu) return memoire
        synchronized(verrou) {
            if (!lu) {
                memoire = lire()
                lu = true
            }
            return memoire
        }
    }

    /** Garde le jeton reçu à l'appairage (remplace l'ancien : un ré-appairage donne un nouveau jeton). */
    fun enregistrer(jeton: String) = synchronized(verrou) {
        val chiffreur = Cipher.getInstance(TRANSFORMATION)
        chiffreur.init(Cipher.ENCRYPT_MODE, fournisseurCle())
        val chiffre = chiffreur.doFinal(jeton.toByteArray(Charsets.UTF_8))
        val flux = fichierAtomique.startWrite()
        try {
            DataOutputStream(flux).apply {
                writeByte(VERSION)
                writeShort(chiffreur.iv.size)
                write(chiffreur.iv)
                writeInt(chiffre.size)
                write(chiffre)
                flush()
            }
            fichierAtomique.finishWrite(flux)
        } catch (e: Exception) {
            fichierAtomique.failWrite(flux)
            throw e
        }
        memoire = jeton
        lu = true
    }

    /**
     * Oublie le jeton : seulement pour le bouton « Effacer les données de la tablette » (action humaine,
     * après confirmation). Jamais sur un 401 ni sur une erreur : là, on garde tout et on ré-appaire.
     */
    fun effacer() = synchronized(verrou) {
        fichierAtomique.delete()
        memoire = null
        lu = true
    }

    private fun lire(): String? {
        if (!fichierAtomique.baseFile.exists()) return null
        return try {
            DataInputStream(fichierAtomique.openRead()).use { entree ->
                require(entree.readByte().toInt() == VERSION) { "version inconnue" }
                val iv = ByteArray(entree.readShort().toInt()).also { entree.readFully(it) }
                val chiffre = ByteArray(entree.readInt()).also { entree.readFully(it) }
                val dechiffreur = Cipher.getInstance(TRANSFORMATION)
                dechiffreur.init(Cipher.DECRYPT_MODE, fournisseurCle(), GCMParameterSpec(128, iv))
                String(dechiffreur.doFinal(chiffre), Charsets.UTF_8)
            }
        } catch (e: Exception) {
            // Clé perdue ou fichier abîmé : on ne plante pas, on demandera de ré-appairer.
            journal("Jeton illisible (${e.javaClass.simpleName}) : la tablette devra être ré-appairée.")
            null
        }
    }

    companion object {
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val VERSION = 1
    }
}

/** La clé AES du jeton, créée une fois dans le Keystore Android (elle n'en sort jamais). */
object CleKeystore {
    private const val FOURNISSEUR = "AndroidKeyStore"
    const val ALIAS = "partitions-jeton"

    @Synchronized
    fun cle(alias: String = ALIAS): SecretKey {
        val magasin = KeyStore.getInstance(FOURNISSEUR).apply { load(null) }
        (magasin.getEntry(alias, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val generateur = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, FOURNISSEUR)
        generateur.init(
            KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        return generateur.generateKey()
    }
}
