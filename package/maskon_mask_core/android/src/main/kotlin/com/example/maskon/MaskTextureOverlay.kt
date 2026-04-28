package com.example.maskon

import android.content.Context
import android.view.Surface

class MaskTextureOverlay(
    context: Context,
    private val overlayController: MaskOverlayController,
    maskAssetPath: String,
    outputSurface: Surface,
) {
    private val renderer = MaskRenderer(
        context = context,
        maskAssetPath = maskAssetPath,
        rigProfile = overlayController.rigProfile,
    )
    private val surface: Surface = outputSurface
    var bufferWidth: Int = 1
        private set
    var bufferHeight: Int = 1
        private set

    init {
        renderer.attachSurface(surface, 1, 1)
        overlayController.attach(renderer)
    }

    fun setBufferSize(width: Int, height: Int) {
        if (width <= 0 || height <= 0) return
        bufferWidth = width
        bufferHeight = height
        renderer.updateSurfaceSize(width, height)
    }

    fun release() {
        overlayController.detach(renderer)
        renderer.detachSurface()
        bufferWidth = 1
        bufferHeight = 1
        renderer.release()
    }
}
