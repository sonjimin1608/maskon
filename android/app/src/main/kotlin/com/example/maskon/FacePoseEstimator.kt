package com.example.maskon

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.sqrt

class FacePoseEstimator(
    private val rigProfile: MaskRigProfile,
) {
    private val fitAnchors = rigProfile.fitAnchors.sortedBy { it.faceLandmarkIndex }
    private val canonicalRightAxis = rigProfile.canonicalAxes.right.normalized()

    fun estimate(frame: FaceFrame): FacePose? {
        val normalizedPoints = frame.points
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

        val baseTranslation = estimateTranslation(
            liveAnchors = liveAnchors,
            rotation = faceBasis.rotation,
            scale = scaleEstimate.axisScale,
            pivotReference = pivotReference,
        )
        val translation = applyCenterCorrections(
            baseTranslation = baseTranslation,
            rotation = faceBasis.rotation,
            scale = scaleEstimate.axisScale,
            faceBasis = faceBasis,
            pivotReference = pivotReference,
            coverageObservation = coverageObservation,
        )

        val translationResidual = liveAnchors.entries
            .map { (anchor, livePoint) ->
                val predicted = faceBasis.rotation.rotate(
                    scalePoint(rigProfile.canonicalize(anchor.position), scaleEstimate.axisScale),
                ) + translation
                (predicted - livePoint).length()
            }
            .average()

        val scaleSpread = sqrt(
            collectScaleComponents(scaleEstimate).sumOf { component ->
                val delta = component - scaleEstimate.uniformScale
                delta * delta
            } / 3.0,
        )

        val confidence = clamp01(
            1.0 - (translationResidual / 0.12) - (scaleSpread / max(0.1, scaleEstimate.uniformScale * 0.2)),
        )

        return FacePose(
            position = translation,
            rotation = faceBasis.rotation,
            scale = scaleEstimate.axisScale,
            confidence = confidence,
            trackingState = TrackingState.TRACKING,
            fitDebug = FaceFitDebug(
                anchorScale = scaleEstimate.anchorScale,
                outlineScale = scaleEstimate.outlineScale,
                uniformScale = scaleEstimate.uniformScale,
                finalScale = scaleEstimate.uniformScale,
                scaleX = scaleEstimate.axisScale.x,
                scaleY = scaleEstimate.axisScale.y,
                scaleZ = scaleEstimate.axisScale.z,
                widthCorrectionRatio = scaleEstimate.widthCorrectionRatio,
                heightCorrectionRatio = scaleEstimate.heightCorrectionRatio,
                edgeScales = scaleEstimate.edgeScales,
            ),
        )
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
        val scaleMultiplier = rigProfile.fitMetrics.scaleMultiplier
        val anchorScale = (estimateAnchorScale(liveAnchors) ?: return null) * scaleMultiplier
        val containScale = estimateContainScale(
            coverageObservation = coverageObservation,
            pivotReference = pivotReference,
        )
        val outlineScale = containScale?.containScale?.times(scaleMultiplier)
        val outlineWidthScale = containScale?.widthScale?.times(scaleMultiplier)
        val outlineHeightScale = containScale?.heightScale?.times(scaleMultiplier)
        val uniformBaseScale = max(anchorScale, outlineScale ?: anchorScale)
        val axisScale = estimateAxisScale(
            anchorScale = anchorScale,
            uniformBaseScale = uniformBaseScale,
            outlineWidthScale = outlineWidthScale,
            outlineHeightScale = outlineHeightScale,
        )

        return ScaleEstimate(
            anchorScale = anchorScale,
            outlineScale = outlineScale,
            uniformScale = uniformBaseScale,
            edgeScales = containScale?.edgeScales?.scaled(scaleMultiplier),
            axisScale = axisScale.axisScale,
            widthCorrectionRatio = axisScale.widthCorrectionRatio,
            heightCorrectionRatio = axisScale.heightCorrectionRatio,
        )
    }

    private fun estimateAxisScale(
        anchorScale: Double,
        uniformBaseScale: Double,
        outlineWidthScale: Double?,
        outlineHeightScale: Double?,
    ): AxisScaleEstimate {
        val widthCorrectionRatio = correctionRatio(
            anchorScale = anchorScale,
            targetScale = outlineWidthScale,
            weight = rigProfile.fitOutline.widthWeight,
        )
        val heightCorrectionRatio = correctionRatio(
            anchorScale = anchorScale,
            targetScale = outlineHeightScale,
            weight = rigProfile.fitOutline.heightWeight,
        )
        val scaleX = uniformBaseScale * widthCorrectionRatio
        val scaleY = uniformBaseScale * heightCorrectionRatio
        val scaleZ = (scaleX + scaleY) * 0.5

        return AxisScaleEstimate(
            axisScale = Vec3(scaleX, scaleY, scaleZ),
            widthCorrectionRatio = widthCorrectionRatio,
            heightCorrectionRatio = heightCorrectionRatio,
        )
    }

    private fun correctionRatio(
        anchorScale: Double,
        targetScale: Double?,
        weight: Double,
    ): Double {
        if (targetScale == null || !targetScale.isFinite() || anchorScale <= 1e-6) {
            return 1.0
        }
        val maxCorrectionRatio = max(1.0, rigProfile.fitOutline.maxCorrectionRatio)
        val clampedTargetRatio = (targetScale / anchorScale).coerceIn(1.0, maxCorrectionRatio)
        val blendedRatio = 1.0 + ((clampedTargetRatio - 1.0) * weight.coerceIn(0.0, 1.0))
        return blendedRatio.coerceIn(1.0, maxCorrectionRatio)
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
        val widthScale =
            (observation.leftExtent + observation.rightExtent) /
                (canonicalCoverage.leftExtent + canonicalCoverage.rightExtent)
        val heightScale =
            (observation.topExtent + observation.bottomExtent) /
                (canonicalCoverage.topExtent + canonicalCoverage.bottomExtent)
        if (!containScale.isFinite() || containScale <= 1e-6 || !widthScale.isFinite() || !heightScale.isFinite()) {
            return null
        }

        return ContainScaleEstimate(
            containScale = containScale,
            widthScale = widthScale,
            heightScale = heightScale,
            edgeScales = edgeScales,
        )
    }

    private fun collectScaleComponents(scaleEstimate: ScaleEstimate): List<Double> {
        return listOf(
            scaleEstimate.axisScale.x,
            scaleEstimate.axisScale.y,
            scaleEstimate.axisScale.z,
        )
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
        scale: Vec3,
        pivotReference: TranslationPivotReference?,
    ): Vec3 {
        val placementOffset = rotation.rotate(scalePoint(rigProfile.fitMetrics.placementOffset, scale))
        val translationPivot = pivotReference

        return if (translationPivot != null) {
            translationPivot.live - rotation.rotate(scalePoint(translationPivot.canonical, scale)) + placementOffset
        } else {
            estimateAnchorAverageTranslation(liveAnchors, rotation, scale) + placementOffset
        }
    }

    private fun applyCenterCorrections(
        baseTranslation: Vec3,
        rotation: Quaternion,
        scale: Vec3,
        faceBasis: FaceBasis,
        pivotReference: TranslationPivotReference?,
        coverageObservation: CoverageObservation?,
    ): Vec3 {
        val reference = pivotReference ?: return baseTranslation
        val observation = coverageObservation ?: return baseTranslation
        val deltaUp = verticalCenterDelta(
            baseTranslation = baseTranslation,
            rotation = rotation,
            scale = scale,
            faceBasis = faceBasis,
            reference = reference,
            observation = observation,
        )
        val deltaRight = horizontalCenterDelta(
            baseTranslation = baseTranslation,
            rotation = rotation,
            scale = scale,
            faceBasis = faceBasis,
            reference = reference,
            observation = observation,
        )
        return baseTranslation + (faceBasis.up * deltaUp) + (faceBasis.right * deltaRight)
    }

    private fun verticalCenterDelta(
        baseTranslation: Vec3,
        rotation: Quaternion,
        scale: Vec3,
        faceBasis: FaceBasis,
        reference: TranslationPivotReference,
        observation: CoverageObservation,
    ): Double {
        val liveVerticalCenterAlongUp = reference.live.dot(faceBasis.up) + observation.verticalMidpointOffset
        val maskVerticalCenterAlongUp = transformedOutlineMidpointAlongAxis(
            rotation = rotation,
            scale = scale,
            translation = baseTranslation,
            axis = faceBasis.up,
            firstOutlineName = "top",
            secondOutlineName = "bottom",
        )
        if (!liveVerticalCenterAlongUp.isFinite() || !maskVerticalCenterAlongUp.isFinite()) {
            return 0.0
        }
        val delta = liveVerticalCenterAlongUp - maskVerticalCenterAlongUp
        if (!delta.isFinite()) {
            return 0.0
        }
        return delta
    }

    private fun horizontalCenterDelta(
        baseTranslation: Vec3,
        rotation: Quaternion,
        scale: Vec3,
        faceBasis: FaceBasis,
        reference: TranslationPivotReference,
        observation: CoverageObservation,
    ): Double {
        val totalHorizontalExtent = observation.leftExtent + observation.rightExtent
        if (totalHorizontalExtent <= 1e-6) {
            return 0.0
        }

        val observedHorizontalCenterAlongRight =
            reference.live.dot(faceBasis.right) + ((observation.rightExtent - observation.leftExtent) * 0.5)
        val maskHorizontalCenterAlongRight = transformedOutlineMidpointAlongAxis(
            rotation = rotation,
            scale = scale,
            translation = baseTranslation,
            axis = faceBasis.right,
            firstOutlineName = "left",
            secondOutlineName = "right",
        )
        if (!observedHorizontalCenterAlongRight.isFinite() || !maskHorizontalCenterAlongRight.isFinite()) {
            return 0.0
        }

        val rawDeltaRight = observedHorizontalCenterAlongRight - maskHorizontalCenterAlongRight
        if (!rawDeltaRight.isFinite()) {
            return 0.0
        }

        val silhouetteAsymmetryRatio =
            abs(observation.rightExtent - observation.leftExtent) /
                totalHorizontalExtent.coerceAtLeast(1e-6)
        val yawSignal = if (canonicalRightAxis.length() <= 1e-6) {
            0.0
        } else {
            abs(faceBasis.front.dot(canonicalRightAxis))
        }
        val activationSignal = max(silhouetteAsymmetryRatio, yawSignal)
        val lateralBlend =
            smoothstep(
                edge0 = lateralActivationStart,
                edge1 = lateralActivationEnd,
                value = activationSignal,
            ) * maxLateralBlend
        if (lateralBlend <= 1e-6) {
            return 0.0
        }

        val maxLateralShift = (totalHorizontalExtent * lateralShiftRatio)
            .coerceIn(minLateralShift, maxLateralShiftLimit)
        return rawDeltaRight.coerceIn(-maxLateralShift, maxLateralShift) * lateralBlend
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
            verticalMidpointOffset = (topExtent - bottomExtent) * 0.5,
        )
    }

    private fun estimateAnchorAverageTranslation(
        liveAnchors: Map<MaskAnchorVertex, Vec3>,
        rotation: Quaternion,
        scale: Vec3,
    ): Vec3 {
        return liveAnchors.entries
            .map { (anchor, livePoint) ->
                livePoint - rotation.rotate(scalePoint(rigProfile.canonicalize(anchor.position), scale))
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
            verticalMidpointOffset = (topExtent - bottomExtent) * 0.5,
        )
    }

    private fun effectiveCanonicalOutlinePoint(
        name: String,
        pivotReference: TranslationPivotReference,
    ): Vec3 {
        return rigProfile.canonicalOutlinePosition(name) - pivotReference.canonical + rigProfile.fitMetrics.placementOffset
    }

    private fun transformedOutlineMidpointAlongAxis(
        rotation: Quaternion,
        scale: Vec3,
        translation: Vec3,
        axis: Vec3,
        firstOutlineName: String,
        secondOutlineName: String,
    ): Double {
        val first = rotation.rotate(scalePoint(rigProfile.canonicalOutlinePosition(firstOutlineName), scale)) + translation
        val second = rotation.rotate(scalePoint(rigProfile.canonicalOutlinePosition(secondOutlineName), scale)) + translation
        return (first.dot(axis) + second.dot(axis)) * 0.5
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

    private fun smoothstep(
        edge0: Double,
        edge1: Double,
        value: Double,
    ): Double {
        if (edge0 >= edge1) {
            return if (value >= edge1) 1.0 else 0.0
        }
        val t = clamp01((value - edge0) / (edge1 - edge0))
        return t * t * (3.0 - (2.0 * t))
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
        const val lateralActivationStart = 0.03
        const val lateralActivationEnd = 0.18
        const val maxLateralBlend = 0.90
        const val lateralShiftRatio = 0.30
        const val minLateralShift = 0.02
        const val maxLateralShiftLimit = 0.16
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
    val uniformScale: Double,
    val edgeScales: FaceFitEdgeScales?,
    val axisScale: Vec3,
    val widthCorrectionRatio: Double,
    val heightCorrectionRatio: Double,
)

private data class CoverageObservation(
    val leftExtent: Double,
    val rightExtent: Double,
    val topExtent: Double,
    val bottomExtent: Double,
    val verticalMidpointOffset: Double,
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
    val widthScale: Double,
    val heightScale: Double,
    val edgeScales: EdgeScales,
)

private data class AxisScaleEstimate(
    val axisScale: Vec3,
    val widthCorrectionRatio: Double,
    val heightCorrectionRatio: Double,
)
