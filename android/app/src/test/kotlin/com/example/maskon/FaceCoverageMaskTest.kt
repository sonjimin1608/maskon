package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FaceCoverageMaskTest {
    @Test
    fun `rasterizer fills triangle interior and leaves outside empty`() {
        val frame = frameForTriangle(
            worldPoints = listOf(
                Vec3(-0.30, -0.20, 0.0),
                Vec3(0.30, -0.20, 0.0),
                Vec3(0.0, 0.35, 0.0),
            ),
            isFrontCamera = false,
        )

        val mask = FaceCoverageMaskRasterizer.build(
            frame = frame,
            triangleIndices = intArrayOf(0, 1, 2),
            outputWidth = 64,
            outputHeight = 64,
        )

        assertNotNull(mask)
        mask!!
        assertTrue(mask[32, 30] > 0)
        assertEquals(0, mask[2, 2])
        assertEquals(0, mask[61, 60])
    }

    @Test
    fun `front camera coverage mirrors x in the same direction as overlay projection`() {
        val worldPoints = listOf(
            Vec3(-0.70, -0.10, 0.0),
            Vec3(-0.30, -0.15, 0.0),
            Vec3(-0.45, 0.25, 0.0),
        )
        val backMask = FaceCoverageMaskRasterizer.build(
            frame = frameForTriangle(worldPoints, isFrontCamera = false),
            triangleIndices = intArrayOf(0, 1, 2),
            outputWidth = 64,
            outputHeight = 64,
        )
        val frontMask = FaceCoverageMaskRasterizer.build(
            frame = frameForTriangle(worldPoints, isFrontCamera = true),
            triangleIndices = intArrayOf(0, 1, 2),
            outputWidth = 64,
            outputHeight = 64,
        )

        assertNotNull(backMask)
        assertNotNull(frontMask)
        val backCentroidX = centroidX(requireNotNull(backMask))
        val frontCentroidX = centroidX(requireNotNull(frontMask))

        assertTrue(backCentroidX < 32.0)
        assertTrue(frontCentroidX > 32.0)
        assertEquals((63.0 - backCentroidX), frontCentroidX, 2.0)
    }

    private fun frameForTriangle(
        worldPoints: List<Vec3>,
        isFrontCamera: Boolean,
    ): FaceFrame {
        return FaceFrame(
            points = worldPoints.map(::worldToImage),
            analysisWidth = 1000,
            analysisHeight = 1000,
            previewWidth = 1000,
            previewHeight = 1000,
            rotation = 0,
            isFrontCamera = isFrontCamera,
            timestampNanos = 0L,
        )
    }

    private fun worldToImage(world: Vec3): Vec3 {
        return Vec3(
            x = ((world.x + 1.0) * 0.5) * 1000.0,
            y = ((1.0 - world.y) * 0.5) * 1000.0,
            z = -(world.z * 1000.0) * 0.5,
        )
    }

    private fun centroidX(mask: FaceCoverageMask): Double {
        var totalWeight = 0.0
        var weightedX = 0.0
        for (y in 0 until mask.height) {
            for (x in 0 until mask.width) {
                val value = mask[x, y].toDouble()
                if (value <= 0.0) continue
                weightedX += x * value
                totalWeight += value
            }
        }
        return weightedX / totalWeight.coerceAtLeast(1.0)
    }
}
