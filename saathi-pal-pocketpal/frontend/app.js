// Saathi Pal — PocketPal-style edition (frontend/app.js)
// Extracted from the original single-file app; logic unchanged,
// only the accent palette was rebranded to crimson.
const $ = id => document.getElementById(id);
/* ---------------- SVG icon set (stroke icons, currentColor) ---------------- */
const svgIcon = paths => '<svg class="svg-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + paths + '</svg>';
const svgIconFill = paths => '<svg class="svg-ico" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">' + paths + '</svg>';
const ICONS = {
  chat: svgIcon('<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z"/>'),
  chatPlus: svgIcon('<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z"/><path d="M12 8v6M9 11h6"/>'),
  sparkles: svgIcon('<path d="M9.9 15.5A2 2 0 0 0 8.5 14.1L2.4 12.5a.5.5 0 0 1 0-1L8.5 9.9A2 2 0 0 0 9.9 8.5l1.6-6.1a.5.5 0 0 1 1 0l1.6 6.1a2 2 0 0 0 1.4 1.4l6.1 1.6a.5.5 0 0 1 0 1l-6.1 1.6a2 2 0 0 0-1.4 1.4l-1.6 6.1a.5.5 0 0 1-1 0z"/><path d="M5 3v4M3 5h4"/><path d="M19 17v4M17 19h4"/>'),
  box: svgIcon('<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>'),
  gear: svgIcon('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>'),
  info: svgIcon('<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>'),
  x: svgIcon('<path d="M18 6 6 18M6 6l12 12"/>'),
  plus: svgIcon('<path d="M12 5v14M5 12h14"/>'),
  mic: svgIcon('<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><path d="M12 19v3"/>'),
  audio: svgIcon('<path d="M2 13a2 2 0 0 0 2-2V7a2 2 0 0 1 4 0v13a2 2 0 0 0 4 0V4a2 2 0 0 1 4 0v13a2 2 0 0 0 4 0v-4a2 2 0 0 1 2-2"/>'),
  volume: svgIcon('<path d="M11 5 6 9H2v6h4l5 4z"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>'),
  send: svgIcon('<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>'),
  arrowUp: svgIcon('<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>'),
  chevD: svgIcon('<path d="m6 9 6 6 6-6"/>'),
  chevR: svgIcon('<path d="m9 18 6-6-6-6"/>'),
  chevL: svgIcon('<path d="m15 18-6-6 6-6"/>'),
  trash: svgIcon('<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M10 11v6M14 11v6"/>'),
  pin: svgIcon('<path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z"/>'),
  pencil: svgIcon('<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>'),
  copy: svgIcon('<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>'),
  eye: svgIcon('<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>'),
  mail: svgIcon('<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a2 2 0 0 1-2.06 0L2 7"/>'),
  flag: svgIcon('<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><path d="M4 22v-7"/>'),
  refresh: svgIcon('<path d="M3 12a9 9 0 0 1 9-9 9.7 9.7 0 0 1 6.7 2.7L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.7 9.7 0 0 1-6.7-2.7L3 16"/><path d="M8 16H3v5"/>'),
  branch: svgIcon('<path d="M6 3v12"/><circle cx="18" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M18 9a9 9 0 0 1-9 9"/>'),
  download: svgIcon('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>'),
  upload: svgIcon('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>'),
  moreH: svgIconFill('<circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/>'),
  moreV: svgIconFill('<circle cx="12" cy="5" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="12" cy="19" r="1.8"/>'),
  stop: svgIconFill('<rect x="6" y="6" width="12" height="12" rx="2"/>'),
  star: svgIconFill('<path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01z"/>'),
};

const box = $('chatBox'), form = $('composer'), input = $('promptInput'), sendBtn = $('sendBtn');
let controller = null, sending = false;
const WELCOME_HTML = box.innerHTML;   // captured so "new chat" can reset without a reload
let renderedChatId = null;            // chat whose messages are currently in the DOM
let currentChatId = null, chatsCache = [];
try { const saved = localStorage.getItem('argon_lite_chat'); if (saved) currentChatId = parseInt(saved, 10) || null; } catch (_) {}

function fmtUptime(s) {
  s = s || 0;
  if (s < 60) return s + 's';
  if (s < 3600) return Math.floor(s / 60) + 'm';
  return Math.floor(s / 3600) + 'h ' + Math.floor((s % 3600) / 60) + 'm';
}
function fmtTime(ts) {
  try { return new Date(ts * 1000).toLocaleString([], {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}); }
  catch (_) { return ''; }
}
function fmtMB(v) { return v == null ? '–' : Math.round(v) + ' MB'; }
function fmtBytes(v) {
  if (v == null) return '–';
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0, n = v;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return (i === 0 ? Math.round(n) : n.toFixed(1)) + ' ' + u[i];
}
function fmtRam(s) {
  const t = s.ram_total_mb ?? s.ram_mb_detected, u = s.ram_used_mb;
  if (t == null) return '–';
  if (u == null) return fmtMB(t) + ' total';
  return fmtBytes(u * 1048576) + ' / ' + fmtBytes(t * 1048576) + ' (' + Math.round(u / t * 100) + '%)';
}

/* Device info & usage: vertical expand-down section (choice remembered) */
(function initUsageToggle() {
  const btn = $('usageToggle'), body = $('usageBody');
  if (!btn || !body) return;
  const setOpen = open => {
    body.classList.toggle('hidden', !open);
    btn.classList.toggle('open', open);
    btn.setAttribute('aria-expanded', String(open));
    try { localStorage.setItem('saathi_usage_open', open ? '1' : '0'); } catch (_) {}
  };
  let initial = false;
  try { initial = localStorage.getItem('saathi_usage_open') === '1'; } catch (_) {}
  setOpen(initial);
  btn.onclick = () => setOpen(body.classList.contains('hidden'));
})();
async function refreshStatus() {
  let s = null;
  try { s = await (await fetch('/api/status')).json(); } catch (_) {}
  if (!s) { $('modelPill').textContent = '⚠ server offline'; return; }
  const modelName = s.model_loaded || (s.installed && s.installed[0]) || null;
  const shownFile = s.model_loaded || modelName;
  const shownName = shownFile ? (modelNameByFile[shownFile] || shownFile) : null;
  $('modelPill').textContent = s.model_loaded ? shownName
    : (shownName ? shownName + ' · tap to choose' : 'Choose model');
  const ramTotal = s.ram_total_mb ?? s.ram_mb_detected, ramUsed = s.ram_used_mb;
  const stg = s.storage || {};
  $('uRss').textContent = fmtMB(s.server_rss_mb);
  $('uRam').textContent = fmtRam(s);
  $('uStorage').textContent = stg.total_bytes ? fmtBytes(stg.used_bytes) + ' / ' + fmtBytes(stg.total_bytes) : '–';
  $('uModel').textContent = modelName || 'none (instant)';
  $('uChats').textContent = (s.history_chats || 0) + ' chats';
  $('uUptime').textContent = fmtUptime(s.uptime_s);
  $('ramBarFill').style.width = (ramTotal && ramUsed != null ? Math.min(100, ramUsed / ramTotal * 100) : 0) + '%';
  $('storageFill').style.width = (stg.total_bytes ? Math.min(100, stg.used_bytes / stg.total_bytes * 100) : 0) + '%';
  const set = (id, v) => { const el = $(id); if (el) el.textContent = v; };
  set('sRss', fmtMB(s.server_rss_mb));
  set('sRam', fmtRam(s));
  set('sStorage', stg.total_bytes ? fmtBytes(stg.used_bytes) + ' used · ' + fmtBytes(stg.free_bytes) + ' free / ' + fmtBytes(stg.total_bytes) : '–');
  set('sAppSize', 'Models ' + fmtBytes(stg.models_bytes || 0) + ' · chats DB ' + fmtBytes(stg.db_bytes || 0) + ' · knowledge ' + fmtBytes(stg.kb_bytes || 0));
  const sPathEl = $('sStorage'); if (sPathEl && stg.path) sPathEl.title = stg.path;
  set('sModel', s.model_loaded || modelName || 'none downloaded');
  set('sRec', s.recommended_model || '–');
  set('sLlama', s.llama_binary ? 'found' : (s.llama_cpp_local ? 'not needed (in-process engine)' : 'not found'));
  set('sEngine', s.engine || '—');
  paintEngineCard(s);
  set('infoModel', s.model_loaded || s.selected || 'none (instant replies)');
  set('infoEngine', s.engine === 'instant' ? 'instant mode — no engine found (install via Models > Install AI engine)' : (s.engine || 'llama-server') + ' ✓');
  set('infoKb', s.kb_facts ? (s.kb_facts.toLocaleString() + ' facts') : '–');
  set('infoLlama', s.llama_version ? 'llama.cpp ' + s.llama_version
      : (s.llama_binary || s.llama_cpp_local ? 'llama.cpp (engine found)' : 'llama.cpp — engine not found'));
  set('sChats', (s.history_chats || 0) + ' chats · ' + (s.history_messages || 0) + ' messages');
  set('sMem', (s.personal_memories || 0) + ' memories');
  set('sUptime', fmtUptime(s.uptime_s));
  set('sOrigin', location.origin);
}

/* -------- AI engine installer (model found but engine missing) -------- */
let enginePollTimer = null;
function paintEngineCard(s) {
  const card = $('engineCard'); if (!card || !s) return;
  const inst = s.engine_install || {};
  const hasEngine = !!(s.llama_binary || s.llama_cpp_local) || !!s.is_android;  // APK bundles the engine — never prompt to install it
  const broken = !!s.engine_error;
  const needCard = broken || inst.running || (!hasEngine && !!(((s.installed && s.installed.length) || inst.error)));
  card.classList.toggle('hidden', !needCard);
  const btn = $('engineInstallBtn'), st = $('engineInstallStatus');
  if (!needCard) {
    if (enginePollTimer) { clearInterval(enginePollTimer); enginePollTimer = null; }
    return;
  }
  if (inst.running) {
    btn.disabled = true;
    btn.dataset.act = 'install';
    btn.textContent = 'Installing AI engine…';
    st.classList.remove('hidden');
    st.textContent = 'Installing llama-cpp-python — the first install downloads and builds the engine, which can take a few minutes. Keep this page open.';
    if (!enginePollTimer) enginePollTimer = setInterval(() => { refreshStatus(); }, 3000);
  } else {
    btn.disabled = false;
    if (enginePollTimer) { clearInterval(enginePollTimer); enginePollTimer = null; }
    st.classList.remove('hidden');
    if (broken) {
      btn.dataset.act = 'restart';
      btn.textContent = 'Restart engine';
      st.textContent = 'Engine problem: ' + s.engine_error + (s.llama_stderr_tail ? ' Server log: ' + s.llama_stderr_tail : '') + ' Tap Diagnose engine for the full report.';
    } else if (!hasEngine) {
      btn.dataset.act = 'install';
      btn.textContent = 'Install AI engine';
      if (inst.ok) {
        card.classList.add('hidden');
        toast('AI engine installed — your model can run now');
      } else if (inst.error) {
        st.textContent = 'Install failed: ' + inst.error;
      } else {
        st.textContent = 'No AI engine found — install it to run downloaded models.';
      }
    } else {
      st.textContent = 'Checking engine…';
    }
  }
}

{
  const b = $('engineInstallBtn');
  if (b) b.onclick = async () => {
    b.disabled = true; b.textContent = 'Working…';
    const url = b.dataset.act === 'restart' ? '/api/engine/restart' : '/api/engine/install';
    try { await (await fetch(url, {method: 'POST'})).json(); } catch (_) {}
    refreshStatus();
  };
  const d = $('engineDiagnoseBtn');
  if (d) d.onclick = async () => {
    const st = $('engineInstallStatus'); if (!st) return;
    st.classList.remove('hidden'); st.textContent = 'Diagnosing engine…';
    try {
      const r = await (await fetch('/api/engine/diagnose')).json();
      const lines = [
        'engine: ' + (r.engine || '?'),
        r.binary && r.binary.path ? 'binary: ' + r.binary.path + (r.binary.version ? ' — ' + r.binary.version : '') : 'binary: not found',
        'in-process (llama-cpp-python) importable: ' + r.inprocess.importable,
        r.inprocess.import_error ? 'import error: ' + r.inprocess.import_error : null,
        r.inprocess.lib_error ? 'lib error: ' + r.inprocess.lib_error : null,
        r.inprocess.lib_env ? 'LLAMA_CPP_LIB_PATH: ' + r.inprocess.lib_env : null,
        r.server && r.server.running ? 'llama-server: running on port ' + r.server.port + ', healthy=' + r.server.healthy : 'llama-server: not running',
        r.last_error ? 'last error: ' + r.last_error : null,
        r.server && r.server.stderr_tail && r.server.stderr_tail.length ? 'server log: ' + r.server.stderr_tail.join(' | ') : null,
        'model resolved: ' + (r.model_resolved || 'none'),
      ].filter(Boolean);
      st.textContent = lines.join('\n');
    } catch (_) { st.textContent = 'diagnose failed — could not reach the local server.'; }
  };
}

/* ---------------- views & sidebar drawer ---------------- */
const VIEW_TITLES = {
  chat: 'Saathi Pal — offline AI chat',
  personal: 'Personal Intelligence — Saathi Pal',
  models: 'Models — Saathi Pal',
  settings: 'Settings — Saathi Pal',
  info: 'App Info — Saathi Pal',
  benchmark: 'Benchmark — Saathi Pal',
  pals: 'Pals — Saathi Pal',
  plus: 'Saathi Pal Plus',
};
function showView(name) {
  // One URL per section (/, /personal, /models, /settings): the server
  // serves this page for each path and we reveal the matching section.
  // Sidebar links are plain <a href> navigations, exactly like a website.
  document.querySelectorAll('.view').forEach(v => v.classList.toggle('hidden', v.id !== 'view-' + name));
  const parentView = name === 'personal' ? 'settings' : name;
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.toggle('active', b.dataset.view === parentView));
  document.title = VIEW_TITLES[name] || VIEW_TITLES.chat;
  closeDrawer();
  if (name === 'models') loadModels();
  if (name === 'personal') loadPersonal();
  if (name === 'settings') { refreshStatus(); loadPersonal(); }
  if (name === 'benchmark') loadBenchmark();
  if (name === 'info') refreshStatus();
  if (name === 'pals') loadPals();
  if (name === 'plus') refreshPlus();
  if (name === 'chat') box.scrollTop = box.scrollHeight;
}
function openDrawer() { $('sidebar').classList.add('open'); $('scrim').classList.add('show'); }
function closeDrawer() { $('sidebar').classList.remove('open'); $('scrim').classList.remove('show'); }
$('drawerBtn').onclick = openDrawer;

/* ---------------- top pill: choose/switch model ---------------- */
const modelPillBtn = $('modelPill');
if (modelPillBtn) modelPillBtn.onclick = () => navigateTo('/models');

/* ---------------- model upload (.gguf) ---------------- */
const uploadModelBtn = $('uploadModelBtn'), modelFileInput = $('modelFileInput'), uploadStatusEl = $('uploadStatus');
if (uploadModelBtn && modelFileInput) {
  uploadModelBtn.onclick = () => modelFileInput.click();
  modelFileInput.onchange = () => {
    const f = modelFileInput.files && modelFileInput.files[0];
    modelFileInput.value = '';
    if (!f) return;
    if (!/\.gguf$/i.test(f.name)) { uploadStatusEl.textContent = 'Please choose a .gguf model file.'; return; }
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/model/upload');
    xhr.setRequestHeader('X-File-Name', encodeURIComponent(f.name));
    xhr.upload.onprogress = ev => {
      uploadModelBtn.innerHTML = ev.lengthComputable
        ? ICONS.upload + ' Uploading… ' + Math.round(ev.loaded / ev.total * 100) + '%'
        : ICONS.upload + ' Uploading…';
    };
    const done = () => { uploadModelBtn.innerHTML = ICONS.upload + ' Upload a model (.gguf)'; };
    xhr.onload = () => {
      done();
      let msg = 'Upload failed (HTTP ' + xhr.status + ')';
      try {
        const r = JSON.parse(xhr.responseText);
        if (r.file) msg = '✓ Uploaded ' + r.file + ' — tap “Use this model” below.';
        else if (r.error) msg = r.error;
      } catch (_) {}
      uploadStatusEl.textContent = msg;
      loadModels(); refreshStatus();
    };
    xhr.onerror = () => { done(); uploadStatusEl.textContent = 'Upload failed — network error.'; };
    uploadModelBtn.innerHTML = ICONS.upload + ' Uploading… 0%';
    xhr.send(f);
  };
}

/* ---------------- sidebar open/close slider (desktop) ---------------- */
const sbToggle = $('sbToggle');
if (sbToggle) sbToggle.onclick = () => {
  const collapsed = document.body.classList.toggle('sb-collapsed');
  try { localStorage.setItem('saathi_sb_collapsed', collapsed ? '1' : '0'); } catch (_) {}
};
try {
  if (localStorage.getItem('saathi_sb_collapsed') === '1') document.body.classList.add('sb-collapsed');
} catch (_) {}

/* ---------------- voice input (browser speech recognition) ----------------
   Uses the browser's built-in voice models — zero download, phone-friendly.
   (Buddy's PC stack used Vosk/Whisper + Piper voice models downloaded
   separately; in this phone web app the browser engine gives the same
   feature without the 40 MB+ model files. Buddy's stdlib voice.py and
   language.py are in the repo for future server-side WAV handling.) */
