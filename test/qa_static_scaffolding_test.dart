import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('QA static verifier covers requested contracts', () {
    final script = File('scripts/qa_static_checks.py').readAsStringSync();

    expect(script, contains('check_478_468_separation'));
    expect(script, contains('check_mirror_left_right_controls'));
    expect(script, contains('check_face_lost_hold_then_hide'));
    expect(script, contains('check_expression_qa_names'));
    expect(script, contains('check_morph_verifier_expectations'));
    expect(script, contains('check_auto_rig_scaffolding_markers'));
    expect(script, contains('check_mobile_proxy_manifest_writer_markers'));
    expect(script, contains('check_pose_runtime_markers'));
    expect(script, contains('mobile_proxy_morph'));
    expect(script, contains('MOBILE_PROXY_REQUIRED_FILES'));
    expect(script, contains('STRICT_LEGACY_PROFILES'));
    expect(script, contains('auto_rig_quality.py'));
    expect(script, contains('facialTransformationMatrixes'));
    expect(script, contains('FaceLostStatePolicy'));
    expect(script, contains('--strict'));
  });

  test('QA static verifier is callable from CI', () {
    final python = Platform.isWindows ? 'python' : 'python3';
    final result = Process.runSync(
      python,
      <String>['scripts/qa_static_checks.py', '--help'],
    );

    expect(result.exitCode, 0, reason: '${result.stdout}\n${result.stderr}');
    expect(result.stdout, contains('--strict'));
  });

  test('auto-rig quality gate exposes strict numeric release checks', () {
    final script = File('scripts/auto_rig_quality.py').readAsStringSync();

    expect(script, contains('evaluate_auto_rig_quality'));
    expect(script, contains('REQUIRED_MORPHS'));
    expect(script, contains('OPTIONAL_BROW_MORPHS'));
    expect(script, contains('"max": 0.0025'));
    expect(script, contains('"p95": 0.0010'));
    expect(script, contains('"mean": 0.0003'));
    expect(script, contains('MIN_MOVED_VERTEX_COUNT = 10'));
    expect(script, contains('DEFAULT_MAX_MOVED_VERTEX_RATIO = 0.35'));
    expect(script, contains('RELAXED_MAX_MOVED_VERTEX_RATIO = 0.45'));
    expect(script, contains('RELAXED_RATIO_MORPHS'));
    expect(script, contains('adaptiveFullGlbThreshold'));
    expect(script, contains('morphStats'));
    expect(script, contains('protectedDelta'));
    expect(script, contains('movedVertices'));
    expect(script, contains('regionOverlap'));
    expect(script, contains('previewUnavailable'));
  });

  test('manifest writer defaults to mobile proxy morph and verifies bundle files', () {
    final script = File('scripts/write_mask_bundle_manifests.py').readAsStringSync();

    expect(script, contains('PROFILE_CHOICES'));
    expect(script, contains('mobile_proxy_morph'));
    expect(script, contains('default="mobile_proxy_morph"'));
    expect(script, contains('RELEASE_GLB_LIMIT_BYTES = 32 * 1024 * 1024'));
    expect(script, contains('RUNTIME_GLB_LIMIT_BYTES = 96 * 1024 * 1024'));
    expect(script, contains('RELEASE_SIZE_PROFILES'));
    expect(script, contains('mask.rig.json'));
    expect(script, contains('mask.blendshapes.bin'));
    expect(script, contains('verify_manifest'));
    expect(script, contains('sha256_file'));
  });

  test('QA runbook documents Android unit, verifier, and low-end checks', () {
    final runbook = File('docs/qa_static_verification.md').readAsStringSync();

    expect(runbook, contains('flutter test'));
    expect(runbook, contains(':maskon_core:testDebugUnitTest'));
    expect(runbook, contains('scripts/qa_static_checks.py'));
    expect(runbook, contains('scripts/auto_rig_quality.py'));
    expect(runbook, contains('--writer-report'));
    expect(runbook, contains('max <= 0.0025'));
    expect(runbook, contains('perMorph'));
    expect(runbook, contains('jawOpen'));
    expect(runbook, contains('adaptiveFullGlbThreshold'));
    expect(runbook, contains('thresholds'));
    expect(runbook, contains('previewUnavailable'));
    expect(runbook, contains('FaceLostStatePolicy<EnginePose>'));
    expect(runbook, contains('low-end'));
  });
}
