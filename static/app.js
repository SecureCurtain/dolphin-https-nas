let csrfToken = "";
let isSetupMode = false;
let shares = [];
let currentShare = "";
let currentPath = "";
let historyStack = [];
let historyIndex = -1;
let currentItems = [];
let selectedItem = null;
let selectedNames = new Set();
let clipboard = null; // { mode: "copy"|"move", share, paths: [] }
let viewMode = "icons";

const $ = (id) => document.getElementById(id);

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const idx = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / Math.pow(1024, idx)).toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

function joinPath(base, name) {
  return base ? `${base}/${name}` : name;
}

async function apiFetch(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.method && options.method !== "GET" && csrfToken) {
    headers["X-CSRF-Token"] = csrfToken;
  }
  const res = await fetch(url, { ...options, headers, credentials: "same-origin" });
  const isJson = (res.headers.get("content-type") || "").includes("application/json");
  const data = isJson ? await res.json() : null;
  if (!res.ok) {
    throw new Error((data && data.detail) || `Request failed (${res.status})`);
  }
  return data;
}

async function initAuth() {
  try {
    const status = await apiFetch("/api/auth/status");
    if (status.server_name) {
      document.title = `DolphinNAS (${status.server_name})`;
      const brandEl = document.querySelector(".brand-title, h1");
      if (brandEl) brandEl.textContent = `DolphinNAS (${status.server_name})`;
      const setupNameEl = $("setup-server-name");
      if (setupNameEl && !setupNameEl.value) setupNameEl.value = status.server_name;
    }

    isSetupMode = !status.setup_complete;
    if (isSetupMode) {
      $("auth-title").textContent = "First-Time NAS Setup";
      $("setup-share-fields").classList.remove("hidden");
      $("pass-hint").classList.remove("hidden");
      $("auth-submit").textContent = "Create Admin & Start NAS";
      const pathInput = $("setup-share-path");
      if (pathInput && (!pathInput.value || pathInput.value === "~") && status.default_storage_path) {
        pathInput.value = status.default_storage_path;
      }
      $("auth-modal").classList.remove("hidden");
      return;
    }

    $("setup-share-fields").classList.add("hidden");
    $("pass-hint").classList.add("hidden");
    if (status.authenticated) {
      shares = status.shares || [];
      enterApp();
    } else {
      $("auth-title").textContent = "Dolphin NAS Login";
      $("auth-submit").textContent = "Login";
      $("auth-modal").classList.remove("hidden");
    }
  } catch (err) {
    showAuthError(err.message);
  }
}

function showAuthError(msg) {
  $("auth-modal").classList.remove("hidden");
  const el = $("auth-error");
  el.textContent = msg;
  el.classList.remove("hidden");
}

$("auth-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("auth-error").classList.add("hidden");
  const username = $("auth-user").value.trim();
  const password = $("auth-pass").value;
  try {
    if (isSetupMode) {
      const serverName = ($("setup-server-name")?.value || "").trim();
      const shareName = $("setup-share-name").value.trim() || "Home";
      const sharePath = $("setup-share-path").value.trim() || "~";
      const shareId = shareName.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "home";
      await apiFetch("/api/auth/setup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          password,
          server_name: serverName,
          shares: [{ id: shareId, name: shareName, path: sharePath }],
        }),
      });
      if (serverName) {
        document.title = `DolphinNAS (${serverName})`;
        const brandEl = document.querySelector(".brand-title, h1");
        if (brandEl) brandEl.textContent = `DolphinNAS (${serverName})`;
      }
      isSetupMode = false;
    }

    const loginRes = await apiFetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username,
        password,
        totp_code: document.getElementById("login-totp").value.trim(),
      }),
    });

    csrfToken = loginRes.csrf_token;
    $("auth-pass").value = "";
    const status = await apiFetch("/api/auth/status");
    shares = status.shares || [];
    enterApp();
  } catch (err) {
    if (err.message === "2FA_REQUIRED") {
      document.getElementById("login-2fa-wrap").classList.remove("hidden");
      document.getElementById("login-totp").focus();
      showAuthError("Enter your 6-digit authenticator code.");
      return;
    }
    showAuthError(err.message);
  }
});

function enterApp() {
  $("auth-modal").classList.add("hidden");
  $("app-shell").classList.remove("hidden");
  renderPlaces();
  if (shares.length > 0) {
    navigateTo(shares[0].id, "", true);
  }
}

function renderPlaces() {
  const list = $("places-list");
  list.innerHTML = "";
  shares.forEach((s) => {
    const li = document.createElement("li");
    li.textContent = `📁 ${s.name}`;
    if (s.id === currentShare) li.classList.add("active");
    li.addEventListener("click", () => navigateTo(s.id, "", true));
    list.appendChild(li);
  });
}

async function navigateTo(shareId, path, pushHistory = true) {
  try {
    const q = new URLSearchParams({ share: shareId, path });
    const data = await apiFetch(`/api/files/list?${q.toString()}`);
    currentShare = shareId;
    currentPath = path;
    currentItems = data.items || [];
    selectedItem = null;
    selectedNames.clear();
    updateBatchBar();

    if (pushHistory) {
      historyStack = historyStack.slice(0, historyIndex + 1);
      historyStack.push({ share: shareId, path });
      historyIndex = historyStack.length - 1;
    }
    renderPlaces();
    renderBreadcrumbs();
    renderFiles();
    updateDiskBar(data.disk_used, data.disk_total, data.disk_free);
    updateInfoPanel(null);
    updateNavButtons();
  } catch (err) {
    alert(err.message);
  }
}

function updateNavButtons() {
  $("btn-back").disabled = historyIndex <= 0;
  $("btn-forward").disabled = historyIndex >= historyStack.length - 1;
  $("btn-up").disabled = !currentPath;
}

function updateDiskBar(used, total, free) {
  const pct = total > 0 ? Math.min(100, Math.round((used / total) * 100)) : 0;
  $("disk-label").textContent = `${formatBytes(free)} free of ${formatBytes(total)}`;
  $("disk-fill").style.width = `${pct}%`;
}

function renderBreadcrumbs() {
  const bar = $("breadcrumb-bar");
  bar.innerHTML = "";
  const shareObj = shares.find((s) => s.id === currentShare);
  const rootCrumb = document.createElement("span");
  rootCrumb.className = "crumb";
  rootCrumb.textContent = shareObj ? shareObj.name : currentShare;
  rootCrumb.addEventListener("click", () => navigateTo(currentShare, "", true));
  bar.appendChild(rootCrumb);
  if (!currentPath) return;
  let accum = "";
  currentPath.split("/").filter(Boolean).forEach((part) => {
    const sep = document.createElement("span");
    sep.textContent = "›";
    sep.className = "muted";
    bar.appendChild(sep);
    accum = joinPath(accum, part);
    const targetPath = accum;
    const crumb = document.createElement("span");
    crumb.className = "crumb";
    crumb.textContent = part;
    crumb.addEventListener("click", () => navigateTo(currentShare, targetPath, true));
    bar.appendChild(crumb);
  });
}

/* Replace the loop inside renderFiles() with this checkbox-aware version */
function renderFiles() {
  const container = $("file-container");
  container.className = viewMode === "icons" ? "icons-grid" : "details-list";
  container.innerHTML = "";
  const filter = $("search-input").value.trim().toLowerCase();
  const visible = filter
    ? currentItems.filter((it) => it.name.toLowerCase().includes(filter))
    : currentItems;

  visible.forEach((item) => {
    const el = document.createElement("div");
    el.className = "file-item";
    if ((selectedItem && selectedItem.name === item.name) || selectedNames.has(item.name)) {
      el.classList.add("selected");
    }

    const chk = document.createElement("input");
    chk.type = "checkbox";
    chk.className = "item-check";
    chk.checked = selectedNames.has(item.name);
    chk.addEventListener("click", (e) => {
      e.stopPropagation();
      if (chk.checked) selectedNames.add(item.name);
      else selectedNames.delete(item.name);
      updateBatchBar();
      renderFiles();
    });

 const ext = item.name.includes(".") ? item.name.split(".").pop().toLowerCase() : "";
 const isPhoto = !item.is_dir && ["png", "jpg", "jpeg", "gif", "webp"].includes(ext);
 let icon;
 if (isPhoto) {
   icon = document.createElement("img");
   icon.className = "file-thumb";
   icon.loading = "lazy";
   const tq = new URLSearchParams({ share: currentShare, path: joinPath(currentPath, item.name) });
   icon.src = "/api/files/stream?" + tq.toString();
 } else {
   icon = document.createElement("div");
   icon.className = "file-icon";
   icon.textContent = item.is_dir ? "📁" : "📄";
 }

    const name = document.createElement("div");
    name.className = "file-name";
    name.textContent = item.name;

    const size = document.createElement("div");
    size.className = "file-meta";
    size.textContent = item.is_dir ? "Folder" : formatBytes(item.size);

    const mod = document.createElement("div");
    mod.className = "file-meta";
    mod.textContent = new Date(item.modified * 1000).toLocaleString();

    el.append(chk, icon, name, size, mod);

    el.addEventListener("click", (e) => {
      e.stopPropagation();
      if (e.ctrlKey || e.metaKey) {
        if (selectedNames.has(item.name)) selectedNames.delete(item.name);
        else selectedNames.add(item.name);
        updateBatchBar();
      } else {
        selectedNames.clear();
        updateBatchBar();
      }
      selectedItem = item;
      renderFiles();
      updateInfoPanel(item);
    });

    el.addEventListener("dblclick", () => openItem(item));

    el.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      e.stopPropagation();
      selectedItem = item;
      renderFiles();
      updateInfoPanel(item);
      showContextMenu(e.clientX, e.clientY);
    });

    container.appendChild(el);
  });
}

