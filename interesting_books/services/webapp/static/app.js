"use strict";

// ── Config ────────────────────────────────────────────────────────────────────
const API_BASE        = "/api";
const POLL_INTERVAL   = 3000;   // ms between status polls
const MAX_UPLOAD_MB   = 20;

// ── State ─────────────────────────────────────────────────────────────────────
const state = {
  scans:          [],           // list of scan row objects from GET /scans
  expandedScanId: null,         // which scan row is expanded
  scanResults:    {},           // scan_id → books array (client-side cache)
  pollingTimers:  {},           // scan_id → setInterval handle
};

// ── API Client ────────────────────────────────────────────────────────────────
const api = {
  async postScan(formData) {
    const res = await fetch(`${API_BASE}/scans`, { method: "POST", body: formData });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail || `HTTP ${res.status}`);
    }
    return res.json();
  },

  async getScan(scanId) {
    const res = await fetch(`${API_BASE}/scans/${scanId}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },

  async listScans() {
    const res = await fetch(`${API_BASE}/scans`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
};

// ── Polling ───────────────────────────────────────────────────────────────────
function startPolling(scanId) {
  if (state.pollingTimers[scanId]) return;
  state.pollingTimers[scanId] = setInterval(async () => {
    try {
      const scan = await api.getScan(scanId);
      _upsertScan(scan);
      if (scan.books) state.scanResults[scanId] = scan.books;
      renderScanList();

      if (scan.status === "completed" || scan.status === "failed") {
        stopPolling(scanId);
      }
    } catch (e) {
      console.warn("Poll error for scan", scanId, e.message);
    }
  }, POLL_INTERVAL);
}

function stopPolling(scanId) {
  clearInterval(state.pollingTimers[scanId]);
  delete state.pollingTimers[scanId];
}

function _upsertScan(scan) {
  const idx = state.scans.findIndex(s => s.scan_id === scan.scan_id);
  if (idx >= 0) state.scans[idx] = scan;
  else state.scans.unshift(scan);
}

// ── Rendering ─────────────────────────────────────────────────────────────────
function renderScanList() {
  const container = document.getElementById("scan-list");
  if (!state.scans.length) {
    container.innerHTML = '<p class="empty-message">No scans yet. Upload an image above.</p>';
    return;
  }

  const sorted = [...state.scans].sort(
    (a, b) => new Date(b.submitted_at) - new Date(a.submitted_at)
  );

  container.innerHTML = sorted.map(renderScanCard).join("");

  sorted.forEach(scan => {
    const header = document.getElementById(`scan-header-${scan.scan_id}`);
    if (header) header.addEventListener("click", () => toggleExpand(scan.scan_id));
  });
}

function renderScanCard(scan) {
  const isExpanded = state.expandedScanId === scan.scan_id;
  const date       = scan.submitted_at ? fmtDate(scan.submitted_at) : "—";
  const count      = scan.book_count != null ? `${scan.book_count} book${scan.book_count !== 1 ? "s" : ""}` : "—";

  return `
<div class="scan-card" id="scan-${scan.scan_id}">
  <div class="scan-header" id="scan-header-${scan.scan_id}" role="button" tabindex="0"
       aria-expanded="${isExpanded}">
    <div class="scan-info">
      <span class="scan-filename" title="${esc(scan.filename || '')}">${esc(scan.filename || "unknown")}</span>
      <span class="scan-date">${date}</span>
    </div>
    <div class="scan-meta">
      <span class="badge badge-${scan.status}">${scan.status}</span>
      <span>${count}</span>
      <span class="expand-icon">${isExpanded ? "▲" : "▼"}</span>
    </div>
  </div>
  ${isExpanded ? renderResultsPanel(scan) : ""}
</div>`;
}

function renderResultsPanel(scan) {
  if (scan.status === "pending" || scan.status === "processing") {
    return `<div class="scan-results">
      <p class="processing-msg">⏳ OCR in progress — refreshing automatically…</p>
    </div>`;
  }

  if (scan.status === "failed") {
    return `<div class="scan-results">
      <p class="error-msg">OCR failed: ${esc(scan.error || "unknown error")}</p>
    </div>`;
  }

  const books = state.scanResults[scan.scan_id] || scan.books || [];
  if (!books.length) {
    return `<div class="scan-results">
      <p class="empty-message">No readable text found in this scan. Try a clearer photo.</p>
    </div>`;
  }

  return `
<div class="scan-results">
  <div class="filter-bar">
    <input type="search" class="filter-input"
           placeholder="Filter by title…"
           data-scan="${scan.scan_id}" data-field="title"
           oninput="applyFilters('${scan.scan_id}')">
    <input type="search" class="filter-input"
           placeholder="Filter by author…"
           data-scan="${scan.scan_id}" data-field="author"
           oninput="applyFilters('${scan.scan_id}')">
  </div>
  <div class="book-list" id="books-${scan.scan_id}">
    ${books.map((b, i) => renderBookRow(b, i)).join("")}
  </div>
</div>`;
}

function renderBookRow(book, fallbackIndex) {
  const idx    = book.crop_index != null ? book.crop_index : fallbackIndex;
  const title  = book.raw_title  || "";
  const author = book.raw_author || "";

  return `
<div class="book-row"
     data-title="${esc(title.toLowerCase())}"
     data-author="${esc(author.toLowerCase())}">
  <div class="book-index">#${idx + 1}</div>
  <div class="book-details">
    <div class="book-title">${esc(title || "Unknown title")}</div>
    ${author ? `<div class="book-author">${esc(author)}</div>` : ""}
  </div>
</div>`;
}

// ── Filter ────────────────────────────────────────────────────────────────────
function applyFilters(scanId) {
  const titleQ  = (document.querySelector(`[data-scan="${scanId}"][data-field="title"]`)?.value || "").toLowerCase();
  const authorQ = (document.querySelector(`[data-scan="${scanId}"][data-field="author"]`)?.value || "").toLowerCase();

  document.querySelectorAll(`#books-${scanId} .book-row`).forEach(row => {
    const titleOk  = !titleQ  || row.dataset.title.includes(titleQ);
    const authorOk = !authorQ || row.dataset.author.includes(authorQ);
    row.style.display = titleOk && authorOk ? "" : "none";
  });
}

