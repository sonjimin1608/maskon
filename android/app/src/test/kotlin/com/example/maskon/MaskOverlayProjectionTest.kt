package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Test

class MaskOverlayProjectionTest {
    @Test
    fun `project overlay mirrors x only when requested`() {
        val worldPoint = Vec3(0.30, 0.40, 0.0)

        val normal = projectOverlayPoint(worldPoint, mirrorX = false)
        val mirrored = projectOverlayPoint(worldPoint, mirrorX = true)

        assertEquals(0.65, normal.x, 1e-9)
        assertEquals(0.30, normal.y, 1e-9)
        assertEquals(0.35, mirrored.x, 1e-9)
        assertEquals(normal.y, mirrored.y, 1e-9)
    }
}
