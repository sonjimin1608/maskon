package com.maskon.maskon_core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sqrt

class PoseMatrixScaffoldTest {
    @Test
    fun decomposesAfterEngineSpaceConversion() {
        val mediaPipe = floatArrayOf(
            1f, 0f, 0f, 0f,
            0f, 1f, 0f, 0f,
            0f, 0f, 1f, 0f,
            1f, 0f, 0f, 1f,
        )
        val pose = MediaPipePoseMatrix.toEnginePose(
            mediaPipe,
            conversion = PoseSpaceConversion(
                engineFromCamera = PoseMatrix4.rotationZRadians((PI / 2.0).toFloat()),
            ),
        )

        assertClose(0f, pose.translation.x)
        assertClose(1f, pose.translation.y)
        assertClose(0f, pose.translation.z)
        assertClose(0f, pose.finalPoseMatrix[0, 3])
        assertClose(1f, pose.finalPoseMatrix[1, 3])
    }

    @Test
    fun exposesRawScaleButRemovesLiveScaleFromDefaultFinalPose() {
        val mediaPipe = floatArrayOf(
            2f, 0f, 0f, 0f,
            0f, 3f, 0f, 0f,
            0f, 0f, 4f, 0f,
            7f, 8f, 9f, 1f,
        )
        val pose = MediaPipePoseMatrix.toEnginePose(mediaPipe)

        assertClose(2f, pose.rawScale.x)
        assertClose(3f, pose.rawScale.y)
        assertClose(4f, pose.rawScale.z)
        assertEquals(PoseVector3.ONE, pose.appliedScale)
        assertClose(1f, columnLength(pose.finalPoseMatrix, 0))
        assertClose(1f, columnLength(pose.finalPoseMatrix, 1))
        assertClose(1f, columnLength(pose.finalPoseMatrix, 2))
        assertClose(7f, pose.finalPoseMatrix[0, 3])
        assertClose(8f, pose.finalPoseMatrix[1, 3])
        assertClose(9f, pose.finalPoseMatrix[2, 3])
    }

    @Test
    fun canOptIntoApplyingLiveScaleWhenCallerNeedsIt() {
        val mediaPipe = floatArrayOf(
            2f, 0f, 0f, 0f,
            0f, 3f, 0f, 0f,
            0f, 0f, 4f, 0f,
            0f, 0f, 0f, 1f,
        )
        val pose = MediaPipePoseMatrix.toEnginePose(mediaPipe, applyLiveScale = true)

        assertEquals(PoseVector3(2f, 3f, 4f), pose.appliedScale)
        assertClose(2f, columnLength(pose.finalPoseMatrix, 0))
        assertClose(3f, columnLength(pose.finalPoseMatrix, 1))
        assertClose(4f, columnLength(pose.finalPoseMatrix, 2))
    }

    @Test
    fun attachmentPoseSelectorPrefersFacialTransformationMatrix() {
        val matrixPose = PoseMatrix4.translation(0.12f, -0.08f, 0.33f)
        val proxyPose = proxyPoseWithRoot(PoseMatrix4.translation(5f, 6f, 7f))

        val selected = AttachmentPoseSelector.selectRootPose(
            facialTransformationMatrixes = listOf(matrixPose.toColumnMajorArray()),
            proxyAttachmentPose = proxyPose,
        )!!

        assertEquals(AttachmentPoseSource.FACIAL_TRANSFORMATION_MATRIX, selected.source)
        assertClose(0.12f, selected.rootMatrix[0, 3])
        assertClose(-0.08f, selected.rootMatrix[1, 3])
        assertClose(0.33f, selected.rootMatrix[2, 3])
    }

    @Test
    fun attachmentPoseSelectorFallsBackToProxyLandmarksWhenMatrixIsInvalid() {
        val proxyPose = proxyPoseWithRoot(PoseMatrix4.translation(0.2f, 0.3f, 0.4f))

        val selected = AttachmentPoseSelector.selectRootPose(
            facialTransformationMatrixes = listOf(FloatArray(16) { Float.NaN }),
            proxyAttachmentPose = proxyPose,
        )!!

        assertEquals(AttachmentPoseSource.PROXY_LANDMARKS, selected.source)
        assertEquals(proxyPose, selected.proxyPose)
        assertClose(0.2f, selected.rootMatrix[0, 3])
        assertClose(0.3f, selected.rootMatrix[1, 3])
        assertClose(0.4f, selected.rootMatrix[2, 3])
    }

    @Test
    fun attachmentPoseSelectorReturnsNullWithoutMatrixOrProxyFallback() {
        assertNull(
            AttachmentPoseSelector.selectRootPose(
                facialTransformationMatrixes = emptyList(),
                proxyAttachmentPose = null,
            )
        )
    }

