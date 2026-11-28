// Deepdict web: Cloudflare Worker backend.
// Serves the PWA from ./public and exposes a small JSON API under /api/.
// Secrets (set with `wrangler secret put`): DEEPSEEK_API_KEY, APP_TOKEN.

// Keep in sync with SYSTEM in Deepdict.py.
const SYSTEM =
  "德汉词典。德语译中文，中文译德语。纯文本输出，不用任何Markdown符号。" +
  "单词：一行释义，名词加冠词和复数，动词加过去式和过去分词，其他词性不加任何额外信息，最后附一个短例句及中文。" +
  "句子：只输出译文。";

// Keep in sync with ANKI_HEADER in Deepdict.py.
const ANKI_HEADER =
  "#separator:tab\n" +
  "#html:true\n" +
  "#notetype:Basic\n" +
  "#deck:Deutsch::Deepdict\n" +
  "#tags column:3\n";

const ENTRIES_KEY = "entries";
const MAX_QUERY_LENGTH = 500;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/api/")) {
      return env.ASSETS.fetch(request);
    }

    if (!env.APP_TOKEN || !env.DEEPSEEK_API_KEY) {
      return json({ error: "服务器未配置 APP_TOKEN 或 DEEPSEEK_API_KEY" }, 500);
    }
    if (!(await authorized(request, env.APP_TOKEN))) {
      return json({ error: "访问口令错误" }, 401);
    }

    try {
      switch (`${request.method} ${url.pathname}`) {
        case "POST /api/lookup":
          return await lookup(request, env);
        case "GET /api/entries":
          return json(await loadEntries(env));
        case "DELETE /api/entries":
          return await deleteEntry(request, env);
        case "GET /api/export":
          return await exportFile(env);
        default:
          return json({ error: "not found" }, 404);
      }
    } catch (e) {
      return json({ error: e.message || String(e) }, 502);
    }
  },
};

// ---------- auth ----------
async function authorized(request, token) {
  const header = request.headers.get("Authorization") || "";
  const given = header.startsWith("Bearer ") ? header.slice(7) : "";
  // Hash both sides so the comparison is constant-time regardless of length.
  const enc = new TextEncoder();
  const [a, b] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(given)),
    crypto.subtle.digest("SHA-256", enc.encode(token)),
  ]);
  return crypto.subtle.timingSafeEqual(a, b);
}

// ---------- lookup ----------
async function lookup(request, env) {
  const body = await request.json().catch(() => ({}));
  // Strip BOM, same as Deepdict.py.
  const text = String(body.text ?? "").replace(/﻿/g, "").trim();
  if (!text) return json({ error: "查询为空" }, 400);
  if (text.length > MAX_QUERY_LENGTH) {
    return json({ error: `查询太长（最多 ${MAX_QUERY_LENGTH} 字）` }, 400);
  }

  const result = await translate(text, env);
  const front = text.split(/\s+/).join(" ");
  const back = toBack(result);

  let status;
  if (!back) status = "empty";
  else if (isSentence(front)) status = "sentence";
  else {
    const entries = await loadEntries(env);
    if (entries.some((e) => e.front === front)) status = "duplicate";
    else {
      entries.push({ front, back, added: new Date().toISOString() });
      await env.DEEPDICT.put(ENTRIES_KEY, JSON.stringify(entries));
      status = "saved";
    }
  }

  return json({ result, front, back, status });
}

async function translate(text, env) {
  const r = await fetch("https://api.deepseek.com/chat/completions", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.DEEPSEEK_API_KEY}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      model: env.MODEL || "deepseek-flash",
      messages: [
        { role: "system", content: SYSTEM },
        { role: "user", content: text },
      ],
      temperature: 0.3,
    }),
  });
  if (!r.ok) {
    const detail = (await r.text()).slice(0, 300);
    throw new Error(`DeepSeek API 错误 ${r.status}: ${detail}`);
  }
  const data = await r.json();
  return (data.choices?.[0]?.message?.content ?? "").trim();
}

// Same rule as is_sentence() in Deepdict.py.
function isSentence(text) {
  if (/[.!?,;:。！？，；：]/.test(text)) return true;
  if (text.split(/\s+/).filter(Boolean).length > 3) return true;
  if ((text.match(/[一-鿿]/g) || []).length > 8) return true;
  return false;
}

// Same transformation as save_to_anki() in Deepdict.py.
function toBack(result) {
  return result
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean)
    .join("<br>")
    .replace(/\t/g, " ");
}

// ---------- storage ----------
async function loadEntries(env) {
  return (await env.DEEPDICT.get(ENTRIES_KEY, "json")) || [];
}

async function deleteEntry(request, env) {
  const body = await request.json().catch(() => ({}));
  const entries = await loadEntries(env);
  const kept = entries.filter((e) => e.front !== body.front);
  if (kept.length !== entries.length) {
    await env.DEEPDICT.put(ENTRIES_KEY, JSON.stringify(kept));
  }
  return json(kept);
}

// ---------- export ----------
// Quote like Python's csv.writer (QUOTE_MINIMAL), so the file matches the CLI's output.
function csvField(s) {
  return /["\t\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

async function exportFile(env) {
  const entries = await loadEntries(env);
  const rows = entries
    .map((e) => [e.front, e.back, "deepdict"].map(csvField).join("\t") + "\n")
    .join("");
  return new Response(ANKI_HEADER + rows, {
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
      "Content-Disposition": 'attachment; filename="deepdict.txt"',
      "Cache-Control": "no-store",
    },
  });
}

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}
