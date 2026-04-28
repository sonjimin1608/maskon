package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class MaskSkinToneExtractorTest {
    @Test
    fun `primitive ordering prefers anchor count then textured material`() {
        val primitives = listOf(
            SkinTonePrimitiveDescriptor(index = 0, materialIndex = 0, texCoordAccessors = emptyMap()),
            SkinTonePrimitiveDescriptor(index = 1, materialIndex = 1, texCoordAccessors = emptyMap()),
            SkinTonePrimitiveDescriptor(index = 2, materialIndex = 2, texCoordAccessors = emptyMap()),
        )
        val materials = listOf(
            SkinToneMaterialDescriptor(index = 0, hasBaseColorTexture = false, baseColorTexture = null, baseColorFactor = null),
            SkinToneMaterialDescriptor(index = 1, hasBaseColorTexture = false, baseColorTexture = null, baseColorFactor = null),
            SkinToneMaterialDescriptor(index = 2, hasBaseColorTexture = true, baseColorTexture = SkinToneTextureInfo(0, 0), baseColorFactor = null),
        )
        val fitAnchors = listOf(
            MaskAnchorVertex("leftTemple", 1, 0, Vec3.ZERO, 127),
            MaskAnchorVertex("rightTemple", 1, 1, Vec3.ZERO, 356),
            MaskAnchorVertex("leftCheek", 2, 2, Vec3.ZERO, 234),
            MaskAnchorVertex("rightCheek", 2, 3, Vec3.ZERO, 454),
            MaskAnchorVertex("chin", 0, 4, Vec3.ZERO, 152),
        )

        val ordered = SkinToneExtractionRules.prioritizedPrimitiveIndices(
            primitives = primitives,
            materials = materials,
            fitAnchors = fitAnchors,
        )

        assertEquals(listOf(2, 1, 0), ordered)
    }

    @Test
    fun `representative texture color uses per-channel median for opaque samples`() {
        val samples = listOf(
            RgbaColor(30, 20, 15, 255),
            RgbaColor(129, 77, 54, 255),
            RgbaColor(75, 46, 34, 255),
            RgbaColor(109, 69, 54, 255),
            RgbaColor(96, 58, 40, 255),
            RgbaColor(121, 70, 50, 255),
            RgbaColor(114, 68, 46, 255),
            RgbaColor(110, 67, 47, 255),
            RgbaColor(114, 70, 52, 255),
        )

        val color = requireNotNull(SkinToneExtractionRules.representativeTextureColor(samples))

        assertEquals(110.0 / 255.0, color.x, 1e-6)
        assertEquals(68.0 / 255.0, color.y, 1e-6)
        assertEquals(47.0 / 255.0, color.z, 1e-6)
    }

    @Test
    fun `candidate color falls back to base color factor when texture sampling fails`() {
        val baseColorFactor = Vec3(0.12, 0.34, 0.56)

        val color = SkinToneExtractionRules.candidateColor(
            textureSamples = emptyList(),
            baseColorFactor = baseColorFactor,
        )

        assertEquals(baseColorFactor, color)
    }

    @Test
    fun `candidate color returns null when neither texture samples nor base color factor exist`() {
        val color = SkinToneExtractionRules.candidateColor(
            textureSamples = emptyList(),
            baseColorFactor = null,
        )

        assertNull(color)
    }
}
