package com.maskon.maskon_core.expression

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Test

class SparseLandmarkResidualDeformerTest {
    @Test
    fun neutralFrameKeepsBasePositions() {
        val base = floatArrayOf(
            1f, 2f, 3f,
            10f, 20f, 30f,
        )
        val neutral = floatArrayOf(
            0.1f, 0.2f, 0.3f,
            0.4f, 0.5f, 0.6f,
        )

        val output = SparseLandmarkResidualDeformer.deform(
            basePositions = base,
            currentLandmarkLocal = neutral,
            neutralLandmarkLocal = neutral,
            deformWeights = floatArrayOf(1f, 1f),
            influenceOffsets = intArrayOf(0, 1, 2),
            influenceLandmarkIndices = intArrayOf(0, 1),
            influenceWeights = floatArrayOf(1f, 1f),
        )

        assertArrayNear(base, output)
    }

    @Test
    fun weightedMultiLandmarkResidualSumMovesEachVertex() {
        val output = SparseLandmarkResidualDeformer.deform(
            basePositions = floatArrayOf(
                10f, 20f, 30f,
                -1f, -2f, -3f,
            ),
            currentLandmarkLocal = floatArrayOf(
                4f, 0f, 0f,
                0f, 8f, 4f,
                2f, 2f, 2f,
            ),
            neutralLandmarkLocal = floatArrayOf(
                0f, 0f, 0f,
                0f, 0f, 0f,
                0f, 0f, 0f,
            ),
            deformWeights = floatArrayOf(0.5f, 0.25f),
            influenceOffsets = intArrayOf(0, 2, 4),
            influenceLandmarkIndices = intArrayOf(0, 1, 1, 2),
            influenceWeights = floatArrayOf(0.25f, 0.75f, 0.5f, 0.5f),
            regionScale = 2f,
        )

        assertArrayNear(
            floatArrayOf(
                11f, 26f, 33f,
                -0.5f, 0.5f, -1.5f,
            ),
            output,
        )
    }

    @Test
    fun noInfluenceAndProtectedVerticesStayAtBase() {
        val output = SparseLandmarkResidualDeformer.deform(
            basePositions = floatArrayOf(
                1f, 1f, 1f,
                2f, 2f, 2f,
                3f, 3f, 3f,
            ),
            currentLandmarkLocal = floatArrayOf(
                10f, 20f, 30f,
                -1f, -2f, -3f,
            ),
            neutralLandmarkLocal = floatArrayOf(
                0f, 0f, 0f,
                0f, 0f, 0f,
            ),
            deformWeights = floatArrayOf(1f, 0f, 1f),
            influenceOffsets = intArrayOf(0, 0, 1, 2),
            influenceLandmarkIndices = intArrayOf(0, 1),
            influenceWeights = floatArrayOf(1f, 1f),
        )

        assertArrayNear(
            floatArrayOf(
                1f, 1f, 1f,
                2f, 2f, 2f,
                2f, 1f, 0f,
            ),
            output,
        )
    }

    @Test
    fun clampsImplausibleResidualAndDropsNaNCoordinate() {
        val output = SparseLandmarkResidualDeformer.deform(
            basePositions = floatArrayOf(1f, 1f, 1f),
            currentLandmarkLocal = floatArrayOf(100f, -100f, Float.NaN),
            neutralLandmarkLocal = floatArrayOf(0f, 0f, 0f),
            deformWeights = floatArrayOf(1f),
            influenceOffsets = intArrayOf(0, 1),
            influenceLandmarkIndices = intArrayOf(0),
            influenceWeights = floatArrayOf(1f),
            maxDeltaMagnitude = 0.08f,
        )

        assertArrayNear(floatArrayOf(1.08f, 0.92f, 1f), output)
        assertFalse(output.any { it.isNaN() })
    }

