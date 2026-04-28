package com.example.maskon

interface MaskDriver {
    fun update(frame: TrackedFaceFrame?): FacePose
    fun reset()
}

class RigidPoseDriver(
    rigProfile: MaskRigProfile,
    private val maxHeldFrames: Int = 6,
) : MaskDriver {
    private val estimator = FacePoseEstimator(rigProfile)
    private val smoother = PoseSmoother()
    private var lastPose: FacePose = FacePose.hidden()
    private var missedFrames = 0

    override fun update(frame: TrackedFaceFrame?): FacePose {
        if (frame == null) {
            missedFrames += 1
            if (missedFrames > maxHeldFrames || lastPose.trackingState == TrackingState.LOST) {
                lastPose = FacePose.hidden()
                return lastPose
            }

            val decay = ((maxHeldFrames - missedFrames).coerceAtLeast(0).toDouble() / maxHeldFrames.toDouble())
            lastPose = lastPose.copy(
                confidence = lastPose.confidence * decay,
                trackingState = TrackingState.LOST_HOLD,
            )
            return lastPose
        }

        val estimated = estimator.estimate(frame) ?: return update(frame = null)
        missedFrames = 0
        lastPose = smoother.filter(
            pose = estimated.copy(trackingState = TrackingState.TRACKING),
            timestampNanos = frame.timestampNanos,
        )
        return lastPose
    }

    override fun reset() {
        missedFrames = 0
        estimator.reset()
        smoother.reset()
        lastPose = FacePose.hidden()
    }
}

class TransferDriver : MaskDriver {
    override fun update(frame: TrackedFaceFrame?): FacePose = FacePose.hidden()

    override fun reset() = Unit
}

private class PoseSmoother(
    private val positionTauSeconds: Double = 0.045,
    private val rotationTauSeconds: Double = 0.06,
    private val scaleTauSeconds: Double = 0.07,
) {
    private var lastPose: FacePose? = null
    private var lastTimestampNanos: Long? = null

    fun filter(pose: FacePose, timestampNanos: Long): FacePose {
        val previous = lastPose
        val previousTimestamp = lastTimestampNanos
        if (previous == null || previousTimestamp == null) {
            lastPose = pose
            lastTimestampNanos = timestampNanos
            return pose
        }

        val deltaSeconds = ((timestampNanos - previousTimestamp).coerceAtLeast(0L)).toDouble() / 1_000_000_000.0
        val positionAlpha = smoothingAlpha(deltaSeconds, positionTauSeconds)
        val rotationAlpha = smoothingAlpha(deltaSeconds, rotationTauSeconds)
        val scaleAlpha = smoothingAlpha(deltaSeconds, scaleTauSeconds)

        val filtered = FacePose(
            position = lerp(previous.position, pose.position, positionAlpha),
            rotation = previous.rotation.nlerp(pose.rotation, rotationAlpha),
            scale = lerp(previous.scale, pose.scale, scaleAlpha),
            confidence = previous.confidence + ((pose.confidence - previous.confidence) * positionAlpha),
            trackingState = pose.trackingState,
            fitDebug = pose.fitDebug,
            modelMatrix = Matrix4f.compose(
                translation = lerp(previous.position, pose.position, positionAlpha),
                rotation = previous.rotation.nlerp(pose.rotation, rotationAlpha),
                scale = lerp(previous.scale, pose.scale, scaleAlpha),
            ),
        )
        lastPose = filtered
        lastTimestampNanos = timestampNanos
        return filtered
    }

    fun reset() {
        lastPose = null
        lastTimestampNanos = null
    }

    private fun lerp(from: Vec3, to: Vec3, t: Double): Vec3 {
        return Vec3(
            x = from.x + ((to.x - from.x) * t),
            y = from.y + ((to.y - from.y) * t),
            z = from.z + ((to.z - from.z) * t),
        )
    }

    private fun lerp(from: Double, to: Double, t: Double): Double {
        return from + ((to - from) * t)
    }
}
