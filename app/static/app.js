// PII Privacy Filter demo UI — plain JS, no build step.
const $ = (id) => document.getElementById(id);
const FAMILY = {
  NAME: "person", ADDRESS: "person", DOB: "person",
  PAN: "govid", AADHAAR: "govid", DE_TAXID: "govid", FR_NIR: "govid", ES_DNI: "govid",
  IBAN: "finance", CARD: "finance", ACCOUNT_NO: "finance", IFSC: "finance", UPI: "finance", POLICY_NO: "finance", CLAIM_NO: "finance",
  PHONE_IN: "contact", PHONE_EU: "contact", EMAIL: "contact",
};
const SYS = { A: "A · Rules", B: "B · Model", C: "C · Hybrid" };
const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

let samples = [];
let results = null;

async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const j = await r.json();
  if (!r.ok) throw new Error(j.error?.message || j.detail || r.statusText);
  return j;
}

// Offsets are Python code-point indices: slice with Array.from, never String.slice.
function highlight(text, spans) {
  const cps = Array.from(text);
  let out = "", pos = 0;
  for (const s of [...spans].sort((a, b) => a.start - b.start)) {
    if (s.start < pos) continue;
    out += esc(cps.slice(pos, s.start).join(""));
    const fam = FAMILY[s.type] || "person";
    const title = `${s.type} · ${s.source} · ${Math.round((s.score ?? 0) * 100)}%${s.validated === false ? " · checksum failed (masked on shape)" : ""}`;
    out += `<mark class="${fam}" title="${esc(title)}">${esc(cps.slice(s.start, s.end).join(""))}<sub>${esc(s.placeholder)}</sub></mark>`;
    pos = s.end;
  }
  return out + esc(cps.slice(pos).join(""));
}

function placeholders(text, known) {
  return esc(text).replace(/\[([A-Z]+(?:_[A-Z]+)*)_(\d+)\]/g, (m) => `<span class="ph ${known && !known.has(m) ? "bad" : ""}">${m}</span>`);
}

function setText(id, html, empty = false) {
  const el = $(id);
  el.innerHTML = html;
  el.classList.toggle("empty", empty);
}

function renderDetect(res) {
  setText("p-detect", highlight($("input").value, res.spans));
  setText("p-redacted", placeholders(res.redacted_text));
  const seen = new Map();
  for (const s of res.spans) if (!seen.has(s.placeholder)) seen.set(s.placeholder, s);
  $("ent-body").innerHTML = [...seen.values()].map((s) => `<tr>
      <td><span class="ph">${esc(s.placeholder)}</span></td><td>${s.type}</td><td>${esc(s.text)}</td>
      <td>${s.source === "rule" ? "rules" : "model"}</td><td class="num">${Math.round((s.score ?? 0) * 100)}%</td>
      <td>${s.validated === true ? '<span class="pill ok">valid</span>' : s.validated === false ? '<span class="pill err">failed – masked on shape</span>' : "—"}</td></tr>`).join("");
  $("ent-count").textContent = `${res.spans.length} spans · ${seen.size} placeholders · lang ${res.lang} · ${res.latency_ms} ms`;
}

async function compareSystems(text, lang) {
  $("compare").innerHTML = '<span class="muted">comparing A / B / C…</span>';
  const rs = await Promise.all(["A", "B", "C"].map((s) => api("/api/redact", { text, system: s, lang }).catch(() => null)));
  $("compare").innerHTML = rs.map((r, i) => r ? `<span class="pill">${SYS["ABC"[i]]}: ${r.spans.length} spans</span>` : "").join("");
}

