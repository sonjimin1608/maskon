package com.example.maskon

import android.content.Context
import android.util.Log
import io.flutter.FlutterInjector
import org.json.JSONArray
import org.json.JSONObject
import java.io.InputStream
import java.io.IOException
import java.nio.ByteBuffer

data class MaskTransform(
    val translation: Vec3,
    val rotationDegrees: Vec3,
    val scale: Double,
) {
    fun apply(point: Vec3): Vec3 {
        var transformed = point * scale
        transformed = transformed.rotateZ(rotationDegrees.z)
        transformed = transformed.rotateY(rotationDegrees.y)
        transformed = transformed.rotateX(rotationDegrees.x)
        return transformed + translation
    }
}

data class MaskCanonicalAxes(
    val right: Vec3,
    val up: Vec3,
    val front: Vec3,
)

enum class SymmetryAxis {
    X,
    Y,
    Z;

    companion object {
        fun fromWireName(value: String?): SymmetryAxis {
            return when (value?.trim()?.lowercase()) {
                "y" -> Y
                "z" -> Z
                else -> X
            }
        }
    }
}

data class MaskAnchorVertex(
    val name: String,
    val primitive: Int,
    val vertex: Int,
    val position: Vec3,
    val faceLandmarkIndex: Int,
)

data class MaskOutlineVertex(
    val name: String,
    val primitive: Int,
    val vertex: Int,
    val position: Vec3,
)

data class FitOutline(
    val top: MaskOutlineVertex,
    val bottom: MaskOutlineVertex,
    val left: MaskOutlineVertex,
    val right: MaskOutlineVertex,
    val widthWeight: Double,
    val heightWeight: Double,
    val minCorrectionRatio: Double,
    val maxCorrectionRatio: Double,
) {
    val vertices: List<MaskOutlineVertex>
        get() = listOf(top, right, bottom, left)
}

data class OutlineCoverageProfile(
    val leftCoordinate: Double,
    val rightCoordinate: Double,
    val topCoordinate: Double,
    val bottomCoordinate: Double,
    val midpointX: Double,
    val midpointY: Double,
    val leftExtent: Double,
    val rightExtent: Double,
    val topExtent: Double,
    val bottomExtent: Double,
)

data class FitMetrics(
    val originAnchor: String,
    val eyeOuterWeight: Double,
    val templeWeight: Double,
    val verticalWeight: Double,
    val placementOffset: Vec3,
    val scaleMultiplier: Double,
)

data class RenderProfile(
    val doubleSidedOverride: Boolean?,
    val backfaceCulling: Boolean,
    val visiblePrimitives: Set<Int>,
)

data class AssetBounds(
    val min: Vec3,
    val max: Vec3,
) {
    val center: Vec3
        get() = (min + max) / 2.0

    val size: Vec3
        get() = max - min

    val maxExtent: Double
        get() = maxOf(size.x, size.y, size.z)
}

data class AssetMetrics(
    val primitiveCount: Int,
    val bounds: AssetBounds,
    val centroid: Vec3,
)

data class TransferProfile(
    val mode: String,
    val controlAnchors: List<String>,
    val vertexWeightsAsset: String?,
)

