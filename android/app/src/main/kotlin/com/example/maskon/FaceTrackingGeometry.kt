package com.example.maskon

import android.graphics.Rect
import android.hardware.camera2.CameraCharacteristics
import androidx.camera.camera2.interop.Camera2CameraInfo
import androidx.camera.core.Camera
import kotlin.math.abs
import kotlin.math.atan
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt
import kotlin.math.tan

data class TrackedFaceFrame(
    val timestampNanos: Long,
    val analysisWidth: Int,
    val analysisHeight: Int,
    val rotation: Int,
    val isFrontCamera: Boolean,
    val previewGeometry: PreviewGeometry,
    val projection: FittedProjection,
    val landmarks468: List<Vec3>,
    val overlayLandmarks468: List<OverlayPoint>,
    val runtimeFaceMatrix: Matrix4f,
)

data class WeightedPointPair(
    val source: Vec3,
    val target: Vec3,
    val weight: Double = 1.0,
)

data class CameraIntrinsics(
    val focalLengthX: Double,
    val focalLengthY: Double,
    val principalPointX: Double,
    val principalPointY: Double,
    val imageWidth: Int,
    val imageHeight: Int,
) {
    fun rotated(rotationDegrees: Int): CameraIntrinsics {
        val normalizedRotation = ((rotationDegrees % 360) + 360) % 360
        return when (normalizedRotation) {
            90 -> CameraIntrinsics(
                focalLengthX = focalLengthY,
                focalLengthY = focalLengthX,
                principalPointX = imageHeight.toDouble() - principalPointY,
                principalPointY = principalPointX,
                imageWidth = imageHeight,
                imageHeight = imageWidth,
            )
            180 -> CameraIntrinsics(
                focalLengthX = focalLengthX,
                focalLengthY = focalLengthY,
                principalPointX = imageWidth.toDouble() - principalPointX,
                principalPointY = imageHeight.toDouble() - principalPointY,
                imageWidth = imageWidth,
                imageHeight = imageHeight,
            )
            270 -> CameraIntrinsics(
                focalLengthX = focalLengthY,
                focalLengthY = focalLengthX,
                principalPointX = principalPointY,
                principalPointY = imageWidth.toDouble() - principalPointX,
                imageWidth = imageHeight,
                imageHeight = imageWidth,
            )
            else -> this
        }
    }

    fun scaledTo(
        width: Int,
        height: Int,
    ): CameraIntrinsics {
        if (imageWidth <= 0 || imageHeight <= 0) return this
        val scaleX = width.toDouble() / imageWidth.toDouble()
        val scaleY = height.toDouble() / imageHeight.toDouble()
        return CameraIntrinsics(
            focalLengthX = focalLengthX * scaleX,
            focalLengthY = focalLengthY * scaleY,
            principalPointX = principalPointX * scaleX,
            principalPointY = principalPointY * scaleY,
            imageWidth = width,
            imageHeight = height,
        )
    }
}

data class ApproximateFieldOfView(
    val horizontalDegrees: Double,
    val verticalDegrees: Double,
) {
    fun rotated(rotationDegrees: Int): ApproximateFieldOfView {
        val normalizedRotation = ((rotationDegrees % 360) + 360) % 360
        return if (normalizedRotation == 90 || normalizedRotation == 270) {
            ApproximateFieldOfView(
                horizontalDegrees = verticalDegrees,
                verticalDegrees = horizontalDegrees,
            )
        } else {
            this
        }
    }
}

data class CameraCalibrationSnapshot(
    val intrinsics: CameraIntrinsics? = null,
    val approximateFieldOfView: ApproximateFieldOfView? = null,
)

data class FittedProjection(
    val projectionMatrix: Matrix4f,
    val nearPlane: Double,
    val farPlane: Double,
    val viewportWidth: Int,
    val viewportHeight: Int,
    val source: String,
) {
    fun projectCameraPoint(point: Vec3): OverlayPoint {
        val clip = projectionMatrix.transformVector4(point.x, point.y, point.z, 1.0)
        val clipW = if (abs(clip[3]) <= 1e-6) {
            if (clip[3] >= 0.0) 1e-6 else -1e-6
        } else {
            clip[3]
        }
        val ndcX = clip[0] / clipW
        val ndcY = clip[1] / clipW
        return OverlayPoint(
            x = ((ndcX + 1.0) * 0.5).coerceIn(-4.0, 4.0),
            y = ((1.0 - ndcY) * 0.5).coerceIn(-4.0, 4.0),
        )
    }
}

