"use strict";
/* Privacy Gateway product film (MVP). Everything on screen is a function of time t (seconds), so render.js
   can step through it frame by frame. The music (product_music.py) uses the same 2.5 s bar grid.
   Act 1 shows how it began (the proof of concept), then every product feature, the extension, the numbers
   and the safeguards. Every number matches docs/mvp_document.md and docs/project_document.md. */

const DURATION = 152.5;
const SHOTS = "../out/product/"; // 2x stills from capture_product.js
const OLD = "../out/shots/"; // proof-of-concept stills from capture.js
const LOGOS = "../../../docs/reference/brand-guidelines/assets/logos/";
const S = document.getElementById("stage");

// ---------------------------------------------------------------- helpers (as in film.js)
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, k) => a + (b - a) * k;
const E = {
  lin: (t) => t,
  out3: (t) => 1 - Math.pow(1 - t, 3),
  out5: (t) => 1 - Math.pow(1 - t, 5),
  in3: (t) => t * t * t,
  inOut: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
  expo: (t) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t)),
  back: (t) => {
    const c1 = 1.4, c3 = c1 + 1;
    return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
  },
};
const P = (t, a, b, e = E.out3) => e(clamp((t - a) / (b - a)));
const rgb = (a, b, k) => a.map((v, i) => Math.round(lerp(v, b[i], k)));
const blur = (b) => (b > 0.05 ? `blur(${b.toFixed(2)}px)` : "none");

function el(tag, cls, parent, html, style) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html !== undefined && html !== null) e.innerHTML = html;
  if (style) Object.assign(e.style, style);
  (parent || S).appendChild(e);
  return e;
}
function words(parent, parts, style, cls = "headline") {
  const box = el("div", `abs center ${cls}`, parent, null, style);
  const ws = [];
  for (const [text, c] of typeof parts === "string" ? [[parts, ""]] : parts) {
    if (c === "br") {
      el("br", "", box);
      continue;
    }
    const toks = text.split(/(\s+)/).filter((x) => x.length);
    for (let i = 0; i < toks.length; i++) {
      if (/^\s+$/.test(toks[i])) continue;
      const trail = i + 1 < toks.length && /^\s+$/.test(toks[i + 1]) ? " " : "";
      ws.push(el("span", `w ${c || ""}`, box, (toks[i] + trail).replace(/&/g, "&amp;").replace(/</g, "&lt;")));
    }
  }
  return { box, ws };
}
function animWords(W, t, tin, tout, o = {}) {
  const st = o.stagger ?? 0.075, d = o.dur ?? 1.0, dy = o.dy ?? 44, bl = o.blur ?? 18;
  W.ws.forEach((w, i) => {
    const k = P(t, tin + i * st, tin + i * st + d, E.expo);
    const x = tout === null || tout === undefined ? 0 : P(t, tout + i * 0.025, tout + i * 0.025 + (o.outDur ?? 0.5), E.in3);
    w.style.opacity = (k * (1 - x)).toFixed(3);
    w.style.transform = `translateY(${((1 - k) * dy - x * dy * 0.45).toFixed(2)}px)`;
    w.style.filter = blur((1 - k) * bl + x * bl * 0.6);
  });
}
function fadeIn(e, t, a, b, o = {}) {
  const k = P(t, a, b, o.ease || E.expo);
  const x = o.out !== undefined ? P(t, o.out, o.out + (o.outDur ?? 0.5), E.in3) : 0;
  e.style.opacity = (k * (1 - x)).toFixed(3);
  e.style.filter = blur((1 - k) * (o.blur ?? 14) + x * 10);
  return { k, x };
}
function letter(parent, lines, cardStyle) {
  const card = el("div", "card", parent, null, cardStyle);
  const toks = [];
  lines.forEach((segs) => {
    const line = el("div", "", card);
    for (const s of segs) {
      if (typeof s === "string") {
        line.appendChild(document.createTextNode(s));
        continue;
      }
      const tok = el("span", "tok", line);
      const box = el("span", "box", tok, null, { lineHeight: "1.32" });
      el("span", "s", box, "&#8203;");
      const v = el("span", "v", box, s.v);
      const p = el("span", "p", box, s.p);
      const lab = s.lab ? el("span", "lab", tok, s.lab) : null;
      toks.push({ tok, box, v, p, lab, wv: 0, wp: 0 });
    }
  });
  return { card, toks };
}
function measure(L) {
  for (const T of L.toks) {
    T.wv = T.v.offsetWidth + 16;
    T.wp = T.p.offsetWidth + 16;
  }
}
const AMBER = [255, 224, 150], BLUE = [224, 236, 255], GREEN = [200, 245, 220];
function setTok(T, hl, m, side = AMBER) {
  T.box.style.width = `${lerp(T.wv, T.wp, m).toFixed(2)}px`;
  T.v.style.opacity = clamp(1 - m * 1.7).toFixed(3);
  T.p.style.opacity = clamp(m * 1.7 - 0.7).toFixed(3);
  T.v.style.transform = `translateY(${(-m * 22).toFixed(2)}px)`;
  T.p.style.transform = `translateY(${((1 - m) * 22).toFixed(2)}px)`;
  const c = rgb(side, BLUE, m);
  T.box.style.background = `rgba(${c[0]},${c[1]},${c[2]},${Math.max(hl, m).toFixed(3)})`;
  if (T.lab) T.lab.style.opacity = (hl * (1 - m)).toFixed(3);
}

