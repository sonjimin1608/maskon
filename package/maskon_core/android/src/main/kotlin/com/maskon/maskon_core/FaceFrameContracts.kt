package com.maskon.maskon_core

import android.util.Log
import com.google.mediapipe.tasks.components.containers.Category
import com.google.mediapipe.tasks.components.containers.NormalizedLandmark
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarkerResult

object FaceRuntimeContract {
    const val runtimeLandmarkCount: Int = 478
    const val legacyBaseLandmarkCount: Int = 468
    const val blendshapeCount: Int = 52
}

data class FaceLandmark478(
    val x: Float,
    val y: Float,
    val z: Float,
    val visibility: Float? = null,
    val presence: Float? = null,
)

data class BlendshapeScore(
    val categoryName: String,
    val displayName: String,
    val score: Float,
    val index: Int,
)

data class BlendshapeScores52(
    val entries: List<BlendshapeScore>,
) {
    val byCategoryName: Map<String, Float> = entries.associate { it.categoryName to it.score }
    val byDisplayName: Map<String, Float> = entries
        .filter { it.displayName.isNotBlank() }
        .associate { it.displayName to it.score }

    init {
        require(entries.size <= FaceRuntimeContract.blendshapeCount) {
            "blendshapeScores52 accepts at most ${FaceRuntimeContract.blendshapeCount} entries"
        }
    }

    companion object {
        val EMPTY = BlendshapeScores52(emptyList())
    }
}

enum class FaceFrameValidity {
    VALID,
    NO_FACE,
    INVALID_LANDMARK_COUNT,
}

data class FaceFrame(
    val timestamp: Long,
    val landmarks478: List<FaceLandmark478>,
    val blendshapeScores52: BlendshapeScores52,
    val trackingConfidence: Float,
    val facePresent: Boolean,
    val validity: FaceFrameValidity,
) {
    init {
        if (facePresent) {
            require(landmarks478.size == FaceRuntimeContract.runtimeLandmarkCount) {
                "facePresent FaceFrame requires ${FaceRuntimeContract.runtimeLandmarkCount} landmarks"
            }
        }
    }

    companion object {
        fun noFace(
            timestamp: Long,
            validity: FaceFrameValidity = FaceFrameValidity.NO_FACE,
        ): FaceFrame = FaceFrame(
            timestamp = timestamp,
            landmarks478 = emptyList(),
            blendshapeScores52 = BlendshapeScores52.EMPTY,
            trackingConfidence = 0f,
            facePresent = false,
            validity = validity,
        )
    }
}

data class Matrix4x4(
    val columnMajor: List<Float>,
) {
    init {
        require(columnMajor.size == SIZE) { "Matrix4x4 requires $SIZE values" }
    }

    companion object {
        private const val SIZE = 16

        fun fromColumnMajor(values: FloatArray): Matrix4x4 = Matrix4x4(values.toList())
    }
}

enum class PoseFrameSpace {
    MEDIAPIPE_CAMERA,
    ENGINE_WORLD,
    RIG_LOCAL,
}

data class PoseFrame(
    val timestamp: Long,
    val matrix: Matrix4x4?,
    val space: PoseFrameSpace,
    val trackingConfidence: Float,
    val facePresent: Boolean,
)

enum class RigControlKind {
    BLENDSHAPE,
    BONE,
    VISIBILITY,
}

data class RigControl(
    val name: String,
    val kind: RigControlKind,
    val value: Float,
)

data class RigControlFrame(
    val timestamp: Long,
    val controlsByName: Map<String, RigControl>,
    val trackingConfidence: Float,
    val facePresent: Boolean,
)

data class RenderableKey(
    val assetId: String,
    val nodeName: String? = null,
    val meshName: String? = null,
)

data class MorphTargetKey(
    val targetName: String,
    val targetIndex: Int? = null,
)

data class RenderableMorphBinding(
    val renderableKey: RenderableKey,
    val morphTarget: MorphTargetKey,
    val controlName: String,
    val weightScale: Float = 1f,
    val weightBias: Float = 0f,
)

object Legacy468Adapter {
    fun canAdapt(frame: FaceFrame): Boolean =
        frame.facePresent && frame.landmarks478.size >= FaceRuntimeContract.legacyBaseLandmarkCount

    fun landmarks468(frame: FaceFrame): List<FaceLandmark478> {
        if (!canAdapt(frame)) return emptyList()
        return frame.landmarks478.take(FaceRuntimeContract.legacyBaseLandmarkCount)
    }
}

object FaceFrameExtractor {
    fun fromFaceLandmarkerResult(result: FaceLandmarkerResult): FaceFrame {
        val landmarks = result.faceLandmarks().firstOrNull()
        if (landmarks == null) {
            warnInvalidLandmarkCount(result.timestampMs(), 0)
            return FaceFrame.noFace(result.timestampMs())
        }

        if (landmarks.size != FaceRuntimeContract.runtimeLandmarkCount) {
            warnInvalidLandmarkCount(result.timestampMs(), landmarks.size)
            return FaceFrame.noFace(
                timestamp = result.timestampMs(),
                validity = FaceFrameValidity.INVALID_LANDMARK_COUNT,
            )
        }

        val landmarks478 = landmarks.map { it.toContractLandmark() }
        return FaceFrame(
            timestamp = result.timestampMs(),
            landmarks478 = landmarks478,
            blendshapeScores52 = result.toBlendshapeScores52(),
            trackingConfidence = landmarks478.trackingConfidenceOrDefault(),
            facePresent = true,
            validity = FaceFrameValidity.VALID,
        )
    }

    private fun NormalizedLandmark.toContractLandmark(): FaceLandmark478 =
        FaceLandmark478(
            x = x(),
            y = y(),
            z = z(),
            visibility = visibility().orElse(null),
            presence = presence().orElse(null),
        )

    private fun FaceLandmarkerResult.toBlendshapeScores52(): BlendshapeScores52 {
        val categories = faceBlendshapes().orElse(emptyList()).firstOrNull().orEmpty()
        val entries = categories
            .take(FaceRuntimeContract.blendshapeCount)
            .map { it.toBlendshapeScore() }
        return BlendshapeScores52(entries)
    }

    private fun Category.toBlendshapeScore(): BlendshapeScore =
        BlendshapeScore(
            categoryName = categoryName(),
            displayName = displayName(),
            score = score(),
            index = index(),
        )

    private fun List<FaceLandmark478>.trackingConfidenceOrDefault(): Float {
        val presences = mapNotNull { it.presence }
        if (presences.isEmpty()) return 1f
        return presences.average().toFloat().coerceIn(0f, 1f)
    }

    private fun warnInvalidLandmarkCount(timestamp: Long, actualCount: Int) {
        Log.w(
            TAG,
            "Invalid FaceFrame landmark count at $timestamp: " +
                "expected=${FaceRuntimeContract.runtimeLandmarkCount}, actual=$actualCount",
        )
    }

    private const val TAG = "MaskonFaceFrame"
}
