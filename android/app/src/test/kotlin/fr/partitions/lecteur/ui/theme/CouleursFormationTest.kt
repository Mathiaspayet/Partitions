package fr.partitions.lecteur.ui.theme

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** Rejoue contrats/couleurs.json : la tablette et le site montrent exactement les mêmes teintes. */
class CouleursFormationTest {
    private val contrat = Json.parseToJsonElement(File(System.getProperty("partitions.contrats") ?: "../../contrats", "couleurs.json").readText()).jsonObject

    private fun hex(argb: Int): String {
        assertEquals("opaque", 0xFF, argb ushr 24)
        return "#%06X".format(argb and 0xFFFFFF)
    }

    @Test
    fun `tous les cas du contrat`() {
        val cas = contrat["cas"]!!.jsonArray.map { it.jsonObject }
        assertTrue(cas.size >= 30)
        for (c in cas) {
            val teintes = CouleursFormation.de(c["couleur"]!!.jsonPrimitive.contentOrNull)
            assertEquals(
                "cas « ${c["nom"]!!.jsonPrimitive.content} »",
                listOf("clair", "sombre", "sigle_sombre").map { c[it]!!.jsonPrimitive.content },
                listOf(teintes.clair, teintes.sombre, teintes.sigleSombre).map(::hex),
            )
        }
    }

    @Test
    fun `l'accent de l'appli est celui du contrat`() = assertEquals(contrat["accent_appli"]!!.jsonPrimitive.content, CouleursFormation.ACCENT_APPLI)
}
