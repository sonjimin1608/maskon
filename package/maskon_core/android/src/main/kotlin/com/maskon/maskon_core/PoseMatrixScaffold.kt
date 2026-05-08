package com.maskon.maskon_core

import kotlin.math.cos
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

object MediaPipePoseMatrix {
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
