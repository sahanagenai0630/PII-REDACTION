"use strict";
/* Privacy Gateway film. Everything on screen is a function of time t (seconds), so render.js can step
   through it frame by frame. The music (music.py) uses the same 2.5 s bar grid. */

const DURATION = 92.5;
const SHOTS = "../out/shots/";
const LOGOS = "../../../docs/reference/brand-guidelines/assets/logos/";
const S = document.getElementById("stage");

// ---------------------------------------------------------------- helpers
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

function el(tag, cls, parent, html, style) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html !== undefined && html !== null) e.innerHTML = html;
  if (style) Object.assign(e.style, style);
  (parent || S).appendChild(e);
  return e;
}
const blur = (b) => (b > 0.05 ? `blur(${b.toFixed(2)}px)` : "none");

/* A line of words that rise in, sharpen, and later drift out. parts: [[text, className], ...] */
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

/* The letter with personal details that turn into placeholders (and back). */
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
/* hl: highlight 0..1; m: 0 = real value, 1 = placeholder. side: colour of the real-value state. */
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

const LETTER = [
  ["Dear Sir,"],
  ["I am ", { v: "Rajesh Kumar", p: "[NAME_1]" }, " and my PAN is ", { v: "AKRPK4821M", p: "[PAN_1]" }, "."],
  ["My Aadhaar is ", { v: "2345 6781 9012", p: "[AADHAAR_1]" }, ", account ", { v: "50100234567891", p: "[ACCT_1]" }, "."],
  ["Please call me on ", { v: "+91 98450 12763", p: "[PHONE_1]" }, "."],
  ["Thank you."],
];
const REPLY = [
  ["Dear ", { v: "Rajesh Kumar", p: "[NAME_1]" }, ", your claim is approved."],
  ["We will call you on ", { v: "+91 98450 12763", p: "[PHONE_1]" }, " today."],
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
    inset: "0",
    borderRadius: "50%",
    display: "grid",
    placeItems: "center",
    background: "radial-gradient(circle at 35% 28%, #9db8ff 0%, #1f5bf0 55%, #0b36b0 100%)",
    boxShadow: dark ? "0 0 120px rgba(31,91,240,.55)" : "0 30px 80px rgba(31,91,240,.40)",
  });
  const lab = el("div", "abs center", n, label, {
    top: "244px",
    left: "-100px",
    right: "-100px",
    fontSize: "30px",
    fontWeight: "700",
    color: dark ? "#fff" : "#0B1B29",
    letterSpacing: "-0.01em",
  });
  return { n, ring, core, lab };
}

// ================================================================ 0. Hook (0 - 10.2)
scene(0, 10.2, {}, (R) => {
  const glow = el("div", "abs", R, null, { inset: "-200px", background: "radial-gradient(circle at 50% 62%, rgba(31,91,240,.35), rgba(0,0,0,0) 55%)" });
  const l1 = words(R, [["Every day, banks receive", ""], ["", "br"], ["thousands of customer letters.", ""]], { top: "420px", left: "260px", right: "260px", fontSize: "76px" });
  const l2 = words(R, [["AI could read every one of them", ""], ["", "br"], ["in seconds.", "grad"]], { top: "420px", left: "260px", right: "260px", fontSize: "76px" });
  return (t) => {
    glow.style.opacity = (0.15 + 0.55 * P(t, 0, 10, E.lin)).toFixed(3);
    glow.style.transform = `scale(${lerp(1, 1.15, P(t, 0, 10, E.lin))})`;
    animWords(l1, t, 0.4, 4.3);
    animWords(l2, t, 5.0, 9.3);
  };
});

