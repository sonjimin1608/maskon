package com.maskon.maskon_core

import android.os.SystemClock
import android.util.Log
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.max
import kotlin.math.sqrt

/**
 * Hybrid head pose tracker.
 *
 * 두 입력 stream 을 받는다:
 *   1. **face landmarker** — `FaceAnalyzer` 가 정면 ±45° 안에서 산출하는 4×4 transformation matrix.
 *      정확하지만 옆/뒷모습에서 끊김.
 *   2. **head silhouette** — `HeadSegmenter` 가 산출하는 hair + face-skin mask. 모든 각도에서 동작
 *      하지만 rotation 정확도 낮음.
 *
 * 출력 정책:
 *   - face 가 [FACE_TRACKING_FRESHNESS_MS] 안에 들어왔으면 face pose 사용 (정면 품질 우선)
 *   - 그 외에는 silhouette fallback — 마지막 face rotation 을 keep, translation/scale 만 silhouette
 *     로 재추정. IMU 회전 적분은 (TODO) 향후 추가 가능
 *
 * 익명성 보장 측면:
 *   - face 끊김 frame 에서도 GLB pose 를 silhouette 따라가게 함 → 옆/뒷모습 frame 에서 사용자 머리
 *     원본이 leak 되지 않도록 한다
 *   - silhouette 자체도 끊기면 (head mask pixelCount = 0) `lastValidPose` 를 그대로 hold (tracking
 *     실패 표시)
 *
 * 좌표계:
 *   - face matrix: MediaPipe 의 metric scale (m). MaskFilamentRenderer 가 이미 처리 중.
 *   - silhouette translation: 정규화된 [0..1] 화면 좌표를 그대로 keep — engine 단계에서
 *     `MaskFilamentRenderer` 의 view-projection 와 결합하여 GLB anchor 를 결정
 *
 * 본 클래스는 thread-safe 하지 않다. 메인 스레드 (CameraX callback) 에서만 호출할 것.
 */
class HeadPoseTracker {

    // @Volatile: MediaPipe FaceLandmarker LIVE_STREAM result listener 는 worker thread 에서
    // 실행되므로 main thread (HeadSegmenter callback) 에서 즉시 가시성 보장 필요.
    @Volatile private var lastFacePose: EnginePose? = null
    @Volatile private var lastFaceTimestampMs: Long = 0L
    @Volatile private var faceUpdateCount: Long = 0L

    @Volatile private var lastHeadMask: HeadMaskFrame? = null
    @Volatile private var lastHeadMaskTimestampMs: Long = 0L

    @Volatile private var lastFusedPose: FusedHeadPose? = null

    val debugFaceUpdateCount: Long get() = faceUpdateCount
    val debugLastFaceTimestampMs: Long get() = lastFaceTimestampMs

    /**
     * face landmarker 에서 4×4 transformation matrix 를 받았을 때 호출.
     * @param mediaPipeColumnMajor MediaPipe `facialTransformationMatrixes()[0]` (column-major 16개)
     * @param facePresent FaceFrame.facePresent — false 이면 face 추적 끊김 표시
     */
    fun updateFromFace(
        mediaPipeColumnMajor: FloatArray?,
        facePresent: Boolean,
        timestampMs: Long = SystemClock.uptimeMillis(),
        conversion: PoseSpaceConversion = PoseSpaceConversion.DEFAULT,
    ) {
        if (!facePresent || mediaPipeColumnMajor == null) {
            // face 추적 끊김 — lastFacePose 는 유지하되 timestamp 는 갱신하지 않아 freshness 가 만료됨
            return
        }
        val pose = MediaPipePoseMatrix.toEnginePose(mediaPipeColumnMajor, conversion)
        lastFacePose = pose
        lastFaceTimestampMs = timestampMs
        faceUpdateCount = faceUpdateCount + 1
    }

    /**
     * head segmenter 에서 mask 를 받았을 때 호출.
     */
    fun updateFromHeadMask(
        headMaskFrame: HeadMaskFrame,
        timestampMs: Long = SystemClock.uptimeMillis(),
    ) {
        lastHeadMask = headMaskFrame
        lastHeadMaskTimestampMs = timestampMs
    }

