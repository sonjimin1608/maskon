package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class MaskDriverTest {
    @Test
    fun `reset clears learned estimator scale`() {
        val rigProfile = createRigProfile()
        val driver = RigidPoseDriver(rigProfile)
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.0, 0.0, -40.0),
            rotation = Quaternion.identity(),
            scale = uniformScaleVec(1.0),
        )
        val baseBounds = projectedOutlineBounds(
            rigProfile = rigProfile,
            modelMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix,
        )

        val learnedPose = driver.update(
            createTrackedFaceFrame(
                rigProfile = rigProfile,
                runtimeFaceMatrix = runtimeFaceMatrix,
                overlayLandmarks468 = overlayLandmarksAround(baseBounds.expandedBy(0.16)),
            ),
        )
        assertTrue(requireNotNull(learnedPose.fitDebug).finalScale > learnedPose.fitDebug!!.anchorScale)

        driver.reset()
        val neutralPose = driver.update(
            createTrackedFaceFrame(
                rigProfile = rigProfile,
                runtimeFaceMatrix = runtimeFaceMatrix,
                overlayLandmarks468 = invalidOverlayLandmarks(),
            ),
        )

        assertEquals(
            requireNotNull(neutralPose.fitDebug).anchorScale,
            neutralPose.fitDebug!!.finalScale,
            1e-6,
        )
    }

    private fun createTrackedFaceFrame(
        rigProfile: MaskRigProfile,
        runtimeFaceMatrix: Matrix4f,
        overlayLandmarks468: List<OverlayPoint>,
    ): TrackedFaceFrame {
        val previewGeometry = CaptureGeometry.preview(
            sourceWidth = 960,
            sourceHeight = 720,
            rotationDegrees = 0,
            isFrontCamera = false,
        )
        return TrackedFaceFrame(
            timestampNanos = 16_000_000L,
            analysisWidth = 960,
            analysisHeight = 720,
            rotation = 0,
            isFrontCamera = false,
            previewGeometry = previewGeometry,
            projection = FaceProjectionFactory.create(previewGeometry, calibration = null),
            landmarks468 = List(MediaPipeCanonicalFace.LANDMARK_COUNT) { Vec3.ZERO },
            overlayLandmarks468 = overlayLandmarks468,
            runtimeFaceMatrix = runtimeFaceMatrix,
        )
    }

    private fun createRigProfile(): MaskRigProfile {
        return MaskRigProfile(
            version = 2,
            assetPath = MaskChannels.defaultMaskAssetPath,
            canonicalTransform = MaskTransform(
                translation = Vec3.ZERO,
                rotationDegrees = Vec3.ZERO,
                scale = 1.0,
            ),
            canonicalAxes = MaskCanonicalAxes(
                right = Vec3(1.0, 0.0, 0.0),
                up = Vec3(0.0, 1.0, 0.0),
                front = Vec3(0.0, 0.0, 1.0),
            ),
            symmetryAxis = SymmetryAxis.X,
            fitAnchors = listOf(
                MaskAnchorVertex("forehead", 0, 0, MediaPipeCanonicalFace.LANDMARKS[10], 10),
                MaskAnchorVertex("noseBridge", 0, 1, MediaPipeCanonicalFace.LANDMARKS[168], 168),
                MaskAnchorVertex("chin", 0, 2, MediaPipeCanonicalFace.LANDMARKS[152], 152),
                MaskAnchorVertex("leftTemple", 0, 3, MediaPipeCanonicalFace.LANDMARKS[127], 127),
                MaskAnchorVertex("rightTemple", 0, 4, MediaPipeCanonicalFace.LANDMARKS[356], 356),
                MaskAnchorVertex("leftEyeOuter", 0, 5, MediaPipeCanonicalFace.LANDMARKS[33], 33),
                MaskAnchorVertex("rightEyeOuter", 0, 6, MediaPipeCanonicalFace.LANDMARKS[263], 263),
                MaskAnchorVertex("leftCheek", 0, 7, MediaPipeCanonicalFace.LANDMARKS[234], 234),
                MaskAnchorVertex("rightCheek", 0, 8, MediaPipeCanonicalFace.LANDMARKS[454], 454),
            ),
            fitOutline = FitOutline(
                top = MaskOutlineVertex("top", 0, 9, MediaPipeCanonicalFace.LANDMARKS[10]),
                bottom = MaskOutlineVertex("bottom", 0, 10, MediaPipeCanonicalFace.LANDMARKS[152]),
                left = MaskOutlineVertex("left", 0, 11, MediaPipeCanonicalFace.LANDMARKS[234]),
                right = MaskOutlineVertex("right", 0, 12, MediaPipeCanonicalFace.LANDMARKS[454]),
                widthWeight = 0.7,
                heightWeight = 0.3,
                minCorrectionRatio = 0.75,
                maxCorrectionRatio = 1.05,
            ),
            fitMetrics = FitMetrics(
                originAnchor = "noseBridge",
                eyeOuterWeight = 0.6,
                templeWeight = 0.6,
                verticalWeight = 0.4,
                placementOffset = Vec3.ZERO,
                scaleMultiplier = 1.0,
            ),
            renderProfile = RenderProfile(
                doubleSidedOverride = false,
                backfaceCulling = true,
                visiblePrimitives = setOf(0, 1),
            ),
            transferProfile = null,
            assetMetrics = AssetMetrics(
                primitiveCount = 2,
                bounds = AssetBounds(
                    min = Vec3(-8.0, -10.0, -10.0),
                    max = Vec3(8.0, 10.0, 10.0),
                ),
                centroid = Vec3.ZERO,
            ),
        )
    }

    private fun projectedOutlineBounds(
        rigProfile: MaskRigProfile,
        modelMatrix: Matrix4f,
    ): DriverTestBounds {
        val previewGeometry = CaptureGeometry.preview(
            sourceWidth = 960,
            sourceHeight = 720,
            rotationDegrees = 0,
            isFrontCamera = false,
        )
        val projection = FaceProjectionFactory.create(previewGeometry, calibration = null)
        val points = rigProfile.fitOutline.vertices.map { outlineVertex ->
            projection.projectCameraPoint(
                modelMatrix.transformPoint(outlineVertex.position),
            )
        }
        return DriverTestBounds(
            left = points.minOf { it.x },
            right = points.maxOf { it.x },
            top = points.minOf { it.y },
            bottom = points.maxOf { it.y },
        )
    }

    private fun overlayLandmarksAround(bounds: DriverTestBounds): List<OverlayPoint> {
        return List(MediaPipeCanonicalFace.LANDMARK_COUNT) { index ->
            when (index % 4) {
                0 -> OverlayPoint(bounds.left, bounds.top)
                1 -> OverlayPoint(bounds.right, bounds.top)
                2 -> OverlayPoint(bounds.right, bounds.bottom)
                else -> OverlayPoint(bounds.left, bounds.bottom)
            }
        }
    }

    private fun invalidOverlayLandmarks(): List<OverlayPoint> {
        return List(MediaPipeCanonicalFace.LANDMARK_COUNT) { OverlayPoint(0.5, 0.5) }
    }
}

private data class DriverTestBounds(
    val left: Double,
    val right: Double,
    val top: Double,
    val bottom: Double,
) {
    fun expandedBy(amount: Double): DriverTestBounds {
        return DriverTestBounds(
            left = left - amount,
            right = right + amount,
            top = top - amount,
            bottom = bottom + amount,
        )
    }
}
