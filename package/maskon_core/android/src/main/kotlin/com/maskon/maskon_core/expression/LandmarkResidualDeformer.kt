package com.maskon.maskon_core.expression

object LandmarkResidualDeformer {
    fun deform(
        basePositions: FloatArray,
        currentLandmarkLocal: FloatArray,
        neutralLandmarkLocal: FloatArray,
        deformWeights: FloatArray,
        baseVertexCount: Int,
        parentA: IntArray?,
        parentB: IntArray?,
        regionScale: Float = 1f,
        output: FloatArray = FloatArray(basePositions.size),
    ): FloatArray {
        require(baseVertexCount > 0) { "baseVertexCount must be positive" }
        require(basePositions.size % 3 == 0) { "basePositions must be packed float3" }
        val totalVertexCount = basePositions.size / 3
        require(totalVertexCount >= baseVertexCount) {
            "total vertices must be >= baseVertexCount"
        }
        require(currentLandmarkLocal.size >= baseVertexCount * 3) {
            "currentLandmarkLocal must contain base landmark float3 values"
        }
        require(neutralLandmarkLocal.size >= baseVertexCount * 3) {
            "neutralLandmarkLocal must contain base landmark float3 values"
        }
        require(deformWeights.size >= totalVertexCount) {
            "deformWeights must contain one weight per vertex"
        }
        require(output.size >= basePositions.size) {
            "output must be at least basePositions.size"
        }

        for (vertex in 0 until baseVertexCount) {
            writeVertex(
                vertex = vertex,
                basePositions = basePositions,
                dx = currentLandmarkLocal[vertex * 3] - neutralLandmarkLocal[vertex * 3],
                dy = currentLandmarkLocal[vertex * 3 + 1] - neutralLandmarkLocal[vertex * 3 + 1],
                dz = currentLandmarkLocal[vertex * 3 + 2] - neutralLandmarkLocal[vertex * 3 + 2],
                weight = deformWeights[vertex] * regionScale,
                output = output,
            )
        }

        val newVertexCount = totalVertexCount - baseVertexCount
        if (newVertexCount <= 0 || parentA == null || parentB == null) {
            for (vertex in baseVertexCount until totalVertexCount) {
                copyBaseVertex(vertex, basePositions, output)
            }
            return output
        }
        require(parentA.size >= newVertexCount && parentB.size >= newVertexCount) {
            "parent arrays must contain one pair per non-base vertex"
        }

        for (childIndex in 0 until newVertexCount) {
            val vertex = baseVertexCount + childIndex
            val a = parentA[childIndex]
            val b = parentB[childIndex]
            require(a in 0 until baseVertexCount && b in 0 until baseVertexCount) {
                "parent indices must point to base vertices"
            }
            val ax = a * 3
            val bx = b * 3
            writeVertex(
                vertex = vertex,
                basePositions = basePositions,
                dx = ((currentLandmarkLocal[ax] - neutralLandmarkLocal[ax]) +
                    (currentLandmarkLocal[bx] - neutralLandmarkLocal[bx])) * 0.5f,
                dy = ((currentLandmarkLocal[ax + 1] - neutralLandmarkLocal[ax + 1]) +
                    (currentLandmarkLocal[bx + 1] - neutralLandmarkLocal[bx + 1])) * 0.5f,
                dz = ((currentLandmarkLocal[ax + 2] - neutralLandmarkLocal[ax + 2]) +
                    (currentLandmarkLocal[bx + 2] - neutralLandmarkLocal[bx + 2])) * 0.5f,
                weight = deformWeights[vertex] * regionScale,
                output = output,
            )
        }
        return output
    }

    private fun writeVertex(
        vertex: Int,
        basePositions: FloatArray,
        dx: Float,
        dy: Float,
        dz: Float,
        weight: Float,
        output: FloatArray,
    ) {
        val offset = vertex * 3
        output[offset] = basePositions[offset] + dx * weight
        output[offset + 1] = basePositions[offset + 1] + dy * weight
        output[offset + 2] = basePositions[offset + 2] + dz * weight
    }

    private fun copyBaseVertex(
        vertex: Int,
        basePositions: FloatArray,
        output: FloatArray,
    ) {
        val offset = vertex * 3
        output[offset] = basePositions[offset]
        output[offset + 1] = basePositions[offset + 1]
        output[offset + 2] = basePositions[offset + 2]
    }
}
