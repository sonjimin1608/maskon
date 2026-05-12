/// MaskOn Phase 0 도메인 코어 — 외부에서 사용할 단일 진입점.
///
/// `import 'package:maskon_core/maskon_core.dart';` 한 줄로 4개 모듈
/// (mask_pipeline / native_bridge / identity / feed) 의 공개 심볼에 접근한다.
library;

// Shared
export 'src/shared/result.dart';
export 'src/shared/ids.dart';
export 'src/shared/constants.dart';

// Env
export 'src/env/maskon_env.dart';

// Mask pipeline
export 'src/mask_pipeline/pipeline.dart';
export 'src/mask_pipeline/api/mask_generation_api.dart';
export 'src/mask_pipeline/api/api_router.dart';
export 'src/mask_pipeline/api/nano_banana_api.dart';
export 'src/mask_pipeline/api/gpt_image_api.dart';
export 'src/mask_pipeline/api/seedream_api.dart';
export 'src/mask_pipeline/stages/stage1_multiview.dart';
export 'src/mask_pipeline/stages/stage2_mesh.dart';
export 'src/mask_pipeline/stages/stage3_rigging.dart';
export 'src/mask_pipeline/stages/stage4_packaging.dart';
export 'src/mask_pipeline/validators/viewpoint_validator.dart';
export 'src/mask_pipeline/validators/mesh_validator.dart';
export 'src/mask_pipeline/validators/rigging_validator.dart';
export 'src/mask_pipeline/uniqueness/parametric_variation.dart';
export 'src/mask_pipeline/uniqueness/collision_detector.dart';
export 'src/mask_pipeline/uniqueness/archetype_pool.dart';
export 'src/mask_pipeline/uniqueness/prompt_advisor.dart';
export 'src/mask_pipeline/models/mask_archetype.dart';
export 'src/mask_pipeline/models/mask_generation_request.dart';
export 'src/mask_pipeline/models/mask_generation_progress.dart';
export 'src/mask_pipeline/models/generated_mask.dart';

// Native bridge
export 'src/native_bridge/channels.dart';
export 'src/native_bridge/face_patch_bundle_bridge.dart';
export 'src/native_bridge/filament_bridge.dart';
export 'src/native_bridge/filament_preview.dart';
export 'src/native_bridge/mediapipe_bridge.dart';
export 'src/native_bridge/camera_capture_bridge.dart';
export 'src/native_bridge/mask_try_on_preview.dart';
export 'src/native_bridge/models/face_blendshape_frame.dart';
export 'src/native_bridge/models/head_pose_frame.dart';
export 'src/native_bridge/models/render_command.dart';

// Identity
export 'src/identity/identity_controller.dart';
export 'src/identity/identity_repository.dart';
export 'src/identity/identity_switcher.dart';
// Phase 0 §1.4 stub — §8.2 Supabase 구현 등장 시 제거.
export 'src/identity/in_memory_identity_repository.dart';
export 'src/identity/models/identity_role.dart';
export 'src/identity/models/identity_slot.dart';
export 'src/identity/models/mask_identity.dart';
export 'src/identity/models/sub_account_purchase.dart';

// Feed
export 'src/feed/feed_controller.dart';
export 'src/feed/feed_repository.dart';
// Phase 0 §1.4 stub — §8.2 Supabase 구현 등장 시 제거.
export 'src/feed/in_memory_feed_repository.dart';
export 'src/feed/models/comment.dart';
export 'src/feed/models/feed_page.dart';
export 'src/feed/models/feed_query.dart';
export 'src/feed/models/post_engagement.dart';
export 'src/feed/models/video_post.dart';