function updateInfoPanel(item) {
  const preview = $("preview-box");
  const meta = $("meta-list");
  preview.innerHTML = "";
  meta.innerHTML = "";
  if (!item) {
    preview.textContent = "Select a file or folder";
    return;
  }
  const ext = item.name.split(".").pop().toLowerCase();
  const isImg = !item.is_dir && ["png", "jpg", "jpeg", "gif", "webp", "svg"].includes(ext);
  if (isImg) {
    const img = document.createElement("img");
    const q = new URLSearchParams({ share: currentShare, path: joinPath(currentPath, item.name) });
    img.src = `/api/files/download?${q.toString()}`;
    preview.appendChild(img);
  } else {
    preview.textContent = item.is_dir ? "📁 Folder" : `📄 ${ext.toUpperCase() || "File"}`;
  }
  const fields = [
    ["Name", item.name],
    ["Type", item.is_dir ? "Directory" : "File"],
    ["Size", item.is_dir ? "--" : formatBytes(item.size)],
    ["Permissions", item.mode || "--"],
    ["Modified", new Date(item.modified * 1000).toLocaleString()],
  ];
  fields.forEach(([k, v]) => {
    const dt = document.createElement("dt");
    dt.textContent = k;
    const dd = document.createElement("dd");
    dd.textContent = v;
    meta.append(dt, dd);
  });
}

const VIDEO_EXTS = new Set(["mp4", "webm", "ogg", "mkv", "mov"]);
const AUDIO_EXTS = new Set(["mp3", "wav", "flac", "aac", "m4a", "opus"]);
const TEXT_EXTS = new Set([
  "txt", "md", "py", "js", "ts", "html", "css", "json", "yaml", "yml",
  "sh", "bash", "zsh", "conf", "ini", "toml", "xml", "csv", "log", "rs", "c", "h", "cpp"
]);

function openItem(item) {
  const fullRel = joinPath(currentPath, item.name);
  if (item.is_dir) {
    navigateTo(currentShare, fullRel, true);
    return;
  }
  const ext = item.name.includes(".") ? item.name.split(".").pop().toLowerCase() : "";
  if (VIDEO_EXTS.has(ext) || AUDIO_EXTS.has(ext)) {
    openMediaPlayer(item.name, fullRel, VIDEO_EXTS.has(ext));
  } else if (ext === "pdf") {
    openPdfViewer(item.name, fullRel);
  } else if (ext === "md") {
    openMarkdownViewer(item.name, fullRel);
  } else if (TEXT_EXTS.has(ext)) {
    openTextEditor(item.name, fullRel);
  } else {
    const q = new URLSearchParams({ share: currentShare, path: fullRel });
    window.location.href = `/api/files/download?${q.toString()}`;
  }
}


function showContextMenu(x, y) {
  const menu = $("context-menu");
  menu.style.left = `${x}px`;
  menu.style.top = `${y}px`;
  menu.classList.remove("hidden");
}

document.addEventListener("click", () => $("context-menu").classList.add("hidden"));

$("context-menu").addEventListener("click", async (e) => {
  const action = e.target.dataset.action;
  if (!action || !selectedItem) return;
  const rel = joinPath(currentPath, selectedItem.name);
  if (action === "open") {
    openItem(selectedItem);
      } else if (action === "edit") {
    openTextEditor(selectedItem.name, rel);
  } else if (action === "download") {
    const q = new URLSearchParams({ share: currentShare, path: rel });
    window.location.href = `/api/files/download?${q.toString()}`;
         } else if (action === "share") {
    openShareLinkModal(selectedItem.name, rel, selectedItem.is_dir);
  } else if (action === "checksum") {
    if (selectedItem.is_dir) {
      alert("Checksums can only be calculated for individual files.");
      return;
  }
    verifyFileChecksum(rel);

  } else if (action === "versions") {
    if (selectedItem.is_dir) {
      alert("Version history applies to individual files.");
      return;
  }
    openVersionsModal(selectedItem.name, rel);

  } else if (action === "rename") {
    const nextName = prompt("Rename to:", selectedItem.name);
    if (!nextName || nextName === selectedItem.name) return;
    await apiFetch("/api/files/rename", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        share: currentShare,
        src_path: rel,
        dest_path: joinPath(currentPath, nextName),
      }),
    });
    navigateTo(currentShare, currentPath, false);
      } else if (action === "compress") {
    await apiFetch("/api/files/compress", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ share: currentShare, path: rel }),
    });
    navigateTo(currentShare, currentPath, false);

  } else if (action === "extract") {
    await apiFetch("/api/files/extract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ share: currentShare, path: rel }),
    });
    navigateTo(currentShare, currentPath, false);

   } else if (action === "delete") {
    if (!confirm(`Move "${selectedItem.name}" to Trash?`)) return;
    await apiFetch("/api/files/trash/move", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ share: currentShare, path: rel }),
    });
    navigateTo(currentShare, currentPath, false);
  }
});


$("btn-back").addEventListener("click", () => {
  if (historyIndex > 0) {
    historyIndex--;
    navigateTo(historyStack[historyIndex].share, historyStack[historyIndex].path, false);
  }
});
$("btn-forward").addEventListener("click", () => {
  if (historyIndex < historyStack.length - 1) {
    historyIndex++;
    navigateTo(historyStack[historyIndex].share, historyStack[historyIndex].path, false);
  }
});
$("btn-up").addEventListener("click", () => {
  if (!currentPath) return;
  const parts = currentPath.split("/").filter(Boolean);
  parts.pop();
  navigateTo(currentShare, parts.join("/"), true);
});
$("btn-home").addEventListener("click", () => navigateTo(currentShare, "", true));
$("btn-view-icons").addEventListener("click", () => {
  viewMode = "icons";
  $("btn-view-icons").classList.add("active");
  $("btn-view-details").classList.remove("active");
  renderFiles();
});
$("btn-view-details").addEventListener("click", () => {
  viewMode = "details";
  $("btn-view-details").classList.add("active");
  $("btn-view-icons").classList.remove("active");
  renderFiles();
});
$("search-input").addEventListener("input", renderFiles);

$("btn-mkdir").addEventListener("click", async () => {
  const folderName = prompt("New folder name:");
  if (!folderName) return;
  await apiFetch("/api/files/mkdir", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ share: currentShare, path: joinPath(currentPath, folderName) }),
  });
  navigateTo(currentShare, currentPath, false);
});

$("btn-download").addEventListener("click", () => {
  if (!selectedItem) {
    alert("Click a file or folder to select it first.");
    return;
  }
  const rel = joinPath(currentPath, selectedItem.name);
  const q = new URLSearchParams({ share: currentShare, path: rel });
  window.location.href = `/api/files/download?${q.toString()}`;
});


$("btn-upload").addEventListener("click", () => $("file-input").click());
$("file-input").addEventListener("change", (e) => uploadFiles(e.target.files));

const dropZone = $("drop-zone");
dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropZone.classList.add("drag-over");
});
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));
dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("drag-over");
  if (e.dataTransfer.files.length > 0) uploadFiles(e.dataTransfer.files);
});

async function uploadFiles(fileList) {
  const banner = $("upload-banner");
  banner.classList.remove("hidden");
  try {
    for (let i = 0; i < fileList.length; i++) {
      const f = fileList[i];
      const relFull = f.webkitRelativePath || "";
      const relDir = relFull.includes("/") ? relFull.split("/").slice(0, -1).join("/") : "";
      banner.textContent = `Uploading ${i + 1}/${fileList.length}: ${relFull || f.name}...`;
      const form = new FormData();
      form.append("share", currentShare);
      form.append("path", currentPath);
      form.append("rel_dir", relDir);
      form.append("file", f);
      await apiFetch("/api/files/upload", { method: "POST", body: form });
    }
    navigateTo(currentShare, currentPath, false);
  } catch (err) {
    alert(`Upload failed: ${err.message}`);
  } finally {
    banner.classList.add("hidden");
    $("file-input").value = "";
    $("folder-input").value = "";
  }
}


let editableShares = [];
$("btn-storage").addEventListener("click", () => {
  editableShares = shares.map((s) => ({ ...s, path: s.path || "" }));
  renderShareEditor();
  $("storage-modal").classList.remove("hidden");
});
$("close-storage-btn").addEventListener("click", () => $("storage-modal").classList.add("hidden"));

