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
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.content.ContextCompat
import com.google.android.gms.tasks.Task
import com.google.android.gms.tasks.Tasks
import com.google.common.util.concurrent.ListenableFuture
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.facemesh.FaceMesh
import com.google.mlkit.vision.facemesh.FaceMeshDetection
import com.google.mlkit.vision.facemesh.FaceMeshDetectorOptions
import com.google.mlkit.vision.segmentation.Segmentation
import com.google.mlkit.vision.segmentation.SegmentationMask
import com.google.mlkit.vision.segmentation.selfie.SelfieSegmenterOptions
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel
import io.flutter.view.TextureRegistry
import java.io.File
import java.util.concurrent.Executors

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
    }

    private val executor = Executors.newSingleThreadExecutor()
    private val analysisTargetSize = Size(ANALYSIS_TARGET_WIDTH, ANALYSIS_TARGET_HEIGHT)
    private val segmentationCadenceGate = SegmentationCadenceGate()
    private val detector = FaceMeshDetection.getClient(
        FaceMeshDetectorOptions.Builder()
            .setUseCase(FaceMeshDetectorOptions.FACE_MESH)
            .build(),
    )
    private val segmenter = Segmentation.getClient(
        SelfieSegmenterOptions.Builder()
            .setDetectorMode(SelfieSegmenterOptions.STREAM_MODE)
            .enableRawSizeMask()
            .build(),
    )

    private var cameraProvider: ProcessCameraProvider? = null
    private var previewTextureEntry: TextureRegistry.SurfaceTextureEntry? = null
    private var cameraInputSurface: Surface? = null
    private var skinMapperRenderer: SkinMapperRenderer? = null
    private var maskTextureOverlay: MaskTextureOverlay? = null
    private var previewWidth: Int = 0
    private var previewHeight: Int = 0
    @Volatile private var latestFrameRotationDegrees: Int = 0
    @Volatile private var previewGeometry: PreviewGeometry? = null
    private var isFrontCamera: Boolean = true

    private var eventSink: EventChannel.EventSink? = null
    private var maskDebugSink: EventChannel.EventSink? = null
    private var debugMeshEnabled = false
    private var lastMetadataDispatchElapsedMs = 0L

    private var activeMediaRecorder: MediaRecorder? = null
    private var activeVideoFile: File? = null

    init {
        overlayController.setDebugStateListener { payload ->
            activity.runOnUiThread {
                maskDebugSink?.success(payload)
            }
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
        skinMapperRenderer?.enableSkinMapping()
    }

    fun disableSkinMapping() {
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
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .build()

                    imageAnalysis.setAnalyzer(executor) { imageProxy ->
                        analyzeFrame(imageProxy)
                    }

                    val selector = if (isFront) {
                        CameraSelector.DEFAULT_FRONT_CAMERA
                    } else {
                        CameraSelector.DEFAULT_BACK_CAMERA
                    }

                    provider.bindToLifecycle(
                        activity,
                        selector,
                        preview,
                        imageAnalysis,
                    )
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

        executor.execute {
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
        detector.close()
        segmenter.close()
        executor.shutdown()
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
        val mediaImage = imageProxy.image
        if (mediaImage == null) {
            imageProxy.close()
            return
        }

        val rotation = imageProxy.imageInfo.rotationDegrees
        latestFrameRotationDegrees = rotation
        syncPreviewGeometry(rotation)
        val analysisWidth = if (rotation == 90 || rotation == 270) mediaImage.height else mediaImage.width
        val analysisHeight = if (rotation == 90 || rotation == 270) mediaImage.width else mediaImage.height
        val image = InputImage.fromMediaImage(mediaImage, rotation)

        val faceTask = detector.process(image)
        val segmentationTask =
            if (segmentationCadenceGate.tryAcquire(SystemClock.elapsedRealtime())) {
                segmenter.process(image)
            } else {
                null
            }

        if (segmentationTask != null) {
            Tasks.whenAllComplete(faceTask, segmentationTask)
                .addOnCompleteListener(executor) {
                    try {
                        val segmentationMask =
                            if (segmentationTask.isSuccessful) {
                                segmentationTask.result
                            } else {
                                null
                            }
                        segmentationCadenceGate.markComplete(
                            nowElapsedMs = SystemClock.elapsedRealtime(),
                            producedResult = segmentationMask != null,
                        )
                        handleAnalysisResults(
                            faceTask = faceTask,
                            segmentationMask = segmentationMask,
                            analysisWidth = analysisWidth,
                            analysisHeight = analysisHeight,
                            rotation = rotation,
                            timestampNanos = imageProxy.imageInfo.timestamp,
                        )
                    } finally {
                        imageProxy.close()
                    }
                }
        } else {
            faceTask.addOnCompleteListener(executor) {
                try {
                    handleAnalysisResults(
                        faceTask = faceTask,
                        segmentationMask = null,
                        analysisWidth = analysisWidth,
                        analysisHeight = analysisHeight,
                        rotation = rotation,
                        timestampNanos = imageProxy.imageInfo.timestamp,
                    )
                } finally {
                    imageProxy.close()
                }
            }
        }
    }

    private fun handleAnalysisResults(
        faceTask: Task<List<FaceMesh>>,
        segmentationMask: SegmentationMask?,
        analysisWidth: Int,
        analysisHeight: Int,
        rotation: Int,
        timestampNanos: Long,
    ) {
        val meshes: List<FaceMesh> = if (faceTask.isSuccessful) {
            faceTask.result ?: emptyList()
        } else {
            emptyList()
        }
        val mesh = meshes.firstOrNull()

        if (mesh != null) {
            val faceFrame = FaceFrame(
                points = buildNormalizedPoints(
                    mesh = mesh,
                    analysisWidth = analysisWidth,
                    analysisHeight = analysisHeight,
                ),
                analysisWidth = analysisWidth,
                analysisHeight = analysisHeight,
                previewWidth = previewWidth,
                previewHeight = previewHeight,
                rotation = rotation,
                isFrontCamera = isFrontCamera,
                timestampNanos = timestampNanos,
            )
            overlayController.onFaceFrame(faceFrame)
        } else {
            overlayController.onFaceFrame(null)
        }

        if (segmentationMask != null) {
            skinMapperRenderer?.updateSegmentationMask(
                segmentationMask.buffer,
                segmentationMask.width,
                segmentationMask.height,
            )
        }

        maybeEmitMeshEvent(mesh, analysisWidth, analysisHeight, rotation)
    }

    private fun buildNormalizedPoints(
        mesh: FaceMesh,
        analysisWidth: Int,
        analysisHeight: Int,
    ): List<Vec3> {
        val points = ArrayList<Vec3>(mesh.allPoints.size)
        mesh.allPoints.forEach { point ->
            points += normalizeFacePoint(
                x = point.position.x.toDouble(),
                y = point.position.y.toDouble(),
                z = point.position.z.toDouble(),
                analysisWidth = analysisWidth,
                analysisHeight = analysisHeight,
            )
        }
        return points
    }

    private fun maybeEmitMeshEvent(
        mesh: FaceMesh?,
        analysisWidth: Int,
        analysisHeight: Int,
        rotation: Int,
    ) {
        val sink = eventSink ?: return
        val nowElapsedMs = SystemClock.elapsedRealtime()
        val shouldThrottle = !debugMeshEnabled &&
            (nowElapsedMs - lastMetadataDispatchElapsedMs) < 180L &&
            mesh != null

        if (shouldThrottle) {
            return
        }

        lastMetadataDispatchElapsedMs = nowElapsedMs

        val payload = if (debugMeshEnabled && mesh != null) {
            val coords = FloatArray(mesh.allPoints.size * 3)
            var pointIndex = 0
            mesh.allPoints.forEach { point ->
                coords[pointIndex++] = point.position.x
                coords[pointIndex++] = point.position.y
                coords[pointIndex++] = point.position.z
            }

            val triangles = triangleIndicesForMesh(mesh)

            buildEventPayload(
                points = coords,
                triangles = triangles,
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

    private fun triangleIndicesForMesh(mesh: FaceMesh): IntArray {
        val triangles = IntArray(mesh.allTriangles.size * 3)
        var triangleIndex = 0
        mesh.allTriangles.forEach { triangle ->
            val points = triangle.allPoints
            triangles[triangleIndex++] = points[0].index
            triangles[triangleIndex++] = points[1].index
            triangles[triangleIndex++] = points[2].index
        }
        return triangles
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
