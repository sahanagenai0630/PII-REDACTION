// Inside AI chat sites: a small "Protect" button above the message box hides personal details in what
// you typed, in place, before you press send. The page never talks to the gateway: the background worker does.
(() => {
  if (window.__privacyGateway) return;
  window.__privacyGateway = true;

  const host = document.createElement("div");
  host.style.cssText = "all: initial; position: fixed; z-index: 2147483647; inset: 0 auto auto 0;";
  const root = host.attachShadow({ mode: "closed" });
  root.innerHTML = `
    <style>
      * { box-sizing: border-box; font-family: "Google Sans", system-ui, -apple-system, "Segoe UI", sans-serif; }
      .pill { position: fixed; display: none; align-items: center; gap: 6px; height: 30px; padding: 0 12px 0 10px;
        border: 0; border-radius: 999px; background: #1f5bf0; color: #fff; font-size: 12.5px; font-weight: 600;
        cursor: pointer; box-shadow: 0 4px 14px -4px rgb(11 27 41 / 45%); transition: background .14s, transform .14s; }
      .pill:hover { background: #1a4fd6; transform: translateY(-1px); }
      .pill.busy { opacity: .75; cursor: progress; }
      .pill svg { width: 14px; height: 14px; }
      .toast { position: fixed; right: 20px; top: 20px; width: 360px; max-width: calc(100vw - 40px);
        display: none; padding: 14px 16px; border-radius: 14px; background: #fff; color: #2b2828;
        border: 1px solid #c7daff; box-shadow: 0 24px 48px -16px rgb(11 27 41 / 30%); font-size: 13.5px; line-height: 1.5; }
      .toast.show { display: grid; gap: 8px; animation: rise .28s cubic-bezier(.22,1,.36,1); }
      .toast.ok { border-color: #6ee7b7; }
      .toast.err { border-color: #fecaca; }
      .head { display: flex; align-items: center; gap: 8px; font-weight: 600; color: #0b1b29; }
      .head .dot { width: 8px; height: 8px; border-radius: 50%; background: #1f5bf0; }
      .ok .head .dot { background: #059669; } .err .head .dot { background: #b91c1c; }
      .close { margin-left: auto; border: 0; background: none; font-size: 18px; line-height: 1; color: #64748b; cursor: pointer; }
      .body { white-space: pre-wrap; max-height: 260px; overflow: auto; padding: 10px 12px; border-radius: 10px;
        background: #f7faff; border: 1px solid #e2e8f0; font-size: 13px; }
      .body:empty { display: none; }
      .note { color: #605c5c; font-size: 12.5px; }
      .actions { display: flex; justify-content: flex-end; gap: 8px; }
      .actions:empty { display: none; }
      .btn { height: 30px; padding: 0 12px; border-radius: 8px; border: 1px solid #c7daff; background: #eef3fe;
        color: #1f5bf0; font-weight: 600; font-size: 12.5px; cursor: pointer; }
      @keyframes rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
    </style>
    <button class="pill" type="button" title="Hide personal details in your message before sending">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/></svg>
      <span class="label">Protect</span>
    </button>
    <div class="toast" role="status">
      <div class="head"><span class="dot"></span><span class="title"></span><button class="close" type="button" aria-label="Close">×</button></div>
      <div class="note"></div>
      <div class="body"></div>
      <div class="actions"></div>
    </div>`;
  document.documentElement.appendChild(host);

  const pill = root.querySelector(".pill");
  const toast = root.querySelector(".toast");
  let box = null;
  let hideTimer = 0;

  const isBox = (el) =>
    el instanceof HTMLElement &&
    (el.tagName === "TEXTAREA" || el.isContentEditable) &&
    el.getBoundingClientRect().width > 220;

  function boxFrom(el) {
    while (el && el !== document.body) {
      if (isBox(el) && (el.tagName === "TEXTAREA" || !el.parentElement?.isContentEditable)) return el;
      el = el.parentElement;
    }
    return null;
  }

  /** The page's message box when none has focus: the largest visible one (the chat composer). */
  function biggestBox() {
    let best = null;
    let area = 0;
    for (const el of document.querySelectorAll("textarea, [contenteditable=true], [contenteditable=''], [contenteditable=plaintext-only]")) {
      const b = boxFrom(el);
      if (!b) continue;
      const r = b.getBoundingClientRect();
      if (r.width * r.height > area && r.bottom > 0 && r.top < innerHeight) {
        best = b;
        area = r.width * r.height;
      }
    }
    return best;
  }

  function place() {
    if (!box || !box.isConnected) {
      pill.style.display = "none";
      return;
    }
    const r = box.getBoundingClientRect();
    if (r.width === 0 || r.bottom < 0 || r.top > innerHeight) {
      pill.style.display = "none";
      return;
    }
    pill.style.display = "inline-flex";
    pill.style.top = `${Math.max(8, r.top - 40)}px`;
    pill.style.left = `${Math.min(innerWidth - 110, r.right - 100)}px`;
  }

  document.addEventListener(
    "focusin",
    (e) => {
      const b = boxFrom(e.target);
      if (b) {
        box = b;
        place();
      }
    },
    true,
  );
  addEventListener("resize", place);
  addEventListener("scroll", place, true);
  setInterval(place, 600);

  const textOf = (el) => (el.tagName === "TEXTAREA" ? el.value : el.innerText).trim();

  function write(el, text) {
    el.focus();
    if (el.tagName === "TEXTAREA") {
      const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
      setter.call(el, text);
      el.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    document.execCommand("selectAll", false);
    document.execCommand("insertText", false, text);
  }

  function showToast({ tone, title, note = "", body = "", copy = false }) {
    clearTimeout(hideTimer);
    toast.className = `toast show ${tone}`;
    root.querySelector(".title").textContent = title;
    root.querySelector(".note").textContent = note;
    root.querySelector(".body").textContent = body;
    const actions = root.querySelector(".actions");
    actions.innerHTML = "";
    if (copy) {
      const b = document.createElement("button");
      b.className = "btn";
      b.type = "button";
      b.textContent = "Copy";
      b.onclick = async () => {
        await navigator.clipboard.writeText(body);
        b.textContent = "Copied";
      };
      actions.appendChild(b);
    }
    if (!body) hideTimer = setTimeout(() => toast.classList.remove("show"), 5000);
  }
  root.querySelector(".close").onclick = () => toast.classList.remove("show");

  /** Hide the details in the message box. Returns true when the box holds safe text afterwards. */
  async function protect({ beforeSend = false } = {}) {
    if (!box) return false;
    const text = textOf(box);
    if (!text) {
      if (!beforeSend) showToast({ tone: "", title: "Type your message first", note: "Then press Protect, or just press Send: details are hidden first." });
      return false;
    }
    pill.classList.add("busy");
    const r = await chrome.runtime.sendMessage({ type: "pg-mask", text }).catch(() => ({ ok: false, error: "The extension could not reach its helper. Reload the page." }));
    pill.classList.remove("busy");
    if (!r?.ok) {
      showToast({
        tone: "err",
        title: beforeSend ? "Not sent" : "Not protected",
        note: beforeSend
          ? `${r?.error || "Something went wrong."} Your message stays here. To send without protection, switch off "Protect when I press Send" in the extension.`
          : r?.error || "Something went wrong.",
      });
      return false;
    }
    if (r.masked !== text) write(box, r.masked);
    lastSafe = textOf(box);
    if (r.warn) {
      showToast({ tone: "err", title: "Please check before sending", note: "Something that looks personal may still be visible. Fix it, or press Send again to send as it is." });
      return false;
    }
    showToast({
      tone: "ok",
      title: r.count === 0 ? "Nothing personal found" : `${r.count} personal ${r.count === 1 ? "detail" : "details"} hidden${beforeSend ? " before sending" : ""}`,
      note: beforeSend
        ? "Only placeholders were sent. To get the real details back, select the answer, right-click and choose Put the real details back."
        : "Only placeholders will be sent. To get the real details back, select the answer, right-click and choose Put the real details back.",
    });
    return true;
  }
  pill.addEventListener("mousedown", (e) => e.preventDefault()); // keep the focus in the message box
  pill.addEventListener("click", () => void protect());

  // ---- protect when the user presses Send ------------------------------------------------------
  // Enter in the message box, or a click on the site's send button, is held back until the details are
  // hidden; then the same send happens again. If the gateway cannot be reached, nothing is sent.
  let autoProtect = true;
  let lastSafe = null; // the box text we already protected: sending it is allowed
  let working = false;
  chrome.storage.local.get("autoProtect").then((s) => (autoProtect = s.autoProtect !== false));
  chrome.storage.onChanged.addListener((c, area) => {
    if (area === "local" && c.autoProtect) autoProtect = c.autoProtect.newValue !== false;
  });

  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const SEND = /\bsend\b|submit/i;
  const NOT_SEND = /stop|mic|voice|dictat|attach|upload|file|image|photo|emoji|model|menu|more|setting|search|tool/i;
  /** A send button: named "send" or "submit", or (on sites that name nothing) a submit button, or an icon-only
   *  button inside the same composer as the message box. Guessing "send" too often only hides details early. */
  function sendButtonFrom(el) {
    const b = el instanceof Element ? el.closest("button, [role=button]") : null;
    if (!b) return null;
    const label = `${b.getAttribute("aria-label") || ""} ${b.getAttribute("data-testid") || ""} ${b.title || ""}`;
    if (SEND.test(label)) return /stop/i.test(label) ? null : b;
    if (NOT_SEND.test(label) || !box || !box.isConnected) return null;
    let n = box.parentElement;
    for (let i = 0; n && i < 6; i++, n = n.parentElement) {
      if (!n.contains(b)) continue;
      const iconOnly = !(b.textContent || "").trim() && Boolean(b.querySelector("svg, img"));
      return b.getAttribute("type") === "submit" || iconOnly ? b : null;
    }
    return null;
  }
  function sendButtonNear(el) {
    let n = el;
    for (let i = 0; n && i < 8; i++, n = n.parentElement) {
      // only a button that says "send": otherwise the same Enter is pressed again, which every chat understands
      const b = [...n.querySelectorAll("button, [role=button]")].find((x) => {
        const label = `${x.getAttribute("aria-label") || ""} ${x.getAttribute("data-testid") || ""} ${x.title || ""}`;
        return SEND.test(label) && !/stop/i.test(label) && !x.disabled;
      });
      if (b) return b;
    }
    return null;
  }
  function needsProtect() {
    if (!autoProtect || !box || !box.isConnected) return false;
    const t = textOf(box);
    return Boolean(t) && t !== lastSafe;
  }
  async function protectThenSend(resend) {
    if (working) return;
    working = true;
    try {
      if (!(await protect({ beforeSend: true }))) return;
      await wait(120); // let the site notice the new text before sending it
      resend(); // an untrusted event, so the listeners below let it through
    } finally {
      working = false;
    }
  }

  window.addEventListener(
    "keydown",
    (e) => {
      if (e.key !== "Enter" || e.shiftKey || e.ctrlKey || e.altKey || e.metaKey || e.isComposing || !e.isTrusted) return;
      const b = boxFrom(e.target);
      if (!b) return;
      box = b;
      if (working) {
        e.preventDefault();
        e.stopImmediatePropagation();
        return;
      }
      if (!needsProtect()) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      void protectThenSend(() => {
        const btn = sendButtonNear(b);
        if (btn) btn.click();
        else b.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true }));
      });
    },
    true,
  );

  window.addEventListener(
    "click",
    (e) => {
      if (!e.isTrusted) return; // our own re-send
      if (!box || !box.isConnected) box = biggestBox();
      const btn = sendButtonFrom(e.target);
      if (!btn) return;
      if (working) {
        e.preventDefault();
        e.stopImmediatePropagation();
        return;
      }
      if (!needsProtect()) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      void protectThenSend(() => btn.click());
    },
    true,
  );

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg?.type === "pg-protect-box") {
      box = boxFrom(document.activeElement) || (box && box.isConnected ? box : null) || biggestBox();
      if (box) place();
      void protect();
    }
    if (msg?.type === "pg-show") {
      const r = msg.result;
      if (r.kind === "masked") showToast({ tone: "ok", title: `${r.count} personal ${r.count === 1 ? "detail" : "details"} hidden`, note: "Safe to paste into any AI tool.", body: r.text, copy: true });
      else if (r.kind === "restored")
        showToast({ tone: "ok", title: "With the real details", note: r.flagged ? `${r.flagged} placeholder(s) the AI made up were left as they are.` : "Only you see this. It was not sent anywhere.", body: r.text, copy: true });
      else showToast({ tone: "err", title: "That did not work", note: r.text });
    }
  });
})();
