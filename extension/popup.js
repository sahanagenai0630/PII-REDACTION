// Mask -> paste into any AI -> paste the answer back -> restore. Only the configured gateway is called.
const $ = (id) => document.getElementById(id);
let settings = { gateway: "http://localhost:8000", key: "" };
let requestId = null;

function showError(msg) {
  $("error").textContent = msg;
  $("error").hidden = !msg;
}

async function call(path, body, withKey = false) {
  const headers = { "Content-Type": "application/json" };
  if (withKey && settings.key) headers["X-API-Key"] = settings.key;
  const res = await fetch(settings.gateway.replace(/\/$/, "") + path, {
    method: body ? "POST" : "GET",
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.error) throw new Error(data.error?.message || `the gateway answered ${res.status}`);
  return data;
}

async function init() {
  const stored = await chrome.storage.local.get(["gateway", "key"]);
  settings = { gateway: stored.gateway || settings.gateway, key: stored.key || "" };
  $("gateway").value = settings.gateway;
  $("key").value = settings.key;
  const { pending } = await chrome.storage.session.get("pending");
  if (pending) {
    $("input").value = pending;
    await chrome.storage.session.remove("pending");
  }
  try {
    await call("/health");
    $("status").textContent = "connected";
    $("status").className = "status ok";
  } catch {
    $("status").textContent = "gateway not reachable";
    $("status").className = "status bad";
  }
}

$("mask").addEventListener("click", async () => {
  showError("");
  const text = $("input").value.trim();
  if (!text) return;
  $("mask").disabled = true;
  $("mask").textContent = "Working…";
  try {
    const r = await call("/v2/analyse", { text, task: "redact_only" });
    requestId = r.request_id;
    $("masked").value = r.masked_text;
    $("found").textContent = `· ${r.placeholders} detail(s) hidden`;
    $("step2").hidden = false;
    $("step3").hidden = false;
    const warn = (r.leftovers || []).length;
    if (warn) showError("Something that looks personal may still be visible. Check before pasting.");
  } catch (e) {
    showError(e.message);
  } finally {
    $("mask").disabled = false;
    $("mask").textContent = "Hide personal details";
  }
});

$("copy").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("masked").value);
  $("copy").textContent = "Copied";
  setTimeout(() => ($("copy").textContent = "Copy"), 1500);
});

$("restore").addEventListener("click", async () => {
  showError("");
  if (!requestId) return;
  if (!settings.key) return showError("Putting details back needs an access key with permission (Settings).");
  try {
    const r = await call("/restore", { request_id: requestId, text: $("reply").value }, true);
    $("restored").value = r.restored_text;
    $("restored").hidden = false;
    const n = (r.invented || []).length + (r.ambiguous || []).length;
    $("flags").textContent = n ? `${n} placeholder(s) the AI made up were left as they are.` : "";
  } catch (e) {
    showError(e.message);
  }
});

$("save").addEventListener("click", async () => {
  settings = { gateway: $("gateway").value.trim() || "http://localhost:8000", key: $("key").value.trim() };
  await chrome.storage.local.set(settings);
  await init();
});

init();
