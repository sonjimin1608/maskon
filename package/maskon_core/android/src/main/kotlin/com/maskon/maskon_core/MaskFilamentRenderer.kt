package com.maskon.maskon_core

import android.content.Context
import android.graphics.BitmapFactory
import android.os.SystemClock
import android.util.Log
import android.view.Choreographer
import android.view.SurfaceView
import com.google.android.filament.Box
import com.google.android.filament.Engine
import com.google.android.filament.EntityManager
import com.google.android.filament.IndexBuffer
import com.google.android.filament.Material
import com.google.android.filament.MaterialInstance
import com.google.android.filament.RenderableManager
import com.google.android.filament.Texture
import com.google.android.filament.TextureSampler
import com.google.android.filament.VertexBuffer
import com.google.android.filament.View
import com.google.android.filament.android.UiHelper
import com.google.android.filament.utils.ModelViewer
import com.google.android.filament.utils.Utils
import com.maskon.maskon_core.expression.CoreExpressionControls
import com.maskon.maskon_core.expression.ExpressionBaselinePolicy
import com.maskon.maskon_core.expression.ExpressionControlCalibrator
import com.maskon.maskon_core.expression.ExpressionFrameInput
import com.google.mediapipe.tasks.components.containers.NormalizedLandmark
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarkerResult
import java.io.File
import java.io.FileInputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.MappedByteBuffer
import java.nio.channels.FileChannel
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.sqrt
import org.json.JSONArray
import org.json.JSONObject

