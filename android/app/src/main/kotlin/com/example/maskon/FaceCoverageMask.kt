package com.example.maskon

import java.nio.ByteBuffer
import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

data class FaceCoverageMask(
    val width: Int,
    val height: Int,
    val pixels: ByteArray,
) {
    fun toDirectBuffer(): ByteBuffer {
        return ByteBuffer.allocateDirect(pixels.size).apply {
            put(pixels)
            flip()
        }
    }

    operator fun get(x: Int, y: Int): Int {
        return pixels[(y * width) + x].toInt() and 0xFF
    }
}

object FaceCoverageMaskRasterizer {
    private const val MIN_OUTPUT_DIMENSION = 128
    private const val OUTPUT_DIVISOR = 4

    fun recommendedWidth(previewWidth: Int): Int {
        return max(MIN_OUTPUT_DIMENSION, previewWidth / OUTPUT_DIVISOR)
    }

    fun recommendedHeight(previewHeight: Int): Int {
        return max(MIN_OUTPUT_DIMENSION, previewHeight / OUTPUT_DIVISOR)
    }

    fun build(
        frame: FaceFrame,
        triangleIndices: IntArray,
        outputWidth: Int = recommendedWidth(frame.previewWidth),
        outputHeight: Int = recommendedHeight(frame.previewHeight),
    ): FaceCoverageMask? {
        if (outputWidth <= 0 || outputHeight <= 0 || triangleIndices.isEmpty()) {
            return null
        }

        val projectedPoints = frame.points.map { point ->
            val normalizedPoint = normalizeFacePoint(point, frame)
            val overlayPoint = projectOverlayPoint(
                worldPoint = normalizedPoint,
                mirrorX = frame.isFrontCamera,
            )
            TexturePoint(
                x = overlayPoint.x.coerceIn(0.0, 1.0),
                y = (1.0 - overlayPoint.y).coerceIn(0.0, 1.0),
            )
        }

        val pixels = ByteArray(outputWidth * outputHeight)
        var hasCoverage = false
        for (index in triangleIndices.indices step 3) {
            if (index + 2 >= triangleIndices.size) break
            val p0 = projectedPoints.getOrNull(triangleIndices[index]) ?: continue
            val p1 = projectedPoints.getOrNull(triangleIndices[index + 1]) ?: continue
            val p2 = projectedPoints.getOrNull(triangleIndices[index + 2]) ?: continue
            hasCoverage = rasterizeTriangle(
                pixels = pixels,
                width = outputWidth,
                height = outputHeight,
                p0 = p0,
                p1 = p1,
                p2 = p2,
            ) || hasCoverage
        }

        return if (hasCoverage) {
            FaceCoverageMask(
                width = outputWidth,
                height = outputHeight,
                pixels = pixels,
            )
        } else {
            null
        }
    }

    private fun rasterizeTriangle(
        pixels: ByteArray,
        width: Int,
        height: Int,
        p0: TexturePoint,
        p1: TexturePoint,
        p2: TexturePoint,
    ): Boolean {
        val x0 = p0.x * (width - 1)
        val y0 = p0.y * (height - 1)
        val x1 = p1.x * (width - 1)
        val y1 = p1.y * (height - 1)
        val x2 = p2.x * (width - 1)
        val y2 = p2.y * (height - 1)

        val area = edge(x0, y0, x1, y1, x2, y2)
        if (abs(area) <= 1e-6) {
            return false
        }

        val minX = floor(minOf(x0, x1, x2)).toInt().coerceIn(0, width - 1)
        val maxX = floor(maxOf(x0, x1, x2)).toInt().coerceIn(0, width - 1)
        val minY = floor(minOf(y0, y1, y2)).toInt().coerceIn(0, height - 1)
        val maxY = floor(maxOf(y0, y1, y2)).toInt().coerceIn(0, height - 1)
        val isClockwise = area < 0.0
        var hasCoverage = false

        for (y in minY..maxY) {
            val sampleY = y + 0.5
            for (x in minX..maxX) {
                val sampleX = x + 0.5
                val w0 = edge(x1, y1, x2, y2, sampleX, sampleY)
                val w1 = edge(x2, y2, x0, y0, sampleX, sampleY)
                val w2 = edge(x0, y0, x1, y1, sampleX, sampleY)
                val inside = if (isClockwise) {
                    w0 <= 0.0 && w1 <= 0.0 && w2 <= 0.0
                } else {
                    w0 >= 0.0 && w1 >= 0.0 && w2 >= 0.0
                }
                if (!inside) continue

                pixels[(y * width) + x] = 0xFF.toByte()
                hasCoverage = true
            }
        }

        return hasCoverage
    }

    private fun edge(
        ax: Double,
        ay: Double,
        bx: Double,
        by: Double,
        px: Double,
        py: Double,
    ): Double {
        return ((px - ax) * (by - ay)) - ((py - ay) * (bx - ax))
    }
}

private data class TexturePoint(
    val x: Double,
    val y: Double,
)
