let currentState = null;
let currentThreadId = null;

function escapeHtml(str) {
  return String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function switchTab(tab) {
  for (const t of ['chat', 'katalog', 'tower']) {
    document.getElementById(`view-${t}`).classList.toggle('hidden', t !== tab);
    document.getElementById(`btn-tab-${t}`).classList.toggle('active', t === tab);
  }
}

async function fetchMeta() {
  const res = await fetch('/api/meta');
  const data = await res.json();
  document.getElementById('lib-title').textContent = data.library_name;
  document.getElementById('campus-sub').textContent = `${data.campus_name} — Praktikum 3 (MCP + LangGraph + HITL + ReportLab PDF)`;
  document.getElementById('meta-model').textContent = data.model;
}

async function refreshState() {
  const res = await fetch('/api/state');
  currentState = await res.json();
  renderMembers();
  renderBooks();
  renderRoomsAndBookings();
  renderApprovals();
  renderFaults();
  renderAuditLogs();
}

function renderMembers() {
  const select = document.getElementById('member-select');
  const prev = select.value || '2301001';
  select.innerHTML = currentState.members
    .map(m => `<option value="${escapeHtml(m.nim)}">${escapeHtml(m.name)} (${escapeHtml(m.nim)})</option>`)
    .join('');
  select.value = currentState.members.some(m => m.nim === prev) ? prev : currentState.members[0]?.nim;
  select.onchange = () => {
    currentThreadId = null;
    updateMemberPill();
  };
  updateMemberPill();
}

function updateMemberPill() {
  const nim = document.getElementById('member-select').value;
  const m = currentState.members.find(x => x.nim === nim);
  if (!m) return;
  document.getElementById('member-status-pill').innerHTML = m.fine_amount > 0
    ? `<span class="badge badge-warn">Denda Rp${m.fine_amount.toLocaleString('id-ID')}</span>`
    : `<span class="badge badge-ok">Aktif</span>`;
}

function renderBooks() {
  document.getElementById('catalog-fault-indicator').classList.toggle('hidden', !currentState.catalog_fault);
  const tbody = document.getElementById('books-tbody');
  if (currentState.catalog_fault) {
    tbody.innerHTML = `<tr><td colspan="5" style="color:#991b1b;">API katalog sedang tidak tersedia.</td></tr>`;
    return;
  }
  tbody.innerHTML = currentState.books
    .map(b => `
      <tr>
        <td>${escapeHtml(b.book_id)}</td>
        <td>${escapeHtml(b.title)}</td>
        <td>${escapeHtml(b.author)}</td>
        <td>${escapeHtml(b.shelf_code)}</td>
        <td><span class="badge ${b.available_copies > 0 ? 'badge-ok' : 'badge-err'}">${b.available_copies}/${b.total_copies}</span></td>
      </tr>`)
    .join('');
}

function renderRoomsAndBookings() {
  document.getElementById('rooms-tbody').innerHTML = currentState.rooms
    .map(r => `
      <tr>
        <td>${escapeHtml(r.room_id)}</td>
        <td>${escapeHtml(r.name)}</td>
        <td>${escapeHtml(r.floor)}</td>
        <td>${r.capacity} orang</td>
        <td>${escapeHtml(r.facilities)}</td>
      </tr>`)
    .join('');

  const tbody = document.getElementById('bookings-tbody');
  if (!currentState.bookings.length) {
    tbody.innerHTML = `<tr><td colspan="4" style="color:var(--muted);">Belum ada jadwal terpakai.</td></tr>`;
    return;
  }
  tbody.innerHTML = currentState.bookings
    .map(bk => {
      const pdfLink = bk.pdf_filename
        ? ` · <a href="/pdfs/${encodeURIComponent(bk.pdf_filename)}" target="_blank" rel="noopener">PDF</a>`
        : '';
      return `
      <tr>
        <td>${escapeHtml(bk.room_name)}</td>
        <td>${escapeHtml(bk.booking_date)} · ${String(bk.start_hour).padStart(2, '0')}:00–${String(bk.end_hour).padStart(2, '0')}:00</td>
        <td>${escapeHtml(bk.member_name)}</td>
        <td><span class="badge badge-ok">${escapeHtml(bk.status)}</span>${pdfLink}</td>
      </tr>`;
    })
    .join('');
}

function renderApprovals() {
  const pending = currentState.approvals.filter(a => a.status === 'PENDING');
  const badge = document.getElementById('pending-badge');
  badge.textContent = pending.length;
  badge.classList.toggle('hidden', pending.length === 0);

  const container = document.getElementById('approvals-list');
  if (!currentState.approvals.length) {
    container.innerHTML = `<p style="font-size:0.84rem; color:var(--muted);">Tidak ada antrian.</p>`;
    return;
  }
  container.innerHTML = currentState.approvals
    .map(a => {
      const isPending = a.status === 'PENDING';
      const pillClass = isPending ? 'badge-warn' : a.status === 'APPROVED' ? 'badge-ok' : 'badge-err';
      const actions = isPending
        ? `<div style="display:flex; gap:0.5rem; margin-top:0.5rem;">
             <button class="btn-primary" onclick="decideApproval('${escapeHtml(a.approval_id)}', true)">Setujui</button>
             <button class="btn-secondary" onclick="decideApproval('${escapeHtml(a.approval_id)}', false)">Tolak</button>
           </div>`
        : '';
      return `
        <div style="padding:0.65rem 0; border-bottom:1px solid var(--border);">
          <div style="display:flex; justify-content:space-between; gap:0.5rem;">
            <strong>${escapeHtml(a.summary)}</strong>
            <span class="badge ${pillClass}">${escapeHtml(a.status)}</span>
          </div>
          <div style="font-size:0.82rem; color:var(--muted); margin-top:0.25rem;">${escapeHtml(a.reason)}</div>
          ${actions}
        </div>`;
    })
    .join('');
}

function renderFaults() {
  const container = document.getElementById('faults-list');
  container.innerHTML = currentState.faults
    .map(f => `
      <div style="display:flex; justify-content:space-between; align-items:center; padding:0.5rem 0; border-bottom:1px solid var(--border);">
        <div>
          <strong>${escapeHtml(f.service_name)}</strong>
          <div style="font-size:0.8rem; color:var(--muted);">${escapeHtml(f.error_message)}</div>
        </div>
        <button class="${f.enabled ? 'btn-primary' : 'btn-secondary'}" onclick="toggleFault('${escapeHtml(f.service_name)}', ${!f.enabled})">
          ${f.enabled ? 'Aktif (Matikan)' : 'Normal (Aktifkan)'}
        </button>
      </div>`)
    .join('');
}

function renderTrace(trace) {
  if (!trace) return;
  document.getElementById('trace-summary').innerHTML = `
    <span>Latensi: <strong>${Math.round(trace.total_latency_ms)} ms</strong></span>
    <span>Token: <strong>${trace.total_tokens}</strong></span>
    <span>Tool calls: <strong>${trace.tool_calls}</strong></span>
    <span>Retries: <strong>${trace.retries}</strong></span>
  `;
  document.getElementById('trace-timeline').innerHTML = trace.steps
    .map(s => `<div style="padding:0.35rem 0; border-bottom:1px solid var(--border);">
      <strong>[${escapeHtml(s.phase)}]</strong> ${escapeHtml(s.title)}
      <span style="float:right;">${s.duration_ms != null ? `${s.duration_ms} ms` : ''}</span>
    </div>`)
    .join('');
}

function renderAuditLogs() {
  const container = document.getElementById('audit-logs-list');
  if (!container) return;
  const logs = currentState.audit_logs || [];
  if (!logs.length) {
    container.innerHTML = `<p style="font-size:0.84rem; color:var(--muted);">Belum ada catatan audit.</p>`;
    return;
  }
  container.innerHTML = logs
    .map(l => `
      <div style="padding:0.4rem 0; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; gap:0.75rem;">
        <div><strong>[${escapeHtml(l.actor)}]</strong> ${escapeHtml(l.event)}</div>
        <span style="color:var(--muted); white-space:nowrap;">${escapeHtml(l.created_at)}</span>
      </div>`)
    .join('');
}

function buildStepsHtml(steps, activeLabel = null) {
  const items = steps.map(s => `<li>[${escapeHtml(s.status)}] ${escapeHtml(s.title)}</li>`);
  if (activeLabel) items.push(`<li>⏳ ${escapeHtml(activeLabel)}</li>`);
  return `<ul class="steps-list">${items.join('')}</ul>`;
}

async function sendMessage(e) {
  e.preventDefault();
  const input = document.getElementById('chat-input');
  const btn = document.getElementById('send-btn');
  const msg = input.value.trim();
  const nim = document.getElementById('member-select').value;
  if (!msg) return;

  const welcome = document.getElementById('welcome-state');
  if (welcome) welcome.remove();

  const chatLog = document.getElementById('chat-log');
  chatLog.innerHTML += `<div class="msg-user">${escapeHtml(msg)}</div>`;

  const uid = Date.now();
  const stepsId = `agent-steps-${uid}`;
  const bodyId = `agent-body-${uid}`;
  chatLog.innerHTML += `
    <div class="msg-agent">
      <div id="${stepsId}">${buildStepsHtml([], 'Memulai...')}</div>
      <div id="${bodyId}" style="margin-top:0.6rem; white-space:pre-wrap;"></div>
    </div>`;

  input.value = '';
  btn.disabled = true;
  const collectedSteps = [];
  let finalData = null;

  try {
    const res = await fetch('/api/agent/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ nim, message: msg, thread_id: currentThreadId }),
    });
    if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split('\n\n');
      buffer = parts.pop() || '';

      for (const part of parts) {
        const line = part.trim();
        if (!line.startsWith('data:')) continue;
        const payload = JSON.parse(line.slice(5).trim());
        const stepsEl = document.getElementById(stepsId);
        if (payload.type === 'step') {
          collectedSteps.push(payload.step);
          stepsEl.innerHTML = buildStepsHtml(collectedSteps, 'Memproses...');
        } else if (payload.type === 'status') {
          stepsEl.innerHTML = buildStepsHtml(collectedSteps, payload.label);
        } else if (payload.type === 'final') {
          finalData = payload.data;
        }
      }
    }

    if (finalData) {
      currentThreadId = finalData.thread_id;
      const steps = finalData.trace?.steps || collectedSteps;
      document.getElementById(stepsId).innerHTML = buildStepsHtml(steps);
      let extra = '';
      if (finalData.pending_approval) {
        extra = `\n\n[Menunggu izin Pustakawan: ${finalData.pending_approval.approval_id}]`;
      }
      const bodyEl = document.getElementById(bodyId);
      bodyEl.textContent = (finalData.answer || 'Selesai.') + extra;
      if (Array.isArray(finalData.pdf_urls) && finalData.pdf_urls.length) {
        const links = finalData.pdf_urls
          .map(u => `<a href="${escapeHtml(u)}" target="_blank" rel="noopener" style="margin-right:0.75rem;">Unduh PDF (${escapeHtml(u.split('/').pop())})</a>`)
          .join('');
        bodyEl.insertAdjacentHTML('afterend', `<div style="margin-top:0.5rem; font-size:0.85rem;">${links}</div>`);
      }
      renderTrace(finalData.trace);
      await refreshState();
    }
  } catch (err) {
    document.getElementById(bodyId).textContent = `Gagal menghubungi server: ${err}`;
  } finally {
    btn.disabled = false;
  }
}

async function decideApproval(id, approved) {
  await fetch(`/api/approvals/${id}/decision`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ approved, note: approved ? 'Disetujui' : 'Ditolak' }),
  });
  await refreshState();
}

async function toggleFault(serviceName, enabled) {
  await fetch(`/api/faults/${serviceName}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  });
  await refreshState();
}

async function resetDemo() {
  await fetch('/api/reset-demo', { method: 'POST' });
  currentThreadId = null;
  location.reload();
}

(async () => {
  await fetchMeta();
  await refreshState();
})();