let recog = null, micListening = false;
const micBtn = $('micBtn');
/* Native Android speech (APK): the WebView has no SpeechRecognition, so
   the Kotlin bridge (window.SaathiVoice) runs the system recognizer for
   listening and the system TTS for speaking, calling back into
   __saathiSpeechFinal / __saathiSpeakEnd. On PC browsers the Web Speech
   API below is used instead. PocketPal-style hands-free voice mode:
   speak -> auto-send -> hear the reply -> listen again. */
function nativeVoice() { return window.SaathiVoice || null; }
window.__saathiSpeechFinal = text => {
  micListening = false;
  if (micBtn) micBtn.classList.remove('listening');
  const spoken = String(text || '').trim();
  if (!spoken) return;
  input.value = ((input.dataset.base || '') + ' ' + spoken).trim();
  input.dispatchEvent(new Event('input'));
  paintSendBtn();
  if (handsFreeOn()) { toast('Heard you — sending'); form.requestSubmit(); }
};
window.__saathiSpeechError = msg => {
  micListening = false;
  if (micBtn) micBtn.classList.remove('listening');
  toast('Voice input: ' + (msg || 'not available'));
};
window.__saathiSpeakEnd = () => {
  speaking = false;
  const cb = window.__saathiSpeakDone;
  window.__saathiSpeakDone = null;
  if (cb) { try { cb(); } catch (_) {} }
};
if (micBtn) micBtn.onclick = () => {
  const nv = nativeVoice();
  if (nv) {
    if (micListening) {
      try { nv.stopRecognition(); } catch (_) {}
      micListening = false; micBtn.classList.remove('listening');
      return;
    }
    input.dataset.base = input.value.trim();
    micListening = true; micBtn.classList.add('listening');
    try { nv.startRecognition(spokenLang()); }
    catch (_) {
      micListening = false; micBtn.classList.remove('listening');
      toast('Could not start microphone');
    }
    return;
  }
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { toast('Voice input needs Chrome or Edge — or the Android app'); return; }
  if (micListening) { try { recog.stop(); } catch (_) {} return; }
  recog = new SR();
  recog.lang = spokenLang();
  recog.interimResults = true;
  recog.continuous = false;
  recog.onstart = () => { micListening = true; micBtn.classList.add('listening'); };
  recog.onend = () => { micListening = false; micBtn.classList.remove('listening'); };
  recog.onerror = ev => toast('Voice input error: ' + (ev.error || 'unknown'));
  recog.onresult = ev => {
    let interim = '', final = '';
    for (const r of ev.results) {
      if (r.isFinal) final += r[0].transcript; else interim += r[0].transcript;
    }
    const spoken = (final || interim).trim();
    if (spoken) {
      input.value = ((input.dataset.base || '') + ' ' + spoken).trim();
      input.dispatchEvent(new Event('input'));
      paintSendBtn();
    }
    if (final && handsFreeOn()) form.requestSubmit();
  };
  input.dataset.base = input.value.trim();
  try { recog.start(); } catch (_) { toast('Could not start microphone'); }
};

/* ---------------- auto-speak replies (Settings) ---------------- */
const autoSpeakBox = $('sAutoSpeak');
if (autoSpeakBox) {
  try { autoSpeakBox.checked = localStorage.getItem('saathi_autospeak') === '1'; } catch (_) {}
  autoSpeakBox.onchange = () => {
    try { localStorage.setItem('saathi_autospeak', autoSpeakBox.checked ? '1' : '0'); } catch (_) {}
    if (!autoSpeakBox.checked && 'speechSynthesis' in window) { speechSynthesis.cancel(); speaking = false; }
  };
}
function autoSpeakOn() { return !!(autoSpeakBox && autoSpeakBox.checked); }
$('drawerClose').onclick = closeDrawer;
$('scrim').onclick = closeDrawer;
/* In-place navigation: the URL changes (pushState, real paths like
   /personal) and the section swaps — the page and the sidebar history
   are NOT reloaded/refetched. Direct loads & refreshes still work
   because the server serves the app for every section URL, and
   back/forward are handled via popstate below. */
function routeFromPath(path) {
  if (path === '/personal') return {view: 'personal', chatId: null};
  if (path === '/models') return {view: 'models', chatId: null};
  if (path === '/settings') return {view: 'settings', chatId: null};
  if (path === '/info') return {view: 'info', chatId: null};
  if (path === '/benchmark') return {view: 'benchmark', chatId: null};
  if (path === '/pals') return {view: 'pals', chatId: null};
  if (path === '/plus') return {view: 'plus', chatId: null};
  const m = path.match(/^\/chat\/(\d+)$/);
  return {view: 'chat', chatId: m ? (parseInt(m[1], 10) || null) : null};
}
function applyRoute() {
  const route = routeFromPath(location.pathname);
  showView(route.view);
  if (route.view === 'chat') {
    if (route.chatId && route.chatId !== renderedChatId) openChat(route.chatId, false);
    else if (!route.chatId && currentChatId && renderedChatId === null) openChat(currentChatId, false);
  }
}
function navigateTo(path) {
  if (location.pathname !== path) history.pushState({}, '', path);
  applyRoute();
}
window.addEventListener('popstate', applyRoute);
document.querySelectorAll('.nav-btn').forEach(a => a.addEventListener('click', e => {
  if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return; // new tab: let the real URL work
  const href = a.getAttribute('href') || '';
  if (!href.startsWith('/')) return;   // external link: let the browser open it
  e.preventDefault();
  navigateTo(href);
}));
/* ---------------- random welcome suggestions ----------------
   Every new chat shows 5 chips picked at random from this pool, so the
   suggestions differ each time instead of the same fixed five. */
const SUGGESTION_POOL = [
  ['Hello', 'Hello'],
  ['What is 17*24+9?', 'What is 17*24+9?'],
  ['Capital of Nepal?', 'What is the capital of Nepal?'],
  ['Explain photosynthesis', 'Explain photosynthesis in two lines'],
  ['remember that I am learning Python', 'remember that I am learning Python'],
  ['Time now?', 'What is the time now?'],
  ['15% of 240?', 'What is 15% of 240?'],
  ['Tell me a joke', 'Tell me a joke'],
  ['Provinces in Nepal?', 'How many provinces are in Nepal?'],
  ['Districts in Gandaki?', 'How many districts are in Gandaki Pradesh?'],
  ['Area of a circle', 'What is the formula for the area of a circle?'],
  ['Hello in Nepali', 'How do you say hello in Nepali?'],
  ['Capital of Japan?', 'What is the capital of Japan?'],
  ['Gravity, simply', 'Explain gravity in simple words'],
  ['Haiku: Himalayas', 'Write a haiku about the Himalayas'],
  ['Nepal population?', 'What is the population of Nepal?'],
  ['Currency of Nepal?', 'What is the currency of Nepal?'],
  ['2 to the power of 10?', 'What is 2 to the power of 10?'],
  ['Study tip', 'Give me a useful study tip'],
  ['Namaste!', 'Namaste! How are you?'],
];
function shuffledCopy(arr) {
  const a = arr.slice();
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); const t = a[i]; a[i] = a[j]; a[j] = t; }
  return a;
}
function paintWelcomeChips() {
  if (typeof activePal === 'function' && activePal()) return;   // pal chats keep the pal's own prompts
  const chips = box.querySelector('.chips[data-suggest="pool"]');
  if (!chips) return;
  chips.innerHTML = shuffledCopy(SUGGESTION_POOL).slice(0, 5)
    .map(p => '<button class="chip" type="button" data-q="' + escH(p[1]) + '">' + escH(p[0]) + '</button>').join('');
}
function bindChips() {
  document.querySelectorAll('.chip').forEach(c => c.onclick = () => { input.value = c.dataset.q; form.requestSubmit(); });
}
function showWelcome(text) {
  if (text) box.innerHTML = '<div class="welcome">' + text + '</div>';
  else {
    const pal = activePal();
    if (pal && (pal.greeting || (pal.prompts || []).length)) box.innerHTML = palWelcomeHtml(pal);
    else if (pal) box.innerHTML = '';
    else { box.innerHTML = WELCOME_HTML; paintWelcomeChips(); }
  }
  bindChips();
  box.scrollTop = 0;
}
function newChat() {
  try { localStorage.removeItem('argon_lite_chat'); } catch (_) {}
  currentChatId = null; renderedChatId = null;
  showWelcome();
  navigateTo('/');
  renderHistory();
}
$('sGoModels').onclick = () => navigateTo('/models');
$('newChatBtn').onclick = newChat;
/* ---------------- chat search: inline in the sidebar, above the chat list ---------------- */
const chatSearchInput = $('chatSearch'), searchHintEl = $('searchHint'), searchClearBtn = $('searchClearBtn');
function updateSearchHint() {
  const q = (chatSearchInput.value || '').trim().toLowerCase();
  if (searchClearBtn) searchClearBtn.classList.toggle('show', !!q);
  if (!searchHintEl) return;
  if (!q) { searchHintEl.textContent = ''; return; }
  const n = chatsCache.filter(c => (c.title || '').toLowerCase().includes(q)).length;
  searchHintEl.textContent = n ? n + (n === 1 ? ' chat matches' : ' chats match') : 'No chats match your search';
}
if (searchClearBtn) searchClearBtn.onclick = () => {
  chatSearchInput.value = '';
  renderHistory(); updateSearchHint(); chatSearchInput.focus();
};
if (chatSearchInput) {
  chatSearchInput.addEventListener('input', () => { renderHistory(); updateSearchHint(); });
  chatSearchInput.addEventListener('keydown', ev => {
    if (ev.key === 'Enter') {
      const q = chatSearchInput.value.trim().toLowerCase();
      const first = chatsCache.find(c => !q || (c.title || '').toLowerCase().includes(q));
      if (first) { closeDrawer(); navigateTo('/chat/' + first.id); }
    } else if (ev.key === 'Escape') {
      chatSearchInput.value = '';
      renderHistory(); updateSearchHint(); chatSearchInput.blur();
    }
  });
}

/* ---------------- chat history (sidebar) ---------------- */
function linkify(text) {
  const esc = String(text || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  return esc.replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
}
function addMsg(text, who, meta, msgId, reported, stats) {
  const w = $('welcome'); if (w) w.remove();
  const d = document.createElement('div');
  d.className = 'msg ' + who;
  if (msgId != null) d.dataset.mid = msgId;
  const span = document.createElement('span');
  paintAiContent(span, text, who);
  d.appendChild(span);
  if (meta) { const m = document.createElement('div'); m.className = 'meta'; m.textContent = meta; d.appendChild(m); }
  const acts = document.createElement('div'); acts.className = 'msg-actions';
  const mk = (label, title, fn, cls) => {
    const b = document.createElement('button'); b.type = 'button';
    b.innerHTML = label; b.title = title;
    if (cls) b.className = cls;
    b.onclick = ev => { ev.stopPropagation(); fn(b); };
    acts.appendChild(b);
    return b;
  };
  const liveText = () => { const s = d.querySelector('span'); return (s && s.dataset.raw) ? s.dataset.raw : (s ? s.innerText : String(text || '')); };
  mk(ICONS.copy, 'Copy message', () => copyText(liveText()));
  if (who === 'ai') mk(ICONS.volume, 'Read aloud', () => speakText(liveText()));
  if (who === 'ai') mk(ICONS.moreH, 'More actions', b => openMsgMenu(d, b), 'more-btn');
  if (who === 'user') mk(ICONS.pencil, 'Edit prompt', () => editMsg(d));
  d.appendChild(acts);
  if (who === 'ai' && reported) markReported(d);
  if (who === 'ai' && stats) paintStats(d, stats);
  box.appendChild(d);
  box.scrollTop = box.scrollHeight;
  return d;
}
function toast(msg) {
  const t = $('toast'); if (!t) return;
  t.textContent = msg; t.classList.add('show');
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), 1800);
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); }
  catch (_) {
    const ta = document.createElement('textarea'); ta.value = text;
    document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); } catch (_) {}
    ta.remove();
  }
  toast('Copied ✓');
}
let speaking = false;
function speakText(text, onDone) {
  const clean = String(text || '').replace(/https?:\/\/\S+/g, '').trim();
  const nv = nativeVoice();
  if (nv) {
    if (speaking) { try { nv.stopSpeaking(); } catch (_) {} speaking = false; return; }
    if (!clean) return;
    speaking = true;
    window.__saathiSpeakDone = onDone || null;
    try { nv.speak(clean); }
    catch (_) { speaking = false; window.__saathiSpeakDone = null; toast('Speech failed'); }
    return;
  }
  if (!('speechSynthesis' in window)) { toast('Speech is not supported in this browser'); return; }
  if (speaking) { speechSynthesis.cancel(); speaking = false; return; }
  if (!clean) return;
  const u = new SpeechSynthesisUtterance(clean);
  u.onend = () => { speaking = false; if (onDone) { try { onDone(); } catch (_) {} } };
  u.onerror = () => { speaking = false; };
  speaking = true;
  speechSynthesis.speak(u);
}
function fmtStats(st, replyText) {
  if (!st) return '';
  const parts = [];
  let tokens = st.tokens || 0;
  let genMs = st.gen_ms || 0;
  if (!(tokens > 1 && genMs > 0) && replyText) {
    // instant replies: estimate tokens from the reply length (~4 chars each)
    tokens = Math.max(1, Math.round(String(replyText).length / 4));
    genMs = st.ttft_ms || st.ms || 0;
  }
  if (tokens > 1 && genMs > 0) {
    const tps = tokens / (genMs / 1000);
    parts.push((tps >= 1000 ? (tps / 1000).toFixed(1) + 'k' : String(Math.round(tps))) + ' tok/s');
    const mpt = genMs / tokens;
    parts.push((mpt < 100 ? mpt.toFixed(1) : String(Math.round(mpt))) + 'ms/tok');
  }
  if (st.ttft_ms != null) parts.push('TTFT ' + Math.round(st.ttft_ms) + 'ms');
  return parts.join(' · ');
}
function paintStats(el, st) {
  const span = el.querySelector('span');
  const text = fmtStats(st, span ? span.innerText : '');
  if (!text) return;
  const acts = el.querySelector('.msg-actions'); if (!acts) return;
  let sp = acts.querySelector('.msg-stats');
  if (!sp) { sp = document.createElement('span'); sp.className = 'msg-stats'; }
  sp.textContent = text;
  const more = acts.querySelector('.more-btn');
  if (more) acts.insertBefore(sp, more); else acts.appendChild(sp);
}
function markReported(el) {
  el.classList.add('is-reported');
  el.dataset.reported = '1';
  const acts = el.querySelector('.msg-actions');
  if (acts && !acts.querySelector('.rep-flag')) {
    const f = document.createElement('span');
    f.className = 'rep-flag'; f.innerHTML = ICONS.flag; f.title = 'Reported';
    acts.appendChild(f);
  }
}
let msgMenuEl = null, msgMenuFor = null, modelsCache = null;
function closeMsgMenu() {
  if (msgMenuEl) { msgMenuEl.remove(); msgMenuEl = null; msgMenuFor = null; }
}
document.addEventListener('click', ev => {
  if (msgMenuEl && !msgMenuEl.contains(ev.target)) closeMsgMenu();
});
document.addEventListener('keydown', ev => { if (ev.key === 'Escape') closeMsgMenu(); });
async function loadModelsOnce() {
  if (!modelsCache) {
    try { modelsCache = await (await fetch('/api/models')).json(); }
    catch (_) { modelsCache = {models: []}; }
  }
  return modelsCache;
}
async function openMsgMenu(el, btn) {
  if (msgMenuFor === el) { closeMsgMenu(); return; }
  closeMsgMenu();
  const mid = el.dataset.mid;
  const menu = document.createElement('div'); menu.className = 'msg-menu';
  const item = (label, fn, cls) => {
    const b = document.createElement('button'); b.type = 'button';
    b.innerHTML = label; if (cls) b.className = cls;
    b.onclick = ev => { ev.stopPropagation(); fn(); };
    menu.appendChild(b);
    return b;
  };
  item(ICONS.refresh + 'Regenerate <span class="chev">' + ICONS.chevR + '</span>', () => sub.classList.toggle('hidden'));
  const sub = document.createElement('div'); sub.className = 'regen-sub hidden';
  menu.appendChild(sub);
  const addSub = (label, fn) => {
    const b = document.createElement('button'); b.type = 'button'; b.innerHTML = label;
    b.onclick = ev => { ev.stopPropagation(); fn(); };
    sub.appendChild(b);
  };
  addSub('Loading models…', () => {});
  loadModelsOnce().then(async data => {
    sub.innerHTML = '';
    let selected = null;
    try { selected = (await (await fetch('/api/status')).json()).selected; } catch (_) {}
    const installed = (data.models || []).filter(m => m.installed);
    if (!installed.length) {
      addSub('Instant replies (no model downloaded)', () => { closeMsgMenu(); redoMsg(el); });
      return;
    }
    installed.forEach(m => {
      const mark = (selected && m.file === selected) ? '✓ ' : '';
      addSub(mark + m.name, async () => {
        closeMsgMenu();
        if (m.file !== selected) {
          try {
            await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({file: m.file})});
          } catch (_) {}
        }
        redoMsg(el);
      });
    });
  }).catch(() => {});
  const reported = el.dataset.reported === '1';
  item(ICONS.flag + (reported ? 'Reported ✓' : 'Report content'), async () => {
    if (reported) { toast('Already reported'); return; }
    closeMsgMenu();
    if (currentChatId && mid != null) {
      try {
        await fetch('/api/chats/' + currentChatId + '/messages/' + mid + '/report',
          {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
      } catch (_) {}
    }
    markReported(el);
    toast('Reported — flagged on this device');
  });
  item(ICONS.branch + 'Branch chat', () => {
    closeMsgMenu();
    const s = el.querySelector('span');
    branchFromMsg(el, s ? s.innerText : '', 'ai');
  });
  item(ICONS.trash + 'Delete', () => { closeMsgMenu(); deleteMsgEl(el); }, 'danger');
  document.body.appendChild(menu);
  msgMenuEl = menu; msgMenuFor = el;
  const r = btn.getBoundingClientRect();
  const mw = menu.offsetWidth || 230, mh = menu.offsetHeight || 200;
  menu.style.left = Math.max(8, Math.min(r.left, window.innerWidth - mw - 8)) + 'px';
  menu.style.top = (r.bottom + mh + 12 < window.innerHeight
    ? r.bottom + 6
    : Math.max(8, r.top - mh - 6)) + 'px';
}
async function redoMsg(el) {
  if (sending) { toast('Please wait for the current reply'); return; }
  const mid = el.dataset.mid;
  if (!currentChatId || mid == null) { toast('Send a message first, then redo'); return; }
  const prev = el.previousElementSibling;
  const um = (prev && prev.classList.contains('user')) ? prev : null;
  if (!um) { toast('No prompt found above this reply'); return; }
  const sp = um.querySelector('span');
  const prompt = sp ? sp.innerText : '';
  const beforeEl = el.nextElementSibling;   // new reply lands in the same slot
  el.remove();
  await runSend(prompt, {regenMid: Number(mid), reuseUser: true, beforeEl});
}
function editMsg(el) {
  if (sending) { toast('Please wait for the current reply'); return; }
  const span = el.querySelector('span'); if (!span) return;
  const ta = document.createElement('textarea');
  ta.className = 'edit-box'; ta.rows = 3; ta.value = span.innerText;
  span.replaceWith(ta);
  const acts = el.querySelector('.msg-actions');
  if (acts) acts.style.display = 'none';
  ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length);
  let finished = false;
  const cancel = () => {
    if (finished) return; finished = true;
    ta.replaceWith(span);
    if (acts) acts.style.display = '';
  };
  const save = async () => {
    if (finished) return;
    const text = ta.value.trim();
    if (!text) { cancel(); return; }
    finished = true;
    const mid = el.dataset.mid;
    if (currentChatId && mid != null) {
      try {
        await fetch('/api/chats/' + currentChatId + '/messages/' + mid + '/edit', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({content: text})});
      } catch (_) {}
    }
    let n = el;
    while (n) {
      const nx = n.nextElementSibling;
      if (n.classList && n.classList.contains('msg')) n.remove();
      n = nx;
    }
    await runSend(text);
  };
  ta.addEventListener('keydown', ev => {
    if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); save(); }
    else if (ev.key === 'Escape') cancel();
  });
  ta.addEventListener('blur', () => { if (!finished && ta.isConnected) cancel(); });
}
async function deleteMsgEl(el) {
  const mid = el.dataset.mid;
  if (currentChatId && mid != null) {
    await fetch('/api/chats/' + currentChatId + '/messages/' + mid, {method: 'DELETE'});
  }
  el.remove();
  const entry = chatsCache.find(c => c.id === currentChatId);
  if (entry) { entry.count = Math.max(0, (entry.count || 1) - 1); renderHistory(); }
  toast('Message deleted');
}
async function branchFromMsg(el, text, who) {
  const mid = el.dataset.mid;
  if (!currentChatId || mid == null) { toast('Send a message first, then branch from it'); return; }
  let r = null;
  try {
    r = await (await fetch('/api/chats/' + currentChatId + '/branch', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({message_id: Number(mid)})
    })).json();
  } catch (_) {}
  if (!r || !r.id) { toast('Branch failed'); return; }
  await loadHistoryList();
  navigateTo('/chat/' + r.id);
  if (who === 'user') {
    input.value = text || '';
    input.focus({preventScroll: true});
    toast('Branched — your message is in the box, edit & send to retry');
  } else {
    toast('Branched chat opened');
  }
}
/* After sending, the optimistic bubbles have no server ids yet — fetch the
   chat once and match DOM bubbles to persisted messages by role+text order. */
