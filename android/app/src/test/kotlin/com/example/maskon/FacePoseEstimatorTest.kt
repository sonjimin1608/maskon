package com.example.maskon

import org.junit.Assert.assertFalse
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.sin

class FacePoseEstimatorTest {
    private val rigProfile = createRigProfile()

    @Test
    fun `estimate returns stable pose for centered face`() {
        val estimator = FacePoseEstimator(rigProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        pose!!
        assertEquals(TrackingState.TRACKING, pose.trackingState)
        assertEquals(0.0, pose.position.x, 0.08)
        assertEquals(0.0, pose.position.y, 0.08)
        assertTrue(pose.scale.x > 0.85)
        assertTrue(pose.scale.y > 0.85)
        assertNotNull(pose.fitDebug)
    }

    @Test
    fun `estimate keeps front axis facing positive z for centered face`() {
        val estimator = FacePoseEstimator(rigProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        val front = pose!!.rotation.rotate(Vec3(0.0, 0.0, 1.0))
        assertTrue(front.z > 0.7)
    }

    @Test
    fun `estimate keeps front camera pose upright before display mirroring`() {
        val estimator = FacePoseEstimator(rigProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3(0.22, -0.05, 0.0),
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                isFrontCamera = true,
            ),
        )

        assertNotNull(pose)
        assertEquals(0.22, pose!!.position.x, 0.1)
        assertEquals(-0.05, pose.position.y, 0.1)
        val up = pose.rotation.rotate(Vec3(0.0, 1.0, 0.0))
        val front = pose.rotation.rotate(Vec3(0.0, 0.0, 1.0))
        assertTrue(up.y > 0.7)
        assertTrue(front.z > 0.7)
    }

    @Test
    fun `estimate keeps forehead above chin for front camera input`() {
        val estimator = FacePoseEstimator(rigProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                isFrontCamera = true,
            ),
        )

        assertNotNull(pose)
        pose!!
        val forehead =
            pose.rotation.rotate(scalePoint(rigProfile.canonicalAnchorPosition("forehead"), pose.scale)) + pose.position
        val chin =
            pose.rotation.rotate(scalePoint(rigProfile.canonicalAnchorPosition("chin"), pose.scale)) + pose.position
        assertTrue(forehead.y > chin.y)
    }

