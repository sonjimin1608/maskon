package com.maskon.maskon_core

import android.graphics.BitmapFactory
import android.graphics.Matrix as AndroidMatrix
import android.graphics.SurfaceTexture
import android.os.SystemClock
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.EGLContext
import android.opengl.EGLDisplay
import android.opengl.EGLExt
import android.opengl.EGLSurface
import android.opengl.GLES11Ext
import android.opengl.GLES20
import android.opengl.GLUtils
import android.opengl.Matrix
import android.view.Surface
import androidx.camera.core.CameraEffect
import com.google.mediapipe.tasks.components.containers.NormalizedLandmark
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.nio.ShortBuffer
import kotlin.math.abs

/**
 * GLES compositor used by the CameraX effect path.
 *
 * It renders the camera OES texture to CameraX output surfaces. For video
 * outputs it additionally draws the current face-patch mesh on top, so the
 * encoder receives camera + mask without per-frame PixelCopy/Bitmap capture.
 */
internal class GpuCameraMaskCompositor {
    data class CameraInput(
        val surface: Surface,
        val surfaceTexture: SurfaceTexture,
        val textureId: Int,
    )

    private data class RenderTarget(
        val id: Int,
        val targets: Int,
        val width: Int,
        val height: Int,
        val sensorToBufferTransform: AndroidMatrix,
        val eglSurface: EGLSurface,
        val textureTransform: FloatArray = FloatArray(MATRIX_SIZE),
        val inverseTextureTransform: FloatArray = FloatArray(MATRIX_SIZE),
    )

    private class FacePatchMesh(
        val vertexCount: Int,
        val uvs: FloatArray,
        val parentA: IntArray,
        val parentB: IntArray,
        val indices: ShortBuffer,
        val vertexBuffer: FloatBuffer,
        val packedVertices: FloatArray,
        val indexCount: Int,
        val textureId: Int,
    ) {
        var visible: Boolean = false
    }

    private val cameraQuadBuffer: FloatBuffer = ByteBuffer
        .allocateDirect(CAMERA_QUAD_VERTICES.size * FLOAT_SIZE_BYTES)
        .order(ByteOrder.nativeOrder())
        .asFloatBuffer()
        .apply {
            put(CAMERA_QUAD_VERTICES)
            position(0)
        }

    private val cameraTransform = FloatArray(MATRIX_SIZE)
    private val identityTransform = FloatArray(MATRIX_SIZE)
    private val mappedLandmarkPoint = FloatArray(2)
    private val textureInputPoint = FloatArray(4)
    private val textureOutputPoint = FloatArray(4)
    private val mouthInteriorPackedVertices = FloatArray(MOUTH_INTERIOR_VERTEX_COUNT * MASK_VERTEX_STRIDE_FLOATS)
    private val mouthInteriorVertexBuffer: FloatBuffer = ByteBuffer
        .allocateDirect(mouthInteriorPackedVertices.size * FLOAT_SIZE_BYTES)
        .order(ByteOrder.nativeOrder())
        .asFloatBuffer()
    private val mouthInteriorIndexBuffer: ShortBuffer = buildMouthInteriorIndexBuffer()
    private val renderTargets = LinkedHashMap<Int, RenderTarget>()

    private var nextTargetId: Int = 1
    private var eglDisplay: EGLDisplay = EGL14.EGL_NO_DISPLAY
    private var eglContext: EGLContext = EGL14.EGL_NO_CONTEXT
    private var eglConfig: EGLConfig? = null
    private var pbufferSurface: EGLSurface = EGL14.EGL_NO_SURFACE

    private var cameraProgramId: Int = 0
    private var maskProgramId: Int = 0
    private var cameraTextureId: Int = 0
    private var mouthInteriorTextureId: Int = 0
    private var cameraPositionHandle: Int = -1
    private var cameraTextureCoordHandle: Int = -1
    private var cameraTextureTransformHandle: Int = -1
    private var cameraTextureHandle: Int = -1
    private var maskPositionHandle: Int = -1
    private var maskTextureCoordHandle: Int = -1
    private var maskTextureHandle: Int = -1

    private var cameraSurfaceTexture: SurfaceTexture? = null
    private var cameraSurface: Surface? = null
    private var facePatchMesh: FacePatchMesh? = null
    private var latestFacePatchSnapshot: MaskFilamentRenderer.RecordingStateSnapshot? = null
    private var mouthInteriorVisible: Boolean = false
    private var cameraBufferWidth: Int = 0
    private var cameraBufferHeight: Int = 0

    init {
        Matrix.setIdentityM(cameraTransform, 0)
        Matrix.setIdentityM(identityTransform, 0)
    }

    fun initialize(cameraBufferWidth: Int, cameraBufferHeight: Int): CameraInput {
        if (eglDisplay == EGL14.EGL_NO_DISPLAY) {
            initializeEgl()
            makeCurrent(pbufferSurface)
            initializeGlObjects()
            initializeCameraInput(cameraBufferWidth, cameraBufferHeight)
        }
        return currentCameraInput()
    }

    fun setOnFrameAvailableListener(listener: SurfaceTexture.OnFrameAvailableListener?) {
        cameraSurfaceTexture?.setOnFrameAvailableListener(listener)
    }

    fun attachOutputSurface(
        targets: Int,
        surface: Surface,
        width: Int,
        height: Int,
        sensorToBufferTransform: AndroidMatrix,
    ): Int {
        ensureInitialized()
        val eglSurface = EGL14.eglCreateWindowSurface(
            eglDisplay,
            eglConfig,
            surface,
            intArrayOf(EGL14.EGL_NONE),
            0,
        )
        checkEgl("eglCreateWindowSurface")
        val id = nextTargetId++
        renderTargets[id] = RenderTarget(
            id = id,
            targets = targets,
            width = width,
            height = height,
            sensorToBufferTransform = AndroidMatrix(sensorToBufferTransform),
            eglSurface = eglSurface,
            textureTransform = identityTransform.copyOf(),
            inverseTextureTransform = identityTransform.copyOf(),
        )
        return id
    }

    fun detachOutputSurface(id: Int) {
        val target = renderTargets.remove(id) ?: return
        EGL14.eglDestroySurface(eglDisplay, target.eglSurface)
    }

