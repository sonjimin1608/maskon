package com.example.maskon

import kotlin.math.max
import kotlin.math.sqrt

class FacePoseEstimator(
    private val rigProfile: MaskRigProfile,
) {
    private val fitAnchors = rigProfile.fitAnchors.sortedBy { it.faceLandmarkIndex }

    fun estimate(frame: FaceFrame): FacePose? {
        val normalizedPoints = frame.points.map { normalize(it, frame) }
        val liveAnchors = fitAnchors
            .filter { it.faceLandmarkIndex in normalizedPoints.indices }
            .mapNotNull { anchor ->
                normalizedPoints[anchor.faceLandmarkIndex]
                    .takeIf { it.isFinite() }
                    ?.let { anchor to it }
            }
            .toMap()

        if (liveAnchors.size < 5) {
            return null
        }

        val faceBasis = buildFaceBasis(liveAnchors) ?: return null
        val pivotReference = bestPivotReference(liveAnchors)
        val coverageObservation = observeCoverageBox(
            normalizedPoints = normalizedPoints,
            liveAnchors = liveAnchors,
            faceBasis = faceBasis,
            pivotReference = pivotReference,
        )
        val scaleEstimate = estimateScale(
            liveAnchors = liveAnchors,
            coverageObservation = coverageObservation,
            pivotReference = pivotReference,
        ) ?: return null

        val translation = estimateTranslation(
            liveAnchors = liveAnchors,
            rotation = faceBasis.rotation,
            scale = scaleEstimate.finalScale,
            pivotReference = pivotReference,
        )

        val translationResidual = liveAnchors.entries
            .map { (anchor, livePoint) ->
                val predicted =
                    (faceBasis.rotation.rotate(rigProfile.canonicalize(anchor.position)) * scaleEstimate.finalScale) +
                        translation
                (predicted - livePoint).length()
            }
            .average()

        val scaleComponents = collectScaleComponents(scaleEstimate)
        val scaleSpread = if (scaleComponents.isEmpty()) {
            1.0
        } else {
            sqrt(
                scaleComponents.sumOf { (it - scaleEstimate.finalScale) * (it - scaleEstimate.finalScale) } /
                    scaleComponents.size.toDouble(),
            )
        }

        val confidence = clamp01(
            1.0 - (translationResidual / 0.12) - (scaleSpread / max(0.1, scaleEstimate.finalScale * 0.2)),
        )

        return FacePose(
            position = translation,
            rotation = faceBasis.rotation,
            scale = scaleEstimate.finalScale,
            confidence = confidence,
            trackingState = TrackingState.TRACKING,
            fitDebug = FaceFitDebug(
                anchorScale = scaleEstimate.anchorScale,
                outlineScale = scaleEstimate.outlineScale,
                finalScale = scaleEstimate.finalScale,
                edgeScales = scaleEstimate.edgeScales,
            ),
        )
    }

    private fun normalize(point: Vec3, frame: FaceFrame): Vec3 {
        val width = frame.analysisWidth.toDouble().coerceAtLeast(1.0)
        val height = frame.analysisHeight.toDouble().coerceAtLeast(1.0)
        val depthScale = max(width, height)

        val normalizedX = ((point.x / width) * 2.0) - 1.0
        val normalizedY = 1.0 - ((point.y / height) * 2.0)
        val normalizedZ = -(point.z / depthScale) * 2.0

        return Vec3(normalizedX, normalizedY, normalizedZ)
    }

    private fun buildFaceBasis(liveAnchors: Map<MaskAnchorVertex, Vec3>): FaceBasis? {
        val left = averagePoints(
            liveAnchors,
            "leftTemple",
            "leftEyeOuter",
            "leftCheek",
        )
        val right = averagePoints(
            liveAnchors,
            "rightTemple",
            "rightEyeOuter",
            "rightCheek",
        )
        val forehead = pointFor(liveAnchors, "forehead")
        val chin = pointFor(liveAnchors, "chin")

        if (left == null || right == null || forehead == null || chin == null) {
            return null
        }

        val xAxis = (right - left).normalized()
        if (xAxis.length() <= 1e-6) {
            return null
        }

        val ySeed = (forehead - chin).normalized()
        if (ySeed.length() <= 1e-6) {
            return null
        }

        var zAxis = xAxis.cross(ySeed).normalized()
        if (zAxis.length() <= 1e-6) {
            return null
        }
        if (zAxis.z < 0.0) {
            zAxis = zAxis * -1.0
        }

        val yAxis = zAxis.cross(xAxis).normalized()
        if (yAxis.length() <= 1e-6) {
            return null
        }

        return FaceBasis(
            right = xAxis,
            up = yAxis,
            front = zAxis,
            rotation = Quaternion.fromAxes(xAxis, yAxis, zAxis),
        )
    }

    private fun estimateScale(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
        coverageObservation: CoverageObservation?,
        pivotReference: TranslationPivotReference?,
    ): ScaleEstimate? {
        val rawAnchorScale = estimateAnchorScale(liveAnchors) ?: return null
        val scaleMultiplier = rigProfile.fitMetrics.scaleMultiplier
        val containScale = estimateContainScale(
            coverageObservation = coverageObservation,
            pivotReference = pivotReference,
        )
        if (containScale != null) {
            return ScaleEstimate(
                anchorScale = rawAnchorScale * scaleMultiplier,
                outlineScale = containScale.containScale * scaleMultiplier,
                finalScale = containScale.containScale * scaleMultiplier,
                edgeScales = containScale.edgeScales.scaled(scaleMultiplier),
            )
        }

        return ScaleEstimate(
            anchorScale = rawAnchorScale * scaleMultiplier,
            outlineScale = null,
            finalScale = rawAnchorScale * scaleMultiplier,
            edgeScales = null,
        )
    }

    private fun estimateAnchorScale(liveAnchors: Map<MaskAnchorVertex, Vec3>): Double? {
        val ratios = mutableListOf<Pair<Double, Double>>()
        val widthRatio = spanRatio(
            liveAnchors = liveAnchors,
            leftName = "leftTemple",
            rightName = "rightTemple",
        )
        if (widthRatio != null) {
            ratios += widthRatio to rigProfile.fitMetrics.templeWeight
        } else {
            spanRatio(
                liveAnchors = liveAnchors,
                leftName = "leftEyeOuter",
                rightName = "rightEyeOuter",
            )?.let { eyeRatio ->
                ratios += eyeRatio to rigProfile.fitMetrics.eyeOuterWeight
            }
        }

        spanRatio(
            liveAnchors = liveAnchors,
            leftName = "chin",
            rightName = "forehead",
        )?.let { verticalRatio ->
            ratios += verticalRatio to rigProfile.fitMetrics.verticalWeight
        }

        val totalWeight = ratios.sumOf { it.second }
        if (totalWeight <= 1e-6) {
            return null
        }

        return ratios.sumOf { it.first * it.second } / totalWeight
    }

    private fun estimateContainScale(
        coverageObservation: CoverageObservation?,
        pivotReference: TranslationPivotReference?,
    ): ContainScaleEstimate? {
        val observation = coverageObservation ?: return null
        val reference = pivotReference ?: return null
        val canonicalCoverage = canonicalCoverageObservation(reference) ?: return null
        if (
            canonicalCoverage.leftExtent <= 1e-6 ||
            canonicalCoverage.rightExtent <= 1e-6 ||
            canonicalCoverage.topExtent <= 1e-6 ||
            canonicalCoverage.bottomExtent <= 1e-6
        ) {
            return null
        }

        val edgeScales = EdgeScales(
            left = observation.leftExtent / canonicalCoverage.leftExtent,
            right = observation.rightExtent / canonicalCoverage.rightExtent,
            top = observation.topExtent / canonicalCoverage.topExtent,
            bottom = observation.bottomExtent / canonicalCoverage.bottomExtent,
        )
        val containScale = maxOf(
            edgeScales.left,
            edgeScales.right,
            edgeScales.top,
            edgeScales.bottom,
        ) * coverageSafetyMargin
        if (!containScale.isFinite() || containScale <= 1e-6) {
            return null
        }

        return ContainScaleEstimate(
            containScale = containScale,
            edgeScales = edgeScales,
        )
    }

    private fun collectScaleComponents(scaleEstimate: ScaleEstimate): List<Double> {
        val components = mutableListOf<Double>()
        components += scaleEstimate.anchorScale
        scaleEstimate.edgeScales?.let { edgeScales ->
            components += edgeScales.left
            components += edgeScales.right
            components += edgeScales.top
            components += edgeScales.bottom
        } ?: scaleEstimate.outlineScale?.let(components::add)
        return components
    }

    private fun spanRatio(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
        leftName: String,
        rightName: String,
    ): Double? {
        val leftLive = pointFor(liveAnchors, leftName) ?: return null
        val rightLive = pointFor(liveAnchors, rightName) ?: return null
        val leftCanonical = rigProfile.canonicalAnchorPosition(leftName)
        val rightCanonical = rigProfile.canonicalAnchorPosition(rightName)

        val liveLength = (rightLive - leftLive).length()
        val canonicalLength = (rightCanonical - leftCanonical).length()
        if (canonicalLength <= 1e-6 || liveLength <= 1e-6) {
            return null
        }
        return liveLength / canonicalLength
    }

    private fun estimateTranslation(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
        rotation: Quaternion,
        scale: Double,
        pivotReference: TranslationPivotReference?,
    ): Vec3 {
        val placementOffset = rotation.rotate(rigProfile.fitMetrics.placementOffset * scale)
        val translationPivot = pivotReference

        return if (translationPivot != null) {
            translationPivot.live - (rotation.rotate(translationPivot.canonical * scale)) + placementOffset
        } else {
            estimateAnchorAverageTranslation(liveAnchors, rotation, scale) + placementOffset
        }
    }

    private fun observeCoverageBox(
        normalizedPoints: List<Vec3>,
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
        faceBasis: FaceBasis,
        pivotReference: TranslationPivotReference?,
    ): CoverageObservation? {
        val finitePoints = normalizedPoints.filter { it.isFinite() }
        if (finitePoints.size < minimumOutlineSampleCount) {
            return null
        }
        val reference = pivotReference ?: return null
        val pivotRight = reference.live.dot(faceBasis.right)
        val pivotUp = reference.live.dot(faceBasis.up)

        val rightAxisValues = finitePoints.map { point -> point.dot(faceBasis.right) }.sorted()
        val upAxisValues = finitePoints.map { point -> point.dot(faceBasis.up) }.sorted()
        val leftCoordinate = buildList {
            add(percentileValue(rightAxisValues, lowCoveragePercentile))
            pointFor(liveAnchors, "leftTemple")?.dot(faceBasis.right)?.let(::add)
            pointFor(liveAnchors, "leftCheek")?.dot(faceBasis.right)?.let(::add)
        }.minOrNull() ?: return null
        val rightCoordinate = buildList {
            add(percentileValue(rightAxisValues, highCoveragePercentile))
            pointFor(liveAnchors, "rightTemple")?.dot(faceBasis.right)?.let(::add)
            pointFor(liveAnchors, "rightCheek")?.dot(faceBasis.right)?.let(::add)
        }.maxOrNull() ?: return null
        val topCoordinate = buildList {
            add(percentileValue(upAxisValues, highCoveragePercentile))
            pointFor(liveAnchors, "forehead")?.dot(faceBasis.up)?.let(::add)
        }.maxOrNull() ?: return null
        val bottomCoordinate = buildList {
            add(percentileValue(upAxisValues, lowCoveragePercentile))
            pointFor(liveAnchors, "chin")?.dot(faceBasis.up)?.let(::add)
        }.minOrNull() ?: return null

        if (
            rightCoordinate - leftCoordinate <= 1e-6 ||
            topCoordinate - bottomCoordinate <= 1e-6
        ) {
            return null
        }

        val leftExtent = pivotRight - leftCoordinate
        val rightExtent = rightCoordinate - pivotRight
        val topExtent = topCoordinate - pivotUp
        val bottomExtent = pivotUp - bottomCoordinate
        if (
            leftExtent <= 1e-6 ||
            rightExtent <= 1e-6 ||
            topExtent <= 1e-6 ||
            bottomExtent <= 1e-6
        ) {
            return null
        }

        return CoverageObservation(
            leftExtent = leftExtent,
            rightExtent = rightExtent,
            topExtent = topExtent,
            bottomExtent = bottomExtent,
        )
    }

    private fun estimateAnchorAverageTranslation(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
        rotation: Quaternion,
        scale: Double,
    ): Vec3 {
        return liveAnchors.entries
            .map { (anchor, livePoint) ->
                livePoint - (rotation.rotate(rigProfile.canonicalize(anchor.position)) * scale)
            }
            .average()
    }

    private fun bestPivotReference(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
    ): TranslationPivotReference? {
        return midFacePivotReference(liveAnchors)
            ?: singleAnchorReference(liveAnchors, noseBridgeAnchorName)
            ?: eyeCenterReference(liveAnchors)
    }

    private fun midFacePivotReference(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
    ): TranslationPivotReference? {
        val liveNoseBridge = pointFor(liveAnchors, noseBridgeAnchorName) ?: return null
        val liveEyeCenter = eyeCenterForLiveAnchors(liveAnchors) ?: return null
        val canonicalNoseBridge = canonicalPointFor(noseBridgeAnchorName) ?: return null
        val canonicalEyeCenter = canonicalEyeCenter() ?: return null
        return TranslationPivotReference(
            live = weightedAverage(
                primary = liveNoseBridge,
                primaryWeight = noseBridgePivotWeight,
                secondary = liveEyeCenter,
                secondaryWeight = eyeCenterPivotWeight,
            ),
            canonical = weightedAverage(
                primary = canonicalNoseBridge,
                primaryWeight = noseBridgePivotWeight,
                secondary = canonicalEyeCenter,
                secondaryWeight = eyeCenterPivotWeight,
            ),
        )
    }

    private fun singleAnchorReference(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
        name: String,
    ): TranslationPivotReference? {
        val livePoint = pointFor(liveAnchors, name) ?: return null
        val canonicalPoint = canonicalPointFor(name) ?: return null
        return TranslationPivotReference(
            live = livePoint,
            canonical = canonicalPoint,
        )
    }

    private fun eyeCenterReference(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
    ): TranslationPivotReference? {
        val liveEyeCenter = eyeCenterForLiveAnchors(liveAnchors) ?: return null
        val canonicalEyeCenter = canonicalEyeCenter() ?: return null
        return TranslationPivotReference(
            live = liveEyeCenter,
            canonical = canonicalEyeCenter,
        )
    }

    private fun eyeCenterForLiveAnchors(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
    ): Vec3? {
        val leftEye = pointFor(liveAnchors, leftEyeOuterAnchorName) ?: return null
        val rightEye = pointFor(liveAnchors, rightEyeOuterAnchorName) ?: return null
        return midpoint(leftEye, rightEye)
    }

    private fun canonicalEyeCenter(): Vec3? {
        val leftEye = canonicalPointFor(leftEyeOuterAnchorName) ?: return null
        val rightEye = canonicalPointFor(rightEyeOuterAnchorName) ?: return null
        return midpoint(leftEye, rightEye)
    }

    private fun canonicalPointFor(name: String): Vec3? {
        val anchor = fitAnchors.firstOrNull { it.name == name } ?: return null
        return rigProfile.canonicalize(anchor.position)
    }

    private fun canonicalCoverageObservation(
        pivotReference: TranslationPivotReference,
    ): CoverageObservation? {
        val rightAxis = rigProfile.canonicalAxes.right.normalized()
        val upAxis = rigProfile.canonicalAxes.up.normalized()
        if (rightAxis.length() <= 1e-6 || upAxis.length() <= 1e-6) {
            return null
        }

        val effectiveLeft = effectiveCanonicalOutlinePoint("left", pivotReference)
        val effectiveRight = effectiveCanonicalOutlinePoint("right", pivotReference)
        val effectiveTop = effectiveCanonicalOutlinePoint("top", pivotReference)
        val effectiveBottom = effectiveCanonicalOutlinePoint("bottom", pivotReference)

        val leftExtent = (-effectiveLeft.dot(rightAxis)).coerceAtLeast(0.0)
        val rightExtent = effectiveRight.dot(rightAxis).coerceAtLeast(0.0)
        val topExtent = effectiveTop.dot(upAxis).coerceAtLeast(0.0)
        val bottomExtent = (-effectiveBottom.dot(upAxis)).coerceAtLeast(0.0)
        if (
            leftExtent <= 1e-6 ||
            rightExtent <= 1e-6 ||
            topExtent <= 1e-6 ||
            bottomExtent <= 1e-6
        ) {
            return null
        }

        return CoverageObservation(
            leftExtent = leftExtent,
            rightExtent = rightExtent,
            topExtent = topExtent,
            bottomExtent = bottomExtent,
        )
    }

    private fun effectiveCanonicalOutlinePoint(
        name: String,
        pivotReference: TranslationPivotReference,
    ): Vec3 {
        return rigProfile.canonicalOutlinePosition(name) - pivotReference.canonical + rigProfile.fitMetrics.placementOffset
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

    private fun averagePoints(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
        vararg names: String,
    ): Vec3? {
        val points = names.mapNotNull { name -> pointFor(liveAnchors, name) }
        if (points.isEmpty()) {
            return null
        }
        return points.average()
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

    private fun pointFor(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
        name: String,
    ): Vec3? = liveAnchors.entries.firstOrNull { it.key.name == name }?.value

    private fun List<Vec3>.average(): Vec3 {
        var total = Vec3.ZERO
        forEach { point -> total += point }
        return total / size.toDouble().coerceAtLeast(1.0)
    }

    private companion object {
        const val minimumOutlineSampleCount = 48
        const val lowCoveragePercentile = 0.005
        const val highCoveragePercentile = 0.995
        const val coverageSafetyMargin = 1.01
        const val noseBridgeAnchorName = "noseBridge"
        const val leftEyeOuterAnchorName = "leftEyeOuter"
        const val rightEyeOuterAnchorName = "rightEyeOuter"
        const val noseBridgePivotWeight = 0.70
        const val eyeCenterPivotWeight = 0.30
    }
}

private data class FaceBasis(
    val right: Vec3,
    val up: Vec3,
    val front: Vec3,
    val rotation: Quaternion,
)

private data class ScaleEstimate(
    val anchorScale: Double,
    val outlineScale: Double?,
    val finalScale: Double,
    val edgeScales: FaceFitEdgeScales?,
)

private data class CoverageObservation(
    val leftExtent: Double,
    val rightExtent: Double,
    val topExtent: Double,
    val bottomExtent: Double,
)

private data class TranslationPivotReference(
    val live: Vec3,
    val canonical: Vec3,
)

private data class EdgeScales(
    val left: Double,
    val right: Double,
    val top: Double,
    val bottom: Double,
) {
    fun scaled(scaleMultiplier: Double): FaceFitEdgeScales {
        return FaceFitEdgeScales(
            left = left * scaleMultiplier,
            right = right * scaleMultiplier,
            top = top * scaleMultiplier,
            bottom = bottom * scaleMultiplier,
        )
    }
}

private data class ContainScaleEstimate(
    val containScale: Double,
    val edgeScales: EdgeScales,
)
