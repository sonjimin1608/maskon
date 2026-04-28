package com.example.maskon

internal object MaskOverlayAlpha {
    const val SMOOTH_EDGE_START = 0.0
    const val OPAQUE_ALPHA_BY = 0.12

    fun resolve(sampleAlpha: Double): Double {
        if (sampleAlpha <= SMOOTH_EDGE_START) {
            return 0.0
        }
        if (sampleAlpha >= OPAQUE_ALPHA_BY) {
            return 1.0
        }
        val t = ((sampleAlpha - SMOOTH_EDGE_START) / (OPAQUE_ALPHA_BY - SMOOTH_EDGE_START))
            .coerceIn(0.0, 1.0)
        return t * t * (3.0 - (2.0 * t))
    }
}
