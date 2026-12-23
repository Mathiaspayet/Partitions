package fr.partitions.noyau.appairage

/**
 * Politique des adresses du NAS (architecture §6.6) : https toujours ; http seulement vers une IPv4
 * privée (10/8, 172.16/12, 192.168/16, 169.254/16) ou un nom en « .local ».
 *
 * L'adresse est analysée à la main, sans bibliothèque d'URL (elles divergent sur « 192.168.1 » ou
 * « 0x7f.0.0.1 »). Mêmes règles que `bibliotheque/appairage.py` ; cas dans contrats/adresses.json.
 */
object PolitiqueAdresses {
    /** Adresse découpée ; genre : « ipv4 », « ipv6 » ou « nom ». */
    data class Adresse(val schema: String, val hote: String, val port: Int?, val chemin: String, val genre: String) {
        val estHttps: Boolean get() = schema == "https"
    }

    private val SCHEMAS = setOf("http", "https")
    private val LABEL = Regex("^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
    private val IPV4_PARTIE = Regex("^(0|[1-9][0-9]{0,2})$")
    private val IPV6 = Regex("^[0-9a-f:.]+$")
    private val CHIFFRES = Regex("^[0-9]+$")

    private fun caracteresValides(texte: String) = texte.all { it.code in 0x21..0x7E }

    /** Les 4 nombres d'une IPv4 écrite strictement, ou null. */
    fun ipv4(hote: String): IntArray? {
        val parties = hote.split(".")
        if (parties.size != 4 || !parties.all { IPV4_PARTIE.matches(it) }) return null
        val nombres = parties.map { it.toInt() }
        return if (nombres.all { it <= 255 }) nombres.toIntArray() else null
    }

    private fun ipv4Privee(o: IntArray): Boolean {
        val a = o[0]
        val b = o[1]
        return a == 10 || (a == 172 && b in 16..31) || (a == 192 && b == 168) || (a == 169 && b == 254)
    }

    private fun nomValide(hote: String): Boolean {
        if (hote.length > 253) return false
        val etiquettes = hote.split(".")
        if (!etiquettes.all { LABEL.matches(it) }) return false
        // Un dernier niveau tout en chiffres ressemble à une IPv4 : il doit alors en être une, stricte.
        return !CHIFFRES.matches(etiquettes.last())
    }

    /** Découpe « schema://hote[:port][/chemin] », ou null si l'adresse est mal formée. */
    fun analyser(texte: String?): Adresse? {
        if (texte.isNullOrEmpty() || !caracteresValides(texte)) return null
        val separateur = texte.indexOf("://")
        if (separateur < 0) return null
        val schema = texte.substring(0, separateur).lowercase()
        if (schema !in SCHEMAS) return null
        val reste = texte.substring(separateur + 3)
        if ('?' in reste || '#' in reste) return null
        val barre = reste.indexOf('/')
        val autorite = if (barre < 0) reste else reste.substring(0, barre)
        val chemin = (if (barre < 0) "" else reste.substring(barre)).trimEnd('/')
        if (autorite.isEmpty() || '@' in autorite) return null
        var portTexte: String? = null
        val hote: String
        val genre: String
        if (autorite.startsWith("[")) {
            val fin = autorite.indexOf(']')
            if (fin < 0) return null
            hote = autorite.substring(1, fin).lowercase()
            val suite = autorite.substring(fin + 1)
            if (hote.isEmpty() || !IPV6.matches(hote) || hote.count { it == ':' } < 2) return null
            genre = "ipv6"
            if (suite.isNotEmpty()) {
                if (!suite.startsWith(":")) return null
                portTexte = suite.substring(1)
            }
        } else {
            val deuxPoints = autorite.indexOf(':')
            hote = (if (deuxPoints < 0) autorite else autorite.substring(0, deuxPoints)).lowercase()
            if (deuxPoints >= 0) portTexte = autorite.substring(deuxPoints + 1)
            genre = when {
                ipv4(hote) != null -> "ipv4"
                nomValide(hote) -> "nom"
                else -> return null
            }
        }
        var port: Int? = null
        if (portTexte != null) {
            if (!CHIFFRES.matches(portTexte) || portTexte.length > 5) return null
            port = portTexte.toInt()
            if (port !in 1..65535) return null
        }
        return Adresse(schema, hote, port, chemin, genre)
    }

    /** PolitiqueAdresses.estAutorisee(url) du §6.6. */
    fun estAutorisee(texte: String?): Boolean {
        val adresse = analyser(texte) ?: return false
        if (adresse.schema == "https") return true
        return when (adresse.genre) {
            "ipv4" -> ipv4Privee(ipv4(adresse.hote)!!)
            "nom" -> adresse.hote.split(".").let { it.size >= 2 && it.last() == "local" }
            else -> false
        }
    }

    /**
     * Adresse tapée à la main → forme canonique, ou null si elle est mal formée : espaces retirés aux
     * bords, « http:// » ajouté s'il manque, schéma et hôte en minuscules, port sans zéro en tête,
     * « / » final retiré. (« 192.168.1.10:8050 » → « http://192.168.1.10:8050 ».)
     */
    fun normaliser(texte: String?): String? {
        if (texte == null) return null
        var t = texte.trim()
        if ("://" !in t) t = "http://$t"
        val adresse = analyser(t) ?: return null
        val hote = if (adresse.genre == "ipv6") "[${adresse.hote}]" else adresse.hote
        val port = adresse.port?.let { ":$it" } ?: ""
        return "${adresse.schema}://$hote$port${adresse.chemin}"
    }

    /** Une adresse https bien formée : la seule où le code à distance peut partir (§6.6). */
    fun estHttps(texte: String?): Boolean = analyser(texte)?.estHttps == true

    /** Une adresse en clair sur le réseau local (http) : délai de connexion court, preuve d'identité. */
    fun estLocale(texte: String): Boolean = analyser(texte)?.schema == "http"
}
