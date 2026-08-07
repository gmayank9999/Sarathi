/**
 * app.js — Sarathi Frontend
 * Handles: SSE streaming, voice input/TTS, confirmation modal, skills list, dashboard stats.
 */

const API = 'http://localhost:8000';

// =====================================================================
// State
// =====================================================================
let currentRunToken = null;
let voiceActive = false;
let recognition = null;
let statsInterval = null;

// =====================================================================
// Init
// =====================================================================
document.addEventListener('DOMContentLoaded', () => {
  loadSkills();
  loadStats();
  // Refresh stats every 10s
  statsInterval = setInterval(loadStats, 10000);

  // Enter key sends command
  document.getElementById('command-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendCommand();
    }
  });
});

// =====================================================================
// Command Execution via SSE
// =====================================================================
async function sendCommand() {
  const input = document.getElementById('command-input');
  const text = input.value.trim();
  if (!text) return;

  const sendBtn = document.getElementById('send-btn');
  sendBtn.disabled = true;

  // Clear log and add divider
  const transcript = document.getElementById('transcript');
  addDivider(`── New Command: "${text}" ──`);
  appendLog(`🎯 Command: "${text}"`, 'info');

  // Show running badge
  document.getElementById('run-badge').style.display = 'inline-block';

  try {
    const resp = await fetch(`${API}/command`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, user_id: 'demo_user' }),
    });

    if (!resp.ok || !resp.body) {
      appendLog(`Error: ${resp.status} ${resp.statusText}`, 'fail');
      return;
    }

    await readSSEStream(resp.body);

  } catch (err) {
    appendLog(`❌ Network error: ${err.message}`, 'fail');
  } finally {
    sendBtn.disabled = false;
    document.getElementById('run-badge').style.display = 'none';
    loadStats();
    loadSkills();
  }
}

async function readSSEStream(body) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split('\n\n');
    buffer = parts.pop(); // keep incomplete chunk

    for (const part of parts) {
      if (!part.trim()) continue;
      parseSSEPart(part);
    }
  }
}

function parseSSEPart(raw) {
  const lines = raw.split('\n');
  let event = 'message';
  let data = '';

  for (const line of lines) {
    if (line.startsWith('event: ')) event = line.slice(7).trim();
    if (line.startsWith('data: ')) data = line.slice(6).trim();
  }

  if (!data) return;

  let payload;
  try { payload = JSON.parse(data); } catch { return; }

  handleSSEEvent(event, payload);
}

function handleSSEEvent(event, payload) {
  switch (event) {
    case 'log':
      appendLog(payload.msg, classifyLog(payload.msg));
      speak(payload.msg);
      break;

    case 'result':
      showResult(payload);
      break;

    case 'awaiting_confirmation':
      currentRunToken = payload.run_token;
      showConfirmModal(payload.prompt, payload.capability);
      break;

    case 'error':
      appendLog(`❌ ${payload.msg}`, 'fail');
      break;
  }
}

// =====================================================================
// Log Panel Helpers
// =====================================================================
function appendLog(msg, cls = 'info') {
  const transcript = document.getElementById('transcript');

  // Remove welcome message on first log
  const welcome = transcript.querySelector('.transcript-welcome');
  if (welcome) welcome.remove();

  const span = document.createElement('span');
  span.className = `log-line ${cls}`;
  span.textContent = msg;
  transcript.appendChild(span);
  transcript.scrollTop = transcript.scrollHeight;
}

function addDivider(msg) {
  appendLog(`\n${msg}\n`, 'divider');
}

