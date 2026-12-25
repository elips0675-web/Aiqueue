from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import csv
import hashlib
import json
import os
import re
import subprocess
import threading
import webbrowser

ROOT = Path(os.environ.get("AI_QUEUE_ROOT") or r"D:\ai-queue").resolve()
INBOX = ROOT / "inbox"
ARCHIVE = ROOT / "Анализ"
STATE = ROOT / "state.tsv"
FEED = ROOT / "feed.ps1"
QUEUE_MAP = ROOT / "queue-map.json"
QUARANTINE = ROOT / "quarantine"
ALLOWED_DIRS = {ROOT / "verdicts", ROOT / "prompts", ROOT / "logs", ROOT / "done", ROOT / "inbox", ROOT / "failed"}
HOST, PORT = "127.0.0.1", 8765
MAX_BODY_BYTES = 5 * 1024 * 1024
SAVE_LOCK = threading.Lock()
JOB_LOCK = threading.Lock()
CURRENT_JOB = {
    "id": 0, "running": False, "mode": "",
    "started_at": "", "finished_at": "", "output": "Готово.",
    "project": "", "dateKey": "", "round": None, "base": "", "file": "", "result": None,
}
DATE_KEY_RE = re.compile(r"^\d{6}$")
MODELS = (
    ("deepseek", "deepseek", "Анализ deepseek"),
    ("qwen", "qwen", "Анализ qwen"),
    ("kimi", "kimi", "Анализ kimi"),
    ("claude", "Claude", "Анализ Claude"),
)
MODEL_FOLDERS = {key: folder for key, _label, folder in MODELS}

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
  button.act{padding:4px 9px;font-size:12px}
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
    <label>Раунд
      <input id="round" type="number" min="1" value="1" style="width:90px">
    </label>
    <label>Файл (base)
      <input id="base" placeholder="= номеру раунда" style="width:140px">
    </label>
    <label>Модель анализа
      <select id="model">
        <option value="deepseek">deepseek</option>
        <option value="qwen">qwen</option>
        <option value="kimi">kimi</option>
        <option value="claude">claude</option>
      </select>
    </label>
  </div>
  <div class="row">
    <button type="button" onclick="pasteFromClipboard()">Вставить из буфера</button>
    <button type="button" onclick="clearBody()">Очистить</button>
  </div>
  <textarea id="body" placeholder="Вставьте сюда ответ из режима ИИ Google или анализ другой модели..."></textarea>
  <div class="row">
    <button onclick="saveRoundPrompt(false)">Ответ Google → Промты гугл</button>
    <button class="primary" onclick="saveRoundPrompt(true)">Ответ Google → OpenCode</button>
    <button onclick="saveRoundAnalysis()">Анализ модели → папка</button>
    <button onclick="saveNextRound(false)">Следующий раунд</button>
    <button onclick="saveNextRound(true)">Следующий раунд → OpenCode</button>
    <button onclick="loadArchive()">Обновить</button>
  </div>
  <pre id="msg" class="out"></pre>
</section>

<section class="composer">
  <details>
    <summary>Плоская схема и очередь inbox (старый режим)</summary>
    <div class="row" style="margin-top:10px">
      <label>slug
        <input id="slug" placeholder="audit-cache">
      </label>
    </div>
    <div class="row">
      <button onclick="saveArchive(false)">Сохранить .txt</button>
      <button class="primary" onclick="saveArchive(true)">Сохранить и скормить OpenCode</button>
      <button onclick="runQueue()">Скормить всю очередь inbox</button>
    </div>
  </details>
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

function cleanPastedText(raw, stats){
  let text = String(raw == null ? '' : raw);
  text = text.split('\\r\\n').join('\\n').split('\\r').join('\\n');
  const lines = text.split('\\n');
  const kept = [];
  let removed = 0;
  for (const line of lines){
    const norm = line.trim().toLowerCase();
    if (norm === 'используйте код с осторожностью.' || norm === 'используйте код с осторожностью' ||
        norm === 'use code with caution.' || norm === 'use code with caution'){
      removed++;
      continue;
    }
    kept.push(line);
  }
  const outLines = [];
  let blankRun = 0;
  for (const line of kept){
    if (line.trim() === ''){
      blankRun++;
      if (blankRun <= 2) outLines.push(line);
    } else {
      blankRun = 0;
      outLines.push(line);
    }
  }
  if (stats) stats.removedServiceLines = removed;
  return outLines.join('\\n').trim();
}

function clearBody(){
  const el = document.getElementById('body');
  el.value = '';
  el.focus();
}

