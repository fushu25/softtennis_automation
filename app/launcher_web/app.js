const state = {
  tools: [],
  running: false,
  activeTool: null,
  helpTopics: [],
  statusText: '待機中',
  statusState: 'idle',
  activeWorkspace: 'monthly',
  prevWorkspace: 'monthly',
  activeTab: 'step1',
  activeAccTab: 'roster',
  returnTarget: null,
  targetYm: '',
  step1Data: null,
  step1Filter: 'all',
  step1Selected: new Set(),
  step1ListOpen: null,
  step2Data: null,
  step2FormMode: null, // null | 'add' | 'edit' | 'bulk'
  step2EditingEventId: null,
  step2FetchOpen: false,
  allocData: null,
  resultsKey: 'apply',
  resultsData: null,
  accounts: [],
  rosterAccounts: [],
  rosterIssues: [],
  rosterFilter: 'all',
  rosterSelected: new Set(),
  renewalData: null,
  writebackData: null,
  updateInfo: null,
};

const qs = (id) => document.getElementById(id);
const qsa = (selector) => Array.from(document.querySelectorAll(selector));

const statusDot = qs('status-dot');
const statusText = qs('status-text');
const statusMeta = qs('status-meta');
const headerStatusText = qs('header-status-text');
const runtimeRunStrip = qs('runtime-run-strip');
const progressBar = qs('progress-bar');
const progressCount = qs('progress-count');
const logLines = qs('log-lines');
const logContainer = qs('log-container');
const workersInput = qs('workers-input');
const workersError = qs('workers-error');
const stopBtn = qs('stop-btn');
const forceStopBtn = qs('force-stop-btn');
const diagBtn = qs('diag-btn');
const targetYearSelect = qs('target-year-select');
const targetMonthSelect = qs('target-month-select');
const monthPrevBtn = qs('month-prev-btn');
const monthNextBtn = qs('month-next-btn');

