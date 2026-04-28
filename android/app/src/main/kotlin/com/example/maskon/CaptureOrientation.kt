package com.example.maskon

data class UprightCapture(
    val width: Int,
    val height: Int,
    val rotationDegrees: Int,
)

object CaptureOrientation {
    fun upright(
        width: Int,
        height: Int,
        rotationDegrees: Int,
    ): UprightCapture {
        require(width > 0) { "width must be positive" }
        require(height > 0) { "height must be positive" }

        val normalizedRotation = normalizeRotation(rotationDegrees)
        return if (normalizedRotation == 90 || normalizedRotation == 270) {
            UprightCapture(
                width = height,
                height = width,
                rotationDegrees = normalizedRotation,
            )
        } else {
            UprightCapture(
                width = width,
                height = height,
                rotationDegrees = normalizedRotation,
            )
        }
    }

    fun normalizeRotation(rotationDegrees: Int): Int {
        val normalizedRotation = ((rotationDegrees % 360) + 360) % 360
        require(normalizedRotation % 90 == 0) { "rotationDegrees must be a multiple of 90" }
        return normalizedRotation
    }
}
