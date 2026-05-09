package com.maskon.maskon_core.expression

import org.junit.Assert.assertEquals
import org.junit.Test

class LandmarkResidualDeformerTest {
    @Test
    fun neutralFrameKeepsBasePositions() {
        val base = floatArrayOf(
            10f, 20f, 30f,
            -1f, -2f, -3f,
        )
        val neutral = floatArrayOf(
            0.1f, 0.2f, 0.3f,
            0.4f, 0.5f, 0.6f,
        )

        val output = LandmarkResidualDeformer.deform(
            basePositions = base,
            currentLandmarkLocal = neutral,
            neutralLandmarkLocal = neutral,
            deformWeights = floatArrayOf(1f, 1f),
            baseVertexCount = 2,
            parentA = null,
            parentB = null,
        )

        assertArrayNear(base, output)
    }

    @Test
    fun matchedVertexUsesLandmarkDeltaInsteadOfAbsolutePosition() {
        val output = LandmarkResidualDeformer.deform(
            basePositions = floatArrayOf(100f, 200f, 300f),
            currentLandmarkLocal = floatArrayOf(8f, 12f, 20f),
            neutralLandmarkLocal = floatArrayOf(6f, 7f, 11f),
            deformWeights = floatArrayOf(0.5f),
            baseVertexCount = 1,
            parentA = null,
            parentB = null,
        )

        assertArrayNear(floatArrayOf(101f, 202.5f, 304.5f), output)
    }

    @Test
    fun midpointUsesAverageParentResidual() {
        val output = LandmarkResidualDeformer.deform(
            basePositions = floatArrayOf(
                0f, 0f, 0f,
                10f, 10f, 10f,
                5f, 5f, 5f,
            ),
            currentLandmarkLocal = floatArrayOf(
                2f, 0f, 0f,
                0f, 6f, 0f,
            ),
            neutralLandmarkLocal = floatArrayOf(
                0f, 0f, 0f,
                0f, 0f, 0f,
            ),
            deformWeights = floatArrayOf(1f, 1f, 1f),
            baseVertexCount = 2,
            parentA = intArrayOf(0),
            parentB = intArrayOf(1),
        )

        assertArrayNear(
            floatArrayOf(
                2f, 0f, 0f,
                10f, 16f, 10f,
                6f, 8f, 5f,
            ),
            output,
        )
    }

    @Test
    fun zeroWeightKeepsBoundaryVertexAtBase() {
        val output = LandmarkResidualDeformer.deform(
            basePositions = floatArrayOf(1f, 2f, 3f),
            currentLandmarkLocal = floatArrayOf(10f, 20f, 30f),
            neutralLandmarkLocal = floatArrayOf(0f, 0f, 0f),
            deformWeights = floatArrayOf(0f),
            baseVertexCount = 1,
            parentA = null,
            parentB = null,
        )

        assertArrayNear(floatArrayOf(1f, 2f, 3f), output)
    }

    private fun assertArrayNear(expected: FloatArray, actual: FloatArray) {
        assertEquals(expected.size, actual.size)
        for (index in expected.indices) {
            assertEquals(expected[index], actual[index], 0.0001f)
        }
    }
}
