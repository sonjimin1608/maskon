package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MaskOverlayControllerTest {
    @Test
    fun `front camera fitted overlay mirrors anchor and outline x while keeping y`() {
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.0, 0.0, -42.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 8.0),
            scale = uniformScaleVec(1.0),
        )
        val backState = captureState(isFrontCamera = false, runtimeFaceMatrix = runtimeFaceMatrix)
        val frontState = captureState(isFrontCamera = true, runtimeFaceMatrix = runtimeFaceMatrix)

        val backAnchors = anchorsFromState(backState)
        val frontAnchors = anchorsFromState(frontState)
        val backOutline = outlineFromState(backState)
        val frontOutline = outlineFromState(frontState)

        assertMirrored(backAnchors.getValue("noseBridge"), frontAnchors.getValue("noseBridge"))
        assertMirrored(backAnchors.getValue("leftTemple"), frontAnchors.getValue("leftTemple"))
        assertMirrored(backAnchors.getValue("rightTemple"), frontAnchors.getValue("rightTemple"))
        assertMirrored(backOutline.getValue("left"), frontOutline.getValue("left"))
        assertMirrored(backOutline.getValue("right"), frontOutline.getValue("right"))
    }

    @Test
    fun `fitted overlay projects anchors and outline with pose model matrix projection`() {
        val rigProfile = createRigProfile()
        val controller = MaskOverlayController(rigProfile)
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.5, -0.3, -39.0),
            rotation = Quaternion.fromAxisAngle(Vec3(1.0, 0.0, 0.0), -7.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 12.0),
            scale = uniformScaleVec(0.95),
        )
        var payload: Map<String, Any>? = null
        controller.setDebugOptions(
            MaskDebugOptions(
                viewMode = MaskViewMode.FITTED,
                showAnchors = true,
            ),
        )
        controller.setDebugStateListener { state ->
            payload = state
        }
        controller.onTrackedFaceFrame(
            createTrackedFaceFrame(
                rigProfile = rigProfile,
                runtimeFaceMatrix = runtimeFaceMatrix,
                isFrontCamera = false,
            ),
        )

        val state = requireNotNull(payload)
        val anchors = anchorsFromState(state)
        val outline = outlineFromState(state)
        val projection = FaceProjectionFactory.create(
            previewGeometry = CaptureGeometry.preview(
                sourceWidth = 960,
                sourceHeight = 720,
                rotationDegrees = 0,
                isFrontCamera = false,
            ),
            calibration = null,
        )
        val pose = requireNotNull(
            FacePoseEstimator(rigProfile).estimate(
                createTrackedFaceFrame(
                    rigProfile = rigProfile,
                    runtimeFaceMatrix = runtimeFaceMatrix,
                    isFrontCamera = false,
                ),
            ),
        )

        val expectedNoseBridge = projection.projectCameraPoint(
            requireNotNull(pose.modelMatrix).transformPoint(rigProfile.fitAnchor("noseBridge").position),
        )
        val expectedOutlineRight = projection.projectCameraPoint(
            requireNotNull(pose.modelMatrix).transformPoint(rigProfile.fitOutline.right.position),
        )
        @Suppress("UNCHECKED_CAST")
        val scaleMetrics = state["scaleMetrics"] as Map<String, Any>

        assertNotNull(state["scaleMetrics"])
        assertFalse(state["backfaceCulling"] as Boolean)
        assertTrue(scaleMetrics.containsKey("outlineScale"))
        assertTrue(scaleMetrics.containsKey("edgeScales"))
        assertEquals(1.0, (scaleMetrics["outlineScale"] as Number).toDouble(), 1e-6)
        assertEquals(1.0, (scaleMetrics["widthCorrectionRatio"] as Number).toDouble(), 1e-6)
        assertEquals(1.0, (scaleMetrics["heightCorrectionRatio"] as Number).toDouble(), 1e-6)
        @Suppress("UNCHECKED_CAST")
        val edgeScales = scaleMetrics["edgeScales"] as Map<String, Any>
        assertEquals(1.0, (edgeScales["left"] as Number).toDouble(), 1e-6)
        assertEquals(1.0, (edgeScales["right"] as Number).toDouble(), 1e-6)
        assertEquals(1.0, (edgeScales["top"] as Number).toDouble(), 1e-6)
        assertEquals(1.0, (edgeScales["bottom"] as Number).toDouble(), 1e-6)
        assertEquals(expectedNoseBridge.x, anchors.getValue("noseBridge").x, 1e-5)
        assertEquals(expectedNoseBridge.y, anchors.getValue("noseBridge").y, 1e-5)
        assertEquals(expectedOutlineRight.x, outline.getValue("right").x, 1e-5)
        assertEquals(expectedOutlineRight.y, outline.getValue("right").y, 1e-5)
    }

    @Test
    fun `face occluder stays hidden while fitted pose tracks and holds`() {
        val rigProfile = createRigProfile()
        val controller = MaskOverlayController(
            rigProfile = rigProfile,
            maskDriver = RigidPoseDriver(rigProfile, maxHeldFrames = 1),
        )
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.0, 0.0, -40.0),
            rotation = Quaternion.identity(),
            scale = uniformScaleVec(1.0),
        )
        controller.setDebugOptions(MaskDebugOptions(viewMode = MaskViewMode.FITTED))
        controller.onTrackedFaceFrame(
            createTrackedFaceFrame(
                rigProfile = rigProfile,
                runtimeFaceMatrix = runtimeFaceMatrix,
                isFrontCamera = false,
            ),
        )
        val trackingState = controller.sceneStateForTesting()

        controller.onTrackedFaceFrame(null)
        val holdState = controller.sceneStateForTesting()
        controller.onTrackedFaceFrame(null)
        val lostState = controller.sceneStateForTesting()

        assertEquals(TrackingState.TRACKING, trackingState.pose.trackingState)
        assertFalse(trackingState.faceOccluder.active)
        assertEquals(TrackingState.LOST_HOLD, holdState.pose.trackingState)
        assertFalse(holdState.faceOccluder.active)
        assertEquals(TrackingState.LOST, lostState.pose.trackingState)
        assertFalse(lostState.faceOccluder.active)
    }

    private fun captureState(
        isFrontCamera: Boolean,
        runtimeFaceMatrix: Matrix4f,
    ): Map<String, Any> {
        val controller = MaskOverlayController(createRigProfile())
        var payload: Map<String, Any>? = null
        controller.setDebugOptions(
            MaskDebugOptions(
                viewMode = MaskViewMode.FITTED,
                showAnchors = true,
            ),
        )
        controller.setDebugStateListener { state ->
            payload = state
        }
        controller.onTrackedFaceFrame(
            createTrackedFaceFrame(
                rigProfile = createRigProfile(),
                runtimeFaceMatrix = runtimeFaceMatrix,
                isFrontCamera = isFrontCamera,
            ),
        )
        return requireNotNull(payload)
    }

    private fun createTrackedFaceFrame(
        rigProfile: MaskRigProfile,
        runtimeFaceMatrix: Matrix4f,
        isFrontCamera: Boolean,
    ): TrackedFaceFrame {
        val previewGeometry = CaptureGeometry.preview(
            sourceWidth = 960,
            sourceHeight = 720,
            rotationDegrees = 0,
            isFrontCamera = isFrontCamera,
        )
        return TrackedFaceFrame(
            timestampNanos = 16_000_000L,
            analysisWidth = 960,
            analysisHeight = 720,
            rotation = 0,
            isFrontCamera = isFrontCamera,
            previewGeometry = previewGeometry,
            projection = FaceProjectionFactory.create(previewGeometry, calibration = null),
            landmarks468 = List(MediaPipeCanonicalFace.LANDMARK_COUNT) { Vec3.ZERO },
            overlayLandmarks468 = List(MediaPipeCanonicalFace.LANDMARK_COUNT) { OverlayPoint(0.5, 0.5) },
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

    private fun anchorsFromState(state: Map<String, Any>): Map<String, AnchorPoint> {
        @Suppress("UNCHECKED_CAST")
        val anchors = state["anchors"] as List<Map<String, Any>>
        return anchors.associate { anchor ->
            val name = anchor["name"] as String
            name to AnchorPoint(
                x = (anchor["x"] as Number).toDouble(),
                y = (anchor["y"] as Number).toDouble(),
            )
        }
    }

    private fun outlineFromState(state: Map<String, Any>): Map<String, AnchorPoint> {
        @Suppress("UNCHECKED_CAST")
        val outline = state["outlinePoints"] as List<Map<String, Any>>
        return outline.associate { point ->
            val name = point["name"] as String
            name to AnchorPoint(
                x = (point["x"] as Number).toDouble(),
                y = (point["y"] as Number).toDouble(),
            )
        }
    }

    private fun assertMirrored(
        back: AnchorPoint,
        front: AnchorPoint,
    ) {
        assertEquals(1.0 - back.x, front.x, 1e-5)
        assertEquals(back.y, front.y, 1e-5)
    }
}

private data class AnchorPoint(
    val x: Double,
    val y: Double,
)
