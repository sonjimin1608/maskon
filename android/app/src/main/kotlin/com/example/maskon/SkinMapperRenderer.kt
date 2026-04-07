package com.example.maskon

import android.graphics.Bitmap
import android.graphics.SurfaceTexture
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.EGLContext
import android.opengl.EGLDisplay
import android.opengl.EGLSurface
import android.opengl.GLES11Ext
import android.opengl.GLES20
import android.opengl.Matrix
import android.os.Handler
import android.os.HandlerThread
import android.util.Log
import android.view.Surface
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Composites the live camera feed, segmentation-driven skin mapping, and the
 * native mask overlay into a single preview texture. Recording samples the
 * same composited frame in preview coordinates so saved video framing matches
 * what the preview surface produces.
 */
class SkinMapperRenderer(
    private val outputSurfaceTexture: SurfaceTexture,
) {
    companion object {
        private const val TAG = "SkinMapperRenderer"
        private const val EGL_RECORDABLE_ANDROID = 0x3142
        private const val MASK_COLOR_SAMPLE_GRID_SIZE = 8

        val DEFAULT_SKIN_TARGET = Vec3(1.0, 0.8, 0.6)

        private const val VERTEX_SHADER = """
            attribute vec4 aPosition;
            attribute vec2 aTexCoord;
            varying vec2 vTexCoord;
            void main() {
                gl_Position = aPosition;
                vTexCoord = aTexCoord;
            }
        """

        private val COMPOSITE_FRAGMENT_SHADER = """
            #extension GL_OES_EGL_image_external : require
            precision mediump float;
            const float kSourceSaturationWeight = 0.1;
            const float kSourceValueWeight = 0.20;
            const float kMappingOpacity = 0.90;
            varying vec2 vTexCoord;
            uniform samplerExternalOES uCameraTexture;
            uniform samplerExternalOES uMaskOverlayTexture;
            uniform sampler2D uSegmentationMaskTexture;
            uniform mat4 uCameraTransform;
            uniform mat4 uMaskOverlayTransform;
            uniform vec3 uTargetColor;
            uniform float uSkinMappingEnabled;
            uniform float uCameraLayerVisible;
            uniform float uCameraTextureAvailable;
            uniform float uMaskOverlayAvailable;

            vec3 rgb2hsv(vec3 c) {
                vec4 K = vec4(0.0, -1.0/3.0, 2.0/3.0, -1.0);
                vec4 p = mix(vec4(c.bg, K.wz), vec4(c.gb, K.xy), step(c.b, c.g));
                vec4 q = mix(vec4(p.xyw, c.r), vec4(c.r, p.yzx), step(p.x, c.r));
                float d = q.x - min(q.w, q.y);
                float e = 1.0e-10;
                return vec3(abs(q.z + (q.w - q.y) / (6.0 * d + e)), d / (q.x + e), q.x);
            }

            vec3 hsv2rgb(vec3 c) {
                vec4 K = vec4(1.0, 2.0/3.0, 1.0/3.0, 3.0);
                vec3 p = abs(fract(c.xxx + K.xyz) * 6.0 - K.www);
                return c.z * mix(K.xxx, clamp(p - K.xxx, 0.0, 1.0), c.y);
            }

            float skinLikelihood(vec3 hsv) {
                float hLo = smoothstep(0.16, 0.13, hsv.x);
                float hHi = smoothstep(0.92, 0.95, hsv.x);
                float hueOk = clamp(hLo + hHi, 0.0, 1.0);
                float satOk = smoothstep(0.03, 0.08, hsv.y) * smoothstep(0.85, 0.75, hsv.y);
                float valOk = smoothstep(0.05, 0.12, hsv.z);
                return hueOk * satOk * valOk;
            }

            void main() {
                vec4 cameraSample = vec4(0.0);
                if (uCameraTextureAvailable > 0.5) {
                    vec2 cameraUv = (uCameraTransform * vec4(vTexCoord, 0.0, 1.0)).xy;
                    cameraSample = texture2D(uCameraTexture, cameraUv);
                }

                vec3 cameraRgb = cameraSample.rgb;
                if (uCameraLayerVisible > 0.5 && uSkinMappingEnabled > 0.5) {
                    vec2 segmentationUv = vec2(1.0 - vTexCoord.x, 1.0 - vTexCoord.y);
                    float segmentation = texture2D(uSegmentationMaskTexture, segmentationUv).r;
                    vec3 hsv = rgb2hsv(cameraRgb);
                    float skin = skinLikelihood(hsv);
                    vec3 targetHsv = rgb2hsv(uTargetColor);
                    float mappedSaturation = mix(targetHsv.y, hsv.y, kSourceSaturationWeight);
                    float mappedValue = mix(targetHsv.z, hsv.z, kSourceValueWeight);
                    vec3 remappedSkin = hsv2rgb(vec3(targetHsv.x, mappedSaturation, mappedValue));
                    float strength = segmentation * skin * kMappingOpacity;
                    cameraRgb = mix(cameraRgb, remappedSkin, strength);
                }

                vec3 baseRgb = vec3(0.0);
                float baseAlpha = 0.0;
                if (uCameraLayerVisible > 0.5 && uCameraTextureAvailable > 0.5) {
                    baseRgb = cameraRgb;
                    baseAlpha = 1.0;
                }

                vec4 overlaySample = vec4(0.0);
                if (uMaskOverlayAvailable > 0.5) {
                    vec2 overlayUv = (uMaskOverlayTransform * vec4(vTexCoord, 0.0, 1.0)).xy;
                    overlaySample = texture2D(uMaskOverlayTexture, overlayUv);
                    overlaySample.a = smoothstep(${MaskOverlayAlpha.SMOOTH_EDGE_START}, ${MaskOverlayAlpha.OPAQUE_ALPHA_BY}, overlaySample.a);
                }

                vec3 composedRgb = mix(baseRgb, overlaySample.rgb, overlaySample.a);
                float composedAlpha = max(baseAlpha, overlaySample.a);
                gl_FragColor = vec4(composedRgb, composedAlpha);
            }
        """

        private const val SAMPLE_MASK_FRAGMENT_SHADER = """
            #extension GL_OES_EGL_image_external : require
            precision mediump float;
            varying vec2 vTexCoord;
            uniform samplerExternalOES uMaskOverlayTexture;
            uniform mat4 uMaskOverlayTransform;

            void main() {
                vec2 overlayUv = (uMaskOverlayTransform * vec4(vTexCoord, 0.0, 1.0)).xy;
                gl_FragColor = texture2D(uMaskOverlayTexture, overlayUv);
            }
        """

        private const val BLIT_FRAGMENT_SHADER = """
            precision mediump float;
            varying vec2 vTexCoord;
            uniform sampler2D uCompositedTexture;
            uniform mat3 uUvTransform;

            void main() {
                vec2 uv = (uUvTransform * vec3(vTexCoord, 1.0)).xy;
                gl_FragColor = texture2D(uCompositedTexture, uv);
            }
        """

        private val FULL_SOURCE_UV_TRANSFORM = floatArrayOf(
            1f, 0f, 0f,
            0f, 1f, 0f,
            0f, 0f, 1f,
        )

        private val QUAD_DATA = floatArrayOf(
            -1f, -1f, 0f, 0f,
             1f, -1f, 1f, 0f,
            -1f,  1f, 0f, 1f,
             1f,  1f, 1f, 1f,
        )
    }

    private val glThread = HandlerThread("SkinMapperGL").apply { start() }
    private val glHandler = Handler(glThread.looper)

    private var eglDisplay: EGLDisplay = EGL14.EGL_NO_DISPLAY
    private var eglContext: EGLContext = EGL14.EGL_NO_CONTEXT
    private lateinit var eglConfig: EGLConfig
    private var previewEglSurface: EGLSurface = EGL14.EGL_NO_SURFACE
    private var recorderEglSurface: EGLSurface = EGL14.EGL_NO_SURFACE

    private lateinit var previewOutputSurface: Surface

    lateinit var cameraSurfaceTexture: SurfaceTexture
        private set
    lateinit var cameraSurface: Surface
        private set
    lateinit var maskSurfaceTexture: SurfaceTexture
        private set
    lateinit var maskSurface: Surface
        private set

    val compositedSurface: Surface
        get() = previewOutputSurface

    private var cameraTextureId = 0
    private var maskOverlayTextureId = 0
    private var segmentationMaskTextureId = 0
    private var faceCoverageTextureId = 0
    private var compositedTextureId = 0
    private var maskColorSampleTextureId = 0
    private var compositedFramebufferId = 0
    private var maskColorSampleFramebufferId = 0

    private var compositeProgramId = 0
    private var blitProgramId = 0
    private var sampleMaskProgramId = 0

    private var compositePositionLoc = -1
    private var compositeTexCoordLoc = -1
    private var uCameraTexLoc = -1
    private var uMaskOverlayTexLoc = -1
    private var uSegmentationMaskTexLoc = -1
    private var uFaceCoverageTexLoc = -1
    private var uCameraTransformLoc = -1
    private var uMaskOverlayTransformLoc = -1
    private var uFaceCoverageTexelSizeLoc = -1
    private var uTargetColorLoc = -1
    private var uSkinMappingEnabledLoc = -1
    private var uCameraLayerVisibleLoc = -1
    private var uCameraTextureAvailableLoc = -1
    private var uMaskOverlayAvailableLoc = -1
    private var uFaceCoverageAvailableLoc = -1

    private var blitPositionLoc = -1
    private var blitTexCoordLoc = -1
    private var uCompositedTextureLoc = -1
    private var uUvTransformLoc = -1
    private var sampleMaskPositionLoc = -1
    private var sampleMaskTexCoordLoc = -1
    private var uSampleMaskOverlayTexLoc = -1
    private var uSampleMaskOverlayTransformLoc = -1

    private var vertexBuffer: FloatBuffer? = null
    private val maskColorSampleReadBuffer =
        ByteBuffer.allocateDirect(MASK_COLOR_SAMPLE_GRID_SIZE * MASK_COLOR_SAMPLE_GRID_SIZE * 4)

    private val cameraTransform = FloatArray(16).apply { Matrix.setIdentityM(this, 0) }
    private val maskOverlayTransform = FloatArray(16).apply { Matrix.setIdentityM(this, 0) }
    @Volatile
    private var fallbackTargetColor = DEFAULT_SKIN_TARGET
    @Volatile
    private var trackedMaskDisplayColor: Vec3? = null
    @Volatile private var cameraInputWidth = 1
    @Volatile private var cameraInputHeight = 1
    @Volatile private var faceCoverageWidth = 1
    @Volatile private var faceCoverageHeight = 1
    @Volatile private var outputWidth = 1
    @Volatile private var outputHeight = 1
    @Volatile private var renderState = SkinMapperRenderState()

    private var recorderSurface: Surface? = null
    private val cameraFrameAvailable = AtomicBoolean(false)
    private val maskFrameAvailable = AtomicBoolean(false)
    private val redrawRequested = AtomicBoolean(false)
    @Volatile private var hasCameraFrame = false
    @Volatile private var hasMaskFrame = false
    @Volatile private var hasFaceCoverageMask = false
    @Volatile private var released = false

    init {
        val latch = CountDownLatch(1)
        var setupError: Throwable? = null
        glHandler.post {
            try {
                previewOutputSurface = Surface(outputSurfaceTexture)
                setupEGL()
                previewEglSurface = createWindowSurface(previewOutputSurface)
                setupGL()
            } catch (throwable: Throwable) {
                setupError = throwable
            } finally {
                latch.countDown()
            }
        }
        latch.await(5, TimeUnit.SECONDS)
        setupError?.let { throw IllegalStateException("Failed to initialize SkinMapperRenderer", it) }
    }

    fun setPreviewGeometry(
        inputWidth: Int,
        inputHeight: Int,
        displayWidth: Int,
        displayHeight: Int,
    ) {
        if (inputWidth <= 0 || inputHeight <= 0 || displayWidth <= 0 || displayHeight <= 0) {
            return
        }

        cameraInputWidth = inputWidth
        cameraInputHeight = inputHeight
        outputWidth = displayWidth
        outputHeight = displayHeight
        glHandler.post {
            if (released || previewEglSurface == EGL14.EGL_NO_SURFACE) return@post
            outputSurfaceTexture.setDefaultBufferSize(displayWidth, displayHeight)
            cameraSurfaceTexture.setDefaultBufferSize(inputWidth, inputHeight)
            maskSurfaceTexture.setDefaultBufferSize(displayWidth, displayHeight)
            resizeCompositeTarget(displayWidth, displayHeight)
            requestRedraw()
        }
    }

    fun setSkinTargetColor(color: Vec3) {
        fallbackTargetColor = color
        trackedMaskDisplayColor = null
        requestRedraw()
    }

    fun enableSkinMapping() {
        renderState = renderState.withSkinMapping(true)
        requestRedraw()
    }

    fun disableSkinMapping() {
        renderState = renderState.withSkinMapping(false)
        requestRedraw()
    }

    fun setCameraLayerVisible(visible: Boolean) {
        renderState = renderState.withCameraLayerVisible(visible)
        requestRedraw()
    }

    fun attachRecorderSurface(
        surface: Surface,
        geometry: ExportGeometry,
    ) {
        val latch = CountDownLatch(1)
        var attachError: Throwable? = null
        glHandler.post {
            try {
                if (released) {
                    throw IllegalStateException("Renderer already released")
                }
                detachRecorderSurfaceLocked()
                recorderSurface = surface
                recorderEglSurface = createWindowSurface(surface)
                renderState = renderState.withRecorderTarget(geometry)
                requestRedraw()
            } catch (throwable: Throwable) {
                attachError = throwable
            } finally {
                latch.countDown()
            }
        }
        latch.await(5, TimeUnit.SECONDS)
        attachError?.let { throw IllegalStateException("Failed to attach recorder surface", it) }
    }

    fun detachRecorderSurface() {
        val latch = CountDownLatch(1)
        glHandler.post {
            detachRecorderSurfaceLocked()
            latch.countDown()
        }
        latch.await(5, TimeUnit.SECONDS)
    }

    fun requestFrame() {
        requestRedraw()
    }

    fun captureStillBitmap(geometry: ExportGeometry): Bitmap {
        val latch = CountDownLatch(1)
        var capturedBitmap: Bitmap? = null
        var captureError: Throwable? = null

        glHandler.post {
            try {
                if (released || previewEglSurface == EGL14.EGL_NO_SURFACE) {
                    throw IllegalStateException("Renderer is unavailable")
                }
                redrawRequested.set(true)
                drawFrame()
                capturedBitmap = readExportBitmap(geometry)
            } catch (throwable: Throwable) {
                captureError = throwable
            } finally {
                latch.countDown()
            }
        }

        latch.await(5, TimeUnit.SECONDS)
        captureError?.let { throw IllegalStateException("Failed to capture compositor bitmap", it) }
        return requireNotNull(capturedBitmap) { "Renderer did not return a bitmap" }
    }

    fun updateSegmentationMask(srcBuffer: ByteBuffer, width: Int, height: Int) {
        val floats = srcBuffer.asFloatBuffer()
        val bytes = ByteBuffer.allocateDirect(width * height).order(ByteOrder.nativeOrder())
        for (index in 0 until width * height) {
            bytes.put((floats.get(index) * 255f).toInt().coerceIn(0, 255).toByte())
        }
        bytes.flip()

        glHandler.post {
            if (released || previewEglSurface == EGL14.EGL_NO_SURFACE) return@post
            makeCurrent(previewEglSurface)
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, segmentationMaskTextureId)
            GLES20.glTexImage2D(
                GLES20.GL_TEXTURE_2D,
                0,
                GLES20.GL_LUMINANCE,
                width,
                height,
                0,
                GLES20.GL_LUMINANCE,
                GLES20.GL_UNSIGNED_BYTE,
                bytes,
            )
            requestRedraw()
        }
    }

    fun updateFaceCoverageMask(buffer: ByteBuffer, width: Int, height: Int) {
        if (width <= 0 || height <= 0) return
        buffer.rewind()

        glHandler.post {
            if (released || previewEglSurface == EGL14.EGL_NO_SURFACE) return@post
            makeCurrent(previewEglSurface)
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, faceCoverageTextureId)
            GLES20.glTexImage2D(
                GLES20.GL_TEXTURE_2D,
                0,
                GLES20.GL_LUMINANCE,
                width,
                height,
                0,
                GLES20.GL_LUMINANCE,
                GLES20.GL_UNSIGNED_BYTE,
                buffer,
            )
            faceCoverageWidth = width
            faceCoverageHeight = height
            hasFaceCoverageMask = true
            requestRedraw()
        }
    }

    fun clearFaceCoverageMask() {
        val emptyMask = ByteBuffer.allocateDirect(1).put(0, 0)
        emptyMask.rewind()

        glHandler.post {
            if (released || previewEglSurface == EGL14.EGL_NO_SURFACE) return@post
            makeCurrent(previewEglSurface)
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, faceCoverageTextureId)
            GLES20.glTexImage2D(
                GLES20.GL_TEXTURE_2D,
                0,
                GLES20.GL_LUMINANCE,
                1,
                1,
                0,
                GLES20.GL_LUMINANCE,
                GLES20.GL_UNSIGNED_BYTE,
                emptyMask,
            )
            faceCoverageWidth = 1
            faceCoverageHeight = 1
            hasFaceCoverageMask = false
            requestRedraw()
        }
    }

    fun release() {
        if (released) return
        released = true
        val latch = CountDownLatch(1)
        glHandler.post {
            try {
                if (previewEglSurface != EGL14.EGL_NO_SURFACE) {
                    makeCurrent(previewEglSurface)
                }
                cameraSurfaceTexture.setOnFrameAvailableListener(null)
                maskSurfaceTexture.setOnFrameAvailableListener(null)
                detachRecorderSurfaceLocked()
                cameraSurface.release()
                cameraSurfaceTexture.release()
                maskSurface.release()
                maskSurfaceTexture.release()
                if (compositeProgramId != 0) {
                    GLES20.glDeleteProgram(compositeProgramId)
                }
                if (blitProgramId != 0) {
                    GLES20.glDeleteProgram(blitProgramId)
                }
                if (sampleMaskProgramId != 0) {
                    GLES20.glDeleteProgram(sampleMaskProgramId)
                }
                GLES20.glDeleteTextures(
                    6,
                    intArrayOf(
                        cameraTextureId,
                        maskOverlayTextureId,
                        segmentationMaskTextureId,
                        faceCoverageTextureId,
                        compositedTextureId,
                        maskColorSampleTextureId,
                    ),
                    0,
                )
                val framebuffersToDelete = buildList {
                    if (compositedFramebufferId != 0) add(compositedFramebufferId)
                    if (maskColorSampleFramebufferId != 0) add(maskColorSampleFramebufferId)
                }
                if (framebuffersToDelete.isNotEmpty()) {
                    GLES20.glDeleteFramebuffers(
                        framebuffersToDelete.size,
                        framebuffersToDelete.toIntArray(),
                        0,
                    )
                }
                destroyEglSurface(previewEglSurface)
                previewEglSurface = EGL14.EGL_NO_SURFACE
                previewOutputSurface.release()
                teardownEGL()
            } finally {
                latch.countDown()
            }
        }
        latch.await(2, TimeUnit.SECONDS)
        glThread.quitSafely()
        Log.d(TAG, "Released")
    }

    private fun setupEGL() {
        eglDisplay = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
        val version = IntArray(2)
        EGL14.eglInitialize(eglDisplay, version, 0, version, 1)

        val configAttributes = intArrayOf(
            EGL14.EGL_RED_SIZE, 8,
            EGL14.EGL_GREEN_SIZE, 8,
            EGL14.EGL_BLUE_SIZE, 8,
            EGL14.EGL_ALPHA_SIZE, 8,
            EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT,
            EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT,
            EGL_RECORDABLE_ANDROID, 1,
            EGL14.EGL_NONE,
        )
        val configs = arrayOfNulls<EGLConfig>(1)
        val numConfigs = IntArray(1)
        EGL14.eglChooseConfig(eglDisplay, configAttributes, 0, configs, 0, 1, numConfigs, 0)
        eglConfig = requireNotNull(configs[0]) { "Failed to choose an EGL config" }

        val contextAttributes = intArrayOf(
            EGL14.EGL_CONTEXT_CLIENT_VERSION, 2,
            EGL14.EGL_NONE,
        )
        eglContext = EGL14.eglCreateContext(
            eglDisplay,
            eglConfig,
            EGL14.EGL_NO_CONTEXT,
            contextAttributes,
            0,
        )
    }

    private fun createWindowSurface(surface: Surface): EGLSurface {
        val eglSurface = EGL14.eglCreateWindowSurface(
            eglDisplay,
            eglConfig,
            surface,
            intArrayOf(EGL14.EGL_NONE),
            0,
        )
        check(eglSurface != EGL14.EGL_NO_SURFACE) { "Failed to create EGL window surface" }
        return eglSurface
    }

    private fun destroyEglSurface(surface: EGLSurface) {
        if (surface == EGL14.EGL_NO_SURFACE) return
        EGL14.eglDestroySurface(eglDisplay, surface)
    }

    private fun teardownEGL() {
        EGL14.eglMakeCurrent(
            eglDisplay,
            EGL14.EGL_NO_SURFACE,
            EGL14.EGL_NO_SURFACE,
            EGL14.EGL_NO_CONTEXT,
        )
        if (eglContext != EGL14.EGL_NO_CONTEXT) {
            EGL14.eglDestroyContext(eglDisplay, eglContext)
        }
        if (eglDisplay != EGL14.EGL_NO_DISPLAY) {
            EGL14.eglTerminate(eglDisplay)
        }
    }

    private fun makeCurrent(surface: EGLSurface) {
        EGL14.eglMakeCurrent(eglDisplay, surface, surface, eglContext)
    }

    private fun setupGL() {
        makeCurrent(previewEglSurface)

        val textures = IntArray(6)
        GLES20.glGenTextures(6, textures, 0)
        cameraTextureId = textures[0]
        maskOverlayTextureId = textures[1]
        segmentationMaskTextureId = textures[2]
        faceCoverageTextureId = textures[3]
        compositedTextureId = textures[4]
        maskColorSampleTextureId = textures[5]

        configureExternalTexture(cameraTextureId)
        configureExternalTexture(maskOverlayTextureId)
        configureLuminanceTexture(segmentationMaskTextureId)
        configureLuminanceTexture(faceCoverageTextureId)
        configureRgbaTexture(compositedTextureId)
        configureRgbaTexture(maskColorSampleTextureId)

        val framebuffers = IntArray(2)
        GLES20.glGenFramebuffers(2, framebuffers, 0)
        compositedFramebufferId = framebuffers[0]
        maskColorSampleFramebufferId = framebuffers[1]
        resizeCompositeTarget(outputWidth, outputHeight)
        resizeMaskColorSampleTarget()

        cameraSurfaceTexture = SurfaceTexture(cameraTextureId)
        cameraSurface = Surface(cameraSurfaceTexture)
        cameraSurfaceTexture.setOnFrameAvailableListener(
            {
                cameraFrameAvailable.set(true)
                glHandler.post { drawFrame() }
            },
            glHandler,
        )

        maskSurfaceTexture = SurfaceTexture(maskOverlayTextureId)
        maskSurface = Surface(maskSurfaceTexture)
        maskSurfaceTexture.setOnFrameAvailableListener(
            {
                maskFrameAvailable.set(true)
                glHandler.post { drawFrame() }
            },
            glHandler,
        )

        compositeProgramId = buildProgram(VERTEX_SHADER, COMPOSITE_FRAGMENT_SHADER)
        compositePositionLoc = GLES20.glGetAttribLocation(compositeProgramId, "aPosition")
        compositeTexCoordLoc = GLES20.glGetAttribLocation(compositeProgramId, "aTexCoord")
        uCameraTexLoc = GLES20.glGetUniformLocation(compositeProgramId, "uCameraTexture")
        uMaskOverlayTexLoc = GLES20.glGetUniformLocation(compositeProgramId, "uMaskOverlayTexture")
        uSegmentationMaskTexLoc = GLES20.glGetUniformLocation(compositeProgramId, "uSegmentationMaskTexture")
        uFaceCoverageTexLoc = GLES20.glGetUniformLocation(compositeProgramId, "uFaceCoverageTexture")
        uCameraTransformLoc = GLES20.glGetUniformLocation(compositeProgramId, "uCameraTransform")
        uMaskOverlayTransformLoc = GLES20.glGetUniformLocation(compositeProgramId, "uMaskOverlayTransform")
        uFaceCoverageTexelSizeLoc = GLES20.glGetUniformLocation(compositeProgramId, "uFaceCoverageTexelSize")
        uTargetColorLoc = GLES20.glGetUniformLocation(compositeProgramId, "uTargetColor")
        uSkinMappingEnabledLoc = GLES20.glGetUniformLocation(compositeProgramId, "uSkinMappingEnabled")
        uCameraLayerVisibleLoc = GLES20.glGetUniformLocation(compositeProgramId, "uCameraLayerVisible")
        uCameraTextureAvailableLoc = GLES20.glGetUniformLocation(compositeProgramId, "uCameraTextureAvailable")
        uMaskOverlayAvailableLoc = GLES20.glGetUniformLocation(compositeProgramId, "uMaskOverlayAvailable")
        uFaceCoverageAvailableLoc = GLES20.glGetUniformLocation(compositeProgramId, "uFaceCoverageAvailable")

        blitProgramId = buildProgram(VERTEX_SHADER, BLIT_FRAGMENT_SHADER)
        blitPositionLoc = GLES20.glGetAttribLocation(blitProgramId, "aPosition")
        blitTexCoordLoc = GLES20.glGetAttribLocation(blitProgramId, "aTexCoord")
        uCompositedTextureLoc = GLES20.glGetUniformLocation(blitProgramId, "uCompositedTexture")
        uUvTransformLoc = GLES20.glGetUniformLocation(blitProgramId, "uUvTransform")

        sampleMaskProgramId = buildProgram(VERTEX_SHADER, SAMPLE_MASK_FRAGMENT_SHADER)
        sampleMaskPositionLoc = GLES20.glGetAttribLocation(sampleMaskProgramId, "aPosition")
        sampleMaskTexCoordLoc = GLES20.glGetAttribLocation(sampleMaskProgramId, "aTexCoord")
        uSampleMaskOverlayTexLoc = GLES20.glGetUniformLocation(sampleMaskProgramId, "uMaskOverlayTexture")
        uSampleMaskOverlayTransformLoc = GLES20.glGetUniformLocation(sampleMaskProgramId, "uMaskOverlayTransform")

        vertexBuffer = ByteBuffer.allocateDirect(QUAD_DATA.size * 4)
            .order(ByteOrder.nativeOrder())
            .asFloatBuffer()
            .put(QUAD_DATA)
            .also { it.position(0) }

        GLES20.glClearColor(0f, 0f, 0f, 0f)
        Log.d(TAG, "GL ready: composite=$compositeProgramId blit=$blitProgramId")
    }

    private fun configureExternalTexture(textureId: Int) {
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
    }

    private fun configureLuminanceTexture(textureId: Int) {
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, textureId)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
        val zero = ByteBuffer.allocateDirect(1).put(0, 0)
        GLES20.glTexImage2D(
            GLES20.GL_TEXTURE_2D,
            0,
            GLES20.GL_LUMINANCE,
            1,
            1,
            0,
            GLES20.GL_LUMINANCE,
            GLES20.GL_UNSIGNED_BYTE,
            zero,
        )
    }

    private fun configureRgbaTexture(textureId: Int) {
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, textureId)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
    }

    private fun resizeCompositeTarget(width: Int, height: Int) {
        makeCurrent(previewEglSurface)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, compositedTextureId)
        GLES20.glTexImage2D(
            GLES20.GL_TEXTURE_2D,
            0,
            GLES20.GL_RGBA,
            width,
            height,
            0,
            GLES20.GL_RGBA,
            GLES20.GL_UNSIGNED_BYTE,
            null,
        )
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, compositedFramebufferId)
        GLES20.glFramebufferTexture2D(
            GLES20.GL_FRAMEBUFFER,
            GLES20.GL_COLOR_ATTACHMENT0,
            GLES20.GL_TEXTURE_2D,
            compositedTextureId,
            0,
        )
        check(
            GLES20.glCheckFramebufferStatus(GLES20.GL_FRAMEBUFFER) ==
                GLES20.GL_FRAMEBUFFER_COMPLETE,
        ) { "Composited framebuffer is incomplete" }
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
    }

    private fun readExportBitmap(geometry: ExportGeometry): Bitmap {
        makeCurrent(previewEglSurface)
        val textures = IntArray(1)
        val framebuffers = IntArray(1)
        GLES20.glGenTextures(1, textures, 0)
        GLES20.glGenFramebuffers(1, framebuffers, 0)

        val textureId = textures[0]
        val framebufferId = framebuffers[0]
        try {
            configureRgbaTexture(textureId)
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, textureId)
            GLES20.glTexImage2D(
                GLES20.GL_TEXTURE_2D,
                0,
                GLES20.GL_RGBA,
                geometry.outputWidth,
                geometry.outputHeight,
                0,
                GLES20.GL_RGBA,
                GLES20.GL_UNSIGNED_BYTE,
                null,
            )

            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, framebufferId)
            GLES20.glFramebufferTexture2D(
                GLES20.GL_FRAMEBUFFER,
                GLES20.GL_COLOR_ATTACHMENT0,
                GLES20.GL_TEXTURE_2D,
                textureId,
                0,
            )
            check(
                GLES20.glCheckFramebufferStatus(GLES20.GL_FRAMEBUFFER) ==
                    GLES20.GL_FRAMEBUFFER_COMPLETE,
            ) { "Still export framebuffer is incomplete" }

            GLES20.glViewport(0, 0, geometry.outputWidth, geometry.outputHeight)
            GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
            GLES20.glUseProgram(blitProgramId)

            GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, compositedTextureId)
            GLES20.glUniform1i(uCompositedTextureLoc, 0)
            GLES20.glUniformMatrix3fv(uUvTransformLoc, 1, false, geometry.uvTransform(), 0)
            drawQuad(blitPositionLoc, blitTexCoordLoc)

            return readBitmapFromFramebuffer(
                framebufferId = framebufferId,
                width = geometry.outputWidth,
                height = geometry.outputHeight,
            )
        } finally {
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
            GLES20.glDeleteFramebuffers(1, framebuffers, 0)
            GLES20.glDeleteTextures(1, textures, 0)
        }
    }

    private fun readBitmapFromFramebuffer(
        framebufferId: Int,
        width: Int,
        height: Int,
    ): Bitmap {
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, framebufferId)

        val buffer = ByteBuffer.allocateDirect(width * height * 4)
            .order(ByteOrder.nativeOrder())
        GLES20.glReadPixels(
            0,
            0,
            width,
            height,
            GLES20.GL_RGBA,
            GLES20.GL_UNSIGNED_BYTE,
            buffer,
        )
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)

        val pixels = IntArray(width * height)
        buffer.rewind()
        for (srcY in 0 until height) {
            val dstY = height - 1 - srcY
            for (x in 0 until width) {
                val r = buffer.get().toInt() and 0xFF
                val g = buffer.get().toInt() and 0xFF
                val b = buffer.get().toInt() and 0xFF
                val a = buffer.get().toInt() and 0xFF
                pixels[(dstY * width) + x] =
                    (a shl 24) or
                        (r shl 16) or
                        (g shl 8) or
                        b
            }
        }

        return Bitmap.createBitmap(
            pixels,
            width,
            height,
            Bitmap.Config.ARGB_8888,
        )
    }

    private fun resizeMaskColorSampleTarget() {
        makeCurrent(previewEglSurface)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, maskColorSampleTextureId)
        GLES20.glTexImage2D(
            GLES20.GL_TEXTURE_2D,
            0,
            GLES20.GL_RGBA,
            MASK_COLOR_SAMPLE_GRID_SIZE,
            MASK_COLOR_SAMPLE_GRID_SIZE,
            0,
            GLES20.GL_RGBA,
            GLES20.GL_UNSIGNED_BYTE,
            null,
        )
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, maskColorSampleFramebufferId)
        GLES20.glFramebufferTexture2D(
            GLES20.GL_FRAMEBUFFER,
            GLES20.GL_COLOR_ATTACHMENT0,
            GLES20.GL_TEXTURE_2D,
            maskColorSampleTextureId,
            0,
        )
        check(
            GLES20.glCheckFramebufferStatus(GLES20.GL_FRAMEBUFFER) ==
                GLES20.GL_FRAMEBUFFER_COMPLETE,
        ) { "Mask color sample framebuffer is incomplete" }
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
    }

    private fun drawFrame() {
        if (released || previewEglSurface == EGL14.EGL_NO_SURFACE) return

        makeCurrent(previewEglSurface)

        val updatedCamera = cameraFrameAvailable.getAndSet(false)
        if (updatedCamera) {
            cameraSurfaceTexture.updateTexImage()
            cameraSurfaceTexture.getTransformMatrix(cameraTransform)
            hasCameraFrame = true
        }

        val updatedMask = maskFrameAvailable.getAndSet(false)
        if (updatedMask) {
            maskSurfaceTexture.updateTexImage()
            maskSurfaceTexture.getTransformMatrix(maskOverlayTransform)
            hasMaskFrame = true
        }

        val redraw = redrawRequested.getAndSet(false)
        if (!updatedCamera && !updatedMask && !redraw) {
            return
        }

        val state = renderState
        renderCompositeTexture(state)
        blitCompositedTexture(
            surface = previewEglSurface,
            width = outputWidth,
            height = outputHeight,
            uvTransform = FULL_SOURCE_UV_TRANSFORM,
        )

        val recorderTarget = state.recorderTarget
        if (recorderEglSurface != EGL14.EGL_NO_SURFACE && recorderTarget != null) {
            blitCompositedTexture(
                surface = recorderEglSurface,
                width = recorderTarget.width,
                height = recorderTarget.height,
                uvTransform = recorderTarget.uvTransform,
            )
        }
    }

    private fun renderCompositeTexture(state: SkinMapperRenderState) {
        makeCurrent(previewEglSurface)
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, compositedFramebufferId)
        GLES20.glViewport(0, 0, outputWidth, outputHeight)
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
        GLES20.glUseProgram(compositeProgramId)

        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, cameraTextureId)
        GLES20.glUniform1i(uCameraTexLoc, 0)

        GLES20.glActiveTexture(GLES20.GL_TEXTURE1)
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, maskOverlayTextureId)
        GLES20.glUniform1i(uMaskOverlayTexLoc, 1)

        GLES20.glActiveTexture(GLES20.GL_TEXTURE2)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, segmentationMaskTextureId)
        GLES20.glUniform1i(uSegmentationMaskTexLoc, 2)

        GLES20.glActiveTexture(GLES20.GL_TEXTURE3)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, faceCoverageTextureId)
        GLES20.glUniform1i(uFaceCoverageTexLoc, 3)

        GLES20.glUniformMatrix4fv(uCameraTransformLoc, 1, false, cameraTransform, 0)
        GLES20.glUniformMatrix4fv(uMaskOverlayTransformLoc, 1, false, maskOverlayTransform, 0)
        GLES20.glUniform2f(
            uFaceCoverageTexelSizeLoc,
            1.0f / faceCoverageWidth.toFloat().coerceAtLeast(1f),
            1.0f / faceCoverageHeight.toFloat().coerceAtLeast(1f),
        )
        val color = fallbackTargetColor
        GLES20.glUniform3f(uTargetColorLoc, color.x.toFloat(), color.y.toFloat(), color.z.toFloat())
        GLES20.glUniform1f(uSkinMappingEnabledLoc, if (state.skinMappingEnabled) 1.0f else 0.0f)
        GLES20.glUniform1f(uCameraLayerVisibleLoc, if (state.cameraLayerVisible) 1.0f else 0.0f)
        GLES20.glUniform1f(uCameraTextureAvailableLoc, if (hasCameraFrame) 1.0f else 0.0f)
        GLES20.glUniform1f(uMaskOverlayAvailableLoc, if (hasMaskFrame) 1.0f else 0.0f)
        GLES20.glUniform1f(uFaceCoverageAvailableLoc, if (hasFaceCoverageMask) 1.0f else 0.0f)

        drawQuad(compositePositionLoc, compositeTexCoordLoc)
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
    }

    // Retained for follow-up tuning, but the active render path now uses the fixed GLB target color.
    private fun updateResolvedMaskColor() {
        if (!hasMaskFrame) {
            return
        }

        makeCurrent(previewEglSurface)
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, maskColorSampleFramebufferId)
        GLES20.glViewport(0, 0, MASK_COLOR_SAMPLE_GRID_SIZE, MASK_COLOR_SAMPLE_GRID_SIZE)
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
        GLES20.glUseProgram(sampleMaskProgramId)

        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, maskOverlayTextureId)
        GLES20.glUniform1i(uSampleMaskOverlayTexLoc, 0)
        GLES20.glUniformMatrix4fv(uSampleMaskOverlayTransformLoc, 1, false, maskOverlayTransform, 0)
        drawQuad(sampleMaskPositionLoc, sampleMaskTexCoordLoc)

        maskColorSampleReadBuffer.clear()
        GLES20.glReadPixels(
            0,
            0,
            MASK_COLOR_SAMPLE_GRID_SIZE,
            MASK_COLOR_SAMPLE_GRID_SIZE,
            GLES20.GL_RGBA,
            GLES20.GL_UNSIGNED_BYTE,
            maskColorSampleReadBuffer,
        )
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)

        trackedMaskDisplayColor = MaskDisplayColorTracker.trackedColor(
            samples = readMaskColorSamples(),
            previousColor = trackedMaskDisplayColor,
        )
    }

    private fun blitCompositedTexture(
        surface: EGLSurface,
        width: Int,
        height: Int,
        uvTransform: FloatArray,
    ) {
        makeCurrent(surface)
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
        GLES20.glViewport(0, 0, width, height)
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
        GLES20.glUseProgram(blitProgramId)

        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, compositedTextureId)
        GLES20.glUniform1i(uCompositedTextureLoc, 0)
        GLES20.glUniformMatrix3fv(uUvTransformLoc, 1, false, uvTransform, 0)

        drawQuad(blitPositionLoc, blitTexCoordLoc)
        EGL14.eglSwapBuffers(eglDisplay, surface)
    }

    private fun drawQuad(
        positionLocation: Int,
        texCoordLocation: Int,
    ) {
        val stride = 16
        vertexBuffer?.position(0)
        GLES20.glEnableVertexAttribArray(positionLocation)
        GLES20.glVertexAttribPointer(positionLocation, 2, GLES20.GL_FLOAT, false, stride, vertexBuffer)
        vertexBuffer?.position(2)
        GLES20.glEnableVertexAttribArray(texCoordLocation)
        GLES20.glVertexAttribPointer(texCoordLocation, 2, GLES20.GL_FLOAT, false, stride, vertexBuffer)

        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)

        GLES20.glDisableVertexAttribArray(positionLocation)
        GLES20.glDisableVertexAttribArray(texCoordLocation)
    }

    private fun readMaskColorSamples(): List<RgbaColor> {
        maskColorSampleReadBuffer.rewind()
        return buildList(MASK_COLOR_SAMPLE_GRID_SIZE * MASK_COLOR_SAMPLE_GRID_SIZE) {
            while (maskColorSampleReadBuffer.remaining() >= 4) {
                add(
                    RgbaColor(
                        r = maskColorSampleReadBuffer.get().toInt() and 0xFF,
                        g = maskColorSampleReadBuffer.get().toInt() and 0xFF,
                        b = maskColorSampleReadBuffer.get().toInt() and 0xFF,
                        a = maskColorSampleReadBuffer.get().toInt() and 0xFF,
                    ),
                )
            }
        }
    }

    private fun detachRecorderSurfaceLocked() {
        if (previewEglSurface != EGL14.EGL_NO_SURFACE) {
            makeCurrent(previewEglSurface)
        }
        destroyEglSurface(recorderEglSurface)
        recorderEglSurface = EGL14.EGL_NO_SURFACE
        recorderSurface = null
        renderState = renderState.withoutRecorderTarget()
    }

    private fun requestRedraw() {
        if (released) return
        redrawRequested.set(true)
        glHandler.post { drawFrame() }
    }

    private fun buildProgram(vertexSource: String, fragmentSource: String): Int {
        val vertexShader = compileShader(GLES20.GL_VERTEX_SHADER, vertexSource)
        val fragmentShader = compileShader(GLES20.GL_FRAGMENT_SHADER, fragmentSource)
        val program = GLES20.glCreateProgram()
        GLES20.glAttachShader(program, vertexShader)
        GLES20.glAttachShader(program, fragmentShader)
        GLES20.glLinkProgram(program)
        val status = IntArray(1)
        GLES20.glGetProgramiv(program, GLES20.GL_LINK_STATUS, status, 0)
        if (status[0] == 0) {
            Log.e(TAG, "Link: ${GLES20.glGetProgramInfoLog(program)}")
            GLES20.glDeleteProgram(program)
            return 0
        }
        GLES20.glDeleteShader(vertexShader)
        GLES20.glDeleteShader(fragmentShader)
        return program
    }

    private fun compileShader(type: Int, source: String): Int {
        val shader = GLES20.glCreateShader(type)
        GLES20.glShaderSource(shader, source)
        GLES20.glCompileShader(shader)
        val status = IntArray(1)
        GLES20.glGetShaderiv(shader, GLES20.GL_COMPILE_STATUS, status, 0)
        if (status[0] == 0) {
            Log.e(TAG, "Compile: ${GLES20.glGetShaderInfoLog(shader)}")
            GLES20.glDeleteShader(shader)
            return 0
        }
        return shader
    }
}
