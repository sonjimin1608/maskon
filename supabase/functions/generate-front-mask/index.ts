declare const EdgeRuntime: {
  waitUntil(promise: Promise<unknown>): void;
};

type JobStatus = "queued" | "running" | "succeeded" | "failed";

type JobRow = {
  job_id: string;
  user_id: string;
  identity_id: string | null;
  identity_handle: string | null;
  client_request_id: string;
  status: JobStatus;
  prompt: string;
  model: string;
  quality: string;
  image_size: string;
  output_format: string;
  image_storage_path: string;
  error_message: string;
  upstream_status: number | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
};

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers":
    "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

const openAiImagesUrl = "https://api.openai.com/v1/images/generations";
const defaultModel = "gpt-image-2";
const defaultQuality = "medium";
const defaultSize = "1024x1024";
const defaultOutputFormat = "png";
const jobTable = "front_mask_generation_jobs";
const outputBucket = "mask-bundles";

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  if (req.method !== "POST") {
    return json({ error: { message: "Method not allowed." } }, 405);
  }

  const authHeader = req.headers.get("Authorization") ?? "";
  const userId = readJwtSubject(authHeader);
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

  const action = stringValue(input.action) || "start";
  if (action === "start") {
    return startJob(input, userId, service.value);
  }
  if (action === "status") {
    return readJobStatus(input, userId, service.value);
  }
  if (action === "latest") {
    return readLatestJob(input, userId, service.value);
  }

  return json({ error: { message: "Unknown action." } }, 400);
});

async function startJob(
  input: Record<string, unknown>,
  userId: string,
  service: SupabaseService,
): Promise<Response> {
  const apiKey = Deno.env.get("GPT_IMAGE_API_KEY")?.trim();
  if (!apiKey) {
    return json(
      { error: { message: "GPT_IMAGE_API_KEY is not configured." } },
      500,
    );
  }

  const prompt = stringValue(input.prompt).trim();
  if (!prompt) {
    return json({ error: { message: "Prompt is required." } }, 400);
  }

  const clientRequestId =
    stringValue(input.client_request_id).trim() || crypto.randomUUID();
  const identityId = nullableString(input.identity_id);
  const identityHandle = nullableString(input.identity_handle);
  const payload = {
    model: stringValue(input.model) || defaultModel,
    prompt,
    n: positiveIntValue(input.n) ?? 1,
    size: stringValue(input.size) || defaultSize,
    quality: stringValue(input.quality) || defaultQuality,
    output_format: stringValue(input.output_format) || defaultOutputFormat,
  };

  const existing = await selectSingleJob(
    service,
    `user_id=eq.${encodeURIComponent(userId)}&client_request_id=eq.${
      encodeURIComponent(clientRequestId)
    }`,
  );
  if (existing) {
    return json(jobResponse(existing), 202);
  }

  let inserted: JobRow;
  try {
    inserted = await insertJob(service, {
      user_id: userId,
      identity_id: identityId,
      identity_handle: identityHandle,
      client_request_id: clientRequestId,
      status: "queued",
      prompt,
      model: payload.model,
      quality: payload.quality,
      image_size: payload.size,
      output_format: payload.output_format,
    });
  } catch (error) {
    const racedJob = await selectSingleJob(
      service,
      `user_id=eq.${encodeURIComponent(userId)}&client_request_id=eq.${
        encodeURIComponent(clientRequestId)
      }`,
    );
    if (racedJob) return json(jobResponse(racedJob), 202);
    throw error;
  }

  EdgeRuntime.waitUntil(processJob(inserted, payload, apiKey, service));
  return json(jobResponse(inserted), 202);
}

async function readJobStatus(
  input: Record<string, unknown>,
  userId: string,
  service: SupabaseService,
): Promise<Response> {
  const jobId = stringValue(input.job_id).trim();
  if (!jobId) {
    return json({ error: { message: "job_id is required." } }, 400);
  }

  const job = await selectSingleJob(
    service,
    `job_id=eq.${encodeURIComponent(jobId)}&user_id=eq.${
      encodeURIComponent(userId)
    }`,
  );
  if (!job) {
    return json({ error: { message: "Job not found." } }, 404);
  }
  return json(jobResponse(job), 200);
}

async function readLatestJob(
  input: Record<string, unknown>,
  userId: string,
  service: SupabaseService,
): Promise<Response> {
  const identityId = nullableString(input.identity_id);
  const identityFilter = identityId == null
    ? "identity_id=is.null"
    : `identity_id=eq.${encodeURIComponent(identityId)}`;
  const rows = await requestRows<JobRow>(
    service,
    "GET",
    `${jobTable}?user_id=eq.${encodeURIComponent(userId)}&${identityFilter}` +
      "&status=in.(queued,running,succeeded)&order=created_at.desc&limit=1",
  );
  if (rows.length === 0) {
    return json({ status: "none" }, 200);
  }
  return json(jobResponse(rows[0]), 200);
}

