package com.maskon.maskon_core

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.view.Choreographer
import android.view.SurfaceHolder
import android.view.SurfaceView
import com.google.android.filament.Engine
import com.google.android.filament.EntityManager
import com.google.android.filament.LightManager
import com.google.android.filament.View
import com.google.android.filament.android.UiHelper
import com.google.android.filament.utils.ModelViewer
import com.google.android.filament.utils.Utils
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Head-swap 전용 GLB 렌더러.
 *
 * MaskFilamentRenderer (얼굴 morph 식 face filter) 와 별개로, head-swap 정체성에 맞춘
 * **rigid 6DoF transform 만** 적용하는 렌더러. 사용자 머리 morph 가 아니라 머리 자체를
 * GLB 로 통째 교체하므로 mask bundle (.indices.bin / .uvs.bin / .parent_map.bin) 불필요.
 *
 * 주요 책임:
 *   - GLB 를 assets 경로에서 직접 로드 (mask_tryon bundle 거치지 않음)
 *   - 매 프레임 [HeadPoseTracker.currentPose] 조회 → [FusedHeadPose] 의 source 별 정책으로
 *     GLB root entity transform 결정
 *   - Filament view 를 alpha-blended 로 설정하여 카메라 PreviewView 위에 합성
 *   - 백그라운드 → 포그라운드 사이클에서 ModelViewer 자체를 tear down + 재생성. PlatformView
 *     dispose 가 안 일어나도 native crash 안 나도록.
 *
 * Source 별 렌더링 정책:
 *   - [PoseSource.FACE_LANDMARKER]: face matrix (6DoF) 직접 적용 — 정밀
 *   - [PoseSource.SILHOUETTE_FALLBACK]: silhouette 추정 pose 적용 — rotation 정밀도 낮음.
 *     향후 옆/뒷모습 전용 보간/IMU fusion 추가 여지
 *   - [PoseSource.STALE]: GLB 숨김 — 익명성 위험 표시 (1프레임도 leak 불가하므로 정직하게 숨김)
 */