function renderShareEditor() {
  const box = $("share-editor-list");
  box.innerHTML = "";
  editableShares.forEach((s, idx) => {
    const row = document.createElement("div");
    row.className = "share-row";
    const info = document.createElement("span");
    info.textContent = `${s.name} (${s.path || "Configured Path"})`;
    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn-danger";
    delBtn.textContent = "Remove";
    delBtn.addEventListener("click", () => {
      editableShares.splice(idx, 1);
      renderShareEditor();
    });
    row.append(info, delBtn);
    box.appendChild(row);
  });
}

$("add-share-btn").addEventListener("click", () => {
  const name = $("new-share-name").value.trim();
  const path = $("new-share-path").value.trim();
  if (!name || !path) return;
  const id = name.toLowerCase().replace(/[^a-z0-9]+/g, "-") + "-" + Date.now().toString().slice(-4);
  editableShares.push({ id, name, path });
  $("new-share-name").value = "";
  $("new-share-path").value = "";
  renderShareEditor();
});

$("save-storage-btn").addEventListener("click", async () => {
  try {
    const res = await apiFetch("/api/admin/shares", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(editableShares),
    });
    shares = res.shares || [];
    $("storage-modal").classList.add("hidden");
    renderPlaces();
    if (shares.length > 0 && !shares.find((s) => s.id === currentShare)) {
      navigateTo(shares[0].id, "", true);
    }
  } catch (err) {
    alert(err.message);
  }
});

$("btn-logout").addEventListener("click", async () => {
  await apiFetch("/api/auth/logout", { method: "POST" });
  csrfToken = "";
  $("app-shell").classList.add("hidden");
  initAuth();
});

/* Media Streaming Player + Continuous Audio Playlist */
let audioQueue = [];
let audioIndex = 0;

function openMediaPlayer(name, relPath, isVideo) {
  const stage = document.getElementById("media-stage");
  const bar = document.getElementById("playlist-bar");
  stage.innerHTML = "";
  document.getElementById("media-title").textContent = name;

  const q = new URLSearchParams({ share: currentShare, path: relPath });
  const mediaEl = document.createElement(isVideo ? "video" : "audio");
  mediaEl.controls = true;
  mediaEl.autoplay = true;
  mediaEl.src = "/api/files/stream?" + q.toString();
  stage.appendChild(mediaEl);

  if (!isVideo) {
    audioQueue = currentItems.filter((it) => {
      const e = it.name.includes(".") ? it.name.split(".").pop().toLowerCase() : "";
      return !it.is_dir && AUDIO_EXTS.has(e);
    });
    audioIndex = Math.max(0, audioQueue.findIndex((it) => it.name === name));
    document.getElementById("playlist-status").textContent =
      "Track " + (audioIndex + 1) + " of " + audioQueue.length;
    bar.classList.remove("hidden");

    mediaEl.addEventListener("ended", () => {
      if (audioIndex + 1 < audioQueue.length) {
        const next = audioQueue[audioIndex + 1];
        openMediaPlayer(next.name, joinPath(currentPath, next.name), false);
      }
    });
  } else {
    bar.classList.add("hidden");
  }

  document.getElementById("media-modal").classList.remove("hidden");
}

document.getElementById("prev-track-btn").addEventListener("click", () => {
  if (audioQueue.length > 0 && audioIndex > 0) {
    const prev = audioQueue[audioIndex - 1];
    openMediaPlayer(prev.name, joinPath(currentPath, prev.name), false);
  }
});

document.getElementById("next-track-btn").addEventListener("click", () => {
  if (audioQueue.length > 0 && audioIndex + 1 < audioQueue.length) {
    const next = audioQueue[audioIndex + 1];
    openMediaPlayer(next.name, joinPath(currentPath, next.name), false);
  }
});

document.getElementById("close-media-btn").addEventListener("click", () => {
  document.getElementById("media-stage").innerHTML = "";
  document.getElementById("playlist-bar").classList.add("hidden");
  document.getElementById("media-modal").classList.add("hidden");
});



/* In-Browser Text & Code Editor */
let editingFilePath = "";

async function openTextEditor(name, relPath) {
  try {
    const q = new URLSearchParams({ share: currentShare, path: relPath });
    const data = await apiFetch(`/api/files/content?${q.toString()}`);
    editingFilePath = relPath;
    $("editor-title").textContent = `Editing: ${data.name}`;
    $("editor-status").textContent = "";
    $("editor-textarea").value = data.content;
    $("editor-modal").classList.remove("hidden");
    $("editor-textarea").focus();
  } catch (err) {
    alert(err.message);
  }
}

async function saveTextEditor() {
  if (!editingFilePath) return;
  $("editor-status").textContent = "Saving...";
  try {
    await apiFetch("/api/files/content", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        share: currentShare,
        path: editingFilePath,
        content: $("editor-textarea").value,
      }),
    });
    $("editor-status").textContent = "Saved!";
    navigateTo(currentShare, currentPath, false);
  } catch (err) {
    $("editor-status").textContent = "";
    alert(`Save failed: ${err.message}`);
  }
}

$("save-editor-btn").addEventListener("click", saveTextEditor);

$("close-editor-btn").addEventListener("click", () => {
  editingFilePath = "";
  $("editor-modal").classList.add("hidden");
});

$("editor-textarea").addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
    e.preventDefault();
    saveTextEditor();
  }
});

/* Dolphin Split-Pane (F3) */
let splitOpen = false;
let splitShare = "";
let splitPath = "";

function toggleSplitPane() {
  splitOpen = !splitOpen;
  $("split-pane").classList.toggle("hidden", !splitOpen);
  $("btn-split").classList.toggle("active", splitOpen);
  if (splitOpen) {
    const sel = $("split-share-select");
    sel.innerHTML = "";
    shares.forEach((s) => {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = s.name;
      sel.appendChild(opt);
    });
    splitShare = splitShare && shares.find((s) => s.id === splitShare) ? splitShare : currentShare;
    sel.value = splitShare;
    loadSplitDir(splitShare, splitPath);
  }
}

async function loadSplitDir(shareId, path) {
  try {
    const q = new URLSearchParams({ share: shareId, path });
    const data = await apiFetch(`/api/files/list?${q.toString()}`);
    splitShare = shareId;
    splitPath = path;
    $("split-path-label").textContent = `/${path}`;
    $("split-up-btn").disabled = !splitPath;

    const box = $("split-file-container");
    box.innerHTML = "";
    (data.items || []).forEach((item) => {
      const row = document.createElement("div");
      row.className = "file-item";
      const icon = document.createElement("div");
      icon.className = "file-icon";
      icon.textContent = item.is_dir ? "📁" : "📄";
      const name = document.createElement("div");
      name.className = "file-name";
      name.textContent = item.name;
      const size = document.createElement("div");
      size.className = "file-meta";
      size.textContent = item.is_dir ? "Folder" : formatBytes(item.size);
      row.append(icon, name, size);

      if (item.is_dir) {
        row.addEventListener("dblclick", () => loadSplitDir(splitShare, joinPath(splitPath, item.name)));
      }
      box.appendChild(row);
    });
  } catch (err) {
    alert(err.message);
  }
}

$("btn-split").addEventListener("click", toggleSplitPane);
document.addEventListener("keydown", (e) => {
  if (e.key === "F3") {
    e.preventDefault();
    toggleSplitPane();
  }
});

$("split-share-select").addEventListener("change", (e) => loadSplitDir(e.target.value, ""));
$("split-up-btn").addEventListener("click", () => {
  if (!splitPath) return;
  const parts = splitPath.split("/").filter(Boolean);
  parts.pop();
  loadSplitDir(splitShare, parts.join("/"));
});

async function transferToSplit(endpoint) {
  if (!selectedItem) {
    alert("Select a file or folder in the left pane first.");
    return;
  }
  const srcRel = joinPath(currentPath, selectedItem.name);
  const destRel = joinPath(splitPath, selectedItem.name);
  try {
    await apiFetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        share: currentShare,
        src_path: srcRel,
        dest_share: splitShare,
        dest_path: destRel,
      }),
    });
    navigateTo(currentShare, currentPath, false);
    loadSplitDir(splitShare, splitPath);
  } catch (err) {
    alert(err.message);
  }
}

$("copy-to-split-btn").addEventListener("click", () => transferToSplit("/api/files/copy"));
$("move-to-split-btn").addEventListener("click", () => transferToSplit("/api/files/move"));

/* Safe Trash Bin */
async function openTrashModal() {
  const shareObj = shares.find((s) => s.id === currentShare);
  $("trash-title").textContent = `Trash Bin (${shareObj ? shareObj.name : currentShare})`;
  $("trash-modal").classList.remove("hidden");
  await renderTrashList();
}

