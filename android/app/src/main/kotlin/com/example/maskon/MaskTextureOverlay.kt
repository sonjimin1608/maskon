package com.example.maskon

import android.content.Context
import android.view.Surface
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.view.TextureRegistry

class MaskTextureOverlay(
    context: Context,
    flutterEngine: FlutterEngine,
    private val overlayController: MaskOverlayController,
    maskAssetPath: String,
) {
    private val surfaceEntry: TextureRegistry.SurfaceTextureEntry =
        flutterEngine.renderer.createSurfaceTexture()
    private val renderer = MaskRenderer(
        context = context,
        maskAssetPath = maskAssetPath,
        rigProfile = overlayController.rigProfile,
    )
    private var surface: Surface? = null

    val textureId: Long = surfaceEntry.id()

    init {
        surfaceEntry.surfaceTexture().setDefaultBufferSize(1, 1)
        surface = Surface(surfaceEntry.surfaceTexture())
        renderer.attachSurface(surface!!, 1, 1)
        overlayController.attach(renderer)
    }

    fun setBufferSize(width: Int, height: Int) {
        if (width <= 0 || height <= 0) return
        surfaceEntry.surfaceTexture().setDefaultBufferSize(width, height)
        renderer.updateSurfaceSize(width, height)
    }

    fun release() {
        overlayController.detach(renderer)
        renderer.detachSurface()
        surface?.release()
        surface = null
        renderer.release()
        surfaceEntry.release()
    }
}
