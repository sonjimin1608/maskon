from __future__ import annotations

import copy
import math
import struct
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tool.mask_asset_pipeline import (  # noqa: E402
    CANONICAL_OUTLINE_HEIGHT,
    CandidateVertex,
    TransformCandidate,
    analyze_asset,
    choose_pivot,
    choose_uniform_scale,
    inspect_asset,
    load_glb,
    normalize_asset,
    pack_accessor_values,
    read_accessor,
    repack_gltf_binary,
    vec_length,
    write_glb,
)


class MaskAssetPipelineTest(unittest.TestCase):
    maxDiff = None

    def test_sample_normalization_preserves_primitive_material_uv_and_indices(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            out_dir = Path(temp_dir)
            metadata = normalize_asset(self.sample_asset_path(), out_dir=out_dir)
            normalized_path = Path(metadata["normalizedAssetPath"])

            original_gltf, original_blob = load_glb(self.sample_asset_path())
            normalized_gltf, normalized_blob = load_glb(normalized_path)

            self.assertEqual(len(original_gltf.get("materials", [])), len(normalized_gltf.get("materials", [])))
            self.assertEqual(len(original_gltf.get("meshes", [])), len(normalized_gltf.get("meshes", [])))

            for mesh_index, (original_mesh, normalized_mesh) in enumerate(
                zip(original_gltf["meshes"], normalized_gltf["meshes"]),
            ):
                self.assertEqual(len(original_mesh["primitives"]), len(normalized_mesh["primitives"]))
                for primitive_index, (original_primitive, normalized_primitive) in enumerate(
                    zip(original_mesh["primitives"], normalized_mesh["primitives"]),
                ):
                    self.assertEqual(original_primitive.get("material"), normalized_primitive.get("material"))
                    self.assertEqual(original_primitive.get("mode", 4), normalized_primitive.get("mode", 4))
                    self.assertEqual(
                        sorted(original_primitive.get("attributes", {}).keys()),
                        sorted(normalized_primitive.get("attributes", {}).keys()),
                    )
                    if "TEXCOORD_0" in original_primitive.get("attributes", {}):
                        original_uv = read_accessor(
                            original_gltf,
                            original_blob,
                            original_primitive["attributes"]["TEXCOORD_0"],
                        )
                        normalized_uv = read_accessor(
                            normalized_gltf,
                            normalized_blob,
                            normalized_primitive["attributes"]["TEXCOORD_0"],
                        )
                        self.assertEqual(original_uv, normalized_uv, f"UV mismatch in mesh {mesh_index} primitive {primitive_index}")
                    if original_primitive.get("indices") is not None:
                        original_indices = read_accessor(original_gltf, original_blob, original_primitive["indices"])
                        normalized_indices = read_accessor(normalized_gltf, normalized_blob, normalized_primitive["indices"])
                        self.assertEqual(
                            original_indices,
                            normalized_indices,
                            f"Index mismatch in mesh {mesh_index} primitive {primitive_index}",
                        )

    def test_sample_normalization_centers_pivot_and_height(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            metadata = normalize_asset(self.sample_asset_path(), out_dir=Path(temp_dir))
            normalized_path = Path(metadata["normalizedAssetPath"])
            normalized_gltf, normalized_blob = load_glb(normalized_path)
            primitive_positions = self.output_positions_by_primitive(normalized_gltf, normalized_blob)
            nose = primitive_positions[metadata["anchorCandidates"]["noseBridge"]["primitive"]][metadata["anchorCandidates"]["noseBridge"]["vertex"]]
            left_eye = primitive_positions[metadata["anchorCandidates"]["leftEyeOuter"]["primitive"]][metadata["anchorCandidates"]["leftEyeOuter"]["vertex"]]
            right_eye = primitive_positions[metadata["anchorCandidates"]["rightEyeOuter"]["primitive"]][metadata["anchorCandidates"]["rightEyeOuter"]["vertex"]]
            pivot = (
                (nose[0] * 0.70) + (((left_eye[0] + right_eye[0]) * 0.5) * 0.30),
                (nose[1] * 0.70) + (((left_eye[1] + right_eye[1]) * 0.5) * 0.30),
                (nose[2] * 0.70) + (((left_eye[2] + right_eye[2]) * 0.5) * 0.30),
            )
            outline_height = (
                primitive_positions[metadata["outlineCandidates"]["top"]["primitive"]][metadata["outlineCandidates"]["top"]["vertex"]][1]
                - primitive_positions[metadata["outlineCandidates"]["bottom"]["primitive"]][metadata["outlineCandidates"]["bottom"]["vertex"]][1]
            )

            self.assertEqual("mid_face_pivot", metadata["pivot"]["strategy"])
            self.assertLess(vec_length(pivot), 0.08)
            self.assertAlmostEqual(CANONICAL_OUTLINE_HEIGHT, outline_height, delta=0.08)

    def test_normalized_asset_reads_as_canonical_basis(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            metadata = normalize_asset(self.sample_asset_path(), out_dir=Path(temp_dir))
            normalized_path = Path(metadata["normalizedAssetPath"])
            inspection = inspect_asset(normalized_path)

            self.assertEqual("+x", inspection["candidateAxes"]["rightAxis"])
            self.assertEqual("+y", inspection["candidateAxes"]["upAxis"])
            self.assertEqual("+z", inspection["candidateAxes"]["frontAxis"])
            self.assertTrue(inspection["metadataHintUsed"])

    def test_normals_and_tangents_remain_normalized(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            tangent_source = Path(temp_dir) / "sample_with_tangent.glb"
            self.write_sample_with_tangent(tangent_source)

            metadata = normalize_asset(tangent_source, out_dir=Path(temp_dir))
            normalized_path = Path(metadata["normalizedAssetPath"])
            normalized_gltf, normalized_blob = load_glb(normalized_path)

            for mesh in normalized_gltf["meshes"]:
                for primitive in mesh["primitives"]:
                    attributes = primitive["attributes"]
                    if "NORMAL" in attributes:
                        normals = read_accessor(normalized_gltf, normalized_blob, attributes["NORMAL"])
                        for normal in normals[:256]:
                            self.assertAlmostEqual(1.0, vec_length((normal[0], normal[1], normal[2])), delta=1e-4)
                    if "TANGENT" in attributes:
                        tangents = read_accessor(normalized_gltf, normalized_blob, attributes["TANGENT"])
                        for tangent in tangents[:256]:
                            self.assertAlmostEqual(1.0, vec_length((tangent[0], tangent[1], tangent[2])), delta=1e-4)
                            self.assertAlmostEqual(1.0, tangent[3], delta=1e-6)

    def test_axis_permutation_fixture_recovers_canonical_basis(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            transformed_path = Path(temp_dir) / "permuted.glb"
            self.write_transformed_sample(
                transformed_path,
                position_transform=lambda point: (point[2], point[1], -point[0]),
                normal_transform=lambda point: (point[2], point[1], -point[0]),
            )

            metadata = normalize_asset(transformed_path, out_dir=Path(temp_dir))
            normalized_path = Path(metadata["normalizedAssetPath"])
            inspection = inspect_asset(normalized_path)

            self.assertEqual("+x", inspection["candidateAxes"]["rightAxis"])
            self.assertEqual("+y", inspection["candidateAxes"]["upAxis"])
            self.assertEqual("+z", inspection["candidateAxes"]["frontAxis"])

    def test_pivot_fallback_order(self) -> None:
        outline = self.fake_outline()

        mid_face = choose_pivot(
            self.fake_candidate(
                anchors={
                    "noseBridge": self.candidate((0.0, 0.1, 0.8), confidence=0.9),
                    "leftEyeOuter": self.candidate((-0.3, 0.1, 0.2), confidence=0.8),
                    "rightEyeOuter": self.candidate((0.3, 0.1, 0.2), confidence=0.8),
                    "leftTemple": self.candidate((-0.7, 0.3, 0.0), confidence=0.8),
                    "rightTemple": self.candidate((0.7, 0.3, 0.0), confidence=0.8),
                    "leftCheek": self.candidate((-0.5, -0.1, 0.1), confidence=0.8),
                    "rightCheek": self.candidate((0.5, -0.1, 0.1), confidence=0.8),
                    "forehead": self.candidate((0.0, 0.8, 0.0), confidence=0.8),
                    "chin": self.candidate((0.0, -0.9, 0.0), confidence=0.8),
                },
                outline=outline,
            ),
            (-1.0, -1.0, -1.0),
            (1.0, 1.0, 1.0),
        )
        self.assertEqual("mid_face_pivot", mid_face.strategy)

        nose_only = choose_pivot(
            self.fake_candidate(
                anchors={
                    "noseBridge": self.candidate((0.0, 0.1, 0.8), confidence=0.8),
                    "leftEyeOuter": self.candidate((-0.3, 0.1, 0.2), confidence=0.2),
                    "rightEyeOuter": self.candidate((0.3, 0.1, 0.2), confidence=0.2),
                    "leftTemple": self.candidate((-0.7, 0.3, 0.0), confidence=0.8),
                    "rightTemple": self.candidate((0.7, 0.3, 0.0), confidence=0.8),
                    "leftCheek": self.candidate((-0.5, -0.1, 0.1), confidence=0.8),
                    "rightCheek": self.candidate((0.5, -0.1, 0.1), confidence=0.8),
                    "forehead": self.candidate((0.0, 0.8, 0.0), confidence=0.8),
                    "chin": self.candidate((0.0, -0.9, 0.0), confidence=0.8),
                },
                outline=outline,
            ),
            (-1.0, -1.0, -1.0),
            (1.0, 1.0, 1.0),
        )
        self.assertEqual("nose_bridge", nose_only.strategy)

        eye_center = choose_pivot(
            self.fake_candidate(
                anchors={
                    "noseBridge": self.candidate((0.0, 0.1, 0.8), confidence=0.2),
                    "leftEyeOuter": self.candidate((-0.3, 0.1, 0.2), confidence=0.8),
                    "rightEyeOuter": self.candidate((0.3, 0.1, 0.2), confidence=0.8),
                    "leftTemple": self.candidate((-0.7, 0.3, 0.0), confidence=0.8),
                    "rightTemple": self.candidate((0.7, 0.3, 0.0), confidence=0.8),
                    "leftCheek": self.candidate((-0.5, -0.1, 0.1), confidence=0.8),
                    "rightCheek": self.candidate((0.5, -0.1, 0.1), confidence=0.8),
                    "forehead": self.candidate((0.0, 0.8, 0.0), confidence=0.8),
                    "chin": self.candidate((0.0, -0.9, 0.0), confidence=0.8),
                },
                outline=outline,
            ),
            (-1.0, -1.0, -1.0),
            (1.0, 1.0, 1.0),
        )
        self.assertEqual("eye_center", eye_center.strategy)

        bounds_center = choose_pivot(
            self.fake_candidate(
                anchors={
                    "noseBridge": self.candidate((0.0, 0.1, 0.8), confidence=0.2),
                    "leftEyeOuter": self.candidate((-0.3, 0.1, 0.2), confidence=0.2),
                    "rightEyeOuter": self.candidate((0.3, 0.1, 0.2), confidence=0.2),
                    "leftTemple": self.candidate((-0.7, 0.3, 0.0), confidence=0.8),
                    "rightTemple": self.candidate((0.7, 0.3, 0.0), confidence=0.8),
                    "leftCheek": self.candidate((-0.5, -0.1, 0.1), confidence=0.8),
                    "rightCheek": self.candidate((0.5, -0.1, 0.1), confidence=0.8),
                    "forehead": self.candidate((0.0, 0.8, 0.0), confidence=0.8),
                    "chin": self.candidate((0.0, -0.9, 0.0), confidence=0.8),
                },
                outline=outline,
            ),
            (-2.0, -1.0, -3.0),
            (4.0, 3.0, 5.0),
        )
        self.assertEqual("bounds_center", bounds_center.strategy)

    def test_scale_fallback_order(self) -> None:
        outline_height = choose_uniform_scale(
            self.fake_candidate(
                anchors=self.full_anchor_set(),
                outline=self.fake_outline(top=(0.0, 1.0, 0.0), bottom=(0.0, -1.0, 0.0)),
                bounds_min=(-1.0, -1.0, -1.0),
                bounds_max=(1.0, 1.0, 1.0),
            ),
        )
        self.assertEqual("outline_height", outline_height.strategy)

        max_span = choose_uniform_scale(
            self.fake_candidate(
                anchors=self.full_anchor_set(),
                outline=self.fake_outline(
                    top=(0.0, 0.0, 0.0),
                    bottom=(0.0, 0.0, 0.0),
                    left=(-2.0, 0.0, 0.0),
                    right=(2.0, 0.0, 0.0),
                ),
                bounds_min=(-2.0, 0.0, 0.0),
                bounds_max=(2.0, 0.0, 1.0),
            ),
        )
        self.assertEqual("max_outline_span", max_span.strategy)

        bounds_extent = choose_uniform_scale(
            self.fake_candidate(
                anchors=self.full_anchor_set(),
                outline=self.fake_outline(
                    top=(0.0, 0.0, 0.0),
                    bottom=(0.0, 0.0, 0.0),
                    left=(0.0, 0.0, 0.0),
                    right=(0.0, 0.0, 0.0),
                ),
                bounds_min=(0.0, 0.0, -3.0),
                bounds_max=(0.0, 0.0, 3.0),
            ),
        )
        self.assertEqual("bounds_max_extent", bounds_extent.strategy)

    def test_instanced_mesh_is_reported_as_unsupported_and_copied(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "instanced.glb"
            gltf, blob = load_glb(self.sample_asset_path())
            modified = copy.deepcopy(gltf)
            modified["nodes"].append({"mesh": 0, "name": "DuplicateMesh"})
            modified["scenes"][modified.get("scene", 0)]["nodes"].append(len(modified["nodes"]) - 1)
            write_glb(source, modified, blob)

            metadata = normalize_asset(source, out_dir=Path(temp_dir))
            normalized_path = Path(metadata["normalizedAssetPath"])

            self.assertEqual("unsupported_topology", metadata["status"])
            self.assertFalse(metadata["normalizationApplied"])
            self.assertEqual(source.read_bytes(), normalized_path.read_bytes())

    def test_shared_transformable_accessor_with_different_transforms_is_unsupported(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "shared_accessor.glb"
            gltf, blob = load_glb(self.sample_asset_path())
            modified = copy.deepcopy(gltf)
            modified["meshes"].append(copy.deepcopy(modified["meshes"][0]))
            modified["nodes"].append({"mesh": 1, "name": "TranslatedMesh", "translation": [2.0, 0.0, 0.0]})
            modified["scenes"][modified.get("scene", 0)]["nodes"].append(len(modified["nodes"]) - 1)
            write_glb(source, modified, blob)

            metadata = normalize_asset(source, out_dir=Path(temp_dir))
            normalized_path = Path(metadata["normalizedAssetPath"])

            self.assertEqual("unsupported_topology", metadata["status"])
            self.assertFalse(metadata["normalizationApplied"])
            self.assertEqual(source.read_bytes(), normalized_path.read_bytes())
            self.assertTrue(any("accessor" in warning.lower() for warning in metadata["warnings"]))

    def test_inspect_reports_primitives_across_all_meshes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "multi_mesh.glb"
            gltf, blob = load_glb(self.sample_asset_path())
            modified = copy.deepcopy(gltf)
            modified["meshes"].append(copy.deepcopy(modified["meshes"][0]))
            modified["nodes"].append({"mesh": 1, "name": "SecondMesh"})
            modified["scenes"][modified.get("scene", 0)]["nodes"].append(len(modified["nodes"]) - 1)
            write_glb(source, modified, blob)

            inspection = inspect_asset(source)

            self.assertEqual(4, inspection["primitiveCount"])
            self.assertEqual(4, len(inspection["primitives"]))
            self.assertEqual([0, 0, 1, 1], [primitive["meshIndex"] for primitive in inspection["primitives"]])

    def test_morph_target_is_reported_as_unsupported(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "morph.glb"
            gltf, blob = load_glb(self.sample_asset_path())
            modified = copy.deepcopy(gltf)
            modified["meshes"][0]["primitives"][0]["targets"] = [
                {"POSITION": modified["meshes"][0]["primitives"][0]["attributes"]["POSITION"]},
            ]
            write_glb(source, modified, blob)

            metadata = normalize_asset(source, out_dir=Path(temp_dir))
            self.assertEqual("unsupported_topology", metadata["status"])
            self.assertFalse(metadata["normalizationApplied"])

    def test_sparse_uv_accessor_is_normalized_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "sparse_uv.glb"
            self.write_sample_with_sparse_uv(source)

            original_gltf, original_blob = load_glb(source)
            original_uv_accessor = original_gltf["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
            original_uv = read_accessor(original_gltf, original_blob, original_uv_accessor)

            metadata = normalize_asset(source, out_dir=Path(temp_dir))
            normalized_path = Path(metadata["normalizedAssetPath"])
            normalized_gltf, normalized_blob = load_glb(normalized_path)
            normalized_uv_accessor = normalized_gltf["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
            normalized_uv = read_accessor(normalized_gltf, normalized_blob, normalized_uv_accessor)

            self.assertTrue(metadata["normalizationApplied"])
            self.assertNotIn("sparse", normalized_gltf["accessors"][normalized_uv_accessor])
            self.assertEqual(original_uv, normalized_uv)

    def test_low_confidence_asset_still_outputs_and_warns(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            low_conf_path = Path(temp_dir) / "flat_face.glb"
            self.write_transformed_sample(
                low_conf_path,
                position_transform=lambda point: (point[0] * 0.001, point[1], point[2]),
                normal_transform=lambda point: (point[0] * 0.001, point[1], point[2]),
            )

            metadata = normalize_asset(low_conf_path, out_dir=Path(temp_dir))
            self.assertEqual("low_confidence", metadata["status"])
            self.assertTrue(metadata["normalizationApplied"])
            self.assertTrue(metadata["warnings"])
            self.assertTrue(Path(metadata["normalizedAssetPath"]).exists())

    def test_metadata_canonical_bounds_match_output_geometry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            metadata = normalize_asset(self.sample_asset_path(), out_dir=Path(temp_dir))
            normalized_path = Path(metadata["normalizedAssetPath"])
            gltf, blob = load_glb(normalized_path)
            positions = []
            for mesh in gltf["meshes"]:
                for primitive in mesh["primitives"]:
                    positions.extend(
                        tuple(value)
                        for value in read_accessor(gltf, blob, primitive["attributes"]["POSITION"])
                    )
            mins = [min(point[axis] for point in positions) for axis in range(3)]
            maxs = [max(point[axis] for point in positions) for axis in range(3)]

            for axis in range(3):
                self.assertAlmostEqual(metadata["assetMetrics"]["canonicalBounds"]["min"][axis], mins[axis], delta=1e-4)
                self.assertAlmostEqual(metadata["assetMetrics"]["canonicalBounds"]["max"][axis], maxs[axis], delta=1e-4)

    @staticmethod
    def sample_asset_path() -> Path:
        return ROOT / "masksample" / "black_male_mask.glb"

    @staticmethod
    def candidate(position: tuple[float, float, float], confidence: float) -> CandidateVertex:
        return CandidateVertex(
            primitive=0,
            vertex=0,
            position=position,
            normalizedPosition=position,
            score=0.0,
            confidence=confidence,
        )

    def full_anchor_set(self) -> dict[str, CandidateVertex]:
        return {
            "forehead": self.candidate((0.0, 0.8, 0.0), 0.8),
            "noseBridge": self.candidate((0.0, 0.1, 0.8), 0.8),
            "chin": self.candidate((0.0, -0.8, 0.0), 0.8),
            "leftTemple": self.candidate((-0.7, 0.4, 0.0), 0.8),
            "rightTemple": self.candidate((0.7, 0.4, 0.0), 0.8),
            "leftEyeOuter": self.candidate((-0.3, 0.2, 0.2), 0.8),
            "rightEyeOuter": self.candidate((0.3, 0.2, 0.2), 0.8),
            "leftCheek": self.candidate((-0.5, -0.1, 0.1), 0.8),
            "rightCheek": self.candidate((0.5, -0.1, 0.1), 0.8),
        }

    def fake_outline(
        self,
        top: tuple[float, float, float] = (0.0, 1.0, 0.0),
        bottom: tuple[float, float, float] = (0.0, -1.0, 0.0),
        left: tuple[float, float, float] = (-1.0, 0.0, 0.0),
        right: tuple[float, float, float] = (1.0, 0.0, 0.0),
    ) -> dict[str, CandidateVertex]:
        return {
            "top": self.candidate(top, 1.0),
            "bottom": self.candidate(bottom, 1.0),
            "left": self.candidate(left, 1.0),
            "right": self.candidate(right, 1.0),
        }

    def fake_candidate(
        self,
        anchors: dict[str, CandidateVertex],
        outline: dict[str, CandidateVertex],
        bounds_min: tuple[float, float, float] = (-1.0, -1.0, -1.0),
        bounds_max: tuple[float, float, float] = (1.0, 1.0, 1.0),
    ) -> TransformCandidate:
        return TransformCandidate(
            right=(1.0, 0.0, 0.0),
            up=(0.0, 1.0, 0.0),
            front=(0.0, 0.0, 1.0),
            rotationRows=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            anchors=anchors,
            outline=outline,
            boundsMin=bounds_min,
            boundsMax=bounds_max,
            score=0.0,
            symmetryResidual=0.0,
            noseFrontScore=0.0,
            outlinePlausibility=0.0,
        )

    @staticmethod
    def output_positions_by_primitive(gltf: dict, blob: bytes) -> dict[int, list[tuple[float, float, float]]]:
        positions_by_primitive: dict[int, list[tuple[float, float, float]]] = {}
        primitive_index = 0
        for mesh in gltf["meshes"]:
            for primitive in mesh["primitives"]:
                positions_by_primitive[primitive_index] = [
                    (float(value[0]), float(value[1]), float(value[2]))
                    for value in read_accessor(gltf, blob, primitive["attributes"]["POSITION"])
                ]
                primitive_index += 1
        return positions_by_primitive

    def write_sample_with_tangent(self, destination: Path) -> None:
        gltf, blob = load_glb(self.sample_asset_path())
        modified = copy.deepcopy(gltf)
        primitive = modified["meshes"][0]["primitives"][0]
        position_accessor_index = primitive["attributes"]["POSITION"]
        position_accessor = modified["accessors"][position_accessor_index]
        tangent_accessor_index = len(modified["accessors"])
        primitive["attributes"]["TANGENT"] = tangent_accessor_index
        modified["accessors"].append(
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": position_accessor["count"],
                "type": "VEC4",
            },
        )
        tangent_values = [(1.0, 0.0, 0.0, 1.0)] * position_accessor["count"]
        rebuilt_gltf, rebuilt_blob = repack_gltf_binary(
            modified,
            blob,
            accessor_replacements={tangent_accessor_index: tangent_values},
        )
        write_glb(destination, rebuilt_gltf, rebuilt_blob)

    def write_sample_with_sparse_uv(self, destination: Path) -> None:
        gltf, blob = load_glb(self.sample_asset_path())
        modified = copy.deepcopy(gltf)
        uv_accessor_index = modified["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
        uv_values = read_accessor(gltf, blob, uv_accessor_index)
        new_blob = bytearray(blob)
        self.align_blob(new_blob)
        indices_offset = len(new_blob)
        new_blob.extend(struct.pack("<H", 0))
        self.align_blob(new_blob)
        values_offset = len(new_blob)
        new_blob.extend(struct.pack("<ff", float(uv_values[0][0]), float(uv_values[0][1])))

        modified["bufferViews"].append(
            {
                "buffer": 0,
                "byteOffset": indices_offset,
                "byteLength": 2,
            },
        )
        index_buffer_view = len(modified["bufferViews"]) - 1
        modified["bufferViews"].append(
            {
                "buffer": 0,
                "byteOffset": values_offset,
                "byteLength": 8,
            },
        )
        values_buffer_view = len(modified["bufferViews"]) - 1
        modified["accessors"][uv_accessor_index]["sparse"] = {
            "count": 1,
            "indices": {
                "bufferView": index_buffer_view,
                "componentType": 5123,
            },
            "values": {
                "bufferView": values_buffer_view,
            },
        }
        modified["buffers"][0]["byteLength"] = len(new_blob)
        write_glb(destination, modified, bytes(new_blob))

    def write_transformed_sample(
        self,
        destination: Path,
        position_transform,
        normal_transform,
    ) -> None:
        gltf, blob = load_glb(self.sample_asset_path())
        modified = copy.deepcopy(gltf)
        replacements: dict[int, list[tuple[float, ...]]] = {}
        for mesh in modified["meshes"]:
            for primitive in mesh["primitives"]:
                position_accessor_index = primitive["attributes"]["POSITION"]
                original_positions = read_accessor(gltf, blob, position_accessor_index)
                replacements[position_accessor_index] = [
                    tuple(position_transform((float(value[0]), float(value[1]), float(value[2]))))
                    for value in original_positions
                ]

                normal_accessor_index = primitive["attributes"].get("NORMAL")
                if normal_accessor_index is not None:
                    original_normals = read_accessor(gltf, blob, normal_accessor_index)
                    replacements[normal_accessor_index] = [
                        tuple(normal_transform((float(value[0]), float(value[1]), float(value[2]))))
                        for value in original_normals
                    ]

                tangent_accessor_index = primitive["attributes"].get("TANGENT")
                if tangent_accessor_index is not None:
                    original_tangents = read_accessor(gltf, blob, tangent_accessor_index)
                    replacements[tangent_accessor_index] = [
                        (*tuple(normal_transform((float(value[0]), float(value[1]), float(value[2])))), float(value[3]))
                        for value in original_tangents
                    ]

        rebuilt_gltf, rebuilt_blob = repack_gltf_binary(
            modified,
            blob,
            accessor_replacements=replacements,
        )
        write_glb(destination, rebuilt_gltf, rebuilt_blob)

    @staticmethod
    def align_blob(blob: bytearray) -> None:
        while len(blob) % 4 != 0:
            blob.append(0)
