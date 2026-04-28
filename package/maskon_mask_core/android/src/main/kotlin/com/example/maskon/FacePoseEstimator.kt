package com.example.maskon

import kotlin.math.abs
import kotlin.math.max

class FacePoseEstimator(
    private val rigProfile: MaskRigProfile,
) {
    private val conformitySolver = FaceConformitySolver(rigProfile)

    fun estimate(frame: TrackedFaceFrame): FacePose? {
        if (frame.landmarks468.size < MediaPipeCanonicalFace.LANDMARK_COUNT) {
            return null
        }

        val baseModelMatrix = frame.runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        val baseDecomposed = baseModelMatrix.decomposeSimilarity()
        val baseUniformScale = baseDecomposed.scale.averageComponent()
        if (!baseDecomposed.translation.isFinite() || !baseDecomposed.scale.isFinite() || baseUniformScale <= 1e-6) {
            return null
        }

        val solve = conformitySolver.solve(
            frame = frame,
            baseModelMatrix = baseModelMatrix,
            baseUniformScale = baseUniformScale,
        )
        val finalModelMatrix = frame.runtimeFaceMatrix * solve.localAttachMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        val finalDecomposed = finalModelMatrix.decomposeSimilarity()
        val finalUniformScale = finalDecomposed.scale.averageComponent()
        if (!finalDecomposed.translation.isFinite() || !finalDecomposed.scale.isFinite() || finalUniformScale <= 1e-6) {
            return null
        }

        return FacePose(
            position = finalDecomposed.translation,
            rotation = finalDecomposed.rotation,
            scale = uniformScaleVec(finalUniformScale),
            confidence = solve.confidence,
            trackingState = TrackingState.TRACKING,
            fitDebug = solve.fitDebug.copy(
                anchorScale = baseUniformScale,
                uniformScale = finalUniformScale,
                finalScale = finalUniformScale,
                scaleX = finalUniformScale,
                scaleY = finalUniformScale,
                scaleZ = finalUniformScale,
            ),
            modelMatrix = finalModelMatrix,
        )
    }

    fun reset() {
        conformitySolver.reset()
    }
}

