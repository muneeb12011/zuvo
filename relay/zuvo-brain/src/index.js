// Zuvo free brain: one OpenAI-compatible endpoint (POST /v1/chat/completions) in front of free model tiers.
//
// Zuvo calls it like any OpenAI-compatible provider (backend/app/providers.py, ZuvoProvider) with its install id as the
// bearer token. The relay tries each configured upstream in ORDER and fails over on limits and outages, so a new user
// never needs a key. Nothing is stored: no logs of prompts or answers, no database.
//
// Secrets (all optional, set with `wrangler secret put NAME`): GEMINI_KEY, GROQ_KEY, CEREBRAS_KEY, OPENROUTER_KEY.
// Without any, Cloudflare Workers AI answers (binding AI).

const UPSTREAMS = {
  gemini: { url: "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", key: "GEMINI_KEY",
            // Google retires fixed model names for new keys (gemini-2.5-flash 404s since late 2026), so use its
            // "latest" aliases, tried in order: a 404 moves to the next model before the next upstream.
            models: ["gemini-flash-latest", "gemini-flash-lite-latest"], vision: true },
  groq: { url: "https://api.groq.com/openai/v1/chat/completions", key: "GROQ_KEY",
          model: "llama-3.3-70b-versatile", vision: false },
  cerebras: { url: "https://api.cerebras.ai/v1/chat/completions", key: "CEREBRAS_KEY",
              model: "gpt-oss-120b", vision: false },
  openrouter: { url: "https://openrouter.ai/api/v1/chat/completions", key: "OPENROUTER_KEY",
                model: "meta-llama/llama-3.3-70b-instruct:free", vision: false },
};
const WORKERS_AI_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast";
const INSTALL_ID = /^[a-f0-9]{32}$/;

const json = (status, body, extra = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...extra } });
const fail = (status, message, extra) => json(status, { error: { message, type: "zuvo_brain" } }, extra);

// Screenshots only go to an upstream that can see them; the others get a short note instead.
function textOnly(messages) {
  return messages.map((m) => {
    if (!Array.isArray(m.content)) return m;
    const text = m.content.filter((p) => p.type === "text").map((p) => p.text).join("\n");
    const had = m.content.some((p) => p.type === "image_url");
    return { ...m, content: had ? `${text}\n(A screenshot was attached; this model can't see images.)` : text };
  });
}

async function viaHttp(name, up, env, body) {
  let why = "";
  for (const model of up.models || [up.model]) {
    const payload = { ...body, model, messages: up.vision ? body.messages : textOnly(body.messages) };
    const r = await fetch(up.url, {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${env[up.key]}` },
      body: JSON.stringify(payload),
    });
    if (r.ok) {
      const data = await r.json();
      data.model = `${name}/${data.model || model}`;
      return { ok: true, data };
    }
    let detail = "";
    try { detail = (await r.text()).replace(/\s+/g, " ").slice(0, 120); } catch { /* ignore */ }
    why = `${name} ${model} ${r.status} ${detail}`.trim();
    if (r.status !== 404) return { ok: false, status: r.status, why };
  }
  return { ok: false, status: 404, why };
}

async function viaWorkersAi(env, body) {
  const out = await env.AI.run(WORKERS_AI_MODEL, {
    messages: textOnly(body.messages).map((m) => (m.content == null ? { ...m, content: "" } : m)),
    tools: body.tools,
    max_tokens: body.max_tokens || 2048,
  });
  const calls = (out.tool_calls || []).map((c, i) => ({
    id: `call_${Date.now().toString(36)}_${i}`,
    type: "function",
    function: { name: c.name, arguments: typeof c.arguments === "string" ? c.arguments : JSON.stringify(c.arguments || {}) },
  }));
  const message = { role: "assistant", content: out.response || null };
  if (calls.length) message.tool_calls = calls;
  return {
    ok: true,
    data: { id: `zuvo-${Date.now()}`, object: "chat.completion", model: `workers_ai/${WORKERS_AI_MODEL}`,
            choices: [{ index: 0, message, finish_reason: calls.length ? "tool_calls" : "stop" }],
            usage: out.usage || {} },
  };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/health") return json(200, { ok: true });
    if (request.method !== "POST" || url.pathname !== "/v1/chat/completions") return fail(404, "Not found");

    const install = (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "").trim();
    if (!INSTALL_ID.test(install)) return fail(401, "Missing Zuvo install id");
    const ip = request.headers.get("cf-connecting-ip") || "unknown";
    const [a, b] = await Promise.all([env.PER_INSTALL.limit({ key: install }), env.PER_IP.limit({ key: ip })]);
    if (!a.success || !b.success) return fail(429, "Zuvo's free brain is busy for this PC. Try again in a minute.", { "retry-after": "30" });

    if (Number(request.headers.get("content-length") || 0) > Number(env.MAX_BODY_BYTES || 6000000)) {
      return fail(413, "Request too big for Zuvo's free brain");
    }
    let body;
    try {
      body = await request.json();
    } catch {
      return fail(400, "Body must be JSON");
    }
    if (!Array.isArray(body.messages) || !body.messages.length) return fail(400, "messages is required");
    delete body.stream; // one JSON answer, always

    const tried = [];
    for (const name of String(env.ORDER || "").split(",").map((s) => s.trim()).filter(Boolean)) {
      try {
        if (name === "workers_ai") {
          if (!env.AI) continue;
          const r = await viaWorkersAi(env, body);
          return json(200, r.data, tried.length ? { "x-zuvo-skipped": tried.join("; ").slice(0, 300) } : {});
        }
        const up = UPSTREAMS[name];
        if (!up) continue;
        if (!env[up.key]) { tried.push(`${name}: no key`); continue; }
        const r = await viaHttp(name, up, env, body);
        if (r.ok) return json(200, r.data, tried.length ? { "x-zuvo-skipped": tried.join("; ").slice(0, 300) } : {});
        tried.push(r.why);
        // A 400 is usually this upstream's own quirk (a schema it won't take): the next upstream may accept it.
      } catch (e) {
        tried.push(`${name}: ${e && e.message ? e.message : "error"}`);
      }
    }
    return fail(503, `Zuvo's free brain couldn't answer right now (${tried.join(", ") || "no upstream set up"}).`,
                { "retry-after": "60" });
  },
};
