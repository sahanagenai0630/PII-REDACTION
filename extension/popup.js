// Hide details -> paste into any AI -> paste the answer back -> real details back. Only the gateway is called.
import { getAutoProtect, maskAny, maskFile, pageText, protectSite, restore, safeCopy, setAutoProtect, siteState, status, unprotectSite } from "./shared.js";

const $ = (id) => document.getElementById(id);

function error(msg) {
  $("error").textContent = msg || "";
  $("error").hidden = !msg;
}

const TABS = { hide: ["tabHide", "paneHide"], file: ["tabFile", "paneFile"], back: ["tabBack", "paneBack"] };
function tab(which) {
  for (const [k, [t, p]] of Object.entries(TABS)) {
    $(t).setAttribute("aria-selected", String(k === which));
    $(p).hidden = k !== which;
  }
  error("");
}
$("tabHide").onclick = () => tab("hide");
$("tabFile").onclick = () => tab("file");
$("tabBack").onclick = () => tab("back");

function copy(button, getText) {
  button.onclick = async () => {
    await navigator.clipboard.writeText(getText());
    const was = button.textContent;
    button.textContent = "Copied";
    setTimeout(() => (button.textContent = was), 1400);
  };
}
copy($("copyMasked"), () => $("masked").textContent);
copy($("copyRestored"), () => $("restored").textContent);
copy($("lastCopy"), () => $("lastText").textContent);
copy($("copyFile"), () => $("fileMasked").textContent);

const found = (n) => (n === 0 ? "Nothing personal found." : `${n} personal ${n === 1 ? "detail" : "details"} hidden`);

async function busy(button, word, work) {
  const was = button.textContent;
  button.disabled = true;
  button.textContent = word;
  error("");
  try {
    await work();
  } catch (e) {
    error(e.message);
  } finally {
    button.disabled = false;
    button.textContent = was;
  }
}

$("mask").onclick = () =>
  busy($("mask"), "Hiding…", async () => {
    const text = $("input").value.trim();
    if (!text) return error("Paste some text first.");
    showMasked(await maskAny(text));
  });

function showMasked(r) {
  $("found").textContent = found(r.count);
  $("masked").textContent = r.masked;
  $("maskOut").hidden = false;
  if (r.warn) error("Something that looks personal may still be visible. Please check before pasting.");
}

// whole page: the selection if there is one, else the main part of the page
$("fromPage").onclick = () =>
  busy($("mask"), "Reading the page…", async () => {
    const [t] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!t?.id) return error("No page is open.");
    const page = await pageText(t.id);
    $("input").value = page.text;
    showMasked(await maskAny(page.text));
  });

// files
let fileId = null;
let fileName = "document";
async function protectFile(f) {
  if (!f) return;
  error("");
  $("drop").classList.add("busy");
  $("dropTitle").textContent = `Reading ${f.name}…`;
  try {
    const r = await maskFile(f);
    fileId = r.requestId;
    fileName = f.name.replace(/\.[^.]+$/, "");
    $("fileFound").textContent = `${found(r.count)} · ${r.pages} ${r.pages === 1 ? "page" : "pages"}`;
    $("fileMasked").textContent = r.masked;
    $("fileOut").hidden = false;
    $("dropTitle").textContent = f.name;
    $("dropNote").textContent = "Choose another file";
    if (r.warn) error("Something that looks personal may still be visible somewhere in the file. Please check the safe copy.");
  } catch (e) {
    $("dropTitle").textContent = "Choose or drop a file";
    error(e.message);
  } finally {
    $("drop").classList.remove("busy");
    $("file").value = "";
  }
}
$("file").onchange = (e) => void protectFile(e.target.files[0]);
$("drop").ondragover = (e) => {
  e.preventDefault();
  $("drop").classList.add("over");
};
$("drop").ondragleave = () => $("drop").classList.remove("over");
$("drop").ondrop = (e) => {
  e.preventDefault();
  $("drop").classList.remove("over");
  void protectFile(e.dataTransfer.files[0]);
};
$("dlWord").onclick = () =>
  busy($("dlWord"), "Preparing…", async () => {
    const blob = await safeCopy(fileId, "docx");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${fileName}_safe.docx`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  });

// protect when pressing Send
async function showAuto() {
  $("auto").setAttribute("aria-checked", String(await getAutoProtect()));
}
$("auto").onclick = async (e) => {
  e.preventDefault();
  await setAutoProtect($("auto").getAttribute("aria-checked") !== "true");
  await showAuto();
  await showSite();
};
void showAuto();

$("restore").onclick = () =>
  busy($("restore"), "Working…", async () => {
    const text = $("reply").value.trim();
    if (!text) return error("Paste the AI's answer first.");
    const r = await restore(text);
    $("restored").textContent = r.text;
    $("flags").textContent = r.flagged ? `${r.flagged} placeholder(s) the AI made up were left as they are, never guessed.` : "Only you see this. Every time details are put back, it is logged.";
    $("restoreOut").hidden = false;
  });

$("settings").onclick = () => chrome.runtime.openOptionsPage();
$("lastClose").onclick = async () => {
  $("last").hidden = true;
  await chrome.storage.session.remove("last");
};

(async () => {
  const ok = await status();
  $("status").className = `status ${ok ? "ok" : "bad"}`;
  $("status").querySelector("span").textContent = ok ? "Connected" : "Not connected";
  if (!ok) error("The Privacy Gateway is not reachable. Check that it is running, or the address in Settings.");

  // a result from the right-click menu on a page without the in-page helper
  const { last } = await chrome.storage.session.get("last");
  if (last && Date.now() - last.at < 5 * 60 * 1000) {
    $("last").hidden = false;
    $("lastTitle").textContent = last.kind === "masked" ? `${last.count} personal details hidden` : last.kind === "restored" ? "With the real details" : "That did not work";
    $("lastNote").textContent = last.kind === "masked" ? "Safe to paste into any AI tool." : last.kind === "restored" ? "Only you see this." : "";
    $("lastText").textContent = last.text;
    $("lastCopy").hidden = last.kind === "error";
  }
})();

// ---- this site ------------------------------------------------------------------------------------
async function activeTab() {
  const [t] = await chrome.tabs.query({ active: true, currentWindow: true });
  return t;
}

async function showSite() {
  const t = await activeTab();
  const st = await siteState(t);
  const card = $("site");
  if (st.kind === "none") {
    card.hidden = true;
    return;
  }
  card.hidden = false;
  card.className = `site ${st.kind === "off" ? "off" : "on"}`;
  $("siteTitle").textContent = st.host;
  const btn = $("siteBtn");
  if (st.kind === "off") {
    $("siteNote").textContent = "Not protected yet. One tap and Send is protected here too.";
    btn.hidden = false;
    btn.className = "btn primary";
    btn.textContent = "Protect this site";
  } else {
    $("siteNote").textContent = (await getAutoProtect()) ? "Protected: details are hidden when you press Send" : "Protect button on. Protect on Send is switched off below";
    btn.hidden = st.kind !== "added";
    btn.className = "link";
    btn.textContent = "Stop";
  }
}

$("siteBtn").onclick = async () => {
  error("");
  try {
    const t = await activeTab();
    const st = await siteState(t);
    if (st.kind === "off") {
      await protectSite(t);
      // hide what is already typed in the box, right away
      await chrome.tabs.sendMessage(t.id, { type: "pg-protect-box" }).catch(() => undefined);
    } else if (st.kind === "added") {
      await unprotectSite(t);
    }
  } catch (e) {
    error(e.message);
  }
  await showSite();
};
void showSite();