// ================================================================ 1. The problem (10 - 22.6)
scene(10, 22.62, {}, (R) => {
  const world = el("div", "abs", R, null, { inset: "0", transformOrigin: "50% 50%" });
  const L = letter(world, LETTER, { left: "960px", top: "480px" });
  const cap = words(world, "Every letter is full of personal data.", { top: "860px", left: "0", right: "0", fontSize: "56px" });
  const risk = words(world, [["Sending it to an outside AI ", ""], ["is a risk.", "riskc"]], { top: "130px", left: "0", right: "0", fontSize: "64px" });
  const law = words(world, "India's DPDP Act and Europe's GDPR protect every one of these details.", { top: "860px", left: "0", right: "0", fontSize: "32px", fontWeight: "400", color: "#9aa4b5" }, "");
  const N = node(world, "Cloud AI", true);
  const dots = [];
  for (let i = 0; i < 16; i++) dots.push(el("div", "abs", world, null, { width: "12px", height: "12px", borderRadius: "50%", background: "#FFB547", boxShadow: "0 0 18px #FFB547" }));
  const style = document.createElement("style");
  style.textContent = ".riskc{color:#FF8A3D}";
  document.head.appendChild(style);
  return (t) => {
    if (!L.toks[0].wv) measure(L);
    // card in, then to the left
    const kin = P(t, 10.2, 11.5, E.expo);
    const kmv = P(t, 17.4, 18.7, E.inOut);
    const x = lerp(0, -470, kmv), s = lerp(1, 0.5, kmv);
    L.card.style.opacity = kin.toFixed(3);
    L.card.style.transform = `translate(-50%,-50%) translate(${x}px, ${(1 - kin) * 140}px) perspective(1800px) rotateX(${(1 - kin) * 26}deg) scale(${s * lerp(0.94, 1, kin)})`;
    L.card.style.filter = blur((1 - kin) * 12);
    L.toks.forEach((T, i) => setTok(T, P(t, 12.0 + i * 0.34, 12.45 + i * 0.34, E.out3), 0));
    animWords(cap, t, 13.4, 17.0);
    animWords(risk, t, 18.4, 22.0);
    animWords(law, t, 19.3, 22.0, { dy: 24, blur: 10 });
    // the outside AI and the stream of exposed data
    const kn = P(t, 18.3, 19.3, E.back);
    N.n.style.left = `${1440 - 110}px`;
    N.n.style.top = `${480 - 110}px`;
    N.n.style.opacity = P(t, 18.3, 18.9).toFixed(3);
    N.n.style.transform = `scale(${lerp(0.6, 1, kn)})`;
    const pulse = (t * 0.8) % 1;
    N.ring.style.transform = `scale(${1 + pulse * 0.5})`;
    N.ring.style.opacity = ((1 - pulse) * P(t, 18.8, 19.4)).toFixed(3);
    const flow = P(t, 19.0, 19.6);
    const x0 = 960 - 470 + 330, x1 = 1440 - 125;
    dots.forEach((d, i) => {
      const ph = (t * 0.55 + i / dots.length) % 1;
      const yy = 480 + Math.sin(ph * Math.PI * 2 + i) * 14 * (1 - ph);
      d.style.left = `${lerp(x0, x1, ph) - 6}px`;
      d.style.top = `${yy - 6}px`;
      d.style.opacity = (flow * Math.sin(ph * Math.PI)).toFixed(3);
    });
    // riser: rush into the screen
    const z = P(t, 21.5, 22.6, E.in3);
    world.style.transform = `scale(${1 + z * 0.35})`;
    world.style.filter = blur(z * 18);
    world.style.opacity = (1 - z * 0.6).toFixed(3);
  };
});

// ================================================================ 2. Reveal (22.45 - 27.7)
scene(22.45, 27.7, { background: "radial-gradient(circle at 50% 45%, #ffffff 0%, #F7FAFF 45%, #E6EEFF 100%)" }, (R) => {
  const world = el("div", "abs", R, null, { inset: "0", transformOrigin: "50% 50%" });
  const icon = el("img", "abs", world, null, { width: "150px", height: "150px", left: "885px", top: "250px" });
  icon.src = LOGOS + "favicon.png";
  const title = words(world, [["Privacy ", ""], ["Gateway", "grad"]], { top: "430px", left: "0", right: "0", fontSize: "150px", color: "#0B1B29" });
  const sub = words(world, "Keeps personal data inside your network.", { top: "640px", left: "0", right: "0", fontSize: "46px", fontWeight: "400", color: "#605C5C" }, "");
  const flash = el("div", "abs", R, null, { inset: "0", background: "#fff" });
  return (t) => {
    R.style.opacity = P(t, 22.45, 22.6, E.lin).toFixed(3);
    flash.style.opacity = (1 - P(t, 22.55, 23.5, E.out3)).toFixed(3);
    world.style.transform = `scale(${lerp(1, 1.05, P(t, 22.5, 27.7, E.lin))})`;
    const ki = P(t, 22.7, 24.0, E.expo);
    const xo = P(t, 26.9, 27.4, E.in3);
    icon.style.opacity = (ki * (1 - xo)).toFixed(3);
    icon.style.transform = `scale(${lerp(1.7, 1, ki)}) rotate(${(1 - ki) * -30}deg)`;
    icon.style.filter = blur((1 - ki) * 20 + xo * 12);
    animWords(title, t, 23.1, 26.9, { stagger: 0.14, dy: 60 });
    animWords(sub, t, 24.2, 26.95, { dy: 26, blur: 12 });
  };
});

