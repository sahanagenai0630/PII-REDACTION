// One place for talking to the company's Privacy Gateway. Nothing else is ever called.
// Used by the background worker, the popup and the settings page.

export const DEFAULTS = { gateway: "http://localhost:8000", key: "" };
const LOCAL = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?\/?$/;

export async function getSettings() {
  const s = await chrome.storage.local.get(["gateway", "key"]);
  return { gateway: (s.gateway || DEFAULTS.gateway).replace(/\/$/, ""), key: s.key || "" };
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

async function call(path, body) {
  const settings = await getSettings();
  const key = await accessKey(settings);
  const headers = { "Content-Type": "application/json" };
  if (key) headers["X-API-Key"] = key;
  let res;
  try {
    res = await fetch(settings.gateway + path, { method: body ? "POST" : "GET", headers, body: body ? JSON.stringify(body) : undefined });
  } catch {
    throw new GatewayError("The Privacy Gateway is not reachable. Check that it is running, or the address in Settings.");
  }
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

/** Hide personal details. Nothing goes to any AI: only the gateway sees the text. */
export async function mask(text) {
  const r = await call("/v2/analyse", { text, task: "redact_only" });
  await remember(r.request_id);
  return { requestId: r.request_id, masked: r.masked_text, count: r.placeholders ?? 0, warn: (r.leftovers || []).length > 0 };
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
