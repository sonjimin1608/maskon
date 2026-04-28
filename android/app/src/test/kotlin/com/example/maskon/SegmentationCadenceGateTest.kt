package com.example.maskon

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SegmentationCadenceGateTest {
    @Test
    fun `first frame acquires segmentation work`() {
        val gate = SegmentationCadenceGate(minIntervalMs = 75L)

        assertTrue(gate.tryAcquire(nowElapsedMs = 0L))
        assertTrue(gate.isInFlight())
    }

    @Test
    fun `short interval skips segmentation when cached result exists`() {
        val gate = SegmentationCadenceGate(minIntervalMs = 75L)

        assertTrue(gate.tryAcquire(nowElapsedMs = 0L))
        gate.markComplete(nowElapsedMs = 0L, producedResult = true)

        assertFalse(gate.tryAcquire(nowElapsedMs = 50L))
        assertTrue(gate.hasCachedResult())
        assertFalse(gate.isInFlight())
    }

    @Test
    fun `in flight segmentation blocks duplicate acquire`() {
        val gate = SegmentationCadenceGate(minIntervalMs = 75L)

        assertTrue(gate.tryAcquire(nowElapsedMs = 0L))
        assertFalse(gate.tryAcquire(nowElapsedMs = 100L))

        gate.markComplete(nowElapsedMs = 100L, producedResult = true)

        assertFalse(gate.isInFlight())
    }

    @Test
    fun `cached result is reused until cadence window expires`() {
        val gate = SegmentationCadenceGate(minIntervalMs = 75L)

        assertTrue(gate.tryAcquire(nowElapsedMs = 0L))
        gate.markComplete(nowElapsedMs = 0L, producedResult = true)

        assertFalse(gate.tryAcquire(nowElapsedMs = 60L))
        assertTrue(gate.hasCachedResult())
        assertTrue(gate.tryAcquire(nowElapsedMs = 75L))
    }
}
