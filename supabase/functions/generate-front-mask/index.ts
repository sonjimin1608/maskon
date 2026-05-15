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

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  if (req.method !== "POST") {
    return json({ error: { message: "Method not allowed." } }, 405);
  }

  const apiKey = Deno.env.get("GPT_IMAGE_API_KEY")?.trim();
  if (!apiKey) {
    return json(
      { error: { message: "GPT_IMAGE_API_KEY is not configured." } },
      500,
    );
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

  const prompt = stringValue(input.prompt).trim();
  if (!prompt) {
    return json({ error: { message: "Prompt is required." } }, 400);
  }

  const payload = {
    model: stringValue(input.model) || defaultModel,
    prompt,
    n: positiveIntValue(input.n) ?? 1,
    size: stringValue(input.size) || defaultSize,
    quality: stringValue(input.quality) || defaultQuality,
    output_format: stringValue(input.output_format) || defaultOutputFormat,
  };

  try {
    const upstream = await fetch(openAiImagesUrl, {
      method: "POST",
      headers: {
        "Authorization": `Bearer ${apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
    const responseText = await upstream.text();
    return new Response(responseText, {
      status: upstream.status,
      headers: {
        ...corsHeaders,
        "Content-Type":
          upstream.headers.get("Content-Type") ?? "application/json",
      },
    });
  } catch {
    return json(
      { error: { message: "Image generation request failed." } },
      502,
    );
  }
});

function json(body: Record<string, unknown>, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders, "Content-Type": "application/json" },
  });
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function stringValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function positiveIntValue(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isInteger(value) || value < 1) {
    return null;
  }
  return value;
}