function showResult(payload) {
  const transcript = document.getElementById('transcript');
  const div = document.createElement('div');
  div.className = `result-banner ${payload.status === 'repaired' ? 'repaired' : payload.status === 'success' && payload.mode === 'explore' ? 'explore' : payload.status}`;

  const icons = { success: '✅', repaired: '🔧', failed: '❌', explore: '🧠' };
  const icon = payload.mode === 'explore' ? icons.explore : icons[payload.status] || '•';
  const modeLabel = { replay: 'REPLAY', explore: 'LEARNED', repair: 'REPAIRED' }[payload.mode] || payload.mode;

  div.innerHTML = `
    <strong>${icon} ${modeLabel}</strong> — ${payload.capability.replace(/_/g, ' ')}
    ${payload.duration_ms ? `<span style="float:right;font-size:0.78rem;opacity:0.7">${payload.duration_ms}ms</span>` : ''}
    ${payload.detail ? `<br><span style="font-size:0.85rem;opacity:0.85">${payload.detail}</span>` : ''}
  `;
  transcript.appendChild(div);
  transcript.scrollTop = transcript.scrollHeight;

  // TTS for result
  if (payload.detail) speak(payload.detail);
}

function clearLog() {
  const t = document.getElementById('transcript');
  t.innerHTML = '<div class="transcript-welcome"><div class="welcome-icon">🤖</div><div><strong>Log cleared.</strong></div></div>';
}

function classifyLog(msg) {
  if (msg.includes('🔴') || msg.includes('✗') || msg.includes('❌')) return 'fail';
  if (msg.includes('🔧') || msg.includes('repair') || msg.includes('Repair') || msg.includes('💡') || msg.includes('🔁') || msg.includes('patch')) return 'repair';
  if (msg.includes('▶️') || msg.includes('✅') || msg.includes('Replay') || msg.includes('replay')) return 'replay';
  if (msg.includes('🔍') || msg.includes('Exploration') || msg.includes('explore') || msg.includes('🤖')) return 'explore';
  if (msg.includes('⚠️')) return 'result';
  return 'info';
}

// =====================================================================
// Quick Command Buttons
// =====================================================================
function setCmd(text) {
  document.getElementById('command-input').value = text;
  document.getElementById('command-input').focus();
}

// =====================================================================
// Confirmation Modal
// =====================================================================
function showConfirmModal(prompt, capability) {
  document.getElementById('confirm-prompt').textContent = prompt;
  document.getElementById('confirm-overlay').style.display = 'flex';
  appendLog(`⚠️  Waiting for your confirmation...`, 'result');
  speak(prompt);
}

async function respondConfirm(approved) {
  document.getElementById('confirm-overlay').style.display = 'none';

  if (!currentRunToken) return;

  appendLog(approved ? '✅ User confirmed — proceeding...' : '🚫 User cancelled', approved ? 'replay' : 'fail');

  const sendBtn = document.getElementById('send-btn');
  sendBtn.disabled = true;
  document.getElementById('run-badge').style.display = 'inline-block';

  try {
    const resp = await fetch(`${API}/confirm`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ run_token: currentRunToken, approved }),
    });

    if (resp.body) await readSSEStream(resp.body);

  } catch (err) {
    appendLog(`❌ Confirm error: ${err.message}`, 'fail');
  } finally {
    currentRunToken = null;
    sendBtn.disabled = false;
    document.getElementById('run-badge').style.display = 'none';
    loadStats();
    loadSkills();
  }
}

// =====================================================================
// Dashboard Stats
// =====================================================================
async function loadStats() {
  try {
    const resp = await fetch(`${API}/dashboard/stats`);
    if (!resp.ok) return;
    const data = await resp.json();

    animateStat('stat-skills', data.skills_learned ?? 0);
    animateStat('stat-replays', data.replays_run ?? 0);
    animateStat('stat-repairs', data.repairs_triggered ?? 0);

    const speedEl = document.getElementById('stat-speed');
    const newSpeed = data.avg_replay_ms ? `${Math.round(data.avg_replay_ms)}ms` : '—';
    if (speedEl.textContent !== newSpeed) {
      speedEl.textContent = newSpeed;
      speedEl.classList.add('updated');
      setTimeout(() => speedEl.classList.remove('updated'), 500);
    }
  } catch {
    // API not up yet, silent fail
  }
}

