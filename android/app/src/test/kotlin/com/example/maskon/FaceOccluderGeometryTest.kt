package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class FaceOccluderGeometryTest {
    @Test
    fun `canonical face occluder mirrors MediaPipe landmark and triangle counts`() {
        val geometry = FaceOccluderGeometry.fromCanonicalFace()

        assertEquals(MediaPipeCanonicalFace.LANDMARK_COUNT, geometry.vertexCount)
        assertEquals(MediaPipeCanonicalFace.TRIANGLES.size, geometry.indexCount)
        assertEquals(MediaPipeCanonicalFace.LANDMARK_COUNT * 3, geometry.positions.size)
        assertTrue(geometry.indices.all { index ->
            val unsignedIndex = index.toInt() and 0xFFFF
            unsignedIndex in 0 until MediaPipeCanonicalFace.LANDMARK_COUNT
        })
    }

    @Test
    fun `canonical face occluder exposes nonzero finite bounds`() {
        val geometry = FaceOccluderGeometry.fromCanonicalFace()

        assertTrue(geometry.center.isFinite())
        assertTrue(geometry.halfExtent.isFinite())
        assertTrue(geometry.halfExtent.x > 0.0)
        assertTrue(geometry.halfExtent.y > 0.0)
        assertTrue(geometry.halfExtent.z > 0.0)
    }
}
