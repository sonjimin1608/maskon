package com.example.maskon

import android.Manifest
import android.content.pm.PackageManager
import android.os.SystemClock
import android.view.Surface
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.video.FileOutputOptions
import androidx.camera.video.Quality
import androidx.camera.video.QualitySelector
import androidx.camera.video.Recorder
import androidx.camera.video.Recording
import androidx.camera.video.VideoCapture
import androidx.camera.video.VideoRecordEvent
import androidx.core.content.ContextCompat
import com.google.common.util.concurrent.ListenableFuture
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.facemesh.FaceMesh
import com.google.mlkit.vision.facemesh.FaceMeshDetection
import com.google.mlkit.vision.facemesh.FaceMeshDetectorOptions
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
    private val executor = Executors.newSingleThreadExecutor()
    private val detector = FaceMeshDetection.getClient(
        FaceMeshDetectorOptions.Builder()
            .setUseCase(FaceMeshDetectorOptions.FACE_MESH)
            .build(),
    )

    private var cameraProvider: ProcessCameraProvider? = null
    private var surfaceEntry: TextureRegistry.SurfaceTextureEntry? = null
    private var maskTextureOverlay: MaskTextureOverlay? = null
    private var previewWidth: Int = 0
    private var previewHeight: Int = 0
    private var isFrontCamera: Boolean = true

    private var eventSink: EventChannel.EventSink? = null
    private var maskDebugSink: EventChannel.EventSink? = null
    private var debugMeshEnabled = false
    private var lastMetadataDispatchElapsedMs = 0L

    private var videoCapture: VideoCapture<Recorder>? = null
    private var activeRecording: Recording? = null
    private var imageCapture: ImageCapture? = null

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
        overlayController.setDebugOptions(MaskDebugOptions.fromMethodArguments(arguments))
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

                    surfaceEntry?.release()
                    maskTextureOverlay?.release()
                    surfaceEntry = flutterEngine.renderer.createSurfaceTexture()
                    maskTextureOverlay = MaskTextureOverlay(
                        context = activity,
                        flutterEngine = flutterEngine,
                        overlayController = overlayController,
                        maskAssetPath = MaskChannels.defaultMaskAssetPath,
                    )
                    overlayController.reset()

                    val preview = Preview.Builder().build().also { previewUseCase ->
                        previewUseCase.setSurfaceProvider { request ->
                            previewWidth = request.resolution.width
                            previewHeight = request.resolution.height
                            maskTextureOverlay?.setBufferSize(previewWidth, previewHeight)
                            val surfaceTexture = surfaceEntry!!.surfaceTexture()
                            surfaceTexture.setDefaultBufferSize(request.resolution.width, request.resolution.height)
                            val surface = Surface(surfaceTexture)
                            request.provideSurface(surface, ContextCompat.getMainExecutor(activity)) {
                                surface.release()
                            }
                        }
                    }

                    val imageAnalysis = ImageAnalysis.Builder()
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .build()

                    imageAnalysis.setAnalyzer(executor) { imageProxy ->
                        analyzeFrame(imageProxy)
                    }

                    imageCapture = ImageCapture.Builder().build()
                    val recorder = Recorder.Builder()
                        .setQualitySelector(QualitySelector.from(Quality.HD))
                        .build()
                    videoCapture = VideoCapture.withOutput(recorder)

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
                        imageCapture,
                        videoCapture,
                    )
                    result.success(
                        mapOf(
                            "cameraTextureId" to surfaceEntry!!.id(),
                            "maskTextureId" to maskTextureOverlay!!.textureId,
                        ),
                    )
                } catch (exception: Exception) {
                    result.error("CAMERA_ERROR", "Binding failed", exception.message)
                }
            },
            ContextCompat.getMainExecutor(activity),
        )
    }

    fun disposeCamera() {
        cameraProvider?.unbindAll()
        activeRecording?.stop()
        activeRecording = null
        surfaceEntry?.release()
        maskTextureOverlay?.release()
        surfaceEntry = null
        maskTextureOverlay = null
        previewWidth = 0
        previewHeight = 0
        overlayController.reset()
    }

    fun startRecording(result: MethodChannel.Result) {
        val file = File(activity.cacheDir, "recorded_video_${System.currentTimeMillis()}.mp4")
        val outputOptions = FileOutputOptions.Builder(file).build()

        val hasAudioPermission =
            ContextCompat.checkSelfPermission(activity, Manifest.permission.RECORD_AUDIO) ==
                PackageManager.PERMISSION_GRANTED

        var pending = videoCapture?.output?.prepareRecording(activity, outputOptions)
        if (hasAudioPermission) {
            pending = pending?.withAudioEnabled()
        }

        activeRecording = pending?.start(ContextCompat.getMainExecutor(activity)) { event ->
            if (event is VideoRecordEvent.Finalize && event.hasError()) {
                activeRecording = null
            }
        }
        result.success(file.absolutePath)
    }

    fun stopRecording(result: MethodChannel.Result) {
        activeRecording?.stop()
        activeRecording = null
        result.success(null)
    }

    fun takePicture(result: MethodChannel.Result) {
        val file = File(activity.cacheDir, "captured_image_${System.currentTimeMillis()}.jpg")
        val outputOptions = ImageCapture.OutputFileOptions.Builder(file).build()

        imageCapture?.takePicture(
            outputOptions,
            ContextCompat.getMainExecutor(activity),
            object : ImageCapture.OnImageSavedCallback {
                override fun onImageSaved(outputFileResults: ImageCapture.OutputFileResults) {
                    result.success(file.absolutePath)
                }

                override fun onError(exception: ImageCaptureException) {
                    result.error("CAPTURE_ERROR", "Failed to take picture", exception.message)
                }
            },
        ) ?: result.error("CAPTURE_ERROR", "ImageCapture is unavailable", null)
    }

    fun release() {
        disposeCamera()
        detector.close()
        executor.shutdown()
    }

    private fun analyzeFrame(imageProxy: ImageProxy) {
        val mediaImage = imageProxy.image
        if (mediaImage == null) {
            imageProxy.close()
            return
        }

        val rotation = imageProxy.imageInfo.rotationDegrees
        val analysisWidth = if (rotation == 90 || rotation == 270) mediaImage.height else mediaImage.width
        val analysisHeight = if (rotation == 90 || rotation == 270) mediaImage.width else mediaImage.height
        val image = InputImage.fromMediaImage(mediaImage, rotation)

        detector.process(image)
            .addOnSuccessListener { meshes ->
                val mesh = meshes.firstOrNull()
                if (mesh != null) {
                    val points = mesh.allPoints.map { point ->
                        Vec3(
                            x = point.position.x.toDouble(),
                            y = point.position.y.toDouble(),
                            z = point.position.z.toDouble(),
                        )
                    }
                    overlayController.onFaceFrame(
                        FaceFrame(
                            points = points,
                            analysisWidth = analysisWidth,
                            analysisHeight = analysisHeight,
                            previewWidth = previewWidth,
                            previewHeight = previewHeight,
                            rotation = rotation,
                            isFrontCamera = isFrontCamera,
                            timestampNanos = imageProxy.imageInfo.timestamp,
                        ),
                    )
                } else {
                    overlayController.onFaceFrame(null)
                }

                maybeEmitMeshEvent(mesh, analysisWidth, analysisHeight, rotation)
            }
            .addOnCompleteListener {
                imageProxy.close()
            }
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

            val triangles = IntArray(mesh.allTriangles.size * 3)
            var triangleIndex = 0
            mesh.allTriangles.forEach { triangle ->
                val points = triangle.allPoints
                triangles[triangleIndex++] = points[0].index
                triangles[triangleIndex++] = points[1].index
                triangles[triangleIndex++] = points[2].index
            }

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

    private fun buildEventPayload(
        points: FloatArray,
        triangles: IntArray,
        analysisWidth: Int,
        analysisHeight: Int,
        rotation: Int,
    ): Map<String, Any> {
        return mapOf(
            "points" to points,
            "triangles" to triangles,
            "imageWidth" to analysisWidth,
            "imageHeight" to analysisHeight,
            "rotation" to rotation,
            "previewWidth" to previewWidth,
            "previewHeight" to previewHeight,
        )
    }
}