    fun updateCameraFrame(): Long {
        ensureInitialized()
        makeCurrent(pbufferSurface)
        val surfaceTexture = cameraSurfaceTexture
            ?: throw IllegalStateException("Camera input is not initialized.")
        surfaceTexture.updateTexImage()
        surfaceTexture.getTransformMatrix(cameraTransform)
        return surfaceTexture.timestamp
    }

    fun copyCameraTransform(outMatrix: FloatArray) {
        require(outMatrix.size >= MATRIX_SIZE) {
            "Camera transform requires at least $MATRIX_SIZE floats."
        }
        System.arraycopy(cameraTransform, 0, outMatrix, 0, MATRIX_SIZE)
    }

    fun setTargetTransform(id: Int, matrix: FloatArray) {
        require(matrix.size >= MATRIX_SIZE) {
            "Target transform requires at least $MATRIX_SIZE floats."
        }
        val target = renderTargets[id] ?: return
        System.arraycopy(matrix, 0, target.textureTransform, 0, MATRIX_SIZE)
        if (!Matrix.invertM(target.inverseTextureTransform, 0, matrix, 0)) {
            Matrix.setIdentityM(target.inverseTextureTransform, 0)
        }
    }

    fun loadFacePatchBundle(bundleDir: File) {
        ensureInitialized()
        makeCurrent(pbufferSurface)
        facePatchMesh?.let(::deleteFacePatchMesh)
        facePatchMesh = null
        mouthInteriorVisible = false

        val uvs = readFloatArray(File(bundleDir, "mask.uvs.bin"))
        require(uvs.size >= BASE_VERT_COUNT * 2 && uvs.size % 2 == 0) {
            "mask.uvs.bin has invalid float2 count: ${uvs.size / 2}"
        }
        val vertexCount = uvs.size / 2
        val parentPairs = readIntArray(File(bundleDir, "mask.parent_map.bin"))
        val newVertexCount = vertexCount - BASE_VERT_COUNT
        require(parentPairs.size == newVertexCount * 2) {
            "mask.parent_map.bin parent count mismatch: ${parentPairs.size / 2} != $newVertexCount"
        }
        val parentA = IntArray(newVertexCount)
        val parentB = IntArray(newVertexCount)
        for (index in 0 until newVertexCount) {
            val a = parentPairs[index * 2]
            val b = parentPairs[index * 2 + 1]
            require(a in 0 until BASE_VERT_COUNT && b in 0 until BASE_VERT_COUNT) {
                "mask.parent_map.bin parent out of range: $a/$b"
            }
            parentA[index] = a
            parentB[index] = b
        }
        val indices = readIntArray(File(bundleDir, "mask.indices.bin"))
        require(indices.isNotEmpty() && indices.size % 3 == 0) {
            "mask.indices.bin must contain triangles."
        }
        val indexBuffer = ByteBuffer
            .allocateDirect(indices.size * SHORT_SIZE_BYTES)
            .order(ByteOrder.nativeOrder())
            .asShortBuffer()
        for (index in indices.indices) {
            val value = indices[index]
            require(value in 0 until vertexCount) {
                "mask.indices.bin index[$index]=$value out of range 0..${vertexCount - 1}"
            }
            indexBuffer.put(value.toShort())
        }
        indexBuffer.position(0)

        val textureId = loadTexture(File(bundleDir, "mask.face.jpg"))
        val packedVertices = FloatArray(vertexCount * MASK_VERTEX_STRIDE_FLOATS)
        for (index in 0 until vertexCount) {
            val src = index * 2
            val dst = index * MASK_VERTEX_STRIDE_FLOATS
            packedVertices[dst] = uvs[src] * 2f - 1f
            packedVertices[dst + 1] = 1f - uvs[src + 1] * 2f
            packedVertices[dst + 2] = uvs[src]
            packedVertices[dst + 3] = 1f - uvs[src + 1]
        }
        val vertexBuffer = ByteBuffer
            .allocateDirect(packedVertices.size * FLOAT_SIZE_BYTES)
            .order(ByteOrder.nativeOrder())
            .asFloatBuffer()
        vertexBuffer.put(packedVertices)
        vertexBuffer.position(0)

        facePatchMesh = FacePatchMesh(
            vertexCount = vertexCount,
            uvs = uvs,
            parentA = parentA,
            parentB = parentB,
            indices = indexBuffer,
            vertexBuffer = vertexBuffer,
            packedVertices = packedVertices,
            indexCount = indices.size,
            textureId = textureId,
        )
    }

    fun updateFacePatch(snapshot: MaskFilamentRenderer.RecordingStateSnapshot?) {
        latestFacePatchSnapshot = snapshot
        if (!snapshot.isRenderable()) {
            facePatchMesh?.visible = false
            mouthInteriorVisible = false
        }
    }

    fun renderCameraFrame(presentationTimeNanos: Long) {
        ensureInitialized()
        for (target in renderTargets.values.toList()) {
            renderCameraToTarget(target, presentationTimeNanos)
        }
    }

