package com.maskon.maskon_core

import com.google.mediapipe.tasks.components.containers.NormalizedLandmark
import kotlin.math.atan2
import kotlin.math.sqrt

data class ProxyAttachmentPose(
    val center: PoseVector3,
    val faceWidth: Float,
    val rootScale: Float,
    val rollRadians: Float,
    val rootMatrix: PoseMatrix4,
) {
    fun withRootScale(rootScale: Float, bindCalibration: PoseMatrix4): ProxyAttachmentPose =
        copy(
            rootScale = rootScale,
            rootMatrix = ProxyAttachmentPoseEstimator.buildRootMatrix(
                center = center,
                rootScale = rootScale,
                rollRadians = rollRadians,
                bindCalibration = bindCalibration,
            ),
        )
}

object ProxyAttachmentPoseEstimator {
    data class Config(
        val coordScaleX: Float = 0.4f,
        val coordScaleY: Float = 0.45f,
        val viewportXScale: Float = 1f,
        val viewportXOffset: Float = 0f,
        val viewportYScale: Float = 1f,
        val viewportYOffset: Float = 0f,
        val targetFaceWidthMeters: Float = 0.19f,
        val faceWidthMultiplier: Float = 1.08f,
        val minRootScale: Float = 0.25f,
        val maxRootScale: Float = 3.5f,
        val rootZ: Float = 0f,
        val minMappedFaceWidth: Float = 0.02f,
        val maxMappedFaceWidth: Float = 1.2f,
        val minNormalizedCoordinate: Float = -0.5f,
        val maxNormalizedCoordinate: Float = 1.5f,
    )

    fun estimate(
        landmarks: List<FaceLandmark478>,
        bindCalibration: PoseMatrix4,
        config: Config = Config(),
    ): ProxyAttachmentPose? {
        if (landmarks.size <= REQUIRED_MAX_INDEX) return null
        if (!hasPlausibleFaceAnchors(landmarks, config)) return null

        val center = averageMappedPoint(landmarks, CENTER_INDICES, config) ?: return null
        val faceWidth = estimateFaceWidth(landmarks, config) ?: return null
        if (faceWidth < config.minMappedFaceWidth || faceWidth > config.maxMappedFaceWidth) return null

        val eyeLeft = mappedPoint(landmarks, LEFT_EYE_OUTER, config) ?: return null
        val eyeRight = mappedPoint(landmarks, RIGHT_EYE_OUTER, config) ?: return null
        val rollRadians = atan2(eyeRight.y - eyeLeft.y, eyeRight.x - eyeLeft.x)
        val desiredFaceWidth = faceWidth * config.faceWidthMultiplier
        val rootScale = (desiredFaceWidth / config.targetFaceWidthMeters)
            .coerceIn(config.minRootScale, config.maxRootScale)
        val rootCenter = PoseVector3(center.x, center.y, config.rootZ)

        return ProxyAttachmentPose(
            center = rootCenter,
            faceWidth = faceWidth,
            rootScale = rootScale,
            rollRadians = rollRadians,
            rootMatrix = buildRootMatrix(
                center = rootCenter,
                rootScale = rootScale,
                rollRadians = rollRadians,
                bindCalibration = bindCalibration,
            ),
        )
    }

    fun estimateFromNormalizedLandmarks(
        landmarks: List<NormalizedLandmark>,
        bindCalibration: PoseMatrix4,
        config: Config = Config(),
    ): ProxyAttachmentPose? {
        if (landmarks.size <= REQUIRED_MAX_INDEX) return null
        if (!hasPlausibleNormalizedFaceAnchors(landmarks, config)) return null

        val center = averageMappedNormalizedPoint(landmarks, CENTER_INDICES, config) ?: return null
        val faceWidth = estimateNormalizedFaceWidth(landmarks, config) ?: return null
        if (faceWidth < config.minMappedFaceWidth || faceWidth > config.maxMappedFaceWidth) return null

        val eyeLeft = mappedNormalizedPoint(landmarks, LEFT_EYE_OUTER, config) ?: return null
        val eyeRight = mappedNormalizedPoint(landmarks, RIGHT_EYE_OUTER, config) ?: return null
        val rollRadians = atan2(eyeRight.y - eyeLeft.y, eyeRight.x - eyeLeft.x)
        val desiredFaceWidth = faceWidth * config.faceWidthMultiplier
        val rootScale = (desiredFaceWidth / config.targetFaceWidthMeters)
            .coerceIn(config.minRootScale, config.maxRootScale)
        val rootCenter = PoseVector3(center.x, center.y, config.rootZ)

        return ProxyAttachmentPose(
            center = rootCenter,
            faceWidth = faceWidth,
            rootScale = rootScale,
            rollRadians = rollRadians,
            rootMatrix = buildRootMatrix(
                center = rootCenter,
                rootScale = rootScale,
                rollRadians = rollRadians,
                bindCalibration = bindCalibration,
            ),
        )
    }

