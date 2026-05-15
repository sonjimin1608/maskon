type DeleteAction = "delete_identity" | "delete_current_user";

type SupabaseService = {
  url: string;
  key: string;
};

type IdentityRow = {
  identity_id: string;
  owner_user_id: string;
  slot_index: number;
  role: string;
};

type PostRow = {
  post_id: string;
  image_url: string;
  post_thumbnail_url: string;
};

type MaskRow = {
  bundle_storage_prefix: string;
  source_image_storage_path: string;
};

type GenerationJobRow = {
  image_storage_path: string;
};

type StorageFileRow = {
  name: string;
  metadata: Record<string, unknown> | null;
};

type PostLikesRow = {
  post_id: string;
  likes: string[];
};

type UserPostIdRow = {
  post_id: string;
};

const functionVersion = "delete-account-cleanup-v2";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers":
    "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

const postBucket = "post-images";
const profileBucket = "profile-images";
const maskBundleBucket = "mask-bundles";
const maskBundleFiles = [
  "mask.bundle.json",
  "mask.rig.json",
  "mask.face.jpg",
  "mask.indices.bin",
  "mask.uvs.bin",
  "mask.parent_map.bin",
  "canonical_unlit.filamat",
];

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return json({ ok: true }, 200);
  }

  if (req.method !== "POST") {
    return json({ error: { message: "Method not allowed." } }, 405);
  }

  const userId = readJwtSubject(req.headers.get("Authorization") ?? "");
  if (!userId) {
    return json({ error: { message: "Valid authorization is required." } }, 401);
  }

  let input: Record<string, unknown>;
  try {
    const parsed = await req.json();
    if (!isObject(parsed)) {
      return json({ error: { message: "JSON object body is required." } }, 400);
    }
    input = parsed;
  } catch {
    return json({ error: { message: "Invalid JSON body." } }, 400);
  }

  const service = serviceConfig();
  if (!service.ok) return service.response;

  const action = stringValue(input.action) as DeleteAction;
  try {
    if (action === "delete_identity") {
      return await deleteIdentity(input, userId, service.value);
    }
    if (action === "delete_current_user") {
      return await deleteCurrentUser(input, userId, service.value);
    }
    return json({ error: { message: "Unknown action." } }, 400);
  } catch (error) {
    return json(
      {
        error: {
          message:
            `[${functionVersion}] ${
              errorMessage(error) ?? "Account deletion failed."
            }`,
        },
      },
      500,
    );
  }
});

