// Puts the "held for review" sample through Redact, then captures the Review page with it open.
const puppeteer = require("puppeteer-core");
const path = require("path");
const BASE = process.env.BASE || "http://127.0.0.1:8010";
const OUT = path.join(__dirname, "..", "out", "shots");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  const browser = await puppeteer.launch({
    executablePath: "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    headless: "new", protocolTimeout: 600000, args: ["--hide-scrollbars"],
    defaultViewport: { width: 1600, height: 900, deviceScaleFactor: 2 },
  });
  const page = await browser.newPage();
  await page.goto(`${BASE}/#/review`, { waitUntil: "domcontentloaded" });
  await sleep(3000);
  await page.click("button::-p-text(held for review)");
  await sleep(2500);
  await page.click("button::-p-text(Protect and send)");
  await page.waitForFunction(() => document.body.innerText.includes("Held for a person to check"), { timeout: 300000 });
  await sleep(1200);
  await page.screenshot({ path: path.join(OUT, "held.png") });
  await page.goto(`${BASE}/#/review`, { waitUntil: "domcontentloaded" });
  await sleep(3000);
  const first = await page.$('aside[aria-label="Held letters"] button');
  if (first) await first.click();
  await sleep(2000);
  await page.screenshot({ path: path.join(OUT, "review.png") });
  console.log("ok");
  await browser.close();
})();
