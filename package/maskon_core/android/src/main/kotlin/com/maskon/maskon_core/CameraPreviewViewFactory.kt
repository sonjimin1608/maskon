package com.maskon.maskon_core

import android.content.Context
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.StandardMessageCodec
import io.flutter.plugin.platform.PlatformView
import io.flutter.plugin.platform.PlatformViewFactory

/**
 * Track A CameraPreviewView 팩토리.
 *
 * MainActivity 의 configureFlutterEngine 안에서 한 번만 등록되며,
 * 이후 Flutter 쪽에서 AndroidView(viewType: 'maskon.camera.preview') 가
 * 요청될 때마다 본 팩토리의 create() 가 호출돼 새 PlatformView 인스턴스가
 * 생성된다.
 *
 * creationParams 는 StandardMessageCodec 으로 디코딩된 Map<String, Any?> 형태.
 * Flutter 쪽에서 { 'cameraFacing': 'front' | 'back' } 형태로 전달.
 */
class CameraPreviewViewFactory(
    private val messenger: BinaryMessenger,
) : PlatformViewFactory(StandardMessageCodec.INSTANCE) {

    override fun create(context: Context, viewId: Int, args: Any?): PlatformView {
        @Suppress("UNCHECKED_CAST")
        val params = args as? Map<String, Any?>
        return CameraPreviewView(context, messenger, viewId, params)
    }
}
