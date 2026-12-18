const watchedTabs = new Map();

chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  const url = changeInfo.url || tab.url || "";
  if (url.startsWith("https://") && url.includes(":8443")) {
    watchedTabs.set(tabId, url);
  }
});

chrome.tabs.onRemoved.addListener((tabId) => {
  watchedTabs.delete(tabId);
});

setInterval(async () => {
  for (const [tabId, targetUrl] of watchedTabs.entries()) {
    try {
      const tab = await chrome.tabs.get(tabId);
      if (!tab || !tab.url) continue;
      if (tab.url.startsWith("chrome-error://") || tab.title?.includes("can’t be reached")) {
        const origin = new URL(targetUrl).origin;
        const res = await fetch(`${origin}/api/auth/status`, { cache: "no-store" });
        if (res.ok) {
          chrome.tabs.update(tabId, { url: targetUrl });
        }
      }
    } catch (_) {}
  }
}, 4000);
