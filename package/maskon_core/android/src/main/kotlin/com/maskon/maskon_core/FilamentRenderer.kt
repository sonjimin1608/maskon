package com.maskon.maskon_core

import android.content.Context
import android.util.Log
import android.view.Choreographer
import android.view.Surface
import android.view.SurfaceView
import com.google.android.filament.Camera
import com.google.android.filament.Engine
import com.google.android.filament.EntityManager
import com.google.android.filament.LightManager
import com.google.android.filament.Renderer
import com.google.android.filament.Scene
import com.google.android.filament.SwapChain
import com.google.android.filament.View
import com.google.android.filament.Viewport
import com.google.android.filament.android.UiHelper
import com.google.android.filament.gltfio.AssetLoader
import com.google.android.filament.gltfio.FilamentAsset
import com.google.android.filament.gltfio.ResourceLoader
import com.google.android.filament.gltfio.UbershaderProvider
import com.google.android.filament.utils.Utils
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugin.common.StandardMessageCodec
import io.flutter.plugin.platform.PlatformView
import io.flutter.plugin.platform.PlatformViewFactory
import java.io.File
import java.nio.ByteBuffer
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Filament PlatformView factory — Spike §2.2 prototype.
 *
 * 활성 [FilamentRenderer] 참조를 보유하여 [MaskonCorePlugin] 측 method channel 핸들러가
 * 위임 호출 가능하게 한다. (Phase 0 가정: 동시 활성 PlatformView 1개)
 */
class FilamentPlatformViewFactory : PlatformViewFactory(StandardMessageCodec.INSTANCE) {
    @Volatile var activeRenderer: FilamentRenderer? = null
        private set

    override fun create(context: Context, viewId: Int, args: Any?): PlatformView {
        val renderer = FilamentRenderer(context) { closing ->
            if (activeRenderer === closing) activeRenderer = null
        }
        activeRenderer = renderer
        return renderer
    }
}

/**
 * Filament 기반 GLB 렌더러 (Phase 0 §2.2 spike).
 *
 * - [SurfaceView] 위에 [Engine] / [Scene] / [View] / [Renderer] 를 셋업.
 * - [AssetLoader] (gltfio) 로 GLB 를 로드.
 * - Choreographer 기반 vsync 렌더 루프 + Y축 자동 회전 카메라.
 *
 * 비범위 (다음 Build A/C 에서 처리):
 * - Head pose / blendshape 적용
 * - Lighting harmonization (현재는 preview 용 다방향 directional light)
 * - Continuous body matting / composition pipeline
 */
