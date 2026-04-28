package com.example.maskon

internal data class FaceOccluderGeometry(
    val positions: FloatArray,
    val indices: ShortArray,
    val center: Vec3,
    val halfExtent: Vec3,
) {
    val vertexCount: Int
        get() = positions.size / 3

    val indexCount: Int
        get() = indices.size

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (javaClass != other?.javaClass) return false

        other as FaceOccluderGeometry

        if (!positions.contentEquals(other.positions)) return false
        if (!indices.contentEquals(other.indices)) return false
        if (center != other.center) return false
        if (halfExtent != other.halfExtent) return false

        return true
    }

    override fun hashCode(): Int {
        var result = positions.contentHashCode()
        result = 31 * result + indices.contentHashCode()
        result = 31 * result + center.hashCode()
        result = 31 * result + halfExtent.hashCode()
        return result
    }

    companion object {
        fun fromCanonicalFace(): FaceOccluderGeometry {
            val landmarks = MediaPipeCanonicalFace.LANDMARKS
            val positions = FloatArray(landmarks.size * 3)
            landmarks.forEachIndexed { index, point ->
                val offset = index * 3
                positions[offset] = point.x.toFloat()
                positions[offset + 1] = point.y.toFloat()
                positions[offset + 2] = point.z.toFloat()
            }

            val rawIndices = MediaPipeCanonicalFace.TRIANGLES
            require(rawIndices.all { index -> index in 0..65_535 }) {
                "Face occluder indices must fit USHORT buffers"
            }
            val indices = ShortArray(rawIndices.size) { index ->
                rawIndices[index].toShort()
            }

            val min = Vec3(
                x = landmarks.minOf { it.x },
                y = landmarks.minOf { it.y },
                z = landmarks.minOf { it.z },
            )
            val max = Vec3(
                x = landmarks.maxOf { it.x },
                y = landmarks.maxOf { it.y },
                z = landmarks.maxOf { it.z },
            )
            return FaceOccluderGeometry(
                positions = positions,
                indices = indices,
                center = (min + max) * 0.5,
                halfExtent = (max - min) * 0.5,
            )
        }
    }
}