const ICON = {
  spark: '<svg width="96" height="96" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"><path d="M12 2.5l2.2 6.3 6.3 2.2-6.3 2.2L12 19.5l-2.2-6.3L3.5 11l6.3-2.2z"/><path d="M19 16.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/></svg>',
  lock: '<svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="#1F5BF0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4.5" y="10.5" width="15" height="10" rx="2.5"/><path d="M8 10.5V7.5a4 4 0 018 0v3"/></svg>',
  shield: '<svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="#1F5BF0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l7.5 3v5.5c0 4.6-3.2 8.2-7.5 9.5-4.3-1.3-7.5-4.9-7.5-9.5V6z"/><path d="M8.8 12.2l2.2 2.2 4.4-4.6"/></svg>',
  person: '<svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="#1F5BF0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="3.8"/><path d="M4.5 20.5c1.2-3.8 4-5.6 7.5-5.6s6.3 1.8 7.5 5.6"/></svg>',
  list: '<svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="#1F5BF0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="4.5" cy="6.5" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="17.5" r="1"/></svg>',
  check: '<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
};

// synthetic examples, as in the product's samples
const REVIEW = [
  ["I've shopped at your ", { v: "Maple Avenue", p: "[ADDRESS_1]" }, " store for years."],
  ["My name is ", { v: "Rebecca Stone", p: "[NAME_1]" }, ", card ending ", { v: "4417", p: "[CARD_1]" }, "."],
  ["Call me on ", { v: "(415) 555-0134", p: "[PHONE_1]" }, " or email"],
  [{ v: "rebecca.stone@example.com", p: "[EMAIL_1]" }, "."],
];
const LETTER = [
  ["Dear Sir,"],
  ["I am ", { v: "Rajesh Kumar", p: "[NAME_1]" }, " and my PAN is ", { v: "AKRPK4821M", p: "[PAN_1]" }, "."],
  ["My Aadhaar is ", { v: "2345 6781 9012", p: "[AADHAAR_1]" }, "."],
  ["Please call me on ", { v: "+91 98450 12763", p: "[PHONE_1]" }, "."],
];

const scenes = [];
function scene(a, b, style, build) {
  const root = el("div", "scene", S, null, style);
  const draw = build(root);
  scenes.push({ a, b, root, draw });
}
function node(parent, label, dark) {
  const n = el("div", "abs", parent, null, { width: "220px", height: "220px", left: "0", top: "0" });
  const ring = el("div", "abs", n, null, { inset: "0", borderRadius: "50%", border: `3px solid ${dark ? "rgba(255,181,71,.7)" : "rgba(31,91,240,.55)"}` });
  const core = el("div", "abs", n, ICON.spark, {
    inset: "0", borderRadius: "50%", display: "grid", placeItems: "center",
    background: "radial-gradient(circle at 35% 28%, #9db8ff 0%, #1f5bf0 55%, #0b36b0 100%)",
    boxShadow: dark ? "0 0 120px rgba(31,91,240,.55)" : "0 30px 80px rgba(31,91,240,.40)",
  });
  el("div", "abs center", n, label, { top: "244px", left: "-100px", right: "-100px", fontSize: "30px", fontWeight: "700", color: dark ? "#fff" : "#0B1B29" });
  return { n, ring, core };
}
const cap = (R, parts, top = "70px", size = "64px", color = "#0B1B29") => words(R, parts, { top, left: "0", right: "0", fontSize: size, color });
const sub = (R, text, top, color = "#605C5C", size = "34px") => words(R, text, { top, left: "0", right: "0", fontSize: size, fontWeight: "400", color }, "");
function chip(R, text, top, dark) {
  return el("div", "chip", R, text, {
    top, transform: "translateX(-50%)",
    background: dark ? "rgba(255,255,255,.08)" : "#E0ECFF", color: dark ? "#B9CDFF" : "#1F5BF0",
    border: dark ? "1px solid rgba(255,255,255,.16)" : "1px solid #C7DAFF",
  });
}

/* A browser-like window holding full-screen stills (1440 x 900 CSS px, captured at 2x). */
function appWindow(R, label, w = 1440, h = 900) {
  const win = el("div", "window", R, null, { width: `${w}px`, height: `${h + 44}px`, transformOrigin: "50% 0%" });
  el("div", "bar", win, `<i></i><i></i><i></i><span>${label}</span>`);
  const view = el("div", "view", win, null, { width: `${w}px`, height: `${h}px` });
  return { win, view, w, h };
}
function still(W, src, base = SHOTS) {
  const img = el("img", "", W.view, null, { width: `${W.w}px`, opacity: "0" });
  img.src = base + src;
  return { img, h: () => (img.naturalHeight / img.naturalWidth) * W.w };
}
function cam(W, shot, cx, cy, z) {
  let tx = W.w / 2 - cx * z, ty = W.h / 2 - cy * z;
  tx = clamp(tx, W.w - W.w * z, 0);
  ty = clamp(ty, W.h - shot.h() * z, 0);
  shot.img.style.transform = `translate(${tx.toFixed(2)}px, ${ty.toFixed(2)}px) scale(${z.toFixed(4)})`;
}
/* A cut-out of the app (an element screenshot) that pops out of the window, fitted into maxW x maxH. */
function popcard(R, src, maxW = 1180, maxH = 640) {
  const c = el("div", "popcard", R, null, { opacity: "0" });
  const img = el("img", "", c);
  img.src = SHOTS + src;
  const fit = () => {
    const w = img.naturalWidth / 2, h = img.naturalHeight / 2;
    const k = Math.min(maxW / w, maxH / h, 1.25);
    c.style.width = `${w * k}px`;
    c.style.height = `${h * k}px`;
  };
  return { c, img, fit };
}
function pop(P_, t, a, b, cx = 960, cy = 640) {
  const ki = P(t, a, a + 0.9, E.expo);
  const xo = P(t, b - 0.45, b, E.in3);
  P_.c.style.opacity = (ki * (1 - xo)).toFixed(3);
  P_.c.style.left = `${cx - P_.c.offsetWidth / 2}px`;
  P_.c.style.top = `${cy - P_.c.offsetHeight / 2}px`;
  P_.c.style.transform = `perspective(2000px) translateY(${((1 - ki) * 120 - xo * 40).toFixed(1)}px) rotateX(${((1 - ki) * 14).toFixed(2)}deg) scale(${lerp(0.9, 1, ki) * lerp(1, 0.97, xo)})`;
  P_.c.style.filter = blur((1 - ki) * 10 + xo * 8);
  return ki * (1 - xo);
}