class FilamentRenderer(
    private val context: Context,
    private val onDispose: (FilamentRenderer) -> Unit,
) : PlatformView, Choreographer.FrameCallback {

    private val surfaceView = SurfaceView(context)
    private val engine: Engine = Engine.create()
    private val scene: Scene = engine.createScene()
    private val cameraEntity: Int = EntityManager.get().create()
    private val camera: Camera = engine.createCamera(cameraEntity)
    private val renderer: Renderer = engine.createRenderer()
    private val view: View = engine.createView().apply {
        scene = this@FilamentRenderer.scene
        camera = this@FilamentRenderer.camera
    }
    private val materialProvider = UbershaderProvider(engine)
    private val assetLoader = AssetLoader(engine, materialProvider, EntityManager.get())
    private val resourceLoader = ResourceLoader(engine)
    private val choreographer: Choreographer = Choreographer.getInstance()
    private val uiHelper = UiHelper(UiHelper.ContextErrorPolicy.DONT_CHECK)

    private var swapChain: SwapChain? = null
    private var asset: FilamentAsset? = null
    private val previewLights: MutableList<Int> = mutableListOf()

    private var rotationStartNanos: Long = 0L
    private var rotationRadians: Double = 0.0
    private var assetCenter: FloatArray = floatArrayOf(0f, 0f, 0f)
    private var assetRadius: Float = 1f
    private var disposed: Boolean = false

    init {
        uiHelper.renderCallback = object : UiHelper.RendererCallback {
            override fun onNativeWindowChanged(surface: Surface) {
                swapChain?.let(engine::destroySwapChain)
                swapChain = engine.createSwapChain(surface)
            }
            override fun onDetachedFromSurface() {
                swapChain?.let(engine::destroySwapChain)
                swapChain = null
            }
            override fun onResized(width: Int, height: Int) {
                view.viewport = Viewport(0, 0, width, height)
                val aspect = if (height == 0) 1.0 else width.toDouble() / height.toDouble()
                camera.setProjection(45.0, aspect, 0.1, 1000.0, Camera.Fov.VERTICAL)
            }
        }
        uiHelper.attachTo(surfaceView)
        // SwapChain 전체를 매 프레임 opaque 검정으로 clear — viewport 외부 영역에
        // uninitialized GPU 메모리 (TV 노이즈) 가 보이는 현상 방지.
        renderer.clearOptions = Renderer.ClearOptions().apply {
            clear = true
            clearColor = floatArrayOf(0f, 0f, 0f, 1f)
        }
        addPreviewLights()
        // 초기 카메라 — asset 로드 전 기본 위치 (원점 z=2)
        camera.lookAt(0.0, 0.0, 2.5, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)
        choreographer.postFrameCallback(this)
    }

    private fun addPreviewLights() {
        addDirectionalLight(
            directionX = 0.0f,
            directionY = 0.0f,
            directionZ = -1.0f,
            intensity = 60_000.0f,
        )
        addDirectionalLight(
            directionX = 0.0f,
            directionY = 0.0f,
            directionZ = 1.0f,
            intensity = 45_000.0f,
        )
        addDirectionalLight(
            directionX = 1.0f,
            directionY = 0.0f,
            directionZ = 0.0f,
            intensity = 40_000.0f,
        )
        addDirectionalLight(
            directionX = -1.0f,
            directionY = 0.0f,
            directionZ = 0.0f,
            intensity = 40_000.0f,
        )
        addDirectionalLight(
            directionX = 0.0f,
            directionY = -1.0f,
            directionZ = 0.0f,
            intensity = 35_000.0f,
        )
        addDirectionalLight(
            directionX = 0.0f,
            directionY = 1.0f,
            directionZ = 0.0f,
            intensity = 28_000.0f,
        )
    }

    private fun addDirectionalLight(
        directionX: Float,
        directionY: Float,
        directionZ: Float,
        intensity: Float,
    ) {
        val light = EntityManager.get().create()
        LightManager.Builder(LightManager.Type.DIRECTIONAL)
            .color(1.0f, 0.96f, 0.92f)
            .intensity(intensity)
            .direction(directionX, directionY, directionZ)
            .castShadows(false)
            .build(engine, light)
        scene.addEntity(light)
        previewLights.add(light)
    }

    fun handleMethodCall(call: MethodCall, result: MethodChannel.Result) {
        if (disposed) {
            result.error("DISPOSED", "FilamentRenderer is disposed", null)
            return
        }
        when (call.method) {
            "loadMaskFromGlb" -> {
                val path = call.argument<String>("glbAssetPath")
                if (path.isNullOrEmpty()) {
                    result.error("INVALID_ARGS", "glbAssetPath required", null)
                    return
                }
                try {
                    result.success(loadGlbAsset(path))
                } catch (e: Throwable) {
                    Log.e(TAG, "loadGlbAsset failed", e)
                    result.error("LOAD_FAILED", e.message, e.stackTraceToString())
                }
            }
            "loadMaskFromGlbFile" -> {
                val path = call.argument<String>("glbFilePath")
                if (path.isNullOrEmpty()) {
                    result.error("INVALID_ARGS", "glbFilePath required", null)
                    return
                }
                try {
                    val file = File(path)
                    if (!file.isFile) {
                        result.error("FILE_NOT_FOUND", "GLB file does not exist: $path", null)
                        return
                    }
                    result.success(loadGlbFile(file))
                } catch (e: Throwable) {
                    Log.e(TAG, "loadGlbAsset failed", e)
                    result.error("LOAD_FAILED", e.message, e.stackTraceToString())
                }
            }
            "dispatch" -> {
                // §1.4 stub — head pose / blendshape / lighting 은 Build A (§4) 에서.
                Log.w(TAG, "dispatch called but not implemented — see todolist §4")
                result.notImplemented()
            }
            "reset" -> {
                disposeAsset()
                result.success(null)
            }
            else -> result.notImplemented()
        }
    }

    private fun loadGlbAsset(assetPath: String): Map<String, Any> {
        val readStartNanos = System.nanoTime()
        val bytes = context.assets.open(assetPath).use { it.readBytes() }
        val readEndNanos = System.nanoTime()
        return loadGlbBytes(bytes, assetPath, readStartNanos, readEndNanos)
    }

    private fun loadGlbFile(file: File): Map<String, Any> {
        val readStartNanos = System.nanoTime()
        val bytes = file.readBytes()
        val readEndNanos = System.nanoTime()
        return loadGlbBytes(bytes, file.absolutePath, readStartNanos, readEndNanos)
    }

    private fun loadGlbBytes(
        bytes: ByteArray,
        sourceLabel: String,
        readStartNanos: Long,
        readEndNanos: Long,
    ): Map<String, Any> {
        disposeAsset()

        val parseStartNanos = System.nanoTime()
        val buffer = ByteBuffer.wrap(bytes)
        val newAsset = assetLoader.createAsset(buffer)
            ?: throw IllegalStateException("AssetLoader.createAsset returned null for $sourceLabel")
        val parseEndNanos = System.nanoTime()

        val resourceStartNanos = System.nanoTime()
        resourceLoader.loadResources(newAsset)
        val resourceEndNanos = System.nanoTime()

        val renderableEntities = newAsset.renderableEntities
        scene.addEntities(renderableEntities)

        val bbox = newAsset.boundingBox
        val center = bbox.center
        val halfExtent = bbox.halfExtent
        val radius = sqrt(
            halfExtent[0] * halfExtent[0] +
                halfExtent[1] * halfExtent[1] +
                halfExtent[2] * halfExtent[2]
        )
        assetCenter = floatArrayOf(center[0], center[1], center[2])
        assetRadius = radius

        rotationStartNanos = System.nanoTime()
        rotationRadians = 0.0
        positionCamera()

        // GLB 원본 source data 해제 — 메모리 절감.
        newAsset.releaseSourceData()
        asset = newAsset

        return mapOf(
            "fileBytes" to bytes.size,
            "readMillis" to (readEndNanos - readStartNanos) / 1_000_000.0,
            "parseMillis" to (parseEndNanos - parseStartNanos) / 1_000_000.0,
            "resourceMillis" to (resourceEndNanos - resourceStartNanos) / 1_000_000.0,
            "totalMillis" to (resourceEndNanos - readStartNanos) / 1_000_000.0,
            "renderableCount" to renderableEntities.size,
            "entityCount" to newAsset.entities.size,
            "boundingRadius" to radius.toDouble(),
            "boundingCenter" to listOf(center[0].toDouble(), center[1].toDouble(), center[2].toDouble()),
        )
    }

    private fun positionCamera() {
        val distance = (assetRadius * 2.5f).coerceAtLeast(0.5f)
        val angleY = rotationRadians
        val cx = (assetCenter[0] + distance * sin(angleY)).toFloat()
        val cz = (assetCenter[2] + distance * cos(angleY)).toFloat()
        camera.lookAt(
            cx.toDouble(), assetCenter[1].toDouble(), cz.toDouble(),
            assetCenter[0].toDouble(), assetCenter[1].toDouble(), assetCenter[2].toDouble(),
            0.0, 1.0, 0.0,
        )
    }

    override fun doFrame(frameTimeNanos: Long) {
        if (disposed) return
        choreographer.postFrameCallback(this)
        if (asset != null) {
            val elapsed = (frameTimeNanos - rotationStartNanos) / 1_000_000_000.0
            // 0.4 rad/s ≈ 약 23도/초 자동 회전.
            rotationRadians = elapsed * 0.4
            positionCamera()
        }
        val sc = swapChain ?: return
        if (renderer.beginFrame(sc, frameTimeNanos)) {
            renderer.render(view)
            renderer.endFrame()
        }
    }

    private fun disposeAsset() {
        asset?.let { a ->
            scene.removeEntities(a.entities)
            assetLoader.destroyAsset(a)
        }
        asset = null
    }

    override fun getView(): android.view.View = surfaceView

    override fun dispose() {
        if (disposed) return
        disposed = true
        choreographer.removeFrameCallback(this)
        disposeAsset()
        uiHelper.detach()
        swapChain?.let { engine.destroySwapChain(it); swapChain = null }

        for (light in previewLights) {
            scene.removeEntity(light)
            engine.lightManager.destroy(light)
            EntityManager.get().destroy(light)
        }
        previewLights.clear()

        engine.destroyCameraComponent(cameraEntity)
        EntityManager.get().destroy(cameraEntity)
        engine.destroyRenderer(renderer)
        engine.destroyView(view)
        engine.destroyScene(scene)

        resourceLoader.asyncCancelLoad()
        resourceLoader.destroy()
        assetLoader.destroy()
        materialProvider.destroyMaterials()

        engine.destroy()
        onDispose(this)
    }

    companion object {
        private const val TAG = "FilamentRenderer"
        const val PLATFORM_VIEW_TYPE = "maskon/filament/view"
        init { Utils.init() }
    }
}
