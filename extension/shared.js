// One place for talking to the company's Privacy Gateway. Nothing else is ever called.
// Used by the background worker, the popup and the settings page.

export const DEFAULTS = { gateway: "http://localhost:8000", key: "" };
/** Longer than this, text goes to the gateway as a document (page by page) instead of one request. */
const ONE_REQUEST = 45000;
const LOCAL = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?\/?$/;

export async function getSettings() {
  const s = await chrome.storage.local.get(["gateway", "key"]);
  return { gateway: (s.gateway || DEFAULTS.gateway).replace(/\/$/, ""), key: s.key || "" };
}

/** Protect automatically when the user presses Send in an AI chat (on unless switched off). */
export async function getAutoProtect() {
  const { autoProtect } = await chrome.storage.local.get("autoProtect");
  return autoProtect !== false;
}

export async function setAutoProtect(on) {
  await chrome.storage.local.set({ autoProtect: Boolean(on) });
}

export async function saveSettings(gateway, key) {
  await chrome.storage.local.set({ gateway: (gateway || DEFAULTS.gateway).trim().replace(/\/$/, ""), key: (key || "").trim() });
  await chrome.storage.session.remove("demoKey");
}

/** On a local demo gateway with no key set, sign in with the demo key the gateway hands to localhost only. */
async function accessKey(settings) {
  if (settings.key) return settings.key;
  if (!LOCAL.test(settings.gateway)) return "";
  const { demoKey } = await chrome.storage.session.get("demoKey");
  if (demoKey) return demoKey;
  try {
    const r = await fetch(settings.gateway + "/demo/session");
    if (!r.ok) return "";
    const k = (await r.json()).officer || "";
    if (k) await chrome.storage.session.set({ demoKey: k });
    return k;
  } catch {
    return "";
  }
}

export class GatewayError extends Error {}

async function send(path, body) {
  const settings = await getSettings();
  const key = await accessKey(settings);
  const form = body instanceof FormData;
  const headers = form || !body ? {} : { "Content-Type": "application/json" };
  if (key) headers["X-API-Key"] = key;
  try {
    return await fetch(settings.gateway + path, { method: body ? "POST" : "GET", headers, body: form ? body : body ? JSON.stringify(body) : undefined });
  } catch {
    throw new GatewayError("The Privacy Gateway is not reachable. Check that it is running, or the address in Settings.");
  }
}

async function call(path, body) {
  const res = await send(path, body);
  const data = await res.json().catch(() => ({}));
  if (res.status === 403) throw new GatewayError("Putting details back needs an access key with permission. Add it in Settings.");
  if (!res.ok || data.error) throw new GatewayError(data.error?.message || `The gateway answered ${res.status}.`);
  return data;
}

export async function status() {
  try {
    await call("/health");
    return true;
  } catch {
    return false;
  }
}

/** Hide personal details. Nothing goes to any AI: only the gateway sees the text.
 *  `chat` names one conversation (a tab on one site): every message in it shares one numbering, so
 *  [NAME_1] is the same person in the first message and the tenth, and the answer goes back in one go. */
export async function mask(text, chat) {
  const convos = chat ? (await chrome.storage.session.get("convos")).convos || {} : {};
  const r = await call("/v2/analyse", { text, task: "redact_only", ...(chat ? { conversation: convos[chat] || "new" } : {}) });
  if (chat) await chrome.storage.session.set({ convos: { ...convos, [chat]: r.request_id } });
  await remember(r.request_id);
  return { requestId: r.request_id, masked: r.masked_text, count: r.placeholders ?? 0, warn: (r.leftovers || []).length > 0 };
}

/** The conversation a chat page belongs to: one per tab and site. */
export function chatKey(tabId, url) {
  try {
    return `${tabId}|${new URL(url).origin}`;
  } catch {
    return undefined;
  }
}

/** Forget a closed tab's conversations. */
export async function forgetTab(tabId) {
  const { convos = {} } = await chrome.storage.session.get("convos");
  const keep = Object.fromEntries(Object.entries(convos).filter(([k]) => !k.startsWith(`${tabId}|`)));
  await chrome.storage.session.set({ convos: keep });
}

/** Hide personal details in a file (PDF, Word, Excel, CSV, text). Read in memory by the gateway, never stored. */
export async function maskFile(file) {
  const fd = new FormData();
  fd.append("file", file, file.name);
  const r = await call("/v2/documents", fd);
  await remember(r.request_id);
  const pages = r.pages || [];
  return {
    requestId: r.request_id,
    name: r.name,
    pages: pages.length,
    count: Object.values(r.types || {}).reduce((a, b) => a + b, 0),
    masked: pages.map((p) => (pages.length > 1 ? `--- ${p.label} ---\n${p.masked_text}` : p.masked_text)).join("\n\n"),
    warn: (r.leftovers || []).length > 0,
  };
}

/** Any length of text: one request when it fits, otherwise as a document. */
export async function maskAny(text) {
  if (text.length <= ONE_REQUEST) return mask(text);
  return maskFile(new File([text], "page.txt", { type: "text/plain" }));
}

