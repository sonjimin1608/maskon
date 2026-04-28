package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Test

class CaptureOrientationTest {
    @Test
    fun `ninety degree rotation swaps dimensions for upright capture`() {
        val upright = CaptureOrientation.upright(
            width = 1440,
            height = 1080,
            rotationDegrees = 90,
        )

        assertEquals(1080, upright.width)
        assertEquals(1440, upright.height)
        assertEquals(90, upright.rotationDegrees)
    }

    @Test
    fun `one eighty degree rotation keeps portrait dimensions`() {
        val upright = CaptureOrientation.upright(
            width = 1080,
            height = 1920,
            rotationDegrees = 180,
        )

        assertEquals(1080, upright.width)
        assertEquals(1920, upright.height)
        assertEquals(180, upright.rotationDegrees)
    }

    @Test
    fun `negative rotation normalizes to positive right angle`() {
        assertEquals(270, CaptureOrientation.normalizeRotation(-90))
    }

    @Test
    fun `square crop stays centered after upright conversion`() {
        val upright = CaptureOrientation.upright(
            width = 1440,
            height = 1080,
            rotationDegrees = 90,
        )
        val crop = CaptureCrop.centered(
            width = upright.width,
            height = upright.height,
            targetAspectRatio = 1.0,
        )

        assertEquals(1080, crop.width)
        assertEquals(1080, crop.height)
        assertEquals(0, crop.left)
        assertEquals(180, crop.top)
    }

    @Test
    fun `three four crop can fill upright portrait frame`() {
        val upright = CaptureOrientation.upright(
            width = 1440,
            height = 1080,
            rotationDegrees = 90,
        )
        val crop = CaptureCrop.centered(
            width = upright.width,
            height = upright.height,
            targetAspectRatio = 3.0 / 4.0,
        )

        assertEquals(1080, crop.width)
        assertEquals(1440, crop.height)
        assertEquals(0, crop.left)
        assertEquals(0, crop.top)
    }

    @Test
    fun `nine sixteen crop can fill upright portrait frame`() {
        val upright = CaptureOrientation.upright(
            width = 1920,
            height = 1080,
            rotationDegrees = 90,
        )
        val crop = CaptureCrop.centered(
            width = upright.width,
            height = upright.height,
            targetAspectRatio = 9.0 / 16.0,
        )

        assertEquals(1080, crop.width)
        assertEquals(1920, crop.height)
        assertEquals(0, crop.left)
        assertEquals(0, crop.top)
    }

    @Test
    fun `full crop keeps upright frame dimensions`() {
        val upright = CaptureOrientation.upright(
            width = 1440,
            height = 1080,
            rotationDegrees = 90,
        )
        val crop = CaptureCrop.centered(
            width = upright.width,
            height = upright.height,
            targetAspectRatio = upright.width.toDouble() / upright.height.toDouble(),
        )

        assertEquals(1080, crop.width)
        assertEquals(1440, crop.height)
        assertEquals(0, crop.left)
        assertEquals(0, crop.top)
    }
}