async function backfillMessageIds() {
  if (!currentChatId) return;
  let chat = null;
  try { chat = await (await fetch('/api/chats/' + currentChatId)).json(); } catch (_) { return; }
  const msgs = chat.messages || [];
  const els = [...box.querySelectorAll('.msg')];
  let mi = 0;
  els.forEach(el => {
    if (el.dataset.mid) return;
    const want = el.classList.contains('user') ? 'user' : 'assistant';
    const span = el.querySelector('span');
    const txt = span ? span.innerText : '';
    while (mi < msgs.length && !(msgs[mi].role === want && msgs[mi].content === txt)) mi++;
    if (mi < msgs.length) { el.dataset.mid = msgs[mi].id; mi++; }
  });
}
function metaFor(ev) {
  if (!ev) return '';
  return [ev.source || '', ev.ms != null ? Math.round(ev.ms) + 'ms' : ''].filter(Boolean).join(' · ');
}
async function ensureChat() {
  if (currentChatId) return currentChatId;
  const r = await (await fetch('/api/chats', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'})).json();
  currentChatId = r.id;
  try { localStorage.setItem('argon_lite_chat', String(currentChatId)); } catch (_) {}
  return currentChatId;
}
function sortChatsCache() {
  chatsCache.sort((a, b) => ((b.pinned ? 1 : 0) - (a.pinned ? 1 : 0))
    || ((b.updated_at || 0) - (a.updated_at || 0)));
}
async function deleteChatUI(ch) {
  if (!(await uiConfirm('Delete this chat?', 'Delete chat', {danger: true}))) return;
  await fetch('/api/chats/' + ch.id, {method: 'DELETE'});
  chatsCache = chatsCache.filter(c => c.id !== ch.id);   // local update, no refetch
  if (ch.id === currentChatId) {
    try { localStorage.removeItem('argon_lite_chat'); } catch (_) {}
    currentChatId = null; renderedChatId = null;
    try { if ('speechSynthesis' in window) speechSynthesis.cancel(); speaking = false; } catch (_) {}
    showWelcome();
    navigateTo('/');
  }
  renderHistory(); refreshStatus();
}
function chatGroupLabel(ts) {
  const day = x => new Date(x.getFullYear(), x.getMonth(), x.getDate());
  const diff = Math.round((day(new Date()) - day(new Date((ts || 0) * 1000))) / 86400000);
  if (diff <= 0) return 'Today';
  if (diff === 1) return 'Yesterday';
  if (diff <= 7) return 'Previous 7 days';
  return 'Older';
}
function chatRowEl(ch) {
  const row = document.createElement('div');
  row.dataset.chatId = ch.id;
  row.className = 'chat-row' + (ch.id === currentChatId ? ' active' : '') + (ch.read ? '' : ' unread');
  const ico = document.createElement('span');
  ico.className = 'chat-ico';
  ico.innerHTML = ch.pinned ? ICONS.pin : ICONS.chat;
  const open = document.createElement('button');
  open.className = 'open'; open.type = 'button';
  const b = document.createElement('b');
  b.textContent = ch.title || 'New chat';
  open.title = (ch.title || 'New chat') + ' · ' + fmtTime(ch.updated_at) + ' · ' + (ch.count || 0) + ' messages';
  open.appendChild(b);
  open.onclick = () => navigateTo('/chat/' + ch.id);
  row.appendChild(ico);
  row.appendChild(open);
  if (!ch.read) {
    const dot = document.createElement('span');
    dot.className = 'unread-dot'; dot.title = 'Unread';
    row.appendChild(dot);
  }
  const menuBtn = document.createElement('button');
  menuBtn.className = 'menu-btn'; menuBtn.type = 'button'; menuBtn.innerHTML = ICONS.moreV;
  menuBtn.title = 'Chat options'; menuBtn.setAttribute('aria-label', 'Chat options');
  menuBtn.onclick = ev => { ev.stopPropagation(); openChatMenu(ch, menuBtn); };
  row.appendChild(menuBtn);
  return row;
}
function updateChatHeader() {
  const t = $('chatTitle'); if (!t) return;
  const entry = chatsCache.find(c => c.id === currentChatId);
  t.textContent = (currentChatId && entry && entry.title) ? entry.title : 'Chat';
  t.title = t.textContent;
}
function renderHistory() {
  updateChatHeader();
  const list = $('historyList');
  const q = ($('chatSearch').value || '').trim().toLowerCase();
  const chats = chatsCache.filter(c => !q || (c.title || '').toLowerCase().includes(q));
  list.innerHTML = '';
  if (!chats.length) {
    const e = document.createElement('div'); e.className = 'side-empty';
    e.textContent = q ? 'No chats match your search.' : 'No saved chats yet — send a message and it appears here.';
    list.appendChild(e); return;
  }
  const groups = [];
  const pinned = chats.filter(c => c.pinned);
  if (pinned.length) groups.push(['Pinned', pinned]);
  const byLabel = new Map();
  chats.filter(c => !c.pinned).forEach(c => {
    const label = chatGroupLabel(c.updated_at);
    if (!byLabel.has(label)) byLabel.set(label, []);
    byLabel.get(label).push(c);
  });
  ['Today', 'Yesterday', 'Previous 7 days', 'Older'].forEach(label => {
    if (byLabel.has(label)) groups.push([label, byLabel.get(label)]);
  });
  groups.forEach(([label, items]) => {
    const h = document.createElement('div');
    h.className = 'side-label';
    h.textContent = label;
    list.appendChild(h);
    items.forEach(ch => list.appendChild(chatRowEl(ch)));
  });
}
async function loadHistoryList() {
  try { chatsCache = (await (await fetch('/api/chats')).json()).chats || []; } catch (_) { chatsCache = chatsCache || []; }
  renderHistory();
}
/* Bump a chat in the cached sidebar list after sending — no refetch,
   so switching sections/messages never reloads the history. */
function touchChatCache(userText) {
  if (!currentChatId) return;
  const entry = chatsCache.find(c => c.id === currentChatId);
  if (!entry) { loadHistoryList(); return; }   // brand-new chat: fetch once so it appears
  entry.updated_at = Date.now() / 1000;
  entry.count = (entry.count || 0) + 2;
  if (!entry.title || entry.title === 'New chat') {
    entry.title = String(userText || '').replace(/\s+/g, ' ').trim().slice(0, 42) || 'New chat';
  }
  sortChatsCache();   // pinned chats stay on top, then most recent
  renderHistory();
}
/* ---------------- sidebar chat ⋮ menu ---------------- */
function closeChatMenu() {
  const m = $('chatMenu'); if (m) m.classList.add('hidden');
}
function openChatMenu(ch, anchor) {
  const m = $('chatMenu');
  if (!m) return;
  m.innerHTML = '';
  const metaPost = async body => {
    try {
      const r = await (await fetch('/api/chats/' + ch.id + '/meta', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body)})).json();
      if (r.chat) { Object.assign(ch, r.chat); sortChatsCache(); renderHistory(); }
      return r.chat;
    } catch (_) { return null; }
  };
  const item = (label, fn, danger) => {
    const b = document.createElement('button'); b.type = 'button'; b.innerHTML = label;
    if (danger) b.className = 'danger';
    b.onclick = async ev => { ev.stopPropagation(); closeChatMenu(); await fn(); };
    m.appendChild(b);
  };
  item(ICONS.pin + (ch.pinned ? 'Unpin' : 'Pin'), async () => {
    if (await metaPost({pinned: !ch.pinned})) toast(ch.pinned ? 'Unpinned' : 'Pinned');
  });
  item(ICONS.pencil + 'Rename', () => startRename(ch));
  item(ICONS.copy + 'Copy chat', async () => {
    let chat = null;
    try { chat = await (await fetch('/api/chats/' + ch.id)).json(); } catch (_) {}
    if (!chat) { toast('Could not load chat'); return; }
    const lines = (chat.messages || []).map(x => (x.role === 'user' ? 'You: ' : 'Saathi Pal: ') + x.content);
    await copyText(lines.join('\n\n'));
  });
  item((ch.read ? ICONS.mail + 'Mark as unread' : ICONS.eye + 'Mark as read'), async () => {
    await metaPost({read: !ch.read});
  });
  item(ICONS.trash + 'Delete', () => deleteChatUI(ch), true);
  m.classList.remove('hidden');
  const rect = anchor.getBoundingClientRect();
  const mw = m.offsetWidth, mh = m.offsetHeight;
  let left = Math.max(8, rect.right - mw), top = rect.bottom + 6;
  if (top + mh > innerHeight - 8) top = Math.max(8, rect.top - mh - 6);
  m.style.left = left + 'px'; m.style.top = top + 'px';
}
document.addEventListener('click', ev => {
  const m = $('chatMenu');
  if (m && !m.classList.contains('hidden') && !m.contains(ev.target)) closeChatMenu();
});
document.addEventListener('keydown', ev => { if (ev.key === 'Escape') closeChatMenu(); });
function startRename(ch) {
  const row = [...$('historyList').children].find(el => el.dataset.chatId == ch.id);
  if (!row) return;
  const b = row.querySelector('.open b'); if (!b) return;
  const inp = document.createElement('input');
  inp.className = 'rename-input'; inp.type = 'text'; inp.value = ch.title || '';
  inp.maxLength = 80;
  b.replaceWith(inp); inp.focus(); inp.select();
  let done = false;
  const finish = async save => {
    if (done) return; done = true;
    const t = inp.value.trim();
    if (save && t && t !== ch.title) {
      try {
        const r = await (await fetch('/api/chats/' + ch.id + '/meta', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({title: t})})).json();
        if (r.chat) Object.assign(ch, r.chat);
      } catch (_) {}
    }
    renderHistory();
  };
  inp.addEventListener('click', ev => ev.stopPropagation());
  inp.addEventListener('keydown', ev => {
    ev.stopPropagation();
    if (ev.key === 'Enter') { ev.preventDefault(); finish(true); }
    if (ev.key === 'Escape') finish(false);
  });
  inp.addEventListener('blur', () => finish(true));
}

async function openChat(id) {
  let chat = null;
  try { const r = await fetch('/api/chats/' + id); if (!r.ok) throw new Error('gone'); chat = await r.json(); }
  catch (_) { try { localStorage.removeItem('argon_lite_chat'); } catch (_) {} currentChatId = null; renderedChatId = null; return; }
  currentChatId = id; renderedChatId = id;
  try { localStorage.setItem('argon_lite_chat', String(id)); } catch (_) {}
  try { if ('speechSynthesis' in window) speechSynthesis.cancel(); speaking = false; } catch (_) {}
  box.innerHTML = '';
  if (!chat.messages || !chat.messages.length) {
    showWelcome('New chat — say hello.');
  } else {
    chat.messages.forEach(m => addMsg(m.content, m.role === 'user' ? 'user' : 'ai', m.source || '', m.id, m.reported || 0, m.stats || null));
  }
  const entry = chatsCache.find(c => c.id === id);
  if (entry) {
    entry.pinned = !!chat.pinned; entry.title = chat.title || entry.title;
    if (!entry.read) {   // opening a chat marks it read
      entry.read = true;
      fetch('/api/chats/' + id + '/meta', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({read: true})}).catch(() => {});
    }
  }
  renderHistory();
}