/** The safe copy of a protected file, as Word or text. */
export async function safeCopy(requestId, format) {
  const res = await send(`/v2/documents/${requestId}/download?format=${format}`);
  if (!res.ok) throw new GatewayError("The safe copy has expired. Upload the file again.");
  return res.blob();
}

/** The text of the page the user is looking at: their selection if there is one, else the main part of the
 *  page (an open email, an article), else the whole page. Read only when the user asks for it. */
export async function pageText(tabId) {
  let r;
  try {
    [r] = await chrome.scripting.executeScript({
      target: { tabId },
      func: () => {
        const sel = String(getSelection() || "").trim();
        if (sel.length > 20) return { text: sel, from: "selection" };
        const main = document.querySelector("main, [role=main], article");
        const text = ((main && main.innerText.trim().length > 200 ? main : document.body).innerText || "").trim();
        return { text, from: "page", title: document.title };
      },
    });
  } catch {
    throw new GatewayError("This page cannot be read by extensions (for example the browser's own pages).");
  }
  const out = r?.result || { text: "" };
  if (!out.text) throw new GatewayError("There is no text on this page to protect.");
  return out;
}

/** Put the real details back. Tries the most recent protected texts, newest first, and keeps the best match. */
export async function restore(text) {
  const { recent = [] } = await chrome.storage.session.get("recent");
  if (recent.length === 0) throw new GatewayError("Nothing was protected in this browser session yet, so there is nothing to put back.");
  let best = null;
  for (const id of recent.slice(0, 10)) {
    let r;
    try {
      r = await call("/restore", { request_id: id, text });
    } catch (e) {
      if (String(e.message).includes("permission")) throw e;
      continue;
    }
    const score = (r.restored?.length || 0) - (r.unrestored?.length || 0) - (r.invented?.length || 0);
    if (!best || score > best.score) best = { score, text: r.restored_text, restored: r.restored?.length || 0, flagged: (r.invented?.length || 0) + (r.ambiguous?.length || 0) };
    if ((r.restored?.length || 0) > 0 && !(r.unrestored?.length || r.invented?.length)) break;
  }
  if (!best || best.restored === 0) throw new GatewayError("No placeholders from your protected texts were found in this answer.");
  return best;
}

async function remember(id) {
  const { recent = [] } = await chrome.storage.session.get("recent");
  await chrome.storage.session.set({ recent: [id, ...recent.filter((x) => x !== id)].slice(0, 20) });
}

// ---- protect on any chat site ------------------------------------------------------------------
/** Sites protected from the start (manifest content_scripts). */
export const BUILT_IN = ["chatgpt.com", "chat.openai.com", "gemini.google.com", "copilot.microsoft.com", "claude.ai"];

/** Whether the page in this tab is protected: built in, added by the user, or neither (or not a web page). */
export async function siteState(tab) {
  let url;
  try {
    url = new URL(tab?.url || "");
  } catch {
    return { kind: "none" };
  }
  if (!/^https?:$/.test(url.protocol)) return { kind: "none" };
  const host = url.hostname;
  if (BUILT_IN.includes(host)) return { kind: "builtin", host };
  const { sites = [] } = await chrome.storage.local.get("sites");
  return { kind: sites.includes(host) ? "added" : "off", host, origin: url.origin };
}

/** Turn protection on for one more site: the browser asks the person once, for that site only. Then the
 *  same in-page script as on ChatGPT runs there (Protect button, protect on Send), now and on every visit. */
export async function protectSite(tab) {
  const st = await siteState(tab);
  if (st.kind !== "off") return st;
  const pattern = `${st.origin}/*`;
  const ok = await chrome.permissions.request({ origins: [pattern] });
  if (!ok) throw new GatewayError("The browser did not allow it. Nothing was changed.");
  const id = `site-${st.host}`;
  const existing = await chrome.scripting.getRegisteredContentScripts({ ids: [id] });
  if (!existing.length) {
    await chrome.scripting.registerContentScripts([{ id, matches: [pattern], js: ["content.js"], runAt: "document_idle", persistAcrossSessions: true }]);
  }
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["content.js"] });
  const { sites = [] } = await chrome.storage.local.get("sites");
  await chrome.storage.local.set({ sites: [...new Set([...sites, st.host])] });
  return { ...st, kind: "added" };
}

/** Stop protecting a site that was added (built-in sites stay). */
export async function unprotectSite(tab) {
  const st = await siteState(tab);
  if (st.kind !== "added") return st;
  await chrome.scripting.unregisterContentScripts({ ids: [`site-${st.host}`] }).catch(() => undefined);
  await chrome.permissions.remove({ origins: [`${st.origin}/*`] }).catch(() => undefined);
  const { sites = [] } = await chrome.storage.local.get("sites");
  await chrome.storage.local.set({ sites: sites.filter((x) => x !== st.host) });
  return { ...st, kind: "off" };
}
