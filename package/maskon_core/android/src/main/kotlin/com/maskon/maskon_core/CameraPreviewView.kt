package com.maskon.maskon_core

import android.content.Context
import android.graphics.PixelFormat
import android.util.Log
import android.view.View
import android.view.SurfaceView
import android.widget.FrameLayout
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugin.platform.PlatformView
import android.system.Os
import java.io.File
import java.io.FileNotFoundException
import java.security.MessageDigest
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicInteger
import org.json.JSONObject

/**
 * Track A ?ㅼ떆媛?移대찓???꾨━酉?PlatformView.
 *
 * 梨낆엫:
 *   - CameraX Preview usecase 濡????꾨㈃ 移대찓???곸긽??Flutter ?붾㈃???꾩?
 *   - ???꾨㈃ ?꾪솚 (switchCamera)
 *
 * 鍮꾩콉??(?꾩냽 Stage):
 *   - ?쇨뎬 ?쒕뱶留덊겕 (Stage 4 ?먯꽌 ImageAnalysis usecase 異붽?)
 *   - GL 留덉뒪???ㅻ쾭?덉씠 (Stage 5/6)
 *
 * [LifecycleOwner ?먯껜 援ы쁽 ?댁쑀]
 *   PlatformView ??Activity/Fragment ??lifecycle 洹몃옒?꾩뿉 ?먮룞 ?몄엯?섏?
 *   ?딆쑝誘濡? CameraX `bindToLifecycle` ???섍만 owner 瑜?吏곸젒 留뚮뱾??view
 *   ?앹꽦/?뚭눼 ??대컢??留욎떠 ?곹깭瑜?紐곗븘 以??
 *
 * [MethodChannel 紐낅챸 洹쒖튃]
 *   "com.maskon.maskon/camera/<viewId>" ??PlatformView ?몄뒪?댁뒪蹂?怨좎쑀 梨꾨꼸.
 *   Flutter ??`AndroidView.onPlatformViewCreated(id)` 肄쒕갚?먯꽌 媛숈? ?대쫫?쇰줈
 *   ?앹꽦??1:1 留ㅽ븨.
 */