async function processJob(
  job: JobRow,
  payload: Record<string, unknown>,
  apiKey: string,
  service: SupabaseService,
): Promise<void> {
  try {
    await updateJob(service, job.job_id, {
      status: "running",
      started_at: new Date().toISOString(),
      error_message: "",
    });

    const upstream = await fetch(openAiImagesUrl, {
      method: "POST",
      headers: {
        "Authorization": `Bearer ${apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
    const responseText = await upstream.text();
    if (!upstream.ok) {
      await updateJob(service, job.job_id, {
        status: "failed",
        upstream_status: upstream.status,
        error_message: extractErrorMessage(responseText) ??
          `OpenAI image generation failed with HTTP ${upstream.status}.`,
        completed_at: new Date().toISOString(),
      });
      return;
    }

    const imageBytes = extractImageBytes(JSON.parse(responseText));
    const storagePath =
      `${job.user_id}/front-mask-jobs/${job.job_id}.${job.output_format}`;
    await uploadObject(
      service,
      outputBucket,
      storagePath,
      imageBytes,
      mimeTypeFor(job.output_format),
    );
    await updateJob(service, job.job_id, {
      status: "succeeded",
      upstream_status: upstream.status,
      image_storage_path: storagePath,
      completed_at: new Date().toISOString(),
    });
  } catch (error) {
    await updateJob(service, job.job_id, {
      status: "failed",
      error_message: error instanceof Error ? error.message : String(error),
      completed_at: new Date().toISOString(),
    });
  }
}

function jobResponse(job: JobRow): Record<string, unknown> {
  const response: Record<string, unknown> = {
    jobId: job.job_id,
    job_id: job.job_id,
    status: job.status,
    clientRequestId: job.client_request_id,
    client_request_id: job.client_request_id,
    prompt: job.prompt,
    model: job.model,
    quality: job.quality,
    size: job.image_size,
    output_format: job.output_format,
  };
  if (job.error_message) {
    response.error = { message: job.error_message, status: job.upstream_status };
  }
  if (job.status === "succeeded") {
    response.result = {
      imageStoragePath: job.image_storage_path,
      image_storage_path: job.image_storage_path,
      output_format: job.output_format,
    };
  }
  return response;
}

type SupabaseService = {
  url: string;
  key: string;
};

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

async function insertJob(
  service: SupabaseService,
  body: Record<string, unknown>,
): Promise<JobRow> {
  const rows = await requestRows<JobRow>(
    service,
    "POST",
    `${jobTable}?select=*`,
    body,
    { Prefer: "return=representation" },
  );
  if (rows.length === 0) {
    throw new Error("Job insert returned no row.");
  }
  return rows[0];
}

async function selectSingleJob(
  service: SupabaseService,
  query: string,
): Promise<JobRow | null> {
  const rows = await requestRows<JobRow>(
    service,
    "GET",
    `${jobTable}?${query}&select=*&limit=1`,
  );
  return rows[0] ?? null;
}

async function updateJob(
  service: SupabaseService,
  jobId: string,
  body: Record<string, unknown>,
): Promise<void> {
  await requestRows<JobRow>(
    service,
    "PATCH",
    `${jobTable}?job_id=eq.${encodeURIComponent(jobId)}`,
    body,
  );
}

async function requestRows<T>(
  service: SupabaseService,
  method: string,
  path: string,
  body?: Record<string, unknown>,
  extraHeaders: Record<string, string> = {},
): Promise<T[]> {
  const response = await fetch(`${service.url}/rest/v1/${path}`, {
    method,
    headers: {
      apikey: service.key,
      Authorization: `Bearer ${service.key}`,
      "Content-Type": "application/json",
      ...extraHeaders,
    },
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

async function uploadObject(
  service: SupabaseService,
  bucket: string,
  objectPath: string,
  bytes: Uint8Array,
  contentType: string,
): Promise<void> {
  const encodedPath = objectPath.split("/").map(encodeURIComponent).join("/");
  const response = await fetch(
    `${service.url}/storage/v1/object/${bucket}/${encodedPath}`,
    {
      method: "PUT",
      headers: {
        apikey: service.key,
        Authorization: `Bearer ${service.key}`,
        "Content-Type": contentType,
        "x-upsert": "true",
      },
      body: bytes,
    },
  );
  if (!response.ok) {
    throw new Error(
      `Storage upload failed with HTTP ${response.status}: ${
        await response.text()
      }`,
    );
  }
}

function extractImageBytes(raw: unknown): Uint8Array {
  if (!isObject(raw)) {
    throw new Error("OpenAI response is not a JSON object.");
  }

  const data = raw.data;
  if (Array.isArray(data)) {
    for (const item of data) {
      if (!isObject(item)) continue;
      const b64 = stringValue(item.b64_json);
      if (b64) return decodeBase64(b64);
    }
  }
  throw new Error("OpenAI response did not include image bytes.");
}

function extractErrorMessage(responseText: string): string | null {
  try {
    const parsed = JSON.parse(responseText);
    if (isObject(parsed)) {
      const error = parsed.error;
      if (isObject(error)) {
        const message = stringValue(error.message);
        if (message) return message;
      }
      const message = stringValue(parsed.message);
      if (message) return message;
    }
  } catch {
    // Fall through to plain text handling.
  }
  return responseText.trim() || null;
}

function decodeBase64(value: string): Uint8Array {
  return Uint8Array.from(atob(value), (char) => char.charCodeAt(0));
}

function mimeTypeFor(format: string): string {
  if (format === "jpg" || format === "jpeg") return "image/jpeg";
  return "image/png";
}

function json(body: Record<string, unknown>, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders, "Content-Type": "application/json" },
  });
}

function readJwtSubject(authHeader: string): string | null {
  const match = authHeader.match(/^Bearer\s+(.+)$/i);
  if (!match) return null;
  const parts = match[1].split(".");
  if (parts.length < 2) return null;
  try {
    const payload = JSON.parse(
      new TextDecoder().decode(decodeBase64Url(parts[1])),
    );
    return isObject(payload) ? nullableString(payload.sub) : null;
  } catch {
    return null;
  }
}

function decodeBase64Url(value: string): Uint8Array {
  const padded = value.replace(/-/g, "+").replace(/_/g, "/").padEnd(
    Math.ceil(value.length / 4) * 4,
    "=",
  );
  return decodeBase64(padded);
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function stringValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function nullableString(value: unknown): string | null {
  const text = stringValue(value).trim();
  return text.length === 0 ? null : text;
}

function positiveIntValue(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isInteger(value) || value < 1) {
    return null;
  }
  return value;
}