    fun release() {
        val displayAvailable = eglDisplay != EGL14.EGL_NO_DISPLAY
        if (displayAvailable) {
            if (pbufferSurface != EGL14.EGL_NO_SURFACE &&
                eglContext != EGL14.EGL_NO_CONTEXT
            ) {
                makeCurrent(pbufferSurface)
            }
            for (id in renderTargets.keys.toList()) {
                detachOutputSurface(id)
            }
        }

        cameraSurface?.release()
        cameraSurface = null
        cameraSurfaceTexture?.release()
        cameraSurfaceTexture = null

        if (displayAvailable) {
            facePatchMesh?.let(::deleteFacePatchMesh)
            facePatchMesh = null
            if (cameraTextureId != 0) {
                GLES20.glDeleteTextures(1, intArrayOf(cameraTextureId), 0)
                cameraTextureId = 0
            }
            if (mouthInteriorTextureId != 0) {
                GLES20.glDeleteTextures(1, intArrayOf(mouthInteriorTextureId), 0)
                mouthInteriorTextureId = 0
            }
            if (cameraProgramId != 0) {
                GLES20.glDeleteProgram(cameraProgramId)
                cameraProgramId = 0
            }
            if (maskProgramId != 0) {
                GLES20.glDeleteProgram(maskProgramId)
                maskProgramId = 0
            }
            EGL14.eglMakeCurrent(
                eglDisplay,
                EGL14.EGL_NO_SURFACE,
                EGL14.EGL_NO_SURFACE,
                EGL14.EGL_NO_CONTEXT,
            )
            if (pbufferSurface != EGL14.EGL_NO_SURFACE) {
                EGL14.eglDestroySurface(eglDisplay, pbufferSurface)
                pbufferSurface = EGL14.EGL_NO_SURFACE
            }
            if (eglContext != EGL14.EGL_NO_CONTEXT) {
                EGL14.eglDestroyContext(eglDisplay, eglContext)
                eglContext = EGL14.EGL_NO_CONTEXT
            }
            EGL14.eglTerminate(eglDisplay)
            eglDisplay = EGL14.EGL_NO_DISPLAY
        }

        eglConfig = null
        cameraPositionHandle = -1
        cameraTextureCoordHandle = -1
        cameraTextureTransformHandle = -1
        cameraTextureHandle = -1
        maskPositionHandle = -1
        maskTextureCoordHandle = -1
        maskTextureHandle = -1
        mouthInteriorVisible = false
    }

    private fun MaskFilamentRenderer.RecordingStateSnapshot?.isRenderable(): Boolean =
        this != null && isMaskLoaded

    private fun writeLandmarkVertex(
        mesh: FacePatchMesh,
        index: Int,
        landmark: NormalizedLandmark,
        viewport: MaskFilamentRenderer.LandmarkViewportSnapshot,
    ) {
        val dst = index * MASK_VERTEX_STRIDE_FLOATS
        val x = viewport.mapX(landmark.x())
        val y = viewport.mapY(landmark.y())
        mesh.packedVertices[dst] = x * 2f - 1f
        mesh.packedVertices[dst + 1] = 1f - y * 2f
    }

    private fun writeMappedLandmarkVertex(
        mesh: FacePatchMesh,
        index: Int,
        landmark: NormalizedLandmark,
        analysisToTargetTransform: AndroidMatrix,
        analysisImageWidth: Int,
        analysisImageHeight: Int,
        targetWidth: Int,
        targetHeight: Int,
    ) {
        mappedLandmarkPoint[0] = landmark.x() * analysisImageWidth.toFloat()
        mappedLandmarkPoint[1] = landmark.y() * analysisImageHeight.toFloat()
        analysisToTargetTransform.mapPoints(mappedLandmarkPoint)
        val x = mappedLandmarkPoint[0] / targetWidth.toFloat()
        val y = mappedLandmarkPoint[1] / targetHeight.toFloat()
        val dst = index * MASK_VERTEX_STRIDE_FLOATS
        mesh.packedVertices[dst] = x * 2f - 1f
        mesh.packedVertices[dst + 1] = 1f - y * 2f
    }

    private fun writeTextureMappedLandmarkVertex(
        mesh: FacePatchMesh,
        index: Int,
        landmark: NormalizedLandmark,
        viewport: MaskFilamentRenderer.LandmarkViewportSnapshot,
        inverseTextureTransform: FloatArray,
    ) {
        val inputX = viewport.mapX(landmark.x())
        val inputY = viewport.mapY(landmark.y())
        textureInputPoint[0] = inputX
        textureInputPoint[1] = 1f - inputY
        textureInputPoint[2] = 0f
        textureInputPoint[3] = 1f
        Matrix.multiplyMV(textureOutputPoint, 0, inverseTextureTransform, 0, textureInputPoint, 0)
        val w = textureOutputPoint[3].takeIf { kotlin.math.abs(it) > MATRIX_W_EPSILON } ?: 1f
        val outputX = textureOutputPoint[0] / w
        val outputTextureY = textureOutputPoint[1] / w
        val dst = index * MASK_VERTEX_STRIDE_FLOATS
        mesh.packedVertices[dst] = outputX * 2f - 1f
        mesh.packedVertices[dst + 1] = outputTextureY * 2f - 1f
    }

    private fun initializeEgl() {
        eglDisplay = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
        if (eglDisplay == EGL14.EGL_NO_DISPLAY) {
            throw IllegalStateException("Unable to get EGL display.")
        }
        val version = IntArray(2)
        if (!EGL14.eglInitialize(eglDisplay, version, 0, version, 1)) {
            throw IllegalStateException("Unable to initialize EGL.")
        }

        val configs = arrayOfNulls<EGLConfig>(1)
        val configCount = IntArray(1)
        val configAttributes = intArrayOf(
            EGL14.EGL_RENDERABLE_TYPE,
            EGL14.EGL_OPENGL_ES2_BIT,
            EGL14.EGL_SURFACE_TYPE,
            EGL14.EGL_WINDOW_BIT or EGL14.EGL_PBUFFER_BIT,
            EGL14.EGL_RED_SIZE,
            8,
            EGL14.EGL_GREEN_SIZE,
            8,
            EGL14.EGL_BLUE_SIZE,
            8,
            EGL14.EGL_ALPHA_SIZE,
            8,
            EGL_RECORDABLE_ANDROID,
            1,
            EGL14.EGL_NONE,
        )
        if (!EGL14.eglChooseConfig(
                eglDisplay,
                configAttributes,
                0,
                configs,
                0,
                configs.size,
                configCount,
                0,
            ) ||
            configCount[0] <= 0
        ) {
            throw IllegalStateException("Unable to choose EGL config.")
        }
        eglConfig = configs[0] ?: throw IllegalStateException("EGL config is null.")

        val contextAttributes = intArrayOf(
            EGL14.EGL_CONTEXT_CLIENT_VERSION,
            2,
            EGL14.EGL_NONE,
        )
        eglContext = EGL14.eglCreateContext(
            eglDisplay,
            eglConfig,
            EGL14.EGL_NO_CONTEXT,
            contextAttributes,
            0,
        )
        checkEgl("eglCreateContext")

        pbufferSurface = EGL14.eglCreatePbufferSurface(
            eglDisplay,
            eglConfig,
            intArrayOf(EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE),
            0,
        )
        checkEgl("eglCreatePbufferSurface")
    }

