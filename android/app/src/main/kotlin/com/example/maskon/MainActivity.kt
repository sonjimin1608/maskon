package com.example.maskon

import androidx.annotation.NonNull
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private lateinit var cameraSession: CameraSession

    override fun configureFlutterEngine(@NonNull flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        val rigProfile = MaskRigLoader.load(this, MaskChannels.defaultRigAssetPath)
        val overlayController = MaskOverlayController(rigProfile)
        cameraSession = CameraSession(
            activity = this,
            flutterEngine = flutterEngine,
            overlayController = overlayController,
        )

        EventChannel(
            flutterEngine.dartExecutor.binaryMessenger,
            MaskChannels.faceMeshEventChannel,
        ).setStreamHandler(
            object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    cameraSession.setEventSink(events)
                }

                override fun onCancel(arguments: Any?) {
                    cameraSession.setEventSink(null)
                }
            },
        )

        EventChannel(
            flutterEngine.dartExecutor.binaryMessenger,
            MaskChannels.maskDebugEventChannel,
        ).setStreamHandler(
            object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    cameraSession.setMaskDebugSink(events)
                }

                override fun onCancel(arguments: Any?) {
                    cameraSession.setMaskDebugSink(null)
                }
            },
        )

        MethodChannel(
            flutterEngine.dartExecutor.binaryMessenger,
            MaskChannels.cameraMethodChannel,
        ).setMethodCallHandler { call, result ->
            when (call.method) {
                "initCamera" -> {
                    val isFront = call.argument<Boolean>("isFront") ?: true
                    cameraSession.initCamera(isFront, result)
                }
                "disposeCamera" -> {
                    cameraSession.disposeCamera()
                    result.success(null)
                }
                "startVideoRecording" -> cameraSession.startRecording(result)
                "stopVideoRecording" -> cameraSession.stopRecording(result)
                "takePicture" -> {
                    val targetAspectRatio = call.argument<Double>("targetAspectRatio")
                    if (targetAspectRatio == null || targetAspectRatio <= 0.0) {
                        result.error("CAPTURE_ERROR", "A valid targetAspectRatio is required", null)
                    } else {
                        cameraSession.takePicture(targetAspectRatio, result)
                    }
                }
                "setDebugMeshEnabled" -> {
                    val enabled = call.argument<Boolean>("enabled") ?: false
                    cameraSession.setDebugMeshEnabled(enabled)
                    result.success(null)
                }
                "setMaskDebugOptions" -> {
                    @Suppress("UNCHECKED_CAST")
                    cameraSession.setMaskDebugOptions(call.arguments as? Map<*, *>)
                    result.success(null)
                }
                "updateSkinTargetColor" -> {
                    val r = call.argument<Double>("r")?.toFloat() ?: 1.0f
                    val g = call.argument<Double>("g")?.toFloat() ?: 1.0f
                    val b = call.argument<Double>("b")?.toFloat() ?: 1.0f
                    cameraSession.updateSkinTargetColor(r, g, b)
                    result.success(null)
                }
                "disableSkinMapping" -> {
                    cameraSession.disableSkinMapping()
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
    }

    override fun onDestroy() {
        if (::cameraSession.isInitialized) {
            cameraSession.release()
        }
        super.onDestroy()
    }
}