object UprightFrameSpace {
    fun rotateImagePointToUpright(
        x: Double,
        y: Double,
        inputWidth: Int,
        inputHeight: Int,
        rotationDegrees: Int,
    ): OverlayPoint {
        val normalizedRotation = CaptureOrientation.normalizeRotation(rotationDegrees)
        return when (normalizedRotation) {
            90 -> OverlayPoint(
                x = inputHeight.toDouble() - y,
                y = x,
            )
            180 -> OverlayPoint(
                x = inputWidth.toDouble() - x,
                y = inputHeight.toDouble() - y,
            )
            270 -> OverlayPoint(
                x = y,
                y = inputWidth.toDouble() - x,
            )
            else -> OverlayPoint(x = x, y = y)
        }
    }

    fun rotateRuntimeFaceMatrixToUpright(
        runtimeFaceMatrix: Matrix4f,
        rotationDegrees: Int,
    ): Matrix4f {
        val correctionDegrees = when (CaptureOrientation.normalizeRotation(rotationDegrees)) {
            90 -> -90.0
            180 -> 180.0
            270 -> 90.0
            else -> 0.0
        }
        if (abs(correctionDegrees) <= 1e-9) {
            return runtimeFaceMatrix
        }
        val rotationCorrection = Matrix4f.compose(
            translation = Vec3.ZERO,
            rotation = Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), correctionDegrees),
            scale = Vec3.ONE,
        )
        return rotationCorrection * runtimeFaceMatrix
    }
}

object PreviewDisplayMapper {
    fun mapAnalysisPixelToDisplayPixel(
        point: OverlayPoint,
        analysisWidth: Int,
        analysisHeight: Int,
        previewGeometry: PreviewGeometry,
        mirrorX: Boolean = false,
    ): OverlayPoint {
        val sourceWidth = analysisWidth.toDouble().coerceAtLeast(1.0)
        val sourceHeight = analysisHeight.toDouble().coerceAtLeast(1.0)
        val destinationWidth = previewGeometry.displayWidth.toDouble().coerceAtLeast(1.0)
        val destinationHeight = previewGeometry.displayHeight.toDouble().coerceAtLeast(1.0)
        val coverScale = max(destinationWidth / sourceWidth, destinationHeight / sourceHeight)
        val fittedSourceWidth = (destinationWidth / coverScale).coerceAtLeast(1e-6)
        val fittedSourceHeight = (destinationHeight / coverScale).coerceAtLeast(1e-6)
        val sourceLeft = (sourceWidth - fittedSourceWidth) * 0.5
        val sourceTop = (sourceHeight - fittedSourceHeight) * 0.5
        val normalizedX = (point.x - sourceLeft) / fittedSourceWidth
        val normalizedY = (point.y - sourceTop) / fittedSourceHeight

        return OverlayPoint(
            x = (if (mirrorX) 1.0 - normalizedX else normalizedX) * destinationWidth,
            y = normalizedY * destinationHeight,
        )
    }

    fun mapAnalysisPixelToOverlay(
        point: OverlayPoint,
        analysisWidth: Int,
        analysisHeight: Int,
        previewGeometry: PreviewGeometry,
        mirrorX: Boolean = previewGeometry.isMirrored,
    ): OverlayPoint {
        val displayPoint = mapAnalysisPixelToDisplayPixel(
            point = point,
            analysisWidth = analysisWidth,
            analysisHeight = analysisHeight,
            previewGeometry = previewGeometry,
            mirrorX = mirrorX,
        )
        return OverlayPoint(
            x = displayPoint.x / previewGeometry.displayWidth.toDouble().coerceAtLeast(1.0),
            y = displayPoint.y / previewGeometry.displayHeight.toDouble().coerceAtLeast(1.0),
        )
    }
}