    private fun initializeGlObjects() {
        cameraProgramId = createProgram(CAMERA_VERTEX_SHADER, CAMERA_FRAGMENT_SHADER)
        cameraPositionHandle = GLES20.glGetAttribLocation(cameraProgramId, "aPosition")
        cameraTextureCoordHandle = GLES20.glGetAttribLocation(cameraProgramId, "aTextureCoord")
        cameraTextureTransformHandle = GLES20.glGetUniformLocation(cameraProgramId, "uTexTransform")
        cameraTextureHandle = GLES20.glGetUniformLocation(cameraProgramId, "uCameraTexture")

        maskProgramId = createProgram(MASK_VERTEX_SHADER, MASK_FRAGMENT_SHADER)
        maskPositionHandle = GLES20.glGetAttribLocation(maskProgramId, "aPosition")
        maskTextureCoordHandle = GLES20.glGetAttribLocation(maskProgramId, "aTextureCoord")
        maskTextureHandle = GLES20.glGetUniformLocation(maskProgramId, "uMaskTexture")
        if (cameraPositionHandle < 0 ||
            cameraTextureCoordHandle < 0 ||
            cameraTextureTransformHandle < 0 ||
            cameraTextureHandle < 0 ||
            maskPositionHandle < 0 ||
            maskTextureCoordHandle < 0 ||
            maskTextureHandle < 0
        ) {
            throw IllegalStateException("Shader handles are incomplete.")
        }

        cameraTextureId = createExternalOesTexture()
        mouthInteriorTextureId = createSolidTexture(
            red = MOUTH_INTERIOR_COLOR_R,
            green = MOUTH_INTERIOR_COLOR_G,
            blue = MOUTH_INTERIOR_COLOR_B,
            alpha = MOUTH_INTERIOR_ALPHA,
        )
        checkGl("initializeGlObjects")
    }

    private fun initializeCameraInput(width: Int, height: Int) {
        cameraBufferWidth = width
        cameraBufferHeight = height
        val surfaceTexture = SurfaceTexture(cameraTextureId).apply {
            setDefaultBufferSize(width, height)
        }
        cameraSurfaceTexture = surfaceTexture
        cameraSurface = Surface(surfaceTexture)
    }

    private fun currentCameraInput(): CameraInput {
        val surfaceTexture = cameraSurfaceTexture
            ?: throw IllegalStateException("Camera SurfaceTexture is not initialized.")
        val surface = cameraSurface
            ?: throw IllegalStateException("Camera Surface is not initialized.")
        return CameraInput(surface, surfaceTexture, cameraTextureId)
    }

    private fun renderCameraToTarget(target: RenderTarget, presentationTimeNanos: Long) {
        makeCurrent(target.eglSurface)
        val isVideoTarget = (target.targets and CameraEffect.VIDEO_CAPTURE) != 0
        val facePatchReady = if (isVideoTarget && hasFreshRecordingFaceResult()) {
            updateFacePatchForTarget(target)
        } else {
            false
        }

        GLES20.glViewport(0, 0, target.width, target.height)
        GLES20.glDisable(GLES20.GL_BLEND)

        if (isVideoTarget && !facePatchReady) {
            clearVideoPrivacyCover()
        } else {
            drawCameraFrame(target)
            if (isVideoTarget) {
                drawFacePatchOverlay()
                drawMouthInteriorOverlay()
            }
        }

        if (isVideoTarget) {
            EGLExt.eglPresentationTimeANDROID(
                eglDisplay,
                target.eglSurface,
                presentationTimeNanos,
            )
        }
        if (!EGL14.eglSwapBuffers(eglDisplay, target.eglSurface)) {
            checkEgl("eglSwapBuffers")
        }
        checkGl("renderCameraToTarget")
    }

    private fun drawCameraFrame(target: RenderTarget) {
        GLES20.glClearColor(0f, 0f, 0f, 1f)
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)