async function deleteIdentity(
  input: Record<string, unknown>,
  userId: string,
  service: SupabaseService,
): Promise<Response> {
  if (stringValue(input.confirmation) !== "DELETE_IDENTITY") {
    return json({ error: { message: "Confirmation is required." } }, 400);
  }

  const identityId = stringValue(input.identity_id).trim();
  if (!identityId) {
    return json({ error: { message: "identity_id is required." } }, 400);
  }

  const identity = await selectSingle<IdentityRow>(
    service,
    "mask_identities",
    `identity_id=eq.${encodeURIComponent(identityId)}&owner_user_id=eq.${
      encodeURIComponent(userId)
    }&select=identity_id,owner_user_id,slot_index,role`,
  );
  if (!identity) {
    return json({ error: { message: "Identity not found." } }, 404);
  }
  if (identity.slot_index === 0 || identity.role === "primary") {
    return json(
      { error: { message: "Primary identity cannot be deleted here." } },
      400,
    );
  }

  const posts = await requestRows<PostRow>(
    service,
    "GET",
    `posts?user_id=eq.${encodeURIComponent(userId)}&author_identity_id=eq.${
      encodeURIComponent(identityId)
    }&select=post_id,image_url,post_thumbnail_url`,
  );
  const masks = await requestRows<MaskRow>(
    service,
    "GET",
    `identity_fixed_masks?owner_user_id=eq.${
      encodeURIComponent(userId)
    }&identity_id=eq.${encodeURIComponent(identityId)}` +
      "&select=bundle_storage_prefix,source_image_storage_path",
  );
  const jobs = await requestRows<GenerationJobRow>(
    service,
    "GET",
    `front_mask_generation_jobs?user_id=eq.${
      encodeURIComponent(userId)
    }&identity_id=eq.${encodeURIComponent(identityId)}&select=image_storage_path`,
  );

  await removeStorageObjects(
    service,
    postBucket,
    postMediaPaths(posts),
  );
  for (const mask of masks) {
    await removeKnownMaskBundle(service, mask);
  }
  await removeStorageObjects(
    service,
    maskBundleBucket,
    jobs.map((job) => job.image_storage_path).filter(Boolean),
  );

  await requestRows<unknown>(
    service,
    "DELETE",
    `comments?user_id=eq.${encodeURIComponent(userId)}&author_identity_id=eq.${
      encodeURIComponent(identityId)
    }`,
  );
  await requestRows<unknown>(
    service,
    "DELETE",
    `posts?user_id=eq.${encodeURIComponent(userId)}&author_identity_id=eq.${
      encodeURIComponent(identityId)
    }`,
  );
  await requestRows<unknown>(
    service,
    "DELETE",
    `mask_identities?owner_user_id=eq.${
      encodeURIComponent(userId)
    }&identity_id=eq.${encodeURIComponent(identityId)}`,
  );

  return json({ status: "deleted" }, 200);
}

async function deleteCurrentUser(
  input: Record<string, unknown>,
  userId: string,
  service: SupabaseService,
): Promise<Response> {
  if (stringValue(input.confirmation) !== "DELETE_ACCOUNT") {
    return json({ error: { message: "Confirmation is required." } }, 400);
  }

  await step("delete profile storage", () =>
    deleteStoragePrefix(service, profileBucket, userId)
  );
  await step("delete post storage", () =>
    deleteStoragePrefix(service, postBucket, userId)
  );
  await step("delete mask storage", () =>
    deleteStoragePrefix(service, maskBundleBucket, userId)
  );
  await step("remove user from post likes", () =>
    removeUserFromPostLikes(service, userId)
  );
  await step("delete user rows", () => deleteUserRows(service, userId));
  await step("soft delete auth user", () => deleteAuthUser(service, userId));

  return json({ status: "deleted" }, 200);
}

async function deleteUserRows(
  service: SupabaseService,
  userId: string,
): Promise<void> {
  const encodedUserId = encodeURIComponent(userId);
  const posts = await requestRows<UserPostIdRow>(
    service,
    "GET",
    `posts?user_id=eq.${encodedUserId}&select=post_id`,
  );

  for (const post of posts) {
    const postId = encodeURIComponent(post.post_id);
    await requestRows<unknown>(
      service,
      "DELETE",
      `notifications?post_id=eq.${postId}`,
    );
    await requestRows<unknown>(
      service,
      "DELETE",
      `post_reports?post_id=eq.${postId}`,
    );
    await requestRows<unknown>(
      service,
      "DELETE",
      `comments?post_id=eq.${postId}`,
    );
  }

  const deletes = [
    `notifications?user_id=eq.${encodedUserId}`,
    `notifications?from_user_id=eq.${encodedUserId}`,
    `post_reports?reporter_id=eq.${encodedUserId}`,
    `comments?user_id=eq.${encodedUserId}`,
    `posts?user_id=eq.${encodedUserId}`,
    `follows?follower_id=eq.${encodedUserId}`,
    `follows?following_id=eq.${encodedUserId}`,
    `identity_follows?follower_id=eq.${encodedUserId}`,
    `identity_follows?following_owner_user_id=eq.${encodedUserId}`,
    `front_mask_generation_jobs?user_id=eq.${encodedUserId}`,
    `active_mask_identities?user_id=eq.${encodedUserId}`,
    `identity_fixed_masks?owner_user_id=eq.${encodedUserId}`,
    `mask_identities?owner_user_id=eq.${encodedUserId}`,
    `active_fixed_masks?user_id=eq.${encodedUserId}`,
    `profiles?id=eq.${encodedUserId}`,
  ];

  for (const path of deletes) {
    await requestRows<unknown>(service, "DELETE", path);
  }
}