class MaskFilamentRenderer(
    private val context: Context,
    private val surfaceView: SurfaceView
) {
    private var modelViewer: ModelViewer? = null
    private lateinit var choreographer: Choreographer
    private val latestResult = AtomicReference<FaceLandmarkerResult?>(null)
    private var glbRootEntity: Int = 0
    private var glbRenderableEntities: IntArray = intArrayOf()
    private var glbRenderableBindings: List<RenderableRigBinding> = emptyList()
    private var glbVisible: Boolean = true
    private var faceVisibility: FaceTrackingVisibility = FaceTrackingVisibility.HIDDEN
    private val engineFaceLostPolicy = FaceLostStatePolicy<EnginePose>(holdMillis = FACE_LOST_HOLD_MS)
    private val proxyFaceLostPolicy = FaceLostStatePolicy<ProxyAttachmentPose>(holdMillis = FACE_LOST_HOLD_MS)
    private var lastMorphTimingLogUptimeMs: Long = 0L
    private var lastMorphBaselineLogUptimeMs: Long = 0L
    private var lastProxyAttachmentLogUptimeMs: Long = 0L
    private var lastCanonicalUploadTimestampMs: Long = Long.MIN_VALUE
    private var lastMorphApplyTimestampMs: Long = Long.MIN_VALUE
    private var cachedProxyPoseTimestampMs: Long = Long.MIN_VALUE
    private var cachedProxyPose: ProxyAttachmentPose? = null
    private var loggedFirstProxyAttachmentPose: Boolean = false
    private var glbRootTransformMissingLogged: Boolean = false
    private var rawScaleBaseline: Float? = null
    private var smoothedLiveScale: Float = 1f
    private var smoothedProxyRootScale: Float = 1f
    private var proxyScaleInitialized: Boolean = false
    private var softRecalibrationFramesRemaining: Int = 0
    private var lastPoseForMotion: EnginePose? = null
    private var lastProxyPoseForMotion: ProxyAttachmentPose? = null
    private var currentYawDegrees: Float = 0f
    private var currentPitchDegrees: Float = 0f
    private var currentRollDegrees: Float = 0f
    private var currentHeadMotion: Float = 0f
    private val expressionCalibrator = ExpressionControlCalibrator(
        baselinePolicy = ExpressionBaselinePolicy.VisibleFirst,
    )
    private var currentGlbBuffer: MappedByteBuffer? = null
    private var currentLoadState: LoadState = LoadState.IDLE
    private var currentMaskProfile: String = "unknown"
    private var currentMorphQuality: String = "unknown"
    private var currentShapePreserving: Boolean = false
    private var bindCalibrationMatrix: PoseMatrix4 = PoseMatrix4.identity()

    // Sub-stage 9-bis canonical geometry — gltfio 로드 GLB 의 geometry 를 우리가 관리하는
    // 동적 VertexBuffer/IndexBuffer 로 교체. position 은 매 프레임 갱신, uv/indices 는 정적.
    //
    // 1차 midpoint subdivision 적용:
    //   * Base 468 verts (인덱스 0..467) 는 MediaPipe landmark 로 직접 갱신.
    //   * 추가 verts (인덱스 468..) 는 부모 두 base vertex 의 중점 — parent_map.bin 사이드카로
    //     부모 인덱스를 알고, 매 프레임 base position 의 평균으로 위치 계산.
    private var canonicalVB: VertexBuffer? = null
    private var canonicalIB: IndexBuffer? = null
    private var canonicalPositions: ByteBuffer? = null   // direct, native-order, totalVertCount × float3
    private var canonicalPositionsFloat: java.nio.FloatBuffer? = null  // 위 ByteBuffer 의 FloatBuffer view (캐싱)
    private var canonicalPositionsArray: FloatArray? = null  // bulk put 용 워킹 배열 (totalVerts × 3, 1회 할당)
    private var canonicalParentA: IntArray? = null       // 새 vertex 의 첫 부모 인덱스 (length = newVertCount)
    private var canonicalParentB: IntArray? = null       // 새 vertex 의 둘째 부모 인덱스
    private var canonicalTotalVertCount: Int = 0         // base + new = total
    private var canonicalIndexCount: Int = 0
    private var canonicalReady: Boolean = false
    private var canonicalRenderableEntity: Int = 0       // setLayerMask 로 mesh visibility on/off
    private var canonicalVisible: Boolean = true         // 마지막 visibility 캐시 (중복 setLayerMask 회피)
    private var canonicalFaceTexture: Texture? = null    // baseColorMap 에 binding 된 face.jpg
    private var canonicalMaterial: Material? = null      // .filamat 로드된 unlit material
    private var canonicalMaterialInstance: MaterialInstance? = null  // 우리 instance
    private var legacyCanonicalMode: Boolean = false
    private var hybridCanonicalOuterMode: Boolean = false
    private var canonicalOwnsRenderableEntity: Boolean = false

    private val frameCallback = object : Choreographer.FrameCallback {
        override fun doFrame(currentTimeNanos: Long) {
            val mv = modelViewer ?: return
            choreographer.postFrameCallback(this)

            // [Sub-stage 9-bis 카메라 정합]
            // 메시는 origin 중심, ~16cm 폭. 정면에서 보려면 카메라가 +Z 쪽에 있어야 함.
            // ModelViewer 의 orbit manipulator 가 카메라를 마음대로 움직이는 것을
            // 매 프레임 lookAt 으로 무력화. (실제 phone 카메라 FOV 매칭은 Phase 5.)
            mv.camera.lookAt(
                0.0, 0.0, 0.5,    // eye = +Z 쪽 50cm
                0.0, 0.0, 0.0,    // 메시 중심 응시
                0.0, 1.0, 0.0,    // up = +Y
            )

            // Default live path: full GLB renderables stay intact. The old 468-vertex
            // overwrite path remains available only through the legacy helper below.
            val result = latestResult.get()
            val nowMs = SystemClock.uptimeMillis()
            val faceResult = freshFaceResult(result, nowMs)

            if (hybridCanonicalOuterMode) {
                renderHybridCanonicalOuterFrame(mv, faceResult, nowMs)
                modelViewer?.render(currentTimeNanos)
                return
            }

            if (legacyCanonicalMode) {
                if (faceResult != null && shouldUploadCanonicalFor(faceResult)) {
                    updateLegacyCanonicalPositions(faceResult.faceLandmarks()[0])
                }
                setLegacyCanonicalVisible(faceResult != null)
                modelViewer?.render(currentTimeNanos)
                return
            }

            if (currentMaskProfile == MOBILE_PROXY_MORPH_PROFILE) {
                renderMobileProxyMorphFrame(mv, faceResult, nowMs)
            } else {
                renderEnginePoseFrame(mv, faceResult, nowMs)
            }

            modelViewer?.render(currentTimeNanos)
        }
    }

    private data class RenderableRigBinding(
        val stableKey: String,
        val entity: Int,
        val morphTargetNames: Array<String>,
        val normalizedMorphTargetNames: List<String>,
        val morphWeights: FloatArray,
    )

    private fun freshFaceResult(
        result: FaceLandmarkerResult?,
        nowMs: Long,
    ): FaceLandmarkerResult? {
        if (result == null || result.faceLandmarks().isEmpty()) return null
        val ageMs = nowMs - result.timestampMs()
        if (ageMs > FACE_RESULT_STALE_MS) return null
        return result
    }

    private fun shouldUploadCanonicalFor(result: FaceLandmarkerResult): Boolean {
        val timestampMs = result.timestampMs()
        if (timestampMs == lastCanonicalUploadTimestampMs) return false
        lastCanonicalUploadTimestampMs = timestampMs
        return true
    }

    private fun shouldApplyMorphsFor(result: FaceLandmarkerResult): Boolean {
        val timestampMs = result.timestampMs()
        if (timestampMs == lastMorphApplyTimestampMs) return false
        lastMorphApplyTimestampMs = timestampMs
        return true
    }

    private fun renderMobileProxyMorphFrame(
        mv: ModelViewer,
        faceResult: FaceLandmarkerResult?,
        nowMs: Long,
    ) {
        val detectedPose = faceResult
            ?.let(::extractProxyAttachmentPose)
            ?.let(::smoothProxyAttachmentPose)
        val decision = proxyFaceLostPolicy.update(detectedPose, nowMs)
        handleFaceTrackingDecision(decision)

        val poseToRender = decision.pose
        if (decision.shouldRender && poseToRender != null) {
            updateProxyPoseDerivedControls(poseToRender)
            applyGlbRootTransform(mv, poseToRender.rootMatrix)
            maybeLogProxyAttachmentPose(poseToRender, decision.visibility, nowMs)
            setGlbVisible(true)

            if (faceResult != null && shouldApplyMorphsFor(faceResult)) {
                applyRenderableMorphWeights(faceResult)
            }
        } else {
            setGlbVisible(false)
        }
    }

    private fun renderHybridCanonicalOuterFrame(
        mv: ModelViewer,
        faceResult: FaceLandmarkerResult?,
        nowMs: Long,
    ) {
        val detectedPose = faceResult
            ?.let(::extractProxyAttachmentPose)
            ?.let { smoothProxyAttachmentPose(it, HYBRID_PROXY_ROOT_SCALE_EMA_ALPHA) }
        val decision = proxyFaceLostPolicy.update(detectedPose, nowMs)
        handleFaceTrackingDecision(decision)

        val poseToRender = decision.pose
        if (decision.shouldRender && poseToRender != null) {
            updateProxyPoseDerivedControls(poseToRender)
            applyGlbRootTransform(mv, poseToRender.rootMatrix)
            maybeLogProxyAttachmentPose(poseToRender, decision.visibility, nowMs)
            setGlbVisible(true)
            if (faceResult != null && shouldUploadCanonicalFor(faceResult)) {
                updateLegacyCanonicalPositions(faceResult.faceLandmarks()[0])
            }
            setLegacyCanonicalVisible(true)
        } else {
            setGlbVisible(false)
            setLegacyCanonicalVisible(false)
        }
    }

    private fun renderEnginePoseFrame(
        mv: ModelViewer,
        faceResult: FaceLandmarkerResult?,
        nowMs: Long,
    ) {
        val detectedPose = faceResult?.let(::extractEnginePose)
        val decision = engineFaceLostPolicy.update(detectedPose, nowMs)
        handleFaceTrackingDecision(decision)

        val poseToRender = decision.pose
        if (decision.shouldRender && poseToRender != null) {
            if (detectedPose != null) {
                updatePoseDerivedControls(detectedPose)
            }
            applyGlbRootTransform(mv, buildFinalRootMatrix(poseToRender, detectedPose != null))
            setGlbVisible(true)

            if (faceResult != null && detectedPose != null) {
                applyRenderableMorphWeights(faceResult)
            }
        } else {
            setGlbVisible(false)
        }
    }

    private fun handleFaceTrackingDecision(decision: FaceTrackingDecision<*>) {
        if (decision.requestSoftRecalibration) {
            beginSoftRecalibration()
        }
        if (faceVisibility != decision.visibility) {
            Log.i(TAG, "Face visibility transition: ${faceVisibility.name} -> " +
                "${decision.visibility.name} (lost=${decision.lostMillis}ms)")
            faceVisibility = decision.visibility
        }
    }

    enum class LoadState {
        IDLE,
        LOADED,
        LOAD_REJECTED_TOO_LARGE,
        LOAD_FAILED,
        OUT_OF_MEMORY,
    }

    data class LoadMaskResult(
        val state: LoadState,
        val maskId: String,
        val path: String,
        val sizeBytes: Long,
        val limitBytes: Long,
        val message: String,
    ) {
        val isSuccess: Boolean get() = state == LoadState.LOADED
    }

    /**
     * Renderable layer mask 토글로 mesh 표시 on/off.
     *
     * Filament 의 default visible layer 는 0x01. `setLayerMask(select=0xFF, values=0x01)` 이면
     * 정상 렌더, `values=0x00` 이면 어떤 layer 도 안 매칭되어 culled. 매 프레임 중복
     * set 회피를 위해 `canonicalVisible` 캐시.
     */
    private fun setLegacyCanonicalVisible(visible: Boolean) {
        if (visible == canonicalVisible) return
        if (!canonicalReady) return
        val mv = modelViewer ?: return
        if (canonicalRenderableEntity == 0) return
        try {
            val rm = mv.engine.renderableManager
            val instance = rm.getInstance(canonicalRenderableEntity)
            if (instance == 0) return
            rm.setLayerMask(instance, 0xFF, if (visible) 0x01 else 0x00)
            canonicalVisible = visible
        } catch (t: Throwable) {
            Log.w(TAG, "setLegacyCanonicalVisible($visible) failed", t)
        }
    }

    private fun setGlbVisible(visible: Boolean) {
        if (visible == glbVisible) return
        val mv = modelViewer ?: return
        val entities = glbRenderableEntities
        if (entities.isEmpty()) return
        try {
            val rm = mv.engine.renderableManager
            for (entity in entities) {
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

    init {
        try {
            Utils.init()
            // 카메라 PreviewView 위에 alpha 합성으로 그려야 하므로
            // swapchain 자체를 RGBA8(투명) 로 생성한다. 기본 ModelViewer 생성자는
            // isOpaque=true UiHelper 를 만들어 검정 배경 윈도우를 생성하므로
            // blendMode=TRANSLUCENT + clearAlpha=0 만으로는 카메라가 검게 덮인다.
            val uiHelper = UiHelper(UiHelper.ContextErrorPolicy.DONT_CHECK).apply {
                isOpaque = false
            }
            modelViewer = ModelViewer(surfaceView, Engine.create(), uiHelper)
            modelViewer?.let { mv ->
                mv.view.blendMode = View.BlendMode.TRANSLUCENT
                mv.scene.skybox = null
                val options = mv.renderer.clearOptions
                options.clear = true
                options.clearColor = floatArrayOf(0f, 0f, 0f, 0f)
                mv.renderer.clearOptions = options

                // Filament default 의 ACES tone mapping 이 midtones 를 살짝 lift 시켜
                // unlit 텍스처가 원본보다 밝게 보임. AR overlay 는 raw 색감이 정확하니
                // post-processing 비활성. (bloom/dithering/vignette 등 다 함께 꺼짐.)
                mv.view.isPostProcessingEnabled = false
            }

            choreographer = Choreographer.getInstance()
            choreographer.postFrameCallback(frameCallback)
            Log.i(TAG, "MaskFilamentRenderer initialized successfully")
        } catch (e: Exception) {
            Log.e(TAG, "Failed to initialize MaskFilamentRenderer", e)
        }
    }

    private fun loadGlb(maskId: String, absolutePath: String): LoadMaskResult {
        val file = File(absolutePath)
        val sizeBytes = file.length()
        if (sizeBytes > MAX_RUNTIME_GLB_BYTES) {
            val message = "state=LoadRejectedTooLarge maskId=$maskId path=$absolutePath " +
                "profile=$currentMaskProfile morphQuality=$currentMorphQuality " +
                "shapePreserving=$currentShapePreserving fallbackReason=glbOverHardLimit " +
                "size=$sizeBytes limit=$MAX_RUNTIME_GLB_BYTES"
            currentLoadState = LoadState.LOAD_REJECTED_TOO_LARGE
            Log.e(TAG, message)
            return LoadMaskResult(
                state = LoadState.LOAD_REJECTED_TOO_LARGE,
                maskId = maskId,
                path = absolutePath,
                sizeBytes = sizeBytes,
                limitBytes = MAX_RUNTIME_GLB_BYTES,
                message = message,
            )
        }
        if (sizeBytes > DEFAULT_RUNTIME_GLB_BYTES) {
            Log.w(TAG, "state=RuntimeGlbOverDefaultBudget maskId=$maskId path=$absolutePath " +
                "profile=$currentMaskProfile morphQuality=$currentMorphQuality " +
                "shapePreserving=$currentShapePreserving fallbackReason=glbOverDefaultBudget " +
                "size=$sizeBytes defaultLimit=$DEFAULT_RUNTIME_GLB_BYTES hardLimit=$MAX_RUNTIME_GLB_BYTES")
        }

        try {
            val startedNs = SystemClock.elapsedRealtimeNanos()
            val mappedBuffer = FileInputStream(file).channel.use { channel ->
                channel.map(FileChannel.MapMode.READ_ONLY, 0, sizeBytes)
            }
            currentGlbBuffer = mappedBuffer
            mappedBuffer.position(0)
            modelViewer?.loadModelGlb(mappedBuffer)
            val loadMs = (SystemClock.elapsedRealtimeNanos() - startedNs) / 1_000_000.0
            bindGlbRenderableRig(maskId, absolutePath, loadMs)
            currentLoadState = LoadState.LOADED
            val message = "state=Loaded maskId=$maskId path=$absolutePath size=$sizeBytes " +
                "profile=$currentMaskProfile morphQuality=$currentMorphQuality " +
                "shapePreserving=$currentShapePreserving fallbackReason=none " +
                "limit=$MAX_RUNTIME_GLB_BYTES load=${String.format("%.2f", loadMs)}ms"
            Log.i(TAG, message)
            return LoadMaskResult(
                state = LoadState.LOADED,
                maskId = maskId,
                path = absolutePath,
                sizeBytes = sizeBytes,
                limitBytes = MAX_RUNTIME_GLB_BYTES,
                message = message,
            )
        } catch (oom: OutOfMemoryError) {
            currentGlbBuffer = null
            currentLoadState = LoadState.OUT_OF_MEMORY
            val message = "state=OutOfMemory maskId=$maskId path=$absolutePath size=$sizeBytes " +
                "profile=$currentMaskProfile morphQuality=$currentMorphQuality " +
                "shapePreserving=$currentShapePreserving fallbackReason=outOfMemory " +
                "limit=$MAX_RUNTIME_GLB_BYTES"
            Log.e(TAG, message, oom)
            return LoadMaskResult(
                state = LoadState.OUT_OF_MEMORY,
                maskId = maskId,
                path = absolutePath,
                sizeBytes = sizeBytes,
                limitBytes = MAX_RUNTIME_GLB_BYTES,
                message = message,
            )
        } catch (e: Exception) {
            currentGlbBuffer = null
            currentLoadState = LoadState.LOAD_FAILED
            val message = "state=LoadFailed maskId=$maskId path=$absolutePath size=$sizeBytes " +
                "profile=$currentMaskProfile morphQuality=$currentMorphQuality " +
                "shapePreserving=$currentShapePreserving fallbackReason=glbLoadFailed " +
                "limit=$MAX_RUNTIME_GLB_BYTES error=${e.message ?: e.javaClass.simpleName}"
            Log.e(TAG, message, e)
            return LoadMaskResult(
                state = LoadState.LOAD_FAILED,
                maskId = maskId,
                path = absolutePath,
                sizeBytes = sizeBytes,
                limitBytes = MAX_RUNTIME_GLB_BYTES,
                message = message,
            )
        }
    }

    fun loadMaskBundle(
        maskId: String,
        profile: String,
        morphQuality: String,
        glbPath: String,
        indicesPath: String,
        uvsPath: String,
        parentMapPath: String,
        rigPath: String,
    ): LoadMaskResult {
        clearLandmarks()
        releaseCurrentMask()
        currentMaskProfile = profile
        currentMorphQuality = morphQuality
        val rigCalibration = loadBindCalibration(maskId, profile, morphQuality, rigPath)
        currentShapePreserving = rigCalibration.shapePreserving
        bindCalibrationMatrix = rigCalibration.matrix

        val result = loadGlb(maskId, glbPath)
        if (result.isSuccess && profile in HYBRID_CANONICAL_OVERLAY_PROFILES) {
            Log.i(TAG, "Installing hybrid canonical overlay geometry maskId=$maskId profile=$profile " +
                "morphQuality=$morphQuality shapePreserving=$currentShapePreserving")
            setupCanonicalFacePatchGeometry(indicesPath, uvsPath, parentMapPath)
            if (!canonicalReady) {
                val message = "Canonical face patch unavailable for overlay maskId=$maskId"
                Log.e(TAG, message)
                setGlbVisible(false)
                releaseCurrentMask()
                return result.copy(state = LoadState.LOAD_FAILED, message = message)
            }
            hybridCanonicalOuterMode = canonicalReady
            legacyCanonicalMode = false
        } else if (result.isSuccess && profile in LEGACY_CANONICAL_PROFILES) {
            Log.i(TAG, "Installing legacy canonical geometry maskId=$maskId profile=$profile " +
                "morphQuality=$morphQuality shapePreserving=$currentShapePreserving " +
                "fallbackReason=profileUsesCanonicalRecovery")
            setupLegacyCanonicalGeometry(indicesPath, uvsPath, parentMapPath)
            legacyCanonicalMode = canonicalReady
        } else if (result.isSuccess) {
            Log.i(TAG, "Runtime mask path maskId=$maskId profile=$profile morphQuality=$morphQuality " +
                "shapePreserving=$currentShapePreserving fallbackReason=none " +
                "legacyCanonical=$legacyCanonicalMode hybridCanonicalOuter=$hybridCanonicalOuterMode")
        }
        return result
    }

    private fun bindGlbRenderableRig(maskId: String, glbPath: String, loadMs: Double) {
        val mv = modelViewer ?: run {
            Log.e(TAG, "bindGlbRenderableRig: modelViewer null maskId=$maskId path=$glbPath")
            return
        }
        val asset = mv.asset ?: run {
            Log.e(TAG, "bindGlbRenderableRig: asset null after GLB load maskId=$maskId path=$glbPath")
            return
        }
        val rm = mv.engine.renderableManager
        val bindings = mutableListOf<RenderableRigBinding>()
        val renderableEntities = asset.renderableEntities
        glbRootEntity = asset.root
        glbRenderableEntities = renderableEntities
        var morphBindingCount = 0
        var skippedUnstable = 0

        for (entity in renderableEntities) {
            val instance = rm.getInstance(entity)
            if (instance == 0) continue
            val nodeName = asset.getName(entity)?.takeIf { it.isNotBlank() }
            val morphTargetCount = rm.getMorphTargetCount(instance)
            val morphTargetNames = asset.getMorphTargetNames(entity)
            val stableMorphNames = morphTargetNames
                .take(morphTargetCount)
                .filter { it.isNotBlank() }
            val stableKey = nodeName ?: stableMorphNames.takeIf { it.isNotEmpty() }?.joinToString("|")

            if (stableKey == null) {
                skippedUnstable += 1
                continue
            }

            val canApplyMorphs = morphTargetCount > 0 && stableMorphNames.size == morphTargetCount
            val namesForBinding = if (canApplyMorphs) stableMorphNames.toTypedArray() else emptyArray()
            if (morphTargetCount > 0 && !canApplyMorphs) {
                Log.w(TAG, "Morph targets skipped for '$stableKey': targetCount=$morphTargetCount " +
                    "stableNames=${stableMorphNames.size}")
            }
            if (canApplyMorphs) morphBindingCount += 1

            bindings += RenderableRigBinding(
                stableKey = stableKey,
                entity = entity,
                morphTargetNames = namesForBinding,
                normalizedMorphTargetNames = namesForBinding.map(::normalizeMorphName),
                morphWeights = FloatArray(namesForBinding.size),
            )
        }

        glbRenderableBindings = bindings
        glbVisible = true
        setGlbVisible(false)
        faceVisibility = FaceTrackingVisibility.HIDDEN

        Log.i(TAG, "GLB rig bound: maskId=$maskId file=${File(glbPath).name}, " +
            "profile=$currentMaskProfile morphQuality=$currentMorphQuality " +
            "shapePreserving=$currentShapePreserving fallbackReason=none " +
            "load=${String.format("%.2f", loadMs)}ms, " +
            "root=$glbRootEntity, renderables=${bindings.size}, morphBindings=$morphBindingCount, " +
            "skippedUnstable=$skippedUnstable")
    }

    /**
     * gltfio 가 로드한 canonical_sample.glb 의 renderable 의 geometry 를 우리 소유의
     * 동적 VertexBuffer/IndexBuffer 로 교체. material/texture 는 gltfio 가 셋업한 그대로.
     *
     * 호출 시점: `loadGlb` 가 끝난 직후. (gltfio 가 mv.asset 을 만든 뒤여야 entity 접근 가능.)
     *
     * 입력 aux 파일 (MainActivity.ensureUserMaskExtracted 가 user_mask/ 로 풀어둔 것):
     *   * `mask.indices.bin`     — uint32 LE, 트라이앵글 인덱스 (3592 tri × 3 = 10776 개, 1차 subdivision 후)
     *   * `mask.uvs.bin`         — float32 LE, UV 좌표 (1833 verts × 2 = 3666 개, 1차 subdivision 후)
     *   * `mask.parent_map.bin`  — uint32 LE, 새 verts (1365개) 의 부모 base vertex 인덱스 페어 (× 2)
     *
     * VertexBuffer 레이아웃:
     *   * slot 0 — POSITION  float3            (동적, 매 프레임 setBufferAt 으로 갱신)
     *   * slot 1 — UV0       float2            (정적, 베이크된 값 한 번만 주입)
     *   * slot 2 — TANGENTS  short4 normalized (정적 identity quaternion)
     *
     * TANGENTS 인코딩은 Filament 의 ubershader 가 SHORT4 normalized quaternion 을
     * 기대 → identity quaternion (0,0,0,1) 을 [-32768, 32767] 정규화 영역으로
     * 매핑하면 (0, 0, 0, 32767). FLOAT4 로 시도하면 lighting=0 (검정/회색 emissive
     * 만 보임) 증상.
     */
    @Deprecated("Default rendering now keeps the full GLB. Use only for the legacy 468-vertex path.")
    fun setupCanonicalGeometry(indicesPath: String, uvsPath: String, parentMapPath: String) {
        setupLegacyCanonicalGeometry(indicesPath, uvsPath, parentMapPath)
    }

    private fun setupCanonicalFacePatchGeometry(indicesPath: String, uvsPath: String, parentMapPath: String) {
        setupLegacyCanonicalGeometry(
            indicesPath = indicesPath,
            uvsPath = uvsPath,
            parentMapPath = parentMapPath,
            replaceGlbRenderable = false,
        )
    }

    private fun applyRenderableMorphWeights(result: FaceLandmarkerResult) {
        val bindings = glbRenderableBindings.filter { it.morphTargetNames.isNotEmpty() }
        if (bindings.isEmpty()) return
        val mv = modelViewer ?: return
        val rigControlScores = buildRigControlScoreMap(result)
        if (rigControlScores.isEmpty()) return

        val startedNs = SystemClock.elapsedRealtimeNanos()
        val rm = mv.engine.renderableManager
        var updatedCount = 0
        for (binding in bindings) {
            val instance = rm.getInstance(binding.entity)
            if (instance == 0) continue
            for (i in binding.morphWeights.indices) {
                binding.morphWeights[i] = rigControlScores[binding.normalizedMorphTargetNames[i]] ?: 0f
            }
            rm.setMorphWeights(instance, binding.morphWeights, 0)
            updatedCount += 1
        }

        val nowMs = SystemClock.uptimeMillis()
        if (updatedCount > 0 && nowMs - lastMorphTimingLogUptimeMs >= MORPH_TIMING_LOG_INTERVAL_MS) {
            val elapsedUs = (SystemClock.elapsedRealtimeNanos() - startedNs) / 1_000.0
            val nonZeroWeights = bindings.sumOf { binding ->
                binding.morphWeights.count { weight -> weight > MORPH_NONZERO_EPSILON }
            }
            Log.d(TAG, "Morph weights updated: renderables=$updatedCount, " +
                "targets=${bindings.sumOf { it.morphWeights.size }}, " +
                "nonZeroWeights=$nonZeroWeights, elapsed=${String.format("%.2f", elapsedUs)}us")
            lastMorphTimingLogUptimeMs = nowMs
        }
    }

    private fun buildRigControlScoreMap(result: FaceLandmarkerResult): Map<String, Float> {
        val rawBlendshapeScores = buildBlendshapeScoreMap(result)
        if (rawBlendshapeScores.isEmpty()) return emptyMap()

        val controlFrame = expressionCalibrator.update(
            ExpressionFrameInput(
                blendshapes = rawBlendshapeScores,
                trackingConfidence = estimateTrackingConfidence(result),
                yawDegrees = currentYawDegrees,
                pitchDegrees = currentPitchDegrees,
                rollDegrees = currentRollDegrees,
                headMotion = currentHeadMotion,
            )
        )
        if (!controlFrame.baselineReady) {
            maybeLogMorphBaselineWaiting(rawBlendshapeScores.size)
            return emptyMap()
        }

        val controls = controlFrame.controls
        return buildMap {
            putNormalized(CoreExpressionControls.JAW_OPEN, controls)
            putNormalized(CoreExpressionControls.SMILE_LEFT, controls)
            putNormalized(CoreExpressionControls.SMILE_RIGHT, controls)
            putNormalized(CoreExpressionControls.WINK_LEFT, controls)
            putNormalized(CoreExpressionControls.WINK_RIGHT, controls)
            putNormalized(CoreExpressionControls.FROWN, controls)
            putNormalized(CoreExpressionControls.EYE_WIDE, controls)
            putNormalized(CoreExpressionControls.PUCKER, controls)
            putNormalized(CoreExpressionControls.BROW_INNER_UP, controls)
            putNormalized(CoreExpressionControls.BROW_DOWN_LEFT, controls)
            putNormalized(CoreExpressionControls.BROW_DOWN_RIGHT, controls)

            putAlias("mouthSmileLeft", CoreExpressionControls.SMILE_LEFT, controls)
            putAlias("mouthSmileRight", CoreExpressionControls.SMILE_RIGHT, controls)
            putAlias("eyeBlinkLeft", CoreExpressionControls.WINK_LEFT, controls)
            putAlias("eyeBlinkRight", CoreExpressionControls.WINK_RIGHT, controls)
            putAlias("mouthFrownLeft", CoreExpressionControls.FROWN, controls)
            putAlias("mouthFrownRight", CoreExpressionControls.FROWN, controls)
            putAlias("eyeWideLeft", CoreExpressionControls.EYE_WIDE, controls)
            putAlias("eyeWideRight", CoreExpressionControls.EYE_WIDE, controls)
            putAlias("mouthPucker", CoreExpressionControls.PUCKER, controls)
        }
    }

    private fun maybeLogMorphBaselineWaiting(blendshapeCount: Int) {
        val nowMs = SystemClock.uptimeMillis()
        if (nowMs - lastMorphBaselineLogUptimeMs < MORPH_TIMING_LOG_INTERVAL_MS) return
        Log.d(TAG, "Morph weights waiting for neutral baseline: " +
            "blendshapes=$blendshapeCount headMotion=${String.format("%.3f", currentHeadMotion)} " +
            "yaw=${String.format("%.2f", currentYawDegrees)} " +
            "pitch=${String.format("%.2f", currentPitchDegrees)} " +
            "roll=${String.format("%.2f", currentRollDegrees)}")
        lastMorphBaselineLogUptimeMs = nowMs
    }

    private fun MutableMap<String, Float>.putNormalized(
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

    private fun buildBlendshapeScoreMap(result: FaceLandmarkerResult): Map<String, Float> {
        val blendshapes = result.faceBlendshapes()
        if (!blendshapes.isPresent || blendshapes.get().isEmpty()) return emptyMap()
        val categories = blendshapes.get()[0]
        val scores = HashMap<String, Float>(categories.size)
        for (category in categories) {
            val name = category.categoryName()
            if (name.isNotEmpty()) {
                scores[name] = category.score()
            }
        }
        return scores
    }

    private fun estimateTrackingConfidence(result: FaceLandmarkerResult): Float {
        val landmarks = result.faceLandmarks().firstOrNull() ?: return 0f
        val presences = landmarks.mapNotNull { it.presence().orElse(null) }
        if (presences.isEmpty()) return 1f
        return presences.average().toFloat().coerceIn(0f, 1f)
    }

    private fun extractEnginePose(result: FaceLandmarkerResult): EnginePose? {
        val matrices = result.facialTransformationMatrixes()
        if (!matrices.isPresent) return null
        val matrix = matrices.get().firstOrNull() ?: return null
        if (matrix.size != 16) return null
        return MediaPipePoseMatrix.toEnginePose(matrix, applyLiveScale = false)
    }

    private fun extractProxyAttachmentPose(result: FaceLandmarkerResult): ProxyAttachmentPose? {
        val timestampMs = result.timestampMs()
        if (timestampMs == cachedProxyPoseTimestampMs) return cachedProxyPose
        val landmarks = result.faceLandmarks().firstOrNull() ?: return null
        val pose = ProxyAttachmentPoseEstimator.estimateFromNormalizedLandmarks(
            landmarks = landmarks,
            bindCalibration = bindCalibrationMatrix,
        )
        cachedProxyPoseTimestampMs = timestampMs
        cachedProxyPose = pose
        return pose
    }

    private fun smoothProxyAttachmentPose(
        pose: ProxyAttachmentPose,
        rootScaleAlpha: Float = PROXY_ROOT_SCALE_EMA_ALPHA,
    ): ProxyAttachmentPose {
        if (!proxyScaleInitialized) {
            smoothedProxyRootScale = pose.rootScale
            proxyScaleInitialized = true
            return pose
        }

        val recalibrating = softRecalibrationFramesRemaining > 0
        val alpha = if (recalibrating) {
            maxOf(SOFT_RECALIBRATION_ALPHA, rootScaleAlpha)
        } else {
            rootScaleAlpha
        }
        smoothedProxyRootScale = lerp(smoothedProxyRootScale, pose.rootScale, alpha)
        if (recalibrating) {
            softRecalibrationFramesRemaining -= 1
            if (softRecalibrationFramesRemaining == 0) {
                Log.i(TAG, "Soft pose recalibration complete: proxyRootScale=" +
                    String.format("%.4f", smoothedProxyRootScale))
            }
        }
        return pose.withRootScale(smoothedProxyRootScale, bindCalibrationMatrix)
    }

    private fun maybeLogProxyAttachmentPose(
        pose: ProxyAttachmentPose,
        visibility: FaceTrackingVisibility,
        nowMs: Long,
    ) {
        val shouldLog = !loggedFirstProxyAttachmentPose ||
            nowMs - lastProxyAttachmentLogUptimeMs >= PROXY_ATTACHMENT_LOG_INTERVAL_MS
        if (!shouldLog) return

        val message = "Proxy attachment pose: maskProfile=$currentMaskProfile " +
            "morphQuality=$currentMorphQuality visibility=${visibility.name} " +
            "center=(${String.format("%.4f", pose.center.x)}," +
            "${String.format("%.4f", pose.center.y)}," +
            "${String.format("%.4f", pose.center.z)}) " +
            "faceWidth=${String.format("%.4f", pose.faceWidth)} " +
            "rootScale=${String.format("%.4f", pose.rootScale)} " +
            "roll=${String.format("%.2f", Math.toDegrees(pose.rollRadians.toDouble()))}"
        if (loggedFirstProxyAttachmentPose) {
            Log.d(TAG, message)
        } else {
            Log.i(TAG, message)
            loggedFirstProxyAttachmentPose = true
        }
        lastProxyAttachmentLogUptimeMs = nowMs
    }

    private fun buildFinalRootMatrix(pose: EnginePose, updateLiveScale: Boolean): PoseMatrix4 {
        if (updateLiveScale) updateSlowLiveScale(pose)
        val staticAndSlowScale = PoseMatrix4.scale(
            STATIC_ROOT_SCALE.x * smoothedLiveScale,
            STATIC_ROOT_SCALE.y * smoothedLiveScale,
            STATIC_ROOT_SCALE.z * smoothedLiveScale,
        )
        return pose.finalPoseMatrix
            .times(staticAndSlowScale)
            .times(bindCalibrationMatrix)
    }

    private data class BindCalibrationLoad(
        val matrix: PoseMatrix4,
        val shapePreserving: Boolean,
    )

    private fun loadBindCalibration(
        maskId: String,
        profile: String,
        morphQuality: String,
        rigPath: String,
    ): BindCalibrationLoad {
        val defaultShapePreserving = profile == MOBILE_PROXY_MORPH_PROFILE
        val rigFile = File(rigPath)
        if (!rigFile.isFile) {
            Log.w(TAG, "Bind calibration fallback maskId=$maskId profile=$profile " +
                "morphQuality=$morphQuality shapePreserving=$defaultShapePreserving " +
                "fallbackReason=missingRigJson path=$rigPath")
            return BindCalibrationLoad(PoseMatrix4.identity(), defaultShapePreserving)
        }

        return try {
            val root = JSONObject(rigFile.readText(Charsets.UTF_8))
            val shapePreserving = root.optBoolean("shapePreserving", defaultShapePreserving)
            val bind = root.optJSONObject("bindCalibration")
            if (bind == null) {
                Log.w(TAG, "Bind calibration fallback maskId=$maskId profile=$profile " +
                    "morphQuality=$morphQuality shapePreserving=$shapePreserving " +
                    "fallbackReason=missingBindCalibration path=$rigPath")
                BindCalibrationLoad(PoseMatrix4.identity(), shapePreserving)
            } else {
                val matrix = readBindCalibrationMatrix(bind)
                if (matrix != null) {
                    Log.i(TAG, "Bind calibration loaded maskId=$maskId profile=$profile " +
                        "morphQuality=$morphQuality shapePreserving=$shapePreserving " +
                        "fallbackReason=none status=${bind.optString("status", "matrix")}")
                    BindCalibrationLoad(matrix, shapePreserving)
                } else {
                    val status = bind.optString("status", "unknown")
                    val reason = if (status == "placeholder") {
                        "placeholderBindCalibration"
                    } else {
                        "missingBindCalibrationMatrix"
                    }
                    Log.w(TAG, "Bind calibration fallback maskId=$maskId profile=$profile " +
                        "morphQuality=$morphQuality shapePreserving=$shapePreserving " +
                        "fallbackReason=$reason status=$status path=$rigPath")
                    BindCalibrationLoad(PoseMatrix4.identity(), shapePreserving)
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "Bind calibration fallback maskId=$maskId profile=$profile " +
                "morphQuality=$morphQuality shapePreserving=$defaultShapePreserving " +
                "fallbackReason=rigJsonParseFailed path=$rigPath error=${e.message}", e)
            BindCalibrationLoad(PoseMatrix4.identity(), defaultShapePreserving)
        }
    }

    private fun readBindCalibrationMatrix(bind: JSONObject): PoseMatrix4? {
        val candidateKeys = arrayOf(
            "matrixColumnMajor",
            "matrix",
            "columnMajor",
            "engineFromBind",
            "engineFromMask",
            "rootTransform",
        )
        for (key in candidateKeys) {
            val values = bind.optJSONArray(key)?.toFloatArray16()
            if (values != null) return PoseMatrix4.fromColumnMajor(values)
        }

        val transform = bind.optJSONObject("transform") ?: return null
        for (key in candidateKeys) {
            val values = transform.optJSONArray(key)?.toFloatArray16()
            if (values != null) return PoseMatrix4.fromColumnMajor(values)
        }
        return null
    }

    private fun JSONArray.toFloatArray16(): FloatArray? {
        if (length() != 16) return null
        val values = FloatArray(16) { index -> optDouble(index, Double.NaN).toFloat() }
        return if (values.all { it.isFinite() }) values else null
    }

    private fun updateSlowLiveScale(pose: EnginePose) {
        val rawScale = averageAbsScale(pose.rawScale)
        val baseline = rawScaleBaseline
        if (baseline == null) {
            rawScaleBaseline = rawScale
            smoothedLiveScale = 1f
            return
        }

        if (softRecalibrationFramesRemaining > 0) {
            rawScaleBaseline = lerp(baseline, rawScale, SOFT_RECALIBRATION_ALPHA)
            softRecalibrationFramesRemaining -= 1
            if (softRecalibrationFramesRemaining == 0) {
                Log.i(TAG, "Soft pose recalibration complete: baselineRawScale=" +
                    String.format("%.4f", rawScaleBaseline))
            }
        }

        val stableBaseline = rawScaleBaseline ?: rawScale
        val targetScale = if (stableBaseline > SCALE_EPSILON) rawScale / stableBaseline else 1f
        val clampedTarget = targetScale.coerceIn(LIVE_SCALE_MIN, LIVE_SCALE_MAX)
        smoothedLiveScale = lerp(smoothedLiveScale, clampedTarget, LIVE_SCALE_EMA_ALPHA)
    }

    private fun beginSoftRecalibration() {
        softRecalibrationFramesRemaining = SOFT_RECALIBRATION_FRAMES
        Log.i(TAG, "Soft pose recalibration requested: frames=$SOFT_RECALIBRATION_FRAMES")
    }

    private fun applyGlbRootTransform(mv: ModelViewer, matrix: PoseMatrix4) {
        val root = glbRootEntity
        if (root == 0) return
        val tm = mv.engine.transformManager
        val instance = tm.getInstance(root)
        if (instance == 0) {
            if (!glbRootTransformMissingLogged) {
                Log.w(TAG, "GLB root has no TransformManager component: root=$root")
                glbRootTransformMissingLogged = true
            }
            return
        }
        tm.setTransform(instance, matrix.toColumnMajorArray())
    }

    private fun updatePoseDerivedControls(pose: EnginePose) {
        val previous = lastPoseForMotion
        currentHeadMotion = if (previous == null) {
            0f
        } else {
            estimateHeadMotion(previous, pose)
        }
        lastPoseForMotion = pose

        val euler = quaternionToEulerDegrees(pose.rotation)
        currentYawDegrees = euler.x
        currentPitchDegrees = euler.y
        currentRollDegrees = euler.z
    }

    private fun updateProxyPoseDerivedControls(pose: ProxyAttachmentPose) {
        val previous = lastProxyPoseForMotion
        currentHeadMotion = if (previous == null) {
            0f
        } else {
            estimateProxyHeadMotion(previous, pose)
        }
        lastProxyPoseForMotion = pose
        currentYawDegrees = 0f
        currentPitchDegrees = 0f
        currentRollDegrees = Math.toDegrees(pose.rollRadians.toDouble()).toFloat()
    }

    private fun estimateProxyHeadMotion(
        previous: ProxyAttachmentPose,
        current: ProxyAttachmentPose,
    ): Float {
        val centerDelta = distance(previous.center, current.center) /
            HEAD_MOTION_TRANSLATION_NORMALIZER
        val scaleBase = abs(previous.rootScale).coerceAtLeast(SCALE_EPSILON)
        val scaleDelta = abs(current.rootScale - previous.rootScale) /
            scaleBase / PROXY_SCALE_MOTION_NORMALIZER
        val rollDelta = abs(current.rollRadians - previous.rollRadians) /
            HEAD_MOTION_ROTATION_NORMALIZER_RADIANS
        return maxOf(centerDelta, scaleDelta, rollDelta).coerceIn(0f, 1f)
    }

    private fun estimateHeadMotion(previous: EnginePose, current: EnginePose): Float {
        val translationDelta = distance(previous.translation, current.translation)
        val rotationDelta = quaternionAngleRadians(previous.rotation, current.rotation)
        return maxOf(
            translationDelta / HEAD_MOTION_TRANSLATION_NORMALIZER,
            rotationDelta / HEAD_MOTION_ROTATION_NORMALIZER_RADIANS,
        ).coerceIn(0f, 1f)
    }

    private fun quaternionToEulerDegrees(q: PoseQuaternion): PoseVector3 {
        val sinRoll = 2f * (q.w * q.x + q.y * q.z)
        val cosRoll = 1f - 2f * (q.x * q.x + q.y * q.y)
        val roll = atan2(sinRoll, cosRoll)

        val sinPitch = (2f * (q.w * q.y - q.z * q.x)).coerceIn(-1f, 1f)
        val pitch = asin(sinPitch)

        val sinYaw = 2f * (q.w * q.z + q.x * q.y)
        val cosYaw = 1f - 2f * (q.y * q.y + q.z * q.z)
        val yaw = atan2(sinYaw, cosYaw)

        return PoseVector3(
            Math.toDegrees(yaw.toDouble()).toFloat(),
            Math.toDegrees(pitch.toDouble()).toFloat(),
            Math.toDegrees(roll.toDouble()).toFloat(),
        )
    }

    private fun quaternionAngleRadians(a: PoseQuaternion, b: PoseQuaternion): Float {
        val dot = abs(a.x * b.x + a.y * b.y + a.z * b.z + a.w * b.w).coerceIn(0f, 1f)
        return (2f * acos(dot))
    }

    private fun averageAbsScale(scale: PoseVector3): Float =
        (abs(scale.x) + abs(scale.y) + abs(scale.z)) / 3f

    private fun distance(a: PoseVector3, b: PoseVector3): Float {
        val dx = a.x - b.x
        val dy = a.y - b.y
        val dz = a.z - b.z
        return sqrt(dx * dx + dy * dy + dz * dz)
    }

    private fun lerp(start: Float, end: Float, alpha: Float): Float =
        start + (end - start) * alpha

    private fun normalizeMorphName(name: String): String =
        name.lowercase().filter { it in 'a'..'z' || it in '0'..'9' }

    private fun setupLegacyCanonicalGeometry(
        indicesPath: String,
        uvsPath: String,
        parentMapPath: String,
        replaceGlbRenderable: Boolean = true,
    ) {
        val mv = modelViewer ?: run {
            Log.e(TAG, "setupLegacyCanonicalGeometry: modelViewer null")
            return
        }
        val asset = mv.asset ?: run {
            Log.e(TAG, "setupLegacyCanonicalGeometry: asset null (loadGlb 호출 전?)")
            return
        }

        try {
            val engine = mv.engine
            val indicesBuf = loadIndicesBin(indicesPath)
            val uvsBuf = loadUvsBin(uvsPath)
            val indexCount = indicesBuf.remaining() / 4
            canonicalIndexCount = indexCount

            // Parent map 사이드카 로드 — 1차 midpoint subdivision 의 새 vertex 부모 인덱스.
            // uvs.bin 이 (totalVerts × 2) float32 라 totalVerts 를 거기서 역산.
            val totalVerts = uvsBuf.remaining() / (2 * 4)
            canonicalTotalVertCount = totalVerts
            val newVertCount = totalVerts - BASE_VERT_COUNT
            require(newVertCount >= 0) { "uvs.bin verts ($totalVerts) < BASE_VERT_COUNT ($BASE_VERT_COUNT)" }
            loadParentMap(parentMapPath, newVertCount)

            // 동적 position 버퍼 — direct, native-order, totalVerts × float3.
            // FloatBuffer view 와 워킹 FloatArray 를 1회 할당해 매 프레임 재사용.
            // (이전: 매 프레임 FloatArray + putFloat 5499회 → ~5.5KB GC + JNI 오버헤드.
            //  현재: 워킹 FloatArray 에만 채우고 bulk put(FloatArray) 1회 호출.)
            val positions = ByteBuffer.allocateDirect(totalVerts * 3 * 4)
                .order(ByteOrder.LITTLE_ENDIAN)
            val positionsFloat = positions.asFloatBuffer()
            val positionsArray = FloatArray(totalVerts * 3)
            val uvFloats = uvsBuf.duplicate().order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
            // 초기 fill: UV 좌표를 NDC 3D 평면에 매핑해 face-like 정적 배치.
            // (첫 frame 에 MediaPipe landmarks + parent 평균으로 즉시 덮어쓰여짐.)
            for (i in 0 until totalVerts) {
                val u = uvFloats.get(i * 2)
                val v = uvFloats.get(i * 2 + 1)
                positionsArray[i * 3] = (u * 2f - 1f) * COORD_SCALE_X
                positionsArray[i * 3 + 1] = (v * 2f - 1f) * COORD_SCALE_Y
                positionsArray[i * 3 + 2] = 0f
            }
            positionsFloat.position(0)
            positionsFloat.put(positionsArray)
            positions.rewind()
            canonicalPositions = positions
            canonicalPositionsFloat = positionsFloat
            canonicalPositionsArray = positionsArray

            // TANGENTS 버퍼 — SHORT4 normalized identity quaternion.
            // Filament 의 PBR ubershader 가 normalized SHORT4 quaternion 으로 TBN
            // frame 을 기대. identity quaternion (0,0,0,1) 의 정규화 정수 표현:
            // (0, 0, 0, 32767). 평면 face mesh 라 모든 vertex 동일 frame.
            val tangents = ByteBuffer.allocateDirect(totalVerts * 4 * 2)
                .order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until totalVerts) {
                tangents.putShort(0)         // qx
                tangents.putShort(0)         // qy
                tangents.putShort(0)         // qz
                tangents.putShort(32767)     // qw = 1.0 normalized
            }
            tangents.rewind()

            // VertexBuffer — 3 슬롯: POSITION(0), UV0(1), TANGENTS(2 normalized).
            val vb = VertexBuffer.Builder()
                .vertexCount(totalVerts)
                .bufferCount(3)
                .attribute(VertexBuffer.VertexAttribute.POSITION, 0,
                    VertexBuffer.AttributeType.FLOAT3, 0, 12)
                .attribute(VertexBuffer.VertexAttribute.UV0, 1,
                    VertexBuffer.AttributeType.FLOAT2, 0, 8)
                .attribute(VertexBuffer.VertexAttribute.TANGENTS, 2,
                    VertexBuffer.AttributeType.SHORT4, 0, 8)
                .normalized(VertexBuffer.VertexAttribute.TANGENTS)
                .build(engine)
            vb.setBufferAt(engine, 0, positions)
            vb.setBufferAt(engine, 1, uvsBuf)
            vb.setBufferAt(engine, 2, tangents)
            canonicalVB = vb

            // IndexBuffer — uint32 × indexCount.
            val ib = IndexBuffer.Builder()
                .indexCount(indexCount)
                .bufferType(IndexBuffer.Builder.IndexType.UINT)
                .build(engine)
            ib.setBuffer(engine, indicesBuf)
            canonicalIB = ib

            val rm = engine.renderableManager
            val matFilePath = File(File(uvsPath).parent!!, "canonical_unlit.filamat").absolutePath
            val faceJpgPath = File(File(uvsPath).parent!!, "mask.face.jpg").absolutePath
            val customMI = buildCanonicalMaterialInstance(engine, matFilePath, faceJpgPath)
            if (customMI == null) {
                Log.w(TAG, "buildCanonicalMaterialInstance 실패 — canonical face patch 표시 불가")
                return
            }
            if (!replaceGlbRenderable) {
                customMI.setDepthWrite(false)
                customMI.setDepthCulling(false)
            }

            val renderableEntity: Int
            val instance: Int
            if (replaceGlbRenderable) {
                renderableEntity = asset.entities.firstOrNull { rm.hasComponent(it) }
                    ?: run {
                        Log.e(TAG, "setupCanonicalGeometry: asset 에 renderable component 없음")
                        return
                    }
                canonicalOwnsRenderableEntity = false
                instance = rm.getInstance(renderableEntity)
                rm.setGeometryAt(
                    instance, 0,
                    RenderableManager.PrimitiveType.TRIANGLES,
                    vb, ib,
                    0, indexCount,
                )
                rm.setMaterialInstanceAt(instance, 0, customMI)
                Log.i(TAG, "Custom unlit MaterialInstance applied via .filamat")
            } else {
                renderableEntity = EntityManager.get().create()
                RenderableManager.Builder(1)
                    .boundingBox(Box(0f, 0f, 0f, COORD_SCALE_X, COORD_SCALE_Y, 0.08f))
                    .geometry(
                        0,
                        RenderableManager.PrimitiveType.TRIANGLES,
                        vb, ib,
                        0, indexCount,
                    )
                    .material(0, customMI)
                    .culling(false)
                    .castShadows(false)
                    .receiveShadows(false)
                    .build(engine, renderableEntity)
                mv.scene.addEntity(renderableEntity)
                canonicalOwnsRenderableEntity = true
                instance = rm.getInstance(renderableEntity)
                rm.setPriority(instance, CANONICAL_OVERLAY_PRIORITY)
                Log.i(TAG, "Canonical face patch renderable created for hybrid overlay mode")
            }
            canonicalRenderableEntity = renderableEntity

            canonicalReady = true
            // 첫 face detect 전까지 메시는 invisible — 화면 중앙에 default 평면 mesh 가
            // 떠있는 현상 방지. updateLandmarks 후 frameCallback 에서 visible 로 전환.
            rm.setLayerMask(instance, 0xFF, 0x00)
            canonicalVisible = false
            Log.i(TAG, "Canonical geometry installed — total verts=$canonicalTotalVertCount " +
                "(base=$BASE_VERT_COUNT + new=${canonicalTotalVertCount - BASE_VERT_COUNT}), " +
                "indices=$indexCount")
        } catch (e: Exception) {
            Log.e(TAG, "setupLegacyCanonicalGeometry failed", e)
        }
    }

    /**
     * Phase 4: MediaPipe FaceLandmarker 의 478 landmarks (468 face + 10 iris) 중 첫 468 을
     * NDC 좌표로 변환해 canonical VertexBuffer 의 POSITION 슬롯에 주입.
     *
     * 좌표계:
     *   * MediaPipe lm.x ∈ [0,1] → NDC x = (lm.x*2-1) — 화면 좌→우
     *   * MediaPipe lm.y ∈ [0,1], 위가 0 → NDC y = (1-lm.y*2) — 부호 반전 (OpenGL +Y up)
     *   * MediaPipe lm.z 는 상대 깊이 — 그대로 -z 부호 적용 후 스케일
     *
     * 전면 카메라 mirror 는 FaceAnalyzer 에서 이미 적용 (PreviewView 와 정합).
     */
    private fun updateLegacyCanonicalPositions(landmarks: List<NormalizedLandmark>) {
        if (!canonicalReady) return
        val mv = modelViewer ?: return
        val positions = canonicalPositions ?: return
        val positionsFloat = canonicalPositionsFloat ?: return
        val arr = canonicalPositionsArray ?: return
        val vb = canonicalVB ?: return
        if (landmarks.size < BASE_VERT_COUNT) return
        val totalVerts = canonicalTotalVertCount
        val parentA = canonicalParentA
        val parentB = canonicalParentB

        // 1) Base 468 verts — MediaPipe landmark 직접 → 워킹 배열 첫 영역에 채움.
        //    (이 영역은 동시에 새 verts 의 부모 평균 계산용 lookup 으로도 쓰임.)
        for (i in 0 until BASE_VERT_COUNT) {
            val lm = landmarks[i]
            arr[i * 3] = (lm.x() * 2f - 1f) * COORD_SCALE_X
            arr[i * 3 + 1] = (1f - lm.y() * 2f) * COORD_SCALE_Y
            arr[i * 3 + 2] = -lm.z() * COORD_SCALE_X  // depth scale 은 x 와 동일 비율
        }
        // 2) 새 verts — 부모 두 base vertex 의 평균 (1차 midpoint subdivision).
        //    부모 인덱스는 항상 base 범위 (0..467) 안 (베이크에서 보장).
        if (parentA != null && parentB != null) {
            val newCount = totalVerts - BASE_VERT_COUNT
            var dst = BASE_VERT_COUNT * 3
            for (i in 0 until newCount) {
                val pa = parentA[i] * 3
                val pb = parentB[i] * 3
                arr[dst] = (arr[pa] + arr[pb]) * 0.5f
                arr[dst + 1] = (arr[pa + 1] + arr[pb + 1]) * 0.5f
                arr[dst + 2] = (arr[pa + 2] + arr[pb + 2]) * 0.5f
                dst += 3
            }
        }
        // 3) 워킹 배열 → ByteBuffer 단 한 번 bulk copy. JNI 호출 1회.
        positionsFloat.position(0)
        positionsFloat.put(arr, 0, totalVerts * 3)
        positions.rewind()
        vb.setBufferAt(mv.engine, 0, positions)
    }

    /**
     * parent_map.bin 로드: uint32 LE, 각 새 vertex 마다 (parent_a, parent_b).
     * 결과는 두 IntArray (parentA[], parentB[]) 로 분리 저장 — 매 프레임 lookup 빠름.
     */
    private fun loadParentMap(absolutePath: String, expectedNewVertCount: Int) {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size % 8 == 0) {
            "parent_map.bin 크기가 8 의 배수가 아님: ${bytes.size}"
        }
        val pairCount = bytes.size / 8
        require(pairCount == expectedNewVertCount) {
            "parent_map.bin 의 페어 수 비정상: 기대 $expectedNewVertCount, 실제 $pairCount " +
                "(파일 stale? 베이크 재실행 필요)"
        }
        val intBuf = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asIntBuffer()
        val a = IntArray(pairCount)
        val b = IntArray(pairCount)
        for (i in 0 until pairCount) {
            a[i] = intBuf.get(i * 2)
            b[i] = intBuf.get(i * 2 + 1)
            require(a[i] in 0 until BASE_VERT_COUNT && b[i] in 0 until BASE_VERT_COUNT) {
                "parent_map.bin 인덱스 ${a[i]}/${b[i]} 가 base 범위(0..${BASE_VERT_COUNT - 1}) 밖"
            }
        }
        canonicalParentA = a
        canonicalParentB = b
    }

    /**
     * .filamat 파일과 face.jpg 를 로드해서 우리 custom unlit MaterialInstance 빌드.
     *
     * .filamat: matc 컴파일 결과 (Filament Material Definition Language → SPIR-V).
     * source_face.jpg: 베이크된 face texture, baseColorMap 슬롯에 binding.
     *
     * Material/Texture 는 클래스 필드로 보존해서 destroy 시 해제.
     */
    private fun buildCanonicalMaterialInstance(
        engine: Engine,
        filamatPath: String,
        jpgPath: String,
    ): MaterialInstance? {
        try {
            // 1. .filamat 파일을 ByteBuffer 로 로드
            val matBytes = File(filamatPath).readBytes()
            val matBuffer = ByteBuffer.allocateDirect(matBytes.size).apply {
                order(ByteOrder.nativeOrder())
                put(matBytes)
                rewind()
            }

            // 2. Material 빌드
            val material = Material.Builder()
                .payload(matBuffer, matBuffer.remaining())
                .build(engine)
            canonicalMaterial = material

            // 3. face.jpg → Filament Texture
            val texture = loadJpgAsTexture(engine, jpgPath)
                ?: throw RuntimeException("face.jpg 텍스처 로드 실패: $jpgPath")
            canonicalFaceTexture = texture

            // 4. MaterialInstance 만들어 baseColorMap 에 텍스처 binding
            //
            // [A안: 화질] mipmap + 이방성 필터링.
            //   * MinFilter.LINEAR_MIPMAP_LINEAR — 트라이리니어 필터링. 텍스처가
            //     축소(minify)될 때 가장 가까운 두 mip 레벨에서 bilinear 한 결과를
            //     선형 보간 → 깜빡임/모아레/픽셀 그리드 제거.
            //   * MagFilter.LINEAR — 확대(magnify)될 때도 bilinear, 픽셀 단위 끊김 방지.
            //   * anisotropy 8.0 — 텍스처가 카메라에 비스듬할 때 (얼굴 회전 시) 특히
            //     매끄럽게 sampling. 모바일 GPU 대부분 지원, 비용은 미미.
            val mi = material.createInstance()
            val sampler = TextureSampler(
                TextureSampler.MinFilter.LINEAR_MIPMAP_LINEAR,
                TextureSampler.MagFilter.LINEAR,
                TextureSampler.WrapMode.CLAMP_TO_EDGE,
            )
            sampler.anisotropy = 8.0f
            mi.setParameter("baseColorMap", texture, sampler)
            canonicalMaterialInstance = mi

            return mi
        } catch (e: Exception) {
            Log.e(TAG, "buildCanonicalMaterialInstance failed", e)
            return null
        }
    }

    /**
     * JPG 파일을 Filament Texture 로 로드. RGBA8 internal format.
     *
     * Android Bitmap.ARGB_8888 의 in-memory layout 은 little-endian 의 ARGB → bytes
     * [B][G][R][A] 인데, Filament Texture.Format.RGBA 는 [R][G][B][A] 를 기대 →
     * pixel 단위 swizzle 필요.
     *
     * buildCanonicalMaterialInstance 에서 baseColorMap 으로 binding 됨.
     */
    private fun loadJpgAsTexture(engine: Engine, jpgPath: String): Texture? {
        try {
            val bitmap = BitmapFactory.decodeFile(jpgPath) ?: return null
            val w = bitmap.width
            val h = bitmap.height

            val pixels = IntArray(w * h)
            bitmap.getPixels(pixels, 0, w, 0, 0, w, h)
            bitmap.recycle()

            var litSum = 0.0
            var litCount = 0
            for (px in pixels) {
                val r = (px shr 16) and 0xFF
                val g = (px shr 8) and 0xFF
                val b = px and 0xFF
                val luminance = (r + g + b) / 3
                if (luminance > TEXTURE_BACKGROUND_THRESHOLD) {
                    litSum += luminance.toDouble()
                    litCount += 1
                }
            }
            val exposure = if (litCount > 0) {
                (TARGET_TEXTURE_LUMINANCE / (litSum / litCount).toFloat())
                    .coerceIn(1.0f, MAX_TEXTURE_EXPOSURE)
            } else {
                1.0f
            }

            val bb = ByteBuffer.allocateDirect(w * h * 4).order(ByteOrder.LITTLE_ENDIAN)
            for (px in pixels) {
                val r = (px shr 16) and 0xFF
                val g = (px shr 8) and 0xFF
                val b = px and 0xFF
                val luminance = (r + g + b) / 3
                if (luminance > TEXTURE_BACKGROUND_THRESHOLD) {
                    bb.put((r * exposure).toInt().coerceAtMost(255).toByte())  // R
                    bb.put((g * exposure).toInt().coerceAtMost(255).toByte())  // G
                    bb.put((b * exposure).toInt().coerceAtMost(255).toByte())  // B
                } else {
                    bb.put(r.toByte())  // R
                    bb.put(g.toByte())  // G
                    bb.put(b.toByte())  // B
                }
                bb.put(0xFF.toByte())                    // A (JPG 무알파)
            }
            bb.rewind()

            // Internal format SRGB8_A8: 텍스처 메모리에 sRGB-인코딩된 바이트가 저장
            // 됨을 명시. 셰이더에서 sample 시 하드웨어가 자동으로 sRGB → linear 변환
            // 적용해 정확한 색감 보장. RGBA8 (linear) 로 두면 sRGB-인코딩된 JPG 가
            // linear 로 잘못 해석되어 색이 흰색/회색으로 desaturated.
            //
            // [A안: 화질] 전체 mipmap 체인 할당 + level 0 업로드 후 generateMipmaps
            // 로 하위 레벨 자동 생성. mipmap 없이 LINEAR 만 쓰면 텍스처가 축소될 때
            // 픽셀이 그대로 보여 "네모난 단위" 로 보이는 원인.
            val mipLevels = 32 - Integer.numberOfLeadingZeros(maxOf(w, h))  // floor(log2(max))+1
            val texture = Texture.Builder()
                .width(w)
                .height(h)
                .levels(mipLevels)
                .sampler(Texture.Sampler.SAMPLER_2D)
                .format(Texture.InternalFormat.SRGB8_A8)
                .build(engine)

            val pbd = Texture.PixelBufferDescriptor(
                bb,
                Texture.Format.RGBA,
                Texture.Type.UBYTE,
            )
            texture.setImage(engine, 0, pbd)
            // level 0 의 데이터로부터 (level 1, 2, …, mipLevels-1) 자동 생성. 셰이더
            // sample 시 GPU 가 LOD 에 맞춰 적절한 레벨 선택 → 매끄럽게 표시.
            texture.generateMipmaps(engine)
            return texture
        } catch (e: Exception) {
            Log.e(TAG, "loadJpgAsTexture failed for $jpgPath", e)
            return null
        }
    }

    private fun loadIndicesBin(absolutePath: String): ByteBuffer {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size % 4 == 0) {
            "indices.bin 크기가 4 의 배수가 아님: ${bytes.size}"
        }
        // Filament IndexBuffer.setBuffer 는 direct ByteBuffer 를 요구. native 버퍼로 복사.
        return ByteBuffer.allocateDirect(bytes.size)
            .order(ByteOrder.LITTLE_ENDIAN)
            .also { it.put(bytes); it.rewind() }
    }

    private fun loadUvsBin(absolutePath: String): ByteBuffer {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size % 4 == 0) {
            "uvs.bin 크기가 4 의 배수가 아님: ${bytes.size}"
        }
        // subdivision 적용 후 verts 수가 가변 — 최소 base verts 보장만 검사.
        val totalFloats = bytes.size / 4
        require(totalFloats >= BASE_VERT_COUNT * 2 && totalFloats % 2 == 0) {
            "uvs.bin 의 float32 개수 비정상: 최소 ${BASE_VERT_COUNT * 2}, 실제 $totalFloats"
        }
        return ByteBuffer.allocateDirect(bytes.size)
            .order(ByteOrder.LITTLE_ENDIAN)
            .also { it.put(bytes); it.rewind() }
    }

    fun updateLandmarks(result: FaceLandmarkerResult) {
        latestResult.set(result)
    }

    fun clearLandmarks() {
        latestResult.set(null)
        expressionCalibrator.reset()
        engineFaceLostPolicy.reset()
        proxyFaceLostPolicy.reset()
        faceVisibility = FaceTrackingVisibility.HIDDEN
        rawScaleBaseline = null
        smoothedLiveScale = 1f
        smoothedProxyRootScale = 1f
        lastCanonicalUploadTimestampMs = Long.MIN_VALUE
        lastMorphApplyTimestampMs = Long.MIN_VALUE
        cachedProxyPoseTimestampMs = Long.MIN_VALUE
        cachedProxyPose = null
        proxyScaleInitialized = false
        softRecalibrationFramesRemaining = 0
        lastPoseForMotion = null
        lastProxyPoseForMotion = null
        currentYawDegrees = 0f
        currentPitchDegrees = 0f
        currentRollDegrees = 0f
        currentHeadMotion = 0f
        lastMorphBaselineLogUptimeMs = 0L
        lastProxyAttachmentLogUptimeMs = 0L
        loggedFirstProxyAttachmentPose = false
        setGlbVisible(false)
        setLegacyCanonicalVisible(false)
    }

    private fun releaseCurrentMask() {
        val engine = try { modelViewer?.engine } catch (_: Throwable) { null }

        if (canonicalOwnsRenderableEntity && canonicalRenderableEntity != 0) {
            try { modelViewer?.scene?.removeEntity(canonicalRenderableEntity) } catch (t: Throwable) {
                Log.w(TAG, "remove canonical renderable failed", t)
            }
            try { engine?.destroyEntity(canonicalRenderableEntity) } catch (t: Throwable) {
                Log.w(TAG, "destroy canonical entity failed", t)
            }
        }

        canonicalVB?.let { vb ->
            try { engine?.destroyVertexBuffer(vb) } catch (t: Throwable) {
                Log.w(TAG, "destroyVertexBuffer failed", t)
            }
        }
        canonicalIB?.let { ib ->
            try { engine?.destroyIndexBuffer(ib) } catch (t: Throwable) {
                Log.w(TAG, "destroyIndexBuffer failed", t)
            }
        }
        canonicalFaceTexture?.let { tex ->
            try { engine?.destroyTexture(tex) } catch (t: Throwable) {
                Log.w(TAG, "destroyTexture failed", t)
            }
        }
        canonicalMaterialInstance?.let { mi ->
            try { engine?.destroyMaterialInstance(mi) } catch (t: Throwable) {
                Log.w(TAG, "destroyMaterialInstance failed", t)
            }
        }
        canonicalMaterial?.let { mat ->
            try { engine?.destroyMaterial(mat) } catch (t: Throwable) {
                Log.w(TAG, "destroyMaterial failed", t)
            }
        }

        canonicalVB = null
        canonicalIB = null
        canonicalPositions = null
        canonicalPositionsFloat = null
        canonicalPositionsArray = null
        canonicalParentA = null
        canonicalParentB = null
        canonicalTotalVertCount = 0
        canonicalIndexCount = 0
        canonicalRenderableEntity = 0
        canonicalVisible = true
        canonicalOwnsRenderableEntity = false
        canonicalFaceTexture = null
        canonicalMaterialInstance = null
        canonicalMaterial = null
        canonicalReady = false
        legacyCanonicalMode = false
        hybridCanonicalOuterMode = false
        currentGlbBuffer = null
        currentLoadState = LoadState.IDLE
        currentMaskProfile = "unknown"
        currentMorphQuality = "unknown"
        currentShapePreserving = false
        bindCalibrationMatrix = PoseMatrix4.identity()
        glbRootEntity = 0
        glbRenderableEntities = intArrayOf()
        glbRenderableBindings = emptyList()
        glbVisible = true
        engineFaceLostPolicy.reset()
        proxyFaceLostPolicy.reset()
        faceVisibility = FaceTrackingVisibility.HIDDEN
        lastMorphTimingLogUptimeMs = 0L
        lastMorphBaselineLogUptimeMs = 0L
        lastProxyAttachmentLogUptimeMs = 0L
        lastCanonicalUploadTimestampMs = Long.MIN_VALUE
        lastMorphApplyTimestampMs = Long.MIN_VALUE
        cachedProxyPoseTimestampMs = Long.MIN_VALUE
        cachedProxyPose = null
        loggedFirstProxyAttachmentPose = false
        glbRootTransformMissingLogged = false
        rawScaleBaseline = null
        smoothedLiveScale = 1f
        smoothedProxyRootScale = 1f
        proxyScaleInitialized = false
        softRecalibrationFramesRemaining = 0
        lastPoseForMotion = null
        lastProxyPoseForMotion = null
        currentYawDegrees = 0f
        currentPitchDegrees = 0f
        currentRollDegrees = 0f
        currentHeadMotion = 0f
        expressionCalibrator.reset()

        try {
            if (modelViewer?.asset != null) {
                modelViewer?.destroyModel()
            }
        } catch (t: Throwable) {
            Log.w(TAG, "destroyModel failed", t)
        }
    }

    private var destroyed: Boolean = false

    fun destroy() {
        if (destroyed) return
        destroyed = true

        // 각 단계를 독립 try-catch 로 감싸 — Engine 이 외부에서 이미 파괴된 케이스
        // (PlatformView dispose 와 Filament 자체 정리가 race) 에서도 모든 단계가
        // 시도되도록. IllegalStateException("Calling method on destroyed Engine") 무시.
        try { choreographer.removeFrameCallback(frameCallback) } catch (t: Throwable) {
            Log.w(TAG, "removeFrameCallback failed", t)
        }

        val engine = try { modelViewer?.engine } catch (_: Throwable) { null }

        releaseCurrentMask()
        modelViewer = null
    }

    companion object {
        private const val TAG = "MaskFilamentRenderer"

        // MediaPipe FaceMesh 의 canonical face vertex 개수 — base verts.
        // Tasks API 의 face_landmarker.task 는 478 (468 face + 10 iris) 반환 →
        // canonical 토폴로지엔 첫 468 만 사용. iris 는 별도 anchor 라 무시.
        // 베이크 시점 1차 midpoint subdivision 후 총 verts 는 약 1,833 (468 + ~1,365)
        // — 정확한 수는 런타임에서 uvs.bin 의 길이로부터 결정 (canonicalTotalVertCount).
        const val BASE_VERT_COUNT = 468

        // NDC 좌표를 viewport 에 맞춰 축소하는 임시 상수.
        // Filament 카메라 FOV(~28°)가 폰 카메라 FOV(~63°)보다 좁아 같은 NDC 범위가
        // 더 큰 픽셀 영역에 매핑됨 → 메시가 화면을 벗어나거나 얼굴보다 크게 렌더.
        // X/Y 분리: 사용자 피드백 — 가로는 OK, 세로는 살짝 더 길어야 얼굴 비율과 맞음.
        // Phase 5 에서 정밀 카메라 매칭(`mv.camera.setProjection(폰 vertical FOV)`)
        // 으로 대체하면 이 상수는 1.0 으로 회복.
        private const val COORD_SCALE_X: Float = 0.4f
        private const val COORD_SCALE_Y: Float = 0.45f
        private const val TEXTURE_BACKGROUND_THRESHOLD: Int = 8
        private const val TARGET_TEXTURE_LUMINANCE: Float = 128.0f
        private const val MAX_TEXTURE_EXPOSURE: Float = 1.9f
        private const val FACE_LOST_HOLD_MS: Long = 220L
        private const val MORPH_TIMING_LOG_INTERVAL_MS: Long = 1_000L
        private const val PROXY_ATTACHMENT_LOG_INTERVAL_MS: Long = 1_000L
        private const val DEFAULT_RUNTIME_GLB_BYTES: Long = 32L * 1024L * 1024L
        private const val MAX_RUNTIME_GLB_BYTES: Long = 96L * 1024L * 1024L
        private const val MOBILE_PROXY_MORPH_PROFILE = "mobile_proxy_morph"
        private const val HYBRID_CANONICAL_OUTER_PROFILE = "hybrid_canonical_outer"
        private const val HYBRID_CANONICAL_OVERLAY_PROFILE = "hybrid_canonical_overlay"
        private val HYBRID_CANONICAL_OVERLAY_PROFILES = setOf(
            HYBRID_CANONICAL_OVERLAY_PROFILE,
            HYBRID_CANONICAL_OUTER_PROFILE,
        )
        private val LEGACY_CANONICAL_PROFILES = setOf("legacy", "canonical_recovery")
        private val STATIC_ROOT_SCALE = PoseVector3.ONE
        private const val LIVE_SCALE_MIN: Float = 0.85f
        private const val LIVE_SCALE_MAX: Float = 1.15f
        private const val LIVE_SCALE_EMA_ALPHA: Float = 0.08f
        private const val PROXY_ROOT_SCALE_EMA_ALPHA: Float = 0.18f
        private const val HYBRID_PROXY_ROOT_SCALE_EMA_ALPHA: Float = 0.35f
        private const val FACE_RESULT_STALE_MS: Long = 900L
        private const val CANONICAL_OVERLAY_PRIORITY: Int = 7
        private const val PROXY_SCALE_MOTION_NORMALIZER: Float = 0.08f
        private const val MORPH_NONZERO_EPSILON: Float = 0.001f
        private const val SOFT_RECALIBRATION_FRAMES: Int = 15
        private const val SOFT_RECALIBRATION_ALPHA: Float = 0.15f
        private const val SCALE_EPSILON: Float = 0.000001f
        private const val HEAD_MOTION_TRANSLATION_NORMALIZER: Float = 0.02f
        private const val HEAD_MOTION_ROTATION_NORMALIZER_RADIANS: Float = 0.18f
    }
}
