package com.maskon.maskon_core

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.PixelFormat
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.Trace
import android.util.Log
import android.util.Size
import android.view.PixelCopy
import android.view.View
import android.view.SurfaceView
import android.widget.FrameLayout
import androidx.camera.core.CameraEffect
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.MirrorMode
import androidx.camera.core.Preview
import androidx.camera.core.UseCaseGroup
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.view.PreviewView
import androidx.camera.video.FallbackStrategy
import androidx.camera.video.FileOutputOptions
import androidx.camera.video.Quality
import androidx.camera.video.QualitySelector
import androidx.camera.video.Recorder
import androidx.camera.video.Recording
import androidx.camera.video.VideoCapture
import androidx.camera.video.VideoRecordEvent
import androidx.core.content.ContextCompat
import androidx.core.util.Consumer
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugin.platform.PlatformView
import java.io.File
import java.io.FileNotFoundException
import java.security.MessageDigest
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.TimeUnit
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
        setBackgroundColor(0xFF000000.toInt())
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
    private val maskLoadingCover = View(context).apply {
        layoutParams = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        )
        setBackgroundColor(0xFF000000.toInt())
        isClickable = true
        visibility = View.VISIBLE
    }
    private var overlayRenderer: MaskFilamentRenderer? = null

    private val lifecycleRegistry = LifecycleRegistry(this)
    override val lifecycle: Lifecycle get() = lifecycleRegistry

    private val channel: MethodChannel
    private val mainHandler = Handler(Looper.getMainLooper())
    private val mainExecutor = ContextCompat.getMainExecutor(context)
    private val bundleExecutor: ExecutorService = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "MaskBundlePrep").apply { isDaemon = true }
    }
    private val analysisExecutor: ExecutorService = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "MaskImageAnalysis").apply { isDaemon = true }
    }
    private val recordingExecutor: ExecutorService = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "MaskRecording").apply { isDaemon = true }
    }
    private val cameraEffectExecutor: ExecutorService = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "MaskCameraEffect").apply { isDaemon = true }
    }
    private val maskLoadGeneration = AtomicInteger(0)
    @Volatile private var disposed: Boolean = false
    @Volatile private var activeCameraXRecording: Recording? = null
    @Volatile private var cameraXRecordingOutputFile: File? = null
    @Volatile private var cameraXStopResult: MethodChannel.Result? = null
    @Volatile private var recordingUseCaseActive: Boolean = false
    private var cameraProvider: ProcessCameraProvider? = null
    private var videoCapture: VideoCapture<Recorder>? = null
    private var cameraEffectProcessor: GpuCameraEffectProcessor? = null
    private var currentFacing: Int
    private var currentMaskId: String
    private var currentMaskReady: Boolean = false
    private var previewContentReady: Boolean = false
    private var privacyCoverRequired: Boolean = true
    private var currentLocalBundleDir: String?
    private val enableFaceAnalysis: Boolean
    private val enableRecording: Boolean

    // Stage 4 ???쒕뱶留덊겕 遺꾩꽍 愿???곹깭
    private var imageAnalysis: ImageAnalysis? = null
    private var faceAnalyzer: FaceAnalyzer? = null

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
        frameLayout.addView(maskLoadingCover, params)
        setPreviewContentVisible(false)

        overlayRenderer = MaskFilamentRenderer(context, filamentSurfaceView) { required ->
            if (Looper.myLooper() == Looper.getMainLooper()) {
                setPrivacyCoverRequired(required)
            } else {
                mainHandler.post {
                    if (!disposed) {
                        setPrivacyCoverRequired(required)
                    }
                }
            }
        }

        val initial = (creationParams?.get("cameraFacing") as? String) ?: "front"
        currentFacing = facingFromString(initial)
        val initialMaskId = creationParams?.get("maskId") as? String
        currentMaskId = if (initialMaskId.isNullOrBlank()) {
            ""
        } else {
            try {
                normalizeMaskId(initialMaskId)
            } catch (e: IllegalArgumentException) {
                Log.e(TAG, "initial maskId rejected: $initialMaskId", e)
                ""
            }
        }
        currentLocalBundleDir = creationParams?.get("localBundleDir") as? String
        enableFaceAnalysis = (creationParams?.get("enableFaceAnalysis") as? Boolean) == true
        enableRecording = (creationParams?.get("enableRecording") as? Boolean) == true
        if (enableRecording) {
            cameraEffectProcessor = GpuCameraEffectProcessor(cameraEffectExecutor) {
                overlayRenderer?.getRecordingStateSnapshot()
            }
        }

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
                        normalizeMaskId(requested)
                        currentMaskReady = false
                        result.error(
                            "LOCAL_BUNDLE_REQUIRED",
                            "localBundleDir required; use setLocalMaskBundle",
                            null,
                        )
                    } catch (e: Exception) {
                        Log.e(TAG, "setMask failed: $requested", e)
                        result.error("SET_MASK_FAILED", e.message, e.stackTraceToString())
                    }
                }
                "setLocalMaskBundle" -> {
                    val requested = call.argument<String>("maskId")
                    val bundleDir = call.argument<String>("bundleDir")
                    if (requested.isNullOrBlank() || bundleDir.isNullOrBlank()) {
                        result.error("INVALID_ARGS", "maskId and bundleDir required", null)
                        return@setMethodCallHandler
                    }
                    try {
                        val normalized = normalizeMaskId(requested)
                        currentLocalBundleDir = bundleDir
                        setMaskInternalAsync(normalized, result, bundleDir)
                    } catch (e: Exception) {
                        Log.e(TAG, "setLocalMaskBundle failed: $requested dir=$bundleDir", e)
                        result.error("SET_LOCAL_MASK_FAILED", e.message, e.stackTraceToString())
                    }
                }
                "getCurrentMask" -> {
                    result.success(currentMaskId)
                }
                "capturePhoto" -> {
                    capturePhoto(result)
                }
                "startRecording" -> {
                    startRecording(result)
                }
                "stopRecording" -> {
                    stopRecording(result)
                }
                else -> result.notImplemented()
            }
        }
        if (currentMaskId.isNotBlank() && !currentLocalBundleDir.isNullOrBlank()) {
            setMaskInternalAsync(currentMaskId, null, currentLocalBundleDir)
        } else {
            currentMaskReady = false
            Log.w(TAG, "init skipped mask load; local mask bundle required")
        }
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
        val renderer = overlayRenderer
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

        activeCameraXRecording?.stop()
        activeCameraXRecording = null
        cameraXStopResult = null
        recordingUseCaseActive = false
        cameraEffectProcessor?.release()
        cameraEffectProcessor = null
        recordingExecutor.shutdown()
        cameraEffectExecutor.shutdown()
        bundleExecutor.shutdownNow()
        analysisExecutor.shutdownNow()

        try {
            renderer?.destroy()
        } catch (t: Throwable) {
            Log.e(TAG, "overlayRenderer.destroy threw", t)
        }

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
        val viewPort = previewView.viewPort ?: run {
            Log.w(TAG, "bindCamera: PreviewView viewPort not ready size=${previewView.width}x${previewView.height}")
            previewView.post {
                if (!disposed) {
                    bindCamera()
                }
            }
            return
        }

        val preview = Preview.Builder().build().also {
            it.setSurfaceProvider(previewView.surfaceProvider)
        }
        val capture = if (enableRecording && recordingUseCaseActive) {
            buildVideoCapture()
        } else {
            null
        }
        videoCapture = capture

        val selector = CameraSelector.Builder()
            .requireLensFacing(currentFacing)
            .build()

        // Stage 4 ??ImageAnalysis usecase 以鍮?
        overlayRenderer?.clearLandmarks()
        
        faceAnalyzer?.close()
        faceAnalyzer = null
        imageAnalysis = null
        val isFront = currentFacing == CameraSelector.LENS_FACING_FRONT
        val analyzer = createFaceAnalyzerIfAvailable(isFront)
        val ia = analyzer?.let { readyAnalyzer ->
            val analysisResolutionSelector = ResolutionSelector.Builder()
                .setResolutionStrategy(
                    ResolutionStrategy(
                        ANALYSIS_TARGET_RESOLUTION,
                        ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER,
                    )
                )
                .build()
            ImageAnalysis.Builder()
                .setResolutionSelector(analysisResolutionSelector)
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                .build()
                .also { it.setAnalyzer(analysisExecutor, readyAnalyzer) }
        }
        faceAnalyzer = analyzer
        imageAnalysis = ia
        val useCaseGroupBuilder = UseCaseGroup.Builder()
            .setViewPort(viewPort)
            .addUseCase(preview)
        if (capture != null) {
            useCaseGroupBuilder.addUseCase(capture)
            cameraEffectProcessor?.let { processor ->
                useCaseGroupBuilder.addEffect(
                    MaskCameraEffect(
                        targets = CameraEffect.VIDEO_CAPTURE,
                        executor = cameraEffectExecutor,
                        processor = processor,
                        errorListener = Consumer { error ->
                            Log.e(TAG, "Camera effect failed", error)
                        },
                    )
                )
            }
        }
        if (ia != null) {
            useCaseGroupBuilder.addUseCase(ia)
        }
        val useCaseGroup = useCaseGroupBuilder.build()

        try {
            provider.unbindAll()
            provider.bindToLifecycle(this, selector, useCaseGroup)
            val previewInfo = preview.resolutionInfo
            val analysisInfo = ia?.resolutionInfo
            Log.i(TAG, "bindCamera OK facing=${stringFromFacing(currentFacing)} " +
                "previewView=${previewView.width}x${previewView.height} viewPort=true " +
                "previewResolution=${previewInfo?.resolution} previewCrop=${previewInfo?.cropRect} " +
                "previewRotation=${previewInfo?.rotationDegrees} " +
                "imageAnalysisResolution=${analysisInfo?.resolution} imageAnalysisCrop=${analysisInfo?.cropRect} " +
                "imageAnalysisRotation=${analysisInfo?.rotationDegrees} scaleType=${previewView.scaleType}")
        } catch (t: Throwable) {
            Log.w(TAG, "bind preview+analysis failed, falling back to preview-only", t)
            try {
                val previewOnlyGroup = UseCaseGroup.Builder()
                    .setViewPort(viewPort)
                    .addUseCase(preview)
                    .build()
                provider.unbindAll()
                provider.bindToLifecycle(this, selector, previewOnlyGroup)
                imageAnalysis = null
                videoCapture = null
                faceAnalyzer?.close()
                faceAnalyzer = null
                Log.w(TAG, "Preview-only bind OK - expression tracking unavailable")
            } catch (t2: Throwable) {
                Log.e(TAG, "all bind attempts failed - no camera available", t2)
            }
        }
    }

    private fun buildVideoCapture(): VideoCapture<Recorder> {
        val qualitySelector = QualitySelector.from(
            Quality.HD,
            FallbackStrategy.lowerQualityOrHigherThan(Quality.SD),
        )
        val recorder = Recorder.Builder()
            .setExecutor(recordingExecutor)
            .setQualitySelector(qualitySelector)
            .build()
        return VideoCapture.Builder(recorder)
            .setMirrorMode(MirrorMode.MIRROR_MODE_ON_FRONT_ONLY)
            .build()
    }

    private fun createFaceAnalyzerIfAvailable(isFront: Boolean): FaceAnalyzer? {
        if (!enableFaceAnalysis) {
            Log.w(TAG, "Face analysis disabled by creationParams; using preview-only")
            return null
        }

        if (!FaceAnalyzer.isModelAvailable(context)) {
            Log.w(TAG, "Face analysis disabled because ${FaceAnalyzer.MODEL_ASSET_PATH} is not bundled")
            return null
        }

        return try {
            val analyzer = FaceAnalyzer(
                context = context,
                isFrontCamera = isFront,
            ) { result, imgWidth, imgHeight, sensorToAnalysisTransform ->
                val overlayWidth = if (filamentSurfaceView.width > 0) {
                    filamentSurfaceView.width
                } else {
                    previewView.width
                }
                val overlayHeight = if (filamentSurfaceView.height > 0) {
                    filamentSurfaceView.height
                } else {
                    previewView.height
                }
                overlayRenderer?.updateLandmarks(
                    result = result,
                    imageWidth = imgWidth,
                    imageHeight = imgHeight,
                    viewportWidth = overlayWidth,
                    viewportHeight = overlayHeight,
                    sensorToAnalysisTransform = sensorToAnalysisTransform,
                )

                if (result.faceLandmarks().isNotEmpty()) {
                    val pts = result.faceLandmarks()[0]
                    if (System.currentTimeMillis() % 1000 < 35) {
                        Log.d(TAG, "Detected ${pts.size} face landmarks. Point 0: (${pts[0].x()}, ${pts[0].y()})")
                    }
                }
            }
            if (analyzer.isReady) analyzer else null
        } catch (t: Throwable) {
            Log.e(TAG, "FaceAnalyzer creation failed; using preview-only", t)
            null
        }
    }

    private fun capturePhoto(result: MethodChannel.Result) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            result.error("CAPTURE_UNSUPPORTED", "Photo capture requires Android O or newer", null)
            return
        }

        val width = frameLayout.width
        val height = frameLayout.height
        if (width <= 0 || height <= 0) {
            result.error("CAPTURE_NOT_READY", "Camera preview is not laid out yet", null)
            return
        }

        copyCompositedBitmap(
            reason = "photo",
            width = width,
            height = height,
            onSuccess = { composedBitmap ->
                try {
                    val path = saveCompositedPhoto(composedBitmap)
                    result.success(path)
                } catch (t: Throwable) {
                    Log.e(TAG, "capturePhoto save failed", t)
                    result.error("CAPTURE_SAVE_FAILED", t.message, t.stackTraceToString())
                } finally {
                    composedBitmap.recycle()
                }
            },
            onError = { code, message, details ->
                result.error(code, message, details)
            },
        )
    }

    private fun saveCompositedPhoto(bitmap: Bitmap): String {
        val file = File(context.cacheDir, "maskon_capture_${System.currentTimeMillis()}.jpg")
        file.outputStream().use { out ->
            if (!bitmap.compress(Bitmap.CompressFormat.JPEG, 92, out)) {
                throw IllegalStateException("Unable to encode captured photo")
            }
        }
        return file.absolutePath
    }

    private fun startRecording(result: MethodChannel.Result) {
        if (!enableRecording) {
            result.error("RECORDING_UNSUPPORTED", "Recording is not enabled for this preview", null)
            return
        }
        if (activeCameraXRecording != null) {
            result.error("RECORDING_IN_PROGRESS", "Recording is already active", null)
            return
        }
        if (!currentMaskReady) {
            result.error("CAPTURE_NOT_READY", "Mask is not loaded yet", null)
            return
        }
        setPreviewContentVisible(false)
        if (!activateRecordingUseCase(result)) {
            setPreviewContentVisible(true)
            return
        }
        if (!startCameraXRecording(result)) {
            deactivateRecordingUseCase()
            setPreviewContentVisible(true)
        }
    }

    private fun stopRecording(result: MethodChannel.Result) {
        if (!enableRecording) {
            result.error("RECORDING_NOT_ACTIVE", "Recording is not active", null)
            return
        }
        stopCameraXRecording(result)
    }

    @SuppressLint("MissingPermission")
    private fun startCameraXRecording(result: MethodChannel.Result): Boolean {
        val capture = videoCapture
        if (capture == null) {
            result.error("CAPTURE_NOT_READY", "Video capture is not ready yet", null)
            return false
        }

        val outputFile = File(context.cacheDir, "maskon_record_${System.currentTimeMillis()}.mp4")
        val outputOptions = FileOutputOptions.Builder(outputFile).build()
        val pendingRecording = try {
            capture.output.prepareRecording(context, outputOptions).withAudioEnabled()
        } catch (t: Throwable) {
            Log.e(TAG, "CameraX recording prepare failed", t)
            setPreviewContentVisible(true)
            result.error("RECORDING_UNSUPPORTED", t.message, t.stackTraceToString())
            return false
        }

        cameraXRecordingOutputFile = outputFile
        cameraXStopResult = null
        activeCameraXRecording = try {
            pendingRecording.start(mainExecutor) { event ->
                handleCameraXRecordEvent(event)
            }
        } catch (t: Throwable) {
            cameraXRecordingOutputFile = null
            Log.e(TAG, "CameraX recording start failed", t)
            setPreviewContentVisible(true)
            result.error("RECORDING_UNSUPPORTED", t.message, t.stackTraceToString())
            return false
        }
        Log.i(TAG, "CameraX recording start path=${outputFile.absolutePath} maskId=$currentMaskId")
        result.success(true)
        return true
    }

    private fun stopCameraXRecording(result: MethodChannel.Result) {
        val recording = activeCameraXRecording
        if (recording == null) {
            result.error("RECORDING_NOT_ACTIVE", "Recording is not active", null)
            return
        }
        if (cameraXStopResult != null) {
            result.error("RECORDING_STOP_PENDING", "Recording stop is already pending", null)
            return
        }
        cameraXStopResult = result
        Log.i(TAG, "CameraX recording stop requested")
        recording.stop()
    }

    private fun handleCameraXRecordEvent(event: VideoRecordEvent) {
        when (event) {
            is VideoRecordEvent.Start -> {
                Log.i(TAG, "CameraX recording event=start")
                if (currentMaskReady) {
                    setPreviewContentVisible(true)
                }
            }
            is VideoRecordEvent.Finalize -> {
                val outputFile = cameraXRecordingOutputFile
                val stopResult = cameraXStopResult
                cameraXRecordingOutputFile = null
                cameraXStopResult = null
                activeCameraXRecording = null
                deactivateRecordingUseCase()
                if (event.hasError()) {
                    if (currentMaskReady) {
                        setPreviewContentVisible(true)
                    }
                    val cause = event.cause
                    Log.e(TAG, "CameraX recording finalized with error=${event.error}", cause)
                    if (outputFile?.exists() == true) {
                        outputFile.delete()
                    }
                    stopResult?.error(
                        "RECORDING_FAILED",
                        cause?.message ?: "Recording failed: ${event.error}",
                        cause?.stackTraceToString(),
                    )
                } else {
                    val path = outputFile?.absolutePath
                    Log.i(TAG, "CameraX recording finalized path=$path")
                    stopResult?.success(path)
                }
            }
        }
    }

    private fun activateRecordingUseCase(result: MethodChannel.Result): Boolean {
        if (recordingUseCaseActive) {
            return true
        }
        recordingUseCaseActive = true
        return try {
            bindCamera()
            true
        } catch (t: Throwable) {
            recordingUseCaseActive = false
            videoCapture = null
            Log.e(TAG, "Recording use case bind failed", t)
            result.error("RECORDING_UNSUPPORTED", t.message, t.stackTraceToString())
            false
        }
    }

    private fun deactivateRecordingUseCase() {
        if (!recordingUseCaseActive) {
            return
        }
        recordingUseCaseActive = false
        videoCapture = null
        if (disposed) {
            return
        }
        try {
            bindCamera()
        } catch (t: Throwable) {
            Log.e(TAG, "Recording use case unbind failed", t)
        }
    }

    private fun copyCompositedBitmap(
        reason: String,
        width: Int,
        height: Int,
        onSuccess: (Bitmap) -> Unit,
        onError: (String, String, String?) -> Unit,
    ) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            mainHandler.post {
                copyCompositedBitmap(reason, width, height, onSuccess, onError)
            }
            return
        }
        val totalStartedNs = System.nanoTime()
        if (!currentMaskReady) {
            Log.w(TAG, "copyCompositedBitmap reason=$reason failed code=CAPTURE_NOT_READY maskReady=false")
            onError("CAPTURE_NOT_READY", "Mask is not loaded yet", null)
            return
        }
        if (shouldUsePrivacyCoverForCapture()) {
            val composedBitmap = traceSection("maskon.copy.$reason.privacyCover") {
                Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).also { bitmap ->
                    Canvas(bitmap).drawColor(PRIVACY_COVER_COLOR)
                }
            }
            Log.i(
                TAG,
                "copyCompositedBitmap reason=$reason used privacy cover size=${width}x${height} " +
                    "totalMs=${elapsedMs(totalStartedNs)} bitmapBytes=${bitmapBytes(width, height)}",
            )
            onSuccess(composedBitmap)
            return
        }

        val previewBitmapStartedNs = System.nanoTime()
        val previewBitmap = traceSection("maskon.copy.$reason.previewBitmap") {
            previewView.bitmap
        }
        val previewBitmapMs = elapsedMs(previewBitmapStartedNs)
        if (previewBitmap == null) {
            Log.w(
                TAG,
                "copyCompositedBitmap reason=$reason failed code=CAPTURE_NOT_READY " +
                    "size=${width}x${height} previewBitmapMs=$previewBitmapMs",
            )
            onError("CAPTURE_NOT_READY", "Camera preview frame is not ready yet", null)
            return
        }

        val composedAllocStartedNs = System.nanoTime()
        val composedBitmap = traceSection("maskon.copy.$reason.allocComposed") {
            Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        }
        val composedAllocMs = elapsedMs(composedAllocStartedNs)
        val canvas = Canvas(composedBitmap)
        var scaleMs = 0L
        val drawPreviewStartedNs = System.nanoTime()
        val fittedPreview = if (
            previewBitmap.width == width &&
            previewBitmap.height == height
        ) {
            previewBitmap
        } else {
            val scaleStartedNs = System.nanoTime()
            traceSection("maskon.copy.$reason.scalePreview") {
                Bitmap.createScaledBitmap(previewBitmap, width, height, true)
            }.also {
                scaleMs = elapsedMs(scaleStartedNs)
            }
        }
        traceSection("maskon.copy.$reason.drawPreview") {
            canvas.drawBitmap(fittedPreview, 0f, 0f, null)
        }
        val drawPreviewMs = elapsedMs(drawPreviewStartedNs)
        if (fittedPreview !== previewBitmap) {
            fittedPreview.recycle()
        }

        val overlayAllocStartedNs = System.nanoTime()
        val overlayBitmap = traceSection("maskon.copy.$reason.allocOverlay") {
            Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        }
        val overlayAllocMs = elapsedMs(overlayAllocStartedNs)
        val pixelCopyStartedNs = System.nanoTime()
        traceSection("maskon.copy.$reason.pixelCopyRequest") {
            PixelCopy.request(
                filamentSurfaceView,
                overlayBitmap,
                { copyResult ->
                    val pixelCopyMs = elapsedMs(pixelCopyStartedNs)
                    traceSection("maskon.copy.$reason.pixelCopyCallback") {
                        if (copyResult != PixelCopy.SUCCESS) {
                            overlayBitmap.recycle()
                            composedBitmap.recycle()
                            previewBitmap.recycle()
                            Log.w(
                                TAG,
                                "copyCompositedBitmap reason=$reason failed code=CAPTURE_OVERLAY_FAILED " +
                                    "pixelCopyResult=$copyResult pixelCopyMs=$pixelCopyMs " +
                                    "totalMs=${elapsedMs(totalStartedNs)}",
                            )
                            onError(
                                "CAPTURE_OVERLAY_FAILED",
                                "Unable to copy mask overlay for capture: $copyResult",
                                null,
                            )
                        } else {
                            val drawOverlayStartedNs = System.nanoTime()
                            canvas.drawBitmap(overlayBitmap, 0f, 0f, null)
                            val drawOverlayMs = elapsedMs(drawOverlayStartedNs)
                            overlayBitmap.recycle()
                            previewBitmap.recycle()
                            Log.d(
                                TAG,
                                "copyCompositedBitmap reason=$reason size=${width}x${height} " +
                                    "previewBitmapMs=$previewBitmapMs composedAllocMs=$composedAllocMs " +
                                    "scaleMs=$scaleMs drawPreviewMs=$drawPreviewMs overlayAllocMs=$overlayAllocMs " +
                                    "pixelCopyMs=$pixelCopyMs drawOverlayMs=$drawOverlayMs " +
                                    "totalMs=${elapsedMs(totalStartedNs)} bitmapBytes=${bitmapBytes(width, height)}",
                            )
                            onSuccess(composedBitmap)
                        }
                    }
                },
                mainHandler,
            )
        }
    }

    private fun setPreviewContentVisible(visible: Boolean) {
        previewContentReady = visible
        updatePrivacyCoverVisibility()
    }

    private fun setPrivacyCoverRequired(required: Boolean) {
        if (privacyCoverRequired == required) return
        privacyCoverRequired = required
        updatePrivacyCoverVisibility()
    }

    private fun shouldUsePrivacyCoverForCapture(): Boolean =
        privacyCoverRequired || overlayRenderer?.isPrivacyCoverRequired() != false

    private fun updatePrivacyCoverVisibility() {
        previewView.alpha = 1f
        filamentSurfaceView.alpha = 1f
        val coverVisible = !previewContentReady || privacyCoverRequired
        maskLoadingCover.visibility = if (coverVisible) View.VISIBLE else View.GONE
        if (coverVisible) {
            maskLoadingCover.bringToFront()
        }
    }

    private inline fun <T> traceSection(name: String, block: () -> T): T {
        Trace.beginSection(name)
        return try {
            block()
        } finally {
            Trace.endSection()
        }
    }

    private fun elapsedMs(startedAtNs: Long): Long =
        TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startedAtNs)

    private fun bitmapBytes(width: Int, height: Int): Long =
        width.toLong() * height.toLong() * 4L

    private class MaskCameraEffect(
        targets: Int,
        executor: ExecutorService,
        processor: GpuCameraEffectProcessor,
        errorListener: Consumer<Throwable>,
    ) : CameraEffect(targets, executor, processor, errorListener)


    private fun facingFromString(s: String): Int = when (s.lowercase()) {
        "back" -> CameraSelector.LENS_FACING_BACK
        else -> CameraSelector.LENS_FACING_FRONT
    }

    private fun stringFromFacing(f: Int): String = when (f) {
        CameraSelector.LENS_FACING_BACK -> "back"
        else -> "front"
    }

    private fun setMaskInternalAsync(
        maskId: String,
        result: MethodChannel.Result?,
        localBundleDir: String? = null,
    ) {
        val generation = maskLoadGeneration.incrementAndGet()
        currentMaskReady = false
        setPreviewContentVisible(false)
        Log.i(TAG, "prepareMaskBundle queued maskId=$maskId generation=$generation")
        try {
            bundleExecutor.execute bundleTask@{
                val bundle = try {
                    ensureMaskBundle(maskId, localBundleDir)
                } catch (e: Exception) {
                    postMaskLoadFailure(maskId, generation, result, "PREPARE_MASK_FAILED", e)
                    return@bundleTask
                }

                mainExecutor.execute mainTask@{
                    if (disposed || generation != maskLoadGeneration.get()) {
                        val message = "Mask load cancelled maskId=$maskId generation=$generation"
                        Log.w(TAG, message)
                        result?.error("MASK_LOAD_CANCELLED", message, null)
                        return@mainTask
                    }

                    val renderer = overlayRenderer
                    if (renderer == null) {
                        val message = "Renderer unavailable maskId=$maskId"
                        Log.e(TAG, message)
                        result?.error("RENDERER_UNAVAILABLE", message, null)
                        return@mainTask
                    }

                    val loadResult = renderer.loadMaskBundle(
                        maskId = maskId,
                        profile = bundle.profile,
                        morphQuality = bundle.morphQuality,
                        indicesPath = File(bundle.dir, "mask.indices.bin").absolutePath,
                        uvsPath = File(bundle.dir, "mask.uvs.bin").absolutePath,
                        parentMapPath = File(bundle.dir, "mask.parent_map.bin").absolutePath,
                        rigPath = File(bundle.dir, "mask.rig.json").absolutePath,
                    )
                    if (loadResult.isSuccess) {
                        currentMaskId = maskId
                        currentMaskReady = true
                        cameraEffectProcessor?.setMaskBundle(bundle.dir)
                        setPreviewContentVisible(true)
                        result?.success(currentMaskId)
                    } else {
                        currentMaskReady = false
                        Log.e(TAG, "setMask load rejected maskId=$maskId state=${loadResult.state} " +
                            "path=${loadResult.path} size=${loadResult.sizeBytes} limit=${loadResult.limitBytes}")
                        result?.error(loadResult.state.name, loadResult.message, null)
                    }
                }
            }
        } catch (e: RejectedExecutionException) {
            Log.e(TAG, "Mask bundle executor rejected maskId=$maskId", e)
            result?.error("MASK_LOAD_REJECTED", e.message, e.stackTraceToString())
        }
    }

    private fun postMaskLoadFailure(
        maskId: String,
        generation: Int,
        result: MethodChannel.Result?,
        code: String,
        error: Exception,
    ) {
        mainExecutor.execute mainTask@{
            if (disposed || generation != maskLoadGeneration.get()) {
                result?.error("MASK_LOAD_CANCELLED", "Mask load cancelled maskId=$maskId", null)
                return@mainTask
            }
            Log.e(TAG, "$code maskId=$maskId", error)
            result?.error(code, error.message, error.stackTraceToString())
        }
    }

    private data class PreparedMaskBundle(
        val dir: File,
        val profile: String,
        val morphQuality: String,
    )

    private fun ensureMaskBundle(maskId: String, localBundleDir: String?): PreparedMaskBundle {
        require(!localBundleDir.isNullOrBlank()) { "localBundleDir required for maskId=$maskId" }
        val bundleDir = File(localBundleDir)
        val manifest = readFileBundleManifest(bundleDir, maskId)
        validateLocalBundleFiles(bundleDir, manifest)
        return PreparedMaskBundle(bundleDir, manifest.profile, manifest.morphQuality)
    }

    private data class BundleManifest(
        val maskId: String,
        val profile: String,
        val morphQuality: String,
        val files: List<BundleFileSpec>,
    )

    private data class BundleFileSpec(
        val name: String,
        val bytes: Long,
        val sha256: String,
    )

    private fun readFileBundleManifest(bundleDir: File, maskId: String): BundleManifest {
        val manifestFile = File(bundleDir, "mask.bundle.json")
        if (!manifestFile.isFile) {
            throw FileNotFoundException("missing local mask manifest: ${manifestFile.absolutePath}")
        }
        return parseBundleManifest(manifestFile.readText(Charsets.UTF_8), maskId).also {
            Log.i(TAG, "Loaded local bundle manifest maskId=${it.maskId} profile=${it.profile} " +
                "morphQuality=${it.morphQuality} files=${it.files.size} dir=${bundleDir.absolutePath}")
        }
    }

    private fun parseBundleManifest(jsonText: String, maskId: String): BundleManifest {
        val root = JSONObject(jsonText)
        val filesObject = root.getJSONObject("files")
        val files = mutableListOf<BundleFileSpec>()
        val manifestMaskId = root.optString("maskId", maskId)
        require(manifestMaskId == maskId) {
            "local maskId mismatch requested=$maskId manifest=$manifestMaskId"
        }
        val names = filesObject.keys()
        while (names.hasNext()) {
            val name = names.next()
            val fileObject = filesObject.getJSONObject(name)
            files += BundleFileSpec(
                name = name,
                bytes = fileObject.getLong("bytes"),
                sha256 = fileObject.getString("sha256"),
            )
        }
        return BundleManifest(
            maskId = manifestMaskId,
            profile = root.optString("profile", "unknown"),
            morphQuality = root.optString("morphQuality", "unknown"),
            files = files,
        )
    }

    private fun validateLocalBundleFiles(bundleDir: File, manifest: BundleManifest) {
        for (spec in manifest.files) {
            val target = File(bundleDir, spec.name)
            if (!target.isFile) {
                throw FileNotFoundException("missing local bundle file: ${target.absolutePath}")
            }
            if (target.length() != spec.bytes || sha256File(target) != spec.sha256) {
                throw IllegalStateException("local bundle hash mismatch file=${target.absolutePath}")
            }
        }
    }

    private fun sha256File(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(1024 * 1024)
            while (true) {
                val read = input.read(buffer)
                if (read <= 0) break
                digest.update(buffer, 0, read)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun normalizeMaskId(maskId: String): String {
        val normalized = maskId.lowercase()
        require(normalized.startsWith(LOCAL_MASK_PREFIX)) {
            "Unsupported maskId: $maskId"
        }
        return normalized
    }

    companion object {
        private const val TAG = "MaskonCameraPV"
        const val CHANNEL_BASE = "com.maskon.maskon/mask_tryon"
        const val VIEW_TYPE_ID = "maskon.mask_tryon.preview"
        private const val LOCAL_MASK_PREFIX = "local_"
        private const val PRIVACY_COVER_COLOR = 0xFF000000.toInt()
        private val ANALYSIS_TARGET_RESOLUTION = Size(480, 360)
    }
}
