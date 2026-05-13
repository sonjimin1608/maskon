package com.maskon.maskon_core

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.PixelFormat
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMuxer
import android.media.MediaRecorder
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.util.Size
import android.view.PixelCopy
import android.view.Surface
import android.view.View
import android.view.SurfaceView
import android.widget.FrameLayout
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.core.UseCaseGroup
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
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
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.util.concurrent.CountDownLatch
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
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
    private val maskLoadGeneration = AtomicInteger(0)
    @Volatile private var disposed: Boolean = false
    @Volatile private var recordingSession: RecordingSession? = null
    private var cameraProvider: ProcessCameraProvider? = null
    private var currentFacing: Int
    private var currentMaskId: String
    private var currentMaskReady: Boolean = false
    private var currentLocalBundleDir: String?
    private val enableFaceAnalysis: Boolean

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

        overlayRenderer = MaskFilamentRenderer(context, filamentSurfaceView)

        val initial = (creationParams?.get("cameraFacing") as? String) ?: "front"
        currentFacing = facingFromString(initial)
        currentMaskId = normalizeMaskId((creationParams?.get("maskId") as? String) ?: DEFAULT_MASK_ID)
        currentLocalBundleDir = creationParams?.get("localBundleDir") as? String
        enableFaceAnalysis = (creationParams?.get("enableFaceAnalysis") as? Boolean) == true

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
                        currentLocalBundleDir = null
                        setMaskInternalAsync(normalized, result)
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
        setMaskInternalAsync(currentMaskId, null, currentLocalBundleDir)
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

        recordingSession?.stopRequested = true
        recordingExecutor.shutdown()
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
                faceAnalyzer?.close()
                faceAnalyzer = null
                Log.w(TAG, "Preview-only bind OK - expression tracking unavailable")
            } catch (t2: Throwable) {
                Log.e(TAG, "all bind attempts failed - no camera available", t2)
            }
        }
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
            ) { result, imgWidth, imgHeight ->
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
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            result.error("RECORDING_UNSUPPORTED", "Recording requires Android O or newer", null)
            return
        }
        if (recordingSession != null) {
            result.error("RECORDING_IN_PROGRESS", "Recording is already active", null)
            return
        }

        val width = frameLayout.width
        val height = frameLayout.height
        if (width <= 0 || height <= 0) {
            result.error("CAPTURE_NOT_READY", "Camera preview is not laid out yet", null)
            return
        }
        if (!currentMaskReady) {
            result.error("CAPTURE_NOT_READY", "Mask is not loaded yet", null)
            return
        }

        val previewBitmap = previewView.bitmap
        if (previewBitmap == null) {
            result.error("CAPTURE_NOT_READY", "Camera preview frame is not ready yet", null)
            return
        }
        previewBitmap.recycle()

        val videoWidth = width - (width % 2)
        val videoHeight = height - (height % 2)
        if (videoWidth <= 0 || videoHeight <= 0) {
            result.error("CAPTURE_NOT_READY", "Camera preview size is too small for recording", null)
            return
        }

        val session = try {
            createRecordingSession(videoWidth, videoHeight)
        } catch (t: Throwable) {
            Log.e(TAG, "startRecording encoder setup failed", t)
            result.error("RECORDING_UNSUPPORTED", t.message, t.stackTraceToString())
            return
        }

        recordingSession = session
        try {
            recordingExecutor.execute {
                runRecordingLoop(session)
            }
            result.success(true)
        } catch (t: Throwable) {
            recordingSession = null
            releaseRecordingSession(session)
            Log.e(TAG, "startRecording executor failed", t)
            result.error("RECORDING_UNSUPPORTED", t.message, t.stackTraceToString())
        }
    }

    private fun stopRecording(result: MethodChannel.Result) {
        val session = recordingSession
        if (session == null || session.stopRequested) {
            result.error("RECORDING_NOT_ACTIVE", "Recording is not active", null)
            return
        }
        session.stopResult = result
        session.stopRequested = true
    }

    private fun copyCompositedBitmap(
        width: Int,
        height: Int,
        onSuccess: (Bitmap) -> Unit,
        onError: (String, String, String?) -> Unit,
    ) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            mainHandler.post {
                copyCompositedBitmap(width, height, onSuccess, onError)
            }
            return
        }
        if (!currentMaskReady) {
            onError("CAPTURE_NOT_READY", "Mask is not loaded yet", null)
            return
        }

        val previewBitmap = previewView.bitmap
        if (previewBitmap == null) {
            onError("CAPTURE_NOT_READY", "Camera preview frame is not ready yet", null)
            return
        }

        val composedBitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(composedBitmap)
        val fittedPreview = if (
            previewBitmap.width == width &&
            previewBitmap.height == height
        ) {
            previewBitmap
        } else {
            Bitmap.createScaledBitmap(previewBitmap, width, height, true)
        }
        canvas.drawBitmap(fittedPreview, 0f, 0f, null)
        if (fittedPreview !== previewBitmap) {
            fittedPreview.recycle()
        }

        val overlayBitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        PixelCopy.request(
            filamentSurfaceView,
            overlayBitmap,
            { copyResult ->
                if (copyResult != PixelCopy.SUCCESS) {
                    overlayBitmap.recycle()
                    composedBitmap.recycle()
                    previewBitmap.recycle()
                    onError(
                        "CAPTURE_OVERLAY_FAILED",
                        "Unable to copy mask overlay for capture: $copyResult",
                        null,
                    )
                    return@request
                }

                canvas.drawBitmap(overlayBitmap, 0f, 0f, null)
                overlayBitmap.recycle()
                previewBitmap.recycle()
                onSuccess(composedBitmap)
            },
            mainHandler,
        )
    }

    private fun createRecordingSession(width: Int, height: Int): RecordingSession {
        val timestamp = System.currentTimeMillis()
        val outputFile = File(context.cacheDir, "maskon_record_${timestamp}.mp4")
        val silentVideoFile = File(context.cacheDir, "maskon_record_video_${timestamp}.mp4")
        val audioFile = File(context.cacheDir, "maskon_record_audio_${timestamp}.m4a")
        val encoder = MediaCodec.createEncoderByType(RECORDING_MIME_TYPE)
        var inputSurface: Surface? = null
        var muxer: MediaMuxer? = null
        var audioRecorder: MediaRecorder? = null
        try {
            val format = MediaFormat.createVideoFormat(RECORDING_MIME_TYPE, width, height).apply {
                setInteger(
                    MediaFormat.KEY_COLOR_FORMAT,
                    MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface,
                )
                setInteger(MediaFormat.KEY_BIT_RATE, (width * height * 4).coerceIn(2_000_000, 12_000_000))
                setInteger(MediaFormat.KEY_FRAME_RATE, RECORDING_FRAME_RATE)
                setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1)
            }
            encoder.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            val createdInputSurface = encoder.createInputSurface()
            inputSurface = createdInputSurface
            val createdMuxer = MediaMuxer(silentVideoFile.absolutePath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            muxer = createdMuxer
            audioRecorder = startAudioRecorder(audioFile)
            encoder.start()
            return RecordingSession(
                encoder = encoder,
                inputSurface = createdInputSurface,
                muxer = createdMuxer,
                outputFile = outputFile,
                silentVideoFile = silentVideoFile,
                audioFile = audioFile,
                audioRecorder = audioRecorder,
                width = width,
                height = height,
            )
        } catch (t: Throwable) {
            stopAudioRecorder(audioRecorder)
            inputSurface?.release()
            try {
                encoder.release()
            } catch (_: Throwable) {
            }
            try {
                muxer?.release()
            } catch (_: Throwable) {
            }
            if (outputFile.exists()) {
                outputFile.delete()
            }
            if (silentVideoFile.exists()) {
                silentVideoFile.delete()
            }
            if (audioFile.exists()) {
                audioFile.delete()
            }
            throw t
        }
    }

    private fun startAudioRecorder(audioFile: File): MediaRecorder {
        val recorder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            MediaRecorder(context)
        } else {
            @Suppress("DEPRECATION")
            MediaRecorder()
        }
        recorder.setAudioSource(MediaRecorder.AudioSource.MIC)
        recorder.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
        recorder.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
        recorder.setAudioEncodingBitRate(RECORDING_AUDIO_BIT_RATE)
        recorder.setAudioSamplingRate(RECORDING_AUDIO_SAMPLE_RATE)
        recorder.setOutputFile(audioFile.absolutePath)
        recorder.prepare()
        recorder.start()
        return recorder
    }

    private fun runRecordingLoop(session: RecordingSession) {
        var failure: Throwable? = null
        try {
            val frameIntervalMs = 1000L / RECORDING_FRAME_RATE
            while (!session.stopRequested && !disposed) {
                val startedAt = System.currentTimeMillis()
                val frame = requestRecordingFrame(session)
                if (frame != null) {
                    try {
                        drawRecordingFrame(session, frame)
                        drainEncoder(session, endOfStream = false)
                    } finally {
                        frame.recycle()
                    }
                }
                val sleepMs = frameIntervalMs - (System.currentTimeMillis() - startedAt)
                if (sleepMs > 0L) {
                    Thread.sleep(sleepMs)
                }
            }
            drainEncoder(session, endOfStream = true)
            if (!session.wroteSample) {
                throw IllegalStateException("No video samples were recorded")
            }
        } catch (t: Throwable) {
            failure = t
            Log.e(TAG, "recording loop failed", t)
        } finally {
            val releaseFailure = releaseRecordingSession(session)
            if (failure == null) {
                failure = releaseFailure
            }
            mainHandler.post {
                if (recordingSession === session) {
                    recordingSession = null
                }
                val stopResult = session.stopResult
                if (stopResult != null) {
                    val finalFailure = failure
                    if (finalFailure == null) {
                        stopResult.success(session.outputFile.absolutePath)
                    } else {
                        stopResult.error("RECORDING_FAILED", finalFailure.message, finalFailure.stackTraceToString())
                    }
                }
            }
        }
    }

    private fun requestRecordingFrame(session: RecordingSession): Bitmap? {
        val latch = CountDownLatch(1)
        val timedOut = AtomicBoolean(false)
        var frame: Bitmap? = null
        mainHandler.post {
            if (disposed || session.stopRequested) {
                latch.countDown()
                return@post
            }
            copyCompositedBitmap(
                width = session.width,
                height = session.height,
                onSuccess = { bitmap ->
                    if (timedOut.get() || disposed || session.stopRequested) {
                        bitmap.recycle()
                    } else {
                        frame = bitmap
                    }
                    latch.countDown()
                },
                onError = { code, message, _ ->
                    Log.w(TAG, "recording frame skipped code=$code message=$message")
                    latch.countDown()
                },
            )
        }
        if (!latch.await(RECORDING_FRAME_TIMEOUT_MS, TimeUnit.MILLISECONDS)) {
            timedOut.set(true)
            Log.w(TAG, "recording frame copy timed out")
            return null
        }
        return frame
    }

    private fun drawRecordingFrame(session: RecordingSession, frame: Bitmap) {
        val canvas = session.inputSurface.lockCanvas(null)
        try {
            canvas.drawColor(Color.BLACK)
            canvas.drawBitmap(frame, 0f, 0f, null)
        } finally {
            session.inputSurface.unlockCanvasAndPost(canvas)
        }
    }

    private fun drainEncoder(session: RecordingSession, endOfStream: Boolean) {
        if (endOfStream && !session.signaledEndOfStream) {
            session.encoder.signalEndOfInputStream()
            session.signaledEndOfStream = true
        }

        var tryAgainCount = 0
        drainLoop@ while (true) {
            val outputIndex = session.encoder.dequeueOutputBuffer(
                session.bufferInfo,
                if (endOfStream) RECORDING_DRAIN_TIMEOUT_US else 0L,
            )
            when {
                outputIndex == MediaCodec.INFO_TRY_AGAIN_LATER -> {
                    if (!endOfStream) {
                        break@drainLoop
                    }
                    tryAgainCount += 1
                    if (tryAgainCount > RECORDING_EOS_RETRY_LIMIT) {
                        throw IllegalStateException("Timed out draining recording encoder")
                    }
                }
                outputIndex == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                    check(!session.muxerStarted) { "Recording muxer format changed twice" }
                    session.trackIndex = session.muxer.addTrack(session.encoder.outputFormat)
                    session.muxer.start()
                    session.muxerStarted = true
                }
                outputIndex >= 0 -> {
                    tryAgainCount = 0
                    val encodedData = session.encoder.getOutputBuffer(outputIndex)
                        ?: throw IllegalStateException("Recording encoder output buffer was null")
                    if ((session.bufferInfo.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG) != 0) {
                        session.bufferInfo.size = 0
                    }
                    if (session.bufferInfo.size != 0) {
                        check(session.muxerStarted) { "Recording muxer has not started" }
                        encodedData.position(session.bufferInfo.offset)
                        encodedData.limit(session.bufferInfo.offset + session.bufferInfo.size)
                        session.muxer.writeSampleData(session.trackIndex, encodedData, session.bufferInfo)
                        session.wroteSample = true
                    }
                    session.encoder.releaseOutputBuffer(outputIndex, false)
                    if ((session.bufferInfo.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                        break@drainLoop
                    }
                }
            }
        }
    }

    private fun releaseRecordingSession(session: RecordingSession): Throwable? {
        var failure: Throwable? = null
        val audioFailure = stopAudioRecorder(session.audioRecorder)
        if (audioFailure != null) {
            Log.w(TAG, "recording audio stop failed", audioFailure)
        }
        try {
            session.encoder.stop()
        } catch (t: Throwable) {
            failure = failure ?: t
            Log.w(TAG, "recording encoder stop failed", t)
        }
        try {
            session.encoder.release()
        } catch (t: Throwable) {
            failure = failure ?: t
            Log.w(TAG, "recording encoder release failed", t)
        }
        try {
            session.inputSurface.release()
        } catch (t: Throwable) {
            failure = failure ?: t
            Log.w(TAG, "recording input surface release failed", t)
        }
        if (session.muxerStarted) {
            try {
                session.muxer.stop()
            } catch (t: Throwable) {
                failure = failure ?: t
                Log.w(TAG, "recording muxer stop failed", t)
            }
        }
        try {
            session.muxer.release()
        } catch (t: Throwable) {
            failure = failure ?: t
            Log.w(TAG, "recording muxer release failed", t)
        }
        if (failure == null) {
            failure = try {
                if (session.audioFile.isFile && session.audioFile.length() > 0L) {
                    muxVideoAndAudio(
                        videoFile = session.silentVideoFile,
                        audioFile = session.audioFile,
                        outputFile = session.outputFile,
                    )
                } else {
                    session.silentVideoFile.copyTo(session.outputFile, overwrite = true)
                }
                null
            } catch (t: Throwable) {
                Log.w(TAG, "recording audio mux failed; falling back to video-only", t)
                try {
                    session.silentVideoFile.copyTo(session.outputFile, overwrite = true)
                    null
                } catch (copyFailure: Throwable) {
                    copyFailure
                }
            }
        }
        if (session.silentVideoFile.exists()) {
            session.silentVideoFile.delete()
        }
        if (session.audioFile.exists()) {
            session.audioFile.delete()
        }
        if (failure != null && session.outputFile.exists()) {
            session.outputFile.delete()
        }
        return failure
    }

    private fun stopAudioRecorder(recorder: MediaRecorder?): Throwable? {
        if (recorder == null) {
            return null
        }
        var failure: Throwable? = null
        try {
            recorder.stop()
        } catch (t: Throwable) {
            failure = t
        }
        try {
            recorder.release()
        } catch (t: Throwable) {
            failure = failure ?: t
        }
        return failure
    }

    private fun muxVideoAndAudio(videoFile: File, audioFile: File, outputFile: File) {
        val videoExtractor = MediaExtractor()
        val audioExtractor = MediaExtractor()
        var muxer: MediaMuxer? = null
        try {
            videoExtractor.setDataSource(videoFile.absolutePath)
            audioExtractor.setDataSource(audioFile.absolutePath)

            val videoTrack = selectTrack(videoExtractor, "video/")
            val audioTrack = selectTrack(audioExtractor, "audio/")
            if (videoTrack < 0 || audioTrack < 0) {
                videoFile.copyTo(outputFile, overwrite = true)
                return
            }

            videoExtractor.selectTrack(videoTrack)
            audioExtractor.selectTrack(audioTrack)
            val createdMuxer = MediaMuxer(outputFile.absolutePath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            muxer = createdMuxer
            val muxVideoTrack = createdMuxer.addTrack(videoExtractor.getTrackFormat(videoTrack))
            val muxAudioTrack = createdMuxer.addTrack(audioExtractor.getTrackFormat(audioTrack))
            createdMuxer.start()
            copySamples(videoExtractor, createdMuxer, muxVideoTrack)
            copySamples(audioExtractor, createdMuxer, muxAudioTrack)
            createdMuxer.stop()
        } finally {
            try {
                muxer?.release()
            } catch (_: Throwable) {
            }
            videoExtractor.release()
            audioExtractor.release()
        }
    }

    private fun selectTrack(extractor: MediaExtractor, mimePrefix: String): Int {
        for (index in 0 until extractor.trackCount) {
            val format = extractor.getTrackFormat(index)
            val mime = format.getString(MediaFormat.KEY_MIME) ?: continue
            if (mime.startsWith(mimePrefix)) {
                return index
            }
        }
        return -1
    }

    private fun copySamples(
        extractor: MediaExtractor,
        muxer: MediaMuxer,
        trackIndex: Int,
    ) {
        val buffer = ByteBuffer.allocate(RECORDING_MUX_BUFFER_SIZE)
        val bufferInfo = MediaCodec.BufferInfo()
        while (true) {
            buffer.clear()
            val sampleSize = extractor.readSampleData(buffer, 0)
            if (sampleSize < 0) {
                break
            }
            bufferInfo.set(
                0,
                sampleSize,
                extractor.sampleTime,
                extractor.sampleFlags,
            )
            muxer.writeSampleData(trackIndex, buffer, bufferInfo)
            extractor.advance()
        }
    }

    private class RecordingSession(
        val encoder: MediaCodec,
        val inputSurface: Surface,
        val muxer: MediaMuxer,
        val outputFile: File,
        val silentVideoFile: File,
        val audioFile: File,
        val audioRecorder: MediaRecorder,
        val width: Int,
        val height: Int,
    ) {
        val bufferInfo = MediaCodec.BufferInfo()
        @Volatile var stopRequested: Boolean = false
        @Volatile var stopResult: MethodChannel.Result? = null
        var trackIndex: Int = -1
        var muxerStarted: Boolean = false
        var wroteSample: Boolean = false
        var signaledEndOfStream: Boolean = false
    }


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
        if (!localBundleDir.isNullOrBlank()) {
            val bundleDir = File(localBundleDir)
            val manifest = readFileBundleManifest(bundleDir, maskId)
            validateLocalBundleFiles(bundleDir, manifest)
            return PreparedMaskBundle(bundleDir, manifest.profile, manifest.morphQuality)
        }

        val targetDir = File(context.filesDir, "mask_tryon/$maskId")
        if (!targetDir.exists() && !targetDir.mkdirs()) {
            throw IllegalStateException("Unable to create mask dir: ${targetDir.absolutePath}")
        }
        val manifest = readAssetBundleManifest(maskId)
            ?: throw IllegalStateException("mask.bundle.json missing in packaged assets: maskId=$maskId")

        for (fileSpec in manifest.files) {
            copyAssetIfHashMismatch(fileSpec.assetPath, File(targetDir, fileSpec.name), fileSpec)
        }
        if (manifest.files.none { it.name == "mask.rig.json" }) {
            copyOptionalAssetAtomic("mask_tryon/$maskId/mask.rig.json", File(targetDir, "mask.rig.json"))
        }
        copyAssetAtomic("mask_tryon/$maskId/mask.bundle.json", File(targetDir, "mask.bundle.json"))
        return PreparedMaskBundle(targetDir, manifest.profile, manifest.morphQuality)
    }

    private data class BundleManifest(
        val maskId: String,
        val profile: String,
        val morphQuality: String,
        val files: List<BundleFileSpec>,
    )

    private data class BundleFileSpec(
        val name: String,
        val assetPath: String,
        val bytes: Long,
        val sha256: String,
    )

    private fun readAssetBundleManifest(maskId: String): BundleManifest? {
        val assetPath = "mask_tryon/$maskId/mask.bundle.json"
        val jsonText = try {
            context.assets.open(assetPath).bufferedReader(Charsets.UTF_8).use { it.readText() }
        } catch (_: FileNotFoundException) {
            return null
        }
        return parseBundleManifest(jsonText, maskId).also {
            Log.i(TAG, "Loaded bundle manifest maskId=${it.maskId} profile=${it.profile} " +
                "morphQuality=${it.morphQuality} files=${it.files.size}")
        }
    }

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
        val names = filesObject.keys()
        while (names.hasNext()) {
            val name = names.next()
            val fileObject = filesObject.getJSONObject(name)
            val packagedPath = fileObject.optString(
                "asset",
                if (name == "canonical_unlit.filamat") {
                    "mask_tryon/canonical_unlit.filamat"
                } else {
                    "mask_tryon/$maskId/$name"
                }
            )
            files += BundleFileSpec(
                name = name,
                assetPath = packagedPath,
                bytes = fileObject.getLong("bytes"),
                sha256 = fileObject.getString("sha256"),
            )
        }
        return BundleManifest(
            maskId = root.optString("maskId", maskId),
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

    private fun copyAssetIfHashMismatch(assetPath: String, target: File, spec: BundleFileSpec) {
        if (target.exists() && target.length() == spec.bytes && sha256File(target) == spec.sha256) {
            return
        }
        val tmp = copyAssetToTemp(assetPath, target)
        val actualBytes = tmp.length()
        val actualSha256 = sha256File(tmp)
        if (actualBytes != spec.bytes || actualSha256 != spec.sha256) {
            tmp.delete()
            throw IllegalStateException(
                "Asset hash mismatch asset=$assetPath target=${target.absolutePath} " +
                    "expectedBytes=${spec.bytes} actualBytes=$actualBytes " +
                    "expectedSha=${spec.sha256} actualSha=$actualSha256"
            )
        }
        replaceAtomically(tmp, target)
    }

    private fun copyAssetAtomic(assetPath: String, target: File) {
        replaceAtomically(copyAssetToTemp(assetPath, target), target)
    }

    private fun copyOptionalAssetAtomic(assetPath: String, target: File) {
        try {
            copyAssetAtomic(assetPath, target)
        } catch (_: FileNotFoundException) {
            Log.w(TAG, "Optional asset missing asset=$assetPath target=${target.absolutePath}")
        }
    }

    private fun copyAssetToTemp(assetPath: String, target: File): File {
        val parent = target.parentFile ?: throw IllegalStateException("Missing parent dir: ${target.absolutePath}")
        if (!parent.exists() && !parent.mkdirs()) {
            throw IllegalStateException("Unable to create target dir: ${parent.absolutePath}")
        }
        val tmp = File(parent, "${target.name}.tmp")
        if (tmp.exists() && !tmp.delete()) {
            throw IllegalStateException("Unable to delete stale temp file: ${tmp.absolutePath}")
        }
        context.assets.open(assetPath).use { input ->
            tmp.outputStream().use { output ->
                input.copyTo(output)
            }
        }
        return tmp
    }

    private fun replaceAtomically(source: File, target: File) {
        try {
            Os.rename(source.absolutePath, target.absolutePath)
        } catch (e: Exception) {
            source.delete()
            throw IllegalStateException(
                "Atomic replace failed source=${source.absolutePath} target=${target.absolutePath}",
                e,
            )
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
        require(normalized in SUPPORTED_MASK_IDS || normalized.startsWith(LOCAL_MASK_PREFIX)) {
            "Unsupported maskId: $maskId"
        }
        return normalized
    }

    companion object {
        private const val TAG = "MaskonCameraPV"
        const val CHANNEL_BASE = "com.maskon.maskon/mask_tryon"
        const val VIEW_TYPE_ID = "maskon.mask_tryon.preview"
        private const val DEFAULT_MASK_ID = "red_hair_mv_debug"
        private const val LOCAL_MASK_PREFIX = "local_"
        private const val RECORDING_MIME_TYPE = "video/avc"
        private const val RECORDING_FRAME_RATE = 30
        private const val RECORDING_AUDIO_BIT_RATE = 128_000
        private const val RECORDING_AUDIO_SAMPLE_RATE = 44_100
        private const val RECORDING_FRAME_TIMEOUT_MS = 500L
        private const val RECORDING_DRAIN_TIMEOUT_US = 10_000L
        private const val RECORDING_EOS_RETRY_LIMIT = 50
        private const val RECORDING_MUX_BUFFER_SIZE = 1024 * 1024
        private val ANALYSIS_TARGET_RESOLUTION = Size(480, 360)
        private val SUPPORTED_MASK_IDS = setOf("red_hair_mv_debug")
    }
}
