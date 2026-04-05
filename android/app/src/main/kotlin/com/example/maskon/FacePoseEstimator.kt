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
        val coverageObservation = observeCoverageBox(
            normalizedPoints = normalizedPoints,
            liveAnchors = liveAnchors,
            faceBasis = faceBasis,
        )
        val scaleEstimate = estimateScale(
            liveAnchors = liveAnchors,
            coverageObservation = coverageObservation,
        ) ?: return null

        val translation = estimateTranslation(
            liveAnchors = liveAnchors,
            faceBasis = faceBasis,
            rotation = faceBasis.rotation,
            scale = scaleEstimate.finalScale,
            coverageObservation = coverageObservation,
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
    ): ScaleEstimate? {
        val rawAnchorScale = estimateAnchorScale(liveAnchors) ?: return null
        val scaleMultiplier = rigProfile.fitMetrics.scaleMultiplier
        val containScale = estimateContainScale(coverageObservation)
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
    ): ContainScaleEstimate? {
        val observation = coverageObservation ?: return null
        val canonicalCoverage = rigProfile.canonicalOutlineCoverageProfile()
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
        faceBasis: FaceBasis,
        rotation: Quaternion,
        scale: Double,
        coverageObservation: CoverageObservation?,
    ): Vec3 {
        val baseTranslation = liveAnchors.entries
            .map { (anchor, livePoint) ->
                livePoint - (rotation.rotate(rigProfile.canonicalize(anchor.position)) * scale)
            }
            .average()

        val placementOffset = rotation.rotate(rigProfile.fitMetrics.placementOffset * scale)
        val anchorTranslation = baseTranslation + placementOffset
        return applyCoverageMidpointCorrection(
            translation = anchorTranslation,
            faceBasis = faceBasis,
            rotation = rotation,
            scale = scale,
            coverageObservation = coverageObservation,
        )
    }

    private fun observeCoverageBox(
        normalizedPoints: List<Vec3>,
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
        faceBasis: FaceBasis,
    ): CoverageObservation? {
        val finitePoints = normalizedPoints.filter { it.isFinite() }
        if (finitePoints.size < minimumOutlineSampleCount) {
            return null
        }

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

        val midpointX = (leftCoordinate + rightCoordinate) * 0.5
        val midpointY = (topCoordinate + bottomCoordinate) * 0.5
        return CoverageObservation(
            leftCoordinate = leftCoordinate,
            rightCoordinate = rightCoordinate,
            topCoordinate = topCoordinate,
            bottomCoordinate = bottomCoordinate,
            midpointX = midpointX,
            midpointY = midpointY,
            leftExtent = (midpointX - leftCoordinate).coerceAtLeast(0.0),
            rightExtent = (rightCoordinate - midpointX).coerceAtLeast(0.0),
            topExtent = (topCoordinate - midpointY).coerceAtLeast(0.0),
            bottomExtent = (midpointY - bottomCoordinate).coerceAtLeast(0.0),
        )
    }

    private fun applyCoverageMidpointCorrection(
        translation: Vec3,
        faceBasis: FaceBasis,
        rotation: Quaternion,
        scale: Double,
        coverageObservation: CoverageObservation?,
    ): Vec3 {
        val observation = coverageObservation ?: return translation
        val currentLeft = (
            rotation.rotate(rigProfile.canonicalOutlinePosition("left")) * scale
        ) + translation
        val currentRight = (
            rotation.rotate(rigProfile.canonicalOutlinePosition("right")) * scale
        ) + translation
        val currentTop = (
            rotation.rotate(rigProfile.canonicalOutlinePosition("top")) * scale
        ) + translation
        val currentBottom = (
            rotation.rotate(rigProfile.canonicalOutlinePosition("bottom")) * scale
        ) + translation
        val currentMidpointX = (currentLeft.dot(faceBasis.right) + currentRight.dot(faceBasis.right)) * 0.5
        val currentMidpointY = (currentTop.dot(faceBasis.up) + currentBottom.dot(faceBasis.up)) * 0.5
        val correctionX = observation.midpointX - currentMidpointX
        val correctionY = observation.midpointY - currentMidpointY
        return translation + (faceBasis.right * correctionX) + (faceBasis.up * correctionY)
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
        const val coverageSafetyMargin = 1.02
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
    val leftCoordinate: Double,
    val rightCoordinate: Double,
    val topCoordinate: Double,
    val bottomCoordinate: Double,
    val midpointX: Double,
    val midpointY: Double,
    val leftExtent: Double,
    val rightExtent: Double,
    val topExtent: Double,
    val bottomExtent: Double,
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
