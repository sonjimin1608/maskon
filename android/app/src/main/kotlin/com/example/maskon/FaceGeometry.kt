package com.example.maskon

import kotlin.math.acos
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

data class Vec3(
    val x: Double,
    val y: Double,
    val z: Double,
) {
    operator fun plus(other: Vec3): Vec3 = Vec3(x + other.x, y + other.y, z + other.z)
    operator fun minus(other: Vec3): Vec3 = Vec3(x - other.x, y - other.y, z - other.z)
    operator fun times(scale: Double): Vec3 = Vec3(x * scale, y * scale, z * scale)
    operator fun times(other: Vec3): Vec3 = Vec3(x * other.x, y * other.y, z * other.z)
    operator fun div(scale: Double): Vec3 = Vec3(x / scale, y / scale, z / scale)

    fun dot(other: Vec3): Double = (x * other.x) + (y * other.y) + (z * other.z)

    fun cross(other: Vec3): Vec3 = Vec3(
        x = (y * other.z) - (z * other.y),
        y = (z * other.x) - (x * other.z),
        z = (x * other.y) - (y * other.x),
    )

    fun length(): Double = sqrt(dot(this))

    fun isFinite(): Boolean = x.isFinite() && y.isFinite() && z.isFinite()

    fun normalized(): Vec3 {
        val len = length()
        if (len <= 1e-9) return ZERO
        return this / len
    }

    fun averageComponent(): Double = (x + y + z) / 3.0

    fun rotateX(degrees: Double): Vec3 {
        val radians = Math.toRadians(degrees)
        val cosValue = cos(radians)
        val sinValue = sin(radians)
        return Vec3(
            x = x,
            y = (y * cosValue) - (z * sinValue),
            z = (y * sinValue) + (z * cosValue),
        )
    }

    fun rotateY(degrees: Double): Vec3 {
        val radians = Math.toRadians(degrees)
        val cosValue = cos(radians)
        val sinValue = sin(radians)
        return Vec3(
            x = (x * cosValue) + (z * sinValue),
            y = y,
            z = (-x * sinValue) + (z * cosValue),
        )
    }

    fun rotateZ(degrees: Double): Vec3 {
        val radians = Math.toRadians(degrees)
        val cosValue = cos(radians)
        val sinValue = sin(radians)
        return Vec3(
            x = (x * cosValue) - (y * sinValue),
            y = (x * sinValue) + (y * cosValue),
            z = z,
        )
    }

    companion object {
        val ZERO = Vec3(0.0, 0.0, 0.0)
        val ONE = Vec3(1.0, 1.0, 1.0)
    }
}

data class Quaternion(
    val w: Double,
    val x: Double,
    val y: Double,
    val z: Double,
) {
    fun conjugate(): Quaternion = Quaternion(w, -x, -y, -z)

    fun normalized(): Quaternion {
        val len = sqrt((w * w) + (x * x) + (y * y) + (z * z))
        if (len <= 1e-9) return identity()
        return Quaternion(w / len, x / len, y / len, z / len)
    }

    fun rotate(vector: Vec3): Vec3 {
        val ix = (w * vector.x) + (y * vector.z) - (z * vector.y)
        val iy = (w * vector.y) + (z * vector.x) - (x * vector.z)
        val iz = (w * vector.z) + (x * vector.y) - (y * vector.x)
        val iw = -(x * vector.x) - (y * vector.y) - (z * vector.z)

        return Vec3(
            x = (ix * w) + (iw * -x) + (iy * -z) - (iz * -y),
            y = (iy * w) + (iw * -y) + (iz * -x) - (ix * -z),
            z = (iz * w) + (iw * -z) + (ix * -y) - (iy * -x),
        )
    }

    fun nlerp(other: Quaternion, t: Double): Quaternion {
        var adjusted = other
        val dot = (w * other.w) + (x * other.x) + (y * other.y) + (z * other.z)
        if (dot < 0.0) {
            adjusted = Quaternion(-other.w, -other.x, -other.y, -other.z)
        }

        return Quaternion(
            w = w + ((adjusted.w - w) * t),
            x = x + ((adjusted.x - x) * t),
            y = y + ((adjusted.y - y) * t),
            z = z + ((adjusted.z - z) * t),
        ).normalized()
    }

    operator fun times(other: Quaternion): Quaternion {
        return Quaternion(
            w = (w * other.w) - (x * other.x) - (y * other.y) - (z * other.z),
            x = (w * other.x) + (x * other.w) + (y * other.z) - (z * other.y),
            y = (w * other.y) - (x * other.z) + (y * other.w) + (z * other.x),
            z = (w * other.z) + (x * other.y) - (y * other.x) + (z * other.w),
        )
    }

    fun toAxisAngle(): Pair<Vec3, Double> {
        val normalized = normalized()
        val angle = 2.0 * acos(normalized.w.coerceIn(-1.0, 1.0))
        val scale = sqrt(max(0.0, 1.0 - (normalized.w * normalized.w)))
        if (scale <= 1e-6) {
            return Vec3(0.0, 1.0, 0.0) to 0.0
        }

        return Vec3(normalized.x / scale, normalized.y / scale, normalized.z / scale) to angle
    }

    companion object {
        fun identity(): Quaternion = Quaternion(1.0, 0.0, 0.0, 0.0)

        fun fromAxisAngle(axis: Vec3, degrees: Double): Quaternion {
            val radians = Math.toRadians(degrees) / 2.0
            val normalizedAxis = axis.normalized()
            val sinHalf = sin(radians)
            return Quaternion(
                w = cos(radians),
                x = normalizedAxis.x * sinHalf,
                y = normalizedAxis.y * sinHalf,
                z = normalizedAxis.z * sinHalf,
            ).normalized()
        }

        fun fromAxes(right: Vec3, up: Vec3, front: Vec3): Quaternion {
            val m00 = right.x
            val m01 = up.x
            val m02 = front.x
            val m10 = right.y
            val m11 = up.y
            val m12 = front.y
            val m20 = right.z
            val m21 = up.z
            val m22 = front.z

            val trace = m00 + m11 + m22
            return if (trace > 0.0) {
                val s = sqrt(trace + 1.0) * 2.0
                Quaternion(
                    w = 0.25 * s,
                    x = (m21 - m12) / s,
                    y = (m02 - m20) / s,
                    z = (m10 - m01) / s,
                )
            } else if (m00 > m11 && m00 > m22) {
                val s = sqrt(1.0 + m00 - m11 - m22) * 2.0
                Quaternion(
                    w = (m21 - m12) / s,
                    x = 0.25 * s,
                    y = (m01 + m10) / s,
                    z = (m02 + m20) / s,
                )
            } else if (m11 > m22) {
                val s = sqrt(1.0 + m11 - m00 - m22) * 2.0
                Quaternion(
                    w = (m02 - m20) / s,
                    x = (m01 + m10) / s,
                    y = 0.25 * s,
                    z = (m12 + m21) / s,
                )
            } else {
                val s = sqrt(1.0 + m22 - m00 - m11) * 2.0
                Quaternion(
                    w = (m10 - m01) / s,
                    x = (m02 + m20) / s,
                    y = (m12 + m21) / s,
                    z = 0.25 * s,
                )
            }.normalized()
        }
    }
}