/* ---------------- models view ---------------- */
/* ---------------- models view (PocketPal-style) ---------------- */
let modelsDataCache = null;
let modelsFilter = {hf: true, downloaded: true, group: false};
let hiddenModels = new Set();
let modelsSectionsOpen = {ready: true, avail: true};
try {
  const f = JSON.parse(localStorage.getItem('saathi_models_filter') || 'null');
  if (f) modelsFilter = Object.assign({}, modelsFilter, f);
  hiddenModels = new Set(JSON.parse(localStorage.getItem('saathi_hidden_models') || '[]'));
} catch (_) {}
function saveModelsFilter() {
  try { localStorage.setItem('saathi_models_filter', JSON.stringify(modelsFilter)); } catch (_) {}
  try { localStorage.setItem('saathi_hidden_models', JSON.stringify([...hiddenModels])); } catch (_) {}
}
function fmtSizeMb(x) {
  const v = Number(x) || 0;
  return (Math.round(v * 100) / 100).toString().replace(/\.?0+$/, '') + ' MB';
}
function modelFamily(m) {
  const n = m.name || '';
  if (/^LFM/i.test(n)) return 'LFM2.5';
  const qm = n.match(/^Qwen[\d.]*/i);
  if (qm) return qm[0];
  if (/^gemma/i.test(n)) return 'gemma';
  return (n.split(/\s+/)[0] || 'Other');
}
function isVisionModel(m) { return /VL|vision/i.test((m.name || '') + ' ' + (m.id || '') + ' ' + (m.file || '')); }
async function startModelDownload(m, btn) {
  if (autoNavOn()) navigateTo('/chat');
  if (btn) { btn.disabled = true; btn.innerHTML = ICONS.download + ' Downloading…'; }
  let r = null;
  try { r = await (await fetch('/api/model/download', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: m.file, token: hfToken()})})).json(); } catch (_) {}
  if (!r || r.error) {
    const msg = r && r.error ? r.error : 'download failed';
    if (btn) { btn.textContent = '⚠ ' + msg; btn.disabled = false; }
    toast('⚠ ' + msg);
    return;
  }
  toast('Downloading ' + m.name + '…');
  const tick = setInterval(async () => {
    let st = null;
    try { st = await (await fetch('/api/download/status')).json(); } catch (_) {}
    if (!st) return;
    if (btn) btn.innerHTML = st.error ? 'Failed — tap to retry'
      : (st.total ? ICONS.download + ' ' + Math.round(st.done * 100 / st.total) + '%' : ICONS.download + ' Downloading…');
    if (!st.running) {
      clearInterval(tick);
      if (st.error) { if (btn) { btn.disabled = false; btn.onclick = () => startModelDownload(m, btn); } toast('Download failed'); }
      loadModels(); refreshStatus();
    }
  }, 1200);
}
function modelCardEl(m, data) {
  const card = document.createElement('div'); card.className = 'model-card';
  const top = document.createElement('div'); top.className = 'mc-top';
  const ico = document.createElement('span'); ico.className = 'mc-img'; ico.innerHTML = isVisionModel(m) ? ICONS.eye : ICONS.chat;
  const name = document.createElement('span'); name.className = 'mc-name'; name.textContent = m.name;
  const size = document.createElement('span'); size.className = 'mc-size';
  size.textContent = fmtSizeMb(m.installed && m.installed_mb != null ? m.installed_mb : m.size_mb);
  top.appendChild(ico); top.appendChild(name); top.appendChild(size);
  if (data._loaded === m.file) { const dot = document.createElement('span'); dot.className = 'mc-loaded-dot'; dot.title = 'Loaded'; top.appendChild(dot); }
  card.appendChild(top);
  if (m.recommended || !m.fits) {
    const note = document.createElement('div'); note.className = 'mc-note';
    note.textContent = m.recommended ? '✓ recommended for this device'
      : 'for higher-RAM devices (~' + (Math.round(m.min_ram_mb / 1024 * 10) / 10) + ' GB)';
    card.appendChild(note);
  }
  const acts = document.createElement('div'); acts.className = 'mc-actions';
  const primary = document.createElement('button'); primary.type = 'button'; primary.className = 'mc-primary';
  if (data._loaded === m.file) {
    primary.innerHTML = ICONS.arrowUp + ' Offload';
    primary.onclick = async () => {
      await fetch('/api/model/offload', {method: 'POST'});
      refreshStatus(); loadModels(); toast('Model offloaded');
    };
  } else if (m.installed) {
    primary.textContent = 'Use this model';
    primary.onclick = async () => {
      await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: m.file})});
      refreshStatus(); loadModels(); toast('Model: ' + m.name);
    };
  } else if (m.url) {
    primary.innerHTML = ICONS.download + ' Download';
    primary.onclick = () => startModelDownload(m, primary);
  } else {
    primary.textContent = 'Unavailable'; primary.disabled = true;
  }
  acts.appendChild(primary);
  const gear = document.createElement('button');
  gear.type = 'button'; gear.className = 'mc-ico'; gear.innerHTML = ICONS.gear; gear.title = 'Generation settings';
  gear.onclick = () => openGenSheet({mode: 'global'});
  acts.appendChild(gear);
  const second = document.createElement('button');
  second.type = 'button'; second.className = 'mc-ico';
  if (m.installed) {
    second.innerHTML = ICONS.trash; second.classList.add('danger'); second.title = 'Delete model';
    second.onclick = async () => {
      if (!(await uiConfirm('Delete ' + m.name + ' from this device?', 'Delete model', {danger: true}))) return;
      const r = await (await fetch('/api/model/delete', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: m.file})})).json();
      if (r.deleted) { loadModels(); refreshStatus(); toast('Model deleted'); }
      else toast('Delete failed: ' + (r.error || 'unknown error'));
    };
  } else {
    second.innerHTML = ICONS.x; second.classList.add('danger'); second.title = 'Hide model';
    second.onclick = () => { hiddenModels.add(m.file); saveModelsFilter(); renderModels(); toast('Model hidden — Reset Models List brings it back'); };
  }
  acts.appendChild(second);
  const swap = document.createElement('button');
  swap.type = 'button'; swap.className = 'mc-ico'; swap.innerHTML = ICONS.info; swap.title = 'Model details';
  swap.onclick = () => openModelInfo(m, data);
  acts.appendChild(swap);
  card.appendChild(acts);
  return card;
}
function miKv(label, value) {
  const row = document.createElement('div'); row.className = 'kv';
  const a = document.createElement('span'); a.textContent = label;
  const b = document.createElement('b'); b.textContent = value == null || value === '' ? '–' : String(value);
  row.appendChild(a); row.appendChild(b);
  return row;
}
function openModelInfo(m, data) {
  $('miTitle').textContent = m.name;
  const body = $('miBody'); body.innerHTML = '';
  const status = data._loaded === m.file ? 'Loaded (in use)'
    : data._selected === m.file ? 'Selected'
    : m.installed ? 'Downloaded' : 'Not downloaded';
  body.appendChild(miKv('File', m.file));
  body.appendChild(miKv('Size', fmtSizeMb(m.installed && m.installed_mb != null ? m.installed_mb : m.size_mb)));
  body.appendChild(miKv('Minimum RAM', m.min_ram_mb ? '~' + (Math.round(m.min_ram_mb / 1024 * 10) / 10) + ' GB' : '–'));
  body.appendChild(miKv('Type', isVisionModel(m) ? 'Vision-language' : 'Text'));
  body.appendChild(miKv('Status', status));
  body.appendChild(miKv('Fits this device', m.fits ? 'Yes' : 'No — needs more RAM'));
  if (m.tag) body.appendChild(miKv('Tag', m.tag));
  if (m.note) { const p = document.createElement('p'); p.className = 'muted'; p.textContent = m.note; body.appendChild(p); }
  const act = $('miAction');
  if (data._loaded === m.file) {
    act.innerHTML = ICONS.arrowUp + ' Offload'; act.disabled = false;
    act.onclick = async () => { $('modelInfoSheet').classList.add('hidden'); await fetch('/api/model/offload', {method: 'POST'}); refreshStatus(); loadModels(); };
  } else if (m.installed) {
    act.textContent = 'Use this model'; act.disabled = false;
    act.onclick = async () => {
      $('modelInfoSheet').classList.add('hidden');
      await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: m.file})});
      refreshStatus(); loadModels();
    };
  } else if (m.url) {
    act.innerHTML = ICONS.download + ' Download'; act.disabled = false;
    act.onclick = () => { $('modelInfoSheet').classList.add('hidden'); startModelDownload(m, null); };
  } else {
    act.textContent = 'Unavailable'; act.disabled = true; act.onclick = null;
  }
  $('modelInfoSheet').classList.remove('hidden');
}
$('miClose') && ($('miClose').onclick = () => $('modelInfoSheet').classList.add('hidden'));
function secHeadEl(title, key) {
  const h = document.createElement('button');
  h.type = 'button'; h.className = 'models-sec-head';
  const t = document.createElement('span'); t.textContent = title;
  const c = document.createElement('span'); c.className = 'chev'; c.innerHTML = ICONS.chevD; c.style.transform = modelsSectionsOpen[key] ? 'rotate(180deg)' : '';
  h.appendChild(t); h.appendChild(c);
  h.onclick = () => { modelsSectionsOpen[key] = !modelsSectionsOpen[key]; renderModels(); };
  return h;
}
function renderModels() {
  const wrap = $('modelsSections'); const data = modelsDataCache;
  if (!wrap || !data) return;
  const recModel = (data.models || []).find(m => m.recommended);
  $('modelsHint').textContent = (data.ram_mb_detected ? 'Your device RAM: ' + fmtMB(data.ram_mb_detected) + '. ' : '')
    + (recModel ? 'Best match here: ' + recModel.name + '. ' : '')
    + 'Download one below, or upload your own .gguf file.';
  wrap.innerHTML = '';
  const visible = (data.models || []).filter(m => !(m.url && !m.installed && hiddenModels.has(m.file)));
  const ready = visible.filter(m => m.installed);
  let avail = visible.filter(m => !m.installed);
  if (!modelsFilter.hf) avail = avail.filter(m => !m.url);
  if (modelsFilter.downloaded && ready.length) {
    wrap.appendChild(secHeadEl('Ready to Use', 'ready'));
    if (modelsSectionsOpen.ready) ready.forEach(m => wrap.appendChild(modelCardEl(m, data)));
  }
  if (avail.length) {
    wrap.appendChild(secHeadEl('Available to Download', 'avail'));
    if (modelsSectionsOpen.avail) {
      if (!modelsFilter.group) {
        const sub = document.createElement('p'); sub.className = 'muted'; sub.style.marginTop = '0';
        sub.textContent = 'Use + button to find more models';
        wrap.appendChild(sub);
        avail.forEach(m => wrap.appendChild(modelCardEl(m, data)));
      } else {
        const groups = new Map();
        avail.forEach(m => {
          const fam = modelFamily(m);
          if (!groups.has(fam)) groups.set(fam, []);
          groups.get(fam).push(m);
        });
        groups.forEach((items, fam) => {
          const h = document.createElement('div');
          h.style.cssText = 'color:#7dd3fc;font-size:1.05rem;margin:.9rem 0 .2rem';
          h.textContent = fam;
          wrap.appendChild(h);
          items.forEach(m => wrap.appendChild(modelCardEl(m, data)));
        });
      }
    }
  }
  if (!ready.length && !avail.length) {
    const e = document.createElement('div'); e.className = 'side-empty';
    e.textContent = 'Nothing to show — use Filters → Reset Models List.';
    wrap.appendChild(e);
  }
}
async function loadModels() {
  const wrap = $('modelsSections'); if (!wrap) return;
  let data = null, st = null;
  try { data = await (await fetch('/api/models')).json(); } catch (_) {}
  if (!data) { wrap.innerHTML = '<div class="side-empty">Could not load models.</div>'; return; }
  try { st = await (await fetch('/api/status')).json(); } catch (_) {}
  data._loaded = st ? st.model_loaded : null;
  data._selected = st ? st.selected : null;
  modelsDataCache = data;
  renderModels();
  if (st) paintEngineCard(st);
}
function renderModelsFilterMenu() {
  document.querySelectorAll('#modelsFilterMenu .mf-item[data-filter]').forEach(it => {
    const on = !!modelsFilter[it.dataset.filter];
    const chk = it.querySelector('.mf-check');
    if (chk) chk.textContent = on ? '✓' : '';
  });
}
$('modelsFilterBtn') && ($('modelsFilterBtn').onclick = ev => {
  ev.stopPropagation();
  renderModelsFilterMenu();
  $('modelsFilterMenu').classList.toggle('hidden');
});
document.querySelectorAll('#modelsFilterMenu .mf-item[data-filter]').forEach(it => {
  it.onclick = () => {
    modelsFilter[it.dataset.filter] = !modelsFilter[it.dataset.filter];
    saveModelsFilter(); renderModelsFilterMenu(); renderModels();
  };
});
$('modelsResetBtn') && ($('modelsResetBtn').onclick = () => {
  modelsFilter = {hf: true, downloaded: true, group: false};
  hiddenModels.clear();
  saveModelsFilter(); renderModelsFilterMenu(); renderModels();
  toast('Models list reset');
});
$('modelFab') && ($('modelFab').onclick = ev => {
  ev.stopPropagation();
  $('modelFabMenu').classList.toggle('hidden');
});
document.querySelectorAll('#modelFabMenu button').forEach(b => {
  b.onclick = async () => {
    $('modelFabMenu').classList.add('hidden');
    if (b.dataset.fab === 'upload') { $('uploadModelBtn').click(); }
    else if (b.dataset.fab === 'hf') { openHfSheet(); }
    else if (b.dataset.fab === 'recommended') {
      const rec = modelsDataCache && (modelsDataCache.models || []).find(m => m.recommended);
      if (!rec) { toast('No recommended model for this device'); return; }
      if (rec.installed) {
        await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: rec.file})});
        refreshStatus(); loadModels(); toast('Model: ' + rec.name);
      } else startModelDownload(rec, null);
    }
  };
});
document.addEventListener('click', ev => {
  const fm = $('modelFabMenu');
  if (fm && !fm.classList.contains('hidden') && !fm.contains(ev.target) && !($('modelFab') && $('modelFab').contains(ev.target))) fm.classList.add('hidden');
  const mm = $('modelsFilterMenu');
  if (mm && !mm.classList.contains('hidden') && !mm.contains(ev.target) && !($('modelsFilterBtn') && $('modelsFilterBtn').contains(ev.target))) mm.classList.add('hidden');
});

/* ---------------- personal intelligence ---------------- */
function personalSet(id, value) { const el = $(id); if (el) el.value = value || ''; }
function personalMemRow(mem) {
  const row = document.createElement('div'); row.className = 'mem-row';
  const t = document.createElement('div'); t.className = 't';
  t.textContent = mem.text;
  const small = document.createElement('small'); small.textContent = fmtTime(mem.created_at);
  t.appendChild(small);
  const del = document.createElement('button');
  del.className = 'del-btn'; del.type = 'button'; del.innerHTML = ICONS.trash; del.title = 'Forget this';
  del.onclick = async () => {
    await fetch('/api/personal/memories/' + mem.id, {method: 'DELETE'});
    loadPersonal(); refreshStatus();
  };
  row.appendChild(t); row.appendChild(del);
  return row;
}
async function loadPersonal() {
  let p = null;
  try { p = await (await fetch('/api/personal')).json(); } catch (_) {}
  if (!p) return;
  personalSet('pName', p.name); personalSet('sPName', p.name);
  personalSet('pAbout', p.about); personalSet('sPAbout', p.about);
  ['pMemList', 'sPMemList'].forEach(listId => {
    const list = $(listId); if (!list) return;
    list.innerHTML = '';
    if (!p.memories || !p.memories.length) {
      const e = document.createElement('div'); e.className = 'side-empty';
      e.textContent = 'Nothing remembered yet. Add a fact above, or say “remember that …” in chat.';
      list.appendChild(e);
      return;
    }
    p.memories.forEach(mem => list.appendChild(personalMemRow(mem)));
  });
}
async function savePersonal(btn, nameId, aboutId) {
  await fetch('/api/personal/profile', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({name: $(nameId).value.trim(), about: $(aboutId).value.trim()})});
  if (btn) { btn.textContent = '✓ Saved'; setTimeout(() => btn.textContent = 'Save profile', 1400); }
  refreshStatus();
}
async function addMemoryFromInput(inputId) {
  const input = $(inputId); if (!input) return;
  const text = input.value.trim(); if (!text) return;
  await fetch('/api/personal/memories', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text})});
  input.value = '';
  loadPersonal(); refreshStatus();
}
async function forgetPersonal() {
  if (!(await uiConfirm('Forget your profile and ALL remembered facts?', 'Forget everything', {danger: true}))) return;
  await fetch('/api/personal/clear', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
  loadPersonal(); refreshStatus();
}
$('pSave') && ($('pSave').onclick = () => savePersonal($('pSave'), 'pName', 'pAbout'));
$('sPSave') && ($('sPSave').onclick = () => savePersonal($('sPSave'), 'sPName', 'sPAbout'));
$('pMemAdd') && ($('pMemAdd').onclick = () => addMemoryFromInput('pMemText'));
$('sPMemAdd') && ($('sPMemAdd').onclick = () => addMemoryFromInput('sPMemText'));
$('pMemText') && $('pMemText').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); addMemoryFromInput('pMemText'); } });
$('sPMemText') && $('sPMemText').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); addMemoryFromInput('sPMemText'); } });
$('pForgetAll') && ($('pForgetAll').onclick = forgetPersonal);
$('sPForgetAll') && ($('sPForgetAll').onclick = forgetPersonal);

