# canonical_with_attached_extras

`canonical_with_attached_extras` preserves the existing 468 MediaPipe FaceMesh
direct deformation path while keeping source-GLB geometry outside the canonical
face patch, such as hair, ears, horns, mask borders, shells, and decorations.

The invariant is strict: the first 468 vertices remain MediaPipe landmark
vertices and must continue to be written exactly like the legacy canonical path.

## Goals

- Keep direct expression tracking unchanged:
  `vertex[0..467] = current MediaPipe landmark[0..467]`.
- Keep canonical subdivision updates through `mask.parent_map.bin`.
- Append preserved source-GLB geometry after the canonical vertex range.
- Avoid runtime sampling directly across the original GLB atlas seams for the
  canonical face patch. The face patch uses baked `mask.uvs.bin + mask.face.jpg`.

## Regeneration Source Of Truth

For `red_hair`, existing generated sidecars under
`package/maskon_core/android/src/main/assets/mask_tryon/red_hair/` must be
treated as stale during regeneration. Do not read the old `mask.extra_*`,
`mask.indices.bin`, `mask.uvs.bin`, `mask.parent_map.bin`, `mask.face.jpg`,
`mask.rig.json`, or `mask.bundle.json` as geometry truth for a new bake.

The only source of truth for regeneration is:

```text
package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.glb
```

The SHA256 of that `mask.glb` must remain unchanged before and after
regeneration. The bake may replace sidecars, metadata, and manifests, but it
must not rewrite or "fix" the input GLB unless the user explicitly asks for an
asset replacement.

## Sidecars

Canonical sidecars:

- `mask.indices.bin`: canonical face/subdivision triangle indices.
- `mask.uvs.bin`: canonical face/subdivision UVs.
- `mask.parent_map.bin`: subdivision parent pairs in the base landmark range.
- `mask.face.jpg`: 1024px projected face texture baked from source
  `baseColor + TEXCOORD_0`.

Extra-geometry sidecars:

- `mask.extra_rest_positions.bin`: extra rest positions, float3 per vertex.
- `mask.extra_uvs.bin`: source GLB `TEXCOORD_0`, float2 per extra vertex.
- `mask.extra_modes.bin`: per-extra-vertex mode enum:
  `FACE_ATTACHED=0`, `RIGID_GROUP=1`, `BLENDED=2`.
- `mask.extra_face_triangles.bin`: canonical triangle `(a,b,c)` for
  `FACE_ATTACHED` and `BLENDED`.
- `mask.extra_barycentric.bin`: barycentric weights `(wa,wb,wc)`.
- `mask.extra_rest_offsets.bin`: rest offset in the canonical triangle frame.
- `mask.extra_follow_weights.bin`: face-follow weight for `BLENDED`.
- `mask.extra_group_ids.bin`: rigid/similarity group id.
- `mask.extra_indices.bin`: preserved extra triangles plus bridge triangles.
- `mask.extra_meta.json`: ranges, counts, bridge policy, mode counts, projected
  texture provenance, and known limitations.

Texture provenance sidecars:

- `mask.source_texture.jpg`: preserved source base-color texture.
- `mask.source_uvs.bin`: source UV/projection provenance data.

## Vertex Layout

The combined dynamic vertex buffer is ordered as follows:

- `0..467`: direct MediaPipe FaceMesh landmark vertices.
- `468..canonicalTotalVertexCount-1`: canonical subdivision vertices recomputed
  from `mask.parent_map.bin`.
- `canonicalTotalVertexCount..combinedVertexCount-1`: preserved source-GLB
  extra/static geometry.

Counts are dynamic bake outputs, not constants. Do not hard-code old `red_hair`
values from stale sidecars or prior screenshots/logs. Read
`canonicalTotalVertexCount`, `extraVertexCount`, `combinedVertexCount`,
triangle counts, and bridge counts from the freshly generated
`mask.extra_meta.json` / `mask.rig.json` for the current bake.

## Extra Modes

`FACE_ATTACHED`

- Used for seam and border vertices close to the canonical face patch.
- Bake stores a canonical FaceMesh triangle `(a,b,c)`, barycentric weights, and
  a rest offset in the triangle local frame.
- Runtime:
  - `surfacePoint = A * wa + B * wb + C * wc`
  - `attachedPos = surfacePoint + currentTriangleFrame * restOffset`

`RIGID_GROUP`

- Used for hair, ears, horns, mask outer borders, and decorations.
- Do not bind every decorative vertex to a different face triangle. Large
  static shapes should not bend with expressions.
- Runtime computes one rigid/similarity transform per group from stable landmark
  anchors and applies it to the extra rest position. "Static" means no local
  expression deformation; it still follows head pose.

`BLENDED`

- Used for transition bands between the dynamic face patch and rigid extras.
- Runtime:
  - `facePos = FACE_ATTACHED result`
  - `rigidPos = RIGID_GROUP result`
  - `finalPos = lerp(rigidPos, facePos, followWeight)`
- `followWeight` should be high near the seam and approach `0.0` toward rigid
  outer geometry.

## Bake Behavior

`scripts/bake_canonical_mask.py --mode canonical_with_attached_extras` is the
intended bake contract:

1. Build the canonical mesh without changing the first 468 MediaPipe landmark
   vertex indices.
2. Generate the existing canonical subdivision and `mask.parent_map.bin`.
3. Preserve source GLB vertices/triangles as the extra range instead of
   discarding FaceMesh-outside geometry.
