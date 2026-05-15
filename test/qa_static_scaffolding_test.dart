import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('QA static verifier covers the active-local-only contract', () {
    final script = File('scripts/qa_static_checks.py').readAsStringSync();

    expect(script, contains('check_active_local_only_runtime'));
    expect(script, contains('check_template_face_patch_assets'));
    expect(script, contains('check_generation_flow_preserved'));
    expect(script, contains('check_renderer_face_patch_route'));
    expect(script, contains('check_face_patch_prediction_guard'));
    expect(script, contains('FORBIDDEN_RUNTIME_MARKERS'));
    expect(script, contains('red_hair_mv_debug'));
    expect(script, contains('DEFAULT_MASK_ID'));
    expect(script, contains('SUPPORTED_MASK_IDS'));
    expect(script, contains('template_face_patch'));
    expect(script, contains('mask.indices.bin'));
    expect(script, contains('mask.parent_map.bin'));
    expect(script, contains('GeminiFrontMaskClient'));
    expect(script, contains('front_mask_generation_jobs'));
    expect(script, contains('EdgeRuntime.waitUntil'));
    expect(script, contains('client_request_id'));
    expect(script, contains('LocalMaskLibrary'));
    expect(script, contains('FacePatchBundleBridge'));
    expect(script, contains('RequiredMaskCreationScreen'));
    expect(script, contains('ActiveMaskCreationService'));
    expect(script, contains('_generateSignupMask'));
    expect(script, contains('!authProvider.hasActiveMask'));
    expect(script, contains('uploadActiveMaskBundle'));
    expect(script, contains('saveActiveFixedMask'));
    expect(script, contains('getActiveFixedMask'));
    expect(script, contains('MaskTryOnScreen'));
    expect(script, contains('CustomCameraScreen'));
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

  test(
    'sub-account scaffold keeps global handle and identity mask markers',
    () {
      final schema = File('supabase/schema.sql').readAsStringSync();
      final profile = File(
        'lib/screens/profile/profile_screen.dart',
      ).readAsStringSync();
      final authService = File(
        'lib/services/auth_service.dart',
      ).readAsStringSync();

      expect(schema, contains('mask_identities'));
      expect(schema, contains('handle text not null unique'));
      expect(schema, contains('identity_fixed_masks'));
      expect(schema, contains('active_mask_identities'));
      expect(profile, contains('부계정 관리'));
      expect(profile, contains('SubAccountScreen'));
      expect(authService, contains('createMaskIdentity'));
      expect(authService, contains('switchActiveIdentity'));
      expect(authService, contains('normalizeIdentityHandle'));
    },
  );

  test('sub-account creation shows progress outside the button spinner', () {
    final screen = File(
      'lib/screens/profile/sub_account_screen.dart',
    ).readAsStringSync();

    expect(
      screen,
      contains('if (_isCreating || _errorMessage != null || _creationReady)'),
    );
    expect(screen, contains('busy: _isCreating'));
    expect(screen, contains('child: busy'));
  });

  test('sub-account creation shows category errors above the button', () {
    final screen = File(
      'lib/screens/profile/sub_account_screen.dart',
    ).readAsStringSync();

    expect(
      screen,
      contains('_errorMessage = _missingPromptCategoryMessage();'),
    );
    expect(screen, contains('_missingPromptCategoryMessage'));
    expect(screen, contains('선택하지 않은 항목이 있습니다:'));
    expect(screen, isNot(contains('showSnackBar')));
  });

  test('signup creation shows category errors in the auth error banner', () {
    final signup = File(
      'lib/screens/auth/signup_screen.dart',
    ).readAsStringSync();

    expect(signup, contains('String? _categoryErrorMessage'));
    expect(
      signup,
      contains('_categoryErrorMessage = _missingPromptCategoryMessage();'),
    );
    expect(
      signup,
      contains('_AuthErrorBanner(message: _categoryErrorMessage)'),
    );
    expect(
      signup,
      contains('final errorMessage = message ?? auth.errorMessage'),
    );
    expect(signup, contains('선택하지 않은 항목이 있습니다:'));
    expect(signup, isNot(contains('showSnackBar')));
  });

  test('mask generation progress label is shared and animated', () {
    final service = File(
      'lib/services/active_mask_creation_service.dart',
    ).readAsStringSync();
    final signup = File(
      'lib/screens/auth/required_mask_creation_screen.dart',
    ).readAsStringSync();
    final subAccount = File(
      'lib/screens/profile/sub_account_screen.dart',
    ).readAsStringSync();

    expect(service, contains("maskGenerationStatus = '마스크 생성 중'"));
    expect(service, contains('_maskGenerationStatus(onStatus)'));
    expect(signup, contains('AnimatedStatusDots'));
    expect(subAccount, contains('AnimatedStatusDots'));
  });

  test('APK verifier checks only template assets and rejects debug bundle', () {
    final script = File(
      'scripts/verify_apk_face_patch_assets.py',
    ).readAsStringSync();

    expect(script, contains('build/app/outputs/flutter-apk/app-debug.apk'));
    expect(script, contains('zipfile.ZipFile'));
    expect(script, contains('APK_TEMPLATE_PREFIX'));
    expect(script, contains('template_face_patch'));
    expect(script, contains('APK_LEGACY_PREFIX'));
    expect(script, contains('red_hair_mv_debug'));
    expect(script, contains('assets/mask_tryon/canonical_unlit.filamat'));
    expect(script, contains('sha256_bytes'));
    expect(script, contains('mask.indices.bin'));
    expect(script, contains('mask.parent_map.bin'));
    expect(script, isNot(contains('mask.bundle.json')));
    expect(script, isNot(contains('mask.rig.json')));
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

  test('local face patch verifier is generic', () {
    final script = File(
      'scripts/verify_face_patch_bundle.py',
    ).readAsStringSync();

    expect(script, contains('Generated local bundle directories to verify'));
    expect(script, contains('REQUIRED_MANIFEST_FIELDS'));
    expect(script, contains('maskId'));
    expect(script, contains('profile'));
    expect(script, contains('morphQuality'));
    expect(script, contains('sha256_file'));
    expect(script, contains('--expected-mask-id'));
    expect(script, isNot(contains('DEFAULT_BUNDLE')));
    expect(script, isNot(contains('red_hair_mv_debug')));
  });

  test('local face patch verifier is callable from CI', () {
    final python = Platform.isWindows ? 'python' : 'python3';
    final result = Process.runSync(python, <String>[
      'scripts/verify_face_patch_bundle.py',
      '--help',
    ]);

    expect(result.exitCode, 0, reason: '${result.stdout}\n${result.stderr}');
    expect(result.stdout, contains('local bundle'));
    expect(result.stdout, contains('--expected-mask-id'));
  });

  test('manifest writer is deprecated and not a scaffold dependency', () {
    final script = File(
      'scripts/write_mask_bundle_manifests.py',
    ).readAsStringSync();

    expect(script, contains('DEPRECATION_MESSAGE'));
    expect(script, contains('active-local-only contract'));
    expect(script, contains('verify_face_patch_bundle.py <local-bundle-dir>'));
    expect(script, isNot(contains('write_manifest(')));
    expect(script, isNot(contains('mask.bundle.json')));
  });

  test('QA runbook documents active fixed mask checks', () {
    final runbook = File('docs/qa_static_verification.md').readAsStringSync();

    expect(runbook, contains('active-local-only'));
    expect(runbook, contains('scripts/qa_static_checks.py --strict'));
    expect(runbook, contains('template_face_patch'));
    expect(runbook, contains('APK asset verification'));
    expect(
      runbook,
      contains('scripts/verify_face_patch_bundle.py <local-bundle-dir>'),
    );
    expect(runbook, contains('scripts/verify_apk_face_patch_assets.py'));
    expect(runbook, contains('GeminiFrontMaskClient'));
    expect(runbook, contains('LocalMaskLibrary'));
    expect(runbook, contains('FacePatchBundleBridge'));
    expect(runbook, contains('active_fixed_masks'));
    expect(runbook, contains('MaskTryOnScreen'));
    expect(runbook, contains('CustomCameraScreen'));
  });
}