async function pasteFromClipboard(){
  const body = document.getElementById('body');
  let raw;
  try {
    raw = await navigator.clipboard.readText();
  } catch (e) {
    setMsg('Не удалось прочитать буфер обмена. Вставьте текст вручную через Ctrl+V.');
    return;
  }
  const stats = {removedServiceLines: 0};
  const text = cleanPastedText(raw, stats);
  if (!text){
    setMsg('Буфер обмена пуст.');
    return;
  }
  body.value = text;
  body.focus();
  setMsg('Вставлено из буфера: ' + text.length + ' симв., удалено служебных строк: ' + stats.removedServiceLines + '.');
}

function fillProjectSelect(){
  const el = document.getElementById('project');
  const cur = el.value;
  el.innerHTML = '';
  const list = PROJECTS.length ? PROJECTS : ['Ai queue'];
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
        <span class="meta">${r.round ? 'раунд ' + esc(r.round) + ' · ' : ''}${esc(r.base)}</span>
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
    } else if (r.round && r.input){
      ocHtml = `<button class="act" onclick="runRound(${idx})">Запустить Opencode</button>`;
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
function archiveRoot(r){ return `Анализ\\\\${r.dateKey}\\\\Проекты\\\\${r.project}`; }

function openDetail(i){
  const r = DATA[i];
  const round = r.round || null;
  const ocDir = `Вердикт opencode\\\\${round || '<N>'}\\\\`;
  let html = `<p class="tree">${esc(archiveRoot(r))}\\\\</p>`;
  if (round){
    html += `<div class="row" style="margin-bottom:8px">
      <button class="primary act" onclick="runRound(${i})">Запустить Opencode</button>
      ${r.prompt && r.prompt.exists ? `<button class="act" onclick="copyPrompt(${i})">Копировать промт для Google</button>` : ''}
    </div>`;
  }
  const lastOc = r.opencode && r.opencode.length ? r.opencode[r.opencode.length - 1] : null;
  if (lastOc && String(lastOc.verdict || '').trim().startsWith('ПРИНЯТЬ')){
    html += `<div class="row" style="margin-bottom:8px">
      <button class="act" onclick="exportQuarantine(${i})">Экспорт в карантин</button>
    </div>`;
  }
  const inputLabel = round ? `Промты гугл\\\\${round}\\\\${r.base}.txt` : `Вход\\\\${r.base}.txt`;
  html += `<details open><summary>${esc(inputLabel)}</summary>${r.input ? pre(r.input) : '<p class="muted">файл не найден</p>'}</details>`;
  html += `<details><summary>${esc(ocDir)} (${r.opencode.length})</summary>`;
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
  const promptLabel = round ? `${esc(ocDir)}${esc(r.base)}.google.txt` : 'Промты гугл\\\\';
  html += `<details><summary>${promptLabel}</summary>${r.prompt && r.prompt.exists ? pre(r.prompt.text) : '<p class="muted">промт не создан</p>'}</details>`;
  MODELS.forEach(m => {
    const a = r.models ? r.models[m.key] : null;
    html += `<details><summary>${esc(m.folder)}\\\\</summary>${a ? pre(a.text) : '<p class="muted">анализ не добавлен</p>'}</details>`;
  });
  showModal(`Все артефакты — ${r.project}`, html);
}

function openOpencode(i){
  const r = DATA[i];
  let html = `<p class="tree">${esc(archiveRoot(r))}\\\\Вердикт opencode\\\\</p>`;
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
    `<p class="tree">${esc(archiveRoot(r))}\\\\Анализ ИИ чатов\\\\${esc(m.folder)}\\\\${esc(r.base)}.txt</p>${pre(a.text)}`);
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

async function exportQuarantine(i){
  const r = DATA[i];
  if (!r) return;
  const where = r.round ? `раунд ${r.round}, ${r.base}` : r.base;
  if (!confirm(`Экспортировать итог ПРИНЯТЬ «${r.project}» (${where}) в карантин?`)) return;
  await postJson('/api/quarantine/export', {
    project: r.project,
    dateKey: r.dateKey,
    round: r.round,
    base: r.base,
    confirm: true
  });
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
      let text = job.output || 'Готово.';
      const res = job.result;
      if (res && res.google_prompt) {
        try {
          await navigator.clipboard.writeText(res.google_prompt);
          text += '\\nПромт для Google скопирован в буфер.';
        } catch (e) {
          text += '\\nПромт для Google готов: ' + (res.google_prompt_path || 'в папке раунда') + ' (скопируйте вручную).';
        }
      } else if (res && res.verdict_short) {
        text += '\\nВердикт: ' + res.verdict_short;
      }
      setMsg(text);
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

function roundForm(){
  return {
    project: document.getElementById('project').value,
    round: document.getElementById('round').value,
    base: document.getElementById('base').value,
    model: document.getElementById('model').value,
    text: document.getElementById('body').value
  };
}
function saveRoundPrompt(run){
  const f = roundForm();
  postJson('/api/round/prompt', {
    project: f.project, round: f.round, base: f.base || f.round,
    text: f.text, run: !!run
  });
}
function saveRoundAnalysis(){
  const f = roundForm();
  postJson('/api/round/analysis', {
    project: f.project, round: f.round, base: f.base || f.round,
    model: f.model, text: f.text
  });
}
function saveNextRound(run){
  const f = roundForm();
  postJson('/api/round/next', {
    project: f.project, fromRound: f.round, text: f.text, run: !!run
  });
}
function runRound(i){
  const r = DATA[i];
  if (!r || !r.round) return;
  closeModal();
  postJson('/api/round/run', {
    project: r.project, dateKey: r.dateKey, round: r.round, base: r.base
  });
}
async function copyPrompt(i){
  const r = DATA[i];
  if (!r || !r.prompt || !r.prompt.exists) return;
  try {
    await navigator.clipboard.writeText(r.prompt.text);
    setMsg('Промт для Google скопирован в буфер.');
  } catch (e) {
    setMsg('Не удалось скопировать: ' + e.message);
  }
}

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
  <div>
    <button type="button" onclick="pasteFromClipboard()">Вставить из буфера</button>
    <button type="button" onclick="clearBody()">Очистить</button>
  </div>
  <textarea id="body" placeholder="Вставьте сюда ответ из режима ИИ Google..."></textarea>
  <pre id="out">Готово.</pre>
  <table id="tbl">
    <thead><tr><th>Статус</th><th>Дата</th><th>Файл</th><th>Вердикт</th><th>Файлы</th></tr></thead>
    <tbody></tbody>
  </table>
<script>
let pollTimer = null;
function setOut(text){ document.getElementById('out').textContent = text || ''; }

function cleanPastedText(raw, stats){
  let text = String(raw == null ? '' : raw);
  text = text.split('\\r\\n').join('\\n').split('\\r').join('\\n');
  const lines = text.split('\\n');
  const kept = [];
  let removed = 0;
  for (const line of lines){
    const norm = line.trim().toLowerCase();
    if (norm === 'используйте код с осторожностью.' || norm === 'используйте код с осторожностью' ||
        norm === 'use code with caution.' || norm === 'use code with caution'){
      removed++;
      continue;
    }
    kept.push(line);
  }
  const outLines = [];
  let blankRun = 0;
  for (const line of kept){
    if (line.trim() === ''){
      blankRun++;
      if (blankRun <= 2) outLines.push(line);
    } else {
      blankRun = 0;
      outLines.push(line);
    }
  }
  if (stats) stats.removedServiceLines = removed;
  return outLines.join('\\n').trim();
}

function clearBody(){
  const el = document.getElementById('body');
  el.value = '';
  el.focus();
}

async function pasteFromClipboard(){
  const body = document.getElementById('body');
  let raw;
  try {
    raw = await navigator.clipboard.readText();
  } catch (e) {
    setOut('Не удалось прочитать буфер обмена. Вставьте текст вручную через Ctrl+V.');
    return;
  }
  const stats = {removedServiceLines: 0};
  const text = cleanPastedText(raw, stats);
  if (!text){
    setOut('Буфер обмена пуст.');
    return;
  }
  body.value = text;
  body.focus();
  setOut('Вставлено из буфера: ' + text.length + ' симв., удалено служебных строк: ' + stats.removedServiceLines + '.');
}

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


def rel_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except (OSError, ValueError):
        return str(path)


def project_date_key(proj_dir: Path) -> str:
    try:
        if proj_dir.parent.name == "Проекты" and DATE_KEY_RE.match(proj_dir.parent.parent.name):
            return proj_dir.parent.parent.name
    except (AttributeError, IndexError):
        pass
    return datetime.now().strftime("%d%m%y")


def parse_round_no(raw) -> int:
    if isinstance(raw, bool):
        raise ValueError("Номер раунда должен быть целым числом")
    s = str(raw if raw is not None else "").strip()
    if not s.isdigit():
        raise ValueError("Номер раунда должен быть положительным целым числом")
    n = int(s)
    if n < 1 or n > 999999:
        raise ValueError("Номер раунда вне диапазона")
    return n


def sanitize_base(raw, default="") -> str:
    s = str(raw if raw is not None else "").strip() or str(default or "")
    s = re.sub(r"[^0-9A-Za-zА-Яа-яЁё._-]+", "-", s).strip(" .-")
    return s[:80].strip(" .-")


def resolve_project_dir(project: str, date_key=None) -> Path:
    project = sanitize_project(project)
    if not project:
        raise ValueError("Пустой проект")
    if date_key:
        dk = str(date_key).strip()
        if not DATE_KEY_RE.match(dk):
            raise ValueError("Некорректный ключ даты архива")
        return ARCHIVE / dk / "Проекты" / project
    matches = [(archive_date_sort_key(dk), pdir) for dk, pdir in iter_project_dirs() if pdir.name == project]
    if matches:
        matches.sort(key=lambda item: item[0])
        return matches[-1][1]
    return ARCHIVE / datetime.now().strftime("%d%m%y") / "Проекты" / project


def read_queue_map() -> dict:
    if not QUEUE_MAP.is_file():
        return {}
    try:
        data = json.loads(QUEUE_MAP.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_queue_map(data: dict):
    QUEUE_MAP.parent.mkdir(parents=True, exist_ok=True)
    tmp = QUEUE_MAP.with_name(QUEUE_MAP.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(QUEUE_MAP)


def round_artifact_paths(proj_dir: Path, round_no, base: str):
    out_dir = proj_dir / "Вердикт opencode" / str(int(round_no))
    verdict = None
    for cand in (out_dir / (base + ".verdict.txt"), out_dir / (base + ".txt")):
        try:
            if cand.is_file() and cand.stat().st_size > 0:
                verdict = cand
                break
        except OSError:
            continue
    prompt = out_dir / (base + ".google.txt")
    if not (prompt.is_file() and prompt.stat().st_size > 0):
        prompt = None
    log = out_dir / (base + ".log")
    if not (log.is_file() and log.stat().st_size > 0):
        log = None
        if out_dir.is_dir():
            for lf in sorted(out_dir.glob("*.log")):
                if base in lf.name:
                    log = lf
                    break
    return verdict, prompt, log


def round_result(project: str, date_key, round_no, base: str, only_file: str = "") -> dict:
    proj_dir = resolve_project_dir(project, date_key)
    vf, pf, lf = round_artifact_paths(proj_dir, round_no, base)
    vtext = read_text(vf) if vf else None
    ptext = read_text(pf) if pf else None
    state_status = ""
    if only_file:
        for row in read_state():
            if (row.get("file") or "").strip() == only_file:
                state_status = (row.get("status") or "").strip()
                break
    status = state_status or ("скормил" if vtext else "ждёт Opencode")
    return {
        "project": proj_dir.name,
        "dateKey": project_date_key(proj_dir),
        "round": int(round_no),
        "base": base,
        "status": status,
        "verdict_path": rel_path(vf) if vf else "",
        "verdict": vtext or "",
        "verdict_short": first_line(vtext or ""),
        "google_prompt_path": rel_path(pf) if pf else "",
        "google_prompt": ptext or "",
        "log_path": rel_path(lf) if lf else "",
    }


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


def run_feed(sync_only: bool = False, only_file: str = "") -> str:
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(FEED), "-Root", str(ROOT)]
    if sync_only:
        cmd.append("-SyncOnly")
    if only_file:
        cmd += ["-OnlyFile", only_file]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=600,
        )
    except subprocess.TimeoutExpired:
        return "exit=timeout\nПревышен лимит ожидания 600 секунд: feed.ps1 остановлен."
    return f"exit={proc.returncode}\n{proc.stdout}{proc.stderr}".strip()


def start_background_job(sync_only: bool, prefix: str = "", only_file: str = "", job_meta=None):
    mode = "sync" if sync_only else "run"
    meta = job_meta if isinstance(job_meta, dict) else {}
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
            "project": meta.get("project", ""),
            "dateKey": meta.get("dateKey", ""),
            "round": meta.get("round"),
            "base": meta.get("base", ""),
            "file": only_file or "",
            "result": None,
        })

    def round_snapshot():
        if meta.get("round") is None:
            return None
        try:
            return round_result(
                str(meta.get("project") or ""),
                meta.get("dateKey"),
                meta.get("round"),
                str(meta.get("base") or ""),
                only_file,
            )
        except (OSError, ValueError, TypeError):
            return None

    def worker():
        result = prefix.strip()
        round_res = None
        try:
            result = (prefix + run_feed(sync_only=sync_only, only_file=only_file)).strip()
            if not sync_only:
                sync_archive_from_queue()
                round_res = round_snapshot()
        except Exception as exc:  # noqa: BLE001 - задача не должна оставлять running=True
            result = (result + f"\nОшибка: {exc}").strip()
            round_res = round_snapshot()
        finally:
            with JOB_LOCK:
                CURRENT_JOB.update({
                    "running": False,
                    "finished_at": datetime.now().isoformat(timespec="seconds"),
                    "output": result,
                    "result": round_res,
                })

    threading.Thread(target=worker, daemon=True).start()
    return job_id


