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

    @Test
    fun `fitted projection mirrors x in projection layer for front camera`() {
        val backPreview = CaptureGeometry.preview(
            sourceWidth = 960,
            sourceHeight = 720,
            rotationDegrees = 0,
            isFrontCamera = false,
        )
        val frontPreview = CaptureGeometry.preview(
            sourceWidth = 960,
            sourceHeight = 720,
            rotationDegrees = 0,
            isFrontCamera = true,
        )
        val backProjection = FaceProjectionFactory.create(backPreview, calibration = null)
        val frontProjection = FaceProjectionFactory.create(frontPreview, calibration = null)
        val point = Vec3(2.0, 0.5, -30.0)

        val back = backProjection.projectCameraPoint(point)
        val front = frontProjection.projectCameraPoint(point)

        assertEquals(1.0 - back.x, front.x, 1e-6)
        assertEquals(back.y, front.y, 1e-6)
    }
}
