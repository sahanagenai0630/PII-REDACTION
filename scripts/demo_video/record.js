// Records the Privacy Gateway demo: real app, drawn cursor, frames with timestamps, scene markers.
const puppeteer = require("puppeteer-core");
const fs = require("fs");
const path = require("path");

const BASE = process.env.BASE || "http://127.0.0.1:8010";
const OUT = path.join(__dirname, "out");
const FRAMES = path.join(OUT, "frames");
const DUR = JSON.parse(fs.readFileSync(path.join(OUT, "durations.json"), "utf8").replace(/^﻿/, "")); // PowerShell writes a BOM
const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";

const CURSOR_JS = `
(() => {
  if (window.__cursor) return;
  const install = () => {
    const c = document.createElement('div');
    c.id = '__democursor';
    c.innerHTML = '<svg width="28" height="28" viewBox="0 0 24 24"><path d="M4 2 L4 20 L9 15.5 L12.5 22 L15.5 20.6 L12.2 14.2 L18.5 14 Z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    Object.assign(c.style, {position:'fixed', left:'0px', top:'0px', zIndex:2147483647, pointerEvents:'none', transform:'translate(700px,420px)', filter:'drop-shadow(0 2px 3px rgba(0,0,0,.35))'});
    document.body.appendChild(c);
    let x = 700, y = 420;
    window.__cursor = {
      move(tx, ty, ms) {
        const sx = x, sy = y, t0 = performance.now();
        return new Promise(res => {
          const step = now => {
            const k = Math.min(1, (now - t0) / ms), e = k < .5 ? 4*k*k*k : 1 - Math.pow(-2*k + 2, 3) / 2;
            x = sx + (tx - sx) * e; y = sy + (ty - sy) * e;
            c.style.transform = 'translate(' + x + 'px,' + y + 'px)';
            k < 1 ? requestAnimationFrame(step) : res();
          };
          requestAnimationFrame(step);
        });
      },
      ripple() {
        const r = document.createElement('div');
        Object.assign(r.style, {position:'fixed', left:(x-16)+'px', top:(y-16)+'px', width:'32px', height:'32px', borderRadius:'50%', border:'3px solid #1F5BF0', zIndex:2147483646, pointerEvents:'none', opacity:'0.9', transition:'transform .45s ease-out, opacity .45s ease-out'});
        document.body.appendChild(r);
        requestAnimationFrame(() => { r.style.transform = 'scale(1.9)'; r.style.opacity = '0'; });
        setTimeout(() => r.remove(), 600);
      },
      badge(text) {
        let b = document.getElementById('__ffbadge');
        if (!text) { if (b) b.remove(); return; }
        if (!b) { b = document.createElement('div'); b.id = '__ffbadge'; document.body.appendChild(b); }
        b.textContent = text;
        Object.assign(b.style, {position:'fixed', top:'18px', left:'50%', transform:'translateX(-50%)', zIndex:2147483645, background:'#0B1B29', color:'#fff', padding:'10px 18px', borderRadius:'999px', font:'600 15px "Google Sans", system-ui, sans-serif', boxShadow:'0 6px 20px rgba(0,0,0,.25)'});
      },
    };
  };
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', install) : install();
})();`;

const sleep = ms => new Promise(r => setTimeout(r, ms));
const now = () => Date.now() / 1000;