class Matrix4f private constructor(
    private val values: FloatArray,
) {
    fun toFloatArray(): FloatArray = values.copyOf()

    fun toDoubleArray(): DoubleArray = DoubleArray(16) { index -> values[index].toDouble() }

    operator fun times(other: Matrix4f): Matrix4f {
        val result = FloatArray(16)
        for (column in 0 until 4) {
            for (row in 0 until 4) {
                var sum = 0.0f
                for (k in 0 until 4) {
                    sum += values[(k * 4) + row] * other.values[(column * 4) + k]
                }
                result[(column * 4) + row] = sum
            }
        }
        return Matrix4f(result)
    }

    fun transformPoint(point: Vec3): Vec3 {
        val transformed = transformVector4(point.x, point.y, point.z, 1.0)
        val w = transformed[3]
        if (abs(w) <= 1e-6) {
            return Vec3(transformed[0], transformed[1], transformed[2])
        }
        return Vec3(
            x = transformed[0] / w,
            y = transformed[1] / w,
            z = transformed[2] / w,
        )
    }

    fun transformDirection(direction: Vec3): Vec3 {
        val transformed = transformVector4(direction.x, direction.y, direction.z, 0.0)
        return Vec3(transformed[0], transformed[1], transformed[2])
    }

    fun transformVector4(
        x: Double,
        y: Double,
        z: Double,
        w: Double,
    ): DoubleArray {
        return doubleArrayOf(
            (values[0] * x) + (values[4] * y) + (values[8] * z) + (values[12] * w),
            (values[1] * x) + (values[5] * y) + (values[9] * z) + (values[13] * w),
            (values[2] * x) + (values[6] * y) + (values[10] * z) + (values[14] * w),
            (values[3] * x) + (values[7] * y) + (values[11] * z) + (values[15] * w),
        )
    }

    fun decomposeSimilarity(): DecomposedTransform {
        val translation = Vec3(
            values[12].toDouble(),
            values[13].toDouble(),
            values[14].toDouble(),
        )
        val right = Vec3(values[0].toDouble(), values[1].toDouble(), values[2].toDouble())
        val up = Vec3(values[4].toDouble(), values[5].toDouble(), values[6].toDouble())
        val front = Vec3(values[8].toDouble(), values[9].toDouble(), values[10].toDouble())
        val scale = Vec3(right.length(), up.length(), front.length())
        val rotation = Quaternion.fromAxes(
            right = if (scale.x <= 1e-9) Vec3(1.0, 0.0, 0.0) else right / scale.x,
            up = if (scale.y <= 1e-9) Vec3(0.0, 1.0, 0.0) else up / scale.y,
            front = if (scale.z <= 1e-9) Vec3(0.0, 0.0, 1.0) else front / scale.z,
        )
        return DecomposedTransform(
            translation = translation,
            rotation = rotation,
            scale = scale,
        )
    }

    fun inverseSimilarity(): Matrix4f {
        val decomposed = decomposeSimilarity()
        val uniformScale = max(1e-9, decomposed.scale.averageComponent())
        val inverseRotation = decomposed.rotation.conjugate()
        val inverseTranslation = inverseRotation.rotate(decomposed.translation * -1.0) / uniformScale
        return compose(
            translation = inverseTranslation,
            rotation = inverseRotation,
            scale = uniformScaleVec(1.0 / uniformScale),
        )
    }

    fun mirroredClipX(): Matrix4f {
        val mirrored = values.copyOf()
        mirrored[0] *= -1f
        mirrored[4] *= -1f
        mirrored[8] *= -1f
        mirrored[12] *= -1f
        return Matrix4f(mirrored)
    }

    companion object {
        fun identity(): Matrix4f = Matrix4f(
            floatArrayOf(
                1f, 0f, 0f, 0f,
                0f, 1f, 0f, 0f,
                0f, 0f, 1f, 0f,
                0f, 0f, 0f, 1f,
            ),
        )

        fun fromColumnMajor(values: FloatArray): Matrix4f {
            require(values.size == 16) { "Matrix4f requires 16 values" }
            return Matrix4f(values.copyOf())
        }

        fun compose(
            translation: Vec3,
            rotation: Quaternion,
            scale: Vec3,
        ): Matrix4f {
            val normalized = rotation.normalized()
            val xx = normalized.x * normalized.x
            val yy = normalized.y * normalized.y
            val zz = normalized.z * normalized.z
            val xy = normalized.x * normalized.y
            val xz = normalized.x * normalized.z
            val yz = normalized.y * normalized.z
            val wx = normalized.w * normalized.x
            val wy = normalized.w * normalized.y
            val wz = normalized.w * normalized.z

            val right = Vec3(
                x = 1.0 - (2.0 * (yy + zz)),
                y = 2.0 * (xy + wz),
                z = 2.0 * (xz - wy),
            ) * scale.x
            val up = Vec3(
                x = 2.0 * (xy - wz),
                y = 1.0 - (2.0 * (xx + zz)),
                z = 2.0 * (yz + wx),
            ) * scale.y
            val front = Vec3(
                x = 2.0 * (xz + wy),
                y = 2.0 * (yz - wx),
                z = 1.0 - (2.0 * (xx + yy)),
            ) * scale.z

            return Matrix4f(
                floatArrayOf(
                    right.x.toFloat(), right.y.toFloat(), right.z.toFloat(), 0f,
                    up.x.toFloat(), up.y.toFloat(), up.z.toFloat(), 0f,
                    front.x.toFloat(), front.y.toFloat(), front.z.toFloat(), 0f,
                    translation.x.toFloat(), translation.y.toFloat(), translation.z.toFloat(), 1f,
                ),
            )
        }

        fun fromMaskTransform(transform: MaskTransform): Matrix4f {
            val scaledRotation = Quaternion.fromAxisAngle(Vec3(0.0, 0.0, 1.0), transform.rotationDegrees.z) *
                Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), transform.rotationDegrees.y) *
                Quaternion.fromAxisAngle(Vec3(1.0, 0.0, 0.0), transform.rotationDegrees.x)
            return compose(
                translation = transform.translation,
                rotation = scaledRotation,
                scale = uniformScaleVec(transform.scale),
            )
        }

        fun frustum(
            left: Double,
            right: Double,
            bottom: Double,
            top: Double,
            near: Double,
            far: Double,
        ): Matrix4f {
            val result = FloatArray(16)
            result[0] = ((2.0 * near) / (right - left)).toFloat()
            result[5] = ((2.0 * near) / (top - bottom)).toFloat()
            result[8] = ((right + left) / (right - left)).toFloat()
            result[9] = ((top + bottom) / (top - bottom)).toFloat()
            result[10] = (-(far + near) / (far - near)).toFloat()
            result[11] = -1f
            result[14] = ((-2.0 * far * near) / (far - near)).toFloat()
            return Matrix4f(result)
        }
    }
}

