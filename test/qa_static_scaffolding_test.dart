import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('QA static verifier covers the MVP face patch contract', () {
    final script = File('scripts/qa_static_checks.py').readAsStringSync();

    expect(script, contains('check_try_on_defaults'));
    expect(script, contains('check_generation_flow_preserved'));
    expect(script, contains('check_debug_bundle_contract'));
    expect(script, contains('check_renderer_mvp_route'));
    expect(script, contains('check_face_patch_prediction_guard'));
    expect(script, contains('red_hair_mv_debug'));
    expect(script, contains('face_patch_only'));
    expect(script, contains('FaceLostStatePolicy<Unit>'));
    expect(script, contains('landmarks\\s*==\\s*null'));
    expect(script, contains('resetFacePatchPrediction()'));
    expect(script, contains('applyFacePatchPredictionDeltaTransform(mv, nowMs)'));
    expect(script, contains('applyRenderableDeltaTransform'));
    expect(script, contains('entity = canonicalRenderableEntity'));
    expect(script, contains('entity = mouthInteriorRenderableEntity'));
    expect(script, contains('FACE_PATCH_PREDICTION_HARD_MAX_MS'));
    expect(script, contains('velocity'));
    expect(script, contains('extrapolate'));
    expect(script, contains('GeminiFrontMaskClient'));
    expect(script, contains('LocalMaskLibrary'));
    expect(script, contains('--strict'));
  });

  test('QA static verifier is callable from CI', () {
    final python = Platform.isWindows ? 'python' : 'python3';
    final result = Process.runSync(python, <String>[
      'scripts/qa_static_checks.py',
      '--help',
    ]);

    expect(result.exitCode, 0, reason: '${result.stdout}\n${result.stderr}');
    expect(result.stdout, contains('--strict'));
  });

  test('APK face patch verifier compares packaged assets to source', () {
    final script = File(
      'scripts/verify_apk_face_patch_assets.py',
    ).readAsStringSync();

    expect(script, contains('build/app/outputs/flutter-apk/app-debug.apk'));
    expect(script, contains('zipfile.ZipFile'));
    expect(script, contains('APK_BUNDLE_PREFIX'));
    expect(script, contains('red_hair_mv_debug'));
    expect(script, contains('assets/mask_tryon/canonical_unlit.filamat'));
    expect(script, contains('package'));
    expect(script, contains('maskon_core'));
    expect(script, contains('sha256_bytes'));
    expect(script, contains('facePatchRenderPolicy'));
    expect(script, contains('mask.glb'));
  });

  test('APK face patch verifier is callable from CI', () {
    final python = Platform.isWindows ? 'python' : 'python3';
    final result = Process.runSync(python, <String>[
      'scripts/verify_apk_face_patch_assets.py',
      '--help',
    ]);

    expect(result.exitCode, 0, reason: '${result.stdout}\n${result.stderr}');
    expect(result.stdout, contains('APK to verify'));
    expect(result.stdout, contains('debug.apk'));
  });

  test('manifest writer is scoped to the MVP face patch bundle', () {
    final script = File(
      'scripts/write_mask_bundle_manifests.py',
    ).readAsStringSync();

    expect(script, contains('MASK_ID = "red_hair_mv_debug"'));
    expect(script, contains('PROFILE = "hybrid_canonical_overlay"'));
    expect(script, contains('MORPH_QUALITY = "face_patch_only"'));
    expect(script, contains('mask.rig.json'));
    expect(script, contains('mask.parent_map.bin'));
    expect(script, contains('canonical_unlit.filamat'));
    expect(script, isNot(contains('legacy model profiles')));
    expect(script, isNot(contains('mask.blendshapes.bin')));
  });

  test('QA runbook documents MVP checks and preserved generation flow', () {
    final runbook = File('docs/qa_static_verification.md').readAsStringSync();

    expect(runbook, contains('red_hair_mv_debug'));
    expect(runbook, contains('scripts/qa_static_checks.py --strict'));
    expect(runbook, contains('Source bundle verification'));
    expect(runbook, contains('APK asset verification'));
    expect(runbook, contains('scripts/verify_face_patch_bundle.py --strict'));
    expect(runbook, contains('scripts/verify_apk_face_patch_assets.py'));
    expect(runbook, contains('test/gemini_front_mask_client_test.dart'));
    expect(runbook, contains('test/local_mask_library_test.dart'));
  });
}
