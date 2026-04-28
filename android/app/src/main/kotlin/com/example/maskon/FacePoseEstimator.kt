package com.example.maskon

class FacePoseEstimator(
    private val rigProfile: MaskRigProfile,
) {
    fun estimate(frame: TrackedFaceFrame): FacePose? {
        if (frame.landmarks468.size < MediaPipeCanonicalFace.LANDMARK_COUNT) {
            return null
        }

        val baseModelMatrix = frame.runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        val baseDecomposed = baseModelMatrix.decomposeSimilarity()
        val baseUniformScale = baseDecomposed.scale.averageComponent()
        if (!baseDecomposed.translation.isFinite() || !baseDecomposed.scale.isFinite() || baseUniformScale <= 1e-6) {
            return null
        }

        return FacePose(
            position = baseDecomposed.translation,
            rotation = baseDecomposed.rotation,
            scale = uniformScaleVec(baseUniformScale),
            confidence = 1.0,
            trackingState = TrackingState.TRACKING,
            fitDebug = FaceFitDebug(
                anchorScale = baseUniformScale,
                outlineScale = 1.0,
                uniformScale = baseUniformScale,
                finalScale = baseUniformScale,
                scaleX = baseUniformScale,
                scaleY = baseUniformScale,
                scaleZ = baseUniformScale,
                widthCorrectionRatio = 1.0,
                heightCorrectionRatio = 1.0,
                edgeScales = FaceFitEdgeScales(
                    left = 1.0,
                    right = 1.0,
                    top = 1.0,
                    bottom = 1.0,
                ),
            ),
            modelMatrix = baseModelMatrix,
        )
    }
}