function escapeHtml(text) {
  return String(text || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatYmLabel(ym) {
  const m = /^(\d{4})-(\d{2})$/.exec(String(ym || '').trim());
  if (!m) return ym || '';
  return `${m[1]}年${Number(m[2])}月`;
}

function formatShortTimestamp(ts) {
  const m = /^\d{4}\/(\d{2}\/\d{2})\s+(\d{2}:\d{2})/.exec(String(ts || '').trim());
  if (m) return `${m[1]} ${m[2]}`;
  return String(ts || '').trim();
}

function formatShortDate(raw) {
  const m = /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/.exec(String(raw || '').trim());
  if (!m) return String(raw || '');
  return `${Number(m[2])}/${Number(m[3])}`;
}

function showModal(id) {
  qsa('.modal-backdrop').forEach((el) => el.classList.remove('is-top'));
  const modal = qs(id);
  if (!modal) return;
  modal.classList.add('is-top');
  modal.classList.remove('hidden');
}

function hideModal(id) {
  const modal = qs(id);
  if (!modal) return;
  modal.classList.add('hidden');
  modal.classList.remove('is-top');
}

function renderReturnBanner() {
  const banner = qs('acc-return-banner');
  const textEl = qs('acc-return-text');
  const btn = qs('acc-return-btn');
  if (!banner || !textEl || !btn) return;
  if (!state.returnTarget || state.activeWorkspace !== 'accounts') {
    banner.classList.add('hidden');
    return;
  }
  const ymLabel = formatYmLabel(state.returnTarget.targetYm || state.targetYm);
  const stepName = state.returnTarget.tab === 'plan' ? '②へ戻る' : '①へ戻る';
  btn.textContent = `← ${ymLabel} ${stepName}`;
  textEl.textContent = '作業中の利用月へそのまま戻れます（入力や確認内容は保持されています）。';
  banner.classList.remove('hidden');
}

function switchWorkspace(wsName, { fromMonthly = false, returnTab = null, accTab = null } = {}) {
  if (wsName === 'settings' && state.activeWorkspace !== 'settings') {
    state.prevWorkspace = state.activeWorkspace;
  }
  if (wsName === 'accounts' && fromMonthly) {
    state.returnTarget = {
      workspace: 'monthly',
      tab: returnTab || state.activeTab || 'step1',
      targetYm: state.targetYm,
    };
  }
  state.activeWorkspace = wsName;
  qsa('.workspace-btn').forEach((btn) => {
    const active = btn.dataset.workspace === wsName;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  qsa('.workspace-view').forEach((view) => {
    view.classList.toggle('active', view.id === `workspace-${wsName}`);
  });
  renderReturnBanner();

  if (wsName === 'accounts') {
    switchAccountTab(accTab || state.activeAccTab || 'roster');
  } else if (wsName === 'settings') {
    loadAccounts();
    loadSettingsForm();
  } else {
    switchTab(state.activeTab || 'step1');
  }
}

function switchAccountTab(tabName) {
  if (tabName === 'settings') {
    switchWorkspace('settings');
    return;
  }
  state.activeAccTab = tabName;
  qsa('[data-acc-tab]').forEach((btn) => {
    const active = btn.dataset.accTab === tabName;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  qsa('.acc-panel').forEach((panel) => {
    panel.classList.toggle('active', panel.id === `acc-panel-${tabName}`);
  });
  loadAccountWorkspaceSummary();
  if (tabName === 'roster') loadRosterAccounts();
  else if (tabName === 'renewals') loadRenewals();
  else if (tabName === 'writeback') loadWritebackStatus();
}

function switchTab(tabName) {
  if (tabName === 'settings') {
    switchWorkspace('settings');
    return;
  }
  if (state.activeWorkspace !== 'monthly') {
    state.activeWorkspace = 'monthly';
    qsa('.workspace-btn').forEach((btn) => {
      const active = btn.dataset.workspace === 'monthly';
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    qsa('.workspace-view').forEach((view) => {
      view.classList.toggle('active', view.id === 'workspace-monthly');
    });
    renderReturnBanner();
  }
  state.activeTab = tabName;
  qsa('#workspace-monthly .subtab-btn').forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  qsa('#workspace-monthly .tab-panel').forEach((panel) => {
    panel.classList.toggle('active', panel.id === `tab-${tabName}`);
  });
  if (tabName === 'step1') loadStep1();
  else if (tabName === 'plan') loadPlanDetail();
  else if (tabName === 'alloc') loadAllocations();
  else if (tabName === 'results') loadResults();
}

function renderStatusMeta() {
  if (!statusMeta) return;
  if (state.running && state.activeTool) {
    statusMeta.textContent = `${state.activeTool} を実行しています。ログと完了件数を確認できます。`;
    return;
  }
  if (state.activeTool) {
    statusMeta.textContent = `前回実行: ${state.activeTool}`;
    return;
  }
  statusMeta.textContent = 'ツールを選択して開始してください。';
}

function setStatus({ text, state: statusState }) {
  state.statusText = text;
  state.statusState = statusState;
  if (statusText) statusText.textContent = text;
  if (headerStatusText) headerStatusText.textContent = statusState === 'running' ? `実行中: ${state.activeTool || text}` : text;
  const colorMap = {
    idle: 'var(--brand)',
    running: 'var(--warning)',
    success: 'var(--success)',
  };
  if (statusDot) statusDot.style.background = colorMap[statusState] || 'var(--brand)';
  renderStatusMeta();
}

function setProgress({ countsText, percent }) {
  if (progressCount) progressCount.textContent = countsText;
  if (progressBar) progressBar.style.width = `${percent}%`;
}

function setRunning({ running, activeTool }) {
  state.running = running;
  state.activeTool = activeTool;
  if (runtimeRunStrip) {
    runtimeRunStrip.classList.toggle('hidden', !running);
  }
  if (headerStatusText) {
    headerStatusText.textContent = running ? `実行中: ${activeTool || 'ツール'}` : '待機中';
  }
  qsa('.tool-btn').forEach((btn) => {
    btn.disabled = running;
    const isTarget = btn.dataset.name === activeTool;
    btn.classList.toggle('active', running && isTarget);
    btn.classList.toggle('recent', !running && isTarget);
  });
  if (stopBtn) stopBtn.disabled = !running;
  if (forceStopBtn) forceStopBtn.disabled = !running;
  renderStatusMeta();
}

function appendLog(text) {
  if (!logLines || !logContainer) return;
  const lines = text.replace(/\r/g, '').split('\n');
  const timeRegex = /^\[(\d{2}:\d{2}:\d{2})\]\s*/;
  const msRegex = /\b\d+(?:\.\d+)?ms\b/g;
  lines.forEach((line, index) => {
    if (!line && index === lines.length - 1) return;
    const lineEl = document.createElement('div');
    lineEl.className = 'log-line';
    if (/(エラー|ERROR|Error|Exception|Traceback)/i.test(line)) lineEl.classList.add('is-error');
    else if (/(完了|成功|終了)/.test(line)) lineEl.classList.add('is-success');
    else if (/(停止|強制停止|⚠)/.test(line)) lineEl.classList.add('is-warn');

    const timeMatch = line.match(timeRegex);
    let rest = line;
    if (timeMatch) {
      const timeSpan = document.createElement('span');
      timeSpan.className = 'log-time';
      timeSpan.textContent = timeMatch[0];
      lineEl.appendChild(timeSpan);
      rest = line.slice(timeMatch[0].length);
    }
    const restHtml = escapeHtml(rest).replace(msRegex, (match) => `<span class="log-accent">${match}</span>`);
    const restSpan = document.createElement('span');
    restSpan.innerHTML = restHtml;
    lineEl.appendChild(restSpan);
    if (!line) {
      lineEl.classList.add('is-muted');
      lineEl.textContent = ' ';
    }
    logLines.appendChild(lineEl);
  });
  logContainer.scrollTop = logContainer.scrollHeight;
}

function clearLog() {
  if (logLines) logLines.innerHTML = '';
}

async function onToolFinished(payload) {
  const filename = payload && payload.filename ? payload.filename : '';
  const returnCode = payload && typeof payload.returnCode === 'number' ? payload.returnCode : 0;
  if (filename === 'tools/申込数取得.py') {
    await loadPlanDetail();
  } else if (filename === 'tools/アカウント期限確認.py') {
    if (returnCode === 0) {
      try {
        await window.pywebview.api.retry_writeback(null);
      } catch (_) {}
    }
    await loadAccountWorkspaceSummary();
    await loadStep1();
    if (state.activeWorkspace === 'accounts') {
      if (state.activeAccTab === 'roster') await loadRosterAccounts();
      else if (state.activeAccTab === 'renewals') await loadRenewals();
      else if (state.activeAccTab === 'writeback') await loadWritebackStatus();
    }
    await loadPlanDetail();
  } else if (filename) {
    await loadResults();
  }
}

window.launcher = {
  setStatus,
  setProgress,
  setRunning,
  appendLog,
  clearLog,
  onToolFinished,
};

async function showAlert(title, message) {
  qs('alert-title').textContent = title;
  qs('alert-message').textContent = message;
  showModal('alert-modal');
  return new Promise((resolve) => {
    const ok = qs('alert-ok');
    ok.onclick = () => {
      hideModal('alert-modal');
      ok.onclick = null;
      resolve();
    };
  });
}

async function showConfirm(title, summary, intro) {
  qs('confirm-title').textContent = title || '確認';
  const introEl = qs('confirm-intro');
  introEl.textContent = intro || '';
  introEl.style.display = intro ? 'block' : 'none';
  const list = qs('confirm-list');
  list.innerHTML = '';
  if (summary && summary.length) {
    summary.forEach((line) => {
      const li = document.createElement('li');
      li.textContent = line;
      list.appendChild(li);
    });
  }
  showModal('confirm-modal');
  return new Promise((resolve) => {
    const ok = qs('confirm-ok');
    const cancel = qs('confirm-cancel');
    const cleanup = () => {
      hideModal('confirm-modal');
      ok.onclick = null;
      cancel.onclick = null;
    };
    ok.onclick = () => {
      cleanup();
      resolve(true);
    };
    cancel.onclick = () => {
      cleanup();
      resolve(false);
    };
  });
}

function showDetailModal(title, rows, actions = []) {
  qs('detail-modal-title').textContent = title;
  const body = qs('detail-modal-body');
  const kvHtml = rows
    .map(
      ([k, v]) =>
        `<div class="detail-k">${escapeHtml(k)}</div><div class="detail-v">${v}</div>`
    )
    .join('');
  body.innerHTML = `<div class="detail-kv-list">${kvHtml}</div>`;
  const footer = qs('detail-modal-actions');
  footer.innerHTML = '';
  actions.forEach((act) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = act.cls || 'btn btn-ghost';
    btn.textContent = act.label;
    btn.onclick = () => {
      hideModal('detail-modal');
      if (act.onClick) act.onClick();
    };
    footer.appendChild(btn);
  });
  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'btn btn-ghost';
  closeBtn.textContent = '閉じる';
  closeBtn.onclick = () => hideModal('detail-modal');
  footer.appendChild(closeBtn);
  showModal('detail-modal');
}

async function showCounts() {
  showModal('counts-modal');
  return new Promise((resolve) => {
    const buttons = qsa('#counts-modal [data-counts]');
    const handler = (event) => {
      const choice = event.currentTarget.dataset.counts;
      buttons.forEach((btn) => btn.removeEventListener('click', handler));
      hideModal('counts-modal');
      resolve(choice === 'cancel' ? null : choice);
    };
    buttons.forEach((btn) => btn.addEventListener('click', handler));
  });
}

function currentRunOptions(extraOptions = {}) {
  return {
    target_ym: state.targetYm,
    alloc_phase: qs('alloc-phase-select') ? qs('alloc-phase-select').value : 'all',
    confirm_win_mode: qs('confirm-win-mode-select') ? qs('confirm-win-mode-select').value : 'capture',
    ...extraOptions,
  };
}

async function handleToolClick(tool, switchToRunTab = false, extraOptions = {}) {
  if (state.running) {
    await showAlert('実行中', '既に実行中です。完了までお待ちください。');
    return;
  }
  let countsMode = null;
  if (tool.requiresCountsMode) {
    countsMode = await showCounts();
    if (!countsMode) return;
  }
  const options = currentRunOptions(extraOptions);
  const prep = await window.pywebview.api.prepare_run(tool.filename, countsMode, options);
  if (!prep.ok) {
    await showAlert(prep.title || 'エラー', prep.message || '実行できませんでした。');
    return;
  }
  const confirmed = await showConfirm('実行確認', prep.summary, '以下の内容で実行しますか？');
  if (!confirmed) return;
  const result = await window.pywebview.api.run_tool(tool.filename, countsMode, options);
  if (!result.ok) {
    await showAlert(result.title || 'エラー', result.message || '実行できませんでした。');
    return;
  }
  if (switchToRunTab) {
    switchTab('run');
  }
}

async function startLimitVerification(userIds = [], scope = 'monthly_step1') {
  const limitTool = state.tools.find((t) => t.filename === 'tools/アカウント期限確認.py');
  if (!limitTool) {
    await showAlert('エラー', '期限確認ツールが見つかりません。');
    return;
  }
  const extra = {};
  if (userIds && userIds.length) {
    extra.target_user_ids = userIds;
  } else if (scope) {
    extra.limit_scope = scope;
  }
  await handleToolClick(limitTool, true, extra);
}

// === WORKSPACE 1 / STEP 1: MONTHLY ACCOUNT VERIFICATION (Matches account-month-light.png) ===
function renderStep1(data) {
  state.step1Data = data;
  const c = data.counts || {};
  const wb = data.writeback_counts || {};
  const rows = data.rows || [];

  const subEl = qs('step1-subtitle');
  if (subEl) {
    subEl.textContent = `${formatYmLabel(data.target_ym)} 利用分　／　名簿全員が対象`;
  }

  const summaryTitle = qs('step1-checked-summary');
  if (summaryTitle) {
    summaryTitle.textContent = `確認済み ${c.checked || 0} / ${c.total_roster || 0}人`;
  }

  const wbBtn = qs('step1-go-writeback-btn');
  if (wbBtn) {
    if ((wb.unresolved || 0) > 0) {
      wbBtn.textContent = `名簿への未反映 ${wb.unresolved}件 →`;
      wbBtn.classList.remove('hidden');
    } else {
      wbBtn.classList.add('hidden');
    }
  }

  const metaEl = qs('step1-roster-meta');
  if (metaEl) {
    const rc = data.roster_config || {};
    const tabTxt = rc.tab_name ? `固定タブ「${rc.tab_name}」` : '固定タブ未設定';
    const loadedTxt = rc.last_loaded_at ? `最終読込 ${formatShortTimestamp(rc.last_loaded_at)}` : '名簿未読込';
    metaEl.textContent = `${tabTxt}　${loadedTxt}`;
  }

  const stageBadge = qs('step1-stage-badge');
  if (stageBadge) {
    const badgeMap = {
      no_roster: { cls: 'ds-badge-warn', text: '名簿未読込' },
      not_started: { cls: 'ds-badge-neutral', text: '今月は未着手' },
      partial: { cls: 'ds-badge-warn', text: '確認途中' },
      zero_available: { cls: 'ds-badge-danger', text: '利用可能 0人' },
      decide_reserve: { cls: 'ds-badge-ok', text: '全員確認済み' },
      ready_for_step2: { cls: 'ds-badge-ok', text: '全員確認済み' },
    };
    const meta = badgeMap[data.stage] || { cls: 'ds-badge-neutral', text: data.stage_label || '' };
    stageBadge.className = `ds-badge ${meta.cls}`;
    stageBadge.textContent = meta.text;
  }

  // Breakdown counts for summary table
  let expiredCount = 0;
  let suspendedCount = 0;
  let loginFailCount = 0;
  let manualExclCount = 0;
  let errorReviewCount = 0;
  rows.forEach((r) => {
    if (r.check_state === 'excluded') {
      const reason = String(r.reason || '');
      if (reason.includes('手動')) manualExclCount += 1;
      else if (reason.includes('ログイン不可')) loginFailCount += 1;
      else if (reason.includes('一時停止') || r.display_penalty) suspendedCount += 1;
      else if (reason.includes('期限切れ')) expiredCount += 1;
    } else if (r.check_state === 'needs_review') {
      errorReviewCount += 1;
    }
  });

  const availParts = [];
  if (c.available > 0) {
    availParts.push('有効期限内・停止なし');
    if (c.reserved_night_accounts > 0 || (data.plan && data.plan.step1_reserve_decided)) {
      availParts.push(`夕方 ${Math.max(0, (c.available || 0) - (c.reserved_night_accounts || 0))}人（${c.evening_votes || 0}票）・夜に温存 ${c.reserved_night_accounts || 0}人（${c.night_reserved_votes || 0}票）`);
    }
  } else {
    availParts.push('なし');
  }

  const exclParts = [];
  if (expiredCount > 0) exclParts.push(`期限切れ${expiredCount}人`);
  if (suspendedCount > 0) exclParts.push(`一時停止中${suspendedCount}人`);
  if (loginFailCount > 0) exclParts.push(`ログイン不可${loginFailCount}人`);
  if (manualExclCount > 0) exclParts.push(`手動除外${manualExclCount}人`);
  const exclText = exclParts.length ? exclParts.join('・') : 'なし';

  const summaryTbody = qs('step1-summary-tbody');
  if (summaryTbody) {
    const provisionalTag =
      data.is_provisional && (c.available || 0) > 0
        ? ' <span class="ds-badge ds-badge-warn" style="margin-left:6px;">暫定</span>'
        : '';
    const reviewRow =
      (c.needs_review || 0) > 0
        ? `<tr>
            <td class="cell-primary">要確認</td>
            <td class="cell-num">${c.needs_review}人</td>
            <td class="cell-subline is-danger" style="margin:0;font-size:var(--text-body);">取得失敗・読取失敗あり（先頭行で再確認してください）</td>
          </tr>`
        : '';
    const unverifiedDetail =
      (c.unverified || 0) > 0
        ? '未確認の人が残っています（有効数には含めていません）'
        : 'なし';

    summaryTbody.innerHTML = `
      <tr>
        <td class="cell-primary">利用可能</td>
        <td class="cell-num">${c.available || 0}人${provisionalTag}</td>
        <td>${escapeHtml(availParts.join('　／　'))}</td>
      </tr>
      <tr>
        <td class="cell-primary">対象外</td>
        <td class="cell-num">${c.excluded || 0}人</td>
        <td>${escapeHtml(exclText)}</td>
      </tr>
      ${reviewRow}
      <tr>
        <td class="cell-primary">未確認</td>
        <td class="cell-num">${c.unverified || 0}人</td>
        <td>${escapeHtml(unverifiedDetail)}</td>
      </tr>
    `;
  }

  const reserveLine = qs('step1-reserve-line');
  const nextHint = qs('step1-next-hint');
  if (reserveLine) {
    if ((c.available || 0) > 0) {
      const evPeople = Math.max(0, (c.available || 0) - (c.reserved_night_accounts || 0));
      reserveLine.textContent = `夕方の対象: ${evPeople}人（${c.evening_votes || 0}票）／ 夜に温存: ${c.reserved_night_accounts || 0}人（${c.night_reserved_votes || 0}票）`;
    } else {
      reserveLine.textContent = '';
    }
  }
  if (nextHint) {
    if (data.stage === 'partial') {
      nextHint.textContent = `残り ${c.pending_recheck || 0}人を確認すると②の本数が確定します。`;
    } else if (data.stage === 'zero_available') {
      nextHint.textContent = '利用できる名義がありません。「名簿一覧へ」から期限や停止状況を確認してください。';
    } else if (data.stage === 'no_roster') {
      nextHint.textContent = 'まず「名簿一覧へ」から固定名簿を読み込んでください。';
    } else {
      nextHint.textContent = '';
    }
  }

  const primaryBtn = qs('step1-primary-btn');
  if (primaryBtn && data.next_action) {
    if (data.stage === 'decide_reserve' || data.stage === 'ready_for_step2') {
      primaryBtn.textContent = '② コート・票数の決定へ';
      primaryBtn.dataset.step1Action = data.stage === 'decide_reserve' ? 'confirm_reserve' : 'go_step2';
    } else if (data.stage === 'partial') {
      primaryBtn.textContent = `残り ${c.pending_recheck || 0}人を確認`;
      primaryBtn.dataset.step1Action = 'verify_remaining';
    } else if (data.stage === 'zero_available') {
      primaryBtn.textContent = '名簿・更新依頼を確認';
      primaryBtn.dataset.step1Action = 'open_renewals';
    } else {
      primaryBtn.textContent = data.next_action.label || '全員の状況を確認';
      primaryBtn.dataset.step1Action = data.next_action.action || 'verify_all';
    }
  }

  // Decide whether to expand the target list cleanly
  const hasPendingOrZero = (c.pending_recheck || 0) > 0 || (c.available || 0) === 0;
  const openList = state.step1ListOpen === null ? hasPendingOrZero : state.step1ListOpen;
  const membersCard = qs('step1-members-card');
  const toggleBtn = qs('step1-toggle-list-btn');
  if (membersCard) {
    membersCard.classList.toggle('hidden', !openList);
  }
  if (toggleBtn) {
    toggleBtn.textContent = openList ? '対象者一覧を閉じる' : `対象者一覧を開く（${rows.length}人）`;
  }

  renderStep1Rows();
}

function renderStep1Rows() {
  const data = state.step1Data;
  const tbody = qs('step1-members-tbody');
  if (!tbody || !data) return;

  const query = (qs('step1-search-input')?.value || '').trim().toLowerCase();
  const filter = state.step1Filter || 'all';
  const rows = (data.rows || []).filter((r) => {
    if (filter === 'pending' && !['unverified', 'needs_review'].includes(r.check_state)) return false;
    if (filter === 'available' && r.check_state !== 'available') return false;
    if (filter === 'excluded' && r.check_state !== 'excluded') return false;
    if (!query) return true;
    return [r.owner_name, r.user_id, r.referrer, r.reason, r.display_penalty].some((v) =>
      String(v || '').toLowerCase().includes(query)
    );
  });

  if (!rows.length) {
    const emptyMsg =
      (data.rows || []).length === 0
        ? '名簿がありません。「名簿一覧へ」から固定名簿を読み込んでください。'
        : '条件に一致するアカウントがありません。';
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-secondary);padding:24px;">${emptyMsg}</td></tr>`;
    updateStep1SelectedUi();
    return;
  }

  const stateBadge = (st) => {
    if (st === 'available') return '<span class="ds-badge ds-badge-ok">利用可能</span>';
    if (st === 'excluded') return '<span class="ds-badge ds-badge-neutral">対象外</span>';
    if (st === 'needs_review') return '<span class="ds-badge ds-badge-danger">要確認</span>';
    return '<span class="ds-badge ds-badge-warn">未確認</span>';
  };

  tbody.innerHTML = rows
    .map((r) => {
      const checked = state.step1Selected.has(r.user_id) ? 'checked' : '';
      const expText = r.display_expiry || '-';
      const expSub = r.expiry_is_previous
        ? '(前月参照)'
        : r.days_remaining !== null && r.days_remaining !== undefined
          ? r.days_remaining < 0
            ? `${Math.abs(r.days_remaining)}日超過`
            : `あと${r.days_remaining}日`
          : '';
      const penLine = r.display_penalty
        ? `<div class="cell-subline is-danger">${escapeHtml(r.display_penalty)}${r.penalty_is_previous ? ' (前月)' : ''}</div>`
        : '';
      const checkedTime = r.checked_at
        ? formatShortTimestamp(r.checked_at)
        : r.account_last_checked_at
          ? `前月 ${formatShortTimestamp(r.account_last_checked_at)}`
          : '未確認';
      const manualExcl = Boolean(r.manual_excluded);

      return `<tr data-user-id="${escapeHtml(r.user_id)}" class="${checked ? 'is-selected-row' : ''}">
        <td><input type="checkbox" class="step1-row-check" ${checked} aria-label="${escapeHtml(r.owner_name || r.user_id)} を選択" /></td>
        <td>
          <div class="cell-primary">${escapeHtml(r.owner_name || '(名義未設定)')}</div>
          <div class="cell-subline cell-mono">${escapeHtml(r.user_id)}${r.referrer ? ` ／ ${escapeHtml(r.referrer)}` : ''}</div>
        </td>
        <td>${stateBadge(r.check_state)}</td>
        <td>
          <div class="cell-num">${escapeHtml(expText)} ${expSub ? `<span class="muted-text">${escapeHtml(expSub)}</span>` : ''}</div>
          ${penLine}
        </td>
        <td class="cell-wrap">
          <div>${escapeHtml(r.reason || '-')}</div>
          <div class="cell-subline cell-num">${escapeHtml(checkedTime)}</div>
        </td>
        <td>
          <label class="row-left">
            <input type="checkbox" class="step1-reserve-check" ${r.reserve_for_night ? 'checked' : ''} />
            <span>温存</span>
          </label>
        </td>
        <td>
          <div class="toolbar-actions">
            <button type="button" class="btn btn-ghost btn-sm step1-recheck-btn">再確認</button>
            <button type="button" class="btn btn-ghost btn-sm step1-excl-btn">${manualExcl ? '復帰' : '手動除外'}</button>
          </div>
        </td>
      </tr>`;
    })
    .join('');

  tbody.querySelectorAll('tr[data-user-id]').forEach((tr) => {
    const uid = tr.dataset.userId;
    const rowObj = (state.step1Data.rows || []).find((x) => x.user_id === uid);
    tr.querySelector('.step1-row-check').addEventListener('change', (e) => {
      if (e.target.checked) state.step1Selected.add(uid);
      else state.step1Selected.delete(uid);
      tr.classList.toggle('is-selected-row', e.target.checked);
      updateStep1SelectedUi();
    });
    tr.querySelector('.step1-reserve-check').addEventListener('change', async (e) => {
      await window.pywebview.api.update_monthly_step1_account(state.targetYm, uid, {
        reserve_for_night: e.target.checked,
      });
      await loadStep1();
    });
    tr.querySelector('.step1-recheck-btn').addEventListener('click', () => {
      startLimitVerification([uid], '');
    });
    tr.querySelector('.step1-excl-btn').addEventListener('click', async () => {
      const nextExcl = !Boolean(rowObj && rowObj.manual_excluded);
      await window.pywebview.api.update_monthly_step1_account(state.targetYm, uid, {
        manual_excluded: nextExcl,
      });
      await loadStep1();
    });
  });

  updateStep1SelectedUi();
}

function updateStep1SelectedUi() {
  const bar = qs('step1-selection-bar');
  const cntEl = qs('step1-selection-count');
  const count = state.step1Selected.size;
  if (bar && cntEl) {
    bar.classList.toggle('hidden', count === 0);
    cntEl.textContent = `${count}人選択中`;
  }
}

async function loadStep1() {
  const res = await window.pywebview.api.get_monthly_step1(state.targetYm);
  if (res && res.ok) renderStep1(res);
}

// === WORKSPACE 2: ACCOUNT MANAGEMENT ===
function renderAccountWorkspaceSummary(summary) {
  if (!summary || !summary.ok) return;
  const rc = summary.roster_config || {};
  const wb = summary.writeback_counts || {};

  const subline = qs('roster-meta-subline');
  if (subline) {
    const tabTxt = rc.tab_name ? `固定タブ「${rc.tab_name}」` : '固定タブ未設定';
    const loadedTxt = rc.last_loaded_at ? `最終読込 ${formatShortTimestamp(rc.last_loaded_at)}` : '未読込';
    subline.textContent = `${tabTxt}　${loadedTxt}`;
  }

  const rosterCount = qs('roster-tab-count');
  if (rosterCount) {
    rosterCount.textContent = String(summary.in_roster_count || 0);
  }

  const renBadge = qs('renewals-tab-badge');
  const renTotal = Number(summary.renewal_total_count || 0);
  if (renBadge) {
    renBadge.textContent = String(renTotal);
    renBadge.classList.toggle('hidden', renTotal === 0);
  }

  const wbBadge = qs('writeback-tab-badge');
  const wbUnres = Number(wb.unresolved || 0);
  if (wbBadge) {
    wbBadge.textContent = String(wbUnres);
    wbBadge.classList.toggle('hidden', wbUnres === 0);
  }
}

async function loadAccountWorkspaceSummary() {
  const res = await window.pywebview.api.get_account_workspace_summary(state.targetYm);
  if (res && res.ok) renderAccountWorkspaceSummary(res);
}

// Subtab 1: 名簿一覧 (Matches account-list-light.png)
function renderRosterAccounts() {
  const accounts = state.rosterAccounts || [];
  const issues = state.rosterIssues || [];
  const issuesBox = qs('roster-issues-box');
  if (issuesBox) {
    if (issues.length) {
      const lines = issues.slice(0, 4).map((i) => `・${i.detail}`);
      if (issues.length > 4) lines.push(`…ほか ${issues.length - 4}件`);
      issuesBox.textContent = `名簿上の要確認（${issues.length}件）: ${lines.join(' ／ ')} — 固定名簿シートの会員番号を確認のうえ再読込してください。`;
      issuesBox.classList.remove('hidden');
    } else {
      issuesBox.classList.add('hidden');
    }
  }

  const inRosterCount = accounts.filter((a) => a.in_roster).length;
  const countNumEl = qs('roster-count-num');
  if (countNumEl) countNumEl.textContent = String(inRosterCount);

  const query = (qs('roster-search-input')?.value || '').trim().toLowerCase();
  const filter = state.rosterFilter || 'all';
  const filtered = accounts.filter((a) => {
    if (filter === 'all' && !a.in_roster) return false;
    if (filter === 'review' && !a.needs_review) return false;
    if (filter === 'due_soon' && !(a.in_roster && a.renewal_category === 'due_soon')) return false;
    if (filter === 'expired' && !(a.in_roster && a.renewal_category === 'expired')) return false;
    if (filter === 'suspended' && !(a.in_roster && a.is_suspended)) return false;
    if (filter === 'removed' && a.in_roster) return false;
    if (!query) return true;
    return [a.owner_name, a.user_id, a.referrer, a.penalty_status].some((v) =>
      String(v || '').toLowerCase().includes(query)
    );
  });

  const tbody = qs('roster-accounts-tbody');
  if (!tbody) return;
  if (!filtered.length) {
    const emptyMsg =
      accounts.length === 0
        ? 'まだ名簿が読み込まれていません。右上の「名簿を読み込む」から固定タブを取り込んでください。'
        : '条件に一致するアカウントがありません。';
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-secondary);padding:24px;">${emptyMsg}</td></tr>`;
    updateRosterSelectedUi();
    return;
  }

  tbody.innerHTML = filtered
    .map((a) => {
      const checked = state.rosterSelected.has(a.user_id) ? 'checked' : '';
      let expSub = '';
      let expSubCls = 'cell-subline';
      if (a.renewal_category === 'expired') {
        expSub = '期限切れ';
        expSubCls = 'cell-subline is-danger';
      } else if (a.renewal_category === 'due_soon') {
        expSub = a.renewal_label;
      } else if (a.renewal_category === 'unknown') {
        expSub = '期限不明';
        expSubCls = 'cell-subline is-warn';
      } else if (a.days_remaining !== null) {
        expSub = a.renewal_label;
      }

      let penHtml = 'なし';
      if (a.penalty_status) {
        if (a.is_suspended) {
          const period = a.penalty_status.replace(/^一時停止期間中[：:]?\s*/, '').replace(/～/g, '〜');
          penHtml = `<span class="ds-badge ds-badge-warn">一時停止中</span>${period ? `<div class="cell-subline cell-num">${escapeHtml(period)}</div>` : ''}`;
        } else {
          penHtml = escapeHtml(a.penalty_status);
        }
      }

      const refHtml = a.referrer
        ? escapeHtml(a.referrer)
        : '<span class="ds-badge ds-badge-warn">未登録</span>';

      let reqHtml = '—';
      if (a.request_status === 'requested') {
        reqHtml = '<span class="ds-badge ds-badge-ok">依頼済み</span>';
      } else if (a.renewal_category === 'due_soon' || a.renewal_category === 'expired') {
        reqHtml = '<span class="ds-badge ds-badge-warn">未依頼</span>';
      }
      const reviewNote =
        a.needs_review && a.review_reasons && a.review_reasons.length
          ? `<div class="cell-subline is-warn">${escapeHtml(a.review_reasons[0])}</div>`
          : '';

      return `<tr data-user-id="${escapeHtml(a.user_id)}" class="${checked ? 'is-selected-row' : ''}">
        <td><input type="checkbox" class="roster-row-check" ${checked} aria-label="${escapeHtml(a.owner_name || r_uid(a))} を選択" /></td>
        <td>
          <div class="cell-primary">${escapeHtml(a.owner_name || '-')}</div>
        </td>
        <td class="cell-mono">${escapeHtml(a.user_id)}</td>
        <td>
          <div class="cell-num">${escapeHtml(a.expiry_date || '-')}</div>
          ${expSub ? `<div class="${expSubCls} cell-num">${escapeHtml(expSub)}</div>` : ''}
        </td>
        <td>${penHtml}</td>
        <td>${refHtml}</td>
        <td>${reqHtml}${reviewNote}</td>
      </tr>`;
    })
    .join('');

  tbody.querySelectorAll('tr[data-user-id]').forEach((tr) => {
    const uid = tr.dataset.userId;
    const cb = tr.querySelector('.roster-row-check');
    cb.addEventListener('change', (e) => {
      if (e.target.checked) state.rosterSelected.add(uid);
      else state.rosterSelected.delete(uid);
      tr.classList.toggle('is-selected-row', e.target.checked);
      updateRosterSelectedUi();
    });
  });

  updateRosterSelectedUi();
}

function r_uid(a) {
  return (a && a.user_id) || '';
}

function updateRosterSelectedUi() {
  const bar = qs('roster-selection-bar');
  const cntEl = qs('roster-selection-count');
  const count = state.rosterSelected.size;
  if (bar && cntEl) {
    bar.classList.toggle('hidden', count === 0);
    cntEl.textContent = `${count}人選択中`;
  }
}

async function loadRosterAccounts() {
  const res = await window.pywebview.api.list_roster_accounts();
  if (res && res.ok) {
    state.rosterAccounts = res.accounts || [];
    state.rosterIssues = res.issues || [];
    renderRosterAccounts();
  }
}

// Subtab 2: 更新依頼 (Exact Baseline matching account-due-light.png)
function renderRenewals(data) {
  state.renewalData = data;
  const c = data.counts || {};

  const metaEl = qs('renewals-date-meta');
  if (metaEl) {
    const dateLabel = data.today ? `${formatShortDate(data.today)}現在` : '';
    metaEl.textContent = `${dateLabel}　有効期限まで14日以内・期限切れ`;
  }
  const unreqBadge = qs('renewals-unreq-badge');
  const reqBadge = qs('renewals-req-badge');
  if (unreqBadge) unreqBadge.textContent = `未依頼 ${c.unrequested || 0}人`;
  if (reqBadge) reqBadge.textContent = `依頼済み ${c.requested || 0}人`;

  const container = qs('renewal-groups-container');
  if (container) {
    const groups = data.groups || [];
    if (!groups.length) {
      container.innerHTML = `
        <div class="ledger-card card-pad" style="text-align:center;color:var(--text-secondary);">
          現在、有効期限まで14日以内または期限切れのアカウントはありません。
        </div>`;
    } else {
      container.innerHTML = groups
        .map((grp) => {
          const groupTitle = grp.is_unregistered
            ? '<div class="ledger-card-title">紹介者未登録</div>'
            : `<div class="ledger-card-title">${escapeHtml(grp.referrer_name)}</div>`;

          const rowsHtml = grp.members
            .map((m) => {
              const nameNotes = [];
              if (m.duplicate_owner_name_caution) {
                nameNotes.push(`<div class="cell-subline cell-mono">会員番号 ${escapeHtml(m.user_id)}（同名あり）</div>`);
              }
              if (m.is_suspended) {
                nameNotes.push(`<div class="cell-subline is-danger">一時停止中（${escapeHtml(m.penalty_status)}）</div>`);
              }

              const expSub = m.category === 'expired' ? '期限切れ' : m.category_label;
              const expSubCls = m.category === 'expired' ? 'cell-subline is-danger' : 'cell-subline';

              const reqBadgeHtml =
                m.request_status === 'requested'
                  ? '<span class="ds-badge ds-badge-ok">依頼済み</span>'
                  : '<span class="ds-badge ds-badge-warn">未依頼</span>';

              const opsHtml =
                m.request_status === 'requested'
                  ? `<div class="toolbar-actions">
                      <button type="button" class="btn btn-ghost btn-sm ren-recheck-btn">再確認</button>
                      <button type="button" class="btn btn-ghost btn-sm ren-cancel-btn">記録を戻す</button>
                      <button type="button" class="link-inline ren-detail-btn" style="margin-left:4px;">詳細</button>
                    </div>`
                  : `<div class="toolbar-actions">
                      <button type="button" class="btn btn-primary btn-sm ren-mark-btn">依頼済みにする</button>
                      <button type="button" class="link-inline ren-detail-btn" style="margin-left:4px;">詳細</button>
                    </div>`;

              return `<tr data-user-id="${escapeHtml(m.user_id)}" data-expiry="${escapeHtml(m.expiry_date)}">
                <td>
                  <div class="cell-primary">${escapeHtml(m.owner_name || '-')}</div>
                  ${nameNotes.join('')}
                </td>
                <td>
                  <div class="cell-num">${escapeHtml(m.expiry_date)}</div>
                  <div class="${expSubCls} cell-num">${escapeHtml(expSub)}</div>
                </td>
                <td>${reqBadgeHtml}</td>
                <td>${opsHtml}</td>
              </tr>`;
            })
            .join('');

          return `<section class="ledger-card">
            <div class="ledger-card-header referral-header">
              <div>
                ${groupTitle}
                <div class="ledger-card-sub">紹介者　／　対象 ${grp.members.length}人</div>
              </div>
            </div>
            <div class="table-wrap-clean">
              <table class="ledger-table">
                <thead>
                  <tr>
                    <th>名前</th>
                    <th>有効期限</th>
                    <th>依頼状況</th>
                    <th style="width: 240px;">操作</th>
                  </tr>
                </thead>
                <tbody>${rowsHtml}</tbody>
              </table>
            </div>
          </section>`;
        })
        .join('');

      container.querySelectorAll('tr[data-user-id]').forEach((tr) => {
        const uid = tr.dataset.userId;
        const exp = tr.dataset.expiry;
        const memberObj = groups.flatMap((g) => g.members).find((x) => x.user_id === uid);
        const markBtn = tr.querySelector('.ren-mark-btn');
        if (markBtn) {
          markBtn.addEventListener('click', async () => {
            await window.pywebview.api.mark_renewal_requested(uid, exp, '');
            await loadRenewals();
            await loadAccountWorkspaceSummary();
          });
        }
        const cancelBtn = tr.querySelector('.ren-cancel-btn');
        if (cancelBtn) {
          cancelBtn.addEventListener('click', async () => {
            await window.pywebview.api.cancel_renewal_request(uid, exp);
            await loadRenewals();
            await loadAccountWorkspaceSummary();
          });
        }
        const recheckBtn = tr.querySelector('.ren-recheck-btn');
        if (recheckBtn) {
          recheckBtn.addEventListener('click', () => startLimitVerification([uid], ''));
        }
        const detailBtn = tr.querySelector('.ren-detail-btn');
        if (detailBtn && memberObj) {
          detailBtn.addEventListener('click', () => {
            showDetailModal(
              `${memberObj.owner_name || uid} の更新依頼詳細`,
              [
                ['会員番号', `<span class="cell-mono">${escapeHtml(memberObj.user_id)}</span>`],
                ['紹介者', escapeHtml(memberObj.referrer || '未登録')],
                ['有効期限', `${escapeHtml(memberObj.expiry_date)}（${escapeHtml(memberObj.category_label)}）`],
                ['ペナルティ', escapeHtml(memberObj.penalty_status || 'なし')],
                ['依頼状況', memberObj.request_status === 'requested' ? `依頼済み（${escapeHtml(memberObj.requested_at || '-')}）` : '未依頼'],
                ['最終確認', escapeHtml(memberObj.last_checked_at || '未確認')],
              ],
              [
                {
                  label: 'この人を再確認',
                  cls: 'btn btn-primary btn-sm',
                  onClick: () => startLimitVerification([uid], ''),
                },
              ]
            );
          });
        }
      });
    }
  }

  const unkSec = qs('renewal-unknown-section');
  const unkBody = qs('renewal-unknown-tbody');
  const unk = data.unknown_items || [];
  if (unkSec && unkBody) {
    if (!unk.length) {
      unkSec.classList.add('hidden');
    } else {
      unkSec.classList.remove('hidden');
      unkBody.innerHTML = unk
        .map(
          (u) => `<tr data-user-id="${escapeHtml(u.user_id)}">
            <td class="cell-primary">${escapeHtml(u.owner_name || '-')}</td>
            <td class="cell-mono">${escapeHtml(u.user_id)}</td>
            <td>${escapeHtml(u.referrer || '未登録')}</td>
            <td>${u.penalty_status ? `<span class="ds-badge ds-badge-danger">${escapeHtml(u.penalty_status)}</span>` : 'なし'}</td>
            <td class="cell-num">${escapeHtml(u.last_checked_at || '未確認')}</td>
            <td><button type="button" class="btn btn-ghost btn-sm unk-recheck-btn">再確認</button></td>
          </tr>`
        )
        .join('');
      unkBody.querySelectorAll('tr[data-user-id]').forEach((tr) => {
        const uid = tr.dataset.userId;
        tr.querySelector('.unk-recheck-btn').addEventListener('click', () => startLimitVerification([uid], ''));
      });
    }
  }
}

async function loadRenewals() {
  const res = await window.pywebview.api.get_renewal_dashboard();
  if (res && res.ok) renderRenewals(res);
}

// Subtab 3: 反映状況
function renderWritebackStatus(data) {
  state.writebackData = data;
  const items = data.items || [];
  const unresolved = items.filter((i) => i.status !== 'synced');
  const history = items.filter((i) => i.status === 'synced');

  const unresCountEl = qs('wb-unresolved-count');
  if (unresCountEl) unresCountEl.textContent = String(unresolved.length);

  const histSummaryEl = qs('wb-history-summary');
  if (histSummaryEl) histSummaryEl.textContent = `反映済み・履歴を表示（${history.length}件）`;

  const statusMetaMap = {
    synced: { cls: 'ds-badge-ok', label: '反映済み' },
    pending: { cls: 'ds-badge-info', label: '反映待ち' },
    permission_denied: { cls: 'ds-badge-warn', label: '権限不足（反映待ち）' },
    conflict: { cls: 'ds-badge-danger', label: '競合保留' },
    uncertain: { cls: 'ds-badge-warn', label: '結果不明' },
    failed: { cls: 'ds-badge-danger', label: '失敗' },
  };

  const pendingBody = qs('writeback-pending-tbody');
  if (pendingBody) {
    if (!unresolved.length) {
      pendingBody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:var(--text-secondary);padding:20px;">未反映の項目はありません。</td></tr>';
    } else {
      pendingBody.innerHTML = unresolved
        .map((item) => {
          const meta = statusMetaMap[item.status] || { cls: 'ds-badge-neutral', label: item.status };
          const fieldLabel = item.field_name === 'expiry_date' ? '有効期限' : 'ペナルティ';
          return `<tr data-wb-id="${item.id}">
            <td>
              <div class="cell-primary">${escapeHtml(item.owner_name || '-')}</div>
              <div class="cell-subline cell-mono">${escapeHtml(item.user_id)} ／ ${escapeHtml(formatShortTimestamp(item.source_checked_at))}</div>
            </td>
            <td class="cell-wrap">
              <div><span class="ds-badge ds-badge-neutral">${fieldLabel}</span></div>
              <div class="cell-subline cell-num">${escapeHtml(item.old_sheet_value || '空欄')} → <strong>${escapeHtml(item.new_value)}</strong></div>
            </td>
            <td><span class="ds-badge ${meta.cls}">${meta.label}</span></td>
            <td class="cell-wrap">${item.target_cell ? `<strong class="cell-mono">${escapeHtml(item.target_cell)}</strong> ` : ''}${escapeHtml(item.detail || '')}</td>
            <td><button type="button" class="btn btn-ghost btn-sm wb-detail-btn">内容を確認</button></td>
          </tr>`;
        })
        .join('');

      pendingBody.querySelectorAll('.wb-detail-btn').forEach((btn) => {
        const id = Number(btn.closest('tr').dataset.wbId);
        const item = unresolved.find((x) => x.id === id);
        if (!item) return;
        btn.addEventListener('click', () => {
          showDetailModal('名簿反映の確認', [
            ['名義', `${escapeHtml(item.owner_name || '-')} (${escapeHtml(item.user_id)})`],
            ['項目', item.field_name === 'expiry_date' ? '有効期限' : 'ペナルティ'],
            ['読込時のシート値', escapeHtml(item.old_sheet_value || '空欄')],
            ['サイトで確認した値', `<strong>${escapeHtml(item.new_value)}</strong>`],
            ['対象セル', escapeHtml(item.target_cell || '未照合')],
            ['状態と理由', escapeHtml(item.detail || '')],
            ['対応案内', '名簿を修正した場合は「名簿を再読込」、権限付与やシート整理後は「書き込みを再試行」を実行してください（サイト再確認は不要です）。'],
          ]);
        });
      });
    }
  }

  const histBody = qs('writeback-history-tbody');
  if (histBody) {
    if (!history.length) {
      histBody.innerHTML = '<tr><td colspan="4" style="text-align:center;color:var(--text-secondary);padding:18px;">反映済みの履歴はまだありません。</td></tr>';
    } else {
      histBody.innerHTML = history
        .map((item) => {
          const fieldLabel = item.field_name === 'expiry_date' ? '有効期限' : 'ペナルティ';
          return `<tr>
            <td>
              <div class="cell-primary">${escapeHtml(item.owner_name || '-')}</div>
              <div class="cell-subline cell-mono">${escapeHtml(item.user_id)} ／ ${escapeHtml(formatShortTimestamp(item.source_checked_at))}</div>
            </td>
            <td class="cell-wrap">
              <span>${fieldLabel}: </span>
              <span class="cell-num">${escapeHtml(item.old_sheet_value || '空欄')} → <strong>${escapeHtml(item.new_value)}</strong></span>
            </td>
            <td><span class="ds-badge ds-badge-ok">反映済み</span></td>
            <td class="cell-wrap">${item.target_cell ? `<strong class="cell-mono">${escapeHtml(item.target_cell)}</strong> ` : ''}${escapeHtml(item.detail || '')}</td>
          </tr>`;
        })
        .join('');
    }
  }
}

async function loadWritebackStatus() {
  const res = await window.pywebview.api.list_writeback_status();
  if (res && res.ok) renderWritebackStatus(res);
}

async function openFixedRosterModal() {
  const summary = await window.pywebview.api.get_account_workspace_summary(state.targetYm);
  const rc = (summary && summary.roster_config) || {};
  qs('fixed-roster-url').value = rc.spreadsheet_id || '';
  const tabSel = qs('fixed-roster-tab-select');
  tabSel.innerHTML = rc.tab_name
    ? `<option value="${escapeHtml(rc.tab_name)}">${escapeHtml(rc.tab_name)}</option>`
    : '<option value="">「タブ一覧を取得」を押してください</option>';
  qs('fixed-roster-preview').textContent = '';
  showModal('fixed-roster-modal');
}

// === WORKSPACE 1 / STEP 2: COURT & VOTE PLANNING (Matches plan-add-light.png & COURT_PLANNING.md) ===
function renderStep2(data) {
  const activeEl = document.activeElement;
  const focusKey = activeEl && activeEl.dataset ? activeEl.dataset.slotFocusKey || '' : '';
  const focusSelStart = focusKey && typeof activeEl.selectionStart === 'number' ? activeEl.selectionStart : null;

  state.step2Data = data;
  const s1 = data.step1_summary || {};
  const sum = data.summary || {};
  const val = data.handoff_validation || {};
  const plan = data.plan || {};

  // Subline
  const subEl = qs('step2-subtitle');
  if (subEl) {
    const provText = s1.is_provisional ? '（暫定）' : '';
    subEl.innerHTML = `${escapeHtml(formatYmLabel(data.target_ym))} 利用分${provText}　／　夕方 <strong class="tabular-nums">${s1.evening_accounts || 0}人</strong>・夜に温存 <strong class="tabular-nums">${s1.reserved_night_accounts || 0}人</strong>　<button type="button" id="step2-goto-step1-btn" class="link-inline">①で温存を変更</button>`;
    const gotoBtn = qs('step2-goto-step1-btn');
    if (gotoBtn) gotoBtn.addEventListener('click', () => switchTab('step1'));
  }

  // Summary strip
  const metricsEl = qs('step2-summary-metrics');
  if (metricsEl) {
    metricsEl.innerHTML = `
      <span>夕方の上限 <strong class="tabular-nums">${sum.evening_capacity || 0}票</strong></span>
      <span>計画済み <strong class="tabular-nums">${sum.planned_evening_votes || 0}票</strong></span>
      <span>夜に温存 <strong class="tabular-nums">${sum.night_reserved_votes || 0}票</strong></span>
    `;
  }
  const remBadge = qs('step2-remaining-badge');
  if (remBadge) {
    if ((sum.month_deficit || 0) > 0) {
      remBadge.className = 'ds-badge ds-badge-danger';
      remBadge.textContent = `${sum.month_deficit}票不足`;
    } else {
      remBadge.className = 'ds-badge ds-badge-ok';
      remBadge.textContent = `残り ${sum.month_remaining || 0}票`;
    }
  }

  // Alerts strip (same-time conflicts, provisional Step 1, Step 1 change after handoff, locked allocation impacts)
  const alertsEl = qs('step2-alerts-area');
  if (alertsEl) {
    const msgs = [];
    if (s1.is_provisional) {
      msgs.push({
        cls: 'ds-callout-warn',
        text: `①に未確認・要確認が ${s1.pending_recheck || 0}人 残っているため、現在の人数（夕方 ${sum.evening_capacity || 0}票）は暫定です。全員確認が完了するまで③への確定は保留されます。`,
      });
    }
    (sum.time_slot_conflicts || []).forEach((conf) => {
      msgs.push({
        cls: 'ds-callout-danger',
        text: `同時刻の人数の上限超過: ${conf.date_label} ${conf.slot_label} の計画合計 ${conf.planned_votes}票（${conf.parks.join(' / ')}）が夕方の対象者 ${conf.limit_accounts}人 を ${conf.deficit}票 超えています。同じ公園への合算や票数の見直しを行ってください。`,
      });
    });
    if (val.step1_changed_since_handoff) {
      msgs.push({
        cls: 'ds-callout-warn',
        text: '前回の③への引き継ぎ後、①の利用可能者または夜の温存対象が変更されました。計画票数と「③に渡す内容を確認」を再確認してください。',
      });
    }
    (val.locked_impacts || []).forEach((imp) => {
      msgs.push({ cls: 'ds-callout-warn', text: `固定割り振りへの影響: ${imp}` });
    });
    if (msgs.length) {
      alertsEl.innerHTML = msgs
        .map((m) => `<div class="ds-callout ${m.cls}"><span>${escapeHtml(m.text)}</span></div>`)
        .join('');
      alertsEl.classList.remove('hidden');
    } else {
      alertsEl.innerHTML = '';
      alertsEl.classList.add('hidden');
    }
  }

  // Legend & Fetch settings
  const legendEl = qs('step2-legend-text');
  if (legendEl) {
    const parkMetaTxt = (data.parks || []).map((p) => `${p.name}${p.total_courts}面`).join('・');
    legendEl.textContent = `他団体票 → 推奨票　｜　${parkMetaTxt}・上乗せ ${plan.extra_votes_buffer || 0}票`;
  }
  const extraInput = qs('plan-extra-buffer');
  if (extraInput) extraInput.value = plan.extra_votes_buffer || 0;
  const uidInput = qs('plan-counts-uid');
  if (uidInput) uidInput.value = plan.counts_login_user_id || '';
  const pwInput = qs('plan-counts-pw');
  if (pwInput) pwInput.value = plan.counts_login_password || '';

  // Update inline panels visibility & options
  renderStep2InlinePanels(data);

  // Event cards
  const eventsContainer = qs('step2-events-container');
  const events = data.events || [];
  if (eventsContainer) {
    if (!events.length) {
      eventsContainer.innerHTML = `
        <div class="ledger-card card-pad" style="text-align:center;color:var(--text-secondary);">
          練習日がまだありません。右上の「水・金を一括追加」または「+ 他の練習日を追加」から登録してください。
        </div>`;
    } else {
      const parks = data.parks || [];
      eventsContainer.innerHTML = events
        .map((ev) => {
          const headerPark = ev.selected_park_code ? escapeHtml(ev.park_name) : '<span style="color:var(--warning);">公園未選択</span>';
          const mergeTag = ev.is_merged
            ? `<span class="ds-badge ds-badge-info" style="margin-left:6px;">同日・${escapeHtml(ev.park_name)}で合算</span>`
            : '';
          const thParks = parks
            .map((p) => {
              const selCls = ev.selected_park_code === p.code ? ' is-selected' : '';
              return `<th><button type="button" class="park-choice-btn${selCls}" data-park-code="${escapeHtml(p.code)}" title="${escapeHtml(p.name)}（${p.total_courts}面）を選択">${escapeHtml(p.name)}</button></th>`;
            })
            .join('');

          const rowsHtml = ['5', '6']
            .map((srStr) => {
              const slot = ev.slots[srStr];
              const evDesired = Number(slot.event_desired_courts || 0);
              const effDesired = Number(slot.effective_desired_courts || 0);
              const courtOpts = Array.from({ length: 9 }, (_, n) => {
                const label = n === 0 ? '0面' : `${n}面`;
                return `<option value="${n}" ${evDesired === n ? 'selected' : ''}>${label}</option>`;
              }).join('');

              const parkCells = parks
                .map((p) => {
                  const cmp = slot.comparisons[p.code];
                  const selCls = ev.selected_park_code === p.code ? ' is-selected' : '';
                  let cellContent = '';
                  if (!cmp || effDesired === 0) {
                    cellContent = '<span class="muted-text">利用なし</span>';
                  } else if (cmp.status === 'ok') {
                    cellContent = `<span class="park-metric-pill${selCls}"><span>${cmp.other_votes}票 →</span><strong>${cmp.recommended_votes}票</strong></span>`;
                  } else if (cmp.status === 'unavailable') {
                    const prevNote =
                      cmp.prev_total_count !== null && cmp.prev_total_count !== undefined
                        ? `<div class="cell-subline">参考 ${cmp.prev_total_count}票 (${formatShortTimestamp(cmp.prev_fetched_at)})</div>`
                        : '';
                    cellContent = `<span class="park-metric-pill${selCls}" title="${escapeHtml(cmp.reason)}">—</span>${prevNote}`;
                  } else {
                    cellContent = `<span class="park-metric-pill${selCls}" title="${escapeHtml(cmp.reason)}"><span class="ds-badge ds-badge-warn">${escapeHtml(cmp.label)}</span></span>`;
                  }
                  return `<td>${cellContent}</td>`;
                })
                .join('');

              let voteCellHtml = '';
              if (!ev.selected_park_code) {
                voteCellHtml = '<span class="muted-text">公園を選択</span>';
              } else if (effDesired === 0) {
                voteCellHtml = '<span class="muted-text">利用なし</span>';
              } else if (slot.is_merged && !slot.is_merge_primary) {
                voteCellHtml = `<span class="muted-text">上段の${escapeHtml(ev.park_name)}と合算（計${effDesired}面）</span>`;
              } else {
                const slotFocusKey = `${ev.play_date}|${ev.selected_park_code}|${srStr}`;
                const valStr = slot.planned_votes === null || slot.planned_votes === undefined ? '' : String(slot.planned_votes);
                const statusHints = [];
                if (slot.is_merged) {
                  const bd = (slot.merge_breakdown || []).map((b) => `${b.event_type}${b.desired_courts}面`).join('+');
                  statusHints.push(`<div class="cell-subline">合算 ${effDesired}面 (${escapeHtml(bd)})</div>`);
                }
                if (slot.needs_reconfirm) {
                  statusHints.push(
                    `<div class="cell-subline is-warn">${escapeHtml(slot.reconfirm_reason || '要確認')} <button type="button" class="link-inline step2-confirm-vote-btn" data-play-date="${escapeHtml(ev.play_date)}" data-park-code="${escapeHtml(ev.selected_park_code)}" data-slot-row="${srStr}">この票数を使う</button></div>`
                  );
                } else if (slot.below_desired) {
                  statusHints.push(`<div class="cell-subline is-warn">希望(${effDesired}面)未満の計画票</div>`);
                }
                voteCellHtml = `
                  <div class="vote-input-wrap">
                    <input class="input vote-input step2-vote-input" type="number" min="0" placeholder="未定" value="${escapeHtml(valStr)}"
                      data-play-date="${escapeHtml(ev.play_date)}"
                      data-park-code="${escapeHtml(ev.selected_park_code)}"
                      data-slot-row="${srStr}"
                      data-slot-focus-key="${escapeHtml(slotFocusKey)}"
                      aria-label="${escapeHtml(ev.full_label)} ${escapeHtml(slot.slot_label)} の計画票" />
                    <span class="muted-text">票</span>
                  </div>
                  ${statusHints.join('')}
                `;
              }

              return `<tr>
                <td class="col-time">${escapeHtml(slot.slot_label)}</td>
                <td>
                  <select class="input court-select-compact step2-court-select" data-slot-row="${srStr}" aria-label="${escapeHtml(ev.full_label)} ${escapeHtml(slot.slot_label)} の希望面数">
                    ${courtOpts}
                  </select>
                </td>
                ${parkCells}
                <td class="col-plan">${voteCellHtml}</td>
              </tr>`;
            })
            .join('');

          return `<section class="ledger-card" data-event-id="${ev.id}">
            <div class="event-card-header">
              <div class="event-card-title">
                <span class="event-date-strong">${escapeHtml(ev.full_label)}</span>
                <span class="event-type-label">${escapeHtml(ev.event_type)}</span>
                <span class="event-park-label">${headerPark}${mergeTag}</span>
              </div>
              <div class="toolbar-actions">
                <button type="button" class="link-inline step2-edit-event-btn">予定を編集</button>
                <button type="button" class="link-inline step2-del-event-btn" style="color:var(--text-secondary);">削除</button>
              </div>
            </div>
            <div class="table-wrap-clean">
              <table class="event-table">
                <thead>
                  <tr>
                    <th class="col-left" style="width: 112px;">時間帯</th>
                    <th style="width: 108px;">希望面数</th>
                    ${thParks}
                    <th class="col-plan" style="width: 170px;">計画票</th>
                  </tr>
                </thead>
                <tbody>${rowsHtml}</tbody>
              </table>
            </div>
          </section>`;
        })
        .join('');

      // Bind per-card handlers
      eventsContainer.querySelectorAll('section[data-event-id]').forEach((card) => {
        const eventId = Number(card.dataset.eventId);
        const ev = events.find((e) => Number(e.id) === eventId);

        card.querySelectorAll('.park-choice-btn').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const pk = btn.dataset.parkCode;
            const nextPk = ev && ev.selected_park_code === pk ? '' : pk;
            await submitUpdateStep2Event(eventId, { selected_park_code: nextPk });
          });
        });

        card.querySelectorAll('.step2-court-select').forEach((sel) => {
          sel.addEventListener('change', async () => {
            const sr = Number(sel.dataset.slotRow);
            const patch = sr === 5 ? { desired_courts_17: Number(sel.value) } : { desired_courts_19: Number(sel.value) };
            await submitUpdateStep2Event(eventId, patch);
          });
        });

        card.querySelectorAll('.step2-vote-input').forEach((inp) => {
          const saveVote = async () => {
            const res = await window.pywebview.api.set_step2_slot_votes(state.targetYm, {
              play_date: inp.dataset.playDate,
              park_code: inp.dataset.parkCode,
              slot_row: Number(inp.dataset.slotRow),
              planned_votes: inp.value,
            });
            if (!res || !res.ok) {
              await showAlert('入力エラー', (res && res.message) || '票数を保存できませんでした。');
              await loadPlanDetail();
              return;
            }
            if (res.state) renderStep2({ ok: true, ...res.state });
          };
          inp.addEventListener('change', saveVote);
        });

        card.querySelectorAll('.step2-confirm-vote-btn').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const res = await window.pywebview.api.set_step2_slot_votes(state.targetYm, {
              play_date: btn.dataset.playDate,
              park_code: btn.dataset.parkCode,
              slot_row: Number(btn.dataset.slotRow),
              confirm_current: true,
            });
            if (res && res.ok && res.state) renderStep2({ ok: true, ...res.state });
          });
        });

        const editBtn = card.querySelector('.step2-edit-event-btn');
        if (editBtn && ev) {
          editBtn.addEventListener('click', () => {
            state.step2FormMode = 'edit';
            state.step2EditingEventId = ev.id;
            renderStep2InlinePanels(state.step2Data);
            qs('step2-add-panel').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          });
        }

        const delBtn = card.querySelector('.step2-del-event-btn');
        if (delBtn && ev) {
          delBtn.addEventListener('click', async () => {
            const ok = await showConfirm('予定の削除', [
              `${ev.full_label} ${ev.event_type}（${ev.park_name}）を削除しますか？`,
            ], '同じ日の別の予定や固定済みの割り振りは消しません。');
            if (!ok) return;
            const res = await window.pywebview.api.delete_step2_event(state.targetYm, eventId);
            if (res && res.ok && res.state) renderStep2({ ok: true, ...res.state });
          });
        }
      });
    }
  }

  // Restore focus if typing inside planned_votes input
  if (focusKey) {
    const restored = eventsContainer?.querySelector(`[data-slot-focus-key="${CSS.escape(focusKey)}"]`);
    if (restored) {
      restored.focus();
      if (focusSelStart !== null && typeof restored.setSelectionRange === 'function') {
        try {
          restored.setSelectionRange(focusSelStart, focusSelStart);
        } catch (_) {}
      }
    }
  }

  // Footer summary
  const unresBtn = qs('step2-unresolved-btn');
  if (unresBtn) {
    const parts = [];
    if ((sum.unselected_park_count || 0) > 0) parts.push(`公園未選択 ${sum.unselected_park_count}件`);
    if ((sum.blank_slot_count || 0) > 0) parts.push(`計画票の空欄 ${sum.blank_slot_count}枠`);
    if ((sum.reconfirm_slot_count || 0) > 0) parts.push(`要再確認 ${sum.reconfirm_slot_count}枠`);
    if (parts.length) {
      unresBtn.textContent = parts.join(' ・ ');
    } else if (!events.length) {
      unresBtn.textContent = '予定がまだありません';
    } else if (val.can_handoff) {
      unresBtn.textContent = `全 ${sum.positive_slot_count || 0}枠の準備が整っています`;
    } else {
      unresBtn.textContent = val.blockers && val.blockers.length ? val.blockers[0].message : '';
    }
  }
}

