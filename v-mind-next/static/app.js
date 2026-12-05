let sid = localStorage.getItem('vmnsid') || ('s_' + Date.now());
localStorage.setItem('vmnsid', sid);
let sessions = [];
let active = sid;
let currentMode = localStorage.getItem('vmnmode') || 'ask';
let currentModel = '';

const $ = (id) => document.getElementById(id);
const esc = (s) => { const d = document.createElement('div'); d.textContent = s; return d.innerHTML; };

async function loadSessions() {
  try {
    const r = await fetch('/api/sessions');
    const d = await r.json();
    sessions = (d.sessions || []).sort((a,b) => (b.updated_at||0)-(a.updated_at||0));
    renderSessions();
    if (!sessions.find(s => s.id === sid) && sessions.length) {
      sid = sessions[0].id; active = sid; localStorage.setItem('vmnsid', sid);
    }
    if (sessions.find(s => s.id === sid)) await openSession(sid);
  } catch (e) { console.error(e); }
}

function renderSessions() {
  $('session-list').innerHTML = sessions.map(s =>
    `<div class="session ${s.id===active?'active':''}" onclick="openSession('${s.id}')" ondblclick="renameSession('${s.id}')" title="Double-click to rename">
       <span>${esc(s.name||'New chat')}</span>
       <button class="del" onclick="event.stopPropagation();deleteSession('${s.id}')">✕</button>
     </div>`).join('') || '<div style="color:#6b7280;font-size:12px;padding:8px">No sessions yet</div>';
}

async function openSession(id) {
  active = id; sid = id; localStorage.setItem('vmnsid', id);
  renderSessions();
  const chat = $('chat'); chat.innerHTML = '';
  try {
    const r = await fetch('/api/sessions/' + encodeURIComponent(id));
    if (r.ok) {
      const d = await r.json();
      for (const m of (d.messages || [])) {
        if (m.role === 'user' || m.role === 'assistant') addMsg(m.content, m.role);
      }
      if (!chat.children.length) chat.innerHTML = '<div class="notice">New session started.</div>';
    }
  } catch (e) { console.error(e); }
  updateCtx();
}

async function newSession() {
  const id = 's_' + Date.now();
  await fetch('/api/sessions', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({id, name:'New chat'}) });
  sessions.unshift({id, name:'New chat', updated_at: Date.now()/1000});
  active = id; sid = id; localStorage.setItem('vmnsid', id);
  renderSessions();
  $('chat').innerHTML = '<div class="notice">New session started.</div>';
}

async function deleteSession(id) {
  await fetch('/api/sessions/' + encodeURIComponent(id), { method:'DELETE' });
  sessions = sessions.filter(s => s.id !== id);
  if (active === id) {
    if (sessions.length) { active = sessions[0].id; sid = active; localStorage.setItem('vmnsid', active); openSession(active); }
    else newSession();
  }
  renderSessions();
}

async function renameSession(id) {
  const cur = sessions.find(s => s.id === id);
  const name = prompt('Rename chat', cur ? (cur.name || 'New chat') : '');
  if (!name || !name.trim()) return;
  await fetch('/api/sessions/' + encodeURIComponent(id) + '/rename', {
    method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name:name.trim()})
  });
  if (cur) cur.name = name.trim();
  renderSessions();
}

async function refreshSessionNames() {
  try {
    const r = await fetch('/api/sessions'); const d = await r.json();
    sessions = (d.sessions || []).sort((a,b) => (b.updated_at||0)-(a.updated_at||0));
    renderSessions();
  } catch (e) {}
}

function addMsg(text, role) {
  const chat = $('chat');
  const wrap = document.createElement('div');
  wrap.className = 'msg ' + role;
  wrap.innerHTML = `<div class="av">${role==='user'?'Y':'V'}</div><div class="bubble">${esc(text)}</div>`;
  chat.appendChild(wrap);
  chat.scrollTop = chat.scrollHeight;
  updateCtx();
}