async function renderTrashList() {
  const list = $("trash-list");
  list.innerHTML = "<p class='muted'>Loading...</p>";
  try {
    const q = new URLSearchParams({ share: currentShare });
    const data = await apiFetch(`/api/files/trash?${q.toString()}`);
    const items = data.items || [];
    list.innerHTML = "";
    if (items.length === 0) {
      list.innerHTML = "<p class='muted'>Trash is empty.</p>";
      return;
    }
    items.forEach((it) => {
      const row = document.createElement("div");
      row.className = "share-row";
      const info = document.createElement("span");
      info.textContent = `${it.is_dir ? "📁" : "📄"} ${it.name} (from /${it.original_path})`;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn-primary";
      btn.textContent = "Restore";
      btn.addEventListener("click", async () => {
        await apiFetch("/api/files/trash/restore", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ share: currentShare, trash_id: it.trash_id }),
        });
        await renderTrashList();
        navigateTo(currentShare, currentPath, false);
      });
      row.append(info, btn);
      list.appendChild(row);
    });
  } catch (err) {
    list.innerHTML = `<p class='error-text'>${err.message}</p>`;
  }
}

$("btn-open-trash").addEventListener("click", openTrashModal);
$("close-trash-btn").addEventListener("click", () => $("trash-modal").classList.add("hidden"));
$("empty-trash-btn").addEventListener("click", async () => {
  if (!confirm("Permanently empty Trash for this drive? This cannot be undone.")) return;
  const q = new URLSearchParams({ share: currentShare });
  await apiFetch(`/api/files/trash/empty?${q.toString()}`, { method: "DELETE" });
  await renderTrashList();
});

/* Expiring PIN-Protected Share Links */
let shareTargetPath = "";

function openShareLinkModal(filename, relPath, isDir) {
  shareTargetPath = relPath;
  document.getElementById("share-link-title").textContent =
    (isDir ? "Create Upload Drop-Box: " : "Create Download Link: ") + filename;
  document.getElementById("share-pin").value = "";
  document.getElementById("share-url-output").value = "";
  document.getElementById("share-result-box").classList.add("hidden");
  document.getElementById("share-link-modal").classList.remove("hidden");
}


$("close-share-link-btn").addEventListener("click", () => {
  $("share-link-modal").classList.add("hidden");
});

$("generate-share-btn").addEventListener("click", async () => {
  try {
    const minutes = parseInt($("share-expiry").value, 10) || 60;
    const pin = $("share-pin").value.trim();
    const res = await apiFetch("/api/shares/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        share: currentShare,
        path: shareTargetPath,
        expires_minutes: minutes,
        pin,
      }),
    });
    const fullUrl = new URL(res.url, window.location.origin);
    if (pin) fullUrl.searchParams.set("pin", pin);
    $("share-url-output").value = fullUrl.toString();
    $("share-result-box").classList.remove("hidden");
    $("share-url-output").select();
  } catch (err) {
    alert(err.message);
  }
});

/* Security Audit Log Viewer */
$("btn-audit").addEventListener("click", async () => {
  $("audit-log-box").textContent = "Loading audit log...";
  $("audit-modal").classList.remove("hidden");
  try {
    const data = await apiFetch("/api/admin/audit");
    const lines = data.lines || [];
    $("audit-log-box").textContent = lines.length > 0 ? lines.join("\n") : "No security events recorded yet.";
  } catch (err) {
    $("audit-log-box").textContent = `Error: ${err.message}`;
  }
});

$("close-audit-btn").addEventListener("click", () => {
  $("audit-modal").classList.add("hidden");
});

/* Folder Upload & Deep Subfolder Search */
$("btn-upload-folder").addEventListener("click", () => $("folder-input").click());
$("folder-input").addEventListener("change", (e) => uploadFiles(e.target.files));

async function runDeepSearch() {
  const term = $("search-input").value.trim();
  if (!term) {
    navigateTo(currentShare, currentPath, false);
    return;
  }
  try {
    const q = new URLSearchParams({ share: currentShare, path: currentPath, q: term });
    const data = await apiFetch(`/api/files/search?${q.toString()}`);
    currentItems = data.items || [];
    selectedItem = null;
    renderFiles();
    updateInfoPanel(null);
  } catch (err) {
    alert(err.message);
  }
}

$("btn-deep-search").addEventListener("click", runDeepSearch);
$("search-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    runDeepSearch();
  }
});

/* Batch Bar & Desktop Dolphin Keyboard Shortcuts */
function getActivePaths() {
  if (selectedNames.size > 0) {
    return Array.from(selectedNames).map((n) => joinPath(currentPath, n));
  }
  return selectedItem ? [joinPath(currentPath, selectedItem.name)] : [];
}

function updateBatchBar() {
  const bar = $("batch-bar");
  if (selectedNames.size === 0) {
    bar.classList.add("hidden");
    return;
  }
  $("batch-count").textContent = `${selectedNames.size} selected`;
  bar.classList.remove("hidden");
}

$("batch-select-all").addEventListener("click", () => {
  currentItems.forEach((it) => selectedNames.add(it.name));
  updateBatchBar();
  renderFiles();
});

$("batch-clear-btn").addEventListener("click", () => {
  selectedNames.clear();
  updateBatchBar();
  renderFiles();
});

$("batch-trash-btn").addEventListener("click", async () => {
  const paths = getActivePaths();
  if (!paths.length || !confirm(`Move ${paths.length} item(s) to Trash?`)) return;
  await apiFetch("/api/files/batch/trash", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ share: currentShare, paths }),
  });
  navigateTo(currentShare, currentPath, false);
});

async function batchTransferToSplit(mode) {
  if (!splitOpen) {
    alert("Open Split View (F3) first to pick a destination folder.");
    return;
  }
  const paths = getActivePaths();
  if (!paths.length) return;
  await apiFetch("/api/files/batch/transfer", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      share: currentShare,
      paths,
      dest_share: splitShare,
      dest_path: splitPath,
      mode,
    }),
  });
  navigateTo(currentShare, currentPath, false);
  loadSplitDir(splitShare, splitPath);
}

$("batch-copy-split-btn").addEventListener("click", () => batchTransferToSplit("copy"));
$("batch-move-split-btn").addEventListener("click", () => batchTransferToSplit("move"));

$("batch-zip-btn").addEventListener("click", async () => {
  const paths = getActivePaths();
  if (!paths.length) return;
  const btn = $("batch-zip-btn");
  const origText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Building .zip...";
  try {
    const res = await fetch("/api/files/batch/zip", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
      body: JSON.stringify({ share: currentShare, paths }),
      credentials: "same-origin",
    });
    if (!res.ok) {
      alert("Batch zip download failed");
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "dolphin-selection.zip";
    a.click();
    URL.revokeObjectURL(url);
  } finally {
    btn.disabled = false;
    btn.textContent = origText;
  }
});

document.addEventListener("keydown", async (e) => {
  const tag = (e.target.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return;

  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
    e.preventDefault();
    currentItems.forEach((it) => selectedNames.add(it.name));
    updateBatchBar();
    renderFiles();
  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c") {
    const paths = getActivePaths();
    if (paths.length) clipboard = { mode: "copy", share: currentShare, paths };
  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "x") {
    const paths = getActivePaths();
    if (paths.length) clipboard = { mode: "move", share: currentShare, paths };
  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "v" && clipboard) {
    e.preventDefault();
    await apiFetch("/api/files/batch/transfer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        share: clipboard.share,
        paths: clipboard.paths,
        dest_share: currentShare,
        dest_path: currentPath,
        mode: clipboard.mode,
      }),
    });
    if (clipboard.mode === "move") clipboard = null;
    navigateTo(currentShare, currentPath, false);
  } else if (e.key === "F2" && selectedItem) {
    e.preventDefault();
    const nextName = prompt("Rename to:", selectedItem.name);
    if (!nextName || nextName === selectedItem.name) return;
    await apiFetch("/api/files/rename", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        share: currentShare,
        src_path: joinPath(currentPath, selectedItem.name),
        dest_path: joinPath(currentPath, nextName),
      }),
    });
    navigateTo(currentShare, currentPath, false);
  } else if (e.key === "Delete") {
    const paths = getActivePaths();
    if (!paths.length || !confirm(`Move ${paths.length} item(s) to Trash?`)) return;
    await apiFetch("/api/files/batch/trash", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ share: currentShare, paths }),
    });
    navigateTo(currentShare, currentPath, false);
  } else if (e.key === "Backspace" && currentPath) {
    e.preventDefault();
    $("btn-up").click();
  } else if (e.key === "F5") {
    e.preventDefault();
    navigateTo(currentShare, currentPath, false);
  }
});

/* In-Browser PDF & Markdown Viewer + Checksum Verifier */
function openPdfViewer(name, relPath) {
  document.getElementById("doc-title").textContent = name;
  document.getElementById("doc-edit-raw-btn").classList.add("hidden");
  const stage = document.getElementById("doc-stage");
  stage.innerHTML = "";
  const q = new URLSearchParams({ share: currentShare, path: relPath });
  const iframe = document.createElement("iframe");
  iframe.src = "/api/files/stream?" + q.toString();
  stage.appendChild(iframe);
  document.getElementById("doc-modal").classList.remove("hidden");
}