function renderStep2InlinePanels(data) {
  const bulkPanel = qs('step2-bulk-panel');
  const addPanel = qs('step2-add-panel');
  const fetchPanel = qs('step2-fetch-settings-panel');

  if (bulkPanel) bulkPanel.classList.toggle('hidden', state.step2FormMode !== 'bulk');
  if (addPanel) addPanel.classList.toggle('hidden', !['add', 'edit'].includes(state.step2FormMode));
  if (fetchPanel) fetchPanel.classList.toggle('hidden', !state.step2FetchOpen);

  if (state.step2FormMode === 'bulk') {
    const grid = qs('step2-bulk-dates-grid');
    if (grid) {
      const wf = data.wed_fri_dates || [];
      grid.innerHTML = wf
        .map((d) => {
          const disabledNote = d.has_normal_practice ? '（登録済）' : '';
          const checkedAttr = d.has_normal_practice ? '' : 'checked';
          const chipCls = d.has_normal_practice ? 'bulk-date-chip is-existing' : 'bulk-date-chip';
          return `<label class="${chipCls}">
            <input type="checkbox" class="bulk-wf-check" value="${escapeHtml(d.date)}" ${checkedAttr} ${d.has_normal_practice ? 'disabled' : ''} />
            <span>${escapeHtml(d.label)}${disabledNote}</span>
          </label>`;
        })
        .join('');
    }
  }

  if (state.step2FormMode === 'add' || state.step2FormMode === 'edit') {
    const titleEl = qs('step2-add-panel-title');
    const submitBtn = qs('day-add-btn');
    const dateSel = qs('day-add-date-select');
    const parkSel = qs('day-add-park');
    const typeSel = qs('day-add-type');
    const c17Sel = qs('day-add-c17');
    const c19Sel = qs('day-add-c19');
    const editingEv =
      state.step2FormMode === 'edit'
        ? (data.events || []).find((e) => Number(e.id) === Number(state.step2EditingEventId))
        : null;

    if (titleEl) titleEl.textContent = editingEv ? `予定を編集（${editingEv.full_label}）` : '他の練習日を追加';
    if (submitBtn) submitBtn.textContent = editingEv ? '変更を保存' : '追加する';

    if (dateSel) {
      const prevDate = editingEv ? editingEv.play_date : dateSel.value;
      dateSel.innerHTML = (data.calendar_dates || [])
        .map((d) => `<option value="${escapeHtml(d.date)}">${escapeHtml(d.label)}</option>`)
        .join('');
      if (prevDate && (data.calendar_dates || []).some((d) => d.date === prevDate)) {
        dateSel.value = prevDate;
      }
    }
    if (parkSel) {
      const prevPark = editingEv ? editingEv.selected_park_code || '' : parkSel.value || '';
      parkSel.innerHTML =
        `<option value="">公園未選択</option>` +
        (data.parks || [])
          .map((p) => `<option value="${escapeHtml(p.code)}">${escapeHtml(p.name)}${p.facility_verified ? '' : '（施設設定未確認）'}</option>`)
          .join('');
      parkSel.value = prevPark;
    }
    if (editingEv) {
      if (typeSel) typeSel.value = editingEv.event_type || '通常練習';
      if (c17Sel) c17Sel.value = String(editingEv.desired_courts_17 ?? 3);
      if (c19Sel) c19Sel.value = String(editingEv.desired_courts_19 ?? 1);
    }
    updateAddDateNotice();
  }
}

