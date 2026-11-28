"use strict";

const $ = (id) => document.getElementById(id);
const TOKEN_KEY = "deepdict-token";
const DECK = "Deutsch::Deepdict";

const STATUS_TEXT = {
  saved: ["已保存", true],
  duplicate: ["已在单词本", false],
  sentence: ["句子，不保存", false],
  empty: ["", false],
};

let exportText = null; // prefetched so the share sheet opens straight from the tap

// ---------- token ----------
function getToken() {
  try { return localStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; }
}
function setToken(t) {
  try { localStorage.setItem(TOKEN_KEY, t); } catch { /* private mode */ }
  memToken = t;
}
let memToken = getToken();

function askToken() {
  $("token").value = memToken;
  $("settings").showModal();
}

$("settings-btn").addEventListener("click", askToken);
$("settings-cancel").addEventListener("click", () => $("settings").close());
$("settings-form").addEventListener("submit", () => {
  setToken($("token").value.trim());
  refreshList();
});

// ---------- api ----------
async function api(path, options = {}) {
  if (!memToken) {
    askToken();
    throw new Error("请先设置访问口令");
  }
  const res = await fetch(path, {
    ...options,
    headers: {
      Authorization: `Bearer ${memToken}`,
      ...(options.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  if (res.status === 401) {
    askToken();
    throw new Error("访问口令错误");
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.error || `请求失败 (${res.status})`);
  }
  return res;
}

function showError(msg) {
  $("error").textContent = msg;
  $("error").hidden = !msg;
}

// ---------- lookup ----------
async function lookup(text) {
  text = text.replace(/﻿/g, "").trim();
  if (!text) return;
  showError("");
  $("go").disabled = true;
  $("result").hidden = false;
  $("result").classList.add("loading");
  $("result-query").textContent = text;
  $("result-status").textContent = "";
  $("result-text").textContent = "查询中…";
  $("ankimobile-btn").hidden = true;

  try {
    const res = await api("/api/lookup", {
      method: "POST",
      body: JSON.stringify({ text }),
    });
    const data = await res.json();
    $("result-text").textContent = data.result;
    const [label, ok] = STATUS_TEXT[data.status] || ["", false];
    $("result-status").textContent = label;
    $("result-status").classList.toggle("ok", ok);
    setAnkiMobileLink(data.front, data.back);
    if (data.status === "saved") refreshList();
  } catch (e) {
    $("result").hidden = true;
    showError(e.message);
  } finally {
    $("result").classList.remove("loading");
    $("go").disabled = false;
    $("query").select();
  }
}

function setAnkiMobileLink(front, back) {
  if (!back) return;
  const params = new URLSearchParams({
    type: "Basic",
    deck: DECK,
    fldFront: front,
    fldBack: back,
    tags: "deepdict",
  });
  // AnkiMobile expects %20, not +, for spaces.
  $("ankimobile-btn").href = "anki://x-callback-url/addnote?" + params.toString().replace(/\+/g, "%20");
  $("ankimobile-btn").hidden = false;
}

$("search").addEventListener("submit", (e) => {
  e.preventDefault();
  lookup($("query").value);
});

$("copy-btn").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("result-text").textContent);
    $("copy-btn").textContent = "已复制";
    setTimeout(() => ($("copy-btn").textContent = "复制"), 1200);
  } catch {
    showError("无法访问剪贴板");
  }
});

// ---------- word list ----------
function renderList(entries) {
  const list = $("list");
  list.replaceChildren();
  // Newest first.
  for (const e of [...entries].reverse()) {
    const li = document.createElement("li");
    const entry = document.createElement("div");
    entry.className = "entry";
    const front = document.createElement("div");
    front.className = "front";
    front.textContent = e.front;
    const back = document.createElement("div");
    back.className = "back";
    // back is stored with <br> for Anki; render as text lines, never as HTML.
    e.back.split("<br>").forEach((line, i) => {
      if (i) back.append(document.createElement("br"));
      back.append(line);
    });
    entry.append(front, back);

    const del = document.createElement("button");
    del.className = "del";
    del.type = "button";
    del.textContent = "×";
    del.setAttribute("aria-label", `删除 ${e.front}`);
    del.addEventListener("click", () => removeEntry(e.front));

    li.append(entry, del);
    list.append(li);
  }
  $("count").textContent = entries.length ? `(${entries.length})` : "";
  $("empty").hidden = entries.length > 0;
}

async function refreshList() {
  try {
    const res = await api("/api/entries");
    const entries = await res.json();
    renderList(entries);
    exportText = null;
    $("export-btn").disabled = entries.length === 0;
    if (entries.length) prefetchExport();
  } catch (e) {
    showError(e.message);
  }
}

async function prefetchExport() {
  try {
    exportText = await (await api("/api/export")).text();
  } catch {
    exportText = null;
  }
}

async function removeEntry(front) {
  if (!confirm(`从单词本删除「${front}」？`)) return;
  try {
    const res = await api("/api/entries", {
      method: "DELETE",
      body: JSON.stringify({ front }),
    });
    renderList(await res.json());
    prefetchExport();
  } catch (e) {
    showError(e.message);
  }
}

// ---------- export ----------
$("export-btn").addEventListener("click", async () => {
  showError("");
  try {
    const text = exportText ?? (await (await api("/api/export")).text());
    const file = new File([text], "deepdict.txt", { type: "text/plain" });
    if (navigator.canShare?.({ files: [file] })) {
      try {
        await navigator.share({ files: [file] });
        return;
      } catch (e) {
        if (e.name === "AbortError") return; // user closed the share sheet
        // Otherwise fall through to a plain download.
      }
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(file);
    a.download = "deepdict.txt";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  } catch (e) {
    showError(e.message);
  }
});

// ---------- start ----------
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}

// ?q=Haus looks the word up right away (handy for iOS Shortcuts / share sheet).
const initial = new URLSearchParams(location.search).get("q");
if (initial) {
  history.replaceState(null, "", location.pathname);
  $("query").value = initial;
}

if (memToken) {
  refreshList();
  if (initial) lookup(initial);
} else {
  askToken();
}