    fun estimateFromPackedNormalizedLandmarks(
        landmarks: FloatArray,
        bindCalibration: PoseMatrix4,
        config: Config = Config(),
    ): ProxyAttachmentPose? {
        if (landmarks.size < (REQUIRED_MAX_INDEX + 1) * 3) return null
        if (!hasPlausiblePackedNormalizedFaceAnchors(landmarks, config)) return null

        val center = averageMappedPackedNormalizedPoint(landmarks, CENTER_INDICES, config) ?: return null
        val faceWidth = estimatePackedNormalizedFaceWidth(landmarks, config) ?: return null
        if (faceWidth < config.minMappedFaceWidth || faceWidth > config.maxMappedFaceWidth) return null

        val eyeLeft = mappedPackedNormalizedPoint(landmarks, LEFT_EYE_OUTER, config) ?: return null
        val eyeRight = mappedPackedNormalizedPoint(landmarks, RIGHT_EYE_OUTER, config) ?: return null
        val rollRadians = atan2(eyeRight.y - eyeLeft.y, eyeRight.x - eyeLeft.x)
        val desiredFaceWidth = faceWidth * config.faceWidthMultiplier
        val rootScale = (desiredFaceWidth / config.targetFaceWidthMeters)
            .coerceIn(config.minRootScale, config.maxRootScale)
        val rootCenter = PoseVector3(center.x, center.y, config.rootZ)

        return ProxyAttachmentPose(
            center = rootCenter,
            faceWidth = faceWidth,
            rootScale = rootScale,
            rollRadians = rollRadians,
            rootMatrix = buildRootMatrix(
                center = rootCenter,
                rootScale = rootScale,
                rollRadians = rollRadians,
                bindCalibration = bindCalibration,
            ),
        )
    }

    fun buildRootMatrix(
        center: PoseVector3,
        rootScale: Float,
        rollRadians: Float,
        bindCalibration: PoseMatrix4,
    ): PoseMatrix4 =
        PoseMatrix4.translation(center.x, center.y, center.z)
            .times(PoseMatrix4.rotationZRadians(rollRadians))
            .times(PoseMatrix4.scale(rootScale, rootScale, rootScale))
            .times(bindCalibration)

    private fun estimateFaceWidth(
        landmarks: List<FaceLandmark478>,
        config: Config,
    ): Float? {
        val candidates = listOfNotNull(
            mappedDistance(landmarks, LEFT_FACE_OUTER, RIGHT_FACE_OUTER, config),
            mappedDistance(landmarks, LEFT_EYE_OUTER, RIGHT_EYE_OUTER, config)?.times(2.45f),
            mappedDistance(landmarks, LEFT_MOUTH_CORNER, RIGHT_MOUTH_CORNER, config)?.times(2.75f),
        ).filter { it.isFinite() && it > 0f }
        return candidates.maxOrNull()
    }

    private fun hasPlausibleFaceAnchors(
        landmarks: List<FaceLandmark478>,
        config: Config,
    ): Boolean {
        for (index in REQUIRED_ANCHOR_INDICES) {
            val landmark = landmarks.getOrNull(index) ?: return false
            if (!isPlausibleNormalizedCoordinate(landmark.x, config) ||
                !isPlausibleNormalizedCoordinate(landmark.y, config)
            ) return false
        }
        return true
    }