data class DecomposedTransform(
    val translation: Vec3,
    val rotation: Quaternion,
    val scale: Vec3,
)

object FaceProjectionFactory {
    private const val DEFAULT_NEAR_PLANE = 0.1
    private const val DEFAULT_FAR_PLANE = 100.0
    private const val DEFAULT_VERTICAL_FOV_DEGREES = 63.0

    fun create(
        previewGeometry: PreviewGeometry,
        calibration: CameraCalibrationSnapshot?,
        runtimeFaceMatrix: Matrix4f? = null,
        uprightLandmarkPixels: List<OverlayPoint>? = null,
    ): FittedProjection {
        if (runtimeFaceMatrix != null && uprightLandmarkPixels != null) {
            fromFaceGeometryFit(
                width = previewGeometry.displayWidth,
                height = previewGeometry.displayHeight,
                runtimeFaceMatrix = runtimeFaceMatrix,
                uprightLandmarkPixels = uprightLandmarkPixels,
                isMirrored = previewGeometry.isMirrored,
            )?.let { return it }
        }

        val exactIntrinsics = calibration?.intrinsics
            ?.rotated(previewGeometry.rotationDegrees)
            ?.scaledTo(previewGeometry.displayWidth, previewGeometry.displayHeight)
        if (exactIntrinsics != null) {
            return fromIntrinsics(
                intrinsics = exactIntrinsics,
                isMirrored = previewGeometry.isMirrored,
                source = "intrinsics",
            )
        }

        val approximateFov = calibration?.approximateFieldOfView
            ?.rotated(previewGeometry.rotationDegrees)
        if (approximateFov != null) {
            return fromApproximateFov(
                width = previewGeometry.displayWidth,
                height = previewGeometry.displayHeight,
                approximateFov = approximateFov,
                isMirrored = previewGeometry.isMirrored,
                source = "sensorFov",
            )
        }

        return fromVerticalFov(
            width = previewGeometry.displayWidth,
            height = previewGeometry.displayHeight,
            verticalFovDegrees = DEFAULT_VERTICAL_FOV_DEGREES,
            isMirrored = previewGeometry.isMirrored,
            source = "fallback63",
        )
    }

