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
import android.content.res.AssetManager
import com.google.android.filament.RenderableManager
import org.json.JSONObject
import com.google.android.filament.gltfio.AssetLoader
import com.google.android.filament.gltfio.FilamentAsset
import com.google.android.filament.gltfio.ResourceLoader
import com.google.android.filament.gltfio.UbershaderProvider
import com.google.android.filament.utils.Utils
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarkerResult
import com.maskon.maskon_core.expression.CoreExpressionControls
import com.maskon.maskon_core.expression.ExpressionControlCalibrator
import com.maskon.maskon_core.expression.ExpressionFrameInput
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.atomic.AtomicReference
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

    // Stage E — mouth_interior = black ellipsoid (face mesh internal volume backdrop, Apple Animoji
    // 패턴). 항상 visible — lip mesh 가 입 닫힌 상태에선 자연스럽게 가려주고, 입을 살짝만 벌려도
    // 그 갭으로 검정 backdrop 이 그대로 비쳐야 정상. 따라서 jawOpen threshold 토글은 폐기.
    private var mouthInteriorEntity: Int = 0

    // Phase B.PoC — jaw bone (inject_jaw_bone.py Stage 3b 출력). asset 의 "jaw" entity +
    // TransformManager instance. Animator 의 updateBoneMatrices() 가 skin matrix 갱신.
    private var jawEntity: Int = 0
    private var jawTransformInstance: Int = 0
    private var assetAnimator: com.google.android.filament.gltfio.Animator? = null
    // jaw 의 기본 translation (= hinge_mid). setTransform 시 회전 matrix 의 4th column 으로
    // 채워 원래 hinge 위치 보존 (없으면 jaw 가 (0,0,0) 으로 텔레포트 후 회전).
    private val jawDefaultTranslation: FloatArray = floatArrayOf(0f, 0f, 0f)
    // Phase A debug — jaw entity 검출 + setTransform wiring 검증용 sin wave 자동 회전.
    // Phase B 진입 시 false 로 두고 ExpressionControlCalibrator 의 jawOpen 매핑 활성.
    // 가시성: 활성 상태면 logcat 에 매초 한 줄 출력 — Phase B 진입 시 토글 잊지 않도록.
    // 2026-05-11: MediaPipe asset (face_landmarker.task) 누락 으로 인한 crash 가 진짜 원인
    // 이었음 (FaceAnalyzer.setupLandmarker tombstone 확인). asset 배포 후 wiring 활성화.
    private var debugJawWaveEnabled: Boolean = false
    private val debugStartedAtMs: Long = SystemClock.elapsedRealtime()
    private var lastJawDebugLogMs: Long = 0L

    /**
     * rigged GLB (`mask_tryon/<name>/mask.glb`) 의 bindCalibration matrix (cm 단위로 변환).
     * proxy bind space 의 vertex → target face space 변환. null 이면 raw GLB 모드 (기존
     * normalize+baseScale+meshYOffset 경로 사용).
     */
    private var bindCalibrationMatrix: PoseMatrix4? = null

    // ─── morph 적용 인프라 (rigged GLB 인 경우만 동작) ────────────────────────
    /**
     * GLB renderable 별 morph target 바인딩. [morphTargetNames] 가 비어있으면
     * 정적 mesh — morph 적용 skip 후 rigid 6DoF 만 동작 (legacy raw GLB 호환).
     */
    private data class MorphBinding(
        val entity: Int,
        val morphTargetNames: List<String>,
        /** 매 프레임 setMorphWeights 에 넘기는 작업용 buffer — index = morphTargetNames index */
        val morphWeights: FloatArray,
    )
    private var glbRenderableBindings: List<MorphBinding> = emptyList()
    private val expressionCalibrator: ExpressionControlCalibrator = ExpressionControlCalibrator()
    /**
     * CameraPreviewView 의 FaceAnalyzer 콜백에서 publish 되는 latest face result.
     * frameCallback 이 매 프레임 polling 해서 morph 적용. AtomicReference 라 thread-safe.
     */
    private val latestFaceResult: AtomicReference<FaceLandmarkerResult?> = AtomicReference(null)
    private var lastMorphLogMs: Long = 0L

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
                    // rigged GLB 면 bindCalibration (proxy bind → target face cm) 만 적용.
                    // raw GLB 면 unit-cube normalize + baseScale + meshYOffset 적용 (기존 path).
                    val bindMatrix = bindCalibrationMatrix
                    val finalMatrix = if (bindMatrix != null) {
                        fused.pose.finalPoseMatrix.times(bindMatrix)
                    } else {
                        fused.pose.finalPoseMatrix
                            .times(meshYOffset)
                            .times(baseScale)
                    }
                    applyGlbRootTransform(finalMatrix)
                    setGlbVisible(true)

                    // morph 적용 — rigged GLB 일 때만 작동. face landmarker fresh 에서만
                    // 의미있음 (silhouette fallback 에는 blendshape 없음 → 0 weights).
                    // [DEBUG 2026-05-10] mask.glb 파편화 진단용 — morph 끄고 neutral mesh 만
                    // 렌더해서 mesh 자체가 coherent 한지 확인. 정상이면 morph delta 가 원인,
                    // 비정상이면 bindCalibration / bbox / scale 문제.
                    if (source == PoseSource.FACE_LANDMARKER && !DEBUG_DISABLE_MORPH) {
                        applyMorphWeightsFromLatestFace()
                    }

                    // Phase A — jaw bone wiring 검증용 자동 sin wave. jawTransformInstance != 0
                    // 일 때만 동작 (rigged GLB 만). Phase B 진입 시 debugJawWaveEnabled=false 로
                    // 끄고 ExpressionControlCalibrator 의 jawOpen 매핑 활성.
                    if (debugJawWaveEnabled && jawTransformInstance != 0) {
                        val nowJaw = SystemClock.uptimeMillis()
                        if (nowJaw - lastJawDebugLogMs > 1000L) {
                            Log.d(TAG, "🟡 DEBUG JAW WAVE ACTIVE — Phase A mode, disable debugJawWaveEnabled for Phase B")
                            lastJawDebugLogMs = nowJaw
                        }
                        applyDebugJawSinWave()
                    }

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

            // rigged bundle (mask_tryon/<name>/mask.glb) 면 같은 디렉터리의 mask.rig.json 의
            // bindCalibration matrix 를 cm 단위로 변환해 load. 있으면 normalize/baseScale/meshYOffset
            // 우회하고 bindCalibration × pose.finalPose 만으로 placement.
            bindCalibrationMatrix = loadBindCalibrationCm(assetPath)
            if (bindCalibrationMatrix == null) {
                // raw GLB path — 기존 logic. mesh local → unit cube → ×baseScale 로 cm 단위.
                normalizeAssetToUnitCube(asset)
            }

            // morph 바인딩 구축 — rigged GLB (mask_tryon/<name>/mask.glb) 만 morph targets
            // 보유. raw GLB (sample_masks/<name>.glb) 는 morphTargetCount=0 이라 binding 비고
            // morph 적용 skip → rigid 6DoF 만 동작 (기존 동작과 동일).
            buildMorphBindings(asset)

            // Stage E — mouth_interior (black ellipsoid) entity 검출 후 항상 visible. 입 닫힘 시는
            // lip mesh 가 자연스럽게 가려주고, 살짝 벌릴 때부터 backdrop 노출. 토글 불필요.
            mouthInteriorEntity = findMouthInteriorEntity(asset)
            if (mouthInteriorEntity != 0) {
                setEntityLayerVisible(mouthInteriorEntity, true)
            }

            // Phase B.PoC — jaw bone wiring 검출. inject_jaw_bone.py 출력 GLB 면 skin{joints=2}
            // + entity name "jaw" 존재. raw GLB 면 skinCount=0, jawEntity=0 → debug wave skip.
            val inst = asset.instance
            val skinCount = inst.skinCount
            val jointCounts = (0 until skinCount).map { inst.getJointCountAt(it) }
            jawEntity = asset.getFirstEntityByName("jaw")
            jawTransformInstance = if (jawEntity != 0) {
                engine.transformManager.getInstance(jawEntity)
            } else 0
            assetAnimator = inst.animator
            // jaw 의 기본 transform 의 translation 캐싱 — Stage D 에서 jaw node 에
            // translation=hinge_mid 적용했음. column-major 4x4 의 [12..14] 가 translation.
            if (jawTransformInstance != 0) {
                val out = FloatArray(16)
                engine.transformManager.getTransform(jawTransformInstance, out)
                jawDefaultTranslation[0] = out[12]
                jawDefaultTranslation[1] = out[13]
                jawDefaultTranslation[2] = out[14]
                Log.i(TAG, "jaw default translation = (${"%.4f".format(jawDefaultTranslation[0])}, " +
                    "${"%.4f".format(jawDefaultTranslation[1])}, ${"%.4f".format(jawDefaultTranslation[2])})")
            }
            val totalMorphTargets = glbRenderableBindings.sumOf { it.morphTargetNames.size }

            val loadMs = (SystemClock.elapsedRealtimeNanos() - started) / 1_000_000.0
            val morphRenderables = glbRenderableBindings.count { it.morphTargetNames.isNotEmpty() }
            Log.i(
                TAG,
                "GLB loaded asset=$assetPath bytes=${bytes.size} " +
                    "entities=${glbRenderableEntities.size} morphRenderables=$morphRenderables " +
                    "rigged=${bindCalibrationMatrix != null} " +
                    "skinCount=$skinCount jointCounts=$jointCounts " +
                    "jawEntity=$jawEntity jawInst=$jawTransformInstance " +
                    "morphTargets=$totalMorphTargets " +
                    "load=${"%.2f".format(loadMs)}ms",
            )
            true
        } catch (e: Exception) {
            Log.e(TAG, "loadGlbFromAsset failed: $assetPath", e)
            false
        }
    }

    /**
     * rigged bundle 의 mask.rig.json 에서 bindCalibration.matrixColumnMajor 를 읽어
     * cm 단위로 변환된 PoseMatrix4 반환. raw GLB 또는 rig.json 없으면 null.
     *
     * Tripo3D / auto_rig 출력은 m 단위인데 우리 system 은 cm. matrix 의 scale 부분 +
     * translation 부분만 ×100 (homogenous w 행은 그대로).
     */
    private fun loadBindCalibrationCm(glbAssetPath: String): PoseMatrix4? {
        // mask_tryon/<name>/mask.glb → mask_tryon/<name>/mask.rig.json
        if (!glbAssetPath.endsWith("/mask.glb")) return null
        val rigPath = glbAssetPath.removeSuffix("mask.glb") + "mask.rig.json"
        return try {
            val text = context.assets.open(rigPath).use { it.bufferedReader().readText() }
            val root = JSONObject(text)
            val bind = root.optJSONObject("bindCalibration") ?: return null
            val matrix = bind.optJSONArray("matrixColumnMajor") ?: return null
            if (matrix.length() != 16) return null
            val raw = FloatArray(16) { matrix.getDouble(it).toFloat() }
            // m → cm 변환: column-major 에서 bottom row (index 3, 7, 11, 15) 외 모두 ×100.
            val cm = FloatArray(16)
            for (i in 0 until 16) {
                cm[i] = if (i in setOf(3, 7, 11, 15)) raw[i] else raw[i] * 100f
            }
            Log.i(
                TAG,
                "bindCalibration loaded from $rigPath: " +
                    "scale~${"%.2f".format(cm[0])}cm trans=(${"%.2f".format(cm[12])}, " +
                    "${"%.2f".format(cm[13])}, ${"%.2f".format(cm[14])})cm",
            )
            PoseMatrix4.fromColumnMajor(cm)
        } catch (e: Exception) {
            Log.w(TAG, "loadBindCalibrationCm failed for $glbAssetPath: ${e.message}")
            null
        }
    }

    /**
     * Phase A — jaw entity 의 TransformManager.setTransform wiring 검증용. 자동 sin wave
     * (±15°, 0.5 Hz) 로 jaw bone X-axis 회전. ExpressionControlCalibrator 연동 없이
     * 시각적으로 jaw 가 흔들리면 wiring 검증 끝 (Phase B 진입 신호).
     *
     * jaw bone 의 IBM 은 translation(-hinge_mid) 라 local origin 이 hinge_mid 에 위치
     * → setTransform 의 rotationX 가 hinge 기준 회전. mandible hinge 동작 일치.
     */
    private fun applyDebugJawSinWave() {
        if (!debugJawWaveEnabled) return
        val instance = jawTransformInstance
        if (instance == 0) return
        val anim = assetAnimator ?: return

        val tSec = (SystemClock.elapsedRealtime() - debugStartedAtMs) / 1000.0
        // 단방향 jaw open + TMJ anterior slide (real anatomy 의 condyle translation).
        // simple rotation 만 적용 시 chin 이 backward (retrusion) 으로 — 사용자 보고 "뒤로
        // 후진". real TMJ 동작: jaw open 시 condyle 이 articular eminence 따라 anterior slide
        // → chin 이 forward+down trajectory. fix: rotation 후 jaw node 의 translation 의 Z 에
        // anterior slide (openFraction × max_slide) 추가.
        val openFraction = (kotlin.math.sin(tSec * 2.0 * Math.PI * 0.5) + 1.0) * 0.5  // 0~1
        val angleRad = (openFraction * Math.toRadians(20.0)).toFloat()  // 0 ~ +20°
        val tmjAnteriorSlide = (openFraction * 0.020).toFloat()  // 0 ~ +2.0cm forward slide (Z+)
        val c = kotlin.math.cos(angleRad)
        val s = kotlin.math.sin(angleRad)
        // X-axis rotation + jaw default translation (=hinge_mid) + anterior slide.
        // 4th column 의 Z = hinge_mid.z + slide. jaw 의 effective hinge 가 forward 로 이동 →
        // chin 의 trajectory 가 forward+down.
        val mat = floatArrayOf(
            1f, 0f, 0f, 0f,
            0f, c, s, 0f,
            0f, -s, c, 0f,
            jawDefaultTranslation[0],
            jawDefaultTranslation[1],
            jawDefaultTranslation[2] + tmjAnteriorSlide,
            1f,
        )
        engine.transformManager.setTransform(instance, mat)
        anim.updateBoneMatrices()
    }

    /**
     * Phase B — ExpressionControlCalibrator 의 jawOpen weight (0~1) 를 jaw bone X-axis 회전
     * + TMJ anterior slide 로 매핑. Phase A 의 sin wave 와 동일 mat 구조, openFraction 만
     * 사용자 입모양에서 유도. setMorphWeights 의 jawOpen 은 0 강제 (bone+morph double motion 방지).
     */
    private fun setJawAngle(jawOpenWeight: Float) {
        val instance = jawTransformInstance
        if (instance == 0) return
        val anim = assetAnimator ?: return
        val openFraction = jawOpenWeight.coerceIn(0f, 1f)
        val angleRad = (openFraction * Math.toRadians(20.0)).toFloat()
        val tmjAnteriorSlide = (openFraction * 0.020f)
        val c = kotlin.math.cos(angleRad)
        val s = kotlin.math.sin(angleRad)
        val mat = floatArrayOf(
            1f, 0f, 0f, 0f,
            0f, c, s, 0f,
            0f, -s, c, 0f,
            jawDefaultTranslation[0],
            jawDefaultTranslation[1],
            jawDefaultTranslation[2] + tmjAnteriorSlide,
            1f,
        )
        engine.transformManager.setTransform(instance, mat)
        anim.updateBoneMatrices()
    }

    private fun buildMorphBindings(asset: FilamentAsset) {
        val rm = engine.renderableManager
        val bindings = mutableListOf<MorphBinding>()
        for (entity in asset.renderableEntities) {
            val instance = rm.getInstance(entity)
            if (instance == 0) continue
            val morphTargetCount = rm.getMorphTargetCount(instance)
            if (morphTargetCount <= 0) {
                bindings += MorphBinding(entity, emptyList(), FloatArray(0))
                continue
            }
            val names = asset.getMorphTargetNames(entity).take(morphTargetCount).toList()
            val stableNames = names.filter { it.isNotBlank() }
            // 일부만 named 면 morph 적용 skip (이름 매핑 못 함). 전부 named 인 경우만 활성.
            val activeNames = if (stableNames.size == morphTargetCount) stableNames else emptyList()
            bindings += MorphBinding(
                entity = entity,
                morphTargetNames = activeNames,
                morphWeights = FloatArray(activeNames.size),
            )
        }
        glbRenderableBindings = bindings
    }

    /**
     * CameraPreviewView 의 FaceAnalyzer 콜백이 매 frame 호출.
     * latest result 만 보관 — 실제 morph 계산은 frameCallback 에서 (rendering thread).
     */
    fun pushFaceFrame(result: FaceLandmarkerResult) {
        if (destroyed) return
        latestFaceResult.set(result)
    }

    private fun applyMorphWeightsFromLatestFace() {
        val result = latestFaceResult.get() ?: return
        val controlScores = buildRigControlScoreMap(result)
        if (controlScores.isEmpty()) return

        val jawOpenWeight = controlScores[normalizeMorphName(CoreExpressionControls.JAW_OPEN)] ?: 0f

        // Phase B — jaw bone 매핑. rigged GLB (jawTransformInstance != 0) 일 때만 실효.
        // morph 의 jawOpen 은 setMorphWeights 전에 0 강제 → bone 과 double motion 방지.
        setJawAngle(jawOpenWeight)
        val jawOpenMorphKey = normalizeMorphName(CoreExpressionControls.JAW_OPEN)

        val bindings = glbRenderableBindings.filter { it.morphTargetNames.isNotEmpty() }
        if (bindings.isEmpty()) return

        val rm = engine.renderableManager
        val startedNs = SystemClock.elapsedRealtimeNanos()
        var updated = 0
        for (binding in bindings) {
            val instance = rm.getInstance(binding.entity)
            if (instance == 0) continue
            for (i in binding.morphTargetNames.indices) {
                val name = normalizeMorphName(binding.morphTargetNames[i])
                val raw = controlScores[name] ?: 0f
                // bone 으로 처리하는 jawOpen 은 morph 에서 0 — Phase C 의 v8 morph 결합 시 중요.
                binding.morphWeights[i] = if (name == jawOpenMorphKey) 0f else raw
            }
            try {
                rm.setMorphWeights(instance, binding.morphWeights, 0)
                updated += 1
            } catch (t: Throwable) {
                Log.w(TAG, "setMorphWeights failed entity=${binding.entity}", t)
            }
        }

        val nowMs = SystemClock.uptimeMillis()
        if (updated > 0 && nowMs - lastMorphLogMs > 1000L) {
            val elapsedUs = (SystemClock.elapsedRealtimeNanos() - startedNs) / 1_000.0
            val firstWeights = bindings.first().morphWeights.take(6).joinToString(",") { "%.2f".format(it) }
            Log.d(
                TAG,
                "morph updated entities=$updated targets=${bindings.first().morphTargetNames.size} " +
                    "first6=[$firstWeights] elapsed=${"%.1f".format(elapsedUs)}us",
            )
            lastMorphLogMs = nowMs
        }
    }

    private fun buildRigControlScoreMap(result: FaceLandmarkerResult): Map<String, Float> {
        val rawBlendshapes = buildBlendshapeScoreMap(result)
        if (rawBlendshapes.isEmpty()) return emptyMap()

        val controlFrame = expressionCalibrator.update(
            ExpressionFrameInput(
                blendshapes = rawBlendshapes,
                trackingConfidence = estimateTrackingConfidence(result),
                // 정밀 yaw/pitch/roll/headMotion 은 향후 fused.pose 에서 추출. baseline 안정성에
                // 영향 주는 신호라 일단 0 으로 두면 calibrator 는 motion 게이트가 항상 통과되어
                // baseline 갱신이 활발해지는 정도. 표정 정확도 자체에는 직접 영향 없음.
                yawDegrees = 0f,
                pitchDegrees = 0f,
                rollDegrees = 0f,
                headMotion = 0f,
            )
        )
        if (!controlFrame.baselineReady) return emptyMap()

        val rawControls = controlFrame.controls
        // Phase 1 — smile suppression by jawOpen: 입 벌리고 있을 때 smile morph 비활성
        // 사용자 명시 (2026-05-11): 입 벌릴 때는 smile 적용 안 됨, 입 모양 유지.
        val jawOpenWeight = rawControls[CoreExpressionControls.JAW_OPEN] ?: 0f
        val mouthClosedFactor = (1f - jawOpenWeight).coerceIn(0f, 1f)
        val controls = rawControls.toMutableMap()
        // Phase C — smile 좌우 평균화. mediapipe 가 사용자 표정 / 카메라 각도 미세 비대칭에 의해
        // SMILE_LEFT/RIGHT weight 를 다르게 emit. mesh delta 자체는 대칭이라도 input weight 가
        // 다르면 시각상 입꼬리 비대칭. 평균화로 흡수 (2026-05-12 사용자 보고 대응).
        val smileLeftRaw = rawControls[CoreExpressionControls.SMILE_LEFT] ?: 0f
        val smileRightRaw = rawControls[CoreExpressionControls.SMILE_RIGHT] ?: 0f
        val smileAvg = (smileLeftRaw + smileRightRaw) * 0.5f * mouthClosedFactor
        controls[CoreExpressionControls.SMILE_LEFT] = smileAvg
        controls[CoreExpressionControls.SMILE_RIGHT] = smileAvg
        // pucker 도 입을 다문 상태에서만 활성 — jawOpen 시 입술이 forward 로 돌출하면
        // 비현실 (사용자 보고 2026-05-12 "입 벌리고 뽀뽀하면 이상해").
        controls[CoreExpressionControls.PUCKER] =
            (rawControls[CoreExpressionControls.PUCKER] ?: 0f) * mouthClosedFactor

        // 13 morph target name (red_hair mask.rig.json) 과 9 control 매핑.
        // 여러 morph 가 같은 control 을 공유 (e.g. mouthFrownLeft + mouthFrownRight ← FROWN).
        return buildMap {
            // 정규화된 control 이름 자체 (`jawOpen` 등 — MaskFilamentRenderer 호환)
            putControl(CoreExpressionControls.JAW_OPEN, controls)
            putControl(CoreExpressionControls.SMILE_LEFT, controls)
            putControl(CoreExpressionControls.SMILE_RIGHT, controls)
            putControl(CoreExpressionControls.WINK_LEFT, controls)
            putControl(CoreExpressionControls.WINK_RIGHT, controls)
            putControl(CoreExpressionControls.FROWN, controls)
            putControl(CoreExpressionControls.EYE_WIDE, controls)
            putControl(CoreExpressionControls.PUCKER, controls)

            // morph target 이름 → control alias
            putAlias("mouthSmileLeft", CoreExpressionControls.SMILE_LEFT, controls)
            putAlias("mouthSmileRight", CoreExpressionControls.SMILE_RIGHT, controls)
            putAlias("eyeBlinkLeft", CoreExpressionControls.WINK_LEFT, controls)
            putAlias("eyeBlinkRight", CoreExpressionControls.WINK_RIGHT, controls)
            putAlias("mouthFrownLeft", CoreExpressionControls.FROWN, controls)
            putAlias("mouthFrownRight", CoreExpressionControls.FROWN, controls)
            putAlias("eyeWideLeft", CoreExpressionControls.EYE_WIDE, controls)
            putAlias("eyeWideRight", CoreExpressionControls.EYE_WIDE, controls)
            putAlias("mouthPucker", CoreExpressionControls.PUCKER, controls)
            // brow morphs — ExpressionControlCalibrator 의 9 control 에 brow 없음. raw blendshape
            // 사용해 직접 매핑. brow detection 정확도가 낮으므로 정밀 calibration 은 향후.
            putRaw("browInnerUp", rawBlendshapes)
            putRaw("browDownLeft", rawBlendshapes)
            putRaw("browDownRight", rawBlendshapes)
        }
    }

    private fun MutableMap<String, Float>.putControl(
        controlName: String,
        controls: Map<String, Float>,
    ) {
        put(normalizeMorphName(controlName), controls[controlName] ?: 0f)
    }

    private fun MutableMap<String, Float>.putAlias(
        morphName: String,
        controlName: String,
        controls: Map<String, Float>,
    ) {
        put(normalizeMorphName(morphName), controls[controlName] ?: 0f)
    }

    private fun MutableMap<String, Float>.putRaw(
        morphName: String,
        rawBlendshapes: Map<String, Float>,
    ) {
        // raw blendshape 키는 MediaPipe naming 그대로 (browInnerUp 등) — normalize 후 저장.
        put(normalizeMorphName(morphName), rawBlendshapes[morphName] ?: 0f)
    }

    private fun buildBlendshapeScoreMap(result: FaceLandmarkerResult): Map<String, Float> {
        val blendshapes = result.faceBlendshapes()
        if (!blendshapes.isPresent || blendshapes.get().isEmpty()) return emptyMap()
        val categories = blendshapes.get()[0]
        val scores = HashMap<String, Float>(categories.size)
        for (category in categories) {
            val name = category.categoryName()
            if (name.isNotEmpty()) scores[name] = category.score()
        }
        return scores
    }

    private fun estimateTrackingConfidence(result: FaceLandmarkerResult): Float {
        val landmarks = result.faceLandmarks().firstOrNull() ?: return 0f
        val presences = landmarks.mapNotNull { it.presence().orElse(null) }
        if (presences.isEmpty()) return 1f
        return presences.average().toFloat().coerceIn(0f, 1f)
    }

    /** morph target 이름을 case-insensitive 매핑 키로 정규화. */
    private fun normalizeMorphName(name: String): String =
        name.lowercase().filter { it.isLetterOrDigit() }

    /** GLB 의 entity 중 mouth backdrop sub-mesh 찾기. "mouth_interior" (v8 plane), "mouth_cavity"
     * (Stage E lip-seam shared cavity), "black_skull" (Stage E inside-out shell) 매칭. */
    private fun findMouthInteriorEntity(asset: FilamentAsset): Int {
        for (entity in asset.entities) {
            val name = asset.getName(entity) ?: continue
            if (name.contains("mouth_interior", ignoreCase = true) ||
                name.contains("mouth_cavity", ignoreCase = true) ||
                name.contains("black_skull", ignoreCase = true)
            ) {
                Log.i(TAG, "mouth backdrop entity found: name=$name entity=$entity")
                return entity
            }
        }
        return 0
    }

    /** Layer mask 토글 — visible=true 면 0x01 layer, false 면 0x00 (rendering skip). */
    private fun setEntityLayerVisible(entity: Int, visible: Boolean) {
        if (entity == 0) return
        val rm = engine.renderableManager
        val instance = rm.getInstance(entity)
        if (instance == 0) return
        try {
            rm.setLayerMask(instance, 0xFF, if (visible) 0x01 else 0x00)
        } catch (t: Throwable) {
            Log.w(TAG, "setEntityLayerVisible($entity, $visible) failed", t)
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
        glbRenderableBindings = emptyList()
        bindCalibrationMatrix = null
        mouthInteriorEntity = 0
        jawEntity = 0
        jawTransformInstance = 0
        assetAnimator = null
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

        // [DEBUG] morph apply 일시 차단 — true 면 neutral pose 만 렌더. 디버그 시 toggle.
        private const val DEBUG_DISABLE_MORPH: Boolean = false
    }
}