// ── Expand / Collapse ─────────────────────────────────────────────────────────
function toggleExpand(scanId) {
  const closing = state.expandedScanId === scanId;
  state.expandedScanId = closing ? null : scanId;

  if (!closing && !state.scanResults[scanId]) {
    // Fetch results on first expand
    api.getScan(scanId)
      .then(scan => {
        _upsertScan(scan);
        if (scan.books) state.scanResults[scanId] = scan.books;
        renderScanList();
      })
      .catch(e => console.warn("Fetch scan detail error:", e.message));
  } else {
    renderScanList();
  }
}

// ── Upload ────────────────────────────────────────────────────────────────────
async function handleUpload(file) {
  if (!file) return;

  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
    showStatus(`File too large (${(file.size / 1e6).toFixed(1)} MB). Max is ${MAX_UPLOAD_MB} MB.`, "error");
    return;
  }

  const btn = document.getElementById("upload-btn");
  btn.disabled = true;
  showStatus("Uploading image…", "info");

  const formData = new FormData();
  formData.append("file", file);

  try {
    const result = await api.postScan(formData);
    showStatus(`Scan started — ID: ${result.scan_id.slice(0, 8)}…`, "success");

    // Optimistically add to list while the server processes
    const optimistic = {
      scan_id:      result.scan_id,
      status:       result.status,
      filename:     file.name,
      submitted_at: new Date().toISOString(),
      book_count:   null,
    };
    _upsertScan(optimistic);
    state.expandedScanId = result.scan_id;
    renderScanList();
    startPolling(result.scan_id);

    // Reset upload UI
    document.getElementById("file-input").value = "";
    document.getElementById("file-preview").classList.add("hidden");
  } catch (e) {
    showStatus(`Upload failed: ${e.message}`, "error");
  } finally {
    btn.disabled = false;
  }
}

// ── Refresh ───────────────────────────────────────────────────────────────────
async function refreshScans() {
  try {
    const scans = await api.listScans();
    state.scans = scans;
    scans.forEach(scan => {
      if (scan.books) state.scanResults[scan.scan_id] = scan.books;
      if (scan.status === "pending" || scan.status === "processing") {
        startPolling(scan.scan_id);
      }
    });
    renderScanList();
  } catch (e) {
    console.error("Failed to refresh scans:", e.message);
  }
}

// ── File Preview ──────────────────────────────────────────────────────────────
function showFilePreview(file) {
  const preview  = document.getElementById("file-preview");
  const img      = preview.querySelector("img");
  const nameEl   = preview.querySelector(".file-name");
  const sizeEl   = preview.querySelector(".file-size");

  nameEl.textContent = file.name;
  sizeEl.textContent = `${(file.size / 1024).toFixed(1)} KB`;

  const reader = new FileReader();
  reader.onload = e => { img.src = e.target.result; };
  reader.readAsDataURL(file);

  preview.classList.remove("hidden");
  document.getElementById("upload-btn").disabled = false;
}

// ── Helpers ───────────────────────────────────────────────────────────────────
function esc(str) {
  const el = document.createElement("span");
  el.textContent = str ?? "";
  return el.innerHTML;
}

function fmtDate(iso) {
  try {
    return new Date(iso).toLocaleString(undefined, {
      year: "numeric", month: "short", day: "numeric",
      hour: "2-digit", minute: "2-digit",
    });
  } catch { return iso; }
}

function showStatus(message, type) {
  const el = document.getElementById("upload-status");
  el.textContent = message;
  el.className   = `status-msg status-${type}`;
  if (type === "success") setTimeout(() => { el.textContent = ""; el.className = "status-msg"; }, 6000);
}

// ── Event Wiring ──────────────────────────────────────────────────────────────
function setupEventListeners() {
  const fileInput  = document.getElementById("file-input");
  const uploadForm = document.getElementById("upload-form");
  const dropZone   = document.getElementById("drop-zone");

  fileInput.addEventListener("change", () => {
    if (fileInput.files[0]) showFilePreview(fileInput.files[0]);
  });

  uploadForm.addEventListener("submit", e => {
    e.preventDefault();
    handleUpload(fileInput.files[0]);
  });

  dropZone.addEventListener("click", () => fileInput.click());

  dropZone.addEventListener("keydown", e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); }
  });

  dropZone.addEventListener("dragover", e => {
    e.preventDefault();
    dropZone.classList.add("drag-over");
  });

  dropZone.addEventListener("dragleave", e => {
    if (!dropZone.contains(e.relatedTarget)) dropZone.classList.remove("drag-over");
  });

  dropZone.addEventListener("drop", e => {
    e.preventDefault();
    dropZone.classList.remove("drag-over");
    const file = e.dataTransfer.files[0];
    if (file) {
      showFilePreview(file);
      handleUpload(file);
    }
  });
}

// ── Init ──────────────────────────────────────────────────────────────────────
async function init() {
  setupEventListeners();
  await refreshScans();
}

document.addEventListener("DOMContentLoaded", init);
