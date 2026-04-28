package com.example.maskon

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SkinMapperRenderStateTest {
    @Test
    fun `skin mapping enable and disable update state`() {
        val enabled = SkinMapperRenderState().withSkinMapping(true)
        val disabled = enabled.withSkinMapping(false)

        assertTrue(enabled.skinMappingEnabled)
        assertFalse(disabled.skinMappingEnabled)
    }

    @Test
    fun `camera layer visibility toggles independently`() {
        val hidden = SkinMapperRenderState().withCameraLayerVisible(false)
        val visible = hidden.withCameraLayerVisible(true)

        assertFalse(hidden.cameraLayerVisible)
        assertTrue(visible.cameraLayerVisible)
    }

    @Test
    fun `recorder target attach and detach are reflected in state`() {
        val preview = CaptureGeometry.preview(
            sourceWidth = 1440,
            sourceHeight = 1080,
            rotationDegrees = 90,
            isFrontCamera = false,
        )
        val export = CaptureGeometry.recording(
            preview = preview,
            targetAspectRatio = 9.0 / 16.0,
        )

        val attached = SkinMapperRenderState().withRecorderTarget(export)
        val detached = attached.withoutRecorderTarget()

        assertNotNull(attached.recorderTarget)
        assertEquals(export.outputWidth, attached.recorderTarget?.width)
        assertEquals(export.outputHeight, attached.recorderTarget?.height)
        assertEquals(export.normalizedCrop, attached.recorderTarget?.crop)
        assertNull(detached.recorderTarget)
    }
}