async function run(full) {
  const text = $("input").value.trim();
  if (!text) return;
  const sample = samples.find((s) => s.id === $("sample").value);
  const lang = sample && sample.text === $("input").value ? sample.lang : null;
  for (const b of ["btn-run", "btn-redact"]) $(b).disabled = true;
  $("status").textContent = full ? "Redacting, calling LLM, restoring…" : "Detecting…";
  for (const id of ["p-reply", "p-restored"]) setText(id, "—", true);
  $("guard").innerHTML = $("provider").innerHTML = $("restore-info").innerHTML = "";
  try {
    const body = { text: $("input").value, system: $("system").value, lang };
    if (!full) {
      renderDetect(await api("/api/redact", body));
    } else {
      const res = await api("/api/roundtrip", { ...body, task: $("task").value, provider: $("provider").value });
      renderDetect(res);
      if (res.blocked) {
        $("guard").innerHTML = `<span class="pill err">egress guard BLOCKED: ${res.blocked_types.join(", ")}</span>`;
        setText("p-reply", "Not sent: the outgoing prompt still contained personal data.", true);
      } else if (res.llm_error) {
        $("guard").innerHTML = '<span class="pill ok">egress guard passed</span>';
        setText("p-reply", esc(res.llm_error), true);
      } else {
        $("guard").innerHTML = '<span class="pill ok">egress guard passed</span>';
        $("provider").innerHTML = `<span class="pill">${esc(res.provider)}</span>`;
        const known = new Set(res.spans.map((s) => s.placeholder));
        setText("p-reply", placeholders(res.llm_reply, known));
        setText("p-restored", esc(res.restored_text));
        const r = res.restore;
        $("restore-info").innerHTML = `<span class="pill ok">${r.restored.length} restored</span>` +
          (r.invented.length ? ` <span class="pill err">${r.invented.length} invented: ${r.invented.join(" ")}</span>` : "");
      }
    }
    $("status").textContent = "";
    compareSystems(body.text, lang);
  } catch (e) {
    $("status").textContent = "Error: " + e.message;
  } finally {
    for (const b of ["btn-run", "btn-redact"]) $(b).disabled = false;
  }
}

// ---------------------------------------------------------------- evaluation tab
const pct = (x) => (x == null ? "—" : (100 * x).toFixed(1) + "%");
function bar(sys, v, ci) {
  const w = Math.max(0, Math.min(100, 100 * v));
  const ciEl = ci ? `<em class="ci" style="left:${100 * ci[0]}%;width:${Math.max(0.5, 100 * (ci[1] - ci[0]))}%"></em>` : "";
  return `<div class="bar ${sys}" title="95% CI ${ci ? pct(ci[0]) + " – " + pct(ci[1]) : "—"}"><i style="width:${w}%"></i>${ciEl}<span>${pct(v)}</span></div>`;
}

