import { getAutoProtect, getSettings, saveSettings, setAutoProtect, status } from "./shared.js";

const $ = (id) => document.getElementById(id);

(async () => {
  const s = await getSettings();
  $("gateway").value = s.gateway;
  $("key").value = s.key;
})();

$("save").onclick = async () => {
  await saveSettings($("gateway").value, $("key").value);
  $("result").textContent = "Saved. Testing…";
  const ok = await status();
  $("result").textContent = ok ? "Saved. The gateway is reachable." : "Saved, but the gateway is not reachable at this address.";
  $("result").style.color = ok ? "#065f46" : "#b91c1c";
};

async function showAuto() {
  $("auto").setAttribute("aria-checked", String(await getAutoProtect()));
}
$("auto").onclick = async (e) => {
  e.preventDefault();
  await setAutoProtect($("auto").getAttribute("aria-checked") !== "true");
  await showAuto();
};
void showAuto();
