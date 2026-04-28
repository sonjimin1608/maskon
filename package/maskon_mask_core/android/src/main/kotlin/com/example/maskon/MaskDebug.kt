package com.example.maskon

enum class MaskViewMode(val wireName: String) {
    FITTED("fitted"),
    CANONICAL("canonical"),
    RAW("raw");

    companion object {
        fun fromWireName(value: String?): MaskViewMode {
            return entries.firstOrNull { it.wireName == value } ?: FITTED
        }
    }
}

enum class MaskViewPreset(val wireName: String) {
    POSITIVE_Z("positiveZ"),
    NEGATIVE_Z("negativeZ"),
    POSITIVE_X("positiveX"),
    NEGATIVE_X("negativeX"),
    POSITIVE_Y("positiveY"),
    NEGATIVE_Y("negativeY");

    companion object {
        fun fromWireName(value: String?): MaskViewPreset {
            return entries.firstOrNull { it.wireName == value } ?: POSITIVE_Z
        }
    }
}

data class MaskDebugOptions(
    val viewMode: MaskViewMode = MaskViewMode.FITTED,
    val preset: MaskViewPreset = MaskViewPreset.POSITIVE_Z,
    val showAxes: Boolean = false,
    val showAnchors: Boolean = false,
    val backfaceCullingOverride: Boolean? = null,
    val primitiveVisibility: Map<Int, Boolean> = emptyMap(),
) {
    companion object {
        fun fromMethodArguments(arguments: Map<*, *>?): MaskDebugOptions {
            if (arguments == null) return MaskDebugOptions()

            val visibilityEntries = arguments["primitiveVisibility"]
            val primitiveVisibility = mutableMapOf<Int, Boolean>()
            when (visibilityEntries) {
                is List<*> -> visibilityEntries.forEachIndexed { index, value ->
                    primitiveVisibility[index] = value as? Boolean ?: true
                }
                is Map<*, *> -> visibilityEntries.forEach { (key, value) ->
                    val index = when (key) {
                        is Int -> key
                        is Number -> key.toInt()
                        is String -> key.toIntOrNull()
                        else -> null
                    } ?: return@forEach
                    primitiveVisibility[index] = value as? Boolean ?: true
                }
            }

            return MaskDebugOptions(
                viewMode = MaskViewMode.fromWireName(arguments["viewMode"] as? String),
                preset = MaskViewPreset.fromWireName(arguments["presetView"] as? String),
                showAxes = arguments["showAxes"] as? Boolean ?: false,
                showAnchors = arguments["showAnchors"] as? Boolean ?: false,
                backfaceCullingOverride = arguments["backfaceCulling"] as? Boolean,
                primitiveVisibility = primitiveVisibility,
            )
        }
    }
}

data class MaskSceneState(
    val pose: FacePose,
    val viewMode: MaskViewMode,
    val preset: MaskViewPreset,
    val primitiveVisibility: Map<Int, Boolean>,
    val backfaceCulling: Boolean,
    val isFrontCamera: Boolean,
    val fittedProjection: FittedProjection? = null,
    val faceOccluder: FaceOccluderState = FaceOccluderState.hidden(),
)

data class FaceOccluderState(
    val active: Boolean,
    val modelMatrix: Matrix4f?,
) {
    companion object {
        fun hidden(): FaceOccluderState = FaceOccluderState(
            active = false,
            modelMatrix = null,
        )
    }
}

internal fun MaskSceneState.shouldMirrorFittedDisplay(): Boolean {
    return viewMode == MaskViewMode.FITTED && isFrontCamera
}
