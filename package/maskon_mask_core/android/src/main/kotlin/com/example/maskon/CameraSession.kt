package com.example.maskon

import android.Manifest
import android.content.ContentValues
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.media.MediaRecorder
import android.media.MediaScannerConnection
import android.os.Build
import android.os.SystemClock
import android.provider.MediaStore
import android.util.Size
import android.util.Log
import android.view.Surface
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.content.ContextCompat
import com.google.common.util.concurrent.ListenableFuture
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.segmentation.Segmentation
import com.google.mlkit.vision.segmentation.selfie.SelfieSegmenterOptions
import com.google.mediapipe.framework.image.ByteBufferImageBuilder
import com.google.mediapipe.framework.image.MPImage
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.core.Delegate
import com.google.mediapipe.tasks.vision.core.ImageProcessingOptions
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarkerResult
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel
import io.flutter.view.TextureRegistry
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.max

class CameraSession(
    private val activity: FlutterActivity,
    private val flutterEngine: FlutterEngine,
    private val overlayController: MaskOverlayController,
) {
    companion object {
        private const val TAG = "CameraSession"
        private const val VIDEO_FRAME_RATE = 30
        private const val MIN_VIDEO_BITRATE = 2_000_000
        private const val MAX_VIDEO_BITRATE = 12_000_000
        private const val ANALYSIS_TARGET_WIDTH = 960
        private const val ANALYSIS_TARGET_HEIGHT = 720
        private const val TRACKING_GEOMETRY_LOG_INTERVAL_MS = 2_000L
        private const val FACE_LANDMARKER_MODEL_ASSET = "mediapipe/face_landmarker.task"
    }

    private val analysisExecutor = Executors.newSingleThreadExecutor()
    private val faceResultExecutor = Executors.newSingleThreadExecutor()
    private val segmentationExecutor = Executors.newSingleThreadExecutor()
    private val analysisTargetSize = Size(ANALYSIS_TARGET_WIDTH, ANALYSIS_TARGET_HEIGHT)
    private val segmentationCadenceGate = SegmentationCadenceGate()
    private val segmenter = Segmentation.getClient(
        SelfieSegmenterOptions.Builder()
            .setDetectorMode(SelfieSegmenterOptions.STREAM_MODE)
            .enableRawSizeMask()
            .build(),
    )
    private val faceLandmarker = createFaceLandmarker()

    private var cameraProvider: ProcessCameraProvider? = null
    private var activeCamera: Camera? = null
    private var previewTextureEntry: TextureRegistry.SurfaceTextureEntry? = null
    private var cameraInputSurface: Surface? = null
    private var skinMapperRenderer: SkinMapperRenderer? = null
    private var maskTextureOverlay: MaskTextureOverlay? = null
    private var previewWidth: Int = 0
    private var previewHeight: Int = 0
    @Volatile private var latestFrameRotationDegrees: Int = 0
    @Volatile private var previewGeometry: PreviewGeometry? = null
    @Volatile private var cameraCalibration: CameraCalibrationSnapshot? = null
    @Volatile private var lastFaceTimestampMs: Long = -1L
    private var isFrontCamera: Boolean = true

    private var eventSink: EventChannel.EventSink? = null
    private var maskDebugSink: EventChannel.EventSink? = null
    private var debugMeshEnabled = false
    private var lastMetadataDispatchElapsedMs = 0L
    private var lastTrackingGeometryLogElapsedMs = 0L

    private var activeMediaRecorder: MediaRecorder? = null
    private var activeVideoFile: File? = null
    private val pendingTrackedFrames = LinkedHashMap<Long, PendingTrackedFrame>()
    private val faceDetectionInFlight = AtomicBoolean(false)
    private val skinMappingEnabled = AtomicBoolean(false)

    init {
        overlayController.setDebugStateListener { payload ->
            activity.runOnUiThread {
                maskDebugSink?.success(payload)
            }
        }
    }

    private fun createFaceLandmarker(): FaceLandmarker {
        return createFaceLandmarker(delegate = Delegate.GPU)
            ?: createFaceLandmarker(delegate = Delegate.CPU)
            ?: error("Failed to create FaceLandmarker with GPU or CPU delegate")
    }

    private fun createFaceLandmarker(
        delegate: Delegate,
    ): FaceLandmarker? {
        return try {
            val baseOptions = BaseOptions.builder()
                .setModelAssetPath(FACE_LANDMARKER_MODEL_ASSET)
                .setDelegate(delegate)
                .build()
            val options = FaceLandmarker.FaceLandmarkerOptions.builder()
                .setBaseOptions(baseOptions)
                .setRunningMode(RunningMode.LIVE_STREAM)
                .setNumFaces(1)
                .setOutputFacialTransformationMatrixes(true)
                .setOutputFaceBlendshapes(false)
                .setResultListener { result: FaceLandmarkerResult, inputImage: MPImage ->
                    faceResultExecutor.execute {
                        try {
                            handleFaceLandmarkerResult(result)
                        } finally {
                            faceDetectionInFlight.set(false)
                            inputImage.close()
                        }
                    }
                }
                .setErrorListener { throwable ->
                    faceDetectionInFlight.set(false)
                    Log.e(TAG, "Face Landmarker error", throwable)
                }
                .build()
            Log.i(TAG, "Created Face Landmarker with $delegate delegate")
            FaceLandmarker.createFromOptions(activity, options)
        } catch (exception: Exception) {
            Log.w(TAG, "Failed to create Face Landmarker with $delegate delegate", exception)
            null
        }
    }

    fun setEventSink(events: EventChannel.EventSink?) {
        eventSink = events
    }

    fun setMaskDebugSink(events: EventChannel.EventSink?) {
        maskDebugSink = events
        overlayController.emitDebugState()
    }

    fun setDebugMeshEnabled(enabled: Boolean) {
        debugMeshEnabled = enabled
    }

    fun setMaskDebugOptions(arguments: Map<*, *>?) {
        val options = MaskDebugOptions.fromMethodArguments(arguments)
        overlayController.setDebugOptions(options)
        skinMapperRenderer?.setCameraLayerVisible(options.viewMode == MaskViewMode.FITTED)
    }

    fun enableSkinMapping() {
        skinMappingEnabled.set(true)
        segmentationCadenceGate.reset()
        skinMapperRenderer?.enableSkinMapping()
    }

    fun disableSkinMapping() {
        skinMappingEnabled.set(false)
        segmentationCadenceGate.reset()
        skinMapperRenderer?.disableSkinMapping()
    }

    fun initCamera(isFront: Boolean, result: MethodChannel.Result) {
        isFrontCamera = isFront
        val providerFuture: ListenableFuture<ProcessCameraProvider> =
            ProcessCameraProvider.getInstance(activity)

        providerFuture.addListener(
            {
                try {
                    val provider = providerFuture.get()
                    cameraProvider = provider
                    provider.unbindAll()

                    releasePreviewResources()
                    previewTextureEntry = flutterEngine.renderer.createSurfaceTexture()
                    skinMapperRenderer = SkinMapperRenderer(
                        previewTextureEntry!!.surfaceTexture(),
                    ).also { renderer ->
                        val skinToneTarget = overlayController.rigProfile.skinToneTarget
                        if (skinToneTarget != null) {
                            renderer.setSkinTargetColor(skinToneTarget)
                        } else {
                            Log.w(
                                TAG,
                                "No extracted GLB skin tone for ${overlayController.rigProfile.assetPath}; using renderer default.",
                            )
                        }
                        if (skinMappingEnabled.get()) {
                            renderer.enableSkinMapping()
                        } else {
                            renderer.disableSkinMapping()
                        }
                        renderer.setCameraLayerVisible(true)
                    }
                    maskTextureOverlay = MaskTextureOverlay(
                        context = activity,
                        overlayController = overlayController,
                        maskAssetPath = MaskChannels.defaultMaskAssetPath,
                        outputSurface = skinMapperRenderer!!.maskSurface,
                    )
                    segmentationCadenceGate.reset()
                    overlayController.reset()

                    val preview = Preview.Builder()
                        .setTargetResolution(analysisTargetSize)
                        .build()
                        .also { previewUseCase ->
                            previewUseCase.setSurfaceProvider { request ->
                                previewWidth = request.resolution.width
                                previewHeight = request.resolution.height
                                syncPreviewGeometry(latestFrameRotationDegrees)
                                val surface = requireNotNull(skinMapperRenderer).cameraSurface
                                cameraInputSurface = surface
                                request.provideSurface(surface, ContextCompat.getMainExecutor(activity)) {
                                    if (cameraInputSurface === surface) {
                                        cameraInputSurface = null
                                    }
                                }
                            }
                        }

                    val imageAnalysis = ImageAnalysis.Builder()
                        .setTargetResolution(analysisTargetSize)
                        .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .build()

                    imageAnalysis.setAnalyzer(analysisExecutor) { imageProxy ->
                        analyzeFrame(imageProxy)
                    }

                    val selector = if (isFront) {
                        CameraSelector.DEFAULT_FRONT_CAMERA
                    } else {
                        CameraSelector.DEFAULT_BACK_CAMERA
                    }

                    val camera = provider.bindToLifecycle(
                        activity,
                        selector,
                        preview,
                        imageAnalysis,
                    )
                    activeCamera = camera
                    cameraCalibration = CameraCalibrationResolver.resolve(camera)
                    result.success(previewTextureEntry!!.id().toInt())
                } catch (exception: Exception) {
                    result.error("CAMERA_ERROR", "Binding failed", exception.message)
                }
            },
            ContextCompat.getMainExecutor(activity),
        )
    }

    fun disposeCamera() {
        stopRecordingSilently()
        cameraProvider?.unbindAll()
        activeCamera = null
        cameraCalibration = null
        releasePreviewResources()
        overlayController.reset()
    }

    private fun resolvePreviewGeometry(rotationDegrees: Int): PreviewGeometry? {
        if (previewWidth <= 0 || previewHeight <= 0) {
            return null
        }

        return CaptureGeometry.preview(
            sourceWidth = previewWidth,
            sourceHeight = previewHeight,
            rotationDegrees = rotationDegrees,
            isFrontCamera = isFrontCamera,
        )
    }

    private fun syncPreviewGeometry(rotationDegrees: Int): PreviewGeometry? {
        val nextGeometry = resolvePreviewGeometry(rotationDegrees) ?: return null
        val currentGeometry = previewGeometry
        if (currentGeometry != nextGeometry) {
            previewGeometry = nextGeometry
            maskTextureOverlay?.setBufferSize(
                nextGeometry.displayWidth,
                nextGeometry.displayHeight,
            )
            skinMapperRenderer?.setPreviewGeometry(
                inputWidth = nextGeometry.bufferWidth,
                inputHeight = nextGeometry.bufferHeight,
                displayWidth = nextGeometry.displayWidth,
                displayHeight = nextGeometry.displayHeight,
            )
        }
        return nextGeometry
    }

    fun startRecording(targetAspectRatio: Double, result: MethodChannel.Result) {
        val renderer = skinMapperRenderer
        if (renderer == null) {
            result.error("VIDEO_RECORDING_ERROR", "Renderer is unavailable", null)
            return
        }
        if (activeMediaRecorder != null) {
            result.error("VIDEO_RECORDING_ERROR", "A recording is already in progress", null)
            return
        }
        if (previewWidth <= 0 || previewHeight <= 0) {
            result.error("VIDEO_RECORDING_ERROR", "Preview size is unavailable", null)
            return
        }

        val geometry = syncPreviewGeometry(latestFrameRotationDegrees)
        if (geometry == null) {
            result.error("VIDEO_RECORDING_ERROR", "Preview geometry is unavailable", null)
            return
        }

        val exportGeometry = CaptureGeometry.recording(
            preview = geometry,
            targetAspectRatio = targetAspectRatio,
        )
        val file = File(activity.cacheDir, "recorded_video_${System.currentTimeMillis()}.mp4")
        val hasAudioPermission =
            ContextCompat.checkSelfPermission(activity, Manifest.permission.RECORD_AUDIO) ==
                PackageManager.PERMISSION_GRANTED

        val mediaRecorder = MediaRecorder()
        try {
            if (hasAudioPermission) {
                mediaRecorder.setAudioSource(MediaRecorder.AudioSource.MIC)
            }
            mediaRecorder.setVideoSource(MediaRecorder.VideoSource.SURFACE)
            mediaRecorder.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            mediaRecorder.setVideoEncoder(MediaRecorder.VideoEncoder.H264)
            mediaRecorder.setVideoFrameRate(VIDEO_FRAME_RATE)
            mediaRecorder.setVideoEncodingBitRate(
                computeVideoBitrate(exportGeometry.outputWidth, exportGeometry.outputHeight),
            )
            mediaRecorder.setVideoSize(exportGeometry.outputWidth, exportGeometry.outputHeight)
            if (hasAudioPermission) {
                mediaRecorder.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
                mediaRecorder.setAudioEncodingBitRate(128_000)
                mediaRecorder.setAudioSamplingRate(44_100)
            }
            mediaRecorder.setOutputFile(file.absolutePath)
            mediaRecorder.prepare()

            renderer.attachRecorderSurface(
                surface = mediaRecorder.surface,
                geometry = exportGeometry,
            )
            mediaRecorder.start()
            renderer.requestFrame()

            activeMediaRecorder = mediaRecorder
            activeVideoFile = file
            result.success(null)
        } catch (exception: Exception) {
            try {
                renderer.detachRecorderSurface()
            } catch (_: Exception) {
                // Best effort cleanup for partial setup.
            }
            safeReleaseRecorder(mediaRecorder)
            file.delete()
            result.error("VIDEO_RECORDING_ERROR", "Video recording failed to start", exception.message)
        }
    }

    fun stopRecording(result: MethodChannel.Result) {
        val recorder = activeMediaRecorder
        val file = activeVideoFile
        if (recorder == null || file == null) {
            activeMediaRecorder = null
            activeVideoFile = null
            result.success(null)
            return
        }

        activeMediaRecorder = null
        activeVideoFile = null

        try {
            recorder.stop()
            val galleryPath = saveVideoToGallery(file)
            result.success(galleryPath ?: file.absolutePath)
        } catch (exception: RuntimeException) {
            file.delete()
            result.error("VIDEO_RECORDING_ERROR", "Video recording failed", exception.message)
        } finally {
            detachRecorderSurfaceQuietly()
            safeReleaseRecorder(recorder)
        }
    }

    fun takePicture(targetAspectRatio: Double, result: MethodChannel.Result) {
        val renderer = skinMapperRenderer
        if (renderer == null) {
            result.error("CAPTURE_ERROR", "Renderer is unavailable", null)
            return
        }
        if (previewWidth <= 0 || previewHeight <= 0) {
            result.error("CAPTURE_ERROR", "Preview size is unavailable", null)
            return
        }
        if (targetAspectRatio <= 0.0) {
            result.error("CAPTURE_ERROR", "A valid targetAspectRatio is required", null)
            return
        }

        analysisExecutor.execute {
            try {
                val geometry = syncPreviewGeometry(latestFrameRotationDegrees)
                    ?: throw IllegalStateException("Preview geometry is unavailable")
                val exportGeometry = CaptureGeometry.still(
                    preview = geometry,
                    targetAspectRatio = targetAspectRatio,
                )
                val capturedBitmap = renderer.captureStillBitmap(exportGeometry)
                val file = File(activity.cacheDir, "captured_image_${System.currentTimeMillis()}.jpg")
                try {
                    file.outputStream().use { output ->
                        if (!capturedBitmap.compress(Bitmap.CompressFormat.JPEG, 95, output)) {
                            throw IllegalStateException("Bitmap compression failed")
                        }
                    }
                } finally {
                    capturedBitmap.recycle()
                }
                val galleryPath = saveImageToGallery(file)
                activity.runOnUiThread {
                    result.success(galleryPath ?: file.absolutePath)
                }
            } catch (exception: Exception) {
                activity.runOnUiThread {
                    result.error("CAPTURE_ERROR", "Failed to save composed picture", exception.message)
                }
            }
        }
    }

    private fun computeVideoBitrate(width: Int, height: Int): Int {
        return (width * height * 6).coerceIn(MIN_VIDEO_BITRATE, MAX_VIDEO_BITRATE)
    }

    private fun saveImageToGallery(sourceFile: File): String? {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            saveMediaToGallery(
                sourceFile = sourceFile,
                collectionUri = MediaStore.Images.Media.EXTERNAL_CONTENT_URI,
                relativeDir = android.os.Environment.DIRECTORY_PICTURES,
                mimeType = "image/jpeg",
            )
        } else {
            saveToLegacyPublicDirectory(
                sourceFile = sourceFile,
                publicDirectory = android.os.Environment.DIRECTORY_PICTURES,
                mimeType = "image/jpeg",
            )
        }
    }

    private fun saveVideoToGallery(sourceFile: File): String? {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            saveMediaToGallery(
                sourceFile = sourceFile,
                collectionUri = MediaStore.Video.Media.EXTERNAL_CONTENT_URI,
                relativeDir = android.os.Environment.DIRECTORY_MOVIES,
                mimeType = "video/mp4",
            )
        } else {
            saveToLegacyPublicDirectory(
                sourceFile = sourceFile,
                publicDirectory = android.os.Environment.DIRECTORY_MOVIES,
                mimeType = "video/mp4",
            )
        }
    }

    private fun saveMediaToGallery(
        sourceFile: File,
        collectionUri: android.net.Uri,
        relativeDir: String,
        mimeType: String,
    ): String? {
        return try {
            val resolver = activity.contentResolver
            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, sourceFile.name)
                put(MediaStore.MediaColumns.MIME_TYPE, mimeType)
                put(MediaStore.MediaColumns.RELATIVE_PATH, "$relativeDir/MaskOn")
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }

            val uri = resolver.insert(collectionUri, values) ?: return null
            resolver.openOutputStream(uri)?.use { output ->
                sourceFile.inputStream().use { input -> input.copyTo(output) }
            } ?: run {
                resolver.delete(uri, null, null)
                return null
            }

            values.clear()
            values.put(MediaStore.MediaColumns.IS_PENDING, 0)
            resolver.update(uri, values, null, null)
            uri.toString()
        } catch (_: Exception) {
            null
        }
    }

    private fun saveToLegacyPublicDirectory(
        sourceFile: File,
        publicDirectory: String,
        mimeType: String,
    ): String? {
        return try {
            val publicDir = android.os.Environment.getExternalStoragePublicDirectory(publicDirectory)
            val targetDir = File(publicDir, "MaskOn")
            if (!targetDir.exists() && !targetDir.mkdirs()) {
                return null
            }

            val targetFile = File(targetDir, sourceFile.name)
            sourceFile.copyTo(targetFile, overwrite = true)
            MediaScannerConnection.scanFile(
                activity,
                arrayOf(targetFile.absolutePath),
                arrayOf(mimeType),
                null,
            )
            targetFile.absolutePath
        } catch (_: Exception) {
            null
        }
    }

    fun release() {
        disposeCamera()
        faceLandmarker.close()
        segmenter.close()
        analysisExecutor.shutdown()
        faceResultExecutor.shutdown()
        segmentationExecutor.shutdown()
    }

    private fun releasePreviewResources() {
        cameraInputSurface = null
        maskTextureOverlay?.release()
        maskTextureOverlay = null
        skinMapperRenderer?.release()
        skinMapperRenderer = null
        previewTextureEntry?.release()
        previewTextureEntry = null
        previewWidth = 0
        previewHeight = 0
        latestFrameRotationDegrees = 0
        previewGeometry = null
        cameraCalibration = null
        lastFaceTimestampMs = -1L
        synchronized(pendingTrackedFrames) {
            pendingTrackedFrames.clear()
        }
        faceDetectionInFlight.set(false)
        segmentationCadenceGate.reset()
    }

    private fun stopRecordingSilently() {
        val recorder = activeMediaRecorder ?: return
        val file = activeVideoFile
        activeMediaRecorder = null
        activeVideoFile = null
        try {
            recorder.stop()
        } catch (_: RuntimeException) {
            file?.delete()
        } finally {
            detachRecorderSurfaceQuietly()
            safeReleaseRecorder(recorder)
        }
    }

    private fun detachRecorderSurfaceQuietly() {
        try {
            skinMapperRenderer?.detachRecorderSurface()
        } catch (exception: Exception) {
            Log.w(TAG, "Failed to detach recorder surface cleanly", exception)
        }
    }

    private fun safeReleaseRecorder(recorder: MediaRecorder) {
        try {
            recorder.reset()
        } catch (_: Exception) {
            // Ignore reset failures during cleanup.
        }
        try {
            recorder.release()
        } catch (_: Exception) {
            // Ignore release failures during cleanup.
        }
    }

    private fun analyzeFrame(imageProxy: ImageProxy) {
        val rotation = imageProxy.imageInfo.rotationDegrees
        latestFrameRotationDegrees = rotation
        val geometry = syncPreviewGeometry(rotation)
        if (geometry == null) {
            imageProxy.close()
            return
        }

        val inputWidth = imageProxy.width
        val inputHeight = imageProxy.height
        val analysisWidth = if (rotation == 90 || rotation == 270) imageProxy.height else imageProxy.width
        val analysisHeight = if (rotation == 90 || rotation == 270) imageProxy.width else imageProxy.height
        val shouldRunSegmentation =
            isSkinMappingActive() && segmentationCadenceGate.tryAcquire(SystemClock.elapsedRealtime())
        val shouldRunFaceDetection = faceDetectionInFlight.compareAndSet(false, true)
        if (!shouldRunSegmentation && !shouldRunFaceDetection) {
            imageProxy.close()
            return
        }

        val timestampNanos = imageProxy.imageInfo.timestamp
        val rgbaBuffer = try {
            cloneRgbaBuffer(imageProxy)
        } catch (exception: Exception) {
            if (shouldRunFaceDetection) {
                faceDetectionInFlight.set(false)
            }
            if (shouldRunSegmentation) {
                segmentationCadenceGate.markComplete(
                    nowElapsedMs = SystemClock.elapsedRealtime(),
                    producedResult = false,
                )
            }
            Log.e(TAG, "Failed to clone analysis frame", exception)
            return
        } finally {
            imageProxy.close()
        }

        if (shouldRunSegmentation) {
            try {
                val segmentationBitmap = bitmapFromRgbaBuffer(
                    rgbaBuffer = rgbaBuffer,
                    width = inputWidth,
                    height = inputHeight,
                )
                submitSegmentation(segmentationBitmap, rotation)
            } catch (exception: Exception) {
                segmentationCadenceGate.markComplete(
                    nowElapsedMs = SystemClock.elapsedRealtime(),
                    producedResult = false,
                )
                Log.e(TAG, "Failed to prepare segmentation frame", exception)
            }
        }

        if (!shouldRunFaceDetection) {
            return
        }

        val timestampMs = monotonicFaceTimestampMs(timestampNanos)
        val pendingFrame = PendingTrackedFrame(
            timestampMs = timestampMs,
            timestampNanos = timestampNanos,
            inputWidth = inputWidth,
            inputHeight = inputHeight,
            analysisWidth = analysisWidth,
            analysisHeight = analysisHeight,
            rotation = rotation,
            isFrontCamera = isFrontCamera,
            previewGeometry = geometry,
        )
        synchronized(pendingTrackedFrames) {
            pendingTrackedFrames.clear()
            pendingTrackedFrames[timestampMs] = pendingFrame
        }

        val mpImage = ByteBufferImageBuilder(
            rgbaBuffer,
            inputWidth,
            inputHeight,
            MPImage.IMAGE_FORMAT_RGBA,
        ).build()
        try {
            faceLandmarker.detectAsync(
                mpImage,
                ImageProcessingOptions.builder()
                    .setRotationDegrees(rotation)
                    .build(),
                timestampMs,
            )
        } catch (exception: Exception) {
            synchronized(pendingTrackedFrames) {
                pendingTrackedFrames.remove(timestampMs)
            }
            faceDetectionInFlight.set(false)
            mpImage.close()
            Log.e(TAG, "Face Landmarker detectAsync failed", exception)
            overlayController.onTrackedFaceFrame(null)
            maybeEmitMeshEvent(
                rawPoints = null,
                analysisWidth = analysisWidth,
                analysisHeight = analysisHeight,
                rotation = rotation,
                hasTrackedFace = false,
            )
        }
    }

    private fun submitSegmentation(
        bitmap: Bitmap,
        rotation: Int,
    ) {
        if (!isSkinMappingActive()) {
            segmentationCadenceGate.markComplete(
                nowElapsedMs = SystemClock.elapsedRealtime(),
                producedResult = false,
            )
            bitmap.recycle()
            return
        }
        val inputImage = InputImage.fromBitmap(bitmap, rotation)
        val segmentationTask = segmenter.process(inputImage)
        segmentationTask.addOnCompleteListener(segmentationExecutor) {
            try {
                val segmentationMask = if (segmentationTask.isSuccessful) segmentationTask.result else null
                val renderer = skinMapperRenderer
                val shouldUploadSegmentationMask =
                    skinMappingEnabled.get() && segmentationMask != null && renderer != null
                segmentationCadenceGate.markComplete(
                    nowElapsedMs = SystemClock.elapsedRealtime(),
                    producedResult = shouldUploadSegmentationMask,
                )
                if (shouldUploadSegmentationMask) {
                    renderer!!.updateSegmentationMask(
                        segmentationMask!!.buffer,
                        segmentationMask.width,
                        segmentationMask.height,
                    )
                }
            } finally {
                bitmap.recycle()
            }
        }
    }

    private fun isSkinMappingActive(): Boolean {
        return skinMappingEnabled.get() && skinMapperRenderer != null
    }

    private fun handleFaceLandmarkerResult(
        result: FaceLandmarkerResult,
    ) {
        val timestampMs = result.timestampMs()
        val pendingFrame = synchronized(pendingTrackedFrames) {
            val trackedFrame = pendingTrackedFrames.remove(timestampMs)
            pendingTrackedFrames.keys
                .filter { key -> key < timestampMs }
                .forEach(pendingTrackedFrames::remove)
            trackedFrame
        }
        if (pendingFrame == null) {
            return
        }

        val faceLandmarks = result.faceLandmarks().firstOrNull()
        val runtimeMatrix = result.facialTransformationMatrixes()
            .orElse(emptyList())
            .firstOrNull()
            ?.let(Matrix4f::fromColumnMajor)
            ?.let { matrix ->
                UprightFrameSpace.rotateRuntimeFaceMatrixToUpright(
                    runtimeFaceMatrix = matrix,
                    rotationDegrees = pendingFrame.rotation,
                )
            }

        if (faceLandmarks != null && runtimeMatrix != null) {
            val trimmedLandmarks = faceLandmarks.take(MediaPipeCanonicalFace.LANDMARK_COUNT)
            if (trimmedLandmarks.size == MediaPipeCanonicalFace.LANDMARK_COUNT) {
                val uprightLandmarkPixels = buildUprightLandmarkPixels(
                    pendingFrame = pendingFrame,
                    faceLandmarks = trimmedLandmarks,
                )
                val trackedFaceFrame = buildTrackedFaceFrame(
                    pendingFrame = pendingFrame,
                    faceLandmarks = trimmedLandmarks,
                    uprightLandmarkPixels = uprightLandmarkPixels,
                    runtimeFaceMatrix = runtimeMatrix,
                )
                overlayController.onTrackedFaceFrame(trackedFaceFrame)
                maybeEmitMeshEvent(
                    rawPoints = if (debugMeshEnabled && eventSink != null) {
                        buildRawMeshPoints(
                            uprightLandmarkPixels = uprightLandmarkPixels,
                            faceLandmarks = trimmedLandmarks,
                            analysisWidth = pendingFrame.analysisWidth,
                            analysisHeight = pendingFrame.analysisHeight,
                        )
                    } else {
                        null
                    },
                    analysisWidth = pendingFrame.analysisWidth,
                    analysisHeight = pendingFrame.analysisHeight,
                    rotation = pendingFrame.rotation,
                    hasTrackedFace = true,
                )
                return
            }
        }

        overlayController.onTrackedFaceFrame(null)
        maybeEmitMeshEvent(
            rawPoints = null,
            analysisWidth = pendingFrame.analysisWidth,
            analysisHeight = pendingFrame.analysisHeight,
            rotation = pendingFrame.rotation,
            hasTrackedFace = false,
        )
    }

    private fun buildUprightLandmarkPixels(
        pendingFrame: PendingTrackedFrame,
        faceLandmarks: List<com.google.mediapipe.tasks.components.containers.NormalizedLandmark>,
    ): List<OverlayPoint> {
        return faceLandmarks.map { landmark ->
            UprightFrameSpace.rotateImagePointToUpright(
                x = landmark.x().toDouble() * pendingFrame.inputWidth.toDouble(),
                y = landmark.y().toDouble() * pendingFrame.inputHeight.toDouble(),
                inputWidth = pendingFrame.inputWidth,
                inputHeight = pendingFrame.inputHeight,
                rotationDegrees = pendingFrame.rotation,
            )
        }
    }

    private fun buildOverlayLandmarkPoints(
        pendingFrame: PendingTrackedFrame,
        uprightLandmarkPixels: List<OverlayPoint>,
    ): List<OverlayPoint> {
        return uprightLandmarkPixels.map { uprightPoint ->
            PreviewDisplayMapper.mapAnalysisPixelToOverlay(
                point = uprightPoint,
                analysisWidth = pendingFrame.analysisWidth,
                analysisHeight = pendingFrame.analysisHeight,
                previewGeometry = pendingFrame.previewGeometry,
                mirrorX = pendingFrame.previewGeometry.isMirrored,
            )
        }
    }

    private fun buildProjectionLandmarkPixels(
        pendingFrame: PendingTrackedFrame,
        uprightLandmarkPixels: List<OverlayPoint>,
    ): List<OverlayPoint> {
        return uprightLandmarkPixels.map { uprightPoint ->
            PreviewDisplayMapper.mapAnalysisPixelToDisplayPixel(
                point = uprightPoint,
                analysisWidth = pendingFrame.analysisWidth,
                analysisHeight = pendingFrame.analysisHeight,
                previewGeometry = pendingFrame.previewGeometry,
                mirrorX = false,
            )
        }
    }

    private fun buildTrackedFaceFrame(
        pendingFrame: PendingTrackedFrame,
        faceLandmarks: List<com.google.mediapipe.tasks.components.containers.NormalizedLandmark>,
        uprightLandmarkPixels: List<OverlayPoint>,
        runtimeFaceMatrix: Matrix4f,
    ): TrackedFaceFrame {
        val projectionLandmarkPixels = buildProjectionLandmarkPixels(
            pendingFrame = pendingFrame,
            uprightLandmarkPixels = uprightLandmarkPixels,
        )
        val resolvedProjection = FaceProjectionFactory.create(
            previewGeometry = pendingFrame.previewGeometry,
            calibration = cameraCalibration,
            runtimeFaceMatrix = runtimeFaceMatrix,
            uprightLandmarkPixels = projectionLandmarkPixels,
        )
        maybeLogTrackingGeometry(pendingFrame, resolvedProjection)
        val overlayLandmarks = buildOverlayLandmarkPoints(
            pendingFrame = pendingFrame,
            uprightLandmarkPixels = uprightLandmarkPixels,
        )
        return TrackedFaceFrame(
            timestampNanos = pendingFrame.timestampNanos,
            analysisWidth = pendingFrame.analysisWidth,
            analysisHeight = pendingFrame.analysisHeight,
            rotation = pendingFrame.rotation,
            isFrontCamera = pendingFrame.isFrontCamera,
            previewGeometry = pendingFrame.previewGeometry,
            projection = resolvedProjection,
            landmarks468 = uprightLandmarkPixels.mapIndexed { index, uprightPoint ->
                normalizeFacePoint(
                    x = uprightPoint.x,
                    y = uprightPoint.y,
                    z = faceLandmarks[index].z().toDouble() * max(pendingFrame.inputWidth, pendingFrame.inputHeight).toDouble(),
                    analysisWidth = pendingFrame.analysisWidth,
                    analysisHeight = pendingFrame.analysisHeight,
                )
            },
            overlayLandmarks468 = overlayLandmarks,
            runtimeFaceMatrix = runtimeFaceMatrix,
        )
    }

    private fun maybeLogTrackingGeometry(
        pendingFrame: PendingTrackedFrame,
        projection: FittedProjection,
    ) {
        val nowElapsedMs = SystemClock.elapsedRealtime()
        if (nowElapsedMs - lastTrackingGeometryLogElapsedMs < TRACKING_GEOMETRY_LOG_INTERVAL_MS) {
            return
        }
        lastTrackingGeometryLogElapsedMs = nowElapsedMs
        Log.i(
            TAG,
            "Tracking geometry input=${pendingFrame.inputWidth}x${pendingFrame.inputHeight} " +
                "analysis=${pendingFrame.analysisWidth}x${pendingFrame.analysisHeight} " +
                "preview=${previewWidth}x$previewHeight " +
                "display=${pendingFrame.previewGeometry.displayWidth}x${pendingFrame.previewGeometry.displayHeight} " +
                "rotation=${pendingFrame.rotation} mirrored=${pendingFrame.previewGeometry.isMirrored} " +
                "projection=${projection.source}",
        )
    }

    private fun buildRawMeshPoints(
        uprightLandmarkPixels: List<OverlayPoint>,
        faceLandmarks: List<com.google.mediapipe.tasks.components.containers.NormalizedLandmark>,
        analysisWidth: Int,
        analysisHeight: Int,
    ): FloatArray {
        val depthScale = max(analysisWidth, analysisHeight).toFloat()
        val points = FloatArray(faceLandmarks.size * 3)
        var pointIndex = 0
        uprightLandmarkPixels.forEachIndexed { index, uprightPoint ->
            points[pointIndex++] = uprightPoint.x.toFloat()
            points[pointIndex++] = uprightPoint.y.toFloat()
            points[pointIndex++] = faceLandmarks[index].z() * depthScale
        }
        return points
    }

    private fun maybeEmitMeshEvent(
        rawPoints: FloatArray?,
        analysisWidth: Int,
        analysisHeight: Int,
        rotation: Int,
        hasTrackedFace: Boolean,
    ) {
        val sink = eventSink ?: return
        val nowElapsedMs = SystemClock.elapsedRealtime()
        val shouldThrottle = !debugMeshEnabled &&
            (nowElapsedMs - lastMetadataDispatchElapsedMs) < 180L &&
            hasTrackedFace

        if (shouldThrottle) {
            return
        }

        lastMetadataDispatchElapsedMs = nowElapsedMs

        val payload = if (debugMeshEnabled && rawPoints != null && rawPoints.isNotEmpty()) {
            buildEventPayload(
                points = rawPoints,
                triangles = MediaPipeCanonicalFace.TRIANGLES,
                analysisWidth = analysisWidth,
                analysisHeight = analysisHeight,
                rotation = rotation,
            )
        } else {
            buildEventPayload(
                points = floatArrayOf(),
                triangles = intArrayOf(),
                analysisWidth = analysisWidth,
                analysisHeight = analysisHeight,
                rotation = rotation,
            )
        }

        activity.runOnUiThread {
            sink.success(payload)
        }
    }

    private fun cloneRgbaBuffer(
        imageProxy: ImageProxy,
    ): ByteBuffer {
        val plane = imageProxy.planes.first()
        val rowStride = plane.rowStride
        val pixelStride = plane.pixelStride
        val width = imageProxy.width
        val height = imageProxy.height
        val source = plane.buffer.duplicate()
        val target = ByteBuffer.allocateDirect(width * height * 4)
            .order(ByteOrder.nativeOrder())

        if (pixelStride == 4 && rowStride == width * 4) {
            source.rewind()
            target.put(source)
            target.flip()
            return target
        }

        val rowBytes = ByteArray(width * 4)
        for (row in 0 until height) {
            val rowStart = row * rowStride
            source.position(rowStart)
            source.get(rowBytes, 0, rowBytes.size)
            target.put(rowBytes)
        }
        target.flip()
        return target
    }

    private fun bitmapFromRgbaBuffer(
        rgbaBuffer: ByteBuffer,
        width: Int,
        height: Int,
    ): Bitmap {
        val buffer = rgbaBuffer.asReadOnlyBuffer().order(ByteOrder.nativeOrder())
        buffer.rewind()
        val pixels = IntArray(width * height)
        for (index in pixels.indices) {
            val r = buffer.get().toInt() and 0xFF
            val g = buffer.get().toInt() and 0xFF
            val b = buffer.get().toInt() and 0xFF
            val a = buffer.get().toInt() and 0xFF
            pixels[index] = (a shl 24) or (r shl 16) or (g shl 8) or b
        }
        return Bitmap.createBitmap(
            pixels,
            width,
            height,
            Bitmap.Config.ARGB_8888,
        )
    }

    private fun monotonicFaceTimestampMs(
        timestampNanos: Long,
    ): Long {
        val candidate = timestampNanos / 1_000_000L
        val next = if (candidate <= lastFaceTimestampMs) lastFaceTimestampMs + 1L else candidate
        lastFaceTimestampMs = next
        return next
    }

    private fun buildEventPayload(
        points: FloatArray,
        triangles: IntArray,
        analysisWidth: Int,
        analysisHeight: Int,
        rotation: Int,
    ): Map<String, Any> {
        val geometry = previewGeometry ?: resolvePreviewGeometry(rotation)
        return mapOf(
            "points" to points,
            "triangles" to triangles,
            "imageWidth" to analysisWidth,
            "imageHeight" to analysisHeight,
            "rotation" to rotation,
            "previewWidth" to previewWidth,
            "previewHeight" to previewHeight,
            "displayWidth" to (geometry?.displayWidth ?: 0),
            "displayHeight" to (geometry?.displayHeight ?: 0),
            "isMirrored" to (geometry?.isMirrored ?: false),
        )
    }
}

private data class PendingTrackedFrame(
    val timestampMs: Long,
    val timestampNanos: Long,
    val inputWidth: Int,
    val inputHeight: Int,
    val analysisWidth: Int,
    val analysisHeight: Int,
    val rotation: Int,
    val isFrontCamera: Boolean,
    val previewGeometry: PreviewGeometry,
)
