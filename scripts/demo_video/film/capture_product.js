// Stills of every product feature, for the product film and the documents. Synthetic examples only.
//   node film/capture_product.js [outDir] [all|app|protect|rest|ext]   (protect: up to the spreadsheet; rest: from the bank statement on)     (DSF=2 for film stills; default out/product)
// Needs the gateway on http://localhost:8000 (python scripts/demo.py) with the local AI running, and Edge.
// Start from a fresh gateway so To check holds a single example. Then, for the documents:
//   python film/copy_stills.py   (out/product -> docs/mvp/screens, full 2x resolution)
const puppeteer = require("puppeteer-core");
const fs = require("fs");
const path = require("path");
const EXT = path.resolve(__dirname, "../../../extension");
const OUT = process.argv[2] || path.join(__dirname, "..", "out", "product");
const ONLY = process.argv[3] || "all";
const LETTER = path.join(OUT, "letter.txt"); // synthetic, for the extension's File tab
const APP = "http://localhost:8000";
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
fs.mkdirSync(OUT, { recursive: true });
fs.writeFileSync(
  LETTER,
  ["Subject: Change of address", "", "Dear team,", "",
    "I am Priya Nair, policy holder. Please update my address to 14 Lake View Road, Kochi 682020.",
    "My phone is +91 98470 33121 and my email is priya.nair@example.com.",
    "My PAN is BKNPN4821K. Please confirm by letter.", "", "Regards,", "Priya Nair", ""].join("\n"),
);

async function waitText(p, t, timeout = 300000) {
  await p.waitForFunction((x) => document.body.innerText.includes(x), { timeout }, t);
}
async function clickText(p, sel, t) {
  const ok = await p.evaluate(
    (s, x) => {
      const el = [...document.querySelectorAll(s)].find((e) => e.innerText.trim().includes(x) && !e.disabled);
      if (el) el.click();
      return Boolean(el);
    },
    sel,
    t,
  );
  if (!ok) throw new Error("no " + sel + " with " + t);
}
const shot = (p, name) => p.screenshot({ path: path.join(OUT, name + ".png") });
async function el(p, sel, name) {
  await p.addStyleTag({ content: "nav[aria-label] { visibility: hidden !important }" }).catch(() => {});
  const h = await p.$(sel);
  await h.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await wait(500);
  await h.screenshot({ path: path.join(OUT, name + ".png") });
  await p.evaluate(() => document.querySelectorAll("style").forEach((s) => s.textContent.includes("visibility: hidden !important") && s.remove()));
}
const EX = "select[aria-label='Try an example']";

const CHAT = `<!doctype html><html><head><title>Any AI chat</title><style>
body{font-family:system-ui;background:#f4f4f5;margin:0;display:grid;place-items:center;height:100vh}
.c{width:760px;background:#fff;border-radius:24px;padding:16px;box-shadow:0 6px 30px #0001} textarea{width:100%;height:70px;border:0;font-size:17px;outline:none;resize:none}
.row{display:flex;justify-content:flex-end} .send{border:0;border-radius:50%;width:42px;height:42px;background:#111;color:#fff;font-size:20px}
#log{width:760px;display:grid;gap:10px;margin-bottom:14px} #log p{justify-self:end;max-width:80%;background:#e9e9ec;padding:10px 14px;border-radius:18px;margin:0;font-size:15.5px}</style></head>
<body><div><div id="log"></div><div class="c"><textarea placeholder="Message the AI"></textarea><div class="row"><button class="send" aria-label="Send">&#8593;</button></div></div></div>
<script>window.sent=[];const t=document.querySelector("textarea");function send(){const v=t.value.trim();if(!v)return;window.sent.push(v);const d=document.createElement("p");d.textContent=v;document.getElementById("log").appendChild(d);t.value="";}
t.addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();send();}});document.querySelector(".send").addEventListener("click",send);</script></body></html>`;