(async () => {
  fs.rmSync(FRAMES, { recursive: true, force: true });
  fs.mkdirSync(FRAMES, { recursive: true });
  const browser = await puppeteer.launch({
    executablePath: EDGE, headless: "new",
    args: ["--window-size=1536,864", "--hide-scrollbars", "--disable-gpu"],
    defaultViewport: { width: 1536, height: 864, deviceScaleFactor: 1.25 },
  });
  const page = await browser.newPage();
  await page.evaluateOnNewDocument(CURSOR_JS);
  await page.goto(`${BASE}/#/live`, { waitUntil: "domcontentloaded", timeout: 120000 });
  await page.waitForSelector('select[aria-label="Sample letter"] option[value="brief"]', { timeout: 120000 });
  await page.evaluate(CURSOR_JS);
  await sleep(2500); // health panel and fonts settle

  const frames = [];
  const cdp = await page.createCDPSession();
  cdp.on("Page.screencastFrame", async f => {
    const file = `f${String(frames.length).padStart(5, "0")}.jpg`;
    fs.writeFileSync(path.join(FRAMES, file), Buffer.from(f.data, "base64"));
    frames.push({ file, ts: f.metadata.timestamp });
    try { await cdp.send("Page.screencastFrameAck", { sessionId: f.sessionId }); } catch {}
  });
  await cdp.send("Page.startScreencast", { format: "jpeg", quality: 92, maxWidth: 1920, maxHeight: 1080, everyNthFrame: 1 });

  const marks = { scenes: {} };
  let curX = 700, curY = 420;
  const center = async sel => {
    const el = await page.waitForSelector(sel, { visible: true, timeout: 600000 });
    await el.scrollIntoView();
    await sleep(350);
    const b = await el.boundingBox();
    return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
  };
  const moveTo = async (x, y, ms = 900) => {
    const steps = Math.max(8, Math.round(ms / 40));
    await Promise.all([page.evaluate((x, y, ms) => window.__cursor.move(x, y, ms), x, y, ms), page.mouse.move(x, y, { steps })]);
    curX = x; curY = y;
  };
  const click = async sel => {
    const p = await center(sel);
    await moveTo(p.x, p.y);
    await sleep(180);
    await page.evaluate(() => window.__cursor.ripple());
    await page.mouse.click(p.x, p.y);
  };
  // scene: mark start, run the actions, then hold until the narration has finished
  const scene = async (id, fn, pad = 0.6) => {
    const t = now();
    marks.scenes[id] = t;
    if (fn) await fn();
    const left = (DUR[id] || 0) + pad - (now() - t);
    if (left > 0) await sleep(left * 1000);
  };
  const smoothScroll = async (dy, ms) => {
    await page.evaluate((dy, ms) => new Promise(res => {
      const s = window.scrollY, t0 = performance.now();
      const st = n => { const k = Math.min(1, (n - t0) / ms); window.scrollTo(0, s + dy * (1 - Math.pow(1 - k, 3))); k < 1 ? requestAnimationFrame(st) : res(); };
      requestAnimationFrame(st);
    }), dy, ms);
  };

  await sleep(800);
  marks.t0 = now();

  await scene("intro", async () => {
    const p = await center("h1");
    await moveTo(p.x + 120, p.y + 40, 1400);
  });

  await scene("letter", async () => {
    const p = await center('select[aria-label="Sample letter"]');
    await moveTo(p.x, p.y, 1000);
    await sleep(200);
    await page.evaluate(() => window.__cursor.ripple());
    await page.select('select[aria-label="Sample letter"]', "claim");
    await sleep(900);
    const t = await center('[aria-label="Letter text"], textarea');
    await moveTo(t.x - 250, t.y - 30, 1300);
    await moveTo(t.x + 150, t.y + 10, 2200);
  });

  await scene("send", async () => {
    await click("button::-p-text(Protect and send)");
  });

  await scene("masked", async () => {
    const p = await center('section[aria-label="What the AI received"]');
    await moveTo(p.x - 300, p.y, 1200);
    await moveTo(p.x + 200, p.y + 10, 2600);
  });

  // the only fast-forwarded part: waiting for the local LLM's reply
  marks.ffStart = now();
  marks.scenes.wait = marks.ffStart;
  await page.evaluate(() => window.__cursor.badge("⏩  Fast-forward: the local AI is writing its reply"));
  await page.waitForFunction(() => ![...document.querySelectorAll("button")].some(b => b.textContent.includes("Working")), { timeout: 900000, polling: 500 });
  await sleep(400);
  await page.evaluate(() => window.__cursor.badge(""));
  marks.ffEnd = now();

  await scene("reply", async () => {
    const p = await center('section[aria-label="Reply"]');
    await moveTo(p.x - 200, p.y + 20, 1400);
    await moveTo(p.x + 150, p.y + 40, 2200);
  });

  await scene("aiview", async () => {
    await click("button::-p-text(As the AI wrote it)");
    await sleep(2600);
    await click("button::-p-text(With real values)");
  });

  await scene("details", async () => {
    await click("button::-p-text(Show details)");
    await sleep(700);
    await smoothScroll(420, 1500);
  });

  await scene("results", async () => {
    await page.evaluate(() => window.scrollTo(0, 0));
    await click("::-p-text(What we found)");
    await sleep(1500);
    // keep moving while the (longer) line plays: findings, then the comparison table, then the weak spots
    await moveTo(520, 420, 1600);
    await smoothScroll(420, 2600);
    await moveTo(760, 520, 1800);
    await sleep(1200);
    await smoothScroll(380, 2600);
    await moveTo(980, 470, 1800);
  });

  await scene("how", async () => {
    await page.evaluate(() => window.scrollTo(0, 0));
    await click("::-p-text(Design and limits)");
    await sleep(1500);
    await smoothScroll(640, 2500);
  }, 1.5);

  marks.end = now();
  await cdp.send("Page.stopScreencast");
  await sleep(300);
  fs.writeFileSync(path.join(OUT, "frames.json"), JSON.stringify(frames));
  fs.writeFileSync(path.join(OUT, "marks.json"), JSON.stringify(marks, null, 1));
  console.log(`frames ${frames.length}, length ${(marks.end - marks.t0).toFixed(1)} s, AI wait ${(marks.ffEnd - marks.ffStart).toFixed(1)} s`);
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
