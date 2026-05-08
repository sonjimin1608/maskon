package com.maskon.maskon_core

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Matrix
import android.graphics.RectF
import android.os.SystemClock
import android.util.Log
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import org.tensorflow.lite.Interpreter
import org.tensorflow.lite.gpu.GpuDelegate
import java.io.FileInputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.MappedByteBuffer
import java.nio.channels.FileChannel

/**
 * Selfie Multiclass 기반 head segmentation — **raw TFLite Interpreter 경로** (Spike B).
 *
 * 배경:
 *   `selfie_multiclass_256x256.tflite` float32 변형은 input tensor 가 `[8, 256, 256, 3]` 으로
 *   batch=8 이 박혀있어 MediaPipe Tasks Vision 의 `ImageSegmenter` (InferenceCalculator batch=1
 *   요구) 와 호환 불가. float16 / int8 변형은 MediaPipe CDN 에 없음 (404 확인).
 *
 *   우회: TFLite `Interpreter.resizeInput([1, 256, 256, 3])` 로 batch dim override 후
 *   `allocateTensors()` 하면 dynamic batch 지원 ops (Conv2D / DepthwiseConv2D / 등) 가 알아서
 *   reshape. 이 경로의 동작 여부 자체가 spike 검증 대상.
 *
 * 처리:
 *   1. `ImageProxy` → `Bitmap` (rotation + 전면 mirror, FaceAnalyzer 와 좌표계 일치)
 *   2. 256×256 으로 리샘플 + RGB float32 NHWC, [0..1] 정규화
 *   3. `Interpreter.run()` → output `[1, 256, 256, 6]` float32 (6 클래스 confidence)
 *   4. hair (idx 1) + face-skin (idx 3) 픽셀별 max → 합산 head mask
 *   5. bbox + weighted centroid + pixel count 산출 → [HeadMaskFrame]
 *
 * 주의:
 *   - GPU delegate 는 모델/디바이스 호환성 체크 후 사용. 미호환 시 CPU fallback (4 thread).
 *   - 출력 confidence 는 모델이 이미 softmax 적용된 값일 수도 있고 아닐 수도 — 실험으로 검증 필요.
 *     본 구현은 raw 출력값을 0..1 로 가정 (clamp). 추후 sigmoid/softmax 필요 시 추가.
 *   - thread-safe 하지 않음. 단일 ImageAnalysis executor 에서만 호출 가정.
 */