    /**
     * 현재 fused pose 를 반환.
     *
     * @return [FusedHeadPose] — source 가 어떤 trace 에서 왔는지, head mask 가 있으면 silhouette 정보,
     *         없으면 null. caller 는 source 별로 GLB rendering 분기 가능.
     */
    fun currentPose(nowMs: Long = SystemClock.uptimeMillis()): FusedHeadPose? {
        val face = lastFacePose
        val faceFresh = face != null && (nowMs - lastFaceTimestampMs) <= FACE_TRACKING_FRESHNESS_MS

        val headMask = lastHeadMask
        val headFresh = headMask != null && headMask.isPresent &&
            (nowMs - lastHeadMaskTimestampMs) <= HEAD_MASK_FRESHNESS_MS

        val fused = when {
            faceFresh -> FusedHeadPose(
                source = PoseSource.FACE_LANDMARKER,
                pose = face!!,
                headMask = if (headFresh) headMask else null,
                ageMs = nowMs - lastFaceTimestampMs,
            )
            headFresh -> {
                // face 가 한 번이라도 잡혔으면 그 pose 를 그대로 hold 해서 GLB 가 점프하지 않게 함.
                // silhouette translation 은 [-0.5, 0.5] 정규화 좌표인 반면 face matrix 는 cm 라
                // 단위 mismatch — silhouette pose 로 갈아끼면 화면 가운데로 점프하는 버그 발생.
                // face history 가 전무한 경우만 silhouette estimate 사용.
                val pose = face ?: silhouettePoseFrom(headMask!!, fallbackRotationFrom = null)
                FusedHeadPose(
                    source = PoseSource.SILHOUETTE_FALLBACK,
                    pose = pose,
                    headMask = headMask,
                    ageMs = nowMs - lastHeadMaskTimestampMs,
                )
            }
            else -> null
        }

        if (fused != null) {
            lastFusedPose = fused
        } else {
            // tracking 완전 끊김 — 직전 fused pose 유지하되 stale 표시
            val stale = lastFusedPose
            if (stale != null) {
                return stale.copy(source = PoseSource.STALE, ageMs = nowMs - stale.ageMs)
            }
        }
        return fused
    }

    /**
     * head mask → engine pose 추정. 정밀하지 않은 fallback 추정.
     *
     * - **translation**: 정규화 centroid 를 [-0.5, 0.5] 범위 (화면 중심 기준) 의 (x, -y, 0) 로 변환.
     *   Z 는 0 — depth 는 silhouette 만으로 추정 불가하므로 face pose 의 마지막 z 또는 0.
     * - **rotation**: face 가 한 번이라도 잡힌 적 있으면 lastFacePose 의 rotation 을 그대로 keep
     *   (사용자가 갑자기 회전했다고 가정하지 않음 — 옆/뒷모습으로 천천히 돌아갈 때 lastFace yaw 는
     *   ±45° 쯤에서 멈춰 있을 것이므로 거의 맞음). 한 번도 face 안 잡혔으면 identity.
     * - **scale**: bbox 면적의 sqrt 로 근사 — face pose 의 reference scale 과 ratio 를 계산
     *   (나중에 정교화 가능).
     *
     * 한계: 정확한 yaw/pitch/roll 는 추정 불가. Build C 합성 단계에서 mask 자체가 erase + composite
     * 영역을 지정하므로, GLB pose 가 약간 틀어져도 익명성 자체는 보장됨 (mask 가 cover).
     */
    private fun silhouettePoseFrom(
        headMask: HeadMaskFrame,
        fallbackRotationFrom: EnginePose?,
    ): EnginePose {
        val centroid = headMask.centroidNormalized
        val bbox = headMask.bboxNormalized

        val translationX = if (centroid != null) (centroid.x - 0.5f) else 0f
        val translationY = if (centroid != null) -(centroid.y - 0.5f) else 0f
        val translationZ = fallbackRotationFrom?.translation?.z ?: 0f
        val translation = PoseVector3(translationX, translationY, translationZ)

        val bboxArea = if (bbox != null) {
            max(0f, (bbox.right - bbox.left)) * max(0f, (bbox.bottom - bbox.top))
        } else 0f
        val scaleEstimate = if (bboxArea > 0f) sqrt(bboxArea) else 1f
        val scale = PoseVector3(scaleEstimate, scaleEstimate, scaleEstimate)

        // rotation: face 의 마지막 rotation hold. 없으면 identity.
        val rotationQuat = fallbackRotationFrom?.rotation ?: PoseQuaternion(0f, 0f, 0f, 1f)

        // mask 픽셀의 second moments 로 roll 추정 (간이) — 향후 정교화 여지
        // 현재는 face rotation hold 를 우선하고, roll 만 가벼운 보정으로 적용
        val rollHint = estimateRollFromMask(headMask)
        val finalRotation = if (rollHint != null && fallbackRotationFrom == null) {
            // face history 가 없으면 silhouette roll 만이라도 적용
            quaternionFromRollRadians(rollHint)
        } else rotationQuat

        // engine matrix 는 face pose 와 같은 형태로 재조립. column0/1/2 는 rotation 컬럼이지만
        // silhouette fallback 에서는 face 의 rotation 을 그대로 빌리므로, 단순화를 위해
        // identity 회전 + scale + translation 행렬을 합성한다. 정교한 rotation 적용은 향후 단계.
        val engineMatrix = PoseMatrix4.fromRotationScaleTranslation(
            column0 = PoseVector3(scale.x, 0f, 0f),
            column1 = PoseVector3(0f, scale.y, 0f),
            column2 = PoseVector3(0f, 0f, scale.z),
            translation = translation,
        )

        return EnginePose(
            engineMatrix = engineMatrix,
            finalPoseMatrix = engineMatrix,
            translation = translation,
            rotation = finalRotation,
            rawScale = scale,
            appliedScale = scale,
        )
    }