def save_round_prompt(project, date_key, round_no, base, text, run=False):
    content = str(text or "").strip()
    if not content:
        raise ValueError("Пустой текст")
    n = parse_round_no(round_no)
    b = sanitize_base(base, n)
    if not b:
        raise ValueError("Укажите имя файла раунда")
    proj_dir = resolve_project_dir(project, date_key)
    dk = project_date_key(proj_dir)
    target = proj_dir / "Промты гугл" / str(n) / (b + ".txt")
    with SAVE_LOCK:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content + "\n", encoding="utf-8", newline="\n")
    info = {"project": proj_dir.name, "dateKey": dk, "round": n, "base": b, "path": rel_path(target)}
    if run:
        code, result = start_round_run(proj_dir.name, dk, n, b)
        return code, {**info, **result}
    return 200, {"message": f"Сохранено: {rel_path(target)}", **info}


def save_round_analysis(project, date_key, round_no, base, model, text):
    content = str(text or "").strip()
    if not content:
        raise ValueError("Пустой текст")
    mkey = str(model or "").strip().lower()
    folder = MODEL_FOLDERS.get(mkey)
    if not folder:
        raise ValueError("Неизвестная модель (deepseek, qwen, kimi, claude)")
    n = parse_round_no(round_no) if str(round_no or "").strip() else None
    b = sanitize_base(base, n if n is not None else "")
    if not b:
        raise ValueError("Укажите имя файла (base) или раунд")
    proj_dir = resolve_project_dir(project, date_key)
    target = proj_dir / "Анализ ИИ чатов" / folder / (b + ".txt")
    with SAVE_LOCK:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content + "\n", encoding="utf-8", newline="\n")
    return 200, {
        "message": f"Сохранено: {rel_path(target)}",
        "project": proj_dir.name,
        "dateKey": project_date_key(proj_dir),
        "round": n,
        "base": b,
        "path": rel_path(target),
    }


