package com.maskon.maskon_core

enum class FaceTrackingVisibility {
    VISIBLE,
    HOLDING_LAST_STABLE,
    HIDDEN,
}

data class FaceTrackingDecision<T : Any>(
    val visibility: FaceTrackingVisibility,
    val pose: T?,
    val lostMillis: Long,
    val requestSoftRecalibration: Boolean,
) {
    val shouldRender: Boolean
        get() = visibility != FaceTrackingVisibility.HIDDEN && pose != null
}

class FaceLostStatePolicy<T : Any>(
    private val holdMillis: Long = DEFAULT_HOLD_MILLIS,
    private val hideAfterHold: Boolean = true,
) {
    private var lastStablePose: T? = null
    private var lastSeenAtMillis: Long? = null
    private var wasLost: Boolean = false

    init {
        require(holdMillis in MIN_HOLD_MILLIS..MAX_HOLD_MILLIS) {
            "holdMillis must be ${MIN_HOLD_MILLIS}..${MAX_HOLD_MILLIS}ms"
        }
    }

    fun update(detectedPose: T?, nowMillis: Long): FaceTrackingDecision<T> {
        if (detectedPose != null) {
            val shouldRecalibrate = wasLost
            lastStablePose = detectedPose
            lastSeenAtMillis = nowMillis
            wasLost = false
            return FaceTrackingDecision(
                visibility = FaceTrackingVisibility.VISIBLE,
                pose = detectedPose,
                lostMillis = 0L,
                requestSoftRecalibration = shouldRecalibrate,
            )
        }

        val stablePose = lastStablePose
        val seenAt = lastSeenAtMillis
        if (stablePose == null || seenAt == null) {
            wasLost = true
            return FaceTrackingDecision(
                visibility = FaceTrackingVisibility.HIDDEN,
                pose = null,
                lostMillis = 0L,
                requestSoftRecalibration = false,
            )
        }

        val lostMillis = (nowMillis - seenAt).coerceAtLeast(0L)
        wasLost = true
        if (lostMillis <= holdMillis || !hideAfterHold) {
            return FaceTrackingDecision(
                visibility = FaceTrackingVisibility.HOLDING_LAST_STABLE,
                pose = stablePose,
                lostMillis = lostMillis,
                requestSoftRecalibration = false,
            )
        }

        return FaceTrackingDecision(
            visibility = FaceTrackingVisibility.HIDDEN,
            pose = null,
            lostMillis = lostMillis,
            requestSoftRecalibration = false,
        )
    }

    fun reset() {
        lastStablePose = null
        lastSeenAtMillis = null
        wasLost = false
    }

    companion object {
        const val MIN_HOLD_MILLIS: Long = 150L
        const val DEFAULT_HOLD_MILLIS: Long = 220L
        const val MAX_HOLD_MILLIS: Long = 300L
    }
}
