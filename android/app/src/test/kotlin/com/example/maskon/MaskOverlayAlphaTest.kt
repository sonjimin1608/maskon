package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class MaskOverlayAlphaTest {
    @Test
    fun `interior mask alpha resolves to one`() {
        assertEquals(1.0, MaskOverlayAlpha.resolve(0.12), 1e-9)
        assertEquals(1.0, MaskOverlayAlpha.resolve(0.5), 1e-9)
        assertEquals(1.0, MaskOverlayAlpha.resolve(1.0), 1e-9)
    }

    @Test
    fun `empty background alpha stays zero`() {
        assertEquals(0.0, MaskOverlayAlpha.resolve(0.0), 1e-9)
    }

    @Test
    fun `very soft edge alpha stays between zero and one`() {
        val resolved = MaskOverlayAlpha.resolve(0.03)
        assertTrue(resolved > 0.0)
        assertTrue(resolved < 1.0)
    }
}
