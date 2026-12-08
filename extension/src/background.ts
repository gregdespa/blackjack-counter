// Service worker: only opens the side panel when the toolbar icon is clicked. No network access, no content scripts.
chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch((e) => console.error('sidePanel behaviour', e))
})
