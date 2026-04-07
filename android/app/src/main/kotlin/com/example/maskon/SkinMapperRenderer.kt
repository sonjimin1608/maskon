package com.example.maskon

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
 * Independent EGL context that receives CameraX frames via an OES texture,
 * applies a skin-tone shift using the segmentation mask,
 * and outputs the processed result to the Flutter preview texture.
 */
class SkinMapperRenderer(outputSurfaceTexture: SurfaceTexture) {

    companion object {
        private const val TAG = "SkinMapperRenderer"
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

        private const val FRAGMENT_SHADER = """
            #extension GL_OES_EGL_image_external : require
            precision mediump float;
            varying vec2 vTexCoord;
            uniform samplerExternalOES uCameraTexture;
            uniform sampler2D uMaskTexture;
            uniform mat4 uCameraTransform;
            uniform vec3 uTargetColor;
            uniform float uEnabled;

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
                vec2 uv = (uCameraTransform * vec4(vTexCoord, 0.0, 1.0)).xy;
                vec4 cam = texture2D(uCameraTexture, uv);

                if (uEnabled < 0.5) {
                    gl_FragColor = cam;
                    return;
                }

                vec2 maskUV = vec2(1.0 - vTexCoord.x, 1.0 - vTexCoord.y);
                float mask = texture2D(uMaskTexture, maskUV).r;

                vec3 hsv = rgb2hsv(cam.rgb);
                float skin = skinLikelihood(hsv);

                vec3 tgtHsv = rgb2hsv(uTargetColor);
                vec3 skinRgb = hsv2rgb(vec3(tgtHsv.x, tgtHsv.y, hsv.z));

                float strength = mask * skin;
                gl_FragColor = vec4(mix(cam.rgb, skinRgb, strength), 1.0);
            }
        """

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
    private var eglSurface: EGLSurface = EGL14.EGL_NO_SURFACE

    lateinit var cameraSurfaceTexture: SurfaceTexture
        private set
    lateinit var cameraSurface: Surface
        private set

    private var oesTextureId = 0
    private var maskTextureId = 0
    private var programId = 0
    private var vertexBuffer: FloatBuffer? = null
    private var aPositionLoc = -1
    private var aTexCoordLoc = -1
    private var uCameraTexLoc = -1
    private var uMaskTexLoc = -1
    private var uCamTransformLoc = -1
    private var uTargetColorLoc = -1
    private var uEnabledLoc = -1

    private val cameraTransform = FloatArray(16).apply { Matrix.setIdentityM(this, 0) }
    @Volatile
    private var targetColor = floatArrayOf(
        DEFAULT_SKIN_TARGET.x.toFloat(),
        DEFAULT_SKIN_TARGET.y.toFloat(),
        DEFAULT_SKIN_TARGET.z.toFloat(),
    )
    @Volatile private var skinMappingEnabled = false
    @Volatile private var vpWidth = 1
    @Volatile private var vpHeight = 1
    private val frameAvailable = AtomicBoolean(false)
    @Volatile private var released = false

    init {
        val latch = CountDownLatch(1)
        glHandler.post {
            setupEGL(Surface(outputSurfaceTexture))
            setupGL()
            latch.countDown()
        }
        latch.await(5, TimeUnit.SECONDS)
    }

    fun setOutputSize(width: Int, height: Int) {
        if (width <= 0 || height <= 0) return
        vpWidth = width
        vpHeight = height
        glHandler.post { cameraSurfaceTexture.setDefaultBufferSize(width, height) }
    }

    fun setSkinTargetColor(color: Vec3) {
        targetColor = floatArrayOf(
            color.x.toFloat(),
            color.y.toFloat(),
            color.z.toFloat(),
        )
    }

    fun enableSkinMapping() {
        skinMappingEnabled = true
    }

    fun disableSkinMapping() {
        skinMappingEnabled = false
    }

    fun updateSegmentationMask(srcBuffer: ByteBuffer, width: Int, height: Int) {
        val floats = srcBuffer.asFloatBuffer()
        val bytes = ByteBuffer.allocateDirect(width * height).order(ByteOrder.nativeOrder())
        for (index in 0 until width * height) {
            bytes.put((floats.get(index) * 255f).toInt().coerceIn(0, 255).toByte())
        }
        bytes.flip()

        glHandler.post {
            if (released) return@post
            makeCurrent()
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, maskTextureId)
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
        }
    }

    fun release() {
        if (released) return
        released = true
        val latch = CountDownLatch(1)
        glHandler.post {
            cameraSurfaceTexture.setOnFrameAvailableListener(null)
            cameraSurface.release()
            cameraSurfaceTexture.release()
            if (programId != 0) {
                GLES20.glDeleteProgram(programId)
            }
            GLES20.glDeleteTextures(2, intArrayOf(oesTextureId, maskTextureId), 0)
            teardownEGL()
            latch.countDown()
        }
        latch.await(2, TimeUnit.SECONDS)
        glThread.quitSafely()
        Log.d(TAG, "Released")
    }

