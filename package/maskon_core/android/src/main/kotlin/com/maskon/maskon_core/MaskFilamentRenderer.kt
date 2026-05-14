package com.maskon.maskon_core

import android.content.Context
import android.graphics.BitmapFactory
import android.graphics.Matrix as AndroidMatrix
import android.os.SystemClock
import android.util.Log
import android.view.Choreographer
import android.view.SurfaceView
import android.view.View as AndroidView
import com.google.android.filament.Box
import com.google.android.filament.Camera
import com.google.android.filament.Engine
import com.google.android.filament.EntityManager
import com.google.android.filament.IndexBuffer
import com.google.android.filament.IndirectLight
import com.google.android.filament.LightManager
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
import com.maskon.maskon_core.expression.SparseLandmarkResidualDeformer
import com.maskon.maskon_core.expression.SourceLandmarkResidualDeformer
import com.google.mediapipe.tasks.components.containers.NormalizedLandmark
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarkerResult
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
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
    private val surfaceView: SurfaceView,
    private val onPrivacyCoverRequiredChanged: ((Boolean) -> Unit)? = null,
) {
    private var modelViewer: ModelViewer? = null
    private var overlayLightEntity: Int = 0
    private var overlayIndirectLight: IndirectLight? = null
    private var pbrOverlayRenderingConfigured: Boolean = false
    private lateinit var choreographer: Choreographer
    private val latestResult = AtomicReference<FaceLandmarkerResult?>(null)
    private val latestLocalLandmarkFrame = AtomicReference<LocalLandmarkFrame?>(null)
    private var modelRootEntity: Int = 0
    private var modelRenderableEntities: IntArray = intArrayOf()
    private var modelRenderableBindings: List<RenderableRigBinding> = emptyList()
    private var modelVisible: Boolean = true
    @Volatile private var currentMaskId: String = "unknown"
    private var faceVisibility: FaceTrackingVisibility = FaceTrackingVisibility.HIDDEN
    private val engineFaceLostPolicy = FaceLostStatePolicy<EnginePose>(holdMillis = FACE_LOST_HOLD_MS)
    private val proxyFaceLostPolicy = FaceLostStatePolicy<ProxyAttachmentPose>(holdMillis = FACE_LOST_HOLD_MS)
    private val hybridProxyFaceLostPolicy = FaceLostStatePolicy<ProxyAttachmentPose>(
        holdMillis = FACE_LOST_HOLD_MS,
        hideAfterHold = false,
    )
    private val facePatchOnlyFaceLostPolicy = FaceLostStatePolicy<Unit>(
        holdMillis = FACE_LOST_HOLD_MS,
        hideAfterHold = false,
    )
    private val localAttachmentFaceLostPolicy = FaceLostStatePolicy<SelectedAttachmentPose>(
        holdMillis = FACE_LOST_HOLD_MS,
        hideAfterHold = false,
    )
    private var lastMorphTimingLogUptimeMs: Long = 0L
    private var lastMorphBaselineLogUptimeMs: Long = 0L
    private var lastProxyAttachmentLogUptimeMs: Long = 0L
    private var lastFacePatchTimingLogUptimeMs: Long = 0L
    private var lastFacePatchPredictionLogUptimeMs: Long = 0L
    private var lastLocalLandmarkRejectLogUptimeMs: Long = 0L
    private var facePatchPredictionUploadedPose: FacePatchRenderPose? = null
    private var facePatchPredictionVelocityXPerMs: Float = 0f
    private var facePatchPredictionVelocityYPerMs: Float = 0f
    private var facePatchPredictionSmoothedDeltaX: Float = 0f
    private var facePatchPredictionSmoothedDeltaY: Float = 0f
    private var facePatchPredictionEnabled: Boolean = false
    private val facePatchPredictionTransformScratch = FloatArray(16)
    private var lastCanonicalUploadTimestampMs: Long = Long.MIN_VALUE
    private var lastMorphApplyTimestampMs: Long = Long.MIN_VALUE
    private var frameCallbackPosted: Boolean = false
    private var nativeSurfaceDetached: Boolean = false
    private var destroyed: Boolean = false
    private var cachedProxyPoseTimestampMs: Long = Long.MIN_VALUE
    private var cachedProxyPose: ProxyAttachmentPose? = null
    private var loggedFirstProxyAttachmentPose: Boolean = false
    private var modelRootTransformMissingLogged: Boolean = false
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
    @Volatile private var currentLoadState: LoadState = LoadState.IDLE
    private var currentMaskProfile: String = "unknown"
    private var currentMorphQuality: String = "unknown"
    private var currentShapePreserving: Boolean = false
    private var bindCalibrationMatrix: PoseMatrix4 = PoseMatrix4.identity()

    // Canonical face patch geometry. Position changes every frame; UV and indices stay static.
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
    private var canonicalBasePositionsArray: FloatArray? = null
    private var canonicalDeformWeights: FloatArray? = null
    private var canonicalParentA: IntArray? = null       // 새 vertex 의 첫 부모 인덱스 (length = newVertCount)
    private var canonicalParentB: IntArray? = null       // 새 vertex 의 둘째 부모 인덱스
    private var canonicalRestPositionsArray: FloatArray? = null
    private var attachedExtras: CanonicalExtraAttachment? = null
    private var landmarkToSourceVertex: IntArray? = null
    private var sparseVertexOffsets: IntArray? = null
    private var sparseLandmarkIndices: IntArray? = null
    private var sparseLandmarkWeights: FloatArray? = null
    private var landmarkCurrentLocal: FloatArray? = null
    private var landmarkNeutralLocal: FloatArray? = null
    private var landmarkBaselineFrameCount: Int = 0
    private var pendingSourceLandmarkDeltaBundleDir: File? = null
    private var pendingSourceLandmarkDeltaLogged: Boolean = false
    private var lastSourceGeometryPendingLogUptimeMs: Long = 0L
    private var sourceLandmarkDeltaInstallFailed: Boolean = false
    private val latestLandmarkViewportTransform = AtomicReference(LandmarkViewportTransform.IDENTITY)
    private val latestLandmarkFrameGeometry = AtomicReference(LandmarkFrameGeometry.EMPTY)
    private var lastLandmarkViewportTransformLogUptimeMs: Long = 0L
    private var canonicalTotalVertCount: Int = 0         // base + new = total
    private var canonicalIndexCount: Int = 0
    private var canonicalReady: Boolean = false
    private var canonicalRenderableEntity: Int = 0       // setLayerMask 로 mesh visibility on/off
    private var canonicalVisible: Boolean = true         // 마지막 visibility 캐시 (중복 setLayerMask 회피)
    private var canonicalFaceTexture: Texture? = null    // baseColorMap 에 binding 된 face.jpg
    private var canonicalMaterial: Material? = null      // .filamat 로드된 unlit material
    private var canonicalMaterialInstance: MaterialInstance? = null  // 우리 instance
    private var canonicalFacePatchViews: Map<String, FacePatchViewSpec> = emptyMap()
    private var activeCanonicalFacePatchViewId: String? = null
    private var mouthInteriorVB: VertexBuffer? = null
    private var mouthInteriorIB: IndexBuffer? = null
    private var mouthInteriorPositions: ByteBuffer? = null
    private var mouthInteriorPositionsFloat: java.nio.FloatBuffer? = null
    private var mouthInteriorPositionsArray: FloatArray? = null
    private var mouthInteriorRenderableEntity: Int = 0
    private var mouthInteriorVisible: Boolean = false
    private var mouthInteriorTexture: Texture? = null
    private var mouthInteriorMaterial: Material? = null
    private var mouthInteriorMaterialInstance: MaterialInstance? = null
    private var canonicalExtraTexture: Texture? = null
    private var canonicalExtraMaterial: Material? = null
    private var canonicalExtraMaterialInstance: MaterialInstance? = null
    private var legacyCanonicalMode: Boolean = false
    private var hybridCanonicalOuterMode: Boolean = false
    private var hybridCanonicalOuterFitAnchors: HybridCanonicalOuterFitAnchors? = null
    private val hybridCanonicalFitScratch = HybridCanonicalFitResult()
    private val hybridCanonicalFitMatrixScratch = FloatArray(16)
    private val hybridCanonicalLastGoodFitMatrix = FloatArray(16)
    private var hybridCanonicalLastGoodFitUptimeMs: Long = Long.MIN_VALUE
    private var hybridCanonicalLastGoodFitReady: Boolean = false
    private var lastHybridCanonicalFitLogUptimeMs: Long = 0L
    private var canonicalWithAttachedExtrasMode: Boolean = false
    private var localLandmarkDeltaMode: Boolean = false
    private var sourceLandmarkSparseMode: Boolean = false
    private var canonicalOwnsRenderableEntity: Boolean = false
    @Volatile private var privacyCoverRequired: Boolean = true

    private val frameCallback = object : Choreographer.FrameCallback {
        override fun doFrame(currentTimeNanos: Long) {
            frameCallbackPosted = false
            if (destroyed) return
            if (!surfaceView.isAttachedToWindow) return
            if (!surfaceView.holder.surface.isValid) {
                postFrameCallbackIfNeeded()
                return
            }
            val mv = modelViewer ?: return

            configureFrameCamera(mv)

            // ModelViewer 의 orbit manipulator 가 카메라를 마음대로 움직이는 것을
            // 매 프레임 lookAt 으로 무력화.
            mv.camera.lookAt(
                0.0, 0.0, 0.5,    // eye = +Z 쪽 50cm
                0.0, 0.0, 0.0,    // 메시 중심 응시
                0.0, 1.0, 0.0,    // up = +Y
            )

            // Default live path: face patch geometry is driven directly. The old 468-vertex
            // overwrite path remains available only through the legacy helper below.
            val nowMs = SystemClock.uptimeMillis()

            val result = latestResult.get()
            val faceResult = freshFaceResult(result, nowMs)
            val framePrivacyCoverRequired = currentLoadState != LoadState.LOADED || faceResult == null

            if (hybridCanonicalOuterMode) {
                renderHybridCanonicalOuterFrame(mv, faceResult, nowMs)
                modelViewer?.render(currentTimeNanos)
                setPrivacyCoverRequired(framePrivacyCoverRequired)
                postFrameCallbackIfNeeded()
                return
            }

            if (legacyCanonicalMode) {
                if (faceResult != null && shouldUploadCanonicalFor(faceResult)) {
                    updateLegacyCanonicalPositions(faceResult.faceLandmarks()[0])
                }
                setLegacyCanonicalVisible(faceResult != null)
                modelViewer?.render(currentTimeNanos)
                setPrivacyCoverRequired(framePrivacyCoverRequired)
                postFrameCallbackIfNeeded()
                return
            }

            renderEnginePoseFrame(mv, faceResult, nowMs)

            modelViewer?.render(currentTimeNanos)
            setPrivacyCoverRequired(framePrivacyCoverRequired)
            postFrameCallbackIfNeeded()
        }
    }

    private val surfaceAttachListener = object : AndroidView.OnAttachStateChangeListener {
        override fun onViewAttachedToWindow(v: AndroidView) {
            nativeSurfaceDetached = false
            postFrameCallbackIfNeeded()
        }

        override fun onViewDetachedFromWindow(v: AndroidView) {
            nativeSurfaceDetached = true
            removeFrameCallbackIfPosted()
        }
    }

    private data class RenderableRigBinding(
        val stableKey: String,
        val entity: Int,
        val morphTargetNames: Array<String>,
        val normalizedMorphTargetNames: List<String>,
        val morphWeights: FloatArray,
    )

    private data class FacePatchViewSpec(
        val id: String,
        val texturePath: String,
        val uvsPath: String,
        val yawCenterDegrees: Float,
    )

    private data class LocalLandmarkFrame(
        val timestampMs: Long,
        val packedNormalizedLandmarks: FloatArray,
    )

    private data class FacePatchRenderPose(
        val timestampMs: Long,
        val centerX: Float,
        val centerY: Float,
        val faceWidth: Float,
    )

    internal data class LandmarkViewportSnapshot(
        val xScale: Float,
        val xOffset: Float,
        val yScale: Float,
        val yOffset: Float,
        val zScale: Float,
    ) {
        fun mapX(x: Float): Float = x * xScale + xOffset
        fun mapY(y: Float): Float = y * yScale + yOffset
        fun mapZ(z: Float): Float = z * zScale
    }

    internal data class FacePatchGeometrySnapshot(
        val clipPositions: FloatArray,
        val vertexCount: Int,
    )

    internal data class RecordingStateSnapshot(
        val latestFaceResult: FaceLandmarkerResult?,
        val viewportTransform: LandmarkViewportSnapshot,
        val analysisImageWidth: Int,
        val analysisImageHeight: Int,
        val analysisToSensorTransform: AndroidMatrix?,
        val previewViewportWidth: Int,
        val previewViewportHeight: Int,
        val facePatchGeometry: FacePatchGeometrySnapshot?,
        val mouthInteriorOverlayEnabled: Boolean,
        val isMaskLoaded: Boolean,
        val loadState: LoadState,
        val maskId: String,
    )

    private data class LandmarkFrameGeometry(
        val imageWidth: Int,
        val imageHeight: Int,
        val viewportWidth: Int,
        val viewportHeight: Int,
        val analysisToSensorTransform: AndroidMatrix?,
    ) {
        companion object {
            val EMPTY = LandmarkFrameGeometry(0, 0, 0, 0, null)
        }
    }

    private fun freshFaceResult(
        result: FaceLandmarkerResult?,
        nowMs: Long,
    ): FaceLandmarkerResult? {
        if (result == null || result.faceLandmarks().isEmpty()) return null
        val ageMs = nowMs - result.timestampMs()
        if (ageMs > FACE_RESULT_STALE_MS) return null
        return result
    }

    private fun freshLocalLandmarkFrame(
        frame: LocalLandmarkFrame?,
        nowMs: Long,
    ): LocalLandmarkFrame? {
        if (frame == null) return null
        val ageMs = nowMs - frame.timestampMs
        if (ageMs > FACE_RESULT_STALE_MS) return null
        return frame
    }

    fun isPrivacyCoverRequired(): Boolean =
        privacyCoverRequired ||
            currentLoadState != LoadState.LOADED ||
            freshFaceResult(latestResult.get(), SystemClock.uptimeMillis()) == null

    private fun setPrivacyCoverRequired(required: Boolean) {
        if (privacyCoverRequired == required) return
        privacyCoverRequired = required
        onPrivacyCoverRequiredChanged?.invoke(required)
    }

    private fun copyLocalLandmarkFrame(result: FaceLandmarkerResult): LocalLandmarkFrame? {
        val landmarks = result.faceLandmarks().firstOrNull() ?: return null
        if (landmarks.size < BASE_VERT_COUNT) return null
        val packed = FloatArray(BASE_VERT_COUNT * 3)
        for (index in 0 until BASE_VERT_COUNT) {
            val landmark = landmarks[index]
            val x = landmark.x()
            val y = landmark.y()
            val z = landmark.z()
            if (!isPlausibleLocalLandmarkCoordinate(x, y, z)) {
                maybeLogRejectedLocalLandmark(index, x, y, z)
                return null
            }
            val offset = index * 3
            packed[offset] = x
            packed[offset + 1] = y
            packed[offset + 2] = z
        }
        return LocalLandmarkFrame(
            timestampMs = result.timestampMs(),
            packedNormalizedLandmarks = packed,
        )
    }

    private fun isPlausibleLocalLandmarkCoordinate(
        x: Float,
        y: Float,
        z: Float,
    ): Boolean =
        x.isFinite() &&
            y.isFinite() &&
            z.isFinite() &&
            x in LOCAL_LANDMARK_NORMALIZED_MIN..LOCAL_LANDMARK_NORMALIZED_MAX &&
            y in LOCAL_LANDMARK_NORMALIZED_MIN..LOCAL_LANDMARK_NORMALIZED_MAX &&
            abs(z) <= LOCAL_LANDMARK_Z_ABS_MAX

    private fun maybeLogRejectedLocalLandmark(
        index: Int,
        x: Float,
        y: Float,
        z: Float,
    ) {
        val nowMs = SystemClock.uptimeMillis()
        if (nowMs - lastLocalLandmarkRejectLogUptimeMs < LOCAL_LANDMARK_REJECT_LOG_INTERVAL_MS) return
        lastLocalLandmarkRejectLogUptimeMs = nowMs
        Log.w(TAG, "Rejected implausible local landmark frame: " +
            "index=$index x=${String.format("%.4f", x)} " +
            "y=${String.format("%.4f", y)} z=${String.format("%.4f", z)}")
    }

    private fun shouldUploadCanonicalFor(result: FaceLandmarkerResult): Boolean {
        val timestampMs = result.timestampMs()
        if (timestampMs == lastCanonicalUploadTimestampMs) return false
        lastCanonicalUploadTimestampMs = timestampMs
        return true
    }

    private fun shouldUploadLocalLandmarksFor(frame: LocalLandmarkFrame): Boolean {
        val timestampMs = frame.timestampMs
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
            applyModelRootTransform(mv, poseToRender.rootMatrix)
            maybeLogProxyAttachmentPose(poseToRender, decision.visibility, nowMs)
            setModelVisible(true)

            if (faceResult != null && shouldApplyMorphsFor(faceResult)) {
                applyRenderableMorphWeights(faceResult)
            }
        } else {
            setModelVisible(false)
        }
    }

    private fun renderLocalLandmarkDeltaFrame(
        mv: ModelViewer,
        faceResult: FaceLandmarkerResult?,
        landmarkFrame: LocalLandmarkFrame?,
        nowMs: Long,
    ) {
        val proxyPose = landmarkFrame
            ?.let(::extractProxyAttachmentPose)
            ?.let { smoothProxyAttachmentPose(it, HYBRID_PROXY_ROOT_SCALE_EMA_ALPHA) }
        val detectedPose = AttachmentPoseSelector.selectRootPose(
            facialTransformationMatrixes = facialTransformationMatrixes(faceResult),
            proxyAttachmentPose = proxyPose,
            bindCalibration = bindCalibrationMatrix,
            applyLiveScale = false,
        )
        val decision = localAttachmentFaceLostPolicy.update(detectedPose, nowMs)
        handleFaceTrackingDecision(decision)

        val poseToRender = decision.pose
        if (decision.shouldRender && poseToRender != null) {
            when (poseToRender.source) {
                AttachmentPoseSource.FACIAL_TRANSFORMATION_MATRIX -> {
                    poseToRender.enginePose?.let(::updatePoseDerivedControls)
                }
                AttachmentPoseSource.PROXY_LANDMARKS -> {
                    poseToRender.proxyPose?.let { proxy ->
                        updateProxyPoseDerivedControls(proxy)
                        maybeLogProxyAttachmentPose(proxy, decision.visibility, nowMs)
                    }
                }
            }
            applyModelRootTransform(mv, poseToRender.rootMatrix)
            setModelVisible(true)
            if (landmarkFrame != null && shouldUploadLocalLandmarksFor(landmarkFrame)) {
                updateLocalLandmarkDeltaPositions(
                    landmarkFrame.packedNormalizedLandmarks,
                    poseToRender.rootMatrix,
                )
            }
        } else {
            if (landmarkNeutralLocal == null) {
                uploadCanonicalBasePositions()
            }
            setModelVisible(false)
        }
    }

    private fun renderHybridCanonicalOuterFrame(
        mv: ModelViewer,
        faceResult: FaceLandmarkerResult?,
        nowMs: Long,
    ) {
        if (modelRootEntity == 0 && hybridCanonicalOuterFitAnchors == null) {
            renderFacePatchOnlyFrame(mv, faceResult, nowMs)
            return
        }

        val detectedPose = faceResult
            ?.let(::extractProxyAttachmentPose)
            ?.let { smoothProxyAttachmentPose(it, HYBRID_PROXY_ROOT_SCALE_EMA_ALPHA) }
        val decision = hybridProxyFaceLostPolicy.update(detectedPose, nowMs)
        handleFaceTrackingDecision(decision)

        val poseToRender = decision.pose
        if (decision.shouldRender && poseToRender != null) {
            updateProxyPoseDerivedControls(poseToRender)
            faceResult?.let(::extractEnginePose)?.let(::updatePoseAnglesOnly)
            updateCanonicalFacePatchViewForYaw(currentYawDegrees)
            if (modelRootEntity != 0) {
                val didApplyFit = applyHybridCanonicalOuterFitRoot(
                    mv = mv,
                    faceResult = faceResult,
                    fallbackPose = poseToRender,
                    nowMs = nowMs,
                )
                if (!didApplyFit) {
                    applyModelRootTransform(mv, poseToRender.rootMatrix)
                }
            }
            maybeLogProxyAttachmentPose(poseToRender, decision.visibility, nowMs)
            setModelVisible(false)
            if (faceResult != null && shouldUploadCanonicalFor(faceResult)) {
                val uploadStartedNs = SystemClock.elapsedRealtimeNanos()
                updateLegacyCanonicalPositions(faceResult.faceLandmarks()[0])
                updateMouthInteriorOverlay(faceResult.faceLandmarks()[0])
                val uploadUs = (SystemClock.elapsedRealtimeNanos() - uploadStartedNs) / 1_000.0
                maybeLogFacePatchFrameTiming(faceResult, uploadUs, nowMs)
            }
            setLegacyCanonicalVisible(true)
        } else {
            setModelVisible(false)
            setLegacyCanonicalVisible(false)
            setMouthInteriorVisible(false)
        }
    }

    private fun renderFacePatchOnlyFrame(
        mv: ModelViewer,
        faceResult: FaceLandmarkerResult?,
        nowMs: Long,
    ) {
        val freshFaceResult = faceResult
        val landmarks = freshFaceResult?.faceLandmarks()?.firstOrNull()
        val decision = facePatchOnlyFaceLostPolicy.update(if (landmarks != null) Unit else null, nowMs)
        handleFaceTrackingDecision(decision)
        if (landmarks == null) {
            resetFacePatchPrediction()
        }

        setModelVisible(false)
        if (decision.shouldRender) {
            if (freshFaceResult != null && landmarks != null) {
                freshFaceResult.let(::extractEnginePose)?.let(::updatePoseAnglesOnly)
                updateCanonicalFacePatchViewForYaw(currentYawDegrees)
                if (shouldUploadCanonicalFor(freshFaceResult)) {
                    val uploadStartedNs = SystemClock.elapsedRealtimeNanos()
                    updateLegacyCanonicalPositions(landmarks)
                    updateMouthInteriorOverlay(landmarks)
                    updateFacePatchPredictionOnUpload(freshFaceResult, landmarks)
                    val uploadUs = (SystemClock.elapsedRealtimeNanos() - uploadStartedNs) / 1_000.0
                    maybeLogFacePatchFrameTiming(freshFaceResult, uploadUs, nowMs)
                }
            }
            applyFacePatchPredictionDeltaTransform(mv, nowMs)
            setLegacyCanonicalVisible(true)
        } else {
            resetFacePatchPrediction()
            applyFacePatchPredictionDeltaTransform(mv, nowMs)
            setLegacyCanonicalVisible(false)
            setMouthInteriorVisible(false)
        }
    }

    private fun applyHybridCanonicalOuterFitRoot(
        mv: ModelViewer,
        faceResult: FaceLandmarkerResult?,
        fallbackPose: ProxyAttachmentPose,
        nowMs: Long,
    ): Boolean {
        val anchors = hybridCanonicalOuterFitAnchors ?: return false
        val landmarks = faceResult?.faceLandmarks()?.firstOrNull() ?: return false
        val fit = hybridCanonicalFitScratch
        if (!solveHybridCanonicalFit(
            anchors = anchors,
            landmarks = landmarks,
            viewportTransform = latestLandmarkViewportTransform.get(),
            out = fit,
        )) {
            return applyHybridCanonicalHeldFitRoot(
                mv = mv,
                anchors = anchors,
                reason = "solveFailed",
                nowMs = nowMs,
            )
        }
        if (fit.anisotropy > HYBRID_CANONICAL_FIT_MAX_ANISOTROPY) {
            return applyHybridCanonicalHeldFitRoot(
                mv = mv,
                anchors = anchors,
                reason = "anisotropyTooLarge",
                nowMs = nowMs,
                fit = fit,
            )
        }
        if (fit.residualMean > HYBRID_CANONICAL_FIT_MAX_RESIDUAL_MEAN ||
            fit.residualMax > HYBRID_CANONICAL_FIT_MAX_RESIDUAL_MAX
        ) {
            return applyHybridCanonicalHeldFitRoot(
                mv = mv,
                anchors = anchors,
                reason = "residualTooLarge",
                nowMs = nowMs,
                fit = fit,
            )
        }

        fillHybridCanonicalFitRootMatrix(
            fit = fit,
            fallbackZ = fallbackPose.center.z,
            out = hybridCanonicalFitMatrixScratch,
        )
        System.arraycopy(
            hybridCanonicalFitMatrixScratch,
            0,
            hybridCanonicalLastGoodFitMatrix,
            0,
            hybridCanonicalFitMatrixScratch.size,
        )
        hybridCanonicalLastGoodFitUptimeMs = nowMs
        hybridCanonicalLastGoodFitReady = true
        maybeLogHybridCanonicalFit(fit, anchors, nowMs)
        applyModelRootTransform(mv, hybridCanonicalFitMatrixScratch)
        return true
    }

    private fun applyHybridCanonicalHeldFitRoot(
        mv: ModelViewer,
        anchors: HybridCanonicalOuterFitAnchors,
        reason: String,
        nowMs: Long,
        fit: HybridCanonicalFitResult? = null,
    ): Boolean {
        val holdAgeMs = nowMs - hybridCanonicalLastGoodFitUptimeMs
        if (hybridCanonicalLastGoodFitReady &&
            holdAgeMs >= 0L &&
            holdAgeMs <= HYBRID_CANONICAL_FIT_HOLD_MS
        ) {
            maybeLogHybridCanonicalFitHold(fit, anchors, reason, holdAgeMs, nowMs)
            applyModelRootTransform(mv, hybridCanonicalLastGoodFitMatrix)
            return true
        }

        maybeLogHybridCanonicalFitFallback(fit, anchors, reason, nowMs)
        return false
    }

    private fun maybeLogFacePatchFrameTiming(
        faceResult: FaceLandmarkerResult,
        canonicalUploadUs: Double,
        nowMs: Long,
    ) {
        if (nowMs - lastFacePatchTimingLogUptimeMs < FACE_PATCH_TIMING_LOG_INTERVAL_MS) return
        lastFacePatchTimingLogUptimeMs = nowMs
        val resultAgeMs = nowMs - faceResult.timestampMs()
        Log.d(TAG, "Face patch frame timing: " +
            "profile=$currentMaskProfile morphQuality=$currentMorphQuality " +
            "resultToRenderAgeMs=$resultAgeMs " +
            "canonicalUploadUs=${String.format("%.2f", canonicalUploadUs)}")
    }

    private fun updateFacePatchPredictionOnUpload(
        faceResult: FaceLandmarkerResult,
        landmarks: List<NormalizedLandmark>,
    ) {
        val currentPose = extractFacePatchRenderPose(
            landmarks = landmarks,
            timestampMs = faceResult.timestampMs(),
        ) ?: run {
            resetFacePatchPrediction()
            return
        }
        val previousPose = facePatchPredictionUploadedPose ?: run {
            resetFacePatchPrediction(currentPose)
            return
        }
        val dtMs = currentPose.timestampMs - previousPose.timestampMs
        if (dtMs <= 0L || dtMs > FACE_PATCH_PREDICTION_RESET_GAP_MS) {
            resetFacePatchPrediction(currentPose)
            return
        }

        val widthBase = previousPose.faceWidth.coerceAtLeast(FACE_PATCH_PREDICTION_MIN_FACE_WIDTH)
        val widthChange = abs(currentPose.faceWidth - previousPose.faceWidth) / widthBase
        if (!widthChange.isFinite() ||
            widthChange > FACE_PATCH_PREDICTION_FACE_WIDTH_JUMP_FRACTION
        ) {
            resetFacePatchPrediction(currentPose)
            return
        }

        val velocityX = (currentPose.centerX - previousPose.centerX) / dtMs.toFloat()
        val velocityY = (currentPose.centerY - previousPose.centerY) / dtMs.toFloat()
        if (!velocityX.isFinite() || !velocityY.isFinite()) {
            resetFacePatchPrediction(currentPose)
            return
        }
        val spikeLimit = currentPose.faceWidth * FACE_PATCH_PREDICTION_VELOCITY_SPIKE_FRACTION
        val hardMaxMs = FACE_PATCH_PREDICTION_HARD_MAX_MS.toFloat()
        if (abs(velocityX) * hardMaxMs > spikeLimit ||
            abs(velocityY) * hardMaxMs > spikeLimit
        ) {
            resetFacePatchPrediction(currentPose)
            return
        }

        facePatchPredictionUploadedPose = currentPose
        facePatchPredictionVelocityXPerMs = velocityX
        facePatchPredictionVelocityYPerMs = velocityY
        facePatchPredictionEnabled = true
    }

    private fun extractFacePatchRenderPose(
        landmarks: List<NormalizedLandmark>,
        timestampMs: Long,
    ): FacePatchRenderPose? {
        if (landmarks.size < BASE_VERT_COUNT) return null
        val viewportTransform = latestLandmarkViewportTransform.get()
        val left = landmarks[FACE_PATCH_PREDICTION_LEFT_INDEX]
        val right = landmarks[FACE_PATCH_PREDICTION_RIGHT_INDEX]
        val leftX = canonicalOverlayX(left, viewportTransform)
        val rightX = canonicalOverlayX(right, viewportTransform)
        val faceWidth = abs(rightX - leftX)
        if (!faceWidth.isFinite() || faceWidth <= FACE_PATCH_PREDICTION_MIN_FACE_WIDTH) {
            return null
        }

        var centerX = 0f
        var centerY = 0f
        for (index in FACE_PATCH_PREDICTION_ANCHOR_INDICES) {
            val landmark = landmarks[index]
            val x = canonicalOverlayX(landmark, viewportTransform)
            val y = canonicalOverlayY(landmark, viewportTransform)
            if (!x.isFinite() || !y.isFinite()) return null
            centerX += x
            centerY += y
        }
        val invCount = 1f / FACE_PATCH_PREDICTION_ANCHOR_INDICES.size.toFloat()
        return FacePatchRenderPose(
            timestampMs = timestampMs,
            centerX = centerX * invCount,
            centerY = centerY * invCount,
            faceWidth = faceWidth,
        )
    }

    private fun applyFacePatchPredictionDeltaTransform(
        mv: ModelViewer,
        nowMs: Long,
    ) {
        var targetDeltaX = 0f
        var targetDeltaY = 0f
        var ageMs: Long? = null
        var leadMs = 0f
        var offReason = "disabled"
        val uploadedPose = facePatchPredictionUploadedPose
        if (facePatchPredictionEnabled && uploadedPose != null) {
            val currentAgeMs = nowMs - uploadedPose.timestampMs
            ageMs = currentAgeMs
            if (currentAgeMs in 0L..FACE_PATCH_PREDICTION_HARD_MAX_MS) {
                leadMs = (currentAgeMs + FACE_PATCH_PREDICTION_HORIZON_MS)
                    .coerceAtMost(FACE_PATCH_PREDICTION_HARD_MAX_MS)
                    .toFloat()
                val maxDelta = uploadedPose.faceWidth * FACE_PATCH_PREDICTION_CLAMP_FRACTION
                val minDelta = uploadedPose.faceWidth * FACE_PATCH_PREDICTION_DEADBAND_FRACTION
                targetDeltaX = (facePatchPredictionVelocityXPerMs * leadMs)
                    .coerceIn(-maxDelta, maxDelta)
                targetDeltaY = (facePatchPredictionVelocityYPerMs * leadMs)
                    .coerceIn(-maxDelta, maxDelta)
                if (abs(targetDeltaX) < minDelta) targetDeltaX = 0f
                if (abs(targetDeltaY) < minDelta) targetDeltaY = 0f
                offReason = "applied"
            } else {
                resetFacePatchPrediction()
                offReason = "age"
            }
        }

        val deltaX: Float
        val deltaY: Float
        if (offReason == "applied") {
            facePatchPredictionSmoothedDeltaX +=
                (targetDeltaX - facePatchPredictionSmoothedDeltaX) * FACE_PATCH_PREDICTION_SMOOTHING_ALPHA
            facePatchPredictionSmoothedDeltaY +=
                (targetDeltaY - facePatchPredictionSmoothedDeltaY) * FACE_PATCH_PREDICTION_SMOOTHING_ALPHA
            deltaX = facePatchPredictionSmoothedDeltaX
            deltaY = facePatchPredictionSmoothedDeltaY
        } else {
            facePatchPredictionSmoothedDeltaX = 0f
            facePatchPredictionSmoothedDeltaY = 0f
            deltaX = 0f
            deltaY = 0f
        }

        fillFacePatchPredictionTranslationMatrix(deltaX, deltaY)
        applyRenderableDeltaTransform(
            mv = mv,
            entity = canonicalRenderableEntity,
            matrix = facePatchPredictionTransformScratch,
            label = "canonical face patch",
        )
        applyRenderableDeltaTransform(
            mv = mv,
            entity = mouthInteriorRenderableEntity,
            matrix = facePatchPredictionTransformScratch,
            label = "mouth interior",
        )
        maybeLogFacePatchPrediction(nowMs, uploadedPose, ageMs, leadMs, deltaX, deltaY, offReason)
    }

    private fun resetFacePatchPrediction(uploadedPose: FacePatchRenderPose? = null) {
        facePatchPredictionUploadedPose = uploadedPose
        facePatchPredictionVelocityXPerMs = 0f
        facePatchPredictionVelocityYPerMs = 0f
        facePatchPredictionSmoothedDeltaX = 0f
        facePatchPredictionSmoothedDeltaY = 0f
        facePatchPredictionEnabled = false
    }

    private fun fillFacePatchPredictionTranslationMatrix(deltaX: Float, deltaY: Float) {
        val matrix = facePatchPredictionTransformScratch
        for (i in matrix.indices) {
            matrix[i] = 0f
        }
        matrix[0] = 1f
        matrix[5] = 1f
        matrix[10] = 1f
        matrix[12] = deltaX
        matrix[13] = deltaY
        matrix[15] = 1f
    }

    private fun maybeLogFacePatchPrediction(
        nowMs: Long,
        uploadedPose: FacePatchRenderPose?,
        ageMs: Long?,
        leadMs: Float,
        deltaX: Float,
        deltaY: Float,
        offReason: String,
    ) {
        if (nowMs - lastFacePatchPredictionLogUptimeMs < FACE_PATCH_PREDICTION_LOG_INTERVAL_MS) return
        lastFacePatchPredictionLogUptimeMs = nowMs
        val faceWidth = uploadedPose?.faceWidth ?: 0f
        val deltaRatio = if (faceWidth > FACE_PATCH_PREDICTION_MIN_FACE_WIDTH) {
            maxOf(abs(deltaX), abs(deltaY)) / faceWidth
        } else {
            0f
        }
        Log.d(
            TAG,
            "Face patch prediction: state=$offReason " +
                "ageMs=${ageMs ?: -1} leadMs=${String.format("%.1f", leadMs)} " +
                "deltaRatio=${String.format("%.3f", deltaRatio)} " +
                "vx=${String.format("%.5f", facePatchPredictionVelocityXPerMs)} " +
                "vy=${String.format("%.5f", facePatchPredictionVelocityYPerMs)}",
        )
    }

    private fun solveHybridCanonicalFit(
        anchors: HybridCanonicalOuterFitAnchors,
        landmarks: List<NormalizedLandmark>,
        viewportTransform: LandmarkViewportTransform,
        out: HybridCanonicalFitResult,
    ): Boolean {
        var weightSum = 0f
        var sourceCx = 0f
        var sourceCy = 0f
        var targetCx = 0f
        var targetCy = 0f

        for (i in 0 until anchors.count) {
            val landmarkIndex = anchors.landmarkIndices[i]
            if (landmarkIndex !in landmarks.indices) return false
            val weight = anchors.weights[i]
            val landmark = landmarks[landmarkIndex]
            val targetX = canonicalOverlayX(landmark, viewportTransform)
            val targetY = canonicalOverlayY(landmark, viewportTransform)
            if (!targetX.isFinite() || !targetY.isFinite()) return false

            weightSum += weight
            sourceCx += anchors.sourceX[i] * weight
            sourceCy += anchors.sourceY[i] * weight
            targetCx += targetX * weight
            targetCy += targetY * weight
        }
        if (weightSum <= HYBRID_CANONICAL_FIT_EPSILON) return false

        sourceCx /= weightSum
        sourceCy /= weightSum
        targetCx /= weightSum
        targetCy /= weightSum

        var covarianceTrace = 0f
        var covarianceCross = 0f
        var sourceVariance = 0f
        var sourceVarianceX = 0f
        var sourceVarianceY = 0f
        for (i in 0 until anchors.count) {
            val landmark = landmarks[anchors.landmarkIndices[i]]
            val sourceX = anchors.sourceX[i] - sourceCx
            val sourceY = anchors.sourceY[i] - sourceCy
            val targetX = canonicalOverlayX(landmark, viewportTransform) - targetCx
            val targetY = canonicalOverlayY(landmark, viewportTransform) - targetCy
            val weight = anchors.weights[i]
            covarianceTrace += weight * (sourceX * targetX + sourceY * targetY)
            covarianceCross += weight * (sourceX * targetY - sourceY * targetX)
            sourceVariance += weight * (sourceX * sourceX + sourceY * sourceY)
            sourceVarianceX += weight * sourceX * sourceX
            sourceVarianceY += weight * sourceY * sourceY
        }
        if (sourceVariance <= HYBRID_CANONICAL_FIT_EPSILON ||
            sourceVarianceX <= HYBRID_CANONICAL_FIT_EPSILON ||
            sourceVarianceY <= HYBRID_CANONICAL_FIT_EPSILON
        ) return false

        val covarianceNorm = sqrt(
            covarianceTrace * covarianceTrace + covarianceCross * covarianceCross
        )
        if (covarianceNorm <= HYBRID_CANONICAL_FIT_EPSILON) return false

        val cosRoll = covarianceTrace / covarianceNorm
        val sinRoll = covarianceCross / covarianceNorm
        val rollRadians = atan2(covarianceCross, covarianceTrace)

        var scaleXNumerator = 0f
        var scaleYNumerator = 0f
        var targetVarianceX = 0f
        var targetVarianceY = 0f
        for (i in 0 until anchors.count) {
            val landmark = landmarks[anchors.landmarkIndices[i]]
            val sourceX = anchors.sourceX[i] - sourceCx
            val sourceY = anchors.sourceY[i] - sourceCy
            val targetX = canonicalOverlayX(landmark, viewportTransform) - targetCx
            val targetY = canonicalOverlayY(landmark, viewportTransform) - targetCy
            val targetLocalX = cosRoll * targetX + sinRoll * targetY
            val targetLocalY = -sinRoll * targetX + cosRoll * targetY
            val weight = anchors.weights[i]
            scaleXNumerator += weight * sourceX * targetLocalX
            scaleYNumerator += weight * sourceY * targetLocalY
            targetVarianceX += weight * targetLocalX * targetLocalX
            targetVarianceY += weight * targetLocalY * targetLocalY
        }
        if (targetVarianceX <= HYBRID_CANONICAL_FIT_EPSILON ||
            targetVarianceY <= HYBRID_CANONICAL_FIT_EPSILON
        ) return false

        val rawScaleX = scaleXNumerator / sourceVarianceX
        val rawScaleY = scaleYNumerator / sourceVarianceY
        if (!rawScaleX.isFinite() || !rawScaleY.isFinite() || rawScaleX <= 0f || rawScaleY <= 0f) {
            return false
        }

        val scaleX = rawScaleX.coerceIn(
            HYBRID_CANONICAL_FIT_MIN_SCALE,
            HYBRID_CANONICAL_FIT_MAX_SCALE,
        )
        val scaleY = rawScaleY.coerceIn(
            HYBRID_CANONICAL_FIT_MIN_SCALE,
            HYBRID_CANONICAL_FIT_MAX_SCALE,
        )
        val zScale = sqrt(scaleX * scaleY)
        val anisotropy = maxOf(scaleX, scaleY) / minOf(scaleX, scaleY)
        val sourceAspect = sqrt(sourceVarianceX / sourceVarianceY)
        val targetAspect = sqrt(targetVarianceX / targetVarianceY)
        if (!zScale.isFinite() ||
            !anisotropy.isFinite() ||
            !sourceAspect.isFinite() ||
            !targetAspect.isFinite()
        ) return false

        val tx = targetCx - (cosRoll * scaleX * sourceCx - sinRoll * scaleY * sourceCy)
        val ty = targetCy - (sinRoll * scaleX * sourceCx + cosRoll * scaleY * sourceCy)
        if (!tx.isFinite() || !ty.isFinite()) return false

        var residualWeightedSum = 0f
        var residualMax = 0f
        var residualXWeightedSum = 0f
        var residualYWeightedSum = 0f
        var residualXMax = 0f
        var residualYMax = 0f
        for (i in 0 until anchors.count) {
            val landmark = landmarks[anchors.landmarkIndices[i]]
            val mappedX = cosRoll * scaleX * anchors.sourceX[i] -
                sinRoll * scaleY * anchors.sourceY[i] +
                tx
            val mappedY = sinRoll * scaleX * anchors.sourceX[i] +
                cosRoll * scaleY * anchors.sourceY[i] +
                ty
            val targetX = canonicalOverlayX(landmark, viewportTransform)
            val targetY = canonicalOverlayY(landmark, viewportTransform)
            val dx = mappedX - targetX
            val dy = mappedY - targetY
            val residual = sqrt(dx * dx + dy * dy)
            if (!residual.isFinite()) return false
            val residualX = abs(cosRoll * dx + sinRoll * dy)
            val residualY = abs(-sinRoll * dx + cosRoll * dy)
            if (!residualX.isFinite() || !residualY.isFinite()) return false
            residualWeightedSum += residual * anchors.weights[i]
            residualMax = maxOf(residualMax, residual)
            residualXWeightedSum += residualX * anchors.weights[i]
            residualYWeightedSum += residualY * anchors.weights[i]
            residualXMax = maxOf(residualXMax, residualX)
            residualYMax = maxOf(residualYMax, residualY)
        }

        out.scale = zScale
        out.scaleX = scaleX
        out.scaleY = scaleY
        out.zScale = zScale
        out.anisotropy = anisotropy
        out.sourceAspect = sourceAspect
        out.targetAspect = targetAspect
        out.cosRoll = cosRoll
        out.sinRoll = sinRoll
        out.rollRadians = rollRadians
        out.tx = tx
        out.ty = ty
        out.residualMean = residualWeightedSum / weightSum
        out.residualMax = residualMax
        out.residualXMean = residualXWeightedSum / weightSum
        out.residualXMax = residualXMax
        out.residualYMean = residualYWeightedSum / weightSum
        out.residualYMax = residualYMax
        return true
    }

    private fun fillHybridCanonicalFitRootMatrix(
        fit: HybridCanonicalFitResult,
        fallbackZ: Float,
        out: FloatArray,
    ) {
        val cosRoll = fit.cosRoll
        val sinRoll = fit.sinRoll
        val a00 = fit.scaleX * cosRoll
        val a01 = -fit.scaleY * sinRoll
        val a03 = fit.tx
        val a10 = fit.scaleX * sinRoll
        val a11 = fit.scaleY * cosRoll
        val a13 = fit.ty
        val a22 = fit.zScale
        val a23 = fallbackZ

        for (col in 0..3) {
            val b0 = bindCalibrationMatrix[0, col]
            val b1 = bindCalibrationMatrix[1, col]
            val b2 = bindCalibrationMatrix[2, col]
            val b3 = bindCalibrationMatrix[3, col]
            val offset = col * 4
            out[offset] = a00 * b0 + a01 * b1 + a03 * b3
            out[offset + 1] = a10 * b0 + a11 * b1 + a13 * b3
            out[offset + 2] = a22 * b2 + a23 * b3
            out[offset + 3] = b3
        }
    }

    private fun canonicalOverlayX(
        landmark: NormalizedLandmark,
        viewportTransform: LandmarkViewportTransform,
    ): Float =
        (viewportTransform.mapX(landmark.x()) * 2f - 1f) * COORD_SCALE_X

    private fun canonicalOverlayY(
        landmark: NormalizedLandmark,
        viewportTransform: LandmarkViewportTransform,
    ): Float =
        (1f - viewportTransform.mapY(landmark.y()) * 2f) * COORD_SCALE_Y

    private fun maybeLogHybridCanonicalFit(
        fit: HybridCanonicalFitResult,
        anchors: HybridCanonicalOuterFitAnchors,
        nowMs: Long,
    ) {
        if (nowMs - lastHybridCanonicalFitLogUptimeMs < HYBRID_CANONICAL_FIT_LOG_INTERVAL_MS) return
        lastHybridCanonicalFitLogUptimeMs = nowMs
        Log.d(TAG, "Hybrid canonical outer source fit: " +
            "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER anchors=${anchors.count} " +
            "anchorPath=${anchors.sourcePath} " +
            "fitMode=axis_scaled_similarity " +
            "roll=${String.format("%.2f", Math.toDegrees(fit.rollRadians.toDouble()))} " +
            "tx=${String.format("%.4f", fit.tx)} ty=${String.format("%.4f", fit.ty)} " +
            hybridCanonicalFitMetricsText(fit))
    }

    private fun maybeLogHybridCanonicalFitFallback(
        fit: HybridCanonicalFitResult?,
        anchors: HybridCanonicalOuterFitAnchors,
        reason: String,
        nowMs: Long,
    ) {
        if (nowMs - lastHybridCanonicalFitLogUptimeMs < HYBRID_CANONICAL_FIT_LOG_INTERVAL_MS) return
        lastHybridCanonicalFitLogUptimeMs = nowMs
        val residualText = if (fit != null) {
            hybridCanonicalFitMetricsText(fit) + " "
        } else {
            ""
        }
        Log.w(TAG, "Hybrid canonical outer fit fallback: " +
            "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER anchors=${anchors.count} " +
            "anchorPath=${anchors.sourcePath} " +
            "fitMode=axis_scaled_similarity " +
            "fallbackReason=$reason " +
            residualText +
            "anisotropyLimit=${String.format("%.4f", HYBRID_CANONICAL_FIT_MAX_ANISOTROPY)} " +
            "limits=${String.format("%.4f", HYBRID_CANONICAL_FIT_MAX_RESIDUAL_MEAN)}/" +
            String.format("%.4f", HYBRID_CANONICAL_FIT_MAX_RESIDUAL_MAX))
    }

    private fun maybeLogHybridCanonicalFitHold(
        fit: HybridCanonicalFitResult?,
        anchors: HybridCanonicalOuterFitAnchors,
        reason: String,
        holdAgeMs: Long,
        nowMs: Long,
    ) {
        if (nowMs - lastHybridCanonicalFitLogUptimeMs < HYBRID_CANONICAL_FIT_LOG_INTERVAL_MS) return
        lastHybridCanonicalFitLogUptimeMs = nowMs
        val residualText = if (fit != null) {
            hybridCanonicalFitMetricsText(fit) + " "
        } else {
            ""
        }
        Log.w(TAG, "Hybrid canonical outer fit hold: " +
            "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER anchors=${anchors.count} " +
            "anchorPath=${anchors.sourcePath} " +
            "fitMode=axis_scaled_similarity " +
            "holdReason=$reason holdAgeMs=$holdAgeMs " +
            residualText +
            "holdLimitMs=$HYBRID_CANONICAL_FIT_HOLD_MS")
    }

    private fun hybridCanonicalFitMetricsText(fit: HybridCanonicalFitResult): String =
        "scaleX=${String.format("%.4f", fit.scaleX)} " +
            "scaleY=${String.format("%.4f", fit.scaleY)} " +
            "zScale=${String.format("%.4f", fit.zScale)} " +
            "anisotropy=${String.format("%.4f", fit.anisotropy)} " +
            "sourceAspect=${String.format("%.4f", fit.sourceAspect)} " +
            "targetAspect=${String.format("%.4f", fit.targetAspect)} " +
            "residualMean=${String.format("%.4f", fit.residualMean)} " +
            "residualMax=${String.format("%.4f", fit.residualMax)} " +
            "residualXMean=${String.format("%.4f", fit.residualXMean)} " +
            "residualXMax=${String.format("%.4f", fit.residualXMax)} " +
            "residualYMean=${String.format("%.4f", fit.residualYMean)} " +
            "residualYMax=${String.format("%.4f", fit.residualYMax)}"

    private fun renderCanonicalWithAttachedExtrasFrame(faceResult: FaceLandmarkerResult?) {
        if (faceResult != null && shouldUploadCanonicalFor(faceResult)) {
            updateCanonicalWithAttachedExtras(faceResult.faceLandmarks()[0])
        }
        setLegacyCanonicalVisible(faceResult != null)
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
            applyModelRootTransform(mv, buildFinalRootMatrix(poseToRender, detectedPose != null))
            setModelVisible(true)

            if (faceResult != null && detectedPose != null) {
                applyRenderableMorphWeights(faceResult)
            }
        } else {
            setModelVisible(false)
        }
    }

    private fun handleFaceTrackingDecision(decision: FaceTrackingDecision<*>) {
        val previousVisibility = faceVisibility
        val suppressLocalHoldRecalibration = localLandmarkDeltaMode &&
            previousVisibility == FaceTrackingVisibility.HOLDING_LAST_STABLE &&
            decision.visibility == FaceTrackingVisibility.VISIBLE
        if (decision.requestSoftRecalibration && !suppressLocalHoldRecalibration) {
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

    private data class SourceIndexBufferData(
        val buffer: ByteBuffer,
        val indexCount: Int,
        val indexType: IndexBuffer.Builder.IndexType,
    )

    private data class SparseLandmarkMap(
        val vertexOffsets: IntArray,
        val landmarkIndices: IntArray,
        val landmarkWeights: FloatArray,
    )

    private data class HybridCanonicalOuterFitAnchors(
        val landmarkIndices: IntArray,
        val sourceX: FloatArray,
        val sourceY: FloatArray,
        val weights: FloatArray,
        val sourcePath: String,
    ) {
        val count: Int get() = landmarkIndices.size
    }

    private class HybridCanonicalFitResult {
        var scale: Float = 1f
        var scaleX: Float = 1f
        var scaleY: Float = 1f
        var zScale: Float = 1f
        var anisotropy: Float = 1f
        var sourceAspect: Float = 1f
        var targetAspect: Float = 1f
        var cosRoll: Float = 1f
        var sinRoll: Float = 0f
        var rollRadians: Float = 0f
        var tx: Float = 0f
        var ty: Float = 0f
        var residualMean: Float = 0f
        var residualMax: Float = 0f
        var residualXMean: Float = 0f
        var residualXMax: Float = 0f
        var residualYMean: Float = 0f
        var residualYMax: Float = 0f
    }

    private data class LandmarkViewportTransform(
        val xScale: Float,
        val xOffset: Float,
        val yScale: Float,
        val yOffset: Float,
        val zScale: Float,
    ) {
        fun mapX(x: Float): Float = x * xScale + xOffset
        fun mapY(y: Float): Float = y * yScale + yOffset
        fun mapZ(z: Float): Float = z * zScale

        companion object {
            val IDENTITY = LandmarkViewportTransform(
                xScale = 1f,
                xOffset = 0f,
                yScale = 1f,
                yOffset = 0f,
                zScale = 1f,
            )
        }
    }

    private data class CanonicalExtraAttachment(
        val canonicalVertexCount: Int,
        val extraStart: Int,
        val extraCount: Int,
        val modes: ByteArray,
        val faceTriangles: IntArray,
        val barycentric: FloatArray,
        val restOffsets: FloatArray,
        val restPositions: FloatArray,
        val followWeights: FloatArray,
        val groupIds: IntArray,
        val groupCount: Int,
        val groupScale: FloatArray,
        val groupCos: FloatArray,
        val groupSin: FloatArray,
        val groupRestCenter: FloatArray,
        val groupCurrentCenter: FloatArray,
        val faceScratch: FloatArray = FloatArray(3),
        val rigidScratch: FloatArray = FloatArray(3),
    )

    /**
     * Renderable layer mask 토글로 mesh 표시 on/off.
     *
     * Filament 의 default visible layer 는 0x01. `setLayerMask(select=0xFF, values=0x01)` 이면
     * 정상 렌더, `values=0x00` 이면 어떤 layer 도 안 매칭되어 culled. 매 프레임 중복
     * set 회피를 위해 `canonicalVisible` 캐시.
     */
    private fun setLegacyCanonicalVisible(visible: Boolean) {
        if (visible == canonicalVisible) return
        if (!canTouchFilamentNative()) return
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

    private fun setMouthInteriorVisible(visible: Boolean) {
        if (visible == mouthInteriorVisible) return
        if (!canTouchFilamentNative()) {
            mouthInteriorVisible = false
            return
        }
        val mv = modelViewer ?: return
        if (mouthInteriorRenderableEntity == 0) {
            mouthInteriorVisible = false
            return
        }
        try {
            val rm = mv.engine.renderableManager
            val instance = rm.getInstance(mouthInteriorRenderableEntity)
            if (instance == 0) return
            rm.setLayerMask(instance, 0xFF, if (visible) 0x01 else 0x00)
            mouthInteriorVisible = visible
        } catch (t: Throwable) {
            Log.w(TAG, "setMouthInteriorVisible($visible) failed", t)
        }
    }

    private fun setModelVisible(visible: Boolean) {
        if (visible == modelVisible) return
        if (!canTouchFilamentNative()) return
        val mv = modelViewer ?: return
        val entities = modelRenderableEntities
        if (entities.isEmpty()) return
        try {
            val rm = mv.engine.renderableManager
            for (entity in entities) {
                val instance = rm.getInstance(entity)
                if (instance != 0) {
                    rm.setLayerMask(instance, 0xFF, if (visible) 0x01 else 0x00)
                }
            }
            modelVisible = visible
        } catch (t: Throwable) {
            Log.w(TAG, "setModelVisible($visible) failed", t)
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

                installArOverlayKeyLight(mv)
                configureUnlitOverlayRendering(mv)
            }

            choreographer = Choreographer.getInstance()
            surfaceView.addOnAttachStateChangeListener(surfaceAttachListener)
            postFrameCallbackIfNeeded()
            Log.i(TAG, "MaskFilamentRenderer initialized successfully")
        } catch (e: Exception) {
            Log.e(TAG, "Failed to initialize MaskFilamentRenderer", e)
        }
    }

    private fun installArOverlayKeyLight(mv: ModelViewer) {
        if (overlayLightEntity != 0) return
        val entity = EntityManager.get().create()
        LightManager.Builder(LightManager.Type.DIRECTIONAL)
            .color(1f, 1f, 1f)
            .intensity(OVERLAY_KEY_LIGHT_INTENSITY_LUX)
            .direction(0f, -0.25f, -1f)
            .castShadows(false)
            .build(mv.engine, entity)
        mv.scene.addEntity(entity)
        overlayLightEntity = entity
        val indirect = IndirectLight.Builder()
            .irradiance(1, floatArrayOf(1f, 1f, 1f))
            .intensity(OVERLAY_AMBIENT_LIGHT_INTENSITY)
            .build(mv.engine)
        mv.scene.indirectLight = indirect
        overlayIndirectLight = indirect
        Log.i(TAG, "AR overlay key light installed: type=directional " +
            "intensityLux=$OVERLAY_KEY_LIGHT_INTENSITY_LUX " +
            "ambientIntensity=$OVERLAY_AMBIENT_LIGHT_INTENSITY")
    }

    private fun configureUnlitOverlayRendering(mv: ModelViewer) {
        pbrOverlayRenderingConfigured = false
        // Filament default 의 ACES tone mapping 이 midtones 를 살짝 lift 시켜
        // unlit 텍스처가 원본보다 밝게 보임. AR overlay 는 raw 색감이 정확하니
        // legacy/canonical unlit 경로에서는 post-processing 을 끈다.
        mv.view.isPostProcessingEnabled = false
    }

    private fun configurePbrOverlayRendering(mv: ModelViewer) {
        mv.view.isPostProcessingEnabled = true
        mv.camera.setExposure(
            PBR_CAMERA_APERTURE,
            PBR_CAMERA_SHUTTER_SPEED_SECONDS,
            PBR_CAMERA_SENSITIVITY,
        )
        if (!pbrOverlayRenderingConfigured) {
            Log.i(TAG, "AR overlay PBR rendering configured: postProcessing=true " +
                "aperture=$PBR_CAMERA_APERTURE " +
                "shutter=$PBR_CAMERA_SHUTTER_SPEED_SECONDS " +
                "sensitivity=$PBR_CAMERA_SENSITIVITY")
        }
        pbrOverlayRenderingConfigured = true
    }

    private fun configureFrameCamera(mv: ModelViewer) {
        if (legacyCanonicalMode || hybridCanonicalOuterMode) {
            mv.camera.setProjection(
                Camera.Projection.ORTHO,
                -COORD_SCALE_X.toDouble(),
                COORD_SCALE_X.toDouble(),
                -COORD_SCALE_Y.toDouble(),
                COORD_SCALE_Y.toDouble(),
                CANONICAL_ORTHO_NEAR.toDouble(),
                CANONICAL_ORTHO_FAR.toDouble(),
            )
        }
    }

    private fun isFacePatchOnlyBundle(
        profile: String,
        rigCalibration: BindCalibrationLoad,
    ): Boolean =
        profile == HYBRID_CANONICAL_OVERLAY_PROFILE &&
            rigCalibration.facePatchRenderPolicy == FACE_PATCH_ONLY_POLICY

    private fun loadFacePatchOnlyBundle(maskId: String, rigPath: String): LoadMaskResult {
        clearModelRuntimeStateForFacePatchOnly()
        currentLoadState = LoadState.LOADED
        val message = "state=Loaded maskId=$maskId path=$rigPath size=0 " +
            "profile=$currentMaskProfile morphQuality=$currentMorphQuality " +
            "shapePreserving=$currentShapePreserving fallbackReason=facePatchOnly"
        Log.i(TAG, message)
        return LoadMaskResult(
            state = LoadState.LOADED,
            maskId = maskId,
            path = rigPath,
            sizeBytes = 0L,
            limitBytes = 0L,
            message = message,
        )
    }

    private fun clearModelRuntimeStateForFacePatchOnly() {
        modelRootEntity = 0
        modelRenderableEntities = intArrayOf()
        modelRenderableBindings = emptyList()
        hybridCanonicalOuterFitAnchors = null
        modelVisible = false
    }

    fun loadMaskBundle(
        maskId: String,
        profile: String,
        morphQuality: String,
        indicesPath: String,
        uvsPath: String,
        parentMapPath: String,
        rigPath: String,
    ): LoadMaskResult {
        clearLandmarks()
        releaseCurrentMask()
        currentMaskId = maskId
        val runtimeProfile = profile
        currentMaskProfile = runtimeProfile
        currentMorphQuality = morphQuality
        val rigCalibration = loadBindCalibration(maskId, runtimeProfile, morphQuality, rigPath)
        currentShapePreserving = rigCalibration.shapePreserving
        bindCalibrationMatrix = rigCalibration.matrix

        val useFacePatchOnlyBundle = isFacePatchOnlyBundle(
            profile = runtimeProfile,
            rigCalibration = rigCalibration,
        )
        if (!useFacePatchOnlyBundle) {
            val message = "Unsupported non-face-patch mask profile maskId=$maskId profile=$profile"
            currentLoadState = LoadState.LOAD_FAILED
            Log.e(TAG, message)
            return LoadMaskResult(
                state = LoadState.LOAD_FAILED,
                maskId = maskId,
                path = rigPath,
                sizeBytes = 0L,
                limitBytes = 0L,
                message = message,
            )
        }
        val result = loadFacePatchOnlyBundle(maskId, rigPath)
        if (
            result.isSuccess &&
            runtimeProfile in HYBRID_CANONICAL_OVERLAY_PROFILES
        ) {
            modelViewer?.let(::configureUnlitOverlayRendering)
            Log.i(TAG, "Installing hybrid canonical overlay geometry maskId=$maskId profile=$runtimeProfile " +
                "morphQuality=$morphQuality shapePreserving=$currentShapePreserving")
            hybridCanonicalOuterFitAnchors =
                if (
                    maskId == RED_HAIR_MASK_ID &&
                    morphQuality == RED_HAIR_HYBRID_MORPH_QUALITY
                ) {
                    loadHybridCanonicalOuterFitAnchors(
                        maskId = maskId,
                        profile = runtimeProfile,
                        morphQuality = morphQuality,
                        rigPath = rigPath,
                    )
                } else {
                    null
                }
            val facePatchViews = loadFacePatchViews(rigPath, uvsPath)
            setupCanonicalFacePatchGeometry(indicesPath, uvsPath, parentMapPath, facePatchViews)
            if (!canonicalReady) {
                val message = "Canonical face patch unavailable for overlay maskId=$maskId"
                Log.e(TAG, message)
                setModelVisible(false)
                releaseCurrentMask()
                return result.copy(state = LoadState.LOAD_FAILED, message = message)
            }
            hybridCanonicalOuterMode = canonicalReady
            canonicalWithAttachedExtrasMode = false
            legacyCanonicalMode = false
            localLandmarkDeltaMode = false
            sourceLandmarkSparseMode = false
            setModelVisible(false)
        }
        return result
    }

    /**
     * Installs package-owned face patch geometry into a Filament renderable.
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
    @Deprecated("Use only for the legacy 468-vertex canonical path.")
    fun setupCanonicalGeometry(indicesPath: String, uvsPath: String, parentMapPath: String) {
        setupLegacyCanonicalGeometry(indicesPath, uvsPath, parentMapPath)
    }

    private fun setupCanonicalFacePatchGeometry(
        indicesPath: String,
        uvsPath: String,
        parentMapPath: String,
        facePatchViews: Map<String, FacePatchViewSpec>,
    ) {
        val initialView = facePatchViews[FACE_PATCH_VIEW_FRONT]
        canonicalFacePatchViews = facePatchViews
        activeCanonicalFacePatchViewId = null
        setupLegacyCanonicalGeometry(
            indicesPath = indicesPath,
            uvsPath = initialView?.uvsPath ?: uvsPath,
            parentMapPath = parentMapPath,
            replaceLoadedRenderable = false,
            faceTexturePath = initialView?.texturePath,
        )
        if (canonicalReady) {
            activeCanonicalFacePatchViewId = initialView?.id ?: FACE_PATCH_VIEW_FRONT
            if (shouldUseMouthInteriorOverlay()) {
                val activeUvsPath = initialView?.uvsPath ?: uvsPath
                val bundleDir = File(activeUvsPath).parentFile ?: File(uvsPath).parentFile
                if (bundleDir != null) {
                    setupMouthInteriorOverlay(bundleDir)
                }
            }
        }
    }

    private fun loadFacePatchViews(
        rigPath: String,
        defaultUvsPath: String,
    ): Map<String, FacePatchViewSpec> {
        val bundleDir = File(rigPath).parentFile ?: File(defaultUvsPath).parentFile ?: return emptyMap()
        val defaultFront = FacePatchViewSpec(
            id = FACE_PATCH_VIEW_FRONT,
            texturePath = File(bundleDir, "mask.face.jpg").absolutePath,
            uvsPath = defaultUvsPath,
            yawCenterDegrees = 0f,
        )
        val rigFile = File(rigPath)
        if (!rigFile.isFile) return mapOf(FACE_PATCH_VIEW_FRONT to defaultFront)

        return try {
            val root = JSONObject(rigFile.readText(Charsets.UTF_8))
            val views = LinkedHashMap<String, FacePatchViewSpec>()
            when (val container = readFacePatchViewsContainer(root)) {
                is JSONArray -> {
                    for (i in 0 until container.length()) {
                        val view = container.optJSONObject(i) ?: continue
                        parseFacePatchView(view, idFromKey = null, bundleDir = bundleDir)?.let {
                            views[it.id] = it
                        }
                    }
                }
                is JSONObject -> {
                    val keys = container.keys()
                    while (keys.hasNext()) {
                        val id = keys.next()
                        val view = container.optJSONObject(id) ?: continue
                        parseFacePatchView(view, idFromKey = id, bundleDir = bundleDir)?.let {
                            views[it.id] = it
                        }
                    }
                }
            }
            views.putIfAbsent(FACE_PATCH_VIEW_FRONT, defaultFront)
            if (views.size > 1) {
                Log.i(TAG, "Face patch views loaded: " +
                    views.values.joinToString { view ->
                        "${view.id}(yawCenter=${String.format("%.1f", view.yawCenterDegrees)})"
                    })
            }
            views
        } catch (e: Exception) {
            Log.w(TAG, "Face patch views fallback to front path=$rigPath error=${e.message}", e)
            mapOf(FACE_PATCH_VIEW_FRONT to defaultFront)
        }
    }

    private fun readFacePatchViewsContainer(root: JSONObject): Any? {
        root.optJSONArray("facePatchViews")?.let { return it }
        root.optJSONObject("facePatchViews")?.let { return it }
        val outerRig = root.optJSONObject("hybridCanonicalOuterRig")
        outerRig?.optJSONArray("facePatchViews")?.let { return it }
        outerRig?.optJSONObject("facePatchViews")?.let { return it }
        return null
    }

    private fun parseFacePatchView(
        view: JSONObject,
        idFromKey: String?,
        bundleDir: File,
    ): FacePatchViewSpec? {
        val id = firstNonBlank(
            view.optString("id", ""),
            view.optString("name", ""),
            idFromKey.orEmpty(),
        ) ?: return null
        val texture = firstNonBlank(
            view.optString("texture", ""),
            view.optString("faceTexture", ""),
            view.optString("texturePath", ""),
        ) ?: if (id == FACE_PATCH_VIEW_FRONT) "mask.face.jpg" else return null
        val uvs = firstNonBlank(
            view.optString("uvPath", ""),
            view.optString("uvsPath", ""),
            view.optString("uvs", ""),
        ) ?: if (id == FACE_PATCH_VIEW_FRONT) "mask.uvs.bin" else return null
        val defaultYaw = defaultFacePatchYawCenter(id)
        val yawCenter = view.optDouble("yawCenter", defaultYaw.toDouble()).toFloat()
        if (!yawCenter.isFinite()) return null
        return FacePatchViewSpec(
            id = id,
            texturePath = resolveBundlePath(bundleDir, texture),
            uvsPath = resolveBundlePath(bundleDir, uvs),
            yawCenterDegrees = yawCenter,
        )
    }

    private fun updateCanonicalFacePatchViewForYaw(yawDegrees: Float) {
        if (canonicalFacePatchViews.size <= 1 || !canonicalReady) return
        val targetId = when {
            yawDegrees <= -FACE_PATCH_VIEW_YAW_THRESHOLD_DEGREES -> FACE_PATCH_VIEW_LEFT30
            yawDegrees >= FACE_PATCH_VIEW_YAW_THRESHOLD_DEGREES -> FACE_PATCH_VIEW_RIGHT30
            else -> FACE_PATCH_VIEW_FRONT
        }
        val view = canonicalFacePatchViews[targetId]
            ?: canonicalFacePatchViews[FACE_PATCH_VIEW_FRONT]
            ?: return
        if (view.id == activeCanonicalFacePatchViewId) return
        applyCanonicalFacePatchView(view)
    }

    private fun applyCanonicalFacePatchView(view: FacePatchViewSpec): Boolean {
        val mv = modelViewer ?: return false
        val vb = canonicalVB ?: return false
        val mi = canonicalMaterialInstance ?: return false
        val engine = mv.engine
        var replacementTexture: Texture? = null
        return try {
            val uvsBuf = loadUvsBin(view.uvsPath)
            val viewVertexCount = uvsBuf.remaining() / (2 * 4)
            require(viewVertexCount == canonicalTotalVertCount) {
                "facePatchViews.${view.id} uv verts $viewVertexCount != canonical $canonicalTotalVertCount"
            }
            val newTexture = loadJpgAsTexture(engine, view.texturePath)
                ?: throw IllegalStateException("JPG texture load failed: ${view.texturePath}")
            replacementTexture = newTexture
            val oldTexture = canonicalFaceTexture
            vb.setBufferAt(engine, 1, uvsBuf)
            mi.setParameter("baseColorMap", newTexture, buildCanonicalTextureSampler())
            canonicalFaceTexture = newTexture
            replacementTexture = null
            activeCanonicalFacePatchViewId = view.id
            oldTexture?.let { texture ->
                try { engine.destroyTexture(texture) } catch (t: Throwable) {
                    Log.w(TAG, "destroy previous face patch texture failed", t)
                }
            }
            Log.i(TAG, "Face patch view switched id=${view.id} " +
                "yawCenter=${String.format("%.1f", view.yawCenterDegrees)} " +
                "texture=${File(view.texturePath).name} uv=${File(view.uvsPath).name}")
            true
        } catch (e: Exception) {
            replacementTexture?.let { texture ->
                try { engine.destroyTexture(texture) } catch (_: Throwable) { }
            }
            Log.e(TAG, "Face patch view switch failed id=${view.id}", e)
            false
        }
    }

    private fun shouldUseMouthInteriorOverlay(): Boolean =
        currentMaskProfile == HYBRID_CANONICAL_OVERLAY_PROFILE &&
            currentMorphQuality == FACE_PATCH_ONLY_POLICY

    private fun setupMouthInteriorOverlay(bundleDir: File) {
        if (mouthInteriorRenderableEntity != 0) return
        val mv = modelViewer ?: return
        val engine = mv.engine
        var builtVB: VertexBuffer? = null
        var builtIB: IndexBuffer? = null
        var builtResource: TextureMaterialResource? = null
        var builtEntity = 0
        try {
            val vertexCount = MOUTH_INTERIOR_VERTEX_COUNT
            val positions = ByteBuffer.allocateDirect(vertexCount * 3 * 4)
                .order(ByteOrder.LITTLE_ENDIAN)
            val positionsFloat = positions.asFloatBuffer()
            val positionsArray = FloatArray(vertexCount * 3)
            positionsFloat.put(positionsArray)
            positions.rewind()

            val uvs = ByteBuffer.allocateDirect(vertexCount * 2 * 4)
                .order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until vertexCount) {
                uvs.putFloat(0.5f)
                uvs.putFloat(0.5f)
            }
            uvs.rewind()

            val tangents = ByteBuffer.allocateDirect(vertexCount * 4 * 2)
                .order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until vertexCount) {
                tangents.putShort(0)
                tangents.putShort(0)
                tangents.putShort(0)
                tangents.putShort(32767)
            }
            tangents.rewind()

            val vb = VertexBuffer.Builder()
                .vertexCount(vertexCount)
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
            vb.setBufferAt(engine, 1, uvs)
            vb.setBufferAt(engine, 2, tangents)
            builtVB = vb

            val indices = ByteBuffer.allocateDirect(MOUTH_INTERIOR_INDEX_COUNT * 4)
                .order(ByteOrder.LITTLE_ENDIAN)
            for (i in MOUTH_INTERIOR_RING_INDICES.indices) {
                val next = (i + 1) % MOUTH_INTERIOR_RING_INDICES.size
                indices.putInt(0)
                indices.putInt(i + 1)
                indices.putInt(next + 1)
            }
            indices.rewind()
            val ib = IndexBuffer.Builder()
                .indexCount(MOUTH_INTERIOR_INDEX_COUNT)
                .bufferType(IndexBuffer.Builder.IndexType.UINT)
                .build(engine)
            ib.setBuffer(engine, indices)
            builtIB = ib

            val matFilePath = File(bundleDir, "canonical_unlit.filamat").absolutePath
            val resource = buildUnlitSolidColorMaterialInstance(
                engine,
                matFilePath,
                MOUTH_INTERIOR_COLOR_R,
                MOUTH_INTERIOR_COLOR_G,
                MOUTH_INTERIOR_COLOR_B,
            )
            resource.instance.setDepthWrite(false)
            resource.instance.setDepthCulling(false)
            builtResource = resource

            val entity = EntityManager.get().create()
            RenderableManager.Builder(1)
                .boundingBox(Box(0f, 0f, 0f, COORD_SCALE_X, COORD_SCALE_Y, 0.08f))
                .geometry(
                    0,
                    RenderableManager.PrimitiveType.TRIANGLES,
                    vb, ib,
                    0, MOUTH_INTERIOR_INDEX_COUNT,
                )
                .material(0, resource.instance)
                .culling(false)
                .castShadows(false)
                .receiveShadows(false)
                .build(engine, entity)
            builtEntity = entity
            engine.transformManager.create(entity)
            mv.scene.addEntity(entity)

            val rm = engine.renderableManager
            val instance = rm.getInstance(entity)
            rm.setPriority(instance, MOUTH_INTERIOR_PRIORITY)
            rm.setLayerMask(instance, 0xFF, 0x00)

            mouthInteriorVB = vb
            mouthInteriorIB = ib
            mouthInteriorPositions = positions
            mouthInteriorPositionsFloat = positionsFloat
            mouthInteriorPositionsArray = positionsArray
            mouthInteriorRenderableEntity = entity
            mouthInteriorTexture = resource.texture
            mouthInteriorMaterial = resource.material
            mouthInteriorMaterialInstance = resource.instance
            mouthInteriorVisible = false
            builtVB = null
            builtIB = null
            builtResource = null
            builtEntity = 0
            Log.i(TAG, "Mouth interior overlay installed maskId=$currentMaskId")
        } catch (e: Exception) {
            Log.e(TAG, "setupMouthInteriorOverlay failed", e)
        } finally {
            if (builtEntity != 0) {
                try { mv.scene.removeEntity(builtEntity) } catch (_: Throwable) { }
                try { engine.destroyEntity(builtEntity) } catch (_: Throwable) { }
            }
            builtVB?.let { try { engine.destroyVertexBuffer(it) } catch (_: Throwable) { } }
            builtIB?.let { try { engine.destroyIndexBuffer(it) } catch (_: Throwable) { } }
            builtResource?.let { resource ->
                try { engine.destroyMaterialInstance(resource.instance) } catch (_: Throwable) { }
                try { engine.destroyTexture(resource.texture) } catch (_: Throwable) { }
                try { engine.destroyMaterial(resource.material) } catch (_: Throwable) { }
            }
        }
    }

    private fun updateMouthInteriorOverlay(landmarks: List<NormalizedLandmark>) {
        if (!shouldUseMouthInteriorOverlay() || mouthInteriorRenderableEntity == 0) {
            setMouthInteriorVisible(false)
            return
        }
        if (landmarks.size < BASE_VERT_COUNT) {
            setMouthInteriorVisible(false)
            return
        }
        val openRatio = mouthInteriorOpenRatio(landmarks)
        val minOpenRatio = if (mouthInteriorVisible) {
            MOUTH_INTERIOR_HIDE_OPEN_RATIO
        } else {
            MOUTH_INTERIOR_SHOW_OPEN_RATIO
        }
        if (!openRatio.isFinite() || openRatio < minOpenRatio) {
            setMouthInteriorVisible(false)
            return
        }

        val mv = modelViewer ?: return
        val vb = mouthInteriorVB ?: return
        val positions = mouthInteriorPositions ?: return
        val positionsFloat = mouthInteriorPositionsFloat ?: return
        val arr = mouthInteriorPositionsArray ?: return
        val viewportTransform = latestLandmarkViewportTransform.get()
        var centerX = 0f
        var centerY = 0f
        var centerZ = 0f
        for (landmarkIndex in MOUTH_INTERIOR_RING_INDICES) {
            val landmark = landmarks[landmarkIndex]
            val x = viewportTransform.mapX(landmark.x())
            val y = viewportTransform.mapY(landmark.y())
            val z = viewportTransform.mapZ(landmark.z())
            centerX += (x * 2f - 1f) * COORD_SCALE_X
            centerY += (1f - y * 2f) * COORD_SCALE_Y
            centerZ += -z * COORD_SCALE_X
        }
        val invCount = 1f / MOUTH_INTERIOR_RING_INDICES.size.toFloat()
        centerX *= invCount
        centerY *= invCount
        centerZ = centerZ * invCount + MOUTH_INTERIOR_Z_BIAS
        arr[0] = centerX
        arr[1] = centerY
        arr[2] = centerZ

        var dst = 3
        for (landmarkIndex in MOUTH_INTERIOR_RING_INDICES) {
            val landmark = landmarks[landmarkIndex]
            val mappedX = viewportTransform.mapX(landmark.x())
            val mappedY = viewportTransform.mapY(landmark.y())
            val mappedZ = viewportTransform.mapZ(landmark.z())
            val x = (mappedX * 2f - 1f) * COORD_SCALE_X
            val y = (1f - mappedY * 2f) * COORD_SCALE_Y
            val z = -mappedZ * COORD_SCALE_X + MOUTH_INTERIOR_Z_BIAS
            arr[dst] = centerX + (x - centerX) * MOUTH_INTERIOR_RING_EXPAND
            arr[dst + 1] = centerY + (y - centerY) * MOUTH_INTERIOR_RING_EXPAND
            arr[dst + 2] = z
            dst += 3
        }

        positionsFloat.position(0)
        positionsFloat.put(arr, 0, MOUTH_INTERIOR_VERTEX_COUNT * 3)
        positions.rewind()
        vb.setBufferAt(mv.engine, 0, positions)
        setMouthInteriorVisible(true)
    }

    private fun mouthInteriorOpenRatio(landmarks: List<NormalizedLandmark>): Float {
        val upper = landmarks[MOUTH_INTERIOR_UPPER_LIP_INDEX]
        val lower = landmarks[MOUTH_INTERIOR_LOWER_LIP_INDEX]
        val left = landmarks[MOUTH_INTERIOR_LEFT_INDEX]
        val right = landmarks[MOUTH_INTERIOR_RIGHT_INDEX]
        val viewportTransform = latestLandmarkViewportTransform.get()
        val height = abs(viewportTransform.mapY(lower.y()) - viewportTransform.mapY(upper.y()))
        val width = abs(viewportTransform.mapX(right.x()) - viewportTransform.mapX(left.x()))
            .coerceAtLeast(MOUTH_INTERIOR_MIN_WIDTH)
        return height / width
    }

    private fun firstNonBlank(vararg values: String): String? =
        values.firstOrNull { it.isNotBlank() }

    private fun resolveBundlePath(bundleDir: File, path: String): String {
        val file = File(path)
        return if (file.isAbsolute) file.absolutePath else File(bundleDir, path).absolutePath
    }

    private fun defaultFacePatchYawCenter(id: String): Float =
        when (id) {
            FACE_PATCH_VIEW_LEFT30 -> -30f
            FACE_PATCH_VIEW_RIGHT30 -> 30f
            else -> 0f
        }

    private fun loadCanonicalWithExtraAttachment(
        indicesPath: String,
        uvsPath: String,
        parentMapPath: String,
        bundleDir: File?,
    ): Boolean {
        val mv = modelViewer ?: run {
            Log.e(TAG, "loadCanonicalWithExtraAttachment: modelViewer null")
            return false
        }
        if (bundleDir == null || !bundleDir.isDirectory) {
            Log.e(TAG, "loadCanonicalWithExtraAttachment: invalid bundleDir=$bundleDir")
            return false
        }

        return try {
            val engine = mv.engine
            val meta = loadCanonicalExtraMeta(bundleDir)

            val canonicalUvs = loadUvsBin(uvsPath)
            val canonicalVertexCount = canonicalUvs.remaining() / (2 * 4)
            val subdivisionCount = canonicalVertexCount - BASE_VERT_COUNT
            require(subdivisionCount >= 0) {
                "attached_extras canonical verts $canonicalVertexCount < $BASE_VERT_COUNT"
            }
            validateMetaCount(meta, "canonicalTotalVertexCount", canonicalVertexCount)
            loadParentMap(parentMapPath, subdivisionCount)

            val extraRestPositions = loadFloatArrayBin(
                File(bundleDir, "mask.extra_rest_positions.bin").absolutePath,
                expectedFloats = -1,
                label = "mask.extra_rest_positions.bin",
            )
            require(extraRestPositions.isNotEmpty() && extraRestPositions.size % 3 == 0) {
                "mask.extra_rest_positions.bin must contain float3 records"
            }
            val extraCount = extraRestPositions.size / 3
            val combinedVertexCount = canonicalVertexCount + extraCount
            validateMetaCount(meta, "extraVertexCount", extraCount)
            validateMetaCount(meta, "combinedVertexCount", combinedVertexCount)

            val extraUvs = loadFloat2BufferBin(
                File(bundleDir, "mask.extra_uvs.bin").absolutePath,
                expectedVertexCount = extraCount,
                label = "mask.extra_uvs.bin",
            )
            val modes = loadExtraModesBin(
                File(bundleDir, "mask.extra_modes.bin").absolutePath,
                expectedVertexCount = extraCount,
            )
            val faceTriangles = loadUIntArrayBin(
                File(bundleDir, "mask.extra_face_triangles.bin").absolutePath,
                expectedCount = extraCount * 3,
                maxExclusive = canonicalVertexCount,
                label = "mask.extra_face_triangles.bin",
                requireUnique = false,
            )
            val barycentric = loadFloatArrayBin(
                File(bundleDir, "mask.extra_barycentric.bin").absolutePath,
                expectedFloats = extraCount * 3,
                label = "mask.extra_barycentric.bin",
            )
            val restOffsets = loadFloatArrayBin(
                File(bundleDir, "mask.extra_rest_offsets.bin").absolutePath,
                expectedFloats = extraCount * 3,
                label = "mask.extra_rest_offsets.bin",
            )
            val followWeights = loadFloatArrayBin(
                File(bundleDir, "mask.extra_follow_weights.bin").absolutePath,
                expectedFloats = extraCount,
                label = "mask.extra_follow_weights.bin",
            )
            val groupIds = loadUIntArrayBinUnbounded(
                File(bundleDir, "mask.extra_group_ids.bin").absolutePath,
                expectedCount = extraCount,
                label = "mask.extra_group_ids.bin",
            )
            val groupCount = (groupIds.maxOrNull() ?: 0) + 1
            require(groupCount in 1..MAX_CANONICAL_EXTRA_GROUPS) {
                "mask.extra_group_ids.bin group count $groupCount exceeds $MAX_CANONICAL_EXTRA_GROUPS"
            }

            val canonicalIndices = loadUIntArrayBinUnbounded(
                indicesPath,
                expectedCount = -1,
                label = "mask.indices.bin",
            )
            require(canonicalIndices.isNotEmpty() && canonicalIndices.size % 3 == 0) {
                "mask.indices.bin must contain uint32 triangles"
            }
            for (index in canonicalIndices.indices) {
                require(canonicalIndices[index] in 0 until canonicalVertexCount) {
                    "mask.indices.bin index[$index]=${canonicalIndices[index]} out of canonical range"
                }
            }
            val extraIndices = loadUIntArrayBinUnbounded(
                File(bundleDir, "mask.extra_indices.bin").absolutePath,
                expectedCount = -1,
                label = "mask.extra_indices.bin",
            )
            require(extraIndices.isNotEmpty() && extraIndices.size % 3 == 0) {
                "mask.extra_indices.bin must contain uint32 triangles"
            }
            for (index in extraIndices.indices) {
                require(extraIndices[index] in 0 until combinedVertexCount) {
                    "mask.extra_indices.bin index[$index]=${extraIndices[index]} out of combined range"
                }
            }
            val renderableExtraIndices = filterSourceTextureExtraTriangles(
                extraIndices = extraIndices,
                canonicalVertexCount = canonicalVertexCount,
            )

            val combinedIndices = buildCombinedIndexBuffer(
                canonicalIndices = canonicalIndices,
                extraIndices = renderableExtraIndices,
                combinedVertexCount = combinedVertexCount,
            )
            val combinedUvs = buildCombinedUvsBuffer(canonicalUvs, extraUvs)
            val positions = ByteBuffer.allocateDirect(combinedVertexCount * 3 * 4)
                .order(ByteOrder.LITTLE_ENDIAN)
            val positionsFloat = positions.asFloatBuffer()
            val restPositions = buildCanonicalWithExtraRestPositions(
                canonicalUvs = canonicalUvs,
                canonicalVertexCount = canonicalVertexCount,
                extraRestPositions = extraRestPositions,
            )
            val positionsArray = restPositions.copyOf()
            positionsFloat.position(0)
            positionsFloat.put(positionsArray)
            positions.rewind()
            val tangents = buildIdentityTangentsBuffer(combinedVertexCount)

            val vb = VertexBuffer.Builder()
                .vertexCount(combinedVertexCount)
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
            vb.setBufferAt(engine, 1, combinedUvs)
            vb.setBufferAt(engine, 2, tangents)

            val ib = IndexBuffer.Builder()
                .indexCount(canonicalIndices.size + renderableExtraIndices.size)
                .bufferType(combinedIndices.indexType)
                .build(engine)
            ib.setBuffer(engine, combinedIndices.buffer)

            val matFilePath = File(bundleDir, "canonical_unlit.filamat").absolutePath
            val faceJpgPath = File(bundleDir, "mask.face.jpg").absolutePath
            val sourceTexturePath = File(bundleDir, "mask.source_texture.jpg").absolutePath
            val faceMaterial = buildCanonicalMaterialInstance(engine, matFilePath, faceJpgPath)
                ?: return false
            val extraMaterial = buildCanonicalExtraMaterialInstance(engine, matFilePath, sourceTexturePath)
                ?: return false
            faceMaterial.setDepthWrite(true)
            faceMaterial.setDepthCulling(true)
            extraMaterial.setDepthWrite(false)
            extraMaterial.setDepthCulling(true)

            val renderableEntity = EntityManager.get().create()
            RenderableManager.Builder(2)
                .boundingBox(sourceBoundsBox(restPositions))
                .geometry(
                    0,
                    RenderableManager.PrimitiveType.TRIANGLES,
                    vb,
                    ib,
                    0,
                    canonicalIndices.size,
                )
                .material(0, faceMaterial)
                .geometry(
                    1,
                    RenderableManager.PrimitiveType.TRIANGLES,
                    vb,
                    ib,
                    canonicalIndices.size,
                    renderableExtraIndices.size,
                )
                .material(1, extraMaterial)
                .culling(false)
                .castShadows(false)
                .receiveShadows(false)
                .build(engine, renderableEntity)
            engine.transformManager.create(renderableEntity)
            mv.scene.addEntity(renderableEntity)

            val rm = engine.renderableManager
            val instance = rm.getInstance(renderableEntity)
            rm.setPriority(instance, CANONICAL_OVERLAY_PRIORITY)
            rm.setLayerMask(instance, 0xFF, 0x00)

            canonicalVB = vb
            canonicalIB = ib
            canonicalPositions = positions
            canonicalPositionsFloat = positionsFloat
            canonicalPositionsArray = positionsArray
            canonicalRestPositionsArray = restPositions
            canonicalTotalVertCount = combinedVertexCount
            canonicalIndexCount = canonicalIndices.size + renderableExtraIndices.size
            canonicalRenderableEntity = renderableEntity
            canonicalOwnsRenderableEntity = true
            canonicalReady = true
            canonicalVisible = false
            attachedExtras = CanonicalExtraAttachment(
                canonicalVertexCount = canonicalVertexCount,
                extraStart = canonicalVertexCount,
                extraCount = extraCount,
                modes = modes,
                faceTriangles = faceTriangles,
                barycentric = barycentric,
                restOffsets = restOffsets,
                restPositions = extraRestPositions,
                followWeights = followWeights,
                groupIds = groupIds,
                groupCount = groupCount,
                groupScale = FloatArray(groupCount) { 1f },
                groupCos = FloatArray(groupCount) { 1f },
                groupSin = FloatArray(groupCount),
                groupRestCenter = FloatArray(groupCount * 3),
                groupCurrentCenter = FloatArray(groupCount * 3),
            )

            Log.i(TAG, "Canonical with attached extras installed — " +
                "canonicalVerts=$canonicalVertexCount extraVerts=$extraCount " +
                "combinedVerts=$combinedVertexCount canonicalIndices=${canonicalIndices.size} " +
                "extraIndices=${renderableExtraIndices.size} rawExtraIndices=${extraIndices.size} " +
                "indexType=${combinedIndices.indexType} " +
                "groups=$groupCount modes=${summarizeExtraModes(modes)} " +
                "positionUpload=single_buffer_per_face_frame")
            Log.i(TAG, "canonical overlay texture asset=$faceJpgPath uv=mask.uvs.bin " +
                "sourceUvsUsedForFace=false extraTexture=$sourceTexturePath")
            true
        } catch (e: Exception) {
            Log.e(TAG, "loadCanonicalWithExtraAttachment failed dir=${bundleDir.absolutePath}", e)
            false
        }
    }

    private fun maybeInstallPendingSourceLandmarkDeltaGeometry(
        mv: ModelViewer,
        nowMs: Long,
    ) {
        val bundleDir = pendingSourceLandmarkDeltaBundleDir ?: return
        if (sourceLandmarkDeltaInstallFailed || canonicalReady) return

        val progress = try {
            mv.progress
        } catch (t: Throwable) {
            Log.w(TAG, "Source landmark delta progress read failed", t)
            0f
        }
        if (progress < SOURCE_RESOURCE_READY_PROGRESS) {
            if (!pendingSourceLandmarkDeltaLogged ||
                nowMs - lastSourceGeometryPendingLogUptimeMs >= SOURCE_GEOMETRY_PENDING_LOG_INTERVAL_MS
            ) {
                Log.i(TAG, "Source landmark delta waiting for renderer resources: " +
                    "progress=${String.format("%.3f", progress)} " +
                    "geometryUpdateMode=dynamic_face_patch")
                pendingSourceLandmarkDeltaLogged = true
                lastSourceGeometryPendingLogUptimeMs = nowMs
            }
            return
        }

        Log.i(TAG, "Source landmark delta installing after renderer resources ready: " +
            "progress=${String.format("%.3f", progress)}")
        val ready = setupSourceLandmarkDeltaGeometry(bundleDir)
        if (!ready) {
            sourceLandmarkDeltaInstallFailed = true
            Log.e(TAG, "Source landmark delta geometry unavailable after renderer resources ready")
            setModelVisible(false)
            return
        }
        pendingSourceLandmarkDeltaBundleDir = null
        pendingSourceLandmarkDeltaLogged = false
        lastSourceGeometryPendingLogUptimeMs = 0L
        uploadCanonicalBasePositions()
        applyModelRootTransform(mv, bindCalibrationMatrix)
        setModelVisible(true)
    }

    private fun setupSourceLandmarkDeltaGeometry(bundleDir: File?): Boolean {
        if (bundleDir == null || !bundleDir.isDirectory) return false
        val mv = modelViewer ?: return false

        return try {
            val engine = mv.engine
            val rm = engine.renderableManager

            val basePositions = loadFloatArrayBin(
                File(bundleDir, "mask.base_positions.bin").absolutePath,
                expectedFloats = -1,
                label = "mask.base_positions.bin",
            )
            require(basePositions.size % 3 == 0) { "mask.base_positions.bin must contain float3 records" }
            val sourceVertexCount = basePositions.size / 3
            val deformWeights = loadFloatArrayBin(
                File(bundleDir, "mask.deform_weights.bin").absolutePath,
                expectedFloats = sourceVertexCount,
                label = "mask.deform_weights.bin",
            )
            val sourceMap = if (sourceLandmarkSparseMode) {
                null
            } else {
                loadUIntArrayBin(
                    File(bundleDir, "mask.landmark_source_map.bin").absolutePath,
                    expectedCount = BASE_VERT_COUNT,
                    maxExclusive = sourceVertexCount,
                    label = "mask.landmark_source_map.bin",
                    requireUnique = true,
                )
            }
            val sparseMap = if (sourceLandmarkSparseMode) {
                loadSparseLandmarkMap(bundleDir, sourceVertexCount)
            } else {
                null
            }
            val uvsBuf = loadSourceUvsBin(
                File(bundleDir, "mask.source_uvs.bin").absolutePath,
                expectedVertexCount = sourceVertexCount,
            )
            val uv1Buf = duplicateDirectBuffer(uvsBuf)
            val colorsBuf = buildSourceDefaultColorBuffer(sourceVertexCount)
            val tangents = loadSourceTangentsBin(
                File(bundleDir, "mask.source_tangents.bin").absolutePath,
                expectedVertexCount = sourceVertexCount,
            )
            val sourceIndices = loadSourceIndexBufferBin(
                File(bundleDir, "mask.source_indices.bin").absolutePath,
                sourceVertexCount = sourceVertexCount,
            )
            val renderableEntity = singleSourceRenderableEntity(mv, rm)
                ?: return false
            val renderableInstance = rm.getInstance(renderableEntity)
            if (renderableInstance == 0) return false
            val primitiveCount = rm.getPrimitiveCount(renderableInstance)
            require(primitiveCount == 1) {
                "mobile_local_landmark_delta expects one source primitive, got $primitiveCount"
            }
            logSourceMaterialContract(mv, rm, renderableInstance)

            val positions = ByteBuffer.allocateDirect(basePositions.size * 4)
                .order(ByteOrder.LITTLE_ENDIAN)
            val positionsFloat = positions.asFloatBuffer()
            val positionsArray = basePositions.copyOf()
            positionsFloat.position(0)
            positionsFloat.put(positionsArray)
            positions.rewind()

            val vb = VertexBuffer.Builder()
                .vertexCount(sourceVertexCount)
                .bufferCount(5)
                .attribute(VertexBuffer.VertexAttribute.POSITION, 0,
                    VertexBuffer.AttributeType.FLOAT3, 0, 12)
                .attribute(VertexBuffer.VertexAttribute.UV0, 1,
                    VertexBuffer.AttributeType.FLOAT2, 0, 8)
                .attribute(VertexBuffer.VertexAttribute.TANGENTS, 2,
                    VertexBuffer.AttributeType.SHORT4, 0, 8)
                .attribute(VertexBuffer.VertexAttribute.COLOR, 3,
                    VertexBuffer.AttributeType.UBYTE4, 0, 4)
                .attribute(VertexBuffer.VertexAttribute.UV1, 4,
                    VertexBuffer.AttributeType.FLOAT2, 0, 8)
                .normalized(VertexBuffer.VertexAttribute.TANGENTS)
                .normalized(VertexBuffer.VertexAttribute.COLOR)
                .build(engine)
            vb.setBufferAt(engine, 0, positions)
            vb.setBufferAt(engine, 1, uvsBuf)
            vb.setBufferAt(engine, 2, tangents)
            vb.setBufferAt(engine, 3, colorsBuf)
            vb.setBufferAt(engine, 4, uv1Buf)

            val ib = IndexBuffer.Builder()
                .indexCount(sourceIndices.indexCount)
                .bufferType(sourceIndices.indexType)
                .build(engine)
            ib.setBuffer(engine, sourceIndices.buffer)

            rm.setGeometryAt(
                renderableInstance,
                0,
                RenderableManager.PrimitiveType.TRIANGLES,
                vb,
                ib,
                0,
                sourceIndices.indexCount,
            )
            rm.setAxisAlignedBoundingBox(renderableInstance, sourceBoundsBox(basePositions))

            canonicalVB = vb
            canonicalIB = ib
            canonicalPositions = positions
            canonicalPositionsFloat = positionsFloat
            canonicalPositionsArray = positionsArray
            canonicalBasePositionsArray = basePositions
            canonicalDeformWeights = deformWeights
            canonicalParentA = null
            canonicalParentB = null
            landmarkToSourceVertex = sourceMap
            sparseVertexOffsets = sparseMap?.vertexOffsets
            sparseLandmarkIndices = sparseMap?.landmarkIndices
            sparseLandmarkWeights = sparseMap?.landmarkWeights
            landmarkCurrentLocal = FloatArray(BASE_VERT_COUNT * 3)
            landmarkNeutralLocal = null
            landmarkBaselineFrameCount = 0
            canonicalTotalVertCount = sourceVertexCount
            canonicalIndexCount = sourceIndices.indexCount
            canonicalRenderableEntity = 0
            canonicalOwnsRenderableEntity = false
            canonicalReady = true
            canonicalVisible = false

            Log.i(TAG, "Source landmark delta geometry installed: " +
                "sourceVerts=$sourceVertexCount indices=${sourceIndices.indexCount} " +
                "indexType=${sourceIndices.indexType} mappedLandmarks=${sourceMap?.size ?: 0} " +
                "sparseWeights=${sparseMap?.landmarkWeights?.size ?: 0} " +
                "replacementAttributes=[POSITION, TANGENTS, COLOR, UV0, UV1] " +
                "geometryUpdateMode=dynamic_face_patch customUnlit=false " +
                "directLandmarkVertexOverwrite=false")
            true
        } catch (e: Exception) {
            Log.e(TAG, "setupSourceLandmarkDeltaGeometry failed dir=${bundleDir.absolutePath}", e)
            canonicalBasePositionsArray = null
            canonicalDeformWeights = null
            landmarkToSourceVertex = null
            sparseVertexOffsets = null
            sparseLandmarkIndices = null
            sparseLandmarkWeights = null
            landmarkCurrentLocal = null
            landmarkNeutralLocal = null
            landmarkBaselineFrameCount = 0
            false
        }
    }

    private fun logSourceMaterialContract(
        mv: ModelViewer,
        rm: RenderableManager,
        renderableInstance: Int,
    ) {
        try {
            val enabledAttributes = rm.getEnabledAttributesAt(renderableInstance, 0)
            val materialInstance = rm.getMaterialInstanceAt(renderableInstance, 0)
            val material = materialInstance.material
            Log.i(TAG, "Source material contract: " +
                "material=${material.name} shading=${material.shading} " +
                "requiredAttributes=${material.requiredAttributes} " +
                "originalEnabledAttributes=$enabledAttributes " +
                "replacementAttributes=[POSITION, TANGENTS, COLOR, UV0, UV1] " +
                "postProcessing=${mv.view.isPostProcessingEnabled} " +
                "resourceProgress=${String.format("%.3f", mv.progress)}")
        } catch (t: Throwable) {
            Log.w(TAG, "Source material contract logging failed", t)
        }
    }

    private fun singleSourceRenderableEntity(
        mv: ModelViewer,
        rm: RenderableManager,
    ): Int? {
        val entities = if (modelRenderableEntities.isNotEmpty()) {
            modelRenderableEntities
        } else {
            mv.asset?.renderableEntities ?: intArrayOf()
        }
        val candidates = entities.filter { entity -> rm.getInstance(entity) != 0 }
        if (candidates.size != 1) {
            Log.e(TAG, "source_landmark_delta expects exactly one renderable, got ${candidates.size}")
            return null
        }
        return candidates[0]
    }

    private fun loadLocalLandmarkDeltaSidecars(bundleDir: File?): Boolean {
        if (bundleDir == null || !bundleDir.isDirectory) return false
        val totalVerts = canonicalTotalVertCount
        if (totalVerts <= 0) return false
        return try {
            val basePositions = loadFloatArrayBin(
                File(bundleDir, "mask.base_positions.bin").absolutePath,
                expectedFloats = totalVerts * 3,
                label = "mask.base_positions.bin",
            )
            val deformWeights = loadFloatArrayBin(
                File(bundleDir, "mask.deform_weights.bin").absolutePath,
                expectedFloats = totalVerts,
                label = "mask.deform_weights.bin",
            )
            canonicalBasePositionsArray = basePositions
            canonicalDeformWeights = deformWeights
            landmarkCurrentLocal = FloatArray(BASE_VERT_COUNT * 3)
            landmarkNeutralLocal = null
            landmarkBaselineFrameCount = 0
            true
        } catch (e: Exception) {
            Log.e(TAG, "loadLocalLandmarkDeltaSidecars failed dir=${bundleDir.absolutePath}", e)
            canonicalBasePositionsArray = null
            canonicalDeformWeights = null
            landmarkCurrentLocal = null
            landmarkNeutralLocal = null
            landmarkBaselineFrameCount = 0
            false
        }
    }

    private fun loadSparseLandmarkMap(
        bundleDir: File,
        sourceVertexCount: Int,
    ): SparseLandmarkMap {
        val offsets = loadSparseVertexOffsetsBin(
            File(bundleDir, "mask.sparse_vertex_offsets.bin").absolutePath,
            sourceVertexCount = sourceVertexCount,
        )
        val weightCount = offsets.last()
        val landmarkIndices = loadUIntArrayBin(
            File(bundleDir, "mask.sparse_landmark_indices.bin").absolutePath,
            expectedCount = weightCount,
            maxExclusive = BASE_VERT_COUNT,
            label = "mask.sparse_landmark_indices.bin",
            requireUnique = false,
        )
        val landmarkWeights = loadFloatArrayBin(
            File(bundleDir, "mask.sparse_landmark_weights.bin").absolutePath,
            expectedFloats = weightCount,
            label = "mask.sparse_landmark_weights.bin",
        )
        for (index in landmarkWeights.indices) {
            val weight = landmarkWeights[index]
            require(weight.isFinite() && weight >= 0f) {
                "mask.sparse_landmark_weights.bin weight[$index] must be finite and non-negative"
            }
        }
        return SparseLandmarkMap(
            vertexOffsets = offsets,
            landmarkIndices = landmarkIndices,
            landmarkWeights = landmarkWeights,
        )
    }

    private fun updateLocalLandmarkDeltaPositions(
        packedNormalizedLandmarks: FloatArray,
        rootMatrix: PoseMatrix4,
    ) {
        val current = landmarkCurrentLocal ?: return
        val inverseRoot = rootMatrix.inverseAffineOrNull() ?: run {
            Log.w(TAG, "Local landmark delta skipped: root matrix is not invertible")
            uploadCanonicalBasePositions()
            return
        }
        if (packedNormalizedLandmarks.size < BASE_VERT_COUNT * 3) return
        val viewportTransform = latestLandmarkViewportTransform.get()

        for (i in 0 until BASE_VERT_COUNT) {
            val offset = i * 3
            val x = viewportTransform.mapX(packedNormalizedLandmarks[offset])
            val y = viewportTransform.mapY(packedNormalizedLandmarks[offset + 1])
            val z = viewportTransform.mapZ(packedNormalizedLandmarks[offset + 2])
            val local = inverseRoot.transformPoint(
                PoseVector3(
                    x = (x * 2f - 1f) * COORD_SCALE_X,
                    y = (1f - y * 2f) * COORD_SCALE_Y,
                    z = -z * COORD_SCALE_X,
                )
            )
            current[offset] = local.x
            current[offset + 1] = local.y
            current[offset + 2] = local.z
        }

        val neutral = landmarkNeutralLocal
        if (neutral == null) {
            landmarkNeutralLocal = current.copyOf()
            landmarkBaselineFrameCount = 1
            uploadCanonicalBasePositions()
            return
        }
        if (landmarkBaselineFrameCount < LOCAL_LANDMARK_DELTA_BASELINE_FRAMES) {
            for (i in current.indices) {
                neutral[i] = lerp(neutral[i], current[i], LOCAL_LANDMARK_DELTA_BASELINE_EMA_ALPHA)
            }
            landmarkBaselineFrameCount += 1
            uploadCanonicalBasePositions()
            return
        }

        val basePositions = canonicalBasePositionsArray ?: return
        val deformWeights = canonicalDeformWeights ?: return
        val arr = canonicalPositionsArray ?: return
        val offsets = sparseVertexOffsets
        val sparseIndices = sparseLandmarkIndices
        val sparseWeights = sparseLandmarkWeights
        if (offsets != null && sparseIndices != null && sparseWeights != null) {
            SparseLandmarkResidualDeformer.deform(
                basePositions = basePositions,
                currentLandmarkLocal = current,
                neutralLandmarkLocal = neutral,
                deformWeights = deformWeights,
                influenceOffsets = offsets,
                influenceLandmarkIndices = sparseIndices,
                influenceWeights = sparseWeights,
                regionScale = LOCAL_LANDMARK_DELTA_REGION_SCALE,
                maxDeltaMagnitude = LOCAL_LANDMARK_DELTA_MAX_VERTEX_DELTA,
                output = arr,
            )
        } else {
            val sourceMap = landmarkToSourceVertex ?: return
            SourceLandmarkResidualDeformer.deform(
                basePositions = basePositions,
                currentLandmarkLocal = current,
                neutralLandmarkLocal = neutral,
                deformWeights = deformWeights,
                landmarkToSourceVertex = sourceMap,
                regionScale = LOCAL_LANDMARK_DELTA_REGION_SCALE,
                maxDeltaMagnitude = LOCAL_LANDMARK_DELTA_MAX_VERTEX_DELTA,
                output = arr,
            )
        }
        uploadCanonicalPositionArray()
    }

    private fun resetLocalLandmarkDeltaBaseline() {
        landmarkNeutralLocal = null
        landmarkBaselineFrameCount = 0
    }

    private fun uploadCanonicalBasePositions() {
        val basePositions = canonicalBasePositionsArray ?: return
        val arr = canonicalPositionsArray ?: return
        if (arr.size < basePositions.size) return
        System.arraycopy(basePositions, 0, arr, 0, basePositions.size)
        uploadCanonicalPositionArray()
    }

    private fun uploadCanonicalPositionArray() {
        val mv = modelViewer ?: return
        val positions = canonicalPositions ?: return
        val positionsFloat = canonicalPositionsFloat ?: return
        val arr = canonicalPositionsArray ?: return
        val vb = canonicalVB ?: return
        val totalVerts = canonicalTotalVertCount
        if (totalVerts <= 0) return

        positionsFloat.position(0)
        positionsFloat.put(arr, 0, totalVerts * 3)
        positions.rewind()
        vb.setBufferAt(mv.engine, 0, positions)
    }

    private fun applyRenderableMorphWeights(result: FaceLandmarkerResult) {
        val bindings = modelRenderableBindings.filter { it.morphTargetNames.isNotEmpty() }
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

    private fun facialTransformationMatrixes(result: FaceLandmarkerResult?): List<FloatArray> {
        if (result == null) return emptyList()
        val matrices = result.facialTransformationMatrixes()
        if (!matrices.isPresent) return emptyList()
        return matrices.get()
    }

    private fun extractProxyAttachmentPose(result: FaceLandmarkerResult): ProxyAttachmentPose? {
        val timestampMs = result.timestampMs()
        if (timestampMs == cachedProxyPoseTimestampMs) return cachedProxyPose
        val landmarks = result.faceLandmarks().firstOrNull() ?: return null
        val pose = ProxyAttachmentPoseEstimator.estimateFromNormalizedLandmarks(
            landmarks = landmarks,
            bindCalibration = bindCalibrationMatrix,
            config = proxyAttachmentConfig(latestLandmarkViewportTransform.get()),
        )
        cachedProxyPoseTimestampMs = timestampMs
        cachedProxyPose = pose
        return pose
    }

    private fun extractProxyAttachmentPose(frame: LocalLandmarkFrame): ProxyAttachmentPose? {
        if (frame.timestampMs == cachedProxyPoseTimestampMs) return cachedProxyPose
        val pose = ProxyAttachmentPoseEstimator.estimateFromPackedNormalizedLandmarks(
            landmarks = frame.packedNormalizedLandmarks,
            bindCalibration = bindCalibrationMatrix,
            config = proxyAttachmentConfig(latestLandmarkViewportTransform.get()),
        )
        cachedProxyPoseTimestampMs = frame.timestampMs
        cachedProxyPose = pose
        return pose
    }

    private fun proxyAttachmentConfig(
        viewportTransform: LandmarkViewportTransform,
    ): ProxyAttachmentPoseEstimator.Config =
        ProxyAttachmentPoseEstimator.Config(
            viewportXScale = viewportTransform.xScale,
            viewportXOffset = viewportTransform.xOffset,
            viewportYScale = viewportTransform.yScale,
            viewportYOffset = viewportTransform.yOffset,
        )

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
        val facePatchRenderPolicy: String?,
    )

    private fun loadBindCalibration(
        maskId: String,
        profile: String,
        morphQuality: String,
        rigPath: String,
    ): BindCalibrationLoad {
        val defaultShapePreserving = false
        val rigFile = File(rigPath)
        if (!rigFile.isFile) {
            Log.w(TAG, "Bind calibration fallback maskId=$maskId profile=$profile " +
                "morphQuality=$morphQuality shapePreserving=$defaultShapePreserving " +
                "fallbackReason=missingRigJson path=$rigPath")
            return BindCalibrationLoad(PoseMatrix4.identity(), defaultShapePreserving, null)
        }

        return try {
            val root = JSONObject(rigFile.readText(Charsets.UTF_8))
            val shapePreserving = root.optBoolean("shapePreserving", defaultShapePreserving)
            val facePatchRenderPolicy = readFacePatchRenderPolicy(root)
            val bind = root.optJSONObject("bindCalibration")
            if (bind == null) {
                Log.w(TAG, "Bind calibration fallback maskId=$maskId profile=$profile " +
                    "morphQuality=$morphQuality shapePreserving=$shapePreserving " +
                    "fallbackReason=missingBindCalibration path=$rigPath")
                BindCalibrationLoad(PoseMatrix4.identity(), shapePreserving, facePatchRenderPolicy)
            } else {
                val matrix = readBindCalibrationMatrix(bind)
                if (matrix != null) {
                    Log.i(TAG, "Bind calibration loaded maskId=$maskId profile=$profile " +
                        "morphQuality=$morphQuality shapePreserving=$shapePreserving " +
                        "fallbackReason=none status=${bind.optString("status", "matrix")}")
                    BindCalibrationLoad(matrix, shapePreserving, facePatchRenderPolicy)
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
                    BindCalibrationLoad(PoseMatrix4.identity(), shapePreserving, facePatchRenderPolicy)
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "Bind calibration fallback maskId=$maskId profile=$profile " +
                "morphQuality=$morphQuality shapePreserving=$defaultShapePreserving " +
                "fallbackReason=rigJsonParseFailed path=$rigPath error=${e.message}", e)
            BindCalibrationLoad(PoseMatrix4.identity(), defaultShapePreserving, null)
        }
    }

    private fun readFacePatchRenderPolicy(root: JSONObject): String? {
        val nestedPolicy = root.optJSONObject("hybridCanonicalOuterRig")
            ?.optString("facePatchRenderPolicy", "")
            ?.takeIf { it.isNotBlank() }
        return nestedPolicy ?: root.optString("facePatchRenderPolicy", "")
            .takeIf { it.isNotBlank() }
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

    private fun loadHybridCanonicalOuterFitAnchors(
        maskId: String,
        profile: String,
        morphQuality: String,
        rigPath: String,
    ): HybridCanonicalOuterFitAnchors? {
        val rigFile = File(rigPath)
        if (!rigFile.isFile) return null

        return try {
            val root = JSONObject(rigFile.readText(Charsets.UTF_8))
            val outerRig = root.optJSONObject("hybridCanonicalOuterRig")
            if (outerRig == null) {
                Log.i(TAG, "Hybrid canonical outer fit fallback " +
                    "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER maskId=$maskId profile=$profile " +
                    "morphQuality=$morphQuality fallbackReason=missingHybridCanonicalOuterRig " +
                    "path=$rigPath")
                return null
            }
            val contourAnchors = loadHybridCanonicalOuterContourFitAnchors(
                outerRig = outerRig,
                maskId = maskId,
                profile = profile,
                morphQuality = morphQuality,
                rigPath = rigPath,
            )
            if (contourAnchors != null) return contourAnchors

            if (!hasHybridCanonicalSourceSurfaceProvenance(outerRig)) {
                Log.w(TAG, "Hybrid canonical outer fit fallback " +
                    "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER maskId=$maskId profile=$profile " +
                    "morphQuality=$morphQuality fallbackReason=invalidFitAnchorProvenance " +
                    "path=$rigPath")
                return null
            }

            val anchorsJson = outerRig.optJSONArray("fitAnchors")
            if (anchorsJson == null || anchorsJson.length() < HYBRID_CANONICAL_FIT_MIN_ANCHORS) {
                Log.i(TAG, "Hybrid canonical outer fit fallback " +
                    "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER maskId=$maskId profile=$profile " +
                    "morphQuality=$morphQuality fallbackReason=missingFitAnchors path=$rigPath")
                return null
            }

            parseHybridCanonicalOuterAnchorArray(
                anchorsJson = anchorsJson,
                maskId = maskId,
                profile = profile,
                morphQuality = morphQuality,
                rigPath = rigPath,
                sourcePath = HYBRID_CANONICAL_FIT_ANCHOR_PATH,
                invalidAnchorReason = "invalidFitAnchor",
                invalidCalibratedReason = "invalidBindCalibratedFitAnchor",
                insufficientReason = "insufficientValidFitAnchors",
                readWeights = true,
            )
        } catch (e: Exception) {
            Log.w(TAG, "Hybrid canonical outer fit fallback " +
                "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER maskId=$maskId profile=$profile " +
                "morphQuality=$morphQuality fallbackReason=fitAnchorsParseFailed " +
                "path=$rigPath error=${e.message}", e)
            null
        }
    }

    private fun loadHybridCanonicalOuterContourFitAnchors(
        outerRig: JSONObject,
        maskId: String,
        profile: String,
        morphQuality: String,
        rigPath: String,
    ): HybridCanonicalOuterFitAnchors? {
        val facePatchFrame = outerRig.optJSONObject("facePatchFrame") ?: return null
        val anchorsJson = facePatchFrame.optJSONArray("outerContourSourceLocal") ?: return null
        if (anchorsJson.length() < HYBRID_CANONICAL_FIT_MIN_ANCHORS) {
            Log.i(TAG, "Hybrid canonical outer contour fit fallback " +
                "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER maskId=$maskId profile=$profile " +
                "morphQuality=$morphQuality fallbackReason=insufficientOuterContourSourceLocal " +
                "anchors=${anchorsJson.length()} path=$rigPath")
            return null
        }
        return parseHybridCanonicalOuterAnchorArray(
            anchorsJson = anchorsJson,
            maskId = maskId,
            profile = profile,
            morphQuality = morphQuality,
            rigPath = rigPath,
            sourcePath = HYBRID_CANONICAL_CONTOUR_ANCHOR_PATH,
            invalidAnchorReason = "invalidOuterContourSourceLocal",
            invalidCalibratedReason = "invalidBindCalibratedOuterContourSourceLocal",
            insufficientReason = "insufficientValidOuterContourSourceLocal",
            readWeights = false,
        )
    }

    private fun parseHybridCanonicalOuterAnchorArray(
        anchorsJson: JSONArray,
        maskId: String,
        profile: String,
        morphQuality: String,
        rigPath: String,
        sourcePath: String,
        invalidAnchorReason: String,
        invalidCalibratedReason: String,
        insufficientReason: String,
        readWeights: Boolean,
    ): HybridCanonicalOuterFitAnchors? {
        val maxCount = anchorsJson.length()
        val landmarkIndices = IntArray(maxCount)
        val sourceX = FloatArray(maxCount)
        val sourceY = FloatArray(maxCount)
        val weights = FloatArray(maxCount)
        val sourcePoint = FloatArray(3)
        val bind00 = bindCalibrationMatrix[0, 0]
        val bind01 = bindCalibrationMatrix[0, 1]
        val bind02 = bindCalibrationMatrix[0, 2]
        val bind03 = bindCalibrationMatrix[0, 3]
        val bind10 = bindCalibrationMatrix[1, 0]
        val bind11 = bindCalibrationMatrix[1, 1]
        val bind12 = bindCalibrationMatrix[1, 2]
        val bind13 = bindCalibrationMatrix[1, 3]
        var count = 0

        for (i in 0 until maxCount) {
            val anchor = anchorsJson.optJSONObject(i)
            if (anchor == null) {
                Log.w(TAG, "Hybrid canonical outer fit fallback " +
                    "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER maskId=$maskId profile=$profile " +
                    "morphQuality=$morphQuality fallbackReason=$invalidAnchorReason " +
                    "index=$i field=object anchorPath=$sourcePath path=$rigPath")
                return null
            }

            val landmarkIndex = anchor.optInt("landmarkIndex", -1)
            val weight = if (readWeights) anchor.optDouble("weight", 1.0).toFloat() else 1f
            // sourceTriangle/barycentric/sourceUv are offline provenance; runtime uses sourcePointLocal.
            if (landmarkIndex !in 0 until BASE_VERT_COUNT ||
                !weight.isFinite() ||
                weight <= 0f ||
                !readHybridCanonicalFitSourcePoint(anchor, sourcePoint)
            ) {
                Log.w(TAG, "Hybrid canonical outer fit fallback " +
                    "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER maskId=$maskId profile=$profile " +
                    "morphQuality=$morphQuality fallbackReason=$invalidAnchorReason " +
                    "index=$i field=sourcePointLocal anchorPath=$sourcePath path=$rigPath")
                return null
            }

            val fitX = bind00 * sourcePoint[0] +
                bind01 * sourcePoint[1] +
                bind02 * sourcePoint[2] +
                bind03
            val fitY = bind10 * sourcePoint[0] +
                bind11 * sourcePoint[1] +
                bind12 * sourcePoint[2] +
                bind13
            if (!fitX.isFinite() || !fitY.isFinite()) {
                Log.w(TAG, "Hybrid canonical outer fit fallback " +
                    "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER maskId=$maskId profile=$profile " +
                    "morphQuality=$morphQuality fallbackReason=$invalidCalibratedReason " +
                    "index=$i anchorPath=$sourcePath path=$rigPath")
                return null
            }

            landmarkIndices[count] = landmarkIndex
            sourceX[count] = fitX
            sourceY[count] = fitY
            weights[count] = weight
            count += 1
        }

        if (count < HYBRID_CANONICAL_FIT_MIN_ANCHORS) {
            Log.w(TAG, "Hybrid canonical outer fit fallback " +
                "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER maskId=$maskId profile=$profile " +
                "morphQuality=$morphQuality fallbackReason=$insufficientReason " +
                "valid=$count anchorPath=$sourcePath path=$rigPath")
            return null
        }

        Log.i(TAG, "Hybrid canonical outer fit anchors loaded maskId=$maskId profile=$profile " +
            "morphQuality=$morphQuality anchors=$count " +
            "source=$HYBRID_CANONICAL_FIT_SOURCE_MARKER anchorPath=$sourcePath")
        return HybridCanonicalOuterFitAnchors(
            landmarkIndices = landmarkIndices.copyOf(count),
            sourceX = sourceX.copyOf(count),
            sourceY = sourceY.copyOf(count),
            weights = weights.copyOf(count),
            sourcePath = sourcePath,
        )
    }

    private fun readHybridCanonicalFitSourcePoint(
        anchor: JSONObject,
        out: FloatArray,
    ): Boolean =
        readJsonPoint3(anchor.opt("sourcePointLocal"), out)

    private fun hasHybridCanonicalSourceSurfaceProvenance(outerRig: JSONObject): Boolean {
        val provenance = normalizeHybridCanonicalProvenanceText(outerRig.toString())
        if (!provenance.contains(HYBRID_CANONICAL_FIT_SOURCE_MARKER)) return false
        return HYBRID_CANONICAL_FIT_INVALID_PROVENANCE_MARKERS.none { marker ->
            provenance.contains(marker)
        }
    }

    private fun normalizeHybridCanonicalProvenanceText(value: String): String =
        value.lowercase()
            .replace('-', '_')
            .replace(' ', '_')

    private fun readJsonPoint3(value: Any?, out: FloatArray): Boolean {
        if (value == null || value == JSONObject.NULL) return false
        when (value) {
            is JSONArray -> {
                if (value.length() < 2) return false
                out[0] = value.optDouble(0, Double.NaN).toFloat()
                out[1] = value.optDouble(1, Double.NaN).toFloat()
                out[2] = value.optDouble(2, 0.0).toFloat()
            }
            is JSONObject -> {
                out[0] = value.optDouble("x", Double.NaN).toFloat()
                out[1] = value.optDouble("y", Double.NaN).toFloat()
                out[2] = value.optDouble("z", 0.0).toFloat()
            }
            else -> return false
        }
        return out[0].isFinite() && out[1].isFinite() && out[2].isFinite()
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

    private fun applyModelRootTransform(mv: ModelViewer, matrix: PoseMatrix4) {
        applyModelRootTransform(mv, matrix.toColumnMajorArray())
    }

    private fun applyModelRootTransform(mv: ModelViewer, matrix: FloatArray) {
        val root = modelRootEntity
        if (root == 0) return
        val tm = mv.engine.transformManager
        val instance = tm.getInstance(root)
        if (instance == 0) {
            if (!modelRootTransformMissingLogged) {
                Log.w(TAG, "Model root has no TransformManager component: root=$root")
                modelRootTransformMissingLogged = true
            }
            return
        }
        tm.setTransform(instance, matrix)
    }

    private fun applyCanonicalRootTransform(mv: ModelViewer, matrix: PoseMatrix4) {
        val entity = canonicalRenderableEntity
        if (entity == 0) return
        val tm = mv.engine.transformManager
        var instance = tm.getInstance(entity)
        if (instance == 0) {
            try {
                tm.create(entity)
                instance = tm.getInstance(entity)
            } catch (t: Throwable) {
                Log.w(TAG, "Canonical patch transform component creation failed", t)
                return
            }
        }
        if (instance == 0) return
        tm.setTransform(instance, matrix.toColumnMajorArray())
    }

    private fun applyRenderableDeltaTransform(
        mv: ModelViewer,
        entity: Int,
        matrix: FloatArray,
        label: String,
    ) {
        if (entity == 0 || !canTouchFilamentNative()) return
        val tm = mv.engine.transformManager
        var instance = tm.getInstance(entity)
        if (instance == 0) {
            try {
                tm.create(entity)
                instance = tm.getInstance(entity)
            } catch (t: Throwable) {
                Log.w(TAG, "Face patch prediction transform component creation failed: $label", t)
                return
            }
        }
        if (instance == 0) return
        tm.setTransform(instance, matrix)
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

    private fun updatePoseAnglesOnly(pose: EnginePose) {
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
        replaceLoadedRenderable: Boolean = true,
        faceTexturePath: String? = null,
    ) {
        val mv = modelViewer ?: run {
            Log.e(TAG, "setupLegacyCanonicalGeometry: modelViewer null")
            return
        }
        val asset = if (replaceLoadedRenderable) {
            mv.asset ?: run {
                Log.e(TAG, "setupLegacyCanonicalGeometry: asset null for legacy canonical geometry")
                return
            }
        } else {
            null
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
            val faceJpgPath = faceTexturePath ?: File(File(uvsPath).parent!!, "mask.face.jpg").absolutePath
            val customMI = buildCanonicalMaterialInstance(engine, matFilePath, faceJpgPath)
            if (customMI == null) {
                Log.w(TAG, "buildCanonicalMaterialInstance 실패 — canonical face patch 표시 불가")
                return
            }
            if (!replaceLoadedRenderable) {
                customMI.setDepthWrite(true)
                customMI.setDepthCulling(true)
            }

            val renderableEntity: Int
            val instance: Int
            if (replaceLoadedRenderable) {
                val loadedAsset = asset ?: return
                renderableEntity = loadedAsset.entities.firstOrNull { rm.hasComponent(it) }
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
                engine.transformManager.create(renderableEntity)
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
        val viewportTransform = latestLandmarkViewportTransform.get()

        // 1) Base 468 verts — MediaPipe landmark 직접 → 워킹 배열 첫 영역에 채움.
        //    (이 영역은 동시에 새 verts 의 부모 평균 계산용 lookup 으로도 쓰임.)
        for (i in 0 until BASE_VERT_COUNT) {
            val lm = landmarks[i]
            val x = viewportTransform.mapX(lm.x())
            val y = viewportTransform.mapY(lm.y())
            val z = viewportTransform.mapZ(lm.z())
            arr[i * 3] = (x * 2f - 1f) * COORD_SCALE_X
            arr[i * 3 + 1] = (1f - y * 2f) * COORD_SCALE_Y
            arr[i * 3 + 2] = -z * COORD_SCALE_X  // depth scale 은 x 와 동일 비율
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

    private fun updateCanonicalWithAttachedExtras(landmarks: List<NormalizedLandmark>) {
        if (!canonicalReady) return
        val mv = modelViewer ?: return
        val positions = canonicalPositions ?: return
        val positionsFloat = canonicalPositionsFloat ?: return
        val arr = canonicalPositionsArray ?: return
        val vb = canonicalVB ?: return
        val attachment = attachedExtras ?: return
        if (landmarks.size < BASE_VERT_COUNT) return
        val viewportTransform = latestLandmarkViewportTransform.get()

        for (i in 0 until BASE_VERT_COUNT) {
            val lm = landmarks[i]
            val x = viewportTransform.mapX(lm.x())
            val y = viewportTransform.mapY(lm.y())
            val z = viewportTransform.mapZ(lm.z())
            arr[i * 3] = (x * 2f - 1f) * COORD_SCALE_X
            arr[i * 3 + 1] = (1f - y * 2f) * COORD_SCALE_Y
            arr[i * 3 + 2] = -z * COORD_SCALE_X
        }

        val parentA = canonicalParentA
        val parentB = canonicalParentB
        if (parentA != null && parentB != null) {
            var dst = BASE_VERT_COUNT * 3
            for (i in parentA.indices) {
                val pa = parentA[i] * 3
                val pb = parentB[i] * 3
                arr[dst] = (arr[pa] + arr[pb]) * 0.5f
                arr[dst + 1] = (arr[pa + 1] + arr[pb + 1]) * 0.5f
                arr[dst + 2] = (arr[pa + 2] + arr[pb + 2]) * 0.5f
                dst += 3
            }
        }

        updateCanonicalExtraRigidGroupTransforms(attachment)
        for (extraIndex in 0 until attachment.extraCount) {
            val outOffset = (attachment.extraStart + extraIndex) * 3
            when (attachment.modes[extraIndex].toInt()) {
                EXTRA_MODE_FACE_ATTACHED -> computeFaceAttachedExtraPosition(attachment, extraIndex, arr, arr, outOffset)
                EXTRA_MODE_RIGID_GROUP -> computeRigidGroupExtraPosition(attachment, extraIndex, arr, outOffset)
                EXTRA_MODE_BLENDED -> computeBlendedExtraPosition(attachment, extraIndex, arr, outOffset)
                else -> computeRigidGroupExtraPosition(attachment, extraIndex, arr, outOffset)
            }
        }

        positionsFloat.position(0)
        positionsFloat.put(arr, 0, canonicalTotalVertCount * 3)
        positions.rewind()
        vb.setBufferAt(mv.engine, 0, positions)
    }

    private fun updateCanonicalExtraRigidGroupTransforms(attachment: CanonicalExtraAttachment) {
        val rest = canonicalRestPositionsArray ?: return
        val current = canonicalPositionsArray ?: return
        var restCx = 0f
        var restCy = 0f
        var restCz = 0f
        var currentCx = 0f
        var currentCy = 0f
        var currentCz = 0f
        var count = 0
        for (landmarkIndex in EXTRA_RIGID_ANCHOR_INDICES) {
            if (landmarkIndex >= BASE_VERT_COUNT) continue
            val offset = landmarkIndex * 3
            restCx += rest[offset]
            restCy += rest[offset + 1]
            restCz += rest[offset + 2]
            currentCx += current[offset]
            currentCy += current[offset + 1]
            currentCz += current[offset + 2]
            count += 1
        }
        if (count == 0) return
        val invCount = 1f / count.toFloat()
        restCx *= invCount
        restCy *= invCount
        restCz *= invCount
        currentCx *= invCount
        currentCy *= invCount
        currentCz *= invCount

        val restLeft = EXTRA_RIGID_LEFT_ANCHOR * 3
        val restRight = EXTRA_RIGID_RIGHT_ANCHOR * 3
        val restVecX = rest[restRight] - rest[restLeft]
        val restVecY = rest[restRight + 1] - rest[restLeft + 1]
        val currentVecX = current[restRight] - current[restLeft]
        val currentVecY = current[restRight + 1] - current[restLeft + 1]
        val restLen = sqrt(restVecX * restVecX + restVecY * restVecY)
        val currentLen = sqrt(currentVecX * currentVecX + currentVecY * currentVecY)
        val validScale = restLen > EXTRA_RIGID_EPSILON && currentLen > EXTRA_RIGID_EPSILON
        val scale = if (validScale) currentLen / restLen else 1f
        val cos = if (validScale) {
            ((restVecX * currentVecX + restVecY * currentVecY) / (restLen * currentLen))
                .coerceIn(-1f, 1f)
        } else {
            1f
        }
        val sin = if (validScale) {
            ((restVecX * currentVecY - restVecY * currentVecX) / (restLen * currentLen))
                .coerceIn(-1f, 1f)
        } else {
            0f
        }

        for (group in 0 until attachment.groupCount) {
            val centerOffset = group * 3
            attachment.groupScale[group] = scale
            attachment.groupCos[group] = cos
            attachment.groupSin[group] = sin
            attachment.groupRestCenter[centerOffset] = restCx
            attachment.groupRestCenter[centerOffset + 1] = restCy
            attachment.groupRestCenter[centerOffset + 2] = restCz
            attachment.groupCurrentCenter[centerOffset] = currentCx
            attachment.groupCurrentCenter[centerOffset + 1] = currentCy
            attachment.groupCurrentCenter[centerOffset + 2] = currentCz
        }
    }

    private fun computeFaceAttachedExtraPosition(
        attachment: CanonicalExtraAttachment,
        extraIndex: Int,
        currentPositions: FloatArray,
        out: FloatArray,
        outOffset: Int,
    ) {
        val triOffset = extraIndex * 3
        val ia = attachment.faceTriangles[triOffset] * 3
        val ib = attachment.faceTriangles[triOffset + 1] * 3
        val ic = attachment.faceTriangles[triOffset + 2] * 3
        val wa = attachment.barycentric[triOffset]
        val wb = attachment.barycentric[triOffset + 1]
        val wc = attachment.barycentric[triOffset + 2]

        val surfaceX = currentPositions[ia] * wa + currentPositions[ib] * wb + currentPositions[ic] * wc
        val surfaceY = currentPositions[ia + 1] * wa + currentPositions[ib + 1] * wb + currentPositions[ic + 1] * wc
        val surfaceZ = currentPositions[ia + 2] * wa + currentPositions[ib + 2] * wb + currentPositions[ic + 2] * wc

        val abX = currentPositions[ib] - currentPositions[ia]
        val abY = currentPositions[ib + 1] - currentPositions[ia + 1]
        val abZ = currentPositions[ib + 2] - currentPositions[ia + 2]
        val acX = currentPositions[ic] - currentPositions[ia]
        val acY = currentPositions[ic + 1] - currentPositions[ia + 1]
        val acZ = currentPositions[ic + 2] - currentPositions[ia + 2]

        val abLen = sqrt(abX * abX + abY * abY + abZ * abZ)
        if (abLen <= EXTRA_RIGID_EPSILON) {
            writeFaceAttachedFallback(attachment, extraIndex, out, outOffset, surfaceX, surfaceY, surfaceZ)
            return
        }
        val xAxisX = abX / abLen
        val xAxisY = abY / abLen
        val xAxisZ = abZ / abLen

        var normalX = abY * acZ - abZ * acY
        var normalY = abZ * acX - abX * acZ
        var normalZ = abX * acY - abY * acX
        val normalLen = sqrt(normalX * normalX + normalY * normalY + normalZ * normalZ)
        if (normalLen <= EXTRA_RIGID_EPSILON) {
            writeFaceAttachedFallback(attachment, extraIndex, out, outOffset, surfaceX, surfaceY, surfaceZ)
            return
        }
        normalX /= normalLen
        normalY /= normalLen
        normalZ /= normalLen

        val yAxisX = normalY * xAxisZ - normalZ * xAxisY
        val yAxisY = normalZ * xAxisX - normalX * xAxisZ
        val yAxisZ = normalX * xAxisY - normalY * xAxisX
        val offsetX = attachment.restOffsets[triOffset]
        val offsetY = attachment.restOffsets[triOffset + 1]
        val offsetZ = attachment.restOffsets[triOffset + 2]

        out[outOffset] = surfaceX + xAxisX * offsetX + yAxisX * offsetY + normalX * offsetZ
        out[outOffset + 1] = surfaceY + xAxisY * offsetX + yAxisY * offsetY + normalY * offsetZ
        out[outOffset + 2] = surfaceZ + xAxisZ * offsetX + yAxisZ * offsetY + normalZ * offsetZ
    }

    private fun writeFaceAttachedFallback(
        attachment: CanonicalExtraAttachment,
        extraIndex: Int,
        out: FloatArray,
        outOffset: Int,
        surfaceX: Float,
        surfaceY: Float,
        surfaceZ: Float,
    ) {
        val offset = extraIndex * 3
        out[outOffset] = surfaceX + attachment.restOffsets[offset]
        out[outOffset + 1] = surfaceY + attachment.restOffsets[offset + 1]
        out[outOffset + 2] = surfaceZ + attachment.restOffsets[offset + 2]
    }

    private fun computeRigidGroupExtraPosition(
        attachment: CanonicalExtraAttachment,
        extraIndex: Int,
        out: FloatArray,
        outOffset: Int,
    ) {
        val group = attachment.groupIds[extraIndex].coerceIn(0, attachment.groupCount - 1)
        val centerOffset = group * 3
        val restOffset = extraIndex * 3
        val dx = attachment.restPositions[restOffset] - attachment.groupRestCenter[centerOffset]
        val dy = attachment.restPositions[restOffset + 1] - attachment.groupRestCenter[centerOffset + 1]
        val dz = attachment.restPositions[restOffset + 2] - attachment.groupRestCenter[centerOffset + 2]
        val scale = attachment.groupScale[group]
        val cos = attachment.groupCos[group]
        val sin = attachment.groupSin[group]
        out[outOffset] = attachment.groupCurrentCenter[centerOffset] + scale * (cos * dx - sin * dy)
        out[outOffset + 1] = attachment.groupCurrentCenter[centerOffset + 1] + scale * (sin * dx + cos * dy)
        out[outOffset + 2] = attachment.groupCurrentCenter[centerOffset + 2] + scale * dz
    }

    private fun computeBlendedExtraPosition(
        attachment: CanonicalExtraAttachment,
        extraIndex: Int,
        out: FloatArray,
        outOffset: Int,
    ) {
        computeFaceAttachedExtraPosition(attachment, extraIndex, out, attachment.faceScratch, 0)
        computeRigidGroupExtraPosition(attachment, extraIndex, attachment.rigidScratch, 0)
        val follow = attachment.followWeights[extraIndex].coerceIn(0f, 1f)
        val rigid = attachment.rigidScratch
        val face = attachment.faceScratch
        out[outOffset] = lerp(rigid[0], face[0], follow)
        out[outOffset + 1] = lerp(rigid[1], face[1], follow)
        out[outOffset + 2] = lerp(rigid[2], face[2], follow)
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
            val resource = buildUnlitTextureMaterialInstance(engine, filamatPath, jpgPath)
            canonicalMaterial = resource.material
            canonicalFaceTexture = resource.texture
            canonicalMaterialInstance = resource.instance
            return resource.instance
        } catch (e: Exception) {
            Log.e(TAG, "buildCanonicalMaterialInstance failed", e)
            return null
        }
    }

    private fun buildCanonicalExtraMaterialInstance(
        engine: Engine,
        filamatPath: String,
        jpgPath: String,
    ): MaterialInstance? {
        return try {
            val resource = buildUnlitTextureMaterialInstance(engine, filamatPath, jpgPath)
            canonicalExtraMaterial = resource.material
            canonicalExtraTexture = resource.texture
            canonicalExtraMaterialInstance = resource.instance
            resource.instance
        } catch (e: Exception) {
            Log.e(TAG, "buildCanonicalExtraMaterialInstance failed", e)
            null
        }
    }

    private data class TextureMaterialResource(
        val material: Material,
        val texture: Texture,
        val instance: MaterialInstance,
    )

    private fun buildUnlitTextureMaterialInstance(
        engine: Engine,
        filamatPath: String,
        jpgPath: String,
    ): TextureMaterialResource {
        val matBytes = File(filamatPath).readBytes()
        val matBuffer = ByteBuffer.allocateDirect(matBytes.size).apply {
            order(ByteOrder.nativeOrder())
            put(matBytes)
            rewind()
        }
        val material = Material.Builder()
            .payload(matBuffer, matBuffer.remaining())
            .build(engine)
        val texture = loadJpgAsTexture(engine, jpgPath)
            ?: throw RuntimeException("JPG 텍스처 로드 실패: $jpgPath")

        // [A안: 화질] mipmap + 이방성 필터링.
        //   * MinFilter.LINEAR_MIPMAP_LINEAR — 트라이리니어 필터링.
        //   * MagFilter.LINEAR — 확대 시 bilinear, 픽셀 단위 끊김 방지.
        //   * anisotropy 8.0 — 얼굴 회전/비스듬한 sampling 에서 선명도 보존.
        val mi = material.createInstance()
        mi.setParameter("baseColorMap", texture, buildCanonicalTextureSampler())
        return TextureMaterialResource(material, texture, mi)
    }

    private fun buildUnlitSolidColorMaterialInstance(
        engine: Engine,
        filamatPath: String,
        red: Int,
        green: Int,
        blue: Int,
    ): TextureMaterialResource {
        val matBytes = File(filamatPath).readBytes()
        val matBuffer = ByteBuffer.allocateDirect(matBytes.size).apply {
            order(ByteOrder.nativeOrder())
            put(matBytes)
            rewind()
        }
        val material = Material.Builder()
            .payload(matBuffer, matBuffer.remaining())
            .build(engine)
        val texture = buildSolidColorTexture(engine, red, green, blue)
        val mi = material.createInstance()
        mi.setParameter("baseColorMap", texture, buildMouthInteriorTextureSampler())
        return TextureMaterialResource(material, texture, mi)
    }

    private fun buildSolidColorTexture(
        engine: Engine,
        red: Int,
        green: Int,
        blue: Int,
    ): Texture {
        val bb = ByteBuffer.allocateDirect(4).order(ByteOrder.LITTLE_ENDIAN)
        bb.put(red.coerceIn(0, 255).toByte())
        bb.put(green.coerceIn(0, 255).toByte())
        bb.put(blue.coerceIn(0, 255).toByte())
        bb.put(0xFF.toByte())
        bb.rewind()
        val texture = Texture.Builder()
            .width(1)
            .height(1)
            .levels(1)
            .sampler(Texture.Sampler.SAMPLER_2D)
            .format(Texture.InternalFormat.RGBA8)
            .build(engine)
        val pbd = Texture.PixelBufferDescriptor(
            bb,
            Texture.Format.RGBA,
            Texture.Type.UBYTE,
        )
        texture.setImage(engine, 0, pbd)
        return texture
    }

    private fun buildCanonicalTextureSampler(): TextureSampler {
        val sampler = TextureSampler(
            TextureSampler.MinFilter.LINEAR_MIPMAP_LINEAR,
            TextureSampler.MagFilter.LINEAR,
            TextureSampler.WrapMode.CLAMP_TO_EDGE,
        )
        sampler.anisotropy = 8.0f
        return sampler
    }

    private fun buildMouthInteriorTextureSampler(): TextureSampler =
        TextureSampler(
            TextureSampler.MinFilter.LINEAR,
            TextureSampler.MagFilter.LINEAR,
            TextureSampler.WrapMode.CLAMP_TO_EDGE,
        )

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

            val bb = ByteBuffer.allocateDirect(w * h * 4).order(ByteOrder.LITTLE_ENDIAN)
            for (px in pixels) {
                val r = (px shr 16) and 0xFF
                val g = (px shr 8) and 0xFF
                val b = px and 0xFF
                bb.put(r.toByte())                         // R
                bb.put(g.toByte())                         // G
                bb.put(b.toByte())                         // B
                bb.put(0xFF.toByte())                    // A (JPG 무알파)
            }
            bb.rewind()

            // canonical unlit 경로는 post-processing 을 끄고 JPG 픽셀 색을 그대로
            // 보여주는 경로다. SRGB8_A8 로 올리면 sample 시 sRGB -> linear 변환이
            // 들어가지만, 이 경로에서는 최종 tone/gamma pass 가 없어 참조 JPG 보다
            // 어둡게 보일 수 있다. 그래서 decoded RGB bytes 를 RGBA8 로 그대로 올린다.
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
                .format(Texture.InternalFormat.RGBA8)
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

    private fun loadCanonicalExtraMeta(bundleDir: File): JSONObject {
        val metaFile = File(bundleDir, "mask.extra_meta.json")
        require(metaFile.isFile) { "mask.extra_meta.json missing: ${metaFile.absolutePath}" }
        val meta = JSONObject(metaFile.readText(Charsets.UTF_8))
        val mode = meta.optString("mode", ATTACHED_EXTRAS_PROFILE)
        require(mode == ATTACHED_EXTRAS_PROFILE) {
            "mask.extra_meta.json mode=$mode, expected=$ATTACHED_EXTRAS_PROFILE"
        }
        return meta
    }

    private fun validateMetaCount(meta: JSONObject, key: String, actual: Int) {
        if (!meta.has(key)) return
        val expected = meta.optInt(key, -1)
        require(expected == actual) {
            "mask.extra_meta.json $key mismatch: meta=$expected actual=$actual"
        }
    }

    private fun buildCanonicalWithExtraRestPositions(
        canonicalUvs: ByteBuffer,
        canonicalVertexCount: Int,
        extraRestPositions: FloatArray,
    ): FloatArray {
        val restPositions = FloatArray((canonicalVertexCount + extraRestPositions.size / 3) * 3)
        val uvFloats = canonicalUvs.duplicate().order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        for (i in 0 until canonicalVertexCount) {
            val u = uvFloats.get(i * 2)
            val v = uvFloats.get(i * 2 + 1)
            restPositions[i * 3] = (u * 2f - 1f) * COORD_SCALE_X
            restPositions[i * 3 + 1] = (v * 2f - 1f) * COORD_SCALE_Y
            restPositions[i * 3 + 2] = 0f
        }
        System.arraycopy(
            extraRestPositions,
            0,
            restPositions,
            canonicalVertexCount * 3,
            extraRestPositions.size,
        )
        canonicalUvs.rewind()
        return restPositions
    }

    private fun buildCombinedUvsBuffer(
        canonicalUvs: ByteBuffer,
        extraUvs: ByteBuffer,
    ): ByteBuffer {
        val canonicalCopy = canonicalUvs.duplicate().order(ByteOrder.LITTLE_ENDIAN)
        canonicalCopy.position(0)
        val extraCopy = extraUvs.duplicate().order(ByteOrder.LITTLE_ENDIAN)
        extraCopy.position(0)
        val combined = ByteBuffer.allocateDirect(canonicalCopy.remaining() + extraCopy.remaining())
            .order(ByteOrder.LITTLE_ENDIAN)
        combined.put(canonicalCopy)
        combined.put(extraCopy)
        combined.rewind()
        canonicalUvs.rewind()
        extraUvs.rewind()
        return combined
    }

    private fun buildIdentityTangentsBuffer(vertexCount: Int): ByteBuffer {
        val tangents = ByteBuffer.allocateDirect(vertexCount * 4 * 2)
            .order(ByteOrder.LITTLE_ENDIAN)
        repeat(vertexCount) {
            tangents.putShort(0)
            tangents.putShort(0)
            tangents.putShort(0)
            tangents.putShort(32767)
        }
        tangents.rewind()
        return tangents
    }

    private fun buildCombinedIndexBuffer(
        canonicalIndices: IntArray,
        extraIndices: IntArray,
        combinedVertexCount: Int,
    ): SourceIndexBufferData {
        val useUShort = combinedVertexCount <= 0xFFFF
        val bytesPerIndex = if (useUShort) 2 else 4
        val out = ByteBuffer.allocateDirect((canonicalIndices.size + extraIndices.size) * bytesPerIndex)
            .order(ByteOrder.LITTLE_ENDIAN)
        for (value in canonicalIndices) {
            if (useUShort) out.putShort(value.toShort()) else out.putInt(value)
        }
        for (value in extraIndices) {
            if (useUShort) out.putShort(value.toShort()) else out.putInt(value)
        }
        out.rewind()
        return SourceIndexBufferData(
            buffer = out,
            indexCount = canonicalIndices.size + extraIndices.size,
            indexType = if (useUShort) {
                IndexBuffer.Builder.IndexType.USHORT
            } else {
                IndexBuffer.Builder.IndexType.UINT
            },
        )
    }

    private fun filterSourceTextureExtraTriangles(
        extraIndices: IntArray,
        canonicalVertexCount: Int,
    ): IntArray {
        val filtered = IntArray(extraIndices.size)
        var write = 0
        var droppedTriangles = 0
        var offset = 0
        while (offset < extraIndices.size) {
            val a = extraIndices[offset]
            val b = extraIndices[offset + 1]
            val c = extraIndices[offset + 2]
            if (a >= canonicalVertexCount && b >= canonicalVertexCount && c >= canonicalVertexCount) {
                filtered[write] = a
                filtered[write + 1] = b
                filtered[write + 2] = c
                write += 3
            } else {
                droppedTriangles += 1
            }
            offset += 3
        }
        require(write > 0) {
            "mask.extra_indices.bin has no source-texture-safe triangles after canonical-index filtering"
        }
        if (droppedTriangles > 0) {
            Log.w(TAG, "attached extras dropped $droppedTriangles extra triangles " +
                "that touched canonical vertices; canonical vertices use mask.uvs.bin and cannot " +
                "sample mask.source_texture.jpg safely")
        }
        return if (write == extraIndices.size) extraIndices else filtered.copyOf(write)
    }

    private fun summarizeExtraModes(modes: ByteArray): String {
        var faceAttached = 0
        var rigid = 0
        var blended = 0
        for (mode in modes) {
            when (mode.toInt()) {
                EXTRA_MODE_FACE_ATTACHED -> faceAttached += 1
                EXTRA_MODE_RIGID_GROUP -> rigid += 1
                EXTRA_MODE_BLENDED -> blended += 1
            }
        }
        return "FACE_ATTACHED=$faceAttached,RIGID_GROUP=$rigid,BLENDED=$blended"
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

    private fun loadSourceIndexBufferBin(
        absolutePath: String,
        sourceVertexCount: Int,
    ): SourceIndexBufferData {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size % 4 == 0) {
            "source_indices.bin 크기가 uint32 의 배수가 아님: ${bytes.size}"
        }
        val indexCount = bytes.size / 4
        require(indexCount > 0 && indexCount % 3 == 0) {
            "source_indices.bin index count must be positive triangles: $indexCount"
        }

        val useUShort = sourceVertexCount <= 0xFFFF
        val out = ByteBuffer.allocateDirect(indexCount * if (useUShort) 2 else 4)
            .order(ByteOrder.LITTLE_ENDIAN)
        val input = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asIntBuffer()
        for (index in 0 until indexCount) {
            val value = input.get(index)
            require(value in 0 until sourceVertexCount) {
                "source_indices.bin index[$index]=$value out of source vertex range 0..${sourceVertexCount - 1}"
            }
            if (useUShort) {
                out.putShort(value.toShort())
            } else {
                out.putInt(value)
            }
        }
        out.rewind()
        return SourceIndexBufferData(
            buffer = out,
            indexCount = indexCount,
            indexType = if (useUShort) {
                IndexBuffer.Builder.IndexType.USHORT
            } else {
                IndexBuffer.Builder.IndexType.UINT
            },
        )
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

    private fun loadSourceUvsBin(
        absolutePath: String,
        expectedVertexCount: Int,
    ): ByteBuffer {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size == expectedVertexCount * 2 * 4) {
            "source_uvs.bin float2 개수 비정상: 기대 $expectedVertexCount, 실제 ${bytes.size / 8}"
        }
        return ByteBuffer.allocateDirect(bytes.size)
            .order(ByteOrder.LITTLE_ENDIAN)
            .also { it.put(bytes); it.rewind() }
    }

    private fun loadFloat2BufferBin(
        absolutePath: String,
        expectedVertexCount: Int,
        label: String,
    ): ByteBuffer {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size == expectedVertexCount * 2 * 4) {
            "$label float2 개수 비정상: 기대 $expectedVertexCount, 실제 ${bytes.size / 8}"
        }
        return ByteBuffer.allocateDirect(bytes.size)
            .order(ByteOrder.LITTLE_ENDIAN)
            .also { it.put(bytes); it.rewind() }
    }

    private fun loadExtraModesBin(
        absolutePath: String,
        expectedVertexCount: Int,
    ): ByteArray {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size == expectedVertexCount) {
            "mask.extra_modes.bin 개수 비정상: 기대 $expectedVertexCount, 실제 ${bytes.size}"
        }
        for (index in bytes.indices) {
            val mode = bytes[index].toInt()
            require(mode == EXTRA_MODE_FACE_ATTACHED ||
                mode == EXTRA_MODE_RIGID_GROUP ||
                mode == EXTRA_MODE_BLENDED
            ) {
                "mask.extra_modes.bin mode[$index]=$mode is invalid"
            }
        }
        return bytes
    }

    private fun loadSourceTangentsBin(
        absolutePath: String,
        expectedVertexCount: Int,
    ): ByteBuffer {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size == expectedVertexCount * 4 * 2) {
            "source_tangents.bin SHORT4 개수 비정상: 기대 $expectedVertexCount, 실제 ${bytes.size / 8}"
        }
        return ByteBuffer.allocateDirect(bytes.size)
            .order(ByteOrder.LITTLE_ENDIAN)
            .also { it.put(bytes); it.rewind() }
    }

    private fun duplicateDirectBuffer(source: ByteBuffer): ByteBuffer {
        val duplicate = source.duplicate()
        duplicate.position(0)
        val copy = ByteBuffer.allocateDirect(duplicate.remaining())
            .order(ByteOrder.LITTLE_ENDIAN)
        copy.put(duplicate)
        copy.rewind()
        source.rewind()
        return copy
    }

    private fun buildSourceDefaultColorBuffer(vertexCount: Int): ByteBuffer {
        val colors = ByteBuffer.allocateDirect(vertexCount * 4)
            .order(ByteOrder.LITTLE_ENDIAN)
        repeat(vertexCount) {
            colors.put(255.toByte())
            colors.put(255.toByte())
            colors.put(255.toByte())
            colors.put(255.toByte())
        }
        colors.rewind()
        return colors
    }

    private fun sourceBoundsBox(basePositions: FloatArray): Box {
        require(basePositions.size >= 3 && basePositions.size % 3 == 0) {
            "source base positions must contain float3 records"
        }
        var minX = Float.POSITIVE_INFINITY
        var minY = Float.POSITIVE_INFINITY
        var minZ = Float.POSITIVE_INFINITY
        var maxX = Float.NEGATIVE_INFINITY
        var maxY = Float.NEGATIVE_INFINITY
        var maxZ = Float.NEGATIVE_INFINITY
        var index = 0
        while (index < basePositions.size) {
            val x = basePositions[index]
            val y = basePositions[index + 1]
            val z = basePositions[index + 2]
            minX = minOf(minX, x)
            minY = minOf(minY, y)
            minZ = minOf(minZ, z)
            maxX = maxOf(maxX, x)
            maxY = maxOf(maxY, y)
            maxZ = maxOf(maxZ, z)
            index += 3
        }
        val padding = 0.08f
        return Box(
            (minX + maxX) * 0.5f,
            (minY + maxY) * 0.5f,
            (minZ + maxZ) * 0.5f,
            maxOf((maxX - minX) * 0.5f + padding, 0.01f),
            maxOf((maxY - minY) * 0.5f + padding, 0.01f),
            maxOf((maxZ - minZ) * 0.5f + padding, 0.01f),
        )
    }

    private fun loadFloatArrayBin(
        absolutePath: String,
        expectedFloats: Int,
        label: String,
    ): FloatArray {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size % 4 == 0) {
            "$label byte size must be divisible by float32 size: ${bytes.size}"
        }
        require(expectedFloats < 0 || bytes.size == expectedFloats * 4) {
            "$label float32 개수 비정상: 기대 $expectedFloats, 실제 ${bytes.size / 4}"
        }
        val floatBuffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        return FloatArray(bytes.size / 4) { index -> floatBuffer.get(index) }
    }

    private fun loadUIntArrayBin(
        absolutePath: String,
        expectedCount: Int,
        maxExclusive: Int,
        label: String,
        requireUnique: Boolean,
    ): IntArray {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size == expectedCount * 4) {
            "$label uint32 개수 비정상: 기대 $expectedCount, 실제 ${bytes.size / 4}"
        }
        val intBuffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asIntBuffer()
        val values = IntArray(expectedCount)
        val seen = if (requireUnique) BooleanArray(maxExclusive) else null
        for (index in 0 until expectedCount) {
            val value = intBuffer.get(index)
            require(value in 0 until maxExclusive) {
                "$label index[$index]=$value out of source vertex range 0..${maxExclusive - 1}"
            }
            if (seen != null) {
                require(!seen[value]) { "$label contains duplicate source vertex $value" }
                seen[value] = true
            }
            values[index] = value
        }
        return values
    }

    private fun loadUIntArrayBinUnbounded(
        absolutePath: String,
        expectedCount: Int,
        label: String,
    ): IntArray {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size % 4 == 0) {
            "$label byte size must be divisible by uint32 size: ${bytes.size}"
        }
        require(expectedCount < 0 || bytes.size == expectedCount * 4) {
            "$label uint32 개수 비정상: 기대 $expectedCount, 실제 ${bytes.size / 4}"
        }
        val intBuffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asIntBuffer()
        return IntArray(bytes.size / 4) { index ->
            val value = intBuffer.get(index)
            require(value >= 0) { "$label index[$index] is negative after uint32 read: $value" }
            value
        }
    }

    private fun loadSparseVertexOffsetsBin(
        absolutePath: String,
        sourceVertexCount: Int,
    ): IntArray {
        val expectedCount = sourceVertexCount + 1
        val bytes = File(absolutePath).readBytes()
        require(bytes.size == expectedCount * 4) {
            "mask.sparse_vertex_offsets.bin uint32 개수 비정상: 기대 $expectedCount, 실제 ${bytes.size / 4}"
        }
        val intBuffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asIntBuffer()
        val values = IntArray(expectedCount)
        var previous = 0
        for (index in 0 until expectedCount) {
            val value = intBuffer.get(index)
            require(index != 0 || value == 0) {
                "mask.sparse_vertex_offsets.bin first offset must be 0"
            }
            require(value >= previous) {
                "mask.sparse_vertex_offsets.bin must be monotonic at $index: $value < $previous"
            }
            values[index] = value
            previous = value
        }
        return values
    }

    fun updateLandmarks(result: FaceLandmarkerResult) {
        latestLandmarkViewportTransform.set(LandmarkViewportTransform.IDENTITY)
        latestLandmarkFrameGeometry.set(LandmarkFrameGeometry.EMPTY)
        latestResult.set(result)
    }

    internal fun getRecordingStateSnapshot(): RecordingStateSnapshot {
        val viewportTransform = latestLandmarkViewportTransform.get()
        val frameGeometry = latestLandmarkFrameGeometry.get()
        val loadState = currentLoadState
        val facePatchGeometry = if (loadState == LoadState.LOADED) {
            buildRecordingFacePatchGeometrySnapshot()
        } else {
            null
        }
        return RecordingStateSnapshot(
            latestFaceResult = latestResult.get(),
            viewportTransform = LandmarkViewportSnapshot(
                xScale = viewportTransform.xScale,
                xOffset = viewportTransform.xOffset,
                yScale = viewportTransform.yScale,
                yOffset = viewportTransform.yOffset,
                zScale = viewportTransform.zScale,
            ),
            analysisImageWidth = frameGeometry.imageWidth,
            analysisImageHeight = frameGeometry.imageHeight,
            analysisToSensorTransform = frameGeometry.analysisToSensorTransform?.let(::AndroidMatrix),
            previewViewportWidth = frameGeometry.viewportWidth,
            previewViewportHeight = frameGeometry.viewportHeight,
            facePatchGeometry = facePatchGeometry,
            mouthInteriorOverlayEnabled = shouldUseMouthInteriorOverlay(),
            isMaskLoaded = loadState == LoadState.LOADED,
            loadState = loadState,
            maskId = currentMaskId,
        )
    }

    private fun buildRecordingFacePatchGeometrySnapshot(): FacePatchGeometrySnapshot? {
        if (!canonicalReady || !canonicalVisible) return null
        val totalVerts = canonicalTotalVertCount
        val positions = canonicalPositionsArray ?: return null
        if (totalVerts <= 0 || positions.size < totalVerts * 3) return null

        val deltaX = facePatchPredictionSmoothedDeltaX
        val deltaY = facePatchPredictionSmoothedDeltaY
        val clipPositions = FloatArray(totalVerts * 2)
        var src = 0
        var dst = 0
        repeat(totalVerts) {
            clipPositions[dst++] = (positions[src] + deltaX) / COORD_SCALE_X
            clipPositions[dst++] = (positions[src + 1] + deltaY) / COORD_SCALE_Y
            src += 3
        }
        return FacePatchGeometrySnapshot(
            clipPositions = clipPositions,
            vertexCount = totalVerts,
        )
    }

    fun updateLandmarks(
        result: FaceLandmarkerResult,
        imageWidth: Int,
        imageHeight: Int,
        viewportWidth: Int,
        viewportHeight: Int,
        sensorToAnalysisTransform: AndroidMatrix? = null,
    ) {
        val transform = buildLandmarkViewportTransform(
            imageWidth = imageWidth,
            imageHeight = imageHeight,
            viewportWidth = viewportWidth,
            viewportHeight = viewportHeight,
        )
        val analysisToSensorTransform = sensorToAnalysisTransform?.let { sensorToAnalysis ->
            AndroidMatrix().takeIf { sensorToAnalysis.invert(it) }
        }
        latestLandmarkViewportTransform.set(transform)
        latestLandmarkFrameGeometry.set(
            LandmarkFrameGeometry(
                imageWidth = imageWidth,
                imageHeight = imageHeight,
                viewportWidth = viewportWidth,
                viewportHeight = viewportHeight,
                analysisToSensorTransform = analysisToSensorTransform,
            )
        )
        maybeLogLandmarkViewportTransform(transform, imageWidth, imageHeight, viewportWidth, viewportHeight)
        latestResult.set(result)
    }

    private fun buildLandmarkViewportTransform(
        imageWidth: Int,
        imageHeight: Int,
        viewportWidth: Int,
        viewportHeight: Int,
    ): LandmarkViewportTransform {
        if (imageWidth <= 0 || imageHeight <= 0 || viewportWidth <= 0 || viewportHeight <= 0) {
            return LandmarkViewportTransform.IDENTITY
        }
        val fillCenterScale = maxOf(
            viewportWidth.toFloat() / imageWidth.toFloat(),
            viewportHeight.toFloat() / imageHeight.toFloat(),
        )
        val contentWidth = imageWidth.toFloat() * fillCenterScale
        val contentHeight = imageHeight.toFloat() * fillCenterScale
        return LandmarkViewportTransform(
            xScale = contentWidth / viewportWidth.toFloat(),
            xOffset = (viewportWidth.toFloat() - contentWidth) * 0.5f / viewportWidth.toFloat(),
            yScale = contentHeight / viewportHeight.toFloat(),
            yOffset = (viewportHeight.toFloat() - contentHeight) * 0.5f / viewportHeight.toFloat(),
            zScale = contentWidth / viewportWidth.toFloat(),
        )
    }

    private fun maybeLogLandmarkViewportTransform(
        transform: LandmarkViewportTransform,
        imageWidth: Int,
        imageHeight: Int,
        viewportWidth: Int,
        viewportHeight: Int,
    ) {
        val nowMs = SystemClock.uptimeMillis()
        if (nowMs - lastLandmarkViewportTransformLogUptimeMs < LANDMARK_VIEWPORT_TRANSFORM_LOG_INTERVAL_MS) {
            return
        }
        lastLandmarkViewportTransformLogUptimeMs = nowMs
        Log.i(
            TAG,
            "Landmark viewport transform image=${imageWidth}x$imageHeight " +
                "viewport=${viewportWidth}x$viewportHeight fillCenter " +
                "xScale=${String.format("%.4f", transform.xScale)} " +
                "xOffset=${String.format("%.4f", transform.xOffset)} " +
                "yScale=${String.format("%.4f", transform.yScale)} " +
                "yOffset=${String.format("%.4f", transform.yOffset)}",
        )
    }

    fun clearLandmarks() {
        setPrivacyCoverRequired(true)
        latestResult.set(null)
        latestLocalLandmarkFrame.set(null)
        latestLandmarkViewportTransform.set(LandmarkViewportTransform.IDENTITY)
        expressionCalibrator.reset()
        engineFaceLostPolicy.reset()
        proxyFaceLostPolicy.reset()
        hybridProxyFaceLostPolicy.reset()
        facePatchOnlyFaceLostPolicy.reset()
        localAttachmentFaceLostPolicy.reset()
        resetLocalLandmarkDeltaBaseline()
        faceVisibility = FaceTrackingVisibility.HIDDEN
        rawScaleBaseline = null
        smoothedLiveScale = 1f
        smoothedProxyRootScale = 1f
        lastCanonicalUploadTimestampMs = Long.MIN_VALUE
        lastMorphApplyTimestampMs = Long.MIN_VALUE
        resetFacePatchPrediction()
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
        lastFacePatchTimingLogUptimeMs = 0L
        lastFacePatchPredictionLogUptimeMs = 0L
        loggedFirstProxyAttachmentPose = false
        if (canTouchFilamentNative()) {
            setModelVisible(false)
            setLegacyCanonicalVisible(false)
            setMouthInteriorVisible(false)
        } else {
            modelVisible = false
            canonicalVisible = false
            mouthInteriorVisible = false
        }
    }

    private fun releaseMouthInteriorOverlay(engine: Engine?, touchNative: Boolean) {
        if (touchNative && mouthInteriorRenderableEntity != 0) {
            try { modelViewer?.scene?.removeEntity(mouthInteriorRenderableEntity) } catch (t: Throwable) {
                Log.w(TAG, "remove mouth interior renderable failed", t)
            }
            try { engine?.destroyEntity(mouthInteriorRenderableEntity) } catch (t: Throwable) {
                Log.w(TAG, "destroy mouth interior entity failed", t)
            }
        }
        if (touchNative) mouthInteriorVB?.let { vb ->
            try { engine?.destroyVertexBuffer(vb) } catch (t: Throwable) {
                Log.w(TAG, "destroy mouth interior vertex buffer failed", t)
            }
        }
        if (touchNative) mouthInteriorIB?.let { ib ->
            try { engine?.destroyIndexBuffer(ib) } catch (t: Throwable) {
                Log.w(TAG, "destroy mouth interior index buffer failed", t)
            }
        }
        if (touchNative) mouthInteriorTexture?.let { texture ->
            try { engine?.destroyTexture(texture) } catch (t: Throwable) {
                Log.w(TAG, "destroy mouth interior texture failed", t)
            }
        }
        if (touchNative) mouthInteriorMaterialInstance?.let { mi ->
            try { engine?.destroyMaterialInstance(mi) } catch (t: Throwable) {
                Log.w(TAG, "destroy mouth interior material instance failed", t)
            }
        }
        if (touchNative) mouthInteriorMaterial?.let { material ->
            try { engine?.destroyMaterial(material) } catch (t: Throwable) {
                Log.w(TAG, "destroy mouth interior material failed", t)
            }
        }
        mouthInteriorVB = null
        mouthInteriorIB = null
        mouthInteriorPositions = null
        mouthInteriorPositionsFloat = null
        mouthInteriorPositionsArray = null
        mouthInteriorRenderableEntity = 0
        mouthInteriorVisible = false
        mouthInteriorTexture = null
        mouthInteriorMaterialInstance = null
        mouthInteriorMaterial = null
    }

    private fun releaseCurrentMask(touchNative: Boolean = canTouchFilamentNative()) {
        val engine = try { modelViewer?.engine } catch (_: Throwable) { null }

        releaseMouthInteriorOverlay(engine, touchNative)

        if (touchNative && canonicalOwnsRenderableEntity && canonicalRenderableEntity != 0) {
            try { modelViewer?.scene?.removeEntity(canonicalRenderableEntity) } catch (t: Throwable) {
                Log.w(TAG, "remove canonical renderable failed", t)
            }
            try { engine?.destroyEntity(canonicalRenderableEntity) } catch (t: Throwable) {
                Log.w(TAG, "destroy canonical entity failed", t)
            }
        }

        if (touchNative) canonicalVB?.let { vb ->
            try { engine?.destroyVertexBuffer(vb) } catch (t: Throwable) {
                Log.w(TAG, "destroyVertexBuffer failed", t)
            }
        }
        if (touchNative) canonicalIB?.let { ib ->
            try { engine?.destroyIndexBuffer(ib) } catch (t: Throwable) {
                Log.w(TAG, "destroyIndexBuffer failed", t)
            }
        }
        if (touchNative) canonicalFaceTexture?.let { tex ->
            try { engine?.destroyTexture(tex) } catch (t: Throwable) {
                Log.w(TAG, "destroyTexture failed", t)
            }
        }
        if (touchNative) canonicalMaterialInstance?.let { mi ->
            try { engine?.destroyMaterialInstance(mi) } catch (t: Throwable) {
                Log.w(TAG, "destroyMaterialInstance failed", t)
            }
        }
        if (touchNative) canonicalMaterial?.let { mat ->
            try { engine?.destroyMaterial(mat) } catch (t: Throwable) {
                Log.w(TAG, "destroyMaterial failed", t)
            }
        }
        if (touchNative) canonicalExtraTexture?.let { tex ->
            try { engine?.destroyTexture(tex) } catch (t: Throwable) {
                Log.w(TAG, "destroy extra texture failed", t)
            }
        }
        if (touchNative) canonicalExtraMaterialInstance?.let { mi ->
            try { engine?.destroyMaterialInstance(mi) } catch (t: Throwable) {
                Log.w(TAG, "destroy extra material instance failed", t)
            }
        }
        if (touchNative) canonicalExtraMaterial?.let { mat ->
            try { engine?.destroyMaterial(mat) } catch (t: Throwable) {
                Log.w(TAG, "destroy extra material failed", t)
            }
        }

        canonicalVB = null
        canonicalIB = null
        canonicalPositions = null
        canonicalPositionsFloat = null
        canonicalPositionsArray = null
        canonicalBasePositionsArray = null
        canonicalDeformWeights = null
        canonicalParentA = null
        canonicalParentB = null
        canonicalRestPositionsArray = null
        attachedExtras = null
        landmarkToSourceVertex = null
        sparseVertexOffsets = null
        sparseLandmarkIndices = null
        sparseLandmarkWeights = null
        landmarkCurrentLocal = null
        landmarkNeutralLocal = null
        landmarkBaselineFrameCount = 0
        latestLocalLandmarkFrame.set(null)
        latestResult.set(null)
        latestLandmarkViewportTransform.set(LandmarkViewportTransform.IDENTITY)
        lastLandmarkViewportTransformLogUptimeMs = 0L
        pendingSourceLandmarkDeltaBundleDir = null
        pendingSourceLandmarkDeltaLogged = false
        lastSourceGeometryPendingLogUptimeMs = 0L
        sourceLandmarkDeltaInstallFailed = false
        canonicalTotalVertCount = 0
        canonicalIndexCount = 0
        canonicalRenderableEntity = 0
        canonicalVisible = true
        canonicalOwnsRenderableEntity = false
        canonicalFaceTexture = null
        canonicalFacePatchViews = emptyMap()
        activeCanonicalFacePatchViewId = null
        canonicalMaterialInstance = null
        canonicalMaterial = null
        canonicalExtraTexture = null
        canonicalExtraMaterialInstance = null
        canonicalExtraMaterial = null
        canonicalReady = false
        legacyCanonicalMode = false
        hybridCanonicalOuterMode = false
        hybridCanonicalOuterFitAnchors = null
        hybridCanonicalLastGoodFitUptimeMs = Long.MIN_VALUE
        hybridCanonicalLastGoodFitReady = false
        lastHybridCanonicalFitLogUptimeMs = 0L
        canonicalWithAttachedExtrasMode = false
        localLandmarkDeltaMode = false
        sourceLandmarkSparseMode = false
        currentLoadState = LoadState.IDLE
        currentMaskId = "unknown"
        currentMaskProfile = "unknown"
        currentMorphQuality = "unknown"
        currentShapePreserving = false
        bindCalibrationMatrix = PoseMatrix4.identity()
        modelRootEntity = 0
        modelRenderableEntities = intArrayOf()
        modelRenderableBindings = emptyList()
        modelVisible = true
        engineFaceLostPolicy.reset()
        proxyFaceLostPolicy.reset()
        hybridProxyFaceLostPolicy.reset()
        facePatchOnlyFaceLostPolicy.reset()
        localAttachmentFaceLostPolicy.reset()
        faceVisibility = FaceTrackingVisibility.HIDDEN
        lastMorphTimingLogUptimeMs = 0L
        lastMorphBaselineLogUptimeMs = 0L
        lastProxyAttachmentLogUptimeMs = 0L
        lastFacePatchTimingLogUptimeMs = 0L
        lastFacePatchPredictionLogUptimeMs = 0L
        lastCanonicalUploadTimestampMs = Long.MIN_VALUE
        lastMorphApplyTimestampMs = Long.MIN_VALUE
        resetFacePatchPrediction()
        cachedProxyPoseTimestampMs = Long.MIN_VALUE
        cachedProxyPose = null
        loggedFirstProxyAttachmentPose = false
        modelRootTransformMissingLogged = false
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

        if (touchNative) try {
            if (modelViewer?.asset != null) {
                modelViewer?.destroyModel()
            }
        } catch (t: Throwable) {
            Log.w(TAG, "destroyModel failed", t)
        }
    }

    fun destroy() {
        if (destroyed) return
        destroyed = true

        // 각 단계를 독립 try-catch 로 감싸 — Engine 이 외부에서 이미 파괴된 케이스
        // (PlatformView dispose 와 Filament 자체 정리가 race) 에서도 모든 단계가
        // 시도되도록. IllegalStateException("Calling method on destroyed Engine") 무시.
        removeFrameCallbackIfPosted()
        try { surfaceView.removeOnAttachStateChangeListener(surfaceAttachListener) } catch (_: Throwable) { }

        val touchNative = canTouchFilamentNative(ignoreDestroyed = true)

        releaseCurrentMask(touchNative = touchNative)
        destroyArOverlayKeyLight(touchNative = touchNative)
        modelViewer = null
    }

    private fun destroyArOverlayKeyLight(touchNative: Boolean) {
        val entity = overlayLightEntity
        if (touchNative) {
            val mv = modelViewer
            val engine = try { mv?.engine } catch (_: Throwable) { null }
            overlayIndirectLight?.let { indirect ->
                try { mv?.scene?.indirectLight = null } catch (t: Throwable) {
                    Log.w(TAG, "clear AR overlay indirect light failed", t)
                }
                try { engine?.destroyIndirectLight(indirect) } catch (t: Throwable) {
                    Log.w(TAG, "destroy AR overlay indirect light failed", t)
                }
            }
            if (entity != 0) {
                try { mv?.scene?.removeEntity(entity) } catch (t: Throwable) {
                    Log.w(TAG, "remove AR overlay key light failed", t)
                }
                try { engine?.lightManager?.destroy(entity) } catch (t: Throwable) {
                    Log.w(TAG, "destroy AR overlay key light failed", t)
                }
                try { engine?.destroyEntity(entity) } catch (t: Throwable) {
                    Log.w(TAG, "destroy AR overlay key light entity failed", t)
                }
            }
        }
        overlayLightEntity = 0
        overlayIndirectLight = null
    }

    private fun postFrameCallbackIfNeeded() {
        if (destroyed || frameCallbackPosted) return
        try {
            choreographer.postFrameCallback(frameCallback)
            frameCallbackPosted = true
        } catch (t: Throwable) {
            Log.w(TAG, "postFrameCallback failed", t)
        }
    }

    private fun removeFrameCallbackIfPosted() {
        try {
            choreographer.removeFrameCallback(frameCallback)
        } catch (t: Throwable) {
            Log.w(TAG, "removeFrameCallback failed", t)
        } finally {
            frameCallbackPosted = false
        }
    }

    private fun canTouchFilamentNative(ignoreDestroyed: Boolean = false): Boolean {
        if (!ignoreDestroyed && destroyed) return false
        if (nativeSurfaceDetached) return false
        if (!surfaceView.isAttachedToWindow) return false
        if (!surfaceView.holder.surface.isValid) return false
        return modelViewer != null
    }

    companion object {
        private const val TAG = "MaskFilamentRenderer"

        // MediaPipe FaceMesh 의 canonical face vertex 개수 — base verts.
        // Tasks API 의 face_landmarker.task 는 478 (468 face + 10 iris) 반환 →
        // canonical 토폴로지엔 첫 468 만 사용. iris 는 별도 anchor 라 무시.
        // 베이크 시점 1차 midpoint subdivision 후 총 verts 는 약 1,833 (468 + ~1,365)
        // — 정확한 수는 런타임에서 uvs.bin 의 길이로부터 결정 (canonicalTotalVertCount).
        const val BASE_VERT_COUNT = 468

        // canonical overlay 의 working-space 반폭/반높이.
        // configureFrameCamera() 가 같은 값으로 orthographic projection 을 잡기 때문에
        // MediaPipe normalized landmark 0..1 이 화면 normalized 좌표에 선형 대응된다.
        private const val COORD_SCALE_X: Float = 0.4f
        private const val COORD_SCALE_Y: Float = 0.45f
        private const val CANONICAL_ORTHO_NEAR: Float = 0.01f
        private const val CANONICAL_ORTHO_FAR: Float = 10f
        private const val OVERLAY_KEY_LIGHT_INTENSITY_LUX: Float = 45_000f
        private const val OVERLAY_AMBIENT_LIGHT_INTENSITY: Float = 18_000f
        private const val PBR_CAMERA_APERTURE: Float = 16f
        private const val PBR_CAMERA_SHUTTER_SPEED_SECONDS: Float = 1f / 125f
        private const val PBR_CAMERA_SENSITIVITY: Float = 100f
        private const val SOURCE_RESOURCE_READY_PROGRESS: Float = 0.999f
        private const val SOURCE_GEOMETRY_PENDING_LOG_INTERVAL_MS: Long = 1_000L
        private const val LANDMARK_VIEWPORT_TRANSFORM_LOG_INTERVAL_MS: Long = 2_000L
        private const val FACE_LOST_HOLD_MS: Long = 220L
        private const val MORPH_TIMING_LOG_INTERVAL_MS: Long = 1_000L
        private const val PROXY_ATTACHMENT_LOG_INTERVAL_MS: Long = 1_000L
        private const val HYBRID_CANONICAL_FIT_LOG_INTERVAL_MS: Long = 1_000L
        private const val HYBRID_CANONICAL_FIT_HOLD_MS: Long = 120L
        private const val HYBRID_CANONICAL_FIT_MIN_ANCHORS: Int = 2
        private const val HYBRID_CANONICAL_FIT_EPSILON: Float = 0.000001f
        private const val HYBRID_CANONICAL_FIT_MIN_SCALE: Float = 0.001f
        private const val HYBRID_CANONICAL_FIT_MAX_SCALE: Float = 100f
        private const val HYBRID_CANONICAL_FIT_MAX_ANISOTROPY: Float = 1.35f
        private const val HYBRID_CANONICAL_FIT_MAX_RESIDUAL_MEAN: Float = 0.08f
        private const val HYBRID_CANONICAL_FIT_MAX_RESIDUAL_MAX: Float = 0.18f
        private const val HYBRID_CANONICAL_FIT_SOURCE_MARKER = "source_face_patch_surface"
        private const val HYBRID_CANONICAL_CONTOUR_ANCHOR_PATH =
            "hybridCanonicalOuterRig.facePatchFrame.outerContourSourceLocal"
        private const val HYBRID_CANONICAL_FIT_ANCHOR_PATH =
            "hybridCanonicalOuterRig.fitAnchors.sourcePointLocal"
        private val HYBRID_CANONICAL_FIT_INVALID_PROVENANCE_MARKERS = arrayOf(
            "canonical_proxy",
            "canonical_face_patch_rest_proxy",
            "canonical_overlay_rest_plane",
        )
        private const val RED_HAIR_MASK_ID = "red_hair"
        private const val RED_HAIR_HYBRID_MORPH_QUALITY = "tripo_full_rigid_canonical_face_overlay_v1"
        private const val FACE_PATCH_ONLY_POLICY = "face_patch_only"
        private const val FACE_PATCH_VIEW_FRONT = "front"
        private const val FACE_PATCH_VIEW_LEFT30 = "left30"
        private const val FACE_PATCH_VIEW_RIGHT30 = "right30"
        private const val FACE_PATCH_VIEW_YAW_THRESHOLD_DEGREES = 15f
        private const val FACE_PATCH_PREDICTION_HORIZON_MS: Long = 28L
        private const val FACE_PATCH_PREDICTION_HARD_MAX_MS: Long = 66L
        private const val FACE_PATCH_PREDICTION_RESET_GAP_MS: Long = 100L
        private const val FACE_PATCH_PREDICTION_CLAMP_FRACTION: Float = 0.06f
        private const val FACE_PATCH_PREDICTION_DEADBAND_FRACTION: Float = 0.015f
        private const val FACE_PATCH_PREDICTION_SMOOTHING_ALPHA: Float = 0.35f
        private const val FACE_PATCH_PREDICTION_VELOCITY_SPIKE_FRACTION: Float = 0.12f
        private const val FACE_PATCH_PREDICTION_FACE_WIDTH_JUMP_FRACTION: Float = 0.10f
        private const val FACE_PATCH_PREDICTION_LOG_INTERVAL_MS: Long = 2_000L
        private const val FACE_PATCH_PREDICTION_MIN_FACE_WIDTH: Float = 0.0001f
        private const val FACE_PATCH_PREDICTION_LEFT_INDEX: Int = 234
        private const val FACE_PATCH_PREDICTION_RIGHT_INDEX: Int = 454
        private val FACE_PATCH_PREDICTION_ANCHOR_INDICES = intArrayOf(
            10,
            33,
            152,
            FACE_PATCH_PREDICTION_LEFT_INDEX,
            263,
            FACE_PATCH_PREDICTION_RIGHT_INDEX,
        )
        private const val HYBRID_CANONICAL_OUTER_PROFILE = "hybrid_canonical_outer"
        private const val HYBRID_CANONICAL_OVERLAY_PROFILE = "hybrid_canonical_overlay"
        private const val ATTACHED_EXTRAS_PROFILE = "attached_extras"
        private const val LEGACY_CANONICAL_ONLY_PROFILE = "legacy_canonical_only"
        private val HYBRID_CANONICAL_OVERLAY_PROFILES = setOf(
            HYBRID_CANONICAL_OVERLAY_PROFILE,
            HYBRID_CANONICAL_OUTER_PROFILE,
        )
        private val LEGACY_CANONICAL_PROFILES = setOf(
            "legacy",
            "canonical_recovery",
            LEGACY_CANONICAL_ONLY_PROFILE,
        )
        private const val EXTRA_MODE_FACE_ATTACHED: Int = 0
        private const val EXTRA_MODE_RIGID_GROUP: Int = 1
        private const val EXTRA_MODE_BLENDED: Int = 2
        private const val MAX_CANONICAL_EXTRA_GROUPS: Int = 512
        private const val EXTRA_RIGID_EPSILON: Float = 0.000001f
        private const val EXTRA_RIGID_LEFT_ANCHOR: Int = 234
        private const val EXTRA_RIGID_RIGHT_ANCHOR: Int = 454
        private val EXTRA_RIGID_ANCHOR_INDICES = intArrayOf(
            10,
            33,
            61,
            152,
            EXTRA_RIGID_LEFT_ANCHOR,
            263,
            291,
            EXTRA_RIGID_RIGHT_ANCHOR,
        )
        private val STATIC_ROOT_SCALE = PoseVector3.ONE
        private const val LIVE_SCALE_MIN: Float = 0.85f
        private const val LIVE_SCALE_MAX: Float = 1.15f
        private const val LIVE_SCALE_EMA_ALPHA: Float = 0.08f
        private const val PROXY_ROOT_SCALE_EMA_ALPHA: Float = 0.18f
        private const val HYBRID_PROXY_ROOT_SCALE_EMA_ALPHA: Float = 0.35f
        private const val FACE_RESULT_STALE_MS: Long = 900L
        private const val FACE_PATCH_TIMING_LOG_INTERVAL_MS: Long = 2_000L
        private const val CANONICAL_OVERLAY_PRIORITY: Int = 6
        private const val MOUTH_INTERIOR_PRIORITY: Int = 7
        private const val MOUTH_INTERIOR_VERTEX_COUNT: Int = 21
        private const val MOUTH_INTERIOR_INDEX_COUNT: Int = 60
        private const val MOUTH_INTERIOR_UPPER_LIP_INDEX: Int = 13
        private const val MOUTH_INTERIOR_LOWER_LIP_INDEX: Int = 14
        private const val MOUTH_INTERIOR_LEFT_INDEX: Int = 78
        private const val MOUTH_INTERIOR_RIGHT_INDEX: Int = 308
        private const val MOUTH_INTERIOR_SHOW_OPEN_RATIO: Float = 0.06f
        private const val MOUTH_INTERIOR_HIDE_OPEN_RATIO: Float = 0.04f
        private const val MOUTH_INTERIOR_MIN_WIDTH: Float = 0.0001f
        private const val MOUTH_INTERIOR_RING_EXPAND: Float = 1.08f
        private const val MOUTH_INTERIOR_Z_BIAS: Float = 0.004f
        private const val MOUTH_INTERIOR_COLOR_R: Int = 18
        private const val MOUTH_INTERIOR_COLOR_G: Int = 12
        private const val MOUTH_INTERIOR_COLOR_B: Int = 10
        private val MOUTH_INTERIOR_RING_INDICES = intArrayOf(
            78, 191, 80, 81, 82, 13, 312, 311, 310, 415,
            308, 324, 318, 402, 317, 14, 87, 178, 88, 95,
        )
        private const val PROXY_SCALE_MOTION_NORMALIZER: Float = 0.08f
        private const val MORPH_NONZERO_EPSILON: Float = 0.001f
        private const val LOCAL_LANDMARK_DELTA_BASELINE_FRAMES: Int = 8
        private const val LOCAL_LANDMARK_DELTA_BASELINE_EMA_ALPHA: Float = 0.35f
        private const val LOCAL_LANDMARK_DELTA_REGION_SCALE: Float = 1.0f
        private const val LOCAL_LANDMARK_DELTA_MAX_VERTEX_DELTA: Float = 0.08f
        private const val LOCAL_LANDMARK_NORMALIZED_MIN: Float = -0.5f
        private const val LOCAL_LANDMARK_NORMALIZED_MAX: Float = 1.5f
        private const val LOCAL_LANDMARK_Z_ABS_MAX: Float = 2.0f
        private const val LOCAL_LANDMARK_REJECT_LOG_INTERVAL_MS: Long = 1_000L
        private const val SOFT_RECALIBRATION_FRAMES: Int = 15
        private const val SOFT_RECALIBRATION_ALPHA: Float = 0.15f
        private const val SCALE_EPSILON: Float = 0.000001f
        private const val HEAD_MOTION_TRANSLATION_NORMALIZER: Float = 0.02f
        private const val HEAD_MOTION_ROTATION_NORMALIZER_RADIANS: Float = 0.18f
    }
}