def start_round_run(project, date_key, round_no, base):
    n = parse_round_no(round_no)
    b = sanitize_base(base, n)
    if not b:
        raise ValueError("Укажите имя файла раунда")
    proj_dir = resolve_project_dir(project, date_key)
    dk = project_date_key(proj_dir)
    prompt_path = proj_dir / "Промты гугл" / str(n) / (b + ".txt")
    if not prompt_path.is_file():
        raise ValueError(f"Не найден файл раунда: {rel_path(prompt_path)}")
    content = read_text(prompt_path)
    if not content:
        raise ValueError(f"Пустой файл раунда: {rel_path(prompt_path)}")
    with SAVE_LOCK:
        fname = next_filename(f"{proj_dir.name}-r{n}-{b}")
        INBOX.mkdir(parents=True, exist_ok=True)
        (INBOX / fname).write_text(content + "\n", encoding="utf-8", newline="\n")
        qmap = read_queue_map()
        qmap[fname] = {
            "project": proj_dir.name,
            "dateKey": dk,
            "round": n,
            "base": b,
        }
        write_queue_map(qmap)
    prefix = f"Раунд {n} ({b}) — {proj_dir.name}: {rel_path(prompt_path)}\n"
    meta = {"project": proj_dir.name, "dateKey": dk, "round": n, "base": b}
    job_id = start_background_job(
        sync_only=False, prefix=prefix, only_file=fname, job_meta=meta,
    )
    if job_id is None:
        with SAVE_LOCK:
            try:
                (INBOX / fname).unlink()
            except OSError:
                pass
            qmap = read_queue_map()
            qmap.pop(fname, None)
            write_queue_map(qmap)
        return 409, {"message": "feed.ps1 уже запущен.", **meta}
    return 202, {
        "job_id": job_id,
        "message": f"Запущена задача #{job_id}: раунд {n}, {b}.",
        **meta,
    }


