package com.maskon.maskon_core

import android.content.Context
import android.graphics.SurfaceTexture
import android.os.SystemClock
import android.util.Log
import android.view.Choreographer
import android.view.Surface
import android.view.TextureView
import com.google.android.filament.Camera
import com.google.android.filament.Engine
import com.google.android.filament.EntityManager
import com.google.android.filament.LightManager
import com.google.android.filament.Renderer
import com.google.android.filament.Scene
import com.google.android.filament.SwapChain
import com.google.android.filament.SwapChainFlags
import com.google.android.filament.View
import com.google.android.filament.Viewport
import com.google.android.filament.gltfio.AssetLoader
import com.google.android.filament.gltfio.FilamentAsset
import com.google.android.filament.gltfio.ResourceLoader
import com.google.android.filament.gltfio.UbershaderProvider
import com.google.android.filament.utils.Utils
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.max

/**
 * Head-swap 전용 GLB 렌더러 — Filament Core API 직접 관리.
 *
 * **TextureView 백엔드** — SurfaceView 의 setZOrderOnTop(true)/MediaOverlay 가 Flutter UI 를
 * 가리거나 (top), hole-punching 으로 카메라 PreviewView 를 검정으로 덮는 (mediaOverlay)
 * 양자택일 trade-off 회피. TextureView 는 일반 View tree 의 일원이라 alpha 합성이 자연스럽고
 * Flutter UI Stack 도 정상 layering. Filament UiHelper.attachTo(TextureView) 도 동일 패턴.
 *
 * 이전 ModelViewer + UiHelper 패턴은 백그라운드 → 포그라운드 사이클 시 libfilament-jni
 * SIGSEGV (UiHelper 의 OnAttachStateChangeListener 가 detach 호출). 본 클래스는
 * [Engine]/[Scene]/[View]/[Camera]/[Renderer] 를 한 번만 생성하여 lifetime 동안 유지하고,
 * [SwapChain] 만 [TextureView.SurfaceTextureListener] 에서 직접 create/destroy 하여
 * PlatformView 사이클을 견딘다.
 *
 * Source 별 렌더링 정책:
 *   - [PoseSource.FACE_LANDMARKER]: face matrix (6DoF) 직접 적용
 *   - [PoseSource.SILHOUETTE_FALLBACK]: silhouette 추정 pose 적용 (면 정밀도 낮음)
 *   - [PoseSource.STALE]: GLB 숨김 (1프레임 leak 도 불가)
 */