/* ---------------- settings actions ---------------- */
$('sClearChats').onclick = async () => {
  if (!(await uiConfirm('Delete ALL chat history on this device?', 'Delete all chats', {danger: true}))) return;
  await fetch('/api/chats', {method: 'DELETE'});
  try { localStorage.removeItem('argon_lite_chat'); } catch (_) {}
  currentChatId = null; renderedChatId = null; chatsCache = [];
  showWelcome('New chat — say hello.');
  renderHistory(); refreshStatus();
};
$('sForgetPersonal').onclick = async () => {
  if (!(await uiConfirm('Forget your profile and ALL personal memories?', 'Forget everything', {danger: true}))) return;
  await fetch('/api/personal/clear', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
  loadPersonal(); refreshStatus();
};

/* ---------------- PocketPal-style settings ---------------- */
const storeGet = (k, d) => { try { const v = localStorage.getItem(k); return v == null ? d : v; } catch (_) { return d; } };
const storeSet = (k, v) => { try { localStorage.setItem(k, v); } catch (_) {} };
function autoNavOn() { const el = $('sAutoNav'); return !!(el && el.checked); }
function handsFreeOn() { const el = $('sHandsFree'); return !!(el && el.checked); }
function spokenLang() {
  const sel = $('sSpokenLang');
  const v = sel ? sel.value : 'auto';
  if (v && v !== 'auto') return v;
  const ui = $('sLang');
  return (ui && ui.value === 'ne') ? 'ne-NP' : 'en-US';
}
function hfToken() {
  const use = $('sUseHf'), tok = $('hfToken');
  return (use && use.checked && tok) ? tok.value.trim() : '';
}
function applyServerSettings(s) {
  const ctxEl = $('sCtx');
  if (ctxEl && document.activeElement !== ctxEl) ctxEl.value = s.ctx;
  if ($('sMlock')) $('sMlock').checked = !!s.mlock;
  if ($('sMmap')) $('sMmap').checked = s.mmap !== false;
  if ($('sRepack')) $('sRepack').checked = !!s.repack;
  if ($('sServeApi')) $('sServeApi').checked = !!s.serve_api;
  if ($('sAllowNet')) $('sAllowNet').checked = !!s.allow_network;
  if ($('apiKey')) $('apiKey').placeholder = s.has_api_key ? 'Key set — type to replace' : 'No key set';
  if ($('sApiKeyState')) $('sApiKeyState').textContent = s.has_api_key
    ? 'API key is set — callers must send Authorization: Bearer <key>.'
    : 'No key: any app that can reach the server can use it, except browser pages.';
}
async function saveServerSettings(patch) {
  try {
    const r = await (await fetch('/api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(patch)})).json();
    if (r.settings) applyServerSettings(r.settings);
    return r;
  } catch (_) { toast('Could not save settings'); return {}; }
}
async function loadServerSettings() {
  try { const s = await (await fetch('/api/status')).json(); if (s.settings) applyServerSettings(s.settings); } catch (_) {}
}
(function initPocketSettings() {
  loadServerSettings();
  const ctxEl = $('sCtx');
  if (ctxEl) ctxEl.addEventListener('change', () => {
    const v = parseInt(ctxEl.value, 10);
    if (!isNaN(v)) saveServerSettings({ctx: v}).then(r => { if (r.settings) toast('Context size saved — model reloads on next message'); });
  });
  const bindSw = (id, fn) => { const el = $(id); if (el) el.onchange = () => fn(el.checked); };
  bindSw('sMlock', v => saveServerSettings({mlock: v}).then(() => toast('Memory settings saved — apply on next model load')));
  bindSw('sMmap', v => saveServerSettings({mmap: v}).then(() => toast('Memory settings saved — apply on next model load')));
  bindSw('sRepack', v => saveServerSettings({repack: v}).then(() => toast('Memory settings saved — apply on next model load')));
  bindSw('sServeApi', v => saveServerSettings({serve_api: v}).then(() => toast(v ? 'Local API server ON — apps can call /v1/chat/completions' : 'Local API server OFF')));
  bindSw('sAllowNet', v => saveServerSettings({allow_network: v}));
  if ($('sReloadModel')) $('sReloadModel').onclick = async () => {
    try { await fetch('/api/model/offload', {method: 'POST'}); } catch (_) {}
    toast('Model unloaded — it reloads on your next message');
  };
  if ($('advToggle')) $('advToggle').onclick = () => {
    const b = $('advBody');
    const open = b.classList.toggle('hidden') === false;
    $('advToggle').classList.toggle('open', open);
    $('advToggle').setAttribute('aria-expanded', String(open));
  };
  const offloadBox = $('sOffload');
  if (offloadBox) { offloadBox.checked = storeGet('saathi_offload', '0') === '1'; offloadBox.onchange = () => storeSet('saathi_offload', offloadBox.checked ? '1' : '0'); }
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && offloadBox && offloadBox.checked) {
      try { fetch('/api/model/offload', {method: 'POST', keepalive: true}); } catch (_) {}
    }
  });
  const autonavBox = $('sAutoNav');
  if (autonavBox) { autonavBox.checked = storeGet('saathi_autonav', '0') === '1'; autonavBox.onchange = () => storeSet('saathi_autonav', autonavBox.checked ? '1' : '0'); }
  const voiceInBox = $('sVoiceIn');
  const applyVoiceIn = () => { if (micBtn) micBtn.style.display = (voiceInBox && !voiceInBox.checked) ? 'none' : ''; };
  if (voiceInBox) { voiceInBox.checked = storeGet('saathi_voicein', '1') === '1'; voiceInBox.onchange = () => { storeSet('saathi_voicein', voiceInBox.checked ? '1' : '0'); applyVoiceIn(); }; applyVoiceIn(); }
  const spokenSel = $('sSpokenLang');
  if (spokenSel) { spokenSel.value = storeGet('saathi_spoken', 'auto'); spokenSel.onchange = () => storeSet('saathi_spoken', spokenSel.value); }
  const langSel = $('sLang');
  if (langSel) { langSel.value = storeGet('saathi_lang', 'en'); langSel.onchange = () => storeSet('saathi_lang', langSel.value); }
  const hfBox = $('sHandsFree');
  if (hfBox) { hfBox.checked = storeGet('saathi_handsfree', '0') === '1'; hfBox.onchange = () => storeSet('saathi_handsfree', hfBox.checked ? '1' : '0'); }
  const hfTok = $('hfToken'), hfUse = $('sUseHf');
  if (hfTok) { hfTok.value = storeGet('saathi_hf_token', ''); hfTok.onchange = () => storeSet('saathi_hf_token', hfTok.value.trim()); }
  if (hfUse) { hfUse.checked = storeGet('saathi_use_hf', '0') === '1'; hfUse.onchange = () => storeSet('saathi_use_hf', hfUse.checked ? '1' : '0'); }
  if ($('sApiPort')) $('sApiPort').value = location.port || '8080';
  if ($('apiKey')) $('apiKey').onchange = () => saveServerSettings({api_key: $('apiKey').value.trim()}).then(r => { if (r.settings) toast('API key saved'); });
  if ($('sExportChats')) $('sExportChats').onclick = async () => {
    try {
      const list = await (await fetch('/api/chats')).json();
      const chats = [];
      for (const c of (list.chats || [])) {
        try { chats.push(await (await fetch('/api/chats/' + c.id)).json()); } catch (_) {}
      }
      const blob = new Blob([JSON.stringify({exported_at: new Date().toISOString(), chats}, null, 2)], {type: 'application/json'});
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'saathi-chats-export.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      toast('Chats exported ✓');
    } catch (_) { toast('Export failed'); }
  };
})();

/* ---------------- pals & generation settings ---------------- */
const PAL_COLORS = ['grey', 'mono', 'sky', 'blue', 'green', 'pink', 'orange', 'wine'];
const TALENT_FALLBACK = {html_preview: false, math: true, datetime: true, web_search: true, read_page: true};
const GEN_FALLBACK = {n_predict: 256, include_thinking: true, temperature: 0.3, top_k: 40, top_p: 0.95, min_p: 0.05, xtc_threshold: 0.1, xtc_probability: 0, typical_p: 1, penalty_last_n: 64, penalty_repeat: 1, penalty_freq: 0, penalty_present: 0, mirostat: 0, seed: -1, jinja: false};
const GEN_SYSTEM_FALLBACK = Object.assign({}, GEN_FALLBACK, {n_predict: 0, temperature: 0.7, jinja: true});
let palsCache = [], globalGen = Object.assign({}, GEN_FALLBACK), systemGen = Object.assign({}, GEN_SYSTEM_FALLBACK);
let activePalId = null;
let thinkOn = true;
try { thinkOn = localStorage.getItem('saathi_think') !== '0'; } catch (_) {}
function paintThinkBtn() { const b = $('thinkBtn'); if (b) b.classList.toggle('think-on', thinkOn); }
function syncThinkFromGen() {
  try { if (localStorage.getItem('saathi_think') == null) thinkOn = globalGen.include_thinking !== false; } catch (_) {}
  paintThinkBtn();
}
try { const v = parseInt(localStorage.getItem('saathi_active_pal') || '', 10); if (v > 0) activePalId = v; } catch (_) {}
function activePal() { return palsCache.find(p => p.id === activePalId) || null; }
function paintAiContent(el, text, who) {
  el.dataset.raw = text || '';
  const pal = activePal();
  const raw = String(text || '');
  const thinkRe = /<think>([\s\S]*?)<\/think>/g;
  if (who === 'ai' && thinkRe.test(raw)) {
    el.innerHTML = '';
    const addT = t => { if (t) { const s = document.createElement('span'); s.innerHTML = linkify(t); el.appendChild(s); } };
    let last = 0, m;
    while ((m = thinkRe.exec(raw))) {
      addT(raw.slice(last, m.index));
      const d = document.createElement('details'); d.className = 'think-box';
      const sm = document.createElement('summary'); sm.textContent = 'Thinking';
      const c = document.createElement('div'); c.textContent = m[1].trim();
      d.appendChild(sm); d.appendChild(c); el.appendChild(d);
      last = m.index + m[0].length;
    }
    addT(raw.slice(last));
    return;
  }
  if (who !== 'ai' || !pal || !pal.talents || !pal.talents.html_preview || !raw.includes('```html')) {
    el.innerHTML = linkify(text); return;
  }
  el.innerHTML = '';
  const re = /```html[^\n]*\n?([\s\S]*?)```/g;
  let last = 0, m;
  const addText = t => { if (t) { const s = document.createElement('span'); s.innerHTML = linkify(t); el.appendChild(s); } };
  while ((m = re.exec(text))) {
    addText(text.slice(last, m.index));
    const f = document.createElement('iframe');
    f.className = 'html-preview'; f.setAttribute('sandbox', ''); f.title = 'HTML preview';
    f.srcdoc = m[1];
    el.appendChild(f);
    last = m.index + m[0].length;
  }
  addText(text.slice(last));
}
function palWelcomeHtml(pal) {
  const chips = shuffledCopy(pal.prompts || []).map(q => '<button class="chip" type="button" data-q="' + escH(q) + '">' + escH(q) + '</button>').join('');
  const head = pal.greeting ? '<h2>' + escH(pal.greeting) + '</h2>' : '<h2>Offline AI chat</h2>';
  return '<div class="welcome"><div class="orb">' + ICONS.sparkles + '</div>' + head
    + '<p>New chat with <b>' + escH(pal.name) + '</b> — Saathi Pal, offline.</p>'
    + (chips ? '<div class="chips">' + chips + '</div>' : '') + '</div>';
}
function updatePalBtn() {
  const btn = $('palBtn'); if (!btn) return;
  const pal = activePal();
  btn.innerHTML = '<span class="pal-chev">' + ICONS.chevD + '</span><span class="pal-dot pal-dot-' + (pal ? pal.color : 'grey') + '"></span>Pal: ' + escH(pal ? pal.name : 'None');
}
function setActivePal(id) {
  activePalId = id || null;
  try {
    if (activePalId) localStorage.setItem('saathi_active_pal', String(activePalId));
    else localStorage.removeItem('saathi_active_pal');
  } catch (_) {}
  updatePalBtn();
  if (!box.querySelector('.msg')) showWelcome();
}
async function loadPals() {
  try {
    const d = await (await fetch('/api/pals')).json();
    palsCache = d.pals || [];
    if (d.global_gen) globalGen = Object.assign({}, GEN_FALLBACK, d.global_gen);
    if (d.system_gen) systemGen = Object.assign({}, GEN_SYSTEM_FALLBACK, d.system_gen);
  } catch (_) {}
  if (activePalId && !palsCache.some(p => p.id === activePalId)) activePalId = null;
  updatePalBtn();
  renderPalsPage();
  syncThinkFromGen();
}
function palRowEl(pal, onPick) {
  const row = document.createElement('div');
  row.className = 'pal-row' + ((!pal && !activePalId) || (pal && pal.id === activePalId) ? ' active' : '');
  const sub = pal ? (pal.greeting || (pal.prompts || [])[0] || 'Custom pal') : 'Disable active pal';
  row.innerHTML = '<span class="pal-dot pal-dot-' + (pal ? pal.color : 'grey') + '"></span>'
    + '<span class="grow"><span>' + escH(pal ? pal.name : 'No Pal') + '</span>'
    + '<span class="sub" style="display:block">' + escH(sub) + '</span></span>'
    + ((!pal && !activePalId) || (pal && pal.id === activePalId) ? '<span>✓</span>' : '');
  row.onclick = () => onPick(pal);
  if (pal) {
    const ed = document.createElement('button');
    ed.type = 'button'; ed.className = 'pal-edit'; ed.textContent = '⚙'; ed.title = 'Edit pal';
    ed.onclick = ev => { ev.stopPropagation(); openEditPal(pal); };
    row.appendChild(ed);
  }
  return row;
}
let pickerTab = 'pals';
function renderPalsSheet() {
  $('pickerTabPals').classList.toggle('seg-on', pickerTab === 'pals');
  $('pickerTabModels').classList.toggle('seg-on', pickerTab === 'models');
  $('palsSheetList').classList.toggle('hidden', pickerTab !== 'pals');
  $('pickerModelsList').classList.toggle('hidden', pickerTab !== 'models');
  if (pickerTab === 'models') { renderPickerModels(); return; }
  const wrap = $('palsSheetList'); if (!wrap) return;
  wrap.innerHTML = '';
  wrap.appendChild(palRowEl(null, () => { setActivePal(null); $('palsSheet').classList.add('hidden'); toast('No pal active'); }));
  palsCache.forEach(pal => wrap.appendChild(palRowEl(pal, () => {
    setActivePal(pal.id); $('palsSheet').classList.add('hidden'); toast('Pal: ' + pal.name);
  })));
}
async function renderPickerModels() {
  const wrap = $('pickerModelsList'); if (!wrap) return;
  wrap.innerHTML = '<div class="side-empty">Loading models…</div>';
  let data = null, st = null;
  try { data = await (await fetch('/api/models')).json(); } catch (_) {}
  try { st = await (await fetch('/api/status')).json(); } catch (_) {}
  const installed = ((data && data.models) || []).filter(m => m.installed);
  wrap.innerHTML = '';
  if (!installed.length) {
    const d = document.createElement('div'); d.className = 'side-empty';
    d.textContent = 'No models downloaded yet.';
    wrap.appendChild(d);
  }
  installed.forEach(m => {
    const sel = st && (st.selected === m.file || st.model_loaded === m.file);
    const row = document.createElement('div');
    row.className = 'pal-row' + (sel ? ' active' : '');
    const sz = m.installed_mb ? ' · ' + Math.round(m.installed_mb) + ' MB' : '';
    row.innerHTML = '<span class="grow"><span>' + escH(m.name) + '</span>'
      + '<span class="sub" style="display:block">' + escH(m.file + sz) + '</span></span>'
      + (sel ? '<span>✓</span>' : '');
    row.onclick = async () => {
      await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: m.file})});
      $('palsSheet').classList.add('hidden');
      refreshStatus(); loadModels();
      toast('Model: ' + m.name);
    };
    wrap.appendChild(row);
  });
  const foot = document.createElement('button');
  foot.type = 'button'; foot.className = 'ghost'; foot.style.width = '100%';
  foot.innerHTML = ICONS.download + ' Download more models <span class="chev">' + ICONS.chevR + '</span>';
  foot.onclick = () => { $('palsSheet').classList.add('hidden'); navigateTo('/models'); };
  wrap.appendChild(foot);
}
$('pickerTabPals') && ($('pickerTabPals').onclick = () => { pickerTab = 'pals'; renderPalsSheet(); });
$('pickerTabModels') && ($('pickerTabModels').onclick = () => { pickerTab = 'models'; renderPalsSheet(); });
function renderPalsPage() {
  const wrap = $('palsPageList'); if (!wrap) return;
  wrap.innerHTML = '';
  wrap.appendChild(palRowEl(null, () => setActivePal(null)));
  palsCache.forEach(pal => wrap.appendChild(palRowEl(pal, () => setActivePal(pal.id))));
  if (!palsCache.length) {
    const d = document.createElement('div'); d.className = 'side-empty';
    d.textContent = 'No pals yet — create one below.';
    wrap.appendChild(d);
  }
}
function openPalsSheet(tab) { pickerTab = tab || 'pals'; renderPalsSheet(); $('palsSheet').classList.remove('hidden'); }
$('palBtn') && ($('palBtn').onclick = () => openPalsSheet('pals'));
$('palsSheetClose') && ($('palsSheetClose').onclick = () => $('palsSheet').classList.add('hidden'));
$('palsNewPageBtn') && ($('palsNewPageBtn').onclick = () => openEditPal(null));
$('sGoPals') && ($('sGoPals').onclick = () => navigateTo('/pals'));
$('sGoGen') && ($('sGoGen').onclick = () => openGenSheet({mode: 'global'}));