// ================================================================ 0. Hook (0 - 7.6)
scene(0, 7.6, {}, (R) => {
  const glow = el("div", "abs", R, null, { inset: "-200px", background: "radial-gradient(circle at 50% 62%, rgba(31,91,240,.35), rgba(0,0,0,0) 55%)" });
  const l1 = words(R, [["Every team wants to use AI", ""], ["", "br"], ["on everything it reads.", "grad"]], { top: "400px", left: "200px", right: "200px", fontSize: "80px" });
  const l2 = words(R, "Reviews. Emails. Letters. Files.", { top: "470px", left: "0", right: "0", fontSize: "72px" });
  return (t) => {
    glow.style.opacity = (0.15 + 0.55 * P(t, 0, 7.5, E.lin)).toFixed(3);
    glow.style.transform = `scale(${lerp(1, 1.15, P(t, 0, 7.5, E.lin))})`;
    animWords(l1, t, 0.4, 3.6);
    animWords(l2, t, 4.1, 7.0, { stagger: 0.32 });
  };
});

// ================================================================ 1. The problem (7.5 - 20.2)
scene(7.5, 20.2, {}, (R) => {
  const world = el("div", "abs", R, null, { inset: "0", transformOrigin: "50% 50%" });
  const L = letter(world, REVIEW, { left: "960px", top: "500px" });
  const c1 = words(world, "Every one is full of personal details.", { top: "860px", left: "0", right: "0", fontSize: "56px" });
  const risk = words(world, [["Sending them to an outside AI ", ""], ["is a risk.", "riskc"]], { top: "130px", left: "0", right: "0", fontSize: "64px" });
  const law = words(world, "The GDPR and India's DPDP Act protect every one of them.", { top: "860px", left: "0", right: "0", fontSize: "32px", fontWeight: "400", color: "#9aa4b5" }, "");
  const N = node(world, "Outside AI", true);
  const dots = [];
  for (let i = 0; i < 16; i++) dots.push(el("div", "abs", world, null, { width: "12px", height: "12px", borderRadius: "50%", background: "#FFB547", boxShadow: "0 0 18px #FFB547" }));
  const st = document.createElement("style");
  st.textContent = ".riskc{color:#FF8A3D}";
  document.head.appendChild(st);
  return (t) => {
    if (!L.toks[0].wv) measure(L);
    const kin = P(t, 7.7, 9.0, E.expo);
    const kmv = P(t, 14.6, 15.9, E.inOut);
    const x = lerp(0, -470, kmv), s = lerp(1, 0.55, kmv);
    L.card.style.opacity = kin.toFixed(3);
    L.card.style.transform = `translate(-50%,-50%) translate(${x}px, ${(1 - kin) * 140}px) perspective(1800px) rotateX(${(1 - kin) * 26}deg) scale(${s * lerp(0.94, 1, kin)})`;
    L.card.style.filter = blur((1 - kin) * 12);
    L.toks.forEach((T, i) => setTok(T, P(t, 9.4 + i * 0.36, 9.85 + i * 0.36, E.out3), 0));
    animWords(c1, t, 10.6, 14.3);
    animWords(risk, t, 15.6, 19.3);
    animWords(law, t, 16.5, 19.3, { dy: 24, blur: 10 });
    const kn = P(t, 15.5, 16.5, E.back);
    N.n.style.left = `${1440 - 110}px`;
    N.n.style.top = `${500 - 110}px`;
    N.n.style.opacity = P(t, 15.5, 16.1).toFixed(3);
    N.n.style.transform = `scale(${lerp(0.6, 1, kn)})`;
    const pulse = (t * 0.8) % 1;
    N.ring.style.transform = `scale(${1 + pulse * 0.5})`;
    N.ring.style.opacity = ((1 - pulse) * P(t, 16.0, 16.6)).toFixed(3);
    const flow = P(t, 16.2, 16.8);
    const x0 = 960 - 470 + 330, x1 = 1440 - 125;
    dots.forEach((d, i) => {
      const ph = (t * 0.55 + i / dots.length) % 1;
      d.style.left = `${lerp(x0, x1, ph) - 6}px`;
      d.style.top = `${500 + Math.sin(ph * Math.PI * 2 + i) * 14 * (1 - ph) - 6}px`;
      d.style.opacity = (flow * Math.sin(ph * Math.PI)).toFixed(3);
    });
    const z = P(t, 19.1, 20.2, E.in3);
    world.style.transform = `scale(${1 + z * 0.35})`;
    world.style.filter = blur(z * 18);
    world.style.opacity = (1 - z * 0.6).toFixed(3);
  };
});

