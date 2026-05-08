package com.maskon.maskon_core.expression

import kotlin.math.abs
import kotlin.math.max

object CoreExpressionControls {
    const val NEUTRAL = "neutral"
    const val JAW_OPEN = "jawOpen"
    const val SMILE_LEFT = "smileLeft"
    const val SMILE_RIGHT = "smileRight"
    const val WINK_LEFT = "winkLeft"
    const val WINK_RIGHT = "winkRight"
    const val FROWN = "frown"
    const val EYE_WIDE = "eyeWide"
    const val PUCKER = "pucker"
    const val BROW_INNER_UP = "browInnerUp"
    const val BROW_DOWN_LEFT = "browDownLeft"
    const val BROW_DOWN_RIGHT = "browDownRight"
}

object QaExpressionNames {
    const val NEUTRAL = "neutral"
    const val JAW_OPEN = "jawOpen"
    const val SMILE_LEFT = "smile L"
    const val SMILE_RIGHT = "smile R"
    const val WINK_LEFT = "wink L"
    const val WINK_RIGHT = "wink R"
    const val FROWN = "frown"
    const val EYE_WIDE = "eyeWide"
    const val PUCKER = "pucker"
}

object ExpressionControlDefaults {
    const val MIN_TRACKING_CONFIDENCE = 0.72f
    const val MAX_TRACKING_CONFIDENCE_DELTA = 0.035f
    const val MAX_HEAD_MOTION = 0.035f
    const val MAX_POSE_DELTA_DEGREES = 2.5f
    const val MAX_NEUTRAL_JAW_SCORE = 0.08f
    const val MAX_NEUTRAL_MOUTH_SCORE = 0.08f
    const val MAX_NEUTRAL_BLINK_SCORE = 0.08f
    const val DEADZONE = 0.035f
    const val DEFAULT_GAIN = 1.35f
    const val BLINK_GAIN = 0.45f
    const val DEFAULT_EMA_ALPHA = 0.35f
    const val BLINK_EMA_ALPHA = 0.7f
    const val CONTROL_CLAMP_MAX = 1f
}

data class ExpressionFrameInput(
    val blendshapes: Map<String, Float>,
    val trackingConfidence: Float,
    val yawDegrees: Float,
    val pitchDegrees: Float,
    val rollDegrees: Float,
    val headMotion: Float,
)

data class ExpressionControlFrame(
    val controls: Map<String, Float>,
    val baselineReady: Boolean,
    val baselineUpdated: Boolean,
)

enum class ExpressionBaselinePolicy {
    StableNeutral,
    VisibleFirst,
}