// ================================================================ 3. How it works (27.45 - 47.7)
scene(27.45, 47.7, { background: "radial-gradient(circle at 50% 40%, #ffffff 0%, #F7FAFF 50%, #E9F0FF 100%)" }, (R) => {
  const L = letter(R, LETTER, { left: "960px", top: "560px", overflow: "hidden" });
  const beam = el("div", "abs", L.card, null, { top: "0", bottom: "0", width: "260px", background: "linear-gradient(90deg, rgba(31,91,240,0), rgba(31,91,240,.16), rgba(31,91,240,0))" });
  const cap = words(R, [["Found. ", ""], ["Hidden. ", "grad"], ["In seconds.", ""]], { top: "120px", left: "0", right: "0", fontSize: "80px", color: "#0B1B29" });
  const sub = words(R, "On your own machine. No internet needed.", { top: "880px", left: "0", right: "0", fontSize: "36px", fontWeight: "400", color: "#605C5C" }, "");
  // boundary
  const line = el("div", "abs", R, null, { left: "958px", top: "190px", width: "4px", height: "720px", transformOrigin: "50% 0", background: "repeating-linear-gradient(180deg, #9db3e6 0 14px, rgba(0,0,0,0) 14px 26px)" });
  const glowLine = el("div", "abs", R, null, { left: "950px", top: "190px", width: "20px", height: "720px", borderRadius: "10px", background: "linear-gradient(180deg, rgba(16,185,129,0), rgba(16,185,129,.55), rgba(16,185,129,0))" });
  const labIn = el("div", "abs", R, "YOUR NETWORK", { left: "0", width: "958px", top: "200px", textAlign: "center", fontSize: "24px", fontWeight: "700", letterSpacing: "0.18em", color: "#1F5BF0" });
  const labOut = el("div", "abs", R, "OUTSIDE", { left: "962px", width: "958px", top: "200px", textAlign: "center", fontSize: "24px", fontWeight: "700", letterSpacing: "0.18em", color: "#94A3B8" });
  const N = node(R, "Cloud AI", false);
  const badge = el("div", "abs", R, `<span style="display:grid;place-items:center;width:40px;height:40px;border-radius:50%;background:#10B981">${ICON.check}</span><span>Final check passed</span>`, {
    left: "960px", top: "770px", display: "flex", alignItems: "center", gap: "14px", padding: "12px 26px 12px 14px", borderRadius: "999px", background: "#fff",
    boxShadow: "0 16px 40px rgba(11,27,41,.16)", fontSize: "28px", fontWeight: "700", color: "#0B1B29", whiteSpace: "nowrap",
  });
  const capSend = words(R, "Only placeholders are sent out.", { top: "930px", left: "0", right: "0", fontSize: "44px", color: "#0B1B29" });
  const Rp = letter(R, REPLY, { left: "960px", top: "560px", fontSize: "38px", padding: "46px 60px" });
  const capAns = words(R, "The AI answers.", { top: "120px", left: "0", right: "0", fontSize: "80px", color: "#0B1B29" });
  const capBack = words(R, [["The real details ", ""], ["go back in.", "grad"]], { top: "120px", left: "0", right: "0", fontSize: "80px", color: "#0B1B29" });
  const capWho = words(R, "Only for staff who are allowed to see them.", { top: "800px", left: "0", right: "0", fontSize: "38px", fontWeight: "400", color: "#605C5C" }, "");
  return (t) => {
    if (!L.toks[0].wv) {
      measure(L);
      measure(Rp);
    }
    R.style.opacity = P(t, 27.45, 27.75, E.lin).toFixed(3);
    // --- the letter: found, hidden, then sent
    const kin = P(t, 27.6, 28.8, E.expo);
    const ksh = P(t, 34.3, 35.6, E.inOut);
    const ktr = P(t, 36.5, 38.5, E.inOut);
    const kgo = P(t, 38.2, 38.9, E.in3);
    let x = lerp(0, -520, ksh) + lerp(0, 1040, ktr);
    let s = lerp(1, 0.42, ksh) * lerp(1, 0.78, ktr) * (1 - kgo);
    L.card.style.opacity = (kin * (1 - kgo)).toFixed(3);
    L.card.style.transform = `translate(-50%,-50%) translate(${x}px, ${(1 - kin) * 90}px) scale(${Math.max(0.001, s * lerp(0.95, 1, kin))})`;
    L.card.style.filter = blur((1 - kin) * 10);
    const kb = P(t, 28.2, 29.5, E.inOut);
    beam.style.left = `${lerp(-300, L.card.offsetWidth + 40, kb)}px`;
    beam.style.opacity = (kb > 0 && kb < 1 ? 1 : 0).toString();
    L.toks.forEach((T, i) => setTok(T, P(t, 28.35 + i * 0.2, 28.75 + i * 0.2), P(t, 29.8 + i * 0.22, 30.4 + i * 0.22, E.inOut)));
    animWords(cap, t, 28.2, 33.9, { stagger: 0.55, dur: 1.0, dy: 50 });
    animWords(sub, t, 31.7, 34.0, { dy: 22, blur: 10 });
    // --- the boundary and the outside AI
    const kl = P(t, 34.9, 35.9, E.inOut);
    const kfade = P(t, 42.3, 43.1, E.in3);
    line.style.transform = `scaleY(${kl})`;
    line.style.opacity = (1 - kfade).toFixed(3);
    labIn.style.opacity = (P(t, 35.3, 36.0) * (1 - kfade)).toFixed(3);
    labOut.style.opacity = (P(t, 35.3, 36.0) * (1 - kfade)).toFixed(3);
    const kn = P(t, 35.5, 36.5, E.back);
    N.n.style.left = `${1480 - 110}px`;
    N.n.style.top = `${560 - 110}px`;
    N.n.style.opacity = (P(t, 35.5, 36.0) * (1 - kfade)).toFixed(3);
    const think = P(t, 38.5, 38.8) * (1 - P(t, 40.2, 40.5));
    N.n.style.transform = `scale(${lerp(0.6, 1, kn) * (1 + 0.04 * think * Math.sin(t * 9))})`;
    const ph = (t * 1.3) % 1;
    N.ring.style.transform = `scale(${1 + ph * 0.55})`;
    N.ring.style.opacity = ((1 - ph) * think).toFixed(3);
    const kc = P(t, 37.15, 37.5) * (1 - P(t, 38.0, 38.6));
    glowLine.style.opacity = kc.toFixed(3);
    const kbd = P(t, 37.2, 37.9, E.back);
    badge.style.opacity = (P(t, 37.2, 37.5) * (1 - P(t, 39.6, 40.0))).toFixed(3);
    badge.style.transform = `translateX(-50%) scale(${lerp(0.7, 1, kbd)})`;
    animWords(capSend, t, 35.9, 39.7, { dy: 30 });
    // --- the reply comes back and is restored
    const ka = P(t, 40.2, 40.9, E.back);
    const kr = P(t, 40.9, 42.2, E.inOut);
    const kc2 = P(t, 42.4, 43.5, E.inOut);
    const rx = lerp(520, -480, kr) + lerp(0, 480, kc2);
    const rs = lerp(0.15, 0.62, ka) * lerp(1, 1.25, kr) * lerp(1, 1.42, kc2);
    Rp.card.style.opacity = (P(t, 40.2, 40.5) * (1 - P(t, 47.0, 47.5))).toFixed(3);
    Rp.card.style.transform = `translate(-50%,-50%) translate(${rx}px, ${lerp(0, 0, kc2)}px) scale(${rs})`;
    Rp.toks.forEach((T, i) => setTok(T, 1, 1 - P(t, 43.9 + i * 0.45, 44.6 + i * 0.45, E.inOut), GREEN));
    animWords(capAns, t, 40.3, 42.5, { dy: 40 });
    animWords(capBack, t, 43.2, 47.0, { stagger: 0.12, dy: 44 });
    animWords(capWho, t, 44.6, 47.0, { dy: 22, blur: 10 });
  };
});