function renderSafeMarkdown(mdText) {
  const esc = (s) => s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  const lines = mdText.replaceAll("\(\r\)", "").split("\n");
  let html = "";
  let inCode = false;
  let inList = false;

  for (const raw of lines) {
    if (raw.trim().startsWith("```")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += inCode ? "</code></pre>" : "<pre><code>";
      inCode = !inCode;
      continue;
    }
    if (inCode) {
      html += esc(raw) + "\n";
      continue;
    }
    const line = esc(raw);
    if (line.startsWith("### ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += "<h3>" + line.slice(4) + "</h3>";
    } else if (line.startsWith("## ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += "<h2>" + line.slice(3) + "</h2>";
    } else if (line.startsWith("# ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += "<h1>" + line.slice(2) + "</h1>";
    } else if (line.trim().startsWith("- ") || line.trim().startsWith("* ")) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += "<li>" + line.trim().slice(2) + "</li>";
    } else if (!line.trim()) {
      if (inList) { html += "</ul>"; inList = false; }
    } else {
      if (inList) { html += "</ul>"; inList = false; }
      html += "<p>" + line + "</p>";
    }
  }
  if (inList) html += "</ul>";
  if (inCode) html += "</code></pre>";
  return html;
}

async function openMarkdownViewer(name, relPath) {
  try {
    const q = new URLSearchParams({ share: currentShare, path: relPath });
    const data = await apiFetch("/api/files/content?" + q.toString());
    document.getElementById("doc-title").textContent = data.name;
    const stage = document.getElementById("doc-stage");
    stage.innerHTML = '<div class="md-body">' + renderSafeMarkdown(data.content) + "</div>";

    const editBtn = document.getElementById("doc-edit-raw-btn");
    editBtn.classList.remove("hidden");
    editBtn.onclick = () => {
      document.getElementById("doc-modal").classList.add("hidden");
      openTextEditor(name, relPath);
    };
    document.getElementById("doc-modal").classList.remove("hidden");
  } catch (err) {
    alert(err.message);
  }
}

document.getElementById("close-doc-btn").addEventListener("click", () => {
  document.getElementById("doc-stage").innerHTML = "";
  document.getElementById("doc-modal").classList.add("hidden");
});

async function verifyFileChecksum(relPath) {
  const meta = document.getElementById("meta-list");
  let box = document.getElementById("active-hash-box");
  if (!box) {
    box = document.createElement("div");
    box.id = "active-hash-box";
    box.className = "hash-box";
    meta.appendChild(box);
  }
  box.textContent = "Calculating SHA-256 & MD5...";
  try {
    const q = new URLSearchParams({ share: currentShare, path: relPath });
    const res = await apiFetch("/api/files/checksum?" + q.toString());
    box.innerHTML = "<strong>SHA-256:</strong><br>" + res.sha256 + "<br><br><strong>MD5:</strong><br>" + res.md5;
  } catch (err) {
    box.textContent = "Error: " + err.message;
  }
}

/* File Version History & Scheduled Backup Jobs */
async function openVersionsModal(filename, relPath) {
  document.getElementById("versions-title").textContent = "Versions: " + filename;
  const list = document.getElementById("versions-list");
  list.innerHTML = "<p class='muted'>Loading snapshots...</p>";
  document.getElementById("versions-modal").classList.remove("hidden");

  const q = new URLSearchParams({ share: currentShare, path: relPath });
  const data = await apiFetch("/api/files/versions?" + q.toString());
  const snaps = data.versions || [];
  list.innerHTML = "";
  if (!snaps.length) {
    list.innerHTML = "<p class='muted'>No older snapshots saved for this file yet.</p>";
    return;
  }
  snaps.forEach((s) => {
    const row = document.createElement("div");
    row.className = "share-row";
    const info = document.createElement("span");
    info.textContent = new Date(s.saved_at * 1000).toLocaleString() + " — " + formatBytes(s.size);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn-primary";
    btn.textContent = "Restore This Version";
    btn.onclick = async () => {
      await apiFetch("/api/files/versions/restore", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ share: currentShare, path: relPath, version_id: s.version_id }),
      });
      document.getElementById("versions-modal").classList.add("hidden");
      navigateTo(currentShare, currentPath, false);
    };
    row.append(info, btn);
    list.appendChild(row);
  });
}

document.getElementById("close-versions-btn").addEventListener("click", () => {
  document.getElementById("versions-modal").classList.add("hidden");
});

async function renderBackupJobs() {
  const list = document.getElementById("backup-jobs-list");
  const data = await apiFetch("/api/backups");
  const jobs = data.jobs || [];
  list.innerHTML = "";
  if (!jobs.length) {
    list.innerHTML = "<p class='muted'>No scheduled backup jobs configured yet.</p>";
    return;
  }
  const modeLabels = {
    additive: "Additive Copy",
    mirror: "Exact Mirror",
    twoway: "Two-Way Sync",
    rclone_offsite: "Off-Site 3-2-1 (Rclone)",
  };
  jobs.forEach((j) => {
    const row = document.createElement("div");
    row.className = "share-row";
    const last = j.last_run ? new Date(j.last_run * 1000).toLocaleString() : "Never";
    const modeTag = modeLabels[j.sync_mode] || "Additive Copy";
    const destLabel = j.sync_mode === "rclone_offsite" ? (j.offsite_remote || "Off-Site Remote") : (j.dest_share + "/" + j.dest_path);
    const statusTag = j.last_status ? " | " + j.last_status : "";
    const exclTag = j.exclude_patterns ? " | excl: " + j.exclude_patterns : "";
    const info = document.createElement("span");
    info.textContent = j.name + " [" + modeTag + "] (" + j.src_share + "/" + j.src_path + " -> " + destLabel + ", every " + j.interval_hours + "h, last: " + last + exclTag + statusTag + ")";

    const actions = document.createElement("div");
    actions.className = "toolbar-group";
    const runBtn = document.createElement("button");
    runBtn.type = "button";
    runBtn.className = "btn-primary";
    runBtn.textContent = "Run Now";
    runBtn.onclick = async () => {
      runBtn.disabled = true;
      runBtn.textContent = "Running...";
      try {
        const res = await apiFetch("/api/backups/" + j.id + "/run", { method: "POST" });
        alert("Sync complete! Copied " + res.copied + " file(s), removed " + (res.deleted || 0) + " file(s).");
      } catch (err) {
        alert(err.message);
      }
      renderBackupJobs();
    };
    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn-danger";
    delBtn.textContent = "Delete";
    delBtn.onclick = async () => {
      await apiFetch("/api/backups/" + j.id, { method: "DELETE" });
      renderBackupJobs();
    };
    actions.append(runBtn, delBtn);
    row.append(info, actions);
    list.appendChild(row);
  });
}

document.getElementById("btn-backups").addEventListener("click", () => {
  ["bk-src-share", "bk-dest-share"].forEach((id) => {
    const sel = document.getElementById(id);
    sel.innerHTML = "";
    shares.forEach((s) => {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = s.name;
      sel.appendChild(opt);
    });
  });
  renderBackupJobs();
  document.getElementById("backups-modal").classList.remove("hidden");
});

document.getElementById("close-backups-btn").addEventListener("click", () => {
  document.getElementById("backups-modal").classList.add("hidden");
});

document.getElementById("create-backup-btn").addEventListener("click", async () => {
  await apiFetch("/api/backups", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: document.getElementById("bk-name").value.trim() || "Drive Backup",
      src_share: document.getElementById("bk-src-share").value,
      src_path: document.getElementById("bk-src-path").value.trim(),
      dest_share: document.getElementById("bk-dest-share").value,
      dest_path: document.getElementById("bk-dest-path").value.trim(),
      sync_mode: document.getElementById("bk-sync-mode")?.value || "additive",
      offsite_remote: (document.getElementById("bk-offsite-remote")?.value || "").trim(),
      exclude_patterns: (document.getElementById("bk-excludes")?.value || "").trim(),
      interval_hours: parseInt(document.getElementById("bk-hours").value, 10) || 24,
    }),
  });
  document.getElementById("bk-name").value = "";
  document.getElementById("bk-offsite-remote").value = "";
  document.getElementById("bk-excludes").value = "";
  renderBackupJobs();
});

/* System Telemetry & Zero-Config .local Access */
function formatUptime(sec) {
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return (d ? d + "d " : "") + h + "h " + m + "m";
}

async function renderActiveSessions() {
  const list = document.getElementById("sessions-list");
  const data = await apiFetch("/api/admin/sessions");
  const sessions = data.sessions || [];
  list.innerHTML = "";
  sessions.forEach((s) => {
    const row = document.createElement("div");
    row.className = "share-row";
    const info = document.createElement("span");
    info.textContent = s.username + " @ " + s.ip + " — " + s.user_agent + (s.is_current ? " (This Device)" : "");
    row.appendChild(info);

    if (!s.is_current) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn-danger";
      btn.textContent = "Revoke";
      btn.onclick = async () => {
        await apiFetch("/api/admin/sessions/" + s.id, { method: "DELETE" });
        renderActiveSessions();
      };
      row.appendChild(btn);
    }
    list.appendChild(row);
  });
}

