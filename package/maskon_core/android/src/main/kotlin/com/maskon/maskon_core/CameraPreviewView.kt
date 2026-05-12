package com.maskon.maskon_core

import android.content.Context
import android.graphics.PixelFormat
import android.util.Log
import android.view.View
import android.view.SurfaceView
import android.widget.FrameLayout
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugin.platform.PlatformView
import java.io.File

/**
 * Track A ?ㅼ떆媛?移대찓???꾨━酉?PlatformView.
 *
 * 梨낆엫:
 *   - CameraX Preview usecase 濡????꾨㈃ 移대찓???곸긽??Flutter ?붾㈃???꾩?
 *   - ???꾨㈃ ?꾪솚 (switchCamera)
 *
 * 鍮꾩콉??(?꾩냽 Stage):
 *   - ?쇨뎬 ?쒕뱶留덊겕 (Stage 4 ?먯꽌 ImageAnalysis usecase 異붽?)
 *   - GL 留덉뒪???ㅻ쾭?덉씠 (Stage 5/6)
 *
 * [LifecycleOwner ?먯껜 援ы쁽 ?댁쑀]
 *   PlatformView ??Activity/Fragment ??lifecycle 洹몃옒?꾩뿉 ?먮룞 ?몄엯?섏?
 *   ?딆쑝誘濡? CameraX `bindToLifecycle` ???섍만 owner 瑜?吏곸젒 留뚮뱾??view
 *   ?앹꽦/?뚭눼 ??대컢??留욎떠 ?곹깭瑜?紐곗븘 以??
 *
 * [MethodChannel 紐낅챸 洹쒖튃]
 *   "com.maskon.maskon/camera/<viewId>" ??PlatformView ?몄뒪?댁뒪蹂?怨좎쑀 梨꾨꼸.
 *   Flutter ??`AndroidView.onPlatformViewCreated(id)` 肄쒕갚?먯꽌 媛숈? ?대쫫?쇰줈
 *   ?앹꽦??1:1 留ㅽ븨.
 */
