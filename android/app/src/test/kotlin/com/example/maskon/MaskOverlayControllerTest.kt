package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

class MaskOverlayControllerTest {
    private val rigProfile = createRigProfile()

    @Test
    fun `front camera outline and anchors mirror x without flipping y`() {
        val backState = captureState(isFrontCamera = false)
        val frontState = captureState(isFrontCamera = true)

        val backAnchors = anchorsFromState(backState)
        val frontAnchors = anchorsFromState(frontState)
        val backOutline = outlineFromState(backState)
        val frontOutline = outlineFromState(frontState)

        val backForehead = requireNotNull(backAnchors["forehead"])
        val frontForehead = requireNotNull(frontAnchors["forehead"])
        val frontChin = requireNotNull(frontAnchors["chin"])
        val backLeftTemple = requireNotNull(backAnchors["leftTemple"])
        val backRightTemple = requireNotNull(backAnchors["rightTemple"])
        val frontLeftTemple = requireNotNull(frontAnchors["leftTemple"])
        val frontRightTemple = requireNotNull(frontAnchors["rightTemple"])
        val backLeftOutline = requireNotNull(backOutline["left"])
        val backRightOutline = requireNotNull(backOutline["right"])
        val frontLeftOutline = requireNotNull(frontOutline["left"])
        val frontRightOutline = requireNotNull(frontOutline["right"])

        assertEquals(backForehead.y, frontForehead.y, 0.05)
        assertEquals(1.0 - backLeftTemple.x, frontLeftTemple.x, 0.05)
        assertEquals(1.0 - backRightTemple.x, frontRightTemple.x, 0.05)
        assertEquals(1.0 - backLeftOutline.x, frontLeftOutline.x, 0.05)
        assertEquals(1.0 - backRightOutline.x, frontRightOutline.x, 0.05)
        assertTrue(frontForehead.y < frontChin.y)

        @Suppress("UNCHECKED_CAST")
        val scaleMetrics = frontState["scaleMetrics"] as Map<String, Any>
        @Suppress("UNCHECKED_CAST")
        val edgeScales = scaleMetrics["edgeScales"] as Map<String, Any>
        assertTrue(!frontState.containsKey("outlineBox"))
        assertNotNull(scaleMetrics["anchorScale"])
        assertNotNull(scaleMetrics["outlineScale"])
        assertNotNull(scaleMetrics["uniformScale"])
        assertNotNull(scaleMetrics["finalScale"])
        assertNotNull(scaleMetrics["scaleX"])
        assertNotNull(scaleMetrics["scaleY"])
        assertNotNull(scaleMetrics["scaleZ"])
        assertNotNull(scaleMetrics["widthCorrectionRatio"])
        assertNotNull(scaleMetrics["heightCorrectionRatio"])
        assertNotNull(edgeScales["left"])
        assertNotNull(edgeScales["right"])
        assertNotNull(edgeScales["top"])
        assertNotNull(edgeScales["bottom"])
    }