internal class FaceConformitySolver(
    private val rigProfile: MaskRigProfile,
) {
    private var learnedFitMultiplier: Double? = null

    fun solve(
        frame: TrackedFaceFrame,
        baseModelMatrix: Matrix4f,
        baseUniformScale: Double,
    ): FaceConformitySolve {
        val origin = fitOriginInMediaPipeCanonical()
        val faceBounds = ScreenBounds.from(frame.overlayLandmarks468)
        val baseMaskBounds = projectedOutlineBounds(
            modelMatrix = baseModelMatrix,
            projection = frame.projection,
        )
        val coverMultiplier = estimateCoverMultiplier(
            faceBounds = faceBounds,
            maskBounds = baseMaskBounds,
        )
        updateLearnedMultiplier(
            frame = frame,
            coverMultiplier = coverMultiplier,
        )

        val fitMultiplier = learnedFitMultiplier ?: 1.0
        val localRotation = estimateLocalRotation(
            frame = frame,
            faceBounds = faceBounds,
            maskBounds = baseMaskBounds,
        )
        val scaleRotationAttach = localAttachMatrix(
            origin = origin,
            scaleMultiplier = fitMultiplier,
            localRotation = localRotation,
            localTranslation = Vec3.ZERO,
        )
        val scaledModelMatrix = frame.runtimeFaceMatrix * scaleRotationAttach * rigProfile.rawToMediaPipeCanonicalMatrix
        val scaledMaskBounds = projectedOutlineBounds(
            modelMatrix = scaledModelMatrix,
            projection = frame.projection,
        )
        val localTranslation = estimateLocalTranslation(
            frame = frame,
            faceBounds = faceBounds,
            maskBounds = scaledMaskBounds,
            scaleRotationAttach = scaleRotationAttach,
            origin = origin,
        )
        val finalAttach = localAttachMatrix(
            origin = origin,
            scaleMultiplier = fitMultiplier,
            localRotation = localRotation,
            localTranslation = localTranslation,
        )

        return FaceConformitySolve(
            localAttachMatrix = finalAttach,
            confidence = 1.0,
            fitDebug = FaceFitDebug(
                anchorScale = baseUniformScale,
                outlineScale = coverMultiplier ?: 1.0,
                uniformScale = baseUniformScale * fitMultiplier,
                finalScale = baseUniformScale * fitMultiplier,
                scaleX = baseUniformScale * fitMultiplier,
                scaleY = baseUniformScale * fitMultiplier,
                scaleZ = baseUniformScale * fitMultiplier,
                widthCorrectionRatio = fitMultiplier,
                heightCorrectionRatio = fitMultiplier,
                edgeScales = FaceFitEdgeScales(
                    left = fitMultiplier,
                    right = fitMultiplier,
                    top = fitMultiplier,
                    bottom = fitMultiplier,
                ),
            ),
        )
    }

    fun reset() {
        learnedFitMultiplier = null
    }

    private fun fitOriginInMediaPipeCanonical(): Vec3 {
        val originAnchor = rigProfile.fitAnchors.firstOrNull { anchor ->
            anchor.name == rigProfile.fitMetrics.originAnchor
        } ?: rigProfile.fitAnchors.firstOrNull { anchor ->
            anchor.name == "noseBridge"
        }
        return rigProfile.rawToMediaPipeCanonicalMatrix.transformPoint(
            originAnchor?.position ?: Vec3.ZERO,
        )
    }

    private fun estimateCoverMultiplier(
        faceBounds: ScreenBounds?,
        maskBounds: ScreenBounds?,
    ): Double? {
        val face = faceBounds ?: return null
        val mask = maskBounds ?: return null
        if (face.width <= minimumScreenSpan || face.height <= minimumScreenSpan ||
            mask.width <= minimumScreenSpan || mask.height <= minimumScreenSpan
        ) {
            return null
        }

        val widthMultiplier = face.width / mask.width
        val heightMultiplier = face.height / mask.height
        val multiplier = max(widthMultiplier, heightMultiplier) * coverSafetyMargin
        if (!multiplier.isFinite() || multiplier <= 0.0) {
            return null
        }
        return multiplier.coerceIn(1.0, maxLearnedMultiplier)
    }

    private fun updateLearnedMultiplier(
        frame: TrackedFaceFrame,
        coverMultiplier: Double?,
    ) {
        val observed = coverMultiplier ?: return
        val previous = learnedFitMultiplier
        val nearFrontal = isNearFrontal(frame.runtimeFaceMatrix)
        if (previous == null) {
            if (nearFrontal) {
                learnedFitMultiplier = observed
            }
            return
        }
        if (!nearFrontal) {
            return
        }

        val next = if (observed > previous) {
            previous + ((observed - previous) * growAlpha)
        } else {
            previous + ((observed - previous) * shrinkAlpha)
        }
        learnedFitMultiplier = next.coerceIn(1.0, maxLearnedMultiplier)
    }

    private fun estimateLocalRotation(
        frame: TrackedFaceFrame,
        faceBounds: ScreenBounds?,
        maskBounds: ScreenBounds?,
    ): Quaternion {
        val face = faceBounds ?: return Quaternion.identity()
        val mask = maskBounds ?: return Quaternion.identity()
        if (face.width <= minimumScreenSpan || mask.width <= minimumScreenSpan) {
            return Quaternion.identity()
        }

        val leftDeficit = (mask.left - face.left).coerceAtLeast(0.0)
        val rightDeficit = (face.right - mask.right).coerceAtLeast(0.0)
        val sideSignal = (rightDeficit - leftDeficit) / face.width.coerceAtLeast(minimumScreenSpan)
        val yawSignal = yawMagnitude(frame.runtimeFaceMatrix)
        val yawDegrees = (sideSignal * sideRotationDegrees * yawSignal)
            .coerceIn(-maxSideRotationDegrees, maxSideRotationDegrees)
        if (abs(yawDegrees) <= 1e-6) {
            return Quaternion.identity()
        }
        return Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), yawDegrees)
    }

    private fun estimateLocalTranslation(
        frame: TrackedFaceFrame,
        faceBounds: ScreenBounds?,
        maskBounds: ScreenBounds?,
        scaleRotationAttach: Matrix4f,
        origin: Vec3,
    ): Vec3 {
        val face = faceBounds ?: return Vec3.ZERO
        val mask = maskBounds ?: return Vec3.ZERO
        if (face.width <= minimumScreenSpan || face.height <= minimumScreenSpan ||
            mask.width <= minimumScreenSpan || mask.height <= minimumScreenSpan
        ) {
            return Vec3.ZERO
        }

        val desiredScreenDelta = Vec3(
            x = (face.centerX - mask.centerX).coerceIn(-maxScreenCenterCorrection, maxScreenCenterCorrection),
            y = (face.centerY - mask.centerY).coerceIn(-maxScreenCenterCorrection, maxScreenCenterCorrection),
            z = 0.0,
        )
        val xDerivative = screenDerivativeForLocalTranslation(
            frame = frame,
            scaleRotationAttach = scaleRotationAttach,
            origin = origin,
            delta = Vec3(1.0, 0.0, 0.0),
        )
        val yDerivative = screenDerivativeForLocalTranslation(
            frame = frame,
            scaleRotationAttach = scaleRotationAttach,
            origin = origin,
            delta = Vec3(0.0, 1.0, 0.0),
        )
        val xySolve = solve2x2(
            a = xDerivative.x,
            b = yDerivative.x,
            c = xDerivative.y,
            d = yDerivative.y,
            x = desiredScreenDelta.x,
            y = desiredScreenDelta.y,
        )

        val outlineWidth = mediaPipeOutlineWidth().coerceAtLeast(1e-6)
        val outlineHeight = mediaPipeOutlineHeight().coerceAtLeast(1e-6)
        val xOffset = (xySolve?.x ?: 0.0).coerceIn(-outlineWidth * maxLocalXRatio, outlineWidth * maxLocalXRatio)
        val yOffset = (xySolve?.y ?: 0.0).coerceIn(-outlineHeight * maxLocalYRatio, outlineHeight * maxLocalYRatio)
        val zOffset = (outlineWidth * outwardClearanceRatio)
            .coerceIn(0.0, outlineWidth * maxOutwardClearanceRatio)

        return Vec3(xOffset, yOffset, zOffset)
    }

    private fun screenDerivativeForLocalTranslation(
        frame: TrackedFaceFrame,
        scaleRotationAttach: Matrix4f,
        origin: Vec3,
        delta: Vec3,
    ): Vec3 {
        val baseAttach = localAttachMatrix(
            origin = origin,
            scaleMultiplier = 1.0,
            localRotation = Quaternion.identity(),
            localTranslation = Vec3.ZERO,
        ) * scaleRotationAttach
        val shiftedAttach = translationMatrix(delta) * baseAttach
        val baseModel = frame.runtimeFaceMatrix * baseAttach * rigProfile.rawToMediaPipeCanonicalMatrix
        val shiftedModel = frame.runtimeFaceMatrix * shiftedAttach * rigProfile.rawToMediaPipeCanonicalMatrix
        val rawOrigin = rigProfile.fitAnchors.firstOrNull { anchor ->
            anchor.name == rigProfile.fitMetrics.originAnchor
        }?.position ?: Vec3.ZERO
        val base = frame.projection.projectCameraPoint(baseModel.transformPoint(rawOrigin))
        val shifted = frame.projection.projectCameraPoint(shiftedModel.transformPoint(rawOrigin))
        return Vec3(
            x = shifted.x - base.x,
            y = shifted.y - base.y,
            z = 0.0,
        )
    }

    private fun projectedOutlineBounds(
        modelMatrix: Matrix4f,
        projection: FittedProjection,
    ): ScreenBounds? {
        return ScreenBounds.from(
            rigProfile.fitOutline.vertices.map { outlineVertex ->
                projection.projectCameraPoint(
                    modelMatrix.transformPoint(outlineVertex.position),
                )
            },
        )
    }

    private fun mediaPipeOutlineWidth(): Double {
        val left = rigProfile.rawToMediaPipeCanonicalMatrix.transformPoint(rigProfile.fitOutline.left.position)
        val right = rigProfile.rawToMediaPipeCanonicalMatrix.transformPoint(rigProfile.fitOutline.right.position)
        return (right - left).length()
    }

    private fun mediaPipeOutlineHeight(): Double {
        val top = rigProfile.rawToMediaPipeCanonicalMatrix.transformPoint(rigProfile.fitOutline.top.position)
        val bottom = rigProfile.rawToMediaPipeCanonicalMatrix.transformPoint(rigProfile.fitOutline.bottom.position)
        return (top - bottom).length()
    }

    private fun localAttachMatrix(
        origin: Vec3,
        scaleMultiplier: Double,
        localRotation: Quaternion,
        localTranslation: Vec3,
    ): Matrix4f {
        return translationMatrix(localTranslation) *
            translationMatrix(origin) *
            Matrix4f.compose(
                translation = Vec3.ZERO,
                rotation = localRotation,
                scale = uniformScaleVec(scaleMultiplier),
            ) *
            translationMatrix(origin * -1.0)
    }

    private fun translationMatrix(translation: Vec3): Matrix4f {
        return Matrix4f.compose(
            translation = translation,
            rotation = Quaternion.identity(),
            scale = Vec3.ONE,
        )
    }

    private fun solve2x2(
        a: Double,
        b: Double,
        c: Double,
        d: Double,
        x: Double,
        y: Double,
    ): Vec3? {
        val determinant = (a * d) - (b * c)
        if (!determinant.isFinite() || abs(determinant) <= 1e-9) {
            return null
        }
        val localX = ((x * d) - (b * y)) / determinant
        val localY = ((a * y) - (x * c)) / determinant
        if (!localX.isFinite() || !localY.isFinite()) {
            return null
        }
        return Vec3(localX, localY, 0.0)
    }

    private fun isNearFrontal(runtimeFaceMatrix: Matrix4f): Boolean {
        val decomposed = runtimeFaceMatrix.decomposeSimilarity()
        val front = decomposed.rotation.rotate(Vec3(0.0, 0.0, 1.0)).normalized()
        return abs(front.x) <= nearFrontalAxisLimit && abs(front.y) <= nearFrontalAxisLimit
    }

    private fun yawMagnitude(runtimeFaceMatrix: Matrix4f): Double {
        val decomposed = runtimeFaceMatrix.decomposeSimilarity()
        val front = decomposed.rotation.rotate(Vec3(0.0, 0.0, 1.0)).normalized()
        return abs(front.x).coerceIn(0.0, 1.0)
    }

    private companion object {
        const val coverSafetyMargin = 1.08
        const val maxLearnedMultiplier = 1.32
        const val growAlpha = 0.35
        const val shrinkAlpha = 0.08
        const val nearFrontalAxisLimit = 0.22
        const val minimumScreenSpan = 1e-4
        const val maxScreenCenterCorrection = 0.12
        const val maxLocalXRatio = 0.16
        const val maxLocalYRatio = 0.12
        const val outwardClearanceRatio = 0.0035
        const val maxOutwardClearanceRatio = 0.006
        const val sideRotationDegrees = 14.0
        const val maxSideRotationDegrees = 5.0
    }
}

internal data class FaceConformitySolve(
    val localAttachMatrix: Matrix4f,
    val confidence: Double,
    val fitDebug: FaceFitDebug,
)

private data class ScreenBounds(
    val left: Double,
    val right: Double,
    val top: Double,
    val bottom: Double,
) {
    val width: Double
        get() = right - left

    val height: Double
        get() = bottom - top

    val centerX: Double
        get() = (left + right) * 0.5

    val centerY: Double
        get() = (top + bottom) * 0.5

    companion object {
        fun from(points: List<OverlayPoint>): ScreenBounds? {
            val finite = points.filter { point ->
                point.x.isFinite() && point.y.isFinite()
            }
            if (finite.size < 4) {
                return null
            }

            val left = finite.minOf { it.x }
            val right = finite.maxOf { it.x }
            val top = finite.minOf { it.y }
            val bottom = finite.maxOf { it.y }
            if (!left.isFinite() || !right.isFinite() || !top.isFinite() || !bottom.isFinite()) {
                return null
            }
            if (right - left <= 1e-6 || bottom - top <= 1e-6) {
                return null
            }
            return ScreenBounds(
                left = left,
                right = right,
                top = top,
                bottom = bottom,
            )
        }
    }
}
