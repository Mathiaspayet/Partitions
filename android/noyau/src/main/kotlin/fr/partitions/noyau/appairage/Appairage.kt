package fr.partitions.noyau.appairage

import java.security.MessageDigest
import java.util.Base64
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * Appairage (architecture §6.6) : codes saisis, lien du QR code, ordre des essais, preuve d'identité du NAS.
 * Mêmes règles que `bibliotheque/appairage.py` ; cas dans contrats/appairage.json.
 */
object Appairage {
    const val ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ" // Crockford base32 : ni I, ni L, ni O, ni U
    /** Le code de la maison : seulement vers l'adresse locale du NAS. */
    const val LONGUEUR_CODE = 8
    /** Le code à distance (80 bits) : seulement vers une adresse https. */
    const val LONGUEUR_CODE_DISTANT = 16
    const val SEPARATEURS = " \t\u00a0\u202f-\u2010\u2011\u2013\u2014\u2212"
    private val CONFUSIONS = mapOf('O' to '0', 'I' to '1', 'L' to '1')

    const val PREFIXE_LIEN = "partitions://appairer"
    const val VERSION_LIEN = "1"
    private const val NON_RESERVES = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"

    const val TAILLE_DEFI = 32
    private val BASE64 = Regex("^[A-Za-z0-9+/]{43}=$")

    /** Code de la maison saisi → 8 caractères de l'alphabet, ou null (aucun appel au serveur alors). */
    fun normaliserCode(texte: String?): String? = normaliser(texte, LONGUEUR_CODE)

    /** Code à distance saisi → 16 caractères de l'alphabet, ou null (mêmes règles de saisie). */
    fun normaliserCodeDistant(texte: String?): String? = normaliser(texte, LONGUEUR_CODE_DISTANT)

    private fun normaliser(texte: String?, longueur: Int): String? {
        if (texte == null) return null
        val code = StringBuilder()
        for (c in texte) {
            if (c in SEPARATEURS) continue
            val majuscule = if (c in 'a'..'z') c.uppercaseChar() else c
            code.append(CONFUSIONS[majuscule] ?: majuscule)
        }
        val resultat = code.toString()
        if (resultat.length != longueur || resultat.any { it !in ALPHABET }) return null
        return resultat
    }

    /** Par groupes de quatre : « ABCDEFGH » → « ABCD-EFGH », de même pour les 16 caractères du code à distance. */
    fun afficherCode(code: String): String = code.chunked(4).joinToString("-")

    /** SHA-256 en hexadécimal minuscule (code normalisé ou jeton). */
    fun empreinte(texte: String): String = hex(MessageDigest.getInstance("SHA-256").digest(texte.toByteArray(Charsets.US_ASCII)))

    // --- Lien du QR code ---

    /** Encodage-pourcent RFC 3986 (UTF-8, hexadécimal majuscule). */
    fun encoder(texte: String): String {
        val resultat = StringBuilder()
        for (octet in texte.toByteArray(Charsets.UTF_8)) {
            val valeur = octet.toInt() and 0xff
            val c = valeur.toChar()
            if (valeur < 0x80 && c in NON_RESERVES) resultat.append(c) else resultat.append("%%%02X".format(valeur))
        }
        return resultat.toString()
    }

    /** Inverse d'encoder ; « + » reste un « + » ; null si l'encodage est invalide. */
    fun decoder(texte: String): String? {
        val octets = java.io.ByteArrayOutputStream()
        var i = 0
        while (i < texte.length) {
            val c = texte[i]
            if (c == '%') {
                if (i + 3 > texte.length) return null
                val chiffres = texte.substring(i + 1, i + 3)
                if (!chiffres.all { it in "0123456789abcdefABCDEF" }) return null
                octets.write(chiffres.toInt(16))
                i += 3
            } else {
                if (c.code > 0x7E || c.code < 0x21) return null
                octets.write(c.code)
                i += 1
            }
        }
        val decodeur = Charsets.UTF_8.newDecoder()
            .onMalformedInput(java.nio.charset.CodingErrorAction.REPORT)
            .onUnmappableCharacter(java.nio.charset.CodingErrorAction.REPORT)
        return try {
            decodeur.decode(java.nio.ByteBuffer.wrap(octets.toByteArray())).toString()
        } catch (e: java.nio.charset.CharacterCodingException) {
            null
        }
    }

    fun lienQr(code: String, adresses: List<String>, codeDistant: String? = null): String {
        val parametres = listOf("v=$VERSION_LIEN", "code=$code") + listOfNotNull(codeDistant?.let { "code_distant=$it" }) +
            adresses.map { "adresse=${encoder(it)}" }
        return "$PREFIXE_LIEN?" + parametres.joinToString("&")
    }

    /** Résultat de la lecture d'un lien partitions://appairer… */
    sealed interface LectureLien {
        /** [codeDistant] : null s'il est absent (NAS sans adresse https) ou illisible ; le reste du lien sert quand même. */
        data class Valide(
            val code: String,
            val codeDistant: String?,
            val adresses: List<String>,
            val refusees: List<String>,
        ) : LectureLien
        /** erreur : lien_invalide, version_inconnue ou code_invalide. */
        data class Invalide(val erreur: String) : LectureLien
    }

