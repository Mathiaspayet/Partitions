package fr.partitions.lecteur.annotations

import android.graphics.PointF
import android.graphics.RectF
import android.os.Looper
import android.view.View
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import fr.partitions.lecteur.Conteneur
import fr.partitions.lecteur.commun.ActionLecture
import fr.partitions.lecteur.commun.CommandeLecture
import fr.partitions.lecteur.commun.OutilEncre
import fr.partitions.lecteur.commun.PageAffichee
import fr.partitions.lecteur.commun.Signalement
import fr.partitions.lecteur.commun.SaisieEncre
import fr.partitions.lecteur.commun.SourceCommande
import fr.partitions.lecteur.donnees.AnnotationLocale
import fr.partitions.lecteur.essai.ConteneurEssai
import fr.partitions.lecteur.essai.DonneesEssai
import fr.partitions.lecteur.essai.DonneesEssai.CAMILLE
import fr.partitions.lecteur.essai.DonneesEssai.RADETZKY_CLARINETTE
import fr.partitions.lecteur.essai.DonneesEssai.SACHA
import fr.partitions.lecteur.essai.DonneesEssai.uuid
import fr.partitions.lecteur.reglages.ProfilEcran
import fr.partitions.noyau.Contrats
import fr.partitions.noyau.geometrie.Point
import fr.partitions.noyau.geometrie.Taille
import fr.partitions.noyau.modeles.TypesObjet
import fr.partitions.noyau.synchro.LigneLocale
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.GlobalScope
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.add
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.security.MessageDigest
import java.time.Duration

