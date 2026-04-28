package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Test

class CaptureCropTest {
    @Test
    fun `square crop stays centered`() {
        val crop = CaptureCrop.centered(
            width = 1080,
            height = 1920,
            targetAspectRatio = 1.0,
        )

        assertEquals(1080, crop.width)
        assertEquals(1080, crop.height)
        assertEquals(0, crop.left)
        assertEquals(420, crop.top)
    }

    @Test
    fun `three four crop stays centered`() {
        val crop = CaptureCrop.centered(
            width = 1080,
            height = 1920,
            targetAspectRatio = 3.0 / 4.0,
        )

        assertEquals(1080, crop.width)
        assertEquals(1440, crop.height)
        assertEquals(0, crop.left)
        assertEquals(240, crop.top)
    }

    @Test
    fun `nine sixteen crop stays centered`() {
        val crop = CaptureCrop.centered(
            width = 1440,
            height = 1080,
            targetAspectRatio = 9.0 / 16.0,
        )

        assertEquals(607, crop.width)
        assertEquals(1080, crop.height)
        assertEquals(416, crop.left)
        assertEquals(0, crop.top)
    }

    @Test
    fun `full ratio keeps the original frame`() {
        val crop = CaptureCrop.centered(
            width = 1080,
            height = 1920,
            targetAspectRatio = 1080.0 / 1920.0,
        )

        assertEquals(1080, crop.width)
        assertEquals(1920, crop.height)
        assertEquals(0, crop.left)
        assertEquals(0, crop.top)
    }

    @Test
    fun `even sized crop keeps video dimensions encoder safe`() {
        val crop = CaptureCrop.centered(
            width = 1440,
            height = 1080,
            targetAspectRatio = 9.0 / 16.0,
        ).evenSizedWithin(
            sourceWidth = 1440,
            sourceHeight = 1080,
        )

        assertEquals(606, crop.width)
        assertEquals(1080, crop.height)
        assertEquals(416, crop.left)
        assertEquals(0, crop.top)
    }
}