    private fun hasPlausibleNormalizedFaceAnchors(
        landmarks: List<NormalizedLandmark>,
        config: Config,
    ): Boolean {
        for (index in REQUIRED_ANCHOR_INDICES) {
            val landmark = landmarks.getOrNull(index) ?: return false
            if (!isPlausibleNormalizedCoordinate(landmark.x(), config) ||
                !isPlausibleNormalizedCoordinate(landmark.y(), config)
            ) return false
        }
        return true
    }

    private fun hasPlausiblePackedNormalizedFaceAnchors(
        landmarks: FloatArray,
        config: Config,
    ): Boolean {
        for (index in REQUIRED_ANCHOR_INDICES) {
            val offset = index * 3
            if (offset + 1 >= landmarks.size) return false
            if (!isPlausibleNormalizedCoordinate(landmarks[offset], config) ||
                !isPlausibleNormalizedCoordinate(landmarks[offset + 1], config)
            ) return false
        }
        return true
    }

    private fun estimateNormalizedFaceWidth(
        landmarks: List<NormalizedLandmark>,
        config: Config,
    ): Float? {
        val candidates = listOfNotNull(
            mappedNormalizedDistance(landmarks, LEFT_FACE_OUTER, RIGHT_FACE_OUTER, config),
            mappedNormalizedDistance(landmarks, LEFT_EYE_OUTER, RIGHT_EYE_OUTER, config)?.times(2.45f),
            mappedNormalizedDistance(landmarks, LEFT_MOUTH_CORNER, RIGHT_MOUTH_CORNER, config)?.times(2.75f),
        ).filter { it.isFinite() && it > 0f }
        return candidates.maxOrNull()
    }

    private fun estimatePackedNormalizedFaceWidth(
        landmarks: FloatArray,
        config: Config,
    ): Float? {
        val candidates = listOfNotNull(
            mappedPackedNormalizedDistance(landmarks, LEFT_FACE_OUTER, RIGHT_FACE_OUTER, config),
            mappedPackedNormalizedDistance(landmarks, LEFT_EYE_OUTER, RIGHT_EYE_OUTER, config)?.times(2.45f),
            mappedPackedNormalizedDistance(landmarks, LEFT_MOUTH_CORNER, RIGHT_MOUTH_CORNER, config)?.times(2.75f),
        ).filter { it.isFinite() && it > 0f }
        return candidates.maxOrNull()
    }

    private fun averageMappedPoint(
        landmarks: List<FaceLandmark478>,
        indices: IntArray,
        config: Config,
    ): MappedPoint? {
        var sumX = 0f
        var sumY = 0f
        var count = 0
        for (index in indices) {
            val point = mappedPoint(landmarks, index, config) ?: continue
            sumX += point.x
            sumY += point.y
            count += 1
        }
        if (count == 0) return null
        return MappedPoint(sumX / count, sumY / count)
    }

    private fun mappedDistance(
        landmarks: List<FaceLandmark478>,
        a: Int,
        b: Int,
        config: Config,
    ): Float? {
        val pa = mappedPoint(landmarks, a, config) ?: return null
        val pb = mappedPoint(landmarks, b, config) ?: return null
        val dx = pa.x - pb.x
        val dy = pa.y - pb.y
        return sqrt(dx * dx + dy * dy)
    }

    private fun averageMappedNormalizedPoint(
        landmarks: List<NormalizedLandmark>,
        indices: IntArray,
        config: Config,
    ): MappedPoint? {
        var sumX = 0f
        var sumY = 0f
        var count = 0
        for (index in indices) {
            val point = mappedNormalizedPoint(landmarks, index, config) ?: continue
            sumX += point.x
            sumY += point.y
            count += 1
        }
        if (count == 0) return null
        return MappedPoint(sumX / count, sumY / count)
    }

    private fun averageMappedPackedNormalizedPoint(
        landmarks: FloatArray,
        indices: IntArray,
        config: Config,
    ): MappedPoint? {
        var sumX = 0f
        var sumY = 0f
        var count = 0
        for (index in indices) {
            val point = mappedPackedNormalizedPoint(landmarks, index, config) ?: continue
            sumX += point.x
            sumY += point.y
            count += 1
        }
        if (count == 0) return null
        return MappedPoint(sumX / count, sumY / count)
    }

