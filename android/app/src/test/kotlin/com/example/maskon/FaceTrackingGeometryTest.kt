package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Test

class FaceTrackingGeometryTest {
    @Test
    fun `rotate image point to upright applies portrait 270 degree compensation`() {
        val rotated = UprightFrameSpace.rotateImagePointToUpright(
            x = 120.0,
            y = 80.0,
            inputWidth = 960,
            inputHeight = 720,
            rotationDegrees = 270,
        )

        assertEquals(80.0, rotated.x, 1e-6)
        assertEquals(840.0, rotated.y, 1e-6)
    }

    @Test
    fun `rotate image point to upright applies portrait 90 degree compensation`() {
        val rotated = UprightFrameSpace.rotateImagePointToUpright(
            x = 120.0,
            y = 80.0,
            inputWidth = 960,
            inputHeight = 720,
            rotationDegrees = 90,
        )

        assertEquals(640.0, rotated.x, 1e-6)
        assertEquals(120.0, rotated.y, 1e-6)
    }

    @Test
    fun `rotate runtime face matrix to upright pre-multiplies camera z rotation`() {
        val rawMatrix = Matrix4f.compose(
            translation = Vec3(2.0, 1.0, -30.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 15.0),
            scale = Vec3.ONE,
        )
        val corrected = UprightFrameSpace.rotateRuntimeFaceMatrixToUpright(
            runtimeFaceMatrix = rawMatrix,
            rotationDegrees = 270,
        )
        val expected = Matrix4f.compose(
            translation = Vec3.ZERO,
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), 90.0),
            scale = Vec3.ONE,
        ) * rawMatrix
        val samplePoint = Vec3(1.5, -0.4, 0.8)

        assertVecNear(
            expected = expected.transformPoint(samplePoint),
            actual = corrected.transformPoint(samplePoint),
            tolerance = 1e-5,
        )
    }

    @Test
    fun `projection solve reprojects runtime face matrix close to observed landmarks`() {
        val previewGeometry = CaptureGeometry.preview(
            sourceWidth = 960,
            sourceHeight = 720,
            rotationDegrees = 270,
            isFrontCamera = false,
        )
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.8, -0.4, -42.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 11.0) *
                Quaternion.fromAxisAngle(Vec3(1.0, 0.0, 0.0), -7.0),
            scale = Vec3.ONE,
        )
        val fallbackProjection = FaceProjectionFactory.create(
            previewGeometry = previewGeometry,
            calibration = null,
        )
        val uprightLandmarks = MediaPipeCanonicalFace.LANDMARKS.map { canonicalPoint ->
            val projected = fallbackProjection.projectCameraPoint(
                runtimeFaceMatrix.transformPoint(canonicalPoint),
            )
            OverlayPoint(
                x = projected.x * previewGeometry.displayWidth.toDouble(),
                y = projected.y * previewGeometry.displayHeight.toDouble(),
            )
        }

        val solvedProjection = FaceProjectionFactory.create(
            previewGeometry = previewGeometry,
            calibration = null,
            runtimeFaceMatrix = runtimeFaceMatrix,
            uprightLandmarkPixels = uprightLandmarks,
        )
        val sampleIndex = 168
        val expected = uprightLandmarks[sampleIndex]
        val actual = solvedProjection.projectCameraPoint(
            runtimeFaceMatrix.transformPoint(MediaPipeCanonicalFace.LANDMARKS[sampleIndex]),
        )

        assertEquals(expected.x, actual.x * previewGeometry.displayWidth.toDouble(), 1e-3)
        assertEquals(expected.y, actual.y * previewGeometry.displayHeight.toDouble(), 1e-3)
    }

    @Test
    fun `preview mapper center-crops analysis pixels into display pixels`() {
        val previewGeometry = PreviewGeometry(
            sourceWidth = 1280,
            sourceHeight = 720,
            displayWidth = 720,
            displayHeight = 720,
            rotationDegrees = 0,
            isMirrored = false,
        )

        val leftCropEdge = PreviewDisplayMapper.mapAnalysisPixelToDisplayPixel(
            point = OverlayPoint(280.0, 0.0),
            analysisWidth = 1280,
            analysisHeight = 720,
            previewGeometry = previewGeometry,
            mirrorX = false,
        )
        val mirroredLeftCropEdge = PreviewDisplayMapper.mapAnalysisPixelToDisplayPixel(
            point = OverlayPoint(280.0, 0.0),
            analysisWidth = 1280,
            analysisHeight = 720,
            previewGeometry = previewGeometry,
            mirrorX = true,
        )
        val center = PreviewDisplayMapper.mapAnalysisPixelToDisplayPixel(
            point = OverlayPoint(640.0, 360.0),
            analysisWidth = 1280,
            analysisHeight = 720,
            previewGeometry = previewGeometry,
            mirrorX = false,
        )

        assertEquals(0.0, leftCropEdge.x, 1e-6)
        assertEquals(0.0, leftCropEdge.y, 1e-6)
        assertEquals(720.0, mirroredLeftCropEdge.x, 1e-6)
        assertEquals(360.0, center.x, 1e-6)
        assertEquals(360.0, center.y, 1e-6)
    }

    @Test
    fun `projection solve reprojects display mapped landmarks when analysis and display sizes differ`() {
        val previewGeometry = PreviewGeometry(
            sourceWidth = 1280,
            sourceHeight = 720,
            displayWidth = 720,
            displayHeight = 720,
            rotationDegrees = 0,
            isMirrored = false,
        )
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.3, -0.2, -38.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 8.0),
            scale = Vec3.ONE,
        )
        val fallbackProjection = FaceProjectionFactory.create(
            previewGeometry = previewGeometry,
            calibration = null,
        )
        val analysisLandmarkPixels = MediaPipeCanonicalFace.LANDMARKS.map { canonicalPoint ->
            val projected = fallbackProjection.projectCameraPoint(
                runtimeFaceMatrix.transformPoint(canonicalPoint),
            )
            OverlayPoint(
                x = 280.0 + projected.x * previewGeometry.displayWidth.toDouble(),
                y = projected.y * previewGeometry.displayHeight.toDouble(),
            )
        }
        val displayLandmarkPixels = analysisLandmarkPixels.map { analysisPoint ->
            PreviewDisplayMapper.mapAnalysisPixelToDisplayPixel(
                point = analysisPoint,
                analysisWidth = 1280,
                analysisHeight = 720,
                previewGeometry = previewGeometry,
                mirrorX = false,
            )
        }

        val solvedProjection = FaceProjectionFactory.create(
            previewGeometry = previewGeometry,
            calibration = null,
            runtimeFaceMatrix = runtimeFaceMatrix,
            uprightLandmarkPixels = displayLandmarkPixels,
        )
        val sampleIndex = 168
        val expected = displayLandmarkPixels[sampleIndex]
        val actual = solvedProjection.projectCameraPoint(
            runtimeFaceMatrix.transformPoint(MediaPipeCanonicalFace.LANDMARKS[sampleIndex]),
        )

        assertEquals("faceSolve", solvedProjection.source)
        assertEquals(expected.x, actual.x * previewGeometry.displayWidth.toDouble(), 1e-3)
        assertEquals(expected.y, actual.y * previewGeometry.displayHeight.toDouble(), 1e-3)
    }

    private fun assertVecNear(
        expected: Vec3,
        actual: Vec3,
        tolerance: Double,
    ) {
        assertEquals(expected.x, actual.x, tolerance)
        assertEquals(expected.y, actual.y, tolerance)
        assertEquals(expected.z, actual.z, tolerance)
    }
}
