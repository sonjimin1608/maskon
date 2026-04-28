package com.example.maskon

data class PreviewGeometry(
    val sourceWidth: Int,
    val sourceHeight: Int,
    val displayWidth: Int,
    val displayHeight: Int,
    val rotationDegrees: Int,
    val isMirrored: Boolean,
) {
    init {
        require(sourceWidth > 0) { "sourceWidth must be positive" }
        require(sourceHeight > 0) { "sourceHeight must be positive" }
        require(displayWidth > 0) { "displayWidth must be positive" }
        require(displayHeight > 0) { "displayHeight must be positive" }
    }

    val bufferWidth: Int
        get() = sourceWidth

    val bufferHeight: Int
        get() = sourceHeight
}

data class ExportGeometry(
    val preview: PreviewGeometry,
    val crop: CenterCrop,
) {
    init {
        require(crop.left >= 0) { "crop.left must be non-negative" }
        require(crop.top >= 0) { "crop.top must be non-negative" }
        require(crop.right <= preview.displayWidth) { "crop.right exceeds display width" }
        require(crop.bottom <= preview.displayHeight) { "crop.bottom exceeds display height" }
    }

    val outputWidth: Int
        get() = crop.width

    val outputHeight: Int
        get() = crop.height

    val normalizedCrop: NormalizedCrop
        get() = crop.normalized(preview.displayWidth, preview.displayHeight)

    fun uvTransform(): FloatArray {
        return CaptureGeometry.uvTransform(preview, crop)
    }
}

object CaptureGeometry {
    fun preview(
        sourceWidth: Int,
        sourceHeight: Int,
        rotationDegrees: Int,
        isFrontCamera: Boolean,
    ): PreviewGeometry {
        val upright = CaptureOrientation.upright(
            width = sourceWidth,
            height = sourceHeight,
            rotationDegrees = rotationDegrees,
        )
        return PreviewGeometry(
            sourceWidth = sourceWidth,
            sourceHeight = sourceHeight,
            displayWidth = upright.width,
            displayHeight = upright.height,
            rotationDegrees = upright.rotationDegrees,
            isMirrored = isFrontCamera,
        )
    }

    fun export(
        sourceWidth: Int,
        sourceHeight: Int,
        rotationDegrees: Int,
        isFrontCamera: Boolean,
        targetAspectRatio: Double,
        evenDimensions: Boolean = false,
    ): ExportGeometry {
        val preview = preview(
            sourceWidth = sourceWidth,
            sourceHeight = sourceHeight,
            rotationDegrees = rotationDegrees,
            isFrontCamera = isFrontCamera,
        )
        val centeredCrop = CaptureCrop.centered(
            width = preview.displayWidth,
            height = preview.displayHeight,
            targetAspectRatio = targetAspectRatio,
        )
        val crop = if (evenDimensions) {
            centeredCrop.evenSizedWithin(preview.displayWidth, preview.displayHeight)
        } else {
            centeredCrop
        }
        return ExportGeometry(
            preview = preview,
            crop = crop,
        )
    }

    fun still(
        preview: PreviewGeometry,
        targetAspectRatio: Double,
    ): ExportGeometry {
        return ExportGeometry(
            preview = preview,
            crop = CaptureCrop.centered(
                width = preview.displayWidth,
                height = preview.displayHeight,
                targetAspectRatio = targetAspectRatio,
            ),
        )
    }

    fun recording(
        preview: PreviewGeometry,
        targetAspectRatio: Double,
    ): ExportGeometry {
        return ExportGeometry(
            preview = preview,
            crop = CaptureCrop.centered(
                width = preview.displayWidth,
                height = preview.displayHeight,
                targetAspectRatio = targetAspectRatio,
            ).evenSizedWithin(preview.displayWidth, preview.displayHeight),
        )
    }

    fun uvTransform(
        preview: PreviewGeometry,
        crop: CenterCrop,
    ): FloatArray {
        val normalizedCrop = crop.normalized(preview.displayWidth, preview.displayHeight)
        val width = normalizedCrop.right - normalizedCrop.left
        val height = normalizedCrop.bottom - normalizedCrop.top
        val left = normalizedCrop.left
        val top = normalizedCrop.top

        // The compositor texture is already rendered in upright preview/display
        // space. Export should therefore only crop that display-space texture,
        // not rotate it again from the raw camera buffer orientation.
        val rowMajor = floatArrayOf(
            width, 0f, left,
            0f, height, top,
            0f, 0f, 1f,
        )

        return floatArrayOf(
            rowMajor[0],
            rowMajor[3],
            rowMajor[6],
            rowMajor[1],
            rowMajor[4],
            rowMajor[7],
            rowMajor[2],
            rowMajor[5],
            rowMajor[8],
        )
    }

    fun mapUvPoint(
        transform: FloatArray,
        u: Float,
        v: Float,
    ): Pair<Float, Float> {
        require(transform.size == 9) { "transform must be a 3x3 matrix" }
        val mappedU = (transform[0] * u) + (transform[3] * v) + transform[6]
        val mappedV = (transform[1] * u) + (transform[4] * v) + transform[7]
        return mappedU to mappedV
    }
}