async function step<T>(label: string, action: () => Promise<T>): Promise<T> {
  try {
    return await action();
  } catch (error) {
    throw new Error(`${label}: ${errorMessage(error) ?? "failed"}`);
  }
}

async function removeUserFromPostLikes(
  service: SupabaseService,
  userId: string,
): Promise<void> {
  const rows = await requestRows<PostLikesRow>(
    service,
    "GET",
    `posts?likes=cs.{${encodeURIComponent(userId)}}&select=post_id,likes`,
  );
  for (const row of rows) {
    const likes = Array.isArray(row.likes)
      ? row.likes.filter((id) => id !== userId)
      : [];
    await requestRows<unknown>(
      service,
      "PATCH",
      `posts?post_id=eq.${encodeURIComponent(row.post_id)}`,
      { likes },
    );
  }
}

async function deleteAuthUser(
  service: SupabaseService,
  userId: string,
): Promise<void> {
  const response = await fetch(
    `${service.url}/auth/v1/admin/users/${encodeURIComponent(userId)}`,
    {
      method: "DELETE",
      headers: serviceHeaders(service),
      body: JSON.stringify({ should_soft_delete: true }),
    },
  );
  if (!response.ok) {
    throw new Error(
      `Supabase auth delete failed with HTTP ${response.status}: ${
        await response.text()
      }`,
    );
  }
}

async function removeKnownMaskBundle(
  service: SupabaseService,
  mask: MaskRow,
): Promise<void> {
  const prefix = ensureTrailingSlash(mask.bundle_storage_prefix);
  const paths = maskBundleFiles.map((file) => `${prefix}${file}`);
  if (
    mask.source_image_storage_path &&
    !paths.includes(mask.source_image_storage_path)
  ) {
    paths.push(mask.source_image_storage_path);
  }
  await removeStorageObjects(service, maskBundleBucket, paths);
}

function postMediaPaths(posts: PostRow[]): string[] {
  const paths = new Set<string>();
  for (const post of posts) {
    const imagePath = storagePathFromPublicUrl(post.image_url, postBucket);
    const thumbnailPath = storagePathFromPublicUrl(
      post.post_thumbnail_url,
      postBucket,
    );
    if (imagePath) paths.add(imagePath);
    if (thumbnailPath) paths.add(thumbnailPath);
  }
  return [...paths];
}

function storagePathFromPublicUrl(url: string, bucket: string): string | null {
  if (!url) return null;
  try {
    const segments = new URL(url).pathname.split("/").filter(Boolean);
    const objectIndex = segments.indexOf("object");
    const bucketIndex = objectIndex + 2;
    if (objectIndex < 0 || segments[bucketIndex] !== bucket) {
      return null;
    }
    return segments.slice(bucketIndex + 1).join("/");
  } catch {
    return null;
  }
}

async function deleteStoragePrefix(
  service: SupabaseService,
  bucket: string,
  prefix: string,
): Promise<void> {
  const paths = await listStoragePaths(service, bucket, trimSlashes(prefix));
  await removeStorageObjects(service, bucket, paths);
}