class HeadSwapRenderer(
    private val context: Context,
    private val textureView: TextureView,
    private val poseTracker: HeadPoseTracker,
) {

    // ─── lifetime 동안 유지되는 자원 ──────────────────────────────────────────
    private val engine: Engine = Engine.create()
    private val scene: Scene = engine.createScene()
    private val renderer: Renderer = engine.createRenderer().also { r ->
        val opts = r.clearOptions
        opts.clear = true
        opts.clearColor = floatArrayOf(0f, 0f, 0f, 0f)
        r.clearOptions = opts
    }
    private val view: View = engine.createView().apply {
        this.scene = this@HeadSwapRenderer.scene
        blendMode = View.BlendMode.TRANSLUCENT
        // ModelViewer default = true. false 로 두면 SurfaceFlinger 단계 alpha 합성과 충돌하여
        // 카메라 PreviewView 가 안 보이고 검정 배경에 GLB 만 떴음 (2026-05-09 리팩터 후 발견).
    }
    private val cameraEntity: Int = EntityManager.get().create()
    private val camera: Camera = engine.createCamera(cameraEntity).also { cam ->
        view.camera = cam
    }
    private val materialProvider: UbershaderProvider = UbershaderProvider(engine)
    private val assetLoader: AssetLoader =
        AssetLoader(engine, materialProvider, EntityManager.get())
    private val resourceLoader: ResourceLoader = ResourceLoader(engine)
    private val keyLightEntity: Int = EntityManager.get().create()
    private val fillLightEntity: Int = EntityManager.get().create()

    // ─── SwapChain / Surface 만 TextureView lifecycle 에 묶임 ─────────────────
    @Volatile private var swapChain: SwapChain? = null
    @Volatile private var surfaceWidth: Int = 0
    @Volatile private var surfaceHeight: Int = 0
    // SurfaceTexture 로부터 만든 Surface — swapchain destroy 후 release() 책임은 우리.
    private var renderSurface: Surface? = null

    // ─── GLB asset 상태 ────────────────────────────────────────────────────────
    private var currentAsset: FilamentAsset? = null
    private var glbRootEntity: Int = 0
    private var glbRenderableEntities: IntArray = intArrayOf()
    private var glbVisible: Boolean = true
    private var lastLoadedAsset: String? = null

    // ─── runtime 상태 ──────────────────────────────────────────────────────────
    private val choreographer: Choreographer = Choreographer.getInstance()
    @Volatile private var destroyed: Boolean = false
    private var lastSourceLogged: PoseSource? = null
    private var lastDebugLogMs: Long = 0L

    private val baseScale: PoseMatrix4 = PoseMatrix4.scale(
        HEAD_BASE_SCALE,
        HEAD_BASE_SCALE,
        HEAD_BASE_SCALE,
    )

    /**
     * GLB mesh center 와 face center 의 Y 차이 보정.
     * pink/red_hair GLB 는 머리 + 상체 포함이라 bbox center 가 가슴 부근이므로 -Y 평행이동.
     */
    private val meshYOffset: PoseMatrix4 = PoseMatrix4.fromColumnMajor(
        floatArrayOf(
            1f, 0f, 0f, 0f,
            0f, 1f, 0f, 0f,
            0f, 0f, 1f, 0f,
            0f, MESH_FACE_Y_OFFSET_CM, 0f, 1f,
        ),
    )

    private val surfaceTextureListener = object : TextureView.SurfaceTextureListener {
        override fun onSurfaceTextureAvailable(st: SurfaceTexture, width: Int, height: Int) {
            if (destroyed) return
            createSwapChainFor(st, width, height, "available")
        }

        override fun onSurfaceTextureSizeChanged(st: SurfaceTexture, width: Int, height: Int) {
            if (destroyed) return
            surfaceWidth = width
            surfaceHeight = height
            view.viewport = Viewport(0, 0, width, height)
            // 같은 SurfaceTexture 면 swapchain 재생성 불필요.
            Log.i(TAG, "surfaceTextureSizeChanged ${width}x$height")
        }

        override fun onSurfaceTextureDestroyed(st: SurfaceTexture): Boolean {
            if (destroyed) return true
            destroySwapChainAndSurface()
            // true 반환 → TextureView 가 SurfaceTexture release 책임 가져감.
            return true
        }

        override fun onSurfaceTextureUpdated(st: SurfaceTexture) { /* no-op */ }
    }

    private fun createSwapChainFor(st: SurfaceTexture, width: Int, height: Int, reason: String) {
        // 기존 swapchain/surface 정리 (재생성 케이스).
        destroySwapChainAndSurface()
        surfaceWidth = width
        surfaceHeight = height
        view.viewport = Viewport(0, 0, width, height)
        try {
            val surface = Surface(st)
            renderSurface = surface
            // CONFIG_TRANSPARENT — RGBA8 swapchain. TextureView.isOpaque=false 와 정합.
            swapChain = engine.createSwapChain(surface, SwapChainFlags.CONFIG_TRANSPARENT)
            Log.i(TAG, "swapChain created ($reason, CONFIG_TRANSPARENT) ${width}x$height")
        } catch (t: Throwable) {
            Log.e(TAG, "createSwapChain failed ($reason)", t)
            swapChain = null
            renderSurface?.release()
            renderSurface = null
        }
    }

    private fun destroySwapChainAndSurface() {
        val sc = swapChain
        swapChain = null
        if (sc != null) {
            try {
                engine.destroySwapChain(sc)
                engine.flushAndWait()
            } catch (t: Throwable) {
                Log.w(TAG, "destroySwapChain failed", t)
            }
        }
        val surface = renderSurface
        renderSurface = null
        if (surface != null) {
            try { surface.release() } catch (t: Throwable) {
                Log.w(TAG, "Surface.release failed", t)
            }
        }
        if (sc != null) Log.i(TAG, "swapChain destroyed")
    }

    private val frameCallback = object : Choreographer.FrameCallback {
        override fun doFrame(frameTimeNanos: Long) {
            if (destroyed) return
            // 다음 프레임 예약은 가장 먼저 — 본 프레임에서 예외가 터져도 콜백이 끊기지 않게.
            choreographer.postFrameCallback(this)

            val sc = swapChain ?: return
            if (surfaceWidth == 0 || surfaceHeight == 0) return

            // 매 프레임 카메라 + 투영 갱신 (viewport 변경 대응).
            //
            // [좌표계 정합 — 2026-05-10]
            // MediaPipe Face Landmarker 의 facialTransformationMatrixes() 는 face 위치를
            // **카메라 origin 기준 cm 단위**로 돌려준다 (face_z ≈ -30 ~ -60 cm 가 일반적).
            // Filament 카메라를 (0,0,0) 에 두고 -Z 방향을 보게 해 MediaPipe 카메라와 정렬하면,
            // mesh 가 face translation 위치에 그대로 놓이고 시각 거리 = 실제 face 거리 가 된다.
            //
            // 이전 설정은 camera at (0,0,50) → mesh distance ≈ 100cm (face 가 진짜 있는 50cm 의 2배).
            // 이로 인해 apparent size + motion 진폭이 모두 ½ 로 압축됐었다.
            camera.lookAt(
                0.0, 0.0, 0.0,
                0.0, 0.0, -1.0,
                0.0, 1.0, 0.0,
            )
            val aspect = surfaceWidth.toDouble() / surfaceHeight.toDouble()
            camera.setProjection(
                PHONE_VERTICAL_FOV_DEGREES,
                aspect,
                NEAR_PLANE_CM,
                FAR_PLANE_CM,
                Camera.Fov.VERTICAL,
            )

            val fused = poseTracker.currentPose()
            val source = fused?.source

            if (source != lastSourceLogged) {
                Log.i(TAG, "pose source -> ${source ?: "NONE"}")
                lastSourceLogged = source
            }

            when (source) {
                null, PoseSource.STALE -> setGlbVisible(false)
                PoseSource.FACE_LANDMARKER, PoseSource.SILHOUETTE_FALLBACK -> {
                    val finalMatrix = fused.pose.finalPoseMatrix
                        .times(meshYOffset)
                        .times(baseScale)
                    applyGlbRootTransform(finalMatrix)
                    setGlbVisible(true)

                    val now = SystemClock.uptimeMillis()
                    if (now - lastDebugLogMs > 1000L) {
                        val t = fused.pose.translation
                        // mesh world center ≈ face translation + rotation·(0,-13.7,0).
                        // 실측 시 mesh 가 화면 어디에 놓이는지 직관 확인용.
                        val finalTrans = finalMatrix.toColumnMajorArray()
                        Log.d(
                            TAG,
                            "transform source=${source.name} faceT=(${"%.2f".format(t.x)}, " +
                                "${"%.2f".format(t.y)}, ${"%.2f".format(t.z)})cm " +
                                "meshWorldT=(${"%.2f".format(finalTrans[12])}, " +
                                "${"%.2f".format(finalTrans[13])}, ${"%.2f".format(finalTrans[14])}) " +
                                "scale=$HEAD_BASE_SCALE viewport=${surfaceWidth}x$surfaceHeight",
                        )
                        lastDebugLogMs = now
                    }
                }
            }

            try {
                if (renderer.beginFrame(sc, frameTimeNanos)) {
                    renderer.render(view)
                    renderer.endFrame()
                }
            } catch (t: Throwable) {
                Log.w(TAG, "render() threw", t)
            }
        }
    }

    init {
        setupLights()
        // TextureView 가 이미 available 이면 즉시 swapchain 생성, 아니면 listener 가 처리.
        textureView.surfaceTextureListener = surfaceTextureListener
        if (textureView.isAvailable) {
            val st = textureView.surfaceTexture
            if (st != null) {
                createSwapChainFor(st, textureView.width, textureView.height, "init-available")
            }
        }
        choreographer.postFrameCallback(frameCallback)
        Log.i(TAG, "HeadSwapRenderer initialized (TextureView backend)")
    }

    private fun setupLights() {
        LightManager.Builder(LightManager.Type.DIRECTIONAL)
            .color(1f, 1f, 1f)
            .intensity(120_000f)
            .direction(0.3f, -0.2f, -1f)
            .castShadows(false)
            .build(engine, keyLightEntity)
        scene.addEntity(keyLightEntity)

        LightManager.Builder(LightManager.Type.DIRECTIONAL)
            .color(1f, 1f, 1f)
            .intensity(70_000f)
            .direction(-0.3f, 0.2f, -1f)
            .castShadows(false)
            .build(engine, fillLightEntity)
        scene.addEntity(fillLightEntity)
    }

    /**
     * Assets 경로에서 GLB 직접 로드. 기존 asset 이 있으면 release 후 교체.
     *
     * @param assetPath e.g. "sample_masks/pink_hair.glb"
     * @return 성공 여부
     */
    fun loadGlbFromAsset(assetPath: String): Boolean {
        if (destroyed) return false
        return try {
            val started = SystemClock.elapsedRealtimeNanos()
            val bytes = context.assets.open(assetPath).use { it.readBytes() }
            val buf = ByteBuffer.allocateDirect(bytes.size).order(ByteOrder.nativeOrder()).apply {
                put(bytes)
                position(0)
            }

            // 기존 asset 정리.
            releaseCurrentAsset()

            val asset = assetLoader.createAsset(buf)
            if (asset == null) {
                Log.w(TAG, "createAsset returned null for $assetPath")
                return false
            }
            // 동기 로드 — asyncCancelLoad race 회피. 머리 GLB 는 5MB 이내라 sync 도 OK.
            resourceLoader.loadResources(asset)
            asset.releaseSourceData()

            scene.addEntities(asset.entities)
            currentAsset = asset
            glbRootEntity = asset.root
            glbRenderableEntities = asset.entities
            glbVisible = true
            lastLoadedAsset = assetPath

            // mesh local 좌표 → unit cube 정규화. 이후 frame 에서 baseScale(44.4) 곱해 cm 단위로.
            normalizeAssetToUnitCube(asset)

            val loadMs = (SystemClock.elapsedRealtimeNanos() - started) / 1_000_000.0
            Log.i(
                TAG,
                "GLB loaded asset=$assetPath bytes=${bytes.size} " +
                    "entities=${glbRenderableEntities.size} load=${"%.2f".format(loadMs)}ms",
            )
            true
        } catch (e: Exception) {
            Log.e(TAG, "loadGlbFromAsset failed: $assetPath", e)
            false
        }
    }

    private fun releaseCurrentAsset() {
        val asset = currentAsset ?: return
        try {
            scene.removeEntities(asset.entities)
        } catch (t: Throwable) {
            Log.w(TAG, "removeEntities failed", t)
        }
        try {
            assetLoader.destroyAsset(asset)
        } catch (t: Throwable) {
            Log.w(TAG, "destroyAsset failed", t)
        }
        currentAsset = null
        glbRootEntity = 0
        glbRenderableEntities = intArrayOf()
    }

    /**
     * GLB 의 axis-aligned bbox 의 중심을 origin 으로, 최장 변을 2.0 으로 맞추는 root transform.
     * ModelViewer.transformToUnitCube 와 동등.
     */
    private fun normalizeAssetToUnitCube(asset: FilamentAsset) {
        val center = asset.boundingBox.center // FloatArray(3)
        val halfExtent = asset.boundingBox.halfExtent
        val maxHalfExtent = max(max(halfExtent[0], halfExtent[1]), halfExtent[2])
        if (maxHalfExtent <= 0f) return
        val scale = 1f / maxHalfExtent
        val matrix = floatArrayOf(
            scale, 0f, 0f, 0f,
            0f, scale, 0f, 0f,
            0f, 0f, scale, 0f,
            -center[0] * scale, -center[1] * scale, -center[2] * scale, 1f,
        )
        val tm = engine.transformManager
        val instance = tm.getInstance(asset.root)
        if (instance != 0) tm.setTransform(instance, matrix)
    }

    private fun applyGlbRootTransform(matrix: PoseMatrix4) {
        val root = glbRootEntity
        if (root == 0) return
        val tm = engine.transformManager
        val instance = tm.getInstance(root)
        if (instance == 0) return
        try {
            tm.setTransform(instance, matrix.toColumnMajorArray())
        } catch (_: Throwable) {
            // transform 적용 실패는 silent — 다음 frame 에서 재시도.
        }
    }

    private fun setGlbVisible(visible: Boolean) {
        if (visible == glbVisible) return
        if (glbRenderableEntities.isEmpty()) return
        try {
            val rm = engine.renderableManager
            for (entity in glbRenderableEntities) {
                val instance = rm.getInstance(entity)
                if (instance != 0) {
                    rm.setLayerMask(instance, 0xFF, if (visible) 0x01 else 0x00)
                }
            }
            glbVisible = visible
        } catch (t: Throwable) {
            Log.w(TAG, "setGlbVisible($visible) failed", t)
        }
    }

    fun destroy() {
        if (destroyed) return
        destroyed = true

        try {
            choreographer.removeFrameCallback(frameCallback)
        } catch (t: Throwable) {
            Log.w(TAG, "removeFrameCallback failed", t)
        }
        try {
            // TextureView 가 dispose 되면 onSurfaceTextureDestroyed 가 우리 listener 를
            // 호출하지만, 명시적 dispose path 에서는 listener 자체를 detach.
            if (textureView.surfaceTextureListener === surfaceTextureListener) {
                textureView.surfaceTextureListener = null
            }
        } catch (t: Throwable) {
            Log.w(TAG, "detach surfaceTextureListener failed", t)
        }

        // SwapChain + Surface 정리.
        destroySwapChainAndSurface()

        // GPU 작업 모두 flush.
        try { engine.flushAndWait() } catch (t: Throwable) { Log.w(TAG, "flushAndWait failed", t) }

        // Asset / loader 정리.
        try { resourceLoader.asyncCancelLoad() } catch (_: Throwable) {}
        try { resourceLoader.evictResourceData() } catch (_: Throwable) {}
        releaseCurrentAsset()
        try { assetLoader.destroy() } catch (t: Throwable) { Log.w(TAG, "assetLoader.destroy failed", t) }
        try { resourceLoader.destroy() } catch (t: Throwable) { Log.w(TAG, "resourceLoader.destroy failed", t) }
        try { materialProvider.destroyMaterials() } catch (_: Throwable) {}
        try { materialProvider.destroy() } catch (t: Throwable) { Log.w(TAG, "materialProvider.destroy failed", t) }

        // Lights / scene / view / camera / renderer / engine.
        try { scene.removeEntity(keyLightEntity) } catch (_: Throwable) {}
        try { scene.removeEntity(fillLightEntity) } catch (_: Throwable) {}
        try { engine.destroyEntity(keyLightEntity) } catch (_: Throwable) {}
        try { engine.destroyEntity(fillLightEntity) } catch (_: Throwable) {}
        EntityManager.get().destroy(keyLightEntity)
        EntityManager.get().destroy(fillLightEntity)

        try { engine.destroyCameraComponent(cameraEntity) } catch (t: Throwable) { Log.w(TAG, "destroyCameraComponent failed", t) }
        EntityManager.get().destroy(cameraEntity)
        try { engine.destroyView(view) } catch (t: Throwable) { Log.w(TAG, "destroyView failed", t) }
        try { engine.destroyScene(scene) } catch (t: Throwable) { Log.w(TAG, "destroyScene failed", t) }
        try { engine.destroyRenderer(renderer) } catch (t: Throwable) { Log.w(TAG, "destroyRenderer failed", t) }
        try { engine.destroy() } catch (t: Throwable) { Log.w(TAG, "engine.destroy failed", t) }

        lastLoadedAsset = null
        Log.i(TAG, "HeadSwapRenderer destroyed")
    }

    companion object {
        private const val TAG = "MaskonHeadSwapRender"

        init {
            // Filament native libs 로드 (filament-jni, gltfio-jni, filament-utils-jni).
            // class 초기화 시점에 먼저 실행되어야 instance property 의 Engine.create() 가 동작.
            Utils.init()
        }

        const val HEAD_BASE_SCALE: Float = 44.4f
        const val MESH_FACE_Y_OFFSET_CM: Float = -13.7f
        const val PHONE_VERTICAL_FOV_DEGREES: Double = 70.0

        private const val NEAR_PLANE_CM: Double = 1.0
        private const val FAR_PLANE_CM: Double = 1000.0
    }
}