class CameraPreviewView(
    private val context: Context,
    messenger: BinaryMessenger,
    viewId: Int,
    creationParams: Map<String, Any?>?,
) : PlatformView, LifecycleOwner {

    private val frameLayout = FrameLayout(context).apply {
        layoutParams = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        )
        clipChildren = false
        clipToPadding = false
    }

    private val previewView: PreviewView = PreviewView(context).apply {
        layoutParams = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        )
        scaleType = PreviewView.ScaleType.FILL_CENTER
        implementationMode = PreviewView.ImplementationMode.COMPATIBLE
    }

    private val filamentSurfaceView = SurfaceView(context).apply {
        layoutParams = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        )
        setZOrderMediaOverlay(true) // ?뚮윭??UI??媛由ъ? ?딄퀬, 移대찓??PreviewView蹂대떎???꾩뿉 洹몃젮吏?꾨줉 ?ㅼ젙
        holder.setFormat(PixelFormat.TRANSLUCENT)
    }
    private var overlayRenderer: HeadSwapRenderer? = null

    private val lifecycleRegistry = LifecycleRegistry(this)
    override val lifecycle: Lifecycle get() = lifecycleRegistry

    private val channel: MethodChannel
    private val mainExecutor = ContextCompat.getMainExecutor(context)
    private val bundleExecutor: ExecutorService = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "MaskBundlePrep").apply { isDaemon = true }
    }
    // Head segmentation runs ~300ms/frame on CPU. Keeping it on the main executor blocks
    // the face landmarker too, so face age is always > 200ms and source falls back to
    // SILHOUETTE permanently. Dedicated bg thread fixes both throughput and freshness.
    private val headSegmenterExecutor: ExecutorService = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "MaskonHeadSeg").apply { isDaemon = true }
    }
    private val maskLoadGeneration = AtomicInteger(0)
    @Volatile private var disposed: Boolean = false
    private var cameraProvider: ProcessCameraProvider? = null
    private var currentFacing: Int
    private var currentMaskId: String

    // Stage 4 ???쒕뱶留덊겕 遺꾩꽍 愿???곹깭
    private var imageAnalysis: ImageAnalysis? = null
    private var faceAnalyzer: FaceAnalyzer? = null

    // Head-swap 익명성 fallback — head segmentation + hybrid pose tracker.
    // FaceAnalyzer 와 별개의 ImageAnalysis use case 로 binding.
    private var headAnalysis: ImageAnalysis? = null
    private var headSegmenter: HeadSegmenter? = null
    private val poseTracker: HeadPoseTracker = HeadPoseTracker()

    init {
        lifecycleRegistry.currentState = Lifecycle.State.CREATED

        val params = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        )
        frameLayout.addView(previewView, params)
        // Stage 9 寃? ?붾㈃ ?댁뒋 1李??섏젙:
        //   - MaskFilamentRenderer 媛 UiHelper(isOpaque=false) 濡?swapchain ??留뚮뱾?꾨줉 蹂寃?        //   - 洹몃옒??view tree ??attach ?덉쓣 ??移대찓??PreviewView ?꾩뿉 alpha ?⑹꽦??        //   - attach ?먯껜媛 ???섏뼱 ?덈뜕 ?댁쟾 ?곹깭?먯꽌??surfaceCreated 肄쒕갚?????섏꽌
        //     Filament Renderer 媛 swapchain ??留뚮뱾吏 紐삵빐 留덉뒪?ш? ?곸썝????蹂댁???        frameLayout.addView(filamentSurfaceView, params)
        frameLayout.addView(filamentSurfaceView, params)

        overlayRenderer = HeadSwapRenderer(context, filamentSurfaceView, poseTracker)

        val initial = (creationParams?.get("cameraFacing") as? String) ?: "front"
        currentFacing = facingFromString(initial)
        currentMaskId = normalizeMaskId((creationParams?.get("maskId") as? String) ?: DEFAULT_MASK_ID)

        channel = MethodChannel(messenger, "$CHANNEL_BASE/$viewId")
        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "switchCamera" -> {
                    currentFacing =
                        if (currentFacing == CameraSelector.LENS_FACING_FRONT)
                            CameraSelector.LENS_FACING_BACK
                        else
                            CameraSelector.LENS_FACING_FRONT
                    val label = stringFromFacing(currentFacing)
                    Log.i(TAG, "switchCamera -> $label")
                    try {
                        bindCamera()
                        result.success(label)
                    } catch (t: Throwable) {
                        Log.e(TAG, "switchCamera bind failed", t)
                        result.error("SWITCH_FAILED", t.message, t.stackTraceToString())
                    }
                }
                "getCurrentFacing" -> {
                    result.success(stringFromFacing(currentFacing))
                }
                "setMask" -> {
                    val requested = call.argument<String>("maskId")
                    if (requested.isNullOrBlank()) {
                        result.error("INVALID_ARGS", "maskId required", null)
                        return@setMethodCallHandler
                    }
                    try {
                        val normalized = normalizeMaskId(requested)
                        val ok = overlayRenderer?.loadGlbFromAsset("sample_masks/$normalized.glb") ?: false
                        if (ok) {
                            currentMaskId = normalized
                            result.success(currentMaskId)
                        } else {
                            result.error("SET_MASK_FAILED", "loadGlbFromAsset returned false", null)
                        }
                    } catch (e: Exception) {
                        Log.e(TAG, "setMask failed: $requested", e)
                        result.error("SET_MASK_FAILED", e.message, e.stackTraceToString())
                    }
                }
                "getCurrentMask" -> {
                    result.success(currentMaskId)
                }
                else -> result.notImplemented()
            }
        }
        overlayRenderer?.loadGlbFromAsset("sample_masks/$currentMaskId.glb")
        Log.i(TAG, "init viewId=$viewId initialFacing=$initial maskId=$currentMaskId")

        // ?꾨━酉?酉곌? Flutter 履?attach ?섎뒗 ?쒖젏??STARTED 濡??щ젮??        // Preview usecase 媛 利됱떆 諛붿씤?⑸릺?꾨줉 ?쒕떎. ?ㅼ젣 RESUMED ??        // ProcessCameraProvider 媛 以鍮꾨릺??肄쒕갚 ?덉뿉???명똿.
        lifecycleRegistry.currentState = Lifecycle.State.STARTED
        frameLayout.post {
            frameLayout.requestLayout()
            previewView.requestLayout()
            filamentSurfaceView.requestLayout()
            startCamera()
        }
    }

    override fun getView(): View = frameLayout

    override fun dispose() {
        Log.i(TAG, "dispose")
        disposed = true
        maskLoadGeneration.incrementAndGet()
        bundleExecutor.shutdownNow()
        headSegmenterExecutor.shutdownNow()
        try {
            overlayRenderer?.destroy()
        } catch (t: Throwable) {
            Log.e(TAG, "overlayRenderer.destroy threw", t)
        }
        overlayRenderer = null

        try {
            cameraProvider?.unbindAll()
        } catch (t: Throwable) {
            Log.w(TAG, "unbindAll threw on dispose", t)
        }

        try {
            faceAnalyzer?.close()
        } catch (t: Throwable) {
            Log.e(TAG, "faceAnalyzer.close threw", t)
        }
        faceAnalyzer = null

        try {
            headSegmenter?.close()
        } catch (t: Throwable) {
            Log.e(TAG, "headSegmenter.close threw", t)
        }
        headSegmenter = null
        poseTracker.reset()

        try {
            lifecycleRegistry.currentState = Lifecycle.State.DESTROYED
        } catch (t: Throwable) {
            Log.w(TAG, "lifecycle state change threw", t)
        }
        channel.setMethodCallHandler(null)
    }

    // ---------------------------------------------------------------

    private fun startCamera() {
        val providerFuture = ProcessCameraProvider.getInstance(context)
        providerFuture.addListener({
            try {
                cameraProvider = providerFuture.get()
                lifecycleRegistry.currentState = Lifecycle.State.RESUMED
                bindCamera()
            } catch (t: Throwable) {
                Log.e(TAG, "ProcessCameraProvider init failed", t)
            }
        }, ContextCompat.getMainExecutor(context))
    }

    private fun bindCamera() {
        val provider = cameraProvider ?: run {
            Log.w(TAG, "bindCamera: provider not yet ready ??will retry on init")
            return
        }

        val preview = Preview.Builder().build().also {
            it.setSurfaceProvider(previewView.surfaceProvider)
        }

        val selector = CameraSelector.Builder()
            .requireLensFacing(currentFacing)
            .build()

        // Stage 4 ??ImageAnalysis usecase 以鍮?
        faceAnalyzer?.close()
        headSegmenter?.close()
        poseTracker.reset()
        val isFront = currentFacing == CameraSelector.LENS_FACING_FRONT
        faceAnalyzer = FaceAnalyzer(
            context = context,
            isFrontCamera = isFront,
            onLandmarksDetected = { result, imgWidth, imgHeight ->
                // hybrid pose tracker: feed transformation matrix + presence
                val matrix = result.facialTransformationMatrixes()
                    .orElse(null)
                    ?.firstOrNull()
                val facePresent = result.faceLandmarks().isNotEmpty() && matrix != null
                poseTracker.updateFromFace(
                    mediaPipeColumnMajor = matrix,
                    facePresent = facePresent,
                    timestampMs = result.timestampMs(),
                )

                if (result.faceLandmarks().isNotEmpty()) {
                    val pts = result.faceLandmarks()[0]
                    if (System.currentTimeMillis() % 1000 < 35) {
                        Log.d(TAG, "Detected ${pts.size} face landmarks. Point 0: (${pts[0].x()}, ${pts[0].y()})")
                    }
                }
            },
        )

        headSegmenter = HeadSegmenter(
            context = context,
            isFrontCamera = isFront,
            onHeadMaskExtracted = { headMaskFrame ->
                poseTracker.updateFromHeadMask(headMaskFrame, headMaskFrame.timestamp)
                if (System.currentTimeMillis() % 1000 < 35) {
                    val fused = poseTracker.currentPose()
                    val now = android.os.SystemClock.uptimeMillis()
                    val faceAge = now - poseTracker.debugLastFaceTimestampMs
                    Log.d(
                        TAG,
                        "head mask present=${headMaskFrame.isPresent} pixels=${headMaskFrame.pixelCount} " +
                            "bbox=${headMaskFrame.bboxNormalized} fusedSource=${fused?.source} " +
                            "faceUpdates=${poseTracker.debugFaceUpdateCount} faceAgeMs=$faceAge"
                    )
                }
            },
        )

        val faceIa = ImageAnalysis.Builder()
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
            .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
            .build()
        faceIa.setAnalyzer(ContextCompat.getMainExecutor(context), faceAnalyzer!!)
        imageAnalysis = faceIa

        val headIa = ImageAnalysis.Builder()
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
            .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
            .build()
        headIa.setAnalyzer(headSegmenterExecutor, headSegmenter!!)
        headAnalysis = headIa

        try {
            provider.unbindAll()
            provider.bindToLifecycle(this, selector, preview, faceIa, headIa)
            Log.i(TAG, "bindCamera OK facing=${stringFromFacing(currentFacing)} (preview+face+headSeg)")
        } catch (t: Throwable) {
            Log.w(TAG, "bind preview+face+headSeg failed, falling back to preview+face", t)
            try {
                provider.bindToLifecycle(this, selector, preview, faceIa)
                headSegmenter?.close()
                headSegmenter = null
                headAnalysis = null
                Log.w(TAG, "preview+face bind OK - silhouette fallback unavailable")
            } catch (t2: Throwable) {
                Log.w(TAG, "preview+face bind failed, falling back to preview-only", t2)
                try {
                    provider.bindToLifecycle(this, selector, preview)
                    imageAnalysis = null
                    headAnalysis = null
                    Log.w(TAG, "Preview-only bind OK - expression tracking unavailable")
                } catch (t3: Throwable) {
                    Log.e(TAG, "all bind attempts failed - no camera available", t3)
                }
            }
        }
    }


    private fun facingFromString(s: String): Int = when (s.lowercase()) {
        "back" -> CameraSelector.LENS_FACING_BACK
        else -> CameraSelector.LENS_FACING_FRONT
    }

    private fun stringFromFacing(f: Int): String = when (f) {
        CameraSelector.LENS_FACING_BACK -> "back"
        else -> "front"
    }

    private fun normalizeMaskId(maskId: String): String {
        val normalized = maskId.lowercase()
        require(normalized in SUPPORTED_MASK_IDS) { "Unsupported maskId: $maskId" }
        return normalized
    }

    companion object {
        private const val TAG = "MaskonCameraPV"
        const val CHANNEL_BASE = "com.maskon.maskon/mask_tryon"
        const val VIEW_TYPE_ID = "maskon.mask_tryon.preview"
        private const val DEFAULT_MASK_ID = "pink_hair"
        private val SUPPORTED_MASK_IDS = setOf("pink_hair", "red_hair")
    }
}
