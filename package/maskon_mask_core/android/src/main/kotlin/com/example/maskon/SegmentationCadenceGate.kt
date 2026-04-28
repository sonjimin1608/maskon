package com.example.maskon

internal class SegmentationCadenceGate(
    private val minIntervalMs: Long = 75L,
) {
    private var inFlight = false
    private var lastCompletedElapsedMs = Long.MIN_VALUE
    private var hasCachedResult = false

    @Synchronized
    fun tryAcquire(nowElapsedMs: Long): Boolean {
        if (inFlight) return false
        if (hasCachedResult && lastCompletedElapsedMs != Long.MIN_VALUE) {
            val elapsedSinceCompletion = nowElapsedMs - lastCompletedElapsedMs
            if (elapsedSinceCompletion in 0 until minIntervalMs) {
                return false
            }
        }
        inFlight = true
        return true
    }

    @Synchronized
    fun markComplete(
        nowElapsedMs: Long,
        producedResult: Boolean,
    ) {
        inFlight = false
        lastCompletedElapsedMs = nowElapsedMs
        if (producedResult) {
            hasCachedResult = true
        }
    }

    @Synchronized
    fun hasCachedResult(): Boolean = hasCachedResult

    @Synchronized
    fun isInFlight(): Boolean = inFlight

    @Synchronized
    fun reset() {
        inFlight = false
        lastCompletedElapsedMs = Long.MIN_VALUE
        hasCachedResult = false
    }
}
