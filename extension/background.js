// Right-click "Hide personal details" on selected text: keep the selection for the popup, then open it.
chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: "pg-mask", title: "Hide personal details", contexts: ["selection"] });
});

chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== "pg-mask" || !info.selectionText) return;
  // session storage: cleared when the browser closes, never synced
  await chrome.storage.session.set({ pending: info.selectionText });
  try {
    await chrome.action.openPopup();
  } catch {
    // older Chrome: the user clicks the toolbar icon; the text is waiting there
  }
});