function updateAddDateNotice() {
  const noticeEl = qs('step2-add-date-notice');
  const dateSel = qs('day-add-date-select');
  const data = state.step2Data;
  if (!noticeEl || !dateSel || !data) return;
  const iso = dateSel.value;
  const existing = (data.existing_parks_by_date || {})[iso] || [];
  const filtered =
    state.step2FormMode === 'edit'
      ? existing.filter((x) => Number(x.event_id) !== Number(state.step2EditingEventId))
      : existing;
  if (!filtered.length) {
    noticeEl.textContent = 'この日の登録済み予定はまだありません。';
  } else {
    const names = filtered.map((x) => x.park_name).join('・');
    noticeEl.textContent = `登録済み ${names}。今の予定を残して追加します。`;
  }
}

async function submitUpdateStep2Event(eventId, patch, confirmMerge = false) {
  const res = await window.pywebview.api.update_step2_event(state.targetYm, eventId, {
    ...patch,
    confirm_merge: confirmMerge,
  });
  if (res && res.requires_merge_confirm) {
    const ok = await showConfirm('同じ公園の合算確認', [res.message]);
    if (!ok) {
      await loadPlanDetail();
      return;
    }
    await submitUpdateStep2Event(eventId, patch, true);
    return;
  }
  if (!res || !res.ok) {
    await showAlert('更新エラー', (res && res.message) || '予定を更新できませんでした。');
    await loadPlanDetail();
    return;
  }
  if (res.state) renderStep2({ ok: true, ...res.state });
}