def start_next_round(project, date_key, from_round, text, run=False):
    proj_dir = resolve_project_dir(project, date_key)
    dk = project_date_key(proj_dir)
    if str(from_round or "").strip():
        next_n = parse_round_no(from_round) + 1
    else:
        rounds = set()
        for sub in ("Промты гугл", "Вердикт opencode"):
            folder = proj_dir / sub
            if folder.is_dir():
                for child in folder.iterdir():
                    if child.is_dir() and child.name.isdigit():
                        rounds.add(int(child.name))
        next_n = max(rounds, default=0) + 1
    return save_round_prompt(proj_dir.name, dk, next_n, str(next_n), text, run)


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
        input_dir = proj_dir / "Вход"
        prompt_dir = proj_dir / "Промты гугл"
        oc_root = proj_dir / "Вердикт opencode"
        chat_root = proj_dir / "Анализ ИИ чатов"

        def model_entries(base):
            models = {}
            for key, _label, folder in MODELS:
                mf = chat_root / folder / (base + ".txt")
                mtext = read_text(mf) if mf.is_file() and mf.stat().st_size > 0 else None
                models[key] = (
                    {"verdict": first_line(mtext), "text": mtext} if mtext is not None else None
                )
            return models

        # --- плоская схема: Вход\<base>.txt + Промты гугл\<base>.google.txt ---
        flat_bases = set()
        if input_dir.is_dir():
            for f in input_dir.glob("*.txt"):
                try:
                    if f.is_file() and f.stat().st_size > 0:
                        flat_bases.add(f.stem)
                except OSError:
                    continue
        if prompt_dir.is_dir():
            for f in prompt_dir.iterdir():
                try:
                    if not f.is_file() or f.stat().st_size == 0:
                        continue
                except OSError:
                    continue
                if f.name.endswith(".google.txt"):
                    flat_bases.add(f.name[:-len(".google.txt")])
                elif f.name.endswith(".txt"):
                    flat_bases.add(f.stem)

        for base in sorted(flat_bases):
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
                    if not (vf.is_file() and vf.stat().st_size > 0):
                        continue
                    vtext = read_text(vf) or ""
                    if not vtext:
                        continue
                    log_path = n_dir / (base + ".log")
                    if not log_path.is_file():
                        log_path = None
                        for lf in sorted(n_dir.glob("*.log")):
                            if base in lf.name:
                                log_path = lf
                                break
                    opencode.append({
                        "n": int(n_dir.name),
                        "verdict": first_line(vtext),
                        "text": vtext,
                        "log": rel_path(log_path) if log_path else "",
                    })

            prompt_file = prompt_dir / (base + ".google.txt")
            if not prompt_file.is_file():
                prompt_file = prompt_dir / (base + ".txt")
            prompt_text = read_text(prompt_file) if prompt_file.is_file() and prompt_file.stat().st_size > 0 else None
            prompt = {"exists": prompt_text is not None, "text": prompt_text or ""}
            models = model_entries(base)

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
                "round": None,
                "status": status,
                "input": input_text,
                "opencode": opencode,
                "prompt": prompt,
                "models": models,
            })

        # --- вложенные раунды: Промты гугл\<N>\<base>.txt ---
        nested = {}
        if prompt_dir.is_dir():
            for d in prompt_dir.iterdir():
                if not d.is_dir() or not d.name.isdigit():
                    continue
                n = int(d.name)
                for f in d.glob("*.txt"):
                    try:
                        if not f.is_file() or f.stat().st_size == 0:
                            continue
                    except OSError:
                        continue
                    if f.name.endswith(".google.txt"):
                        continue
                    nested.setdefault(n, set()).add(f.stem)
        if oc_root.is_dir():
            for d in oc_root.iterdir():
                if not d.is_dir() or not d.name.isdigit():
                    continue
                n = int(d.name)
                for f in d.iterdir():
                    try:
                        if not f.is_file() or f.stat().st_size == 0:
                            continue
                    except OSError:
                        continue
                    if f.name.endswith(".verdict.txt"):
                        base = f.name[:-len(".verdict.txt")]
                    elif f.name.endswith(".txt") and not f.name.endswith(".google.txt"):
                        base = f.stem
                    else:
                        continue
                    if base in flat_bases:
                        continue
                    nested.setdefault(n, set()).add(base)

        for n in sorted(nested):
            base_order = sorted(
                nested[n],
                key=lambda s: (not s.isdigit(), int(s) if s.isdigit() else 0, s.lower()),
            )
            for base in base_order:
                pfile = prompt_dir / str(n) / (base + ".txt")
                input_text = read_text(pfile) if pfile.is_file() and pfile.stat().st_size > 0 else None
                vf, pf, lf = round_artifact_paths(proj_dir, n, base)
                vtext = read_text(vf) if vf else None
                ptext = read_text(pf) if pf else None
                opencode = []
                if vtext:
                    opencode.append({
                        "n": n,
                        "verdict": first_line(vtext),
                        "text": vtext,
                        "log": rel_path(lf) if lf else "",
                    })
                prompt = {"exists": bool(ptext), "text": ptext or ""}
                models = model_entries(base)
                status = "скормил" if opencode else "ждёт Opencode"
                mtimes = []
                for fp in (pfile, vf, pf, lf):
                    if fp and fp.exists():
                        try:
                            mtimes.append(fp.stat().st_mtime)
                        except OSError:
                            pass
                if mtimes:
                    date_display = datetime.fromtimestamp(max(mtimes)).strftime("%d.%m.%Y %H:%M")
                else:
                    date_display = date_label(date_key)
                rows.append({
                    "dateKey": date_key,
                    "date": date_display,
                    "project": project,
                    "base": base,
                    "round": n,
                    "status": status,
                    "input": input_text,
                    "opencode": opencode,
                    "prompt": prompt,
                    "models": models,
                })

    def row_sort_key(row):
        base = row["base"]
        bkey = (0, int(base)) if base.isdigit() else (1, base.lower())
        return (
            archive_date_sort_key(row["dateKey"]),
            row["project"].lower(),
            row["round"] or 0,
            bkey,
        )

    rows.sort(key=row_sort_key, reverse=True)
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

    qmap = read_queue_map()
    if qmap:
        changed = False
        for fname, meta in list(qmap.items()):
            if not isinstance(meta, dict) or not str(meta.get("round") or "").isdigit():
                qmap.pop(fname, None)
                changed = True
                continue
            row = by_file.get(fname)
            if not row:
                continue
            status = (row.get("status") or "").strip()
            if status in ("", "не скормил"):
                continue
            try:
                proj_dir = resolve_project_dir(str(meta.get("project") or ""), meta.get("dateKey"))
                n = int(meta.get("round"))
                base = sanitize_base(meta.get("base"), n)
                if not base:
                    raise ValueError("пустое имя файла раунда")
                out_dir = proj_dir / "Вердикт opencode" / str(n)
                if status == "скормил":
                    verdict_src = row.get("verdict_file") or ""
                    if verdict_src:
                        vf = ROOT / verdict_src
                        vtext = read_text(vf) if vf.is_file() else None
                        if vtext:
                            out_dir.mkdir(parents=True, exist_ok=True)
                            (out_dir / (base + ".verdict.txt")).write_text(
                                vtext + "\n", encoding="utf-8", newline="\n",
                            )
                    prompt_src = row.get("google_prompt_file") or ""
                    if prompt_src:
                        pf = ROOT / prompt_src
                        ptext = read_text(pf) if pf.is_file() else None
                        if ptext:
                            out_dir.mkdir(parents=True, exist_ok=True)
                            (out_dir / (base + ".google.txt")).write_text(
                                ptext + "\n", encoding="utf-8", newline="\n",
                            )
                log_src = row.get("log") or ""
                if log_src:
                    lf = ROOT / log_src
                    if lf.is_file():
                        out_dir.mkdir(parents=True, exist_ok=True)
                        (out_dir / (base + ".log")).write_text(
                            lf.read_text(encoding="utf-8-sig", errors="replace"),
                            encoding="utf-8", newline="\n",
                        )
            except (OSError, ValueError, TypeError):
                pass
            qmap.pop(fname, None)
            changed = True
        if changed:
            write_queue_map(qmap)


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