    @Test
    fun invalidOffsetsReject() {
        assertThrows(IllegalArgumentException::class.java) {
            deformWith(
                influenceOffsets = intArrayOf(0, 1),
            )
        }
        assertThrows(IllegalArgumentException::class.java) {
            deformWith(
                influenceOffsets = intArrayOf(0, 2, 1),
            )
        }
        assertThrows(IllegalArgumentException::class.java) {
            deformWith(
                influenceOffsets = intArrayOf(0, 1, 3),
            )
        }
    }

    @Test
    fun invalidIndicesReject() {
        assertThrows(IllegalArgumentException::class.java) {
            deformWith(
                influenceLandmarkIndices = intArrayOf(-1, 0),
            )
        }
        assertThrows(IllegalArgumentException::class.java) {
            deformWith(
                influenceLandmarkIndices = intArrayOf(0, 2),
            )
        }
    }

    @Test
    fun invalidWeightsReject() {
        assertThrows(IllegalArgumentException::class.java) {
            deformWith(
                deformWeights = floatArrayOf(1f),
            )
        }
        assertThrows(IllegalArgumentException::class.java) {
            deformWith(
                influenceWeights = floatArrayOf(1f, Float.NaN),
            )
        }
        assertThrows(IllegalArgumentException::class.java) {
            deformWith(
                influenceWeights = floatArrayOf(1f, -0.1f),
            )
        }
    }

    @Test
    fun oneToOneSparseMapMatchesSourceLandmarkResidualDeformer() {
        val base = floatArrayOf(
            100f, 200f, 300f,
            10f, 20f, 30f,
            -1f, -2f, -3f,
        )
        val current = floatArrayOf(
            8f, 12f, 20f,
            -4f, 2f, 9f,
        )
        val neutral = floatArrayOf(
            6f, 7f, 11f,
            -1f, -2f, 3f,
        )
        val deformWeights = floatArrayOf(0.5f, 1f, 0.25f)

        val sourceOutput = SourceLandmarkResidualDeformer.deform(
            basePositions = base,
            currentLandmarkLocal = current,
            neutralLandmarkLocal = neutral,
            deformWeights = deformWeights,
            landmarkToSourceVertex = intArrayOf(0, 2),
            regionScale = 2f,
            maxDeltaMagnitude = 10f,
        )
        val sparseOutput = SparseLandmarkResidualDeformer.deform(
            basePositions = base,
            currentLandmarkLocal = current,
            neutralLandmarkLocal = neutral,
            deformWeights = deformWeights,
            influenceOffsets = intArrayOf(0, 1, 1, 2),
            influenceLandmarkIndices = intArrayOf(0, 1),
            influenceWeights = floatArrayOf(1f, 1f),
            regionScale = 2f,
            maxDeltaMagnitude = 10f,
        )

        assertArrayNear(sourceOutput, sparseOutput)
    }

    private fun deformWith(
        basePositions: FloatArray = floatArrayOf(
            1f, 1f, 1f,
            2f, 2f, 2f,
        ),
        currentLandmarkLocal: FloatArray = floatArrayOf(
            1f, 0f, 0f,
            0f, 1f, 0f,
        ),
        neutralLandmarkLocal: FloatArray = floatArrayOf(
            0f, 0f, 0f,
            0f, 0f, 0f,
        ),
        deformWeights: FloatArray = floatArrayOf(1f, 1f),
        influenceOffsets: IntArray = intArrayOf(0, 1, 2),
        influenceLandmarkIndices: IntArray = intArrayOf(0, 1),
        influenceWeights: FloatArray = floatArrayOf(1f, 1f),
    ): FloatArray = SparseLandmarkResidualDeformer.deform(
        basePositions = basePositions,
        currentLandmarkLocal = currentLandmarkLocal,
        neutralLandmarkLocal = neutralLandmarkLocal,
        deformWeights = deformWeights,
        influenceOffsets = influenceOffsets,
        influenceLandmarkIndices = influenceLandmarkIndices,
        influenceWeights = influenceWeights,
    )

    private fun assertArrayNear(expected: FloatArray, actual: FloatArray) {
        assertEquals(expected.size, actual.size)
        for (index in expected.indices) {
            assertEquals(expected[index], actual[index], 0.0001f)
        }
    }
}