// ================================================================ 2. How it began: the proof of concept (20 - 40.2)
scene(20, 40.2, { background: "radial-gradient(circle at 50% 40%, #ffffff 0%, #F7FAFF 50%, #E9F0FF 100%)" }, (R) => {
  const ch = chip(R, "HOW IT BEGAN · 1 DECEMBER", "60px", false);
  const head = cap(R, [["A filter ", ""], ["inside the bank.", "grad"]], "130px", "76px");
  const L = letter(R, LETTER, { left: "960px", top: "560px", overflow: "hidden" });
  const beam = el("div", "abs", L.card, null, { top: "0", bottom: "0", width: "260px", background: "linear-gradient(90deg, rgba(31,91,240,0), rgba(31,91,240,.16), rgba(31,91,240,0))" });
  const line = el("div", "abs", R, null, { left: "958px", top: "250px", width: "4px", height: "640px", transformOrigin: "50% 0", background: "repeating-linear-gradient(180deg, #9db3e6 0 14px, rgba(0,0,0,0) 14px 26px)" });
  const labIn = el("div", "abs", R, "INSIDE THE BANK", { left: "0", width: "958px", top: "262px", textAlign: "center", fontSize: "24px", fontWeight: "700", letterSpacing: "0.18em", color: "#1F5BF0" });
  const labOut = el("div", "abs", R, "OUTSIDE", { left: "962px", width: "958px", top: "262px", textAlign: "center", fontSize: "24px", fontWeight: "700", letterSpacing: "0.18em", color: "#94A3B8" });
  const N = node(R, "Outside AI", false);
  const only = cap(R, [["Only ", ""], ["placeholders ", "grad"], ["leave.", ""]], "930px", "48px");
  // numbers
  const n1 = el("div", "abs center headline grad", R, "", { top: "250px", fontSize: "230px", letterSpacing: "-0.045em" });
  const c1 = sub(R, "of personal details hidden in letters it had never seen.", "520px", "#605C5C", "38px");
  const mk = (top, name, color) => {
    const r = el("div", "barrow", R, `<em></em>${name}<div class="track"><div class="fill"></div></div>`, { top, color: "#2B2828" });
    r.querySelector(".track").style.background = "rgba(11,27,41,.08)";
    r.querySelector("em").style.color = "#0B1B29";
    const f = r.querySelector(".fill");
    f.style.background = color;
    return { r, f, v: r.querySelector("em") };
  };
  const b1 = mk("650px", "Hybrid: rules + a compact AI model", "linear-gradient(90deg,#1F5BF0,#7FA2FF)");
  const b2 = mk("760px", "Rules alone", "#94A3B8");
  const c2 = sub(R, "413 personal values would reach the AI with rules. With the filter: 51.", "880px", "#0B1B29", "34px");
  // the old screen
  const W = appWindow(R, "Proof of concept · letters", 1600, 900);
  const old = still(W, "masked.png", OLD);
  const c3 = cap(R, [["Built for ", ""], ["bank letters.", "grad"]], "70px", "70px");
  return (t) => {
    if (!L.toks[0].wv) measure(L);
    R.style.opacity = P(t, 20, 20.3, E.lin).toFixed(3);
    ch.style.opacity = (P(t, 20.3, 21.0) * (1 - P(t, 34.6, 35.0))).toFixed(3);
    animWords(head, t, 20.5, 24.6, { dy: 40 });
    // the letter: found, hidden, sent across
    const kin = P(t, 20.6, 21.8, E.expo);
    const ksh = P(t, 24.6, 25.8, E.inOut);
    const ktr = P(t, 26.4, 28.0, E.inOut);
    const kgo = P(t, 27.8, 28.4, E.in3);
    const x = lerp(0, -500, ksh) + lerp(0, 1000, ktr);
    const s = lerp(1, 0.5, ksh) * lerp(1, 0.7, ktr) * (1 - kgo);
    L.card.style.opacity = (kin * (1 - kgo)).toFixed(3);
    L.card.style.transform = `translate(-50%,-50%) translate(${x}px, ${(1 - kin) * 90}px) scale(${Math.max(0.001, s * lerp(0.95, 1, kin))})`;
    L.card.style.filter = blur((1 - kin) * 10);
    const kb = P(t, 21.4, 22.6, E.inOut);
    beam.style.left = `${lerp(-300, L.card.offsetWidth + 40, kb)}px`;
    beam.style.opacity = kb > 0 && kb < 1 ? "1" : "0";
    L.toks.forEach((T, i) => setTok(T, P(t, 21.5 + i * 0.2, 21.9 + i * 0.2), P(t, 22.9 + i * 0.25, 23.5 + i * 0.25, E.inOut)));
    const kl = P(t, 25.0, 25.9, E.inOut), kf = P(t, 29.4, 30.0, E.in3);
    line.style.transform = `scaleY(${kl})`;
    line.style.opacity = (1 - kf).toFixed(3);
    labIn.style.opacity = labOut.style.opacity = (P(t, 25.3, 26.0) * (1 - kf)).toFixed(3);
    const kn = P(t, 25.4, 26.4, E.back);
    N.n.style.left = `${1460 - 110}px`;
    N.n.style.top = `${560 - 110}px`;
    N.n.style.opacity = (P(t, 25.4, 25.9) * (1 - kf)).toFixed(3);
    N.n.style.transform = `scale(${lerp(0.6, 1, kn)})`;
    const ph = (t * 1.3) % 1;
    N.ring.style.transform = `scale(${1 + ph * 0.55})`;
    N.ring.style.opacity = ((1 - ph) * P(t, 28.0, 28.3) * (1 - kf)).toFixed(3);
    animWords(only, t, 26.2, 29.5, { dy: 30 });
    // the numbers
    const k1 = P(t, 30.0, 31.6, E.out5);
    n1.textContent = `${(93.1 * k1).toFixed(1)}%`;
    const ni = P(t, 29.9, 30.5, E.expo), no = P(t, 34.6, 35.0, E.in3);
    n1.style.opacity = (ni * (1 - no)).toFixed(3);
    n1.style.transform = `translateY(${((1 - ni) * 50 - no * 40).toFixed(1)}px)`;
    n1.style.filter = blur((1 - ni) * 24 + no * 16);
    animWords(c1, t, 30.6, 34.6, { dy: 22, blur: 10, stagger: 0.04 });
    [[b1, 93.1, 31.4], [b2, 68.7, 31.65]].forEach(([b, val, at]) => {
      const k = P(t, at, at + 0.9, E.out5);
      b.f.style.width = `${(val * k).toFixed(2)}%`;
      b.v.textContent = `${(val * k).toFixed(1)}%`;
      b.r.style.opacity = (P(t, at - 0.2, at + 0.3) * (1 - no)).toFixed(3);
    });
    animWords(c2, t, 32.6, 34.6, { dy: 22, blur: 10, stagger: 0.03 });
    // the proof-of-concept screen
    const kw = P(t, 35.0, 36.3, E.expo), kwo = P(t, 39.5, 40.2, E.in3);
    W.win.style.left = "160px";
    W.win.style.top = "220px";
    W.win.style.opacity = (kw * (1 - kwo)).toFixed(3);
    W.win.style.transform = `perspective(2200px) translateY(${(1 - kw) * 200}px) rotateX(${(1 - kw) * 20}deg) scale(${0.8 * lerp(1, 0.94, kwo)})`;
    W.win.style.filter = `${blur(kwo * 14) === "none" ? "" : blur(kwo * 14)} saturate(${lerp(1, 0.35, P(t, 37.6, 39.4, E.inOut))})`.trim();
    old.img.style.opacity = "1";
    cam(W, old, 800, lerp(450, 620, P(t, 35.5, 39.5, E.inOut)), lerp(1, 1.06, P(t, 35.5, 39.5, E.inOut)));
    animWords(c3, t, 35.3, 39.4, { dy: 36 });
  };
});