class HeadSegmenter(
    private val context: Context,
    private val isFrontCamera: Boolean,
    private val onHeadMaskExtracted: (HeadMaskFrame) -> Unit,
) : ImageAnalysis.Analyzer {

    private var interpreter: Interpreter? = null
    private var gpuDelegate: GpuDelegate? = null

    /** 모델 입력에 맞춘 reusable bitmap. 재할당 비용 회피. */
    private val resizedBitmap: Bitmap = Bitmap.createBitmap(MODEL_SIDE, MODEL_SIDE, Bitmap.Config.ARGB_8888)

    /** Reusable input/output buffers. */
    private val inputBuffer: ByteBuffer = ByteBuffer
        .allocateDirect(1 * MODEL_SIDE * MODEL_SIDE * 3 * Float.SIZE_BYTES)
        .order(ByteOrder.nativeOrder())
    private val outputBuffer: ByteBuffer = ByteBuffer
        .allocateDirect(1 * MODEL_SIDE * MODEL_SIDE * NUM_CLASSES * Float.SIZE_BYTES)
        .order(ByteOrder.nativeOrder())

    private val pixelIntBuf: IntArray = IntArray(MODEL_SIDE * MODEL_SIDE)

    init {
        setupInterpreter()
    }

    private fun setupInterpreter() {
        try {
            val model = loadModelFile()

            // GPU delegate 우선, 실패 시 CPU 4 thread fallback.
            // tflite-gpu-api 2.16 명시 의존성 추가로 GpuDelegateFactory.Options 가 classpath
            // 에 들어와 NoClassDefFoundError 해결됨.
            val interp = try {
                val delegate = GpuDelegate()
                gpuDelegate = delegate
                val gpuOpts = Interpreter.Options().apply {
                    addDelegate(delegate)
                    setNumThreads(4)
                }
                val candidate = Interpreter(model, gpuOpts)
                Log.i(TAG, "Interpreter created (GPU delegate)")
                candidate
            } catch (t: Throwable) {
                Log.w(TAG, "GPU delegate failed, CPU fallback (4 threads)", t)
                gpuDelegate?.close()
                gpuDelegate = null
                val cpuOpts = Interpreter.Options().apply { setNumThreads(4) }
                Interpreter(model, cpuOpts)
            }

            // 핵심: batch=8 → batch=1 override.
            interp.resizeInput(0, intArrayOf(1, MODEL_SIDE, MODEL_SIDE, 3))
            interp.allocateTensors()

            // 검증용 로그.
            val inShape = interp.getInputTensor(0).shape().toList()
            val outShape = interp.getOutputTensor(0).shape().toList()
            Log.i(TAG, "Interpreter ready. input=$inShape output=$outShape")

            interpreter = interp
        } catch (t: Throwable) {
            // catch Throwable: NoClassDefFoundError 등 Error 도 swallow 해서
            // bindCamera 흐름이 abort 되지 않도록 — 그렇지 않으면 preview 자체가 안 붙어
            // 카메라 화면이 검정으로 표시됨.
            Log.e(TAG, "Interpreter setup failed", t)
            interpreter?.close()
            interpreter = null
        }
    }

    private fun loadModelFile(): MappedByteBuffer {
        val afd = context.assets.openFd(MODEL_ASSET_PATH)
        FileInputStream(afd.fileDescriptor).use { fis ->
            return fis.channel.map(FileChannel.MapMode.READ_ONLY, afd.startOffset, afd.declaredLength)
        }
    }

    @Synchronized
    override fun analyze(imageProxy: ImageProxy) {
        val interp = interpreter
        if (interp == null) {
            imageProxy.close()
            return
        }

        try {
            val bitmap = imageProxy.toBitmap()
            val rotationDegrees = imageProxy.imageInfo.rotationDegrees

            val needsTransform = rotationDegrees != 0 || isFrontCamera
            val transformedBitmap = if (needsTransform) {
                val matrix = Matrix().apply {
                    if (rotationDegrees != 0) postRotate(rotationDegrees.toFloat())
                    if (isFrontCamera) postScale(-1f, 1f)
                }
                Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
            } else {
                bitmap
            }

            val sourceWidth = transformedBitmap.width
            val sourceHeight = transformedBitmap.height

            // Resize to model input.
            val canvasMatrix = Matrix().apply {
                postScale(MODEL_SIDE.toFloat() / sourceWidth, MODEL_SIDE.toFloat() / sourceHeight)
            }
            val scaled = Bitmap.createBitmap(
                transformedBitmap, 0, 0, sourceWidth, sourceHeight, canvasMatrix, true,
            )

            // Bitmap → float32 NHWC [0..1] in inputBuffer.
            inputBuffer.rewind()
            scaled.getPixels(pixelIntBuf, 0, MODEL_SIDE, 0, 0, MODEL_SIDE, MODEL_SIDE)
            for (px in pixelIntBuf) {
                val r = ((px shr 16) and 0xFF) / 255f
                val g = ((px shr 8) and 0xFF) / 255f
                val b = (px and 0xFF) / 255f
                inputBuffer.putFloat(r)
                inputBuffer.putFloat(g)
                inputBuffer.putFloat(b)
            }
            scaled.recycle()
            if (transformedBitmap !== bitmap) transformedBitmap.recycle()

            outputBuffer.rewind()
            interp.run(inputBuffer, outputBuffer)

            val frame = extractHeadMaskFrame(
                output = outputBuffer,
                timestamp = SystemClock.uptimeMillis(),
                sourceWidth = sourceWidth,
                sourceHeight = sourceHeight,
            )
            onHeadMaskExtracted(frame)
        } catch (e: Exception) {
            Log.e(TAG, "analyze failed", e)
        } finally {
            imageProxy.close()
        }
    }

    @Synchronized
    fun close() {
        try {
            interpreter?.close()
        } catch (e: Exception) {
            Log.e(TAG, "Interpreter close error", e)
        }
        interpreter = null
        try {
            gpuDelegate?.close()
        } catch (e: Exception) {
            Log.e(TAG, "GpuDelegate close error", e)
        }
        gpuDelegate = null
    }

    private fun extractHeadMaskFrame(
        output: ByteBuffer,
        timestamp: Long,
        sourceWidth: Int,
        sourceHeight: Int,
    ): HeadMaskFrame {
        output.rewind()

        val pixelCount = MODEL_SIDE * MODEL_SIDE
        val combined = ByteBuffer.allocate(pixelCount)

        var minX = Int.MAX_VALUE
        var minY = Int.MAX_VALUE
        var maxX = -1
        var maxY = -1
        var sumX = 0.0
        var sumY = 0.0
        var sumW = 0.0
        var thresholdedCount = 0

        // output layout: [1, H, W, 6] — for each pixel, 6 class scores in interleaved order.
        var byteOffset = 0
        for (y in 0 until MODEL_SIDE) {
            for (x in 0 until MODEL_SIDE) {
                // Read 6 floats for this pixel.
                val cBg = output.getFloat(byteOffset); byteOffset += 4
                val cHair = output.getFloat(byteOffset); byteOffset += 4
                val cBodySkin = output.getFloat(byteOffset); byteOffset += 4
                val cFaceSkin = output.getFloat(byteOffset); byteOffset += 4
                val cClothes = output.getFloat(byteOffset); byteOffset += 4
                val cOthers = output.getFloat(byteOffset); byteOffset += 4
                // Suppress unused-variable warnings for non-head classes — keep them for symmetry / debug.
                @Suppress("UNUSED_VARIABLE") val unused = cBg + cBodySkin + cClothes + cOthers

                val combinedConf = maxOf(cHair, cFaceSkin).coerceIn(0f, 1f)
                val byteVal = (combinedConf * 255f).toInt().coerceIn(0, 255)
                combined.put(y * MODEL_SIDE + x, byteVal.toByte())

                if (byteVal >= HEAD_PIXEL_THRESHOLD) {
                    thresholdedCount++
                    if (x < minX) minX = x
                    if (y < minY) minY = y
                    if (x > maxX) maxX = x
                    if (y > maxY) maxY = y
                    val w = combinedConf.toDouble()
                    sumX += x * w
                    sumY += y * w
                    sumW += w
                }
            }
        }

        val bbox = if (thresholdedCount > 0) {
            RectF(
                minX.toFloat() / MODEL_SIDE,
                minY.toFloat() / MODEL_SIDE,
                (maxX + 1).toFloat() / MODEL_SIDE,
                (maxY + 1).toFloat() / MODEL_SIDE,
            )
        } else null

        val centroid = if (sumW > 0.0) {
            NormalizedPoint(
                x = (sumX / sumW / MODEL_SIDE).toFloat(),
                y = (sumY / sumW / MODEL_SIDE).toFloat(),
            )
        } else null

        return HeadMaskFrame(
            timestamp = timestamp,
            maskWidth = MODEL_SIDE,
            maskHeight = MODEL_SIDE,
            sourceWidth = sourceWidth,
            sourceHeight = sourceHeight,
            confidenceMask = combined,
            bboxNormalized = bbox,
            centroidNormalized = centroid,
            pixelCount = thresholdedCount,
        )
    }

    companion object {
        private const val TAG = "MaskonHeadSegmenter"

        const val MODEL_ASSET_PATH = "mediapipe/selfie_multiclass_256x256.tflite"
        const val MODEL_SIDE = 256
        const val NUM_CLASSES = 6

        // Selfie Multiclass class indices (from MediaPipe model card).
        const val CLASS_BACKGROUND = 0
        const val CLASS_HAIR = 1
        const val CLASS_BODY_SKIN = 2
        const val CLASS_FACE_SKIN = 3
        const val CLASS_CLOTHES = 4
        const val CLASS_OTHERS = 5

        val HEAD_CLASSES = intArrayOf(CLASS_HAIR, CLASS_FACE_SKIN)

        /** 합산 confidence mask 가 head 픽셀로 간주되는 임계값 (0..255). */
        const val HEAD_PIXEL_THRESHOLD = 128
    }
}

