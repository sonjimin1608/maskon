package com.example.maskon

import android.content.Context
import android.graphics.BitmapFactory
import android.util.Base64
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.roundToInt

object MaskSkinToneExtractor {
    private const val TAG = "MaskSkinToneExtractor"
    private const val glbMagic = 0x46546C67
    private const val jsonChunkType = 0x4E4F534A
    private const val binChunkType = 0x004E4942

    fun extract(
        context: Context,
        assetPath: String,
        fitAnchors: List<MaskAnchorVertex>,
    ): Vec3? {
        if (!assetPath.endsWith(".glb", ignoreCase = true)) {
            Log.w(TAG, "Skipping skin tone extraction for non-GLB asset: $assetPath")
            return null
        }

        return try {
            val bytes = FlutterAssetResolver.openFlutterAsset(context, assetPath).use { it.readBytes() }
            val glb = ParsedGlb.parse(bytes)
            val primitiveOrder = SkinToneExtractionRules.prioritizedPrimitiveIndices(
                primitives = glb.primitives,
                materials = glb.materials,
                fitAnchors = fitAnchors,
            )

            primitiveOrder.firstNotNullOfOrNull { primitiveIndex ->
                val primitive = glb.primitives.firstOrNull { it.index == primitiveIndex } ?: return@firstNotNullOfOrNull null
                val material = primitive.materialIndex?.let(glb.materials::getOrNull)
                val anchorsForPrimitive = fitAnchors.filter { it.primitive == primitiveIndex }

                val textureColor = material?.baseColorTexture?.let { textureInfo ->
                    sampleTextureColor(
                        context = context,
                        assetPath = assetPath,
                        glb = glb,
                        primitive = primitive,
                        textureInfo = textureInfo,
                        fitAnchors = anchorsForPrimitive,
                    )
                }

                SkinToneExtractionRules.candidateColor(
                    textureSamples = textureColor ?: emptyList(),
                    baseColorFactor = material?.baseColorFactor,
                )
            }
        } catch (exception: Exception) {
            Log.w(TAG, "Failed to extract skin tone target from $assetPath", exception)
            null
        }
    }

    private fun sampleTextureColor(
        context: Context,
        assetPath: String,
        glb: ParsedGlb,
        primitive: SkinTonePrimitiveDescriptor,
        textureInfo: SkinToneTextureInfo,
        fitAnchors: List<MaskAnchorVertex>,
    ): List<RgbaColor>? {
        val accessorIndex = primitive.texCoordAccessors[textureInfo.texCoordSet] ?: return null
        if (fitAnchors.isEmpty()) {
            return null
        }

        val imageBytes = glb.resolveTextureImageBytes(
            context = context,
            assetPath = assetPath,
            textureIndex = textureInfo.textureIndex,
        ) ?: return null

        val bitmap = BitmapFactory.decodeByteArray(imageBytes, 0, imageBytes.size) ?: return null
        try {
            return buildList {
                fitAnchors.forEach { anchor ->
                    val uv = glb.readTexCoord(accessorIndex, anchor.vertex) ?: return@forEach
                    sampleBitmapColor(bitmap, uv.first, uv.second)?.let(::add)
                }
            }.takeIf { it.isNotEmpty() }
        } finally {
            bitmap.recycle()
        }
    }

    private fun sampleBitmapColor(
        bitmap: android.graphics.Bitmap,
        u: Double,
        v: Double,
    ): RgbaColor? {
        if (!u.isFinite() || !v.isFinite()) {
            return null
        }

        val x = (u.coerceIn(0.0, 1.0) * (bitmap.width - 1).coerceAtLeast(0)).roundToInt()
        val y = ((1.0 - v.coerceIn(0.0, 1.0)) * (bitmap.height - 1).coerceAtLeast(0)).roundToInt()
        val color = bitmap.getPixel(x, y)
        return RgbaColor(
            r = android.graphics.Color.red(color),
            g = android.graphics.Color.green(color),
            b = android.graphics.Color.blue(color),
            a = android.graphics.Color.alpha(color),
        )
    }

