package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class MediaPipeCanonicalFaceTest {
    @Test
    fun `canonical face contains 468 landmarks`() {
        assertEquals(MediaPipeCanonicalFace.LANDMARK_COUNT, MediaPipeCanonicalFace.LANDMARKS.size)
    }

    @Test
    fun `canonical topology indices stay within 468 landmark range`() {
        assertTrue(MediaPipeCanonicalFace.TRIANGLES.isNotEmpty())
        MediaPipeCanonicalFace.TRIANGLES.forEach { index ->
            assertTrue(index in 0 until MediaPipeCanonicalFace.LANDMARK_COUNT)
        }
    }
}