    private fun fromFaceGeometryFit(
        width: Int,
        height: Int,
        runtimeFaceMatrix: Matrix4f,
        uprightLandmarkPixels: List<OverlayPoint>,
        isMirrored: Boolean,
    ): FittedProjection? {
        val fittedIntrinsics = estimateFaceGeometryIntrinsics(
            width = width,
            height = height,
            runtimeFaceMatrix = runtimeFaceMatrix,
            uprightLandmarkPixels = uprightLandmarkPixels,
        ) ?: return null
        return fromIntrinsics(
            intrinsics = fittedIntrinsics,
            isMirrored = isMirrored,
            source = "faceSolve",
        )
    }

    private fun estimateFaceGeometryIntrinsics(
        width: Int,
        height: Int,
        runtimeFaceMatrix: Matrix4f,
        uprightLandmarkPixels: List<OverlayPoint>,
    ): CameraIntrinsics? {
        val pairs = buildList {
            val landmarkCount = min(MediaPipeCanonicalFace.LANDMARK_COUNT, uprightLandmarkPixels.size)
            for (index in 0 until landmarkCount) {
                val cameraPoint = runtimeFaceMatrix.transformPoint(MediaPipeCanonicalFace.LANDMARKS[index])
                val depth = -cameraPoint.z
                if (!cameraPoint.isFinite() || depth <= 1e-4) {
                    continue
                }
                add(
                    ProjectionSolvePair(
                        xRatio = cameraPoint.x / depth,
                        yRatio = cameraPoint.y / depth,
                        pixel = uprightLandmarkPixels[index],
                    ),
                )
            }
        }
        if (pairs.size < 32) {
            return null
        }

        val xFit = fitLine(
            xs = pairs.map { it.xRatio },
            ys = pairs.map { it.pixel.x },
        ) ?: return null
        val yFit = fitLine(
            xs = pairs.map { it.yRatio },
            ys = pairs.map { it.pixel.y },
        ) ?: return null

        val fx = xFit.slope
        val fy = -yFit.slope
        val cx = xFit.intercept
        val cy = yFit.intercept

        if (!fx.isFinite() || !fy.isFinite() || fx <= 1e-3 || fy <= 1e-3) {
            return null
        }
        if (!cx.isFinite() || !cy.isFinite()) {
            return null
        }

        return CameraIntrinsics(
            focalLengthX = fx,
            focalLengthY = fy,
            principalPointX = cx,
            principalPointY = cy,
            imageWidth = width,
            imageHeight = height,
        )
    }

    private fun fitLine(
        xs: List<Double>,
        ys: List<Double>,
    ): LinearFit? {
        if (xs.size != ys.size || xs.size < 2) {
            return null
        }
        val meanX = xs.average()
        val meanY = ys.average()
        var covariance = 0.0
        var variance = 0.0
        for (index in xs.indices) {
            val dx = xs[index] - meanX
            covariance += dx * (ys[index] - meanY)
            variance += dx * dx
        }
        if (!covariance.isFinite() || !variance.isFinite() || variance <= 1e-9) {
            return null
        }
        val slope = covariance / variance
        val intercept = meanY - (slope * meanX)
        if (!slope.isFinite() || !intercept.isFinite()) {
            return null
        }
        return LinearFit(
            slope = slope,
            intercept = intercept,
        )
    }

    private fun fromIntrinsics(
        intrinsics: CameraIntrinsics,
        isMirrored: Boolean,
        source: String,
    ): FittedProjection {
        val near = DEFAULT_NEAR_PLANE
        val far = DEFAULT_FAR_PLANE
        val width = intrinsics.imageWidth.toDouble().coerceAtLeast(1.0)
        val height = intrinsics.imageHeight.toDouble().coerceAtLeast(1.0)
        val left = -intrinsics.principalPointX * near / intrinsics.focalLengthX
        val right = (width - intrinsics.principalPointX) * near / intrinsics.focalLengthX
        val top = intrinsics.principalPointY * near / intrinsics.focalLengthY
        val bottom = -(height - intrinsics.principalPointY) * near / intrinsics.focalLengthY
        val projection = Matrix4f.frustum(
            left = left,
            right = right,
            bottom = bottom,
            top = top,
            near = near,
            far = far,
        )
        return FittedProjection(
            projectionMatrix = if (isMirrored) projection.mirroredClipX() else projection,
            nearPlane = near,
            farPlane = far,
            viewportWidth = intrinsics.imageWidth,
            viewportHeight = intrinsics.imageHeight,
            source = source,
        )
    }