/**
 * Le service des annotations sur les données d'essai : chaque écriture passe par l'API d'écriture
 * locale (version_locale qui monte, un objet par annotation), rien n'est écrit dans le PDF, seules
 * mes annotations bougent, annuler / rétablir, lasso, texte, symboles, liens, reprise d'une ancienne
 * version, et la coordination de la saisie au stylet.
 */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ServiceAnnotationsTest {
    private lateinit var essai: ConteneurEssai
    private val conteneur: Conteneur get() = essai.conteneur
    private lateinit var service: ServiceAnnotations
    private lateinit var page: PageAffichee

    @Before
    fun preparer() {
        essai = ConteneurEssai.creer()
        DonneesEssai.remplir(conteneur)
        service = ServiceAnnotations.de(conteneur)
        page = EssaiAnnotations.page(RADETZKY_CLARINETTE, "partie-essai.pdf", 0, Taille(1000.0, 1400.0))
    }

    @After
    fun fermer() = essai.fermer()

    private fun ligne(uuid: String): LigneLocale = conteneur.depot.ligne(uuid) ?: error("ligne $uuid absente")
    private fun dessin(uuid: String): JsonObject = ligne(uuid).donnees["donnees"]!!.jsonObject
    private fun ecran(u: Double, v: Double): PointF = page.versEcran(Point(u, v)).let { PointF(it.x.toFloat(), it.y.toFloat()) }
    private suspend fun annotations(): List<AnnotationLocale> = conteneur.bibliotheque.annotations(RADETZKY_CLARINETTE).first()

    private fun empreinte(f: File) = MessageDigest.getInstance("SHA-256").digest(f.readBytes()).joinToString("") { "%02x".format(it) }

    @Test
    fun `un trait au stylet est un objet synchronisable a moi, et le PDF n'est jamais touche`() = runBlocking {
        val pdf = File(Contrats.dossier, "pdf/partie-essai.pdf")
        val copie = conteneur.dossiers.pdf(DonneesEssai.PDF.getValue("partie-essai.pdf"))
        val avant = empreinte(copie)
        service.modifierChoix { it.copy(couleurStylo = "#9B2C2C", epaisseurStylo = 0.005) }
        val a = ecran(0.2, 0.6)
        val b = ecran(0.7, 0.62)
        val uuid = service.tracer(page, EssaiAnnotations.trait(a.x, a.y, b.x, b.y), OutilEncre.STYLO)
        assertNotNull(uuid)
        val l = ligne(uuid!!)
        assertEquals(TypesObjet.ANNOTATION, l.type)
        assertEquals("une écriture locale fait monter version_locale", 1L, l.versionLocale)
        assertTrue(l.enAttente)
        assertEquals(CAMILLE, l.donnees["utilisateur"]!!.jsonPrimitive.content)
        assertEquals(RADETZKY_CLARINETTE, l.donnees["partie"]!!.jsonPrimitive.content)
        assertEquals(0, l.donnees["page"]!!.jsonPrimitive.int)
        assertEquals("trait", l.donnees["type"]!!.jsonPrimitive.content)
        val d = l.donnees["donnees"]!!.jsonObject
        assertEquals("#9B2C2C", d["couleur"]!!.jsonPrimitive.content)
        assertEquals(0.005, d["epaisseur"]!!.jsonPrimitive.double, 1e-12)
        val points = d["points"]!!.jsonArray
        assertEquals(0.2, points.first().jsonArray[0].jsonPrimitive.double, 1e-3)
        assertEquals(0.6, points.first().jsonArray[1].jsonPrimitive.double, 1e-3)
        assertEquals(0.7, points.last().jsonArray[0].jsonPrimitive.double, 1e-3)
        // L'annotation est visible dans les lectures de l'interface, et le PDF n'a pas bougé.
        assertTrue(annotations().any { it.uuid == uuid && it.enAttente })
        assertEquals(avant, empreinte(copie))
        assertEquals(DonneesEssai.PDF.getValue("partie-essai.pdf"), empreinte(pdf))
        assertTrue(service.annulation.value.peutAnnuler)
    }

    @Test
    fun `surligneur - largeur constante et opacite 35 pour cent, couleurs ramenees au gris en e-ink`() = runBlocking {
        val a = ecran(0.1, 0.4)
        val b = ecran(0.8, 0.4)
        val uuid = service.tracer(page, EssaiAnnotations.trait(a.x, a.y, b.x, b.y), OutilEncre.SURLIGNEUR)!!
        val d = dessin(uuid)
        assertEquals("surligneur", ligne(uuid).donnees["type"]!!.jsonPrimitive.content)
        assertEquals(0.35, d["opacite"]!!.jsonPrimitive.double, 1e-9)
        assertEquals("#F2C200", d["couleur"]!!.jsonPrimitive.content)
        assertTrue(d["points"]!!.jsonArray.all { it.jsonArray[2].jsonPrimitive.double == 1.0 })

        conteneur.reglages.modifier { it.copy(profilEcran = ProfilEcran.EINK) }
        attendre { conteneur.reglagesActuels.value.profilEcran == ProfilEcran.EINK }
        service.modifierChoix { it.copy(couleurStylo = "#1F4E79") }
        val u2 = service.tracer(page, EssaiAnnotations.trait(a.x, a.y + 50, b.x, b.y + 50), OutilEncre.STYLO)!!
        assertEquals("e-ink : noir et gris seulement", "#000000", dessin(u2)["couleur"]!!.jsonPrimitive.content)
        val u3 = service.tracer(page, EssaiAnnotations.trait(a.x, a.y + 100, b.x, b.y + 100), OutilEncre.SURLIGNEUR)!!
        assertEquals("#555555", dessin(u3)["couleur"]!!.jsonPrimitive.content)
    }

    @Test
    fun `la gomme efface en entier mes annotations touchees, jamais celles de l'autre compte, et s'annule`() = runBlocking {
        val texte = uuid("annotation:camille-texte")
        val sacha = EssaiAnnotations.annotationRecue(
            conteneur, "sacha-clarinette", SACHA, RADETZKY_CLARINETTE, 0, "trait",
            buildJsonObject {
                put("points", buildJsonArray { add(buildJsonArray { add(0.05); add(0.32); add(1.0) }); add(buildJsonArray { add(0.6); add(0.32); add(1.0) }) })
                put("couleur", "#8E2C48"); put("epaisseur", 0.003); put("opacite", 1.0)
            },
        )
        val avantSacha = ligne(sacha)
        val n = service.gommer(page, listOf(ecran(0.10, 0.318), ecran(0.20, 0.318), ecran(0.30, 0.318)))
        assertEquals(1, n)
        val l = ligne(texte)
        assertTrue("supprimée (pierre tombale envoyée au NAS)", l.supprime)
        assertTrue(l.enAttente)
        assertEquals("l'annotation de Sacha ne bouge pas", avantSacha, ligne(sacha))
        assertFalse(ligne(uuid("annotation:camille-respiration")).supprime)

        // Annuler : le texte revient, sous un NOUVEL uuid (une annotation supprimée le reste sur le NAS).
        assertTrue(service.annuler())
        val revenu = annotations().single { it.type == "texte" && it.page == 0 }
        assertNotEquals(texte, revenu.uuid)
        assertEquals("Plus léger", revenu.dessin["texte"]!!.jsonPrimitive.content)
        assertEquals(CAMILLE, revenu.utilisateur)
        assertTrue(ligne(texte).supprime)
        // Rétablir : supprimé de nouveau.
        assertTrue(service.refaire())
        assertTrue(ligne(revenu.uuid).supprime)
        assertTrue(annotations().none { it.type == "texte" && it.page == 0 })
    }

    @Test
    fun `lasso, deplacement, suppression - seulement mes annotations, une entree Annuler par geste`() = runBlocking {
        val respiration = uuid("annotation:camille-respiration")
        val sacha = EssaiAnnotations.annotationRecue(
            conteneur, "sacha-symbole", SACHA, RADETZKY_CLARINETTE, 0, "symbole",
            buildJsonObject { put("x", 0.45); put("y", 0.2); put("symbole", "accent"); put("taille", 0.04); put("couleur", "#000000") },
        )
        val lasso = listOf(ecran(0.35, 0.12), ecran(0.55, 0.12), ecran(0.55, 0.26), ecran(0.35, 0.26))
        assertEquals("le symbole de Sacha, dans le lasso, n'est pas pris", 1, service.selectionnerLasso(page, lasso))
        assertEquals(setOf(respiration), service.selection.value!!.uuids)
        assertNotNull(service.empriseSelection(page, annotations()))

        assertEquals(1, service.deplacerSelection(page, 0.1, 0.05))
        val d = dessin(respiration)
        assertEquals(0.52, d["x"]!!.jsonPrimitive.double, 1e-9)
        assertEquals(0.23, d["y"]!!.jsonPrimitive.double, 1e-9)
        assertEquals("respiration", d["symbole"]!!.jsonPrimitive.content)
        assertEquals(1L, ligne(respiration).versionLocale)
        assertEquals(0.45, dessin(sacha)["x"]!!.jsonPrimitive.double, 1e-9)

        // Déplacement borné à la page (noyau).
        service.deplacerSelection(page, 5.0, 0.0)
        assertTrue(dessin(respiration)["x"]!!.jsonPrimitive.double <= 1.0)

        assertTrue(service.annuler())
        assertEquals(0.52, dessin(respiration)["x"]!!.jsonPrimitive.double, 1e-9)
        assertTrue(service.annuler())
        assertEquals(0.42, dessin(respiration)["x"]!!.jsonPrimitive.double, 1e-9)
        assertTrue(service.refaire())
        assertEquals(0.52, dessin(respiration)["x"]!!.jsonPrimitive.double, 1e-9)

        service.selectionnerLasso(page, lasso.map { PointF(it.x + (ecran(0.1, 0.0).x - ecran(0.0, 0.0).x), it.y + (ecran(0.0, 0.05).y - ecran(0.0, 0.0).y)) })
        assertEquals(1, service.supprimerSelection())
        assertTrue(ligne(respiration).supprime)
        assertNull(service.selection.value)
        assertFalse(ligne(sacha).supprime)
    }

    @Test
    fun `texte - poser, modifier, vider le supprime`() = runBlocking {
        val p = ecran(0.6, 0.7)
        service.choisirOutil(Outil.TEXTE)
        service.modifierChoix { it.copy(tailleTexte = 0.035, couleurTexte = "#2F6B3F") }
        service.demanderTexte(page, p.x, p.y, annotations(), CAMILLE)
        val d1 = service.demande.value as Demande.Texte
        assertNull(d1.uuid)
        assertEquals(0.6, d1.x, 1e-3)
        assertTrue("première ligne centrée sur le toucher", d1.y < 0.7)
        assertTrue(service.validerTexte(d1, "rit. poco a poco"))
        assertNull(service.demande.value)
        val cree = annotations().single { it.dessin["texte"]?.jsonPrimitive?.content == "rit. poco a poco" }
        assertEquals("#2F6B3F", cree.dessin["couleur"]!!.jsonPrimitive.content)
        assertEquals(0.035, cree.dessin["taille"]!!.jsonPrimitive.double, 1e-9)

        // Un toucher sur ce texte l'ouvre en modification.
        service.demanderTexte(page, p.x + 5, p.y, annotations(), CAMILLE)
        val d2 = service.demande.value as Demande.Texte
        assertEquals(cree.uuid, d2.uuid)
        assertTrue(service.validerTexte(d2, "rit."))
        assertEquals("rit.", dessin(cree.uuid)["texte"]!!.jsonPrimitive.content)
        assertEquals(2L, ligne(cree.uuid).versionLocale)

        service.demanderTexte(page, p.x + 5, p.y, annotations(), CAMILLE)
        assertTrue(service.validerTexte(service.demande.value as Demande.Texte, "   "))
        assertTrue(ligne(cree.uuid).supprime)
        // Le texte de Sacha (ou de quiconque) ne s'ouvre pas : nouveau texte.
        service.demanderTexte(page, p.x + 5, p.y, annotations(), "un-autre-compte")
        assertNull((service.demande.value as Demande.Texte).uuid)
        service.fermerDemande()
        assertNull(service.demande.value)
    }

    @Test
    fun `symbole pose au toucher avec le symbole, la taille et la couleur choisis`() = runBlocking {
        service.modifierChoix { it.copy(symbole = "point_orgue", tailleSymbole = 0.06, couleurSymbole = "#7A4FA0") }
        val p = ecran(0.33, 0.44)
        val uuid = service.poserSymbole(page, p.x, p.y)!!
        val d = dessin(uuid)
        assertEquals("point_orgue", d["symbole"]!!.jsonPrimitive.content)
        assertEquals(0.33, d["x"]!!.jsonPrimitive.double, 1e-3)
        assertEquals(0.44, d["y"]!!.jsonPrimitive.double, 1e-3)
        assertEquals(0.06, d["taille"]!!.jsonPrimitive.double, 1e-9)
        assertEquals("#7A4FA0", d["couleur"]!!.jsonPrimitive.content)
        assertEquals("symbole", ligne(uuid).donnees["type"]!!.jsonPrimitive.content)
    }

    @Test
    fun `lien de saut - rectangle, page et hauteur d'arrivee, libelle, puis le lecteur le trouve sous le doigt`() = runBlocking {
        val a = ecran(0.7, 0.8)
        val b = ecran(0.9, 0.86)
        service.demanderLien(page, RectF(a.x, a.y, b.x, b.y))
        val d = service.demande.value as Demande.Lien
        assertEquals(3, d.nbPages)
        assertEquals("depuis la première page, la page suivante est proposée", 1, d.ciblePage)
        assertEquals(0.7, d.x, 1e-3)
        assertEquals(0.2, d.largeur, 1e-3)
        assertTrue(service.validerLien(d, ciblePage = 1, cibleY = 0.35, libelle = " D.S. "))
        val liens = annotations().filter { it.type == "lien" }
        assertEquals(1, liens.size)
        val lien = liens.single()
        assertEquals(1, lien.dessin["cible_page"]!!.jsonPrimitive.int)
        assertEquals(0.35, lien.dessin["cible_y"]!!.jsonPrimitive.double, 1e-9)
        assertEquals("D.S.", lien.dessin["libelle"]!!.jsonPrimitive.content)

        val centre = ecran(0.8, 0.83)
        val touche = Liens.aLaPosition(annotations(), page, centre.x, centre.y, CAMILLE, autreCompte = false)
        assertEquals(LienTouche(lien.uuid, 1, 0.35, "D.S."), touche)
        assertNull(Liens.aLaPosition(annotations(), page, ecran(0.2, 0.2).x, ecran(0.2, 0.2).y, CAMILLE, false))
        assertNull("lien d'un autre compte caché", Liens.aLaPosition(annotations(), page, centre.x, centre.y, SACHA, autreCompte = false))
        assertNotNull(Liens.aLaPosition(annotations(), page, centre.x, centre.y, SACHA, autreCompte = true))

        service.modifierLien(page, lien)
        val d2 = service.demande.value as Demande.Lien
        assertEquals(lien.uuid, d2.uuid)
        assertTrue(service.validerLien(d2, ciblePage = 2, cibleY = 0.0, libelle = "Coda"))
        assertEquals(2, dessin(lien.uuid)["cible_page"]!!.jsonPrimitive.int)
        assertEquals("Coda", dessin(lien.uuid)["libelle"]!!.jsonPrimitive.content)
        service.modifierLien(page, annotations().single { it.type == "lien" })
        assertTrue(service.supprimerLien(service.demande.value as Demande.Lien))
        assertTrue(ligne(lien.uuid).supprime)
    }

    @OptIn(kotlinx.coroutines.DelicateCoroutinesApi::class)
    @Test
    fun `tablette pas encore appairee - rien n'est ecrit, un message dit quoi faire`() {
        val vide = ConteneurEssai.creer()
        try {
            val s = ServiceAnnotations.de(vide.conteneur)
            val messages = ArrayList<Signalement>()
            val ecoute = GlobalScope.launch(Dispatchers.Unconfined, start = CoroutineStart.UNDISPATCHED) {
                vide.conteneur.gardien.signalements.collect { messages.add(it) }
            }
            val r = runBlocking { s.tracer(page, EssaiAnnotations.trait(100f, 100f, 300f, 120f), OutilEncre.STYLO) }
            assertNull(r)
            assertEquals(0, vide.conteneur.base.annotations().compter())
            assertEquals(1, messages.size)
            assertTrue(messages.single().texte.startsWith("Annotation non enregistrée : la tablette n'est pas encore reliée au NAS."))
            ecoute.cancel()
        } finally {
            vide.fermer()
        }
    }

    @Test
    fun `nouvelle version d'une partie - reprendre mes annotations, celles hors des pages sont signalees`() = runBlocking {
        val nouvelle = uuid("partie:radetzky:clarinette-1:v2")
        val ancienne = ligne(RADETZKY_CLARINETTE)
        // La nouvelle version n'a que 2 pages ; l'ancienne pointe vers elle (remplacee_par).
        conteneur.depot.ecrire(
            ancienne.copy(
                uuid = nouvelle,
                donnees = JsonObject(
                    ancienne.donnees + mapOf(
                        "remplacee_par" to kotlinx.serialization.json.JsonNull,
                        "fichier" to JsonObject(ancienne.donnees["fichier"]!!.jsonObject + ("nb_pages" to JsonPrimitive(2))),
                    ),
                ),
            ),
        )
        conteneur.depot.ecrire(ancienne.copy(donnees = JsonObject(ancienne.donnees + ("remplacee_par" to JsonPrimitive(nouvelle)))))

        val r = service.aReprendre(nouvelle)
        assertNotNull(r)
        assertEquals(RADETZKY_CLARINETTE, r!!.ancienne)
        assertEquals("respiration, texte, trait, texte en attente", 4, r.nombre)
        assertEquals("le texte de la page 3 n'existe plus", 1, r.horsPages)

        val resultat = service.reprendre(nouvelle)
        assertEquals(ResultatReprise(3, 1), resultat)
        val copiees = conteneur.bibliotheque.annotations(nouvelle).first()
        assertEquals(3, copiees.size)
        val anciennes = annotations().filter { it.utilisateur == CAMILLE }
        for (c in copiees) {
            assertEquals(CAMILLE, c.utilisateur)
            assertTrue("nouvel uuid", anciennes.none { it.uuid == c.uuid })
            val source = anciennes.single { it.type == c.type && it.page == c.page }
            assertEquals("mêmes coordonnées", source.dessin, c.dessin)
            assertEquals(1L, ligne(c.uuid).versionLocale)
        }
        assertEquals("les annotations de l'ancienne version restent", 4, annotations().count { it.utilisateur == CAMILLE })
        assertNull("proposée une seule fois", service.aReprendre(nouvelle))
        assertEquals("faite", conteneur.reglages.fluxModule(ServiceAnnotations.cleReprise(nouvelle), "").first())

        // Une seule entrée « Annuler ».
        assertTrue(service.annuler())
        assertTrue(conteneur.bibliotheque.annotations(nouvelle).first().isEmpty())
    }

    /** Une nouvelle version (mêmes pages) de RADETZKY_CLARINETTE, qui porte mes 4 annotations. */
    private fun nouvelleVersion(): String {
        val nouvelle = uuid("partie:radetzky:clarinette-1:v2")
        val ancienne = ligne(RADETZKY_CLARINETTE)
        conteneur.depot.ecrire(ancienne.copy(uuid = nouvelle, donnees = JsonObject(ancienne.donnees + ("remplacee_par" to kotlinx.serialization.json.JsonNull))))
        conteneur.depot.ecrire(ancienne.copy(donnees = JsonObject(ancienne.donnees + ("remplacee_par" to JsonPrimitive(nouvelle)))))
        return nouvelle
    }

    /**
     * Feuilles doubles coupées par le NAS : la nouvelle version n'a pas les mêmes pages, les coordonnées de
     * l'ancienne n'y correspondent pas. Le NAS les transpose lui-même (§5.3) : la tablette ne propose rien.
     */
    @Test
    fun `nouvelle version aux pages coupees par le NAS - la tablette ne propose pas la reprise`() = runBlocking {
        val nouvelle = nouvelleVersion()
        assertNotNull("sans « decoupe », la reprise est proposée", service.aReprendre(nouvelle))
        val pages = kotlinx.serialization.json.Json.parseToJsonElement(
            """[{"rotation":0,"decoupe":{"page":0,"boite":[0,0,0.5,1]}},{"rotation":0,"decoupe":{"page":0,"boite":[0.5,0,1,1]}}]""",
        )
        val l = ligne(nouvelle)
        conteneur.depot.ecrire(l.copy(donnees = JsonObject(l.donnees + ("pages" to pages))))
        assertNull(service.aReprendre(nouvelle))
        assertNull("bandeau affiché avant l'arrivée de la fiche : rien n'est copié", service.reprendre(nouvelle))
        assertTrue(miennesSur(nouvelle).isEmpty())

        // Une version suivante, qui remplace la partie coupée : on ne remonte pas au-delà de la coupe.
        val suivante = uuid("partie:radetzky:clarinette-1:v3")
        val coupee = ligne(nouvelle)
        conteneur.depot.ecrire(coupee.copy(uuid = suivante, donnees = JsonObject(coupee.donnees + ("pages" to kotlinx.serialization.json.JsonArray(emptyList())))))
        conteneur.depot.ecrire(coupee.copy(donnees = JsonObject(coupee.donnees + ("remplacee_par" to JsonPrimitive(suivante)))))
        assertNull(service.aReprendre(suivante))
        unTrait(nouvelle)
        assertEquals("ce qui est écrit sur la version coupée se reprend", 1, service.aReprendre(suivante)!!.nombre)
        // Feuilles entières remises en premier : moins de pages que la version coupée, rien ne se correspond.
        val entiere = ligne(suivante)
        val fichier = JsonObject(entiere.donnees["fichier"]!!.jsonObject + ("nb_pages" to JsonPrimitive(1)))
        conteneur.depot.ecrire(entiere.copy(donnees = JsonObject(entiere.donnees + ("fichier" to fichier))))
        assertNull("une demi-page tomberait au mauvais endroit", service.aReprendre(suivante))
        assertNull(service.reprendre(suivante))
    }

    private suspend fun miennesSur(partie: String) = conteneur.bibliotheque.annotations(partie).first().filter { it.utilisateur == CAMILLE }

    @Test
    fun `reprise deja faite ailleurs (copies recues par la synchro) - rien n'est propose ni recopie`() = runBlocking {
        // La reprise a été faite sur le site ou sur l'autre appareil du compte : la synchro a tiré les
        // 4 copies sur la nouvelle version (acquittées, rien en attente). Le réglage local, lui, est vide.
        val nouvelle = nouvelleVersion()
        for (a in annotations().filter { it.utilisateur == CAMILLE }) {
            EssaiAnnotations.annotationRecue(conteneur, "copie-${a.uuid}", CAMILLE, nouvelle, a.page, a.type, a.dessin)
        }
        assertEquals(4, miennesSur(nouvelle).size)

        assertNull("§4.1 : pas de proposition quand la nouvelle version porte déjà mes annotations", service.aReprendre(nouvelle))
        // Même si le bandeau avait été affiché avant l'arrivée des copies : rien n'est recopié.
        assertEquals(ResultatReprise(0, 0), service.reprendre(nouvelle))
        assertEquals("aucun doublon", 4, miennesSur(nouvelle).size)
        assertEquals("rien de nouveau en attente d'envoi", 0, conteneur.bibliotheque.annotations(nouvelle).first().count { it.enAttente })
        assertFalse("rien à annuler", service.annulation.value.peutAnnuler)
        assertNull("plus jamais proposée", service.aReprendre(nouvelle))
    }

    /** Un trait à moi sur la première page de `partie` ; renvoie son uuid. */
    private suspend fun unTrait(partie: String): String? {
        val p = EssaiAnnotations.page(partie, "partie-essai.pdf", 0, Taille(1000.0, 1400.0))
        val a = p.versEcran(Point(0.2, 0.6))
        val b = p.versEcran(Point(0.7, 0.62))
        return service.tracer(p, EssaiAnnotations.trait(a.x.toFloat(), a.y.toFloat(), b.x.toFloat(), b.y.toFloat()), OutilEncre.STYLO)
    }

    @Test
    fun `j'ai deja annote la nouvelle version - pas de proposition`() = runBlocking {
        val nouvelle = nouvelleVersion()
        assertNotNull(unTrait(nouvelle))
        assertNull(service.aReprendre(nouvelle))
        assertEquals("rien n'est décidé pour autant", "", conteneur.reglages.fluxModule(ServiceAnnotations.cleReprise(nouvelle), "").first())
    }

    @Test
    fun `bandeau affiche, un trait, puis Reprendre - les annotations sont copiees et le trait est garde`() = runBlocking {
        val nouvelle = nouvelleVersion()
        assertEquals(4, service.aReprendre(nouvelle)!!.nombre)
        val trait = unTrait(nouvelle)!!
        assertEquals(ResultatReprise(4, 0), service.reprendre(nouvelle))
        val miennes = miennesSur(nouvelle)
        assertEquals(5, miennes.size)
        assertTrue("mon trait reste", miennes.any { it.uuid == trait })
        assertEquals("faite", conteneur.reglages.fluxModule(ServiceAnnotations.cleReprise(nouvelle), "").first())
        // « Annuler » défait la reprise d'un seul appui, pas le trait écrit avant ; un second appui, le trait.
        assertTrue(service.annuler())
        assertEquals(listOf(trait), miennesSur(nouvelle).map { it.uuid })
        assertTrue(service.annuler())
        assertTrue(miennesSur(nouvelle).isEmpty())
    }

    @Test
    fun `anciennes annotations effacees pendant que le bandeau est affiche - rien a reprendre, rien de retenu`() = runBlocking {
        val nouvelle = nouvelleVersion()
        assertNotNull(service.aReprendre(nouvelle))
        for (a in annotations().filter { it.utilisateur == CAMILLE }) conteneur.depot.ecrire(ligne(a.uuid).copy(supprime = true))
        assertNull(service.reprendre(nouvelle))
        assertEquals("", conteneur.reglages.fluxModule(ServiceAnnotations.cleReprise(nouvelle), "").first())
    }

    @Test
    fun `une annotation de l'autre compte sur la nouvelle version n'empeche pas la reprise`() = runBlocking {
        val nouvelle = nouvelleVersion()
        EssaiAnnotations.annotationRecue(
            conteneur, "sacha-v2", SACHA, nouvelle, 0, "texte",
            buildJsonObject { put("x", 0.5); put("y", 0.9); put("texte", "Sacha"); put("taille", 0.03) },
        )
        val r = service.aReprendre(nouvelle)
        assertNotNull(r)
        assertEquals(4, r!!.nombre)
        assertEquals(ResultatReprise(4, 0), service.reprendre(nouvelle))
        assertEquals(4, miennesSur(nouvelle).size)
    }

    @Test
    fun `une annotation a moi supprimee (pierre tombale) sur la nouvelle version n'empeche pas la reprise`() = runBlocking {
        val nouvelle = nouvelleVersion()
        val u = EssaiAnnotations.annotationRecue(
            conteneur, "camille-v2-effacee", CAMILLE, nouvelle, 0, "texte",
            buildJsonObject { put("x", 0.5); put("y", 0.9); put("texte", "effacée"); put("taille", 0.03) },
        )
        conteneur.depot.ecrire(ligne(u).copy(supprime = true, revisionBase = 1001))
        assertTrue(miennesSur(nouvelle).isEmpty())
        val r = service.aReprendre(nouvelle)
        assertNotNull(r)
        assertEquals(4, r!!.nombre)
        assertEquals(ResultatReprise(4, 0), service.reprendre(nouvelle))
        assertEquals(4, miennesSur(nouvelle).size)
    }

    @Test
    fun `une partie sans ancienne version annotee - rien a reprendre, refus retenu`() = runBlocking {
        assertNull(service.aReprendre(RADETZKY_CLARINETTE))
        service.refuserReprise(RADETZKY_CLARINETTE)
        assertEquals("refusee", conteneur.reglages.fluxModule(ServiceAnnotations.cleReprise(RADETZKY_CLARINETTE), "").first())
    }

    @Test
    fun `saisie au stylet - active avec un outil d'ecriture, coupee avant un tourne-page, un menu, en scene`() {
        val vue = View(ApplicationProvider.getApplicationContext())
        val fausse = SaisieFactice()
        val cle = Any()
        val origine = PointF(0f, 120f)
        service.inscrire(cle, vue, page, origine, verrouille = false) { fausse }
        assertTrue(fausse.vue === vue)
        assertFalse("outil « lecture » : rien n'est actif", fausse.estActive)

        service.choisirOutil(Outil.STYLO)
        val zone = RectF(page.rectangleEcran).apply { offset(0f, 120f) }
        assertEquals(zone, fausse.zone)
        assertEquals(OutilEncre.STYLO, fausse.outil)
        service.declarerExclusion("barre", RectF(0f, 0f, 1000f, 200f))
        assertEquals(listOf(RectF(0f, 0f, 1000f, 200f)), fausse.exclusions)

        service.choisirOutil(Outil.SURLIGNEUR)
        assertEquals(OutilEncre.SURLIGNEUR, fausse.outil)
        service.choisirOutil(Outil.GOMME)
        assertFalse("gomme, lasso, texte… : touchers gérés par le calque", fausse.estActive)
        service.choisirOutil(Outil.STYLO)
        assertTrue(fausse.estActive)

        // Commande de page (pédale) : coupée tout de suite, reprise ensuite.
        assertTrue(conteneur.bus.emettre(CommandeLecture(ActionLecture.SUIVANTE, SourceCommande.PEDALE)))
        assertFalse(fausse.estActive)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(ServiceAnnotations.DELAI_REPRISE_MS + 50))
        assertTrue(fausse.estActive)

        // Menu par-dessus la page.
        service.menu("menu", true)
        assertFalse(fausse.estActive)
        service.menu("menu", false)
        assertTrue(fausse.estActive)

        // Un trait rendu par la saisie (pixels de la vue de l'écran) part sur la bonne page.
        val a = page.versEcran(Point(0.3, 0.5))
        val b = page.versEcran(Point(0.6, 0.5))
        fausse.tracer(EssaiAnnotations.trait(a.x.toFloat(), a.y.toFloat() + 120f, b.x.toFloat(), b.y.toFloat() + 120f))
        attendre { runBlocking { annotations().any { it.type == "trait" && it.page == 0 } } }
        val trait = runBlocking { annotations() }.single { it.type == "trait" && it.page == 0 }
        val premier = trait.dessin["points"]!!.jsonArray.first().jsonArray
        assertEquals(0.3, premier[0].jsonPrimitive.double, 2e-3)
        assertEquals(0.5, premier[1].jsonPrimitive.double, 2e-3)

        // Calque verrouillé : plus de saisie.
        service.inscrire(cle, vue, page, origine, verrouille = true) { fausse }
        assertFalse(fausse.estActive)
        service.inscrire(cle, vue, page, origine, verrouille = false) { fausse }
        assertTrue(fausse.estActive)

        // Entrée en scène : retour à la lecture, saisie coupée.
        runBlocking { conteneur.etatScene.entrer() }
        attendre { service.choix.value.outil == Outil.AUCUN }
        assertFalse(fausse.estActive)
        runBlocking { conteneur.etatScene.sortir() }

        service.desinscrire(cle)
        assertTrue(fausse.detachee)
        assertNull(service.saisieActuelle)
    }

    @Test
    fun `saisie coupee sans prevenir - elle repart au premier changement, meme si rien d'autre n'a change`() {
        val fausse = SaisieFactice()
        service.inscrire(Any(), View(ApplicationProvider.getApplicationContext()), page, PointF(0f, 0f), verrouille = false) { fausse }
        service.choisirOutil(Outil.STYLO)
        assertTrue(fausse.estActive)
        fausse.desactiver() // le SDK du stylet s'est arrêté de lui-même
        service.reevaluer()
        assertTrue("sinon plus aucun trait ne serait pris jusqu'au prochain changement d'outil", fausse.estActive)
    }

    @Test
    fun `calque retire au milieu d'un trait - la saisie est coupee tant que sa page est connue`() {
        val fausse = object : SaisieEncre by SaisieFactice() {
            lateinit var rappel: SaisieEncre.Rappel
            override var estActive = false
            override fun attacher(vue: View, rappel: SaisieEncre.Rappel) {
                this.rappel = rappel
            }
            override fun activer(zone: RectF, exclusions: List<RectF>, outil: OutilEncre) {
                estActive = true
            }
            override fun desactiver() {
                if (!estActive) return
                estActive = false
                val a = page.versEcran(Point(0.3, 0.8))
                val b = page.versEcran(Point(0.6, 0.8))
                rappel.traitTermine(EssaiAnnotations.trait(a.x.toFloat(), a.y.toFloat(), b.x.toFloat(), b.y.toFloat()), OutilEncre.STYLO)
            }
        }
        val cle = Any()
        service.inscrire(cle, View(ApplicationProvider.getApplicationContext()), page, PointF(0f, 0f), verrouille = false) { fausse }
        service.choisirOutil(Outil.STYLO)
        service.desinscrire(cle)
        attendre { runBlocking { annotations().any { it.type == "trait" && it.page == 0 } } }
    }

    @Test
    fun `un stylet vu une fois est retenu pour l'appareil - la paume est ecartee des l'ouverture suivante`() = runBlocking {
        val vue = View(ApplicationProvider.getApplicationContext())
        service.inscrire(Any(), vue, page, PointF(0f, 0f), verrouille = false) { SaisieFactice() }
        assertFalse(service.stylet.connu)
        service.stylet.vu(1_000)
        attendre { runBlocking { conteneur.reglages.fluxModule(ServiceAnnotations.CLE_STYLET, "").first() } == "oui" }
        val suivant = ServiceAnnotations(conteneur) // l'appli relancée
        assertFalse(suivant.stylet.connu)
        suivant.inscrire(Any(), vue, page, PointF(0f, 0f), verrouille = false) { SaisieFactice() }
        attendre { suivant.stylet.connu }
    }

    @Test
    fun `retour pendant l'ecriture - termine, sauf s'il vient d'un trait parti du bord`() {
        service.choisirOutil(Outil.GOMME)
        service.gesteVu(300f, auBord = true)
        assertFalse("on continue", service.retour())
        assertEquals(Outil.GOMME, service.choix.value.outil)
        // Android annule le trait dès le début du geste, mais n'envoie son « retour » qu'au lever du doigt :
        // une liaison lente partie du bord dure plus d'une seconde.
        for (duree in listOf(1_300L, 3_000L)) {
            service.gesteVu(300f, auBord = true)
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(duree))
            assertFalse("trait de $duree ms", service.retour())
            assertEquals(Outil.GOMME, service.choix.value.outil)
        }
        // Le même geste, longtemps avant : un vrai « retour ».
        service.gesteVu(300f, auBord = true)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(ServiceAnnotations.DELAI_RETOUR_VOLE_MS + 100))
        assertTrue(service.retour())
        assertEquals(Outil.AUCUN, service.choix.value.outil)
        service.choisirOutil(Outil.GOMME)
        service.gesteVu(300f)
        assertTrue("un geste au milieu de la page ne compte pas", service.retour())
    }
}
