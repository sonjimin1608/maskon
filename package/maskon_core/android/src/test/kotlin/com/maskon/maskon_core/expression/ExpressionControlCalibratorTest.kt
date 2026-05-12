package com.maskon.maskon_core.expression

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ExpressionControlCalibratorTest {
    @Test
    fun baselineUpdatesOnlyAfterStableNeutralFrame() {
        val calibrator = ExpressionControlCalibrator()

        val movingJawFrame = frame(
            blendshapes = mapOf("jawOpen" to 0.2f),
        )
        assertFalse(calibrator.update(movingJawFrame).baselineUpdated)
        assertFalse(calibrator.update(frame()).baselineUpdated)

        calibrator.reset()
        assertFalse(calibrator.update(frame()).baselineUpdated)
        val neutral = calibrator.update(frame(yawDegrees = 0.4f, pitchDegrees = 0.3f))

        assertTrue(neutral.baselineUpdated)
        assertTrue(neutral.baselineReady)
    }

    @Test
    fun unstableTrackingAndPoseDeltasBlockNeutralBaseline() {
        val calibrator = ExpressionControlCalibrator()

        calibrator.update(frame(trackingConfidence = 0.9f))
        assertFalse(calibrator.update(frame(trackingConfidence = 0.8f)).baselineUpdated)

        calibrator.reset()
        calibrator.update(frame())
        assertFalse(calibrator.update(frame(yawDegrees = 8f)).baselineUpdated)
    }

    @Test
    fun controlPipelineSubtractsBaselineAppliesDeadzoneGainClampAndEma() {
        val calibrator = ExpressionControlCalibrator()

        calibrator.update(frame(blendshapes = mapOf("jawOpen" to 0.02f)))
        calibrator.update(frame(blendshapes = mapOf("jawOpen" to 0.02f), yawDegrees = 0.3f))

        val output = calibrator.update(
            frame(
                blendshapes = mapOf("jawOpen" to 0.26f),
                yawDegrees = 5f,
            ),
        )

        val residual = 0.26f - 0.02f
        val target = (residual - ExpressionControlDefaults.DEADZONE) *
            ExpressionControlDefaults.DEFAULT_GAIN
        val expected = target * ExpressionControlDefaults.DEFAULT_EMA_ALPHA
        assertNear(expected, output.controls.getValue(CoreExpressionControls.JAW_OPEN))
    }

    @Test
    fun visibleFirstPolicyDoesNotBlockMorphWeightsBehindNeutralBaseline() {
        val calibrator = ExpressionControlCalibrator(
            baselinePolicy = ExpressionBaselinePolicy.VisibleFirst,
        )

        val output = calibrator.update(
            frame(blendshapes = mapOf("jawOpen" to 0.26f)),
        )

        val target = (0.26f - ExpressionControlDefaults.DEADZONE) *
            ExpressionControlDefaults.DEFAULT_GAIN
        val expected = target * ExpressionControlDefaults.DEFAULT_EMA_ALPHA
        assertTrue(output.baselineReady)
        assertTrue(output.baselineUpdated)
        assertNear(expected, output.controls.getValue(CoreExpressionControls.JAW_OPEN))
    }

    @Test
    fun leftAndRightSmileControlsStayIndependent() {
        val calibrator = ExpressionControlCalibrator()

        calibrator.update(frame())
        calibrator.update(frame(yawDegrees = 0.2f))

        val output = calibrator.update(
            frame(
                blendshapes = mapOf(
                    "mouthSmileLeft" to 0.5f,
                    "mouthSmileRight" to 0.01f,
                ),
                yawDegrees = 4f,
            ),
        )

        assertTrue(output.controls.getValue(CoreExpressionControls.SMILE_LEFT) > 0f)
        assertEquals(0f, output.controls.getValue(CoreExpressionControls.SMILE_RIGHT), 0.0001f)
    }

    @Test
    fun blinkControlsUseFasterButWeakerSmoothingThanMouthControls() {
        assertTrue(
            ExpressionControlDefaults.BLINK_EMA_ALPHA >
                ExpressionControlDefaults.DEFAULT_EMA_ALPHA,
        )
        assertTrue(ExpressionControlDefaults.BLINK_GAIN < ExpressionControlDefaults.DEFAULT_GAIN)

        val calibrator = ExpressionControlCalibrator()
        calibrator.update(frame())
        calibrator.update(frame(yawDegrees = 0.2f))

        val output = calibrator.update(
            frame(
                blendshapes = mapOf(
                    "jawOpen" to 0.24f,
                    "eyeBlinkLeft" to 0.24f,
                ),
                yawDegrees = 4f,
            ),
        )

        assertTrue(
            output.controls.getValue(CoreExpressionControls.WINK_LEFT) <
                output.controls.getValue(CoreExpressionControls.JAW_OPEN),
        )
    }

    @Test
    fun controlValuesAreClamped() {
        val calibrator = ExpressionControlCalibrator()

        calibrator.update(frame())
        calibrator.update(frame(yawDegrees = 0.2f))

        val output = calibrator.update(
            frame(
                blendshapes = mapOf("mouthPucker" to 2f),
                yawDegrees = 4f,
            ),
        )

        assertTrue(output.controls.getValue(CoreExpressionControls.PUCKER) <= 1f)
        assertTrue(output.controls.getValue(CoreExpressionControls.NEUTRAL) >= 0f)
    }

    @Test
    fun browControlsReceiveMediaPipeScores() {
        val calibrator = ExpressionControlCalibrator()

        calibrator.update(frame())
        calibrator.update(frame(yawDegrees = 0.2f))

        val output = calibrator.update(
            frame(
                blendshapes = mapOf(
                    "browInnerUp" to 0.3f,
                    "browDownLeft" to 0.4f,
                    "browDownRight" to 0.5f,
                ),
                yawDegrees = 4f,
            ),
        )

        assertTrue(output.controls.getValue(CoreExpressionControls.BROW_INNER_UP) > 0f)
        assertTrue(output.controls.getValue(CoreExpressionControls.BROW_DOWN_LEFT) > 0f)
        assertTrue(output.controls.getValue(CoreExpressionControls.BROW_DOWN_RIGHT) > 0f)
    }

    @Test
    fun exposesCoreControlAndQaNames() {
        assertEquals("neutral", CoreExpressionControls.NEUTRAL)
        assertEquals("jawOpen", CoreExpressionControls.JAW_OPEN)
        assertEquals("smile L", QaExpressionNames.SMILE_LEFT)
        assertEquals("smile R", QaExpressionNames.SMILE_RIGHT)
        assertEquals("wink L", QaExpressionNames.WINK_LEFT)
        assertEquals("wink R", QaExpressionNames.WINK_RIGHT)
        assertEquals("frown", QaExpressionNames.FROWN)
        assertEquals("eyeWide", QaExpressionNames.EYE_WIDE)
        assertEquals("pucker", QaExpressionNames.PUCKER)
        assertEquals("browInnerUp", CoreExpressionControls.BROW_INNER_UP)
        assertEquals("browDownLeft", CoreExpressionControls.BROW_DOWN_LEFT)
        assertEquals("browDownRight", CoreExpressionControls.BROW_DOWN_RIGHT)
    }

    private fun frame(
        blendshapes: Map<String, Float> = emptyMap(),
        trackingConfidence: Float = 0.9f,
        yawDegrees: Float = 0f,
        pitchDegrees: Float = 0f,
        rollDegrees: Float = 0f,
        headMotion: Float = 0f,
    ): ExpressionFrameInput {
        return ExpressionFrameInput(
            blendshapes = blendshapes,
            trackingConfidence = trackingConfidence,
            yawDegrees = yawDegrees,
            pitchDegrees = pitchDegrees,
            rollDegrees = rollDegrees,
            headMotion = headMotion,
        )
    }

    private fun assertNear(expected: Float, actual: Float) {
        assertEquals(expected, actual, 0.0001f)
    }
}
