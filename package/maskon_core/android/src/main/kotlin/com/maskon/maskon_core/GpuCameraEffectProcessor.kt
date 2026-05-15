package com.maskon.maskon_core

import android.util.Log
import android.view.Surface
import androidx.camera.core.ProcessingException
import androidx.camera.core.SurfaceOutput
import androidx.camera.core.SurfaceProcessor
import androidx.camera.core.SurfaceRequest
import java.io.File
import java.util.concurrent.ExecutorService
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

internal class GpuCameraEffectProcessor(
    private val glExecutor: ExecutorService,
    private val snapshotProvider: () -> MaskFilamentRenderer.RecordingStateSnapshot?,
) : SurfaceProcessor {

    private data class OutputRegistration(
        val surfaceOutput: SurfaceOutput,
        val surface: Surface,
        val compositorTargetId: Int,
    )

    private val compositor = GpuCameraMaskCompositor()
    private val released = AtomicBoolean(false)
    private val inputTransform = FloatArray(MATRIX_SIZE)
    private val targetTransform = FloatArray(MATRIX_SIZE)
    private val outputs = LinkedHashMap<SurfaceOutput, OutputRegistration>()
    private val pendingBundleDir = AtomicReference<File?>(null)
    private var compositorInitialized = false

    override fun onInputSurface(request: SurfaceRequest) {
        runOnGl {
            if (released.get()) {
                request.willNotProvideSurface()
                return@runOnGl
            }
            try {
                val input = compositor.initialize(request.resolution.width, request.resolution.height)
                compositorInitialized = true
                compositor.setOnFrameAvailableListener {
                    runOnGl { renderFrame() }
                }
                request.provideSurface(input.surface, glExecutor) { result ->
                    Log.i(TAG, "Camera effect input surface closed result=${result.resultCode}")
                }
                consumePendingBundle()
            } catch (t: Throwable) {
                Log.e(TAG, "Unable to provide camera effect input surface", t)
                request.willNotProvideSurface()
                throw ProcessingException()
            }
        }
    }

    override fun onOutputSurface(surfaceOutput: SurfaceOutput) {
        runOnGl {
            if (released.get()) {
                surfaceOutput.close()
                return@runOnGl
            }
            var surface: Surface? = null
            try {
                val outputSurface = surfaceOutput.getSurface(glExecutor) { event ->
                    if (event.eventCode == SurfaceOutput.Event.EVENT_REQUEST_CLOSE) {
                        detachOutput(event.surfaceOutput)
                    }
                }
                surface = outputSurface
                val targetId = compositor.attachOutputSurface(
                    targets = surfaceOutput.targets,
                    surface = outputSurface,
                    width = surfaceOutput.size.width,
                    height = surfaceOutput.size.height,
                    sensorToBufferTransform = surfaceOutput.getSensorToBufferTransform(),
                )
                outputs[surfaceOutput] = OutputRegistration(
                    surfaceOutput = surfaceOutput,
                    surface = outputSurface,
                    compositorTargetId = targetId,
                )
                surface = null
            } catch (t: Throwable) {
                Log.e(TAG, "Unable to attach camera effect output surface", t)
                try {
                    surface?.release()
                } catch (releaseError: Throwable) {
                    Log.w(TAG, "SurfaceOutput surface release failed after attach error", releaseError)
                }
                surfaceOutput.close()
                throw ProcessingException()
            }
        }
    }

    fun setMaskBundle(bundleDir: File) {
        pendingBundleDir.set(bundleDir)
        runOnGl { consumePendingBundle() }
    }

    fun release() {
        if (!released.compareAndSet(false, true)) return
        try {
            glExecutor.execute {
                releaseOnGl()
            }
        } catch (t: RejectedExecutionException) {
            Log.w(TAG, "GPU camera effect release rejected", t)
        }
    }

    private fun renderFrame() {
        if (released.get()) return
        val timestampNanos = try {
            compositor.updateCameraFrame()
        } catch (t: Throwable) {
            Log.w(TAG, "Skipping camera effect frame; update failed", t)
            return
        }
        consumePendingBundle()
        compositor.updateFacePatch(snapshotProvider())
        compositor.copyCameraTransform(inputTransform)
        for (registration in outputs.values) {
            try {
                registration.surfaceOutput.updateTransformMatrix(targetTransform, inputTransform)
                compositor.setTargetTransform(registration.compositorTargetId, targetTransform)
            } catch (t: Throwable) {
                Log.w(TAG, "Camera effect output transform failed", t)
            }
        }
        try {
            compositor.renderCameraFrame(timestampNanos)
        } catch (t: Throwable) {
            Log.e(TAG, "Camera effect render failed", t)
        }
    }

    private fun consumePendingBundle() {
        if (!compositorInitialized || released.get()) {
            return
        }
        val bundleDir = pendingBundleDir.getAndSet(null) ?: return
        try {
            compositor.loadFacePatchBundle(bundleDir)
            Log.i(TAG, "Loaded face patch bundle for GPU recording: ${bundleDir.absolutePath}")
        } catch (t: Throwable) {
            Log.e(TAG, "GPU face patch bundle load failed: ${bundleDir.absolutePath}", t)
        }
    }

    private fun detachOutput(surfaceOutput: SurfaceOutput) {
        val registration = outputs.remove(surfaceOutput) ?: return
        compositor.detachOutputSurface(registration.compositorTargetId)
        try {
            registration.surface.release()
        } catch (t: Throwable) {
            Log.w(TAG, "SurfaceOutput surface release failed", t)
        }
        try {
            registration.surfaceOutput.close()
        } catch (t: Throwable) {
            Log.w(TAG, "SurfaceOutput close failed", t)
        }
    }

    private fun releaseOnGl() {
        for (registration in outputs.values.toList()) {
            detachOutput(registration.surfaceOutput)
        }
        compositor.release()
        compositorInitialized = false
        pendingBundleDir.set(null)
    }

    private fun runOnGl(block: () -> Unit) {
        try {
            glExecutor.execute {
                if (!released.get()) {
                    block()
                }
            }
        } catch (t: RejectedExecutionException) {
            Log.w(TAG, "GPU camera effect task rejected", t)
        }
    }

    private companion object {
        private const val TAG = "MaskonGpuCameraEffect"
        private const val MATRIX_SIZE = 16
    }
}
