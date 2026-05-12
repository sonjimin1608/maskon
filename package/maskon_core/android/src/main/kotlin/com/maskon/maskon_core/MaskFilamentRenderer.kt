package com.maskon.maskon_core

import android.content.Context
import android.graphics.BitmapFactory
import android.util.Log
import android.view.Choreographer
import android.view.SurfaceView
import com.google.android.filament.Engine
import com.google.android.filament.IndexBuffer
import com.google.android.filament.Material
import com.google.android.filament.MaterialInstance
import com.google.android.filament.RenderableManager
import com.google.android.filament.Texture
import com.google.android.filament.TextureSampler
import com.google.android.filament.VertexBuffer
import com.google.android.filament.View
import com.google.android.filament.android.UiHelper
import com.google.android.filament.utils.ModelViewer
import com.google.android.filament.utils.Utils
import com.google.mediapipe.tasks.components.containers.NormalizedLandmark
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarkerResult
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.atomic.AtomicReference

class MaskFilamentRenderer(
    private val context: Context,
    private val surfaceView: SurfaceView
) {
    private var modelViewer: ModelViewer? = null
    private lateinit var choreographer: Choreographer
    private val latestResult = AtomicReference<FaceLandmarkerResult?>(null)

    // Sub-stage 9-bis canonical geometry — gltfio 로드 GLB 의 geometry 를 우리가 관리하는
    // 동적 VertexBuffer/IndexBuffer 로 교체. position 은 매 프레임 갱신, uv/indices 는 정적.
    //
    // 1차 midpoint subdivision 적용:
    //   * Base 468 verts (인덱스 0..467) 는 MediaPipe landmark 로 직접 갱신.
    //   * 추가 verts (인덱스 468..) 는 부모 두 base vertex 의 중점 — parent_map.bin 사이드카로
    //     부모 인덱스를 알고, 매 프레임 base position 의 평균으로 위치 계산.
    private var canonicalVB: VertexBuffer? = null
    private var canonicalIB: IndexBuffer? = null
    private var canonicalPositions: ByteBuffer? = null   // direct, native-order, totalVertCount × float3
    private var canonicalPositionsFloat: java.nio.FloatBuffer? = null  // 위 ByteBuffer 의 FloatBuffer view (캐싱)
    private var canonicalPositionsArray: FloatArray? = null  // bulk put 용 워킹 배열 (totalVerts × 3, 1회 할당)
    private var canonicalParentA: IntArray? = null       // 새 vertex 의 첫 부모 인덱스 (length = newVertCount)
    private var canonicalParentB: IntArray? = null       // 새 vertex 의 둘째 부모 인덱스
    private var canonicalTotalVertCount: Int = 0         // base + new = total
    private var canonicalIndexCount: Int = 0
    private var canonicalReady: Boolean = false
    private var canonicalRenderableEntity: Int = 0       // setLayerMask 로 mesh visibility on/off
    private var canonicalVisible: Boolean = true         // 마지막 visibility 캐시 (중복 setLayerMask 회피)
    private var canonicalFaceTexture: Texture? = null    // baseColorMap 에 binding 된 face.jpg
    private var canonicalMaterial: Material? = null      // .filamat 로드된 unlit material
    private var canonicalMaterialInstance: MaterialInstance? = null  // 우리 instance

    private val frameCallback = object : Choreographer.FrameCallback {
        override fun doFrame(currentTimeNanos: Long) {
            val mv = modelViewer ?: return
            choreographer.postFrameCallback(this)

            // [Sub-stage 9-bis 카메라 정합]
            // 메시는 origin 중심, ~16cm 폭. 정면에서 보려면 카메라가 +Z 쪽에 있어야 함.
            // ModelViewer 의 orbit manipulator 가 카메라를 마음대로 움직이는 것을
            // 매 프레임 lookAt 으로 무력화. (실제 phone 카메라 FOV 매칭은 Phase 5.)
            mv.camera.lookAt(
                0.0, 0.0, 0.5,    // eye = +Z 쪽 50cm
                0.0, 0.0, 0.0,    // 메시 중심 응시
                0.0, 1.0, 0.0,    // up = +Y
            )

            // Phase 4: MediaPipe landmarks → vertex buffer position 갱신.
            // 얼굴 미detect 시: vertex 가 setupCanonicalGeometry 의 초기 평면 위치
            // 그대로라 화면 중앙에 default 메시가 떠있음 → setLayerMask 로 hide.
            val result = latestResult.get()
            val haveFace = result != null && result.faceLandmarks().isNotEmpty()
            if (haveFace) {
                updateCanonicalPositions(result!!.faceLandmarks()[0])
            }
            setCanonicalVisible(haveFace)

            modelViewer?.render(currentTimeNanos)
        }
    }

    /**
     * Renderable layer mask 토글로 mesh 표시 on/off.
     *
     * Filament 의 default visible layer 는 0x01. `setLayerMask(select=0xFF, values=0x01)` 이면
     * 정상 렌더, `values=0x00` 이면 어떤 layer 도 안 매칭되어 culled. 매 프레임 중복
     * set 회피를 위해 `canonicalVisible` 캐시.
     */
    private fun setCanonicalVisible(visible: Boolean) {
        if (visible == canonicalVisible) return
        if (!canonicalReady) return
        val mv = modelViewer ?: return
        if (canonicalRenderableEntity == 0) return
        try {
            val rm = mv.engine.renderableManager
            val instance = rm.getInstance(canonicalRenderableEntity)
            if (instance == 0) return
            rm.setLayerMask(instance, 0xFF, if (visible) 0x01 else 0x00)
            canonicalVisible = visible
        } catch (t: Throwable) {
            Log.w(TAG, "setCanonicalVisible($visible) failed", t)
        }
    }

    init {
        try {
            Utils.init()
            // 카메라 PreviewView 위에 alpha 합성으로 그려야 하므로
            // swapchain 자체를 RGBA8(투명) 로 생성한다. 기본 ModelViewer 생성자는
            // isOpaque=true UiHelper 를 만들어 검정 배경 윈도우를 생성하므로
            // blendMode=TRANSLUCENT + clearAlpha=0 만으로는 카메라가 검게 덮인다.
            val uiHelper = UiHelper(UiHelper.ContextErrorPolicy.DONT_CHECK).apply {
                isOpaque = false
            }
            modelViewer = ModelViewer(surfaceView, Engine.create(), uiHelper)
            modelViewer?.let { mv ->
                mv.view.blendMode = View.BlendMode.TRANSLUCENT
                mv.scene.skybox = null
                val options = mv.renderer.clearOptions
                options.clear = true
                options.clearColor = floatArrayOf(0f, 0f, 0f, 0f)
                mv.renderer.clearOptions = options

                // Filament default 의 ACES tone mapping 이 midtones 를 살짝 lift 시켜
                // unlit 텍스처가 원본보다 밝게 보임. AR overlay 는 raw 색감이 정확하니
                // post-processing 비활성. (bloom/dithering/vignette 등 다 함께 꺼짐.)
                mv.view.isPostProcessingEnabled = false
            }

            choreographer = Choreographer.getInstance()
            choreographer.postFrameCallback(frameCallback)
            Log.i(TAG, "MaskFilamentRenderer initialized successfully")
        } catch (e: Exception) {
            Log.e(TAG, "Failed to initialize MaskFilamentRenderer", e)
        }
    }

    fun loadGlb(absolutePath: String) {
        try {
            java.io.FileInputStream(java.io.File(absolutePath)).use { input ->
                val bytes = input.readBytes()
                val buffer = ByteBuffer.allocateDirect(bytes.size)
                buffer.put(bytes)
                buffer.rewind()
                modelViewer?.loadModelGlb(buffer)
            }
            // setupCanonicalGeometry 가 우리 custom unlit `.filamat` 머티리얼로 swap 하므로
            // directional lights / IBL 은 영향 없음 (lighting=0 자체). scene 에 light 추가하지
            // 않는다 — 이전 PBR 시도 시 잔존이던 4-light 추가 코드는 제거됨.
            Log.i(TAG, "Successfully loaded GLB: $absolutePath")
        } catch (e: Exception) {
            Log.e(TAG, "Error loading GLB", e)
        }
    }

    fun loadMaskBundle(
        glbPath: String,
        indicesPath: String,
        uvsPath: String,
        parentMapPath: String,
    ) {
        clearLandmarks()
        releaseCurrentMask()
        loadGlb(glbPath)
        val requiredSidecars = listOf(indicesPath, uvsPath, parentMapPath)
        if (requiredSidecars.any { !File(it).exists() || File(it).length() == 0L }) {
            Log.w(TAG, "Mask sidecar files are missing; rendering GLB without face-deformed geometry")
            return
        }
        setupCanonicalGeometry(indicesPath, uvsPath, parentMapPath)
    }

    /**
     * gltfio 가 로드한 canonical_sample.glb 의 renderable 의 geometry 를 우리 소유의
     * 동적 VertexBuffer/IndexBuffer 로 교체. material/texture 는 gltfio 가 셋업한 그대로.
     *
     * 호출 시점: `loadGlb` 가 끝난 직후. (gltfio 가 mv.asset 을 만든 뒤여야 entity 접근 가능.)
     *
     * 입력 aux 파일 (MainActivity.ensureUserMaskExtracted 가 user_mask/ 로 풀어둔 것):
     *   * `mask.indices.bin`     — uint32 LE, 트라이앵글 인덱스 (3592 tri × 3 = 10776 개, 1차 subdivision 후)
     *   * `mask.uvs.bin`         — float32 LE, UV 좌표 (1833 verts × 2 = 3666 개, 1차 subdivision 후)
     *   * `mask.parent_map.bin`  — uint32 LE, 새 verts (1365개) 의 부모 base vertex 인덱스 페어 (× 2)
     *
     * VertexBuffer 레이아웃:
     *   * slot 0 — POSITION  float3            (동적, 매 프레임 setBufferAt 으로 갱신)
     *   * slot 1 — UV0       float2            (정적, 베이크된 값 한 번만 주입)
     *   * slot 2 — TANGENTS  short4 normalized (정적 identity quaternion)
     *
     * TANGENTS 인코딩은 Filament 의 ubershader 가 SHORT4 normalized quaternion 을
     * 기대 → identity quaternion (0,0,0,1) 을 [-32768, 32767] 정규화 영역으로
     * 매핑하면 (0, 0, 0, 32767). FLOAT4 로 시도하면 lighting=0 (검정/회색 emissive
     * 만 보임) 증상.
     */
    fun setupCanonicalGeometry(indicesPath: String, uvsPath: String, parentMapPath: String) {
        val mv = modelViewer ?: run {
            Log.e(TAG, "setupCanonicalGeometry: modelViewer null")
            return
        }
        val asset = mv.asset ?: run {
            Log.e(TAG, "setupCanonicalGeometry: asset null (loadGlb 호출 전?)")
            return
        }

        try {
            val engine = mv.engine
            val indicesBuf = loadIndicesBin(indicesPath)
            val uvsBuf = loadUvsBin(uvsPath)
            val indexCount = indicesBuf.remaining() / 4
            canonicalIndexCount = indexCount

            // Parent map 사이드카 로드 — 1차 midpoint subdivision 의 새 vertex 부모 인덱스.
            // uvs.bin 이 (totalVerts × 2) float32 라 totalVerts 를 거기서 역산.
            val totalVerts = uvsBuf.remaining() / (2 * 4)
            canonicalTotalVertCount = totalVerts
            val newVertCount = totalVerts - BASE_VERT_COUNT
            require(newVertCount >= 0) { "uvs.bin verts ($totalVerts) < BASE_VERT_COUNT ($BASE_VERT_COUNT)" }
            loadParentMap(parentMapPath, newVertCount)

            // 동적 position 버퍼 — direct, native-order, totalVerts × float3.
            // FloatBuffer view 와 워킹 FloatArray 를 1회 할당해 매 프레임 재사용.
            // (이전: 매 프레임 FloatArray + putFloat 5499회 → ~5.5KB GC + JNI 오버헤드.
            //  현재: 워킹 FloatArray 에만 채우고 bulk put(FloatArray) 1회 호출.)
            val positions = ByteBuffer.allocateDirect(totalVerts * 3 * 4)
                .order(ByteOrder.LITTLE_ENDIAN)
            val positionsFloat = positions.asFloatBuffer()
            val positionsArray = FloatArray(totalVerts * 3)
            val uvFloats = uvsBuf.duplicate().order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
            // 초기 fill: UV 좌표를 NDC 3D 평면에 매핑해 face-like 정적 배치.
            // (첫 frame 에 MediaPipe landmarks + parent 평균으로 즉시 덮어쓰여짐.)
            for (i in 0 until totalVerts) {
                val u = uvFloats.get(i * 2)
                val v = uvFloats.get(i * 2 + 1)
                positionsArray[i * 3] = (u * 2f - 1f) * COORD_SCALE_X
                positionsArray[i * 3 + 1] = (v * 2f - 1f) * COORD_SCALE_Y
                positionsArray[i * 3 + 2] = 0f
            }
            positionsFloat.position(0)
            positionsFloat.put(positionsArray)
            positions.rewind()
            canonicalPositions = positions
            canonicalPositionsFloat = positionsFloat
            canonicalPositionsArray = positionsArray

            // TANGENTS 버퍼 — SHORT4 normalized identity quaternion.
            // Filament 의 PBR ubershader 가 normalized SHORT4 quaternion 으로 TBN
            // frame 을 기대. identity quaternion (0,0,0,1) 의 정규화 정수 표현:
            // (0, 0, 0, 32767). 평면 face mesh 라 모든 vertex 동일 frame.
            val tangents = ByteBuffer.allocateDirect(totalVerts * 4 * 2)
                .order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until totalVerts) {
                tangents.putShort(0)         // qx
                tangents.putShort(0)         // qy
                tangents.putShort(0)         // qz
                tangents.putShort(32767)     // qw = 1.0 normalized
            }
            tangents.rewind()

            // VertexBuffer — 3 슬롯: POSITION(0), UV0(1), TANGENTS(2 normalized).
            val vb = VertexBuffer.Builder()
                .vertexCount(totalVerts)
                .bufferCount(3)
                .attribute(VertexBuffer.VertexAttribute.POSITION, 0,
                    VertexBuffer.AttributeType.FLOAT3, 0, 12)
                .attribute(VertexBuffer.VertexAttribute.UV0, 1,
                    VertexBuffer.AttributeType.FLOAT2, 0, 8)
                .attribute(VertexBuffer.VertexAttribute.TANGENTS, 2,
                    VertexBuffer.AttributeType.SHORT4, 0, 8)
                .normalized(VertexBuffer.VertexAttribute.TANGENTS)
                .build(engine)
            vb.setBufferAt(engine, 0, positions)
            vb.setBufferAt(engine, 1, uvsBuf)
            vb.setBufferAt(engine, 2, tangents)
            canonicalVB = vb

            // IndexBuffer — uint32 × indexCount.
            val ib = IndexBuffer.Builder()
                .indexCount(indexCount)
                .bufferType(IndexBuffer.Builder.IndexType.UINT)
                .build(engine)
            ib.setBuffer(engine, indicesBuf)
            canonicalIB = ib

            // gltfio 가 만든 renderable entity 찾기 → 첫 primitive 의 geometry 교체.
            val rm = engine.renderableManager
            val renderableEntity = asset.entities.firstOrNull { rm.hasComponent(it) }
                ?: run {
                    Log.e(TAG, "setupCanonicalGeometry: asset 에 renderable component 없음")
                    return
                }
            canonicalRenderableEntity = renderableEntity
            val instance = rm.getInstance(renderableEntity)
            rm.setGeometryAt(
                instance, 0,
                RenderableManager.PrimitiveType.TRIANGLES,
                vb, ib,
                0, indexCount,
            )

            // [정공] gltfio 가 만든 PBR 머티리얼을 우리 custom unlit material 로 교체.
            // 이전 시도들 (TANGENTS 인코딩 / KHR_materials_unlit injection / emissive
            // trick) 모두 검정/회색/invisible — gltfio ubershader 가 setGeometryAt
            // + 동적 VertexBuffer 조합을 제대로 못 처리. matc 컴파일된 .filamat 로
            // 직접 unlit 셰이더 만들어 우회.
            val matFilePath = File(File(uvsPath).parent!!, "canonical_unlit.filamat").absolutePath
            val faceJpgPath = File(File(uvsPath).parent!!, "mask.face.jpg").absolutePath
            val customMI = buildCanonicalMaterialInstance(engine, matFilePath, faceJpgPath)
            if (customMI != null) {
                rm.setMaterialInstanceAt(instance, 0, customMI)
                Log.i(TAG, "Custom unlit MaterialInstance applied via .filamat")
            } else {
                Log.w(TAG, "buildCanonicalMaterialInstance 실패 — gltfio 의 머티리얼 그대로 사용 (회색/invisible 예상)")
            }

            canonicalReady = true
            // 첫 face detect 전까지 메시는 invisible — 화면 중앙에 default 평면 mesh 가
            // 떠있는 현상 방지. updateLandmarks 후 frameCallback 에서 visible 로 전환.
            rm.setLayerMask(instance, 0xFF, 0x00)
            canonicalVisible = false
            Log.i(TAG, "Canonical geometry installed — total verts=$canonicalTotalVertCount " +
                "(base=$BASE_VERT_COUNT + new=${canonicalTotalVertCount - BASE_VERT_COUNT}), " +
                "indices=$indexCount")
        } catch (e: Exception) {
            Log.e(TAG, "setupCanonicalGeometry failed", e)
        }
    }

    /**
     * Phase 4: MediaPipe FaceLandmarker 의 478 landmarks (468 face + 10 iris) 중 첫 468 을
     * NDC 좌표로 변환해 canonical VertexBuffer 의 POSITION 슬롯에 주입.
     *
     * 좌표계:
     *   * MediaPipe lm.x ∈ [0,1] → NDC x = (lm.x*2-1) — 화면 좌→우
     *   * MediaPipe lm.y ∈ [0,1], 위가 0 → NDC y = (1-lm.y*2) — 부호 반전 (OpenGL +Y up)
     *   * MediaPipe lm.z 는 상대 깊이 — 그대로 -z 부호 적용 후 스케일
     *
     * 전면 카메라 mirror 는 FaceAnalyzer 에서 이미 적용 (PreviewView 와 정합).
     */
    private fun updateCanonicalPositions(landmarks: List<NormalizedLandmark>) {
        if (!canonicalReady) return
        val mv = modelViewer ?: return
        val positions = canonicalPositions ?: return
        val positionsFloat = canonicalPositionsFloat ?: return
        val arr = canonicalPositionsArray ?: return
        val vb = canonicalVB ?: return
        if (landmarks.size < BASE_VERT_COUNT) return
        val totalVerts = canonicalTotalVertCount
        val parentA = canonicalParentA
        val parentB = canonicalParentB

        // 1) Base 468 verts — MediaPipe landmark 직접 → 워킹 배열 첫 영역에 채움.
        //    (이 영역은 동시에 새 verts 의 부모 평균 계산용 lookup 으로도 쓰임.)
        for (i in 0 until BASE_VERT_COUNT) {
            val lm = landmarks[i]
            arr[i * 3] = (lm.x() * 2f - 1f) * COORD_SCALE_X
            arr[i * 3 + 1] = (1f - lm.y() * 2f) * COORD_SCALE_Y
            arr[i * 3 + 2] = -lm.z() * COORD_SCALE_X  // depth scale 은 x 와 동일 비율
        }
        // 2) 새 verts — 부모 두 base vertex 의 평균 (1차 midpoint subdivision).
        //    부모 인덱스는 항상 base 범위 (0..467) 안 (베이크에서 보장).
        if (parentA != null && parentB != null) {
            val newCount = totalVerts - BASE_VERT_COUNT
            var dst = BASE_VERT_COUNT * 3
            for (i in 0 until newCount) {
                val pa = parentA[i] * 3
                val pb = parentB[i] * 3
                arr[dst] = (arr[pa] + arr[pb]) * 0.5f
                arr[dst + 1] = (arr[pa + 1] + arr[pb + 1]) * 0.5f
                arr[dst + 2] = (arr[pa + 2] + arr[pb + 2]) * 0.5f
                dst += 3
            }
        }
        // 3) 워킹 배열 → ByteBuffer 단 한 번 bulk copy. JNI 호출 1회.
        positionsFloat.position(0)
        positionsFloat.put(arr, 0, totalVerts * 3)
        positions.rewind()
        vb.setBufferAt(mv.engine, 0, positions)
    }

    /**
     * parent_map.bin 로드: uint32 LE, 각 새 vertex 마다 (parent_a, parent_b).
     * 결과는 두 IntArray (parentA[], parentB[]) 로 분리 저장 — 매 프레임 lookup 빠름.
     */
    private fun loadParentMap(absolutePath: String, expectedNewVertCount: Int) {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size % 8 == 0) {
            "parent_map.bin 크기가 8 의 배수가 아님: ${bytes.size}"
        }
        val pairCount = bytes.size / 8
        require(pairCount == expectedNewVertCount) {
            "parent_map.bin 의 페어 수 비정상: 기대 $expectedNewVertCount, 실제 $pairCount " +
                "(파일 stale? 베이크 재실행 필요)"
        }
        val intBuf = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asIntBuffer()
        val a = IntArray(pairCount)
        val b = IntArray(pairCount)
        for (i in 0 until pairCount) {
            a[i] = intBuf.get(i * 2)
            b[i] = intBuf.get(i * 2 + 1)
            require(a[i] in 0 until BASE_VERT_COUNT && b[i] in 0 until BASE_VERT_COUNT) {
                "parent_map.bin 인덱스 ${a[i]}/${b[i]} 가 base 범위(0..${BASE_VERT_COUNT - 1}) 밖"
            }
        }
        canonicalParentA = a
        canonicalParentB = b
    }

    /**
     * .filamat 파일과 face.jpg 를 로드해서 우리 custom unlit MaterialInstance 빌드.
     *
     * .filamat: matc 컴파일 결과 (Filament Material Definition Language → SPIR-V).
     * source_face.jpg: 베이크된 face texture, baseColorMap 슬롯에 binding.
     *
     * Material/Texture 는 클래스 필드로 보존해서 destroy 시 해제.
     */
    private fun buildCanonicalMaterialInstance(
        engine: Engine,
        filamatPath: String,
        jpgPath: String,
    ): MaterialInstance? {
        try {
            // 1. .filamat 파일을 ByteBuffer 로 로드
            val matBytes = File(filamatPath).readBytes()
            val matBuffer = ByteBuffer.allocateDirect(matBytes.size).apply {
                order(ByteOrder.nativeOrder())
                put(matBytes)
                rewind()
            }

            // 2. Material 빌드
            val material = Material.Builder()
                .payload(matBuffer, matBuffer.remaining())
                .build(engine)
            canonicalMaterial = material

            // 3. face.jpg → Filament Texture
            val texture = loadJpgAsTexture(engine, jpgPath)
                ?: throw RuntimeException("face.jpg 텍스처 로드 실패: $jpgPath")
            canonicalFaceTexture = texture

            // 4. MaterialInstance 만들어 baseColorMap 에 텍스처 binding
            //
            // [A안: 화질] mipmap + 이방성 필터링.
            //   * MinFilter.LINEAR_MIPMAP_LINEAR — 트라이리니어 필터링. 텍스처가
            //     축소(minify)될 때 가장 가까운 두 mip 레벨에서 bilinear 한 결과를
            //     선형 보간 → 깜빡임/모아레/픽셀 그리드 제거.
            //   * MagFilter.LINEAR — 확대(magnify)될 때도 bilinear, 픽셀 단위 끊김 방지.
            //   * anisotropy 8.0 — 텍스처가 카메라에 비스듬할 때 (얼굴 회전 시) 특히
            //     매끄럽게 sampling. 모바일 GPU 대부분 지원, 비용은 미미.
            val mi = material.createInstance()
            val sampler = TextureSampler(
                TextureSampler.MinFilter.LINEAR_MIPMAP_LINEAR,
                TextureSampler.MagFilter.LINEAR,
                TextureSampler.WrapMode.CLAMP_TO_EDGE,
            )
            sampler.anisotropy = 8.0f
            mi.setParameter("baseColorMap", texture, sampler)
            canonicalMaterialInstance = mi

            return mi
        } catch (e: Exception) {
            Log.e(TAG, "buildCanonicalMaterialInstance failed", e)
            return null
        }
    }

    /**
     * JPG 파일을 Filament Texture 로 로드. RGBA8 internal format.
     *
     * Android Bitmap.ARGB_8888 의 in-memory layout 은 little-endian 의 ARGB → bytes
     * [B][G][R][A] 인데, Filament Texture.Format.RGBA 는 [R][G][B][A] 를 기대 →
     * pixel 단위 swizzle 필요.
     *
     * buildCanonicalMaterialInstance 에서 baseColorMap 으로 binding 됨.
     */
    private fun loadJpgAsTexture(engine: Engine, jpgPath: String): Texture? {
        try {
            val bitmap = BitmapFactory.decodeFile(jpgPath) ?: return null
            val w = bitmap.width
            val h = bitmap.height

            val pixels = IntArray(w * h)
            bitmap.getPixels(pixels, 0, w, 0, 0, w, h)
            bitmap.recycle()

            var litSum = 0.0
            var litCount = 0
            for (px in pixels) {
                val r = (px shr 16) and 0xFF
                val g = (px shr 8) and 0xFF
                val b = px and 0xFF
                val luminance = (r + g + b) / 3
                if (luminance > TEXTURE_BACKGROUND_THRESHOLD) {
                    litSum += luminance.toDouble()
                    litCount += 1
                }
            }
            val exposure = if (litCount > 0) {
                (TARGET_TEXTURE_LUMINANCE / (litSum / litCount).toFloat())
                    .coerceIn(1.0f, MAX_TEXTURE_EXPOSURE)
            } else {
                1.0f
            }

            val bb = ByteBuffer.allocateDirect(w * h * 4).order(ByteOrder.LITTLE_ENDIAN)
            for (px in pixels) {
                val r = (px shr 16) and 0xFF
                val g = (px shr 8) and 0xFF
                val b = px and 0xFF
                val luminance = (r + g + b) / 3
                if (luminance > TEXTURE_BACKGROUND_THRESHOLD) {
                    bb.put((r * exposure).toInt().coerceAtMost(255).toByte())  // R
                    bb.put((g * exposure).toInt().coerceAtMost(255).toByte())  // G
                    bb.put((b * exposure).toInt().coerceAtMost(255).toByte())  // B
                } else {
                    bb.put(r.toByte())  // R
                    bb.put(g.toByte())  // G
                    bb.put(b.toByte())  // B
                }
                bb.put(0xFF.toByte())                    // A (JPG 무알파)
            }
            bb.rewind()

            // Internal format SRGB8_A8: 텍스처 메모리에 sRGB-인코딩된 바이트가 저장
            // 됨을 명시. 셰이더에서 sample 시 하드웨어가 자동으로 sRGB → linear 변환
            // 적용해 정확한 색감 보장. RGBA8 (linear) 로 두면 sRGB-인코딩된 JPG 가
            // linear 로 잘못 해석되어 색이 흰색/회색으로 desaturated.
            //
            // [A안: 화질] 전체 mipmap 체인 할당 + level 0 업로드 후 generateMipmaps
            // 로 하위 레벨 자동 생성. mipmap 없이 LINEAR 만 쓰면 텍스처가 축소될 때
            // 픽셀이 그대로 보여 "네모난 단위" 로 보이는 원인.
            val mipLevels = 32 - Integer.numberOfLeadingZeros(maxOf(w, h))  // floor(log2(max))+1
            val texture = Texture.Builder()
                .width(w)
                .height(h)
                .levels(mipLevels)
                .sampler(Texture.Sampler.SAMPLER_2D)
                .format(Texture.InternalFormat.SRGB8_A8)
                .build(engine)

            val pbd = Texture.PixelBufferDescriptor(
                bb,
                Texture.Format.RGBA,
                Texture.Type.UBYTE,
            )
            texture.setImage(engine, 0, pbd)
            // level 0 의 데이터로부터 (level 1, 2, …, mipLevels-1) 자동 생성. 셰이더
            // sample 시 GPU 가 LOD 에 맞춰 적절한 레벨 선택 → 매끄럽게 표시.
            texture.generateMipmaps(engine)
            return texture
        } catch (e: Exception) {
            Log.e(TAG, "loadJpgAsTexture failed for $jpgPath", e)
            return null
        }
    }

    private fun loadIndicesBin(absolutePath: String): ByteBuffer {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size % 4 == 0) {
            "indices.bin 크기가 4 의 배수가 아님: ${bytes.size}"
        }
        // Filament IndexBuffer.setBuffer 는 direct ByteBuffer 를 요구. native 버퍼로 복사.
        return ByteBuffer.allocateDirect(bytes.size)
            .order(ByteOrder.LITTLE_ENDIAN)
            .also { it.put(bytes); it.rewind() }
    }

    private fun loadUvsBin(absolutePath: String): ByteBuffer {
        val bytes = File(absolutePath).readBytes()
        require(bytes.size % 4 == 0) {
            "uvs.bin 크기가 4 의 배수가 아님: ${bytes.size}"
        }
        // subdivision 적용 후 verts 수가 가변 — 최소 base verts 보장만 검사.
        val totalFloats = bytes.size / 4
        require(totalFloats >= BASE_VERT_COUNT * 2 && totalFloats % 2 == 0) {
            "uvs.bin 의 float32 개수 비정상: 최소 ${BASE_VERT_COUNT * 2}, 실제 $totalFloats"
        }
        return ByteBuffer.allocateDirect(bytes.size)
            .order(ByteOrder.LITTLE_ENDIAN)
            .also { it.put(bytes); it.rewind() }
    }

    fun updateLandmarks(result: FaceLandmarkerResult) {
        latestResult.set(result)
    }

    fun clearLandmarks() {
        latestResult.set(null)
    }

    private fun releaseCurrentMask() {
        val engine = try { modelViewer?.engine } catch (_: Throwable) { null }

        canonicalVB?.let { vb ->
            try { engine?.destroyVertexBuffer(vb) } catch (t: Throwable) {
                Log.w(TAG, "destroyVertexBuffer failed", t)
            }
        }
        canonicalIB?.let { ib ->
            try { engine?.destroyIndexBuffer(ib) } catch (t: Throwable) {
                Log.w(TAG, "destroyIndexBuffer failed", t)
            }
        }
        canonicalFaceTexture?.let { tex ->
            try { engine?.destroyTexture(tex) } catch (t: Throwable) {
                Log.w(TAG, "destroyTexture failed", t)
            }
        }
        canonicalMaterialInstance?.let { mi ->
            try { engine?.destroyMaterialInstance(mi) } catch (t: Throwable) {
                Log.w(TAG, "destroyMaterialInstance failed", t)
            }
        }
        canonicalMaterial?.let { mat ->
            try { engine?.destroyMaterial(mat) } catch (t: Throwable) {
                Log.w(TAG, "destroyMaterial failed", t)
            }
        }

        canonicalVB = null
        canonicalIB = null
        canonicalPositions = null
        canonicalPositionsFloat = null
        canonicalPositionsArray = null
        canonicalParentA = null
        canonicalParentB = null
        canonicalTotalVertCount = 0
        canonicalIndexCount = 0
        canonicalRenderableEntity = 0
        canonicalVisible = true
        canonicalFaceTexture = null
        canonicalMaterialInstance = null
        canonicalMaterial = null
        canonicalReady = false

        try {
            if (modelViewer?.asset != null) {
                modelViewer?.destroyModel()
            }
        } catch (t: Throwable) {
            Log.w(TAG, "destroyModel failed", t)
        }
    }

    private var destroyed: Boolean = false

    fun destroy() {
        if (destroyed) return
        destroyed = true

        // 각 단계를 독립 try-catch 로 감싸 — Engine 이 외부에서 이미 파괴된 케이스
        // (PlatformView dispose 와 Filament 자체 정리가 race) 에서도 모든 단계가
        // 시도되도록. IllegalStateException("Calling method on destroyed Engine") 무시.
        try { choreographer.removeFrameCallback(frameCallback) } catch (t: Throwable) {
            Log.w(TAG, "removeFrameCallback failed", t)
        }

        val engine = try { modelViewer?.engine } catch (_: Throwable) { null }

        releaseCurrentMask()
        modelViewer = null
    }

    companion object {
        private const val TAG = "MaskFilamentRenderer"

        // MediaPipe FaceMesh 의 canonical face vertex 개수 — base verts.
        // Tasks API 의 face_landmarker.task 는 478 (468 face + 10 iris) 반환 →
        // canonical 토폴로지엔 첫 468 만 사용. iris 는 별도 anchor 라 무시.
        // 베이크 시점 1차 midpoint subdivision 후 총 verts 는 약 1,833 (468 + ~1,365)
        // — 정확한 수는 런타임에서 uvs.bin 의 길이로부터 결정 (canonicalTotalVertCount).
        const val BASE_VERT_COUNT = 468

        // NDC 좌표를 viewport 에 맞춰 축소하는 임시 상수.
        // Filament 카메라 FOV(~28°)가 폰 카메라 FOV(~63°)보다 좁아 같은 NDC 범위가
        // 더 큰 픽셀 영역에 매핑됨 → 메시가 화면을 벗어나거나 얼굴보다 크게 렌더.
        // X/Y 분리: 사용자 피드백 — 가로는 OK, 세로는 살짝 더 길어야 얼굴 비율과 맞음.
        // Phase 5 에서 정밀 카메라 매칭(`mv.camera.setProjection(폰 vertical FOV)`)
        // 으로 대체하면 이 상수는 1.0 으로 회복.
        private const val COORD_SCALE_X: Float = 0.4f
        private const val COORD_SCALE_Y: Float = 0.45f
        private const val TEXTURE_BACKGROUND_THRESHOLD: Int = 8
        private const val TARGET_TEXTURE_LUMINANCE: Float = 128.0f
        private const val MAX_TEXTURE_EXPOSURE: Float = 1.9f
    }
}