function openHandoffModal() {
  const data = state.step2Data;
  if (!data) return;
  const s1 = data.step1_summary || {};
  const sum = data.summary || {};
  const val = data.handoff_validation || {};
  const events = data.events || [];

  const body = qs('handoff-modal-body');
  const commitBtn = qs('handoff-commit-btn');

  const blockers = val.blockers || [];
  const warnings = [...(val.below_desired_warnings || []).map((w) => `${w.date_label} ${w.slot_label} (${w.park_name}): 計画${w.planned_votes}票 ＜ 希望${w.desired_courts}面`), ...(val.locked_impacts || [])];

  const rowsSummary = events
    .filter((e) => e.selected_park_code)
    .map((e) => {
      const s5 = e.slots['5'];
      const s6 = e.slots['6'];
      const p5 = s5.effective_desired_courts === 0 ? '利用なし' : s5.planned_votes === null ? '空欄' : `${s5.planned_votes}票`;
      const p6 = s6.effective_desired_courts === 0 ? '利用なし' : s6.planned_votes === null ? '空欄' : `${s6.planned_votes}票`;
      return `<li>${escapeHtml(e.full_label)} ${escapeHtml(e.event_type)}（${escapeHtml(e.park_name)}）: 17〜19時 <strong>${p5}</strong> ／ 19〜21時 <strong>${p6}</strong></li>`;
    })
    .join('');

  let html = `
    <div class="detail-kv-list">
      <div class="detail-k">対象利用月</div><div class="detail-v">${escapeHtml(formatYmLabel(data.target_ym))}</div>
      <div class="detail-k">夕方の対象人数</div><div class="detail-v">${s1.evening_accounts || 0}人（上限 ${sum.evening_capacity || 0}票）／ 夜温存 ${s1.reserved_night_accounts || 0}人</div>
      <div class="detail-k">合計計画票数</div><div class="detail-v"><strong>${sum.planned_evening_votes || 0}票</strong>（残り ${sum.month_remaining || 0}票）</div>
    </div>
  `;

  if (rowsSummary) {
    html += `<ul class="modal-list" style="margin:0;">${rowsSummary}</ul>`;
  }
  if (blockers.length) {
    html += `<div class="ds-callout ds-callout-danger"><div><strong>③へ渡せない理由:</strong><br/>${blockers.map((b) => `・${escapeHtml(b.message)}`).join('<br/>')}</div></div>`;
  }
  if (warnings.length) {
    html += `<div class="ds-callout ds-callout-warn"><div><strong>確認事項:</strong><br/>${warnings.map((w) => `・${escapeHtml(w)}`).join('<br/>')}</div></div>`;
  }
  if (body) body.innerHTML = html;
  if (commitBtn) commitBtn.disabled = !val.can_handoff;
  showModal('handoff-modal');
}

