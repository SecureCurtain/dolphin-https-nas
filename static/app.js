let csrfToken = "";
let isSetupMode = false;
let shares = [];
let currentShare = "";
let currentPath = "";
let historyStack = [];
let historyIndex = -1;
let currentItems = [];
let selectedItem = null;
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
    isSetupMode = !status.setup_complete;
    if (isSetupMode) {
      $("auth-title").textContent = "First-Time NAS Setup";
      $("setup-share-fields").classList.remove("hidden");
      $("pass-hint").classList.remove("hidden");
      $("auth-submit").textContent = "Create Admin & Start NAS";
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
      const shareName = $("setup-share-name").value.trim() || "Home";
      const sharePath = $("setup-share-path").value.trim() || "~";
      const shareId = shareName.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "home";
      await apiFetch("/api/auth/setup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          password,
          shares: [{ id: shareId, name: shareName, path: sharePath }],
        }),
      });
      isSetupMode = false;
    }
    const loginRes = await apiFetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    csrfToken = loginRes.csrf_token;
    $("auth-pass").value = "";
    const status = await apiFetch("/api/auth/status");
    shares = status.shares || [];
    enterApp();
  } catch (err) {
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
    if (selectedItem && selectedItem.name === item.name) el.classList.add("selected");
    const icon = document.createElement("div");
    icon.className = "file-icon";
    icon.textContent = item.is_dir ? "📁" : "📄";
    const name = document.createElement("div");
    name.className = "file-name";
    name.textContent = item.name;
    const size = document.createElement("div");
    size.className = "file-meta";
    size.textContent = item.is_dir ? "Folder" : formatBytes(item.size);
    const mod = document.createElement("div");
    mod.className = "file-meta";
    mod.textContent = new Date(item.modified * 1000).toLocaleString();
    el.append(icon, name, size, mod);
    el.addEventListener("click", (e) => {
      e.stopPropagation();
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
    if (selectedItem.is_dir) {
      alert("Only individual files can be shared via link.");
      return;
    }
    openShareLinkModal(selectedItem.name, rel);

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
      banner.textContent = `Uploading ${i + 1}/${fileList.length}: ${f.name}...`;
      const form = new FormData();
      form.append("share", currentShare);
      form.append("path", currentPath);
      form.append("file", f);
      await apiFetch("/api/files/upload", { method: "POST", body: form });
    }
    navigateTo(currentShare, currentPath, false);
  } catch (err) {
    alert(`Upload failed: ${err.message}`);
  } finally {
    banner.classList.add("hidden");
    $("file-input").value = "";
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

/* Media Streaming Player */
function openMediaPlayer(name, relPath, isVideo) {
  const stage = $("media-stage");
  stage.innerHTML = "";
  $("media-title").textContent = name;

  const q = new URLSearchParams({ share: currentShare, path: relPath });
  const mediaEl = document.createElement(isVideo ? "video" : "audio");
  mediaEl.controls = true;
  mediaEl.autoplay = true;
  mediaEl.src = `/api/files/stream?${q.toString()}`;

  stage.appendChild(mediaEl);
  $("media-modal").classList.remove("hidden");
}

$("close-media-btn").addEventListener("click", () => {
  $("media-stage").innerHTML = "";
  $("media-modal").classList.add("hidden");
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

function openShareLinkModal(filename, relPath) {
  shareTargetPath = relPath;
  $("share-link-title").textContent = `Share: ${filename}`;
  $("share-pin").value = "";
  $("share-url-output").value = "";
  $("share-result-box").classList.add("hidden");
  $("share-link-modal").classList.remove("hidden");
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

initAuth();
