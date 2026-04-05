package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.cos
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
        assertTrue(pose.scale > 0.85)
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
        val forehead = (pose.rotation.rotate(rigProfile.canonicalAnchorPosition("forehead")) * pose.scale) + pose.position
        val chin = (pose.rotation.rotate(rigProfile.canonicalAnchorPosition("chin")) * pose.scale) + pose.position
        assertTrue(forehead.y > chin.y)
    }

    @Test
    fun `estimate grows final scale until outline covers the full face coverage box`() {
        val estimator = FacePoseEstimator(rigProfile)
        val pose = estimator.estimate(
            frameFromSynthetic(
                translation = Vec3.ZERO,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 1.26,
                meshHeightScale = 1.16,
                isFrontCamera = false,
            ),
        )

        assertNotNull(pose)
        pose!!
        val outlineBounds = transformedOutlineBounds(pose)
        val liveBounds = expectedCoverageBounds(
            translation = Vec3.ZERO,
            anchorWidthScale = 1.0,
            anchorHeightScale = 1.0,
            meshWidthScale = 1.26,
            meshHeightScale = 1.16,
            meshOffsetX = 0.0,
            meshOffsetY = 0.0,
        )
        assertNotNull(pose.fitDebug?.outlineScale)
        assertNotNull(pose.fitDebug?.edgeScales)
        assertTrue(pose.scale > pose.fitDebug!!.anchorScale)
        assertTrue(outlineBounds.left <= liveBounds.left + 0.04)
        assertTrue(outlineBounds.right >= liveBounds.right - 0.04)
        assertTrue(outlineBounds.top >= liveBounds.top - 0.04)
        assertTrue(outlineBounds.bottom <= liveBounds.bottom + 0.04)
    }

    @Test
    fun `estimate shifts translation toward live silhouette midpoint in x and y`() {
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
        assertEquals(0.0, baseline!!.position.x, 0.08)
        assertTrue(shiftedSilhouette!!.position.x > baseline.position.x + 0.05)
        assertTrue(shiftedSilhouette.position.y > baseline.position.y + 0.03)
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
        assertTrue(tallerFace!!.scale > baseline!!.scale)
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
        includeOutlineMesh: Boolean = true,
        includeTempleAnchors: Boolean = true,
        meshOffsetX: Double = 0.0,
        meshOffsetY: Double = 0.0,
    ): FaceFrame {
        val pointCount = 500
        val points = MutableList(pointCount) { invalidPoint() }

        if (includeOutlineMesh) {
            for (index in 0 until pointCount) {
                val angle = (index.toDouble() / pointCount.toDouble()) * (PI * 2.0)
                val ring = 0.20 + (((index % 11).toDouble() / 10.0) * 0.80)
                val world = Vec3(
                    x = translation.x + meshOffsetX + (0.74 * meshWidthScale * ring * cos(angle)),
                    y = translation.y + meshOffsetY + (0.88 * meshHeightScale * ring * sin(angle)),
                    z = 0.0,
                )
                points[index] = worldToImage(world)
            }
        }

        rigProfile.fitAnchors.forEach { anchor ->
            if (!includeTempleAnchors && anchor.name in setOf("leftTemple", "rightTemple")) {
                points[anchor.faceLandmarkIndex] = invalidPoint()
                return@forEach
            }

            val canonical = rigProfile.canonicalize(anchor.position)
            val world = Vec3(
                x = (canonical.x * anchorWidthScale) + translation.x,
                y = (canonical.y * anchorHeightScale) + translation.y,
                z = canonical.z,
            )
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
        return Vec3(
            x = ((world.x + 1.0) * 0.5) * 1080.0,
            y = ((1.0 - world.y) * 0.5) * 1920.0,
            z = -(world.z * 1920.0) * 0.5,
        )
    }

    private fun invalidPoint(): Vec3 = Vec3(Double.NaN, Double.NaN, Double.NaN)

    private fun transformedOutlineBounds(pose: FacePose): CoverageBounds {
        val left = transformedOutlinePoint("left", pose)
        val right = transformedOutlinePoint("right", pose)
        val top = transformedOutlinePoint("top", pose)
        val bottom = transformedOutlinePoint("bottom", pose)
        return CoverageBounds(
            left = left.x,
            right = right.x,
            top = top.y,
            bottom = bottom.y,
        )
    }

    private fun transformedOutlinePoint(name: String, pose: FacePose): Vec3 {
        return (pose.rotation.rotate(rigProfile.canonicalOutlinePosition(name)) * pose.scale) + pose.position
    }

    private fun expectedCoverageBounds(
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        meshWidthScale: Double,
        meshHeightScale: Double,
        meshOffsetX: Double,
        meshOffsetY: Double,
    ): CoverageBounds {
        val meshLeft = translation.x + meshOffsetX - (0.74 * meshWidthScale)
        val meshRight = translation.x + meshOffsetX + (0.74 * meshWidthScale)
        val meshTop = translation.y + meshOffsetY + (0.88 * meshHeightScale)
        val meshBottom = translation.y + meshOffsetY - (0.88 * meshHeightScale)
        val leftAnchor = listOf("leftTemple", "leftCheek")
            .map { name -> rigProfile.canonicalAnchorPosition(name).x * anchorWidthScale + translation.x }
            .minOrNull()
            ?: meshLeft
        val rightAnchor = listOf("rightTemple", "rightCheek")
            .map { name -> rigProfile.canonicalAnchorPosition(name).x * anchorWidthScale + translation.x }
            .maxOrNull()
            ?: meshRight
        val topAnchor = (rigProfile.canonicalAnchorPosition("forehead").y * anchorHeightScale) + translation.y
        val bottomAnchor = (rigProfile.canonicalAnchorPosition("chin").y * anchorHeightScale) + translation.y
        return CoverageBounds(
            left = minOf(meshLeft, leftAnchor),
            right = maxOf(meshRight, rightAnchor),
            top = maxOf(meshTop, topAnchor),
            bottom = minOf(meshBottom, bottomAnchor),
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
}

private data class CoverageBounds(
    val left: Double,
    val right: Double,
    val top: Double,
    val bottom: Double,
)