    private fun mappedNormalizedDistance(
        landmarks: List<NormalizedLandmark>,
        a: Int,
        b: Int,
        config: Config,
    ): Float? {
        val pa = mappedNormalizedPoint(landmarks, a, config) ?: return null
        val pb = mappedNormalizedPoint(landmarks, b, config) ?: return null
        val dx = pa.x - pb.x
        val dy = pa.y - pb.y
        return sqrt(dx * dx + dy * dy)
    }

    private fun mappedPackedNormalizedDistance(
        landmarks: FloatArray,
        a: Int,
        b: Int,
        config: Config,
    ): Float? {
        val pa = mappedPackedNormalizedPoint(landmarks, a, config) ?: return null
        val pb = mappedPackedNormalizedPoint(landmarks, b, config) ?: return null
        val dx = pa.x - pb.x
        val dy = pa.y - pb.y
        return sqrt(dx * dx + dy * dy)
    }

    private fun mappedPoint(
        landmarks: List<FaceLandmark478>,
        index: Int,
        config: Config,
    ): MappedPoint? {
        val landmark = landmarks.getOrNull(index) ?: return null
        if (!isPlausibleNormalizedCoordinate(landmark.x, config) ||
            !isPlausibleNormalizedCoordinate(landmark.y, config)
        ) return null
        val x = mapViewportX(landmark.x, config)
        val y = mapViewportY(landmark.y, config)
        return MappedPoint(
            x = (x * 2f - 1f) * config.coordScaleX,
            y = (1f - y * 2f) * config.coordScaleY,
        )
    }

    private fun mappedNormalizedPoint(
        landmarks: List<NormalizedLandmark>,
        index: Int,
        config: Config,
    ): MappedPoint? {
        val landmark = landmarks.getOrNull(index) ?: return null
        val x = landmark.x()
        val y = landmark.y()
        if (!isPlausibleNormalizedCoordinate(x, config) ||
            !isPlausibleNormalizedCoordinate(y, config)
        ) return null
        val mappedX = mapViewportX(x, config)
        val mappedY = mapViewportY(y, config)
        return MappedPoint(
            x = (mappedX * 2f - 1f) * config.coordScaleX,
            y = (1f - mappedY * 2f) * config.coordScaleY,
        )
    }

    private fun mappedPackedNormalizedPoint(
        landmarks: FloatArray,
        index: Int,
        config: Config,
    ): MappedPoint? {
        val offset = index * 3
        if (offset + 1 >= landmarks.size) return null
        val x = landmarks[offset]
        val y = landmarks[offset + 1]
        if (!isPlausibleNormalizedCoordinate(x, config) ||
            !isPlausibleNormalizedCoordinate(y, config)
        ) return null
        val mappedX = mapViewportX(x, config)
        val mappedY = mapViewportY(y, config)
        return MappedPoint(
            x = (mappedX * 2f - 1f) * config.coordScaleX,
            y = (1f - mappedY * 2f) * config.coordScaleY,
        )
    }

    private fun mapViewportX(x: Float, config: Config): Float =
        x * config.viewportXScale + config.viewportXOffset

    private fun mapViewportY(y: Float, config: Config): Float =
        y * config.viewportYScale + config.viewportYOffset

    private fun isPlausibleNormalizedCoordinate(
        value: Float,
        config: Config,
    ): Boolean =
        value.isFinite() &&
            value >= config.minNormalizedCoordinate &&
            value <= config.maxNormalizedCoordinate

    private data class MappedPoint(
        val x: Float,
        val y: Float,
    )

    private const val LEFT_FACE_OUTER = 234
    private const val RIGHT_FACE_OUTER = 454
    private const val LEFT_EYE_OUTER = 33
    private const val RIGHT_EYE_OUTER = 263
    private const val LEFT_MOUTH_CORNER = 61
    private const val RIGHT_MOUTH_CORNER = 291
    private val CENTER_INDICES = intArrayOf(1, 4, 5, 168, 197)
    private val REQUIRED_ANCHOR_INDICES = intArrayOf(
        LEFT_FACE_OUTER,
        RIGHT_FACE_OUTER,
        LEFT_EYE_OUTER,
        RIGHT_EYE_OUTER,
        LEFT_MOUTH_CORNER,
        RIGHT_MOUTH_CORNER,
        1,
        4,
        5,
        168,
        197,
    )
    private const val REQUIRED_MAX_INDEX = 454
}