    @Test
    fun `estimate keeps mid face pivot locked during yaw and roll`() {
        val estimator = FacePoseEstimator(rigProfile)
        val rotation =
            Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 18.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), -10.0)
        val translation = Vec3(0.18, -0.06, 0.02)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = translation,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                rotation = rotation,
                includeOutlineMesh = false,
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        val fittedPivot = transformedCanonicalPoint(canonicalMidFacePivot(), pose!!)
        val livePivot = syntheticMidFacePivot(
            translation = translation,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
            rotation = rotation,
        )
        assertVecNear(livePivot, fittedPivot, 0.08)
    }

    @Test
    fun `estimate produces wider x scale for wider face while keeping horizontal pivot alignment`() {
        val estimator = FacePoseEstimator(rigProfile)
        val rotation =
            Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 14.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), -7.0)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.26,
                meshHeightScale = 1.16,
                rotation = rotation,
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        pose!!
        val debug = requireNotNull(pose.fitDebug)
        val outlineScale = requireNotNull(debug.outlineScale)
        assertNotNull(debug.edgeScales)
        assertEquals(max(debug.anchorScale, outlineScale), debug.uniformScale, 1e-9)
        assertEquals(debug.uniformScale, debug.finalScale, 1e-9)
        assertTrue(pose.scale.x >= debug.uniformScale - 1e-9)
        assertTrue(pose.scale.y >= debug.uniformScale - 1e-9)
        assertTrue(pose.scale.x > pose.scale.y)
        val livePivot = syntheticMidFacePivot(
            translation = Vec3.ZERO,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
            rotation = rotation,
        )
        val fittedPivot = transformedCanonicalPoint(canonicalMidFacePivot(), pose)
        val rightAxis = rightAxisForPose(pose)
        assertEquals(livePivot.dot(rightAxis), fittedPivot.dot(rightAxis), 0.03)
        assertEquals(
            expectedLiveVerticalMidpointAlongUp(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.26,
                meshHeightScale = 1.16,
                rotation = rotation,
            ),
            transformedOutlineVerticalMidpointAlongUp(pose),
            0.03,
        )
    }

    @Test
    fun `estimate produces taller y scale for taller face`() {
        val estimator = FacePoseEstimator(rigProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.26,
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        pose!!
        val debug = requireNotNull(pose.fitDebug)
        val outlineScale = requireNotNull(debug.outlineScale)
        assertEquals(max(debug.anchorScale, outlineScale), debug.uniformScale, 1e-9)
        assertTrue(pose.scale.x >= debug.uniformScale - 1e-9)
        assertTrue(pose.scale.y >= debug.uniformScale - 1e-9)
        assertTrue(pose.scale.y > pose.scale.x)
    }

    @Test
    fun `estimate clamps correction ratios within rig bounds`() {
        val constrainedProfile = rigProfile.copy(
            fitOutline = rigProfile.fitOutline.copy(
                minCorrectionRatio = 0.92,
                maxCorrectionRatio = 1.03,
            ),
        )
        val estimator = FacePoseEstimator(constrainedProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.6,
                meshHeightScale = 0.7,
                isFrontCamera = false,
                profile = constrainedProfile,
            ),
        )

        assertNotNull(pose)
        val debug = requireNotNull(pose!!.fitDebug)
        assertTrue(debug.widthCorrectionRatio >= 1.0 - 1e-9)
        assertTrue(debug.heightCorrectionRatio >= 1.0 - 1e-9)
        assertTrue(debug.widthCorrectionRatio <= constrainedProfile.fitOutline.maxCorrectionRatio + 1e-9)
        assertTrue(debug.heightCorrectionRatio <= constrainedProfile.fitOutline.maxCorrectionRatio + 1e-9)
    }

    @Test
    fun `estimate keeps full contain baseline when observed face is narrower`() {
        val estimator = FacePoseEstimator(rigProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 0.82,
                meshHeightScale = 0.90,
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        pose!!
        val debug = requireNotNull(pose.fitDebug)
        val outlineScale = requireNotNull(debug.outlineScale)
        assertEquals(max(debug.anchorScale, outlineScale), debug.uniformScale, 1e-9)
        assertTrue(debug.widthCorrectionRatio >= 1.0 - 1e-9)
        assertTrue(debug.heightCorrectionRatio >= 1.0 - 1e-9)
        assertTrue(pose.scale.x >= debug.uniformScale - 1e-9)
        assertTrue(pose.scale.y >= debug.uniformScale - 1e-9)
    }

    @Test
    fun `estimate recenters vertically when live silhouette midpoint shifts away from pivot`() {
        val estimator = FacePoseEstimator(rigProfile)
        val baseline = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                meshOffsetX = 0.0,
                meshOffsetY = 0.0,
                isFrontCamera = false,
            ),
        )
        val shiftedSilhouette = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                meshOffsetX = 0.12,
                meshOffsetY = 0.10,
                isFrontCamera = false,
            ),
        )

        assertNotNull(baseline)
        assertNotNull(shiftedSilhouette)
        val baselinePose = requireNotNull(baseline)
        val shiftedPose = requireNotNull(shiftedSilhouette)
        assertTrue(shiftedPose.position.x > baselinePose.position.x + 0.03)
        assertTrue(shiftedPose.position.x < baselinePose.position.x + 0.16)
        assertTrue(shiftedPose.position.y > baselinePose.position.y + 0.05)
        val shiftedLiveHorizontalMidpoint = expectedLiveHorizontalMidpointAlongRight(
            translation = Vec3.ZERO,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
            meshWidthScale = 1.0,
            meshHeightScale = 1.0,
            meshOffsetX = 0.12,
            meshOffsetY = 0.10,
        )
        val shiftedActualHorizontalMidpoint = transformedOutlineHorizontalMidpointAlongRight(shiftedPose)
        val pivotLockedHorizontalMidpoint = pivotLockedOutlineHorizontalMidpointAlongRight(
            pose = shiftedPose,
            translation = Vec3.ZERO,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
        )
        assertTrue(
            abs(shiftedActualHorizontalMidpoint - shiftedLiveHorizontalMidpoint) <
                abs(pivotLockedHorizontalMidpoint - shiftedLiveHorizontalMidpoint),
        )
        assertEquals(
            expectedLiveVerticalMidpointAlongUp(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
            ),
            transformedOutlineVerticalMidpointAlongUp(baselinePose),
            0.03,
        )
        assertEquals(
            expectedLiveVerticalMidpointAlongUp(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                meshOffsetX = 0.12,
                meshOffsetY = 0.10,
            ),
            transformedOutlineVerticalMidpointAlongUp(shiftedPose),
            0.03,
        )
    }

    @Test
    fun `estimate reduces horizontal silhouette drift during yawed fit when mesh center shifts`() {
        val estimator = FacePoseEstimator(rigProfile)
        val rotation =
            Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 18.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), -10.0)
        val translation = Vec3(0.18, -0.06, 0.02)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = translation,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                meshOffsetX = 0.12,
                rotation = rotation,
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        pose!!
        val livePivot = syntheticMidFacePivot(
            translation = translation,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
            rotation = rotation,
        )
        val fittedPivot = transformedCanonicalPoint(canonicalMidFacePivot(), pose)
        val rightAxis = rightAxisForPose(pose)
        assertTrue(abs(livePivot.dot(rightAxis) - fittedPivot.dot(rightAxis)) < 0.12)
        val expectedHorizontalMidpoint = expectedLiveHorizontalMidpointAlongRight(
            translation = translation,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
            meshWidthScale = 1.0,
            meshHeightScale = 1.0,
            rotation = rotation,
            meshOffsetX = 0.12,
        )
        val actualHorizontalMidpoint = transformedOutlineHorizontalMidpointAlongRight(pose)
        val pivotLockedHorizontalMidpoint = pivotLockedOutlineHorizontalMidpointAlongRight(
            pose = pose,
            translation = translation,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
            rotation = rotation,
        )
        assertFalse(
            abs(actualHorizontalMidpoint - expectedHorizontalMidpoint) >=
                abs(pivotLockedHorizontalMidpoint - expectedHorizontalMidpoint),
        )
    }

    @Test
    fun `estimate recenters vertically for taller asymmetric mask outline while keeping horizontal alignment`() {
        val asymmetricProfile = rigProfile.copy(
            fitOutline = rigProfile.fitOutline.copy(
                top = rigProfile.fitOutline.top.copy(position = Vec3(0.0, 1.18, -0.08)),
                bottom = rigProfile.fitOutline.bottom.copy(position = Vec3(0.0, -0.72, -0.08)),
            ),
        )
        val estimator = FacePoseEstimator(asymmetricProfile)
        val translation = Vec3(0.12, -0.04, 0.01)
        val rotation =
            Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 12.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), -9.0)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = translation,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                rotation = rotation,
                isFrontCamera = false,
                profile = asymmetricProfile,
            ),
        )

        assertNotNull(pose)
        pose!!
        val livePivot = syntheticMidFacePivot(
            translation = translation,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
            rotation = rotation,
            profile = asymmetricProfile,
        )
        val fittedPivot = transformedCanonicalPoint(canonicalMidFacePivot(asymmetricProfile), pose)
        val rightAxis = rightAxisForPose(pose, asymmetricProfile)
        assertEquals(livePivot.dot(rightAxis), fittedPivot.dot(rightAxis), 0.03)
        assertEquals(
            expectedLiveVerticalMidpointAlongUp(
                translation = translation,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                rotation = rotation,
                profile = asymmetricProfile,
            ),
            transformedOutlineVerticalMidpointAlongUp(pose, asymmetricProfile),
            0.03,
        )
    }

    @Test
    fun `estimate grows final scale when forehead chin height increases`() {
        val estimator = FacePoseEstimator(rigProfile)
        val baseline = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                isFrontCamera = false,
            ),
        )
        val tallerFace = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.18,
                meshWidthScale = 1.0,
                meshHeightScale = 1.18,
                isFrontCamera = false,
            ),
        )

        assertNotNull(baseline)
        assertNotNull(tallerFace)
        assertTrue(tallerFace!!.scale.y > baseline!!.scale.y)
        assertTrue(
            requireNotNull(tallerFace.fitDebug).finalScale >
                requireNotNull(baseline.fitDebug).finalScale,
        )
    }

    @Test
    fun `estimate falls back to eye anchors when temple or mesh outline data is unavailable`() {
        val estimator = FacePoseEstimator(rigProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                includeOutlineMesh = false,
                includeTempleAnchors = false,
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        assertNotNull(pose!!.fitDebug)
        assertNull(pose.fitDebug!!.outlineScale)
        assertTrue(pose.fitDebug!!.anchorScale > 0.7)
    }

    @Test
    fun `estimate falls back to nose bridge pivot when eye anchors are unavailable`() {
        val estimator = FacePoseEstimator(rigProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                includeOutlineMesh = false,
                includeEyeAnchors = false,
                anchorOffsets = offsetsForAllAnchorsExcept(
                    offset = Vec3(0.18, 0.07, 0.0),
                    "noseBridge",
                ),
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        val liveNoseBridge = syntheticAnchorWorld(
            name = "noseBridge",
            translation = Vec3.ZERO,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
        )
        val fittedNoseBridge = transformedCanonicalPoint(
            rigProfile.canonicalAnchorPosition("noseBridge"),
            pose!!,
        )
        assertVecNear(liveNoseBridge, fittedNoseBridge, 0.05)
    }

    @Test
    fun `estimate falls back to eye center pivot when nose bridge is unavailable`() {
        val estimator = FacePoseEstimator(rigProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                includeOutlineMesh = false,
                includeNoseBridge = false,
                anchorOffsets = offsetsForAllAnchorsExcept(
                    offset = Vec3(-0.16, 0.09, 0.0),
                    "leftEyeOuter",
                    "rightEyeOuter",
                ),
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        val liveEyeCenter = syntheticEyeCenter(
            translation = Vec3.ZERO,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
        )
        val fittedEyeCenter = transformedCanonicalPoint(canonicalEyeCenter(), pose!!)
        assertVecNear(liveEyeCenter, fittedEyeCenter, 0.05)
    }

    @Test
    fun `estimate falls back to anchor average translation when nose bridge and eyes are unavailable`() {
        val estimator = FacePoseEstimator(rigProfile)
        val fallbackOffset = Vec3(0.14, -0.08, 0.0)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.0,
                meshHeightScale = 1.0,
                includeOutlineMesh = false,
                includeNoseBridge = false,
                includeEyeAnchors = false,
                anchorOffsets = offsetsForAllAnchorsExcept(offset = fallbackOffset),
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        assertEquals(fallbackOffset.x, pose!!.position.x, 0.05)
        assertEquals(fallbackOffset.y, pose.position.y, 0.05)
    }

    @Test
    fun `estimate returns null when anchor coverage is insufficient`() {
        val estimator = FacePoseEstimator(rigProfile)
        val emptyFrame = FaceFrame(
            points = List(20) { invalidPoint() },
            analysisWidth = 1080,
            analysisHeight = 1920,
            previewWidth = 1080,
            previewHeight = 1920,
            rotation = 0,
            isFrontCamera = false,
            timestampNanos = 0L,
        )

        val pose = estimator.estimate(emptyFrame)

        assertNull(pose)
    }

    private fun frameFromSynthetic(
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        meshWidthScale: Double,
        meshHeightScale: Double,
        isFrontCamera: Boolean,
        rotation: Quaternion = Quaternion.identity(),
        includeOutlineMesh: Boolean = true,
        includeTempleAnchors: Boolean = true,
        includeEyeAnchors: Boolean = true,
        includeNoseBridge: Boolean = true,
        meshOffsetX: Double = 0.0,
        meshOffsetY: Double = 0.0,
        anchorOffsets: Map<String, Vec3> = emptyMap(),
        profile: MaskRigProfile = rigProfile,
    ): FaceFrame {
        val pointCount = 500
        val points = MutableList(pointCount) { invalidPoint() }

        if (includeOutlineMesh) {
            for (index in 0 until pointCount) {
                val angle = (index.toDouble() / pointCount.toDouble()) * (PI * 2.0)
                val ring = 0.20 + (((index % 11).toDouble() / 10.0) * 0.80)
                val local = Vec3(
                    x = 0.74 * meshWidthScale * ring * cos(angle),
                    y = 0.88 * meshHeightScale * ring * sin(angle),
                    z = 0.0,
                )
                val world = translation +
                    rotation.rotate(local) +
                    Vec3(meshOffsetX, meshOffsetY, 0.0)
                points[index] = worldToImage(world)
            }
        }

        profile.fitAnchors.forEach { anchor ->
            if (!includeTempleAnchors && anchor.name in setOf("leftTemple", "rightTemple")) {
                points[anchor.faceLandmarkIndex] = invalidPoint()
                return@forEach
            }
            if (!includeEyeAnchors && anchor.name in setOf("leftEyeOuter", "rightEyeOuter")) {
                points[anchor.faceLandmarkIndex] = invalidPoint()
                return@forEach
            }
            if (!includeNoseBridge && anchor.name == "noseBridge") {
                points[anchor.faceLandmarkIndex] = invalidPoint()
                return@forEach
            }

            val canonical = profile.canonicalize(anchor.position)
            val local = Vec3(
                x = canonical.x * anchorWidthScale,
                y = canonical.y * anchorHeightScale,
                z = canonical.z,
            )
            val world = translation + rotation.rotate(local) + (anchorOffsets[anchor.name] ?: Vec3.ZERO)
            points[anchor.faceLandmarkIndex] = worldToImage(world)
        }

        return FaceFrame(
            points = points,
            analysisWidth = 1080,
            analysisHeight = 1920,
            previewWidth = 1080,
            previewHeight = 1920,
            rotation = 0,
            isFrontCamera = isFrontCamera,
            timestampNanos = 16_000_000L,
        )
    }

    private fun worldToImage(world: Vec3): Vec3 {
        return world
    }

    private fun invalidPoint(): Vec3 = Vec3(Double.NaN, Double.NaN, Double.NaN)

    private fun transformedCanonicalPoint(canonicalPoint: Vec3, pose: FacePose): Vec3 {
        return pose.rotation.rotate(scalePoint(canonicalPoint, pose.scale)) + pose.position
    }

    private fun canonicalEyeCenter(profile: MaskRigProfile = rigProfile): Vec3 {
        return midpoint(
            profile.canonicalAnchorPosition("leftEyeOuter"),
            profile.canonicalAnchorPosition("rightEyeOuter"),
        )
    }

    private fun canonicalMidFacePivot(profile: MaskRigProfile = rigProfile): Vec3 {
        return weightedAverage(
            primary = profile.canonicalAnchorPosition("noseBridge"),
            primaryWeight = noseBridgePivotWeight,
            secondary = canonicalEyeCenter(profile),
            secondaryWeight = eyeCenterPivotWeight,
        )
    }

    private fun syntheticMidFacePivot(
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        rotation: Quaternion = Quaternion.identity(),
        anchorOffsets: Map<String, Vec3> = emptyMap(),
        profile: MaskRigProfile = rigProfile,
    ): Vec3 {
        return weightedAverage(
            primary = syntheticAnchorWorld(
                name = "noseBridge",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                anchorOffsets = anchorOffsets,
                profile = profile,
            ),
            primaryWeight = noseBridgePivotWeight,
            secondary = syntheticEyeCenter(
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                anchorOffsets = anchorOffsets,
                profile = profile,
            ),
            secondaryWeight = eyeCenterPivotWeight,
        )
    }

    private fun syntheticEyeCenter(
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        rotation: Quaternion = Quaternion.identity(),
        anchorOffsets: Map<String, Vec3> = emptyMap(),
        profile: MaskRigProfile = rigProfile,
    ): Vec3 {
        return midpoint(
            syntheticAnchorWorld(
                name = "leftEyeOuter",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                anchorOffsets = anchorOffsets,
                profile = profile,
            ),
            syntheticAnchorWorld(
                name = "rightEyeOuter",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                anchorOffsets = anchorOffsets,
                profile = profile,
            ),
        )
    }

    private fun syntheticAnchorWorld(
        name: String,
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        rotation: Quaternion = Quaternion.identity(),
        anchorOffsets: Map<String, Vec3> = emptyMap(),
        profile: MaskRigProfile = rigProfile,
    ): Vec3 {
        val anchor = profile.fitAnchors.first { it.name == name }
        val canonical = profile.canonicalize(anchor.position)
        val local = Vec3(
            x = canonical.x * anchorWidthScale,
            y = canonical.y * anchorHeightScale,
            z = canonical.z,
        )
        return translation + rotation.rotate(local) + (anchorOffsets[name] ?: Vec3.ZERO)
    }

    private fun offsetsForAllAnchorsExcept(
        offset: Vec3,
        vararg excludedNames: String,
        profile: MaskRigProfile = rigProfile,
    ): Map<String, Vec3> {
        val excluded = excludedNames.toSet()
        return profile.fitAnchors
            .filterNot { it.name in excluded }
            .associate { it.name to offset }
    }

    private fun midpoint(first: Vec3, second: Vec3): Vec3 = (first + second) / 2.0

    private fun weightedAverage(
        primary: Vec3,
        primaryWeight: Double,
        secondary: Vec3,
        secondaryWeight: Double,
    ): Vec3 {
        val totalWeight = (primaryWeight + secondaryWeight).coerceAtLeast(1e-6)
        return ((primary * primaryWeight) + (secondary * secondaryWeight)) / totalWeight
    }

    private fun assertVecNear(expected: Vec3, actual: Vec3, tolerance: Double) {
        assertEquals(expected.x, actual.x, tolerance)
        assertEquals(expected.y, actual.y, tolerance)
        assertEquals(expected.z, actual.z, tolerance)
    }

    private fun transformedOutlinePoint(
        name: String,
        pose: FacePose,
        profile: MaskRigProfile = rigProfile,
    ): Vec3 {
        return pose.rotation.rotate(scalePoint(profile.canonicalOutlinePosition(name), pose.scale)) + pose.position
    }

    private fun transformedOutlineVerticalMidpointAlongUp(
        pose: FacePose,
        profile: MaskRigProfile = rigProfile,
    ): Double {
        return transformedOutlineMidpointAlongAxis(
            pose = pose,
            axis = upAxisForPose(pose, profile),
            firstOutlineName = "top",
            secondOutlineName = "bottom",
            profile = profile,
        )
    }

    private fun transformedOutlineHorizontalMidpointAlongRight(
        pose: FacePose,
        profile: MaskRigProfile = rigProfile,
    ): Double {
        return transformedOutlineMidpointAlongAxis(
            pose = pose,
            axis = rightAxisForPose(pose, profile),
            firstOutlineName = "left",
            secondOutlineName = "right",
            profile = profile,
        )
    }

    private fun transformedOutlineMidpointAlongAxis(
        pose: FacePose,
        axis: Vec3,
        firstOutlineName: String,
        secondOutlineName: String,
        profile: MaskRigProfile = rigProfile,
    ): Double {
        val first = transformedOutlinePoint(firstOutlineName, pose, profile).dot(axis)
        val second = transformedOutlinePoint(secondOutlineName, pose, profile).dot(axis)
        return (first + second) * 0.5
    }

    private fun rightAxisForPose(
        pose: FacePose,
        profile: MaskRigProfile = rigProfile,
    ): Vec3 = pose.rotation.rotate(profile.canonicalAxes.right.normalized())

    private fun upAxisForPose(
        pose: FacePose,
        profile: MaskRigProfile = rigProfile,
    ): Vec3 = pose.rotation.rotate(profile.canonicalAxes.up.normalized())

    private fun transformedOutlineExtentsFromPivot(
        pose: FacePose,
        livePivot: Vec3,
        profile: MaskRigProfile = rigProfile,
    ): DirectionalExtents {
        val rightAxis = pose.rotation.rotate(profile.canonicalAxes.right.normalized())
        val upAxis = pose.rotation.rotate(profile.canonicalAxes.up.normalized())
        val pivotRight = livePivot.dot(rightAxis)
        val pivotUp = livePivot.dot(upAxis)
        val left = transformedOutlinePoint("left", pose, profile).dot(rightAxis)
        val right = transformedOutlinePoint("right", pose, profile).dot(rightAxis)
        val top = transformedOutlinePoint("top", pose, profile).dot(upAxis)
        val bottom = transformedOutlinePoint("bottom", pose, profile).dot(upAxis)
        return DirectionalExtents(
            left = pivotRight - left,
            right = right - pivotRight,
            top = top - pivotUp,
            bottom = pivotUp - bottom,
        )
    }

    private fun expectedPivotAwareContainScale(
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        meshWidthScale: Double,
        meshHeightScale: Double,
        rotation: Quaternion = Quaternion.identity(),
        meshOffsetX: Double = 0.0,
        meshOffsetY: Double = 0.0,
        profile: MaskRigProfile = rigProfile,
    ): Double {
        val liveExtents = expectedLiveDirectionalExtents(
            axisRotation = rotation,
            translation = translation,
            anchorWidthScale = anchorWidthScale,
            anchorHeightScale = anchorHeightScale,
            meshWidthScale = meshWidthScale,
            meshHeightScale = meshHeightScale,
            rotation = rotation,
            meshOffsetX = meshOffsetX,
            meshOffsetY = meshOffsetY,
            profile = profile,
        )
        val canonicalExtents = canonicalEffectiveDirectionalExtents(profile)
        return maxOf(
            liveExtents.left / canonicalExtents.left,
            liveExtents.right / canonicalExtents.right,
            liveExtents.top / canonicalExtents.top,
            liveExtents.bottom / canonicalExtents.bottom,
        )
    }

    private fun expectedLiveVerticalMidpointAlongUp(
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        meshWidthScale: Double,
        meshHeightScale: Double,
        rotation: Quaternion = Quaternion.identity(),
        meshOffsetX: Double = 0.0,
        meshOffsetY: Double = 0.0,
        profile: MaskRigProfile = rigProfile,
    ): Double {
        val upAxis = rotation.rotate(profile.canonicalAxes.up.normalized())
        val meshPoints = syntheticMeshWorldPoints(
            translation = translation,
            meshWidthScale = meshWidthScale,
            meshHeightScale = meshHeightScale,
            rotation = rotation,
            meshOffsetX = meshOffsetX,
            meshOffsetY = meshOffsetY,
        )
        val upAxisValues = meshPoints.map { point -> point.dot(upAxis) }.sorted()
        val topCoordinate = maxOf(
            percentileValue(upAxisValues, 0.995),
            syntheticAnchorWorld(
                name = "forehead",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(upAxis),
        )
        val bottomCoordinate = minOf(
            percentileValue(upAxisValues, 0.005),
            syntheticAnchorWorld(
                name = "chin",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(upAxis),
        )
        return (topCoordinate + bottomCoordinate) * 0.5
    }

    private fun expectedLiveHorizontalMidpointAlongRight(
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        meshWidthScale: Double,
        meshHeightScale: Double,
        rotation: Quaternion = Quaternion.identity(),
        meshOffsetX: Double = 0.0,
        meshOffsetY: Double = 0.0,
        profile: MaskRigProfile = rigProfile,
    ): Double {
        val rightAxis = rotation.rotate(profile.canonicalAxes.right.normalized())
        val meshPoints = syntheticMeshWorldPoints(
            translation = translation,
            meshWidthScale = meshWidthScale,
            meshHeightScale = meshHeightScale,
            rotation = rotation,
            meshOffsetX = meshOffsetX,
            meshOffsetY = meshOffsetY,
        )
        val rightAxisValues = meshPoints.map { point -> point.dot(rightAxis) }.sorted()
        val leftCoordinate = minOf(
            percentileValue(rightAxisValues, 0.005),
            syntheticAnchorWorld(
                name = "leftTemple",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(rightAxis),
            syntheticAnchorWorld(
                name = "leftCheek",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(rightAxis),
        )
        val rightCoordinate = maxOf(
            percentileValue(rightAxisValues, 0.995),
            syntheticAnchorWorld(
                name = "rightTemple",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(rightAxis),
            syntheticAnchorWorld(
                name = "rightCheek",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(rightAxis),
        )
        return (leftCoordinate + rightCoordinate) * 0.5
    }

    private fun pivotLockedOutlineHorizontalMidpointAlongRight(
        pose: FacePose,
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        rotation: Quaternion = Quaternion.identity(),
        profile: MaskRigProfile = rigProfile,
    ): Double {
        val livePivot = syntheticMidFacePivot(
            translation = translation,
            anchorWidthScale = anchorWidthScale,
            anchorHeightScale = anchorHeightScale,
            rotation = rotation,
            profile = profile,
        )
        val pivotLockedTranslation =
            livePivot -
                pose.rotation.rotate(scalePoint(canonicalMidFacePivot(profile), pose.scale)) +
                pose.rotation.rotate(scalePoint(profile.fitMetrics.placementOffset, pose.scale))
        return outlineMidpointAlongAxis(
            rotation = pose.rotation,
            scale = pose.scale,
            translation = pivotLockedTranslation,
            axis = rightAxisForPose(pose, profile),
            firstOutlineName = "left",
            secondOutlineName = "right",
            profile = profile,
        )
    }

    private fun expectedLiveDirectionalExtents(
        axisRotation: Quaternion,
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        meshWidthScale: Double,
        meshHeightScale: Double,
        rotation: Quaternion = Quaternion.identity(),
        meshOffsetX: Double = 0.0,
        meshOffsetY: Double = 0.0,
        profile: MaskRigProfile = rigProfile,
    ): DirectionalExtents {
        val rightAxis = axisRotation.rotate(profile.canonicalAxes.right.normalized())
        val upAxis = axisRotation.rotate(profile.canonicalAxes.up.normalized())
        val meshPoints = syntheticMeshWorldPoints(
            translation = translation,
            meshWidthScale = meshWidthScale,
            meshHeightScale = meshHeightScale,
            rotation = rotation,
            meshOffsetX = meshOffsetX,
            meshOffsetY = meshOffsetY,
        )
        val rightAxisValues = meshPoints.map { point -> point.dot(rightAxis) }.sorted()
        val upAxisValues = meshPoints.map { point -> point.dot(upAxis) }.sorted()
        val pivot = syntheticMidFacePivot(
            translation = translation,
            anchorWidthScale = anchorWidthScale,
            anchorHeightScale = anchorHeightScale,
            rotation = rotation,
            profile = profile,
        )
        val pivotRight = pivot.dot(rightAxis)
        val pivotUp = pivot.dot(upAxis)
        val leftCoordinate = minOf(
            percentileValue(rightAxisValues, 0.005),
            syntheticAnchorWorld(
                name = "leftTemple",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(rightAxis),
            syntheticAnchorWorld(
                name = "leftCheek",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(rightAxis),
        )
        val rightCoordinate = maxOf(
            percentileValue(rightAxisValues, 0.995),
            syntheticAnchorWorld(
                name = "rightTemple",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(rightAxis),
            syntheticAnchorWorld(
                name = "rightCheek",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(rightAxis),
        )
        val topCoordinate = maxOf(
            percentileValue(upAxisValues, 0.995),
            syntheticAnchorWorld(
                name = "forehead",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(upAxis),
        )
        val bottomCoordinate = minOf(
            percentileValue(upAxisValues, 0.005),
            syntheticAnchorWorld(
                name = "chin",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
                profile = profile,
            ).dot(upAxis),
        )
        return DirectionalExtents(
            left = pivotRight - leftCoordinate,
            right = rightCoordinate - pivotRight,
            top = topCoordinate - pivotUp,
            bottom = pivotUp - bottomCoordinate,
        )
    }

    private fun canonicalEffectiveDirectionalExtents(
        profile: MaskRigProfile = rigProfile,
    ): DirectionalExtents {
        val pivot = canonicalMidFacePivot(profile)
        val rightAxis = profile.canonicalAxes.right.normalized()
        val upAxis = profile.canonicalAxes.up.normalized()
        val left = (profile.canonicalOutlinePosition("left") - pivot + profile.fitMetrics.placementOffset).dot(rightAxis)
        val right = (profile.canonicalOutlinePosition("right") - pivot + profile.fitMetrics.placementOffset).dot(rightAxis)
        val top = (profile.canonicalOutlinePosition("top") - pivot + profile.fitMetrics.placementOffset).dot(upAxis)
        val bottom = (profile.canonicalOutlinePosition("bottom") - pivot + profile.fitMetrics.placementOffset).dot(upAxis)
        return DirectionalExtents(
            left = -left,
            right = right,
            top = top,
            bottom = -bottom,
        )
    }

    private fun syntheticMeshWorldPoints(
        translation: Vec3,
        meshWidthScale: Double,
        meshHeightScale: Double,
        rotation: Quaternion = Quaternion.identity(),
        meshOffsetX: Double = 0.0,
        meshOffsetY: Double = 0.0,
    ): List<Vec3> {
        val pointCount = 500
        return List(pointCount) { index ->
            val angle = (index.toDouble() / pointCount.toDouble()) * (PI * 2.0)
            val ring = 0.20 + (((index % 11).toDouble() / 10.0) * 0.80)
            val local = Vec3(
                x = 0.74 * meshWidthScale * ring * cos(angle),
                y = 0.88 * meshHeightScale * ring * sin(angle),
                z = 0.0,
            )
            translation + rotation.rotate(local) + Vec3(meshOffsetX, meshOffsetY, 0.0)
        }
    }

    private fun outlineMidpointAlongAxis(
        rotation: Quaternion,
        scale: Vec3,
        translation: Vec3,
        axis: Vec3,
        firstOutlineName: String,
        secondOutlineName: String,
        profile: MaskRigProfile = rigProfile,
    ): Double {
        val first =
            (rotation.rotate(scalePoint(profile.canonicalOutlinePosition(firstOutlineName), scale)) + translation).dot(axis)
        val second =
            (rotation.rotate(scalePoint(profile.canonicalOutlinePosition(secondOutlineName), scale)) + translation).dot(axis)
        return (first + second) * 0.5
    }

    private fun percentileValue(sortedValues: List<Double>, percentile: Double): Double {
        if (sortedValues.isEmpty()) {
            return 0.0
        }
        val clampedPercentile = percentile.coerceIn(0.0, 1.0)
        val position = (sortedValues.lastIndex.toDouble()) * clampedPercentile
        val lowerIndex = position.toInt()
        val upperIndex = (lowerIndex + 1).coerceAtMost(sortedValues.lastIndex)
        val interpolation = position - lowerIndex.toDouble()
        val lower = sortedValues[lowerIndex]
        val upper = sortedValues[upperIndex]
        return lower + ((upper - lower) * interpolation)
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
                MaskAnchorVertex("forehead", 0, 0, Vec3(0.0, 0.72, -0.04), 10),
                MaskAnchorVertex("noseBridge", 0, 1, Vec3(0.0, 0.08, 0.09), 168),
                MaskAnchorVertex("chin", 0, 2, Vec3(0.0, -0.80, -0.06), 152),
                MaskAnchorVertex("leftTemple", 0, 3, Vec3(-0.65, 0.20, -0.04), 127),
                MaskAnchorVertex("rightTemple", 0, 4, Vec3(0.65, 0.20, -0.04), 356),
                MaskAnchorVertex("leftEyeOuter", 0, 5, Vec3(-0.34, 0.16, 0.02), 33),
                MaskAnchorVertex("rightEyeOuter", 0, 6, Vec3(0.34, 0.16, 0.02), 263),
                MaskAnchorVertex("leftCheek", 0, 7, Vec3(-0.45, -0.07, 0.03), 234),
                MaskAnchorVertex("rightCheek", 0, 8, Vec3(0.45, -0.07, 0.03), 454),
            ),
            fitOutline = FitOutline(
                top = MaskOutlineVertex("top", 0, 9, Vec3(0.0, 0.86, -0.08)),
                bottom = MaskOutlineVertex("bottom", 0, 10, Vec3(0.0, -0.80, -0.08)),
                left = MaskOutlineVertex("left", 0, 11, Vec3(-0.78, 0.04, -0.08)),
                right = MaskOutlineVertex("right", 0, 12, Vec3(0.78, 0.04, -0.08)),
                widthWeight = 0.70,
                heightWeight = 0.30,
                minCorrectionRatio = 0.75,
                maxCorrectionRatio = 1.05,
            ),
            fitMetrics = FitMetrics(
                originAnchor = "noseBridge",
                eyeOuterWeight = 0.60,
                templeWeight = 0.60,
                verticalWeight = 0.40,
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
                    min = Vec3(-1.0, -1.0, -0.5),
                    max = Vec3(1.0, 1.0, 0.5),
                ),
                centroid = Vec3.ZERO,
            ),
        )
    }

    private companion object {
        const val noseBridgePivotWeight = 0.70
        const val eyeCenterPivotWeight = 0.30
    }
}

private data class DirectionalExtents(
    val left: Double,
    val right: Double,
    val top: Double,
    val bottom: Double,
)