document.getElementById("btn-system").addEventListener("click", async () => {
  const body = document.getElementById("telemetry-body");
  body.innerHTML = "<p class='muted'>Reading host telemetry...</p>";
  document.getElementById("system-modal").classList.remove("hidden");

  try {
    const t = await apiFetch("/api/admin/telemetry");
    const ramText = t.mem_total
      ? formatBytes(t.mem_used) + " / " + formatBytes(t.mem_total) + " (" + Math.round((t.mem_used / t.mem_total) * 100) + "%)"
      : "N/A";
    const cpuText = t.cpu_count + " cores" + (t.load_1m !== null ? " (1m load: " + t.load_1m + ")" : "");

    const cards = [
      { title: "Zero-Config Browser URL (.local)", val: t.mdns_url },
      { title: "Native WebDAV Mount URL", val: t.webdav_url },
      { title: "Active LAN IP Addresses", val: (t.lan_ips || []).join(", ") },
      { title: "Host & Operating System", val: t.hostname + " (" + t.os + ")" },
      { title: "CPU & Load", val: cpuText },
      { title: "Memory (RAM)", val: ramText },
      { title: "NAS Uptime", val: formatUptime(t.uptime_seconds) },
    ];

    body.innerHTML = "";
    cards.forEach((c) => {
      const card = document.createElement("div");
      card.className = "tele-card";
      const h4 = document.createElement("h4");
      h4.textContent = c.title;
      const p = document.createElement("p");
      p.textContent = c.val;
      card.append(h4, p);
      body.appendChild(card);
    });
        await renderActiveSessions();
  } catch (err) {
    body.innerHTML = "<p class='error-text'>" + err.message + "</p>";
  }
});

document.getElementById("close-system-btn").addEventListener("click", () => {
  document.getElementById("system-modal").classList.add("hidden");
});
/* Users & TOTP 2FA Management */
async function renderUsersModal() {
  const list = document.getElementById("users-list");
  list.innerHTML = "";
  try {
    const data = await apiFetch("/api/admin/users");
    (data.users || []).forEach((u) => {
      const row = document.createElement("div");
      row.className = "share-row";
      const info = document.createElement("span");
      const permLabels = Object.values(u.permissions || {}).filter((p) => p !== "none");
      info.textContent = u.username + " (" + (permLabels.length ? permLabels.join(", ") : "Private Sandbox Only") + ")";
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn-danger";
      btn.textContent = "Remove";
      btn.onclick = async () => {
        await apiFetch("/api/admin/users/" + encodeURIComponent(u.username), { method: "DELETE" });
        renderUsersModal();
      };
      row.append(info, btn);
      list.appendChild(row);
    });
  } catch (err) {
    list.innerHTML = "<p class='muted'>" + err.message + "</p>";
  }
}

document.getElementById("btn-users").addEventListener("click", () => {
  document.getElementById("totp-setup-box").classList.add("hidden");
  renderUsersModal();
  document.getElementById("users-modal").classList.remove("hidden");
});

document.getElementById("close-users-btn").addEventListener("click", () => {
  document.getElementById("users-modal").classList.add("hidden");
});

document.getElementById("setup-2fa-btn").addEventListener("click", async () => {
  const res = await apiFetch("/api/auth/2fa/setup", { method: "POST" });
  document.getElementById("totp-secret-display").value = res.secret;
  document.getElementById("totp-setup-box").classList.remove("hidden");
});

document.getElementById("enable-2fa-btn").addEventListener("click", async () => {
  const secret = document.getElementById("totp-secret-display").value.trim();
  const code = document.getElementById("totp-verify-code").value.trim();
  await apiFetch("/api/auth/2fa/enable", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ secret, code }),
  });
  alert("2FA enabled! Keep your authenticator app handy for your next login.");
  document.getElementById("totp-setup-box").classList.add("hidden");
});

document.getElementById("disable-2fa-btn").addEventListener("click", async () => {
  if (!confirm("Disable Two-Factor Authentication on your account?")) return;
  await apiFetch("/api/auth/2fa/disable", { method: "POST" });
  alert("2FA disabled.");
});

document.getElementById("create-user-btn").addEventListener("click", async () => {
  const username = document.getElementById("new-user-name").value.trim();
  const password = document.getElementById("new-user-pass").value;
  const level = document.getElementById("new-user-perm").value;
  const permissions = {};
  shares.forEach((s) => {
    permissions[s.id] = level === "sandbox" ? "none" : level;
  });

  await apiFetch("/api/admin/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password, permissions, sandbox: true }),
  });
  document.getElementById("new-user-name").value = "";
  document.getElementById("new-user-pass").value = "";
  renderUsersModal();
});

/* Cross-Platform One-Click Drive Mappers (Windows Rclone+WinFsp, Linux, macOS) */
function triggerScriptDownload(filename, content, mime) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

document.getElementById("download-win-mapper-btn").addEventListener("click", () => {
  const baseUrl = window.location.origin;
  const davUrl = baseUrl + "/webdav/";
  const hostTag = (window.location.hostname || "local").replace(/[^a-zA-Z0-9.-]/g, "_");
  const batLines = [
    "@echo off",
    "setlocal EnableDelayedExpansion",
    "title Dolphin HTTPS NAS (" + hostTag + ") - Network Drive Connector",
    "set DRIVE_LETTER=",
    "for %%L in (Z Y X W V U T S R Q P O N M) do (",
    '  if not exist "%%L:\\" if not defined DRIVE_LETTER set DRIVE_LETTER=%%L:',
    ")",
    "if not defined DRIVE_LETTER (",
    "  echo ERROR: No free drive letters available between Z: and M:.",
    "  pause",
    "  exit /b 1",
    ")",
    "echo [1/3] Downloading Dolphin NAS Local Root CA certificate...",
    'curl.exe -k -s "' + baseUrl + '/api/tls/cert.pem" -o "%TEMP%\\dolphin-nas-' + hostTag + '.pem"',
    "echo [2/3] Checking WinFsp and Rclone...",
    "where rclone >nul 2>&1 || winget install --id Rclone.Rclone -e --silent --accept-package-agreements --accept-source-agreements",
    'if not exist "%ProgramFiles(x86)%\\WinFsp\\bin\\winfsp-x64.dll" winget install --id WinFsp.WinFsp -e --silent --accept-package-agreements --accept-source-agreements',
    "echo [3/3] Connecting Dolphin HTTPS NAS (" + hostTag + ") to Drive !DRIVE_LETTER! ...",
    "set /p NAS_USER=Enter Dolphin NAS Username: ",
    'powershell -NoProfile -Command "$p = Read-Host \'Enter Dolphin NAS Password\' -AsSecureString; $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($p); $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto($b); rclone obscure $plain" > "%TEMP%\\dnas_pass.txt"',
    'set /p OBSCURED_PASS=<"%TEMP%\\dnas_pass.txt"',
    'del /f /q "%TEMP%\\dnas_pass.txt" >nul 2>&1',
    'start "DolphinNAS !DRIVE_LETTER! (' + hostTag + ')" /min rclone mount :webdav: !DRIVE_LETTER! --webdav-url="' + davUrl + '" --webdav-vendor=other --webdav-user="%NAS_USER%" --webdav-pass="%OBSCURED_PASS%" --ca-cert="%TEMP%\\dolphin-nas-' + hostTag + '.pem" --links --network-mode --no-modtime --bind="0.0.0.0" --vfs-cache-mode=writes --volname="DolphinNAS (' + hostTag + ')"',
    "echo.",
    "echo Drive !DRIVE_LETTER! is now mounted! Open File Explorer -> This PC -> Drive !DRIVE_LETTER!",
    "pause",
  ].join("\r\n");
  triggerScriptDownload("Connect-DolphinNAS-" + hostTag + ".bat", batLines, "application/x-bat");
});

document.getElementById("download-linux-mapper-btn").addEventListener("click", () => {
  const baseUrl = window.location.origin;
  const davUrl = baseUrl + "/webdav/";
  const hostTag = (window.location.hostname || "local").replace(/[^a-zA-Z0-9.-]/g, "_");
  const shLines = [
    "#!/usr/bin/env bash",
    "set -e",
    'HOST_TAG="' + hostTag + '"',
    'MOUNT_DIR="$HOME/DolphinNAS-$HOST_TAG"',
    'CERT_FILE="/tmp/dolphin-nas-$HOST_TAG.pem"',
    'echo "=== Dolphin HTTPS NAS ($HOST_TAG) - Linux Mount ==="',
    'curl -k -s "' + baseUrl + '/api/tls/cert.pem" -o "$CERT_FILE"',
    "if command -v rclone >/dev/null 2>&1; then",
    '  mkdir -p "$MOUNT_DIR"',
    '  read -r -p "Enter Dolphin NAS Username: " NAS_USER',
    '  read -r -s -p "Enter Dolphin NAS Password: " NAS_PASS',
    "  echo",
    '  OBSCURED_PASS=$(rclone obscure "$NAS_PASS")',
    '  echo "Mounting to $MOUNT_DIR (Press Ctrl+C to unmount)..."',
    '  rclone mount :webdav: "$MOUNT_DIR" --webdav-url="' + davUrl + '" --webdav-vendor=other --webdav-user="$NAS_USER" --webdav-pass="$OBSCURED_PASS" --ca-cert="$CERT_FILE" --no-modtime --vfs-cache-mode=writes --volname="DolphinNAS ($HOST_TAG)"',
    "else",
    '  xdg-open "' + davUrl.replace("https://", "webdavs://") + '"',
    "fi",
  ].join("\n");
  triggerScriptDownload("Connect-DolphinNAS-" + hostTag + ".sh", shLines, "text/x-shellscript");
});

