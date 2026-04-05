package com.example.maskon

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.view.Surface
import androidx.annotation.NonNull
import androidx.camera.core.*
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.video.*
import androidx.core.content.ContextCompat
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel
import io.flutter.view.TextureRegistry
import java.io.File
import java.util.concurrent.Executors
import com.google.common.util.concurrent.ListenableFuture
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.facemesh.FaceMeshDetection
import com.google.mlkit.vision.facemesh.FaceMeshDetectorOptions

class MainActivity: FlutterActivity() {
    private val METHOD_CHANNEL = "maskon/camera"
    private val EVENT_CHANNEL = "maskon/faceMesh"

    private var cameraProvider: ProcessCameraProvider? = null
    private val executor = Executors.newSingleThreadExecutor()
    private var surfaceEntry: TextureRegistry.SurfaceTextureEntry? = null
    
    private var eventSink: EventChannel.EventSink? = null
    private var videoCapture: VideoCapture<Recorder>? = null
    private var activeRecording: Recording? = null
    private var imageCapture: ImageCapture? = null

    override fun configureFlutterEngine(@NonNull flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        EventChannel(flutterEngine.dartExecutor.binaryMessenger, EVENT_CHANNEL).setStreamHandler(
            object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    eventSink = events
                }
                override fun onCancel(arguments: Any?) {
                    eventSink = null
                }
            }
        )

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, METHOD_CHANNEL).setMethodCallHandler { call, result ->
            when (call.method) {
                "initCamera" -> {
                    val isFront = call.argument<Boolean>("isFront") ?: true
                    initCamera(flutterEngine, isFront, result)
                }
                "disposeCamera" -> {
                    cameraProvider?.unbindAll()
                    surfaceEntry?.release()
                    activeRecording?.stop()
                    result.success(null)
                }
                "startVideoRecording" -> {
                    startRecording(result)
                }
                "stopVideoRecording" -> {
                    stopRecording(result)
                }
                "takePicture" -> {
                    takePicture(result)
                }
                else -> result.notImplemented()
            }
        }
    }

    private fun initCamera(flutterEngine: FlutterEngine, isFront: Boolean, result: MethodChannel.Result) {
        val cameraProviderFuture: ListenableFuture<ProcessCameraProvider> = ProcessCameraProvider.getInstance(this)
        cameraProviderFuture.addListener({
            val provider: ProcessCameraProvider = cameraProviderFuture.get()
            cameraProvider = provider
            provider.unbindAll()

            surfaceEntry = flutterEngine.renderer.createSurfaceTexture()

            // 1. Preview
            val preview = Preview.Builder().build()
            preview.setSurfaceProvider { request ->
                val surfaceTexture = surfaceEntry!!.surfaceTexture()
                surfaceTexture.setDefaultBufferSize(request.resolution.width, request.resolution.height)
                val surface = Surface(surfaceTexture)
                request.provideSurface(surface, ContextCompat.getMainExecutor(this)) { }
            }

            // 2. ImageAnalysis (Face Mesh)
            val imageAnalysis = ImageAnalysis.Builder()
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()

            val options = FaceMeshDetectorOptions.Builder()
                .setUseCase(FaceMeshDetectorOptions.FACE_MESH)
                .build()
            val detector = FaceMeshDetection.getClient(options)

            imageAnalysis.setAnalyzer(executor) { imageProxy ->
                @androidx.camera.core.ExperimentalGetImage
                val mediaImage = imageProxy.image
                if (mediaImage != null) {
                    val image = InputImage.fromMediaImage(mediaImage, imageProxy.imageInfo.rotationDegrees)
                    detector.process(image)
                        .addOnSuccessListener { meshes ->
                            if (meshes.isNotEmpty()) {
                                val face = meshes[0]
                                val coords = FloatArray(face.allPoints.size * 3)
                                var i = 0
                                for (point in face.allPoints) {
                                    coords[i++] = point.position.x
                                    coords[i++] = point.position.y
                                    coords[i++] = point.position.z 
                                }
                                
                                val triArray = IntArray(face.allTriangles.size * 3)
                                var t = 0
                                for (tri in face.allTriangles) {
                                    val pts = tri.allPoints
                                    triArray[t++] = pts[0].index
                                    triArray[t++] = pts[1].index
                                    triArray[t++] = pts[2].index
                                }
                                
                                runOnUiThread {
                                    eventSink?.success(mapOf(
                                        "points" to coords, 
                                        "triangles" to triArray,
                                        "imageWidth" to mediaImage.width, 
                                        "imageHeight" to mediaImage.height, 
                                        "rotation" to imageProxy.imageInfo.rotationDegrees
                                    ))
                                }
                            } else {
                                runOnUiThread { eventSink?.success(null) }
                            }
                        }
                        .addOnCompleteListener {
                            imageProxy.close()
                        }
                } else {
                    imageProxy.close()
                }
            }

            // 3. ImageCapture
            imageCapture = ImageCapture.Builder().build()

            // 4. VideoCapture
            val recorder = Recorder.Builder()
                .setQualitySelector(QualitySelector.from(Quality.HD))
                .build()
            videoCapture = VideoCapture.withOutput(recorder)

            val cameraSelector = if (isFront) CameraSelector.DEFAULT_FRONT_CAMERA else CameraSelector.DEFAULT_BACK_CAMERA

            try {
                // Not all devices support 4 concurrent usecases. We bind Preview, Analysis, and VideoCapture.
                // ImageCapture will replace VideoCapture if needed dynamically, but usually 3 is fine.
                cameraProvider?.bindToLifecycle(this, cameraSelector, preview, imageAnalysis, videoCapture)
                result.success(surfaceEntry!!.id())
            } catch (e: Exception) {
                result.error("CAMERA_ERROR", "Binding failed", e.message)
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun startRecording(result: MethodChannel.Result) {
        val file = File(cacheDir, "recorded_video_${System.currentTimeMillis()}.mp4")
        val outputOptions = FileOutputOptions.Builder(file).build()

        val p1 = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        var pending = videoCapture?.output?.prepareRecording(this, outputOptions)
        if (p1) {
            pending = pending?.withAudioEnabled()
        }

        activeRecording = pending?.start(ContextCompat.getMainExecutor(this)) { event ->
            if (event is VideoRecordEvent.Finalize) {
                if (!event.hasError()) {
                    // done
                }
            }
        }
        result.success(file.absolutePath)
    }

    private fun stopRecording(result: MethodChannel.Result) {
        activeRecording?.stop()
        activeRecording = null
        result.success(null)
    }

    private fun takePicture(result: MethodChannel.Result) {
        val file = File(cacheDir, "captured_image_${System.currentTimeMillis()}.jpg")
        val outputOptions = ImageCapture.OutputFileOptions.Builder(file).build()

        imageCapture?.takePicture(
            outputOptions, 
            ContextCompat.getMainExecutor(this), 
            object : ImageCapture.OnImageSavedCallback {
                override fun onImageSaved(outputFileResults: ImageCapture.OutputFileResults) {
                    result.success(file.absolutePath)
                }
                override fun onError(exception: ImageCaptureException) {
                    result.error("CAPTURE_ERROR", "Failed to take picture", exception.message)
                }
            }
        )
    }
}