// ================================================================ 4. The product (47.4 - 62.7)
scene(47.4, 62.7, { background: "linear-gradient(180deg, #F7FAFF 0%, #E3ECFF 100%)" }, (R) => {
  const win = el("div", "window", R, null, { left: "160px", top: "200px", transformOrigin: "50% 0%" });
  const bar = el("div", "bar", win, "<i></i><i></i><i></i><span>Privacy Gateway</span>");
  const view = el("div", "view", win);
  const shots = [
    { src: "masked.png", h: 1292 },
    { src: "reply.png", h: 1660 },
    { src: "review.png", h: 900 },
  ].map((s) => {
    const img = el("img", "", view, null, { height: `${s.h}px` });
    img.src = SHOTS + s.src;
    return { img, h: s.h };
  });
  const caps = [
    words(R, [["Protect any letter ", ""], ["in one click.", "grad"]], { top: "70px", left: "0", right: "0", fontSize: "66px", color: "#0B1B29" }),
    words(R, [["Replies come back with ", ""], ["the real details.", "grad"]], { top: "70px", left: "0", right: "0", fontSize: "66px", color: "#0B1B29" }),
    words(R, [["Not sure? ", ""], ["A person checks first.", "grad"]], { top: "70px", left: "0", right: "0", fontSize: "66px", color: "#0B1B29" }),
  ];
  const cam = (shot, cx, cy, z) => {
    let tx = 800 - cx * z, ty = 450 - cy * z;
    tx = clamp(tx, 1600 - 1600 * z, 0);
    ty = clamp(ty, 900 - shot.h * z, 0);
    shot.img.style.transform = `translate(${tx.toFixed(2)}px, ${ty.toFixed(2)}px) scale(${z.toFixed(4)})`;
  };
  return (t) => {
    R.style.opacity = P(t, 47.4, 47.8, E.lin).toFixed(3);
    const ki = P(t, 47.6, 49.0, E.expo);
    const flt = Math.sin(t * 0.7) * 4;
    win.style.opacity = ki.toFixed(3);
    win.style.transform = `perspective(2200px) translateY(${(1 - ki) * 240 + flt}px) rotateX(${(1 - ki) * 26}deg) scale(0.8)`;
    // shot 1: the letter, then the side-by-side view
    const a1 = P(t, 49.3, 51.8, E.inOut);
    cam(shots[0], lerp(800, 924, a1), lerp(450, 760, a1), lerp(1, 1.3, a1));
    // shot 2: the reply
    const a2 = P(t, 52.4, 57.6, E.lin);
    cam(shots[1], 924, lerp(1180, 1300, a2), lerp(1.26, 1.32, a2));
    // shot 3: review
    const a3 = P(t, 57.8, 61.8, E.inOut);
    cam(shots[2], lerp(800, 1000, a3), lerp(450, 420, a3), lerp(1, 1.22, a3));
    const d2 = P(t, 52.2, 52.8, E.inOut), d3 = P(t, 57.3, 57.9, E.inOut);
    shots[0].img.style.opacity = (1 - d2).toFixed(3);
    shots[1].img.style.opacity = (d2 * (1 - d3)).toFixed(3);
    shots[2].img.style.opacity = d3.toFixed(3);
    animWords(caps[0], t, 48.3, 51.9, { dy: 36 });
    animWords(caps[1], t, 52.7, 57.0, { dy: 36 });
    animWords(caps[2], t, 57.8, 62.0, { dy: 36 });
    void bar;
  };
});

