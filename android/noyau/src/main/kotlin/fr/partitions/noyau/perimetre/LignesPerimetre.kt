package fr.partitions.noyau.perimetre

import fr.partitions.noyau.modeles.DonneesChoixPartie
import fr.partitions.noyau.modeles.DonneesFavori
import fr.partitions.noyau.modeles.DonneesInstrument
import fr.partitions.noyau.modeles.DonneesPartie
import fr.partitions.noyau.modeles.DonneesPupitre
import fr.partitions.noyau.modeles.DonneesRepertoire
import fr.partitions.noyau.modeles.DonneesSetlist
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.synchro.LigneLocale
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.time.LocalDate

/**
 * Construit les données du périmètre (§7.3) à partir des lignes locales de la synchro. Une ligne
 * illisible est sautée (elle ne bloque jamais le reste).
 */
object LignesPerimetre {
    private fun <T> lire(ligne: LigneLocale, serialiseur: KSerializer<T>): T? =
        runCatching { JsonApi.decodeFromJsonElement(serialiseur, ligne.donnees) }.getOrNull()

    private fun date(texte: String?): LocalDate? = texte?.let { runCatching { LocalDate.parse(it.take(10)) }.getOrNull() }

    fun depuis(lignes: Collection<LigneLocale>): Perimetre.Donnees {
        val parType = lignes.groupBy { it.type }
        fun de(type: String) = parType[type].orEmpty()

        val instruments = de(TypesObjet.INSTRUMENT).mapNotNull { l ->
            lire(l, DonneesInstrument.serializer())?.let {
                Correspondance.Instrument(l.uuid, it.transpositionDefaut, it.cleDefaut, it.ordre, it.nom, it.groupe, l.supprime)
            }
        }
        val partiesLues = de(TypesObjet.PARTIE).mapNotNull { l -> lire(l, DonneesPartie.serializer())?.let { l to it } }
        val parties = partiesLues.map { (l, p) ->
            Correspondance.Partie(
                l.uuid, p.oeuvre, p.type, p.instrument, p.transposition, p.cle, p.pupitre, p.ordre, p.remplaceePar, l.supprime, p.libelle, p.tonalite,
            )
        }
        val pupitres = de(TypesObjet.PUPITRE).mapNotNull { l ->
            lire(l, DonneesPupitre.serializer())?.let {
                Correspondance.Pupitre(l.uuid, it.ensemble, it.utilisateur, it.instrument, it.transposition, it.cle, it.pupitre, it.principal, l.supprime)
            }
        }
        val choix = de(TypesObjet.CHOIX_PARTIE).mapNotNull { l ->
            lire(l, DonneesChoixPartie.serializer())?.let { Correspondance.Choix(it.utilisateur, it.oeuvre, it.ensemble, it.partie, l.supprime) }
        }
        val repertoires = de(TypesObjet.REPERTOIRE).mapNotNull { l ->
            lire(l, DonneesRepertoire.serializer())?.let { Correspondance.Repertoire(it.ensemble, it.oeuvre, it.statut, l.supprime) }
        }
        val setlists = de(TypesObjet.SETLIST).mapNotNull { l ->
            lire(l, DonneesSetlist.serializer())?.let { s ->
                Perimetre.Setlist(l.uuid, s.ensemble, s.proprietaire, date(s.date), s.elements.filter { it.type == "oeuvre" }.mapNotNull { it.oeuvre }, l.supprime)
            }
        }
        val favoris = de(TypesObjet.FAVORI).mapNotNull { l ->
            lire(l, DonneesFavori.serializer())?.let { Perimetre.Favori(it.utilisateur, it.oeuvre, l.supprime) }
        }
        val annotations = de(TypesObjet.ANNOTATION).filter { !it.supprime }.mapNotNull { l ->
            val u = (l.donnees["utilisateur"] as? JsonPrimitive)?.contentOrNull
            val p = (l.donnees["partie"] as? JsonPrimitive)?.contentOrNull
            if (u != null && p != null) u to p else null
        }.toSet()
        return Perimetre.Donnees(
            correspondance = Correspondance.Donnees(instruments, parties, pupitres, choix, repertoires),
            fichiers = partiesLues.associate { (l, p) -> l.uuid to Perimetre.Fichier(p.fichier.sha256, p.fichier.taille) },
            setlists = setlists,
            favoris = favoris,
            annotations = annotations,
            utilisateurs = de(TypesObjet.UTILISATEUR).filter { !it.supprime }.map { it.uuid },
        )
    }
}
