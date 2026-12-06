// Captures sharp stills of the real app for the film (2x pixel density), plus the boxes of the parts the
// film zooms into. Needs the gateway on BASE (python scripts/demo.py --port 8010) and the local AI running.
// Output: scripts/demo_video/out/shots/*.png and boxes.json (git-ignored).
const puppeteer = require("puppeteer-core");
const fs = require("fs");
const path = require("path");

const BASE = process.env.BASE || "http://127.0.0.1:8010";
const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = path.join(__dirname, "..", "out", "shots");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await puppeteer.launch({
    executablePath: EDGE,
    headless: "new",
    protocolTimeout: 900000,
    args: ["--hide-scrollbars"],
    defaultViewport: { width: 1600, height: 900, deviceScaleFactor: 2 },
  });
  const page = await browser.newPage();
  const boxes = {};
  const box = async (name, sel) => {
    const el = await page.$(sel);
    if (!el) return;
    const b = await el.boundingBox();
    const sy = await page.evaluate(() => window.scrollY);
    boxes[name] = { x: b.x, y: b.y + sy, w: b.width, h: b.height };
  };
  const shotFull = async (name) => {
    await page.evaluate(() => window.scrollTo(0, 0));
    await sleep(500);
    await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
    const h = await page.evaluate(() => document.documentElement.scrollHeight);
    boxes[`${name}__page`] = { w: 1600, h };
  };

  await page.goto(`${BASE}/#/live`, { waitUntil: "domcontentloaded", timeout: 120000 });
  await page.waitForSelector('select[aria-label="Sample letter"] option[value="claim"]', { timeout: 120000 });
  await page.select('select[aria-label="Sample letter"]', "claim");
  await sleep(2500);
  await shotFull("letter");
  await box("letter_input", 'section[aria-label="Letter"]');

  // one warm-up so masking is quick, then the real run
  await page.click("button::-p-text(Protect and send)");
  await page.waitForSelector('section[aria-label="What the AI received"]', { visible: true, timeout: 600000 });
  await sleep(1200);
  await shotFull("masked");
  await box("masked_section", 'section[aria-label="What the AI received"]');
  await box("letter_input2", 'section[aria-label="Letter"]');

  await page.waitForFunction(() => ![...document.querySelectorAll("button")].some((b) => b.textContent.includes("Working")), {
    timeout: 900000,
    polling: 1000,
  });
  await sleep(1500);
  await shotFull("reply");
  await box("reply_section", 'section[aria-label="Reply"]');
  await box("masked_section2", 'section[aria-label="What the AI received"]');

  await page.click("button::-p-text(As the AI wrote it)");
  await sleep(800);
  await shotFull("reply_ai");
  await page.click("button::-p-text(With real values)");
  await sleep(500);

  await page.goto(`${BASE}/#/review`, { waitUntil: "domcontentloaded" });
  await sleep(3500);
  await shotFull("review");

  await page.goto(`${BASE}/#/results`, { waitUntil: "domcontentloaded" });
  await sleep(3500);
  await shotFull("results");

  await page.goto(`${BASE}/#/about`, { waitUntil: "domcontentloaded" });
  await sleep(3000);
  await shotFull("about");

  fs.writeFileSync(path.join(OUT, "boxes.json"), JSON.stringify(boxes, null, 1));
  console.log("ok", Object.keys(boxes).join(", "));
  await browser.close();
})();
