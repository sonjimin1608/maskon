package com.maskon.maskon_core

import kotlin.math.cos
import kotlin.math.abs
import kotlin.math.sin
import kotlin.math.sqrt

data class PoseVector3(
    val x: Float,
    val y: Float,
    val z: Float,
) {
    companion object {
        val ZERO = PoseVector3(0f, 0f, 0f)
        val ONE = PoseVector3(1f, 1f, 1f)
    }
}

data class PoseQuaternion(
    val x: Float,
    val y: Float,
    val z: Float,
    val w: Float,
)

class PoseMatrix4 private constructor(
    private val values: FloatArray,
) {
    init {
        require(values.size == MATRIX_SIZE) { "PoseMatrix4 requires 16 values" }
    }

    operator fun get(row: Int, col: Int): Float {
        require(row in 0..3 && col in 0..3) { "row/col must be in 0..3" }
        return values[row + col * 4]
    }

    fun toColumnMajorArray(): FloatArray = values.copyOf()

    fun transformPoint(point: PoseVector3): PoseVector3 =
        PoseVector3(
            x = this[0, 0] * point.x + this[0, 1] * point.y + this[0, 2] * point.z + this[0, 3],
            y = this[1, 0] * point.x + this[1, 1] * point.y + this[1, 2] * point.z + this[1, 3],
            z = this[2, 0] * point.x + this[2, 1] * point.y + this[2, 2] * point.z + this[2, 3],
        )

    fun inverseAffineOrNull(epsilon: Float = 1e-6f): PoseMatrix4? {
        val a00 = this[0, 0]
        val a01 = this[0, 1]
        val a02 = this[0, 2]
        val a10 = this[1, 0]
        val a11 = this[1, 1]
        val a12 = this[1, 2]
        val a20 = this[2, 0]
        val a21 = this[2, 1]
        val a22 = this[2, 2]

        val c00 = a11 * a22 - a12 * a21
        val c01 = a02 * a21 - a01 * a22
        val c02 = a01 * a12 - a02 * a11
        val c10 = a12 * a20 - a10 * a22
        val c11 = a00 * a22 - a02 * a20
        val c12 = a02 * a10 - a00 * a12
        val c20 = a10 * a21 - a11 * a20
        val c21 = a01 * a20 - a00 * a21
        val c22 = a00 * a11 - a01 * a10

        val det = a00 * c00 + a01 * c10 + a02 * c20
        if (!det.isFinite() || abs(det) <= epsilon) return null
        val invDet = 1f / det

        val i00 = c00 * invDet
        val i01 = c01 * invDet
        val i02 = c02 * invDet
        val i10 = c10 * invDet
        val i11 = c11 * invDet
        val i12 = c12 * invDet
        val i20 = c20 * invDet
        val i21 = c21 * invDet
        val i22 = c22 * invDet

        val tx = this[0, 3]
        val ty = this[1, 3]
        val tz = this[2, 3]
        return PoseMatrix4(
            floatArrayOf(
                i00, i10, i20, 0f,
                i01, i11, i21, 0f,
                i02, i12, i22, 0f,
                -(i00 * tx + i01 * ty + i02 * tz),
                -(i10 * tx + i11 * ty + i12 * tz),
                -(i20 * tx + i21 * ty + i22 * tz),
                1f,
            )
        )
    }

    fun times(other: PoseMatrix4): PoseMatrix4 {
        val out = FloatArray(MATRIX_SIZE)
        for (col in 0..3) {
            for (row in 0..3) {
                var sum = 0f
                for (k in 0..3) {
                    sum += this[row, k] * other[k, col]
                }
                out[row + col * 4] = sum
            }
        }
        return PoseMatrix4(out)
    }

    companion object {
        private const val MATRIX_SIZE = 16

        fun identity(): PoseMatrix4 = PoseMatrix4(
            floatArrayOf(
                1f, 0f, 0f, 0f,
                0f, 1f, 0f, 0f,
                0f, 0f, 1f, 0f,
                0f, 0f, 0f, 1f,
            )
        )

        fun fromColumnMajor(values: FloatArray): PoseMatrix4 = PoseMatrix4(values.copyOf())

        fun scale(x: Float, y: Float, z: Float): PoseMatrix4 = PoseMatrix4(
            floatArrayOf(
                x, 0f, 0f, 0f,
                0f, y, 0f, 0f,
                0f, 0f, z, 0f,
                0f, 0f, 0f, 1f,
            )
        )

        fun translation(x: Float, y: Float, z: Float): PoseMatrix4 = PoseMatrix4(
            floatArrayOf(
                1f, 0f, 0f, 0f,
                0f, 1f, 0f, 0f,
                0f, 0f, 1f, 0f,
                x, y, z, 1f,
            )
        )

        fun rotationZRadians(radians: Float): PoseMatrix4 {
            val c = cos(radians)
            val s = sin(radians)
            return PoseMatrix4(
                floatArrayOf(
                    c, s, 0f, 0f,
                    -s, c, 0f, 0f,
                    0f, 0f, 1f, 0f,
                    0f, 0f, 0f, 1f,
                )
            )
        }

        fun axisFlip(x: Boolean = false, y: Boolean = false, z: Boolean = false): PoseMatrix4 =
            scale(
                if (x) -1f else 1f,
                if (y) -1f else 1f,
                if (z) -1f else 1f,
            )

        fun fromRotationScaleTranslation(
            column0: PoseVector3,
            column1: PoseVector3,
            column2: PoseVector3,
            translation: PoseVector3,
        ): PoseMatrix4 = PoseMatrix4(
            floatArrayOf(
                column0.x, column0.y, column0.z, 0f,
                column1.x, column1.y, column1.z, 0f,
                column2.x, column2.y, column2.z, 0f,
                translation.x, translation.y, translation.z, 1f,
            )
        )
    }
}

