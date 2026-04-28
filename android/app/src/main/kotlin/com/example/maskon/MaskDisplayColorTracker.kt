package com.example.maskon

internal object MaskDisplayColorTracker {
    const val maskAlphaThreshold = 0.60
    const val previousColorWeight = 0.85
    const val candidateColorWeight = 0.15

    fun representativeColor(
        samples: List<RgbaColor>,
        alphaThreshold: Double = maskAlphaThreshold,
    ): Vec3? {
        val opaqueSamples = samples.filter { (it.a / 255.0) > alphaThreshold }
        if (opaqueSamples.isEmpty()) {
            return null
        }

        fun median(values: List<Int>): Int {
            val sorted = values.sorted()
            return sorted[sorted.size / 2]
        }

        return Vec3(
            x = median(opaqueSamples.map { it.r }) / 255.0,
            y = median(opaqueSamples.map { it.g }) / 255.0,
            z = median(opaqueSamples.map { it.b }) / 255.0,
        )
    }

    fun resolveColor(
        samples: List<RgbaColor>,
        previousColor: Vec3?,
        fallbackColor: Vec3,
        alphaThreshold: Double = maskAlphaThreshold,
        previousWeight: Double = previousColorWeight,
        candidateWeight: Double = candidateColorWeight,
    ): Vec3 {
        val candidateColor = representativeColor(samples, alphaThreshold)
        return trackedColor(
            candidateColor = candidateColor,
            previousColor = previousColor,
            fallbackColor = fallbackColor,
            previousWeight = previousWeight,
            candidateWeight = candidateWeight,
        ) ?: fallbackColor
    }

    fun trackedColor(
        samples: List<RgbaColor>,
        previousColor: Vec3?,
        alphaThreshold: Double = maskAlphaThreshold,
        previousWeight: Double = previousColorWeight,
        candidateWeight: Double = candidateColorWeight,
    ): Vec3? {
        val candidateColor = representativeColor(samples, alphaThreshold)
        return trackedColor(
            candidateColor = candidateColor,
            previousColor = previousColor,
            fallbackColor = null,
            previousWeight = previousWeight,
            candidateWeight = candidateWeight,
        )
    }

    private fun trackedColor(
        candidateColor: Vec3?,
        previousColor: Vec3?,
        fallbackColor: Vec3?,
        previousWeight: Double,
        candidateWeight: Double,
    ): Vec3? {
        return when {
            candidateColor != null && previousColor != null -> blend(
                previousColor = previousColor,
                candidateColor = candidateColor,
                previousWeight = previousWeight,
                candidateWeight = candidateWeight,
            )
            candidateColor != null -> candidateColor
            previousColor != null -> previousColor
            else -> fallbackColor
        }
    }

    private fun blend(
        previousColor: Vec3,
        candidateColor: Vec3,
        previousWeight: Double,
        candidateWeight: Double,
    ): Vec3 {
        return Vec3(
            x = ((previousColor.x * previousWeight) + (candidateColor.x * candidateWeight)).coerceIn(0.0, 1.0),
            y = ((previousColor.y * previousWeight) + (candidateColor.y * candidateWeight)).coerceIn(0.0, 1.0),
            z = ((previousColor.z * previousWeight) + (candidateColor.z * candidateWeight)).coerceIn(0.0, 1.0),
        )
    }
}