async function loadPlanDetail() {
  const res = await window.pywebview.api.get_step2_state(state.targetYm);
  if (res && res.ok) renderStep2(res);
}

// === TAB 3 (EXISTING ALLOC): ALLOCATIONS ===
function renderAllocations(data, warnings = []) {
  state.allocData = data;
  const warnBox = qs('alloc-warnings');
  if (warnBox) {
    if (warnings && warnings.length) {
      warnBox.textContent = `割り振り注意: ${warnings.join(' ／ ')}`;
      warnBox.classList.remove('hidden');
    } else {
      warnBox.classList.add('hidden');
    }
  }

  const sumBody = qs('alloc-summary-tbody');
  if (sumBody) {
    if (!data.summary.length) {
      sumBody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-secondary);padding:18px;">確定票数が設定された練習日がありません。</td></tr>';
    } else {
      sumBody.innerHTML = data.summary
        .map((s) => {
          const pillClass = s.diff === 0 ? 'ok' : s.diff < 0 ? 'danger' : 'warn';
          const diffLabel = s.diff === 0 ? '一致' : s.diff > 0 ? `+${s.diff}` : `${s.diff}`;
          return `<tr>
            <td class="cell-num">${escapeHtml(s.play_date)}</td>
            <td class="cell-num">${escapeHtml(s.slot_label)}</td>
            <td>${escapeHtml(s.park_name)}</td>
            <td class="cell-num">${s.target}</td>
            <td class="cell-num">${s.assigned}</td>
            <td><span class="status-pill ${pillClass}">${diffLabel}</span></td>
          </tr>`;
        })
        .join('');
    }
  }

  qs('alloc-count-label').textContent = String(data.allocations.length);
  const listBody = qs('alloc-list-tbody');
  if (!listBody) return;
  if (!data.allocations.length) {
    listBody.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--text-secondary);padding:24px;">割り振りデータがありません。「夕方分を自動割り振り」を押してください。</td></tr>';
    return;
  }

  const uniqueDates = Array.from(new Set((data.days || []).map((d) => d.play_date)));
  const daysOpts = (selected) =>
    uniqueDates
      .map((pd) => `<option value="${escapeHtml(pd)}" ${pd === selected ? 'selected' : ''}>${escapeHtml(pd)}</option>`)
      .join('');

  const parkOpts = (selected) =>
    (data.parks || [])
      .filter((p) => p.iname)
      .map((p) => `<option value="${escapeHtml(p.code)}" ${p.code === selected ? 'selected' : ''}>${escapeHtml(p.code === 'hikari' && p.name === '光' ? '光が丘' : p.name)}</option>`)
      .join('');

  listBody.innerHTML = data.allocations
    .map((a) => {
      const phaseLabel = a.phase === 'night' ? '夜追加' : '夕方';
      return `<tr data-alloc-id="${a.id}">
        <td class="cell-mono">${escapeHtml(a.user_id)}</td>
        <td>${escapeHtml(a.owner_name || '')}</td>
        <td class="cell-num">第${a.pref_index}</td>
        <td><span class="status-pill ${a.phase === 'night' ? 'warn' : 'ok'}">${phaseLabel}</span></td>
        <td><select class="input input-date alloc-date">${daysOpts(a.play_date)}</select></td>
        <td>
          <select class="input alloc-slot">
            <option value="5" ${Number(a.slot_row) === 5 ? 'selected' : ''}>17:00-19:00</option>
            <option value="6" ${Number(a.slot_row) === 6 ? 'selected' : ''}>19:00-21:00</option>
          </select>
        </td>
        <td><select class="input alloc-park">${parkOpts(a.park_code)}</select></td>
        <td><input type="checkbox" class="alloc-lock" ${a.locked ? 'checked' : ''} /></td>
      </tr>`;
    })
    .join('');

  listBody.querySelectorAll('tr[data-alloc-id]').forEach((tr) => {
    const allocId = Number(tr.dataset.allocId);
    const updateRow = async () => {
      const payload = {
        play_date: tr.querySelector('.alloc-date').value,
        slot_row: Number(tr.querySelector('.alloc-slot').value),
        park_code: tr.querySelector('.alloc-park').value,
        locked: tr.querySelector('.alloc-lock').checked ? 1 : 0,
      };
      const res = await window.pywebview.api.update_allocation(allocId, payload);
      if (!res.ok) await showAlert('更新エラー', res.message || '変更できませんでした。');
      await loadAllocations();
    };
    tr.querySelector('.alloc-date').addEventListener('change', updateRow);
    tr.querySelector('.alloc-slot').addEventListener('change', updateRow);
    tr.querySelector('.alloc-park').addEventListener('change', updateRow);
    tr.querySelector('.alloc-lock').addEventListener('change', updateRow);
  });
}

async function loadAllocations(warnings = []) {
  const data = await window.pywebview.api.list_allocations(state.targetYm);
  if (data && data.ok) renderAllocations(data, warnings);
}

// === TAB 5 (EXISTING RESULTS) ===
function renderResults(data) {
  state.resultsData = data;
  const chips = qs('results-summary-chips');
  if (chips) {
    chips.innerHTML =
      data.summary && data.summary.length
        ? data.summary.map((s) => `<span class="summary-chip">${escapeHtml(s.label)}: <strong>${s.count}面</strong></span>`).join('')
        : '';
  }
  const thead = qs('results-thead');
  const tbody = qs('results-tbody');
  if (!thead || !tbody) return;
  thead.innerHTML = `<tr>${(data.header || []).map((h) => `<th>${escapeHtml(h)}</th>`).join('')}</tr>`;

  const query = (qs('results-search-input').value || '').trim().toLowerCase();
  const filtered = (data.rows || []).filter((row) => {
    if (!query) return true;
    return row.some((cell) => String(cell || '').toLowerCase().includes(query));
  });

  if (!filtered.length) {
    const cols = Math.max(1, (data.header || []).length);
    tbody.innerHTML = `<tr><td colspan="${cols}" style="text-align:center;color:var(--text-secondary);padding:24px;">表示できる結果がありません。</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map(
      (row) =>
        `<tr>${row
          .map((cell) => {
            const val = String(cell || '');
            if (val === 'DONE' || val === 'CONFIRMED') return `<td><span class="status-pill ok">${escapeHtml(val)}</span></td>`;
            if (val === 'SKIP' || val === 'CAPTURED') return `<td><span class="status-pill warn">${escapeHtml(val)}</span></td>`;
            if (val === 'ERROR') return `<td><span class="status-pill danger">${escapeHtml(val)}</span></td>`;
            return `<td>${escapeHtml(val)}</td>`;
          })
          .join('')}</tr>`
    )
    .join('');
}

async function loadResults() {
  const data = await window.pywebview.api.get_tool_results(state.resultsKey, state.targetYm);
  if (data && data.ok) renderResults(data);
}

// === SETTINGS & LEGACY ACCOUNT LEDGER ===
function openAccountModal(account = null) {
  const isNew = !account;
  qs('account-modal-title').textContent = isNew ? 'アカウント追加' : `アカウント編集: ${account.user_id}`;
  const idInput = qs('acc-form-id');
  idInput.value = account ? account.user_id : '';
  idInput.disabled = !isNew;
  qs('acc-form-name').value = account ? account.owner_name || '' : '';
  qs('acc-form-pw').value = account ? account.password || '' : '';
  qs('acc-form-penalty').value = account ? account.penalty_status || '' : '';
  qs('acc-form-expiry').value = account ? account.expiry_date || '' : '';
  qs('acc-form-notes').value = account ? account.notes || '' : '';
  qs('acc-form-active').checked = account ? Boolean(account.active) : true;
  qs('acc-form-night').checked = account ? Boolean(account.reserve_for_night) : false;
  showModal('account-modal');
}

function renderAccounts(accounts) {
  state.accounts = accounts || [];
  const stats = qs('acc-stats-label');
  if (stats) stats.textContent = String(state.accounts.length);
  const query = (qs('acc-search-input')?.value || '').trim().toLowerCase();
  const filtered = state.accounts.filter((a) => {
    if (!query) return true;
    return [a.user_id, a.owner_name, a.penalty_status, a.notes, a.referrer].some((v) =>
      String(v || '').toLowerCase().includes(query)
    );
  });
  const tbody = qs('accounts-tbody');
  if (!tbody) return;
  if (!filtered.length) {
    tbody.innerHTML = '<tr><td colspan="9" style="text-align:center;color:var(--text-secondary);padding:24px;">アカウントがありません。</td></tr>';
    return;
  }
  tbody.innerHTML = filtered
    .map(
      (a) => `<tr data-user-id="${escapeHtml(a.user_id)}">
        <td class="cell-mono">${escapeHtml(a.user_id)}</td>
        <td>${escapeHtml(a.owner_name)}</td>
        <td><input type="checkbox" class="acc-toggle-active" ${a.active ? 'checked' : ''} /></td>
        <td><input type="checkbox" class="acc-toggle-night" ${a.reserve_for_night ? 'checked' : ''} /></td>
        <td>${a.penalty_status ? `<span class="status-pill danger">${escapeHtml(a.penalty_status)}</span>` : 'なし'}</td>
        <td class="cell-num">${escapeHtml(a.expiry_date || '-')}</td>
        <td class="cell-subline" style="margin:0;">${escapeHtml(a.last_checked_at || '-')}</td>
        <td>${escapeHtml(a.notes || '')}</td>
        <td>
          <div class="toolbar-actions">
            <button type="button" class="btn btn-ghost btn-sm acc-edit-btn">編集</button>
            <button type="button" class="btn btn-danger btn-sm acc-del-btn">削除</button>
          </div>
        </td>
      </tr>`
    )
    .join('');

  tbody.querySelectorAll('tr[data-user-id]').forEach((tr) => {
    const uid = tr.dataset.userId;
    const acc = state.accounts.find((x) => x.user_id === uid);
    tr.querySelector('.acc-toggle-active').addEventListener('change', async (e) => {
      await window.pywebview.api.upsert_account({ ...acc, active: e.target.checked });
      await loadAccounts();
    });
    tr.querySelector('.acc-toggle-night').addEventListener('change', async (e) => {
      await window.pywebview.api.upsert_account({ ...acc, reserve_for_night: e.target.checked });
      await loadAccounts();
    });
    tr.querySelector('.acc-edit-btn').addEventListener('click', () => openAccountModal(acc));
    tr.querySelector('.acc-del-btn').addEventListener('click', async () => {
      const ok = await showConfirm('削除確認', [`会員番号 ${uid} を台帳から削除しますか？`]);
      if (!ok) return;
      await window.pywebview.api.delete_account(uid);
      await loadAccounts();
    });
  });
}

async function loadAccounts() {
  const res = await window.pywebview.api.list_accounts();
  if (res && res.ok) renderAccounts(res.accounts);
}

async function loadSettingsForm() {
  const settings = await window.pywebview.api.get_settings();
  qsa('[data-setting]').forEach((input) => {
    input.value = settings[input.dataset.setting] || '';
  });
  const parksRes = await window.pywebview.api.list_parks();
  const box = qs('parks-list-box');
  if (box && parksRes && parksRes.ok) {
    box.innerHTML = parksRes.parks
      .map(
        (p) =>
          `<div class="cell-subline">${escapeHtml(p.name)} (${escapeHtml(p.code)}): bname=${escapeHtml(p.bname)} / iname=${escapeHtml(p.iname || '未設定')} / ${p.total_courts}面</div>`
      )
      .join('');
  }
}

async function saveSettingsForm() {
  const payload = {};
  qsa('[data-setting]').forEach((input) => {
    payload[input.dataset.setting] = input.value;
  });
  const result = await window.pywebview.api.save_settings(payload);
  if (!result.ok) {
    await showAlert('エラー', result.message || '設定の保存に失敗しました。');
    return;
  }
  await loadAccountWorkspaceSummary();
  await showAlert('保存完了', '設定を保存しました。');
}

async function checkSettingsForm() {
  const payload = {};
  qsa('[data-setting]').forEach((input) => {
    payload[input.dataset.setting] = input.value;
  });
  const result = await window.pywebview.api.check_settings(payload);
  await showAlert('設定チェック', result.ok ? `設定は問題ありません。\n\n${result.report}` : `設定に問題があります。\n\n${result.report}`);
}

async function resetSettingsForm() {
  const defaults = await window.pywebview.api.get_default_settings();
  qsa('[data-setting]').forEach((input) => {
    input.value = defaults[input.dataset.setting] || '';
  });
}

// === UPDATES ===
async function runUpdateCheck(silent = false) {
  const box = qs('update-status-box');
  if (!silent && box) box.textContent = '最新版を確認中...';
  const info = await window.pywebview.api.check_for_updates();
  state.updateInfo = info;
  const banner = qs('update-banner');
  const nowTime = new Date().toLocaleTimeString('ja-JP', { hour: '2-digit', minute: '2-digit' });
  if (!info || !info.ok) {
    if (!silent && box) box.textContent = info ? info.message : '確認に失敗しました。';
    return;
  }
  if (info.has_update) {
    qs('update-banner-text').textContent = `v${info.latest_version} あり`;
    banner.classList.remove('hidden');
    if (box) box.textContent = `最新バージョン: v${info.latest_version} (現在 v${info.current_version}) [${nowTime}]\n${info.release_notes || ''}`;
  } else {
    banner.classList.add('hidden');
    if (box) {
      box.textContent = silent
        ? '「更新を確認」を押すと最新バージョンを確認します。'
        : `${info.message || `最新版です (v${info.current_version})`} [${nowTime}]`;
    }
  }
}

async function runInstallUpdate() {
  const info = await window.pywebview.api.check_for_updates();
  if (!info.ok) {
    await showAlert('更新確認エラー', info.message || '確認に失敗しました。');
    return;
  }
  if (!info.has_update) {
    await showAlert('アップデート', `現在のバージョン (v${info.current_version}) は最新です。`);
    return;
  }
  const ok = await showConfirm(
    'アップデートの確認',
    [
      `現在: v${info.current_version} → 最新: v${info.latest_version}`,
      `パッケージ: ${info.asset_name || '自動選択'}`,
      'DBと設定ファイルは保持されたまま本体を更新・再起動します。',
    ],
    'アップデートを実行しますか？'
  );
  if (!ok) return;
  const res = await window.pywebview.api.install_update();
  if (!res.ok) {
    await showAlert('アップデート失敗', res.message || '更新できませんでした。');
    return;
  }
  await showAlert('アップデート', res.message || '更新処理が完了しました。');
}

async function openHelp(topicTitle) {
  if (!state.helpTopics.length) {
    state.helpTopics = await window.pywebview.api.get_help_topics();
  }
  const list = qs('help-list');
  const body = qs('help-body');
  list.innerHTML = '';
  body.textContent = '';
  state.helpTopics.forEach((topic, index) => {
    const item = document.createElement('div');
    item.className = 'help-item';
    item.textContent = topic.title;
    item.onclick = () => {
      qsa('.help-item').forEach((el) => el.classList.remove('active'));
      item.classList.add('active');
      body.textContent = topic.body;
    };
    list.appendChild(item);
    if (topic.title === topicTitle || (!topicTitle && index === 0)) {
      item.classList.add('active');
      body.textContent = topic.body;
    }
  });
  showModal('help-modal');
}

function populateYearMonthControls(ym) {
  if (!targetYearSelect || !targetMonthSelect) return;
  const match = /^(\d{4})-(\d{2})$/.exec(ym || '');
  const now = new Date();
  const y = match ? Number(match[1]) : now.getFullYear();
  const m = match ? match[2] : String(now.getMonth() + 1).padStart(2, '0');

  const years = new Set([now.getFullYear() - 1, now.getFullYear(), now.getFullYear() + 1, now.getFullYear() + 2, y]);
  targetYearSelect.innerHTML = Array.from(years)
    .sort((a, b) => a - b)
    .map((yr) => `<option value="${yr}">${yr}年</option>`)
    .join('');
  targetYearSelect.value = String(y);

  targetMonthSelect.innerHTML = Array.from({ length: 12 }, (_, i) => {
    const mm = String(i + 1).padStart(2, '0');
    return `<option value="${mm}">${i + 1}月</option>`;
  }).join('');
  targetMonthSelect.value = m;
}

async function applyTargetYm(newYm) {
  const res = await window.pywebview.api.set_target_ym(newYm);
  if (res && res.ok) {
    state.targetYm = res.targetYm;
    state.step1Selected.clear();
    state.step1ListOpen = null;
    state.step2FormMode = null;
    state.step2EditingEventId = null;
    populateYearMonthControls(state.targetYm);
    await loadAccountWorkspaceSummary();
    if (state.activeWorkspace === 'monthly') switchTab(state.activeTab);
  }
}

async function shiftTargetMonth(delta) {
  const match = /^(\d{4})-(\d{2})$/.exec(state.targetYm || '');
  if (!match) return;
  const d = new Date(Number(match[1]), Number(match[2]) - 1 + delta, 1);
  await applyTargetYm(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`);
}