// ================================================================ 3. The question (40 - 47.6)
scene(40, 47.6, {}, (R) => {
  const glow = el("div", "abs", R, null, { inset: "-200px", background: "radial-gradient(circle at 50% 50%, rgba(31,91,240,.30), rgba(0,0,0,0) 55%)" });
  const l1 = words(R, "Then we asked:", { top: "440px", left: "0", right: "0", fontSize: "72px", color: "#9aa4b5" });
  const l2 = words(R, [["What if it protected ", ""], ["everything?", "grad"]], { top: "440px", left: "0", right: "0", fontSize: "88px" });
  return (t) => {
    R.style.opacity = P(t, 40, 40.4, E.lin).toFixed(3);
    glow.style.opacity = (0.2 + 0.6 * P(t, 40, 47.5, E.lin)).toFixed(3);
    glow.style.transform = `scale(${lerp(1, 1.3, P(t, 40, 47.5, E.in3))})`;
    animWords(l1, t, 40.4, 42.9);
    animWords(l2, t, 43.3, 47.1, { stagger: 0.12, dy: 50 });
  };
});

// ================================================================ 4. Reveal (47.45 - 53)
scene(47.45, 53, { background: "radial-gradient(circle at 50% 45%, #ffffff 0%, #F7FAFF 45%, #E6EEFF 100%)" }, (R) => {
  const world = el("div", "abs", R, null, { inset: "0", transformOrigin: "50% 50%" });
  const icon = el("img", "abs", world, null, { width: "150px", height: "150px", left: "885px", top: "240px" });
  icon.src = LOGOS + "favicon.png";
  const title = words(world, [["Privacy ", ""], ["Gateway", "grad"]], { top: "420px", left: "0", right: "0", fontSize: "150px", color: "#0B1B29" });
  const s1 = words(world, "Now for any content. In any AI.", { top: "630px", left: "0", right: "0", fontSize: "46px", fontWeight: "400", color: "#605C5C" }, "");
  const flash = el("div", "abs", R, null, { inset: "0", background: "#fff" });
  return (t) => {
    R.style.opacity = P(t, 47.45, 47.6, E.lin).toFixed(3);
    flash.style.opacity = (1 - P(t, 47.55, 48.5, E.out3)).toFixed(3);
    world.style.transform = `scale(${lerp(1, 1.05, P(t, 47.5, 53, E.lin))})`;
    const ki = P(t, 47.7, 49.0, E.expo), xo = P(t, 52.2, 52.7, E.in3);
    icon.style.opacity = (ki * (1 - xo)).toFixed(3);
    icon.style.transform = `scale(${lerp(1.7, 1, ki)}) rotate(${(1 - ki) * -30}deg)`;
    icon.style.filter = blur((1 - ki) * 20 + xo * 12);
    animWords(title, t, 48.1, 52.2, { stagger: 0.14, dy: 60 });
    animWords(s1, t, 49.2, 52.25, { dy: 26, blur: 12 });
  };
});