(async () => {
  const b = await puppeteer.launch({
    executablePath: "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    headless: "new",
    protocolTimeout: 900000, // the local AI can take minutes on a laptop CPU
    args: [`--disable-extensions-except=${EXT}`, `--load-extension=${EXT}`],
    defaultViewport: { width: 1440, height: 900, deviceScaleFactor: Number(process.env.DSF || 1) },
  });
  const swt = await b.waitForTarget((t) => t.type() === "service_worker" && t.url().startsWith("chrome-extension://"), { timeout: 15000 });
  const extId = new URL(swt.url()).host;
  const p = await b.newPage();
  p.on("pageerror", (e) => console.log("PAGE ERROR", e.message));

  if (ONLY === "all" || ONLY === "app" || ONLY === "rest" || ONLY === "protect") {
   if (ONLY !== "rest") {
    await p.goto(APP + "/#/protect", { waitUntil: "networkidle0" });
    await wait(800);
    await shot(p, "01_start_empty");
    await p.select(EX, "mvp:us_retail_review");
    await waitText(p, "personal details hidden", 30000);
    await wait(800);
    await shot(p, "02_details_hidden_on_paste");
    await clickText(p, "button", "Draft a reply");
    await wait(1600);
    await shot(p, "03_tracker");
    await waitText(p, "Your reply is ready", 300000);
    await wait(600);
    await el(p, "[aria-label='Answer']", "04_answer_real_details");
    await p.type("input[aria-label='Follow-up question']", "Who is Tyler in this story?");
    await p.keyboard.press("Enter");
    await wait(1200);
    await p.waitForFunction(() => !document.body.innerText.includes("Hiding your question, then asking"), { timeout: 180000 });
    await wait(600);
    await el(p, "[aria-label='Follow-up questions']", "05_follow_up");
    await clickText(p, "button", "How it was protected");
    await wait(900);
    await el(p, "[aria-label='What the AI saw']", "06_what_the_ai_saw");
    console.log("app: protect done");

    await p.select(EX, "sheet");
    await waitText(p, "Read every row", 60000);
    await wait(500);
    await shot(p, "07_spreadsheet_ready");
    await clickText(p, "button", "Read every row");
    await waitText(p, "Every row read", 180000);
    await wait(900);
    await shot(p, "08_spreadsheet_rows");
    console.log("app: sheet done");
   } else {
    await p.goto(APP + "/#/protect", { waitUntil: "networkidle0" });
   }

   if (ONLY !== "protect") {
    await p.select(EX, "mvp:statement");
    await waitText(p, "personal details hidden", 30000);
    await clickText(p, "button", "Summarise");
    await waitText(p, "How it was protected", 600000);
    await wait(800);
    await el(p, "[aria-label='Answer']", "09_bank_statement_summary");
    console.log("app: statement done");

    await p.select(EX, "mvp:prompt_injection");
    await waitText(p, "personal details hidden", 30000);
    await clickText(p, "button", "What do they want?");
    await waitText(p, "How it was protected", 600000);
    await wait(800);
    await shot(p, "10_trick_message");

    await p.goto(APP + "/#/check", { waitUntil: "networkidle0" });
    await wait(600);
    const ex = await p.evaluate(() => [...document.querySelectorAll("button")].some((e) => e.innerText.includes("See an example")));
    if (ex) {
      await clickText(p, "button", "See an example");
      await waitText(p, "Looks good, send it", 60000);
    }
    await wait(800);
    await shot(p, "11_to_check");

    await p.goto(APP + "/#/words", { waitUntil: "networkidle0" });
    await wait(1200);
    await shot(p, "12_your_words");

    await p.goto(APP + "/#/results", { waitUntil: "networkidle0" });
    await wait(1200);
    await shot(p, "13_results");
    await clickText(p, "button", "Any content");
    await wait(1200);
    await shot(p, "14_results_any_content");

    await p.goto(APP + "/#/how", { waitUntil: "networkidle0" });
    await wait(1200);
    await shot(p, "15_how_it_works");

    await p.goto(APP + "/#/extension", { waitUntil: "networkidle0" });
    await wait(1200);
    await shot(p, "16_extension_page");
    console.log("app: pages done");
   }
  }

  if (ONLY === "all" || ONLY === "ext") {
    const id = extId;
    const chat = await b.newPage();
    await chat.setViewport({ width: 1100, height: 700, deviceScaleFactor: Number(process.env.DSF || 1) });
    await chat.setRequestInterception(true);
    chat.on("request", (r) => (r.url().startsWith(APP + "/any-ai-chat") ? r.respond({ status: 200, contentType: "text/html", body: CHAT }) : r.continue()));
    await chat.goto(APP + "/any-ai-chat", { waitUntil: "load" });
    await chat.type("textarea", "Hi, I am Priya Nair and my phone is +91 98470 33121.");

    const pop = await b.newPage();
    await pop.goto(`chrome-extension://${id}/popup.html`, { waitUntil: "load" });
    const tabId = await pop.evaluate(async () => {
      const me = await chrome.tabs.getCurrent();
      return (await chrome.tabs.query({})).filter((x) => x.id !== me.id && (x.url || "").includes("any-ai-chat"))[0]?.id;
    });
    await pop.evaluateOnNewDocument((tid) => {
      const q = chrome.tabs.query.bind(chrome.tabs);
      chrome.tabs.query = async (o) => (o && o.active ? [await chrome.tabs.get(tid)] : q(o));
    }, tabId);
    await pop.setViewport({ width: 400, height: 640, deviceScaleFactor: Number(process.env.DSF || 1) });
    await pop.reload({ waitUntil: "load" });
    await pop.waitForFunction(() => !document.body.innerText.includes("Checking"), { timeout: 15000 }).catch(() => {});
    await wait(600);
    await pop.screenshot({ path: path.join(OUT, "17_ext_popup_protect_site.png") });
    await pop.click("#siteBtn");
    await wait(4000);
    await pop.screenshot({ path: path.join(OUT, "18_ext_popup_protected.png") });

    await chat.bringToFront();
    await chat.type("textarea", "x");
    await chat.keyboard.press("Backspace");
    await chat.click(".send");
    await chat.waitForFunction(() => window.sent.length > 0, { timeout: 30000 });
    await chat.click("textarea");
    await chat.type("textarea", "My colleague Arjun Mehta will call from +91 98201 44551.");
    await wait(800);
    await chat.screenshot({ path: path.join(OUT, "18b_ext_chat_before_send.png") }); // real details in the box, before Send
    await chat.keyboard.press("Enter");
    await chat.waitForFunction(() => window.sent.length > 1, { timeout: 30000 });
    await chat.type("textarea", "Please draft a note to Priya Nair, copying Arjun Mehta.");
    await chat.click(".send");
    await chat.waitForFunction(() => window.sent.length > 2, { timeout: 30000 });
    await wait(1500);
    await chat.screenshot({ path: path.join(OUT, "19_ext_chat_placeholders_only.png") });
    console.log("sent:", JSON.stringify(await chat.evaluate(() => window.sent)));

    await pop.bringToFront();
    await pop.reload({ waitUntil: "load" });
    await wait(700);
    await pop.click("#tabBack");
    await pop.type("#reply", "Dear [NAME_1], [NAME_2] will call you on [PHONE_2] today. We also have [PHONE_1] on file.");
    await pop.click("#restore");
    await pop.waitForFunction(() => !document.getElementById("restoreOut").hidden || !document.getElementById("error").hidden, { timeout: 30000 });
    await wait(500);
    await pop.screenshot({ path: path.join(OUT, "20_ext_put_back.png") });
    console.log("restored:", await pop.$eval("#restored", (e) => e.textContent), await pop.$eval("#error", (e) => (e.hidden ? "" : e.textContent)));

    await pop.click("#tabFile");
    const [fc] = await Promise.all([pop.waitForFileChooser(), pop.click("#drop")]);
    await fc.accept([LETTER]);
    await pop.waitForFunction(() => !document.getElementById("fileOut").hidden || !document.getElementById("error").hidden, { timeout: 60000 });
    await wait(500);
    await pop.screenshot({ path: path.join(OUT, "21_ext_file.png") });

    const opt = await b.newPage();
    await opt.setViewport({ width: 900, height: 560, deviceScaleFactor: Number(process.env.DSF || 1) });
    await opt.goto(`chrome-extension://${id}/options.html`, { waitUntil: "load" });
    await wait(800);
    await opt.screenshot({ path: path.join(OUT, "22_ext_settings.png") });
    console.log("ext done");
  }
  await b.close();
})().catch((e) => {
  console.error("FAILED", e.message);
  process.exit(1);
});
