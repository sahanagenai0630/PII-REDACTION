// Hide details -> paste into any AI -> paste the answer back -> real details back. Only the gateway is called.
import { mask, restore, status } from "./shared.js";

const $ = (id) => document.getElementById(id);

function error(msg) {
  $("error").textContent = msg || "";
  $("error").hidden = !msg;
}

function tab(which) {
  const hide = which === "hide";
  $("tabHide").setAttribute("aria-selected", String(hide));
  $("tabBack").setAttribute("aria-selected", String(!hide));
  $("paneHide").hidden = !hide;
  $("paneBack").hidden = hide;
  error("");
}
$("tabHide").onclick = () => tab("hide");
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
    const r = await mask(text);
    $("found").textContent = r.count === 0 ? "Nothing personal found." : `${r.count} personal ${r.count === 1 ? "detail" : "details"} hidden`;
    $("masked").textContent = r.masked;
    $("maskOut").hidden = false;
    if (r.warn) error("Something that looks personal may still be visible. Please check before pasting.");
  });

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
