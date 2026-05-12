package com.maskon.maskon_core

import android.util.Log
import io.flutter.embedding.engine.plugins.FlutterPlugin
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

class MaskonCorePlugin : FlutterPlugin {
    private var filamentFactory: FilamentPlatformViewFactory? = null
    private var filamentMethodChannel: MethodChannel? = null
    private var facePatchBundleChannel: MethodChannel? = null
    private val stubMethodChannels = mutableListOf<MethodChannel>()
    private val stubEventChannels = mutableListOf<EventChannel>()

    override fun onAttachedToEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        val messenger = binding.binaryMessenger
        val factory = FilamentPlatformViewFactory()
        filamentFactory = factory

        binding.platformViewRegistry.registerViewFactory(
            FilamentRenderer.PLATFORM_VIEW_TYPE,
            factory,
        )
        binding.platformViewRegistry.registerViewFactory(
            CameraPreviewView.VIEW_TYPE_ID,
            CameraPreviewViewFactory(messenger),
        )

        filamentMethodChannel = MethodChannel(messenger, FILAMENT_METHOD).apply {
            setMethodCallHandler { call, result ->
                val renderer = factory.activeRenderer
                if (renderer == null) {
                    Log.w(TAG, "Filament '${call.method}' called but no active PlatformView")
                    result.error(
                        "NO_RENDERER",
                        "Filament PlatformView is not currently mounted",
                        null,
                    )
                    return@setMethodCallHandler
                }
                renderer.handleMethodCall(call, result)
            }
        }

        val facePatchBundleBridge = FacePatchBundleBridge(binding.applicationContext)
        facePatchBundleChannel = MethodChannel(messenger, FACE_PATCH_BUNDLE_METHOD).apply {
            setMethodCallHandler(facePatchBundleBridge::handleMethodCall)
        }

        registerStubMethod(messenger, MEDIAPIPE_METHOD)
        registerStubMethod(messenger, CAMERA_CAPTURE_METHOD)
        registerStubEvent(messenger, MEDIAPIPE_BLENDSHAPE_EVENT)
        registerStubEvent(messenger, MEDIAPIPE_HEADPOSE_EVENT)
        registerStubEvent(messenger, FILAMENT_RENDER_EVENT)
    }

    override fun onDetachedFromEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        filamentMethodChannel?.setMethodCallHandler(null)
        filamentMethodChannel = null
        facePatchBundleChannel?.setMethodCallHandler(null)
        facePatchBundleChannel = null
        for (channel in stubMethodChannels) {
            channel.setMethodCallHandler(null)
        }
        stubMethodChannels.clear()
        for (channel in stubEventChannels) {
            channel.setStreamHandler(null)
        }
        stubEventChannels.clear()
        filamentFactory = null
    }

    private fun registerStubMethod(messenger: BinaryMessenger, channelName: String) {
        MethodChannel(messenger, channelName).also { channel ->
            channel.setMethodCallHandler { call, result ->
                Log.w(TAG, "Stub MethodChannel $channelName received '${call.method}' - not implemented")
                result.notImplemented()
            }
            stubMethodChannels.add(channel)
        }
    }

    private fun registerStubEvent(messenger: BinaryMessenger, channelName: String) {
        EventChannel(messenger, channelName).also { channel ->
            channel.setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    Log.w(TAG, "Stub EventChannel $channelName onListen - no events will be emitted")
                }

                override fun onCancel(arguments: Any?) {
                    Log.d(TAG, "Stub EventChannel $channelName onCancel")
                }
            })
            stubEventChannels.add(channel)
        }
    }

    companion object {
        private const val TAG = "MaskonCorePlugin"
        private const val FILAMENT_METHOD = "maskon/filament/method"
        private const val FACE_PATCH_BUNDLE_METHOD = "maskon/face_patch_bundle/method"
        private const val MEDIAPIPE_METHOD = "maskon/mediapipe/method"
        private const val CAMERA_CAPTURE_METHOD = "maskon/camera/method"
        private const val MEDIAPIPE_BLENDSHAPE_EVENT = "maskon/mediapipe/blendshape"
        private const val MEDIAPIPE_HEADPOSE_EVENT = "maskon/mediapipe/headpose"
        private const val FILAMENT_RENDER_EVENT = "maskon/filament/render"
    }
}
