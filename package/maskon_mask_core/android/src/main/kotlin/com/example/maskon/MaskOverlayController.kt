package com.example.maskon

class MaskOverlayController(
    val rigProfile: MaskRigProfile,
    private val maskDriver: MaskDriver = RigidPoseDriver(rigProfile),
) {
    @Volatile
    private var renderer: MaskRenderer? = null

    @Volatile
    private var latestFacePose: FacePose = FacePose.hidden()

    @Volatile
    private var latestProjection: FittedProjection? = null

    @Volatile
    private var latestFaceOccluder: FaceOccluderState = FaceOccluderState.hidden()

    @Volatile
    private var debugOptions: MaskDebugOptions = MaskDebugOptions()

    @Volatile
    private var latestIsFrontCamera: Boolean = false

    @Volatile
    private var debugStateListener: ((Map<String, Any>) -> Unit)? = null

    @Synchronized
    fun attach(renderer: MaskRenderer) {
        this.renderer = renderer
        pushStateLocked()
    }

    @Synchronized
    fun detach(renderer: MaskRenderer) {
        if (this.renderer === renderer) {
            this.renderer = null
        }
    }

    @Synchronized
    fun setDebugStateListener(listener: ((Map<String, Any>) -> Unit)?) {
        debugStateListener = listener
        emitDebugStateLocked(currentSceneStateLocked())
    }

    @Synchronized
    fun setDebugOptions(options: MaskDebugOptions) {
        val previousMode = debugOptions.viewMode
        debugOptions = options

        if (options.viewMode != MaskViewMode.FITTED || previousMode != options.viewMode) {
            maskDriver.reset()
            if (options.viewMode != MaskViewMode.FITTED) {
                latestFacePose = FacePose.hidden()
                latestFaceOccluder = FaceOccluderState.hidden()
            }
        }

        pushStateLocked()
    }

    @Synchronized
    fun onTrackedFaceFrame(frame: TrackedFaceFrame?) {
        if (debugOptions.viewMode != MaskViewMode.FITTED) {
            return
        }
        if (frame != null) {
            latestIsFrontCamera = frame.isFrontCamera
            latestProjection = frame.projection
        }
        latestFacePose = maskDriver.update(frame)
        latestFaceOccluder = FaceOccluderState.hidden()
        pushStateLocked()
    }

    @Synchronized
    fun reset() {
        maskDriver.reset()
        latestFacePose = FacePose.hidden()
        latestFaceOccluder = FaceOccluderState.hidden()
        latestIsFrontCamera = false
        latestProjection = null
        pushStateLocked()
    }

    @Synchronized
    fun emitDebugState() {
        emitDebugStateLocked(currentSceneStateLocked())
    }

    @Synchronized
    internal fun sceneStateForTesting(): MaskSceneState {
        return currentSceneStateLocked()
    }

    @Synchronized
    private fun pushStateLocked() {
        val sceneState = currentSceneStateLocked()
        renderer?.setSceneState(sceneState)
        emitDebugStateLocked(sceneState)
    }

    private fun currentSceneStateLocked(): MaskSceneState {
        return MaskSceneState(
            pose = when (debugOptions.viewMode) {
                MaskViewMode.FITTED -> latestFacePose
                MaskViewMode.CANONICAL, MaskViewMode.RAW -> inspectorPose(debugOptions.viewMode, debugOptions.preset)
            },
            viewMode = debugOptions.viewMode,
            preset = debugOptions.preset,
            primitiveVisibility = effectivePrimitiveVisibility(),
            backfaceCulling = if (debugOptions.viewMode == MaskViewMode.FITTED) {
                debugOptions.backfaceCullingOverride ?: false
            } else {
                debugOptions.backfaceCullingOverride ?: rigProfile.renderProfile.backfaceCulling
            },
            isFrontCamera = latestIsFrontCamera,
            fittedProjection = if (debugOptions.viewMode == MaskViewMode.FITTED) latestProjection else null,
            faceOccluder = if (debugOptions.viewMode == MaskViewMode.FITTED) {
                latestFaceOccluder
            } else {
                FaceOccluderState.hidden()
            },
        )
    }

    private fun effectivePrimitiveVisibility(): Map<Int, Boolean> {
        val declaredCount = rigProfile.assetMetrics?.primitiveCount
            ?: maxOf(
                rigProfile.renderProfile.visiblePrimitives.maxOrNull()?.plus(1) ?: 0,
                debugOptions.primitiveVisibility.keys.maxOrNull()?.plus(1) ?: 0,
            )

        if (declaredCount <= 0) {
            return debugOptions.primitiveVisibility
        }

        return buildMap {
            for (primitiveIndex in 0 until declaredCount) {
                val defaultVisible = rigProfile.renderProfile.visiblePrimitives.isEmpty() ||
                    rigProfile.renderProfile.visiblePrimitives.contains(primitiveIndex)
                put(
                    primitiveIndex,
                    debugOptions.primitiveVisibility[primitiveIndex] ?: defaultVisible,
                )
            }
        }
    }

    private fun inspectorPose(
        mode: MaskViewMode,
        preset: MaskViewPreset,
    ): FacePose {
        val center = when (mode) {
            MaskViewMode.RAW -> rigProfile.rawBoundsCenter()
            MaskViewMode.CANONICAL, MaskViewMode.FITTED -> rigProfile.canonicalBoundsCenter()
        }
        val maxExtent = when (mode) {
            MaskViewMode.RAW -> rigProfile.rawBoundsMaxExtent()
            MaskViewMode.CANONICAL, MaskViewMode.FITTED -> rigProfile.canonicalBoundsMaxExtent()
        }.coerceAtLeast(0.01)
        val scale = (1.45 / maxExtent).coerceIn(2.5, 11.0)
        val rotation = preset.toQuaternion()
        val uniformScale = uniformScaleVec(scale)
        val translation = rotation.rotate(scalePoint(center, uniformScale) * -1.0)

        return FacePose(
            position = translation,
            rotation = rotation,
            scale = uniformScale,
            confidence = 1.0,
            trackingState = TrackingState.TRACKING,
        )
    }

    private fun emitDebugStateLocked(sceneState: MaskSceneState) {
        val listener = debugStateListener ?: return
        val outlinePoints = projectedOutlinePoints(sceneState)
        val scaleMetrics = sceneState.pose.fitDebug?.let { fitDebug ->
            buildMap<String, Any> {
                put("anchorScale", fitDebug.anchorScale)
                fitDebug.outlineScale?.let { outlineScale ->
                    put("outlineScale", outlineScale)
                }
                put("uniformScale", fitDebug.uniformScale)
                put("finalScale", fitDebug.finalScale)
                put("scaleX", fitDebug.scaleX)
                put("scaleY", fitDebug.scaleY)
                put("scaleZ", fitDebug.scaleZ)
                put("widthCorrectionRatio", fitDebug.widthCorrectionRatio)
                put("heightCorrectionRatio", fitDebug.heightCorrectionRatio)
                fitDebug.edgeScales?.let { edgeScales ->
                    put(
                        "edgeScales",
                        mapOf(
                            "left" to edgeScales.left,
                            "right" to edgeScales.right,
                            "top" to edgeScales.top,
                            "bottom" to edgeScales.bottom,
                        ),
                    )
                }
            }
        } ?: emptyMap()
        listener(
            mapOf(
                "viewMode" to sceneState.viewMode.wireName,
                "presetView" to sceneState.preset.wireName,
                "showAxes" to debugOptions.showAxes,
                "showAnchors" to debugOptions.showAnchors,
                "backfaceCulling" to sceneState.backfaceCulling,
                "primitiveCount" to sceneState.primitiveVisibility.size,
                "primitiveVisibility" to sceneState.primitiveVisibility.toSortedMap().values.toList(),
                "axes" to if (debugOptions.showAxes) projectedAxes(sceneState) else emptyList<Map<String, Any>>(),
                "anchors" to if (debugOptions.showAnchors) projectedAnchors(sceneState) else emptyList<Map<String, Any>>(),
                "outlinePoints" to outlinePoints,
                "scaleMetrics" to scaleMetrics,
            ),
        )
    }

    private fun projectedAxes(sceneState: MaskSceneState): List<Map<String, Any>> {
        val localAxisLength = 0.04
        if (sceneState.viewMode == MaskViewMode.FITTED) {
            val axisOriginRaw = rigProfile.rawBoundsCenter()
            val axisVectors = listOf(
                Triple("right", rigProfile.canonicalAxes.right.normalized(), 0xFFFF6B6B.toInt()),
                Triple("up", rigProfile.canonicalAxes.up.normalized(), 0xFF5BE37A.toInt()),
                Triple("front", rigProfile.canonicalAxes.front.normalized(), 0xFF4DA3FF.toInt()),
            )
            return axisVectors.map { (name, axis, color) ->
                val endpointRaw = rigProfile.rawPointForCanonicalOffset(
                    originRaw = axisOriginRaw,
                    canonicalOffset = axis * localAxisLength,
                )
                val origin = projectFittedRawPoint(sceneState, axisOriginRaw)
                val endpoint = projectFittedRawPoint(sceneState, endpointRaw)
                mapOf(
                    "name" to name,
                    "color" to color,
                    "x1" to origin.x,
                    "y1" to origin.y,
                    "x2" to endpoint.x,
                    "y2" to endpoint.y,
                )
            }
        }

        val axisOriginLocal = rigProfile.rawBoundsCenter()
        val worldOrigin = projectWorldPoint(
            sceneState,
            axisOriginLocal,
            localSpace = sceneState.viewMode,
        )
        val axisVectors = when (sceneState.viewMode) {
            MaskViewMode.RAW -> listOf(
                Triple("right", Vec3(1.0, 0.0, 0.0), 0xFFFF6B6B.toInt()),
                Triple("up", Vec3(0.0, 1.0, 0.0), 0xFF5BE37A.toInt()),
                Triple("front", Vec3(0.0, 0.0, 1.0), 0xFF4DA3FF.toInt()),
            )
            MaskViewMode.CANONICAL, MaskViewMode.FITTED -> listOf(
                Triple("right", rigProfile.canonicalAxes.right.normalized(), 0xFFFF6B6B.toInt()),
                Triple("up", rigProfile.canonicalAxes.up.normalized(), 0xFF5BE37A.toInt()),
                Triple("front", rigProfile.canonicalAxes.front.normalized(), 0xFF4DA3FF.toInt()),
            )
        }
        return axisVectors.map { (name, axis, color) ->
            val axisLengthScale = when (name) {
                "right" -> sceneState.pose.scale.x
                "up" -> sceneState.pose.scale.y
                else -> sceneState.pose.scale.z
            }
            val endpoint = projectOverlay(
                sceneState,
                worldOrigin + sceneState.pose.rotation.rotate(axis * (localAxisLength * axisLengthScale)),
            )
            val origin = projectOverlay(sceneState, worldOrigin)
            mapOf(
                "name" to name,
                "color" to color,
                "x1" to origin.x,
                "y1" to origin.y,
                "x2" to endpoint.x,
                "y2" to endpoint.y,
            )
        }
    }

    private fun projectedAnchors(sceneState: MaskSceneState): List<Map<String, Any>> {
        if (sceneState.viewMode == MaskViewMode.FITTED && sceneState.pose.trackingState == TrackingState.LOST) {
            return emptyList()
        }

        if (sceneState.viewMode == MaskViewMode.FITTED) {
            return rigProfile.fitAnchors.map { anchor ->
                val overlayPoint = projectFittedRawPoint(sceneState, anchor.position)
                mapOf(
                    "name" to anchor.name,
                    "x" to overlayPoint.x,
                    "y" to overlayPoint.y,
                )
            }
        }

        return rigProfile.fitAnchors.map { anchor ->
            val worldPoint = projectWorldPoint(sceneState, anchor.position, sceneState.viewMode)
            val overlayPoint = projectOverlay(sceneState, worldPoint)
            mapOf(
                "name" to anchor.name,
                "x" to overlayPoint.x,
                "y" to overlayPoint.y,
            )
        }
    }

    private fun projectedOutlinePoints(sceneState: MaskSceneState): List<Map<String, Any>> {
        if (sceneState.viewMode == MaskViewMode.FITTED && sceneState.pose.trackingState == TrackingState.LOST) {
            return emptyList()
        }

        if (sceneState.viewMode == MaskViewMode.FITTED) {
            return rigProfile.fitOutline.vertices.map { outlineVertex ->
                val overlayPoint = projectFittedRawPoint(sceneState, outlineVertex.position)
                mapOf(
                    "name" to outlineVertex.name,
                    "x" to overlayPoint.x,
                    "y" to overlayPoint.y,
                )
            }
        }

        return rigProfile.fitOutline.vertices.map { outlineVertex ->
            val worldPoint = projectWorldPoint(sceneState, outlineVertex.position, sceneState.viewMode)
            val overlayPoint = projectOverlay(sceneState, worldPoint)
            mapOf(
                "name" to outlineVertex.name,
                "x" to overlayPoint.x,
                "y" to overlayPoint.y,
            )
        }
    }

    private fun projectWorldPoint(
        sceneState: MaskSceneState,
        localPoint: Vec3,
        localSpace: MaskViewMode,
    ): Vec3 {
        val point = when (localSpace) {
            MaskViewMode.RAW -> localPoint
            MaskViewMode.CANONICAL, MaskViewMode.FITTED -> rigProfile.canonicalize(localPoint)
        }
        return sceneState.pose.rotation.rotate(scalePoint(point, sceneState.pose.scale)) + sceneState.pose.position
    }

    private fun projectOverlay(
        sceneState: MaskSceneState,
        worldPoint: Vec3,
    ): OverlayPoint {
        return projectOverlayPoint(
            worldPoint = worldPoint,
            mirrorX = sceneState.viewMode == MaskViewMode.FITTED && sceneState.isFrontCamera,
        )
    }

    private fun projectFittedRawPoint(
        sceneState: MaskSceneState,
        rawPoint: Vec3,
    ): OverlayPoint {
        val modelMatrix = sceneState.pose.modelMatrix
            ?: Matrix4f.compose(
                translation = sceneState.pose.position,
                rotation = sceneState.pose.rotation,
                scale = sceneState.pose.scale,
            )
        val cameraPoint = modelMatrix.transformPoint(rawPoint)
        val projection = sceneState.fittedProjection
        return if (projection != null) {
            projection.projectCameraPoint(cameraPoint)
        } else {
            projectOverlayPoint(cameraPoint, mirrorX = false)
        }
    }
}

internal fun projectOverlayPoint(
    worldPoint: Vec3,
    mirrorX: Boolean,
): OverlayPoint {
    val normalizedX = (worldPoint.x + 1.0) * 0.5
    return OverlayPoint(
        x = if (mirrorX) 1.0 - normalizedX else normalizedX,
        y = (1.0 - worldPoint.y) * 0.5,
    )
}

private fun MaskViewPreset.toQuaternion(): Quaternion {
    return when (this) {
        MaskViewPreset.POSITIVE_Z -> Quaternion.identity()
        MaskViewPreset.NEGATIVE_Z -> Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 180.0)
        MaskViewPreset.POSITIVE_X -> Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), -90.0)
        MaskViewPreset.NEGATIVE_X -> Quaternion.fromAxisAngle(Vec3(0.0, 1.0, 0.0), 90.0)
        MaskViewPreset.POSITIVE_Y -> Quaternion.fromAxisAngle(Vec3(1.0, 0.0, 0.0), 90.0)
        MaskViewPreset.NEGATIVE_Y -> Quaternion.fromAxisAngle(Vec3(1.0, 0.0, 0.0), -90.0)
    }
}
