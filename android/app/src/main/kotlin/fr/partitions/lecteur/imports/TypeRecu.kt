package fr.partitions.lecteur.imports

/**
 * Les types de fichiers qu'une tablette accepte de recevoir (§12.11) : les mêmes que le manifeste et
 * que le NAS (PDF, JPEG, PNG, HEIC/HEIF).
 *
 * Le type est reconnu aux PREMIERS OCTETS du fichier, pas au type annoncé par l'appli qui partage
 * (WhatsApp ou une messagerie annoncent parfois « application/octet-stream » pour un PDF, ou
 * « image/jpeg » pour une photo HEIC d'iPhone).
 */
enum class TypeRecu(val mime: String, val extension: String, val estImage: Boolean, val libelle: String) {
    PDF("application/pdf", "pdf", false, "PDF"),
    JPEG("image/jpeg", "jpg", true, "Photo JPEG"),
    PNG("image/png", "png", true, "Image PNG"),
    HEIC("image/heic", "heic", true, "Photo HEIC"),
    ;

    companion object {
        /** Nombre d'octets à lire pour reconnaître un type (le PDF tolère un en-tête jusqu'à 1 Ko). */
        const val OCTETS_ENTETE = 1024

        /** Marques ISO-BMFF des photos HEIC/HEIF (iPhone, Android récents). AVIF n'en fait pas partie. */
        private val MARQUES_HEIF = setOf("heic", "heix", "hevc", "hevx", "heim", "heis", "hevm", "hevs", "mif1", "msf1")

        /** Les types MIME que les sélecteurs de fichiers proposent (« Importer des fichiers »). */
        val MIMES_ACCEPTES = arrayOf("application/pdf", "image/jpeg", "image/png", "image/heic", "image/heif")

        /** Reconnaît le type d'après le début du fichier ; null : type refusé. */
        fun detecter(entete: ByteArray, longueur: Int = entete.size): TypeRecu? {
            val n = minOf(longueur, entete.size)
            fun octet(i: Int) = if (i < n) entete[i].toInt() and 0xFF else -1
            fun texte(debut: Int, taille: Int) =
                if (debut + taille <= n) String(entete, debut, taille, Charsets.ISO_8859_1) else ""

            if (octet(0) == 0xFF && octet(1) == 0xD8 && octet(2) == 0xFF) return JPEG
            val signaturePng = intArrayOf(0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A)
            if (signaturePng.indices.all { octet(it) == signaturePng[it] }) return PNG
            if (texte(4, 4) == "ftyp") {
                val marque = texte(8, 4)
                if (marque in MARQUES_HEIF) return HEIC
                // Marque principale inconnue : on regarde les marques compatibles (jusqu'à la fin de la boîte).
                val tailleBoite = ((octet(0) shl 24) or (octet(1) shl 16) or (octet(2) shl 8) or octet(3)).coerceIn(16, n)
                var i = 16
                while (i + 4 <= tailleBoite) {
                    if (texte(i, 4) in MARQUES_HEIF) return HEIC
                    i += 4
                }
                return null
            }
            // Un PDF commence par « %PDF- », parfois après quelques octets parasites (permis dans le premier Ko).
            val debut = String(entete, 0, n, Charsets.ISO_8859_1)
            if (debut.indexOf("%PDF-") >= 0) return PDF
            return null
        }
    }
}