// ================================================================ 5. The product (52.8 - 100.2)
scene(52.8, 100.2, { background: "linear-gradient(180deg, #F7FAFF 0%, #E3ECFF 100%)" }, (R) => {
  const W = appWindow(R, "Privacy Gateway");
  W.win.style.left = "240px";
  W.win.style.top = "220px";
  const sh = {};
  for (const k of ["01_start_empty", "02_details_hidden_on_paste", "03_tracker", "08_spreadsheet_rows", "11_to_check", "12_your_words", "13_results"]) sh[k] = still(W, k + ".png");
  const pops = {
    answer: popcard(R, "04_answer_real_details.png", 1200, 700),
    follow: popcard(R, "05_follow_up.png", 1200, 640),
    proof: popcard(R, "06_what_the_ai_saw.png", 1250, 680),
    statement: popcard(R, "09_bank_statement_summary.png", 1200, 700),
  };
  const caps = [
    [53.4, 55.7, cap(R, "Paste anything.")],
    [55.9, 58.0, cap(R, [["Personal details ", ""], ["hide themselves.", "grad"]])],
    [58.3, 60.5, cap(R, [["One tap ", ""], ["asks the AI.", "grad"]])],
    [60.8, 65.3, cap(R, [["The answer comes back ", ""], ["with the real details.", "grad"]])],
    [65.7, 70.4, cap(R, [["Keep asking. ", ""], ["Same placeholders.", "grad"]])],
    [70.7, 75.4, cap(R, [["The proof, ", ""], ["one tap away.", "grad"]])],
    [75.7, 79.2, cap(R, [["A spreadsheet of reviews, ", ""], ["row by row.", "grad"]])],
    [79.5, 82.9, cap(R, [["PDF, Word, Excel. ", ""], ["Up to 60 pages.", "grad"]])],
    [83.2, 87.9, cap(R, [["Not sure? ", ""], ["A person checks first.", "grad"]])],
    [88.2, 92.9, cap(R, [["Your company's words, ", ""], ["kept private.", "grad"]])],
    [93.2, 99.6, cap(R, [["Everything, ", ""], ["one tap away.", "grad"]])],
  ];
  const subs = [
    [65.9, 70.4, sub(R, "Every follow-up is hidden the same way, so the AI only ever sees placeholders.", "152px")],
    [70.9, 75.4, sub(R, "Your text stays here. The AI saw placeholders only.", "152px")],
    [88.4, 92.9, sub(R, "Type a word, or upload a list. No code changes.", "152px")],
    [93.4, 99.6, sub(R, "No header, no sidebar: one dock, like your phone.", "152px")],
  ];
  // which still is on screen, when: [from, to, key]
  const plan = [
    [52.8, 55.5, "01_start_empty"],
    [55.5, 58.2, "02_details_hidden_on_paste"],
    [58.2, 75.5, "03_tracker"],
    [75.5, 83.0, "08_spreadsheet_rows"],
    [83.0, 88.0, "11_to_check"],
    [88.0, 93.0, "12_your_words"],
    [93.0, 100.2, "13_results"],
  ];
  return (t) => {
    if (!pops.answer.c.style.width) Object.values(pops).forEach((p) => p.fit());
    R.style.opacity = P(t, 52.8, 53.2, E.lin).toFixed(3);
    const ki = P(t, 52.9, 54.2, E.expo);
    const flt = Math.sin(t * 0.7) * 4;
    const out = P(t, 99.4, 100.2, E.in3);
    W.win.style.opacity = (ki * (1 - out)).toFixed(3);
    // dim the window while a cut-out is in front
    const ap = Math.max(
      pop(pops.answer, t, 60.6, 65.5),
      pop(pops.follow, t, 65.5, 70.5),
      pop(pops.proof, t, 70.5, 75.5),
      pop(pops.statement, t, 79.3, 83.0),
    );
    W.win.style.transform = `perspective(2200px) translateY(${(1 - ki) * 240 + flt}px) rotateX(${(1 - ki) * 26}deg) scale(${0.84 * lerp(1, 0.96, ap) * lerp(1, 1.08, out)})`;
    W.win.style.filter = `brightness(${lerp(1, 0.86, ap).toFixed(3)}) ${blur(ap * 6 + out * 14)}`.replace(" none", "");
    for (const [a, b, k] of plan) {
      const x = sh[k];
      const vis = P(t, a, a + 0.45, E.inOut) * (1 - P(t, b, b + 0.45, E.inOut));
      x.img.style.opacity = vis.toFixed(3);
      const u = P(t, a, b, E.inOut);
      if (k === "02_details_hidden_on_paste") cam(W, x, 720, lerp(330, 440, u), lerp(1.0, 1.4, u));
      else if (k === "01_start_empty") cam(W, x, 720, 320, lerp(1, 1.05, u));
      else if (k === "03_tracker") cam(W, x, 720, 520, lerp(1.0, 1.12, P(t, 58.2, 60.5, E.inOut)));
      else if (k === "08_spreadsheet_rows") cam(W, x, 720, lerp(380, 520, u), lerp(1.0, 1.15, u));
      else if (k === "13_results") {
        const zd = P(t, 95.8, 98.2, E.inOut);
        cam(W, x, 720, lerp(450, 848, zd), lerp(1, 1.7, zd));
      } else cam(W, x, 720, lerp(420, 470, u), lerp(1, 1.1, u));
    }
    for (const [a, b, C] of caps) animWords(C, t, a, b, { dy: 36 });
    for (const [a, b, C] of subs) animWords(C, t, a, b, { dy: 20, blur: 10, stagger: 0.03 });
  };
});