    @Test
    fun purePoseChangeKeepsLocalResidualNearZero() {
        val localNeutral = PoseVector3(0.04f, -0.03f, 0.02f)
        val firstRoot = AttachmentPoseSelector.selectRootPose(
            facialTransformationMatrixes = listOf(
                PoseMatrix4.translation(0.1f, 0.2f, -0.1f).toColumnMajorArray()
            ),
            proxyAttachmentPose = null,
        )!!.rootMatrix
        val secondRoot = AttachmentPoseSelector.selectRootPose(
            facialTransformationMatrixes = listOf(
                PoseMatrix4.translation(-0.2f, 0.05f, 0.3f)
                    .times(PoseMatrix4.rotationZRadians((PI / 5.0).toFloat()))
                    .toColumnMajorArray()
            ),
            proxyAttachmentPose = null,
        )!!.rootMatrix

        val firstLocal = firstRoot.inverseAffineOrNull()!!
            .transformPoint(firstRoot.transformPoint(localNeutral))
        val secondLocal = secondRoot.inverseAffineOrNull()!!
            .transformPoint(secondRoot.transformPoint(localNeutral))

        assertClose(0f, distance(firstLocal, secondLocal))
    }

    @Test
    fun holdsLastStablePoseThenHidesAndRequestsSoftRecalibrationOnReturn() {
        val policy = FaceLostStatePolicy<String>(holdMillis = 200L)

        val visible = policy.update("pose-a", nowMillis = 1_000L)
        assertEquals(FaceTrackingVisibility.VISIBLE, visible.visibility)
        assertTrue(visible.shouldRender)
        assertFalse(visible.requestSoftRecalibration)

        val holding = policy.update(null, nowMillis = 1_199L)
        assertEquals(FaceTrackingVisibility.HOLDING_LAST_STABLE, holding.visibility)
        assertEquals("pose-a", holding.pose)
        assertEquals(199L, holding.lostMillis)
        assertTrue(holding.shouldRender)

        val hidden = policy.update(null, nowMillis = 1_201L)
        assertEquals(FaceTrackingVisibility.HIDDEN, hidden.visibility)
        assertEquals(null, hidden.pose)
        assertFalse(hidden.shouldRender)

        val reacquired = policy.update("pose-b", nowMillis = 1_250L)
        assertEquals(FaceTrackingVisibility.VISIBLE, reacquired.visibility)
        assertEquals("pose-b", reacquired.pose)
        assertTrue(reacquired.requestSoftRecalibration)
    }

    @Test
    fun canKeepLastStablePoseVisibleAfterHoldWhenHideIsDisabled() {
        val policy = FaceLostStatePolicy<String>(
            holdMillis = 200L,
            hideAfterHold = false,
        )

        policy.update("pose-a", nowMillis = 1_000L)

        val holding = policy.update(null, nowMillis = 1_800L)
        assertEquals(FaceTrackingVisibility.HOLDING_LAST_STABLE, holding.visibility)
        assertEquals("pose-a", holding.pose)
        assertEquals(800L, holding.lostMillis)
        assertTrue(holding.shouldRender)

        val reacquired = policy.update("pose-b", nowMillis = 1_850L)
        assertEquals(FaceTrackingVisibility.VISIBLE, reacquired.visibility)
        assertEquals("pose-b", reacquired.pose)
        assertTrue(reacquired.requestSoftRecalibration)
    }

    @Test
    fun rejectsHoldDurationsOutsidePolicyWindow() {
        assertThrowsIllegalArgument {
            FaceLostStatePolicy<String>(holdMillis = 149L)
        }
        assertThrowsIllegalArgument {
            FaceLostStatePolicy<String>(holdMillis = 301L)
        }
    }

    private fun columnLength(matrix: PoseMatrix4, col: Int): Float {
        val x = matrix[0, col]
        val y = matrix[1, col]
        val z = matrix[2, col]
        return sqrt(x * x + y * y + z * z)
    }

    private fun proxyPoseWithRoot(rootMatrix: PoseMatrix4): ProxyAttachmentPose =
        ProxyAttachmentPose(
            center = PoseVector3.ZERO,
            faceWidth = 0.3f,
            rootScale = 1f,
            rollRadians = 0f,
            rootMatrix = rootMatrix,
        )

    private fun distance(a: PoseVector3, b: PoseVector3): Float {
        val dx = a.x - b.x
        val dy = a.y - b.y
        val dz = a.z - b.z
        return sqrt(dx * dx + dy * dy + dz * dz)
    }

    private fun assertClose(expected: Float, actual: Float) {
        assertEquals(expected, actual, 0.0001f)
    }

    private fun assertThrowsIllegalArgument(block: () -> Unit) {
        try {
            block()
        } catch (_: IllegalArgumentException) {
            return
        }
        throw AssertionError("Expected IllegalArgumentException")
    }
}
