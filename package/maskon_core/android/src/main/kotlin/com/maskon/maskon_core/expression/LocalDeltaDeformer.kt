package com.maskon.maskon_core.expression

object LocalDeltaDeformer {
    fun deformCoordinate(
        base: Float,
        delta: Float,
        deformWeight: Float,
        regionScale: Float,
    ): Float = base + delta * deformWeight * regionScale

    fun deform(
        base: FloatArray,
        deltas: FloatArray,
        deformWeight: Float,
        regionScale: Float,
        output: FloatArray = FloatArray(base.size),
    ): FloatArray {
        require(base.size == deltas.size) { "base and deltas must have the same size" }
        require(output.size >= base.size) { "output must fit all base coordinates" }

        for (index in base.indices) {
            output[index] = deformCoordinate(
                base = base[index],
                delta = deltas[index],
                deformWeight = deformWeight,
                regionScale = regionScale,
            )
        }
        return output
    }
}