    fun lireLienQr(lien: String?): LectureLien {
        if (lien == null) return LectureLien.Invalide("lien_invalide")
        val point = lien.indexOf('?')
        if (point < 0 || !lien.substring(0, point).equals(PREFIXE_LIEN, ignoreCase = true)) {
            return LectureLien.Invalide("lien_invalide")
        }
        // Python : debut.lower() != PREFIXE_LIEN (minuscules ASCII et non ASCII) ; equals(ignoreCase) suffit
        // ici car le préfixe attendu est en ASCII.
        val requete = lien.substring(point + 1)
        val parametres = ArrayList<Pair<String, String>>()
        if (requete.isNotEmpty()) {
            for (morceau in requete.split("&")) {
                val egal = morceau.indexOf('=')
                val nom = decoder(if (egal < 0) morceau else morceau.substring(0, egal))
                val valeur = decoder(if (egal < 0) "" else morceau.substring(egal + 1))
                if (nom == null || valeur == null) return LectureLien.Invalide("lien_invalide")
                parametres.add(nom to valeur)
            }
        }
        val versions = parametres.filter { it.first == "v" }.map { it.second }
        if (versions.isEmpty() || versions[0] != VERSION_LIEN) return LectureLien.Invalide("version_inconnue")
        val codes = parametres.filter { it.first == "code" }.map { it.second }
        val code = if (codes.isNotEmpty()) normaliserCode(codes[0]) else null
        if (code == null) return LectureLien.Invalide("code_invalide")
        // Le premier compte, même illisible (comme pour v et code).
        val codeDistant = normaliserCodeDistant(parametres.firstOrNull { it.first == "code_distant" }?.second)
        val adresses = ArrayList<String>()
        val refusees = ArrayList<String>()
        for ((nom, valeur) in parametres) {
            if (nom != "adresse") continue
            val adresse = if ("://" in valeur) PolitiqueAdresses.normaliser(valeur) else null
            if (adresse == null || !PolitiqueAdresses.estAutorisee(adresse)) refusees.add(valeur)
            else if (adresse !in adresses) adresses.add(adresse)
        }
        return LectureLien.Valide(code, codeDistant, adresses, refusees)
    }

    // --- Ordre des essais ---

    /** Un essai d'appairage : l'adresse, et le code à y envoyer. */
    data class Essai(val adresse: String, val code: String)

    /**
     * Ce que la tablette essaie, dans l'ordre. Avec un code à distance : d'abord les adresses https avec ce
     * code, puis celles de la maison (http) avec le code court (une box ne sait pas toujours revenir sur sa
     * propre adresse publique). Sans code à distance, la maison d'abord. L'ordre donné est gardé dans
     * chaque groupe.
     *
     * Le code à distance n'est JAMAIS envoyé en http : il y circulerait en clair, et un faux NAS sur un Wi-Fi
     * étranger n'aurait plus qu'à l'envoyer au vrai par https. Le code court n'est jamais envoyé en https
     * quand il existe un code à distance : le NAS le refuserait.
     */
    fun essais(code: String?, codeDistant: String?, adresses: List<String>): List<Essai> {
        val (enHttps, aLaMaison) = adresses.partition { PolitiqueAdresses.estHttps(it) }
        fun avec(liste: List<String>, secret: String?) = if (secret == null) emptyList() else liste.map { Essai(it, secret) }
        if (codeDistant == null) return avec(aLaMaison + enHttps, code)
        return avec(enHttps, codeDistant) + avec(aLaMaison, code)
    }

    // --- Preuve d'identité (POST /api/v1/identite) ---

    /** Défi en base64 standard (44 caractères avec « = ») → 32 octets, ou null s'il est mal formé. */
    fun decoderDefi(defi: String?): ByteArray? {
        if (defi == null || !BASE64.matches(defi)) return null
        val octets = try {
            Base64.getDecoder().decode(defi)
        } catch (e: IllegalArgumentException) {
            return null
        }
        if (octets.size != TAILLE_DEFI || Base64.getEncoder().encodeToString(octets) != defi) return null
        return octets
    }

    /** Un défi neuf : 32 octets aléatoires en base64 standard. */
    fun nouveauDefi(aleatoire: java.security.SecureRandom = java.security.SecureRandom()): String {
        val octets = ByteArray(TAILLE_DEFI)
        aleatoire.nextBytes(octets)
        return Base64.getEncoder().encodeToString(octets)
    }

    /**
     * HMAC-SHA256 en hexadécimal minuscule ; clé = SHA-256 du jeton en hexadécimal minuscule (64
     * caractères ASCII), message = les 32 octets du défi décodé.
     */
    fun preuveIdentite(empreinteJeton: String, defi: String): String {
        val message = decoderDefi(defi) ?: throw IllegalArgumentException("Défi mal formé : 32 octets en base64 standard attendus.")
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(empreinteJeton.lowercase().toByteArray(Charsets.US_ASCII), "HmacSHA256"))
        return hex(mac.doFinal(message))
    }

    /** Vérification côté tablette, en temps constant. */
    fun preuveConcorde(preuveRecue: String?, empreinteJeton: String, defi: String): Boolean {
        val attendue = try {
            preuveIdentite(empreinteJeton, defi)
        } catch (e: IllegalArgumentException) {
            return false
        }
        if (preuveRecue == null) return false
        return MessageDigest.isEqual(preuveRecue.toByteArray(Charsets.UTF_8), attendue.toByteArray(Charsets.UTF_8))
    }

    internal fun hex(octets: ByteArray): String {
        val chiffres = "0123456789abcdef"
        val resultat = StringBuilder(octets.size * 2)
        for (o in octets) {
            resultat.append(chiffres[(o.toInt() shr 4) and 0xf]).append(chiffres[o.toInt() and 0xf])
        }
        return resultat.toString()
    }
}