// ================================================================ 5. The numbers (62.2 - 80.4)
scene(62.2, 80.4, { background: "#0B1B29" }, (R) => {
  const g1 = el("div", "abs", R, null, { inset: "-300px", background: "radial-gradient(circle at 30% 30%, rgba(31,91,240,.40), rgba(11,27,41,0) 45%)" });
  const g2 = el("div", "abs", R, null, { inset: "-300px", background: "radial-gradient(circle at 75% 75%, rgba(123,109,255,.28), rgba(11,27,41,0) 45%)" });
  const big = (top) => el("div", "abs center headline gradLight", R, "", { top, fontSize: "270px", letterSpacing: "-0.045em" });
  const n1 = big("200px"), n2 = big("230px"), n3 = big("230px"), n4 = big("230px");
  const c1 = words(R, "of personal details hidden in letters it had never seen.", { top: "540px", left: "0", right: "0", fontSize: "44px", fontWeight: "400", color: "#D6DEF0" }, "");
  const mkBar = (top, name, color) => {
    const r = el("div", "barrow", R, `<em></em>${name}<div class="track"><div class="fill"></div></div>`, { top });
    const f = r.querySelector(".fill");
    f.style.background = color;
    return { r, f, v: r.querySelector("em") };
  };
  const b1 = mkBar("680px", "Privacy Gateway", "linear-gradient(90deg,#1F5BF0,#7FA2FF)");
  const b2 = mkBar("790px", "Rules alone", "#5B6B82");
  const c2 = words(R, "as many names caught as with rules alone.", { top: "580px", left: "0", right: "0", fontSize: "44px", fontWeight: "400", color: "#D6DEF0" }, "");
  const c3 = words(R, "of personal details hidden in German, French and Spanish letters.", { top: "580px", left: "0", right: "0", fontSize: "44px", fontWeight: "400", color: "#D6DEF0" }, "");
  const c4 = words(R, "of broken-up ID numbers still caught. Rules alone: 8%.", { top: "580px", left: "0", right: "0", fontSize: "44px", fontWeight: "400", color: "#D6DEF0" }, "");
  const head = words(R, "And it all runs on your own machine.", { top: "190px", left: "0", right: "0", fontSize: "62px" });
  const T = [
    ["6", "languages, including Hindi and Hinglish"],
    ["18", "kinds of personal data, Indian and European"],
    ["&lt;2 s", "to protect a letter, on a laptop"],
    ["0", "internet connections needed to find personal data"],
  ].map(([b, s], i) => el("div", "tile", R, `<b class="gradLight">${b}</b><span>${s}</span>`, { left: `${120 + i * 430}px`, top: "390px" }));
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
    const kc = P(t, 62.2, 63.05, E.inOut);
    R.style.clipPath = kc < 1 ? `circle(${(kc * 120).toFixed(2)}% at 50% 50%)` : "none";
    g1.style.transform = `translate(${Math.sin(t * 0.25) * 80}px, ${Math.cos(t * 0.2) * 60}px)`;
    g2.style.transform = `translate(${Math.cos(t * 0.22) * 90}px, ${Math.sin(t * 0.3) * 50}px)`;
    num(n1, t, 62.9, 64.7, 0, 93.1, (v) => `${v.toFixed(1)}%`, 67.0);
    animWords(c1, t, 63.7, 67.0, { dy: 26, blur: 12, stagger: 0.05 });
    [[b1, 93.1, 64.9], [b2, 68.7, 65.15]].forEach(([b, val, at]) => {
      const k = P(t, at, at + 1.3, E.out5);
      b.f.style.width = `${(val * k).toFixed(2)}%`;
      b.v.textContent = `${(val * k).toFixed(1)}%`;
      const o = P(t, at - 0.2, at + 0.3) * (1 - P(t, 67.0, 67.4, E.in3));
      b.r.style.opacity = o.toFixed(3);
      b.r.style.transform = `translateY(${(1 - P(t, at - 0.2, at + 0.5, E.expo)) * 30}px)`;
    });
    num(n2, t, 67.55, 68.7, 1, 2.5, (v) => `${v.toFixed(1)}×`, 69.75);
    animWords(c2, t, 67.9, 69.75, { dy: 26, blur: 12, stagger: 0.05 });
    num(n3, t, 70.05, 71.0, 0, 98, (v) => `${Math.round(v)}%+`, 72.25);
    animWords(c3, t, 70.4, 72.25, { dy: 26, blur: 12, stagger: 0.04 });
    num(n4, t, 72.55, 73.5, 0, 91, (v) => `${Math.round(v)}%`, 74.75);
    animWords(c4, t, 72.9, 74.75, { dy: 26, blur: 12, stagger: 0.04 });
    animWords(head, t, 75.1, 79.4, { dy: 36 });
    T.forEach((e, i) => {
      const k = P(t, 75.6 + i * 0.2, 76.6 + i * 0.2, E.expo);
      const x = P(t, 79.3 + i * 0.05, 79.8 + i * 0.05, E.in3);
      e.style.opacity = (k * (1 - x)).toFixed(3);
      e.style.transform = `translateY(${((1 - k) * 80 - x * 30).toFixed(1)}px) scale(${lerp(0.94, 1, k)})`;
      e.style.filter = blur((1 - k) * 14 + x * 10);
    });
  };
});