async function send() {
  const input = $('input');
  const text = input.value.trim();
  if (!text) return;
  input.value = '';
  addMsg(text, 'user');
  const chat = $('chat');
  const wrap = document.createElement('div');
  wrap.className = 'msg assistant';
  wrap.innerHTML = '<div class="av">V</div><div class="bubble"></div>';
  chat.appendChild(wrap);
  const bubble = wrap.querySelector('.bubble');
  const btn = $('send'); btn.disabled = true;
  let full = '';
  try {
    const r = await fetch('/api/chat/stream', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({message:text, session_id:sid, fast:false, mode: currentMode}) });
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      buf += dec.decode(value, {stream:true});
      const lines = buf.split('\n'); buf = lines.pop() || '';
      for (const l of lines) {
        if (!l.trim()) continue;
        try {
          const ev = JSON.parse(l);
          if (ev.type === 'token') { bubble.textContent += ev.content; full += ev.content; }
          else if (ev.type === 'notice') { const n = document.createElement('div'); n.className='notice'; n.textContent = ev.content; chat.appendChild(n); }
          else if (ev.type === 'tool_call') { const t = document.createElement('div'); t.className='tool'; t.textContent = '🔧 ' + ev.name + ' ' + JSON.stringify(ev.args||{}).slice(0,80); chat.appendChild(t); }
          else if (ev.type === 'tool_result') { const t = document.createElement('div'); t.className='tool'; t.textContent = '↩ ' + String(ev.result).slice(0,200); chat.appendChild(t); }
          else if (ev.type === 'done') { if (ev.content && !bubble.textContent) bubble.textContent = ev.content; }
        } catch (e) {}
      }
      chat.scrollTop = chat.scrollHeight;
    }
  } catch (e) {
    bubble.textContent = 'Error: ' + e.message;
  } finally {
    btn.disabled = false;
    input.focus();
    updateCtx();
    refreshSessionNames();
  }
}

async function genImage() {
  const prompt = window.prompt('Image prompt:');
  if (!prompt) return;
  const r = await fetch('/api/image/generate', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({prompt})});
  const d = await r.json();
  const res = d.result || d.error || '';
  if (res.startsWith('Image generated:')) {
    const url = res.replace('Image generated: ', '');
    const wrap = document.createElement('div');
    wrap.className = 'msg assistant';
    wrap.innerHTML = `<div class="av">V</div><div class="bubble"><img src="${url}" style="max-width:100%;border-radius:8px;margin-top:6px;" /></div>`;
    $('chat').appendChild(wrap);
    $('chat').scrollTop = $('chat').scrollHeight;
  } else if (res.startsWith('[b64_json')) {
    const b64 = res.split('data:image/png;base64,')[1] || '';
    const img = document.createElement('img');
    img.src = 'data:image/png;base64,' + b64;
    img.style.maxWidth = '100%';
    const wrap = document.createElement('div');
    wrap.className = 'msg assistant';
    wrap.innerHTML = `<div class="av">V</div><div class="bubble"></div>`;
    wrap.querySelector('.bubble').appendChild(img);
    $('chat').appendChild(wrap);
    $('chat').scrollTop = $('chat').scrollHeight;
  } else {
    const n = document.createElement('div'); n.className = 'notice'; n.textContent = res; $('chat').appendChild(n); $('chat').scrollTop = $('chat').scrollHeight;
  }
}

async function loadWhiteboards() {
  const r = await fetch('/api/whiteboard/list'); const d = await r.json();
  $('wb-list').textContent = d.result || d.error || '(empty)';
}
async function createWhiteboard() {
  const title = $('wb-title').value.trim() || 'Whiteboard';
  let frames = [];
  try { const t = $('wb-frames').value.trim(); if (t) frames = JSON.parse(t); } catch (e) { alert('Frames must be valid JSON'); return; }
  const r = await fetch('/api/whiteboard/create', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({title, frames})});
  const d = await r.json(); $('wb-out').textContent = d.result || d.error || ''; loadWhiteboards();
}
function renderWhiteboardFrames(frames) {
  if (!Array.isArray(frames) || !frames.length) return '(no frames)';
  return frames.map((f, i) => {
    const t = (f && (f.type || f.kind || 'note')) || 'note';
    const text = (f && (f.text || f.content || f.data || '')) || '';
    if (t === 'code') return `### Frame ${i+1} [code]\n\`\`\`\n${text}\n\`\`\``;
    return `### Frame ${i+1} [${t}]\n${String(text).split(/\n{2,}/).join('\n\n')}`;
  }).join('\n\n');
}
async function openWhiteboard() {
  const id = $('wb-id').value.trim(); if (!id) return;
  const r = await fetch('/api/whiteboard/' + encodeURIComponent(id)); const d = await r.json();
  try {
    const obj = JSON.parse(d.result || '{}');
    $('wb-frames').value = JSON.stringify(obj.frames || [], null, 2);
    $('wb-title').value = obj.title || $('wb-title').value;
    $('wb-out').textContent = `# ${obj.title || id}\n\n` + renderWhiteboardFrames(obj.frames || []);
  } catch (e) {
    $('wb-out').textContent = d.result || d.error || '';
  }
}
async function saveWhiteboard() {
  const id = $('wb-id').value.trim(); if (!id) { alert('whiteboard id required'); return; }
  let frames = [];
  try { frames = JSON.parse($('wb-frames').value || '[]'); } catch (e) { alert('Frames must be valid JSON'); return; }
  const r = await fetch('/api/whiteboard/' + encodeURIComponent(id), {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({frames})});
  const d = await r.json(); $('wb-out').textContent = d.result || d.error || ''; loadWhiteboards();
}