    private fun setupEGL(outputSurface: Surface) {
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
            EGL14.EGL_NONE,
        )
        val configs = arrayOfNulls<EGLConfig>(1)
        val numConfigs = IntArray(1)
        EGL14.eglChooseConfig(eglDisplay, configAttributes, 0, configs, 0, 1, numConfigs, 0)

        val contextAttributes = intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE)
        eglContext = EGL14.eglCreateContext(
            eglDisplay,
            configs[0]!!,
            EGL14.EGL_NO_CONTEXT,
            contextAttributes,
            0,
        )
        eglSurface = EGL14.eglCreateWindowSurface(
            eglDisplay,
            configs[0]!!,
            outputSurface,
            intArrayOf(EGL14.EGL_NONE),
            0,
        )
        makeCurrent()
        Log.d(TAG, "EGL ready: ${GLES20.glGetString(GLES20.GL_VERSION)}")
    }

    private fun teardownEGL() {
        EGL14.eglMakeCurrent(
            eglDisplay,
            EGL14.EGL_NO_SURFACE,
            EGL14.EGL_NO_SURFACE,
            EGL14.EGL_NO_CONTEXT,
        )
        if (eglSurface != EGL14.EGL_NO_SURFACE) {
            EGL14.eglDestroySurface(eglDisplay, eglSurface)
        }
        if (eglContext != EGL14.EGL_NO_CONTEXT) {
            EGL14.eglDestroyContext(eglDisplay, eglContext)
        }
        if (eglDisplay != EGL14.EGL_NO_DISPLAY) {
            EGL14.eglTerminate(eglDisplay)
        }
    }

    private fun makeCurrent() {
        EGL14.eglMakeCurrent(eglDisplay, eglSurface, eglSurface, eglContext)
    }

    private fun setupGL() {
        val textures = IntArray(2)
        GLES20.glGenTextures(2, textures, 0)
        oesTextureId = textures[0]
        maskTextureId = textures[1]

        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, oesTextureId)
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

        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, maskTextureId)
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

        cameraSurfaceTexture = SurfaceTexture(oesTextureId)
        cameraSurface = Surface(cameraSurfaceTexture)
        cameraSurfaceTexture.setOnFrameAvailableListener(
            {
                frameAvailable.set(true)
                glHandler.post { drawFrame() }
            },
            glHandler,
        )

        programId = buildProgram(VERTEX_SHADER, FRAGMENT_SHADER)
        aPositionLoc = GLES20.glGetAttribLocation(programId, "aPosition")
        aTexCoordLoc = GLES20.glGetAttribLocation(programId, "aTexCoord")
        uCameraTexLoc = GLES20.glGetUniformLocation(programId, "uCameraTexture")
        uMaskTexLoc = GLES20.glGetUniformLocation(programId, "uMaskTexture")
        uCamTransformLoc = GLES20.glGetUniformLocation(programId, "uCameraTransform")
        uTargetColorLoc = GLES20.glGetUniformLocation(programId, "uTargetColor")
        uEnabledLoc = GLES20.glGetUniformLocation(programId, "uEnabled")

        vertexBuffer = ByteBuffer.allocateDirect(QUAD_DATA.size * 4)
            .order(ByteOrder.nativeOrder())
            .asFloatBuffer()
            .put(QUAD_DATA)
            .also { it.position(0) }

        Log.d(TAG, "GL ready: program=$programId oes=$oesTextureId mask=$maskTextureId")
    }

    private fun drawFrame() {
        if (released || !frameAvailable.getAndSet(false)) return
        makeCurrent()

        cameraSurfaceTexture.updateTexImage()
        cameraSurfaceTexture.getTransformMatrix(cameraTransform)

        GLES20.glViewport(0, 0, vpWidth, vpHeight)
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
        GLES20.glUseProgram(programId)

        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, oesTextureId)
        GLES20.glUniform1i(uCameraTexLoc, 0)

        GLES20.glActiveTexture(GLES20.GL_TEXTURE1)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, maskTextureId)
        GLES20.glUniform1i(uMaskTexLoc, 1)

        GLES20.glUniformMatrix4fv(uCamTransformLoc, 1, false, cameraTransform, 0)
        val color = targetColor
        GLES20.glUniform3f(uTargetColorLoc, color[0], color[1], color[2])
        GLES20.glUniform1f(uEnabledLoc, if (skinMappingEnabled) 1.0f else 0.0f)

        val stride = 16
        vertexBuffer?.position(0)
        GLES20.glEnableVertexAttribArray(aPositionLoc)
        GLES20.glVertexAttribPointer(aPositionLoc, 2, GLES20.GL_FLOAT, false, stride, vertexBuffer)
        vertexBuffer?.position(2)
        GLES20.glEnableVertexAttribArray(aTexCoordLoc)
        GLES20.glVertexAttribPointer(aTexCoordLoc, 2, GLES20.GL_FLOAT, false, stride, vertexBuffer)

        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)

        GLES20.glDisableVertexAttribArray(aPositionLoc)
        GLES20.glDisableVertexAttribArray(aTexCoordLoc)
        EGL14.eglSwapBuffers(eglDisplay, eglSurface)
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