    private fun fromApproximateFov(
        width: Int,
        height: Int,
        approximateFov: ApproximateFieldOfView,
        isMirrored: Boolean,
        source: String,
    ): FittedProjection {
        val near = DEFAULT_NEAR_PLANE
        val far = DEFAULT_FAR_PLANE
        val top = near * tan(Math.toRadians(approximateFov.verticalDegrees) * 0.5)
        val right = near * tan(Math.toRadians(approximateFov.horizontalDegrees) * 0.5)
        val projection = Matrix4f.frustum(
            left = -right,
            right = right,
            bottom = -top,
            top = top,
            near = near,
            far = far,
        )
        return FittedProjection(
            projectionMatrix = if (isMirrored) projection.mirroredClipX() else projection,
            nearPlane = near,
            farPlane = far,
            viewportWidth = width,
            viewportHeight = height,
            source = source,
        )
    }

    private fun fromVerticalFov(
        width: Int,
        height: Int,
        verticalFovDegrees: Double,
        isMirrored: Boolean,
        source: String,
    ): FittedProjection {
        val aspect = width.toDouble().coerceAtLeast(1.0) / height.toDouble().coerceAtLeast(1.0)
        val near = DEFAULT_NEAR_PLANE
        val far = DEFAULT_FAR_PLANE
        val top = near * tan(Math.toRadians(verticalFovDegrees) * 0.5)
        val right = top * aspect
        val projection = Matrix4f.frustum(
            left = -right,
            right = right,
            bottom = -top,
            top = top,
            near = near,
            far = far,
        )
        return FittedProjection(
            projectionMatrix = if (isMirrored) projection.mirroredClipX() else projection,
            nearPlane = near,
            farPlane = far,
            viewportWidth = width,
            viewportHeight = height,
            source = source,
        )
    }
}

private data class ProjectionSolvePair(
    val xRatio: Double,
    val yRatio: Double,
    val pixel: OverlayPoint,
)

private data class LinearFit(
    val slope: Double,
    val intercept: Double,
)

object CameraCalibrationResolver {
    fun resolve(camera: Camera?): CameraCalibrationSnapshot? {
        if (camera == null) return null
        val camera2Info = Camera2CameraInfo.from(camera.cameraInfo)

        val intrinsicCalibration =
            camera2Info.getCameraCharacteristic(CameraCharacteristics.LENS_INTRINSIC_CALIBRATION)
        val activeArray =
            camera2Info.getCameraCharacteristic(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE)
        val exactIntrinsics =
            if (intrinsicCalibration != null && intrinsicCalibration.size >= 4 && activeArray != null) {
                activeArray.toCameraIntrinsics(intrinsicCalibration)
            } else {
                null
            }

        val approximateFov = if (exactIntrinsics == null) {
            approximateFieldOfView(camera2Info)
        } else {
            null
        }

        return if (exactIntrinsics == null && approximateFov == null) {
            null
        } else {
            CameraCalibrationSnapshot(
                intrinsics = exactIntrinsics,
                approximateFieldOfView = approximateFov,
            )
        }
    }

    private fun approximateFieldOfView(
        camera2Info: Camera2CameraInfo,
    ): ApproximateFieldOfView? {
        val focalLengths =
            camera2Info.getCameraCharacteristic(CameraCharacteristics.LENS_INFO_AVAILABLE_FOCAL_LENGTHS)
        val sensorSize =
            camera2Info.getCameraCharacteristic(CameraCharacteristics.SENSOR_INFO_PHYSICAL_SIZE)
        if (focalLengths == null || focalLengths.isEmpty() || sensorSize == null) {
            return null
        }

        val focalLengthMm = focalLengths.firstOrNull()?.toDouble() ?: return null
        if (focalLengthMm <= 1e-6) {
            return null
        }

        val horizontalFov =
            Math.toDegrees(2.0 * atan((sensorSize.width.toDouble() * 0.5) / focalLengthMm))
        val verticalFov =
            Math.toDegrees(2.0 * atan((sensorSize.height.toDouble() * 0.5) / focalLengthMm))
        return ApproximateFieldOfView(
            horizontalDegrees = horizontalFov,
            verticalDegrees = verticalFov,
        )
    }