    private data class ParsedGlb(
        val root: JSONObject,
        val binaryChunk: ByteArray?,
        val primitives: List<SkinTonePrimitiveDescriptor>,
        val materials: List<SkinToneMaterialDescriptor>,
    ) {
        fun resolveTextureImageBytes(
            context: Context,
            assetPath: String,
            textureIndex: Int,
        ): ByteArray? {
            val textures = root.optJSONArray("textures") ?: return null
            if (textureIndex !in 0 until textures.length()) {
                return null
            }

            val texture = textures.getJSONObject(textureIndex)
            val sourceIndex = texture.optInt("source", -1)
            if (sourceIndex < 0) {
                return null
            }

            val images = root.optJSONArray("images") ?: return null
            if (sourceIndex !in 0 until images.length()) {
                return null
            }

            val image = images.getJSONObject(sourceIndex)
            val bufferViewIndex = image.optInt("bufferView", -1)
            if (bufferViewIndex >= 0) {
                return readBufferViewBytes(bufferViewIndex)
            }

            val uri = image.optString("uri").takeIf { it.isNotBlank() } ?: return null
            return when {
                uri.startsWith("data:", ignoreCase = true) -> decodeDataUri(uri)
                else -> {
                    val resolvedPath = resolveRelativeAssetPath(assetPath, uri)
                    FlutterAssetResolver.openFlutterAsset(context, resolvedPath).use { it.readBytes() }
                }
            }
        }

        fun readTexCoord(
            accessorIndex: Int,
            vertexIndex: Int,
        ): Pair<Double, Double>? {
            val binary = binaryChunk ?: return null
            val accessors = root.optJSONArray("accessors") ?: return null
            if (accessorIndex !in 0 until accessors.length()) {
                return null
            }

            val accessor = accessors.getJSONObject(accessorIndex)
            if (vertexIndex !in 0 until accessor.getInt("count")) {
                return null
            }
            if (accessor.optString("type") != "VEC2") {
                return null
            }

            val componentType = accessor.getInt("componentType")
            val normalized = accessor.optBoolean("normalized", false)
            val bufferViewIndex = accessor.optInt("bufferView", -1)
            if (bufferViewIndex < 0) {
                return null
            }

            val bufferViews = root.optJSONArray("bufferViews") ?: return null
            if (bufferViewIndex !in 0 until bufferViews.length()) {
                return null
            }

            val bufferView = bufferViews.getJSONObject(bufferViewIndex)
            val valueByteSize = componentByteSize(componentType) * 2
            val stride = bufferView.optInt("byteStride", valueByteSize)
            val baseOffset =
                bufferView.optInt("byteOffset", 0) +
                    accessor.optInt("byteOffset", 0) +
                    (vertexIndex * stride)

            if (baseOffset < 0 || (baseOffset + valueByteSize) > binary.size) {
                return null
            }

            return readComponent(binary, baseOffset, componentType, normalized) to
                readComponent(binary, baseOffset + componentByteSize(componentType), componentType, normalized)
        }

        private fun readBufferViewBytes(bufferViewIndex: Int): ByteArray? {
            val binary = binaryChunk ?: return null
            val bufferViews = root.optJSONArray("bufferViews") ?: return null
            if (bufferViewIndex !in 0 until bufferViews.length()) {
                return null
            }

            val bufferView = bufferViews.getJSONObject(bufferViewIndex)
            val start = bufferView.optInt("byteOffset", 0)
            val end = start + bufferView.getInt("byteLength")
            if (start < 0 || end > binary.size || start >= end) {
                return null
            }
            return binary.copyOfRange(start, end)
        }

        companion object {
            fun parse(bytes: ByteArray): ParsedGlb {
                val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
                require(buffer.remaining() >= 12) { "Invalid GLB header." }

                val magic = buffer.int
                require(magic == glbMagic) { "Unexpected GLB magic: $magic" }
                buffer.int // version
                val totalLength = buffer.int
                require(totalLength <= bytes.size) { "Declared GLB length exceeds buffer size." }

                var jsonChunk: ByteArray? = null
                var binaryChunk: ByteArray? = null
                while (buffer.remaining() >= 8) {
                    val chunkLength = buffer.int
                    val chunkType = buffer.int
                    require(chunkLength >= 0 && chunkLength <= buffer.remaining()) {
                        "Invalid GLB chunk length: $chunkLength"
                    }
                    val chunkBytes = ByteArray(chunkLength)
                    buffer.get(chunkBytes)
                    when (chunkType) {
                        jsonChunkType -> jsonChunk = chunkBytes
                        binChunkType -> if (binaryChunk == null) binaryChunk = chunkBytes
                    }
                }

                val root = JSONObject(String(requireNotNull(jsonChunk), Charsets.UTF_8).trim())
                return ParsedGlb(
                    root = root,
                    binaryChunk = binaryChunk,
                    primitives = parsePrimitives(root),
                    materials = parseMaterials(root),
                )
            }

            private fun parsePrimitives(root: JSONObject): List<SkinTonePrimitiveDescriptor> {
                val meshes = root.optJSONArray("meshes") ?: return emptyList()
                val primitives = mutableListOf<SkinTonePrimitiveDescriptor>()
                var globalPrimitiveIndex = 0

                for (meshIndex in 0 until meshes.length()) {
                    val mesh = meshes.getJSONObject(meshIndex)
                    val meshPrimitives = mesh.optJSONArray("primitives") ?: continue
                    for (primitiveIndex in 0 until meshPrimitives.length()) {
                        val primitive = meshPrimitives.getJSONObject(primitiveIndex)
                        val attributes = primitive.optJSONObject("attributes")
                        val texCoordAccessors = buildMap {
                            val keys = attributes?.keys() ?: return@buildMap
                            while (keys.hasNext()) {
                                val key = keys.next()
                                if (!key.startsWith("TEXCOORD_")) {
                                    continue
                                }
                                val texCoordSet = key.removePrefix("TEXCOORD_").toIntOrNull() ?: continue
                                val accessorIndex = attributes.optInt(key, -1)
                                if (accessorIndex >= 0) {
                                    put(texCoordSet, accessorIndex)
                                }
                            }
                        }

                        primitives += SkinTonePrimitiveDescriptor(
                            index = globalPrimitiveIndex++,
                            materialIndex = primitive.optInt("material", -1).takeIf { it >= 0 },
                            texCoordAccessors = texCoordAccessors,
                        )
                    }
                }

                return primitives
            }

            private fun parseMaterials(root: JSONObject): List<SkinToneMaterialDescriptor> {
                val materials = root.optJSONArray("materials") ?: return emptyList()
                return List(materials.length()) { index ->
                    val material = materials.getJSONObject(index)
                    val pbr = material.optJSONObject("pbrMetallicRoughness")
                    val texture = pbr?.optJSONObject("baseColorTexture")
                    SkinToneMaterialDescriptor(
                        index = index,
                        hasBaseColorTexture = texture != null,
                        baseColorTexture = texture?.let {
                            SkinToneTextureInfo(
                                textureIndex = it.getInt("index"),
                                texCoordSet = it.optInt("texCoord", 0),
                            )
                        },
                        baseColorFactor = pbr?.optJSONArray("baseColorFactor")?.toRgbVec3(),
                    )
                }
            }
        }
    }