function renderEval() {
  const r = results?.[$("split").value];
  if (!r) {
    $("eval-overall").innerHTML = `<p class="muted">No results for this split yet. Run <code>make eval SPLIT=${$("split").value}</code>.</p>`;
    for (const id of ["eval-types", "eval-langs", "eval-misses"]) $(id).innerHTML = "";
    $("eval-meta").textContent = "";
    return;
  }
  const sy = Object.keys(r.systems);
  $("eval-meta").textContent = `${r.letters} synthetic letters · model ${r.model} (threshold ${r.model_threshold}) · ${r.hardware} · dataset sha256 ${r.dataset_sha256.slice(0, 12)}…`;
  const rows = [
    ["Masked recall (all entities)", "masked_recall", true], ["Must-mask recall", "must_mask_recall", true],
    ["Character recall", "char_recall", true], ["Precision", "precision", true],
    ["Letters with ≥1 leak (lower is better)", "doc_leak_rate", false], ["Hard-case recall", "hard_case_masked_recall", true],
  ];
  $("eval-overall").innerHTML = `<table><thead><tr><th>Metric</th>${sy.map((s) => `<th>${SYS[s]}</th>`).join("")}</tr></thead><tbody>` +
    rows.map(([l, k, isBar]) => `<tr><td>${l}</td>${sy.map((s) => `<td>${isBar ? bar(s, r.systems[s].overall[k], k === "masked_recall" ? r.systems[s].overall.masked_ci : null) : pct(r.systems[s].overall[k])}</td>`).join("")}</tr>`).join("") +
    `<tr><td>Latency per letter (CPU)</td>${sy.map((s) => `<td>${r.systems[s].latency_ms_per_letter.toFixed(0)} ms</td>`).join("")}</tr></tbody></table>`;

  const first = r.systems[sy[0]].by_type;
  $("eval-types").innerHTML = `<div class="legend">${sy.map((s) => `<span class="${s}">${SYS[s]}</span>`).join("")}<span class="muted">bar = masked recall, dark line = 95% bootstrap CI</span></div>` +
    `<table><thead><tr><th>Type</th><th class="num">n</th>${sy.map((s) => `<th>${SYS[s]}</th>`).join("")}<th class="num">Typed recall (C)</th><th class="num">Precision (C)</th></tr></thead><tbody>` +
    Object.keys(first).filter((t) => first[t].n).map((t) => {
      const c = (r.systems.C || r.systems[sy[0]]).by_type[t];
      return `<tr><td>${t}${first[t].low_confidence ? ' <span class="warn" title="fewer than 50 entities">⚠ low n</span>' : ""}</td><td class="num">${first[t].n}</td>` +
        sy.map((s) => `<td>${bar(s, r.systems[s].by_type[t].masked_recall, r.systems[s].by_type[t].masked_ci)}</td>`).join("") +
        `<td class="num">${pct(c.typed_recall)}</td><td class="num">${pct(c.precision)}</td></tr>`;
    }).join("") + "</tbody></table>";

  const langs = r.systems[sy[0]].by_lang;
  const LN = { en: "English", hi: "Hindi", "hi-Latn": "Hinglish", de: "German", fr: "French", es: "Spanish" };
  $("eval-langs").innerHTML = `<table><thead><tr><th>Language</th><th class="num">Letters</th>${sy.map((s) => `<th>${SYS[s]} recall</th><th>${SYS[s]} names</th><th class="num">leak</th>`).join("")}</tr></thead><tbody>` +
    Object.keys(langs).map((l) => `<tr><td>${LN[l] || l}</td><td class="num">${langs[l].docs}</td>` +
      sy.map((s) => { const v = r.systems[s].by_lang[l]; return `<td>${bar(s, v.masked_recall)}</td><td>${bar(s, v.name_recall ?? 0)}</td><td class="num">${pct(v.doc_leak_rate)}</td>`; }).join("") + "</tr>").join("") +
    "</tbody></table>";

  $("eval-misses").innerHTML = sy.map((s) => {
    const ms = r.systems[s].misses.slice(0, 8);
    return `<h4>${SYS[s]}</h4>` + (ms.length ? `<table><tbody>${ms.map((m) => {
      const ctx = esc(m.context).replace(esc(m.value), `<b>${esc(m.value)}</b>`);
      return `<tr><td>${m.type}</td><td>${m.lang}</td><td class="miss">${ctx}</td></tr>`;
    }).join("")}</tbody></table>` : '<p class="muted">no misses</p>');
  }).join("");
}

// ---------------------------------------------------------------- boot
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
  $("tab-demo").hidden = t.dataset.tab !== "demo";
  $("tab-eval").hidden = t.dataset.tab !== "eval";
  if (t.dataset.tab === "eval") renderEval();
}));
$("split").addEventListener("change", renderEval);
$("btn-run").addEventListener("click", () => run(true));
$("btn-redact").addEventListener("click", () => run(false));
$("sample").addEventListener("change", () => { const s = samples.find((x) => x.id === $("sample").value); if (s) $("input").value = s.text; });

(async () => {
  samples = await api("/api/samples");
  $("sample").innerHTML = samples.map((s) => `<option value="${s.id}">${esc(s.title)}</option>`).join("") + '<option value="custom">— paste your own —</option>';
  $("input").value = samples[0].text;
  api("/api/health").then((h) => {
    const p = h.llm_providers;
    for (const opt of $("provider").options) {
      opt.disabled = !p[opt.value];
      if (p[opt.value] && opt.value !== "stub") opt.textContent = opt.textContent.split(" · ")[0] + " · " + p[opt.value];
    }
    $("provider").value = p[h.llm_default] ? h.llm_default : ["local", "gemini", "stub"].find((k) => p[k]);
    $("health").textContent = `detector: ${h.model} · LLM: ${p[$("provider").value]}`;
  }).catch(() => ($("health").textContent = "API offline"));
  results = await api("/api/results").catch(() => null);
})();
