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
    // 0.08 → 0.55 완화: 일부 사용자 face 에서 MediaPipe 가 무표정에도 mouth_pucker 등을
    // 0.5+ 로 출력 (resting lip closure 오탐). 0.08 임계값이면 baseline 영구 미달성 → calibrator
    // 가 모든 control 0 출력 → morph 시각 검증 불가. 임계값 완화로 사용자 face 변동에 robust.
    // 부작용: baseline 이 사용자의 "약간 표정" 상태에서 잡히면 이후 표정 변화량이 줄어들어
    // 미세 표정 둔화. spike 검증 수준에서는 완화가 정답. 향후 tune 또는 user calibration UI 추가.
    const val MAX_NEUTRAL_JAW_SCORE = 0.30f
    const val MAX_NEUTRAL_MOUTH_SCORE = 0.55f
    const val MAX_NEUTRAL_BLINK_SCORE = 0.30f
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

class ExpressionControlCalibrator {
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
    )

    private var neutralBaseline: Map<String, Float>? = null
    private var previousInput: ExpressionFrameInput? = null
    private val smoothedControls = mutableMapOf<String, Float>()

    fun update(input: ExpressionFrameInput): ExpressionControlFrame {
        val rawControls = readRawControls(input.blendshapes)
        val baselineUpdated = canUseAsNeutralBaseline(input) && run {
            neutralBaseline = rawControls
            true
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