class ExpressionControlCalibrator(
    private val baselinePolicy: ExpressionBaselinePolicy = ExpressionBaselinePolicy.StableNeutral,
) {
    private val controlSpecs = listOf(
        ControlSpec(
            name = CoreExpressionControls.JAW_OPEN,
            sources = listOf(MediaPipeBlendshapes.JAW_OPEN),
        ),
        ControlSpec(
            name = CoreExpressionControls.SMILE_LEFT,
            sources = listOf(MediaPipeBlendshapes.MOUTH_SMILE_LEFT),
        ),
        ControlSpec(
            name = CoreExpressionControls.SMILE_RIGHT,
            sources = listOf(MediaPipeBlendshapes.MOUTH_SMILE_RIGHT),
        ),
        ControlSpec(
            name = CoreExpressionControls.WINK_LEFT,
            sources = listOf(MediaPipeBlendshapes.EYE_BLINK_LEFT),
            gain = ExpressionControlDefaults.BLINK_GAIN,
            emaAlpha = ExpressionControlDefaults.BLINK_EMA_ALPHA,
        ),
        ControlSpec(
            name = CoreExpressionControls.WINK_RIGHT,
            sources = listOf(MediaPipeBlendshapes.EYE_BLINK_RIGHT),
            gain = ExpressionControlDefaults.BLINK_GAIN,
            emaAlpha = ExpressionControlDefaults.BLINK_EMA_ALPHA,
        ),
        ControlSpec(
            name = CoreExpressionControls.FROWN,
            sources = listOf(
                MediaPipeBlendshapes.MOUTH_FROWN_LEFT,
                MediaPipeBlendshapes.MOUTH_FROWN_RIGHT,
            ),
        ),
        ControlSpec(
            name = CoreExpressionControls.EYE_WIDE,
            sources = listOf(
                MediaPipeBlendshapes.EYE_WIDE_LEFT,
                MediaPipeBlendshapes.EYE_WIDE_RIGHT,
            ),
        ),
        ControlSpec(
            name = CoreExpressionControls.PUCKER,
            sources = listOf(MediaPipeBlendshapes.MOUTH_PUCKER),
        ),
        ControlSpec(
            name = CoreExpressionControls.BROW_INNER_UP,
            sources = listOf(MediaPipeBlendshapes.BROW_INNER_UP),
        ),
        ControlSpec(
            name = CoreExpressionControls.BROW_DOWN_LEFT,
            sources = listOf(MediaPipeBlendshapes.BROW_DOWN_LEFT),
        ),
        ControlSpec(
            name = CoreExpressionControls.BROW_DOWN_RIGHT,
            sources = listOf(MediaPipeBlendshapes.BROW_DOWN_RIGHT),
        ),
    )

    private var neutralBaseline: Map<String, Float>? = null
    private var previousInput: ExpressionFrameInput? = null
    private val smoothedControls = mutableMapOf<String, Float>()

    fun update(input: ExpressionFrameInput): ExpressionControlFrame {
        val rawControls = readRawControls(input.blendshapes)
        val baselineUpdated = when {
            canUseAsNeutralBaseline(input) -> {
                neutralBaseline = rawControls
                true
            }
            baselinePolicy == ExpressionBaselinePolicy.VisibleFirst &&
                neutralBaseline == null &&
                input.blendshapes.isNotEmpty() &&
                input.trackingConfidence >= ExpressionControlDefaults.MIN_TRACKING_CONFIDENCE -> {
                neutralBaseline = zeroRawControls()
                true
            }
            else -> false
        }
        val baseline = neutralBaseline
        val output = linkedMapOf<String, Float>()

        for (spec in controlSpecs) {
            val raw = rawControls.getValue(spec.name)
            val base = baseline?.get(spec.name) ?: raw
            val residual = max(0f, raw - base)
            val afterDeadzone = max(0f, residual - ExpressionControlDefaults.DEADZONE)
            val target = (afterDeadzone * spec.gain).coerceIn(0f, ExpressionControlDefaults.CONTROL_CLAMP_MAX)
            val previous = smoothedControls[spec.name] ?: 0f
            val smoothed = previous + (target - previous) * spec.emaAlpha
            smoothedControls[spec.name] = smoothed
            output[spec.name] = smoothed
        }

        output[CoreExpressionControls.NEUTRAL] =
            (1f - output.values.maxOrNull().orZero()).coerceIn(0f, 1f)
        previousInput = input

        return ExpressionControlFrame(
            controls = output,
            baselineReady = baseline != null || baselineUpdated,
            baselineUpdated = baselineUpdated,
        )
    }

    fun reset() {
        neutralBaseline = null
        previousInput = null
        smoothedControls.clear()
    }

    private fun readRawControls(blendshapes: Map<String, Float>): Map<String, Float> {
        val controls = linkedMapOf<String, Float>()
        for (spec in controlSpecs) {
            controls[spec.name] = spec.sources.maxOf { source ->
                blendshapes[source]?.coerceIn(0f, 1f) ?: 0f
            }
        }
        return controls
    }

    private fun zeroRawControls(): Map<String, Float> =
        controlSpecs.associateTo(linkedMapOf()) { spec -> spec.name to 0f }

    private fun canUseAsNeutralBaseline(input: ExpressionFrameInput): Boolean {
        val previous = previousInput ?: return false
        if (input.trackingConfidence < ExpressionControlDefaults.MIN_TRACKING_CONFIDENCE) return false
        if (previous.trackingConfidence < ExpressionControlDefaults.MIN_TRACKING_CONFIDENCE) return false
        if (abs(input.trackingConfidence - previous.trackingConfidence) >
            ExpressionControlDefaults.MAX_TRACKING_CONFIDENCE_DELTA
        ) {
            return false
        }
        if (input.headMotion > ExpressionControlDefaults.MAX_HEAD_MOTION) return false
        if (abs(input.yawDegrees - previous.yawDegrees) >
            ExpressionControlDefaults.MAX_POSE_DELTA_DEGREES
        ) {
            return false
        }
        if (abs(input.pitchDegrees - previous.pitchDegrees) >
            ExpressionControlDefaults.MAX_POSE_DELTA_DEGREES
        ) {
            return false
        }
        if (abs(input.rollDegrees - previous.rollDegrees) >
            ExpressionControlDefaults.MAX_POSE_DELTA_DEGREES
        ) {
            return false
        }

        return hasNeutralExpressionScores(input) && hasNeutralExpressionScores(previous)
    }

    private fun hasNeutralExpressionScores(input: ExpressionFrameInput): Boolean {
        val jawScore = input.blendshapes[MediaPipeBlendshapes.JAW_OPEN].orZero()
        val mouthScore = listOf(
            MediaPipeBlendshapes.BROW_DOWN_LEFT,
            MediaPipeBlendshapes.BROW_DOWN_RIGHT,
            MediaPipeBlendshapes.BROW_INNER_UP,
            MediaPipeBlendshapes.MOUTH_SMILE_LEFT,
            MediaPipeBlendshapes.MOUTH_SMILE_RIGHT,
            MediaPipeBlendshapes.MOUTH_FROWN_LEFT,
            MediaPipeBlendshapes.MOUTH_FROWN_RIGHT,
            MediaPipeBlendshapes.MOUTH_PUCKER,
            MediaPipeBlendshapes.MOUTH_FUNNEL,
        ).maxOf { input.blendshapes[it].orZero() }
        val blinkScore = max(
            input.blendshapes[MediaPipeBlendshapes.EYE_BLINK_LEFT].orZero(),
            input.blendshapes[MediaPipeBlendshapes.EYE_BLINK_RIGHT].orZero(),
        )

        return jawScore <= ExpressionControlDefaults.MAX_NEUTRAL_JAW_SCORE &&
            mouthScore <= ExpressionControlDefaults.MAX_NEUTRAL_MOUTH_SCORE &&
            blinkScore <= ExpressionControlDefaults.MAX_NEUTRAL_BLINK_SCORE
    }

    private data class ControlSpec(
        val name: String,
        val sources: List<String>,
        val gain: Float = ExpressionControlDefaults.DEFAULT_GAIN,
        val emaAlpha: Float = ExpressionControlDefaults.DEFAULT_EMA_ALPHA,
    )
}

private object MediaPipeBlendshapes {
    const val BROW_DOWN_LEFT = "browDownLeft"
    const val BROW_DOWN_RIGHT = "browDownRight"
    const val BROW_INNER_UP = "browInnerUp"
    const val EYE_BLINK_LEFT = "eyeBlinkLeft"
    const val EYE_BLINK_RIGHT = "eyeBlinkRight"
    const val EYE_WIDE_LEFT = "eyeWideLeft"
    const val EYE_WIDE_RIGHT = "eyeWideRight"
    const val JAW_OPEN = "jawOpen"
    const val MOUTH_FROWN_LEFT = "mouthFrownLeft"
    const val MOUTH_FROWN_RIGHT = "mouthFrownRight"
    const val MOUTH_FUNNEL = "mouthFunnel"
    const val MOUTH_PUCKER = "mouthPucker"
    const val MOUTH_SMILE_LEFT = "mouthSmileLeft"
    const val MOUTH_SMILE_RIGHT = "mouthSmileRight"
}

private fun Float?.orZero(): Float = this ?: 0f