data class MaskRigProfile(
    val version: Int,
    val assetPath: String,
    val canonicalTransform: MaskTransform,
    val canonicalAxes: MaskCanonicalAxes,
    val symmetryAxis: SymmetryAxis,
    val fitAnchors: List<MaskAnchorVertex>,
    val fitOutline: FitOutline,
    val fitMetrics: FitMetrics,
    val renderProfile: RenderProfile,
    val transferProfile: TransferProfile?,
    val assetMetrics: AssetMetrics?,
    val skinToneTarget: Vec3? = null,
    val mediaPipeCanonicalFromRigCanonicalMatrix: Matrix4f = Matrix4f.identity(),
) {
    private val fitAnchorsByName: Map<String, MaskAnchorVertex> = fitAnchors.associateBy { it.name }
    private val fitOutlineByName: Map<String, MaskOutlineVertex> = fitOutline.vertices.associateBy { it.name }
    val rawToCanonicalMatrix: Matrix4f = Matrix4f.fromMaskTransform(canonicalTransform)
    val canonicalToRawMatrix: Matrix4f = rawToCanonicalMatrix.inverseSimilarity()
    val canonicalFitAdjustmentMatrix: Matrix4f = Matrix4f.compose(
        translation = fitMetrics.placementOffset * fitMetrics.scaleMultiplier,
        rotation = Quaternion.identity(),
        scale = uniformScaleVec(fitMetrics.scaleMultiplier),
    )
    val rawToMediaPipeCanonicalMatrix: Matrix4f =
        mediaPipeCanonicalFromRigCanonicalMatrix * canonicalFitAdjustmentMatrix * rawToCanonicalMatrix

    fun fitAnchor(name: String): MaskAnchorVertex =
        requireNotNull(fitAnchorsByName[name]) { "Unknown fit anchor: $name" }

    fun outlineVertex(name: String): MaskOutlineVertex =
        requireNotNull(fitOutlineByName[name]) { "Unknown fit outline vertex: $name" }

    fun canonicalize(point: Vec3): Vec3 = canonicalTransform.apply(point)

    fun canonicalAnchorPosition(name: String): Vec3 = canonicalize(fitAnchor(name).position)

    fun canonicalOutlinePosition(name: String): Vec3 = canonicalize(outlineVertex(name).position)

    fun rawPointForCanonicalOffset(
        originRaw: Vec3,
        canonicalOffset: Vec3,
    ): Vec3 {
        val canonicalOrigin = rawToCanonicalMatrix.transformPoint(originRaw)
        return canonicalToRawMatrix.transformPoint(canonicalOrigin + canonicalOffset)
    }

    fun canonicalOutlineWidth(): Double {
        val axis = canonicalAxes.right.normalized()
        val span = canonicalOutlinePosition("right") - canonicalOutlinePosition("left")
        return kotlin.math.abs(span.dot(axis))
    }

    fun canonicalOutlineHeight(): Double {
        val axis = canonicalAxes.up.normalized()
        val span = canonicalOutlinePosition("top") - canonicalOutlinePosition("bottom")
        return kotlin.math.abs(span.dot(axis))
    }

    fun canonicalOutlineCoverageProfile(): OutlineCoverageProfile {
        val rightAxis = canonicalAxes.right.normalized()
        val upAxis = canonicalAxes.up.normalized()
        val leftCoordinate = canonicalOutlinePosition("left").dot(rightAxis)
        val rightCoordinate = canonicalOutlinePosition("right").dot(rightAxis)
        val topCoordinate = canonicalOutlinePosition("top").dot(upAxis)
        val bottomCoordinate = canonicalOutlinePosition("bottom").dot(upAxis)
        val midpointX = (leftCoordinate + rightCoordinate) * 0.5
        val midpointY = (topCoordinate + bottomCoordinate) * 0.5
        return OutlineCoverageProfile(
            leftCoordinate = leftCoordinate,
            rightCoordinate = rightCoordinate,
            topCoordinate = topCoordinate,
            bottomCoordinate = bottomCoordinate,
            midpointX = midpointX,
            midpointY = midpointY,
            leftExtent = (midpointX - leftCoordinate).coerceAtLeast(0.0),
            rightExtent = (rightCoordinate - midpointX).coerceAtLeast(0.0),
            topExtent = (topCoordinate - midpointY).coerceAtLeast(0.0),
            bottomExtent = (midpointY - bottomCoordinate).coerceAtLeast(0.0),
        )
    }

    fun rawBoundsCenter(): Vec3 = assetMetrics?.bounds?.center ?: Vec3.ZERO

    fun canonicalBoundsCenter(): Vec3 = canonicalize(rawBoundsCenter())

    fun rawBoundsMaxExtent(): Double = assetMetrics?.bounds?.maxExtent ?: 0.24

    fun canonicalBoundsMaxExtent(): Double {
        val bounds = assetMetrics?.bounds ?: return 0.24
        val corners = buildList {
            listOf(bounds.min.x, bounds.max.x).forEach { x ->
                listOf(bounds.min.y, bounds.max.y).forEach { y ->
                    listOf(bounds.min.z, bounds.max.z).forEach { z ->
                        add(canonicalize(Vec3(x, y, z)))
                    }
                }
            }
        }
        val minX = corners.minOf { it.x }
        val minY = corners.minOf { it.y }
        val minZ = corners.minOf { it.z }
        val maxX = corners.maxOf { it.x }
        val maxY = corners.maxOf { it.y }
        val maxZ = corners.maxOf { it.z }
        return maxOf(maxX - minX, maxY - minY, maxZ - minZ)
    }
}

