package com.maskon.maskon_core

import android.util.Log
import io.flutter.embedding.engine.plugins.FlutterPlugin
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

class MaskonCorePlugin : FlutterPlugin {
    private var facePatchBundleChannel: MethodChannel? = null
    private val stubMethodChannels = mutableListOf<MethodChannel>()
    private val stubEventChannels = mutableListOf<EventChannel>()

    override fun onAttachedToEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        val messenger = binding.binaryMessenger

        binding.platformViewRegistry.registerViewFactory(
            CameraPreviewView.VIEW_TYPE_ID,
            CameraPreviewViewFactory(messenger),
        )

        val facePatchBundleBridge = FacePatchBundleBridge(binding.applicationContext)
        facePatchBundleChannel = MethodChannel(messenger, FACE_PATCH_BUNDLE_METHOD).apply {
            setMethodCallHandler(facePatchBundleBridge::handleMethodCall)
        }

        registerStubMethod(messenger, MEDIAPIPE_METHOD)
        registerStubMethod(messenger, CAMERA_CAPTURE_METHOD)
        registerStubEvent(messenger, MEDIAPIPE_BLENDSHAPE_EVENT)
        registerStubEvent(messenger, MEDIAPIPE_HEADPOSE_EVENT)
    }

    override fun onDetachedFromEngine(binding: FlutterPlugin.FlutterPluginBinding) {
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
        private const val FACE_PATCH_BUNDLE_METHOD = "maskon/face_patch_bundle/method"
        private const val MEDIAPIPE_METHOD = "maskon/mediapipe/method"
        private const val CAMERA_CAPTURE_METHOD = "maskon/camera/method"
        private const val MEDIAPIPE_BLENDSHAPE_EVENT = "maskon/mediapipe/blendshape"
        private const val MEDIAPIPE_HEADPOSE_EVENT = "maskon/mediapipe/headpose"
    }
}