document.getElementById("download-mac-mapper-btn").addEventListener("click", () => {
  const baseUrl = window.location.origin;
  const davUrl = baseUrl + "/webdav/";
  const hostTag = (window.location.hostname || "local").replace(/[^a-zA-Z0-9.-]/g, "_");
  const cmdLines = [
    "#!/usr/bin/env bash",
    "set -e",
    'HOST_TAG="' + hostTag + '"',
    'MOUNT_DIR="$HOME/DolphinNAS-$HOST_TAG"',
    'CERT_FILE="/tmp/dolphin-nas-$HOST_TAG.pem"',
    'echo "=== Dolphin HTTPS NAS ($HOST_TAG) - macOS Mount ==="',
    'curl -k -s "' + baseUrl + '/api/tls/cert.pem" -o "$CERT_FILE"',
    "if command -v rclone >/dev/null 2>&1; then",
    '  mkdir -p "$MOUNT_DIR"',
    '  read -r -p "Enter Dolphin NAS Username: " NAS_USER',
    '  read -r -s -p "Enter Dolphin NAS Password: " NAS_PASS',
    "  echo",
    '  OBSCURED_PASS=$(rclone obscure "$NAS_PASS")',
    '  echo "Mounting to $MOUNT_DIR (Press Ctrl+C to unmount)..."',
    '  rclone mount :webdav: "$MOUNT_DIR" --webdav-url="' + davUrl + '" --webdav-vendor=other --webdav-user="$NAS_USER" --webdav-pass="$OBSCURED_PASS" --ca-cert="$CERT_FILE" --no-modtime --vfs-cache-mode=writes --volname="DolphinNAS ($HOST_TAG)"',
    "else",
    '  open "' + davUrl + '"',
    "fi",
  ].join("\n");
  triggerScriptDownload("Connect-DolphinNAS-" + hostTag + ".command", cmdLines, "application/x-sh");
});

/* Self-Service Change Password */
document.getElementById("change-pass-btn").addEventListener("click", async () => {
  const current_password = document.getElementById("cur-pass-input").value;
  const new_password = document.getElementById("new-pass-input").value;
  if (!current_password || !new_password) {
    alert("Enter both your current password and a new password (14+ characters).");
    return;
  }
  try {
    await apiFetch("/api/auth/change-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current_password, new_password }),
    });
    document.getElementById("cur-pass-input").value = "";
    document.getElementById("new-pass-input").value = "";
    alert("Password updated successfully!");
  } catch (err) {
    alert(err.message);
  }
});

/* System Maintenance & Disaster Recovery */
document.getElementById("maint-empty-trash-btn")?.addEventListener("click", async () => {
  if (!confirm("Permanently delete all items inside every share's Trash bin?")) return;
  try {
    const res = await apiFetch("/api/admin/maintenance/empty-trash", { method: "POST" });
    alert(`Emptied ${res.removed_items} item(s) and freed ${res.freed_mb} MB.`);
  } catch (err) {
    alert(err.message);
  }
});

document.getElementById("maint-prune-versions-btn")?.addEventListener("click", async () => {
  if (!confirm("Prune older file snapshots across all shares, keeping the 2 newest versions per file?")) return;
  try {
    const res = await apiFetch("/api/admin/maintenance/prune-versions?keep=2", { method: "POST" });
    alert(`Pruned ${res.pruned_files} old snapshot(s) and freed ${res.freed_mb} MB.`);
  } catch (err) {
    alert(err.message);
  }
});

document.getElementById("backup-export-btn")?.addEventListener("click", () => {
  window.location.href = "/api/admin/backup/export-config";
});

document.getElementById("backup-restore-btn")?.addEventListener("click", () => {
  document.getElementById("backup-restore-input")?.click();
});

document.getElementById("backup-restore-input")?.addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  if (!confirm(`Restore NAS configuration and certificates from "${file.name}"?`)) {
    e.target.value = "";
    return;
  }
  const fd = new FormData();
  fd.append("archive", file);
  try {
    const res = await apiFetch("/api/admin/backup/restore-config", {
      method: "POST",
      headers: { "X-CSRF-Token": csrfToken },
      body: fd,
    });
    alert(`Restored ${res.restored_files} file(s). Restart Dolphin NAS to apply restored TLS certificates.`);
    window.location.reload();
  } catch (err) {
    alert(err.message);
  } finally {
    e.target.value = "";
  }
});


/* Storage Pool, Auto-Drive Discovery & User Vault Migration */
async function refreshStoragePoolUI() {
  const listEl = document.getElementById("storage-pool-list");
  const detWrap = document.getElementById("detected-drives-wrap");
  const detList = document.getElementById("detected-drives-list");
  if (!listEl) return;
  try {
    const data = await apiFetch("/api/admin/storage/pool-status");
    listEl.innerHTML = (data.shares || []).map((s) => {
      const barColor = s.warning_90 ? "#da4453" : "#3daee9";
      const badge = s.online
        ? '<span style="color:#2ecc71;font-weight:600;">ONLINE</span>'
        : '<span style="color:#f39c12;font-weight:600;">OFFLINE (MAINTENANCE)</span>';
      const warn = s.warning_90 ? ' <strong style="color:#da4453;">[90%+ FULL WARNING]</strong>' : "";
      return `
        <div style="padding:8px;border:1px solid rgba(255,255,255,0.12);border-radius:6px;">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <div><strong>${escapeHtml(s.name)}</strong> <span class="muted">(${escapeHtml(s.path)})</span> — ${badge}${warn}</div>
            <button type="button" class="btn-secondary toggle-share-online-btn" data-id="${escapeHtml(s.id)}" data-next="${!s.online}">
              ${s.online ? "Set Offline" : "Set Online"}
            </button>
          </div>
          <div class="muted" style="font-size:12px;margin-top:4px;">${s.used_gb} GB used / ${s.total_gb} GB total (${s.free_gb} GB free — ${s.percent_used}%)</div>
          <div style="height:6px;background:rgba(255,255,255,0.1);border-radius:4px;overflow:hidden;margin-top:4px;">
            <div style="height:100%;width:${Math.min(100, s.percent_used)}%;background:${barColor};"></div>
          </div>
        </div>`;
    }).join("") || '<div class="muted">No shares configured.</div>';

    listEl.querySelectorAll(".toggle-share-online-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/admin/storage/toggle-online?share_id=${encodeURIComponent(btn.dataset.id)}&online=${btn.dataset.next}`, { method: "POST" });
          await refreshStoragePoolUI();
        } catch (err) {
          alert(err.message);
        }
      });
    });

    const detected = data.detected_drives || [];
    if (detected.length > 0 && detWrap && detList) {
      detWrap.classList.remove("hidden");
      detList.innerHTML = detected.map((d) => `
        <div style="display:flex;justify-content:space-between;align-items:center;padding:6px 8px;border:1px dashed rgba(61,174,233,0.4);border-radius:6px;">
          <div><strong>${escapeHtml(d.name)}</strong> <span class="muted">(${escapeHtml(d.path)} — ${d.free_gb} GB free / ${d.total_gb} GB)</span></div>
          <button type="button" class="btn-primary add-detected-drive-btn" data-name="${escapeHtml(d.name)}" data-path="${escapeHtml(d.path)}">+ Add as Share</button>
        </div>`).join("");
      detList.querySelectorAll(".add-detected-drive-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const shareName = prompt("Display name for this drive share:", btn.dataset.name);
          if (!shareName) return;
          try {
            await apiFetch("/api/admin/shares", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ name: shareName.trim(), path: btn.dataset.path }),
            });
            await refreshStoragePoolUI();
            alert(`Added "${shareName.trim()}" to NAS shares! Refresh page to see it in the sidebar.`);
          } catch (err) {
            alert(err.message);
          }
        });
      });
    } else if (detWrap) {
      detWrap.classList.add("hidden");
    }
  } catch (_) {}
}

document.getElementById("btn-system")?.addEventListener("click", () => {
  refreshStoragePoolUI();
});

document.getElementById("migrate-vault-btn")?.addEventListener("click", async () => {
  const uname = (document.getElementById("migrate-user-input")?.value || "").trim();
  const targetDir = (document.getElementById("migrate-target-input")?.value || "").trim();
  if (!uname || !targetDir) {
    alert("Enter both a username and a target drive folder path.");
    return;
  }
  if (!confirm(`Move "${uname}"'s private sandboxed vault to "${targetDir}"?`)) return;
  try {
    const res = await apiFetch(`/api/admin/users/migrate-sandbox?username=${encodeURIComponent(uname)}&target_dir=${encodeURIComponent(targetDir)}`, { method: "POST" });
    alert(res.message || `Moved ${res.moved_files} file(s) for "${uname}" to ${res.new_path}!`);
    await refreshStoragePoolUI();
  } catch (err) {
    alert(err.message);
  }
});