def _latest_flat_verdict(proj_dir: Path, base: str):
    oc_root = proj_dir / "Вердикт opencode"
    if not oc_root.is_dir():
        return None
    dirs = []
    try:
        for d in oc_root.iterdir():
            if d.is_dir() and d.name.isdigit():
                dirs.append((int(d.name), d))
    except OSError:
        return None
    for _n, d in sorted(dirs, reverse=True):
        vf = d / (base + ".verdict.txt")
        try:
            if vf.is_file() and vf.stat().st_size > 0:
                return vf
        except OSError:
            continue
    return None


def export_quarantine(project, date_key, round_no, base, confirmed: bool):
    if not confirmed:
        raise ValueError("Требуется явное подтверждение: confirm=true")
    proj_dir = resolve_project_dir(project, date_key)
    dk = project_date_key(proj_dir)
    if round_no is None or str(round_no).strip() == "":
        n = None
        b = sanitize_base(base)
        if not b:
            raise ValueError("Укажите имя файла (base)")
        verdict_file = _latest_flat_verdict(proj_dir, b)
        input_path = proj_dir / "Вход" / (b + ".txt")
    else:
        n = parse_round_no(round_no)
        b = sanitize_base(base, n)
        if not b:
            raise ValueError("Укажите имя файла раунда")
        verdict_file, _pf, _lf = round_artifact_paths(proj_dir, n, b)
        input_path = proj_dir / "Промты гугл" / str(n) / (b + ".txt")
    if not verdict_file:
        raise ValueError("Вердикт не найден")
    verdict_text = read_text(verdict_file) or ""
    if not first_line(verdict_text).startswith("ПРИНЯТЬ"):
        raise ValueError("В карантин экспортируются только итоги ПРИНЯТЬ")
    try:
        input_bytes = input_path.read_bytes()
    except OSError:
        raise ValueError(f"Не найден вход раунда: {rel_path(input_path)}")
    sha = hashlib.sha256(input_bytes).hexdigest()
    target = QUARANTINE / (sha + ".md")
    rel_card = rel_path(target)
    info = {
        "sha256": sha,
        "card": rel_card,
        "verdict_path": rel_path(verdict_file),
        "project": proj_dir.name,
        "dateKey": dk,
        "round": n,
        "base": b,
    }
    with SAVE_LOCK:
        if target.exists():
            return 409, {"message": f"Дубль по SHA-256 уже в карантине: {rel_card}", **info}
        QUARANTINE.mkdir(parents=True, exist_ok=True)
        rel_link = os.path.relpath(verdict_file, target.parent).replace(os.sep, "/")
        round_field = str(n) if n is not None else "плоская схема"
        card = (
            f"# Карантин — {proj_dir.name} — {first_line(verdict_text)}\n\n"
            f"- Дата: {date_label(dk)}\n"
            f"- Проект: {proj_dir.name}\n"
            f"- Раунд: {round_field}\n"
            f"- Файл: {b}.txt\n"
            f"- SHA-256 входа: {sha}\n"
            f"- Вердикт: {rel_path(verdict_file)}\n"
            f"- Ссылка на вердикт: [открыть](<{rel_link}>)\n"
            f"- Вход: {rel_path(input_path)}\n"
        )
        tmp = target.with_name(target.name + f".{os.getpid()}.tmp")
        tmp.write_text(card, encoding="utf-8", newline="\n")
        tmp.replace(target)
    return 200, {
        "message": f"Карточка карантина создана: {rel_card}",
        **info,
    }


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
        elif path == "/api/round/prompt":
            text = payload.get("text")
            if not isinstance(text, str) or not text.strip():
                self._send_json(400, {"message": "Пустой текст"})
                return
            try:
                code, result = save_round_prompt(
                    str(payload.get("project") or ""),
                    payload.get("dateKey"),
                    payload.get("round"),
                    payload.get("base") or payload.get("round"),
                    text,
                    bool(payload.get("run")),
                )
            except ValueError as exc:
                self._send_json(400, {"message": str(exc)})
                return
            self._send_json(code, result)
        elif path == "/api/round/analysis":
            text = payload.get("text")
            if not isinstance(text, str) or not text.strip():
                self._send_json(400, {"message": "Пустой текст"})
                return
            try:
                code, result = save_round_analysis(
                    str(payload.get("project") or ""),
                    payload.get("dateKey"),
                    payload.get("round"),
                    payload.get("base"),
                    payload.get("model"),
                    text,
                )
            except ValueError as exc:
                self._send_json(400, {"message": str(exc)})
                return
            self._send_json(code, result)
        elif path == "/api/round/run":
            try:
                code, result = start_round_run(
                    str(payload.get("project") or ""),
                    payload.get("dateKey"),
                    payload.get("round"),
                    payload.get("base") or payload.get("round"),
                )
            except ValueError as exc:
                self._send_json(400, {"message": str(exc)})
                return
            self._send_json(code, result)
        elif path == "/api/round/next":
            text = payload.get("text")
            if not isinstance(text, str) or not text.strip():
                self._send_json(400, {"message": "Пустой текст"})
                return
            try:
                code, result = start_next_round(
                    str(payload.get("project") or ""),
                    payload.get("dateKey"),
                    payload.get("fromRound"),
                    text,
                    bool(payload.get("run")),
                )
            except ValueError as exc:
                self._send_json(400, {"message": str(exc)})
                return
            self._send_json(code, result)
        elif path == "/api/quarantine/export":
            if payload.get("confirm") is not True:
                self._send_json(400, {"message": "Требуется явное подтверждение: confirm=true"})
                return
            try:
                code, result = export_quarantine(
                    str(payload.get("project") or ""),
                    payload.get("dateKey"),
                    payload.get("round"),
                    payload.get("base"),
                    True,
                )
            except ValueError as exc:
                self._send_json(400, {"message": str(exc)})
                return
            self._send_json(code, result)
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
