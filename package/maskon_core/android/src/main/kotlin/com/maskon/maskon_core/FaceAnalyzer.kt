package com.maskon.maskon_core

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.PixelFormat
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
    private val onFaceFrameExtracted: ((FaceFrame) -> Unit)? = null,
    private val onLandmarksDetected: (FaceLandmarkerResult, Int, Int) -> Unit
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
    private var lastDetectSubmitAgeMs: Long = 0L
    private var lastResultAgeMs: Long = 0L
    private var reusableSourceBitmap: Bitmap? = null
    private var reusableTransformedBitmap: Bitmap? = null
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
                .setOutputFacialTransformationMatrixes(true)
                .setRunningMode(RunningMode.LIVE_STREAM)
                .setResultListener { result, image ->
                    lastResultAgeMs = SystemClock.uptimeMillis() - result.timestampMs()
                    try {
                        onFaceFrameExtracted?.invoke(extractFaceFrame(result))
                        onLandmarksDetected(result, image.width, image.height)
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
            val bitmap = imageProxy.copyToReusableBitmap() ?: imageProxy.toBitmap()
            val rotationDegrees = imageProxy.imageInfo.rotationDegrees

            val transformedBitmap = transformBitmapIfNeeded(bitmap, rotationDegrees)
            if (transformedBitmap !== bitmap) {
                recycleIfNotReusable(bitmap)
            }

            val mpImage = BitmapImageBuilder(transformedBitmap).build()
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

    private fun transformBitmapIfNeeded(bitmap: Bitmap, rotationDegrees: Int): Bitmap {
        val normalizedRotation = ((rotationDegrees % FULL_ROTATION_DEGREES) + FULL_ROTATION_DEGREES) %
            FULL_ROTATION_DEGREES
        if (normalizedRotation == 0 && !isFrontCamera) return bitmap

        transformMatrix.reset()
        if (normalizedRotation != 0) {
            transformMatrix.postRotate(normalizedRotation.toFloat())
        }
        if (isFrontCamera) {
            transformMatrix.postScale(-1f, 1f)
        }

        transformBounds.set(0f, 0f, bitmap.width.toFloat(), bitmap.height.toFloat())
        transformMatrix.mapRect(transformBounds)
        val targetWidth = transformBounds.width().roundToInt().coerceAtLeast(1)
        val targetHeight = transformBounds.height().roundToInt().coerceAtLeast(1)
        val target = obtainTransformedBitmap(targetWidth, targetHeight)
        transformMatrix.postTranslate(-transformBounds.left, -transformBounds.top)

        transformCanvas.setBitmap(target)
        transformCanvas.drawBitmap(bitmap, transformMatrix, transformPaint)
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
        if (bitmap !== reusableSourceBitmap && bitmap !== reusableTransformedBitmap) {
            bitmap.recycle()
        }
    }

    private fun recycleReusableBitmaps() {
        reusableSourceBitmap?.recycle()
        reusableSourceBitmap = null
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
                "detectSubmitAgeMs=$lastDetectSubmitAgeMs " +
                "resultAgeMs=$lastResultAgeMs " +
                "inFlight=${detectionInFlight.get()}",
        )
    }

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
