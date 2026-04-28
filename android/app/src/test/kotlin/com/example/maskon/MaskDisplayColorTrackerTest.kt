package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class MaskDisplayColorTrackerTest {
    @Test
    fun `representative color ignores samples below alpha threshold`() {
        val samples = listOf(
            RgbaColor(30, 20, 10, 255),
            RgbaColor(40, 30, 20, 200),
            RgbaColor(220, 210, 200, 120),
        )

        val color = requireNotNull(MaskDisplayColorTracker.representativeColor(samples))

        assertEquals(40.0 / 255.0, color.x, 1e-6)
        assertEquals(30.0 / 255.0, color.y, 1e-6)
        assertEquals(20.0 / 255.0, color.z, 1e-6)
    }

    @Test
    fun `representative color uses per channel median so outliers do not dominate`() {
        val samples = listOf(
            RgbaColor(60, 44, 30, 255),
            RgbaColor(63, 46, 31, 255),
            RgbaColor(65, 47, 33, 255),
            RgbaColor(220, 210, 200, 255),
            RgbaColor(66, 48, 34, 255),
        )

        val color = requireNotNull(MaskDisplayColorTracker.representativeColor(samples))

        assertEquals(65.0 / 255.0, color.x, 1e-6)
        assertEquals(47.0 / 255.0, color.y, 1e-6)
        assertEquals(33.0 / 255.0, color.z, 1e-6)
    }

    @Test
    fun `resolve color smooths toward new candidate when previous value exists`() {
        val previous = Vec3(0.2, 0.3, 0.4)
        val samples = listOf(
            RgbaColor(204, 153, 102, 255),
            RgbaColor(204, 153, 102, 255),
            RgbaColor(204, 153, 102, 255),
        )

        val color = MaskDisplayColorTracker.resolveColor(
            samples = samples,
            previousColor = previous,
            fallbackColor = Vec3.ZERO,
        )

        assertEquals((0.2 * 0.85) + ((204.0 / 255.0) * 0.15), color.x, 1e-6)
        assertEquals((0.3 * 0.85) + ((153.0 / 255.0) * 0.15), color.y, 1e-6)
        assertEquals((0.4 * 0.85) + ((102.0 / 255.0) * 0.15), color.z, 1e-6)
    }

    @Test
    fun `tracked color adopts first valid candidate instead of biasing toward fallback`() {
        val samples = listOf(
            RgbaColor(150, 120, 90, 255),
            RgbaColor(150, 120, 90, 255),
            RgbaColor(150, 120, 90, 255),
        )

        val color = requireNotNull(
            MaskDisplayColorTracker.trackedColor(
                samples = samples,
                previousColor = null,
            ),
        )

        assertEquals(150.0 / 255.0, color.x, 1e-6)
        assertEquals(120.0 / 255.0, color.y, 1e-6)
        assertEquals(90.0 / 255.0, color.z, 1e-6)
    }

    @Test
    fun `resolve color keeps previous value when current frame has no valid mask samples`() {
        val previous = Vec3(0.31, 0.22, 0.13)

        val color = MaskDisplayColorTracker.resolveColor(
            samples = listOf(RgbaColor(200, 150, 100, 120)),
            previousColor = previous,
            fallbackColor = Vec3.ZERO,
        )

        assertEquals(previous, color)
    }

    @Test
    fun `tracked color stays unset before the first valid mask sample`() {
        val color = MaskDisplayColorTracker.trackedColor(
            samples = emptyList(),
            previousColor = null,
        )

        assertNull(color)
    }

    @Test
    fun `resolve color falls back before the first valid mask sample`() {
        val fallback = Vec3(0.12, 0.23, 0.34)

        val color = MaskDisplayColorTracker.resolveColor(
            samples = emptyList(),
            previousColor = null,
            fallbackColor = fallback,
        )

        assertEquals(fallback, color)
    }
}
