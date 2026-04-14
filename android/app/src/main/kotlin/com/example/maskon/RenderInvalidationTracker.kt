package com.example.maskon

import java.util.concurrent.atomic.AtomicBoolean

internal class RenderInvalidationTracker {
    private val drawEnqueued = AtomicBoolean(false)

    fun tryEnqueue(): Boolean = drawEnqueued.compareAndSet(false, true)

    fun onDrawFinished(hasPendingWork: Boolean): Boolean {
        drawEnqueued.set(false)
        return hasPendingWork && drawEnqueued.compareAndSet(false, true)
    }

    fun isEnqueued(): Boolean = drawEnqueued.get()
}
