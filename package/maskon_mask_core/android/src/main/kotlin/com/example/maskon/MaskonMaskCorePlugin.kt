package com.example.maskon

import android.app.Activity
import androidx.annotation.NonNull
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.plugins.FlutterPlugin
import io.flutter.embedding.engine.plugins.activity.ActivityAware
import io.flutter.embedding.engine.plugins.activity.ActivityPluginBinding
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

class MaskonMaskCorePlugin : FlutterPlugin, ActivityAware {
    private var engineBinding: FlutterPlugin.FlutterPluginBinding? = null
    private var activityBinding: ActivityPluginBinding? = null
    private var cameraSession: CameraSession? = null
    private var cameraChannel: MethodChannel? = null
    private var faceMeshChannel: EventChannel? = null
    private var maskDebugChannel: EventChannel? = null
    private var faceMeshSink: EventChannel.EventSink? = null
    private var maskDebugSink: EventChannel.EventSink? = null

    override fun onAttachedToEngine(@NonNull binding: FlutterPlugin.FlutterPluginBinding) {
        engineBinding = binding

        faceMeshChannel = EventChannel(
            binding.binaryMessenger,
            MaskChannels.faceMeshEventChannel,
        ).also { channel ->
            channel.setStreamHandler(
                object : EventChannel.StreamHandler {
                    override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                        faceMeshSink = events
                        cameraSession?.setEventSink(events)
                    }

                    override fun onCancel(arguments: Any?) {
                        faceMeshSink = null
                        cameraSession?.setEventSink(null)
                    }
                },
            )
        }

        maskDebugChannel = EventChannel(
            binding.binaryMessenger,
            MaskChannels.maskDebugEventChannel,
        ).also { channel ->
            channel.setStreamHandler(
                object : EventChannel.StreamHandler {
                    override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                        maskDebugSink = events
                        cameraSession?.setMaskDebugSink(events)
                    }

                    override fun onCancel(arguments: Any?) {
                        maskDebugSink = null
                        cameraSession?.setMaskDebugSink(null)
                    }
                },
            )
        }

        cameraChannel = MethodChannel(
            binding.binaryMessenger,
            MaskChannels.cameraMethodChannel,
        ).also { channel ->
            channel.setMethodCallHandler { call, result ->
                val session = try {
                    ensureSession()
                } catch (exception: Exception) {
                    result.error(
                        "MASK_CORE_INIT_ERROR",
                        exception.message ?: "Failed to initialize mask camera backend.",
                        null,
                    )
                    return@setMethodCallHandler
                }
                if (session == null) {
                    result.error(
                        "MASK_CORE_NOT_ATTACHED",
                        "Mask camera backend is not attached to an Android activity.",
                        null,
                    )
                    return@setMethodCallHandler
                }

                when (call.method) {
                    "initCamera" -> {
                        val isFront = call.argument<Boolean>("isFront") ?: true
                        session.initCamera(isFront, result)
                    }
                    "disposeCamera" -> {
                        session.disposeCamera()
                        result.success(null)
                    }
                    "startVideoRecording" -> {
                        val targetAspectRatio = call.argument<Double>("targetAspectRatio")
                        if (targetAspectRatio == null || targetAspectRatio <= 0.0) {
                            result.error(
                                "VIDEO_RECORDING_ERROR",
                                "A valid targetAspectRatio is required",
                                null,
                            )
                        } else {
                            session.startRecording(targetAspectRatio, result)
                        }
                    }
                    "stopVideoRecording" -> session.stopRecording(result)
                    "takePicture" -> {
                        val targetAspectRatio = call.argument<Double>("targetAspectRatio")
                        if (targetAspectRatio == null || targetAspectRatio <= 0.0) {
                            result.error(
                                "CAPTURE_ERROR",
                                "A valid targetAspectRatio is required",
                                null,
                            )
                        } else {
                            session.takePicture(targetAspectRatio, result)
                        }
                    }
                    "setDebugMeshEnabled" -> {
                        val enabled = call.argument<Boolean>("enabled") ?: false
                        session.setDebugMeshEnabled(enabled)
                        result.success(null)
                    }
                    "setMaskDebugOptions" -> {
                        @Suppress("UNCHECKED_CAST")
                        session.setMaskDebugOptions(call.arguments as? Map<*, *>)
                        result.success(null)
                    }
                    "enableSkinMapping" -> {
                        session.enableSkinMapping()
                        result.success(null)
                    }
                    "disableSkinMapping" -> {
                        session.disableSkinMapping()
                        result.success(null)
                    }
                    else -> result.notImplemented()
                }
            }
        }
    }

    override fun onDetachedFromEngine(@NonNull binding: FlutterPlugin.FlutterPluginBinding) {
        releaseSession()
        cameraChannel?.setMethodCallHandler(null)
        faceMeshChannel?.setStreamHandler(null)
        maskDebugChannel?.setStreamHandler(null)
        cameraChannel = null
        faceMeshChannel = null
        maskDebugChannel = null
        engineBinding = null
    }

    override fun onAttachedToActivity(binding: ActivityPluginBinding) {
        activityBinding = binding
    }

    override fun onDetachedFromActivityForConfigChanges() {
        detachActivity()
    }

    override fun onReattachedToActivityForConfigChanges(binding: ActivityPluginBinding) {
        activityBinding = binding
    }

    override fun onDetachedFromActivity() {
        detachActivity()
    }

    private fun ensureSession(): CameraSession? {
        cameraSession?.let { return it }
        val binding = engineBinding ?: return null
        val activity = activityBinding?.activity ?: return null
        return createSession(activity, binding).also { session ->
            cameraSession = session
            session.setEventSink(faceMeshSink)
            session.setMaskDebugSink(maskDebugSink)
        }
    }

    private fun createSession(
        activity: Activity,
        binding: FlutterPlugin.FlutterPluginBinding,
    ): CameraSession {
        val flutterActivity = activity as? FlutterActivity
            ?: throw IllegalStateException("Mask camera backend requires FlutterActivity.")
        val rigProfile = MaskRigLoader.load(activity, MaskChannels.defaultRigAssetPath)
        val overlayController = MaskOverlayController(rigProfile)
        return CameraSession(
            activity = flutterActivity,
            flutterEngine = binding.flutterEngine,
            overlayController = overlayController,
        )
    }

    private fun detachActivity() {
        releaseSession()
        activityBinding = null
    }

    private fun releaseSession() {
        cameraSession?.release()
        cameraSession = null
    }
}