// ================================================================ 6. The extension (100 - 117.6)
scene(100, 117.6, { background: "#0B1B29" }, (R) => {
  const light = el("div", "abs", R, null, { inset: "0", background: "linear-gradient(180deg, #F7FAFF 0%, #E3ECFF 100%)" });
  const glow = el("div", "abs", R, null, { inset: "-300px", background: "radial-gradient(circle at 50% 50%, rgba(31,91,240,.38), rgba(11,27,41,0) 50%)" });
  const h1 = words(R, [["And in ", ""], ["every AI chat.", "gradLight"]], { top: "440px", left: "0", right: "0", fontSize: "96px" });
  const W = appWindow(light, "Any AI chat", 1100, 700);
  W.win.style.left = "150px";
  W.win.style.top = "250px";
  const chat = still(W, "19_ext_chat_placeholders_only.png");
  const popOn = el("img", "abs", light, null, { width: "400px", left: "1350px", top: "250px", borderRadius: "18px", boxShadow: "0 40px 120px rgba(11,27,41,.3)" });
  popOn.src = SHOTS + "18_ext_popup_protected.png";
  const popBack = el("img", "abs", light, null, { width: "400px", left: "1350px", top: "250px", borderRadius: "18px", boxShadow: "0 40px 120px rgba(11,27,41,.3)" });
  popBack.src = SHOTS + "20_ext_put_back.png";
  const c1 = cap(light, [["Just ", ""], ["press Send.", "grad"]]);
  const s1 = sub(light, "ChatGPT, Gemini, Copilot, Claude, and any site you add with one tap.", "152px");
  const c2 = cap(light, [["The AI sees ", ""], ["placeholders only.", "grad"]]);
  const s2 = sub(light, "One numbering per chat: the same person keeps the same placeholder.", "152px");
  const c3 = cap(light, [["The real details ", ""], ["come back.", "grad"]]);
  const s3 = sub(light, "Only for staff who are allowed to see them. Every restore is logged.", "152px");
  return (t) => {
    R.style.clipPath = P(t, 100, 100.8, E.inOut) < 1 ? `circle(${(P(t, 100, 100.8, E.inOut) * 120).toFixed(2)}% at 50% 50%)` : "none";
    glow.style.transform = `scale(${lerp(0.9, 1.2, P(t, 100, 103.5, E.lin))})`;
    animWords(h1, t, 100.5, 102.9, { stagger: 0.1, dy: 50 });
    const kl = P(t, 103.0, 103.7, E.inOut);
    light.style.clipPath = kl < 1 ? `inset(${((1 - kl) * 50).toFixed(2)}% 0 ${((1 - kl) * 50).toFixed(2)}% 0)` : "none";
    light.style.opacity = kl > 0 ? "1" : "0";
    glow.style.opacity = (1 - kl).toFixed(3);
    h1.box.style.opacity = (1 - kl).toFixed(3);
    const kw = P(t, 103.4, 104.6, E.expo), kwo = P(t, 117.0, 117.6, E.in3);
    W.win.style.opacity = (kw * (1 - kwo)).toFixed(3);
    W.win.style.transform = `perspective(2200px) translateY(${(1 - kw) * 200 + Math.sin(t * 0.7) * 4}px) rotateX(${(1 - kw) * 20}deg) scale(0.98)`;
    chat.img.style.opacity = "1";
    const zc = P(t, 107.8, 110.5, E.inOut) * (1 - P(t, 111.3, 112.6, E.inOut));
    cam(W, chat, lerp(550, 700, zc), lerp(350, 260, zc), lerp(1, 1.45, zc));
    const ko = P(t, 105.6, 106.6, E.expo), kb = P(t, 111.5, 112.4, E.expo);
    popOn.style.opacity = (ko * (1 - kb) * (1 - kwo)).toFixed(3);
    popOn.style.transform = `translateX(${((1 - ko) * 140).toFixed(1)}px)`;
    popBack.style.opacity = (kb * (1 - kwo)).toFixed(3);
    popBack.style.transform = `translateY(${((1 - kb) * 80).toFixed(1)}px) scale(${lerp(0.94, 1, kb)})`;
    animWords(c1, t, 103.8, 107.6, { dy: 36 });
    animWords(s1, t, 104.2, 107.6, { dy: 20, blur: 10, stagger: 0.03 });
    animWords(c2, t, 107.9, 111.3, { dy: 36 });
    animWords(s2, t, 108.3, 111.3, { dy: 20, blur: 10, stagger: 0.03 });
    animWords(c3, t, 111.6, 117.0, { dy: 36 });
    animWords(s3, t, 112.0, 117.0, { dy: 20, blur: 10, stagger: 0.03 });
  };
});

// ================================================================ 7. The numbers (117.5 - 135.2)
scene(117.5, 135.2, { background: "#0B1B29" }, (R) => {
  const g1 = el("div", "abs", R, null, { inset: "-300px", background: "radial-gradient(circle at 30% 30%, rgba(31,91,240,.40), rgba(11,27,41,0) 45%)" });
  const g2 = el("div", "abs", R, null, { inset: "-300px", background: "radial-gradient(circle at 75% 75%, rgba(123,109,255,.28), rgba(11,27,41,0) 45%)" });
  const big = (top) => el("div", "abs center headline gradLight", R, "", { top, fontSize: "250px", letterSpacing: "-0.045em" });
  const n1 = big("190px"), n2 = big("250px"), n3 = big("250px"), n4 = big("250px");
  const line = (text, top = "560px") => words(R, text, { top, left: "200px", right: "200px", fontSize: "42px", fontWeight: "400", color: "#D6DEF0" }, "");
  const c1 = line("of personal details hidden in reviews and complaints, in US and UK formats.", "510px");
  const mk = (top, name, color) => {
    const r = el("div", "barrow", R, `<em></em>${name}<div class="track"><div class="fill"></div></div>`, { top });
    const f = r.querySelector(".fill");
    f.style.background = color;
    return { r, f, v: r.querySelector("em") };
  };
  const b1 = mk("690px", "Privacy Gateway", "linear-gradient(90deg,#1F5BF0,#7FA2FF)");
  const b2 = mk("800px", "Rules alone", "#5B6B82");
  const c2 = line("values planted past detection, all blocked by the final check.");
  const c3 = line("details hidden in a 60-page document, about 1.4 seconds a page.");
  const c4 = line("of moods read right on masked text. A keyword method: 65%.");
  const num = (e, t, a, b, from, to, fmt, out) => {
    const k = P(t, a, b, E.out5);
    e.textContent = fmt(lerp(from, to, k));
    const ki = P(t, a - 0.1, a + 0.5, E.expo);
    const xo = P(t, out, out + 0.45, E.in3);
    e.style.opacity = (ki * (1 - xo)).toFixed(3);
    e.style.transform = `translateY(${((1 - ki) * 50 - xo * 40).toFixed(1)}px) scale(${lerp(0.92, 1, ki)})`;
    e.style.filter = blur((1 - ki) * 24 + xo * 16);
  };
  return (t) => {
    const kc = P(t, 117.5, 118.35, E.inOut);
    R.style.clipPath = kc < 1 ? `circle(${(kc * 120).toFixed(2)}% at 50% 50%)` : "none";
    g1.style.transform = `translate(${Math.sin(t * 0.25) * 80}px, ${Math.cos(t * 0.2) * 60}px)`;
    g2.style.transform = `translate(${Math.cos(t * 0.22) * 90}px, ${Math.sin(t * 0.3) * 50}px)`;
    num(n1, t, 118.2, 120.0, 0, 96.0, (v) => `${v.toFixed(1)}%`, 122.1);
    animWords(c1, t, 118.9, 122.1, { dy: 26, blur: 12, stagger: 0.04 });
    [[b1, 96.0, 119.8], [b2, 27.9, 120.05]].forEach(([b, val, at]) => {
      const k = P(t, at, at + 1.3, E.out5);
      b.f.style.width = `${(val * k).toFixed(2)}%`;
      b.v.textContent = `${(val * k).toFixed(1)}%`;
      b.r.style.opacity = (P(t, at - 0.2, at + 0.3) * (1 - P(t, 122.1, 122.5, E.in3))).toFixed(3);
      b.r.style.transform = `translateY(${(1 - P(t, at - 0.2, at + 0.5, E.expo)) * 30}px)`;
    });
    num(n2, t, 122.6, 123.6, 0, 10, (v) => `${Math.round(v)} of 10`, 126.1);
    animWords(c2, t, 123.0, 126.1, { dy: 26, blur: 12, stagger: 0.04 });
    num(n3, t, 126.6, 127.6, 0, 106, (v) => `${Math.round(v)} of 106`, 130.1);
    animWords(c3, t, 127.0, 130.1, { dy: 26, blur: 12, stagger: 0.04 });
    num(n4, t, 130.6, 131.6, 0, 90, (v) => `${Math.round(v)}%`, 134.6);
    animWords(c4, t, 131.0, 134.6, { dy: 26, blur: 12, stagger: 0.04 });
  };
});