// ================================================================ 6. Trust (79.6 - 85.4)
scene(79.6, 85.4, { background: "radial-gradient(circle at 50% 30%, #ffffff 0%, #F7FAFF 60%, #EAF1FF 100%)" }, (R) => {
  const title = words(R, [["Built to be ", ""], ["trusted.", "grad"]], { top: "170px", left: "0", right: "0", fontSize: "88px", color: "#0B1B29" });
  const rows = [
    [ICON.lock, "Real values encrypted, and erased after 24 hours."],
    [ICON.shield, "A final check before anything leaves."],
    [ICON.person, "Unsure letters wait for a person."],
    [ICON.list, "Every restore is logged."],
  ].map(([ic, txt], i) => el("div", "row", R, `<span class="ic">${ic}</span><span>${txt}</span>`, { left: "540px", top: `${370 + i * 120}px` }));
  return (t) => {
    const kc = P(t, 79.6, 80.45, E.inOut);
    R.style.clipPath = kc < 1 ? `circle(${(kc * 120).toFixed(2)}% at 50% 50%)` : "none";
    animWords(title, t, 80.35, 84.8, { stagger: 0.12, dy: 46 });
    rows.forEach((r, i) => {
      const k = P(t, 81.0 + i * 0.38, 82.0 + i * 0.38, E.expo);
      const x = P(t, 84.6 + i * 0.04, 85.1 + i * 0.04, E.in3);
      r.style.opacity = (k * (1 - x)).toFixed(3);
      r.style.transform = `translateX(${((1 - k) * -60).toFixed(1)}px)`;
      r.style.filter = blur((1 - k) * 12 + x * 10);
    });
  };
});