class HeadSwapRenderer(
    private val context: Context,
    private val surfaceView: SurfaceView,
    private val poseTracker: HeadPoseTracker,
) {

    @Volatile private var modelViewer: ModelViewer? = null
    private lateinit var choreographer: Choreographer
    private var glbRootEntity: Int = 0
    private var glbRenderableEntities: IntArray = intArrayOf()
    private var glbVisible: Boolean = true
    private var lastSourceLogged: PoseSource? = null
    private var lastDebugLogMs: Long = 0L
    @Volatile private var destroyed: Boolean = false
    private var glbBuffer: ByteBuffer? = null
    private var keyLightEntity: Int = 0
    private var fillLightEntity: Int = 0

    /** surfaceCreated 후 자동 reload 위해 최근 로드한 asset path 캐시. */
    private var lastLoadedAsset: String? = null

    /**
     * 앱 백그라운드 → 포그라운드 시 surface destroy/recreate. Filament 가 같은 Engine 위에서
     * surface 재attach 시도 시 native crash (SEGV_MAPERR 0x0 in libfilament-jni).
     * 매 사이클마다 Engine 자체를 destroy + recreate 해야 native state 깨끗.
     *
     * Engine.destroy() (instance method) 가 모든 내부 자원 해제 — scene/model/swap chain 등.
     * 우리는 그 후 ModelViewer reference 만 null 처리.
     */
    @Volatile private var surfaceValid: Boolean = false
    private val mainHandler = Handler(Looper.getMainLooper())
    private val surfaceCallback = object : SurfaceHolder.Callback {
        override fun surfaceCreated(holder: SurfaceHolder) {
            Log.i(TAG, "surfaceCreated")
            if (destroyed) return
            // surface 재생성 — 항상 fresh ModelViewer + Engine.
            if (modelViewer == null) {
                if (setupRendererPipeline()) {
                    lastLoadedAsset?.let { loadGlbFromAsset(it) }
                }
            }
            mainHandler.postDelayed({
                if (!destroyed) {
                    surfaceValid = true
                    Log.i(TAG, "surfaceValid=true after cooldown")
                }
            }, SURFACE_RECREATE_COOLDOWN_MS)
        }
        override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
            if (!destroyed && modelViewer != null) surfaceValid = true
        }
        override fun surfaceDestroyed(holder: SurfaceHolder) {
            Log.i(TAG, "surfaceDestroyed — tear down ModelViewer + Engine")
            surfaceValid = false
            teardownRendererPipeline()
        }
    }

    private val baseScale: PoseMatrix4 = PoseMatrix4.scale(
        HEAD_BASE_SCALE,
        HEAD_BASE_SCALE,
        HEAD_BASE_SCALE,
    )

    /**
     * GLB mesh center 와 face center 의 Y 차이 보정.
     *
     * `transformToUnitCube` 는 mesh axis-aligned bbox 의 중심을 origin 에 놓는다.
     * pink/red_hair GLB 는 머리 + 상체 포함이라 bbox center 가 가슴 부근. face center 는
     * mesh-local 기준 +Y 위쪽. face matrix 가 mesh origin 을 nose tip 에 두면 face 가
     * nose 보다 위로 솟음. 이를 -Y 로 평행이동하여 face center 를 nose 에 맞춤.
     */
    private val meshYOffset: PoseMatrix4 = PoseMatrix4.fromColumnMajor(
        floatArrayOf(
            1f, 0f, 0f, 0f,
            0f, 1f, 0f, 0f,
            0f, 0f, 1f, 0f,
            0f, MESH_FACE_Y_OFFSET_CM, 0f, 1f,
        ),
    )

    private val frameCallback = object : Choreographer.FrameCallback {
        override fun doFrame(currentTimeNanos: Long) {
            if (destroyed) return
            // 다음 프레임 예약은 가장 먼저 — 본 프레임에서 예외가 터져도 콜백이 끊기지 않게.
            choreographer.postFrameCallback(this)

            // surface invalid 또는 ModelViewer 미생성 상태면 render skip.
            if (!surfaceValid) return
            val mv = modelViewer ?: return

            mv.camera.lookAt(
                0.0, 0.0, 50.0,
                0.0, 0.0, 0.0,
                0.0, 1.0, 0.0,
            )

            val viewport = mv.view.viewport
            val aspect = if (viewport.height > 0) viewport.width.toDouble() / viewport.height else 9.0 / 16.0
            mv.camera.setProjection(
                PHONE_VERTICAL_FOV_DEGREES,
                aspect,
                1.0,
                1000.0,
                com.google.android.filament.Camera.Fov.VERTICAL,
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
                    applyGlbRootTransform(mv, finalMatrix)
                    setGlbVisible(true)

                    val now = SystemClock.uptimeMillis()
                    if (now - lastDebugLogMs > 1000L) {
                        val t = fused.pose.translation
                        Log.d(
                            TAG,
                            "transform source=${source.name} t=(${"%.3f".format(t.x)}, " +
                                "${"%.3f".format(t.y)}, ${"%.3f".format(t.z)}) " +
                                "scale=$HEAD_BASE_SCALE",
                        )
                        lastDebugLogMs = now
                    }
                }
            }

            try {
                mv.render(currentTimeNanos)
            } catch (t: Throwable) {
                Log.w(TAG, "render() threw — surface may be invalid", t)
            }
        }
    }

    init {
        try {
            Utils.init()
            // Surface lifecycle 콜백 먼저 등록. setupRendererPipeline 은 surface 가 ready 일 때
            // 또는 즉시 (surface 가 이미 살아있다면) 호출.
            surfaceView.holder.addCallback(surfaceCallback)
            val currentSurface = surfaceView.holder.surface
            if (currentSurface != null && currentSurface.isValid) {
                setupRendererPipeline()
                surfaceValid = true
            }

            choreographer = Choreographer.getInstance()
            choreographer.postFrameCallback(frameCallback)
            Log.i(TAG, "HeadSwapRenderer initialized")
        } catch (e: Exception) {
            Log.e(TAG, "Failed to initialize HeadSwapRenderer", e)
        }
    }

    /**
     * ModelViewer + Engine + Lights 신규 생성. surface 가 ready 일 때만 호출.
     *
     * @return 성공 여부. 실패 시 modelViewer 는 null 유지.
     */
    private fun setupRendererPipeline(): Boolean {
        return try {
            val uiHelper = UiHelper(UiHelper.ContextErrorPolicy.DONT_CHECK).apply {
                isOpaque = false
            }
            val mv = ModelViewer(surfaceView, Engine.create(), uiHelper)
            mv.view.blendMode = View.BlendMode.TRANSLUCENT
            mv.scene.skybox = null
            val options = mv.renderer.clearOptions
            options.clear = true
            options.clearColor = floatArrayOf(0f, 0f, 0f, 0f)
            mv.renderer.clearOptions = options
            mv.view.isPostProcessingEnabled = false

            val engine = mv.engine
            keyLightEntity = EntityManager.get().create().also { entity ->
                LightManager.Builder(LightManager.Type.DIRECTIONAL)
                    .color(1f, 1f, 1f)
                    .intensity(120_000f)
                    .direction(0.3f, -0.2f, -1f)
                    .castShadows(false)
                    .build(engine, entity)
                mv.scene.addEntity(entity)
            }
            fillLightEntity = EntityManager.get().create().also { entity ->
                LightManager.Builder(LightManager.Type.DIRECTIONAL)
                    .color(1f, 1f, 1f)
                    .intensity(70_000f)
                    .direction(-0.3f, 0.2f, -1f)
                    .castShadows(false)
                    .build(engine, entity)
                mv.scene.addEntity(entity)
            }

            modelViewer = mv
            Log.i(TAG, "renderer pipeline up")
            true
        } catch (e: Throwable) {
            Log.e(TAG, "setupRendererPipeline failed", e)
            modelViewer = null
            false
        }
    }

    /**
     * surface 잃을 때 호출. ModelViewer 의 native resource 정리.
     *
     * 주의: `scene.removeEntity` 호출이 두 번째 백그라운드 사이클에서 native SEGV_ACCERR 야기 —
     * Filament 가 surface destroy 시 내부적으로 일부 native state 를 freed/protected 메모리로
     * 두는 것으로 보임. 따라서 light entity 정리는 skip 하고 reference 만 null 처리. 약간의
     * native resource leak 이 cycle 마다 발생하지만 cycle 횟수가 많지 않으면 실용적.
     */
    private fun teardownRendererPipeline() {
        val mv = modelViewer
        modelViewer = null
        surfaceValid = false
        keyLightEntity = 0
        fillLightEntity = 0
        glbRootEntity = 0
        glbRenderableEntities = intArrayOf()
        glbVisible = true
        lastSourceLogged = null
        glbBuffer = null

        if (mv == null) return
        // 주의: engine.destroy() 호출하면 Flutter PlatformView teardown 흐름
        // (VirtualDisplayController.resetSurface → ViewGroup.removeAllViews →
        //  ModelViewer.onViewDetachedFromWindow → UiHelper.detach → destroySwapChain on
        //  destroyed Engine) 에서 IllegalStateException Java FATAL EXCEPTION 으로 app crash.
        // 따라서 Engine 은 destroy 하지 않음. 다음 sessoin Filament Core API refactor 시 통합 해결.
        try {
            mv.destroyModel()
        } catch (t: Throwable) {
            Log.w(TAG, "destroyModel skipped", t)
        }
    }

    /**
     * Assets 경로에서 GLB 직접 로드. mask_tryon bundle 거치지 않음.
     *
     * @param assetPath e.g. "sample_masks/pink_hair.glb"
     * @return 성공 여부
     */
    fun loadGlbFromAsset(assetPath: String): Boolean {
        val mv = modelViewer ?: run {
            // 아직 ModelViewer 가 없는 경우 — surfaceCreated 후 자동 로드되도록 캐시만 설정.
            lastLoadedAsset = assetPath
            return false
        }
        return try {
            val started = SystemClock.elapsedRealtimeNanos()
            // openFd 는 미압축 asset 만 지원. .glb 는 noCompress 미설정이면 압축 저장되므로
            // 일반 stream API 로 읽어 압축 자동 해제.
            val bytes = context.assets.open(assetPath).use { it.readBytes() }
            val length = bytes.size
            val buf = ByteBuffer.allocateDirect(length).order(ByteOrder.nativeOrder())
            buf.put(bytes)
            buf.position(0)
            mv.loadModelGlb(buf)
            mv.transformToUnitCube()
            glbBuffer = buf
            lastLoadedAsset = assetPath

            val asset = mv.asset
            if (asset == null) {
                Log.w(TAG, "GLB load returned null asset for $assetPath")
                return false
            }
            glbRootEntity = asset.root
            glbRenderableEntities = asset.entities

            val loadMs = (SystemClock.elapsedRealtimeNanos() - started) / 1_000_000.0
            Log.i(
                TAG,
                "GLB loaded asset=$assetPath bytes=$length entities=${glbRenderableEntities.size} " +
                    "load=${"%.2f".format(loadMs)}ms",
            )
            true
        } catch (e: Exception) {
            Log.e(TAG, "loadGlbFromAsset failed: $assetPath", e)
            false
        }
    }

    private fun applyGlbRootTransform(mv: ModelViewer, matrix: PoseMatrix4) {
        val root = glbRootEntity
        if (root == 0) return
        val tm = try { mv.engine.transformManager } catch (_: Throwable) { return }
        val instance = try { tm.getInstance(root) } catch (_: Throwable) { return }
        if (instance == 0) return
        try { tm.setTransform(instance, matrix.toColumnMajorArray()) } catch (_: Throwable) {}
    }

    private fun setGlbVisible(visible: Boolean) {
        if (visible == glbVisible) return
        val mv = modelViewer ?: return
        if (glbRenderableEntities.isEmpty()) return
        try {
            val rm = mv.engine.renderableManager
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
            if (::choreographer.isInitialized) {
                choreographer.removeFrameCallback(frameCallback)
            }
        } catch (t: Throwable) {
            Log.w(TAG, "removeFrameCallback failed", t)
        }
        try {
            surfaceView.holder.removeCallback(surfaceCallback)
        } catch (t: Throwable) {
            Log.w(TAG, "removeSurfaceCallback failed", t)
        }
        surfaceValid = false

        teardownRendererPipeline()
        lastLoadedAsset = null
    }

    companion object {
        private const val TAG = "MaskonHeadSwapRender"

        const val HEAD_BASE_SCALE: Float = 44.4f
        const val MESH_FACE_Y_OFFSET_CM: Float = -13.7f
        const val PHONE_VERTICAL_FOV_DEGREES: Double = 70.0

        /** surfaceCreated 후 swap chain 재구성 대기 시간 (ms). 짧으면 native crash 위험. */
        const val SURFACE_RECREATE_COOLDOWN_MS: Long = 200L
    }
}