/* ---------------- edit pal sheet ---------------- */
let editingPalId = null, palDraft = null;
function renderEpPrompts() {
  const wrap = $('epPrompts'); wrap.innerHTML = '';
  (palDraft.prompts || []).forEach((q, i) => {
    const row = document.createElement('div'); row.className = 'ep-prompt-row';
    const inp = document.createElement('input');
    inp.className = 'text-input'; inp.value = q; inp.placeholder = 'Suggested prompt…' + (i + 1);
    inp.oninput = () => { palDraft.prompts[i] = inp.value; };
    const rm = document.createElement('button');
    rm.type = 'button'; rm.className = 'ghost'; rm.innerHTML = ICONS.x; rm.title = 'Remove prompt';
    rm.onclick = () => { palDraft.prompts.splice(i, 1); renderEpPrompts(); };
    row.appendChild(inp); row.appendChild(rm); wrap.appendChild(row);
  });
}
function renderEpColors() {
  const wrap = $('epColors'); wrap.innerHTML = '';
  PAL_COLORS.forEach(c => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'pal-swatch pal-dot-' + c + (palDraft.color === c ? ' sel' : '');
    b.title = c; b.dataset.color = c;
    b.onclick = () => { palDraft.color = c; renderEpColors(); };
    wrap.appendChild(b);
  });
}
function collectPalDraft() {
  palDraft.name = $('epName').value.trim();
  palDraft.system_prompt = $('epSystem').value;
  palDraft.greeting = $('epGreeting').value;
  palDraft.talents = {
    html_preview: $('epTalHtml').checked, math: $('epTalMath').checked,
    datetime: $('epTalDate').checked, web_search: $('epTalWeb').checked,
    read_page: $('epTalRead').checked,
  };
  return palDraft;
}
/* ---------------- pal knowledge files ---------------- */
async function loadEpDocs() {
  const wrap = $('epDocs'); if (!wrap) return;
  wrap.innerHTML = '';
  if (!editingPalId) {
    const d = document.createElement('div'); d.className = 'muted';
    d.textContent = 'Save the pal first — then reopen it here to attach knowledge files.';
    wrap.appendChild(d);
    return;
  }
  try {
    const r = await (await fetch('/api/pals/' + editingPalId + '/docs')).json();
    if (r.error) {
      const d = document.createElement('div'); d.className = 'muted'; d.textContent = r.error;
      wrap.appendChild(d); return;
    }
    if (!r.docs || !r.docs.length) {
      const d = document.createElement('div'); d.className = 'muted';
      d.textContent = 'No knowledge files yet.';
      wrap.appendChild(d); return;
    }
    r.docs.forEach(doc => {
      const row = document.createElement('div'); row.className = 'doc-row';
      const mid = document.createElement('div'); mid.className = 'grow';
      const nm = document.createElement('div'); nm.textContent = doc.name;
      const sub = document.createElement('div'); sub.className = 'muted';
      sub.textContent = Math.round((doc.chars || 0) / 1000) + 'k characters · '
        + (doc.chunks || 0) + ' excerpts';
      mid.appendChild(nm); mid.appendChild(sub);
      const del = document.createElement('button');
      del.type = 'button'; del.className = 'ghost icon-btn';
      del.innerHTML = ICONS.trash; del.title = 'Remove file';
      del.onclick = async () => {
        if (!(await uiConfirm('Remove "' + doc.name + '" from this pal\u2019s knowledge?', 'Remove file', {danger: true}))) return;
        await fetch('/api/pals/' + editingPalId + '/docs/' + doc.id, {method: 'DELETE'});
        loadEpDocs();
        toast('File removed');
      };
      row.appendChild(mid); row.appendChild(del);
      wrap.appendChild(row);
    });
  } catch (_) { wrap.innerHTML = '<div class="muted">Could not load knowledge files.</div>'; }
}
if ($('epDocAdd')) $('epDocAdd').onclick = () => { if ($('epDocInput')) $('epDocInput').click(); };
if ($('epDocInput')) $('epDocInput').onchange = async () => {
  const inp = $('epDocInput');
  const f = inp.files && inp.files[0];
  inp.value = '';
  if (!f || !editingPalId) return;
  if (f.size > 2500000) { toast('File too large — about 2.5 MB max'); return; }
  try {
    const buf = new Uint8Array(await f.arrayBuffer());
    let bin = '';
    for (let i = 0; i < buf.length; i += 0x8000) {
      bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    }
    const r = await (await fetch('/api/pals/' + editingPalId + '/docs', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({name: f.name, filename: f.name, file_b64: btoa(bin)})})).json();
    if (r.error) { toast('⚠ ' + r.error); return; }
    loadEpDocs();
    toast('Knowledge file added ✓');
  } catch (_) { toast('Could not add that file'); }
};
function openEditPal(pal) {
  editingPalId = pal ? pal.id : null;
  palDraft = pal ? JSON.parse(JSON.stringify(pal))
    : {name: '', system_prompt: '', greeting: '', prompts: [], color: 'grey',
       talents: Object.assign({}, TALENT_FALLBACK), gen: null};
  $('epTitle').textContent = pal ? 'Edit Pal' : 'New Pal';
  $('epName').value = palDraft.name || '';
  $('epSystem').value = palDraft.system_prompt || '';
  $('epGreeting').value = palDraft.greeting || '';
  $('epTalHtml').checked = !!palDraft.talents.html_preview;
  $('epTalMath').checked = palDraft.talents.math !== false;
  $('epTalDate').checked = palDraft.talents.datetime !== false;
  $('epTalWeb').checked = palDraft.talents.web_search !== false;
  $('epTalRead').checked = palDraft.talents.read_page !== false;
  $('epDelete').classList.toggle('hidden', !pal);
  $('epGenHint').textContent = palDraft.gen ? 'Custom generation settings' : 'Inherits global generation settings';
  renderEpPrompts(); renderEpColors();
  loadEpDocs();
  $('editPalSheet').classList.remove('hidden');
}
$('epAddPrompt') && ($('epAddPrompt').onclick = () => { palDraft.prompts.push(''); renderEpPrompts(); const ins = $('epPrompts').querySelectorAll('input'); if (ins.length) ins[ins.length - 1].focus(); });
$('epClose') && ($('epClose').onclick = () => $('editPalSheet').classList.add('hidden'));
$('epCancel') && ($('epCancel').onclick = () => $('editPalSheet').classList.add('hidden'));
$('epSave') && ($('epSave').onclick = async () => {
  const d = collectPalDraft();
  if (!d.name) { toast('Pal needs a name'); return; }
  try {
    const url = editingPalId ? '/api/pals/' + editingPalId : '/api/pals';
    const r = await (await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(d)})).json();
    if (!r.pal) { toast('⚠ ' + (r.error || 'save failed')); return; }
    $('editPalSheet').classList.add('hidden');
    await loadPals();
    toast('Pal saved ✓');
  } catch (_) { toast('Could not save pal'); }
});
$('epDelete') && ($('epDelete').onclick = async () => {
  if (!editingPalId || !(await uiConfirm('Delete this pal?', 'Delete pal', {danger: true}))) return;
  try {
    await fetch('/api/pals/' + editingPalId, {method: 'DELETE'});
    if (activePalId === editingPalId) setActivePal(null);
    $('editPalSheet').classList.add('hidden');
    await loadPals();
    toast('Pal deleted');
  } catch (_) { toast('Could not delete pal'); }
});
$('epGenBtn') && ($('epGenBtn').onclick = () => {
  collectPalDraft();
  openGenSheet({mode: 'pal', name: palDraft.name || 'Pal', initial: palDraft.gen,
    onSave: g => {
      palDraft.gen = g;
      $('epGenHint').textContent = g ? 'Custom generation settings' : 'Inherits global generation settings';
    }});
});

/* ---------------- generation settings sheet ---------------- */
const GEN_FIELDS = [
  {key: 'temperature', cap: 'TEMPERATURE', desc: 'Control creativity vs predictability. Higher values make responses more creative but less focused', min: 0, max: 2, step: 0.05},
  {key: 'top_k', cap: 'TOP K', desc: 'Control creativity by limiting word choices to the K most likely options. Lower values make responses more focused', min: 0, max: 100, step: 1},
  {key: 'top_p', cap: 'TOP P', desc: 'Balance creativity and coherence. Higher values (near 1.0) allow more creative but potentially less focused responses', min: 0, max: 1, step: 0.01},
  {key: 'min_p', cap: 'MIN P', desc: 'The minimum probability for a token to be considered. Filter out unlikely words to reduce nonsensical or out-of-context responses', min: 0, max: 1, step: 0.01},
  {key: 'xtc_threshold', cap: 'XTC THRESHOLD', desc: 'Set a minimum probability threshold for tokens to be removed via XTC sampler. (> 0.5 disables XTC)', min: 0, max: 1, step: 0.01},
  {key: 'xtc_probability', cap: 'XTC PROBABILITY', desc: 'Set the chance for token removal via XTC sampler. 0 is disabled', min: 0, max: 1, step: 0.01},
  {key: 'typical_p', cap: 'TYPICAL P', desc: 'Enable locally typical sampling with parameter p. 1.0 is disabled', min: 0, max: 1, step: 0.01},
  {key: 'penalty_last_n', cap: 'PENALTY LAST N', desc: 'How far back to check for repetition. Larger values help prevent long-term repetition', min: 0, max: 512, step: 1},
  {key: 'penalty_repeat', cap: 'PENALTY REPEAT', desc: 'Discourage word repetition. Higher values make responses use more diverse language', min: 0, max: 2, step: 0.05},
  {key: 'penalty_freq', cap: 'PENALTY FREQ', desc: 'Penalize overused words. Higher values encourage using a broader vocabulary', min: -2, max: 2, step: 0.05},
  {key: 'penalty_present', cap: 'PENALTY PRESENT', desc: 'Reduce repetition of themes and ideas. Higher values encourage more diverse content', min: -2, max: 2, step: 0.05},
];
let genCtx = null, genPalCtx = null, genCleared = false;
function buildGenFields() {
  const wrap = $('genFields'); if (!wrap || wrap.childNodes.length) return;
  GEN_FIELDS.forEach(f => {
    const cap = document.createElement('div'); cap.className = 'gen-cap'; cap.textContent = f.cap;
    const desc = document.createElement('div'); desc.className = 'muted'; desc.textContent = f.desc;
    const row = document.createElement('div'); row.className = 'gen-slider-row';
    const range = document.createElement('input');
    range.type = 'range'; range.min = f.min; range.max = f.max; range.step = f.step; range.id = 'gf_' + f.key;
    const num = document.createElement('input');
    num.className = 'text-input gen-num'; num.id = 'gn_' + f.key; num.setAttribute('inputmode', 'decimal');
    range.oninput = () => { num.value = range.value; genCleared = false; };
    num.onchange = () => {
      let v = parseFloat(num.value);
      if (isNaN(v)) v = parseFloat(range.value) || 0;
      v = Math.max(f.min, Math.min(f.max, v));
      range.value = v; num.value = v; genCleared = false;
    };
    row.appendChild(range); row.appendChild(num);
    wrap.appendChild(cap); wrap.appendChild(desc); wrap.appendChild(row);
  });
}
function fillGenSheet(g) {
  buildGenFields();
  const custom = (g.n_predict || 0) > 0;
  $('genNpUnlim').classList.toggle('seg-on', !custom);
  $('genNpCustom').classList.toggle('seg-on', custom);
  $('genNpNumWrap').classList.toggle('hidden', !custom);
  if (custom) $('genNpNum').value = g.n_predict;
  $('genThink').checked = g.include_thinking !== false;
  GEN_FIELDS.forEach(f => {
    const r = $('gf_' + f.key), n = $('gn_' + f.key);
    if (r && n) { r.value = g[f.key]; n.value = g[f.key]; }
  });
  document.querySelectorAll('#genMiroSeg button').forEach(b =>
    b.classList.toggle('seg-on', parseInt(b.dataset.v, 10) === (g.mirostat || 0)));
  $('genSeed').value = g.seed != null ? g.seed : -1;
  $('genJinja').checked = !!g.jinja;
}
function readGenSheet() {
  const g = {n_predict: 0, include_thinking: $('genThink').checked, seed: -1, mirostat: 0, jinja: $('genJinja').checked};
  if ($('genNpCustom').classList.contains('seg-on')) {
    const v = parseInt($('genNpNum').value, 10);
    g.n_predict = isNaN(v) ? 256 : Math.max(1, Math.min(8192, v));
  }
  GEN_FIELDS.forEach(f => {
    const n = $('gn_' + f.key);
    let v = n ? parseFloat(n.value) : NaN;
    if (isNaN(v)) v = GEN_FALLBACK[f.key];
    g[f.key] = f.step >= 1 ? Math.round(v) : v;
  });
  const segOn = document.querySelector('#genMiroSeg button.seg-on');
  g.mirostat = segOn ? parseInt(segOn.dataset.v, 10) : 0;
  const seed = parseInt($('genSeed').value, 10);
  g.seed = isNaN(seed) ? -1 : seed;
  return g;
}
async function saveGlobalGen(g) {
  const r = await saveServerSettings({gen: g});
  if (r && r.settings && r.settings.gen) globalGen = Object.assign({}, GEN_FALLBACK, r.settings.gen);
  return r;
}
function openGenSheet(ctx) {
  genCtx = ctx; genCleared = false;
  $('genResetMenu').classList.add('hidden');
  if (ctx.mode === 'pal') {
    genPalCtx = ctx;
    $('genTitle').textContent = 'Generation Settings - ' + ctx.name;
    const inherited = !ctx.initial;
    $('genBanner').classList.toggle('hidden', !inherited);
    if (inherited) $('genBannerText').textContent = 'Inherited settings for ' + ctx.name;
    $('genResetClear').classList.remove('hidden');
    fillGenSheet(ctx.initial ? Object.assign({}, globalGen, ctx.initial) : Object.assign({}, globalGen));
  } else {
    $('genTitle').textContent = 'Generation Settings';
    $('genBanner').classList.add('hidden');
    $('genResetClear').classList.add('hidden');
    fillGenSheet(Object.assign({}, globalGen));
  }
  $('genSheet').classList.remove('hidden');
}
$('genBanner') && ($('genBanner').onclick = () => {
  openGenSheet({mode: 'global', fromBanner: true,
    onSave: async g => { await saveGlobalGen(g); toast('Global generation settings saved'); if (genPalCtx) openGenSheet(genPalCtx); }});
});
$('genNpUnlim') && ($('genNpUnlim').onclick = () => { $('genNpUnlim').classList.add('seg-on'); $('genNpCustom').classList.remove('seg-on'); $('genNpNumWrap').classList.add('hidden'); genCleared = false; });
$('genNpCustom') && ($('genNpCustom').onclick = () => { $('genNpCustom').classList.add('seg-on'); $('genNpUnlim').classList.remove('seg-on'); $('genNpNumWrap').classList.remove('hidden'); if (!$('genNpNum').value) $('genNpNum').value = 256; genCleared = false; });
document.querySelectorAll('#genMiroSeg button').forEach(b => {
  b.onclick = () => {
    document.querySelectorAll('#genMiroSeg button').forEach(x => x.classList.remove('seg-on'));
    b.classList.add('seg-on'); genCleared = false;
  };
});
$('genResetBtn') && ($('genResetBtn').onclick = () => $('genResetMenu').classList.toggle('hidden'));
document.querySelectorAll('#genResetMenu button').forEach(b => {
  b.onclick = () => {
    $('genResetMenu').classList.add('hidden');
    if (b.dataset.act === 'global') { fillGenSheet(Object.assign({}, globalGen)); genCleared = false; }
    else if (b.dataset.act === 'system') { fillGenSheet(Object.assign({}, systemGen)); genCleared = false; }
    else if (b.dataset.act === 'clear') { fillGenSheet(Object.assign({}, globalGen)); genCleared = true; }
  };
});
$('genClose') && ($('genClose').onclick = () => $('genSheet').classList.add('hidden'));
$('genSave') && ($('genSave').onclick = async () => {
  const g = readGenSheet();
  const ctx = genCtx || {mode: 'global'};
  $('genSheet').classList.add('hidden');
  if (ctx.mode === 'pal') {
    if (ctx.onSave) await ctx.onSave(genCleared ? null : g);
  } else if (ctx.onSave) {
    await ctx.onSave(g);
  } else {
    await saveGlobalGen(g);
    toast('Global generation settings saved');
  }
});
['palsSheet', 'editPalSheet', 'genSheet', 'legalSheet', 'modelInfoSheet'].forEach(id => {
  const el = $(id);
  if (el) el.addEventListener('click', e => { if (e.target === el) el.classList.add('hidden'); });
});
loadPals();