    private fun resolveRelativeAssetPath(
        baseAssetPath: String,
        relativeUri: String,
    ): String {
        val normalizedUri = relativeUri.replace('\\', '/')
        if ('/' !in baseAssetPath) {
            return normalizedUri
        }
        return baseAssetPath.substringBeforeLast('/') + "/" + normalizedUri
    }

    private fun decodeDataUri(uri: String): ByteArray? {
        val marker = ";base64,"
        val markerIndex = uri.indexOf(marker, ignoreCase = true)
        if (markerIndex < 0) {
            return null
        }
        val payload = uri.substring(markerIndex + marker.length)
        return Base64.decode(payload, Base64.DEFAULT)
    }

    private fun componentByteSize(componentType: Int): Int {
        return when (componentType) {
            5120, 5121 -> 1
            5122, 5123 -> 2
            5125, 5126 -> 4
            else -> error("Unsupported accessor componentType: $componentType")
        }
    }

    private fun readComponent(
        binaryChunk: ByteArray,
        offset: Int,
        componentType: Int,
        normalized: Boolean,
    ): Double {
        return when (componentType) {
            5126 -> ByteBuffer.wrap(binaryChunk, offset, 4).order(ByteOrder.LITTLE_ENDIAN).float.toDouble()
            5121 -> {
                val value = binaryChunk[offset].toInt() and 0xFF
                if (normalized) value / 255.0 else value.toDouble()
            }
            5123 -> {
                val value = ByteBuffer.wrap(binaryChunk, offset, 2).order(ByteOrder.LITTLE_ENDIAN).short.toInt() and 0xFFFF
                if (normalized) value / 65535.0 else value.toDouble()
            }
            5120 -> {
                val value = binaryChunk[offset].toInt()
                if (normalized) (value / 127.0).coerceIn(-1.0, 1.0) else value.toDouble()
            }
            5122 -> {
                val value = ByteBuffer.wrap(binaryChunk, offset, 2).order(ByteOrder.LITTLE_ENDIAN).short.toInt()
                if (normalized) (value / 32767.0).coerceIn(-1.0, 1.0) else value.toDouble()
            }
            5125 -> {
                val value = ByteBuffer.wrap(binaryChunk, offset, 4).order(ByteOrder.LITTLE_ENDIAN).int.toLong() and 0xFFFFFFFFL
                if (normalized) value / 4294967295.0 else value.toDouble()
            }
            else -> error("Unsupported accessor componentType: $componentType")
        }
    }
}

