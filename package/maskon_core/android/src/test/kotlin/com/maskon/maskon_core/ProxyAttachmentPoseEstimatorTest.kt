package com.maskon.maskon_core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.sqrt

class ProxyAttachmentPoseEstimatorTest {
    @Test
    fun centeredLandmarksPlaceRootNearOrigin() {
        val pose = estimate(testLandmarks(faceWidth = 0.30f))

        assertNotNull(pose)
        pose!!
        assertClose(0f, pose.center.x)
        assertClose(0f, pose.center.y)
        assertClose(0f, pose.rootMatrix[0, 3])
        assertClose(0f, pose.rootMatrix[1, 3])
    }

    @Test
    fun widerFaceProducesLargerRootScale() {
        val narrow = estimate(testLandmarks(faceWidth = 0.20f))!!
        val wide = estimate(testLandmarks(faceWidth = 0.34f))!!

        assertTrue(wide.rootScale > narrow.rootScale)
        assertTrue(wide.faceWidth > narrow.faceWidth)
    }

    @Test
    fun viewportTransformIsAppliedBeforePoseEstimate() {
        val landmarks = testLandmarks(faceWidth = 0.20f, centerX = 0.55f)
        val identity = ProxyAttachmentPoseEstimator.estimate(
            landmarks = landmarks,
            bindCalibration = PoseMatrix4.identity(),
        )!!
        val transformed = ProxyAttachmentPoseEstimator.estimate(
            landmarks = landmarks,
            bindCalibration = PoseMatrix4.identity(),
            config = ProxyAttachmentPoseEstimator.Config(
                viewportXScale = 2f,
                viewportXOffset = -0.5f,
            ),
        )!!

        assertTrue(transformed.center.x > identity.center.x)
        assertTrue(transformed.faceWidth > identity.faceWidth)
    }

    @Test
    fun eyeLineTiltProducesRoll() {
        val pose = estimate(testLandmarks(faceWidth = 0.30f, eyeTilt = 0.04f))!!

        assertTrue(pose.rollRadians > 0.05f)
    }

    @Test
    fun rootMatrixUsesTranslationRollScaleBindOrder() {
        val pose = estimate(testLandmarks(faceWidth = 0.30f))!!

        assertClose(pose.rootScale, columnLength(pose.rootMatrix, 0))
        assertClose(pose.rootScale, columnLength(pose.rootMatrix, 1))
        assertClose(0f, pose.rootMatrix[2, 3])
    }

    @Test
    fun missingRequiredLandmarksReturnsNull() {
        val landmarks = List(454) { FaceLandmark478(0.5f, 0.5f, 0f) }

        assertNull(estimate(landmarks))
    }

    @Test
    fun implausibleLandmarkCoordinatesReturnNullInsteadOfExplodingPose() {
        val landmarks = testLandmarks(faceWidth = 0.30f).toMutableList()
        set(landmarks, 234, 10_000f, 0.5f)

        assertNull(estimate(landmarks))
    }

    @Test
    fun implausiblePackedNormalizedCoordinatesReturnNull() {
        val landmarks = FloatArray(468 * 3) { index ->
            when (index % 3) {
                0, 1 -> 0.5f
                else -> 0f
            }
        }
        setPacked(landmarks, 234, -10_000f, 0.5f)
        setPacked(landmarks, 454, 0.65f, 0.5f)
        setPacked(landmarks, 33, 0.45f, 0.5f)
        setPacked(landmarks, 263, 0.55f, 0.5f)
        setPacked(landmarks, 61, 0.45f, 0.62f)
        setPacked(landmarks, 291, 0.55f, 0.62f)

        assertNull(
            ProxyAttachmentPoseEstimator.estimateFromPackedNormalizedLandmarks(
                landmarks = landmarks,
                bindCalibration = PoseMatrix4.identity(),
            )
        )
    }

    private fun estimate(landmarks: List<FaceLandmark478>): ProxyAttachmentPose? =
        ProxyAttachmentPoseEstimator.estimate(
            landmarks = landmarks,
            bindCalibration = PoseMatrix4.identity(),
        )

    private fun testLandmarks(
        faceWidth: Float,
        eyeTilt: Float = 0f,
        centerX: Float = 0.5f,
        centerY: Float = 0.5f,
    ): List<FaceLandmark478> {
        val landmarks = MutableList(478) { FaceLandmark478(centerX, centerY, 0f) }
        set(landmarks, 234, centerX - faceWidth / 2f, centerY)
        set(landmarks, 454, centerX + faceWidth / 2f, centerY)
        set(landmarks, 33, centerX - faceWidth / 4f, centerY + eyeTilt / 2f)
        set(landmarks, 263, centerX + faceWidth / 4f, centerY - eyeTilt / 2f)
        set(landmarks, 61, centerX - faceWidth / 6f, centerY + 0.12f)
        set(landmarks, 291, centerX + faceWidth / 6f, centerY + 0.12f)
        for (index in intArrayOf(1, 4, 5, 168, 197)) {
            set(landmarks, index, centerX, centerY)
        }
        return landmarks
    }

    private fun set(
        landmarks: MutableList<FaceLandmark478>,
        index: Int,
        x: Float,
        y: Float,
    ) {
        landmarks[index] = FaceLandmark478(x, y, 0f)
    }

    private fun setPacked(
        landmarks: FloatArray,
        index: Int,
        x: Float,
        y: Float,
    ) {
        val offset = index * 3
        landmarks[offset] = x
        landmarks[offset + 1] = y
        landmarks[offset + 2] = 0f
    }

    private fun columnLength(matrix: PoseMatrix4, col: Int): Float {
        val x = matrix[0, col]
        val y = matrix[1, col]
        val z = matrix[2, col]
        return sqrt(x * x + y * y + z * z)
    }

    private fun assertClose(expected: Float, actual: Float) {
        assertEquals(expected, actual, 0.0001f)
    }
}