// ================================================================ 8. Trust (134.9 - 142.9)
scene(134.9, 142.9, { background: "radial-gradient(circle at 50% 30%, #ffffff 0%, #F7FAFF 60%, #EAF1FF 100%)" }, (R) => {
  const title = words(R, [["Built to be ", ""], ["trusted.", "grad"]], { top: "160px", left: "0", right: "0", fontSize: "88px", color: "#0B1B29" });
  const rows = [
    [ICON.lock, "Real details encrypted, and erased after 24 hours."],
    [ICON.shield, "A final check before anything leaves."],
    [ICON.person, "Anything unsure waits for a person."],
    [ICON.list, "Every restore is logged."],
  ].map(([ic, txt], i) => el("div", "row", R, `<span class="ic">${ic}</span><span>${txt}</span>`, { left: "500px", top: `${350 + i * 120}px` }));
  return (t) => {
    const kc = P(t, 134.9, 135.75, E.inOut);
    R.style.clipPath = kc < 1 ? `circle(${(kc * 120).toFixed(2)}% at 50% 50%)` : "none";
    animWords(title, t, 135.6, 142.2, { stagger: 0.12, dy: 46 });
    rows.forEach((r, i) => {
      const k = P(t, 136.3 + i * 0.45, 137.3 + i * 0.45, E.expo);
      const x = P(t, 142.0 + i * 0.04, 142.5 + i * 0.04, E.in3);
      r.style.opacity = (k * (1 - x)).toFixed(3);
      r.style.transform = `translateX(${((1 - k) * -60).toFixed(1)}px)`;
      r.style.filter = blur((1 - k) * 12 + x * 10);
    });
  };
});

// ================================================================ 9. End card (142.5 - 152.5)
scene(142.5, 152.6, { background: "#ffffff" }, (R) => {
  const title = words(R, [["Privacy ", ""], ["Gateway", "grad"]], { top: "320px", left: "0", right: "0", fontSize: "150px", color: "#0B1B29" });
  const tag = words(R, "Use any AI. Keep personal details at home.", { top: "540px", left: "0", right: "0", fontSize: "46px", fontWeight: "400", color: "#605C5C" }, "");
  const logo = el("img", "abs", R, null, { height: "58px", left: "800px", top: "800px" });
  logo.src = LOGOS + "genai_protos_logo.png";
  const note = el("div", "abs center", R, "MVP · all data shown is synthetic", { top: "905px", fontSize: "22px", color: "#94A3B8", letterSpacing: "0.02em" });
  const veil = el("div", "abs", R, null, { inset: "0", background: "#fff" });
  return (t) => {
    R.style.opacity = P(t, 142.5, 142.9, E.lin).toFixed(3);
    animWords(title, t, 142.9, null, { stagger: 0.16, dy: 60 });
    animWords(tag, t, 144.1, null, { dy: 26, blur: 12, stagger: 0.06 });
    fadeIn(logo, t, 145.6, 146.8);
    logo.style.left = `${960 - logo.offsetWidth / 2}px`;
    fadeIn(note, t, 146.1, 147.2);
    veil.style.opacity = P(t, 151.3, 152.4, E.inOut).toFixed(3);
  };
});

// ---------------------------------------------------------------- driver
function render(t) {
  for (const sc of scenes) {
    const on = t >= sc.a && t < sc.b;
    sc.root.style.display = on ? "block" : "none";
    if (on) sc.draw(t);
  }
}
async function ready() {
  await document.fonts.load('700 80px "GS"');
  await document.fonts.load('400 40px "GS"');
  await document.fonts.ready;
  const imgs = [...document.images];
  await Promise.all(imgs.map((i) => (i.complete ? i.decode().catch(() => {}) : new Promise((r) => (i.onload = i.onerror = r)))));
  const missing = imgs.filter((i) => !i.naturalWidth).map((i) => i.src.split("/").pop());
  for (const sc of scenes) {
    sc.root.style.display = "block";
    sc.draw(sc.a + 0.001);
    sc.root.style.display = "none";
  }
  render(0);
  return { duration: DURATION, missing, fonts: [...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family + " " + f.weight) };
}
window.FILM = { ready, render, duration: DURATION };