        GLES20.glUseProgram(cameraProgramId)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, cameraTextureId)
        GLES20.glUniform1i(cameraTextureHandle, 0)
        GLES20.glUniformMatrix4fv(cameraTextureTransformHandle, 1, false, target.textureTransform, 0)

        cameraQuadBuffer.position(CAMERA_POSITION_OFFSET)
        GLES20.glEnableVertexAttribArray(cameraPositionHandle)
        GLES20.glVertexAttribPointer(
            cameraPositionHandle,
            POSITION_COMPONENTS,
            GLES20.GL_FLOAT,
            false,
            CAMERA_STRIDE_BYTES,
            cameraQuadBuffer,
        )
        cameraQuadBuffer.position(CAMERA_TEXTURE_OFFSET)
        GLES20.glEnableVertexAttribArray(cameraTextureCoordHandle)
        GLES20.glVertexAttribPointer(
            cameraTextureCoordHandle,
            TEXTURE_COMPONENTS,
            GLES20.GL_FLOAT,
            false,
            CAMERA_STRIDE_BYTES,
            cameraQuadBuffer,
        )

        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, CAMERA_VERTEX_COUNT)
        GLES20.glDisableVertexAttribArray(cameraPositionHandle)
        GLES20.glDisableVertexAttribArray(cameraTextureCoordHandle)
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, 0)
    }

    private fun clearVideoPrivacyCover() {
        GLES20.glClearColor(
            VIDEO_PRIVACY_COVER_R,
            VIDEO_PRIVACY_COVER_G,
            VIDEO_PRIVACY_COVER_B,
            VIDEO_PRIVACY_COVER_A,
        )
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
    }

    private fun hasFreshRecordingFaceResult(): Boolean {
        val result = latestFacePatchSnapshot?.latestFaceResult ?: return false
        val landmarks = result.faceLandmarks().firstOrNull() ?: return false
        if (landmarks.size < BASE_VERT_COUNT) return false
        return SystemClock.uptimeMillis() - result.timestampMs() <= RECORDING_FACE_RESULT_STALE_MS
    }

    private fun drawFacePatchOverlay() {
        val mesh = facePatchMesh ?: return
        if (!mesh.visible) return
        GLES20.glEnable(GLES20.GL_BLEND)
        GLES20.glBlendFunc(GLES20.GL_SRC_ALPHA, GLES20.GL_ONE_MINUS_SRC_ALPHA)
        GLES20.glUseProgram(maskProgramId)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE1)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, mesh.textureId)
        GLES20.glUniform1i(maskTextureHandle, 1)

        mesh.vertexBuffer.position(MASK_POSITION_OFFSET)
        GLES20.glEnableVertexAttribArray(maskPositionHandle)
        GLES20.glVertexAttribPointer(
            maskPositionHandle,
            POSITION_COMPONENTS,
            GLES20.GL_FLOAT,
            false,
            MASK_VERTEX_STRIDE_BYTES,
            mesh.vertexBuffer,
        )
        mesh.vertexBuffer.position(MASK_TEXTURE_OFFSET)
        GLES20.glEnableVertexAttribArray(maskTextureCoordHandle)
        GLES20.glVertexAttribPointer(
            maskTextureCoordHandle,
            TEXTURE_COMPONENTS,
            GLES20.GL_FLOAT,
            false,
            MASK_VERTEX_STRIDE_BYTES,
            mesh.vertexBuffer,
        )

        mesh.indices.position(0)
        GLES20.glDrawElements(
            GLES20.GL_TRIANGLES,
            mesh.indexCount,
            GLES20.GL_UNSIGNED_SHORT,
            mesh.indices,
        )
        GLES20.glDisableVertexAttribArray(maskPositionHandle)
        GLES20.glDisableVertexAttribArray(maskTextureCoordHandle)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, 0)
        GLES20.glDisable(GLES20.GL_BLEND)
    }

    private fun drawMouthInteriorOverlay() {
        if (!mouthInteriorVisible || mouthInteriorTextureId == 0) return
        GLES20.glEnable(GLES20.GL_BLEND)
        GLES20.glBlendFunc(GLES20.GL_SRC_ALPHA, GLES20.GL_ONE_MINUS_SRC_ALPHA)
        GLES20.glUseProgram(maskProgramId)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE1)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, mouthInteriorTextureId)
        GLES20.glUniform1i(maskTextureHandle, 1)

        mouthInteriorVertexBuffer.position(MASK_POSITION_OFFSET)
        GLES20.glEnableVertexAttribArray(maskPositionHandle)
        GLES20.glVertexAttribPointer(
            maskPositionHandle,
            POSITION_COMPONENTS,
            GLES20.GL_FLOAT,
            false,
            MASK_VERTEX_STRIDE_BYTES,
            mouthInteriorVertexBuffer,
        )
        mouthInteriorVertexBuffer.position(MASK_TEXTURE_OFFSET)
        GLES20.glEnableVertexAttribArray(maskTextureCoordHandle)
        GLES20.glVertexAttribPointer(
            maskTextureCoordHandle,
            TEXTURE_COMPONENTS,
            GLES20.GL_FLOAT,
            false,
            MASK_VERTEX_STRIDE_BYTES,
            mouthInteriorVertexBuffer,
        )

        mouthInteriorIndexBuffer.position(0)
        GLES20.glDrawElements(
            GLES20.GL_TRIANGLES,
            MOUTH_INTERIOR_INDEX_COUNT,
            GLES20.GL_UNSIGNED_SHORT,
            mouthInteriorIndexBuffer,
        )
        GLES20.glDisableVertexAttribArray(maskPositionHandle)
        GLES20.glDisableVertexAttribArray(maskTextureCoordHandle)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, 0)
        GLES20.glDisable(GLES20.GL_BLEND)
    }

    private fun updateFacePatchForTarget(target: RenderTarget): Boolean {
        val mesh = facePatchMesh ?: run {
            mouthInteriorVisible = false
            return false
        }
        val snapshot = latestFacePatchSnapshot ?: run {
            mesh.visible = false
            mouthInteriorVisible = false
            return false
        }
        if (!snapshot.isRenderable()) {
            mesh.visible = false
            mouthInteriorVisible = false
            return false
        }
        val faceResult = snapshot.latestFaceResult
        val landmarks = faceResult?.faceLandmarks()?.firstOrNull()
        if (landmarks == null || landmarks.size < BASE_VERT_COUNT) {
            if (applyPreviewFacePatchGeometry(mesh, snapshot.facePatchGeometry)) {
                updateMouthInteriorOverlay(mesh, snapshot)
                uploadFacePatchMesh(mesh)
                return true
            }
            mesh.visible = false
            mouthInteriorVisible = false
            return false
        }
        val analysisToTargetTransform = buildAnalysisToTargetTransform(snapshot, target)
        if (analysisToTargetTransform != null) {
            for (index in 0 until BASE_VERT_COUNT) {
                writeMappedLandmarkVertex(
                    mesh = mesh,
                    index = index,
                    landmark = landmarks[index],
                    analysisToTargetTransform = analysisToTargetTransform,
                    analysisImageWidth = snapshot.analysisImageWidth,
                    analysisImageHeight = snapshot.analysisImageHeight,
                    targetWidth = target.width,
                    targetHeight = target.height,
                )
            }
        } else {
            val cameraInputViewport = buildCameraInputViewport(snapshot)
            if (cameraInputViewport != null) {
                for (index in 0 until BASE_VERT_COUNT) {
                    writeTextureMappedLandmarkVertex(
                        mesh = mesh,
                        index = index,
                        landmark = landmarks[index],
                        viewport = cameraInputViewport,
                        inverseTextureTransform = target.inverseTextureTransform,
                    )
                }
            } else {
                val viewport = buildVideoTargetViewport(snapshot, target)
                for (index in 0 until BASE_VERT_COUNT) {
                    writeLandmarkVertex(mesh, index, landmarks[index], viewport)
                }
            }
        }
        for (index in mesh.parentA.indices) {
            val dstIndex = BASE_VERT_COUNT + index
            val dst = dstIndex * MASK_VERTEX_STRIDE_FLOATS
            val a = mesh.parentA[index] * MASK_VERTEX_STRIDE_FLOATS
            val b = mesh.parentB[index] * MASK_VERTEX_STRIDE_FLOATS
            mesh.packedVertices[dst] = (mesh.packedVertices[a] + mesh.packedVertices[b]) * 0.5f
            mesh.packedVertices[dst + 1] = (mesh.packedVertices[a + 1] + mesh.packedVertices[b + 1]) * 0.5f
        }
        updateMouthInteriorOverlay(mesh, snapshot)
        uploadFacePatchMesh(mesh)
        return true
    }

    private fun updateMouthInteriorOverlay(
        mesh: FacePatchMesh,
        snapshot: MaskFilamentRenderer.RecordingStateSnapshot,
    ) {
        if (!snapshot.mouthInteriorOverlayEnabled || mesh.vertexCount < BASE_VERT_COUNT) {
            mouthInteriorVisible = false
            return
        }
        val openRatio = mouthInteriorOpenRatio(mesh)
        val minOpenRatio = if (mouthInteriorVisible) {
            MOUTH_INTERIOR_HIDE_OPEN_RATIO
        } else {
            MOUTH_INTERIOR_SHOW_OPEN_RATIO
        }
        if (!openRatio.isFinite() || openRatio < minOpenRatio) {
            mouthInteriorVisible = false
            return
        }

        var centerX = 0f
        var centerY = 0f
        for (landmarkIndex in MOUTH_INTERIOR_RING_INDICES) {
            val src = landmarkIndex * MASK_VERTEX_STRIDE_FLOATS
            centerX += mesh.packedVertices[src]
            centerY += mesh.packedVertices[src + 1]
        }
        val invCount = 1f / MOUTH_INTERIOR_RING_INDICES.size.toFloat()
        centerX *= invCount
        centerY *= invCount

        mouthInteriorPackedVertices[0] = centerX
        mouthInteriorPackedVertices[1] = centerY
        mouthInteriorPackedVertices[2] = MOUTH_INTERIOR_TEXTURE_UV
        mouthInteriorPackedVertices[3] = MOUTH_INTERIOR_TEXTURE_UV

        var dst = MASK_VERTEX_STRIDE_FLOATS
        for (landmarkIndex in MOUTH_INTERIOR_RING_INDICES) {
            val src = landmarkIndex * MASK_VERTEX_STRIDE_FLOATS
            val x = mesh.packedVertices[src]
            val y = mesh.packedVertices[src + 1]
            mouthInteriorPackedVertices[dst] = centerX + (x - centerX) * MOUTH_INTERIOR_RING_EXPAND
            mouthInteriorPackedVertices[dst + 1] = centerY + (y - centerY) * MOUTH_INTERIOR_RING_EXPAND
            mouthInteriorPackedVertices[dst + 2] = MOUTH_INTERIOR_TEXTURE_UV
            mouthInteriorPackedVertices[dst + 3] = MOUTH_INTERIOR_TEXTURE_UV
            dst += MASK_VERTEX_STRIDE_FLOATS
        }

        mouthInteriorVertexBuffer.position(0)
        mouthInteriorVertexBuffer.put(mouthInteriorPackedVertices)
        mouthInteriorVertexBuffer.position(0)
        mouthInteriorVisible = true
    }

    private fun mouthInteriorOpenRatio(mesh: FacePatchMesh): Float {
        val upper = MOUTH_INTERIOR_UPPER_LIP_INDEX * MASK_VERTEX_STRIDE_FLOATS
        val lower = MOUTH_INTERIOR_LOWER_LIP_INDEX * MASK_VERTEX_STRIDE_FLOATS
        val left = MOUTH_INTERIOR_LEFT_INDEX * MASK_VERTEX_STRIDE_FLOATS
        val right = MOUTH_INTERIOR_RIGHT_INDEX * MASK_VERTEX_STRIDE_FLOATS
        val height = abs(mesh.packedVertices[lower + 1] - mesh.packedVertices[upper + 1])
        val width = abs(mesh.packedVertices[right] - mesh.packedVertices[left])
            .coerceAtLeast(MOUTH_INTERIOR_MIN_WIDTH)
        return height / width
    }

    private fun applyPreviewFacePatchGeometry(
        mesh: FacePatchMesh,
        geometry: MaskFilamentRenderer.FacePatchGeometrySnapshot?,
    ): Boolean {
        if (geometry == null) return false
        if (geometry.vertexCount != mesh.vertexCount) return false
        if (geometry.clipPositions.size < mesh.vertexCount * 2) return false

        var src = 0
        for (index in 0 until mesh.vertexCount) {
            val dst = index * MASK_VERTEX_STRIDE_FLOATS
            mesh.packedVertices[dst] = geometry.clipPositions[src++]
            mesh.packedVertices[dst + 1] = geometry.clipPositions[src++]
        }
        return true
    }

    private fun uploadFacePatchMesh(mesh: FacePatchMesh) {
        mesh.vertexBuffer.position(0)
        mesh.vertexBuffer.put(mesh.packedVertices)
        mesh.vertexBuffer.position(0)
        mesh.visible = true
    }

    private fun buildCameraInputViewport(
        snapshot: MaskFilamentRenderer.RecordingStateSnapshot,
    ): MaskFilamentRenderer.LandmarkViewportSnapshot? {
        val imageWidth = snapshot.analysisImageWidth
        val imageHeight = snapshot.analysisImageHeight
        val inputWidth = cameraBufferWidth
        val inputHeight = cameraBufferHeight
        if (imageWidth <= 0 || imageHeight <= 0 || inputWidth <= 0 || inputHeight <= 0) {
            return null
        }
        val fillCenterScale = maxOf(
            inputWidth.toFloat() / imageWidth.toFloat(),
            inputHeight.toFloat() / imageHeight.toFloat(),
        )
        val contentWidth = imageWidth.toFloat() * fillCenterScale
        val contentHeight = imageHeight.toFloat() * fillCenterScale
        return MaskFilamentRenderer.LandmarkViewportSnapshot(
            xScale = contentWidth / inputWidth.toFloat(),
            xOffset = (inputWidth.toFloat() - contentWidth) * 0.5f / inputWidth.toFloat(),
            yScale = contentHeight / inputHeight.toFloat(),
            yOffset = (inputHeight.toFloat() - contentHeight) * 0.5f / inputHeight.toFloat(),
            zScale = contentWidth / inputWidth.toFloat(),
        )
    }

    private fun buildAnalysisToTargetTransform(
        snapshot: MaskFilamentRenderer.RecordingStateSnapshot,
        target: RenderTarget,
    ): AndroidMatrix? {
        if (snapshot.analysisImageWidth <= 0 ||
            snapshot.analysisImageHeight <= 0 ||
            target.width <= 0 ||
            target.height <= 0
        ) {
            return null
        }
        val analysisToSensor = snapshot.analysisToSensorTransform ?: return null
        return AndroidMatrix(analysisToSensor).apply {
            postConcat(target.sensorToBufferTransform)
        }
    }

    private fun buildVideoTargetViewport(
        snapshot: MaskFilamentRenderer.RecordingStateSnapshot,
        target: RenderTarget,
    ): MaskFilamentRenderer.LandmarkViewportSnapshot {
        val imageWidth = snapshot.analysisImageWidth
        val imageHeight = snapshot.analysisImageHeight
        if (imageWidth <= 0 || imageHeight <= 0 || target.width <= 0 || target.height <= 0) {
            return snapshot.viewportTransform
        }
        val fillCenterScale = maxOf(
            target.width.toFloat() / imageWidth.toFloat(),
            target.height.toFloat() / imageHeight.toFloat(),
        )
        val contentWidth = imageWidth.toFloat() * fillCenterScale
        val contentHeight = imageHeight.toFloat() * fillCenterScale
        return MaskFilamentRenderer.LandmarkViewportSnapshot(
            xScale = contentWidth / target.width.toFloat(),
            xOffset = (target.width.toFloat() - contentWidth) * 0.5f / target.width.toFloat(),
            yScale = contentHeight / target.height.toFloat(),
            yOffset = (target.height.toFloat() - contentHeight) * 0.5f / target.height.toFloat(),
            zScale = contentWidth / target.width.toFloat(),
        )
    }

    private fun deleteFacePatchMesh(mesh: FacePatchMesh) {
        if (mesh.textureId != 0) {
            GLES20.glDeleteTextures(1, intArrayOf(mesh.textureId), 0)
        }
    }

    private fun loadTexture(file: File): Int {
        require(file.isFile) { "Missing face texture: ${file.absolutePath}" }
        val bitmap = BitmapFactory.decodeFile(file.absolutePath)
            ?: throw IllegalArgumentException("Unable to decode face texture: ${file.absolutePath}")
        val textures = IntArray(1)
        GLES20.glGenTextures(1, textures, 0)
        val textureId = textures[0]
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, textureId)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
        GLUtils.texImage2D(GLES20.GL_TEXTURE_2D, 0, bitmap, 0)
        bitmap.recycle()
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, 0)
        checkGl("loadTexture")
        return textureId
    }

    private fun createSolidTexture(red: Int, green: Int, blue: Int, alpha: Int): Int {
        val textures = IntArray(1)
        GLES20.glGenTextures(1, textures, 0)
        val textureId = textures[0]
        val pixel = ByteBuffer.allocateDirect(4).apply {
            put(red.toByte())
            put(green.toByte())
            put(blue.toByte())
            put(alpha.toByte())
            position(0)
        }
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, textureId)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_NEAREST)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_NEAREST)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glTexImage2D(
            GLES20.GL_TEXTURE_2D,
            0,
            GLES20.GL_RGBA,
            1,
            1,
            0,
            GLES20.GL_RGBA,
            GLES20.GL_UNSIGNED_BYTE,
            pixel,
        )
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, 0)
        return textureId
    }

    private fun buildMouthInteriorIndexBuffer(): ShortBuffer {
        val buffer = ByteBuffer
            .allocateDirect(MOUTH_INTERIOR_INDEX_COUNT * SHORT_SIZE_BYTES)
            .order(ByteOrder.nativeOrder())
            .asShortBuffer()
        for (i in MOUTH_INTERIOR_RING_INDICES.indices) {
            val next = (i + 1) % MOUTH_INTERIOR_RING_INDICES.size
            buffer.put(0.toShort())
            buffer.put((i + 1).toShort())
            buffer.put((next + 1).toShort())
        }
        buffer.position(0)
        return buffer
    }

    private fun readFloatArray(file: File): FloatArray {
        require(file.isFile) { "Missing float sidecar: ${file.absolutePath}" }
        val bytes = file.readBytes()
        require(bytes.size % FLOAT_SIZE_BYTES == 0) {
            "${file.name} size must be divisible by 4."
        }
        val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        return FloatArray(buffer.remaining()).also { buffer.get(it) }
    }

    private fun readIntArray(file: File): IntArray {
        require(file.isFile) { "Missing uint sidecar: ${file.absolutePath}" }
        val bytes = file.readBytes()
        require(bytes.size % INT_SIZE_BYTES == 0) {
            "${file.name} size must be divisible by 4."
        }
        val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asIntBuffer()
        return IntArray(buffer.remaining()).also { buffer.get(it) }
    }

    private fun makeCurrent(eglSurface: EGLSurface) {
        if (!EGL14.eglMakeCurrent(eglDisplay, eglSurface, eglSurface, eglContext)) {
            checkEgl("eglMakeCurrent")
        }
    }

    private fun ensureInitialized() {
        if (eglDisplay == EGL14.EGL_NO_DISPLAY ||
            eglContext == EGL14.EGL_NO_CONTEXT ||
            cameraTextureId == 0 ||
            cameraSurfaceTexture == null ||
            cameraSurface == null
        ) {
            throw IllegalStateException("GpuCameraMaskCompositor is not initialized.")
        }
    }

    private fun createExternalOesTexture(): Int {
        val textures = IntArray(1)
        GLES20.glGenTextures(1, textures, 0)
        val textureId = textures[0]
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, textureId)
        GLES20.glTexParameteri(
            GLES11Ext.GL_TEXTURE_EXTERNAL_OES,
            GLES20.GL_TEXTURE_MIN_FILTER,
            GLES20.GL_LINEAR,
        )
        GLES20.glTexParameteri(
            GLES11Ext.GL_TEXTURE_EXTERNAL_OES,
            GLES20.GL_TEXTURE_MAG_FILTER,
            GLES20.GL_LINEAR,
        )
        GLES20.glTexParameteri(
            GLES11Ext.GL_TEXTURE_EXTERNAL_OES,
            GLES20.GL_TEXTURE_WRAP_S,
            GLES20.GL_CLAMP_TO_EDGE,
        )
        GLES20.glTexParameteri(
            GLES11Ext.GL_TEXTURE_EXTERNAL_OES,
            GLES20.GL_TEXTURE_WRAP_T,
            GLES20.GL_CLAMP_TO_EDGE,
        )
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, 0)
        return textureId
    }

    private fun createProgram(vertexSource: String, fragmentSource: String): Int {
        val vertexShader = compileShader(GLES20.GL_VERTEX_SHADER, vertexSource)
        val fragmentShader = compileShader(GLES20.GL_FRAGMENT_SHADER, fragmentSource)
        val program = GLES20.glCreateProgram()
        GLES20.glAttachShader(program, vertexShader)
        GLES20.glAttachShader(program, fragmentShader)
        GLES20.glLinkProgram(program)

        val linkStatus = IntArray(1)
        GLES20.glGetProgramiv(program, GLES20.GL_LINK_STATUS, linkStatus, 0)
        GLES20.glDeleteShader(vertexShader)
        GLES20.glDeleteShader(fragmentShader)
        if (linkStatus[0] == 0) {
            val log = GLES20.glGetProgramInfoLog(program)
            GLES20.glDeleteProgram(program)
            throw IllegalStateException("Unable to link shader program: $log")
        }
        return program
    }

    private fun compileShader(type: Int, source: String): Int {
        val shader = GLES20.glCreateShader(type)
        GLES20.glShaderSource(shader, source)
        GLES20.glCompileShader(shader)

        val compileStatus = IntArray(1)
        GLES20.glGetShaderiv(shader, GLES20.GL_COMPILE_STATUS, compileStatus, 0)
        if (compileStatus[0] == 0) {
            val log = GLES20.glGetShaderInfoLog(shader)
            GLES20.glDeleteShader(shader)
            throw IllegalStateException("Unable to compile shader: $log")
        }
        return shader
    }

    private fun checkEgl(operation: String) {
        val error = EGL14.eglGetError()
        if (error != EGL14.EGL_SUCCESS) {
            throw IllegalStateException("$operation failed with EGL error 0x${error.toString(16)}")
        }
    }

    private fun checkGl(operation: String) {
        val error = GLES20.glGetError()
        if (error != GLES20.GL_NO_ERROR) {
            throw IllegalStateException("$operation failed with GL error 0x${error.toString(16)}")
        }
    }

    private companion object {
        private const val EGL_RECORDABLE_ANDROID = 0x3142
        private const val BASE_VERT_COUNT = 468
        private const val MATRIX_SIZE = 16
        private const val MATRIX_W_EPSILON = 0.000001f
        private const val FLOAT_SIZE_BYTES = 4
        private const val INT_SIZE_BYTES = 4
        private const val SHORT_SIZE_BYTES = 2
        private const val POSITION_COMPONENTS = 2
        private const val TEXTURE_COMPONENTS = 2
        private const val VIDEO_PRIVACY_COVER_R = 0f
        private const val VIDEO_PRIVACY_COVER_G = 0f
        private const val VIDEO_PRIVACY_COVER_B = 0f
        private const val VIDEO_PRIVACY_COVER_A = 1f
        private const val RECORDING_FACE_RESULT_STALE_MS = 900L

        private const val CAMERA_POSITION_OFFSET = 0
        private const val CAMERA_TEXTURE_OFFSET = 2
        private const val CAMERA_VERTEX_COUNT = 4
        private const val CAMERA_STRIDE_BYTES = 4 * FLOAT_SIZE_BYTES

        private const val MASK_POSITION_OFFSET = 0
        private const val MASK_TEXTURE_OFFSET = 2
        private const val MASK_VERTEX_STRIDE_FLOATS = 4
        private const val MASK_VERTEX_STRIDE_BYTES = MASK_VERTEX_STRIDE_FLOATS * FLOAT_SIZE_BYTES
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
        private const val MOUTH_INTERIOR_TEXTURE_UV: Float = 0.5f
        private const val MOUTH_INTERIOR_COLOR_R: Int = 18
        private const val MOUTH_INTERIOR_COLOR_G: Int = 12
        private const val MOUTH_INTERIOR_COLOR_B: Int = 10
        private const val MOUTH_INTERIOR_ALPHA: Int = 204

        private val CAMERA_QUAD_VERTICES = floatArrayOf(
            -1f, -1f, 0f, 0f,
            1f, -1f, 1f, 0f,
            -1f, 1f, 0f, 1f,
            1f, 1f, 1f, 1f,
        )
        private val MOUTH_INTERIOR_RING_INDICES = intArrayOf(
            78, 191, 80, 81, 82, 13, 312, 311, 310, 415,
            308, 324, 318, 402, 317, 14, 87, 178, 88, 95,
        )

        private val CAMERA_VERTEX_SHADER = """
            attribute vec4 aPosition;
            attribute vec4 aTextureCoord;
            uniform mat4 uTexTransform;
            varying vec2 vTextureCoord;

            void main() {
                gl_Position = aPosition;
                vTextureCoord = (uTexTransform * aTextureCoord).xy;
            }
        """.trimIndent()

        private val CAMERA_FRAGMENT_SHADER = """
            #extension GL_OES_EGL_image_external : require
            precision mediump float;
            varying vec2 vTextureCoord;
            uniform samplerExternalOES uCameraTexture;

            void main() {
                gl_FragColor = texture2D(uCameraTexture, vTextureCoord);
            }
        """.trimIndent()

        private val MASK_VERTEX_SHADER = """
            attribute vec4 aPosition;
            attribute vec4 aTextureCoord;
            varying vec2 vTextureCoord;

            void main() {
                gl_Position = vec4(aPosition.xy, 0.0, 1.0);
                vTextureCoord = aTextureCoord.xy;
            }
        """.trimIndent()

        private val MASK_FRAGMENT_SHADER = """
            precision mediump float;
            varying vec2 vTextureCoord;
            uniform sampler2D uMaskTexture;

            void main() {
                gl_FragColor = texture2D(uMaskTexture, vTextureCoord);
            }
        """.trimIndent()
    }
}
