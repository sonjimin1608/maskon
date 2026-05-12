package com.maskon.maskon_core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import kotlin.io.path.createTempDirectory

class FacePatchBundleWriterTest {
    @Test
    fun buildUvsAppendsMidpointSubdivisionUvs() {
        val landmarks = List(FacePatchBundleWriter.BASE_VERTEX_COUNT) { index ->
            (index / 1000f) to (index / 2000f)
        }
        val uvs = FacePatchBundleWriter.buildUvs(
            landmarks = landmarks,
            parentPairs = intArrayOf(0, 2, 1, 3),
        )

        assertEquals((FacePatchBundleWriter.BASE_VERTEX_COUNT + 2) * 2, uvs.size)
        assertEquals(0f, uvs[0], 0.00001f)
        assertEquals(1f, uvs[1], 0.00001f)
        val firstSub = FacePatchBundleWriter.BASE_VERTEX_COUNT * 2
        assertEquals((uvs[0] + uvs[4]) * 0.5f, uvs[firstSub], 0.00001f)
        assertEquals((uvs[1] + uvs[5]) * 0.5f, uvs[firstSub + 1], 0.00001f)
    }

    @Test
    fun writeManifestIncludesFacePatchOnlyRuntimeFiles() {
        val dir = createTempDirectory(prefix = "maskon_face_patch_writer_").toFile()
        try {
            for (name in listOf(
                "mask.rig.json",
                "mask.face.jpg",
                "mask.indices.bin",
                "mask.uvs.bin",
                "mask.parent_map.bin",
                "canonical_unlit.filamat",
            )) {
                File(dir, name).writeText(name)
            }
            val manifest = File(dir, "mask.bundle.json")
            FacePatchBundleWriter.writeManifest(manifest, "local_123", dir)

            val text = manifest.readText()
            assertTrue(text.contains("\"maskId\": \"local_123\""))
            assertTrue(text.contains("\"morphQuality\": \"face_patch_only_glb_hidden\""))
            assertTrue(text.contains("\"mask.face.jpg\""))
            assertTrue(!text.contains("mask.glb"))
        } finally {
            dir.deleteRecursively()
        }
    }
}