object MaskRigLoader {
    private const val TAG = "MaskRigLoader"

    fun load(context: Context, assetPath: String): MaskRigProfile {
        val root = JSONObject(readTextAsset(context, assetPath))

        val canonicalTransformJson =
            root.optJSONObject("canonicalTransform") ?: root.getJSONObject("defaultTransform")
        val fitAnchorsJson =
            root.optJSONObject("fitAnchors") ?: root.getJSONObject("anchorVertices")
        val fitOutlineJson = root.optJSONObject("fitOutline")
        val fitAnchorNames = fitAnchorsJson.keys().asSequence().toList().sorted()

        val fitAnchors = fitAnchorNames.map { name ->
            val anchorJson = fitAnchorsJson.getJSONObject(name)
            MaskAnchorVertex(
                name = name,
                primitive = anchorJson.getInt("primitive"),
                vertex = anchorJson.getInt("vertex"),
                position = anchorJson.getJSONArray("position").toVec3(),
                faceLandmarkIndex = anchorJson.optInt("faceLandmarkIndex", anchorJson.optInt("landmarkIndex", -1)),
            )
        }

        val canonicalAxesJson = root.optJSONObject("canonicalAxes")
        val fitMetricsJson = root.optJSONObject("fitMetrics")
        val renderProfileJson = root.optJSONObject("renderProfile")
        val assetMetricsJson = root.optJSONObject("assetMetrics")
        val fitOutline = fitOutlineJson?.let { outlineJson ->
            FitOutline(
                top = outlineJson.getJSONObject("top").toOutlineVertex("top"),
                bottom = outlineJson.getJSONObject("bottom").toOutlineVertex("bottom"),
                left = outlineJson.getJSONObject("left").toOutlineVertex("left"),
                right = outlineJson.getJSONObject("right").toOutlineVertex("right"),
                widthWeight = outlineJson.optDoubleOrNull("widthWeight") ?: 0.70,
                heightWeight = outlineJson.optDoubleOrNull("heightWeight") ?: 0.30,
                minCorrectionRatio = outlineJson.optDoubleOrNull("minCorrectionRatio") ?: 0.75,
                maxCorrectionRatio = outlineJson.optDoubleOrNull("maxCorrectionRatio") ?: 1.05,
            )
        }

        val transferProfile = if (root.has("transferProfile") && !root.isNull("transferProfile")) {
            val transferJson = root.getJSONObject("transferProfile")
            val controlAnchorsJson = transferJson.getJSONArray("controlAnchors")
            TransferProfile(
                mode = transferJson.getString("mode"),
                controlAnchors = List(controlAnchorsJson.length()) { index ->
                    controlAnchorsJson.getString(index)
                },
                vertexWeightsAsset = transferJson.optString("vertexWeightsAsset").takeIf { it.isNotEmpty() },
            )
        } else {
            null
        }

        val resolvedAssetPath = root.optString("assetPath", MaskChannels.defaultMaskAssetPath)
        val skinToneTarget = try {
            MaskSkinToneExtractor.extract(
                context = context,
                assetPath = resolvedAssetPath,
                fitAnchors = fitAnchors,
            )
        } catch (exception: Exception) {
            Log.w(TAG, "Failed to extract skin tone target from $resolvedAssetPath", exception)
            null
        }
        val mediaPipeCanonicalFromRigCanonicalMatrix =
            fitAnchors
                .filter { anchor ->
                    anchor.faceLandmarkIndex in 0 until MediaPipeCanonicalFace.LANDMARK_COUNT
                }
                .map { anchor ->
                    WeightedPointPair(
                        source = canonicalTransformJson.let {
                            MaskTransform(
                                translation = canonicalTransformJson.getJSONArray("translation").toVec3(),
                                rotationDegrees = canonicalTransformJson.getJSONArray("rotationDegrees").toVec3(),
                                scale = canonicalTransformJson.getDouble("scale"),
                            ).apply(anchor.position)
                        },
                        target = MediaPipeCanonicalFace.LANDMARKS[anchor.faceLandmarkIndex],
                    )
                }
                .let { pointPairs ->
                    if (pointPairs.size >= 3) {
                        FaceBindMatrixComputer.computeSimilarity(pointPairs)
                    } else {
                        Matrix4f.identity()
                    }
                }

        return MaskRigProfile(
            version = root.optInt("version", 1),
            assetPath = resolvedAssetPath,
            canonicalTransform = MaskTransform(
                translation = canonicalTransformJson.getJSONArray("translation").toVec3(),
                rotationDegrees = canonicalTransformJson.getJSONArray("rotationDegrees").toVec3(),
                scale = canonicalTransformJson.getDouble("scale"),
            ),
            canonicalAxes = MaskCanonicalAxes(
                right = canonicalAxesJson?.optJSONArray("right")?.toVec3() ?: Vec3(1.0, 0.0, 0.0),
                up = canonicalAxesJson?.optJSONArray("up")?.toVec3() ?: Vec3(0.0, 1.0, 0.0),
                front = canonicalAxesJson?.optJSONArray("front")?.toVec3() ?: Vec3(0.0, 0.0, 1.0),
            ),
            symmetryAxis = SymmetryAxis.fromWireName(root.optString("symmetryAxis", "x")),
            fitAnchors = fitAnchors,
            fitOutline = fitOutline ?: deriveFitOutlineFromBounds(assetMetricsJson),
            fitMetrics = FitMetrics(
                originAnchor = fitMetricsJson?.optString("originAnchor")?.takeIf { it.isNotEmpty() } ?: "noseBridge",
                eyeOuterWeight = fitMetricsJson?.optDoubleOrNull("eyeOuterWeight") ?: 0.60,
                templeWeight = fitMetricsJson?.optDoubleOrNull("templeWeight") ?: 0.60,
                verticalWeight = fitMetricsJson?.optDoubleOrNull("verticalWeight") ?: 0.40,
                placementOffset = fitMetricsJson?.optJSONArray("placementOffset")?.toVec3() ?: Vec3.ZERO,
                scaleMultiplier = fitMetricsJson?.optDoubleOrNull("scaleMultiplier") ?: 1.0,
            ),
            renderProfile = RenderProfile(
                doubleSidedOverride = renderProfileJson?.getBooleanOrNull("doubleSidedOverride"),
                backfaceCulling = renderProfileJson?.optBoolean("backfaceCulling") ?: false,
                visiblePrimitives = renderProfileJson?.optJSONArray("visiblePrimitives")?.toIntSet() ?: emptySet(),
            ),
            transferProfile = transferProfile,
            assetMetrics = assetMetricsJson?.let { metricsJson ->
                val boundsJson = metricsJson.getJSONObject("bounds")
                AssetMetrics(
                    primitiveCount = metricsJson.getInt("primitiveCount"),
                    bounds = AssetBounds(
                        min = boundsJson.getJSONArray("min").toVec3(),
                        max = boundsJson.getJSONArray("max").toVec3(),
                    ),
                    centroid = metricsJson.getJSONArray("centroid").toVec3(),
                )
            },
            skinToneTarget = skinToneTarget,
            mediaPipeCanonicalFromRigCanonicalMatrix = mediaPipeCanonicalFromRigCanonicalMatrix,
        )
    }