function animateStat(id, newVal) {
  const el = document.getElementById(id);
  const current = parseInt(el.textContent) || 0;
  if (current !== newVal) {
    el.textContent = newVal;
    el.classList.add('updated');
    setTimeout(() => el.classList.remove('updated'), 500);
  }
}

// =====================================================================
// Skills List
// =====================================================================
async function loadSkills() {
  try {
    const resp = await fetch(`${API}/skills`);
    if (!resp.ok) return;
    const skills = await resp.json();
    renderSkills(skills);
  } catch {
    // silent
  }
}

function renderSkills(skills) {
  const list = document.getElementById('skills-list');
  if (!skills.length) {
    list.innerHTML = '<div class="skills-empty">No Browser Skills learned yet. Run a command to start.</div>';
    return;
  }

  list.innerHTML = skills.map(s => `
    <div class="skill-row">
      <div>
        <div class="skill-name">${s.capability.replace(/_/g, ' ')}</div>
        <div class="skill-meta">${s.site_name} · v${s.version}${s.is_sensitive ? ' 🔒' : ''}</div>
      </div>
      <div class="skill-stats">
        <span class="sk-badge sk-ok">✓ ${s.success_count}</span>
        ${s.repair_count > 0 ? `<span class="sk-badge sk-repair">🔧 ${s.repair_count}</span>` : ''}
        ${s.is_sensitive ? `<span class="sk-badge sk-sensitive">⚠</span>` : ''}
      </div>
    </div>
  `).join('');
}

// =====================================================================
// Voice Input (Web Speech API)
// =====================================================================
function toggleVoice() {
  if (!('webkitSpeechRecognition' in window) && !('SpeechRecognition' in window)) {
    appendLog('⚠️ Voice input not supported in this browser. Use Chrome.', 'fail');
    return;
  }

  if (voiceActive) {
    stopVoice();
  } else {
    startVoice();
  }
}

function startVoice() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  recognition = new SR();
  recognition.lang = 'en-IN';
  recognition.continuous = false;
  recognition.interimResults = false;

  recognition.onresult = (e) => {
    const transcript = e.results[0][0].transcript;
    document.getElementById('command-input').value = transcript;
    appendLog(`🎤 Voice input: "${transcript}"`, 'info');
    stopVoice();
    sendCommand();
  };

  recognition.onerror = (e) => {
    appendLog(`🎤 Voice error: ${e.error}`, 'fail');
    stopVoice();
  };

  recognition.onend = () => stopVoice();

  recognition.start();
  voiceActive = true;
  document.getElementById('mic-btn').classList.add('listening');
  document.getElementById('voice-status').style.display = 'flex';
}

function stopVoice() {
  if (recognition) {
    try { recognition.stop(); } catch {}
    recognition = null;
  }
  voiceActive = false;
  document.getElementById('mic-btn').classList.remove('listening');
  document.getElementById('voice-status').style.display = 'none';
}

// =====================================================================
// Text-to-Speech (optional, for voice mode feel)
// =====================================================================
let ttsEnabled = true;  // always on for demo feel

function speak(text) {
  if (!ttsEnabled) return;
  if (!('speechSynthesis' in window)) return;
  // Only speak key result lines — not every log line (too noisy)
  const shouldSpeak = (
    text.includes('✅') ||
    text.includes('🔧') ||
    text.includes('⚠️') ||
    text.includes('Browser Skill saved') ||
    text.includes('Self-repair complete') ||
    text.includes('Replay complete')
  );
  if (!shouldSpeak) return;

  window.speechSynthesis.cancel();
  const utt = new SpeechSynthesisUtterance(text.replace(/[🔍🎯📌✅⚡🔧💾🔁🔴❌⚠️▶️🆕💡]/g, ''));
  utt.rate = 1.1;
  utt.pitch = 1;
  utt.lang = 'en-IN';
  window.speechSynthesis.speak(utt);
}