// ================================================================ 7. End card (85.0 - 92.5)
scene(85.0, 92.6, { background: "#ffffff" }, (R) => {
  const title = words(R, [["Privacy ", ""], ["Gateway", "grad"]], { top: "330px", left: "0", right: "0", fontSize: "150px", color: "#0B1B29" });
  const tag = words(R, "Use the best AI. Keep your customers' data at home.", { top: "550px", left: "0", right: "0", fontSize: "46px", fontWeight: "400", color: "#605C5C" }, "");
  const logo = el("img", "abs", R, null, { height: "58px", left: "800px", top: "820px" });
  logo.src = LOGOS + "genai_protos_logo.png";
  const note = el("div", "abs center", R, "Proof of concept · all data shown is synthetic", { top: "920px", fontSize: "22px", color: "#94A3B8", letterSpacing: "0.02em" });
  const veil = el("div", "abs", R, null, { inset: "0", background: "#fff" });
  return (t) => {
    R.style.opacity = P(t, 85.0, 85.4, E.lin).toFixed(3);
    animWords(title, t, 85.4, null, { stagger: 0.16, dy: 60 });
    animWords(tag, t, 86.6, null, { dy: 26, blur: 12, stagger: 0.06 });
    fadeIn(logo, t, 88.0, 89.2);
    logo.style.left = `${960 - logo.offsetWidth / 2}px`;
    fadeIn(note, t, 88.5, 89.6);
    veil.style.opacity = P(t, 91.4, 92.4, E.inOut).toFixed(3);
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
  // draw every scene once so measurements exist
  for (const sc of scenes) {
    sc.root.style.display = "block";
    sc.draw(sc.a + 0.001);
    sc.root.style.display = "none";
  }
  render(0);
  return { duration: DURATION, fonts: [...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family + " " + f.weight) };
}
window.FILM = { ready, render, duration: DURATION };