data class PoseSpaceConversion(
    val engineFromCamera: PoseMatrix4 = PoseMatrix4.identity(),
    val faceLocalAdjustment: PoseMatrix4 = PoseMatrix4.identity(),
) {
    fun convert(mediaPipeColumnMajor: FloatArray): PoseMatrix4 {
        val mediaPipePose = PoseMatrix4.fromColumnMajor(mediaPipeColumnMajor)
        return engineFromCamera.times(mediaPipePose).times(faceLocalAdjustment)
    }

    companion object {
        val DEFAULT = PoseSpaceConversion()
    }
}

data class EnginePose(
    val engineMatrix: PoseMatrix4,
    val finalPoseMatrix: PoseMatrix4,
    val translation: PoseVector3,
    val rotation: PoseQuaternion,
    val rawScale: PoseVector3,
    val appliedScale: PoseVector3,
)

enum class AttachmentPoseSource {
    FACIAL_TRANSFORMATION_MATRIX,
    PROXY_LANDMARKS,
}

data class SelectedAttachmentPose(
    val source: AttachmentPoseSource,
    val rootMatrix: PoseMatrix4,
    val enginePose: EnginePose? = null,
    val proxyPose: ProxyAttachmentPose? = null,
)

object AttachmentPoseSelector {
    fun selectRootPose(
        facialTransformationMatrixes: List<FloatArray>,
        proxyAttachmentPose: ProxyAttachmentPose?,
        bindCalibration: PoseMatrix4 = PoseMatrix4.identity(),
        conversion: PoseSpaceConversion = PoseSpaceConversion.DEFAULT,
        applyLiveScale: Boolean = false,
    ): SelectedAttachmentPose? {
        for (matrix in facialTransformationMatrixes) {
            val enginePose = MediaPipePoseMatrix.toEnginePoseOrNull(
                mediaPipeColumnMajor = matrix,
                conversion = conversion,
                applyLiveScale = applyLiveScale,
            ) ?: continue
            val rootMatrix = enginePose.finalPoseMatrix.times(bindCalibration)
            if (rootMatrix.inverseAffineOrNull() != null) {
                return SelectedAttachmentPose(
                    source = AttachmentPoseSource.FACIAL_TRANSFORMATION_MATRIX,
                    rootMatrix = rootMatrix,
                    enginePose = enginePose,
                )
            }
        }

        return proxyAttachmentPose?.let {
            SelectedAttachmentPose(
                source = AttachmentPoseSource.PROXY_LANDMARKS,
                rootMatrix = it.rootMatrix,
                proxyPose = it,
            )
        }
    }
}

object MediaPipePoseMatrix {
    fun toEnginePoseOrNull(
        mediaPipeColumnMajor: FloatArray,
        conversion: PoseSpaceConversion = PoseSpaceConversion.DEFAULT,
        applyLiveScale: Boolean = false,
    ): EnginePose? {
        if (mediaPipeColumnMajor.size != 16) return null
        if (mediaPipeColumnMajor.any { !it.isFinite() }) return null
        val pose = toEnginePose(mediaPipeColumnMajor, conversion, applyLiveScale)
        return if (pose.finalPoseMatrix.toColumnMajorArray().all { it.isFinite() }) pose else null
    }

    fun toEnginePose(
        mediaPipeColumnMajor: FloatArray,
        conversion: PoseSpaceConversion = PoseSpaceConversion.DEFAULT,
        applyLiveScale: Boolean = false,
    ): EnginePose {
        val engineMatrix = conversion.convert(mediaPipeColumnMajor)
        return decomposeEngineMatrix(engineMatrix, applyLiveScale)
    }