let _rec = null;
function toggleMic() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { alert('Speech recognition not supported in this browser.'); return; }
  if (_rec) { _rec.stop(); _rec = null; $('mic').textContent = 'Mic'; return; }
  _rec = new SR();
  _rec.lang = 'en-US';
  _rec.interimResults = false;
  _rec.onresult = (e) => {
    const t = (e.results && e.results[0] && e.results[0][0] && e.results[0][0].transcript) || '';
    if (t) { $('input').value = (($('input').value + ' ' + t).trim()); }
  };
  _rec.onend = () => { _rec = null; $('mic').textContent = 'Mic'; };
  _rec.onerror = () => { _rec = null; $('mic').textContent = 'Mic'; };
  $('mic').textContent = 'Stop';
  _rec.start();
}

function showView(v) {
  document.querySelectorAll('.view').forEach(x => x.classList.toggle('active', x.id === 'view-' + v));
  document.querySelectorAll('.navbtn').forEach(b => b.classList.toggle('active', b.dataset.view === v));
  if (v === 'files') loadTree();
  if (v === 'git') gitStatus();
  if (v === 'system') loadSystem();
  if (v === 'settings') loadSettings();
}

function setMode(m) {
  currentMode = m;
  localStorage.setItem('vmnmode', m);
  $('mode').value = m;
}

// ---------- files ----------
async function loadTree() {
  const path = $('fpath').value.trim() || '.';
  const r = await fetch('/api/fs/tree?path=' + encodeURIComponent(path) + '&depth=3');
  const d = await r.json();
  $('ftree').textContent = d.result;
}
async function loadDir() {
  const path = $('fpath').value.trim() || '.';
  const r = await fetch('/api/fs?path=' + encodeURIComponent(path));
  const d = await r.json();
  $('ftree').textContent = d.result;
}

// ---------- git ----------
async function gitStatus() { const p=$('gpath').value.trim()||'.'; const r=await fetch('/api/git/status?path='+encodeURIComponent(p)); const d=await r.json(); $('gout').textContent=d.result; }
async function gitDiff() { const p=$('gpath').value.trim()||'.'; const r=await fetch('/api/git/diff?path='+encodeURIComponent(p)); const d=await r.json(); $('gout').textContent=d.result; }
async function gitLog() { const p=$('gpath').value.trim()||'.'; const r=await fetch('/api/git/log?path='+encodeURIComponent(p)); const d=await r.json(); $('gout').textContent=d.result; }
async function gitCommit() {
  const p = $('gpath').value.trim() || '.';
  const m = $('gmsg').value.trim();
  if (!m) { alert('commit message required'); return; }
  $('gout').textContent = 'Committing…';
  try {
    const r = await fetch('/api/git/commit', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({path:p, message:m})});
    const d = await r.json();
    $('gout').textContent = d.result || d.error || '';
    $('gmsg').value = '';
    gitStatus();
  } catch (e) { $('gout').textContent = 'Error: ' + e.message; }
}

// ---------- knowledge ----------
async function kbAdd() {
  const text = $('kb-text').value.trim(); if (!text) { alert('text required'); return; }
  const r = await fetch('/api/knowledge/add', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({title: $('kb-title').value.trim() || 'Untitled', text, source: $('kb-source').value.trim()})});
  const d = await r.json(); $('kb-out').textContent = d.result || d.error || '';
  $('kb-text').value = ''; kbList();
}
async function kbUpload() {
  const f = $('kb-file').files && $('kb-file').files[0]; if (!f) { alert('choose a file'); return; }
  const fd = new FormData(); fd.append('file', f); fd.append('title', $('kb-title').value.trim() || f.name);
  const r = await fetch('/api/knowledge/add', {method:'POST', body: fd});
  const d = await r.json(); $('kb-out').textContent = d.result || d.error || ''; kbList();
}
async function kbSearch() {
  const q = $('kb-q').value.trim(); if (!q) return;
  const r = await fetch('/api/knowledge/search?q=' + encodeURIComponent(q)); const d = await r.json();
  $('kb-out').textContent = d.result || d.error || '(no matches)';
}
async function kbList() {
  const r = await fetch('/api/knowledge/list'); const d = await r.json();
  $('kb-out').textContent = d.result || d.error || '';
}
async function kbDelete(id) {
  if (!confirm('Delete ' + id + '?')) return;
  const r = await fetch('/api/knowledge/' + encodeURIComponent(id), {method:'DELETE'}); const d = await r.json();
  $('kb-out').textContent = d.result || d.error || ''; kbList();
}