    private fun readTextAsset(context: Context, assetPath: String): String {
        return FlutterAssetResolver.openFlutterAsset(context, assetPath)
            .bufferedReader()
            .use { it.readText() }
    }

    private fun deriveFitOutlineFromBounds(assetMetricsJson: JSONObject?): FitOutline {
        val boundsJson = assetMetricsJson?.optJSONObject("bounds")
        val minimum = boundsJson?.optJSONArray("min")?.toVec3() ?: Vec3(-0.5, -0.5, 0.0)
        val maximum = boundsJson?.optJSONArray("max")?.toVec3() ?: Vec3(0.5, 0.5, 0.0)
        val center = (minimum + maximum) / 2.0

        return FitOutline(
            top = MaskOutlineVertex(
                name = "top",
                primitive = -1,
                vertex = -1,
                position = Vec3(center.x, maximum.y, center.z),
            ),
            bottom = MaskOutlineVertex(
                name = "bottom",
                primitive = -1,
                vertex = -1,
                position = Vec3(center.x, minimum.y, center.z),
            ),
            left = MaskOutlineVertex(
                name = "left",
                primitive = -1,
                vertex = -1,
                position = Vec3(minimum.x, center.y, center.z),
            ),
            right = MaskOutlineVertex(
                name = "right",
                primitive = -1,
                vertex = -1,
                position = Vec3(maximum.x, center.y, center.z),
            ),
            widthWeight = 0.70,
            heightWeight = 0.30,
            minCorrectionRatio = 0.75,
            maxCorrectionRatio = 1.05,
        )
    }
}

