package com.example.maskon

import android.content.Context
import android.opengl.Matrix
import android.view.Choreographer
import android.view.Surface
import com.google.android.filament.Box
import com.google.android.filament.Camera
import com.google.android.filament.Engine
import com.google.android.filament.EntityManager
import com.google.android.filament.IndexBuffer
import com.google.android.filament.LightManager
import com.google.android.filament.Material
import com.google.android.filament.MaterialInstance
import com.google.android.filament.RenderableManager
import com.google.android.filament.Renderer
import com.google.android.filament.Scene
import com.google.android.filament.SwapChain
import com.google.android.filament.TransformManager
import com.google.android.filament.VertexBuffer
import com.google.android.filament.View
import com.google.android.filament.Viewport
import com.google.android.filament.gltfio.AssetLoader
import com.google.android.filament.gltfio.FilamentAsset
import com.google.android.filament.gltfio.MaterialProvider
import com.google.android.filament.gltfio.ResourceLoader
import com.google.android.filament.gltfio.UbershaderProvider
import com.google.android.filament.utils.Utils
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.PI

class MaskRenderer(
    context: Context,
    maskAssetPath: String,
    private val rigProfile: MaskRigProfile,
) : Choreographer.FrameCallback {
    private val engine: Engine = Engine.create()
    private val renderer: Renderer = engine.createRenderer()
    private val scene: Scene = engine.createScene()
    private val view: View = engine.createView()
    private val renderableManager: RenderableManager = engine.renderableManager
    private val transformManager: TransformManager = engine.transformManager
    private val cameraEntity = EntityManager.get().create()
    private val camera: Camera = engine.createCamera(cameraEntity)
    private val lightEntity = EntityManager.get().create()
    private val materialProvider: MaterialProvider = UbershaderProvider(engine)
    private val assetLoader: AssetLoader = AssetLoader(engine, materialProvider, EntityManager.get())
    private val resourceLoader: ResourceLoader = ResourceLoader(engine)
    private val asset: FilamentAsset =
        requireNotNull(
            assetLoader.createAsset(FlutterAssetResolver.readDirectBuffer(context, maskAssetPath)),
        ) { "Failed to load mask asset: $maskAssetPath" }
    private val rawBaseTransform = buildBaseTransform(
        MaskTransform(
            translation = Vec3.ZERO,
            rotationDegrees = Vec3.ZERO,
            scale = 1.0,
        ),
    )
    private val canonicalBaseTransform = buildBaseTransform(rigProfile.canonicalTransform)
    private val latestSceneState = AtomicReference(
        MaskSceneState(
            pose = FacePose.hidden(),
            viewMode = MaskViewMode.FITTED,
            preset = MaskViewPreset.POSITIVE_Z,
            primitiveVisibility = emptyMap(),
            backfaceCulling = rigProfile.renderProfile.backfaceCulling,
            isFrontCamera = false,
            fittedProjection = null,
        ),
    )
    private val primitiveBindings = mutableListOf<PrimitiveBinding>()

    private var lastMaterialState: AppliedMaterialState? = null
    private var faceOccluder: FaceOccluderRenderable? = null
    private var swapChain: SwapChain? = null
    private var released = false
    private var frameScheduled = false

    companion object {
        init {
            Utils.init()
        }
    }

    init {
        resourceLoader.loadResources(asset)
        asset.releaseSourceData()
        scene.addEntities(asset.entities)
        collectPrimitiveBindings()
        faceOccluder = createFaceOccluder()

        LightManager.Builder(LightManager.Type.DIRECTIONAL)
            .color(1.0f, 0.98f, 0.96f)
            .intensity(65_000.0f)
            .direction(0.0f, -0.3f, -1.0f)
            .castShadows(false)
            .build(engine, lightEntity)
        scene.addEntity(lightEntity)

        view.scene = scene
        view.camera = camera
        view.blendMode = View.BlendMode.TRANSLUCENT
        view.viewport = Viewport(0, 0, 1, 1)
        renderer.clearOptions = Renderer.ClearOptions().apply {
            clear = true
            discard = false
            clearColor = floatArrayOf(0f, 0f, 0f, 0f)
        }
        updateCameraProjection(latestSceneState.get())
        applySceneState(latestSceneState.get())
    }

    fun attachSurface(surface: Surface, width: Int, height: Int) {
        swapChain?.let(engine::destroySwapChain)
        swapChain = engine.createSwapChain(surface)
        updateSurfaceSize(width, height)
        scheduleNextFrame()
    }

    fun updateSurfaceSize(width: Int, height: Int) {
        if (width <= 0 || height <= 0) return
        view.viewport = Viewport(0, 0, width, height)
        updateCameraProjection(latestSceneState.get())
    }

    fun detachSurface() {
        Choreographer.getInstance().removeFrameCallback(this)
        frameScheduled = false
        swapChain?.let(engine::destroySwapChain)
        swapChain = null
    }

    fun setSceneState(sceneState: MaskSceneState) {
        latestSceneState.set(sceneState)
    }

    fun release() {
        if (released) return
        released = true
        detachSurface()

        scene.removeEntities(asset.entities)
        faceOccluder?.let { occluder ->
            scene.removeEntity(occluder.entity)
            transformManager.destroy(occluder.entity)
            renderableManager.destroy(occluder.entity)
            engine.destroyMaterialInstance(occluder.materialInstance)
            engine.destroyVertexBuffer(occluder.vertexBuffer)
            engine.destroyIndexBuffer(occluder.indexBuffer)
            engine.destroyEntity(occluder.entity)
        }
        faceOccluder = null
        assetLoader.destroyAsset(asset)
        assetLoader.destroy()
        resourceLoader.destroy()
        materialProvider.destroyMaterials()
        engine.destroyEntity(lightEntity)
        engine.destroyCameraComponent(cameraEntity)
        engine.destroyEntity(cameraEntity)
        engine.destroyRenderer(renderer)
        engine.destroyView(view)
        engine.destroyScene(scene)
        engine.destroy()
    }

    override fun doFrame(frameTimeNanos: Long) {
        frameScheduled = false
        if (released) return

        val activeSwapChain = swapChain ?: return
        applySceneState(latestSceneState.get())
        if (renderer.beginFrame(activeSwapChain, frameTimeNanos)) {
            renderer.render(view)
            renderer.endFrame()
        }
        scheduleNextFrame()
    }

    private fun scheduleNextFrame() {
        if (released || frameScheduled || swapChain == null) return
        frameScheduled = true
        Choreographer.getInstance().postFrameCallback(this)
    }

    private fun updateCameraProjection(sceneState: MaskSceneState) {
        if (sceneState.viewMode == MaskViewMode.FITTED && sceneState.fittedProjection != null) {
            val projection = sceneState.fittedProjection
            camera.setCustomProjection(
                projection.projectionMatrix.toDoubleArray(),
                projection.nearPlane,
                projection.farPlane,
            )
            camera.lookAt(
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
                -1.0,
                0.0,
                1.0,
                0.0,
            )
            return
        }

        val mirrorFrontCamera = sceneState.viewMode == MaskViewMode.FITTED && sceneState.isFrontCamera
        val left = if (mirrorFrontCamera) 1.0 else -1.0
        val right = if (mirrorFrontCamera) -1.0 else 1.0
        camera.setProjection(
            Camera.Projection.ORTHO,
            left,
            right,
            -1.0,
            1.0,
            0.1,
            10.0,
        )
        camera.lookAt(
            0.0,
            0.0,
            3.0,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
            0.0,
        )
    }

    private fun collectPrimitiveBindings() {
        var globalPrimitiveIndex = 0
        asset.renderableEntities.forEach { entity ->
            val renderableInstance = renderableManager.getInstance(entity)
            if (renderableInstance == 0) return@forEach

            for (primitiveIndex in 0 until renderableManager.getPrimitiveCount(renderableInstance)) {
                primitiveBindings += PrimitiveBinding(
                    globalPrimitiveIndex = globalPrimitiveIndex++,
                    materialInstance = renderableManager.getMaterialInstanceAt(renderableInstance, primitiveIndex),
                )
            }
        }
    }

    private fun applySceneState(sceneState: MaskSceneState) {
        updateCameraProjection(sceneState)
        applyPose(sceneState)
        applyFaceOccluder(sceneState.faceOccluder)
        applyMaterialState(sceneState)
    }

    private fun createFaceOccluder(): FaceOccluderRenderable? {
        val baseMaterial = primitiveBindings.firstOrNull()?.materialInstance?.material ?: return null
        val geometry = FaceOccluderGeometry.fromCanonicalFace()
        val vertexData = ByteBuffer.allocateDirect(geometry.vertexCount * OCCLUDER_VERTEX_STRIDE_BYTES)
            .order(ByteOrder.nativeOrder())
            .asFloatBuffer()
            .apply {
                for (vertexIndex in 0 until geometry.vertexCount) {
                    val positionOffset = vertexIndex * 3
                    put(geometry.positions[positionOffset])
                    put(geometry.positions[positionOffset + 1])
                    put(geometry.positions[positionOffset + 2])
                    put(0f)
                    put(0f)
                    put(0f)
                    put(1f)
                    put(0f)
                    put(0f)
                    put(1f)
                    put(1f)
                    put(1f)
                    put(1f)
                }
                flip()
            }
        val indexData = ByteBuffer.allocateDirect(geometry.indices.size * 2)
            .order(ByteOrder.nativeOrder())
            .asShortBuffer()
            .apply {
                put(geometry.indices)
                flip()
            }
        val vertexBuffer = VertexBuffer.Builder()
            .bufferCount(1)
            .vertexCount(geometry.vertexCount)
            .attribute(VertexBuffer.VertexAttribute.POSITION, 0, VertexBuffer.AttributeType.FLOAT3, 0, OCCLUDER_VERTEX_STRIDE_BYTES)
            .attribute(VertexBuffer.VertexAttribute.TANGENTS, 0, VertexBuffer.AttributeType.FLOAT4, 12, OCCLUDER_VERTEX_STRIDE_BYTES)
            .attribute(VertexBuffer.VertexAttribute.UV0, 0, VertexBuffer.AttributeType.FLOAT2, 28, OCCLUDER_VERTEX_STRIDE_BYTES)
            .attribute(VertexBuffer.VertexAttribute.COLOR, 0, VertexBuffer.AttributeType.FLOAT4, 36, OCCLUDER_VERTEX_STRIDE_BYTES)
            .build(engine)
        vertexBuffer.setBufferAt(engine, 0, vertexData)
        val indexBuffer = IndexBuffer.Builder()
            .indexCount(geometry.indexCount)
            .bufferType(IndexBuffer.Builder.IndexType.USHORT)
            .build(engine)
        indexBuffer.setBuffer(engine, indexData)
        val materialInstance = baseMaterial.createInstance("face-depth-occluder").apply {
            setColorWrite(false)
            setDepthWrite(false)
            setDepthCulling(false)
            setCullingMode(Material.CullingMode.NONE)
            setDoubleSided(true)
        }
        val entity = EntityManager.get().create()
        RenderableManager.Builder(1)
            .geometry(0, RenderableManager.PrimitiveType.TRIANGLES, vertexBuffer, indexBuffer)
            .material(0, materialInstance)
            .boundingBox(
                Box(
                    geometry.center.x.toFloat(),
                    geometry.center.y.toFloat(),
                    geometry.center.z.toFloat(),
                    geometry.halfExtent.x.toFloat(),
                    geometry.halfExtent.y.toFloat(),
                    geometry.halfExtent.z.toFloat(),
                ),
            )
            .culling(false)
            .priority(0)
            .castShadows(false)
            .receiveShadows(false)
            .build(engine, entity)
        transformManager.create(entity)
        scene.addEntity(entity)
        return FaceOccluderRenderable(
            entity = entity,
            vertexBuffer = vertexBuffer,
            indexBuffer = indexBuffer,
            materialInstance = materialInstance,
        )
    }

    private fun applyFaceOccluder(occluderState: FaceOccluderState) {
        val occluder = faceOccluder ?: return
        val transformInstance = transformManager.getInstance(occluder.entity)
        if (transformInstance == 0) return

        val active = occluderState.active && occluderState.modelMatrix != null
        occluder.materialInstance.setColorWrite(false)
        occluder.materialInstance.setDepthWrite(active)
        occluder.materialInstance.setDepthCulling(active)
        if (active) {
            transformManager.setTransform(
                transformInstance,
                requireNotNull(occluderState.modelMatrix).toFloatArray(),
            )
        } else {
            transformManager.setTransform(
                transformInstance,
                Matrix4f.compose(
                    translation = Vec3(0.0, 0.0, 1_000.0),
                    rotation = Quaternion.identity(),
                    scale = uniformScaleVec(0.0001),
                ).toFloatArray(),
            )
        }
    }

    private fun applyMaterialState(sceneState: MaskSceneState) {
        val mirrorFrontCamera = sceneState.viewMode == MaskViewMode.FITTED && sceneState.isFrontCamera
        val visibility = if (sceneState.primitiveVisibility.isEmpty()) {
            primitiveBindings.associate { it.globalPrimitiveIndex to true }
        } else {
            sceneState.primitiveVisibility
        }

        val materialState = AppliedMaterialState(
            backfaceCulling = sceneState.backfaceCulling,
            mirrorX = mirrorFrontCamera,
            primitiveVisibility = visibility.toSortedMap(),
        )
        if (materialState == lastMaterialState) {
            return
        }

        primitiveBindings.forEach { binding ->
            val visible = visibility[binding.globalPrimitiveIndex] ?: true
            applyMaterialOverrides(
                materialInstance = binding.materialInstance,
                visible = visible,
                backfaceCulling = sceneState.backfaceCulling,
                mirrorX = mirrorFrontCamera,
            )
        }

        lastMaterialState = materialState
    }

    private fun applyMaterialOverrides(
        materialInstance: MaterialInstance,
        visible: Boolean,
        backfaceCulling: Boolean,
        mirrorX: Boolean,
    ) {
        materialInstance.setColorWrite(visible)
        materialInstance.setDepthWrite(visible)
        materialInstance.setDepthCulling(visible)

        if (backfaceCulling) {
            materialInstance.setCullingMode(
                if (mirrorX) Material.CullingMode.FRONT else Material.CullingMode.BACK,
            )
            materialInstance.setDoubleSided(rigProfile.renderProfile.doubleSidedOverride ?: false)
        } else {
            materialInstance.setCullingMode(Material.CullingMode.NONE)
            materialInstance.setDoubleSided(true)
        }
    }

    private fun applyPose(sceneState: MaskSceneState) {
        val transformInstance = transformManager.getInstance(asset.root)
        if (transformInstance == 0) return

        if (sceneState.viewMode == MaskViewMode.FITTED) {
            val fittedMatrix = sceneState.pose.modelMatrix?.toFloatArray()
                ?: Matrix4f.compose(
                    translation = sceneState.pose.position,
                    rotation = sceneState.pose.rotation,
                    scale = sceneState.pose.scale,
                ).toFloatArray()
            transformManager.setTransform(transformInstance, fittedMatrix)
            return
        }

        val model = FloatArray(16)
        Matrix.setIdentityM(model, 0)
        Matrix.translateM(
            model,
            0,
            sceneState.pose.position.x.toFloat(),
            sceneState.pose.position.y.toFloat(),
            sceneState.pose.position.z.toFloat(),
        )
        val (axis, angleRadians) = sceneState.pose.rotation.toAxisAngle()
        Matrix.rotateM(
            model,
            0,
            (angleRadians * 180.0 / PI).toFloat(),
            axis.x.toFloat(),
            axis.y.toFloat(),
            axis.z.toFloat(),
        )
        Matrix.scaleM(
            model,
            0,
            sceneState.pose.scale.x.toFloat(),
            sceneState.pose.scale.y.toFloat(),
            sceneState.pose.scale.z.toFloat(),
        )

        val baseTransform = when (sceneState.viewMode) {
            MaskViewMode.RAW -> rawBaseTransform
            MaskViewMode.CANONICAL, MaskViewMode.FITTED -> canonicalBaseTransform
        }

        val result = FloatArray(16)
        Matrix.multiplyMM(result, 0, model, 0, baseTransform, 0)
        transformManager.setTransform(transformInstance, result)
    }

    private fun buildBaseTransform(transform: MaskTransform): FloatArray {
        val matrix = FloatArray(16)
        Matrix.setIdentityM(matrix, 0)
        Matrix.translateM(
            matrix,
            0,
            transform.translation.x.toFloat(),
            transform.translation.y.toFloat(),
            transform.translation.z.toFloat(),
        )
        Matrix.rotateM(matrix, 0, transform.rotationDegrees.x.toFloat(), 1f, 0f, 0f)
        Matrix.rotateM(matrix, 0, transform.rotationDegrees.y.toFloat(), 0f, 1f, 0f)
        Matrix.rotateM(matrix, 0, transform.rotationDegrees.z.toFloat(), 0f, 0f, 1f)
        Matrix.scaleM(
            matrix,
            0,
            transform.scale.toFloat(),
            transform.scale.toFloat(),
            transform.scale.toFloat(),
        )
        return matrix
    }
}

private data class PrimitiveBinding(
    val globalPrimitiveIndex: Int,
    val materialInstance: MaterialInstance,
)

private data class FaceOccluderRenderable(
    val entity: Int,
    val vertexBuffer: VertexBuffer,
    val indexBuffer: IndexBuffer,
    val materialInstance: MaterialInstance,
)

private data class AppliedMaterialState(
    val backfaceCulling: Boolean,
    val mirrorX: Boolean,
    val primitiveVisibility: Map<Int, Boolean>,
)

private const val OCCLUDER_VERTEX_STRIDE_BYTES = 52
