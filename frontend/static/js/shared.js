/* Shared helpers: API calls, job polling, resume-last-job, drop zones, render utils.
   Visual language: ops console — mono labels, signal lamps, steel panels. */

async function apiPost(url, body) {
  const opts = body instanceof FormData
    ? { method: 'POST', body }
    : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  const resp = await fetch(url, opts);
  let data = {};
  try { data = await resp.json(); } catch (e) { /* non-JSON error page */ }
  if (!resp.ok) throw new Error(data.error || `Request failed (${resp.status})`);
  return data;
}

/* Poll a job until done/error. onUpdate(state) fires on every tick. */
function pollJob(jobId, onUpdate) {
  return new Promise((resolve, reject) => {
    const tick = async () => {
      try {
        const resp = await fetch(`/api/jobs/${jobId}`);
        if (!resp.ok) throw new Error('Job not found — it may have been cleaned up.');
        const state = await resp.json();
        onUpdate(state);
        if (state.status === 'done') return resolve(state);
        if (state.status === 'error') return reject(new Error(state.error || 'Job failed'));
        setTimeout(tick, 1200);
      } catch (err) { reject(err); }
    };
    tick();
  });
}

/* Remember the last job per tool so the user can close the tab and come back. */
function rememberJob(kind, jobId) { localStorage.setItem('prozo-job-' + kind, jobId); }
function lastJob(kind) { return localStorage.getItem('prozo-job-' + kind); }
function forgetJob(kind) { localStorage.removeItem('prozo-job-' + kind); }

function showError(el, message) {
  el.innerHTML = `
    <div class="panel border-l-2 !border-l-[#f85149] px-4 py-3">
      <div class="mono text-[11px] tracking-widest text-[#f85149] mb-1">&#9632; ERROR</div>
      <div class="text-sm text-[#c9d1d9]">${escapeHtml(message)}</div>
    </div>`;
}

function progressBar(state) {
  const total = state.progress_total || 0;
  const done = state.progress_done || 0;
  const pct = total ? Math.round(100 * done / total) : (state.status === 'running' ? 8 : 2);
  return `
    <div class="panel px-5 py-4">
      <div class="flex items-center justify-between mb-3">
        <span class="mono text-[11px] tracking-widest text-[#8b98a5]">
          <span class="lamp lamp-amber"></span>${state.status === 'pending' ? 'QUEUED' : 'PROCESSING'}
        </span>
        <span class="mono text-xs text-[#e6edf3]">${total ? `${done}/${total}` : ''} <span class="text-[#59636e]">·</span> ${pct}%</span>
      </div>
      <div class="h-2 bg-[#161b22] border border-[#232a33] overflow-hidden">
        <div class="h-full bar-stripes bg-[#238636] transition-all duration-700" style="width:${Math.max(pct, 2)}%"></div>
      </div>
      <div class="mono text-[11px] text-[#59636e] mt-2.5 truncate uppercase">${escapeHtml(state.message || '')} — TAB MAY BE CLOSED, JOB CONTINUES</div>
    </div>`;
}

function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

/* Status tag: bordered mono uppercase with a signal lamp. */
const SIGNAL = {
  ok:     ['#3fb950', 'lamp-green'],
  warn:   ['#d29922', 'lamp-amber'],
  danger: ['#f85149', 'lamp-red'],
  info:   ['#58a6ff', 'lamp-blue'],
  muted:  ['#8b98a5', 'lamp-grey'],
};
const STATUS_SIGNAL = {
  EXTRACTED: 'ok', MATCHED: 'ok', GREEN: 'ok',
  NEEDS_REVIEW: 'warn', NAME_MISMATCH: 'warn', PARTIAL_PARCEL: 'warn', YELLOW: 'warn',
  AMOUNT_MISMATCH: 'warn',
  MISSING: 'danger', LABEL_BLOCKED: 'danger', LABEL_UNREADABLE: 'danger', RED: 'danger',
  MULTIPLE_PARCELS: 'info', BLUE: 'info',
  NO_PARCEL: 'muted', INVALID_IMAGE: 'muted',
};

function chip(status) {
  const [color, lamp] = SIGNAL[STATUS_SIGNAL[status] || 'muted'];
  return `<span class="inline-flex items-center gap-1.5 mono text-[10px] tracking-wider px-1.5 py-0.5 border"
    style="color:${color};border-color:${color}66">
    <span class="lamp ${lamp}"></span>${escapeHtml(status.replaceAll('_', ' '))}</span>`;
}

function downloadButton(jobId, filename, label) {
  return `<a href="/api/jobs/${jobId}/download/${filename}" class="btn-primary">
    <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
    ${escapeHtml(label).toUpperCase()}</a>`;
}

function statCard(value, statusKey) {
  return `<div class="panel px-4 py-3">
    <div class="mono text-2xl text-[#e6edf3]">${value}</div>
    <div class="mt-2">${chip(statusKey)}</div>
  </div>`;
}

function sectionHeading(title, extra) {
  return `<div class="flex items-center justify-between flex-wrap gap-3 mb-4">
    <h2 class="mono text-xs tracking-[0.2em] text-[#8b98a5] uppercase">&#9656; ${title}</h2>${extra || ''}</div>`;
}

function fmtBytes(n) {
  if (n < 1024) return n + ' B';
  if (n < 1048576) return (n / 1024).toFixed(0) + ' KB';
  return (n / 1048576).toFixed(1) + ' MB';
}

/* Wire a drag-and-drop zone to a hidden file input. onFiles(fileList) fires
   on both drop and picker selection. */
function initDropZone(zoneEl, inputEl, onFiles) {
  zoneEl.addEventListener('click', () => inputEl.click());
  zoneEl.addEventListener('dragover', e => {
    e.preventDefault();
    zoneEl.classList.add('!border-[#3fb950]', 'bg-[#12261a]');
  });
  ['dragleave', 'drop'].forEach(ev => zoneEl.addEventListener(ev, e => {
    e.preventDefault();
    zoneEl.classList.remove('!border-[#3fb950]', 'bg-[#12261a]');
  }));
  zoneEl.addEventListener('drop', e => {
    if (!e.dataTransfer.files.length) return;
    if (inputEl.multiple) {
      inputEl.files = e.dataTransfer.files;
    } else {
      const dt = new DataTransfer();
      dt.items.add(e.dataTransfer.files[0]);
      inputEl.files = dt.files;
    }
    onFiles(inputEl.files);
  });
  inputEl.addEventListener('change', () => onFiles(inputEl.files));
}

function resumeNote() {
  return `<div class="mono text-[11px] tracking-widest text-[#59636e] mb-4">&#9656; RESUMED — SHOWING MOST RECENT BATCH</div>`;
}
