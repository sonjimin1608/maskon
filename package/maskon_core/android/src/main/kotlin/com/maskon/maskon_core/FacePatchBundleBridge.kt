package com.maskon.maskon_core

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.Log
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.File

class FacePatchBundleBridge(private val context: Context) {
    fun handleMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "createFacePatchBundle" -> {
                val frontImagePath = call.argument<String>("frontImagePath")
                val outputDir = call.argument<String>("outputDir")
                val maskId = call.argument<String>("maskId")
                if (frontImagePath.isNullOrBlank() ||
                    outputDir.isNullOrBlank() ||
                    maskId.isNullOrBlank()
                ) {
                    result.error(
                        "INVALID_ARGS",
                        "frontImagePath, outputDir, and maskId are required",
                        null,
                    )
                    return
                }
                try {
                    result.success(createFacePatchBundle(frontImagePath, outputDir, maskId))
                } catch (t: Throwable) {
                    Log.e(TAG, "createFacePatchBundle failed", t)
                    result.error("CREATE_FACE_PATCH_FAILED", t.message, t.stackTraceToString())
                }
            }
            else -> result.notImplemented()
        }
    }

    private fun createFacePatchBundle(
        frontImagePath: String,
        outputDir: String,
        maskId: String,
    ): Map<String, Any> {
        val imageFile = File(frontImagePath)
        require(imageFile.isFile) { "front image missing: $frontImagePath" }
        val bundleDir = File(outputDir)
        if (!bundleDir.exists() && !bundleDir.mkdirs()) {
            throw IllegalStateException("unable to create bundle dir: ${bundleDir.absolutePath}")
        }

        val bitmap = BitmapFactory.decodeFile(imageFile.absolutePath)
            ?: throw IllegalArgumentException("front image is not decodable: $frontImagePath")
        val landmarks = detectLandmarks(bitmap)
        writeJpeg(bitmap, File(bundleDir, "mask.face.jpg"))
        bitmap.recycle()

        copyAsset("mask_tryon/template_face_patch/mask.indices.bin", File(bundleDir, "mask.indices.bin"))
        copyAsset("mask_tryon/template_face_patch/mask.parent_map.bin", File(bundleDir, "mask.parent_map.bin"))
        copyAsset("mask_tryon/canonical_unlit.filamat", File(bundleDir, "canonical_unlit.filamat"))
        File(bundleDir, "mask.glb").takeIf { it.exists() }?.delete()

        val parentPairs = FacePatchBundleWriter.readParentPairs(
            File(bundleDir, "mask.parent_map.bin"),
        )
        val uvs = FacePatchBundleWriter.buildUvs(landmarks, parentPairs)
        FacePatchBundleWriter.writeFloatArray(File(bundleDir, "mask.uvs.bin"), uvs)
        FacePatchBundleWriter.writeRigJson(
            file = File(bundleDir, "mask.rig.json"),
            maskId = maskId,
            subdivisionCount = parentPairs.size / 2,
        )
        FacePatchBundleWriter.writeManifest(
            file = File(bundleDir, "mask.bundle.json"),
            maskId = maskId,
            bundleDir = bundleDir,
        )

        return mapOf(
            "maskId" to maskId,
            "bundleDir" to bundleDir.absolutePath,
            "files" to listOf(
                "mask.bundle.json",
                "mask.rig.json",
                "mask.face.jpg",
                "mask.indices.bin",
                "mask.uvs.bin",
                "mask.parent_map.bin",
                "canonical_unlit.filamat",
            ),
        )
    }

    private fun detectLandmarks(bitmap: Bitmap): List<Pair<Float, Float>> {
        val baseOptions = BaseOptions.builder()
            .setModelAssetPath("mediapipe/face_landmarker.task")
            .build()
        val options = FaceLandmarker.FaceLandmarkerOptions.builder()
            .setBaseOptions(baseOptions)
            .setNumFaces(1)
            .setMinFaceDetectionConfidence(0.5f)
            .setMinFacePresenceConfidence(0.5f)
            .setMinTrackingConfidence(0.5f)
            .setRunningMode(RunningMode.IMAGE)
            .build()
        val landmarker = FaceLandmarker.createFromOptions(context, options)
        try {
            val result = landmarker.detect(BitmapImageBuilder(bitmap).build())
            val face = result.faceLandmarks().firstOrNull()
                ?: throw IllegalArgumentException("MediaPipe did not detect a face in the front mask image")
            require(face.size >= FacePatchBundleWriter.BASE_VERTEX_COUNT) {
                "MediaPipe landmark count ${face.size} < ${FacePatchBundleWriter.BASE_VERTEX_COUNT}"
            }
            return face.take(FacePatchBundleWriter.BASE_VERTEX_COUNT)
                .map { landmark -> landmark.x() to landmark.y() }
        } finally {
            landmarker.close()
        }
    }

    private fun writeJpeg(bitmap: Bitmap, target: File) {
        target.outputStream().use { output ->
            if (!bitmap.compress(Bitmap.CompressFormat.JPEG, 92, output)) {
                throw IllegalStateException("failed to encode face texture: ${target.absolutePath}")
            }
        }
    }

    private fun copyAsset(assetPath: String, target: File) {
        context.assets.open(assetPath).use { input ->
            target.outputStream().use { output -> input.copyTo(output) }
        }
    }

    companion object {
        private const val TAG = "MaskonFacePatchBundle"
    }
}