    private fun Rect.toCameraIntrinsics(intrinsicCalibration: FloatArray): CameraIntrinsics {
        return CameraIntrinsics(
            focalLengthX = intrinsicCalibration[0].toDouble(),
            focalLengthY = intrinsicCalibration[1].toDouble(),
            principalPointX = intrinsicCalibration[2].toDouble() - left.toDouble(),
            principalPointY = intrinsicCalibration[3].toDouble() - top.toDouble(),
            imageWidth = width(),
            imageHeight = height(),
        )
    }
}

object FaceBindMatrixComputer {
    fun computeSimilarity(pairs: List<WeightedPointPair>): Matrix4f {
        require(pairs.size >= 3) { "At least three point pairs are required for a bind matrix" }
        val validPairs = pairs.filter { pair ->
            pair.weight > 0.0 && pair.source.isFinite() && pair.target.isFinite()
        }
        require(validPairs.size >= 3) { "At least three finite weighted point pairs are required" }

        val totalWeight = validPairs.sumOf { it.weight }.coerceAtLeast(1e-9)
        val sourceCentroid = validPairs.fold(Vec3.ZERO) { total, pair ->
            total + (pair.source * (pair.weight / totalWeight))
        }
        val targetCentroid = validPairs.fold(Vec3.ZERO) { total, pair ->
            total + (pair.target * (pair.weight / totalWeight))
        }

        var sxx = 0.0
        var sxy = 0.0
        var sxz = 0.0
        var syx = 0.0
        var syy = 0.0
        var syz = 0.0
        var szx = 0.0
        var szy = 0.0
        var szz = 0.0
        var scaleDenominator = 0.0

        validPairs.forEach { pair ->
            val weight = pair.weight / totalWeight
            val source = pair.source - sourceCentroid
            val target = pair.target - targetCentroid
            sxx += weight * source.x * target.x
            sxy += weight * source.x * target.y
            sxz += weight * source.x * target.z
            syx += weight * source.y * target.x
            syy += weight * source.y * target.y
            syz += weight * source.y * target.z
            szx += weight * source.z * target.x
            szy += weight * source.z * target.y
            szz += weight * source.z * target.z
            scaleDenominator += weight * source.dot(source)
        }

        val davenport = arrayOf(
            doubleArrayOf(
                sxx + syy + szz,
                syz - szy,
                szx - sxz,
                sxy - syx,
            ),
            doubleArrayOf(
                syz - szy,
                sxx - syy - szz,
                sxy + syx,
                szx + sxz,
            ),
            doubleArrayOf(
                szx - sxz,
                sxy + syx,
                -sxx + syy - szz,
                syz + szy,
            ),
            doubleArrayOf(
                sxy - syx,
                szx + sxz,
                syz + szy,
                -sxx - syy + szz,
            ),
        )

        var quaternionVector = doubleArrayOf(1.0, 0.0, 0.0, 0.0)
        repeat(32) {
            val next = DoubleArray(4)
            for (row in 0 until 4) {
                next[row] =
                    (davenport[row][0] * quaternionVector[0]) +
                        (davenport[row][1] * quaternionVector[1]) +
                        (davenport[row][2] * quaternionVector[2]) +
                        (davenport[row][3] * quaternionVector[3])
            }
            val length = sqrt(next.sumOf { it * it }).coerceAtLeast(1e-9)
            quaternionVector = DoubleArray(4) { index -> next[index] / length }
        }

        val rotation = Quaternion(
            w = quaternionVector[0],
            x = quaternionVector[1],
            y = quaternionVector[2],
            z = quaternionVector[3],
        ).normalized()

        val scaleNumerator = validPairs.sumOf { pair ->
            val weight = pair.weight / totalWeight
            val source = pair.source - sourceCentroid
            val target = pair.target - targetCentroid
            weight * target.dot(rotation.rotate(source))
        }
        val uniformScale = if (scaleDenominator <= 1e-9) {
            1.0
        } else {
            scaleNumerator / scaleDenominator
        }
        val translation =
            targetCentroid - rotation.rotate(sourceCentroid * uniformScale)
        return Matrix4f.compose(
            translation = translation,
            rotation = rotation,
            scale = uniformScaleVec(uniformScale),
        )
    }
}