/* Commercial White-Label Branding */
async function applyWhiteLabelBranding() {
  try {
    const b = await apiFetch("/api/branding");
    if (b.nas_title) {
      document.title = b.nas_title;
      const brandEl = document.querySelector(".brand-title, h1");
      if (brandEl) brandEl.textContent = b.nas_title;
      const titleInput = document.getElementById("brand-title-input");
      if (titleInput && !titleInput.value) titleInput.value = b.nas_title;
    }
    const dropInput = document.getElementById("brand-dropbox-input");
    if (dropInput && b.dropbox_header && !dropInput.value) {
      dropInput.value = b.dropbox_header;
    }
    const existingLogo = document.getElementById("custom-brand-logo-img");
    if (b.has_logo) {
      const targetContainer = document.querySelector(".brand-title, h1")?.parentElement;
      if (targetContainer && !existingLogo) {
        const img = document.createElement("img");
        img.id = "custom-brand-logo-img";
        img.src = "/api/branding/logo?t=" + Date.now();
        img.alt = "Logo";
        img.style.cssText = "height:26px; width:auto; border-radius:4px; margin-right:8px; vertical-align:middle;";
        targetContainer.prepend(img);
      }
    } else if (existingLogo) {
      existingLogo.remove();
    }
  } catch (_) {}
}

document.getElementById("brand-save-btn")?.addEventListener("click", async () => {
  const nasTitle = (document.getElementById("brand-title-input")?.value || "").trim();
  const dropHeader = (document.getElementById("brand-dropbox-input")?.value || "").trim();
  const logoFile = document.getElementById("brand-logo-input")?.files?.[0];
  const fd = new FormData();
  if (logoFile) fd.append("logo", logoFile);
  const url = `/api/admin/branding?nas_title=${encodeURIComponent(nasTitle)}&dropbox_header=${encodeURIComponent(dropHeader)}`;
  try {
    await apiFetch(url, {
      method: "POST",
      headers: { "X-CSRF-Token": csrfToken },
      body: fd,
    });

    document.getElementById("brand-logo-input").value = "";
    alert("White-label branding updated!");
    window.location.reload();
  } catch (err) {
    alert(err.message);
  }
});


document.getElementById("brand-clear-logo-btn")?.addEventListener("click", async () => {
  try {
    await apiFetch("/api/admin/branding?clear_logo=true", { method: "POST" });
    alert("Custom logo removed.");
    window.location.reload();
  } catch (err) {
    alert(err.message);
  }
});

applyWhiteLabelBranding();

document.getElementById("btn-sync-camera")?.addEventListener("click", () => {
  document.getElementById("camera-roll-input")?.click();
});

document.getElementById("camera-roll-input")?.addEventListener("change", async (e) => {
  const files = Array.from(e.target.files || []);
  if (!files.length) return;
  const banner = document.getElementById("upload-banner");
  if (banner) {
    banner.textContent = `Scanning & syncing ${files.length} mobile photo(s)/video(s) to Mobile_Uploads...`;
    banner.classList.remove("hidden");
  }
  const fd = new FormData();
  files.forEach((f) => fd.append("files", f));
  try {
    const res = await apiFetch("/api/mobile/sync-camera", {
      method: "POST",
      headers: { "X-CSRF-Token": csrfToken, "X-Dolphin-Mobile": "1" },
      body: fd,
    });
    alert(`AV Scan Passed! Synced ${res.uploaded} item(s) to ${res.folder}.`);
  } catch (err) {
    alert(err.message);
  } finally {
    if (banner) banner.classList.add("hidden");
    e.target.value = "";
  }
});

document.getElementById("watchdog-log-btn")?.addEventListener("click", () => {
  window.location.href = "/api/admin/watchdog/download-log";
});

document.getElementById("download-desktop-agent-btn")?.addEventListener("click", () => {
  window.location.href = "/api/agent/download";
});

async function renderUserQuotas() {
  const box = document.getElementById("user-quotas-list");
  if (!box) return;
  try {
    const data = await apiFetch("/api/admin/quotas");
    const quotas = data.quotas || [];
    box.innerHTML = "";
    if (!quotas.length) {
      box.innerHTML = "<p class='muted'>No secondary users created yet.</p>";
      return;
    }
    quotas.forEach((q) => {
      const row = document.createElement("div");
      row.className = "share-row";
      const label = document.createElement("span");
      label.textContent = `${q.username} (${q.used_gb} GB used / ${q.quota_gb > 0 ? q.quota_gb + " GB" : "Unlimited"})`;

      const controls = document.createElement("div");
      controls.className = "toolbar-group";
      const inp = document.createElement("input");
      inp.type = "number";
      inp.min = "0";
      inp.step = "0.5";
      inp.value = String(q.quota_gb || 0);
      inp.style.width = "90px";
      inp.title = "Max GB (0 = unlimited)";

      const saveBtn = document.createElement("button");
      saveBtn.type = "button";
      saveBtn.className = "btn-primary";
      saveBtn.textContent = "Save Quota";
      saveBtn.onclick = async () => {
        await apiFetch("/api/admin/quotas", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
          body: JSON.stringify({ username: q.username, quota_gb: parseFloat(inp.value) || 0 }),
        });
        renderUserQuotas();
      };
      controls.append(inp, saveBtn);
      row.append(label, controls);
      box.appendChild(row);
    });
  } catch (_) {}
}

document.getElementById("btn-users")?.addEventListener("click", () => {
  renderUserQuotas();
});

document.getElementById("rotate-leaf-cert-btn")?.addEventListener("click", async () => {
  if (!confirm("Regenerate leaf TLS certificate with current LAN IPs & hostname? (Your Root CA stays unchanged.)")) return;
  try {
    const res = await apiFetch("/api/admin/certs/rotate-leaf", {
      method: "POST",
      headers: { "X-CSRF-Token": csrfToken },
    });
    alert(res.message || "Leaf TLS certificate rotated!");
  } catch (err) {
    alert(err.message);
  }
});

async function refreshSecurityPolicyAndWatchdog() {
  try {
    const pol = await apiFetch("/api/admin/security-policy");
    const ttlEl = document.getElementById("sec-ttl-input");
    const failsEl = document.getElementById("sec-max-fails-input");
    const lockEl = document.getElementById("sec-lockout-min-input");
    if (ttlEl) ttlEl.value = String(pol.session_ttl_minutes || 60);
    if (failsEl) failsEl.value = String(pol.max_failed_logins || 5);
    if (lockEl) lockEl.value = String(pol.lockout_minutes || 15);
  } catch (_) {}

  const box = document.getElementById("watchdog-events-box");
  const sumBar = document.getElementById("watchdog-summary-bar");
  if (!box) return;
  const cat = (document.getElementById("watchdog-filter-select")?.value || "").trim();
  try {
    const data = await apiFetch(`/api/admin/watchdog/status?category=${encodeURIComponent(cat)}&limit=80`);
    const s = data.summary || {};
    if (sumBar) {
      sumBar.textContent = `PID ${data.pid} | Recent Failed Logins: ${s.recent_login_failures || 0} | Crash/Service Recoveries: ${s.recent_crash_recoveries || 0}`;
    }
    const events = data.events || [];
    box.innerHTML = "";
    if (!events.length) {
      box.innerHTML = "<p class='muted'>No watchdog events recorded yet.</p>";
      return;
    }
    events.forEach((ev) => {
      const row = document.createElement("div");
      row.style.cssText = "padding: 5px 4px; border-bottom: 1px solid #2b3036; display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap;";
      const isAlert = ev.status === "alert" || ev.status === "critical" || ev.status === "warning";
      const badgeColor = isAlert ? "#e74c3c" : "#2ecc71";
      row.innerHTML = `<span style="color:${badgeColor};font-weight:600;">[${ev.event}]</span> <span>user: <b>${ev.username}</b> | ip: ${ev.client_ip} | ${ev.detail || ""}</span> <span class="muted">${ev.timestamp}</span>`;
      box.appendChild(row);
    });
  } catch (_) {}
}

document.getElementById("save-sec-policy-btn")?.addEventListener("click", async () => {
  const ttl = parseInt(document.getElementById("sec-ttl-input")?.value || "60", 10) || 60;
  const maxFails = parseInt(document.getElementById("sec-max-fails-input")?.value || "5", 10) || 5;
  const lockMin = parseInt(document.getElementById("sec-lockout-min-input")?.value || "15", 10) || 15;
  try {
    await apiFetch("/api/admin/security-policy", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
      body: JSON.stringify({
        session_ttl_minutes: ttl,
        max_failed_logins: maxFails,
        lockout_minutes: lockMin,
      }),
    });
    alert("Security policy saved!");
  } catch (err) {
    alert(err.message);
  }
});

document.getElementById("refresh-watchdog-btn")?.addEventListener("click", () => {
  refreshSecurityPolicyAndWatchdog();
});

document.getElementById("watchdog-filter-select")?.addEventListener("change", () => {
  refreshSecurityPolicyAndWatchdog();
});

document.getElementById("btn-system")?.addEventListener("click", () => {
  refreshSecurityPolicyAndWatchdog();
});

initAuth();

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}