async function listStoragePaths(
  service: SupabaseService,
  bucket: string,
  prefix: string,
): Promise<string[]> {
  const paths: string[] = [];
  let offset = 0;
  while (true) {
    const rows = await storageRequest<StorageFileRow[]>(
      service,
      "POST",
      `object/list/${bucket}`,
      {
        prefix,
        limit: 100,
        offset,
        sortBy: { column: "name", order: "asc" },
      },
    );
    if (rows.length === 0) break;
    for (const row of rows) {
      const objectPath = `${prefix}/${row.name}`;
      if (row.metadata == null) {
        paths.push(...await listStoragePaths(service, bucket, objectPath));
      } else {
        paths.push(objectPath);
      }
    }
    offset += rows.length;
    if (rows.length < 100) break;
  }
  return paths;
}

async function removeStorageObjects(
  service: SupabaseService,
  bucket: string,
  paths: string[],
): Promise<void> {
  const uniquePaths = [...new Set(paths.filter(Boolean))];
  for (let i = 0; i < uniquePaths.length; i += 100) {
    await storageRequest<unknown>(
      service,
      "DELETE",
      `object/${bucket}`,
      { prefixes: uniquePaths.slice(i, i + 100) },
    );
  }
}

async function selectSingle<T>(
  service: SupabaseService,
  table: string,
  query: string,
): Promise<T | null> {
  const rows = await requestRows<T>(service, "GET", `${table}?${query}&limit=1`);
  return rows[0] ?? null;
}

async function requestRows<T>(
  service: SupabaseService,
  method: string,
  path: string,
  body?: Record<string, unknown>,
): Promise<T[]> {
  const response = await fetch(`${service.url}/rest/v1/${path}`, {
    method,
    headers: serviceHeaders(service),
    body: body == null ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  if (!response.ok) {
    throw new Error(
      `Supabase request failed with HTTP ${response.status}: ${text}`,
    );
  }
  if (!text) return [];
  const parsed = JSON.parse(text);
  return Array.isArray(parsed) ? parsed as T[] : [parsed as T];
}

async function storageRequest<T>(
  service: SupabaseService,
  method: string,
  path: string,
  body?: Record<string, unknown>,
): Promise<T> {
  const response = await fetch(`${service.url}/storage/v1/${path}`, {
    method,
    headers: serviceHeaders(service),
    body: body == null ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  if (!response.ok) {
    throw new Error(
      `Supabase storage request failed with HTTP ${response.status}: ${text}`,
    );
  }
  return (text ? JSON.parse(text) : []) as T;
}

function serviceHeaders(service: SupabaseService): Record<string, string> {
  return {
    apikey: service.key,
    Authorization: `Bearer ${service.key}`,
    "Content-Type": "application/json",
  };
}

function serviceConfig():
  | { ok: true; value: SupabaseService }
  | { ok: false; response: Response } {
  const url = Deno.env.get("SUPABASE_URL")?.trim();
  const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")?.trim();
  if (!url || !key) {
    return {
      ok: false,
      response: json(
        { error: { message: "Supabase service role is not configured." } },
        500,
      ),
    };
  }
  return { ok: true, value: { url, key } };
}

function readJwtSubject(authHeader: string): string | null {
  const token = authHeader.replace(/^Bearer\s+/i, "").trim();
  const parts = token.split(".");
  if (parts.length < 2) return null;
  try {
    const payload = JSON.parse(
      new TextDecoder().decode(base64UrlToBytes(parts[1])),
    );
    const subject = payload?.sub;
    return typeof subject === "string" && subject ? subject : null;
  } catch {
    return null;
  }
}

function base64UrlToBytes(input: string): Uint8Array {
  let base64 = input.replace(/-/g, "+").replace(/_/g, "/");
  while (base64.length % 4 !== 0) base64 += "=";
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

function json(body: Record<string, unknown>, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      ...corsHeaders,
      "Content-Type": "application/json",
    },
  });
}

function stringValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function ensureTrailingSlash(value: string): string {
  return value.endsWith("/") ? value : `${value}/`;
}

function trimSlashes(value: string): string {
  return value.replace(/^\/+|\/+$/g, "");
}

function errorMessage(error: unknown): string | null {
  return error instanceof Error ? error.message : null;
}