enum class TrackingState {
    TRACKING,
    LOST_HOLD,
    LOST,
}

data class FaceFitDebug(
    val anchorScale: Double,
    val outlineScale: Double?,
    val uniformScale: Double,
    val finalScale: Double,
    val scaleX: Double,
    val scaleY: Double,
    val scaleZ: Double,
    val widthCorrectionRatio: Double,
    val heightCorrectionRatio: Double,
    val edgeScales: FaceFitEdgeScales? = null,
)

data class FaceFitEdgeScales(
    val left: Double,
    val right: Double,
    val top: Double,
    val bottom: Double,
)

data class FacePose(
    val position: Vec3,
    val rotation: Quaternion,
    val scale: Vec3,
    val confidence: Double,
    val trackingState: TrackingState,
    val fitDebug: FaceFitDebug? = null,
    val modelMatrix: Matrix4f? = null,
) {
    companion object {
        fun hidden(): FacePose = FacePose(
            position = Vec3.ZERO,
            rotation = Quaternion.identity(),
            scale = uniformScaleVec(0.0001),
            confidence = 0.0,
            trackingState = TrackingState.LOST,
            fitDebug = null,
            modelMatrix = null,
        )
    }
}

data class FaceFrame(
    val points: List<Vec3>,
    val analysisWidth: Int,
    val analysisHeight: Int,
    val previewWidth: Int,
    val previewHeight: Int,
    val rotation: Int,
    val isFrontCamera: Boolean,
    val timestampNanos: Long,
)

data class OverlayPoint(
    val x: Double,
    val y: Double,
)

internal fun uniformScaleVec(scale: Double): Vec3 = Vec3(scale, scale, scale)

internal fun scalePoint(point: Vec3, scale: Vec3): Vec3 = point * scale

internal fun normalizeFacePoint(
    x: Double,
    y: Double,
    z: Double,
    analysisWidth: Int,
    analysisHeight: Int,
): Vec3 {
    val width = analysisWidth.toDouble().coerceAtLeast(1.0)
    val height = analysisHeight.toDouble().coerceAtLeast(1.0)
    val depthScale = max(width, height)

    val normalizedX = ((x / width) * 2.0) - 1.0
    val normalizedY = 1.0 - ((y / height) * 2.0)
    val normalizedZ = -(z / depthScale) * 2.0

    return Vec3(normalizedX, normalizedY, normalizedZ)
}

internal fun normalizeFacePoint(point: Vec3, frame: FaceFrame): Vec3 {
    return normalizeFacePoint(
        x = point.x,
        y = point.y,
        z = point.z,
        analysisWidth = frame.analysisWidth,
        analysisHeight = frame.analysisHeight,
    )
}

internal fun clamp01(value: Double): Double = min(1.0, max(0.0, value))

internal fun smoothingAlpha(deltaSeconds: Double, timeConstantSeconds: Double): Double {
    if (deltaSeconds <= 0.0) return 1.0
    return 1.0 - exp(-deltaSeconds / timeConstantSeconds)
}