    private fun decomposeEngineMatrix(
        matrix: PoseMatrix4,
        applyLiveScale: Boolean,
    ): EnginePose {
        var c0 = PoseVector3(matrix[0, 0], matrix[1, 0], matrix[2, 0])
        var c1 = PoseVector3(matrix[0, 1], matrix[1, 1], matrix[2, 1])
        var c2 = PoseVector3(matrix[0, 2], matrix[1, 2], matrix[2, 2])

        val sx = c0.lengthOrOne()
        val sy = c1.lengthOrOne()
        var sz = c2.lengthOrOne()
        c0 = c0.div(sx)
        c1 = c1.div(sy)
        c2 = c2.div(sz)

        if (determinant(c0, c1, c2) < 0f) {
            sz = -sz
            c2 = c2.times(-1f)
        }

        val rawScale = PoseVector3(sx, sy, sz)
        val appliedScale = if (applyLiveScale) rawScale else PoseVector3.ONE
        val finalC0 = c0.times(appliedScale.x)
        val finalC1 = c1.times(appliedScale.y)
        val finalC2 = c2.times(appliedScale.z)
        val translation = PoseVector3(matrix[0, 3], matrix[1, 3], matrix[2, 3])
        val finalMatrix = PoseMatrix4.fromRotationScaleTranslation(
            finalC0,
            finalC1,
            finalC2,
            translation,
        )

        return EnginePose(
            engineMatrix = matrix,
            finalPoseMatrix = finalMatrix,
            translation = translation,
            rotation = quaternionFromRotationColumns(c0, c1, c2),
            rawScale = rawScale,
            appliedScale = appliedScale,
        )
    }

    private fun PoseVector3.lengthOrOne(): Float {
        val length = sqrt(x * x + y * y + z * z)
        return if (length > EPSILON) length else 1f
    }

    private fun PoseVector3.div(value: Float): PoseVector3 =
        PoseVector3(x / value, y / value, z / value)

    private fun PoseVector3.times(value: Float): PoseVector3 =
        PoseVector3(x * value, y * value, z * value)

    private fun determinant(c0: PoseVector3, c1: PoseVector3, c2: PoseVector3): Float {
        return c0.x * (c1.y * c2.z - c1.z * c2.y) -
            c1.x * (c0.y * c2.z - c0.z * c2.y) +
            c2.x * (c0.y * c1.z - c0.z * c1.y)
    }

    private fun quaternionFromRotationColumns(
        c0: PoseVector3,
        c1: PoseVector3,
        c2: PoseVector3,
    ): PoseQuaternion {
        val m00 = c0.x
        val m01 = c1.x
        val m02 = c2.x
        val m10 = c0.y
        val m11 = c1.y
        val m12 = c2.y
        val m20 = c0.z
        val m21 = c1.z
        val m22 = c2.z
        val trace = m00 + m11 + m22

        val q = if (trace > 0f) {
            val s = sqrt(trace + 1f) * 2f
            PoseQuaternion(
                x = (m21 - m12) / s,
                y = (m02 - m20) / s,
                z = (m10 - m01) / s,
                w = 0.25f * s,
            )
        } else if (m00 > m11 && m00 > m22) {
            val s = sqrt(1f + m00 - m11 - m22) * 2f
            PoseQuaternion(
                x = 0.25f * s,
                y = (m01 + m10) / s,
                z = (m02 + m20) / s,
                w = (m21 - m12) / s,
            )
        } else if (m11 > m22) {
            val s = sqrt(1f + m11 - m00 - m22) * 2f
            PoseQuaternion(
                x = (m01 + m10) / s,
                y = 0.25f * s,
                z = (m12 + m21) / s,
                w = (m02 - m20) / s,
            )
        } else {
            val s = sqrt(1f + m22 - m00 - m11) * 2f
            PoseQuaternion(
                x = (m02 + m20) / s,
                y = (m12 + m21) / s,
                z = 0.25f * s,
                w = (m10 - m01) / s,
            )
        }
        return q.normalized()
    }

    private fun PoseQuaternion.normalized(): PoseQuaternion {
        val length = sqrt(x * x + y * y + z * z + w * w)
        if (length <= EPSILON) return PoseQuaternion(0f, 0f, 0f, 1f)
        val out = PoseQuaternion(x / length, y / length, z / length, w / length)
        return if (out.w < 0f) PoseQuaternion(-out.x, -out.y, -out.z, -out.w) else out
    }

    private const val EPSILON = 0.000001f
}
