package com.example.maskon

data class CenterCrop(
    val left: Int,
    val top: Int,
    val width: Int,
    val height: Int,
) {
    val right: Int
        get() = left + width

    val bottom: Int
        get() = top + height

    fun normalized(sourceWidth: Int, sourceHeight: Int): NormalizedCrop {
        require(sourceWidth > 0) { "sourceWidth must be positive" }
        require(sourceHeight > 0) { "sourceHeight must be positive" }
        return NormalizedCrop(
            left = left.toFloat() / sourceWidth.toFloat(),
            top = top.toFloat() / sourceHeight.toFloat(),
            right = right.toFloat() / sourceWidth.toFloat(),
            bottom = bottom.toFloat() / sourceHeight.toFloat(),
        )
    }

    fun evenSizedWithin(sourceWidth: Int, sourceHeight: Int): CenterCrop {
        val evenWidth = (width and 1.inv()).coerceAtLeast(2)
        val evenHeight = (height and 1.inv()).coerceAtLeast(2)
        val adjustedLeft = (left + ((width - evenWidth) / 2)).coerceIn(0, sourceWidth - evenWidth)
        val adjustedTop = (top + ((height - evenHeight) / 2)).coerceIn(0, sourceHeight - evenHeight)
        return CenterCrop(
            left = adjustedLeft,
            top = adjustedTop,
            width = evenWidth,
            height = evenHeight,
        )
    }
}

data class NormalizedCrop(
    val left: Float,
    val top: Float,
    val right: Float,
    val bottom: Float,
) {
    companion object {
        val FULL = NormalizedCrop(
            left = 0f,
            top = 0f,
            right = 1f,
            bottom = 1f,
        )
    }
}

object CaptureCrop {
    fun centered(
        width: Int,
        height: Int,
        targetAspectRatio: Double,
    ): CenterCrop {
        require(width > 0) { "width must be positive" }
        require(height > 0) { "height must be positive" }
        require(targetAspectRatio > 0.0) { "targetAspectRatio must be positive" }

        val sourceAspectRatio = width.toDouble() / height.toDouble()
        if (kotlin.math.abs(sourceAspectRatio - targetAspectRatio) < 0.0001) {
            return CenterCrop(left = 0, top = 0, width = width, height = height)
        }

        return if (sourceAspectRatio > targetAspectRatio) {
            val croppedWidth = (height * targetAspectRatio).toInt().coerceIn(1, width)
            val left = ((width - croppedWidth) / 2.0).toInt().coerceIn(0, width - croppedWidth)
            CenterCrop(left = left, top = 0, width = croppedWidth, height = height)
        } else {
            val croppedHeight = (width / targetAspectRatio).toInt().coerceIn(1, height)
            val top = ((height - croppedHeight) / 2.0).toInt().coerceIn(0, height - croppedHeight)
            CenterCrop(left = 0, top = top, width = width, height = croppedHeight)
        }
    }

    fun normalized(
        width: Int,
        height: Int,
        targetAspectRatio: Double,
    ): NormalizedCrop {
        return centered(width, height, targetAspectRatio).normalized(width, height)
    }
}
