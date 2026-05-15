# STATUS

## 2026-05-15 Supabase API proxy

Assumptions:
- `GPT_IMAGE_API_KEY` is already configured as a Supabase project secret.
- Keep the current GPT Image request/response behavior for front mask generation.
- Use a synchronous Supabase Edge Function first; revisit async job polling only if generation regularly exceeds Supabase function limits.

Success criteria:
- Flutter code no longer passes or stores `GPT_IMAGE_API_KEY`.
- Front mask generation calls a Supabase Edge Function instead of `api.openai.com` directly.
- Existing active mask creation flow remains `generate -> bundle -> upload -> save`.
- Narrow tests for front mask generation and active mask creation pass.

Plan:
1. Re-check the current direct API call and tests. Done.
2. Add `supabase/functions/generate-front-mask`. Done.
3. Switch the Dart front mask client to invoke the Supabase function. Done.
4. Remove direct GPT key plumbing from services and screens. Done.
5. Update tests/static checks and run narrow validation. Done.

Validation:
- `python scripts/qa_static_checks.py --strict`: pass.
- `flutter test test/gemini_front_mask_client_test.dart test/active_mask_creation_service_test.dart --reporter expanded`: pass.
- `flutter analyze lib/main.dart lib/services/gemini_image_sheet_client.dart lib/services/active_mask_creation_service.dart lib/screens/auth/required_mask_creation_screen.dart lib/screens/profile/sub_account_screen.dart lib/screens/debug/filament_test_screen.dart package/maskon_core/lib/src/env/maskon_env.dart test/gemini_front_mask_client_test.dart test/active_mask_creation_service_test.dart`: pass.
