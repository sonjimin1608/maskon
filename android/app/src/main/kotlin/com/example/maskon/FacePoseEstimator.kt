package com.example.maskon

class FacePoseEstimator(
    private val rigProfile: MaskRigProfile,
) {
    fun estimate(frame: TrackedFaceFrame): FacePose? {
        if (frame.landmarks468.size < MediaPipeCanonicalFace.LANDMARK_COUNT) {
            return null
        }

        val modelMatrix = frame.runtimeFaceMatrix * rigProfile.rawToMediaPipeCanonicalMatrix
        val decomposed = modelMatrix.decomposeSimilarity()
        val uniformScale = decomposed.scale.averageComponent()
        if (!decomposed.translation.isFinite() || !decomposed.scale.isFinite() || uniformScale <= 1e-6) {
            return null
        }

        return FacePose(
            position = decomposed.translation,
            rotation = decomposed.rotation,
            scale = uniformScaleVec(uniformScale),
            confidence = 1.0,
            trackingState = TrackingState.TRACKING,
            fitDebug = FaceFitDebug(
                anchorScale = uniformScale,
                outlineScale = null,
                uniformScale = uniformScale,
                finalScale = uniformScale,
                scaleX = uniformScale,
                scaleY = uniformScale,
                scaleZ = uniformScale,
                widthCorrectionRatio = 1.0,
                heightCorrectionRatio = 1.0,
                edgeScales = null,
            ),
            modelMatrix = modelMatrix,
        )
    }
}
