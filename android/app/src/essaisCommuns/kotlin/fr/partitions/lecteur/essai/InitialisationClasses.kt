package fr.partitions.lecteur.essai

/**
 * Initialise des classes une à une, comme le ferait leur première utilisation : expressions régulières,
 * formats de date, tables et blocs `init` des `object`. Android refuse parfois ce que la JVM accepte
 * (« (?U) » dans une expression régulière) : l'appli tomberait à la première utilisation de la classe, même
 * si aucun test n'y passe. Lancé sur la JVM (InitialisationClassesTest) et sur un vrai Android
 * (InitialisationClassesReelTest).
 */
object InitialisationClasses {
    /** Les classes qui ne s'initialisent pas, avec la cause d'origine ; les vraies causes d'abord. */
    fun echecs(noms: Collection<String>, chargeur: ClassLoader): List<String> {
        val causes = ArrayList<String>()
        val suites = ArrayList<String>()
        for (nom in noms.sorted()) {
            try {
                Class.forName(nom, true, chargeur)
            } catch (e: Throwable) {
                val origine = generateSequence(e) { it.cause }.last()
                val lieu = origine.stackTrace.firstOrNull { it.className.startsWith("fr.partitions.") }
                // ExceptionInInitializerError : la classe elle-même. Le reste (« Could not initialize class … »)
                // est souvent la conséquence d'une autre, déjà en échec.
                (if (e is ExceptionInInitializerError) causes else suites) += "$nom : $origine${lieu?.let { " ($it)" }.orEmpty()}"
            }
        }
        return causes + suites
    }
}

/** Une classe qui ne s'initialise nulle part : vérifie qu'un échec est bien vu. */
object ClasseQuiEchoue {
    val valeur: Int = error("échec voulu")
}
