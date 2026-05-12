package com.maskon.maskon_core.expression

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class LocalDeltaDeformerTest {
    @Test
    fun deformCoordinateAppliesBasePlusScaledDelta() {
        val output = LocalDeltaDeformer.deformCoordinate(
            base = 10f,
            delta = 4f,
            deformWeight = 0.5f,
            regionScale = 0.25f,
        )

        assertNear(10.5f, output)
    }

    @Test
    fun deformAppliesFormulaToEveryCoordinate() {
        val output = LocalDeltaDeformer.deform(
            base = floatArrayOf(10f, -5f, 0.25f),
            deltas = floatArrayOf(4f, -2f, 8f),
            deformWeight = 0.5f,
            regionScale = 0.25f,
        )

        assertNear(10.5f, output[0])
        assertNear(-5.25f, output[1])
        assertNear(1.25f, output[2])
    }

    @Test
    fun zeroWeightOrRegionScaleKeepsBaseCoordinates() {
        val base = floatArrayOf(3f, 4f, 5f)
        val deltas = floatArrayOf(100f, 200f, 300f)

        val zeroWeight = LocalDeltaDeformer.deform(
            base = base,
            deltas = deltas,
            deformWeight = 0f,
            regionScale = 1f,
        )
        val zeroRegionScale = LocalDeltaDeformer.deform(
            base = base,
            deltas = deltas,
            deformWeight = 1f,
            regionScale = 0f,
        )

        assertArrayNear(base, zeroWeight)
        assertArrayNear(base, zeroRegionScale)
    }

    @Test
    fun outputIsNotAnAbsoluteOverwriteWithDelta() {
        val output = LocalDeltaDeformer.deform(
            base = floatArrayOf(100f, 200f, -50f),
            deltas = floatArrayOf(10f, 20f, 30f),
            deformWeight = 0.5f,
            regionScale = 0.2f,
        )

        assertArrayNear(floatArrayOf(101f, 202f, -47f), output)
        assertFalse(allNear(floatArrayOf(1f, 2f, 3f), output))
        assertFalse(allNear(floatArrayOf(10f, 20f, 30f), output))
    }

    @Test
    fun canWriteIntoCallerProvidedOutputArray() {
        val output = floatArrayOf(-1f, -1f, -1f)

        val returned = LocalDeltaDeformer.deform(
            base = floatArrayOf(1f, 2f, 3f),
            deltas = floatArrayOf(2f, 4f, 6f),
            deformWeight = 0.5f,
            regionScale = 1f,
            output = output,
        )

        assertEquals(output, returned)
        assertArrayNear(floatArrayOf(2f, 4f, 6f), output)
    }

    private fun assertArrayNear(expected: FloatArray, actual: FloatArray) {
        assertEquals(expected.size, actual.size)
        for (index in expected.indices) {
            assertNear(expected[index], actual[index])
        }
    }

    private fun assertNear(expected: Float, actual: Float) {
        assertEquals(expected, actual, 0.0001f)
    }

    private fun allNear(expected: FloatArray, actual: FloatArray): Boolean {
        if (expected.size != actual.size) return false
        return expected.indices.all { index ->
            kotlin.math.abs(expected[index] - actual[index]) <= 0.0001f
        }
    }
}
