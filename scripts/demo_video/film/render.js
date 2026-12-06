// Renders the film frame by frame (film.js is a pure function of time) and encodes it with ffmpeg.
//   node render.js preview 5 12.5 30     -> out/preview_<t>.png
//   node render.js full [fps]            -> out/film_video.mp4 (no sound; music.py + mux add the music)
//   FILM=product node render.js ...      -> the product film (product.html), out/product_video.mp4
// FFMPEG must point to an ffmpeg binary (pip install imageio-ffmpeg; see README).
const puppeteer = require("puppeteer-core");
const path = require("path");
const fs = require("fs");
const { spawn } = require("child_process");

const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = path.join(__dirname, "..", "out");
const FILM = process.env.FILM || "";
const URL = "file:///" + path.join(__dirname, FILM ? `${FILM}.html` : "index.html").replace(/\\/g, "/");
const PREFIX = FILM ? `${FILM}_` : "";

(async () => {
  const [mode = "preview", ...rest] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: EDGE,
    headless: "new",
    protocolTimeout: 600000,
    args: ["--allow-file-access-from-files", "--hide-scrollbars", "--force-color-profile=srgb", "--font-render-hinting=none"],
    defaultViewport: { width: 1920, height: 1080, deviceScaleFactor: 1 },
  });
  const page = await browser.newPage();
  page.on("pageerror", (e) => console.log("pageerror:", e.message));
  page.on("console", (m) => m.type() === "error" && console.log("console:", m.text()));
  await page.goto(URL, { waitUntil: "load" });
  const info = await page.evaluate(() => window.FILM.ready());
  console.log("fonts:", info.fonts.join(", "));
  if (info.missing && info.missing.length) console.log("missing images:", info.missing.join(", "));
  const cdp = await page.createCDPSession();
  const grab = async (fmt, q) => Buffer.from((await cdp.send("Page.captureScreenshot", { format: fmt, quality: q, clip: { x: 0, y: 0, width: 1920, height: 1080, scale: 1 } })).data, "base64");

  if (mode === "preview") {
    for (const s of rest) {
      const t = parseFloat(s);
      await page.evaluate((t) => window.FILM.render(t), t);
      fs.writeFileSync(path.join(OUT, `${PREFIX}preview_${s}.png`), await grab("png"));
    }
    console.log("previews:", rest.join(" "));
  } else {
    const fps = parseInt(rest[0] || "30", 10);
    const n = Math.round(info.duration * fps);
    const ff = spawn(process.env.FFMPEG, [
      "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(fps), "-c:v", "mjpeg", "-i", "-",
      "-vf", "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p", "-color_range", "tv", "-colorspace", "bt709",
      "-color_primaries", "bt709", "-color_trc", "bt709", "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-r", String(fps),
      "-movflags", "+faststart", path.join(OUT, FILM ? `${FILM}_video.mp4` : "film_video.mp4"),
    ], { stdio: ["pipe", "inherit", "inherit"] });
    const t0 = Date.now();
    for (let i = 0; i < n; i++) {
      await page.evaluate((t) => window.FILM.render(t), i / fps);
      const buf = await grab("jpeg", 95);
      if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
      if (i % 150 === 0) console.log(`frame ${i}/${n}  ${((Date.now() - t0) / 1000).toFixed(0)} s`);
    }
    ff.stdin.end();
    await new Promise((r) => ff.on("close", r));
    console.log(`done: ${n} frames in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
  }
  await browser.close();
})();