// ---------- terminal (rebuilt fresh) ----------
const _termHist = []; let _termIdx = -1;
function clearTerm() { $('tout').textContent = ''; }
function _termPrint(text) {
  const out = $('tout');
  out.textContent += (out.textContent ? '\n' : '') + text;
  out.scrollTop = out.scrollHeight;
}
async function runTerm() {
  const inp = $('tcmd'); const cmd = inp.value.trim(); if (!cmd) return;
  _termHist.push(cmd); _termIdx = _termHist.length;
  inp.value = '';
  _termPrint('› ' + cmd);
  try {
    const r = await fetch('/api/run', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({cmd})});
    const d = await r.json();
    _termPrint(d.result || d.error || '(no output)');
  } catch (e) { _termPrint('Error: ' + e.message); }
}
(function initTerm(){
  const inp = $('tcmd'); if (!inp) return;
  inp.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); runTerm(); }
    if (e.key === 'ArrowUp') { if (_termIdx > 0) { _termIdx--; inp.value = _termHist[_termIdx] || ''; } e.preventDefault(); }
    if (e.key === 'ArrowDown') { if (_termIdx < _termHist.length - 1) { _termIdx++; inp.value = _termHist[_termIdx] || ''; } else { _termIdx = _termHist.length; inp.value=''; } e.preventDefault(); }
  });
})();

// ---------- system ----------
async function loadSystem() {
  const r = await fetch('/api/system'); const d = await r.json();
  let s = d.result + '\n\n';
  const r2 = await fetch('/api/memory'); const d2 = await r2.json();
  s += '--- memory ---\n' + d2.result;
  $('sout').textContent = s;
}
async function loadProcs() {
  const r = await fetch('/api/processes'); const d = await r.json();
  $('sout').textContent = d.result;
}
async function clipRead() {
  const r = await fetch('/api/clipboard'); const d = await r.json();
  $('sout').textContent = d.result;
}

// ---------- settings ----------
async function loadSettings() {
  const r = await fetch('/api/models'); const d = await r.json();
  const sel = $('model-sel');
  const cur = sel.value;
  const opts = [d.model, ...(d.free_models||[]), ...(d.local_models||[])];
  const uniq = [...new Set(opts)];
  sel.innerHTML = uniq.map(m => `<option value="${esc(m)}">${esc(m)}</option>`).join('');
  if (cur) sel.value = cur; else if (d.model) sel.value = d.model;
  currentModel = sel.value;
  const r2 = await fetch('/api/health'); 
  // local models
  $('localmodels').textContent = (d.local_models||[]).join('\n') || '(none)';
  loadMem();
  loadPrivacySettings();
}
async function setModel(m) {
  await fetch('/api/models', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:m})});
  currentModel = m;
  checkStatus();
}
async function saveKey() {
  const key = $('apikey').value.trim();
  if (!key) return;
  await fetch('/api/settings', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({api_key:key})});
  alert('Key saved');
  checkStatus();
}
async function loadPrivacySettings() {
  try {
    const r = await fetch('/api/settings'); const d = await r.json();
    $('humanize').checked = !!d.humanize_output;
    $('detectai').checked = !!d.detect_ai_score;
    $('privmode').checked = !!d.privacy_mode;
  } catch (e) {}
}
async function savePrivacy() {
  await fetch('/api/settings', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({humanize_output: $('humanize').checked, detect_ai_score: $('detectai').checked, privacy_mode: $('privmode').checked})});
}

async function saveMem() {
  await fetch('/api/memory', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({note:$('mem').value})});
  alert('Memory saved');
}
async function loadMem() {
  const r = await fetch('/api/memory'); const d = await r.json();
  $('mem').value = d.result === '(empty)' ? '' : d.result;
}

async function exportChat() {
  const r = await fetch('/api/sessions/' + encodeURIComponent(sid) + '/export');
  const d = await r.json();
  const md = d.markdown || d.error || '';
  $('exportout').textContent = md;
  if (d.markdown) {
    const blob = new Blob([md], {type:'text/markdown'});
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'chat-' + sid + '.md';
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(a.href);
  }
}

// ---------- status ----------
async function checkStatus() {
  try {
    const r = await fetch('/api/status');
    const d = await r.json();
    $('status').textContent = d.model + (d.ollama ? ' · ollama ok' : '');
  } catch (e) { $('status').textContent = 'offline'; }
}

function updateCtx() {
  const chat = $('chat'); if (!chat) return;
  const chars = chat.innerText.length;
  const tok = Math.round(chars/4);
  const el = $('ctx'); if (el) el.textContent = 'ctx: ' + tok.toLocaleString() + ' tok';
}

// ---------- init ----------
$('input').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
});
$('mode').value = currentMode;
setMode(currentMode);
checkStatus();
setInterval(checkStatus, 5000);
loadSessions();
