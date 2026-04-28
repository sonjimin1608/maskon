package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FacePoseEstimatorTest {
    @Test
    fun `bind matrix solver reprojects rig canonical anchors to mediapipe canonical points`() {
        val bindMatrix = Matrix4f.compose(
            translation = Vec3(4.0, -2.0, 8.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 18.0),
            scale = uniformScaleVec(1.35),
        )
        val canonicalIndices = listOf(10, 33, 152, 263, 356)
        val sourcePoints = canonicalIndices.map { index ->
            bindMatrix.inverseSimilarity().transformPoint(MediaPipeCanonicalFace.LANDMARKS[index])
        }
        val solved = FaceBindMatrixComputer.computeSimilarity(
            canonicalIndices.mapIndexed { pairIndex, landmarkIndex ->
                WeightedPointPair(
                    source = sourcePoints[pairIndex],
                    target = MediaPipeCanonicalFace.LANDMARKS[landmarkIndex],
                )
            },
        )

        canonicalIndices.forEachIndexed { pairIndex, landmarkIndex ->
            assertVecNear(
                expected = MediaPipeCanonicalFace.LANDMARKS[landmarkIndex],
                actual = solved.transformPoint(sourcePoints[pairIndex]),
                tolerance = 1e-2,
            )
        }
    }

    @Test
    fun `estimate composes runtime face matrix bind matrix and raw canonical transform when mesh already fits`() {
        val rigProfile = createRigProfile(
            canonicalTransform = MaskTransform(
                translation = Vec3(0.3, -0.4, 0.2),
                rotationDegrees = Vec3(8.0, -12.0, 5.0),
                scale = 0.45,
            ),
            bindMatrix = Matrix4f.compose(
                translation = Vec3(1.2, -0.7, 2.5),
                rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 24.0),
                scale = uniformScaleVec(1.15),
            ),
        )
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.8, -1.1, -38.0),
            rotation = Quaternion.fromAxisAngle(Vec3(1.0, 0.0, 0.0), -10.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 14.0),
            scale = uniformScaleVec(0.92),
        )

        val pose = FacePoseEstimator(rigProfile).estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = runtimeFaceMatrix,
            ),
        )

        assertNotNull(pose)
        pose!!
        val expectedModelMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        assertModelMatrixMatches(
            expected = expectedModelMatrix,
            actual = requireNotNull(pose.modelMatrix),
            rawPoints = listOf(
                rigProfile.fitAnchor("noseBridge").position,
                rigProfile.fitOutline.right.position,
                rigProfile.fitOutline.top.position,
            ),
        )
        assertNeutralDebug(
            fitDebug = requireNotNull(pose.fitDebug),
            expectedUniformScale = expectedModelMatrix.decomposeSimilarity().scale.averageComponent(),
        )
    }

    @Test
    fun `estimate applies fit metrics placement offset and scale multiplier in canonical space`() {
        val rigProfile = createRigProfile(
            canonicalTransform = MaskTransform(
                translation = Vec3(0.1, 0.2, -0.3),
                rotationDegrees = Vec3(-6.0, 9.0, 4.0),
                scale = 0.55,
            ),
            fitMetrics = FitMetrics(
                originAnchor = "noseBridge",
                eyeOuterWeight = 0.6,
                templeWeight = 0.6,
                verticalWeight = 0.4,
                placementOffset = Vec3(0.02, -0.03, 0.05),
                scaleMultiplier = 1.2,
            ),
        )
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(-0.4, 0.6, -41.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), -13.0) *
                Quaternion.fromAxisAngle(Vec3(1.0, 0.0, 0.0), 7.0),
            scale = uniformScaleVec(0.88),
        )

        val pose = FacePoseEstimator(rigProfile).estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = runtimeFaceMatrix,
            ),
        )

        assertNotNull(pose)
        pose!!
        val expectedModelMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        assertModelMatrixMatches(
            expected = expectedModelMatrix,
            actual = requireNotNull(pose.modelMatrix),
            rawPoints = listOf(
                rigProfile.fitOutline.top.position,
                rigProfile.fitOutline.bottom.position,
            ),
        )
        assertNeutralDebug(
            fitDebug = requireNotNull(pose.fitDebug),
            expectedUniformScale = expectedModelMatrix.decomposeSimilarity().scale.averageComponent(),
        )
    }

    @Test
    fun `estimate decompose values reconstruct fitted model matrix`() {
        val rigProfile = createRigProfile()
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(-0.5, 0.3, -42.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), -6.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 11.0),
            scale = uniformScaleVec(1.05),
        )

        val pose = FacePoseEstimator(rigProfile).estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = runtimeFaceMatrix,
            ),
        )

        assertNotNull(pose)
        pose!!
        val reconstructed = Matrix4f.compose(
            translation = pose.position,
            rotation = pose.rotation,
            scale = pose.scale,
        )
        assertModelMatrixMatches(
            expected = requireNotNull(pose.modelMatrix),
            actual = reconstructed,
            rawPoints = listOf(
                rigProfile.fitOutline.left.position,
                rigProfile.fitOutline.right.position,
                rigProfile.fitAnchor("noseBridge").position,
            ),
        )
    }

    @Test
    fun `estimate learns frontal cover scale from valid overlay bounds`() {
        val rigProfile = createRigProfile()
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.2, 0.0, -39.5),
            rotation = Quaternion.identity(),
            scale = uniformScaleVec(0.97),
        )
        val baseMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        val baseScale = baseMatrix.decomposeSimilarity().scale.averageComponent()
        val overlayLandmarks = overlayLandmarksAround(
            bounds = projectedOutlineBounds(
                rigProfile = rigProfile,
                modelMatrix = baseMatrix,
            ).expandedBy(0.18),
        )

        val pose = FacePoseEstimator(rigProfile).estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = runtimeFaceMatrix,
                overlayLandmarks468 = overlayLandmarks,
            ),
        )

        assertNotNull(pose)
        pose!!
        val debug = requireNotNull(pose.fitDebug)
        assertTrue(debug.finalScale > baseScale)
        assertTrue(debug.outlineScale!! > 1.0)
        assertTrue(debug.widthCorrectionRatio > 1.0)
        assertTrue(debug.heightCorrectionRatio > 1.0)
        assertTrue(requireNotNull(pose.modelMatrix).transformPoint(rigProfile.fitOutline.right.position).isFinite())
    }

    @Test
    fun `estimate reuses learned frontal scale during yaw without growing from yaw bounds`() {
        val rigProfile = createRigProfile()
        val estimator = FacePoseEstimator(rigProfile)
        val frontalRuntime = Matrix4f.compose(
            translation = Vec3(0.0, 0.0, -40.0),
            rotation = Quaternion.identity(),
            scale = uniformScaleVec(1.0),
        )
        val frontalBounds = projectedOutlineBounds(
            rigProfile = rigProfile,
            modelMatrix = frontalRuntime * rigProfile.rawToMediaPipeCanonicalMatrix,
        ).expandedBy(0.14)
        val frontalPose = estimator.estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = frontalRuntime,
                overlayLandmarks468 = overlayLandmarksAround(frontalBounds),
            ),
        )
        val learnedScale = requireNotNull(frontalPose).fitDebug!!.finalScale

        val yawRuntime = Matrix4f.compose(
            translation = Vec3(0.0, 0.0, -40.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 30.0),
            scale = uniformScaleVec(1.0),
        )
        val exaggeratedYawBounds = projectedOutlineBounds(
            rigProfile = rigProfile,
            modelMatrix = yawRuntime * rigProfile.rawToMediaPipeCanonicalMatrix,
        ).expandedBy(0.40)
        val yawPose = estimator.estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = yawRuntime,
                overlayLandmarks468 = overlayLandmarksAround(exaggeratedYawBounds),
            ),
        )

        assertNotNull(yawPose)
        assertEquals(learnedScale, yawPose!!.fitDebug!!.finalScale, 1e-5)
    }

    @Test
    fun `estimate does not cold start learned scale from yaw bounds`() {
        val rigProfile = createRigProfile()
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.0, 0.0, -40.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 35.0),
            scale = uniformScaleVec(1.0),
        )
        val baseModelMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        val baseScale = baseModelMatrix.decomposeSimilarity().scale.averageComponent()
        val yawBounds = projectedOutlineBounds(
            rigProfile = rigProfile,
            modelMatrix = baseModelMatrix,
        ).expandedBy(0.40)

        val pose = FacePoseEstimator(rigProfile).estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = runtimeFaceMatrix,
                overlayLandmarks468 = overlayLandmarksAround(yawBounds),
            ),
        )

        assertNotNull(pose)
        assertEquals(baseScale, pose!!.fitDebug!!.finalScale, 1e-5)
    }

    @Test
    fun `estimate applies bounded local translation toward shifted overlay center`() {
        val rigProfile = createRigProfile()
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.0, 0.0, -40.0),
            rotation = Quaternion.identity(),
            scale = uniformScaleVec(1.0),
        )
        val baseMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        val baseBounds = projectedOutlineBounds(
            rigProfile = rigProfile,
            modelMatrix = baseMatrix,
        )
        val shiftedBounds = baseBounds.shiftedBy(dx = 0.08, dy = -0.04).expandedBy(0.08)

        val pose = FacePoseEstimator(rigProfile).estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = runtimeFaceMatrix,
                overlayLandmarks468 = overlayLandmarksAround(shiftedBounds),
            ),
        )

        assertNotNull(pose)
        val adjustedBounds = projectedOutlineBounds(
            rigProfile = rigProfile,
            modelMatrix = requireNotNull(pose!!.modelMatrix),
        )
        assertTrue(adjustedBounds.centerX > baseBounds.centerX)
        assertTrue(adjustedBounds.centerY < baseBounds.centerY)
    }

    @Test
    fun `estimate applies nonnegative outward clearance from valid overlay bounds`() {
        val rigProfile = createRigProfile()
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.0, 0.0, -40.0),
            rotation = Quaternion.identity(),
            scale = uniformScaleVec(1.0),
        )
        val baseMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        val faceBounds = projectedOutlineBounds(
            rigProfile = rigProfile,
            modelMatrix = baseMatrix,
        ).expandedBy(0.08)

        val pose = FacePoseEstimator(rigProfile).estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = runtimeFaceMatrix,
                overlayLandmarks468 = overlayLandmarksAround(faceBounds),
            ),
        )

        assertNotNull(pose)
        val delta = originDeltaInRuntimeLocalSpace(
            rigProfile = rigProfile,
            runtimeFaceMatrix = runtimeFaceMatrix,
            baseModelMatrix = baseMatrix,
            finalModelMatrix = requireNotNull(pose!!.modelMatrix),
        )
        val maxClearance = mediaPipeOutlineWidth(rigProfile) * 0.006

        assertTrue(delta.z >= 0.0)
        assertTrue(delta.z > 0.0)
        assertTrue(delta.z <= maxClearance + 1e-6)
    }

    @Test
    fun `estimate keeps outward clearance stable during yaw`() {
        val rigProfile = createRigProfile()
        val frontalRuntime = Matrix4f.compose(
            translation = Vec3(0.0, 0.0, -40.0),
            rotation = Quaternion.identity(),
            scale = uniformScaleVec(1.0),
        )
        val yawRuntime = Matrix4f.compose(
            translation = Vec3(0.0, 0.0, -40.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 32.0),
            scale = uniformScaleVec(1.0),
        )
        val frontalBaseMatrix = frontalRuntime * rigProfile.rawToMediaPipeCanonicalMatrix
        val yawBaseMatrix = yawRuntime * rigProfile.rawToMediaPipeCanonicalMatrix
        val frontalBounds = projectedOutlineBounds(
            rigProfile = rigProfile,
            modelMatrix = frontalBaseMatrix,
        ).expandedBy(0.08)
        val yawBounds = projectedOutlineBounds(
            rigProfile = rigProfile,
            modelMatrix = yawBaseMatrix,
        ).expandedBy(0.08)
        val estimator = FacePoseEstimator(rigProfile)

        val frontalPose = estimator.estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = frontalRuntime,
                overlayLandmarks468 = overlayLandmarksAround(frontalBounds),
            ),
        )
        val yawPose = estimator.estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = yawRuntime,
                overlayLandmarks468 = overlayLandmarksAround(yawBounds),
            ),
        )

        assertNotNull(frontalPose)
        assertNotNull(yawPose)
        val frontalClearance = originDeltaInRuntimeLocalSpace(
            rigProfile = rigProfile,
            runtimeFaceMatrix = frontalRuntime,
            baseModelMatrix = frontalBaseMatrix,
            finalModelMatrix = requireNotNull(frontalPose!!.modelMatrix),
        ).z
        val yawClearance = originDeltaInRuntimeLocalSpace(
            rigProfile = rigProfile,
            runtimeFaceMatrix = yawRuntime,
            baseModelMatrix = yawBaseMatrix,
            finalModelMatrix = requireNotNull(yawPose!!.modelMatrix),
        ).z

        assertEquals(frontalClearance, yawClearance, 1e-5)
    }

    @Test
    fun `estimate keeps base model matrix on yawed runtime face matrix`() {
        val rigProfile = createRigProfile()
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.1, 0.0, -40.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 28.0),
            scale = uniformScaleVec(0.98),
        )

        val pose = FacePoseEstimator(rigProfile).estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = runtimeFaceMatrix,
            ),
        )

        assertNotNull(pose)
        pose!!
        val expectedModelMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        assertModelMatrixMatches(
            expected = expectedModelMatrix,
            actual = requireNotNull(pose.modelMatrix),
            rawPoints = listOf(
                rigProfile.fitAnchor("noseBridge").position,
                rigProfile.fitOutline.left.position,
                rigProfile.fitOutline.right.position,
            ),
        )
        assertNeutralDebug(
            fitDebug = requireNotNull(pose.fitDebug),
            expectedUniformScale = expectedModelMatrix.decomposeSimilarity().scale.averageComponent(),
        )
    }

    @Test
    fun `estimate keeps base model matrix on rolled runtime face matrix`() {
        val rigProfile = createRigProfile()
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.0, 0.1, -41.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), 26.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 8.0),
            scale = uniformScaleVec(0.98),
        )

        val pose = FacePoseEstimator(rigProfile).estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = runtimeFaceMatrix,
            ),
        )

        assertNotNull(pose)
        pose!!
        val expectedModelMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        assertModelMatrixMatches(
            expected = expectedModelMatrix,
            actual = requireNotNull(pose.modelMatrix),
            rawPoints = listOf(
                rigProfile.fitOutline.top.position,
                rigProfile.fitOutline.bottom.position,
                rigProfile.fitAnchor("noseBridge").position,
            ),
        )
        assertNeutralDebug(
            fitDebug = requireNotNull(pose.fitDebug),
            expectedUniformScale = expectedModelMatrix.decomposeSimilarity().scale.averageComponent(),
        )
    }

    @Test
    fun `estimate returns null when fewer than 468 landmarks are present`() {
        val pose = FacePoseEstimator(createRigProfile()).estimate(
            createTrackedFaceFrame(
                runtimeFaceMatrix = Matrix4f.identity(),
                landmarks468 = List(467) { Vec3.ZERO },
            ),
        )

        assertNull(pose)
    }

    private fun createTrackedFaceFrame(
        runtimeFaceMatrix: Matrix4f,
        landmarks468: List<Vec3>? = null,
        overlayLandmarks468: List<OverlayPoint>? = null,
        isFrontCamera: Boolean = false,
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
            landmarks468 = landmarks468 ?: List(MediaPipeCanonicalFace.LANDMARK_COUNT) { Vec3.ZERO },
            overlayLandmarks468 = overlayLandmarks468 ?: List(MediaPipeCanonicalFace.LANDMARK_COUNT) {
                OverlayPoint(0.5, 0.5)
            },
            runtimeFaceMatrix = runtimeFaceMatrix,
        )
    }

    private fun createRigProfile(
        canonicalTransform: MaskTransform = MaskTransform(
            translation = Vec3.ZERO,
            rotationDegrees = Vec3.ZERO,
            scale = 1.0,
        ),
        bindMatrix: Matrix4f = Matrix4f.identity(),
        fitMetrics: FitMetrics = FitMetrics(
            originAnchor = "noseBridge",
            eyeOuterWeight = 0.6,
            templeWeight = 0.6,
            verticalWeight = 0.4,
            placementOffset = Vec3.ZERO,
            scaleMultiplier = 1.0,
        ),
    ): MaskRigProfile {
        return MaskRigProfile(
            version = 2,
            assetPath = MaskChannels.defaultMaskAssetPath,
            canonicalTransform = canonicalTransform,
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
            fitMetrics = fitMetrics,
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
            mediaPipeCanonicalFromRigCanonicalMatrix = bindMatrix,
        )
    }

    private fun projectedOutlineBounds(
        rigProfile: MaskRigProfile,
        modelMatrix: Matrix4f,
    ): TestBounds {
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
        return TestBounds(
            left = points.minOf { it.x },
            right = points.maxOf { it.x },
            top = points.minOf { it.y },
            bottom = points.maxOf { it.y },
        )
    }

    private fun overlayLandmarksAround(bounds: TestBounds): List<OverlayPoint> {
        return List(MediaPipeCanonicalFace.LANDMARK_COUNT) { index ->
            when (index % 4) {
                0 -> OverlayPoint(bounds.left, bounds.top)
                1 -> OverlayPoint(bounds.right, bounds.top)
                2 -> OverlayPoint(bounds.right, bounds.bottom)
                else -> OverlayPoint(bounds.left, bounds.bottom)
            }
        }
    }

    private fun originDeltaInRuntimeLocalSpace(
        rigProfile: MaskRigProfile,
        runtimeFaceMatrix: Matrix4f,
        baseModelMatrix: Matrix4f,
        finalModelMatrix: Matrix4f,
    ): Vec3 {
        val origin = rigProfile.fitAnchor(rigProfile.fitMetrics.originAnchor).position
        val inverseRuntimeFaceMatrix = runtimeFaceMatrix.inverseSimilarity()
        return inverseRuntimeFaceMatrix.transformPoint(finalModelMatrix.transformPoint(origin)) -
            inverseRuntimeFaceMatrix.transformPoint(baseModelMatrix.transformPoint(origin))
    }

    private fun mediaPipeOutlineWidth(rigProfile: MaskRigProfile): Double {
        val left = rigProfile.rawToMediaPipeCanonicalMatrix.transformPoint(rigProfile.fitOutline.left.position)
        val right = rigProfile.rawToMediaPipeCanonicalMatrix.transformPoint(rigProfile.fitOutline.right.position)
        return (right - left).length()
    }

    private fun assertModelMatrixMatches(
        expected: Matrix4f,
        actual: Matrix4f,
        rawPoints: List<Vec3>,
    ) {
        rawPoints.forEach { rawPoint ->
            assertVecNear(
                expected = expected.transformPoint(rawPoint),
                actual = actual.transformPoint(rawPoint),
                tolerance = 1e-4,
            )
        }
    }

    private fun assertNeutralDebug(
        fitDebug: FaceFitDebug,
        expectedUniformScale: Double,
    ) {
        assertEquals(1.0, requireNotNull(fitDebug.outlineScale), 1e-6)
        assertEquals(expectedUniformScale, fitDebug.anchorScale, 1e-6)
        assertEquals(expectedUniformScale, fitDebug.uniformScale, 1e-6)
        assertEquals(expectedUniformScale, fitDebug.finalScale, 1e-6)
        assertEquals(expectedUniformScale, fitDebug.scaleX, 1e-6)
        assertEquals(expectedUniformScale, fitDebug.scaleY, 1e-6)
        assertEquals(expectedUniformScale, fitDebug.scaleZ, 1e-6)
        assertEquals(1.0, fitDebug.widthCorrectionRatio, 1e-6)
        assertEquals(1.0, fitDebug.heightCorrectionRatio, 1e-6)
        assertEquals(1.0, requireNotNull(fitDebug.edgeScales).left, 1e-6)
        assertEquals(1.0, requireNotNull(fitDebug.edgeScales).right, 1e-6)
        assertEquals(1.0, requireNotNull(fitDebug.edgeScales).top, 1e-6)
        assertEquals(1.0, requireNotNull(fitDebug.edgeScales).bottom, 1e-6)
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

private data class TestBounds(
    val left: Double,
    val right: Double,
    val top: Double,
    val bottom: Double,
) {
    val centerX: Double
        get() = (left + right) * 0.5

    val centerY: Double
        get() = (top + bottom) * 0.5

    fun expandedBy(amount: Double): TestBounds {
        return TestBounds(
            left = left - amount,
            right = right + amount,
            top = top - amount,
            bottom = bottom + amount,
        )
    }

    fun shiftedBy(
        dx: Double,
        dy: Double,
    ): TestBounds {
        return TestBounds(
            left = left + dx,
            right = right + dx,
            top = top + dy,
            bottom = bottom + dy,
        )
    }
}