internal data class SkinTonePrimitiveDescriptor(
    val index: Int,
    val materialIndex: Int?,
    val texCoordAccessors: Map<Int, Int>,
)

internal data class SkinToneTextureInfo(
    val textureIndex: Int,
    val texCoordSet: Int,
)

internal data class SkinToneMaterialDescriptor(
    val index: Int,
    val hasBaseColorTexture: Boolean,
    val baseColorTexture: SkinToneTextureInfo?,
    val baseColorFactor: Vec3?,
)

internal data class RgbaColor(
    val r: Int,
    val g: Int,
    val b: Int,
    val a: Int = 255,
)

internal object SkinToneExtractionRules {
    fun prioritizedPrimitiveIndices(
        primitives: List<SkinTonePrimitiveDescriptor>,
        materials: List<SkinToneMaterialDescriptor>,
        fitAnchors: List<MaskAnchorVertex>,
    ): List<Int> {
        val anchorCounts = fitAnchors.groupingBy { it.primitive }.eachCount()
        return primitives
            .sortedWith(
                compareByDescending<SkinTonePrimitiveDescriptor> { anchorCounts[it.index] ?: 0 }
                    .thenByDescending { descriptor ->
                        descriptor.materialIndex
                            ?.let(materials::getOrNull)
                            ?.hasBaseColorTexture == true
                    }
                    .thenBy { it.index },
            )
            .map { it.index }
    }

    fun candidateColor(
        textureSamples: List<RgbaColor>,
        baseColorFactor: Vec3?,
    ): Vec3? {
        val representativeTextureColor = representativeTextureColor(textureSamples)
        if (representativeTextureColor != null) {
            return if (baseColorFactor != null) {
                representativeTextureColor.componentMultiply(baseColorFactor)
            } else {
                representativeTextureColor
            }
        }

        return baseColorFactor
    }

    fun representativeTextureColor(samples: List<RgbaColor>): Vec3? {
        val opaqueSamples = samples.filter { it.a > 0 }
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

    private fun Vec3.componentMultiply(other: Vec3): Vec3 {
        return Vec3(
            x = (x * other.x).coerceIn(0.0, 1.0),
            y = (y * other.y).coerceIn(0.0, 1.0),
            z = (z * other.z).coerceIn(0.0, 1.0),
        )
    }
}

private fun JSONArray.toRgbVec3(): Vec3? {
    if (length() < 3) {
        return null
    }
    return Vec3(
        x = getDouble(0),
        y = getDouble(1),
        z = getDouble(2),
    )
}
