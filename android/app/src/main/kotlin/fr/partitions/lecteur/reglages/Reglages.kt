package fr.partitions.lecteur.reglages

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.MutablePreferences
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import fr.partitions.noyau.modeles.JsonApi
import fr.partitions.noyau.navigation.ModePage
import fr.partitions.noyau.tournepage.ReglagesPedale
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

/**
 * Les réglages de la tablette, rangés dans DataStore (fichier `reglages.preferences_pb`).
 *
 * - [flux] : les réglages typés, qui se mettent à jour tout seuls ;
 * - [modifier] : change un ou plusieurs réglages d'un coup (`reglages.modifier { it.copy(...) }`) ;
 * - pour un réglage propre à un module, pas encore prévu ici : [fluxModule] / [ecrireModule] avec une
 *   clé préfixée par le nom du module (« tournepage.xxx »), sans toucher à ce fichier.
 *
 * `profilParDefaut` : le profil présélectionné tant que la personne n'a pas choisi (liseuse → EINK).
 */
class Reglages(
    private val magasin: DataStore<Preferences>,
    private val profilParDefaut: ProfilEcran = ProfilEcran.CLASSIQUE,
) {
    private object Cles {
        val PROFIL = stringPreferencesKey("profil_ecran")
        val PROFIL_CHOISI = booleanPreferencesKey("profil_ecran_choisi")
        val APPARENCE = stringPreferencesKey("apparence")
        val THEME = stringPreferencesKey("theme_lecture")
        val MODE_PAGE = stringPreferencesKey("mode_page")
        val AVANCE = intPreferencesKey("avance_pages")
        val PEDALE = stringPreferencesKey("pedale")
        val ZONES_ACTIVES = booleanPreferencesKey("zones_actives")
        val ZONES_LARGEUR = intPreferencesKey("zones_largeur")
        val ZONES_BALAYAGE = booleanPreferencesKey("zones_balayage")
        val PEDALE_SCENE = booleanPreferencesKey("pedale_seulement_en_scene")
        val GESTE_TETE = booleanPreferencesKey("geste_tete")
        val MINUTE = booleanPreferencesKey("tourne_minute")
        val VITESSE = intPreferencesKey("vitesse_minute")
        val STYLET = booleanPreferencesKey("stylet_seulement")
        val NETTOYAGE = intPreferencesKey("nettoyage_eink_pages")
        val SCENE = booleanPreferencesKey("mode_scene")
        val FILTRE = intPreferencesKey("filtre_ne_pas_deranger")
        val NPD_SCENE = booleanPreferencesKey("ne_pas_deranger_en_scene")
        val EPINGLAGE = booleanPreferencesKey("epinglage_en_scene")
        val PERIMETRE = stringPreferencesKey("perimetre")
        val AUTRE_COMPTE = booleanPreferencesKey("inclure_autre_compte")
        val EN_MOBILE = booleanPreferencesKey("telecharger_en_mobile")
        val ANNOTATIONS_AUTRE = booleanPreferencesKey("annotations_autre_compte")
        val APPAREIL_UUID = stringPreferencesKey("appareil_uuid")
        val APPAREIL_NOM = stringPreferencesKey("appareil_nom")
        val PREMIER_LANCEMENT = booleanPreferencesKey("premier_lancement_termine")
    }

    private inline fun <reified E : Enum<E>> enumOu(texte: String?, defaut: E): E =
        texte?.let { t -> enumValues<E>().firstOrNull { it.name == t } } ?: defaut

    private fun lire(p: Preferences): ReglagesAppareil {
        val d = ReglagesAppareil()
        return ReglagesAppareil(
            profilEcran = enumOu(p[Cles.PROFIL], profilParDefaut),
            profilEcranChoisi = p[Cles.PROFIL_CHOISI] ?: false,
            apparence = enumOu(p[Cles.APPARENCE], d.apparence),
            themeLecture = enumOu(p[Cles.THEME], d.themeLecture),
            modePage = ModePage(
                type = p[Cles.MODE_PAGE]?.takeIf { it in ModePage.MODES } ?: d.modePage.type,
                avance = (p[Cles.AVANCE] ?: d.modePage.avance).coerceIn(1, 2),
            ),
            pedale = p[Cles.PEDALE]?.let { runCatching { JsonApi.decodeFromString(ReglagesPedale.serializer(), it) }.getOrNull() } ?: d.pedale,
            zones = ZonesTactiles(
                actives = p[Cles.ZONES_ACTIVES] ?: d.zones.actives,
                largeurPourcent = (p[Cles.ZONES_LARGEUR] ?: d.zones.largeurPourcent).coerceIn(10, 50),
                balayage = p[Cles.ZONES_BALAYAGE] ?: d.zones.balayage,
            ),
            pedaleSeulementEnScene = p[Cles.PEDALE_SCENE] ?: d.pedaleSeulementEnScene,
            gesteTete = p[Cles.GESTE_TETE] ?: d.gesteTete,
            tourneMinute = p[Cles.MINUTE] ?: d.tourneMinute,
            vitesseMinutePourcent = (p[Cles.VITESSE] ?: d.vitesseMinutePourcent).coerceIn(50, 200),
            styletSeulement = p[Cles.STYLET] ?: d.styletSeulement,
            nettoyageEinkPages = (p[Cles.NETTOYAGE] ?: d.nettoyageEinkPages).coerceAtLeast(0),
            modeScene = p[Cles.SCENE] ?: d.modeScene,
            filtreNePasDeranger = p[Cles.FILTRE],
            nePasDerangerEnScene = p[Cles.NPD_SCENE] ?: d.nePasDerangerEnScene,
            epinglageEnScene = p[Cles.EPINGLAGE] ?: d.epinglageEnScene,
            perimetre = p[Cles.PERIMETRE] ?: d.perimetre,
            inclureAutreCompte = p[Cles.AUTRE_COMPTE] ?: d.inclureAutreCompte,
            telechargerEnMobile = p[Cles.EN_MOBILE] ?: d.telechargerEnMobile,
            annotationsAutreCompte = p[Cles.ANNOTATIONS_AUTRE] ?: d.annotationsAutreCompte,
            appareilUuid = p[Cles.APPAREIL_UUID],
            appareilNom = p[Cles.APPAREIL_NOM] ?: d.appareilNom,
            premierLancementTermine = p[Cles.PREMIER_LANCEMENT] ?: d.premierLancementTermine,
        )
    }

    private fun ecrire(p: MutablePreferences, r: ReglagesAppareil) {
        p[Cles.PROFIL] = r.profilEcran.name
        p[Cles.PROFIL_CHOISI] = r.profilEcranChoisi
        p[Cles.APPARENCE] = r.apparence.name
        p[Cles.THEME] = r.themeLecture.name
        p[Cles.MODE_PAGE] = r.modePage.type
        p[Cles.AVANCE] = r.modePage.avance
        p[Cles.PEDALE] = JsonApi.encodeToString(ReglagesPedale.serializer(), r.pedale)
        p[Cles.ZONES_ACTIVES] = r.zones.actives
        p[Cles.ZONES_LARGEUR] = r.zones.largeurPourcent
        p[Cles.ZONES_BALAYAGE] = r.zones.balayage
        p[Cles.PEDALE_SCENE] = r.pedaleSeulementEnScene
        p[Cles.GESTE_TETE] = r.gesteTete
        p[Cles.MINUTE] = r.tourneMinute
        p[Cles.VITESSE] = r.vitesseMinutePourcent
        p[Cles.STYLET] = r.styletSeulement
        p[Cles.NETTOYAGE] = r.nettoyageEinkPages
        p[Cles.SCENE] = r.modeScene
        if (r.filtreNePasDeranger != null) p[Cles.FILTRE] = r.filtreNePasDeranger else p.remove(Cles.FILTRE)
        p[Cles.NPD_SCENE] = r.nePasDerangerEnScene
        p[Cles.EPINGLAGE] = r.epinglageEnScene
        p[Cles.PERIMETRE] = r.perimetre
        p[Cles.AUTRE_COMPTE] = r.inclureAutreCompte
        p[Cles.EN_MOBILE] = r.telechargerEnMobile
        p[Cles.ANNOTATIONS_AUTRE] = r.annotationsAutreCompte
        if (r.appareilUuid != null) p[Cles.APPAREIL_UUID] = r.appareilUuid else p.remove(Cles.APPAREIL_UUID)
        p[Cles.APPAREIL_NOM] = r.appareilNom
        p[Cles.PREMIER_LANCEMENT] = r.premierLancementTermine
    }

    /** Les réglages, à jour. */
    val flux: Flow<ReglagesAppareil> = magasin.data.map { lire(it) }.distinctUntilChanged()

    /** Les réglages actuels (lecture ponctuelle). */
    suspend fun actuels(): ReglagesAppareil = flux.first()

    /** Change des réglages d'un coup, sans perdre une écriture faite en même temps ailleurs. */
    suspend fun modifier(transformation: (ReglagesAppareil) -> ReglagesAppareil): ReglagesAppareil {
        var resultat: ReglagesAppareil? = null
        magasin.edit { p ->
            val nouveaux = transformation(lire(p))
            ecrire(p, nouveaux)
            resultat = nouveaux
        }
        return resultat!!
    }

    // --- Réglages propres à un module (clé « module.nom ») ---

    private fun verifierCle(cle: String) = require(cle.contains('.')) { "Clé de réglage de module sans préfixe : $cle" }

    fun fluxModule(cle: String, defaut: String): Flow<String> {
        verifierCle(cle)
        val k = stringPreferencesKey(cle)
        return magasin.data.map { it[k] ?: defaut }.distinctUntilChanged()
    }

    suspend fun ecrireModule(cle: String, valeur: String?) {
        verifierCle(cle)
        val k = stringPreferencesKey(cle)
        magasin.edit { if (valeur == null) it.remove(k) else it[k] = valeur }
    }
}
