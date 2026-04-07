package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CaptureGeometryTest {
    @Test
    fun `preview geometry swaps portrait display dimensions from landscape buffer`() {
        val geometry = CaptureGeometry.preview(
            sourceWidth = 1440,
            sourceHeight = 1080,
            rotationDegrees = 90,
            isFrontCamera = true,
        )

        assertEquals(1440, geometry.bufferWidth)
        assertEquals(1080, geometry.bufferHeight)
        assertEquals(1080, geometry.displayWidth)
        assertEquals(1440, geometry.displayHeight)
        assertEquals(90, geometry.rotationDegrees)
        assertTrue(geometry.isMirrored)
    }

    @Test
    fun `preview geometry keeps landscape dimensions without right angle rotation`() {
        val geometry = CaptureGeometry.preview(
            sourceWidth = 1920,
            sourceHeight = 1080,
            rotationDegrees = 0,
            isFrontCamera = false,
        )

        assertEquals(1920, geometry.displayWidth)
        assertEquals(1080, geometry.displayHeight)
        assertFalse(geometry.isMirrored)
    }

    @Test
    fun `still export uses upright portrait crop`() {
        val preview = CaptureGeometry.preview(
            sourceWidth = 1440,
            sourceHeight = 1080,
            rotationDegrees = 90,
            isFrontCamera = true,
        )

        val export = CaptureGeometry.still(
            preview = preview,
            targetAspectRatio = 3.0 / 4.0,
        )

        assertEquals(1080, export.outputWidth)
        assertEquals(1440, export.outputHeight)
        assertEquals(0, export.crop.left)
        assertEquals(0, export.crop.top)
        assertEquals(0f, export.normalizedCrop.left)
        assertEquals(1f, export.normalizedCrop.bottom)
    }

    @Test
    fun `recording export keeps preview crop but forces even dimensions`() {
        val preview = CaptureGeometry.preview(
            sourceWidth = 1440,
            sourceHeight = 1080,
            rotationDegrees = 0,
            isFrontCamera = false,
        )

        val export = CaptureGeometry.recording(
            preview = preview,
            targetAspectRatio = 9.0 / 16.0,
        )

        assertEquals(606, export.outputWidth)
        assertEquals(1080, export.outputHeight)
        assertEquals(416, export.crop.left)
        assertEquals(0, export.crop.top)
        assertEquals(416f / 1440f, export.normalizedCrop.left)
        assertEquals((416f + 606f) / 1440f, export.normalizedCrop.right)
    }

    @Test
    fun `full portrait export keeps display space identity transform`() {
        val preview = CaptureGeometry.preview(
            sourceWidth = 1440,
            sourceHeight = 1080,
            rotationDegrees = 90,
            isFrontCamera = true,
        )

        val export = CaptureGeometry.still(
            preview = preview,
            targetAspectRatio = 3.0 / 4.0,
        )

        assertUv(export.uvTransform(), 0f, 0f, 0f, 0f)
        assertUv(export.uvTransform(), 1f, 0f, 1f, 0f)
        assertUv(export.uvTransform(), 0f, 1f, 0f, 1f)
        assertUv(export.uvTransform(), 1f, 1f, 1f, 1f)
    }

    @Test
    fun `square portrait export only crops centered display space`() {
        val preview = CaptureGeometry.preview(
            sourceWidth = 1440,
            sourceHeight = 1080,
            rotationDegrees = 90,
            isFrontCamera = true,
        )

        val export = CaptureGeometry.still(
            preview = preview,
            targetAspectRatio = 1.0,
        )

        assertEquals(0, export.crop.left)
        assertEquals(180, export.crop.top)
        assertEquals(1080, export.outputWidth)
        assertEquals(1080, export.outputHeight)
        assertUv(export.uvTransform(), 0f, 0f, 0f, 180f / 1440f)
        assertUv(export.uvTransform(), 1f, 1f, 1f, (180f + 1080f) / 1440f)
    }

    private fun assertUv(
        transform: FloatArray,
        u: Float,
        v: Float,
        expectedU: Float,
        expectedV: Float,
    ) {
        val (mappedU, mappedV) = CaptureGeometry.mapUvPoint(transform, u, v)
        assertEquals(expectedU, mappedU, 0.0001f)
        assertEquals(expectedV, mappedV, 0.0001f)
    }
}
