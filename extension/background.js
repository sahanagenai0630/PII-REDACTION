// Right-click menus, and the work behind the in-page Protect button. Text goes only to the company's gateway.
import { chatKey, forgetTab, mask, maskAny, pageText, restore } from "./shared.js";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: "pg-mask", title: "Hide personal details", contexts: ["selection", "editable"] });
    chrome.contextMenus.create({ id: "pg-restore", title: "Put the real details back", contexts: ["selection"] });
    chrome.contextMenus.create({ id: "pg-page", title: "Hide personal details on this page", contexts: ["page"] });
  });
});

/** Show a result: in the page when the in-page helper is there, otherwise in the toolbar popup. */
async function show(tabId, result) {
  await chrome.storage.session.set({ last: { ...result, at: Date.now() } });
  try {
    await chrome.tabs.sendMessage(tabId, { type: "pg-show", result });
  } catch {
    try {
      await chrome.action.openPopup();
    } catch {
      // older browsers: the result waits in the popup until the user opens it
    }
  }
}

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  const text = info.selectionText || "";
  if (!tab?.id) return;
  if (info.menuItemId === "pg-page") {
    try {
      const page = await pageText(tab.id);
      const r = await maskAny(page.text);
      await show(tab.id, { kind: "masked", text: r.masked, count: r.count, warn: r.warn });
    } catch (e) {
      await show(tab.id, { kind: "error", text: e.message });
    }
    return;
  }
  if (!text) {
    // right-click inside an AI tool's message box with nothing selected: protect the whole box
    if (info.menuItemId === "pg-mask") chrome.tabs.sendMessage(tab.id, { type: "pg-protect-box" }).catch(() => undefined);
    return;
  }
  try {
    if (info.menuItemId === "pg-mask") {
      const r = await mask(text, chatKey(tab.id, tab.url));
      await show(tab.id, { kind: "masked", text: r.masked, count: r.count, warn: r.warn });
    } else if (info.menuItemId === "pg-restore") {
      const r = await restore(text);
      await show(tab.id, { kind: "restored", text: r.text, count: r.restored, flagged: r.flagged });
    }
  } catch (e) {
    await show(tab.id, { kind: "error", text: e.message });
  }
});

// The in-page Protect button asks here, so the page never talks to the gateway itself.
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg?.type === "pg-mask") {
    mask(msg.text, sender.tab ? chatKey(sender.tab.id, sender.url || sender.tab.url) : undefined)
      .then((r) => reply({ ok: true, ...r }))
      .catch((e) => reply({ ok: false, error: e.message }));
    return true;
  }
  if (msg?.type === "pg-restore") {
    restore(msg.text)
      .then((r) => reply({ ok: true, ...r }))
      .catch((e) => reply({ ok: false, error: e.message }));
    return true;
  }
  return false;
});

// A closed tab ends its conversation.
chrome.tabs.onRemoved.addListener((tabId) => {
  forgetTab(tabId).catch(() => undefined);
});
