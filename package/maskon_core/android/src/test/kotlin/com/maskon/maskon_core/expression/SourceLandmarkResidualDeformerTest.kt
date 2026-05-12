package com.maskon.maskon_core.expression

import org.junit.Assert.assertEquals
import org.junit.Test

class SourceLandmarkResidualDeformerTest {
    @Test
    fun neutralFrameKeepsAllSourceVerticesAtBase() {
        val base = floatArrayOf(
            1f, 2f, 3f,
            10f, 20f, 30f,
            -1f, -2f, -3f,
        )
        val neutral = floatArrayOf(
            0.1f, 0.2f, 0.3f,
            0.4f, 0.5f, 0.6f,
        )

        val output = SourceLandmarkResidualDeformer.deform(
            basePositions = base,
            currentLandmarkLocal = neutral,
            neutralLandmarkLocal = neutral,
            deformWeights = floatArrayOf(1f, 1f, 1f),
            landmarkToSourceVertex = intArrayOf(1, 2),
        )

        assertArrayNear(base, output)
    }

    @Test
    fun matchedSourceVertexUsesResidualInsteadOfAbsoluteLandmarkPosition() {
        val output = SourceLandmarkResidualDeformer.deform(
            basePositions = floatArrayOf(
                100f, 200f, 300f,
                1f, 2f, 3f,
            ),
            currentLandmarkLocal = floatArrayOf(8f, 12f, 20f),
            neutralLandmarkLocal = floatArrayOf(6f, 7f, 11f),
            deformWeights = floatArrayOf(0.5f, 1f),
            landmarkToSourceVertex = intArrayOf(0),
        )

        assertArrayNear(
            floatArrayOf(
                101f, 202.5f, 304.5f,
                1f, 2f, 3f,
            ),
            output,
        )
    }

    @Test
    fun unmatchedAndZeroWeightSourceVerticesDoNotMove() {
        val output = SourceLandmarkResidualDeformer.deform(
            basePositions = floatArrayOf(
                0f, 0f, 0f,
                10f, 10f, 10f,
                20f, 20f, 20f,
            ),
            currentLandmarkLocal = floatArrayOf(
                5f, 0f, 0f,
                0f, 5f, 0f,
            ),
            neutralLandmarkLocal = floatArrayOf(
                0f, 0f, 0f,
                0f, 0f, 0f,
            ),
            deformWeights = floatArrayOf(0f, 1f, 1f),
            landmarkToSourceVertex = intArrayOf(0, 1),
        )

        assertArrayNear(
            floatArrayOf(
                0f, 0f, 0f,
                10f, 15f, 10f,
                20f, 20f, 20f,
            ),
            output,
        )
    }

    @Test
    fun callerProvidedOutputDoesNotMutateBasePositions() {
        val base = floatArrayOf(
            3f, 4f, 5f,
            6f, 7f, 8f,
        )
        val originalBase = base.copyOf()
        val output = FloatArray(base.size)

        SourceLandmarkResidualDeformer.deform(
            basePositions = base,
            currentLandmarkLocal = floatArrayOf(2f, 0f, 0f),
            neutralLandmarkLocal = floatArrayOf(0f, 0f, 0f),
            deformWeights = floatArrayOf(1f, 1f),
            landmarkToSourceVertex = intArrayOf(1),
            output = output,
        )

        assertArrayNear(originalBase, base)
        assertArrayNear(
            floatArrayOf(
                3f, 4f, 5f,
                8f, 7f, 8f,
            ),
            output,
        )
    }

    @Test
    fun clampsImplausibleResidualDeltaBeforeItCanExplodeSourceGeometry() {
        val output = SourceLandmarkResidualDeformer.deform(
            basePositions = floatArrayOf(
                0f, 0f, 0f,
                1f, 1f, 1f,
            ),
            currentLandmarkLocal = floatArrayOf(100f, -100f, Float.NaN),
            neutralLandmarkLocal = floatArrayOf(0f, 0f, 0f),
            deformWeights = floatArrayOf(1f, 1f),
            landmarkToSourceVertex = intArrayOf(1),
            maxDeltaMagnitude = 0.08f,
        )

        assertArrayNear(
            floatArrayOf(
                0f, 0f, 0f,
                1.08f, 0.92f, 1f,
            ),
            output,
        )
    }

    private fun assertArrayNear(expected: FloatArray, actual: FloatArray) {
        assertEquals(expected.size, actual.size)
        for (index in expected.indices) {
            assertEquals(expected[index], actual[index], 0.0001f)
        }
    }
}