async function init() {
  const tools = await window.pywebview.api.get_tools();
  state.tools = tools;
  const list = qs('tool-list');
  if (list) {
    list.innerHTML = '';
    tools.forEach((tool) => {
      const row = document.createElement('div');
      row.className = 'tool-row';
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tool-btn';
      const title = document.createElement('span');
      title.className = 'tool-name';
      title.textContent = tool.name;
      const description = document.createElement('span');
      description.className = 'tool-description';
      description.textContent = tool.description || 'このツールを実行します。';
      btn.appendChild(title);
      btn.appendChild(description);
      btn.dataset.name = tool.name;
      btn.onclick = () => handleToolClick(tool, false);

      const info = document.createElement('button');
      info.type = 'button';
      info.className = 'tool-info';
      info.textContent = '?';
      info.setAttribute('aria-label', `${tool.name} のヘルプ`);
      info.onclick = (event) => {
        event.stopPropagation();
        openHelp(tool.name);
      };
      row.appendChild(btn);
      row.appendChild(info);
      list.appendChild(row);
    });
  }

  const initial = await window.pywebview.api.get_initial_state();
  state.targetYm = initial.targetYm || '';
  populateYearMonthControls(state.targetYm);
  if (qs('app-version-badge')) qs('app-version-badge').textContent = `v${initial.version || '2.0.7'}`;
  if (workersInput) workersInput.value = initial.workers || 3;
  setStatus({ text: initial.statusText || '待機中', state: initial.statusState || 'idle' });
  setProgress({ countsText: initial.progressText || '完了件数: 0 / 0', percent: initial.progressPercent || 0 });
  setRunning({ running: initial.running, activeTool: initial.activeTool });

  if (initial.recoveryNotice) await showAlert('設定の復旧', initial.recoveryNotice);
  await loadAccountWorkspaceSummary();
  await loadStep1();
  runUpdateCheck(true).catch(() => {});
}

// === EVENT LISTENERS ===
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    qsa('.modal-backdrop:not(.hidden)').forEach((el) => el.classList.add('hidden'));
  }
});

qsa('.workspace-btn').forEach((btn) => {
  btn.addEventListener('click', () => {
    const ws = btn.dataset.workspace;
    if (ws === 'accounts') {
      switchWorkspace('accounts', { fromMonthly: state.activeWorkspace === 'monthly' });
    } else {
      switchWorkspace('monthly');
    }
  });
});

qs('open-settings-btn').addEventListener('click', () => switchWorkspace('settings'));
qs('settings-back-btn').addEventListener('click', () => {
  switchWorkspace(state.prevWorkspace && state.prevWorkspace !== 'settings' ? state.prevWorkspace : 'monthly');
});
qs('header-goto-run-btn').addEventListener('click', () => switchTab('run'));
qs('header-stop-btn').addEventListener('click', async () => {
  const confirmed = await showConfirm('停止', ['現在実行中のツールを停止しますか？']);
  if (!confirmed) return;
  await window.pywebview.api.stop_current_run();
});

qsa('[data-acc-tab]').forEach((btn) => {
  btn.addEventListener('click', () => switchAccountTab(btn.dataset.accTab));
});

qsa('#workspace-monthly .subtab-btn').forEach((btn) => {
  btn.addEventListener('click', () => switchTab(btn.dataset.tab));
});

const handleYearMonthDropdownChange = () => {
  if (!targetYearSelect || !targetMonthSelect) return;
  applyTargetYm(`${targetYearSelect.value}-${targetMonthSelect.value}`);
};
if (targetYearSelect) targetYearSelect.addEventListener('change', handleYearMonthDropdownChange);
if (targetMonthSelect) targetMonthSelect.addEventListener('change', handleYearMonthDropdownChange);
if (monthPrevBtn) monthPrevBtn.addEventListener('click', () => shiftTargetMonth(-1));
if (monthNextBtn) monthNextBtn.addEventListener('click', () => shiftTargetMonth(1));

// Step 1 events
qs('step1-primary-btn').addEventListener('click', async () => {
  const action = qs('step1-primary-btn').dataset.step1Action || 'verify_all';
  if (action === 'open_accounts') {
    switchWorkspace('accounts', { fromMonthly: true, accTab: 'roster' });
  } else if (action === 'open_renewals') {
    switchWorkspace('accounts', { fromMonthly: true, accTab: 'renewals' });
  } else if (action === 'verify_all' || action === 'verify_remaining') {
    await startLimitVerification([], 'monthly_step1');
  } else if (action === 'confirm_reserve') {
    const res = await window.pywebview.api.confirm_step1_reserve_decision(state.targetYm, true);
    if (res && res.ok) {
      renderStep1(res);
      switchTab('plan');
    }
  } else if (action === 'go_step2') {
    switchTab('plan');
  }
});

qs('step1-toggle-list-btn').addEventListener('click', () => {
  const card = qs('step1-members-card');
  const currentlyOpen = card && !card.classList.contains('hidden');
  state.step1ListOpen = !currentlyOpen;
  if (state.step1Data) renderStep1(state.step1Data);
});

qs('step1-sync-roster-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.sync_fixed_roster(state.targetYm);
  if (!res || !res.ok) {
    await showAlert('名簿の読み込み', (res && res.message) || '読み込めませんでした。「アカウント管理」で固定タブを設定してください。');
    return;
  }
  await loadAccountWorkspaceSummary();
  await loadStep1();
});

qs('step1-open-accounts-btn').addEventListener('click', () => {
  switchWorkspace('accounts', { fromMonthly: true, accTab: 'roster' });
});

qs('step1-go-writeback-btn').addEventListener('click', () => {
  switchWorkspace('accounts', { fromMonthly: true, accTab: 'writeback' });
});

qs('step1-search-input').addEventListener('input', () => renderStep1Rows());
qsa('#step1-filter-pills [data-step1-filter]').forEach((btn) => {
  btn.addEventListener('click', () => {
    state.step1Filter = btn.dataset.step1Filter;
    qsa('#step1-filter-pills [data-step1-filter]').forEach((b) => b.classList.toggle('active', b === btn));
    renderStep1Rows();
  });
});

qs('step1-select-all').addEventListener('change', (e) => {
  qsa('#step1-members-tbody tr[data-user-id]').forEach((tr) => {
    const uid = tr.dataset.userId;
    if (e.target.checked) state.step1Selected.add(uid);
    else state.step1Selected.delete(uid);
  });
  renderStep1Rows();
});

qs('step1-recheck-selected-btn').addEventListener('click', () => {
  const ids = Array.from(state.step1Selected);
  if (ids.length) startLimitVerification(ids, '');
});
qs('step1-clear-selection-btn').addEventListener('click', () => {
  state.step1Selected.clear();
  renderStep1Rows();
});

// Account Management events
qs('acc-return-btn').addEventListener('click', () => {
  const ret = state.returnTarget;
  state.returnTarget = null;
  if (ret && ret.targetYm && ret.targetYm !== state.targetYm) {
    applyTargetYm(ret.targetYm);
  }
  switchWorkspace('monthly');
  if (ret && ret.tab) switchTab(ret.tab);
});

qs('roster-open-sheet-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.open_fixed_roster_in_browser();
  if (!res.ok) await showAlert('エラー', res.message || '名簿を開けませんでした。');
});

qs('roster-config-btn').addEventListener('click', openFixedRosterModal);
qs('settings-open-fixed-modal-btn').addEventListener('click', openFixedRosterModal);
qs('fixed-roster-cancel').addEventListener('click', () => hideModal('fixed-roster-modal'));
qs('fixed-roster-fetch-tabs-btn').addEventListener('click', async () => {
  const url = qs('fixed-roster-url').value;
  qs('fixed-roster-preview').textContent = 'タブ一覧を取得中...';
  const res = await window.pywebview.api.list_fixed_roster_tabs(url);
  if (!res || !res.ok) {
    qs('fixed-roster-preview').textContent = (res && res.message) || '取得に失敗しました。';
    return;
  }
  const sel = qs('fixed-roster-tab-select');
  const prevTab = res.tab_name || '';
  sel.innerHTML = (res.tabs || [])
    .map((t) => `<option value="${escapeHtml(t)}" ${t === prevTab ? 'selected' : ''}>${escapeHtml(t)}</option>`)
    .join('');
  qs('fixed-roster-preview').textContent = `${res.spreadsheet_title || ''} (${(res.tabs || []).length}タブ取得)`;
});

qs('fixed-roster-save-btn').addEventListener('click', async () => {
  const url = qs('fixed-roster-url').value;
  const tab = qs('fixed-roster-tab-select').value;
  const saveRes = await window.pywebview.api.save_fixed_roster_config(url, tab);
  if (!saveRes || !saveRes.ok) {
    await showAlert('設定エラー', (saveRes && saveRes.message) || '保存に失敗しました。');
    return;
  }
  hideModal('fixed-roster-modal');
  const syncRes = await window.pywebview.api.sync_fixed_roster(state.targetYm, url, tab);
  if (syncRes && syncRes.ok) {
    const d = syncRes.diff || {};
    await showAlert('固定名簿を保存・読込しました', `タブ「${syncRes.tab_name}」から ${d.total_loaded || 0}名を読み込みました。`);
  }
  await loadAccountWorkspaceSummary();
  await loadRosterAccounts();
  await loadStep1();
});

qs('roster-sync-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.sync_fixed_roster(state.targetYm);
  if (!res || !res.ok) {
    await showAlert('名簿読込エラー', (res && res.message) || '読み込めませんでした。');
    return;
  }
  const d = res.diff || {};
  const lines = [
    `タブ「${res.tab_name}」: 計 ${d.total_loaded || 0}名`,
    `新規: ${d.added || 0}名 / 更新: ${d.updated || 0}名 / 変更なし: ${d.unchanged || 0}名`,
    `名簿から外れた人: ${d.removed || 0}名 / 重複・空欄: ${(d.duplicates || 0) + (d.blank_ids || 0)}件`,
  ];
  await showAlert('名簿読み込み完了', lines.join('\n'));
  await loadAccountWorkspaceSummary();
  await loadRosterAccounts();
  await loadRenewals();
  await loadStep1();
});

qs('roster-search-input').addEventListener('input', () => renderRosterAccounts());
qs('roster-filter-select').addEventListener('change', (e) => {
  state.rosterFilter = e.target.value || 'all';
  renderRosterAccounts();
});

qs('roster-select-all').addEventListener('change', (e) => {
  qsa('#roster-accounts-tbody tr[data-user-id]').forEach((tr) => {
    const uid = tr.dataset.userId;
    if (e.target.checked) state.rosterSelected.add(uid);
    else state.rosterSelected.delete(uid);
  });
  renderRosterAccounts();
});

qs('roster-recheck-selected-btn').addEventListener('click', () => {
  const ids = Array.from(state.rosterSelected);
  if (ids.length) startLimitVerification(ids, '');
});
qs('roster-clear-selection-btn').addEventListener('click', () => {
  state.rosterSelected.clear();
  renderRosterAccounts();
});

qs('wb-retry-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.retry_writeback(null);
  renderWritebackStatus(res);
  await loadAccountWorkspaceSummary();
  if (res.processed === 0) {
    await showAlert('反映状況', '未反映の項目はありません。');
  } else {
    await showAlert(
      '反映処理結果',
      `反映済み: ${res.synced || 0}件 / 競合保留: ${res.conflict || 0}件 / 権限不足: ${res.permission_denied || 0}件 / 不明・失敗: ${(res.uncertain || 0) + (res.failed || 0)}件`
    );
  }
});

qs('wb-resync-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.sync_fixed_roster(state.targetYm);
  if (!res || !res.ok) {
    await showAlert('エラー', (res && res.message) || '名簿の再読込に失敗しました。');
    return;
  }
  await loadAccountWorkspaceSummary();
  await loadWritebackStatus();
});

// Step 2 (Court & Vote Planning) events
qs('day-add-wed-fri-btn').addEventListener('click', () => {
  state.step2FormMode = state.step2FormMode === 'bulk' ? null : 'bulk';
  state.step2EditingEventId = null;
  if (state.step2Data) renderStep2InlinePanels(state.step2Data);
});

qs('step2-bulk-cancel-btn').addEventListener('click', () => {
  state.step2FormMode = null;
  if (state.step2Data) renderStep2InlinePanels(state.step2Data);
});

