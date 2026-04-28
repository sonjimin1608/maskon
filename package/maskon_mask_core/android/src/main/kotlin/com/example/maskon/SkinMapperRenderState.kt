package com.example.maskon

data class RecorderRenderTarget(
    val geometry: ExportGeometry,
) {
    val width: Int
        get() = geometry.outputWidth

    val height: Int
        get() = geometry.outputHeight

    val crop: NormalizedCrop
        get() = geometry.normalizedCrop

    val uvTransform: FloatArray
        get() = geometry.uvTransform()
}

data class SkinMapperRenderState(
    val skinMappingEnabled: Boolean = false,
    val cameraLayerVisible: Boolean = true,
    val recorderTarget: RecorderRenderTarget? = null,
) {
    fun withSkinMapping(enabled: Boolean): SkinMapperRenderState {
        return copy(skinMappingEnabled = enabled)
    }

    fun withCameraLayerVisible(visible: Boolean): SkinMapperRenderState {
        return copy(cameraLayerVisible = visible)
    }

    fun withRecorderTarget(
        geometry: ExportGeometry,
    ): SkinMapperRenderState {
        return copy(
            recorderTarget = RecorderRenderTarget(
                geometry = geometry,
            ),
        )
    }

    fun withoutRecorderTarget(): SkinMapperRenderState {
        return copy(recorderTarget = null)
    }
}
