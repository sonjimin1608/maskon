package com.maskon.maskon_core

import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest

object FacePatchBundleWriter {
    const val PROFILE = "hybrid_canonical_overlay"
    const val MORPH_QUALITY = "face_patch_only_glb_hidden"
    const val BASE_VERTEX_COUNT = 468

    fun buildUvs(
        landmarks: List<Pair<Float, Float>>,
        parentPairs: IntArray,
    ): FloatArray {
        require(landmarks.size >= BASE_VERTEX_COUNT) {
            "landmark count ${landmarks.size} < $BASE_VERTEX_COUNT"
        }
        require(parentPairs.size % 2 == 0) {
            "parent map must contain uint32 pairs"
        }

        val subdivisionCount = parentPairs.size / 2
        val uvs = FloatArray((BASE_VERTEX_COUNT + subdivisionCount) * 2)
        for (i in 0 until BASE_VERTEX_COUNT) {
            val (x, y) = landmarks[i]
            uvs[i * 2] = x.coerceIn(0f, 1f)
            uvs[i * 2 + 1] = (1f - y).coerceIn(0f, 1f)
        }

        var dst = BASE_VERTEX_COUNT * 2
        for (i in 0 until subdivisionCount) {
            val a = parentPairs[i * 2]
            val b = parentPairs[i * 2 + 1]
            require(a in 0 until BASE_VERTEX_COUNT && b in 0 until BASE_VERTEX_COUNT) {
                "parent pair[$i]=$a,$b out of base range"
            }
            uvs[dst] = (uvs[a * 2] + uvs[b * 2]) * 0.5f
            uvs[dst + 1] = (uvs[a * 2 + 1] + uvs[b * 2 + 1]) * 0.5f
            dst += 2
        }
        return uvs
    }

    fun readParentPairs(file: File): IntArray {
        val bytes = file.readBytes()
        require(bytes.size % 4 == 0) {
            "parent map bytes must be divisible by 4"
        }
        val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        return IntArray(bytes.size / 4) { buffer.int }
    }

    fun writeFloatArray(file: File, values: FloatArray) {
        val buffer = ByteBuffer.allocate(values.size * 4).order(ByteOrder.LITTLE_ENDIAN)
        for (value in values) buffer.putFloat(value)
        file.writeBytes(buffer.array())
    }

    fun writeRigJson(
        file: File,
        maskId: String,
        subdivisionCount: Int,
    ) {
        val totalVertexCount = BASE_VERTEX_COUNT + subdivisionCount
        val files = JSONObject()
            .put("faceTexture", "mask.face.jpg")
            .put("indices", "mask.indices.bin")
            .put("uvs", "mask.uvs.bin")
            .put("parentMap", "mask.parent_map.bin")
        val hybrid = JSONObject()
            .put("schemaVersion", 1)
            .put("type", "canonical_face_patch_only")
            .put("facePatchRenderPolicy", MORPH_QUALITY)
            .put("faceDeformation", "mediapipe_468_direct_vertex_buffer")
            .put("runtimeLandmarks", 478)
            .put("baseVertexCount", BASE_VERTEX_COUNT)
            .put("canonicalTotalVertexCount", totalVertexCount)
            .put("subdivisionVertexCount", subdivisionCount)
            .put("irisLandmarksUsedForGeometry", false)
            .put("files", files)
        val canonical = JSONObject()
            .put("schemaVersion", 1)
            .put("type", "mediapipe_468_direct_vertex_buffer")
            .put("runtimeLandmarks", 478)
            .put("baseVertexCount", BASE_VERTEX_COUNT)
            .put("totalVertexCount", totalVertexCount)
            .put("subdivisionVertexCount", subdivisionCount)
            .put("directLandmarkVertexOverwrite", true)
            .put("directLandmarkVertexOverwriteScope", "first_468_canonical_vertices")
            .put("irisLandmarksUsedForGeometry", false)
            .put("subdivisionPolicy", "parent_map_two_parent_midpoint")
            .put("files", files)
        val root = JSONObject()
            .put("schemaVersion", 1)
            .put("maskId", maskId)
            .put("profile", PROFILE)
            .put("morphQuality", MORPH_QUALITY)
            .put("generatedBy", "FacePatchBundleBridge")
            .put("glbPolicy", "face_patch_only_no_glb")
            .put("hybridCanonicalOuterRig", hybrid)
            .put("canonicalDirectRig", canonical)
            .put("targetCount", 0)
            .put("morphTargetNames", org.json.JSONArray())
        file.writeText(root.toString(2), Charsets.UTF_8)
    }

    fun writeManifest(file: File, maskId: String, bundleDir: File) {
        val files = JSONObject()
        for (name in RUNTIME_FILES) {
            val target = File(bundleDir, name)
            require(target.isFile) { "missing runtime file: ${target.absolutePath}" }
            files.put(
                name,
                JSONObject()
                    .put("bytes", target.length())
                    .put("sha256", sha256File(target)),
            )
        }
        val root = JSONObject()
            .put("bundleVersion", 1)
            .put("maskId", maskId)
            .put("profile", PROFILE)
            .put("morphQuality", MORPH_QUALITY)
            .put("releaseLimitBytes", 32L * 1024L * 1024L)
            .put("runtimeHardLimitBytes", 96L * 1024L * 1024L)
            .put("files", files)
        file.writeText(root.toString(2), Charsets.UTF_8)
    }

    fun sha256File(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(1024 * 1024)
            while (true) {
                val read = input.read(buffer)
                if (read <= 0) break
                digest.update(buffer, 0, read)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private val RUNTIME_FILES = listOf(
        "mask.rig.json",
        "mask.face.jpg",
        "mask.indices.bin",
        "mask.uvs.bin",
        "mask.parent_map.bin",
        "canonical_unlit.filamat",
    )
}
