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
    fun `estimate composes runtime face matrix bind matrix and raw canonical transform`() {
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
        val estimator = FacePoseEstimator(rigProfile)
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(0.8, -1.1, -38.0),
            rotation = Quaternion.fromAxisAngle(Vec3(1.0, 0.0, 0.0), -10.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 14.0),
            scale = uniformScaleVec(0.92),
        )

        val pose = estimator.estimate(
            createTrackedFaceFrame(
                rigProfile = rigProfile,
                runtimeFaceMatrix = runtimeFaceMatrix,
                landmarkCount = MediaPipeCanonicalFace.LANDMARK_COUNT,
            ),
        )

        assertNotNull(pose)
        pose!!
        val expectedModelMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        val sampleRawPoint = rigProfile.fitAnchor("noseBridge").position
        assertVecNear(
            expected = expectedModelMatrix.transformPoint(sampleRawPoint),
            actual = requireNotNull(pose.modelMatrix).transformPoint(sampleRawPoint),
            tolerance = 1e-4,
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
        val estimator = FacePoseEstimator(rigProfile)
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(-0.4, 0.6, -41.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), -13.0) *
                Quaternion.fromAxisAngle(Vec3(1.0, 0.0, 0.0), 7.0),
            scale = uniformScaleVec(0.88),
        )

        val pose = estimator.estimate(
            createTrackedFaceFrame(
                rigProfile = rigProfile,
                runtimeFaceMatrix = runtimeFaceMatrix,
                landmarkCount = MediaPipeCanonicalFace.LANDMARK_COUNT,
            ),
        )

        assertNotNull(pose)
        pose!!
        val expectedModelMatrix = runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        val sampleRawPoint = rigProfile.fitOutline.top.position
        assertVecNear(
            expected = expectedModelMatrix.transformPoint(sampleRawPoint),
            actual = requireNotNull(pose.modelMatrix).transformPoint(sampleRawPoint),
            tolerance = 1e-4,
        )
    }

    @Test
    fun `estimate decompose values reconstruct fitted model matrix`() {
        val rigProfile = createRigProfile()
        val estimator = FacePoseEstimator(rigProfile)
        val runtimeFaceMatrix = Matrix4f.compose(
            translation = Vec3(-0.5, 0.3, -42.0),
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), -6.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 11.0),
            scale = uniformScaleVec(1.05),
        )

        val pose = estimator.estimate(
            createTrackedFaceFrame(
                rigProfile = rigProfile,
                runtimeFaceMatrix = runtimeFaceMatrix,
                landmarkCount = MediaPipeCanonicalFace.LANDMARK_COUNT,
            ),
        )

        assertNotNull(pose)
        pose!!
        val reconstructed = Matrix4f.compose(
            translation = pose.position,
            rotation = pose.rotation,
            scale = pose.scale,
        )
        val outlinePoint = rigProfile.fitOutline.right.position
        assertVecNear(
            expected = requireNotNull(pose.modelMatrix).transformPoint(outlinePoint),
            actual = reconstructed.transformPoint(outlinePoint),
            tolerance = 1e-4,
        )
    }

    @Test
    fun `estimate returns null when fewer than 468 landmarks are present`() {
        val estimator = FacePoseEstimator(createRigProfile())

        val pose = estimator.estimate(
            createTrackedFaceFrame(
                rigProfile = createRigProfile(),
                runtimeFaceMatrix = Matrix4f.identity(),
                landmarkCount = 467,
            ),
        )

        assertNull(pose)
    }

    private fun createTrackedFaceFrame(
        rigProfile: MaskRigProfile,
        runtimeFaceMatrix: Matrix4f,
        landmarkCount: Int,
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
            landmarks468 = List(landmarkCount) { Vec3.ZERO },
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
