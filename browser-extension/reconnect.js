(() => {
  const HEALTH_URL = `${window.location.origin}/api/auth/status`;
  let offlineBanner = null;
  let wasOffline = false;

  function showBanner(msg, color = "#f39c12") {
    if (!offlineBanner) {
      offlineBanner = document.createElement("div");
      offlineBanner.style.cssText =
        "position:fixed;bottom:14px;right:14px;z-index:999999;padding:10px 16px;border-radius:8px;font-family:sans-serif;font-size:13px;font-weight:600;color:#111;box-shadow:0 6px 20px rgba(0,0,0,0.45);transition:opacity 0.2s;";
      document.body.appendChild(offlineBanner);
    }
    offlineBanner.style.background = color;
    offlineBanner.textContent = msg;
    offlineBanner.style.opacity = "1";
  }

  async function checkConnection() {
    try {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 3000);
      const res = await fetch(HEALTH_URL, {
        method: "GET",
        cache: "no-store",
        credentials: "same-origin",
        signal: ctrl.signal,
      });
      clearTimeout(timer);
      if (res.ok && wasOffline) {
        wasOffline = false;
        showBanner("Dolphin NAS is back online — reconnecting...", "#2ecc71");
        setTimeout(() => window.location.reload(), 600);
      }
    } catch (_) {
      wasOffline = true;
      showBanner("Dolphin NAS restarting or offline — auto-reconnecting...", "#f39c12");
    }
  }

  setInterval(checkConnection, 3500);
})();