qs('step2-bulk-submit-btn').addEventListener('click', async () => {
  const selectedDates = qsa('#step2-bulk-dates-grid .bulk-wf-check:checked:not(:disabled)').map((cb) => cb.value);
  const res = await window.pywebview.api.bulk_add_step2_wed_fri(state.targetYm, {
    selected_dates: selectedDates,
    desired_courts_17: Number(qs('bulk-add-c17').value || 3),
    desired_courts_19: Number(qs('bulk-add-c19').value || 1),
  });
  if (!res || !res.ok) {
    await showAlert('一括追加エラー', (res && res.message) || '一括追加に失敗しました。');
    return;
  }
  state.step2FormMode = null;
  if (res.state) renderStep2({ ok: true, ...res.state });
});

qs('step2-toggle-add-btn').addEventListener('click', () => {
  state.step2FormMode = state.step2FormMode === 'add' ? null : 'add';
  state.step2EditingEventId = null;
  if (state.step2Data) renderStep2InlinePanels(state.step2Data);
});

qs('step2-add-cancel-btn').addEventListener('click', () => {
  state.step2FormMode = null;
  state.step2EditingEventId = null;
  if (state.step2Data) renderStep2InlinePanels(state.step2Data);
});

qs('day-add-date-select').addEventListener('change', () => updateAddDateNotice());

async function submitAddOrEditEvent(confirmMerge = false) {
  const payload = {
    play_date: qs('day-add-date-select').value,
    selected_park_code: qs('day-add-park').value,
    event_type: qs('day-add-type').value,
    desired_courts_17: Number(qs('day-add-c17').value || 0),
    desired_courts_19: Number(qs('day-add-c19').value || 0),
    confirm_merge: confirmMerge,
  };
  let res;
  if (state.step2FormMode === 'edit' && state.step2EditingEventId) {
    res = await window.pywebview.api.update_step2_event(state.targetYm, state.step2EditingEventId, payload);
  } else {
    res = await window.pywebview.api.add_step2_event(state.targetYm, payload);
  }
  if (res && res.requires_merge_confirm) {
    const ok = await showConfirm('同じ公園の合算確認', [res.message]);
    if (!ok) return;
    await submitAddOrEditEvent(true);
    return;
  }
  if (!res || !res.ok) {
    await showAlert('予定保存エラー', (res && res.message) || '保存できませんでした。');
    return;
  }
  state.step2FormMode = null;
  state.step2EditingEventId = null;
  if (res.state) renderStep2({ ok: true, ...res.state });
}

qs('day-add-btn').addEventListener('click', () => submitAddOrEditEvent(false));

qs('step2-toggle-fetch-btn').addEventListener('click', () => {
  state.step2FetchOpen = !state.step2FetchOpen;
  if (state.step2Data) renderStep2InlinePanels(state.step2Data);
});

async function savePlanSettings(showFeedback = false) {
  const res = await window.pywebview.api.update_plan_settings(state.targetYm, {
    extra_votes_buffer: Number(qs('plan-extra-buffer').value || 0),
    counts_login_user_id: qs('plan-counts-uid').value,
    counts_login_password: qs('plan-counts-pw').value,
  });
  if (!res || !res.ok) {
    await showAlert('エラー', (res && res.message) || '保存に失敗しました。');
    return false;
  }
  await loadPlanDetail();
  if (showFeedback) await showAlert('保存完了', '計画設定を保存しました。');
  return true;
}

qs('plan-save-settings-btn').addEventListener('click', () => savePlanSettings(true));

qs('plan-fetch-counts-btn').addEventListener('click', async () => {
  const saved = await savePlanSettings(false);
  if (!saved) return;
  const countsTool = state.tools.find((t) => t.requiresCountsMode);
  if (countsTool) await handleToolClick(countsTool, true);
});

qs('plan-apply-rec-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.fill_step2_recommended_votes(state.targetYm);
  if (!res || !res.ok) {
    await showAlert('一括反映エラー', (res && res.message) || '推奨票を反映できませんでした。');
    return;
  }
  if (res.state) renderStep2({ ok: true, ...res.state });
  const filled = res.filled_count || 0;
  const skipped = res.skipped_reasons || [];
  if (filled === 0) {
    const detail = skipped.length ? `\n\n対象外の理由:\n${skipped.slice(0, 6).map((s) => `・${s}`).join('\n')}` : '';
    await showAlert('未入力に推奨票を入れる', `新しく反映した枠はありません（0枠）。${detail}`);
  } else if (skipped.length) {
    await showAlert('未入力に推奨票を入れる', `${filled}枠に推奨票を入れました。\n\n空欄のまま／変更しなかった枠:\n${skipped.slice(0, 6).map((s) => `・${s}`).join('\n')}`);
  }
});

qs('step2-unresolved-btn').addEventListener('click', () => {
  const firstUnfilled = qs('step2-events-container').querySelector('input.step2-vote-input');
  if (firstUnfilled) {
    firstUnfilled.scrollIntoView({ behavior: 'smooth', block: 'center' });
    firstUnfilled.focus();
  }
});

qs('step2-handoff-btn').addEventListener('click', () => openHandoffModal());
qs('handoff-cancel-btn').addEventListener('click', () => hideModal('handoff-modal'));
qs('handoff-commit-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.commit_step2_handoff(state.targetYm);
  if (!res || !res.ok) {
    await showAlert('③へ進めない条件があります', (res && res.message) || '入力内容を確認してください。');
    return;
  }
  hideModal('handoff-modal');
  switchTab('alloc');
});

// Tab 3 (Alloc) events
qs('alloc-auto-evening-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.run_auto_allocate(state.targetYm, 'evening');
  if (!res.ok) {
    await showAlert('自動割り振りエラー', res.message || '失敗しました。');
    return;
  }
  renderAllocations(res, res.warnings || []);
});
qs('alloc-auto-night-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.run_auto_allocate(state.targetYm, 'night');
  if (!res.ok) {
    await showAlert('自動割り振りエラー', res.message || '失敗しました。');
    return;
  }
  renderAllocations(res, res.warnings || []);
});
qs('alloc-clear-unlocked-btn').addEventListener('click', async () => {
  const ok = await showConfirm('確認', ['「固定」チェックが付いていない割り振りをクリアしますか？']);
  if (!ok) return;
  await window.pywebview.api.clear_allocations(state.targetYm, null, true);
  await loadAllocations();
});
qs('alloc-clear-all-btn').addEventListener('click', async () => {
  const ok = await showConfirm('全クリア確認', ['対象月の割り振りをすべて削除しますか？']);
  if (!ok) return;
  await window.pywebview.api.clear_allocations(state.targetYm, null);
  await loadAllocations();
});
qs('alloc-export-csv-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.export_csv_dialog('allocations', state.targetYm);
  if (res.ok) await showAlert('CSV出力', `保存しました: ${res.path}`);
  else if (!res.cancelled) await showAlert('エラー', res.message || '出力に失敗しました。');
});
qs('alloc-go-run-btn').addEventListener('click', () => switchTab('run'));

// Tab 4 (Run Center) events
if (workersInput) {
  workersInput.addEventListener('change', async (event) => {
    const result = await window.pywebview.api.set_workers(event.target.value);
    if (!result.ok) {
      workersError.textContent = result.message || '入力値が正しくありません。';
      workersError.style.display = 'block';
      workersInput.value = result.value || 3;
    } else {
      workersError.style.display = 'none';
    }
  });
}
qs('help-btn').addEventListener('click', () => openHelp());
qs('help-close').addEventListener('click', () => hideModal('help-modal'));
if (diagBtn) {
  diagBtn.addEventListener('click', async () => {
    const result = await window.pywebview.api.create_diagnostic_report();
    if (!result.ok) {
      await showAlert('診断レポート', result.message || '作成に失敗しました。');
      return;
    }
    await showAlert('診断レポート', `診断レポートを作成しました。\n${result.path || ''}`);
  });
}
qs('clear-log-btn').addEventListener('click', async () => {
  clearLog();
  await window.pywebview.api.clear_log();
});
if (stopBtn) {
  stopBtn.addEventListener('click', async () => {
    const confirmed = await showConfirm('停止', ['実行を停止しますか？']);
    if (!confirmed) return;
    stopBtn.disabled = true;
    await window.pywebview.api.stop_current_run();
  });
}
if (forceStopBtn) {
  forceStopBtn.addEventListener('click', async () => {
    const confirmed = await showConfirm('強制停止', ['実行を強制停止しますか？']);
    if (!confirmed) return;
    stopBtn.disabled = true;
    forceStopBtn.disabled = true;
    await window.pywebview.api.force_stop_current_run();
  });
}

// Tab 5 (Results) events
qsa('#results-subtabs [data-result-key]').forEach((btn) => {
  btn.addEventListener('click', () => {
    state.resultsKey = btn.dataset.resultKey;
    qsa('#results-subtabs [data-result-key]').forEach((b) => b.classList.toggle('active', b === btn));
    loadResults();
  });
});
qs('results-search-input').addEventListener('input', () => {
  if (state.resultsData) renderResults(state.resultsData);
});
qs('results-refresh-btn').addEventListener('click', loadResults);
qs('results-export-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.export_csv_dialog(state.resultsKey, state.targetYm);
  if (res.ok) await showAlert('CSV出力', `保存しました: ${res.path}`);
  else if (!res.cancelled) await showAlert('エラー', res.message || '出力に失敗しました。');
});
qs('results-clear-btn').addEventListener('click', async () => {
  const ok = await showConfirm('結果クリア', ['このタブの保存済み結果を削除しますか？']);
  if (!ok) return;
  await window.pywebview.api.clear_tool_results(state.resultsKey, state.targetYm);
  await loadResults();
});

// Settings & Legacy Ledger events
qs('acc-search-input').addEventListener('input', () => renderAccounts(state.accounts));
qs('acc-add-btn').addEventListener('click', () => openAccountModal(null));
qs('acc-form-cancel').addEventListener('click', () => hideModal('account-modal'));
qs('acc-form-save').addEventListener('click', async () => {
  const res = await window.pywebview.api.upsert_account({
    user_id: qs('acc-form-id').value,
    owner_name: qs('acc-form-name').value,
    password: qs('acc-form-pw').value,
    penalty_status: qs('acc-form-penalty').value,
    expiry_date: qs('acc-form-expiry').value,
    notes: qs('acc-form-notes').value,
    active: qs('acc-form-active').checked,
    reserve_for_night: qs('acc-form-night').checked,
  });
  if (!res.ok) {
    await showAlert('エラー', res.message || '保存できませんでした。');
    return;
  }
  hideModal('account-modal');
  await loadAccounts();
  await loadRosterAccounts();
});

qs('acc-import-csv-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.import_accounts_dialog('csv');
  if (res.ok) {
    await showAlert('CSV取込完了', `${res.imported}件のアカウントを取り込みました。`);
    await loadAccounts();
    await loadRosterAccounts();
  } else if (!res.cancelled) {
    await showAlert('CSV取込エラー', res.message || '取り込みに失敗しました。');
  }
});
qs('acc-import-xlsx-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.import_accounts_dialog('xlsx');
  if (res.ok) {
    await showAlert('Excel取込完了', `${res.imported}件のアカウントを取り込みました。`);
    await loadAccounts();
    await loadRosterAccounts();
  } else if (!res.cancelled) {
    await showAlert('Excel取込エラー', res.message || '取り込みに失敗しました。');
  }
});
qs('acc-import-sheets-btn').addEventListener('click', async () => {
  const settings = await window.pywebview.api.get_settings();
  qs('roster-sheet-url').value = settings.roster_sheet_id || '';
  qs('roster-tab-name').value = '';
  qs('roster-replace-check').checked = false;
  showModal('roster-import-modal');
});
qs('roster-import-cancel').addEventListener('click', () => hideModal('roster-import-modal'));
qs('roster-import-ok').addEventListener('click', async () => {
  const sheetUrl = qs('roster-sheet-url').value;
  const tabName = qs('roster-tab-name').value;
  const replaceExisting = qs('roster-replace-check').checked;
  hideModal('roster-import-modal');
  const res = await window.pywebview.api.import_from_roster_sheet(sheetUrl, tabName, replaceExisting);
  if (res.ok) {
    await showAlert('旧月別シート取込完了', `タブ「${res.tab_name}」から ${res.imported}件を取り込みました。`);
    await loadAccounts();
    await loadRosterAccounts();
    await loadPlanDetail();
  } else {
    await showAlert('取込エラー', res.message || '取込に失敗しました。');
  }
});
qs('acc-export-csv-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.export_csv_dialog('accounts', state.targetYm);
  if (res.ok) await showAlert('CSV出力', `保存しました: ${res.path}`);
  else if (!res.cancelled) await showAlert('エラー', res.message || '出力に失敗しました。');
});

qs('settings-save').addEventListener('click', saveSettingsForm);
qs('settings-check').addEventListener('click', checkSettingsForm);
qs('settings-reset').addEventListener('click', resetSettingsForm);
qs('settings-file').addEventListener('click', async () => {
  const path = await window.pywebview.api.open_file_dialog();
  if (path) {
    const input = document.querySelector('[data-setting="sheets_credentials"]');
    if (input) input.value = path;
  }
});
qs('db-backup-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.backup_db_dialog();
  if (res.ok) await showAlert('バックアップ完了', `保存しました:\n${res.path}`);
  else if (!res.cancelled) await showAlert('バックアップエラー', res.message || '失敗しました。');
});
qs('db-restore-btn').addEventListener('click', async () => {
  const ok = await showConfirm('DB復元確認', ['現在のローカルDBを選択したバックアップで上書き復元しますか？']);
  if (!ok) return;
  const res = await window.pywebview.api.restore_db_dialog();
  if (res.ok) {
    await showAlert('復元完了', 'データベースを復元しました。');
    await loadAccountWorkspaceSummary();
    await loadRosterAccounts();
    await loadAccounts();
    await loadStep1();
    await loadPlanDetail();
  } else if (!res.cancelled) {
    await showAlert('復元エラー', res.message || '失敗しました。');
  }
});
qs('check-update-btn').addEventListener('click', () => runUpdateCheck(false));
qs('install-update-btn').addEventListener('click', runInstallUpdate);
qs('banner-update-btn').addEventListener('click', runInstallUpdate);
qs('park-save-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.upsert_park({
    code: qs('park-code').value,
    name: qs('park-name').value,
    bname: qs('park-bname').value,
    iname: qs('park-iname').value,
    total_courts: Number(qs('park-courts').value || 8),
  });
  if (!res.ok) {
    await showAlert('エラー', res.message || '公園の保存に失敗しました。');
    return;
  }
  await loadSettingsForm();
  await loadPlanDetail();
});

window.addEventListener('pywebviewready', () => {
  init();
});