    @Test
    fun `overlay keeps horizontal pivot alignment and recenters outline midpoint vertically for rotated fit`() {
        val translation = Vec3(0.16, -0.05, 0.02)
        val rotation =
            Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 16.0) *
                Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), -8.0)
        val backState = captureState(
            isFrontCamera = false,
            translation = translation,
            rotation = rotation,
        )
        val frontState = captureState(
            isFrontCamera = true,
            translation = translation,
            rotation = rotation,
        )

        val backPivot = weightedMidFacePivot(anchorsFromState(backState))
        val frontPivot = weightedMidFacePivot(anchorsFromState(frontState))
        val backOutlineMidY = outlineVerticalMidpointY(outlineFromState(backState))
        val frontOutlineMidY = outlineVerticalMidpointY(outlineFromState(frontState))

        assertEquals(
            expectedOverlayPivot(
                translation = translation,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                rotation = rotation,
                isFrontCamera = false,
            ).x,
            backPivot.x,
            0.05,
        )
        assertEquals(
            expectedOverlayPivot(
                translation = translation,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                rotation = rotation,
                isFrontCamera = true,
            ).x,
            frontPivot.x,
            0.05,
        )
        assertEquals(
            expectedOverlayVerticalMidpointY(
                translation = translation,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 0.92,
                meshHeightScale = 1.0,
                rotation = rotation,
                isFrontCamera = false,
            ),
            backOutlineMidY,
            0.05,
        )
        assertEquals(
            expectedOverlayVerticalMidpointY(
                translation = translation,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 0.92,
                meshHeightScale = 1.0,
                rotation = rotation,
                isFrontCamera = true,
            ),
            frontOutlineMidY,
            0.05,
        )
    }

    private fun captureState(
        isFrontCamera: Boolean,
        translation: Vec3 = Vec3(0.18, -0.04, 0.0),
        rotation: Quaternion = Quaternion.identity(),
    ): Map<String, Any> {
        val controller = MaskOverlayController(rigProfile)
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
        controller.onFaceFrame(
            frameFromSynthetic(
                translation = translation,
                anchorWidthScale = 1.0,
                anchorHeightScale = 1.0,
                meshWidthScale = 0.92,
                meshHeightScale = 1.0,
                rotation = rotation,
                isFrontCamera = isFrontCamera,
            ),
        )

        return requireNotNull(payload)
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

    private fun frameFromSynthetic(
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        meshWidthScale: Double,
        meshHeightScale: Double,
        rotation: Quaternion = Quaternion.identity(),
        isFrontCamera: Boolean,
    ): FaceFrame {
        val pointCount = 500
        val points = MutableList(pointCount) { invalidPoint() }

        for (index in 0 until pointCount) {
            val angle = (index.toDouble() / pointCount.toDouble()) * (PI * 2.0)
            val ring = 0.20 + (((index % 11).toDouble() / 10.0) * 0.80)
            val local = Vec3(
                x = 0.74 * meshWidthScale * ring * cos(angle),
                y = 0.88 * meshHeightScale * ring * sin(angle),
                z = 0.0,
            )
            val world = translation + rotation.rotate(local)
            points[index] = worldToImage(world)
        }

        rigProfile.fitAnchors.forEach { anchor ->
            val canonical = rigProfile.canonicalize(anchor.position)
            val local = Vec3(
                x = canonical.x * anchorWidthScale,
                y = canonical.y * anchorHeightScale,
                z = canonical.z,
            )
            val world = translation + rotation.rotate(local)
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

    private fun weightedMidFacePivot(anchors: Map<String, AnchorPoint>): AnchorPoint {
        val noseBridge = requireNotNull(anchors["noseBridge"])
        val leftEyeOuter = requireNotNull(anchors["leftEyeOuter"])
        val rightEyeOuter = requireNotNull(anchors["rightEyeOuter"])
        val eyeCenter = midpoint(leftEyeOuter, rightEyeOuter)
        return weightedAverage(
            primary = noseBridge,
            primaryWeight = noseBridgePivotWeight,
            secondary = eyeCenter,
            secondaryWeight = eyeCenterPivotWeight,
        )
    }

    private fun expectedOverlayPivot(
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        rotation: Quaternion,
        isFrontCamera: Boolean,
    ): AnchorPoint {
        val noseBridge = syntheticAnchorWorld(
            name = "noseBridge",
            translation = translation,
            anchorWidthScale = anchorWidthScale,
            anchorHeightScale = anchorHeightScale,
            rotation = rotation,
        )
        val eyeCenter = midpoint(
            syntheticAnchorWorld(
                name = "leftEyeOuter",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
            ),
            syntheticAnchorWorld(
                name = "rightEyeOuter",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
            ),
        )
        val weightedWorldPivot = weightedAverage(
            primary = noseBridge,
            primaryWeight = noseBridgePivotWeight,
            secondary = eyeCenter,
            secondaryWeight = eyeCenterPivotWeight,
        )
        return worldToOverlay(weightedWorldPivot, isFrontCamera)
    }

    private fun syntheticAnchorWorld(
        name: String,
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        rotation: Quaternion,
    ): Vec3 {
        val anchor = rigProfile.fitAnchors.first { it.name == name }
        val canonical = rigProfile.canonicalize(anchor.position)
        val local = Vec3(
            x = canonical.x * anchorWidthScale,
            y = canonical.y * anchorHeightScale,
            z = canonical.z,
        )
        return translation + rotation.rotate(local)
    }

    private fun worldToOverlay(world: Vec3, isFrontCamera: Boolean): AnchorPoint {
        val normalizedX = (world.x + 1.0) * 0.5
        return AnchorPoint(
            x = if (isFrontCamera) 1.0 - normalizedX else normalizedX,
            y = (1.0 - world.y) * 0.5,
        )
    }

    private fun outlineVerticalMidpointY(outline: Map<String, AnchorPoint>): Double {
        val top = requireNotNull(outline["top"])
        val bottom = requireNotNull(outline["bottom"])
        return (top.y + bottom.y) * 0.5
    }

    private fun expectedOverlayVerticalMidpointY(
        translation: Vec3,
        anchorWidthScale: Double,
        anchorHeightScale: Double,
        meshWidthScale: Double,
        meshHeightScale: Double,
        rotation: Quaternion,
        isFrontCamera: Boolean,
    ): Double {
        val meshPoints = syntheticMeshWorldPoints(
            translation = translation,
            meshWidthScale = meshWidthScale,
            meshHeightScale = meshHeightScale,
            rotation = rotation,
        )
        val yValues = meshPoints.map { point -> point.y }.sorted()
        val topY = maxOf(
            percentileValue(yValues, 0.995),
            syntheticAnchorWorld(
                name = "forehead",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
            ).y,
        )
        val bottomY = minOf(
            percentileValue(yValues, 0.005),
            syntheticAnchorWorld(
                name = "chin",
                translation = translation,
                anchorWidthScale = anchorWidthScale,
                anchorHeightScale = anchorHeightScale,
                rotation = rotation,
            ).y,
        )
        val midpointY = (topY + bottomY) * 0.5
        return worldToOverlay(Vec3(0.0, midpointY, 0.0), isFrontCamera).y
    }

    private fun midpoint(first: AnchorPoint, second: AnchorPoint): AnchorPoint {
        return AnchorPoint(
            x = (first.x + second.x) * 0.5,
            y = (first.y + second.y) * 0.5,
        )
    }

    private fun midpoint(first: Vec3, second: Vec3): Vec3 = (first + second) / 2.0

    private fun weightedAverage(
        primary: AnchorPoint,
        primaryWeight: Double,
        secondary: AnchorPoint,
        secondaryWeight: Double,
    ): AnchorPoint {
        val totalWeight = (primaryWeight + secondaryWeight).coerceAtLeast(1e-6)
        return AnchorPoint(
            x = ((primary.x * primaryWeight) + (secondary.x * secondaryWeight)) / totalWeight,
            y = ((primary.y * primaryWeight) + (secondary.y * secondaryWeight)) / totalWeight,
        )
    }

    private fun weightedAverage(
        primary: Vec3,
        primaryWeight: Double,
        secondary: Vec3,
        secondaryWeight: Double,
    ): Vec3 {
        val totalWeight = (primaryWeight + secondaryWeight).coerceAtLeast(1e-6)
        return ((primary * primaryWeight) + (secondary * secondaryWeight)) / totalWeight
    }

    private fun assertPointNear(expected: AnchorPoint, actual: AnchorPoint, tolerance: Double) {
        assertEquals(expected.x, actual.x, tolerance)
        assertEquals(expected.y, actual.y, tolerance)
    }

    private fun invalidPoint(): Vec3 = Vec3(Double.NaN, Double.NaN, Double.NaN)

    private fun syntheticMeshWorldPoints(
        translation: Vec3,
        meshWidthScale: Double,
        meshHeightScale: Double,
        rotation: Quaternion,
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
            translation + rotation.rotate(local)
        }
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

private data class AnchorPoint(
    val x: Double,
    val y: Double,
)
