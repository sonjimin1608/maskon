package com.maskon.maskon_core.expression

object SourceLandmarkResidualDeformer {
    fun deform(
        basePositions: FloatArray,
        currentLandmarkLocal: FloatArray,
        neutralLandmarkLocal: FloatArray,
        deformWeights: FloatArray,
        landmarkToSourceVertex: IntArray,
        regionScale: Float = 1f,
        maxDeltaMagnitude: Float = Float.POSITIVE_INFINITY,
        output: FloatArray = FloatArray(basePositions.size),
    ): FloatArray {
        require(basePositions.size % 3 == 0) { "basePositions must be packed float3" }
        val sourceVertexCount = basePositions.size / 3
        require(currentLandmarkLocal.size >= landmarkToSourceVertex.size * 3) {
            "currentLandmarkLocal must contain one float3 per mapped landmark"
        }
        require(neutralLandmarkLocal.size >= landmarkToSourceVertex.size * 3) {
            "neutralLandmarkLocal must contain one float3 per mapped landmark"
        }
        require(deformWeights.size >= sourceVertexCount) {
            "deformWeights must contain one weight per source vertex"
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

        System.arraycopy(basePositions, 0, output, 0, basePositions.size)
        for (landmark in landmarkToSourceVertex.indices) {
            val sourceVertex = landmarkToSourceVertex[landmark]
            require(sourceVertex in 0 until sourceVertexCount) {
                "landmarkToSourceVertex contains out-of-range source vertex"
            }
            val sourceOffset = sourceVertex * 3
            val landmarkOffset = landmark * 3
            val weight = deformWeights[sourceVertex] * regionScale
            val dx = clampDelta(
                (currentLandmarkLocal[landmarkOffset] - neutralLandmarkLocal[landmarkOffset]) * weight,
                maxDeltaMagnitude,
            )
            val dy = clampDelta(
                (currentLandmarkLocal[landmarkOffset + 1] - neutralLandmarkLocal[landmarkOffset + 1]) * weight,
                maxDeltaMagnitude,
            )
            val dz = clampDelta(
                (currentLandmarkLocal[landmarkOffset + 2] - neutralLandmarkLocal[landmarkOffset + 2]) * weight,
                maxDeltaMagnitude,
            )
            output[sourceOffset] = basePositions[sourceOffset] +
                dx
            output[sourceOffset + 1] = basePositions[sourceOffset + 1] +
                dy
            output[sourceOffset + 2] = basePositions[sourceOffset + 2] +
                dz
        }
        return output
    }

    private fun clampDelta(value: Float, maxMagnitude: Float): Float {
        if (!value.isFinite()) return 0f
        if (maxMagnitude == Float.POSITIVE_INFINITY) return value
        return value.coerceIn(-maxMagnitude, maxMagnitude)
    }
}
