from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import csv
import json
import re
import subprocess
import threading
import webbrowser

ROOT = Path(r"D:\ai-queue").resolve()
INBOX = ROOT / "inbox"
ARCHIVE = ROOT / "Анализ"
STATE = ROOT / "state.tsv"
FEED = ROOT / "feed.ps1"
ALLOWED_DIRS = {ROOT / "verdicts", ROOT / "prompts", ROOT / "logs", ROOT / "done", ROOT / "inbox", ROOT / "failed"}
HOST, PORT = "127.0.0.1", 8765
MAX_BODY_BYTES = 5 * 1024 * 1024
SAVE_LOCK = threading.Lock()
JOB_LOCK = threading.Lock()
CURRENT_JOB = {
    "id": 0, "running": False, "mode": "",
    "started_at": "", "finished_at": "", "output": "Готово.",
}
DATE_KEY_RE = re.compile(r"^\d{6}$")
MODELS = (
    ("deepseek", "deepseek", "Анализ deepseek"),
    ("qwen", "qwen", "Анализ qwen"),
    ("kimi", "kimi", "Анализ kimi"),
    ("claude", "Claude", "Анализ Claude"),
)

HTML_ARCHIVE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ai-queue — архив разборов</title>
<style>
  :root{
    --bg:#f6f7f9; --card:#fff; --line:#e3e6ea; --text:#1d2125; --muted:#6b7280;
    --accent:#2563eb;
    --accept-bg:#e6f4ea; --accept-fg:#1e7e34; --accept-bd:#cbe6d2;
    --clarify-bg:#fff4e5; --clarify-fg:#b26a00; --clarify-bd:#f2d9b0;
    --reject-bg:#fdecea;  --reject-fg:#c62828; --reject-bd:#f3c4c0;
    --other-bg:#eef0f3;   --other-fg:#4b5563; --other-bd:#d9dde3;
  }
  *{box-sizing:border-box}
  body{margin:0;padding:24px;background:var(--bg);color:var(--text);
       font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
  h1{font-size:20px;margin:0 0 4px}
  h1 code{background:#e8ecf1;padding:1px 6px;border-radius:5px;font-size:16px}
  .sub{color:var(--muted);margin:0 0 18px;font-size:13px}
  .sub a{color:var(--accent);text-decoration:none}
  .sub a:hover{text-decoration:underline}
  .composer{background:var(--card);border:1px solid var(--line);border-radius:10px;
            padding:14px;margin-bottom:18px}
  .row{display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin-bottom:10px}
  .row:last-child{margin-bottom:0}
  label{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--muted)}
  input,select,textarea{font:inherit;color:var(--text);padding:7px 10px;
    border:1px solid var(--line);border-radius:7px;background:#fff}
  input{width:220px} select{min-width:190px}
  textarea{width:100%;height:100px;margin:6px 0 10px;resize:vertical}
  button{font:inherit;cursor:pointer;padding:7px 12px;border-radius:7px;
    border:1px solid var(--line);background:#fff;color:var(--text)}
  button:hover{background:#f0f2f5}
  button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
  button.primary:hover{background:#1d4ed8}
  .muted{color:var(--muted);font-size:12px}
  .out{margin:10px 0 0;white-space:pre-wrap;font-size:12px;color:var(--muted)}
  .filters{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
  .filters input{width:180px} .filters select{min-width:150px}
  .filters .count{color:var(--muted);font-size:12px;margin-left:auto}
  .table-wrap{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:auto}
  table{border-collapse:collapse;width:100%;min-width:1240px}
  th,td{border-bottom:1px solid var(--line);padding:9px 10px;text-align:left;vertical-align:top}
  thead th{position:sticky;top:0;z-index:1;background:#f0f3f7;font-size:12px;
    text-transform:uppercase;letter-spacing:.03em;color:#4b5563;white-space:nowrap}
  tbody tr:hover{background:#fafbfc}
  .proj-btn{all:unset;cursor:pointer;font-weight:600;color:var(--accent);background:none;border:0;padding:0}
  .proj-btn:hover{text-decoration:underline}
  .date{white-space:nowrap;font-variant-numeric:tabular-nums}
  .meta{font-size:11px;color:var(--muted);display:block;margin-top:3px;word-break:break-all}
  .status{display:block;font-size:11px;color:var(--muted);margin-top:2px}
  .badge{display:inline-block;padding:2px 7px;border-radius:999px;font-size:12px;
    line-height:1.4;cursor:pointer;border:1px solid transparent;white-space:normal}
  .b-accept{background:var(--accept-bg);color:var(--accept-fg);border-color:var(--accept-bd)}
  .b-clarify{background:var(--clarify-bg);color:var(--clarify-fg);border-color:var(--clarify-bd)}
  .b-reject{background:var(--reject-bg);color:var(--reject-fg);border-color:var(--reject-bd)}
  .b-other{background:var(--other-bg);color:var(--other-fg);border-color:var(--other-bd)}
  .empty{color:#9ca3af}
  .pill{display:inline-block;padding:1px 6px;border-radius:999px;font-size:11px;
    background:#eef0f3;color:#4b5563;margin-left:4px}
  .modal{position:fixed;inset:0;background:rgba(17,24,39,.45);display:flex;
    align-items:center;justify-content:center;padding:24px;z-index:10}
  .modal.hidden{display:none}
  .modal-card{background:var(--card);border-radius:12px;width:min(920px,100%);
    max-height:85vh;display:flex;flex-direction:column;overflow:hidden;
    box-shadow:0 20px 50px rgba(0,0,0,.25)}
  .modal-head{display:flex;align-items:center;justify-content:space-between;
    padding:14px 16px;border-bottom:1px solid var(--line)}
  .modal-head h3{margin:0;font-size:16px}
  .icon{border:0;background:none;cursor:pointer;font-size:18px;line-height:1;
    color:var(--muted);padding:4px 6px;border-radius:6px}
  .icon:hover{background:#f0f2f5}
  .modal-body{padding:14px 16px;overflow:auto;display:flex;flex-direction:column;gap:10px}
  details{border:1px solid var(--line);border-radius:8px;padding:8px 10px}
  summary{cursor:pointer;font-weight:600}
  pre{background:#f4f5f7;border-radius:7px;padding:10px;margin:8px 0 0;
    white-space:pre-wrap;word-break:break-word;font-size:12.5px;
    max-height:340px;overflow:auto}
  .tree{font-size:12px;color:var(--muted);margin:0 0 8px;font-family:ui-monospace,Consolas,monospace}
</style>
</head>
<body>

<header>
  <h1>Очередь <code>D:\\ai-queue</code> — архив разборов</h1>
  <p class="sub">Структура: <code>Анализ\\&lt;ДДММГГ&gt;\\Проекты\\&lt;проект&gt;\\{Вход, Вердикт opencode\\&lt;N&gt;, Промты гугл, Анализ ИИ чатов\\Анализ &lt;модель&gt;}\\</code>. Данные читаются из реальных файлов. <a href="/queue">Очередь и state.tsv →</a></p>
</header>

<section class="composer">
  <div class="row">
    <label>Папка проекта
      <select id="project"></select>
    </label>
    <label>slug
      <input id="slug" placeholder="audit-cache">
    </label>
  </div>
  <textarea id="body" placeholder="Вставьте сюда ответ из режима ИИ Google..."></textarea>
  <div class="row">
    <button onclick="saveArchive(false)">Сохранить .txt</button>
    <button class="primary" onclick="saveArchive(true)">Сохранить и скормить OpenCode</button>
    <button onclick="runQueue()">Скормить всю очередь inbox</button>
    <button onclick="loadArchive()">Обновить</button>
  </div>
  <pre id="msg" class="out"></pre>
</section>

<section class="filters">
  <label style="flex-direction:row;align-items:center;gap:6px">
    Проект
    <select id="f-project" onchange="render()"><option value="">все</option></select>
  </label>
  <label style="flex-direction:row;align-items:center;gap:6px">
    Дата
    <select id="f-date" onchange="render()"><option value="">все</option></select>
  </label>
  <span class="count" id="count"></span>
</section>

<section class="table-wrap">
  <table>
    <thead>
      <tr>
        <th>Папка проекта</th>
        <th>Дата</th>
        <th>Вердикт Opencode</th>
        <th>Промт гугл</th>
        <th>Анализ deepseek</th>
        <th>Анализ qwen</th>
        <th>Анализ kimi</th>
        <th>Анализ Claude</th>
      </tr>
    </thead>
    <tbody id="rows"></tbody>
  </table>
</section>

<div id="modal" class="modal hidden" role="dialog" aria-modal="true">
  <div class="modal-card">
    <div class="modal-head">
      <h3 id="modal-title"></h3>
      <button class="icon" onclick="closeModal()" aria-label="Закрыть">✕</button>
    </div>
    <div id="modal-body" class="modal-body"></div>
  </div>
</div>

<script>
const MODELS = [
  { key:'deepseek', label:'deepseek', folder:'Анализ deepseek' },
  { key:'qwen',     label:'qwen',     folder:'Анализ qwen'     },
  { key:'kimi',     label:'kimi',     folder:'Анализ kimi'     },
  { key:'claude',   label:'Claude',   folder:'Анализ Claude'   }
];
let DATA = [];
let PROJECTS = [];
let DATES = [];
let pollTimer = null;

const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const verClass = t => {
  if (!t) return 'b-other';
  t = String(t).trim();
  if (t.startsWith('ПРИНЯТЬ'))   return 'b-accept';
  if (t.startsWith('УТОЧНИТЬ'))  return 'b-clarify';
  if (t.startsWith('ОТКЛОНИТЬ')) return 'b-reject';
  return 'b-other';
};
const badgeHtml = (text, onclick) =>
  `<span class="badge ${verClass(text)}" onclick="${onclick}">${esc(text)}</span>`;
const pre = t => `<pre>${esc(t)}</pre>`;

function setMsg(text){ document.getElementById('msg').textContent = text || ''; }

function fillProjectSelect(){
  const el = document.getElementById('project');
  const cur = el.value;
  el.innerHTML = '';
  const list = PROJECTS.length ? PROJECTS : ['info-main'];
  list.forEach(p => el.insertAdjacentHTML('beforeend', `<option>${esc(p)}</option>`));
  if (cur && list.includes(cur)) el.value = cur;
}

function fillFilters(){
  const fp = document.getElementById('f-project');
  const fd = document.getElementById('f-date');
  const oldP = fp.value, oldD = fd.value;
  fp.innerHTML = '<option value="">все</option>';
  fd.innerHTML = '<option value="">все</option>';
  PROJECTS.forEach(p => fp.insertAdjacentHTML('beforeend', `<option>${esc(p)}</option>`));
  DATES.forEach(d => fd.insertAdjacentHTML('beforeend', `<option value="${esc(d.key)}">${esc(d.label)}</option>`));
  fp.value = PROJECTS.includes(oldP) ? oldP : '';
  fd.value = DATES.some(d => d.key === oldD) ? oldD : '';
}

async function loadArchive(){
  try {
    const r = await fetch('/api/archive');
    const data = await r.json();
    if (!r.ok) throw new Error(data.message || 'Ошибка загрузки архива');
    DATA = data.rows || [];
    PROJECTS = data.projects || [];
    DATES = data.dates || [];
    fillProjectSelect();
    fillFilters();
    render();
  } catch (e) {
    DATA = []; render();
    setMsg(e.message);
  }
}

function render(){
  const fp = document.getElementById('f-project').value;
  const fd = document.getElementById('f-date').value;
  const rows = DATA.filter(r => (!fp || r.project === fp) && (!fd || r.dateKey === fd));
  document.getElementById('count').textContent = `строк: ${rows.length} из ${DATA.length}`;
  const tb = document.getElementById('rows');
  tb.innerHTML = '';
  if (!rows.length){
    tb.innerHTML = `<tr><td colspan="8" class="empty" style="padding:22px">${DATA.length ? 'Нет записей под фильтр' : 'В архиве пока нет файлов. Добавьте .txt через форму выше.'}</td></tr>`;
    return;
  }
  rows.forEach(r => {
    const tr = document.createElement('tr');
    const idx = DATA.indexOf(r);
    tr.insertAdjacentHTML('beforeend', `
      <td>
        <button class="proj-btn" onclick="openDetail(${idx})">${esc(r.project)}</button>
        <span class="meta">${esc(r.base)}</span>
      </td>`);
    tr.insertAdjacentHTML('beforeend', `
      <td class="date">${esc(r.date)}
        <span class="status">${esc(r.status || '')}</span>
      </td>`);
    let ocHtml = '<span class="empty">—</span>';
    if (r.opencode && r.opencode.length){
      const last = r.opencode[r.opencode.length - 1];
      const pills = r.opencode.length > 1 ? `<span class="pill">×${r.opencode.length}</span>` : '';
      ocHtml = `<span class="badge ${verClass(last.verdict)}" onclick="openOpencode(${idx})">${esc(last.verdict)}</span>${pills}`;
    }
    tr.insertAdjacentHTML('beforeend', `<td>${ocHtml}</td>`);
    const ph = r.prompt && r.prompt.exists
      ? `<button class="badge b-other" style="cursor:pointer;border:1px solid var(--other-bd)" onclick="openPrompt(${idx})">открыть</button>`
      : '<span class="empty">—</span>';
    tr.insertAdjacentHTML('beforeend', `<td>${ph}</td>`);
    MODELS.forEach(m => {
      const a = r.models ? r.models[m.key] : null;
      const cell = a ? badgeHtml(a.verdict, `openModel(${idx},'${m.key}')`) : '<span class="empty">—</span>';
      tr.insertAdjacentHTML('beforeend', `<td>${cell}</td>`);
    });
    tb.appendChild(tr);
  });
}

const modal = document.getElementById('modal');
const modalTitle = document.getElementById('modal-title');
const modalBody = document.getElementById('modal-body');
function showModal(title, html){ modalTitle.textContent = title; modalBody.innerHTML = html; modal.classList.remove('hidden'); }
function closeModal(){ modal.classList.add('hidden'); }
function archiveRoot(r){ return `Анализ\\${r.dateKey}\\Проекты\\${r.project}`; }

function openDetail(i){
  const r = DATA[i];
  let html = `<p class="tree">${esc(archiveRoot(r))}\\</p>`;
  html += `<details open><summary>Вход\\${esc(r.base)}.txt</summary>${r.input ? pre(r.input) : '<p class="muted">файл не найден</p>'}</details>`;
  html += `<details><summary>Вердикт opencode\\&lt;N&gt;\\ (${r.opencode.length})</summary>`;
  if (r.opencode.length){
    r.opencode.forEach(o => {
      html += `<div style="margin:6px 0">
                 <span class="pill">N=${o.n}</span>
                 <span class="badge ${verClass(o.verdict)}">${esc(o.verdict)}</span>
                 ${pre(o.text)}
                 ${o.log ? `<p class="meta">лог: ${esc(o.log)}</p>` : ''}
               </div>`;
    });
  } else {
    html += '<p class="muted">Вердиктов нет.</p>';
  }
  html += '</details>';
  html += `<details><summary>Промты гугл\\</summary>${r.prompt && r.prompt.exists ? pre(r.prompt.text) : '<p class="muted">промт не создан</p>'}</details>`;
  MODELS.forEach(m => {
    const a = r.models ? r.models[m.key] : null;
    html += `<details><summary>${esc(m.folder)}\\</summary>${a ? pre(a.text) : '<p class="muted">анализ не добавлен</p>'}</details>`;
  });
  showModal(`Все артефакты — ${r.project}`, html);
}

function openOpencode(i){
  const r = DATA[i];
  let html = `<p class="tree">${esc(archiveRoot(r))}\\Вердикт opencode\\</p>`;
  if (!r.opencode.length){ html += '<p class="muted">Вердиктов нет.</p>'; }
  r.opencode.forEach(o => {
    html += `<details ${o === r.opencode[r.opencode.length - 1] ? 'open' : ''}>
               <summary>N=${o.n} — ${esc(o.verdict)}</summary>
               ${pre(o.text)}
               ${o.log ? `<p class="meta">лог: ${esc(o.log)}</p>` : ''}
             </details>`;
  });
  showModal(`Вердикт Opencode — ${r.project}`, html);
}

function openPrompt(i){
  const r = DATA[i];
  if (!r.prompt || !r.prompt.exists) return;
  showModal(`Промт Google — ${r.project}`, pre(r.prompt.text));
}

function openModel(i, key){
  const r = DATA[i];
  const a = r.models ? r.models[key] : null;
  if (!a) return;
  const m = MODELS.find(x => x.key === key);
  showModal(`${m.label} — ${r.project}`,
    `<p class="tree">${esc(archiveRoot(r))}\\Анализ ИИ чатов\\${esc(m.folder)}\\${esc(r.base)}.txt</p>${pre(a.text)}`);
}

async function postJson(url, payload){
  setMsg('Выполняется...');
  try {
    const r = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload || {})
    });
    const data = await r.json();
    if (!r.ok) {
      setMsg(data.message || `HTTP ${r.status}`);
      return;
    }
    setMsg(data.message || JSON.stringify(data, null, 2));
    if (data.job_id) {
      if (!pollTimer) pollTimer = setTimeout(pollJob, 500);
    }
    await loadArchive();
  } catch (e) {
    setMsg('Ошибка: ' + e.message);
  }
}

async function pollJob(){
  try {
    const r = await fetch('/api/job');
    const job = await r.json();
    if (!r.ok) throw new Error(job.message || `HTTP ${r.status}`);
    if (job.running) {
      setMsg(`Выполняется задача #${job.id} (${job.mode})...`);
      pollTimer = setTimeout(pollJob, 1500);
    } else {
      setMsg(job.output || 'Готово.');
      pollTimer = null;
      await loadArchive();
    }
  } catch (e) {
    setMsg('Ошибка опроса задачи: ' + e.message);
    pollTimer = null;
  }
}

function saveArchive(run){
  postJson('/api/archive/save', {
    project: document.getElementById('project').value,
    slug: document.getElementById('slug').value,
    text: document.getElementById('body').value,
    run: !!run
  });
}
function runQueue(){ postJson('/api/run', {}); }

document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });
modal.addEventListener('click', e => { if (e.target === modal) closeModal(); });
loadArchive();
</script>
</body>
</html>
"""

HTML_QUEUE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>ai-queue — очередь</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 1080px; margin: 24px auto; padding: 0 16px; }
  input, textarea, button { font: inherit; padding: 7px 10px; box-sizing: border-box; }
  input { width: 320px; }
  textarea { width: 100%; height: 220px; margin: 8px 0; }
  button { cursor: pointer; margin-right: 6px; }
  .small { padding: 3px 7px; font-size: 12px; }
  pre { background: #f4f4f6; padding: 12px; white-space: pre-wrap; max-height: 320px; overflow: auto; }
  table { width: 100%; border-collapse: collapse; margin-top: 16px; font-size: 14px; }
  th, td { border: 1px solid #ddd; padding: 6px; text-align: left; vertical-align: top; }
  a { color: #2563eb; }
</style>
</head>
<body>
  <h2>Очередь D:\\ai-queue</h2>
  <p><a href="/archive">← Архив разборов</a></p>
  <div>
    <input id="slug" placeholder="короткая-тема (например audit-cache)">
    <button onclick="saveOnly()">Сохранить .txt и отметить в state.tsv</button>
    <button onclick="saveAndRun()">Сохранить и скормить OpenCode</button>
    <button onclick="runNext()">Скормить всю очередь inbox</button>
  </div>
  <textarea id="body" placeholder="Вставьте сюда ответ из режима ИИ Google..."></textarea>
  <pre id="out">Готово.</pre>
  <table id="tbl">
    <thead><tr><th>Статус</th><th>Дата</th><th>Файл</th><th>Вердикт</th><th>Файлы</th></tr></thead>
    <tbody></tbody>
  </table>
<script>
let pollTimer = null;
async function refresh() {
  const r = await fetch('/api/state');
  const rows = await r.json();
  const tb = document.querySelector('#tbl tbody');
  tb.innerHTML = '';
  for (const row of rows.reverse()) {
    const tr = document.createElement('tr');
    for (const k of ['status', 'updated_at', 'file', 'verdict_short']) {
      const td = document.createElement('td');
      td.textContent = row[k] || '';
      tr.appendChild(td);
    }
    const actions = document.createElement('td');
    if (row.verdict_file) {
      const b = document.createElement('button');
      b.className = 'small';
      b.textContent = 'Вердикт';
      b.onclick = () => showFile(row.verdict_file);
      actions.appendChild(b);
    }
    if (row.google_prompt_file) {
      const b = document.createElement('button');
      b.className = 'small';
      b.textContent = 'Копировать промт Google';
      b.onclick = () => copyFile(row.google_prompt_file);
      actions.appendChild(b);
    }
    if (row.log) {
      const b = document.createElement('button');
      b.className = 'small';
      b.textContent = 'Лог';
      b.onclick = () => showFile(row.log);
      actions.appendChild(b);
    }
    tr.appendChild(actions);
    tb.appendChild(tr);
  }
}
async function readArtifact(path) {
  const r = await fetch('/api/file?path=' + encodeURIComponent(path));
  const data = await r.json();
  if (!r.ok) throw new Error(data.message || 'Ошибка чтения');
  return data.content;
}
async function showFile(path) {
  try {
    document.getElementById('out').textContent = await readArtifact(path);
  } catch (e) {
    document.getElementById('out').textContent = e.message;
  }
}
async function copyFile(path) {
  try {
    const text = await readArtifact(path);
    await navigator.clipboard.writeText(text);
    document.getElementById('out').textContent = 'Скопирован промт Google:\\n\\n' + text;
  } catch (e) {
    document.getElementById('out').textContent = e.message;
  }
}
async function post(url, payload) {
  document.getElementById('out').textContent = 'Выполняется...';
  try {
    const r = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload || {})
    });
    const data = await r.json();
    if (!r.ok) {
      document.getElementById('out').textContent = data.message || `HTTP ${r.status}`;
      return;
    }
    document.getElementById('out').textContent = data.message || JSON.stringify(data, null, 2);
    if (data.job_id) {
      if (!pollTimer) pollTimer = setTimeout(pollJob, 500);
    } else {
      await refresh();
    }
  } catch (e) {
    document.getElementById('out').textContent = 'Ошибка: ' + e.message;
  }
}
async function pollJob() {
  try {
    const r = await fetch('/api/job');
    const job = await r.json();
    if (!r.ok) throw new Error(job.message || `HTTP ${r.status}`);
    if (job.running) {
      document.getElementById('out').textContent = `Выполняется задача #${job.id} (${job.mode})...`;
      pollTimer = setTimeout(pollJob, 1500);
    } else {
      document.getElementById('out').textContent = job.output || 'Готово.';
      pollTimer = null;
      await refresh();
    }
  } catch (e) {
    document.getElementById('out').textContent = 'Ошибка опроса задачи: ' + e.message;
    pollTimer = null;
  }
}
function saveOnly() {
  post('/api/save', {slug: slug.value, text: body.value, run: false});
}
function saveAndRun() {
  post('/api/save', {slug: slug.value, text: body.value, run: true});
}
function runNext() {
  post('/api/run', {});
}
refresh();
</script>
</body>
</html>
"""


def allowed_origins():
    return {f"http://{HOST}:{PORT}", f"http://localhost:{PORT}"}


def sanitize_project(name: str) -> str:
    clean = re.sub(r"[^0-9A-Za-zА-Яа-яЁё _.-]+", "-", str(name or "").strip())
    return clean.strip(" .-")[:80]


def parse_date_key(key: str):
    try:
        return datetime.strptime(key, "%d%m%y")
    except ValueError:
        return None


def date_label(key: str) -> str:
    parsed = parse_date_key(key)
    return parsed.strftime("%d.%m.%Y") if parsed else key


def archive_date_sort_key(key: str):
    parsed = parse_date_key(key)
    return parsed or datetime.min


def next_filename(slug: str) -> str:
    today = datetime.now().strftime("%Y-%m-%d")
    clean = re.sub(r"[^0-9A-Za-zА-Яа-яЁё_-]+", "-", slug.strip()).strip("-")
    clean = clean[:60].strip("-") or "note"
    pattern = re.compile(rf"^{today}_(\d{{3}})__")
    nums = []
    folders = [ROOT / folder for folder in ("inbox", "done", "failed")]
    if ARCHIVE.is_dir():
        folders.extend(ARCHIVE.glob("*/Проекты/*/Вход"))
    for p in folders:
        try:
            if not p.exists():
                continue
            for f in p.glob(f"{today}_*.txt"):
                m = pattern.match(f.name)
                if m:
                    nums.append(int(m.group(1)))
        except OSError:
            continue
    seq = max(nums, default=0) + 1
    return f"{today}_{seq:03d}__{clean}.txt"


def run_feed(sync_only: bool = False) -> str:
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(FEED)]
    if sync_only:
        cmd.append("-SyncOnly")
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=600,
        )
    except subprocess.TimeoutExpired:
        return "exit=timeout\nПревышен лимит ожидания 600 секунд: feed.ps1 остановлен."
    return f"exit={proc.returncode}\n{proc.stdout}{proc.stderr}".strip()


def start_background_job(sync_only: bool, prefix: str = ""):
    mode = "sync" if sync_only else "run"
    with JOB_LOCK:
        if CURRENT_JOB["running"]:
            return None
        job_id = CURRENT_JOB["id"] + 1
        CURRENT_JOB.update({
            "id": job_id,
            "running": True,
            "mode": mode,
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "finished_at": "",
            "output": f"{prefix}Выполняется...".strip(),
        })

    def worker():
        result = prefix.strip()
        try:
            result = (prefix + run_feed(sync_only=sync_only)).strip()
            if not sync_only:
                sync_archive_from_queue()
        except Exception as exc:  # noqa: BLE001 - задача не должна оставлять running=True
            result = (result + f"\nОшибка: {exc}").strip()
        finally:
            with JOB_LOCK:
                CURRENT_JOB.update({
                    "running": False,
                    "finished_at": datetime.now().isoformat(timespec="seconds"),
                    "output": result,
                })

    threading.Thread(target=worker, daemon=True).start()
    return job_id


def read_state():
    if not STATE.exists():
        return []
    with STATE.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def read_text(path: Path):
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace").strip()
    except OSError:
        return None


def resolve_allowed_file(raw_path: str):
    if not raw_path:
        return None
    p = Path(raw_path)
    if not p.is_absolute():
        p = ROOT / p
    resolved = p.resolve()
    if resolved.parent in ALLOWED_DIRS and resolved.is_file():
        return resolved
    return None


def iter_project_dirs():
    if not ARCHIVE.is_dir():
        return
    for date_dir in sorted(ARCHIVE.iterdir(), key=lambda p: archive_date_sort_key(p.name) if p.is_dir() else datetime.min):
        if not date_dir.is_dir() or not DATE_KEY_RE.match(date_dir.name):
            continue
        projects_dir = date_dir / "Проекты"
        if not projects_dir.is_dir():
            continue
        for proj in sorted(projects_dir.iterdir(), key=lambda p: p.name.lower()):
            if proj.is_dir():
                yield date_dir.name, proj


def first_line(text: str) -> str:
    for line in str(text or "").splitlines():
        if line.strip():
            return line.strip()
    return ""


def archive_payload():
    state_by_file = {}
    for row in read_state():
        name = (row.get("file") or "").strip()
        if name:
            state_by_file[name] = row

    projects = set()
    dates = set()
    rows = []
    for date_key, proj_dir in iter_project_dirs():
        project = proj_dir.name
        projects.add(project)
        dates.add(date_key)
        bases = set()
        input_dir = proj_dir / "Вход"
        if input_dir.is_dir():
            for f in input_dir.glob("*.txt"):
                bases.add(f.stem)
        oc_root = proj_dir / "Вердикт opencode"
        if oc_root.is_dir():
            for n_dir in oc_root.iterdir():
                if not n_dir.is_dir() or not n_dir.name.isdigit():
                    continue
                for f in n_dir.iterdir():
                    if not f.is_file():
                        continue
                    if f.name.endswith(".verdict.txt"):
                        bases.add(f.name[:-len(".verdict.txt")])
                    elif f.name.endswith(".txt"):
                        bases.add(f.stem)
        prompt_dir = proj_dir / "Промты гугл"
        if prompt_dir.is_dir():
            for f in prompt_dir.iterdir():
                if not f.is_file():
                    continue
                if f.name.endswith(".google.txt"):
                    bases.add(f.name[:-len(".google.txt")])
                elif f.name.endswith(".txt"):
                    bases.add(f.stem)
        chat_root = proj_dir / "Анализ ИИ чатов"
        if chat_root.is_dir():
            for model_dir in chat_root.iterdir():
                if not model_dir.is_dir():
                    continue
                for f in model_dir.glob("*.txt"):
                    bases.add(f.stem)

        for base in sorted(bases):
            input_path = input_dir / (base + ".txt")
            input_text = read_text(input_path) if input_path.is_file() else None

            opencode = []
            if oc_root.is_dir():
                n_dirs = sorted(
                    (d for d in oc_root.iterdir() if d.is_dir() and d.name.isdigit()),
                    key=lambda d: int(d.name),
                )
                for n_dir in n_dirs:
                    vf = n_dir / (base + ".verdict.txt")
                    if not vf.is_file():
                        alt = n_dir / (base + ".txt")
                        vf = alt if alt.is_file() else None
                    if not vf:
                        continue
                    vtext = read_text(vf) or ""
                    log_path = None
                    exact_log = n_dir / (base + ".log")
                    if exact_log.is_file():
                        log_path = exact_log
                    else:
                        for lf in sorted(n_dir.glob("*.log")):
                            if base in lf.name:
                                log_path = lf
                                break
                    log_rel = str(log_path.relative_to(ROOT)) if log_path else ""
                    opencode.append({
                        "n": int(n_dir.name),
                        "verdict": first_line(vtext),
                        "text": vtext,
                        "log": log_rel,
                    })

            prompt_file = prompt_dir / (base + ".google.txt")
            if not prompt_file.is_file():
                prompt_file = prompt_dir / (base + ".txt")
            prompt_text = read_text(prompt_file) if prompt_file.is_file() else None
            prompt = {"exists": prompt_text is not None, "text": prompt_text or ""}

            models = {}
            for key, label, folder in MODELS:
                mf = chat_root / folder / (base + ".txt")
                mtext = read_text(mf) if mf.is_file() else None
                models[key] = (
                    {"verdict": first_line(mtext), "text": mtext} if mtext is not None else None
                )

            state_row = state_by_file.get(base + ".txt")
            if state_row:
                status = state_row.get("status") or ""
                date_display = (state_row.get("updated_at") or "").replace("T", " ")
                try:
                    dt = datetime.strptime(date_display, "%Y-%m-%d %H:%M:%S")
                    date_display = dt.strftime("%d.%m.%Y %H:%M")
                except ValueError:
                    date_display = date_display or date_label(date_key)
            else:
                status = "скормил" if opencode else "в архиве"
                candidates = [p for p in [input_path, prompt_file] if p.is_file()]
                if candidates:
                    try:
                        dt = datetime.fromtimestamp(min(p.stat().st_mtime for p in candidates))
                        date_display = dt.strftime("%d.%m.%Y %H:%M")
                    except OSError:
                        date_display = date_label(date_key)
                else:
                    date_display = date_label(date_key)

            rows.append({
                "dateKey": date_key,
                "date": date_display,
                "project": project,
                "base": base,
                "status": status,
                "input": input_text,
                "opencode": opencode,
                "prompt": prompt,
                "models": models,
            })

    rows.sort(key=lambda r: (archive_date_sort_key(r["dateKey"]), r["project"].lower(), r["base"]), reverse=True)
    date_list = [
        {"key": key, "label": date_label(key)}
        for key in sorted(dates, key=archive_date_sort_key, reverse=True)
    ]
    return {
        "projects": sorted(projects, key=str.lower),
        "dates": date_list,
        "rows": rows,
    }


def place_verdict(proj_dir: Path, base: str, verdict_text: str) -> int:
    oc_root = proj_dir / "Вердикт opencode"
    existing = {}
    if oc_root.is_dir():
        for d in oc_root.iterdir():
            if d.is_dir() and d.name.isdigit():
                vf = d / (base + ".verdict.txt")
                if vf.is_file():
                    existing[int(d.name)] = (read_text(vf) or "")
    normalized = verdict_text.strip()
    for n, text in existing.items():
        if text.strip() == normalized:
            return n
    n = max(existing) + 1 if existing else 1
    target_dir = oc_root / str(n)
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / (base + ".verdict.txt")).write_text(normalized + "\n", encoding="utf-8", newline="\n")
    return n


def _sync_archive_from_queue():
    rows = read_state()
    if not rows:
        return
    by_file = {(r.get("file") or "").strip(): r for r in rows if (r.get("file") or "").strip()}
    for _date_key, proj_dir in iter_project_dirs():
        input_dir = proj_dir / "Вход"
        if not input_dir.is_dir():
            continue
        for f in sorted(input_dir.glob("*.txt")):
            row = by_file.get(f.name)
            if not row:
                continue
            verdict_src = row.get("verdict_file") or ""
            verdict_n = None
            if verdict_src:
                src = ROOT / verdict_src
                if src.is_file():
                    vtext = read_text(src)
                    if vtext:
                        verdict_n = place_verdict(proj_dir, f.stem, vtext)
            prompt_src = row.get("google_prompt_file") or ""
            if prompt_src:
                src = ROOT / prompt_src
                if src.is_file():
                    ptext = read_text(src)
                    if ptext:
                        pdir = proj_dir / "Промты гугл"
                        pdir.mkdir(parents=True, exist_ok=True)
                        target = pdir / (f.stem + ".google.txt")
                        if not target.is_file() or (read_text(target) or "") != ptext:
                            target.write_text(ptext + "\n", encoding="utf-8", newline="\n")
            log_src = row.get("log") or ""
            if log_src and verdict_n is not None:
                src = ROOT / log_src
                if src.is_file():
                    ldir = proj_dir / "Вердикт opencode" / str(verdict_n)
                    ldir.mkdir(parents=True, exist_ok=True)
                    target = ldir / (f.stem + ".log")
                    try:
                        target.write_text(src.read_text(encoding="utf-8-sig", errors="replace"), encoding="utf-8", newline="\n")
                    except OSError:
                        pass


def sync_archive_from_queue():
    with SAVE_LOCK:
        _sync_archive_from_queue()


def save_archive(project: str, slug: str, text: str, run: bool):
    project = sanitize_project(project)
    if not project:
        raise ValueError("Пустой проект")
    content = text.strip()
    if not content:
        raise ValueError("Пустой текст")
    date_key = datetime.now().strftime("%d%m%y")
    with SAVE_LOCK:
        fname = next_filename(slug)
        base_dir = ARCHIVE / date_key / "Проекты" / project / "Вход"
        base_dir.mkdir(parents=True, exist_ok=True)
        target = base_dir / fname
        target.write_text(content + "\n", encoding="utf-8", newline="\n")
        INBOX.mkdir(parents=True, exist_ok=True)
        (INBOX / fname).write_text(content + "\n", encoding="utf-8", newline="\n")
    prefix = f"Создан Анализ\\{date_key}\\Проекты\\{project}\\Вход\\{fname}\n"
    if run:
        job_id = start_background_job(sync_only=False, prefix=prefix)
        if job_id is None:
            return 409, {"message": (prefix + "feed.ps1 уже запущен.").strip()}
        return 202, {"job_id": job_id, "message": f"{prefix}Запущена задача #{job_id}."}
    msg = prefix + run_feed(sync_only=True) + "\n"
    return 200, {"message": msg.strip()}


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, text: str):
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/archive"):
            self._send_html(HTML_ARCHIVE)
        elif parsed.path == "/queue":
            self._send_html(HTML_QUEUE)
        elif parsed.path == "/api/state":
            self._send_json(200, read_state())
        elif parsed.path == "/api/archive":
            self._send_json(200, archive_payload())
        elif parsed.path == "/api/job":
            with JOB_LOCK:
                self._send_json(200, dict(CURRENT_JOB))
        elif parsed.path == "/api/file":
            raw = (parse_qs(parsed.query).get("path") or [""])[0]
            target = resolve_allowed_file(raw)
            if not target:
                self._send_json(404, {"message": "Файл не найден или вне рабочих папок очереди"})
                return
            self._send_json(200, {"content": target.read_text(encoding="utf-8", errors="replace")})
        else:
            self._send_json(404, {"message": "not found"})

    def do_POST(self):
        origin = (self.headers.get("Origin") or "").strip().rstrip("/")
        if origin and origin not in allowed_origins():
            self._send_json(403, {"message": "Недопустимый Origin"})
            return
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/json":
            self._send_json(415, {"message": "Ожидается Content-Type: application/json"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"message": "Некорректный Content-Length"})
            return
        if length < 0:
            self._send_json(400, {"message": "Некорректный Content-Length"})
            return
        if length > MAX_BODY_BYTES:
            self._send_json(413, {"message": f"Тело запроса превышает {MAX_BODY_BYTES} байт"})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            if not isinstance(payload, dict):
                raise ValueError("ожидается JSON-объект")
        except (ValueError, UnicodeDecodeError) as exc:
            self._send_json(400, {"message": f"Некорректный JSON: {exc}"})
            return
        path = urlparse(self.path).path
        if path in ("/api/archive/save", "/api/save"):
            text = payload.get("text")
            if not isinstance(text, str) or not text.strip():
                self._send_json(400, {"message": "Пустой текст"})
                return
            if path == "/api/archive/save" or payload.get("project"):
                try:
                    code, result = save_archive(
                        str(payload.get("project") or ""),
                        str(payload.get("slug") or ""),
                        text,
                        bool(payload.get("run")),
                    )
                except ValueError as exc:
                    self._send_json(400, {"message": str(exc)})
                    return
                self._send_json(code, result)
            else:
                with SAVE_LOCK:
                    INBOX.mkdir(parents=True, exist_ok=True)
                    fname = next_filename(str(payload.get("slug") or ""))
                    (INBOX / fname).write_text(text.strip() + "\n", encoding="utf-8", newline="\n")
                prefix = f"Создан inbox\\{fname}\n"
                if payload.get("run"):
                    job_id = start_background_job(sync_only=False, prefix=prefix)
                    if job_id is None:
                        self._send_json(409, {"message": (prefix + "feed.ps1 уже запущен.").strip()})
                        return
                    self._send_json(202, {
                        "job_id": job_id,
                        "message": f"{prefix}Запущена задача #{job_id}.",
                    })
                else:
                    msg = (prefix + run_feed(sync_only=True) + "\n").strip()
                    self._send_json(200, {"message": msg})
        elif path == "/api/run":
            job_id = start_background_job(sync_only=False)
            if job_id is None:
                self._send_json(409, {"message": "feed.ps1 уже запущен."})
                return
            self._send_json(202, {"job_id": job_id, "message": f"Запущена задача #{job_id}."})
        else:
            self._send_json(404, {"message": "not found"})


if __name__ == "__main__":
    webbrowser.open(f"http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
