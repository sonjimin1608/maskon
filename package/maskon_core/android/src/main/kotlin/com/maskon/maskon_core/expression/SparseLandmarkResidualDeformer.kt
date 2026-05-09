package com.maskon.maskon_core.expression

object SparseLandmarkResidualDeformer {
    fun deform(
        basePositions: FloatArray,
        currentLandmarkLocal: FloatArray,
        neutralLandmarkLocal: FloatArray,
        deformWeights: FloatArray,
        influenceOffsets: IntArray,
        influenceLandmarkIndices: IntArray,
        influenceWeights: FloatArray,
        regionScale: Float = 1f,
        maxDeltaMagnitude: Float = Float.POSITIVE_INFINITY,
        output: FloatArray = FloatArray(basePositions.size),
    ): FloatArray {
        require(basePositions.size % 3 == 0) { "basePositions must be packed float3" }
        val vertexCount = basePositions.size / 3
        require(influenceOffsets.size == vertexCount + 1) {
            "influenceOffsets must contain vertexCount + 1 entries"
        }
        require(deformWeights.size >= vertexCount) {
            "deformWeights must contain one weight per source vertex"
        }
        require(influenceLandmarkIndices.size == influenceWeights.size) {
            "influenceLandmarkIndices and influenceWeights must have matching sizes"
        }
        require(output.size >= basePositions.size) {
            "output must be at least basePositions.size"
        }
        require(
            maxDeltaMagnitude == Float.POSITIVE_INFINITY ||
                (maxDeltaMagnitude.isFinite() && maxDeltaMagnitude >= 0f)
        ) {
            "maxDeltaMagnitude must be finite and non-negative, or positive infinity"
        }
        require(influenceOffsets.first() == 0 && influenceOffsets.last() == influenceLandmarkIndices.size) {
            "influenceOffsets must span the influence arrays"
        }
        for (index in influenceWeights.indices) {
            val weight = influenceWeights[index]
            require(weight.isFinite() && weight >= 0f) {
                "influenceWeights must be finite and non-negative"
            }
        }

        for (vertex in 0 until vertexCount) {
            val baseOffset = vertex * 3
            val deformWeight = deformWeights[vertex] * regionScale
            val start = influenceOffsets[vertex]
            val end = influenceOffsets[vertex + 1]
            require(start in 0..end && end <= influenceLandmarkIndices.size) {
                "influenceOffsets contain an invalid range for vertex $vertex"
            }
            if (deformWeight == 0f || start == end) {
                copyBaseVertex(baseOffset, basePositions, output)
                continue
            }

            var dx = 0f
            var dy = 0f
            var dz = 0f
            for (entry in start until end) {
                val landmark = influenceLandmarkIndices[entry]
                val landmarkOffset = landmark * 3
                require(landmark >= 0) {
                    "influenceLandmarkIndices contain a negative landmark"
                }
                require(landmarkOffset + 2 < currentLandmarkLocal.size) {
                    "influenceLandmarkIndices contain an out-of-range current landmark"
                }
                require(landmarkOffset + 2 < neutralLandmarkLocal.size) {
                    "influenceLandmarkIndices contain an out-of-range neutral landmark"
                }
                val weight = influenceWeights[entry]
                if (weight == 0f) continue
                dx += (currentLandmarkLocal[landmarkOffset] - neutralLandmarkLocal[landmarkOffset]) * weight
                dy += (currentLandmarkLocal[landmarkOffset + 1] - neutralLandmarkLocal[landmarkOffset + 1]) * weight
                dz += (currentLandmarkLocal[landmarkOffset + 2] - neutralLandmarkLocal[landmarkOffset + 2]) * weight
            }
            output[baseOffset] = basePositions[baseOffset] +
                clampDelta(dx * deformWeight, maxDeltaMagnitude)
            output[baseOffset + 1] = basePositions[baseOffset + 1] +
                clampDelta(dy * deformWeight, maxDeltaMagnitude)
            output[baseOffset + 2] = basePositions[baseOffset + 2] +
                clampDelta(dz * deformWeight, maxDeltaMagnitude)
        }
        return output
    }

    private fun copyBaseVertex(
        offset: Int,
        basePositions: FloatArray,
        output: FloatArray,
    ) {
        output[offset] = basePositions[offset]
        output[offset + 1] = basePositions[offset + 1]
        output[offset + 2] = basePositions[offset + 2]
    }

    private fun clampDelta(value: Float, maxMagnitude: Float): Float {
        if (!value.isFinite()) return 0f
        if (maxMagnitude == Float.POSITIVE_INFINITY) return value
        return value.coerceIn(-maxMagnitude, maxMagnitude)
    }
}
