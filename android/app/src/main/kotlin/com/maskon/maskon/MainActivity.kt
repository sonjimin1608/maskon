package com.maskon.maskon

import android.util.Log
import io.flutter.embedding.android.FlutterFragmentActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

/**
 * MaskOn MainActivity.
 *
 * - [FlutterFragmentActivity] 로 승격: CameraX 의 LifecycleOwner 와 호환되어
 *   §4.1 [MethodChannelCameraCaptureBridge] 가 ViewLifecycleOwner 를 직접 사용 가능.
 * - [configureFlutterEngine] 에서 maskon_core 의 [MaskonChannels] 에 정의된
 *   채널을 등록한다.
 *
 * 채널 명은 package/maskon_core/lib/src/native_bridge/channels.dart 와 1:1 매칭.
 */
class MainActivity : FlutterFragmentActivity() {

    private val filamentFactory = FilamentPlatformViewFactory()

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val messenger = flutterEngine.dartExecutor.binaryMessenger

        // ── PlatformViews ──────────────────────────────────────────────────
        flutterEngine.platformViewsController.registry.registerViewFactory(
            FilamentRenderer.PLATFORM_VIEW_TYPE,
            filamentFactory,
        )

        // ── Filament method channel — 활성 PlatformView 의 renderer 에 위임 ──
        MethodChannel(messenger, FILAMENT_METHOD).setMethodCallHandler { call, result ->
            val renderer = filamentFactory.activeRenderer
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

        // ── 나머지 채널은 stub (실 구현은 Build A/§4 에서) ───────────────────
        registerStubMethod(messenger, MEDIAPIPE_METHOD)
        registerStubMethod(messenger, CAMERA_CAPTURE_METHOD)
        registerStubEvent(messenger, MEDIAPIPE_BLENDSHAPE_EVENT)
        registerStubEvent(messenger, MEDIAPIPE_HEADPOSE_EVENT)
        registerStubEvent(messenger, FILAMENT_RENDER_EVENT)
    }

    private fun registerStubMethod(messenger: BinaryMessenger, channelName: String) {
        MethodChannel(messenger, channelName).setMethodCallHandler { call, result ->
            Log.w(TAG, "Stub MethodChannel $channelName received '${call.method}' — not implemented")
            result.notImplemented()
        }
    }

    private fun registerStubEvent(messenger: BinaryMessenger, channelName: String) {
        EventChannel(messenger, channelName).setStreamHandler(object : EventChannel.StreamHandler {
            override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                Log.w(TAG, "Stub EventChannel $channelName onListen — no events will be emitted")
            }

            override fun onCancel(arguments: Any?) {
                Log.d(TAG, "Stub EventChannel $channelName onCancel")
            }
        })
    }

    companion object {
        private const val TAG = "MaskonMainActivity"

        // MaskonChannels (Dart side) 와 1:1 매칭.
        private const val FILAMENT_METHOD = "maskon/filament/method"
        private const val MEDIAPIPE_METHOD = "maskon/mediapipe/method"
        private const val CAMERA_CAPTURE_METHOD = "maskon/camera/method"
        private const val MEDIAPIPE_BLENDSHAPE_EVENT = "maskon/mediapipe/blendshape"
        private const val MEDIAPIPE_HEADPOSE_EVENT = "maskon/mediapipe/headpose"
        private const val FILAMENT_RENDER_EVENT = "maskon/filament/render"
    }
}