object FlutterAssetResolver {
    fun openFlutterAsset(context: Context, assetPath: String): InputStream {
        val flutterLoader = FlutterInjector.instance().flutterLoader()
        val lookupKeys = listOf(
            flutterLoader.getLookupKeyForAsset(assetPath, MaskChannels.flutterAssetPackageName),
            flutterLoader.getLookupKeyForAsset(assetPath),
        ).distinct()

        var lastFailure: IOException? = null
        for (lookupKey in lookupKeys) {
            try {
                return context.assets.open(lookupKey)
            } catch (exception: IOException) {
                lastFailure = exception
            }
        }

        throw lastFailure ?: IOException("Flutter asset not found: $assetPath")
    }

    fun readDirectBuffer(context: Context, assetPath: String): ByteBuffer {
        val bytes = openFlutterAsset(context, assetPath).use { it.readBytes() }
        return ByteBuffer.allocateDirect(bytes.size).apply {
            put(bytes)
            flip()
        }
    }
}

private fun JSONObject.getBooleanOrNull(name: String): Boolean? {
    if (!has(name) || isNull(name)) return null
    return getBoolean(name)
}

private fun JSONObject.optDoubleOrNull(name: String): Double? {
    if (!has(name) || isNull(name)) return null
    return getDouble(name)
}

private fun JSONObject.toOutlineVertex(name: String): MaskOutlineVertex {
    return MaskOutlineVertex(
        name = name,
        primitive = getInt("primitive"),
        vertex = getInt("vertex"),
        position = getJSONArray("position").toVec3(),
    )
}

private fun JSONArray.toIntSet(): Set<Int> = buildSet {
    for (index in 0 until length()) {
        add(getInt(index))
    }
}

private fun JSONArray.toVec3(): Vec3 = Vec3(
    x = getDouble(0),
    y = getDouble(1),
    z = getDouble(2),
)
