package fr.partitions.lecteur.lecture



/**
 * Un cache « le moins récemment utilisé part d'abord » (LRU), borné en OCTETS (§12.5) : quand on
 * ajoute une image et que la somme dépasse [limiteOctets], les plus anciennes sont retirées.
 *
 * Deux protections :
 * - une valeur **épinglée** (celle qui est affichée à l'écran) n'est jamais retirée, même si la
 *   limite est dépassée : on ne doit jamais réutiliser une image pendant qu'on la montre ;
 * - les valeurs retirées vont dans une petite **réserve** ([reserveMax] éléments) où le rendu
 *   reprend une image déjà allouée au lieu d'en créer une neuve (« bitmaps réutilisés »).
 *
 * Générique (clé K, valeur V) pour être testé sans Android ; [taille] donne le poids d'une valeur.
 * Toutes les méthodes sont synchronisées : le fil de rendu écrit, l'écran lit.
 */
class CacheLru<K : Any, V : Any>(
    val limiteOctets: Long,
    private val taille: (V) -> Long,
    private val reserveMax: Int = 2,
) {
    // LinkedHashMap en ordre d'accès : le premier élément est le moins récemment utilisé.
    private val entrees = LinkedHashMap<K, V>(16, 0.75f, true)
    private val epingles = HashSet<K>()
    private val reserve = ArrayDeque<V>()
    private var occupe = 0L

    /** Octets occupés par les valeurs du cache (la réserve n'est pas comptée). */
    val octets: Long get() = synchronized(this) { occupe }

    val nombre: Int get() = synchronized(this) { entrees.size }

    fun contient(cle: K): Boolean = synchronized(this) { entrees.containsKey(cle) }

    /** La valeur, et elle devient la plus récente ; null si absente. */
    fun lire(cle: K): V? = synchronized(this) { entrees[cle] }

    /** Ajoute (ou remplace) une valeur, puis retire les plus anciennes au-delà de la limite. */
    fun mettre(cle: K, valeur: V) = synchronized(this) {
        entrees.put(cle, valeur)?.let { ancienne -> if (ancienne !== valeur) retirerValeur(ancienne) }
        occupe += taille(valeur)
        reduire()
    }

    /**
     * Remplace l'ensemble des clés épinglées (ce qui est à l'écran). Une clé qui n'est plus épinglée
     * redevient retirable ; la limite est réappliquée.
     */
    fun epingler(cles: Collection<K>) = synchronized(this) {
        epingles.clear()
        epingles.addAll(cles)
        reduire()
    }

    fun estEpinglee(cle: K): Boolean = synchronized(this) { cle in epingles }

    /** Une valeur de la réserve qui convient (`convient`), retirée de la réserve ; null sinon. */
    fun reprendre(convient: (V) -> Boolean): V? = synchronized(this) {
        val trouvee = reserve.firstOrNull(convient) ?: return null
        reserve.remove(trouvee)
        trouvee
    }

    /** Vide tout sauf ce qui est épinglé (mémoire basse, §12.5) ; la réserve aussi. */
    fun vider() = synchronized(this) {
        val iterateur = entrees.entries.iterator()
        while (iterateur.hasNext()) {
            val (cle, valeur) = iterateur.next()
            if (cle in epingles) continue
            iterateur.remove()
            occupe -= taille(valeur)
        }
        reserve.clear()
    }

    private fun retirerValeur(valeur: V) {
        occupe -= taille(valeur)
        if (reserveMax > 0) {
            reserve.addLast(valeur)
            while (reserve.size > reserveMax) reserve.removeFirst()
        }
    }

    private fun reduire() {
        if (occupe <= limiteOctets) return
        val iterateur = entrees.entries.iterator()
        while (occupe > limiteOctets && iterateur.hasNext()) {
            val (cle, valeur) = iterateur.next()
            if (cle in epingles) continue
            iterateur.remove()
            retirerValeur(valeur)
        }
    }
}