/* ---------------- PocketPal chat header & composer ---------------- */
function downloadJSON(obj, filename) {
  const blob = new Blob([JSON.stringify(obj, null, 2)], {type: 'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
async function exportAllChats() {
  try {
    const list = await (await fetch('/api/chats')).json();
    const chats = [];
    for (const c of (list.chats || [])) {
      try { chats.push(await (await fetch('/api/chats/' + c.id)).json()); } catch (_) {}
    }
    downloadJSON({exported_at: new Date().toISOString(), chats}, 'saathi-chats-export.json');
    toast('Chats exported ✓');
  } catch (_) { toast('Export failed'); }
}
function currentChatEntry() { return chatsCache.find(c => c.id === currentChatId) || null; }
let modelNameByFile = {};
async function fillModelNames() {
  try {
    const d = await (await fetch('/api/models')).json();
    (d.models || []).forEach(m => { modelNameByFile[m.file] = m.name; });
    refreshStatus();
  } catch (_) {}
}
fillModelNames();
function paintSendBtn() { if (!sending) sendBtn.innerHTML = input.value.trim() ? ICONS.send : ICONS.arrowUp; }
function openChatHeaderMenu(anchor) {
  const m = $('chatMenu'); if (!m || !anchor) return;
  const place = () => {
    m.classList.remove('hidden');
    const rect = anchor.getBoundingClientRect();
    const mw = m.offsetWidth, mh = m.offsetHeight;
    let left = Math.max(8, Math.min(rect.right - mw, innerWidth - mw - 8));
    let top = rect.bottom + 6;
    if (top + mh > innerHeight - 8) top = Math.max(8, rect.top - mh - 6);
    m.style.left = left + 'px'; m.style.top = top + 'px';
  };
  const item = (label, fn, danger) => {
    const b = document.createElement('button'); b.type = 'button'; b.innerHTML = label;
    if (danger) b.className = 'danger';
    b.onclick = ev => { ev.stopPropagation(); fn(); };
    m.appendChild(b);
    return b;
  };
  const sep = () => { const d = document.createElement('div'); d.className = 'mf-sep'; m.appendChild(d); };
  const showMain = () => {
    m.innerHTML = '';
    item(ICONS.gear + 'Generation settings', async () => {
      closeChatMenu();
      const pal = activePal();
      if (pal) {
        openGenSheet({mode: 'pal', name: pal.name, initial: pal.gen,
          onSave: async g => {
            await fetch('/api/pals/' + pal.id, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({gen: g})});
            await loadPals();
            toast('Generation settings saved for ' + pal.name);
          }});
      } else openGenSheet({mode: 'global'});
    });
    item(ICONS.box + 'Model <span class="chev">' + ICONS.chevR + '</span>', showModelsSub);
    sep();
    item(ICONS.copy + 'Duplicate chat history', async () => {
      if (!currentChatId) { toast('No chat yet — send a message first'); closeChatMenu(); return; }
      const r = await (await fetch('/api/chats/' + currentChatId + '/duplicate', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'})).json();
      closeChatMenu();
      if (r.chat && r.chat.id) { await loadHistoryList(); navigateTo('/chat/' + r.chat.id); toast('Chat duplicated'); }
      else toast('Duplicate failed: ' + (r.error || 'unknown error'));
    });
    item(ICONS.pencil + 'Rename', async () => {
      closeChatMenu();
      const entry = currentChatEntry();
      if (!currentChatId || !entry) { toast('No chat yet — send a message first'); return; }
      const t = await uiPrompt('Rename chat', entry.title || '');
      if (t == null) return;
      const title = t.trim();
      if (!title) return;
      const r = await (await fetch('/api/chats/' + currentChatId + '/meta', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({title})})).json();
      if (r.chat) { Object.assign(entry, r.chat); renderHistory(); toast('Renamed ✓'); }
    });
    item(ICONS.trash + 'Delete', async () => {
      closeChatMenu();
      if (!currentChatId) { toast('No chat yet'); return; }
      if (!(await uiConfirm('Delete this chat?', 'Delete chat', {danger: true}))) return;
      await fetch('/api/chats/' + currentChatId, {method: 'DELETE'});
      await loadHistoryList();
      newChat();
      toast('Chat deleted');
    }, true);
    item(ICONS.upload + 'Export/Import <span class="chev">' + ICONS.chevR + '</span>', showExportSub);
    place();
  };
  const showModelsSub = async () => {
    m.innerHTML = '';
    item(ICONS.chevL + 'Back', showMain);
    sep();
    let data = null, st = null;
    try { data = await (await fetch('/api/models')).json(); } catch (_) {}
    try { st = await (await fetch('/api/status')).json(); } catch (_) {}
    const installed = ((data && data.models) || []).filter(x => x.installed);
    if (!installed.length) item('No models downloaded', () => { closeChatMenu(); navigateTo('/models'); });
    installed.forEach(x => {
      const sel = st && (st.selected === x.file || st.model_loaded === x.file);
      item((sel ? '✓ ' : '') + x.name, async () => {
        await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file: x.file})});
        closeChatMenu();
        refreshStatus(); loadModels();
        toast('Model: ' + x.name);
      });
    });
    sep();
    item('Open Models page <span class="chev">' + ICONS.chevR + '</span>', () => { closeChatMenu(); navigateTo('/models'); });
    place();
  };
  const showExportSub = () => {
    m.innerHTML = '';
    item(ICONS.chevL + 'Back', showMain);
    sep();
    item('Export this chat', async () => {
      if (!currentChatId) { toast('No chat yet — send a message first'); closeChatMenu(); return; }
      let chat = null;
      try { chat = await (await fetch('/api/chats/' + currentChatId)).json(); } catch (_) {}
      closeChatMenu();
      if (!chat) { toast('Could not load chat'); return; }
      const name = ((chat.title || 'saathi-chat').replace(/[^\w\- ]+/g, '').trim() || 'saathi-chat') + '.json';
      downloadJSON(chat, name);
      toast('Chat exported ✓');
    });
    item('Export all chats', async () => { closeChatMenu(); await exportAllChats(); });
    item('Import chats…', () => { closeChatMenu(); const f = $('importFileInput'); if (f) f.click(); });
    place();
  };
  showMain();
}
$('chatHeadMenuBtn') && ($('chatHeadMenuBtn').onclick = ev => {
  ev.stopPropagation();
  const m = $('chatMenu');
  if (m && !m.classList.contains('hidden')) closeChatMenu();
  else openChatHeaderMenu($('chatHeadMenuBtn'));
});
$('headerNewBtn') && ($('headerNewBtn').onclick = () => newChat());
$('importFileInput') && ($('importFileInput').onchange = async ev => {
  const f = ev.target.files && ev.target.files[0];
  ev.target.value = '';
  if (!f) return;
  try {
    const parsed = JSON.parse(await f.text());
    const payload = (parsed && parsed.chats) ? parsed
      : (parsed && parsed.messages) ? {chats: [parsed]} : parsed;
    const r = await (await fetch('/api/chats/import', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)})).json();
    if (r.imported) { await loadHistoryList(); toast('Imported ' + r.imported + ' chat(s) ✓'); }
    else toast('Import failed: ' + (r.error || 'unknown error'));
  } catch (_) { toast('That file is not a Saathi Pal chat export'); }
});
$('thinkBtn') && ($('thinkBtn').onclick = () => {
  thinkOn = !thinkOn;
  try { localStorage.setItem('saathi_think', thinkOn ? '1' : '0'); } catch (_) {}
  paintThinkBtn();
  toast(thinkOn ? 'Think on — reasoning included' : 'Think off — reasoning stripped');
});
paintThinkBtn();
$('attachBtn') && ($('attachBtn').onclick = () => openPalsSheet('models'));
function syncVoiceBtn() {
  const cb = $('sHandsFree'), b = $('voiceBtn');
  if (cb && b) b.classList.toggle('on', cb.checked);
}
$('voiceBtn') && ($('voiceBtn').onclick = () => {
  const cb = $('sHandsFree');
  if (!cb) return;
  cb.checked = !cb.checked;
  if (cb.onchange) cb.onchange();
  syncVoiceBtn();
  toast(cb.checked ? 'Hands-free voice on' : 'Hands-free voice off');
});
const hfSettingsBox = $('sHandsFree');
if (hfSettingsBox) hfSettingsBox.addEventListener('change', syncVoiceBtn);
syncVoiceBtn();

/* ---------------- app info legal sheets ---------------- */
const LEGAL_TEXTS = {
  privacy: {title: 'Privacy Policy', body:
    'Saathi Pal runs entirely on this device. There are no accounts, no analytics and no cloud servers.\n\n'
    + 'Your chats, pals, memories and settings are stored only in the local database and browser storage on this device.\n\n'
    + 'Things that contact the internet — only when you use them:\n'
    + '• Downloading a model from Hugging Face\n'
    + '• Web search / read-page talents, which open or fetch the page you asked for\n\n'
    + 'Your Hugging Face token (optional, for gated models) never leaves this device except to Hugging Face itself when you download.'},
  terms: {title: 'Terms of Service', body:
    'Saathi Pal is provided for personal use, as-is, without warranty of any kind.\n\n'
    + 'Model weights are downloaded under their own licenses (for example Apache-2.0, the Gemma Terms, or Liquid\'s license — see each model\'s Hugging Face card). Please follow those terms.\n\n'
    + 'AI outputs can be wrong. You are responsible for anything you do with them.'},
  notices: {title: 'Open-source notices', body:
    'Built on open-source work:\n'
    + '• llama.cpp (llama-server) — MIT License\n'
    + '• Python standard library only (server)\n'
    + '• Offline knowledge pack adapted from the Buddy project (github.com/loginsilent1/buddy)\n'
    + '• Model weights under their own licenses — see each model\'s Hugging Face card\n\n'
    + 'Everything runs locally on your device; no data leaves it unless you use a web feature.'},
};
function openLegal(kind) {
  const t = LEGAL_TEXTS[kind]; if (!t) return;
  $('legalTitle').textContent = t.title;
  $('legalBody').textContent = t.body;
  $('legalSheet').classList.remove('hidden');
}
$('infoPrivacy') && ($('infoPrivacy').onclick = () => openLegal('privacy'));
$('infoTerms') && ($('infoTerms').onclick = () => openLegal('terms'));
$('infoNotices') && ($('infoNotices').onclick = () => openLegal('notices'));
$('legalClose') && ($('legalClose').onclick = () => $('legalSheet').classList.add('hidden'));

/* ---------------- floating dialogs (replace alert/confirm/prompt) ---------------- */
let uiDialogResolve = null, uiDialogMode = 'confirm';
function uiDialogOpen(opts) {
  if (uiDialogResolve) { const r = uiDialogResolve; uiDialogResolve = null; r(false); }
  return new Promise(resolve => {
    uiDialogResolve = resolve;
    uiDialogMode = opts.input ? 'prompt' : (opts.okOnly ? 'alert' : 'confirm');
    $('uiDialogTitle').textContent = opts.title || 'Saathi Pal';
    $('uiDialogMsg').textContent = opts.message || '';
    const inp = $('uiDialogInput');
    inp.classList.toggle('hidden', !opts.input);
    inp.value = opts.initial || '';
    inp.maxLength = 120;
    const yes = $('uiDialogYes'), no = $('uiDialogNo');
    yes.textContent = opts.yesLabel || 'Yes';
    no.textContent = opts.noLabel || 'No';
    no.classList.toggle('hidden', !!opts.okOnly);
    yes.classList.toggle('danger', !!opts.danger);
    $('uiDialog').classList.remove('hidden');
    setTimeout(() => { if (opts.input) { inp.focus(); inp.select(); } else if (!opts.okOnly) no.focus(); else yes.focus(); }, 40);
  });
}
function uiDialogClose(result) {
  const mode = uiDialogMode;
  const value = $('uiDialogInput') ? $('uiDialogInput').value : '';
  $('uiDialog').classList.add('hidden');
  const r = uiDialogResolve; uiDialogResolve = null;
  if (!r) return;
  if (mode === 'prompt') r(result ? value : null);
  else if (mode === 'alert') r(undefined);
  else r(!!result);
}
function uiConfirm(message, title, opts) {
  return uiDialogOpen({title: title || 'Are you sure?', message, danger: !!(opts && opts.danger)});
}
function uiAlert(message, title) {
  return uiDialogOpen({title: title || 'Saathi Pal', message, okOnly: true, yesLabel: 'OK'});
}
function uiPrompt(title, initial) {
  return uiDialogOpen({title: title || 'Saathi Pal', message: '', input: true, initial: initial || '', yesLabel: 'Save', noLabel: 'Cancel'});
}
$('uiDialogYes') && ($('uiDialogYes').onclick = () => uiDialogClose(true));
$('uiDialogNo') && ($('uiDialogNo').onclick = () => uiDialogClose(false));
$('uiDialog') && $('uiDialog').addEventListener('click', e => { if (e.target === $('uiDialog')) uiDialogClose(false); });
document.addEventListener('keydown', e => {
  if (!$('uiDialog') || $('uiDialog').classList.contains('hidden')) return;
  if (e.key === 'Escape') { e.preventDefault(); uiDialogClose(false); }
  else if (e.key === 'Enter' && e.target === $('uiDialogInput')) { e.preventDefault(); uiDialogClose(true); }
});

/* ---------------- Saathi Pal Plus ---------------- */
let plusAmount = null;
async function refreshPlus() {
  const hfSub = $('plusHandsSub');
  if (hfSub) {
    const on = storeGet('saathi_handsfree', '0') === '1';
    hfSub.textContent = on ? 'On — replies are spoken aloud' : 'Off — turn on in Settings or tap the voice button in chat';
  }
  try {
    const s = await (await fetch('/api/status')).json();
    const apiSub = $('plusApiSub');
    if (apiSub && s && s.settings) {
      apiSub.textContent = s.settings.serve_api ? 'On — serving /v1/chat/completions' : 'Off — turn on in Settings';
    }
  } catch (_) {}
}
document.querySelectorAll('#plusAmounts .plus-amt').forEach(b => {
  b.onclick = () => {
    document.querySelectorAll('#plusAmounts .plus-amt').forEach(x => x.classList.remove('sel'));
    b.classList.add('sel');
    plusAmount = b.dataset.amt;
    const cta = $('plusCta');
    cta.disabled = false;
    cta.classList.add('ready');
    cta.textContent = 'Get Plus · ' + plusAmount;
  };
});
$('plusCta') && ($('plusCta').onclick = async () => {
  if (!plusAmount) return;
  const ok = await uiDialogOpen({
    title: 'Saathi Pal Plus',
    message: 'Saathi Pal is free and open source — Hands-free voice and the Local API server are already unlocked in your app, no payment needed.\n\nIf you enjoy it, supporting the project on GitHub is the best way to keep it free.',
    yesLabel: 'Star on GitHub', noLabel: 'Close',
  });
  if (ok) window.open('https://github.com/loginsilent1/argon-omega', '_blank');
});
$('plusRestore') && ($('plusRestore').onclick = () => uiAlert(
  'Nothing to restore — every Saathi Pal feature is already unlocked. Hands-free voice and the Local API server are included free.', 'Saathi Pal Plus'));
$('plusClose') && ($('plusClose').onclick = () => navigateTo('/chat'));
$('plusRowVoice') && ($('plusRowVoice').onclick = () => navigateTo('/settings'));
$('plusRowApi') && ($('plusRowApi').onclick = () => navigateTo('/settings'));

/* ---------------- app info & benchmark ---------------- */
$('infoVer') && ($('infoVer').onclick = () => {
  const t = 'Saathi Pal v1.0.0 (lite)';
  if (navigator.clipboard) navigator.clipboard.writeText(t).then(toast('Copied version'));
  else toast(t);
});
$('infoTour') && ($('infoTour').onclick = () => newChat());
$('sGoInfo') && ($('sGoInfo').onclick = () => navigateTo('/info'));
$('sGoBenchmark') && ($('sGoBenchmark').onclick = () => navigateTo('/benchmark'));