4. Generate the extra attachment metadata listed above.
5. Generate bridge triangles only where they help the canonical boundary connect
   to the extra inner boundary. Avoid a full extra-vertex fan because it can
   create face-interior artifacts and frame cost.
6. Project the source texture into `mask.face.jpg` during bake. Runtime canonical
   rendering uses `mask.uvs.bin + mask.face.jpg`, not raw source atlas UVs. This
   prevents canonical FaceMesh triangles from interpolating across unrelated GLB
   atlas islands.

## Regenerate red_hair From GLB

Regenerate from the packaged `red_hair/mask.glb`, not from existing sidecars.
Use `--output-dir $maskDir`; the script resolves that to `$maskDir\mask.glb`.
For this mode it skips exporting the canonical GLB when the resolved output is
the same file as `--input`, so the command below refreshes sidecars next to the
package GLB while the SHA check guards that the GLB stayed byte-for-byte
identical. The default landmarker model is
`package\maskon_core\android\src\main\assets\mediapipe\face_landmarker.task`,
so no `--landmarker-model` flag is needed unless overriding it.

```powershell
$maskDir = "package\maskon_core\android\src\main\assets\mask_tryon\red_hair"
$maskGlb = "$maskDir\mask.glb"
$before = (Get-FileHash $maskGlb -Algorithm SHA256).Hash

python scripts\bake_canonical_mask.py `
  --mode canonical_with_attached_extras `
  --input $maskGlb `
  --output-dir $maskDir `
  --front-axis +X `
  --render-size 1024 `
  --face-texture-size 1024 `
  --update-rig-json `
  --update-bundle-manifest

$after = (Get-FileHash $maskGlb -Algorithm SHA256).Hash
if ($before -ne $after) {
  throw "red_hair mask.glb SHA256 changed during regeneration"
}
```

`--output $maskGlb` is equivalent for this workflow, but do not pass both
`--output` and `--output-dir`.

`--update-rig-json` and `--update-bundle-manifest` may read the existing JSON
files only to update metadata and preserve asset-path fields. Geometry, counts,
texture projection, and extra attachment data must be derived from `$maskGlb`,
not from any existing sidecar.

## Runtime Update Order

The new mode should use a path separate from the legacy canonical path. Suggested
function boundaries:

- `loadCanonicalWithExtraAttachment()`
- `updateCanonicalWithAttachedExtras()`
- `computeFaceAttachedExtraPosition()`
- `computeRigidGroupExtraPosition()`
- `computeBlendedExtraPosition()`

Per-frame order:

1. Convert current MediaPipe landmarks to the same renderer coordinate space used
   by `updateLegacyCanonicalPositions()`.
2. Write `vertex[0..467]` exactly as the legacy direct landmark path does.
3. Recompute canonical subdivision vertices from `mask.parent_map.bin`.
4. Update extra vertices by mode:
   - `FACE_ATTACHED`: attach to the current canonical face triangle.
   - `RIGID_GROUP`: apply the group rigid/similarity transform.
   - `BLENDED`: lerp between rigid and attached positions.
5. Upload the combined POSITION buffer once.

## Enabling red_hair In Camera Try-On

The camera try-on route uses the mask bundle selected by the Flutter UI. To make
`red_hair` use this mode:

- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.bundle.json`
  must set `"profile": "canonical_with_attached_extras"` and
  `"morphQuality": "canonical_with_attached_extras_v1"`.
- The bundle manifest must include the canonical sidecars, extra sidecars,
  `mask.face.jpg`, and `mask.source_texture.jpg`.
- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.rig.json`
  must include `canonicalWithAttachedExtrasRig` with counts, mode names, and
  sidecar filenames.
- The manifest and rig counts must come from the latest regenerate-from-GLB bake.
  Existing `red_hair` sidecars are stale inputs and must not be trusted when
  rebuilding.
- The camera try-on UI must select `red_hair`. If the default selected mask is
  `red_hair`, entering the try-on screen should load this bundle.
- Android bundle preparation must copy every file listed in `mask.bundle.json`
  into `filesDir/mask_tryon/red_hair`.
- Device confirmation should include a logcat line like
  `Loaded bundle manifest maskId=red_hair profile=canonical_with_attached_extras`
  and a canonical overlay texture path ending in `mask.face.jpg`.

## Known Material Limitations

- Full source material slot and primitive-split preservation is not covered by
  this first-pass combined dynamic mesh contract.
- The sidecars keep source texture/UV provenance, but a future split-material
  renderer may be needed to reproduce every original GLB material exactly.
- Active `red_hair` builds may keep the original `mask.glb` visible for extra
  appearance while drawing the canonical face patch with projected
  `mask.face.jpg`. In that setup, extra sidecars are still the attachment
  contract/provenance for the full dynamic path.
- Mode assignment is heuristic, not authored semantic rigging. Some assets may
  need seam-band tuning.
- Bridge triangles are intentionally bounded. Excessive bridge generation can
  create face-interior fan artifacts and unnecessary per-frame cost.

## Validation

Run the narrowest checks that match the files changed in the implementation
branch, then run the Android/runtime gates when code or assets change:

```powershell
python scripts\verify_full_glb_morph_readiness.py --strict <red_hair bundle or build dir>
python scripts\qa_static_checks.py --strict
python -m py_compile scripts\bake_canonical_mask.py scripts\verify_full_glb_morph_readiness.py scripts\qa_static_checks.py
android\gradlew.bat :maskon_core:compileDebugKotlin
android\gradlew.bat :app:compileDebugKotlin
android\gradlew.bat :maskon_core:testDebugUnitTest
flutter build apk --debug
```