class CameraPreviewView(
    private val context: Context,
    messenger: BinaryMessenger,
    viewId: Int,
    creationParams: Map<String, Any?>?,
) : PlatformView, LifecycleOwner {

    private val frameLayout = FrameLayout(context).apply {
        layoutParams = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        )
        clipChildren = false
        clipToPadding = false
    }

    private val previewView: PreviewView = PreviewView(context).apply {
        layoutParams = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        )
        scaleType = PreviewView.ScaleType.FILL_CENTER
        implementationMode = PreviewView.ImplementationMode.COMPATIBLE
    }

    private val filamentSurfaceView = SurfaceView(context).apply {
        layoutParams = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        )
        setZOrderMediaOverlay(true) // ?뚮윭??UI??媛由ъ? ?딄퀬, 移대찓??PreviewView蹂대떎???꾩뿉 洹몃젮吏?꾨줉 ?ㅼ젙
        holder.setFormat(PixelFormat.TRANSLUCENT)
    }
    private var overlayRenderer: MaskFilamentRenderer? = null

    private val lifecycleRegistry = LifecycleRegistry(this)
    override val lifecycle: Lifecycle get() = lifecycleRegistry

    private val channel: MethodChannel
    private var cameraProvider: ProcessCameraProvider? = null
    private var currentFacing: Int
    private var currentMaskId: String
    private val enableFaceAnalysis: Boolean

    // Stage 4 ???쒕뱶留덊겕 遺꾩꽍 愿???곹깭
    private var imageAnalysis: ImageAnalysis? = null
    private var faceAnalyzer: FaceAnalyzer? = null

    init {
        lifecycleRegistry.currentState = Lifecycle.State.CREATED

        val params = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        )
        frameLayout.addView(previewView, params)
        // Stage 9 寃? ?붾㈃ ?댁뒋 1李??섏젙:
        //   - MaskFilamentRenderer 媛 UiHelper(isOpaque=false) 濡?swapchain ??留뚮뱾?꾨줉 蹂寃?        //   - 洹몃옒??view tree ??attach ?덉쓣 ??移대찓??PreviewView ?꾩뿉 alpha ?⑹꽦??        //   - attach ?먯껜媛 ???섏뼱 ?덈뜕 ?댁쟾 ?곹깭?먯꽌??surfaceCreated 肄쒕갚?????섏꽌
        //     Filament Renderer 媛 swapchain ??留뚮뱾吏 紐삵빐 留덉뒪?ш? ?곸썝????蹂댁???        frameLayout.addView(filamentSurfaceView, params)
        frameLayout.addView(filamentSurfaceView, params)

        overlayRenderer = MaskFilamentRenderer(context, filamentSurfaceView)

        val initial = (creationParams?.get("cameraFacing") as? String) ?: "front"
        currentFacing = facingFromString(initial)
        currentMaskId = normalizeMaskId((creationParams?.get("maskId") as? String) ?: DEFAULT_MASK_ID)
        enableFaceAnalysis = (creationParams?.get("enableFaceAnalysis") as? Boolean) == true
        try {
            setMaskInternal(currentMaskId)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to load mask asset bundle: $currentMaskId", e)
        }
        Log.i(TAG, "init viewId=$viewId initialFacing=$initial maskId=$currentMaskId")

        channel = MethodChannel(messenger, "$CHANNEL_BASE/$viewId")
        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "switchCamera" -> {
                    currentFacing =
                        if (currentFacing == CameraSelector.LENS_FACING_FRONT)
                            CameraSelector.LENS_FACING_BACK
                        else
                            CameraSelector.LENS_FACING_FRONT
                    val label = stringFromFacing(currentFacing)
                    Log.i(TAG, "switchCamera -> $label")
                    try {
                        bindCamera()
                        result.success(label)
                    } catch (t: Throwable) {
                        Log.e(TAG, "switchCamera bind failed", t)
                        result.error("SWITCH_FAILED", t.message, t.stackTraceToString())
                    }
                }
                "getCurrentFacing" -> {
                    result.success(stringFromFacing(currentFacing))
                }
                "setMask" -> {
                    val requested = call.argument<String>("maskId")
                    if (requested.isNullOrBlank()) {
                        result.error("INVALID_ARGS", "maskId required", null)
                        return@setMethodCallHandler
                    }
                    try {
                        val normalized = normalizeMaskId(requested)
                        setMaskInternal(normalized)
                        currentMaskId = normalized
                        result.success(currentMaskId)
                    } catch (t: Throwable) {
                        Log.e(TAG, "setMask failed: $requested", t)
                        result.error("SET_MASK_FAILED", t.message, t.stackTraceToString())
                    }
                }
                "getCurrentMask" -> {
                    result.success(currentMaskId)
                }
                else -> result.notImplemented()
            }
        }

        // ?꾨━酉?酉곌? Flutter 履?attach ?섎뒗 ?쒖젏??STARTED 濡??щ젮??        // Preview usecase 媛 利됱떆 諛붿씤?⑸릺?꾨줉 ?쒕떎. ?ㅼ젣 RESUMED ??        // ProcessCameraProvider 媛 以鍮꾨릺??肄쒕갚 ?덉뿉???명똿.
        lifecycleRegistry.currentState = Lifecycle.State.STARTED
        frameLayout.post {
            frameLayout.requestLayout()
            previewView.requestLayout()
            filamentSurfaceView.requestLayout()
            startCamera()
        }
    }

    override fun getView(): View = frameLayout

    override fun dispose() {
        Log.i(TAG, "dispose")
        try {
            overlayRenderer?.destroy()
        } catch (t: Throwable) {
            Log.e(TAG, "overlayRenderer.destroy threw", t)
        }
        overlayRenderer = null

        try {
            cameraProvider?.unbindAll()
        } catch (t: Throwable) {
            Log.w(TAG, "unbindAll threw on dispose", t)
        }

        try {
            faceAnalyzer?.close()
        } catch (t: Throwable) {
            Log.e(TAG, "faceAnalyzer.close threw", t)
        }
        faceAnalyzer = null

        try {
            lifecycleRegistry.currentState = Lifecycle.State.DESTROYED
        } catch (t: Throwable) {
            Log.w(TAG, "lifecycle state change threw", t)
        }
        channel.setMethodCallHandler(null)
    }

    // ---------------------------------------------------------------

    private fun startCamera() {
        val providerFuture = ProcessCameraProvider.getInstance(context)
        providerFuture.addListener({
            try {
                cameraProvider = providerFuture.get()
                lifecycleRegistry.currentState = Lifecycle.State.RESUMED
                bindCamera()
            } catch (t: Throwable) {
                Log.e(TAG, "ProcessCameraProvider init failed", t)
            }
        }, ContextCompat.getMainExecutor(context))
    }

    private fun bindCamera() {
        val provider = cameraProvider ?: run {
            Log.w(TAG, "bindCamera: provider not yet ready ??will retry on init")
            return
        }

        val preview = Preview.Builder().build().also {
            it.setSurfaceProvider(previewView.surfaceProvider)
        }

        val selector = CameraSelector.Builder()
            .requireLensFacing(currentFacing)
            .build()

        // Stage 4 ??ImageAnalysis usecase 以鍮?
        overlayRenderer?.clearLandmarks()
        
        faceAnalyzer?.close()
        faceAnalyzer = null
        imageAnalysis = null
        val isFront = currentFacing == CameraSelector.LENS_FACING_FRONT
        val analyzer = createFaceAnalyzerIfAvailable(isFront)
        val ia = analyzer?.let { readyAnalyzer ->
            ImageAnalysis.Builder()
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                .build()
                .also { it.setAnalyzer(ContextCompat.getMainExecutor(context), readyAnalyzer) }
        }
        faceAnalyzer = analyzer
        imageAnalysis = ia

        try {
            provider.unbindAll()
            if (ia != null) {
                provider.bindToLifecycle(this, selector, preview, ia)
                Log.i(TAG, "bindCamera OK facing=${stringFromFacing(currentFacing)} (preview+analysis)")
            } else {
                provider.bindToLifecycle(this, selector, preview)
                Log.w(TAG, "bindCamera OK facing=${stringFromFacing(currentFacing)} (preview-only)")
            }
        } catch (t: Throwable) {
            Log.w(TAG, "bind preview+analysis failed, falling back to preview-only", t)
            try {
                provider.unbindAll()
                provider.bindToLifecycle(this, selector, preview)
                imageAnalysis = null
                faceAnalyzer?.close()
                faceAnalyzer = null
                Log.w(TAG, "Preview-only bind OK - expression tracking unavailable")
            } catch (t2: Throwable) {
                Log.e(TAG, "all bind attempts failed - no camera available", t2)
            }
        }
    }

    private fun createFaceAnalyzerIfAvailable(isFront: Boolean): FaceAnalyzer? {
        if (!enableFaceAnalysis) {
            Log.w(TAG, "Face analysis disabled by creationParams; using preview-only")
            return null
        }

        if (!FaceAnalyzer.isModelAvailable(context)) {
            Log.w(TAG, "Face analysis disabled because ${FaceAnalyzer.MODEL_ASSET_PATH} is not bundled")
            return null
        }

        return try {
            val analyzer = FaceAnalyzer(context, isFront) { result, _, _ ->
                overlayRenderer?.updateLandmarks(result)

                if (result.faceLandmarks().isNotEmpty()) {
                    val pts = result.faceLandmarks()[0]
                    if (System.currentTimeMillis() % 1000 < 35) {
                        Log.d(TAG, "Detected ${pts.size} face landmarks. Point 0: (${pts[0].x()}, ${pts[0].y()})")
                    }
                }
            }
            if (analyzer.isReady) analyzer else null
        } catch (t: Throwable) {
            Log.e(TAG, "FaceAnalyzer creation failed; using preview-only", t)
            null
        }
    }


    private fun facingFromString(s: String): Int = when (s.lowercase()) {
        "back" -> CameraSelector.LENS_FACING_BACK
        else -> CameraSelector.LENS_FACING_FRONT
    }

    private fun stringFromFacing(f: Int): String = when (f) {
        CameraSelector.LENS_FACING_BACK -> "back"
        else -> "front"
    }

    private fun setMaskInternal(maskId: String) {
        val dir = ensureMaskBundle(maskId)
        overlayRenderer?.loadMaskBundle(
            glbPath = File(dir, "mask.glb").absolutePath,
            indicesPath = File(dir, "mask.indices.bin").absolutePath,
            uvsPath = File(dir, "mask.uvs.bin").absolutePath,
            parentMapPath = File(dir, "mask.parent_map.bin").absolutePath,
        )
    }

    private fun ensureMaskBundle(maskId: String): File {
        val targetDir = File(context.filesDir, "mask_tryon/$maskId")
        if (!targetDir.exists() && !targetDir.mkdirs()) {
            throw IllegalStateException("Unable to create mask dir: ${targetDir.absolutePath}")
        }
        copyRequiredAsset("mask_tryon/$maskId/mask.glb", File(targetDir, "mask.glb"))
        copyOptionalAsset("mask_tryon/$maskId/mask.indices.bin", File(targetDir, "mask.indices.bin"))
        copyOptionalAsset("mask_tryon/$maskId/mask.uvs.bin", File(targetDir, "mask.uvs.bin"))
        copyOptionalAsset("mask_tryon/$maskId/mask.parent_map.bin", File(targetDir, "mask.parent_map.bin"))
        copyOptionalAsset("mask_tryon/$maskId/mask.face.jpg", File(targetDir, "mask.face.jpg"))
        copyOptionalAsset("mask_tryon/canonical_unlit.filamat", File(targetDir, "canonical_unlit.filamat"))
        return targetDir
    }

    private fun copyRequiredAsset(assetPath: String, target: File) {
        copyAssetIfMissing(assetPath, target)
    }

    private fun copyOptionalAsset(assetPath: String, target: File) {
        try {
            copyAssetIfMissing(assetPath, target)
        } catch (t: Throwable) {
            Log.w(TAG, "Optional mask asset missing: $assetPath")
        }
    }

    private fun copyAssetIfMissing(assetPath: String, target: File) {
        val expectedSize = context.assets.open(assetPath).use { input ->
            val buffer = ByteArray(8192)
            var total = 0L
            while (true) {
                val read = input.read(buffer)
                if (read <= 0) break
                total += read
            }
            total
        }
        if (target.exists() && target.length() == expectedSize) return
        context.assets.open(assetPath).use { input ->
            target.outputStream().use { output ->
                input.copyTo(output)
            }
        }
    }

    private fun normalizeMaskId(maskId: String): String {
        val normalized = maskId.lowercase()
        require(normalized in SUPPORTED_MASK_IDS) { "Unsupported maskId: $maskId" }
        return normalized
    }

    companion object {
        private const val TAG = "MaskonCameraPV"
        const val CHANNEL_BASE = "com.maskon.maskon/mask_tryon"
        const val VIEW_TYPE_ID = "maskon.mask_tryon.preview"
        private const val DEFAULT_MASK_ID = "red_hair"
        private val SUPPORTED_MASK_IDS = setOf("pink_hair", "red_hair")
    }
}