const BENCH_PROMPT = 'Write a short paragraph about the Himalayas.';
function escH(t) {
  return String(t == null ? '' : t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}
function benchFmt(ms) {
  if (!ms) return '–';
  const s = Math.round(ms) / 1000;
  if (s < 60) return s.toFixed(1) + 's';
  return Math.floor(s / 60) + 'm ' + Math.floor(s % 60) + 's';
}
/* ---------------- benchmark (PocketPal-style) ---------------- */
let benchRamTotalMb = null, benchModelSizes = {};
function benchReadList() {
  try { return JSON.parse(localStorage.getItem('saathi_bench') || '[]'); } catch (_) { return []; }
}
function benchSaveList(list) {
  try { localStorage.setItem('saathi_bench', JSON.stringify(list.slice(0, 10))); } catch (_) {}
}
function paintBenchResults() {
  const wrap = $('bResults'); if (!wrap) return;
  const list = benchReadList();
  wrap.innerHTML = '';
  if (!list.length) { wrap.innerHTML = '<div class="side-empty">No results yet.</div>'; return; }
  list.forEach((r, idx) => {
    const card = document.createElement('div'); card.className = 'bench-card';
    const head = document.createElement('div'); head.className = 'bench-head';
    const title = document.createElement('b'); title.textContent = r.system || 'Model';
    const del = document.createElement('button');
    del.type = 'button'; del.className = 'mc-ico danger'; del.innerHTML = ICONS.trash; del.title = 'Delete result';
    del.onclick = () => {
      const l = benchReadList();
      l.splice(idx, 1);
      benchSaveList(l);
      paintBenchResults();
    };
    head.appendChild(title); head.appendChild(del);
    card.appendChild(head);
    const sub = document.createElement('div'); sub.className = 'muted';
    const subParts = [];
    if (r.sizeMb) subParts.push(fmtSizeMb(r.sizeMb));
    if (r.model) subParts.push(r.model);
    if (!r.loaded) subParts.push('⚠ instant mode (no model)');
    sub.textContent = subParts.join(' • ');
    card.appendChild(sub);
    const sec1 = document.createElement('div'); sec1.className = 'bench-sec';
    const s1t = document.createElement('div'); s1t.className = 'bsec-title'; s1t.textContent = 'Benchmark Config';
    const s1v = document.createElement('div');
    s1v.textContent = 'PP: ' + (r.ppTokens || 512) + ' • TG: ' + (r.tgTokens || 128) + ' • PL: 1 • Rep: ' + (r.reps || 1);
    sec1.appendChild(s1t); sec1.appendChild(s1v);
    card.appendChild(sec1);
    const sec2 = document.createElement('div'); sec2.className = 'bench-sec';
    const s2t = document.createElement('div'); s2t.className = 'bsec-title'; s2t.textContent = 'Model Settings';
    const s2a = document.createElement('div');
    s2a.textContent = 'Context: ' + (r.ctx || '–') + ' • Batch: 512 • UBatch: 512';
    const s2b = document.createElement('div');
    s2b.textContent = 'CPU Threads: ' + (r.threads || '–') + ' • GPU Layers: 0 • Device: CPU';
    const s2c = document.createElement('div');
    s2c.textContent = 'Flash Attention Disabled • Cache Types: q8_0 attempt, f16 fallback';
    sec2.appendChild(s2t); sec2.appendChild(s2a); sec2.appendChild(s2b); sec2.appendChild(s2c);
    card.appendChild(sec2);
    const metrics = document.createElement('div'); metrics.className = 'bench-metrics';
    const grid = document.createElement('div'); grid.className = 'bench-grid'; grid.style.marginTop = '0';
    const cell = (num, label, sub2) => {
      const d = document.createElement('div');
      const n = document.createElement('div'); n.className = 'bench-num'; n.textContent = num;
      const l = document.createElement('div'); l.className = 'muted'; l.textContent = label;
      d.appendChild(n); d.appendChild(l);
      if (sub2) { const s = document.createElement('div'); s.className = 'muted'; s.textContent = sub2; d.appendChild(s); }
      return d;
    };
    grid.appendChild(cell(r.pp ? r.pp.toFixed(2) + ' t/s' : '–', 'Prompt Processing'));
    grid.appendChild(cell(r.tg ? r.tg.toFixed(2) + ' t/s' : '–', 'Token Generation'));
    grid.appendChild(cell(benchFmt(r.total), 'Total Time'));
    grid.appendChild(cell(r.memPct ? r.memPct.toFixed(1) + '%' : '–', 'Peak Memory',
      r.memMb ? Math.round(r.memMb) + ' MB / ' + (r.ramGb || '–') + ' GB' : ''));
    metrics.appendChild(grid);
    const when = document.createElement('div'); when.className = 'muted'; when.style.marginTop = '.6rem';
    when.textContent = new Date(r.ts).toLocaleString();
    metrics.appendChild(when);
    card.appendChild(metrics);
    const foot = document.createElement('div'); foot.className = 'muted'; foot.style.marginTop = '.6rem';
    foot.innerHTML = '<i>Cannot share</i> <span title="Benchmark results stay on this device">ⓘ</span>';
    card.appendChild(foot);
    wrap.appendChild(card);
  });
}
const BENCH_BASE = 'Write a short paragraph about mountain landscapes, rivers and village life. ';
async function benchRunOnce(file, ppTokens, tgTokens) {
  let prompt = BENCH_BASE;
  while (prompt.length < ppTokens * 4) prompt += BENCH_BASE;
  const res = await fetch('/api/chat/stream', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({prompt, max_tokens: tgTokens})
  });
  if (!res.ok || !res.body) throw new Error('HTTP ' + res.status);
  const reader = res.body.getReader(), dec = new TextDecoder();
  let buf = '', doneEv = null;
  while (true) {
    const {value, done} = await reader.read(); if (done) break;
    buf += dec.decode(value, {stream: true});
    const lines = buf.split('\n'); buf = lines.pop();
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue;
      let ev; try { ev = JSON.parse(line.slice(6)); } catch (_) { continue; }
      if (ev.type === 'done') doneEv = ev;
    }
  }
  if (!doneEv) throw new Error('No result from server');
  return doneEv;
}
async function loadBenchmark() {
  $('bCores').textContent = navigator.hardwareConcurrency || '–';
  $('bBrowser').textContent = (navigator.userAgent || '').slice(0, 60) + '…';
  const summary = $('bDevSummary');
  try {
    const s = await (await fetch('/api/status')).json();
    if (s) {
      if (s.ram_total_mb) {
        benchRamTotalMb = s.ram_total_mb;
        $('bRam').textContent = (s.ram_used_mb / 1024).toFixed(1) + ' GB used of ' + (s.ram_total_mb / 1024).toFixed(1) + ' GB';
      }
      if (s.storage) $('bStorage').textContent = fmtBytes(s.storage.free) + ' free of ' + fmtBytes(s.storage.total);
      const line1 = navigator.platform || 'This device';
      const line2 = (navigator.hardwareConcurrency || '?') + ' cores'
        + (s.ram_total_mb ? ' • ' + Math.round(s.ram_total_mb / 1024) + ' GB' : '');
      if (summary) summary.innerHTML = escH(line1) + '<br>' + escH(line2);
      const sel = s.selected || '';
      const ms = await (await fetch('/api/models')).json();
      benchModelSizes = {};
      const opts = ((ms && ms.models) || []).filter(m => m.installed);
      opts.forEach(m => { benchModelSizes[m.file] = m.installed_mb != null ? m.installed_mb : m.size_mb; });
      $('bModel').innerHTML = opts.length
        ? opts.map(m => '<option value="' + escH(m.file) + '"' + (m.file === sel ? ' selected' : '') + '>' + escH(m.name) + '</option>').join('')
        : '<option value="">No model downloaded — use Models page</option>';
    }
  } catch (_) {}
  paintBenchResults();
}
$('benchDevToggle') && ($('benchDevToggle').onclick = () => {
  const b = $('benchDevBody'), open = b && !b.classList.contains('hidden');
  if (b) b.classList.toggle('hidden', open);
  $('benchDevToggle').setAttribute('aria-expanded', String(!open));
});
$('bAdvancedToggle') && ($('bAdvancedToggle').onclick = () => {
  const b = $('bAdvanced'), open = b && !b.classList.contains('hidden');
  if (b) b.classList.toggle('hidden', open);
  $('bAdvancedToggle').setAttribute('aria-expanded', String(!open));
});
$('bClear') && ($('bClear').onclick = () => { benchSaveList([]); paintBenchResults(); });
function benchClamp(v, lo, hi, fallback) {
  const n = parseInt(v, 10);
  return isNaN(n) ? fallback : Math.max(lo, Math.min(hi, n));
}
$('bStart') && ($('bStart').onclick = async () => {
  const btn = $('bStart'), st = $('bStatus'), file = $('bModel').value;
  const ppTokens = benchClamp($('bPP') && $('bPP').value, 64, 2048, 512);
  const tgTokens = benchClamp($('bTG') && $('bTG').value, 16, 512, 128);
  const reps = benchClamp($('bRep') && $('bRep').value, 1, 5, 3);
  btn.disabled = true;
  try {
    if (file) {
      await fetch('/api/model/select', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({file})});
    }
    const runs = [];
    for (let i = 0; i < reps; i++) {
      st.textContent = 'Running generation… rep ' + (i + 1) + '/' + reps;
      runs.push(await benchRunOnce(file, ppTokens, tgTokens));
    }
    const pick = ev => ({
      pp: ev.pp_tok_s || (ev.stats && ev.stats.pp_tok_s) || 0,
      tg: ev.tg_tok_s || (ev.stats && ev.stats.tg_tok_s) || 0,
      ms: ev.ms || (ev.stats && ev.stats.ms) || 0,
      rss: ev.rss_mb || 0,
      loaded: String(ev.source || '').startsWith('model:'),
      model: ev.model || file,
    });
    const stats = runs.map(pick);
    const avg = k => stats.reduce((a, x) => a + (x[k] || 0), 0) / (stats.length || 1);
    const memMb = Math.max.apply(null, stats.map(x => x.rss || 0).concat([0]));
    let ctx = null, ramTotal = benchRamTotalMb;
    try {
      const s = await (await fetch('/api/status')).json();
      if (s) { ctx = s.settings ? s.settings.ctx : null; if (s.ram_total_mb) ramTotal = s.ram_total_mb; }
    } catch (_) {}
    const selText = $('bModel').selectedOptions && $('bModel').selectedOptions[0]
      ? $('bModel').selectedOptions[0].textContent : file;
    const entry = {
      ts: Date.now(), system: selText || 'no model', loaded: stats.length ? stats[0].loaded : false,
      model: stats.length ? stats[0].model : file,
      device: (navigator.platform || 'web') + ' • ' + (navigator.hardwareConcurrency || '?') + ' cores',
      pp: avg('pp'), tg: avg('tg'),
      total: stats.reduce((a, x) => a + (x.ms || 0), 0),
      memMb, memPct: (ramTotal && memMb) ? memMb / ramTotal * 100 : 0,
      ramGb: ramTotal ? Math.round(ramTotal / 1024) : null,
      sizeMb: file ? benchModelSizes[file] : null,
      ppTokens, tgTokens, reps, ctx,
      threads: Math.max(1, Math.min(4, navigator.hardwareConcurrency || 2)),
    };
    const list = benchReadList();
    list.unshift(entry);
    benchSaveList(list);
    st.textContent = '✓ Done in ' + benchFmt(entry.total) + (entry.loaded ? '' : ' (instant mode — no model loaded)');
    paintBenchResults();
    refreshStatus();
  } catch (e) { st.textContent = e.message || 'Benchmark failed'; }
  btn.disabled = false;
});

/* ---------------- photo attach (vision chat) ----------------
   PocketPal-style: attach a photo, ask about it. The image is downscaled
   on-device and sent with the next message; a vision (VL) model +
   projector must be the active model for the reply to look at it. */
let attachedPhoto = null;
const photoBtn = $('photoBtn'), photoInput = $('photoInput'), photoPreview = $('photoPreview');
function paintPhotoPreview() {
  if (!photoPreview) return;
  photoPreview.classList.toggle('hidden', !attachedPhoto);
  if (attachedPhoto) {
    const t = $('photoThumb'); if (t) t.src = attachedPhoto;
    const n = $('photoName');
    if (n) n.textContent = 'Photo attached — a vision model is needed to see it';
  }
}
function clearAttachedPhoto() {
  attachedPhoto = null;
  if (photoInput) photoInput.value = '';
  paintPhotoPreview();
}
if (photoBtn && photoInput) photoBtn.onclick = () => photoInput.click();
if ($('photoClear')) $('photoClear').onclick = () => { clearAttachedPhoto(); toast('Photo removed'); };
if (photoInput) photoInput.onchange = () => {
  const f = photoInput.files && photoInput.files[0];
  if (!f) return;
  if (f.size > 12 * 1024 * 1024) { toast('Photo too large (max 12 MB)'); photoInput.value = ''; return; }
  const img = new Image();
  const url = URL.createObjectURL(f);
  img.onload = () => {
    try {
      const maxSide = 1024;
      const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(img.width * scale));
      canvas.height = Math.max(1, Math.round(img.height * scale));
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      URL.revokeObjectURL(url);
      attachedPhoto = canvas.toDataURL('image/jpeg', 0.85);
      paintPhotoPreview();
      toast('Photo attached — now ask about it');
    } catch (_) { toast('Could not read that photo'); }
  };
  img.onerror = () => { URL.revokeObjectURL(url); toast('Could not read that photo'); };
  img.src = url;
  photoInput.value = '';
};

/* ---------------- Hugging Face model browser ---------------- */
let hfCurrentFiles = [];
function openHfSheet() {
  $('hfSheet').classList.remove('hidden');
  const q = $('hfQuery'); if (q) q.focus();
}
if ($('hfClose')) $('hfClose').onclick = () => $('hfSheet').classList.add('hidden');
function hfRepoRow(m) {
  const row = document.createElement('div'); row.className = 'hf-row';
  const mid = document.createElement('div'); mid.className = 'grow';
  const id = document.createElement('div'); id.className = 'hf-id'; id.textContent = m.id;
  const sub = document.createElement('div'); sub.className = 'muted';
  sub.textContent = (m.pipeline_tag ? m.pipeline_tag + ' · ' : '')
    + Number(m.downloads || 0).toLocaleString() + ' downloads' + (m.gated ? ' · gated (token needed)' : '');
  mid.appendChild(id); mid.appendChild(sub);
  const btn = document.createElement('button'); btn.type = 'button'; btn.textContent = 'Files';
  btn.onclick = () => hfLoadFiles(m.id);
  row.appendChild(mid); row.appendChild(btn);
  return row;
}
async function hfSearch() {
  const q = ($('hfQuery').value || '').trim();
  const wrap = $('hfResults');
  wrap.innerHTML = '<div class="muted">Searching Hugging Face…</div>';
  try {
    const r = await (await fetch('/api/hf/search?q=' + encodeURIComponent(q))).json();
    wrap.innerHTML = '';
    if (r.error) {
      const d = document.createElement('div'); d.className = 'muted'; d.textContent = r.error;
      wrap.appendChild(d); return;
    }
    if (!r.models || !r.models.length) {
      const d = document.createElement('div'); d.className = 'muted';
      d.textContent = 'No GGUF models found' + (q ? ' for "' + q + '"' : '') + '.';
      wrap.appendChild(d); return;
    }
    r.models.forEach(m => wrap.appendChild(hfRepoRow(m)));
  } catch (_) { wrap.innerHTML = '<div class="muted">Search failed — check your connection.</div>'; }
}
if ($('hfSearchBtn')) $('hfSearchBtn').onclick = hfSearch;
if ($('hfQuery')) $('hfQuery').addEventListener('keydown', ev => {
  if (ev.key === 'Enter') { ev.preventDefault(); hfSearch(); }
});
async function hfLoadFiles(repo) {
  const wrap = $('hfFiles');
  $('hfFilesWrap').classList.remove('hidden');
  $('hfFilesTitle').textContent = 'Files — ' + repo;
  wrap.innerHTML = '<div class="muted">Loading files…</div>';
  try {
    const r = await (await fetch('/api/hf/files?repo=' + encodeURIComponent(repo))).json();
    wrap.innerHTML = '';
    if (r.error) {
      const d = document.createElement('div'); d.className = 'muted'; d.textContent = r.error;
      wrap.appendChild(d); return;
    }
    hfCurrentFiles = r.files || [];
    const mm = hfCurrentFiles.find(f => f.mmproj);
    if (!hfCurrentFiles.length) {
      const d = document.createElement('div'); d.className = 'muted';
      d.textContent = 'No .gguf files in this repo.';
      wrap.appendChild(d); return;
    }
    hfCurrentFiles.forEach(f => {
      const row = document.createElement('div'); row.className = 'hf-row';
      const mid = document.createElement('div'); mid.className = 'grow';
      const fn = document.createElement('div'); fn.className = 'hf-file'; fn.textContent = f.file;
      const sub = document.createElement('div'); sub.className = 'muted';
      sub.textContent = (f.size_mb != null ? '~' + f.size_mb + ' MB' : 'size unknown')
        + (f.mmproj ? ' · vision projector (mmproj)' : '');
      mid.appendChild(fn); mid.appendChild(sub);
      const btn = document.createElement('button'); btn.type = 'button';
      btn.textContent = f.mmproj ? 'Download projector' : 'Download';
      btn.onclick = () => hfDownload(repo, f, mm);
      row.appendChild(mid); row.appendChild(btn);
      wrap.appendChild(row);
    });
  } catch (_) { wrap.innerHTML = '<div class="muted">Could not load files.</div>'; }
}
async function hfDownload(repo, f, mm) {
  const body = {file: f.file, repo, size_mb: f.size_mb};
  if (!f.mmproj && mm) body.mmproj = mm.file;
  try {
    const r = await (await fetch('/api/model/download', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)})).json();
    if (r.error) { toast('Download: ' + r.error); return; }
    toast('Downloading ' + f.file + ' — progress in Models');
    $('hfSheet').classList.add('hidden');
    navigateTo('/models');
  } catch (_) { toast('Download failed to start'); }
}

/* ---------------- sending ---------------- */
async function runSend(text, opts) {
  opts = opts || {};
  try { await ensureChat(); } catch (_) {}
  renderedChatId = currentChatId;
  if (!opts.reuseUser) {
    const userEl = addMsg(text, 'user');
    if (opts.image && userEl) {
      const im = document.createElement('img');
      im.className = 'msg-photo'; im.src = opts.image; im.alt = 'Attached photo';
      userEl.insertBefore(im, userEl.firstChild);
    }
  }
  const aiEl = addMsg('…', 'ai');
  if (opts.beforeEl && opts.beforeEl.isConnected) box.insertBefore(aiEl, opts.beforeEl);
  sending = true; sendBtn.innerHTML = ICONS.stop; sendBtn.classList.add('stop');
  controller = new AbortController();
  let full = '', doneEv = null;
  try {
    const payload = {prompt: text, chat_id: currentChatId};
    if (opts.image) payload.image = opts.image;
    if (activePalId) payload.pal_id = activePalId;
    payload.think = thinkOn;
    if (opts.regenMid != null) payload.regen_mid = opts.regenMid;
    const res = await fetch('/api/chat/stream', {
      method: 'POST', signal: controller.signal,
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload)
    });
    if (!res.ok || !res.body) throw new Error('HTTP ' + res.status);
    const reader = res.body.getReader(), dec = new TextDecoder();
    let buf = '';
    while (true) {
      const {value, done} = await reader.read(); if (done) break;
      buf += dec.decode(value, {stream: true});
      const lines = buf.split('\n'); buf = lines.pop();
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        let ev; try { ev = JSON.parse(line.slice(6)); } catch (_) { continue; }
        if (ev.type === 'token') { full += ev.token || ''; aiEl.firstChild.textContent = full; box.scrollTop = box.scrollHeight; }
        else if (ev.type === 'done') {
          doneEv = ev;
          if (ev.chat_id) { currentChatId = ev.chat_id; try { localStorage.setItem('argon_lite_chat', String(currentChatId)); } catch (_) {} }
          if (ev.reply) { full = ev.reply; aiEl.firstChild.innerHTML = linkify(full); }
          if (ev.stats) paintStats(aiEl, ev.stats);
        }
      }
    }
    if (!full.trim()) full = 'No response received.';
    paintAiContent(aiEl.firstChild, full, 'ai');
    const meta = metaFor(doneEv);
    if (meta) { const m = document.createElement('div'); m.className = 'meta'; m.textContent = meta; const acts = aiEl.querySelector('.msg-actions'); if (acts) aiEl.insertBefore(m, acts); else aiEl.appendChild(m); }
  } catch (err) {
    aiEl.firstChild.textContent = (err.name === 'AbortError') ? 'Stopped.' : 'Could not reach the local server.';
  } finally {
    sending = false; controller = null;
    paintSendBtn(); sendBtn.classList.remove('stop');
    input.focus({preventScroll: true});
    touchChatCache(text); refreshStatus();   // local cache bump — no history refetch
    backfillMessageIds();
    if (doneEv && handsFreeOn()) speakText(full, () => { if (micBtn && micBtn.style.display !== 'none') micBtn.click(); });
    else if (doneEv && autoSpeakOn()) speakText(full);
  }
}
async function send(e) {
  if (e) e.preventDefault();
  if (sending) { if (controller) controller.abort(); return; }
  const text = input.value.trim();
  const photo = attachedPhoto;
  if (!text && !photo) return;
  input.value = ''; input.style.height = 'auto';
  clearAttachedPhoto();
  paintSendBtn();
  await runSend(text || 'Describe this image.', photo ? {image: photo} : {});
}
form.onsubmit = send;
document.querySelectorAll('.chip').forEach(c => c.onclick = () => { input.value = c.dataset.q; form.requestSubmit(); });
input.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
input.addEventListener('input', () => { input.style.height = 'auto'; input.style.height = Math.min(120, input.scrollHeight) + 'px'; paintSendBtn(); });

/* ---------------- init: one URL per section ----------------
   History is fetched ONCE here. Section switches (navigateTo/popstate)
   only swap views — no page reload, no history refetch, and the open
   conversation's DOM is left untouched. */
(function init() {
  loadHistoryList();
  applyRoute();
  paintWelcomeChips(); bindChips();
  refreshStatus();
  setInterval(refreshStatus, 15000);
})();