    private fun estimateRollFromMask(headMask: HeadMaskFrame): Float? {
        // 정확한 PCA 는 mask 픽셀 전수 처리가 필요해 비용이 크다. 현재는 bbox 만으로 간단히 0 반환.
        // 향후 segmenter 결과의 confidenceMask 를 sub-sampling 하여 PCA 기반 orientation 산출 예정.
        return null
    }

    private fun quaternionFromRollRadians(rollRadians: Float): PoseQuaternion {
        val half = rollRadians * 0.5f
        return PoseQuaternion(
            x = 0f,
            y = 0f,
            z = kotlin.math.sin(half),
            w = kotlin.math.cos(half),
        )
    }

    fun reset() {
        lastFacePose = null
        lastFaceTimestampMs = 0L
        lastHeadMask = null
        lastHeadMaskTimestampMs = 0L
        lastFusedPose = null
    }

    companion object {
        private const val TAG = "MaskonHeadPoseTracker"

        /** face pose 가 신선한 것으로 간주되는 최대 age (ms). */
        const val FACE_TRACKING_FRESHNESS_MS = 200L

        /** head mask 가 신선한 것으로 간주되는 최대 age (ms). */
        const val HEAD_MASK_FRESHNESS_MS = 300L
    }
}

enum class PoseSource {
    /** face landmarker 가 fresh — 정면 ±45° 표정/회전 추적 활성. */
    FACE_LANDMARKER,
    /** face 끊김, head silhouette mask fallback 사용 — 옆/뒷모습 프레임. */
    SILHOUETTE_FALLBACK,
    /** 둘 다 끊김. 직전 pose 를 stale 로 hold. 익명성 위험 — caller 가 GLB visibility 결정. */
    STALE,
}

/**
 * 한 frame 의 fused head pose.
 *
 * @property source 어디서 왔는지 — caller (MaskFilamentRenderer, Build C compositor) 가 분기에 활용
 * @property pose engine 좌표계의 head pose
 * @property headMask silhouette mask (있으면) — Build C 의 erase 영역 결정에 사용
 * @property ageMs 데이터 age — stale 정책 판단용
 */
data class FusedHeadPose(
    val source: PoseSource,
    val pose: EnginePose,
    val headMask: HeadMaskFrame?,
    val ageMs: Long,
)
