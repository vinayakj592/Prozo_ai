/* Shared helpers — editorial theme. Same logic as shared.js, warm styling. */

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

function rememberJob(kind, jobId) { localStorage.setItem('prozo-job-' + kind, jobId); }
function lastJob(kind) { return localStorage.getItem('prozo-job-' + kind); }
function forgetJob(kind) { localStorage.removeItem('prozo-job-' + kind); }

function showError(el, message) {
  el.innerHTML = `
    <div class="rise rounded-2xl border border-red-200 bg-red-50 px-6 py-5 shadow-card">
      <div class="font-display text-lg font-[550] text-red-900 mb-1">That didn't work.</div>
      <div class="text-sm text-red-800/80">${escapeHtml(message)}</div>
    </div>`;
}

function progressBar(state) {
  const total = state.progress_total || 0;
  const done = state.progress_done || 0;
  const pct = total ? Math.round(100 * done / total) : (state.status === 'running' ? 10 : 3);
  return `
    <div class="rounded-2xl bg-white border border-line shadow-card px-7 py-6">
      <div class="flex items-baseline justify-between mb-4">
        <div class="font-display text-lg font-[550]">${state.status === 'pending' ? 'Queued…' : 'Reading your batch…'}</div>
        <div class="font-display text-lg num text-plum-700">${total ? `${done}<span class="text-ink/25"> / ${total}</span>` : `${pct}%`}</div>
      </div>
      <div class="h-2 bg-plum-700/10 rounded-full overflow-hidden">
        <div class="h-full bg-plum-700 rounded-full transition-all duration-700" style="width:${Math.max(pct, 3)}%"></div>
      </div>
      <div class="text-xs text-ink/40 mt-3.5 truncate">${escapeHtml(state.message || '')} <span class="text-ink/25">·</span> safe to close this tab — the job keeps running</div>
    </div>`;
}

function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

const STATUS_STYLES = {
  EXTRACTED:        'bg-emerald-100 text-emerald-900',
  MATCHED:          'bg-emerald-100 text-emerald-900',
  NEEDS_REVIEW:     'bg-amber-100 text-amber-900',
  NAME_MISMATCH:    'bg-amber-100 text-amber-900',
  AMOUNT_MISMATCH:  'bg-orange-100 text-orange-900',
  MULTIPLE_PARCELS: 'bg-violet-100 text-violet-900',
  NO_PARCEL:        'bg-stone-200 text-stone-700',
  MISSING:          'bg-red-100 text-red-900',
  PARTIAL_PARCEL:   'bg-amber-100 text-amber-900',
  LABEL_BLOCKED:    'bg-red-100 text-red-900',
  LABEL_UNREADABLE: 'bg-red-100 text-red-900',
  INVALID_IMAGE:    'bg-stone-200 text-stone-700',
  RED:              'bg-red-100 text-red-900',
  YELLOW:           'bg-amber-100 text-amber-900',
  GREEN:            'bg-emerald-100 text-emerald-900',
  BLUE:             'bg-sky-100 text-sky-900',
};

function chip(status) {
  const cls = STATUS_STYLES[status] || 'bg-stone-200 text-stone-700';
  const label = status.replaceAll('_', ' ').toLowerCase();
  return `<span class="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold capitalize ${cls}">${escapeHtml(label)}</span>`;
}

function downloadButton(jobId, filename, label) {
  return `<a href="/api/jobs/${jobId}/download/${filename}"
    class="inline-flex items-center gap-2 rounded-xl bg-plum-700 hover:bg-plum-800 active:scale-[.98] text-white px-5 py-2.5 text-sm font-semibold shadow-lift transition">
    <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
    ${escapeHtml(label)}</a>`;
}

function statCard(value, statusKey, i) {
  return `<div class="rise rounded-2xl bg-white border border-line shadow-card px-4 py-4 text-center" style="animation-delay:${(i || 0) * 60}ms">
    <div class="font-display text-[2rem] leading-none font-[550] num">${value}</div>
    <div class="mt-2.5">${chip(statusKey)}</div>
  </div>`;
}

function sectionHeading(title, extra) {
  return `<div class="flex items-end justify-between flex-wrap gap-3 mb-5">
    <h2 class="font-display text-[1.65rem] font-[550] tracking-tight">${title}</h2>${extra || ''}</div>`;
}

function fmtBytes(n) {
  if (n < 1024) return n + ' B';
  if (n < 1048576) return (n / 1024).toFixed(0) + ' KB';
  return (n / 1048576).toFixed(1) + ' MB';
}

function initDropZone(zoneEl, inputEl, onFiles) {
  zoneEl.addEventListener('click', () => inputEl.click());
  zoneEl.addEventListener('dragover', e => {
    e.preventDefault();
    zoneEl.classList.add('!border-plum-600', 'bg-plum-100/40');
  });
  ['dragleave', 'drop'].forEach(ev => zoneEl.addEventListener(ev, e => {
    e.preventDefault();
    zoneEl.classList.remove('!border-plum-600', 'bg-plum-100/40');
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
  return `<div class="mb-4 font-display italic text-sm text-ink/40">Picked up where you left off — your most recent batch.</div>`;
}
