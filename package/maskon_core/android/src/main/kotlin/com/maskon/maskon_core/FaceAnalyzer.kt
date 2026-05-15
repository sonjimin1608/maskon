package com.maskon.maskon_core

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.Rect
import android.graphics.RectF
import android.os.SystemClock
import android.util.Log
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarkerResult
import java.io.IOException
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.roundToInt

class FaceAnalyzer(
    private val context: Context,
    /**
     * 전면 카메라 여부.
     *
     * CameraX `PreviewView` 는 전면 카메라일 때 화면을 자동으로 좌우 반전(거울)해
     * 사용자에게 보여주지만, `ImageAnalysis` 가 우리에게 넘겨주는 raw `ImageProxy`
     * 는 mirror 가 적용되지 않은 원본이다. 그 상태로 MediaPipe 에 넘기면
     * `facialTransformationMatrixes` 가 raw 좌표계로 계산되어, mirror 된
     * PreviewView 위에 그릴 때 X 축이 반대로 회전하는 문제(오른쪽으로 고개를
     * 돌리면 마스크가 왼쪽으로 도는 현상) 가 발생한다.
     *
     * 따라서 전면 카메라일 때는 detect 직전에 bitmap 을 한 번 horizontal flip
     * 해서 PreviewView 와 동일한 좌표계로 맞춰준다.
     */
    private val isFrontCamera: Boolean,
    private val outputFacialTransformationMatrixes: Boolean = false,
    private val onFaceFrameExtracted: ((FaceFrame) -> Unit)? = null,
    private val onLandmarksDetected: (FaceLandmarkerResult, Int, Int, Matrix) -> Unit
) : ImageAnalysis.Analyzer {

    private var faceLandmarker: FaceLandmarker? = null
    val isReady: Boolean
        get() = faceLandmarker != null
    private val detectionInFlight = AtomicBoolean(false)
    private var submittedFrames: Long = 0L
    private var skippedFrames: Long = 0L
    private var lastStatsLogMs: Long = 0L
    private var lastLoggedSubmittedFrames: Long = 0L
    private var lastLoggedSkippedFrames: Long = 0L
    private var lastPreprocessMs: Double = 0.0
    private var lastCopyMs: Double = 0.0
    private var lastCropMs: Double = 0.0
    private var lastTransformMs: Double = 0.0
    private var lastMpImageBuildMs: Double = 0.0
    private var lastDetectSubmitAgeMs: Long = 0L
    private var lastDetectAsyncMs: Long = 0L
    private var lastResultAgeMs: Long = 0L
    private var lastImageCopyPath: String = "unknown"
    private var lastPixelStride: Int = -1
    private var lastRowStride: Int = -1
    private var lastRotationDegrees: Int = 0
    private var reusableSourceBitmap: Bitmap? = null
    private var reusableCroppedBitmap: Bitmap? = null
    private var reusableTransformedBitmap: Bitmap? = null
    private var pendingSensorToAnalysisTransform: Matrix = Matrix()
    private val transformMatrix = Matrix()
    private val transformBounds = RectF()
    private val transformCanvas = Canvas()
    private val transformPaint = Paint(Paint.FILTER_BITMAP_FLAG)

    init {
        setupLandmarker()
    }

    private fun setupLandmarker() {
        if (!isModelAvailable(context)) {
            Log.w(TAG, "FaceLandmarker model asset is missing: $MODEL_ASSET_PATH")
            return
        }

        try {
            val baseOptions = BaseOptions.builder()
                .setModelAssetPath(MODEL_ASSET_PATH)
                .build()

            val options = FaceLandmarker.FaceLandmarkerOptions.builder()
                .setBaseOptions(baseOptions)
                .setNumFaces(1)
                .setMinFaceDetectionConfidence(0.5f)
                .setMinFacePresenceConfidence(0.5f)
                .setMinTrackingConfidence(0.5f)
                .setOutputFaceBlendshapes(false)
                .setOutputFacialTransformationMatrixes(outputFacialTransformationMatrixes)
                .setRunningMode(RunningMode.LIVE_STREAM)
                .setResultListener { result, image ->
                    lastResultAgeMs = SystemClock.uptimeMillis() - result.timestampMs()
                    lastDetectAsyncMs = (lastResultAgeMs - lastDetectSubmitAgeMs).coerceAtLeast(0L)
                    try {
                        onFaceFrameExtracted?.invoke(extractFaceFrame(result))
                        onLandmarksDetected(result, image.width, image.height, Matrix(pendingSensorToAnalysisTransform))
                    } finally {
                        detectionInFlight.set(false)
                    }
                }
                .setErrorListener { error ->
                    detectionInFlight.set(false)
                    Log.e(TAG, "FaceLandmarker error: ${error.message}")
                }
                .build()

            faceLandmarker = FaceLandmarker.createFromOptions(context, options)
            Log.i(TAG, "FaceLandmarker created successfully")
        } catch (t: Throwable) {
            Log.e(TAG, "FaceLandmarker setup failed", t)
        }
    }

    @Synchronized
    override fun analyze(imageProxy: ImageProxy) {
        if (faceLandmarker == null) {
            imageProxy.close()
            return
        }
        val nowMs = SystemClock.uptimeMillis()
        if (!detectionInFlight.compareAndSet(false, true)) {
            skippedFrames += 1
            maybeLogAnalyzerStats(nowMs, imageProxy.width, imageProxy.height)
            imageProxy.close()
            return
        }

        try {
            val preprocessStartedNs = SystemClock.elapsedRealtimeNanos()
            // MediaPipe 처리를 위해 Bitmap 추출 및 회전 (+ 전면이면 mirror)
            val plane = imageProxy.planes.firstOrNull()
            lastPixelStride = plane?.pixelStride ?: -1
            lastRowStride = plane?.rowStride ?: -1
            val copyStartedNs = SystemClock.elapsedRealtimeNanos()
            val reusableBitmap = imageProxy.copyToReusableBitmap()
            val bitmap = reusableBitmap ?: imageProxy.toBitmap()
            lastImageCopyPath = if (reusableBitmap != null) "rgba_reusable" else "toBitmap"
            lastCopyMs = elapsedMs(copyStartedNs)
            val rotationDegrees = imageProxy.imageInfo.rotationDegrees
            lastRotationDegrees = rotationDegrees

            val cropRect = normalizedCropRect(imageProxy.cropRect, bitmap.width, bitmap.height)
            val cropStartedNs = SystemClock.elapsedRealtimeNanos()
            val croppedBitmap = cropBitmapIfNeeded(bitmap, cropRect)
            lastCropMs = elapsedMs(cropStartedNs)
            val transformStartedNs = SystemClock.elapsedRealtimeNanos()
            val bitmapTransform = buildBitmapTransform(croppedBitmap, rotationDegrees)
            pendingSensorToAnalysisTransform = Matrix(imageProxy.imageInfo.sensorToBufferTransformMatrix).apply {
                postTranslate(
                    -cropRect.left.toFloat(),
                    -cropRect.top.toFloat(),
                )
                postConcat(bitmapTransform)
            }
            val transformedBitmap = transformBitmapIfNeeded(croppedBitmap, bitmapTransform)
            if (transformedBitmap !== croppedBitmap) {
                recycleIfNotReusable(croppedBitmap)
            }
            if (croppedBitmap !== bitmap) {
                recycleIfNotReusable(bitmap)
            }
            lastTransformMs = elapsedMs(transformStartedNs)

            val mpImageBuildStartedNs = SystemClock.elapsedRealtimeNanos()
            val mpImage = BitmapImageBuilder(transformedBitmap).build()
            lastMpImageBuildMs = elapsedMs(mpImageBuildStartedNs)
            lastPreprocessMs = (SystemClock.elapsedRealtimeNanos() - preprocessStartedNs) / 1_000_000.0
            lastDetectSubmitAgeMs = SystemClock.uptimeMillis() - nowMs

            // LIVE_STREAM 모드는 프레임의 타임스탬프를 요구함
            faceLandmarker?.detectAsync(mpImage, nowMs)
            submittedFrames += 1
            maybeLogAnalyzerStats(nowMs, imageProxy.width, imageProxy.height)
        } catch (e: Exception) {
            detectionInFlight.set(false)
            Log.e(TAG, "Error processing image for FaceLandmarker", e)
        } finally {
            imageProxy.close()
        }
    }

    @Synchronized
    fun close() {
        try {
            faceLandmarker?.close()
        } catch (e: Exception) {
            Log.e(TAG, "FaceLandmarker close error", e)
        }
        detectionInFlight.set(false)
        faceLandmarker = null
        recycleReusableBitmaps()
    }

    private fun ImageProxy.copyToReusableBitmap(): Bitmap? {
        if (format != PixelFormat.RGBA_8888 || planes.isEmpty()) return null

        val plane = planes[0]
        if (plane.pixelStride != RGBA_BYTES_PER_PIXEL) return null
        if (plane.rowStride != width * RGBA_BYTES_PER_PIXEL) return null

        val bitmap = obtainSourceBitmap(width, height)
        val buffer = plane.buffer
        buffer.rewind()
        bitmap.copyPixelsFromBuffer(buffer)
        return bitmap
    }

    private fun obtainSourceBitmap(width: Int, height: Int): Bitmap {
        val current = reusableSourceBitmap
        if (current != null && current.width == width && current.height == height && !current.isRecycled) {
            return current
        }
        current?.recycle()
        return Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).also {
            reusableSourceBitmap = it
        }
    }

    private fun normalizedCropRect(cropRect: Rect, bitmapWidth: Int, bitmapHeight: Int): Rect {
        val left = cropRect.left.coerceIn(0, bitmapWidth - 1)
        val top = cropRect.top.coerceIn(0, bitmapHeight - 1)
        val right = cropRect.right.coerceIn(left + 1, bitmapWidth)
        val bottom = cropRect.bottom.coerceIn(top + 1, bitmapHeight)
        return Rect(left, top, right, bottom)
    }

    private fun cropBitmapIfNeeded(bitmap: Bitmap, cropRect: Rect): Bitmap {
        val left = cropRect.left
        val top = cropRect.top
        val right = cropRect.right
        val bottom = cropRect.bottom
        if (left == 0 && top == 0 && right == bitmap.width && bottom == bitmap.height) {
            return bitmap
        }

        val target = obtainCroppedBitmap(right - left, bottom - top)
        transformCanvas.setBitmap(target)
        transformCanvas.drawBitmap(bitmap, -left.toFloat(), -top.toFloat(), null)
        transformCanvas.setBitmap(null)
        return target
    }

    private fun obtainCroppedBitmap(width: Int, height: Int): Bitmap {
        val current = reusableCroppedBitmap
        if (current != null && current.width == width && current.height == height && !current.isRecycled) {
            return current
        }
        current?.recycle()
        return Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).also {
            reusableCroppedBitmap = it
        }
    }

    private fun buildBitmapTransform(bitmap: Bitmap, rotationDegrees: Int): Matrix {
        val normalizedRotation = ((rotationDegrees % FULL_ROTATION_DEGREES) + FULL_ROTATION_DEGREES) %
            FULL_ROTATION_DEGREES

        transformMatrix.reset()
        if (normalizedRotation != 0) {
            transformMatrix.postRotate(normalizedRotation.toFloat())
        }
        if (isFrontCamera) {
            transformMatrix.postScale(-1f, 1f)
        }

        transformBounds.set(0f, 0f, bitmap.width.toFloat(), bitmap.height.toFloat())
        transformMatrix.mapRect(transformBounds)
        transformMatrix.postTranslate(-transformBounds.left, -transformBounds.top)
        return Matrix(transformMatrix)
    }

    private fun transformBitmapIfNeeded(bitmap: Bitmap, bitmapTransform: Matrix): Bitmap {
        if (bitmapTransform.isIdentity) return bitmap

        transformBounds.set(0f, 0f, bitmap.width.toFloat(), bitmap.height.toFloat())
        bitmapTransform.mapRect(transformBounds)
        val targetWidth = transformBounds.width().roundToInt().coerceAtLeast(1)
        val targetHeight = transformBounds.height().roundToInt().coerceAtLeast(1)
        val target = obtainTransformedBitmap(targetWidth, targetHeight)

        transformCanvas.setBitmap(target)
        transformCanvas.drawBitmap(bitmap, bitmapTransform, transformPaint)
        transformCanvas.setBitmap(null)
        return target
    }

    private fun obtainTransformedBitmap(width: Int, height: Int): Bitmap {
        val current = reusableTransformedBitmap
        if (current != null && current.width == width && current.height == height && !current.isRecycled) {
            return current
        }
        current?.recycle()
        return Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).also {
            reusableTransformedBitmap = it
        }
    }

    private fun recycleIfNotReusable(bitmap: Bitmap) {
        if (
            bitmap !== reusableSourceBitmap &&
            bitmap !== reusableCroppedBitmap &&
            bitmap !== reusableTransformedBitmap
        ) {
            bitmap.recycle()
        }
    }

    private fun recycleReusableBitmaps() {
        reusableSourceBitmap?.recycle()
        reusableSourceBitmap = null
        reusableCroppedBitmap?.recycle()
        reusableCroppedBitmap = null
        reusableTransformedBitmap?.recycle()
        reusableTransformedBitmap = null
        transformCanvas.setBitmap(null)
    }

    private fun maybeLogAnalyzerStats(nowMs: Long, width: Int, height: Int) {
        if (nowMs - lastStatsLogMs < STATS_LOG_INTERVAL_MS) return
        lastStatsLogMs = nowMs
        val submittedDelta = submittedFrames - lastLoggedSubmittedFrames
        val skippedDelta = skippedFrames - lastLoggedSkippedFrames
        val totalDelta = submittedDelta + skippedDelta
        val skipRate = if (totalDelta > 0L) {
            skippedDelta.toDouble() / totalDelta.toDouble()
        } else {
            0.0
        }
        lastLoggedSubmittedFrames = submittedFrames
        lastLoggedSkippedFrames = skippedFrames
        Log.d(
            TAG,
            "FaceAnalyzer stats image=${width}x$height " +
                "submitted=$submittedFrames(+${submittedDelta}) " +
                "skipped=$skippedFrames(+${skippedDelta}) " +
                "skipRate=${String.format("%.2f", skipRate)} " +
                "preprocessMs=${String.format("%.2f", lastPreprocessMs)} " +
                "copyMs=${String.format("%.2f", lastCopyMs)} " +
                "cropMs=${String.format("%.2f", lastCropMs)} " +
                "transformMs=${String.format("%.2f", lastTransformMs)} " +
                "mpImageBuildMs=${String.format("%.2f", lastMpImageBuildMs)} " +
                "detectSubmitAgeMs=$lastDetectSubmitAgeMs " +
                "detectAsyncMs=$lastDetectAsyncMs " +
                "resultAgeMs=$lastResultAgeMs " +
                "copyPath=$lastImageCopyPath " +
                "pixelStride=$lastPixelStride rowStride=$lastRowStride " +
                "rotation=$lastRotationDegrees front=$isFrontCamera " +
                "inFlight=${detectionInFlight.get()}",
        )
    }

    private fun elapsedMs(startedAtNs: Long): Double =
        (SystemClock.elapsedRealtimeNanos() - startedAtNs) / 1_000_000.0

    companion object {
        private const val TAG = "MaskonFaceAnalyzer"
        private const val STATS_LOG_INTERVAL_MS = 2_000L
        private const val RGBA_BYTES_PER_PIXEL = 4
        private const val FULL_ROTATION_DEGREES = 360
        const val MODEL_ASSET_PATH = "mediapipe/face_landmarker.task"

        fun isModelAvailable(context: Context): Boolean {
            return try {
                context.assets.open(MODEL_ASSET_PATH).use { true }
            } catch (e: IOException) {
                false
            } catch (t: Throwable) {
                Log.e(TAG, "Unable to inspect FaceLandmarker model asset", t)
                false
            }
        }

        fun extractFaceFrame(result: FaceLandmarkerResult): FaceFrame =
            FaceFrameExtractor.fromFaceLandmarkerResult(result)
    }
}
