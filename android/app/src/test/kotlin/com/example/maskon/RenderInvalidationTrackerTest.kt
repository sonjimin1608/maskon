package com.example.maskon

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RenderInvalidationTrackerTest {
    @Test
    fun `tracker only enqueues one draw while pending`() {
        val tracker = RenderInvalidationTracker()

        assertTrue(tracker.tryEnqueue())
        assertFalse(tracker.tryEnqueue())
        assertTrue(tracker.isEnqueued())
    }

    @Test
    fun `finishing without pending work clears queue`() {
        val tracker = RenderInvalidationTracker()
        tracker.tryEnqueue()

        assertFalse(tracker.onDrawFinished(hasPendingWork = false))
        assertFalse(tracker.isEnqueued())
        assertTrue(tracker.tryEnqueue())
    }

    @Test
    fun `finishing with pending work requeues immediately`() {
        val tracker = RenderInvalidationTracker()
        tracker.tryEnqueue()

        assertTrue(tracker.onDrawFinished(hasPendingWork = true))
        assertTrue(tracker.isEnqueued())
        assertFalse(tracker.tryEnqueue())
    }
}