/**
 * 한 frame 의 head segmentation 결과.
 *
 * 좌표계는 segmenter 입력 bitmap 기준 (rotation + mirror 적용 후, 모델 해상도 256x256).
 * bbox / centroid 는 mask 해상도에 정규화된 [0..1] 값.
 *
 * @property confidenceMask 합산 head mask. 길이 = maskWidth * maskHeight, byte 0..255
 *           (= hair conf + face-skin conf 픽셀별 max 후 0..255 양자화).
 * @property bboxNormalized [HeadSegmenter.HEAD_PIXEL_THRESHOLD] 이상 픽셀의 axis-aligned bbox.
 * @property centroidNormalized 임계값 이상 픽셀의 weighted centroid.
 * @property pixelCount 임계값 이상 픽셀 수 (silhouette area).
 */
data class HeadMaskFrame(
    val timestamp: Long,
    val maskWidth: Int,
    val maskHeight: Int,
    val sourceWidth: Int,
    val sourceHeight: Int,
    val confidenceMask: ByteBuffer,
    val bboxNormalized: RectF?,
    val centroidNormalized: NormalizedPoint?,
    val pixelCount: Int,
) {
    val isPresent: Boolean get() = pixelCount > 0
}

data class NormalizedPoint(val x: Float, val y: Float)
