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
  activePhase: 'prep',
  lastTabByPhase: { prep: 'step1', night: 'step6', results_phase: 'step8' },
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
  resumeSummary: null,
  allocData: null,
  step3Data: null,
  step3View: 'slots',
  step3EditingTicket: null,
  step3Preview: null,
  step4Data: null,
  step5Data: null,
  step6Data: null,
  step7Data: null,
  step8Data: null,
  step9Data: null,
  step10Data: null,
  step10Drafts: {},
  step11Data: null,
  resultsKey: 'apply',
  resultsData: null,
  accounts: [],
  rosterAccounts: [],
  rosterIssues: [],
  rosterFilter: 'all',
  rosterSelected: new Set(),
  renewalData: null,
  renewalRequestedIds: [],
  writebackData: null,
  updateInfo: null,
  lastFocusedBeforeModal: null,
  lastToolContext: null,
  runBannerVisible: false,
  lastProgressText: '完了件数: 0 / 0',
  lastRunError: false,
};

const qs = (id) => document.getElementById(id);
const qsa = (selector) => Array.from(document.querySelectorAll(selector));

const statusDot = qs('status-dot');
const statusText = qs('status-text');
const statusMeta = qs('status-meta');
const inlineRunBanner = qs('inline-run-banner');
const inlineLogPreview = qs('inline-log-preview');
const inlineStopBtn = qs('inline-stop-btn');
const inlineRunDismissBtn = qs('inline-run-dismiss-btn');
const logModalStatus = qs('log-modal-status');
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
  const s = String(ts || '').trim();
  if (!s) return '';
  let m = /^(\d{4})[\/-](\d{1,2})[\/-](\d{1,2})[T\s](\d{2}:\d{2})/.exec(s);
  if (m) return `${m[1]}/${Number(m[2])}/${Number(m[3])} ${m[4]}`;
  m = /^(\d{4})[\/-](\d{1,2})[\/-](\d{1,2})$/.exec(s);
  if (m) return `${m[1]}/${Number(m[2])}/${Number(m[3])}`;
  return s;
}

function formatDateSlash(raw) {
  const s = String(raw || '').trim();
  const m = /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/.exec(s);
  if (!m) return s;
  return `${m[1]}/${String(Number(m[2])).padStart(2, '0')}/${String(Number(m[3])).padStart(2, '0')}`;
}

function formatShortDate(raw) {
  const m = /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/.exec(String(raw || '').trim());
  if (!m) return String(raw || '');
  return `${Number(m[2])}/${Number(m[3])}`;
}

function formatParkName(name) {
  const s = String(name || '').trim();
  if (s === '光') return '光が丘';
  return s;
}

function slotRowLabel(sr) {
  const n = Number(sr || 0);
  if (n === 5) return '17:00-19:00';
  if (n === 6) return '19:00-21:00';
  return '';
}

function setButtonPrimary(btn, isPrimary) {
  if (!btn) return;
  btn.classList.toggle('btn-primary', Boolean(isPrimary));
  btn.classList.toggle('btn-ghost', !isPrimary);
}

function renderCollapsibleDetails(summaryText, items, asNames = false) {
  const list = Array.isArray(items) ? items.filter(Boolean) : [];
  if (!list.length) return '';
  const bodyHtml = asNames
    ? `<div class="callout-detail-names">${list.map((item) => escapeHtml(item)).join('、')}</div>`
    : `<ul class="callout-detail-list">${list.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`;
  return `<details class="callout-details"><summary>${escapeHtml(summaryText)}</summary>${bodyHtml}</details>`;
}

function bindGotoStepButtons(container) {
  if (!container) return;
  container.querySelectorAll('[data-goto-step]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const tab = btn.dataset.gotoStep;
      if (tab) switchTab(tab);
    });
  });
}

const modalCancelHandlers = new Map();

function showModal(id, cancelHandler = null) {
  qsa('.modal-backdrop').forEach((el) => el.classList.remove('is-top'));
  const modal = qs(id);
  if (!modal) return;
  if (!state.lastFocusedBeforeModal && document.activeElement instanceof HTMLElement) {
    state.lastFocusedBeforeModal = document.activeElement;
  }
  if (cancelHandler) {
    modalCancelHandlers.set(id, cancelHandler);
  } else {
    modalCancelHandlers.delete(id);
  }
  modal.classList.add('is-top');
  modal.classList.remove('hidden');
  const firstFocus = modal.querySelector('input:not([disabled]), select:not([disabled]), button:not([disabled]):not(.modal-close-x), .modal-close-x');
  if (firstFocus instanceof HTMLElement) {
    setTimeout(() => firstFocus.focus(), 0);
  }
}

function hideModal(id, { invokeCancel = false } = {}) {
  const modal = qs(id);
  if (!modal) return;
  modal.classList.add('hidden');
  modal.classList.remove('is-top');
  const cancelFn = modalCancelHandlers.get(id);
  modalCancelHandlers.delete(id);
  if (invokeCancel && typeof cancelFn === 'function') {
    cancelFn();
  }
  const hasVisibleModal = Boolean(document.querySelector('.modal-backdrop:not(.hidden)'));
  if (!hasVisibleModal && state.lastFocusedBeforeModal) {
    const opener = state.lastFocusedBeforeModal;
    state.lastFocusedBeforeModal = null;
    if (opener instanceof HTMLElement && opener.isConnected) {
      opener.focus();
    }
  }
}

const RETURN_TAB_LABELS = {
  step1: '①へ戻る',
  plan: '②へ戻る',
  alloc: '③へ戻る',
  step4: '④へ戻る',
  step5: '⑤へ戻る',
  step6: '⑥へ戻る',
  step7: '⑦へ戻る',
  step8: '⑧へ戻る',
  step9: '⑨へ戻る',
  step10: '⑩へ戻る',
  step11: '⑪へ戻る',
  results: '結果一覧へ戻る',
};

const STEP_TITLE_LABELS = {
  step1: '① 名義確認',
  plan: '② 計画',
  alloc: '③ 割り振り',
  step4: '④ 夕方申込み',
  step5: '⑤ 申込照合',
  step6: '⑥ 夜調整',
  step7: '⑦ 夜反映',
  step8: '⑧ 当落確認',
  step9: '⑨ 確保選択',
  step10: '⑩ 当選確定',
  step11: '⑪ 予約照合',
};

const CIRCLED_STEPS = ['', '①', '②', '③', '④', '⑤', '⑥', '⑦', '⑧', '⑨', '⑩', '⑪'];

function updateLogModalStatus() {
  if (!logModalStatus) return;
  const toolSuffix = state.activeTool ? `（${state.activeTool}）` : '';
  logModalStatus.textContent = `${state.statusText || '待機中'}${toolSuffix} — ${state.lastProgressText || '完了件数: 0 / 0'}`;
}

function openLogModal() {
  updateLogModalStatus();
  showModal('log-modal');
  if (logContainer) {
    setTimeout(() => {
      logContainer.scrollTop = logContainer.scrollHeight;
    }, 0);
  }
}

function syncInlineRunBanner() {
  if (!inlineRunBanner) return;
  inlineRunBanner.classList.toggle('hidden', !state.runBannerVisible);
  inlineRunBanner.classList.toggle('is-running', Boolean(state.running));
  inlineRunBanner.classList.toggle('is-done', !state.running && !state.lastRunError);
  inlineRunBanner.classList.toggle('is-error', !state.running && Boolean(state.lastRunError));
  if (inlineStopBtn) inlineStopBtn.classList.toggle('hidden', !state.running);
  if (inlineRunDismissBtn) inlineRunDismissBtn.classList.toggle('hidden', Boolean(state.running));
  if (statusDot) statusDot.classList.toggle('is-running', Boolean(state.running));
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
  const stepName = RETURN_TAB_LABELS[state.returnTarget.tab] || '①へ戻る';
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
    const pwInput = qs('setting-password-input');
    const pwBtn = qs('toggle-password-visibility-btn');
    if (pwInput) pwInput.type = 'password';
    if (pwBtn) {
      pwBtn.textContent = '表示';
      pwBtn.setAttribute('aria-pressed', 'false');
    }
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
  if (tabName === 'run') {
    openLogModal();
    return;
  }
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
  const prevTab = state.activeTab;
  state.activeTab = tabName;
  syncPhaseNavigation(tabName);
  qsa('#workspace-monthly .subtab-btn').forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  qsa('#workspace-monthly .tab-panel').forEach((panel) => {
    panel.classList.toggle('active', panel.id === `tab-${tabName}`);
  });
  if (tabName !== prevTab) {
    window.scrollTo({ top: 0, behavior: 'auto' });
  }
  if (tabName === 'step1') loadStep1();
  else if (tabName === 'plan') loadPlanDetail();
  else if (tabName === 'alloc') loadStep3();
  else if (tabName === 'step4') loadStep4();
  else if (tabName === 'step5') loadStep5();
  else if (tabName === 'step6') loadStep6();
  else if (tabName === 'step7') loadStep7();
  else if (tabName === 'step8') loadStep8();
  else if (tabName === 'step9') loadStep9();
  else if (tabName === 'step10') loadStep10();
  else if (tabName === 'step11') loadStep11();
  else if (tabName === 'results') loadResults();
  syncResumeBannerCta();
  loadMonthlyResumeSummary();
}

function renderStatusMeta() {
  if (!statusMeta) return;
  if (state.running && state.activeTool) {
    statusMeta.textContent = `${state.activeTool} をこの画面のまま実行中です`;
    return;
  }
  if (state.activeTool) {
    statusMeta.textContent = `対象: ${state.activeTool}`;
    return;
  }
  statusMeta.textContent = '';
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
  updateLogModalStatus();
}

function setProgress({ countsText, percent }) {
  state.lastProgressText = countsText || '完了件数: 0 / 0';
  if (progressCount) progressCount.textContent = state.lastProgressText;
  if (progressBar) progressBar.style.width = `${percent}%`;
  updateLogModalStatus();
}

function setRunning({ running, activeTool }) {
  state.running = running;
  state.activeTool = activeTool;
  if (running) {
    state.runBannerVisible = true;
    state.lastRunError = false;
  }
  if (runtimeRunStrip) {
    runtimeRunStrip.classList.toggle('hidden', !running);
  }
  if (headerStatusText) {
    headerStatusText.textContent = running ? `実行中: ${activeTool || 'ツール'}` : '待機中';
  }
  if (stopBtn) stopBtn.disabled = !running;
  if (forceStopBtn) forceStopBtn.disabled = !running;
  renderStatusMeta();
  syncInlineRunBanner();
  updateLogModalStatus();
}

function appendLog(text) {
  if (!logLines || !logContainer) return;
  const lines = text.replace(/\r/g, '').split('\n');
  const timeRegex = /^\[(\d{2}:\d{2}:\d{2})\]\s*/;
  const msRegex = /\b\d+(?:\.\d+)?ms\b/g;
  let latestPreview = '';
  lines.forEach((line, index) => {
    if (!line && index === lines.length - 1) return;
    if (line.trim()) latestPreview = line.trim();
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
  if (latestPreview && inlineLogPreview) {
    inlineLogPreview.textContent = latestPreview;
  }
  logContainer.scrollTop = logContainer.scrollHeight;
}

function clearLog() {
  if (logLines) logLines.innerHTML = '';
  if (inlineLogPreview) inlineLogPreview.textContent = '';
}

async function onToolFinished(payload) {
  const filename = payload && payload.filename ? payload.filename : '';
  const returnCode = payload && typeof payload.returnCode === 'number' ? payload.returnCode : 0;
  state.lastRunError = returnCode !== 0;
  const runYm = (payload && payload.targetYm) || state.targetYm;
  const isCurrentYm = runYm === state.targetYm;
  const allocPhase = payload && payload.allocPhase ? payload.allocPhase : '';
  if (filename === 'tools/申込数取得.py') {
    if (isCurrentYm) {
      await loadPlanDetail();
      await loadStep6();
    }
  } else if (filename === 'tools/アカウント期限確認.py') {
    if (returnCode === 0) {
      try {
        await window.pywebview.api.retry_writeback(null);
      } catch (_) {}
    }
    await loadAccountWorkspaceSummary();
    if (isCurrentYm) await loadStep1();
    if (state.activeWorkspace === 'accounts') {
      await loadRosterAccounts();
      await loadRenewals();
      await loadWritebackStatus();
    }
    if (isCurrentYm) await loadPlanDetail();
  } else if (filename === 'tools/抽選申し込み.py') {
    if (isCurrentYm) {
      await loadStep4();
      await loadStep7();
    }
  } else if (filename === 'tools/申し込み内容確認.py') {
    const wfStep = (payload && payload.workflowStep) || '';
    const isNightReconcile = wfStep
      ? wfStep === 'step7'
      : (
          allocPhase === 'night' ||
          (allocPhase === 'all' && Boolean(state.lastToolContext && state.lastToolContext.tab === 'step7'))
        );
    if (returnCode === 0) {
      try {
        if (isNightReconcile) {
          await window.pywebview.api.reconcile_night_changes(runYm);
        } else {
          await window.pywebview.api.reconcile_evening_applications(runYm);
        }
      } catch (_) {}
    }
    if (isCurrentYm) {
      await loadStep5();
      await loadStep7();
    }
  } else if (filename === 'tools/抽選当落.py') {
    if (returnCode === 0) {
      try {
        await window.pywebview.api.reconcile_lottery_outcomes(runYm);
      } catch (_) {}
    }
    if (isCurrentYm) await loadStep8();
  } else if (filename === 'tools/当選確定.py') {
    if (isCurrentYm) await loadStep10();
  } else if (filename === 'tools/予約確認.py') {
    if (returnCode === 0) {
      try {
        await window.pywebview.api.reconcile_reservations(runYm);
      } catch (_) {}
    }
    if (isCurrentYm) await loadStep11();
  }
  if (isCurrentYm && state.activeTab === 'results') {
    await loadResults();
  }
  await loadMonthlyResumeSummary();
  syncInlineRunBanner();
  updateLogModalStatus();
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
  return new Promise((resolve) => {
    const ok = qs('alert-ok');
    const finish = () => {
      ok.onclick = null;
      resolve();
    };
    ok.onclick = () => {
      hideModal('alert-modal');
      finish();
    };
    showModal('alert-modal', finish);
  });
}

async function showConfirm(title, summary, intro, opts = {}) {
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
  const detailsWrap = qs('confirm-details-wrap');
  const details = (opts && Array.isArray(opts.details)) ? opts.details : [];
  if (detailsWrap) {
    if (details.length) {
      const lbl = (opts && opts.detailsLabel) || `対象明細を表示（${details.length}件）`;
      detailsWrap.innerHTML = renderCollapsibleDetails(lbl, details);
      detailsWrap.classList.remove('hidden');
    } else {
      detailsWrap.innerHTML = '';
      detailsWrap.classList.add('hidden');
    }
  }
  const ok = qs('confirm-ok');
  ok.textContent = (opts && opts.confirmLabel) || '実行';
  return new Promise((resolve) => {
    const cancel = qs('confirm-cancel');
    const cleanup = () => {
      ok.onclick = null;
      cancel.onclick = null;
      ok.textContent = '実行';
      if (detailsWrap) {
        detailsWrap.innerHTML = '';
        detailsWrap.classList.add('hidden');
      }
    };
    ok.onclick = () => {
      hideModal('confirm-modal');
      cleanup();
      resolve(true);
    };
    cancel.onclick = () => {
      hideModal('confirm-modal');
      cleanup();
      resolve(false);
    };
    showModal('confirm-modal', () => {
      cleanup();
      resolve(false);
    });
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

async function showCounts(preferredMode = 'evening') {
  return new Promise((resolve) => {
    const buttons = qsa('#counts-modal [data-counts]');
    qsa('#counts-modal .choice-btn[data-counts]').forEach((btn) => {
      setButtonPrimary(btn, btn.dataset.counts === preferredMode);
    });
    const cleanup = () => {
      buttons.forEach((btn) => btn.removeEventListener('click', handler));
    };
    const handler = (event) => {
      const choice = event.currentTarget.dataset.counts;
      cleanup();
      hideModal('counts-modal');
      resolve(choice === 'cancel' ? null : choice);
    };
    buttons.forEach((btn) => btn.addEventListener('click', handler));
    showModal('counts-modal', () => {
      cleanup();
      resolve(null);
    });
  });
}

function currentRunOptions(extraOptions = {}) {
  return {
    target_ym: state.targetYm,
    alloc_phase: 'all',
    confirm_win_mode: qs('confirm-win-mode-select') ? qs('confirm-win-mode-select').value : 'capture',
    ...extraOptions,
  };
}

async function handleToolClick(tool, _switchToRunTab = false, extraOptions = {}) {
  if (state.running) {
    await showAlert('実行中', '既に実行中です。完了までお待ちください。');
    return;
  }
  const { presetCountsMode, preferredCountsMode, ...runExtra } = extraOptions || {};
  let countsMode = presetCountsMode || null;
  if (tool.requiresCountsMode && !countsMode) {
    countsMode = await showCounts(preferredCountsMode || 'evening');
    if (!countsMode) return;
  }
  const options = currentRunOptions(runExtra);
  if (runExtra.confirm_win_mode && qs('confirm-win-mode-select')) {
    qs('confirm-win-mode-select').value = runExtra.confirm_win_mode;
  }
  const prep = await window.pywebview.api.prepare_run(tool.filename, countsMode, options);
  if (!prep.ok) {
    await showAlert(prep.title || 'エラー', prep.message || '実行できませんでした。');
    return;
  }
  const confirmed = await showConfirm('実行確認', prep.summary, '以下の内容で実行しますか？', {
    confirmLabel: prep.confirm_label || '実行',
    details: prep.details || [],
    detailsLabel: prep.details_label || '',
  });
  if (!confirmed) return;
  state.lastToolContext = {
    workspace: state.activeWorkspace,
    tab: state.activeTab,
    filename: tool.filename,
    toolName: tool.name,
  };
  const result = await window.pywebview.api.run_tool(tool.filename, countsMode, options);
  if (!result.ok) {
    state.lastToolContext = null;
    await showAlert(result.title || 'エラー', result.message || '実行できませんでした。');
    return;
  }
  state.runBannerVisible = true;
  state.lastRunError = false;
  if (inlineLogPreview) {
    inlineLogPreview.textContent = `${tool.name} を開始しています...`;
  }
  syncInlineRunBanner();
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

function clearStep1SyncError() {
  const box = qs('step1-sync-error-banner');
  if (!box) return;
  box.innerHTML = '';
  box.classList.add('hidden');
}

function renderStep1SyncError(res, retryFn) {
  const box = qs('step1-sync-error-banner');
  if (!box) return;
  const msg = (res && res.message) || '名簿の読み込みに失敗しました。設定はそのまま保持されています。';
  box.innerHTML = `
    <div class="callout-body">
      <div class="callout-header-row">
        <span>${escapeHtml(msg)}</span>
        <div class="toolbar-actions">
          <button type="button" class="btn btn-primary btn-sm" id="step1-sync-retry-btn">再試行</button>
          <button type="button" class="btn btn-ghost btn-sm" id="step1-sync-config-btn">接続設定を確認</button>
        </div>
      </div>
    </div>`;
  box.classList.remove('hidden');
  const retryBtn = qs('step1-sync-retry-btn');
  if (retryBtn && typeof retryFn === 'function') retryBtn.addEventListener('click', retryFn);
  const cfgBtn = qs('step1-sync-config-btn');
  if (cfgBtn) cfgBtn.addEventListener('click', () => openFixedRosterModal());
}

// === WORKSPACE 1 / STEP 1: MONTHLY ACCOUNT VERIFICATION (Matches account-month-light.png) ===
function renderStep1(data) {
  state.step1Data = data;
  const c = data.counts || {};
  const wb = data.writeback_counts || {};
  const rows = data.rows || [];
  const monthClosed = Boolean(data.month_closed || (data.plan && data.plan.month_closed_at));
  if (qs('step1-sync-roster-btn')) qs('step1-sync-roster-btn').disabled = monthClosed;
  if (qs('step1-recheck-selected-btn')) qs('step1-recheck-selected-btn').disabled = monthClosed;
  if (monthClosed && qs('step1-primary-btn')) {
    const curAct = qs('step1-primary-btn').dataset.step1Action || '';
    if (curAct !== 'go_step2') qs('step1-primary-btn').disabled = true;
  } else if (qs('step1-primary-btn')) {
    qs('step1-primary-btn').disabled = false;
  }

  const subEl = qs('step1-subtitle');
  if (subEl) {
    subEl.textContent = `${formatYmLabel(data.target_ym)} 利用分`;
  }

  const summaryTitle = qs('step1-checked-summary');
  if (summaryTitle) {
    const manualExclTotal = rows.filter((r) => Boolean(r.manual_excluded)).length;
    const unverifiedTotal = c.unverified || 0;
    const verifiedOnly = Math.max(0, (c.checked || 0) - manualExclTotal);
    summaryTitle.textContent = manualExclTotal > 0 && unverifiedTotal === 0
      ? `確認済み ${verifiedOnly} / ${c.total_roster || 0}人（手動除外 ${manualExclTotal}人）`
      : `確認済み ${c.checked || 0} / ${c.total_roster || 0}人`;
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
    availParts.push(`有効期限内・停止なし（今月の持ち票 ${c.total_votes || 0}票）`);
    if (c.reserved_night_accounts > 0) {
      availParts.push(`指定夜温存 ${c.reserved_night_accounts}人（${c.night_reserved_votes || 0}票）`);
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
      const reserveNote =
        (c.reserved_night_accounts || 0) > 0
          ? `（うち指定夜温存 ${c.reserved_night_accounts}人・${c.night_reserved_votes || 0}票）`
          : '';
      reserveLine.textContent = `今月の持ち票: ${c.total_votes || 0}票（${c.available || 0}人 × 2票）${reserveNote}。夜に残す票数は ② で調整します。`;
    } else {
      reserveLine.textContent = '';
    }
  }
  if (nextHint) {
    if (data.stage === 'partial') {
      nextHint.textContent = `残り ${c.pending_recheck || 0}人を確認すると ② の持ち票が確定します。`;
    } else if (data.stage === 'zero_available') {
      nextHint.textContent = '利用できる名義がありません。「名簿・更新依頼を確認」から確認してください。';
    } else if (data.stage === 'no_roster') {
      nextHint.textContent = 'まず固定名簿スプレッドシートを読み込みます。';
    } else {
      nextHint.textContent = '';
    }
  }

  const primaryBtn = qs('step1-primary-btn');
  const gotoStep2Btn = qs('step1-goto-step2-btn');
  const footerStatus = qs('step1-footer-status');
  const isStep1Ready = data.stage === 'ready_for_step2';

  if (primaryBtn && data.next_action) {
    if (isStep1Ready) {
      primaryBtn.classList.add('hidden');
      primaryBtn.dataset.step1Action = 'go_step2';
    } else {
      primaryBtn.classList.remove('hidden');
      if (data.stage === 'no_roster') {
        primaryBtn.textContent = '名簿を読み込む';
        primaryBtn.dataset.step1Action = 'sync_roster';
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
  }
  if (gotoStep2Btn) {
    gotoStep2Btn.disabled = !isStep1Ready;
    setButtonPrimary(gotoStep2Btn, isStep1Ready);
  }
  if (footerStatus) {
    if (isStep1Ready) {
      footerStatus.textContent = `全員確認済み・今月の持ち票 ${c.total_votes || 0}票（${c.available || 0}人 × 2票）`;
    } else if (data.stage === 'no_roster') {
      footerStatus.textContent = 'まず固定名簿を読み込んでください';
    } else if (data.stage === 'zero_available') {
      footerStatus.textContent = '利用可能な名義が0人のため、名簿・更新依頼を確認してください';
    } else {
      footerStatus.textContent = `残り ${c.pending_recheck || 0}人を確認すると ② へ進めます`;
    }
  }

  // Only auto-expand member table when partial/blocked or user explicitly opened it
  const shouldAutoOpen = data.stage === 'partial' || data.stage === 'zero_available' || (c.needs_review || 0) > 0;
  const openList = state.step1ListOpen === null ? shouldAutoOpen : state.step1ListOpen;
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
        ? '名簿がありません。「アカウント管理で名簿を読み込む」から固定名簿を取り込んでください。'
        : '条件に一致するアカウントがありません。';
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--text-secondary);padding:24px;">${emptyMsg}</td></tr>`;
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

      const reserveBadge = r.reserve_for_night
        ? ' <span class="ds-badge ds-badge-info" style="margin-left:4px;">夜温存指定</span>'
        : '';
      const unreserveBtn = r.reserve_for_night
        ? '<button type="button" class="btn btn-quiet btn-sm step1-unreserve-btn">温存解除</button>'
        : '';

      return `<tr data-user-id="${escapeHtml(r.user_id)}" class="${checked ? 'is-selected-row' : ''}">
        <td><input type="checkbox" class="step1-row-check" ${checked} aria-label="${escapeHtml(r.owner_name || r.user_id)} を選択" /></td>
        <td>
          <div class="cell-primary">${escapeHtml(r.owner_name || '(名義未設定)')}</div>
          <div class="cell-subline cell-mono">${escapeHtml(r.user_id)}${r.referrer ? ` ／ ${escapeHtml(r.referrer)}` : ''}</div>
        </td>
        <td>${stateBadge(r.check_state)}${reserveBadge}</td>
        <td>
          <div class="cell-num">${escapeHtml(formatDateSlash(expText))} ${expSub ? `<span class="muted-text step1-days-sub">${escapeHtml(expSub)}</span>` : ''}</div>
          ${penLine}
        </td>
        <td class="cell-wrap">
          <div>${escapeHtml(r.reason || '-')}</div>
          <div class="cell-subline cell-num">${escapeHtml(checkedTime)}</div>
        </td>
        <td>
          <div class="toolbar-actions">
            <button type="button" class="btn btn-ghost btn-sm step1-recheck-btn">再確認</button>
            <button type="button" class="btn btn-ghost btn-sm step1-excl-btn">${manualExcl ? '復帰' : '手動除外'}</button>
            ${unreserveBtn}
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
    const unresBtn = tr.querySelector('.step1-unreserve-btn');
    if (unresBtn) {
      unresBtn.addEventListener('click', async () => {
        await window.pywebview.api.update_monthly_step1_account(state.targetYm, uid, {
          reserve_for_night: false,
        });
        await loadStep1();
      });
    }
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

  const configBtn = qs('roster-config-btn');
  if (configBtn) {
    configBtn.classList.toggle('hidden', Boolean(rc.tab_name));
  }

  const rosterCount = qs('roster-tab-count');
  if (rosterCount) {
    rosterCount.textContent = String(summary.in_roster_count || 0);
  }

  const renBadge = qs('renewals-tab-badge');
  const navRenBadge = qs('nav-renewals-badge');
  const renTotal = Number(summary.renewal_total_count || 0);
  if (renBadge) {
    renBadge.textContent = String(renTotal);
    renBadge.classList.toggle('hidden', renTotal === 0);
  }
  if (navRenBadge) {
    navRenBadge.textContent = String(renTotal);
    navRenBadge.classList.toggle('hidden', renTotal === 0);
  }

  const wbBadge = qs('writeback-tab-badge');
  const wbUnres = Number(wb.unresolved || 0);
  if (wbBadge) {
    wbBadge.textContent = String(wbUnres);
    wbBadge.classList.toggle('hidden', wbUnres === 0);
  }

  const inRosterCount = Number(summary.in_roster_count || 0);
  const verifyAllBtn = qs('roster-verify-all-btn');
  const rosterSyncBtn = qs('roster-sync-btn');
  if (verifyAllBtn) {
    verifyAllBtn.disabled = inRosterCount === 0;
    setButtonPrimary(verifyAllBtn, inRosterCount > 0);
  }
  if (rosterSyncBtn) {
    setButtonPrimary(rosterSyncBtn, inRosterCount === 0);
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
        ? 'まだ名簿が読み込まれていません。上の「名簿を読み込む」から固定タブを取り込んでください。'
        : '条件に一致するアカウントがありません。';
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--text-secondary);padding:24px;">${emptyMsg}</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((a) => {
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
          const period = a.penalty_status.replace(/^一時停止(?:期間)?中[：:]?\s*/, '').replace(/～/g, '〜').trim();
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

      return `<tr data-user-id="${escapeHtml(a.user_id)}">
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
    const acc = filtered.find((x) => x.user_id === uid);
    if (!acc) return;
    tr.addEventListener('click', () => {
      const reqLabel =
        acc.request_status === 'requested'
          ? '依頼済み'
          : acc.renewal_category === 'due_soon' || acc.renewal_category === 'expired'
            ? '未依頼'
            : '対象外';
      const expText = acc.expiry_date ? `${acc.expiry_date}${acc.renewal_label ? `（${acc.renewal_label}）` : ''}` : '不明';
      showDetailModal(
        `${acc.owner_name || uid} の詳細`,
        [
          ['会員番号', `<span class="cell-mono">${escapeHtml(acc.user_id)}</span>`],
          ['有効期限', escapeHtml(expText)],
          ['ペナルティ', escapeHtml(acc.penalty_status || 'なし')],
          ['紹介者', escapeHtml(acc.referrer || '未登録')],
          ['更新依頼', escapeHtml(reqLabel)],
          ['最終確認', escapeHtml(formatShortTimestamp(acc.last_checked_at) || '未確認')],
        ],
        [
          {
            label: 'この人だけ再確認',
            cls: 'btn btn-primary btn-sm',
            onClick: () => startLimitVerification([uid], ''),
          },
        ]
      );
    });
  });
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

  const requestedIds = Array.from(
    new Set(
      (data.groups || [])
        .flatMap((g) => g.members || [])
        .filter((m) => m.request_status === 'requested' && m.user_id)
        .map((m) => m.user_id)
    )
  );
  state.renewalRequestedIds = requestedIds;
  const batchRecheckBtn = qs('renewals-recheck-requested-btn');
  if (batchRecheckBtn) {
    batchRecheckBtn.classList.toggle('hidden', requestedIds.length === 0);
    batchRecheckBtn.textContent = `依頼済みをまとめて確認（${requestedIds.length}人）`;
  }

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
                      <button type="button" class="btn btn-ghost btn-sm ren-mark-btn">依頼済みにする</button>
                      <button type="button" class="link-inline ren-detail-btn" style="margin-left:4px;">詳細</button>
                    </div>`;

              return `<tr data-user-id="${escapeHtml(m.user_id)}" data-expiry="${escapeHtml(m.expiry_date)}">
                <td>
                  <div class="cell-primary">${escapeHtml(m.owner_name || '-')}</div>
                  ${nameNotes.join('')}
                </td>
                <td>
                  <div class="cell-num">${escapeHtml(formatDateSlash(m.expiry_date))}</div>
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
                ['依頼状況', memberObj.request_status === 'requested' ? `依頼済み（${escapeHtml(formatShortTimestamp(memberObj.requested_at) || '-')}）` : '未依頼'],
                ['最終確認', escapeHtml(formatShortTimestamp(memberObj.last_checked_at) || '未確認')],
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
            <td class="cell-num">${escapeHtml(formatShortTimestamp(u.last_checked_at) || '未確認')}</td>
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
  const monthClosed = Boolean(data.month_closed || (plan && plan.month_closed_at));

  const totalAvailVotes = sum.total_available_votes !== undefined ? sum.total_available_votes : ((s1.available_accounts || 0) * 2);
  const plannedVotes = sum.planned_evening_votes || 0;
  const nightRemainVotes =
    sum.night_remaining_votes !== undefined
      ? sum.night_remaining_votes
      : Math.max(0, totalAvailVotes - plannedVotes);

  // Subline
  const subEl = qs('step2-subtitle');
  if (subEl) {
    const provText = s1.is_provisional ? '（暫定）' : '';
    const gotoHtml = s1.is_provisional ? '　<button type="button" id="step2-goto-step1-btn" class="link-inline">① 名義確認へ</button>' : '';
    subEl.innerHTML = `${escapeHtml(formatYmLabel(data.target_ym))} 利用分${provText}　／　利用可能 <strong class="tabular-nums">${s1.available_accounts || 0}人</strong>（今月の持ち票 <strong class="tabular-nums">${totalAvailVotes}票</strong>）${gotoHtml}`;
    const gotoBtn = qs('step2-goto-step1-btn');
    if (gotoBtn) gotoBtn.addEventListener('click', () => switchTab('step1'));
  }

  // Summary strip
  const metricsEl = qs('step2-summary-metrics');
  if (metricsEl) {
    const reserveNote = (sum.night_reserved_votes || 0) > 0 ? ` <span class="muted-text">(うち指定温存 ${sum.night_reserved_votes}票)</span>` : '';
    metricsEl.innerHTML = `
      <span>今月の持ち票 <strong class="tabular-nums">${totalAvailVotes}票</strong> <span class="muted-text">(${s1.available_accounts || 0}人)</span></span>
      <span>夕方計画 <strong class="tabular-nums">${plannedVotes}票</strong></span>
      <span class="step2-budget-night">夜に残る票 <strong class="tabular-nums">${(sum.month_deficit || 0) > 0 ? 0 : nightRemainVotes}票</strong>${reserveNote}</span>
    `;
  }
  const step1ZeroPending = Boolean(
    s1.is_provisional && (s1.evening_accounts || 0) === 0 && (s1.pending_recheck || 0) > 0
  );
  const remBadge = qs('step2-remaining-badge');
  if (remBadge) {
    if (step1ZeroPending) {
      remBadge.className = 'ds-badge ds-badge-warn';
      remBadge.textContent = '①確認待ち（暫定）';
    } else if ((sum.month_deficit || 0) > 0) {
      remBadge.className = 'ds-badge ds-badge-danger';
      remBadge.textContent = `${sum.month_deficit}票超過`;
    } else {
      remBadge.className = 'ds-badge ds-badge-ok';
      remBadge.textContent = `夜に残る票 ${nightRemainVotes}票`;
    }
  }

  // Alerts strip (same-time conflicts, provisional Step 1, Step 1 change after handoff, locked allocation impacts)
  const alertsEl = qs('step2-alerts-area');
  if (alertsEl) {
    const boxes = [];
    if (step1ZeroPending) {
      boxes.push(`
        <div class="ds-callout ds-callout-warn">
          <div class="callout-body">
            <div class="callout-header-row">
              <span>①の名義確認が未完了のため（未確認・要確認 ${s1.pending_recheck}人）、現在の夕方対象者が <strong>0人（暫定）</strong> になっています。先に ① を完了すると、上限や不足の判定が正しく表示されます。</span>
              <button type="button" class="btn btn-primary btn-sm" data-goto-step="step1">① 名義確認へ進む</button>
            </div>
          </div>
        </div>`);
    } else {
      if (s1.is_provisional) {
        boxes.push(`
          <div class="ds-callout ds-callout-warn">
            <div class="callout-body">
              <div class="callout-header-row">
                <span>①に未確認・要確認が ${s1.pending_recheck || 0}人 残っているため、現在の人数（夕方 ${sum.evening_capacity || 0}票）は暫定です。全員確認が完了するまで③への確定は保留されます。</span>
                <button type="button" class="btn btn-ghost btn-sm" data-goto-step="step1">① 名義確認へ進む</button>
              </div>
            </div>
          </div>`);
      }
      const conflicts = sum.time_slot_conflicts || [];
      if (conflicts.length === 1) {
        const conf = conflicts[0];
        boxes.push(`
          <div class="ds-callout ds-callout-danger">
            <div class="callout-body">
              <span>同時刻の人数の上限超過: ${escapeHtml(conf.date_label)} ${escapeHtml(conf.slot_label)} の計画合計 ${conf.planned_votes}票（${escapeHtml(conf.parks.join(' / '))}）が夕方の対象者 ${conf.limit_accounts}人 を ${conf.deficit}票 超えています。同じ公園への合算や票数の見直しを行ってください。</span>
            </div>
          </div>`);
      } else if (conflicts.length >= 2) {
        const limitAcc = conflicts[0].limit_accounts || 0;
        const detailItems = conflicts.map(
          (conf) => `${conf.date_label} ${conf.slot_label}: ${conf.planned_votes}票（${conf.parks.join(' / ')}） → ${conf.deficit}票超過`
        );
        boxes.push(`
          <div class="ds-callout ds-callout-danger">
            <div class="callout-body">
              <span>同時刻の人数上限を超えている枠が ${conflicts.length}件 あります（夕方の対象者 ${limitAcc}人 を超過）。同じ公園への合算や票数の見直しを行ってください。</span>
              ${renderCollapsibleDetails(`内訳（${conflicts.length}件）を表示`, detailItems)}
            </div>
          </div>`);
      }
    }
    if (val.step1_changed_since_handoff) {
      boxes.push(`
        <div class="ds-callout ds-callout-warn">
          <div class="callout-body"><span>前回の③への引き継ぎ後、①の利用可能者が変更されました。計画票数と「③ 割り振りへ進む」を再確認してください。</span></div>
        </div>`);
    }
    const impacts = val.locked_impacts || [];
    if (impacts.length === 1) {
      boxes.push(`
        <div class="ds-callout ds-callout-warn">
          <div class="callout-body"><span>固定割り振りへの影響: ${escapeHtml(impacts[0])}</span></div>
        </div>`);
    } else if (impacts.length >= 2) {
      boxes.push(`
        <div class="ds-callout ds-callout-warn">
          <div class="callout-body">
            <span>固定割り振りへの影響が ${impacts.length}件 あります。</span>
            ${renderCollapsibleDetails(`影響の内訳（${impacts.length}件）を表示`, impacts)}
          </div>
        </div>`);
    }
    if (monthClosed) {
      boxes.unshift(`
        <div class="ds-callout ds-callout-info">
          <div class="callout-body"><span>この対象月は月締め完了済みのため計画を変更できません（翌月に切り替えて編集してください）。</span></div>
        </div>`);
    }
    if (boxes.length) {
      alertsEl.innerHTML = boxes.join('');
      alertsEl.classList.remove('hidden');
      bindGotoStepButtons(alertsEl);
    } else {
      alertsEl.innerHTML = '';
      alertsEl.classList.add('hidden');
    }
  }

  ['day-add-wed-fri-btn', 'step2-toggle-add-btn', 'plan-apply-rec-btn', 'step2-handoff-footer-btn', 'plan-save-settings-btn', 'plan-fetch-counts-btn'].forEach((id) => {
    if (qs(id)) qs(id).disabled = monthClosed;
  });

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
  const hasEvents = events.length > 0;
  let hasAnyFetchedCount = false;
  let hasRecFillable = false;
  events.forEach((ev) => {
    ['5', '6'].forEach((srStr) => {
      const slot = ev.slots && ev.slots[srStr];
      if (!slot || Number(slot.effective_desired_courts || 0) <= 0) return;
      const cmps = slot.comparisons || {};
      if (Object.values(cmps).some((cmp) => cmp && cmp.status === 'ok')) {
        hasAnyFetchedCount = true;
      }
      if (
        ev.selected_park_code &&
        (!slot.is_merged || slot.is_merge_primary) &&
        (slot.planned_votes === null || slot.planned_votes === undefined) &&
        cmps[ev.selected_park_code] &&
        cmps[ev.selected_park_code].status === 'ok'
      ) {
        hasRecFillable = true;
      }
    });
  });
  const step2Primary = !hasEvents
    ? 'bulk_add'
    : !hasAnyFetchedCount && (sum.blank_slot_count || 0) > 0
      ? 'fetch'
      : hasRecFillable
        ? 'apply_rec'
        : val.can_handoff
          ? 'handoff'
          : null;
  setButtonPrimary(qs('day-add-wed-fri-btn'), step2Primary === 'bulk_add');
  setButtonPrimary(qs('plan-fetch-counts-btn'), step2Primary === 'fetch');
  setButtonPrimary(qs('plan-apply-rec-btn'), step2Primary === 'apply_rec');
  setButtonPrimary(qs('step2-handoff-footer-btn'), step2Primary === 'handoff');
  if (eventsContainer) {
    if (!events.length) {
      eventsContainer.innerHTML = `
        <div class="ledger-card card-pad" style="text-align:center;color:var(--text-secondary);">
          練習日がまだありません。上の「1. 日程（水・金を一括追加 / + 日程を追加）」から登録してください。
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
        if (monthClosed) {
          card.querySelectorAll('.park-choice-btn, .step2-court-select, .step2-vote-input, .step2-confirm-vote-btn, .step2-edit-event-btn, .step2-del-event-btn').forEach((el) => {
            el.disabled = true;
          });
          return;
        }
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

  // Footer summary & visibility
  const footerBar = qs('step2-footer-bar');
  const footerHandoffBtn = qs('step2-handoff-footer-btn');
  if (footerBar) footerBar.classList.toggle('hidden', events.length === 0);
  if (footerHandoffBtn) footerHandoffBtn.classList.toggle('hidden', events.length === 0);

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
      unresBtn.textContent = `全 ${sum.positive_slot_count || 0}枠の準備完了 ／ 夜に残る票 ${nightRemainVotes}票`;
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
  if (state.step2FormMode === 'edit') {
    if (!filtered.length) {
      noticeEl.textContent = 'この日の予定を編集しています（他の公園の予定はありません）。';
    } else {
      const names = filtered.map((x) => x.park_name).join('・');
      noticeEl.textContent = `同日に ${names} の予定もあります（このまま編集して保存できます）。`;
    }
    return;
  }
  if (!filtered.length) {
    noticeEl.textContent = 'この日の登録済み予定はまだありません。';
  } else {
    const names = filtered.map((x) => x.park_name).join('・');
    noticeEl.textContent = `登録済み ${names}。今の予定を残して追加します。`;
  }
}

async function submitUpdateStep2Event(eventId, patch, confirmMerge = false) {
  if (state.step2Data && (state.step2Data.month_closed || (state.step2Data.plan && state.step2Data.plan.month_closed_at))) {
    await showAlert('月締め済み', 'この対象月は月締め完了済みのため変更できません。');
    await loadPlanDetail();
    return;
  }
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

  const step1ZeroPending = Boolean(
    s1.is_provisional && (s1.evening_accounts || 0) === 0 && (s1.pending_recheck || 0) > 0
  );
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

  const totalModalVotes = sum.total_available_votes !== undefined ? sum.total_available_votes : ((s1.available_accounts || 0) * 2);
  const nightRemModal =
    sum.night_remaining_votes !== undefined
      ? sum.night_remaining_votes
      : Math.max(0, totalModalVotes - (sum.planned_evening_votes || 0));

  let html = `
    <div class="detail-kv-list">
      <div class="detail-k">対象利用月</div><div class="detail-v">${escapeHtml(formatYmLabel(data.target_ym))}</div>
      <div class="detail-k">今月の持ち票</div><div class="detail-v">${s1.available_accounts || 0}人（合計 ${totalModalVotes}票）</div>
      <div class="detail-k">夕方計画 / 夜残票</div><div class="detail-v"><strong>夕方 ${sum.planned_evening_votes || 0}票</strong> ／ 夜に残る票 <strong>${nightRemModal}票</strong></div>
    </div>
  `;

  if (rowsSummary) {
    html += `<ul class="modal-list" style="margin:0;">${rowsSummary}</ul>`;
  }
  if (blockers.length) {
    const slotConfs = blockers.filter((b) => b.type === 'slot_conflict');
    const monthDefs = blockers.filter((b) => b.type === 'month_deficit');
    const otherBlockers = blockers.filter((b) => b.type !== 'slot_conflict' && b.type !== 'month_deficit');
    const bulletItems = [];
    const derivedMessages = [];
    otherBlockers.forEach((b) => bulletItems.push(`<li>${escapeHtml(b.message)}</li>`));
    if (step1ZeroPending) {
      monthDefs.forEach((b) => derivedMessages.push(b.message));
      slotConfs.forEach((b) => derivedMessages.push(b.message));
    } else {
      monthDefs.forEach((b) => bulletItems.push(`<li>${escapeHtml(b.message)}</li>`));
      if (slotConfs.length === 1) {
        bulletItems.push(`<li>${escapeHtml(slotConfs[0].message)}</li>`);
      } else if (slotConfs.length >= 2) {
        bulletItems.push(
          `<li>同時刻の人数上限を超えている枠が ${slotConfs.length}件 あります（② 計画で調整が必要です）。${renderCollapsibleDetails(`内訳（${slotConfs.length}件）を表示`, slotConfs.map((b) => b.message))}</li>`
        );
      }
    }
    const derivedHtml = derivedMessages.length
      ? renderCollapsibleDetails(`①未完了に伴う暫定チェック（${derivedMessages.length}件）`, derivedMessages)
      : '';
    html += `<div class="ds-callout ds-callout-danger"><div class="callout-body"><div class="callout-title">③へ渡せない理由</div><ul class="callout-list">${bulletItems.join('')}</ul>${derivedHtml}</div></div>`;
  }
  if (warnings.length) {
    if (warnings.length >= 4) {
      html += `<div class="ds-callout ds-callout-warn"><div class="callout-body"><div class="callout-title">確認事項（${warnings.length}件）</div><div>先頭: ${escapeHtml(warnings[0])}</div>${renderCollapsibleDetails(`すべて表示 (${warnings.length}件)`, warnings)}</div></div>`;
    } else {
      html += `<div class="ds-callout ds-callout-warn"><div class="callout-body"><div class="callout-title">確認事項</div><ul class="callout-list">${warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join('')}</ul></div></div>`;
    }
  }
  if (body) body.innerHTML = html;
  if (commitBtn) commitBtn.disabled = !val.can_handoff;
  showModal('handoff-modal');
}

async function loadPlanDetail() {
  const res = await window.pywebview.api.get_step2_state(state.targetYm);
  if (res && res.ok) renderStep2(res);
}

// === MONTHLY RESUME SUMMARY & STEPPER ===
const STEP_NUM_TO_TAB = {
  1: 'step1',
  2: 'plan',
  3: 'alloc',
  4: 'step4',
  5: 'step5',
  6: 'step6',
  7: 'step7',
  8: 'step8',
  9: 'step9',
  10: 'step10',
  11: 'step11',
};

const PHASE_STEPS = {
  prep: ['step1', 'plan', 'alloc', 'step4', 'step5'],
  night: ['step6', 'step7'],
  results_phase: ['step8', 'step9', 'step10', 'step11'],
};

const TAB_TO_PHASE = {
  step1: 'prep',
  plan: 'prep',
  alloc: 'prep',
  step4: 'prep',
  step5: 'prep',
  step6: 'night',
  step7: 'night',
  step8: 'results_phase',
  step9: 'results_phase',
  step10: 'results_phase',
  step11: 'results_phase',
};

const PHASE_STEP_NUMS = {
  prep: [1, 2, 3, 4, 5],
  night: [6, 7],
  results_phase: [8, 9, 10, 11],
};

function syncPhaseNavigation(tabName) {
  const substepBar = qs('monthly-substep-bar');
  if (tabName === 'results') {
    qsa('.phase-btn').forEach((btn) => {
      btn.classList.remove('active');
      btn.setAttribute('aria-selected', 'false');
    });
    if (substepBar) substepBar.classList.add('hidden');
    return;
  }
  const phase = TAB_TO_PHASE[tabName] || 'prep';
  state.activePhase = phase;
  state.lastTabByPhase[phase] = tabName;
  if (substepBar) {
    substepBar.classList.remove('hidden');
    substepBar.querySelectorAll('[data-step-phase]').forEach((btn) => {
      btn.classList.toggle('hidden', btn.dataset.stepPhase !== phase);
    });
  }
  qsa('.phase-btn').forEach((btn) => {
    const active = btn.dataset.phase === phase;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', active ? 'true' : 'false');
  });
}

function syncResumeBannerCta() {
  const banner = qs('monthly-resume-banner');
  const ctaBtn = qs('resume-cta-btn');
  if (!state.resumeSummary) {
    if (banner) banner.classList.add('hidden');
    if (ctaBtn) ctaBtn.disabled = true;
    return;
  }
  if (ctaBtn) ctaBtn.disabled = false;
  const targetTab = STEP_NUM_TO_TAB[state.resumeSummary.current_step] || 'step1';
  if (ctaBtn) ctaBtn.dataset.gotoTab = targetTab;
  const alreadyOnTarget =
    state.activeWorkspace === 'monthly' &&
    (state.activeTab === targetTab || (Boolean(state.resumeSummary.month_closed) && state.activeTab === 'step11'));
  if (banner) banner.classList.toggle('hidden', alreadyOnTarget);
  if (ctaBtn) {
    ctaBtn.classList.toggle('hidden', alreadyOnTarget);
    setButtonPrimary(ctaBtn, false);
  }
}

function renderMonthlyResumeSummary(summary) {
  state.resumeSummary = summary;
  const badgeEl = qs('resume-badge');
  const headEl = qs('resume-headline');
  const metaEl = qs('resume-meta');
  const ctaBtn = qs('resume-cta-btn');
  if (!summary) return;

  const badgeClsMap = {
    完了: 'ds-badge-ok',
    要見直し: 'ds-badge-warn',
    途中停止: 'ds-badge-warn',
    要確認: 'ds-badge-warn',
    対応中: 'ds-badge-info',
    判断待ち: 'ds-badge-info',
    送信待ち: 'ds-badge-info',
    実行待ち: 'ds-badge-info',
    確認待ち: 'ds-badge-info',
    割り振り: 'ds-badge-info',
    次の工程: 'ds-badge-info',
    締め確認: 'ds-badge-info',
    確認中: 'ds-badge-neutral',
  };
  if (badgeEl) {
    badgeEl.textContent = summary.status_badge || '確認中';
    badgeEl.className = `ds-badge ${badgeClsMap[summary.status_badge] || 'ds-badge-neutral'}`;
  }
  if (headEl) headEl.textContent = summary.headline || '';
  if (metaEl) metaEl.textContent = `${formatYmLabel(summary.target_ym || state.targetYm)} ／ 日本時間 ${formatDateSlash(summary.today_jst || '')}`;
  if (ctaBtn) {
    ctaBtn.textContent = summary.cta_label || '開く';
  }
  syncResumeBannerCta();
  const stMap = summary.step_statuses || {};
  Object.keys(stMap).forEach((k) => {
    const dot = document.querySelector(`[data-step-dot="${k}"]`);
    if (!dot) return;
    dot.className = `step-dot is-${stMap[k]}`;
  });
  Object.keys(PHASE_STEP_NUMS).forEach((phaseKey) => {
    const pDot = document.querySelector(`[data-phase-dot="${phaseKey}"]`);
    if (!pDot) return;
    const nums = PHASE_STEP_NUMS[phaseKey];
    const statuses = nums.map((n) => stMap[String(n)] || 'pending');
    let cls = 'phase-dot';
    if (statuses.some((s) => s === 'warning')) cls += ' is-warn';
    else if (statuses.every((s) => s === 'done' || s === 'skipped')) cls += ' is-done';
    else if (statuses.some((s) => s === 'current')) cls += ' is-current';
    pDot.className = cls;
  });
}

async function loadMonthlyResumeSummary() {
  try {
    const res = await window.pywebview.api.get_monthly_resume_summary(state.targetYm);
    if (res && res.ok) renderMonthlyResumeSummary(res);
  } catch (_) {}
}

function renderKpiStrip(containerId, tiles) {
  const el = qs(containerId);
  if (!el) return;
  el.innerHTML = tiles
    .map(
      (t) =>
        `<span class="kpi-strip-item"><span>${escapeHtml(t.label)}</span><strong>${escapeHtml(String(t.value))}</strong></span>`
    )
    .join('');
}

// === STEP 3: ALLOCATION ===
function renderStep3Preview() {
  const card = qs('step3-preview-card');
  const tbody = qs('step3-preview-tbody');
  const sumEl = qs('step3-preview-summary');
  if (!card || !tbody) return;
  const pv = state.step3Preview;
  if (!pv) {
    card.classList.add('hidden');
    return;
  }
  card.classList.remove('hidden');
  const diffs = pv.diffs || pv.changes || [];
  const assignedTotal = pv.new_assigned_total ?? pv.assigned_total ?? 0;
  const shortageTotal = pv.shortage_total ?? Math.max(0, (pv.demand_total || 0) - assignedTotal);
  if (sumEl) {
    sumEl.textContent = `変更 ${diffs.length} 件 ／ 割当見込み ${assignedTotal} 票（不足 ${shortageTotal} 票）`;
  }
  const applyPvBtn = qs('step3-preview-apply-btn');
  if (applyPvBtn) applyPvBtn.disabled = diffs.length === 0;
  if (!diffs.length) {
    tbody.innerHTML = '<tr><td colspan="4" class="muted-text" style="text-align:center;padding:14px;">現在の割り振りからの差分はありません。</td></tr>';
  } else {
    tbody.innerHTML = diffs
      .map(
        (c) => `<tr>
          <td><span class="ds-badge ds-badge-neutral">${escapeHtml(c.kind || (c.pref_index ? `第${c.pref_index}希望` : '変更'))}</span></td>
          <td>${escapeHtml(c.display_name || c.user_id || '')}</td>
          <td class="cell-subline">${escapeHtml(c.before_label || 'なし')}</td>
          <td class="cell-subline"><strong>${escapeHtml(c.after_label || 'なし')}</strong></td>
        </tr>`
      )
      .join('');
  }
}

async function openStep3EditPanel(ticket) {
  state.step3EditingTicket = ticket;
  const panel = qs('step3-edit-panel');
  if (!panel) return;
  const optsRes = await window.pywebview.api.get_step3_ticket_options(state.targetYm, {
    user_id: ticket.user_id,
    pref_index: ticket.pref_index,
  });
  if (!optsRes || !optsRes.ok) {
    await showAlert('編集情報エラー', (optsRes && optsRes.message) || '選択肢を取得できませんでした。');
    return;
  }
  qs('step3-edit-title').textContent = `${ticket.display_name || ticket.owner_name || ticket.user_id}（第${ticket.pref_index}希望）`;
  const subEdit = qs('step3-edit-sub');
  if (subEdit) {
    subEdit.textContent = `現在の割り振り: ${formatShortDate(ticket.play_date)} ${ticket.slot_label || slotRowLabel(ticket.slot_row)} ${formatParkName(ticket.park_name)}`;
  }
  const moveSlotSel = qs('step3-move-slot-select');
  if (moveSlotSel) {
    const slots = optsRes.empty_slot_targets || optsRes.move_slots || [];
    moveSlotSel.innerHTML = slots.length
      ? slots
          .map(
            (s) =>
              `<option value="${escapeHtml(s.play_date)}|${s.slot_row}|${escapeHtml(s.park_code)}">${escapeHtml(s.label)}${s.has_shortage ? ' [不足枠]' : ''}</option>`
          )
          .join('')
      : '<option value="">移動できる別枠がありません</option>';
  }
  const movePersonSel = qs('step3-move-person-select');
  if (movePersonSel) {
    const ppl = optsRes.other_people_targets || optsRes.candidate_people || [];
    movePersonSel.innerHTML = ppl.length
      ? ppl
          .map(
            (p) =>
              `<option value="${escapeHtml(p.user_id)}">${escapeHtml(p.display_name || p.user_id)}（現在${p.current_tickets || 0}票・第${p.next_pref || 1}希望へ）</option>`
          )
          .join('')
      : '<option value="">交代できる待機者がいません</option>';
  }
  const swapSel = qs('step3-swap-select');
  if (swapSel) {
    const swaps = optsRes.swap_targets || [];
    swapSel.innerHTML = swaps.length
      ? swaps.map((t) => `<option value="${escapeHtml(t.user_id)}|${t.pref_index}">${escapeHtml(t.label)}</option>`).join('')
      : '<option value="">交換可能な票がありません</option>';
  }
  const lockBtn = qs('step3-toggle-lock-btn');
  if (lockBtn) lockBtn.textContent = ticket.is_locked ? '固定を解除する' : 'この票を固定する';
  panel.classList.remove('hidden');
  if (state.step3Data) renderStep3(state.step3Data);
}

async function runStep3Mutation(payload) {
  const res = await window.pywebview.api.mutate_step3_allocation(state.targetYm, payload);
  if (!res || !res.ok) {
    await showAlert('割り振り変更できません', (res && res.message) || '制約違反またはエラーが発生しました。');
    return;
  }
  if (payload.op === 'remove') state.step3EditingTicket = null;
  if (res.state) renderStep3(res.state);
  else await loadStep3();
  await loadMonthlyResumeSummary();
}

function renderStep3(data) {
  state.step3Data = data;
  const s1 = data.step1_summary || {};
  const hv = data.handoff_validation || {};
  const monthClosed = Boolean(data.month_closed || (data.plan && data.plan.month_closed_at));
  const rg = data.recalc_guidance || {};
  const step1ZeroPending = Boolean(
    hv.step1_incomplete_zero_capacity || (s1.is_provisional && (s1.evening_accounts || 0) === 0 && (s1.pending_recheck || 0) > 0)
  );
  const sub = qs('step3-subtitle');
  if (sub) {
    const unusedPeople = data.unused_people_count || 0;
    sub.textContent = step1ZeroPending
      ? `${formatYmLabel(data.target_ym)} ／ 目標 ${data.demand_total || 0} 票・割当 ${data.assigned_total || 0} 票（①確認待ち・暫定）`
      : `${formatYmLabel(data.target_ym)} ／ 目標 ${data.demand_total || 0} 票・割当 ${data.assigned_total || 0} 票・使用 ${data.assigned_people_count || 0} 人（未使用 ${unusedPeople} 人・夜調整に ${unusedPeople * 2} 票利用可）`;
  }
  if (qs('step3-total-votes')) qs('step3-total-votes').textContent = String(data.assigned_total || 0);

  const renderGroupLi = (g) => {
    const details = Array.isArray(g.details) ? g.details : [];
    const isIneligible = g.code === 'ineligible_evening_users';
    const hint = isIneligible ? '（「再計算プレビュー」で対象者へ振り直せます）' : '';
    let detailHtml = '';
    if (details.length >= 2) {
      const label = isIneligible
        ? `対象外の名義（${details.length}人）を表示`
        : `内訳（${details.length}件）を表示`;
      detailHtml = renderCollapsibleDetails(label, details, isIneligible);
    }
    return `<li>${escapeHtml(g.message)}${hint}${detailHtml}</li>`;
  };

  const staleEl = qs('step3-stale-banner');
  if (staleEl) {
    const rawGroups = Array.isArray(hv.blocker_groups) && hv.blocker_groups.length
      ? hv.blocker_groups
      : (hv.blockers || []).map((b) => ({ code: 'generic', message: b, count: 1, derived: false, details: [] }));

    if (monthClosed) {
      staleEl.innerHTML = `
        <div class="callout-body">
          <div class="callout-header-row">
            <span class="callout-title">月締め完了済み（読み取り専用）</span>
          </div>
          <div>この対象月は月締め完了済みのため割り振りを変更できません（翌月に切り替えて編集してください）。</div>
        </div>`;
      staleEl.classList.remove('hidden');
    } else if (step1ZeroPending && rawGroups.length) {
      const nonDerived = rawGroups.filter((g) => !g.derived && g.code !== 'step1_incomplete');
      const derived = rawGroups.filter((g) => g.derived);
      const summaryTags = derived.map((g) => {
        if (g.code === 'slot_conflict') return `同時刻上限超過 ${g.count}枠`;
        if (g.code === 'ineligible_evening_users') return `夕方対象外 ${g.count}人`;
        if (g.code === 'month_deficit') return '月の夕方上限不足';
        return g.message;
      });
      const shownTags = summaryTags.slice(0, 3).join('・');
      const derivedSummaryLabel = summaryTags.length > 3
        ? `①未完了による暫定チェックの内訳（${shownTags} など）`
        : `①未完了による暫定チェックの内訳（${shownTags}）`;
      const derivedListHtml = derived.length
        ? `<details class="callout-details"><summary>${escapeHtml(derivedSummaryLabel)}</summary><ul class="callout-detail-list" style="margin-top:6px;">${derived.map(renderGroupLi).join('')}</ul></details>`
        : '';
      const nonDerivedHtml = nonDerived.length
        ? `<ul class="callout-list">${nonDerived.map(renderGroupLi).join('')}</ul>`
        : '';
      staleEl.innerHTML = `
        <div class="callout-body">
          <div class="callout-header-row">
            <span class="callout-title">まず ① 名義確認を完了してください</span>
            <button type="button" class="btn btn-primary btn-sm" data-goto-step="step1">① 名義確認へ進む</button>
          </div>
          <div>① の未確認・要確認が ${s1.pending_recheck || 0}人 残っているため、現在の夕方対象者が <strong>0人（暫定）</strong> になっています。① を完了すると、上限超過や夕方対象外の判定が正しく更新されます。</div>
          ${nonDerivedHtml}
          ${derivedListHtml}
        </div>`;
      staleEl.classList.remove('hidden');
      bindGotoStepButtons(staleEl);
    } else if (!monthClosed && rg.needs_recalc_action && rawGroups.length) {
      const recalcMsg = rg.message || '計画内容または対象名義が変わりました。再計算で変更を確認してください。';
      const fixedNote = Number(rg.locked_count || 0) > 0 ? `（手動固定 ${rg.locked_count}票はそのまま保持されます）` : '';
      staleEl.innerHTML = `
        <div class="callout-body">
          <div class="callout-header-row">
            <span class="callout-title">計画と割り振りに差分があります</span>
            <button type="button" class="btn btn-primary btn-sm" id="step3-banner-recalc-btn">再計算で変更を確認</button>
          </div>
          <div>${escapeHtml(recalcMsg)}${escapeHtml(fixedNote)}</div>
          <ul class="callout-list" style="margin-top:6px;">${rawGroups.map(renderGroupLi).join('')}</ul>
        </div>`;
      staleEl.classList.remove('hidden');
      const rBtn = qs('step3-banner-recalc-btn');
      if (rBtn) rBtn.addEventListener('click', () => qs('step3-preview-btn')?.click());
      bindGotoStepButtons(staleEl);
    } else if (rawGroups.length) {
      const step2Codes = new Set(['unselected_park', 'blank_votes', 'reconfirm_required', 'unverified_facility', 'month_deficit', 'slot_conflict', 'no_demand', 'no_events', 'zero_total_votes']);
      let actionBtnHtml = '';
      if (rawGroups.some((g) => g.code === 'step1_incomplete')) {
        actionBtnHtml = '<button type="button" class="btn btn-primary btn-sm" data-goto-step="step1">① 名義確認へ進む</button>';
      } else if (rawGroups.some((g) => step2Codes.has(g.code))) {
        actionBtnHtml = '<button type="button" class="btn btn-ghost btn-sm" data-goto-step="plan">② 計画を開く</button>';
      }
      staleEl.innerHTML = `
        <div class="callout-body">
          <div class="callout-header-row">
            <span class="callout-title">確定できない理由</span>
            ${actionBtnHtml}
          </div>
          <ul class="callout-list">${rawGroups.map(renderGroupLi).join('')}</ul>
        </div>`;
      staleEl.classList.remove('hidden');
      bindGotoStepButtons(staleEl);
    } else if (data.constraint_issues && data.constraint_issues.length) {
      const cIssues = data.constraint_issues;
      if (cIssues.length <= 2) {
        staleEl.innerHTML = `<div class="callout-body"><div class="callout-title">注意</div><ul class="callout-list">${cIssues.map((c) => `<li>${escapeHtml(c)}</li>`).join('')}</ul></div>`;
      } else {
        staleEl.innerHTML = `<div class="callout-body"><div class="callout-title">注意（${cIssues.length}件）</div><ul class="callout-list">${cIssues.slice(0, 2).map((c) => `<li>${escapeHtml(c)}</li>`).join('')}</ul>${renderCollapsibleDetails(`ほか ${cIssues.length - 2}件を表示`, cIssues.slice(2))}</div>`;
      }
      staleEl.classList.remove('hidden');
    } else {
      staleEl.innerHTML = '';
      staleEl.classList.add('hidden');
    }
  }

  const confEl = qs('step3-conflict-banner');
  if (confEl) {
    const conflicts = data.locked_conflicts || [];
    if (conflicts.length) {
      const itemsHtml = conflicts.length <= 3
        ? `<ul class="callout-list">${conflicts.map((c) => `<li>${escapeHtml(c.description || c.reason || '')}</li>`).join('')}</ul>`
        : `<ul class="callout-list">${conflicts.slice(0, 2).map((c) => `<li>${escapeHtml(c.description || c.reason || '')}</li>`).join('')}</ul>${renderCollapsibleDetails(`ほか ${conflicts.length - 2}件を表示`, conflicts.slice(2).map((c) => c.description || c.reason || ''))}`;
      confEl.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;width:100%;flex-wrap:wrap;"><div class="callout-body"><div class="callout-title">固定票どうし／枠との競合があります</div>${itemsHtml}</div><button id="step3-unlock-preview-btn" type="button" class="btn btn-danger btn-sm">競合固定を仮解除して再計算</button></div>`;
      confEl.classList.remove('hidden');
      const uBtn = qs('step3-unlock-preview-btn');
      if (uBtn) {
        uBtn.addEventListener('click', async () => {
          const keys = conflicts.map((c) => `${c.user_id}|${c.pref_index}`);
          const pv = await window.pywebview.api.preview_step3_recalculation(state.targetYm, keys);
          if (pv && pv.ok) {
            state.step3Preview = { ...pv, unlock_keys: keys };
            renderStep3Preview();
          }
        });
      }
    } else {
      confEl.classList.add('hidden');
    }
  }

  if (qs('step3-preview-btn')) {
    qs('step3-preview-btn').disabled = monthClosed;
    setButtonPrimary(qs('step3-preview-btn'), !monthClosed && Boolean(rg.needs_recalc_action));
  }
  if (qs('step3-commit-btn')) {
    qs('step3-commit-btn').disabled = monthClosed || !hv.can_handoff;
    setButtonPrimary(qs('step3-commit-btn'), !monthClosed && Boolean(hv.can_handoff));
  }
  const s3FooterStatus = qs('step3-footer-status');
  if (s3FooterStatus) {
    if (monthClosed) {
      s3FooterStatus.textContent = 'この月は月締め完了済みです';
    } else if (rg.needs_recalc_action) {
      s3FooterStatus.textContent = '計画または名簿が更新されたため、「再計算プレビュー」で変更を確認してください';
    } else if (hv.can_handoff) {
      const unusedPeople = data.unused_people_count || 0;
      s3FooterStatus.textContent = `割当 ${data.assigned_total || 0} 票（未使用 ${unusedPeople} 人・夜調整に ${unusedPeople * 2} 票利用可）`;
    } else {
      s3FooterStatus.textContent = (hv.blockers && hv.blockers[0]) || '割り振り内容を確認してください';
    }
  }

  qsa('#step3-view-tabs [data-step3-view]').forEach((b) => {
    b.classList.toggle('active', b.dataset.step3View === state.step3View);
  });
  if (qs('step3-slots-view')) qs('step3-slots-view').classList.toggle('hidden', state.step3View !== 'slots');
  if (qs('step3-people-view')) qs('step3-people-view').classList.toggle('hidden', state.step3View !== 'people');

  if (qs('step3-edit-panel') && !state.step3EditingTicket) {
    qs('step3-edit-panel').classList.add('hidden');
  }

  // Slots table
  const slotsBody = qs('step3-slots-tbody');
  if (slotsBody) {
    const sRows = data.slot_rows || [];
    if (!sRows.length) {
      slotsBody.innerHTML = '<tr><td colspan="4" class="muted-text" style="text-align:center;padding:24px;"><div>②で割り振り対象の計画票数を入力してください。</div><div style="margin-top:10px;"><button type="button" class="btn btn-ghost btn-sm" id="step3-empty-goto-plan-btn">② 計画へ戻る</button></div></td></tr>';
      const backBtn = qs('step3-empty-goto-plan-btn');
      if (backBtn) backBtn.addEventListener('click', () => switchTab('plan'));
    } else {
      const selUid = state.step3EditingTicket ? `${state.step3EditingTicket.user_id}|${state.step3EditingTicket.pref_index}` : '';
      slotsBody.innerHTML = sRows
        .map((row) => {
          const badgeCls = row.diff === 0 ? 'ds-badge-ok' : row.diff < 0 ? 'ds-badge-danger' : 'ds-badge-warn';
          const pills = (row.tickets || [])
            .map((t) => {
              const tKey = `${t.user_id}|${t.pref_index}`;
              const cls = [
                'ticket-pill',
                t.is_locked ? 'is-locked' : '',
                t.is_protected ? 'is-protected' : '',
                tKey === selUid ? 'is-selected' : '',
              ]
                .filter(Boolean)
                .join(' ');
              const lockMark = t.is_protected ? '保 ' : t.is_locked ? '固定 ' : '';
              return `<button type="button" class="${cls}" data-ticket-uid="${escapeHtml(t.user_id)}" data-ticket-pref="${t.pref_index}">${lockMark}${escapeHtml(t.display_name || t.owner_name || t.user_id)} <span class="muted-text">(${t.pref_index})</span></button>`;
            })
            .join('');
          return `<tr>
            <td class="cell-num">${escapeHtml(row.date_label || row.play_date)}<div class="cell-subline">${escapeHtml(row.slot_label)}</div></td>
            <td>${escapeHtml(row.park_name)}${row.is_orphaned ? '<div class="cell-subline">計画外</div>' : ''}</td>
            <td class="cell-num"><span class="ds-badge ${badgeCls}">${row.target} / ${row.assigned}</span></td>
            <td><div class="ticket-pills-wrap">${pills || '<span class="muted-text">未割り振り</span>'}</div></td>
          </tr>`;
        })
        .join('');

      slotsBody.querySelectorAll('.ticket-pill').forEach((btn) => {
        btn.addEventListener('click', () => {
          const uid = btn.dataset.ticketUid;
          const pi = Number(btn.dataset.ticketPref);
          const allT = (data.slot_rows || []).flatMap((r) => r.tickets || []);
          const ticket = allT.find((t) => t.user_id === uid && Number(t.pref_index) === pi);
          if (ticket) openStep3EditPanel(ticket);
        });
      });
    }
  }

  // People table
  const pplBody = qs('step3-people-tbody');
  if (pplBody) {
    const pRows = data.account_rows || [];
    if (!pRows.length) {
      pplBody.innerHTML = '<tr><td colspan="4" class="muted-text" style="text-align:center;padding:24px;">利用可能な夕方アカウントがありません。</td></tr>';
    } else {
      const fmtP = (t) =>
        t
          ? `<button type="button" class="ticket-pill ${t.is_locked ? 'is-locked' : ''}" data-ticket-uid="${escapeHtml(t.user_id)}" data-ticket-pref="${t.pref_index}">${escapeHtml(t.date_label || t.play_date)} ${escapeHtml(t.slot_label)} ${escapeHtml(t.park_name)}</button>`
          : '<span class="muted-text">空き</span>';
      pplBody.innerHTML = pRows
        .map(
          (p) => `<tr>
            <td><div class="cell-primary">${escapeHtml(p.display_name || p.owner_name)}</div><div class="cell-subline cell-mono">${escapeHtml(p.user_id)}</div></td>
            <td>${fmtP(p.pref1)}</td>
            <td>${fmtP(p.pref2)}</td>
            <td class="cell-num">${p.ticket_count || 0} / 2</td>
          </tr>`
        )
        .join('');

      pplBody.querySelectorAll('.ticket-pill').forEach((btn) => {
        btn.addEventListener('click', () => {
          const uid = btn.dataset.ticketUid;
          const pi = Number(btn.dataset.ticketPref);
          const allT = (data.slot_rows || []).flatMap((r) => r.tickets || []);
          const ticket = allT.find((t) => t.user_id === uid && Number(t.pref_index) === pi);
          if (ticket) openStep3EditPanel(ticket);
        });
      });
    }
  }

  const resCard = qs('step3-reserved-card');
  const resChips = qs('step3-reserved-chips');
  if (resCard && resChips) {
    const rList = data.reserved_night_accounts || [];
    resCard.classList.toggle('hidden', rList.length === 0);
    resChips.innerHTML = rList.map((r) => `<span class="summary-chip">${escapeHtml(r.display_name || r.owner_name)}</span>`).join('');
  }
  renderStep3Preview();
}

async function loadStep3() {
  const res = await window.pywebview.api.get_step3_state(state.targetYm, true);
  if (res && res.ok) renderStep3(res);
}

// === STEP 4: EVENING SUBMISSION ===
function renderStep4(data) {
  state.step4Data = data;
  const s = data.summary || {};
  renderKpiStrip('step4-summary-strip', [
    { label: '確定版', value: data.alloc_version ? `v${data.alloc_version}` : '未確定' },
    { label: '合計枠', value: `${s.total_ops || 0} 票` },
    { label: '未送信・要再送', value: `${s.sendable_count || 0} 票` },
    { label: '送信済み・一致', value: `${s.sent_or_done_count || 0} 票` },
    { label: '結果不明(照合対象)', value: `${s.unknown_count || 0} 票` },
  ]);

  const blk = qs('step4-blockers');
  if (blk) {
    const b = data.blockers || [];
    if (b.length >= 5) {
      blk.innerHTML = `<div class="callout-body"><ul class="callout-list">${b.slice(0, 3).map((x) => `<li>${escapeHtml(x)}</li>`).join('')}</ul>${renderCollapsibleDetails(`ほか ${b.length - 3}件を表示`, b.slice(3))}</div>`;
      blk.classList.remove('hidden');
    } else if (b.length >= 2) {
      blk.innerHTML = `<div class="callout-body"><ul class="callout-list">${b.map((x) => `<li>${escapeHtml(x)}</li>`).join('')}</ul></div>`;
      blk.classList.remove('hidden');
    } else if (b.length === 1) {
      blk.innerHTML = `<div class="callout-body"><span>${escapeHtml(b[0])}</span></div>`;
      blk.classList.remove('hidden');
    } else {
      blk.innerHTML = '';
      blk.classList.add('hidden');
    }
  }
  const startBtn = qs('step4-start-btn');
  const runBtn = qs('step4-run-tool-btn');
  const stopBtn = qs('step4-stop-btn');
  const goto5Btn = qs('step4-goto-step5-btn');
  const manualBanner = qs('step4-manual-banner');
  const monthClosed = Boolean(data.month_closed);
  const hasSendable = Boolean(data.can_start_submission);
  const isSending = (s.sending_count || 0) > 0;
  if (manualBanner) {
    if (isSending) {
      manualBanner.innerHTML = `<div class="callout-body"><div class="callout-header-row"><span>${data.has_manual_sending ? '手動記録中' : '送信中'}の枠が ${s.sending_count || 0}票 あります。サイト操作が終わったら「⑤ 申込照合へ」で確認してください（自動実行へ戻す場合は「手動記録・停止 ▾」→「途中停止を記録」を押してください）。</span></div></div>`;
      manualBanner.classList.remove('hidden');
    } else {
      manualBanner.innerHTML = '';
      manualBanner.classList.add('hidden');
    }
  }
  if (startBtn) {
    startBtn.disabled = monthClosed || !hasSendable;
    startBtn.textContent = data.is_partial_stopped ? '残り分の開始記録を作成' : '開始記録のみ作成';
  }
  if (runBtn) {
    runBtn.disabled = monthClosed || !hasSendable || isSending;
    setButtonPrimary(runBtn, !monthClosed && hasSendable && !isSending);
  }
  if (stopBtn) {
    stopBtn.disabled = monthClosed || !isSending;
  }
  if (goto5Btn) {
    goto5Btn.disabled = !(data.can_go_step5 || isSending);
    setButtonPrimary(goto5Btn, Boolean(isSending || (data.can_go_step5 && !hasSendable)));
  }
  const s4FooterStatus = qs('step4-footer-status');
  if (s4FooterStatus) {
    if ((s.total_ops || 0) === 0) {
      s4FooterStatus.textContent = 'まず ③ で割り振りを確定してください';
    } else if (isSending) {
      s4FooterStatus.textContent = `送信中（確認中）の枠が ${s.sending_count || 0}票 あります。「⑤ 申込照合へ進む」で確認できます`;
    } else if (hasSendable) {
      s4FooterStatus.textContent = `残り ${s.sendable_count || 0}票 を送信できます`;
    } else {
      s4FooterStatus.textContent = `送信済み・一致 ${s.sent_or_done_count || 0} / ${s.total_ops || 0}票（⑤で照合できます）`;
    }
  }

  const tbody = qs('step4-ops-tbody');
  if (!tbody) return;
  const ops = data.ops || [];
  if (!ops.length) {
    tbody.innerHTML = '<tr><td colspan="6" class="muted-text" style="text-align:center;padding:20px;"><div>Step ③で「④に渡す内容を確定」を押すと対象一覧が生成されます。</div><div style="margin-top:10px;"><button type="button" class="btn btn-ghost btn-sm" id="step4-empty-goto-step3-btn">③ 割り振りへ進む</button></div></td></tr>';
    const goBtn = qs('step4-empty-goto-step3-btn');
    if (goBtn) goBtn.addEventListener('click', () => switchTab('alloc'));
    return;
  }
  const stBadge = {
    pending: ['ds-badge-neutral', '未送信'],
    planned: ['ds-badge-neutral', '未送信'],
    sending: ['ds-badge-info', '送信中'],
    applied: ['ds-badge-ok', '送信済み'],
    completed_screen: ['ds-badge-ok', '完了画面確認'],
    matched: ['ds-badge-ok', 'サイト一致'],
    stopped: ['ds-badge-warn', '途中停止'],
    retryable: ['ds-badge-warn', '再試行可能'],
    unknown: ['ds-badge-danger', '結果不明'],
    not_applied: ['ds-badge-danger', '未反映'],
    skipped: ['ds-badge-neutral', '見送り'],
  };
  tbody.innerHTML = ops
    .map((op) => {
      const [cls, lbl] = stBadge[op.status] || ['ds-badge-neutral', op.status];
      const disAttr = monthClosed ? ' disabled' : '';
      const actionsHtml = op.status === 'matched'
        ? `<div class="toolbar-actions"><span class="muted-text">一致済み</span><button type="button" class="btn btn-ghost btn-sm s4-correct-btn"${disAttr}>記録訂正</button></div>`
        : `<div class="toolbar-actions">
            <button type="button" class="btn btn-ghost btn-sm s4-mark-btn" data-outcome="applied"${disAttr}>送信済</button>
            <button type="button" class="btn btn-ghost btn-sm s4-mark-btn" data-outcome="unknown"${disAttr}>結果不明</button>
            <button type="button" class="btn btn-ghost btn-sm s4-mark-btn" data-outcome="skipped"${disAttr}>見送る</button>
          </div>`;
      return `<tr data-op-uid="${escapeHtml(op.op_uid)}">
        <td><div class="cell-primary">${escapeHtml(op.owner_name || op.user_id)}</div><div class="cell-subline cell-mono">${escapeHtml(op.user_id)}</div></td>
        <td><span class="nowrap">${escapeHtml(formatShortDate(op.play_date))} ${escapeHtml(op.slot_label)}</span><div class="cell-subline">${escapeHtml(formatParkName(op.park_name))}</div></td>
        <td class="cell-num">第${op.pref_index}</td>
        <td><span class="ds-badge ${cls}">${escapeHtml(lbl)}</span>${op.last_error ? `<div class="cell-subline">${escapeHtml(op.last_error)}</div>` : ''}</td>
        <td class="cell-num">${op.attempt_count || 0}</td>
        <td>${actionsHtml}</td>
      </tr>`;
    })
    .join('');

  tbody.querySelectorAll('.s4-mark-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const uid = btn.closest('tr').dataset.opUid;
      const outcome = btn.dataset.outcome;
      const res = await window.pywebview.api.record_evening_op_outcome(state.targetYm, {
        op_uid: uid,
        outcome,
      });
      if (!res || !res.ok) {
        await showAlert('更新できません', (res && res.message) || '操作状態を更新できませんでした。');
      }
      if (res && res.state) renderStep4(res.state);
      else await loadStep4();
      await loadMonthlyResumeSummary();
    });
  });

  tbody.querySelectorAll('.s4-correct-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const uid = btn.closest('tr').dataset.opUid;
      const op = ops.find((x) => x.op_uid === uid);
      if (!op) return;
      showDetailModal(
        '一致済み記録の訂正',
        [
          ['対象', `${escapeHtml(op.owner_name || op.user_id)} (${escapeHtml(op.user_id)})`],
          ['枠', `${escapeHtml(formatShortDate(op.play_date))} ${escapeHtml(op.slot_label)} ${escapeHtml(formatParkName(op.park_name))}`],
          ['注意', '<strong style="color:var(--danger);">サイトの申込みは取り消されません。アプリ上の記録のみを訂正します。</strong>'],
          ['変更後の状態', '<select id="s4-correct-outcome" class="input"><option value="unknown">結果不明（⑤で再照合）</option><option value="skipped">記録上の見送り</option></select>'],
          ['訂正理由（必須）', '<input id="s4-correct-reason" class="input input-full" type="text" placeholder="例: 確認一覧の取り違いを修正" />'],
        ],
        [
          {
            label: '記録訂正を実行',
            cls: 'btn btn-danger',
            onClick: async () => {
              const outcome = (qs('s4-correct-outcome')?.value || 'unknown').trim();
              const reason = (qs('s4-correct-reason')?.value || '').trim();
              if (!reason) {
                await showAlert('理由が必要です', '一致済み記録を訂正する場合は理由を入力してください。');
                return;
              }
              const res = await window.pywebview.api.record_evening_op_outcome(state.targetYm, {
                op_uid: uid,
                outcome,
                allow_matched_correction: true,
                correction_reason: reason,
              });
              if (!res || !res.ok) {
                await showAlert('訂正できませんでした', (res && res.message) || 'エラーが発生しました。');
              }
              if (res && res.state) renderStep4(res.state);
              else await loadStep4();
              await loadMonthlyResumeSummary();
            },
          },
        ]
      );
    });
  });
}

async function loadStep4() {
  const res = await window.pywebview.api.get_step4_state(state.targetYm);
  if (res && res.ok) renderStep4(res);
}

// === STEP 5: EVENING RECONCILIATION ===
function renderStep5(data) {
  state.step5Data = data;
  const s = data.summary || {};
  const canStep6 = Boolean(data.can_proceed_to_step6);
  setButtonPrimary(qs('step5-run-tool-btn'), !canStep6);
  setButtonPrimary(qs('step5-reconcile-btn'), false);
  setButtonPrimary(qs('step5-goto-step6-btn'), canStep6);
  if (qs('step5-goto-step6-btn')) {
    qs('step5-goto-step6-btn').disabled = !canStep6 && (s.total_planned || 0) > 0;
  }
  const s5FooterStatus = qs('step5-footer-status');
  if (s5FooterStatus) {
    const unresolved = (s.missing_count || 0) + (s.unverified_count || 0) + (s.fetch_failed_count || 0);
    if ((s.total_planned || 0) === 0) {
      s5FooterStatus.textContent = '照合対象の枠がありません';
    } else if (canStep6) {
      s5FooterStatus.textContent = `サイト一致 ${s.matched_count || 0} / ${s.total_planned || 0}票（⑥ 23時の再調整へ進めます）`;
    } else {
      s5FooterStatus.textContent = `未一致・未確認が ${unresolved}件 あります（「申込状況を取得して照合」を実行してください）`;
    }
  }
  renderKpiStrip('step5-summary-strip', [
    { label: '計画数', value: `${s.total_planned || 0} 票` },
    { label: 'サイト一致', value: `${s.matched_count || 0} 票` },
    { label: '未反映・要確認', value: `${(s.missing_count || 0) + (s.unverified_count || 0)} 件` },
    { label: '取得失敗', value: `${s.fetch_failed_count || 0} 件` },
    { label: '予定外／他種目', value: `${s.extra_count || 0} / ${s.other_scope_count || 0} 件` },
  ]);

  const slotsBody = qs('step5-slots-tbody');
  if (slotsBody) {
    const rows = data.per_slot_summary || [];
    slotsBody.innerHTML = rows.length
      ? rows
          .map(
            (r) => `<tr>
              <td class="cell-num">${escapeHtml(formatShortDate(r.play_date))}</td>
              <td class="nowrap">${escapeHtml(r.slot_label)}</td>
              <td>${escapeHtml(formatParkName(r.park_name))}</td>
              <td class="cell-num">${r.planned_count}</td>
              <td class="cell-num"><strong>${r.confirmed_count}</strong></td>
              <td class="cell-num">${r.missing_count}</td>
              <td class="cell-num">${r.skipped_count}</td>
            </tr>`
          )
          .join('')
      : '<tr><td colspan="7" class="muted-text" style="text-align:center;padding:18px;">照合対象枠がありません。</td></tr>';
  }

  const step5IssueLabels = {
    completed_screen: '送信済み（未照合）',
    not_applied: '未反映',
    unknown: '結果不明',
    retryable: '要再送',
    pending: '未送信',
    applied: '送信済み',
  };
  const recheckFailedMatched = (data.matched_ops || [])
    .filter((op) => op.recheck_fetch_failed)
    .map((op) => ({ ...op, _recheckKeep: true }));
  const issues = [...(data.missing_ops || []), ...(data.unverified_ops || []), ...(data.fetch_failed_ops || []), ...recheckFailedMatched];
  const issuesCard = qs('step5-issues-card');
  const issuesBody = qs('step5-issues-tbody');
  if (issuesCard && issuesBody) {
    issuesCard.classList.toggle('hidden', issues.length === 0);
    issuesBody.innerHTML = issues
      .map((op) => {
        const badgeLabel = op._recheckKeep
          ? '今回読取失敗（前回一致を保持）'
          : (step5IssueLabels[op.status] || op.status);
        const actionCell = op._recheckKeep
          ? '<span class="cell-subline">再取得で確認</span>'
          : '<button type="button" class="btn btn-ghost btn-sm s5-skip-btn">今回は見送る</button>';
        return `<tr data-op-uid="${escapeHtml(op.op_uid)}">
          <td>${escapeHtml(op.owner_name || op.user_id)} <span class="cell-subline cell-mono">${escapeHtml(op.user_id)}</span></td>
          <td class="nowrap">${escapeHtml(formatShortDate(op.play_date))} ${escapeHtml(op.slot_label)} ${escapeHtml(formatParkName(op.park_name))}</td>
          <td><span class="ds-badge ds-badge-warn">${escapeHtml(badgeLabel)}</span> <span class="cell-subline">${escapeHtml(op.fetch_error || op.last_error || '')}</span></td>
          <td>${actionCell}</td>
        </tr>`;
      })
      .join('');
    issuesBody.querySelectorAll('.s5-skip-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const opUid = btn.closest('tr').dataset.opUid;
        const res = await window.pywebview.api.record_unapplied_skip(state.targetYm, opUid, '今回は見送る');
        if (res && res.state) renderStep5(res.state);
        await loadMonthlyResumeSummary();
      });
    });
  }

  const extras = data.extra_observations || [];
  const extraCard = qs('step5-extra-card');
  const extraBody = qs('step5-extra-tbody');
  if (extraCard && extraBody) {
    extraCard.classList.toggle('hidden', extras.length === 0);
    extraBody.innerHTML = extras
      .map(
        (ex, idx) => `<tr data-ex-idx="${idx}">
          <td>${escapeHtml(ex.owner_name || ex.user_id)}</td>
          <td class="nowrap">${escapeHtml(formatShortDate(ex.play_date))} ${escapeHtml(ex.slot_label)} ${escapeHtml(formatParkName(ex.park_name))}</td>
          <td>${escapeHtml(ex.sport || 'テニス')}</td>
          <td>
            <div class="toolbar-actions">
              <button type="button" class="btn btn-ghost btn-sm s5-adopt-btn">この月に編入</button>
              <button type="button" class="btn btn-ghost btn-sm s5-ignore-btn">対象外にする</button>
            </div>
          </td>
        </tr>`
      )
      .join('');
    extraBody.querySelectorAll('.s5-adopt-btn, .s5-ignore-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const idx = Number(btn.closest('tr').dataset.exIdx);
        const ex = extras[idx];
        if (!ex) return;
        const adopt = btn.classList.contains('s5-adopt-btn');
        const res = await window.pywebview.api.adopt_observed_application(state.targetYm, {
          user_id: ex.user_id,
          play_date: ex.play_date,
          slot_row: ex.slot_row,
          park_code: ex.park_code,
          adopt,
        });
        if (res && res.state) renderStep5(res.state);
        await loadMonthlyResumeSummary();
      });
    });
  }

  const others = data.other_scope_observations || [];
  const otherCard = qs('step5-other-card');
  const otherList = qs('step5-other-list');
  if (otherCard && otherList) {
    otherCard.classList.toggle('hidden', others.length === 0);
    otherList.innerHTML = others
      .map((o) => `<span class="summary-chip">${escapeHtml(o.reason || '対象外')}: ${escapeHtml(o.owner_name || o.user_id)} ${escapeHtml(formatShortDate(o.play_date || ''))} (${escapeHtml(o.sport || '')})</span>`)
      .join('');
  }
}

async function loadStep5() {
  const res = await window.pywebview.api.get_step5_state(state.targetYm);
  if (res && res.ok) renderStep5(res);
}

// === STEP 6: NIGHT ADJUSTMENT ===
function renderStep6(data) {
  state.step6Data = data;
  const monthClosed = Boolean(data.month_closed);
  const needsNightCounts = (data.slot_matrix || []).some(
    (r) => r.site_night_count === null || r.site_night_count === undefined || r.needs_refetch
  );
  const hasProposals = (data.proposals || []).length > 0;
  if (qs('step6-prop-add-btn')) qs('step6-prop-add-btn').disabled = monthClosed;
  if (qs('step6-keep-btn')) qs('step6-keep-btn').disabled = monthClosed;
  if (qs('step6-approve-btn')) qs('step6-approve-btn').disabled = monthClosed || !hasProposals;
  setButtonPrimary(qs('step6-fetch-counts-btn'), !monthClosed && needsNightCounts);
  setButtonPrimary(qs('step6-approve-btn'), !monthClosed && !needsNightCounts && hasProposals);
  setButtonPrimary(qs('step6-keep-btn'), !monthClosed && !needsNightCounts && !hasProposals);

  const totalNightRemCap = (data.account_pool || [])
    .filter((a) => a.usable)
    .reduce((acc, a) => acc + Number(a.remaining_capacity || 0), 0);
  renderKpiStrip('step6-summary-strip', [
    { label: '夕方確定', value: `${(data.confirmed_evening || []).length} 票` },
    { label: '夜に使える残枠', value: `${totalNightRemCap} 票` },
    { label: '変更提案', value: `${(data.proposals || []).length} 件` },
  ]);
  const s6FooterStatus = qs('step6-footer-status');
  if (s6FooterStatus) {
    if (monthClosed) {
      s6FooterStatus.textContent = 'この対象月は月締め完了済みです';
    } else if (needsNightCounts) {
      s6FooterStatus.textContent = 'まず「1. 夜の申込数を取得」で夜の混み具合を確認してください';
    } else if (hasProposals) {
      s6FooterStatus.textContent = `${data.proposals.length}件の変更提案があります（「変更を確定して⑦へ」で反映）`;
    } else {
      s6FooterStatus.textContent = '変更提案はありません（このまま「変更なしで⑦へ」で確定できます）';
    }
  }
  const warnEl = qs('step6-warnings');
  if (warnEl) {
    const itemsHtml = [];
    if (monthClosed) itemsHtml.push('<li>この対象月は月締め完了済みのため変更できません。</li>');
    (data.step5_warnings || []).forEach((w) => itemsHtml.push(`<li>${escapeHtml(w)}</li>`));
    (data.validation_errors || []).forEach((w) => itemsHtml.push(`<li>${escapeHtml(w)}</li>`));

    const countW = data.count_warnings || [];
    if (countW.length === 1) {
      itemsHtml.push(`<li>${escapeHtml(countW[0])}</li>`);
    } else if (countW.length >= 2) {
      itemsHtml.push(`<li>夜の申込数が未取得・要再取得の枠が ${countW.length}枠 あります。${renderCollapsibleDetails(`内訳（${countW.length}枠）を表示`, countW)}</li>`);
    }

    const shortageW = data.shortage_warnings || [];
    if (shortageW.length === 1) {
      itemsHtml.push(`<li>${escapeHtml(shortageW[0])}</li>`);
    } else if (shortageW.length >= 2) {
      itemsHtml.push(`<li>希望面数・推奨票数に対して不足している枠が ${shortageW.length}枠 あります。${renderCollapsibleDetails(`内訳（${shortageW.length}枠）を表示`, shortageW)}</li>`);
    }

    const belowMinW = data.below_min_votes_warnings || [];
    if (belowMinW.length === 1) {
      itemsHtml.push(`<li>${escapeHtml(belowMinW[0])}</li>`);
    } else if (belowMinW.length >= 2) {
      itemsHtml.push(`<li>3票未満の枠が ${belowMinW.length}枠 あります。${renderCollapsibleDetails(`内訳（${belowMinW.length}枠）を表示`, belowMinW)}</li>`);
    }

    if (itemsHtml.length) {
      warnEl.innerHTML = `<div class="callout-body"><ul class="callout-list">${itemsHtml.join('')}</ul></div>`;
      warnEl.classList.remove('hidden');
    } else {
      warnEl.innerHTML = '';
      warnEl.classList.add('hidden');
    }
  }

  const mBody = qs('step6-matrix-tbody');
  if (mBody) {
    const rows = data.slot_matrix || [];
    mBody.innerHTML = rows.length
      ? rows
          .map((r) => {
            let statusBadgeHtml = '<span class="ds-badge ds-badge-ok">充足</span>';
            if (r.needs_refetch) {
              statusBadgeHtml = '<span class="ds-badge ds-badge-warn">要再取得</span>';
            } else if (r.shortage_against_desired > 0) {
              statusBadgeHtml = `<span class="ds-badge ds-badge-danger">希望不足${r.shortage_against_desired}</span>`;
            } else if (
              r.recommended_votes !== null &&
              r.recommended_votes !== undefined &&
              r.resulting_votes < r.recommended_votes
            ) {
              statusBadgeHtml = `<span class="ds-badge ds-badge-warn">推奨まであと${r.recommended_votes - r.resulting_votes}票</span>`;
            } else if (r.resulting_votes > 0 && r.resulting_votes < 3) {
              statusBadgeHtml = '<span class="ds-badge ds-badge-warn">3票未満</span>';
            }
            return `<tr>
              <td class="cell-num">${escapeHtml(formatShortDate(r.play_date))} ${escapeHtml(r.slot_label)}</td>
              <td>${escapeHtml(formatParkName(r.park_name))}</td>
              <td class="cell-num">${r.desired_courts}面</td>
              <td class="cell-num">${r.evening_confirmed_count}票</td>
              <td class="cell-num">${r.site_total_count === null || r.site_total_count === undefined ? '未取得' : `${r.site_total_count}票`}${r.count_inconsistent ? ' <span class="ds-badge ds-badge-danger">不整合</span>' : ''}</td>
              <td class="cell-num">${r.other_orgs_count === null || r.other_orgs_count === undefined ? '—' : `${r.other_orgs_count}票`}</td>
              <td class="cell-num">${r.recommended_votes === null || r.recommended_votes === undefined ? '—' : `${r.recommended_votes}票`}</td>
              <td class="cell-num"><strong>${r.resulting_votes}票</strong></td>
              <td class="cell-num">${statusBadgeHtml}</td>
            </tr>`;
          })
          .join('')
      : '<tr><td colspan="9" class="muted-text" style="text-align:center;padding:18px;">比較対象の枠がありません。</td></tr>';
  }

  // Proposal form dropdowns
  const uSel = qs('step6-prop-user');
  if (uSel) {
    const pool = (data.account_pool || []).filter((a) => a.usable);
    uSel.innerHTML = pool.length
      ? pool.map((a) => `<option value="${escapeHtml(a.user_id)}" data-remaining="${a.remaining_capacity}" data-reserve="${a.reserve_for_night ? '1' : '0'}">${escapeHtml(a.owner_name || a.user_id)}${a.reserve_for_night ? ' [夜温存]' : ''} (残${a.remaining_capacity}枠)</option>`).join('')
      : '<option value="">利用可能な名義がありません</option>';
    const preferredAddUser =
      pool.find((a) => a.reserve_for_night && a.remaining_capacity > 0) ||
      pool.find((a) => a.remaining_capacity > 0);
    if (preferredAddUser && (!qs('step6-prop-kind') || qs('step6-prop-kind').value === 'add')) {
      uSel.value = preferredAddUser.user_id;
    }
  }
  const sSel = qs('step6-prop-source');
  if (sSel) {
    const evs = data.confirmed_evening || [];
    sSel.innerHTML = '<option value="">（追加のみ／元枠なし）</option>' +
      evs
        .map(
          (e) =>
            `<option value="${escapeHtml(e.op_uid)}" data-user-id="${escapeHtml(e.user_id)}">${escapeHtml(e.owner_name || e.user_id)}: ${escapeHtml(formatShortDate(e.play_date))} ${escapeHtml(e.slot_label)} ${escapeHtml(formatParkName(e.park_name))}</option>`
        )
        .join('');
  }
  syncStep6ProposalFormState();
  const dSel = qs('step6-prop-date');
  if (dSel) {
    const dates = Array.from(new Set((data.slot_matrix || []).map((r) => r.play_date).filter(Boolean))).sort();
    dSel.innerHTML = dates.length
      ? dates.map((d) => `<option value="${escapeHtml(d)}">${escapeHtml(formatShortDate(d))}</option>`).join('')
      : '<option value="">日付なし</option>';
  }
  const pSel = qs('step6-prop-park');
  if (pSel) {
    const parksMap = new Map();
    (data.slot_matrix || []).forEach((r) => {
      if (r.park_code) parksMap.set(r.park_code, formatParkName(r.park_name));
    });
    if (!parksMap.size) {
      parksMap.set('sarue', '猿江');
      parksMap.set('hikari', '光が丘');
      parksMap.set('toneri', '舎人');
    }
    pSel.innerHTML = Array.from(parksMap.entries())
      .map(([c, n]) => `<option value="${escapeHtml(c)}">${escapeHtml(n)}</option>`)
      .join('');
  }

  const pBody = qs('step6-proposals-tbody');
  if (pBody) {
    const propStatusLabels = {
      draft: ['ds-badge-neutral', '下書き'],
      approved: ['ds-badge-ok', '確定済み'],
      superseded: ['ds-badge-neutral', '旧案'],
      cancelled: ['ds-badge-neutral', '取消'],
    };
    const props = data.proposals || [];
    pBody.innerHTML = props.length
      ? props
          .map((p) => {
            const [stCls, stTxt] = propStatusLabels[p.status] || ['ds-badge-neutral', p.status];
            const srcSlot = slotRowLabel(p.source_slot_row);
            return `<tr data-prop-id="${p.proposal_id}">
              <td>${escapeHtml(p.action_type === 'add' ? '追加' : p.action_type === 'cancel' ? '取消' : '移動')}</td>
              <td>${escapeHtml(p.owner_name || p.user_id)}</td>
              <td class="nowrap">${p.source_play_date ? `${escapeHtml(formatShortDate(p.source_play_date))} ${escapeHtml(srcSlot)} ${escapeHtml(formatParkName(p.source_park_name))}` : '—'}</td>
              <td class="nowrap">${p.action_type === 'cancel' ? 'なし（取消）' : `${escapeHtml(formatShortDate(p.play_date))} ${escapeHtml(p.slot_label)} ${escapeHtml(formatParkName(p.park_name))}`}</td>
              <td><span class="ds-badge ${stCls}">${escapeHtml(stTxt)}</span></td>
              <td><button type="button" class="btn btn-danger btn-sm s6-del-prop-btn">削除</button></td>
            </tr>`;
          })
          .join('')
      : '<tr><td colspan="6" class="muted-text" style="text-align:center;padding:18px;">追加・変更の提案はありません（このまま「夕方通りで確定」も選べます）。</td></tr>';

    pBody.querySelectorAll('.s6-del-prop-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const pid = Number(btn.closest('tr').dataset.propId);
        const res = await window.pywebview.api.delete_night_proposal(state.targetYm, pid);
        if (res && res.state) renderStep6(res.state);
      });
    });
  }
}

async function loadStep6() {
  const res = await window.pywebview.api.get_step6_state(state.targetYm);
  if (res && res.ok) renderStep6(res);
}

// === STEP 7: NIGHT EXECUTION & RESUME ===
function renderStep7(data) {
  state.step7Data = data;
  const monthClosed = Boolean(data.month_closed);
  const blockers = data.blockers || [];
  const blkEl = qs('step7-blockers');
  if (blkEl) {
    if (blockers.length) {
      blkEl.innerHTML = `<div class="callout-body"><ul class="callout-list">${blockers.map((b) => `<li>${escapeHtml(b)}</li>`).join('')}</ul></div>`;
      blkEl.classList.remove('hidden');
    } else {
      blkEl.innerHTML = '';
      blkEl.classList.add('hidden');
    }
  }
  const skipBanner = qs('step7-skip-banner');
  if (skipBanner) {
    if (data.skipped_entire_step7) {
      skipBanner.textContent = '⑥で「変更なし（夕方通りで確定）」を選んだため、⑦の夜追加はスキップ済みです。そのまま⑧へ進めます。';
      skipBanner.classList.remove('hidden');
    } else {
      skipBanner.classList.add('hidden');
    }
  }
  const b = data.status_buckets || {};
  const ops = data.ops || [];
  const hasUnsent = (b.unsent || 0) > 0;
  const hasSending = ops.some((o) => o.status === 'sending');
  const canStep8 = Boolean(data.can_proceed_to_step8);
  const needsVerify = !canStep8 && !hasUnsent && !hasSending && ops.length > 0;
  const hasRunBlockers = monthClosed || blockers.length > 0;
  if (qs('step7-start-btn')) qs('step7-start-btn').disabled = hasRunBlockers || !hasUnsent || hasSending;
  if (qs('step7-run-apply-btn')) {
    qs('step7-run-apply-btn').disabled = hasRunBlockers || !hasUnsent || hasSending;
    setButtonPrimary(qs('step7-run-apply-btn'), !hasRunBlockers && hasUnsent && !hasSending);
  }
  if (qs('step7-run-applied-list-btn')) {
    qs('step7-run-applied-list-btn').disabled = monthClosed;
    setButtonPrimary(qs('step7-run-applied-list-btn'), !monthClosed && (needsVerify || hasSending));
  }
  if (qs('step7-reconcile-btn')) qs('step7-reconcile-btn').disabled = monthClosed;
  if (qs('step7-stop-btn')) qs('step7-stop-btn').disabled = monthClosed || !hasSending;
  if (qs('step7-goto-step8-btn')) {
    setButtonPrimary(qs('step7-goto-step8-btn'), canStep8 && !hasUnsent && !hasSending);
  }
  const s7ActionBar = qs('step7-action-bar');
  if (s7ActionBar) {
    s7ActionBar.classList.toggle('hidden', Boolean(data.skipped_entire_step7));
  }
  const s7FooterStatus = qs('step7-footer-status');
  if (s7FooterStatus) {
    if (data.skipped_entire_step7) {
      s7FooterStatus.textContent = '⑥で「変更なし」確定済みのため、⑦はスキップして⑧へ進めます';
    } else if (canStep8) {
      s7FooterStatus.textContent = `反映済み ${b.reflected || 0}件（⑧ 当落結果の確認へ進めます）`;
    } else if (hasUnsent) {
      s7FooterStatus.textContent = `未送信の夜操作が ${b.unsent || 0}件 あります（「1. 夜追加を実行」）`;
    } else {
      s7FooterStatus.textContent = '「2. 申込状況を取得して照合」でサイト反映を確認してください';
    }
  }
  renderKpiStrip('step7-summary-strip', [
    { label: '未送信', value: `${b.unsent || 0} 件` },
    { label: '手作業対応', value: `${b.manual || 0} 件` },
    { label: '送信済・不明', value: `${b.sent || 0} 件` },
    { label: '反映済み', value: `${b.reflected || 0} 件` },
    { label: '見送り', value: `${b.skipped || 0} 件` },
  ]);

  const moveCard = qs('step7-move-card');
  const moveBody = qs('step7-move-tbody');
  if (moveCard && moveBody) {
    const moves = data.move_resume_states || [];
    moveCard.classList.toggle('hidden', moves.length === 0);
    moveBody.innerHTML = moves
      .map((m) => {
        const origSlot = slotRowLabel(m.orig.slot_row);
        const destSlot = slotRowLabel(m.dest.slot_row);
        return `<tr>
          <td>${escapeHtml(m.owner_name || m.user_id)}</td>
          <td class="nowrap">${escapeHtml(formatShortDate(m.orig.play_date))} ${escapeHtml(origSlot)} ${escapeHtml(formatParkName(m.orig.park_name))} (${m.orig.present === null ? '未確認' : m.orig.present ? 'あり' : 'なし'})</td>
          <td class="nowrap">${escapeHtml(formatShortDate(m.dest.play_date))} ${escapeHtml(destSlot)} ${escapeHtml(formatParkName(m.dest.park_name))} (${m.dest.present === null ? '未確認' : m.dest.present ? 'あり' : 'なし'})</td>
          <td><span class="ds-badge ${m.resume_state === 'move_completed' ? 'ds-badge-ok' : m.resume_state === 'unknown' ? 'ds-badge-danger' : 'ds-badge-warn'}">${escapeHtml(m.label)}</span></td>
        </tr>`;
      })
      .join('');
  }

  const tbody = qs('step7-ops-tbody');
  if (!tbody) return;
  if (!ops.length) {
    tbody.innerHTML = '<tr><td colspan="5" class="muted-text" style="text-align:center;padding:18px;">夜変更の操作はありません。</td></tr>';
    return;
  }
  const step7StatusCls = (st) => {
    if (st === 'matched' || st === 'manual_done') return 'ds-badge-ok';
    if (st === 'skipped') return 'ds-badge-neutral';
    if (st === 'not_applied' || st === 'manual_required') return 'ds-badge-warn';
    if (st === 'retryable' || st === 'unknown') return 'ds-badge-danger';
    return 'ds-badge-info';
  };
  tbody.innerHTML = ops
    .map((op) => {
      const done = ['matched', 'manual_done', 'skipped'].includes(op.status);
      const actionsHtml = done
        ? `<span class="muted-text">${op.status === 'skipped' ? '見送り済み' : '対応完了'}</span>`
        : `<div class="toolbar-actions">
            ${
              op.op_type === 'manual_cancel'
                ? '<button type="button" class="btn btn-primary btn-sm s7-manual-done-btn">手動取消完了</button>'
                : '<button type="button" class="btn btn-ghost btn-sm s7-mark-btn" data-outcome="applied">手動送信済みを記録</button>'
            }
            <button type="button" class="btn btn-ghost btn-sm s7-mark-btn" data-outcome="skipped">見送る</button>
          </div>`;
      return `<tr data-op-uid="${escapeHtml(op.op_uid)}">
        <td>${op.op_type === 'manual_cancel' ? '<span class="ds-badge ds-badge-warn">手動取消</span>' : '<span class="ds-badge ds-badge-info">夜追加</span>'}</td>
        <td>${escapeHtml(op.owner_name || op.user_id)}</td>
        <td class="nowrap">${escapeHtml(formatShortDate(op.play_date))} ${escapeHtml(op.slot_label)} ${escapeHtml(formatParkName(op.park_name))}</td>
        <td><span class="ds-badge ${step7StatusCls(op.status)}">${escapeHtml(op.display_status || op.status)}</span></td>
        <td>${actionsHtml}</td>
      </tr>`;
    })
    .join('');

  tbody.querySelectorAll('.s7-manual-done-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const opUid = btn.closest('tr').dataset.opUid;
      const res = await window.pywebview.api.mark_night_manual_done(state.targetYm, opUid);
      if (res && res.state) renderStep7(res.state);
      await loadMonthlyResumeSummary();
    });
  });
  tbody.querySelectorAll('.s7-mark-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const opUid = btn.closest('tr').dataset.opUid;
      const outcome = btn.dataset.outcome;
      const res = await window.pywebview.api.record_night_op_outcome(state.targetYm, { op_uid: opUid, outcome });
      if (res && res.state) renderStep7(res.state);
      await loadMonthlyResumeSummary();
    });
  });
}

async function loadStep7() {
  const res = await window.pywebview.api.get_step7_state(state.targetYm);
  if (res && res.ok) renderStep7(res);
}

// === STEP 8: LOTTERY OUTCOMES ===
function renderStep8(data) {
  state.step8Data = data;
  const s = data.summary || {};
  const canStep9 = Boolean(data.can_proceed_to_step9) && (s.unconfirmed_count || 0) === 0;
  setButtonPrimary(qs('step8-run-elect-btn'), !canStep9);
  setButtonPrimary(qs('step8-reconcile-btn'), false);
  setButtonPrimary(qs('step8-next-btn'), canStep9);
  if (qs('step8-next-btn')) {
    const nextBtn = qs('step8-next-btn');
    nextBtn.disabled = !canStep9 && !s.all_lost && (s.won_count || 0) === 0;
    nextBtn.textContent = s.all_lost ? '⑪ 予約照合・月次締めへ進む →' : '⑨ 確保枠の選択へ進む →';
    setButtonPrimary(nextBtn, canStep9 || Boolean(s.all_lost && (s.unconfirmed_count || 0) === 0));
  }
  const s8FooterStatus = qs('step8-footer-status');
  if (s8FooterStatus) {
    if ((s.total_checked || 0) === 0) {
      s8FooterStatus.textContent = 'まず「当落結果を取得して照合」を実行してください';
    } else if (s.all_lost) {
      s8FooterStatus.textContent = '全件落選が確認されました（⑪ 完了記録へ進めます）';
    } else {
      s8FooterStatus.textContent = `当選 ${s.won_count || 0}件 / 落選 ${s.lose_count || 0}件 / 未確認 ${s.unconfirmed_count || 0}件`;
    }
  }
  renderKpiStrip('step8-summary-strip', [
    { label: '確認対象', value: `${s.total_checked || 0} 件` },
    { label: '当選', value: `${s.won_count || 0} 件` },
    { label: '落選', value: `${s.lose_count || 0} 件` },
    { label: '未確認', value: `${s.unconfirmed_count || 0} 件` },
    { label: '既予約済み', value: `${s.already_reserved_count || 0} 件` },
  ]);
  const lostBanner = qs('step8-all-lost-banner');
  if (lostBanner) {
    if (s.all_lost) {
      lostBanner.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;width:100%;"><span>全件落選が確認されました（⑨⑩を省略して⑪で0面完了を記録できます）。</span><button id="step8-skip-to-11-btn" type="button" class="btn btn-primary btn-sm">⑪ 完了記録へ</button></div>`;
      lostBanner.classList.remove('hidden');
      const b = qs('step8-skip-to-11-btn');
      if (b) b.addEventListener('click', () => switchTab('step11'));
    } else {
      lostBanner.classList.add('hidden');
    }
  }
  const tbody = qs('step8-outcomes-tbody');
  if (!tbody) return;
  const rows = data.outcomes || [];
  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="5" class="muted-text" style="text-align:center;padding:20px;">「当落結果を取得して照合」を押すと最終申込みの当落が表示されます。</td></tr>';
    return;
  }
  const stMap = {
    won: ['ds-badge-ok', '当選'],
    lose: ['ds-badge-neutral', '落選'],
    unconfirmed: ['ds-badge-warn', '未確認（落選扱いにしません）'],
  };
  tbody.innerHTML = rows
    .map((o) => {
      const [cls, lbl] = stMap[o.outcome_status] || ['ds-badge-neutral', o.outcome_status];
      const isProtected =
        o.confirm_status === 'confirmed'
        || o.confirm_status === 'submitted_waiting_reserve'
        || o.confirm_status === 'pending_reflection'
        || o.reservation_status === 'verified_reserved'
        || Boolean(o.reservation_no);
      const resText = o.reservation_status === 'verified_reserved'
        ? 'すでに予約確認済み'
        : (isProtected ? '確定操作済み（保護中）' : '—');
      const noteCell = (o.outcome_status === 'unconfirmed' && !isProtected)
        ? `<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;"><span>${escapeHtml(o.notes || '')}</span><button type="button" class="btn btn-ghost btn-sm s8-confirm-loss-btn" data-outcome-uid="${escapeHtml(o.outcome_uid)}">落選を確認</button></div>`
        : escapeHtml(o.notes || '');
      return `<tr>
        <td>${escapeHtml(o.owner_name || o.user_id)} <span class="cell-subline cell-mono">${escapeHtml(o.user_id)}</span></td>
        <td class="nowrap">${escapeHtml(formatShortDate(o.play_date))} ${escapeHtml(o.slot_label)} ${escapeHtml(formatParkName(o.park_name))}</td>
        <td><span class="ds-badge ${cls}">${escapeHtml(lbl)}</span></td>
        <td>${escapeHtml(resText)}</td>
        <td class="cell-subline">${noteCell}</td>
      </tr>`;
    })
    .join('');
  tbody.querySelectorAll('.s8-confirm-loss-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const outcomeUid = btn.dataset.outcomeUid || '';
      if (!outcomeUid) return;
      const res = await window.pywebview.api.confirm_lottery_loss(state.targetYm, outcomeUid, '落選画面で確認済み');
      if (!res || !res.ok) {
        await showAlert('落選確定できません', (res && res.message) || '状態を確認してください。');
      }
      if (res && res.state) renderStep8(res.state);
      await loadMonthlyResumeSummary();
    });
  });
}

async function loadStep8() {
  const res = await window.pywebview.api.get_step8_state(state.targetYm);
  if (res && res.ok) renderStep8(res);
}

// === STEP 9: WIN SELECTION ===
function renderStep9(data) {
  state.step9Data = data;
  const s = data.summary || {};
  const wonAll = data.won_outcomes || [];
  const isProtectedWin = (w) =>
    w.reservation_status === 'verified_reserved' ||
    w.confirm_status === 'confirmed' ||
    w.confirm_status === 'submitted_waiting_reserve' ||
    (w.secured_courts || 0) > 0 ||
    Boolean(w.reservation_no);
  const unprotectedCount = wonAll.filter((w) => !isProtectedWin(w)).length;
  const skipAllBtn = qs('step9-skip-all-btn');
  if (skipAllBtn) {
    skipAllBtn.classList.remove('btn-ghost', 'btn-primary');
    skipAllBtn.classList.add('btn-danger');
    skipAllBtn.disabled = unprotectedCount === 0;
  }
  const canStep10 = Boolean(data.can_proceed_to_step10) && (s.pending_count || 0) === 0;
  setButtonPrimary(qs('step9-goto-step10-btn'), canStep10);
  if (qs('step9-goto-step10-btn')) {
    qs('step9-goto-step10-btn').disabled = !data.can_proceed_to_step10;
  }
  const s9FooterStatus = qs('step9-footer-status');
  if (s9FooterStatus) {
    if ((s.won_count || 0) === 0) {
      s9FooterStatus.textContent = '当選枠はありません';
    } else if (canStep10) {
      s9FooterStatus.textContent = `確保 ${s.selected_count || 0}件・見送り ${s.skipped_count || 0}件（⑩ 当選確定へ進めます）`;
    } else {
      s9FooterStatus.textContent = `未選択が ${s.pending_count || 0}件 あります（「確保する / 見送る」を選んでください）`;
    }
  }
  renderKpiStrip('step9-summary-strip', [
    { label: '当選合計', value: `${s.won_count || 0} 件` },
    { label: '確保する', value: `${s.selected_count || 0} 件` },
    { label: '見送る', value: `${s.skipped_count || 0} 件` },
    { label: '未選択', value: `${s.pending_count || 0} 件` },
  ]);
  const cont = qs('step9-groups-container');
  if (!cont) return;
  const groups = (data.slot_groups || []).filter((g) => g.won_count > 0);
  if (!groups.length) {
    cont.innerHTML = '<div class="ledger-card card-pad muted-text" style="text-align:center;">選択できる当選枠はありません。</div>';
    return;
  }
  cont.innerHTML = groups
    .map((g) => {
      const gapText =
        g.gap_against_desired === 0
          ? '<span class="ds-badge ds-badge-ok">希望ぴったり</span>'
          : g.gap_against_desired < 0
            ? `<span class="ds-badge ds-badge-warn">あと ${Math.abs(g.gap_against_desired)} 面不足</span>`
            : `<span class="ds-badge ds-badge-info">希望より +${g.gap_against_desired} 面</span>`;
      const itemsHtml = g.items
        .map((w) => {
          const protectedWin = isProtectedWin(w);
          const protBadge =
            w.reservation_status === 'verified_reserved'
              ? '<span class="ds-badge ds-badge-ok" style="margin-left:6px;">予約確認済み（変更不可）</span>'
              : protectedWin
                ? '<span class="ds-badge ds-badge-info" style="margin-left:6px;">確定記録済み</span>'
                : '';
          return `<div class="step9-win-row" data-outcome-uid="${escapeHtml(w.outcome_uid)}">
            <div>
              <strong>${escapeHtml(w.owner_name || w.user_id)}</strong>
              <span class="cell-subline cell-mono">${escapeHtml(w.user_id)}</span>${protBadge}
            </div>
            <div class="toolbar-actions">
              <button type="button" class="btn ${w.selection_status === 'confirm' ? 'is-picked-confirm' : 'btn-ghost'} btn-sm s9-pick-btn" data-dec="confirm" aria-pressed="${w.selection_status === 'confirm'}">確保する</button>
              <button type="button" class="btn ${w.selection_status === 'skip' ? 'btn-danger' : 'btn-ghost'} btn-sm s9-pick-btn" data-dec="skip" aria-pressed="${w.selection_status === 'skip'}" ${protectedWin ? 'disabled title="確定または予約確認済みの枠は見送りに変更できません"' : ''}>見送る</button>
              <button type="button" class="btn ${w.selection_status === 'unselected' ? 'btn-active-neutral' : 'btn-ghost'} btn-sm s9-pick-btn" data-dec="unselected" aria-pressed="${w.selection_status === 'unselected'}" ${protectedWin ? 'disabled title="確定または予約確認済みの枠は未判断へ戻せません"' : ''}>未判断に戻す</button>
            </div>
          </div>`;
        })
        .join('');
      return `<div class="step9-group-card">
        <div class="step9-group-head">
          <div><strong>${escapeHtml(formatShortDate(g.play_date))} ${escapeHtml(g.slot_label)} ${escapeHtml(formatParkName(g.park_name))}</strong>　希望 ${g.desired_courts}面 ／ 当選 ${g.won_count}件 ／ 選択 ${g.selected_count}件</div>
          <div>${gapText}</div>
        </div>
        ${itemsHtml}
      </div>`;
    })
    .join('');

  cont.querySelectorAll('.s9-pick-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const uid = btn.closest('.step9-win-row').dataset.outcomeUid;
      const dec = btn.dataset.dec;
      const res = await window.pywebview.api.toggle_win_selection(state.targetYm, uid, dec);
      if (!res || !res.ok) {
        await showAlert('変更できません', (res && res.message) || '確定または予約確認済みの枠は変更できません。');
      }
      if (res && res.state) renderStep9(res.state);
      await loadMonthlyResumeSummary();
    });
  });
}

async function loadStep9() {
  const res = await window.pywebview.api.get_step9_state(state.targetYm);
  if (res && res.ok) renderStep9(res);
}

// === STEP 10: WIN CONFIRMATION (CAPTURE SAFE) ===
function renderStep10(data) {
  state.step10Data = data;
  const sBanner = qs('step10-safety-banner');
  if (sBanner) {
    sBanner.textContent = '安全モード: サイト上の確定ボタンは自動押下しません。手続き後に利用目的・予定人数を記録してください。';
  }
  const s = data.summary || {};
  const hasPendingInput = (s.pending_input_count || 0) > 0;
  const canStep11 = Boolean(data.can_proceed_to_step11) && !hasPendingInput;
  setButtonPrimary(qs('step10-bulk-confirm-btn'), hasPendingInput);
  setButtonPrimary(qs('step10-goto-step11-btn'), canStep11);
  if (qs('step10-goto-step11-btn')) {
    qs('step10-goto-step11-btn').disabled = (s.total_selected || 0) > 0 && (s.confirmed_count || 0) === 0;
  }
  const s10FooterStatus = qs('step10-footer-status');
  if (s10FooterStatus) {
    if ((s.total_selected || 0) === 0) {
      s10FooterStatus.textContent = '確保選択された枠はありません（⑪へ進めます）';
    } else if (hasPendingInput) {
      s10FooterStatus.textContent = `未完了が ${s.pending_input_count || 0}件 あります（利用目的・人数を入力して確定記録）`;
    } else {
      s10FooterStatus.textContent = `全 ${s.confirmed_count || 0}件の確定記録が完了しました`;
    }
  }
  renderKpiStrip('step10-summary-strip', [
    { label: '確保選択枠', value: `${s.total_selected || 0} 件` },
    { label: '確定記録済み', value: `${s.confirmed_count || 0} 件` },
    { label: '画面確認のみ', value: `${s.captured_count || 0} 件` },
    { label: '未完了・要入力', value: `${s.pending_input_count || 0} 件` },
  ]);

  const tbody = qs('step10-items-tbody');
  if (!tbody) return;
  tbody.querySelectorAll('tr[data-outcome-uid]').forEach((tr) => {
    const uid = tr.dataset.outcomeUid;
    if (!uid) return;
    const pEl = tr.querySelector('.s10-purpose');
    const cEl = tr.querySelector('.s10-people');
    const rEl = tr.querySelector('.s10-resno');
    state.step10Drafts[uid] = {
      purpose: pEl ? pEl.value : '',
      people_count: cEl ? cEl.value : '',
      reservation_no: rEl ? rEl.value : '',
    };
  });
  const items = data.items || [];
  if (!items.length) {
    tbody.innerHTML = '<tr><td colspan="6" class="muted-text" style="text-align:center;padding:20px;">⑨で確保に選んだ当選枠がありません。</td></tr>';
    return;
  }
  tbody.innerHTML = items
    .map((it) => {
      const f = it.confirm_form || {};
      const draft = state.step10Drafts[it.outcome_uid] || null;
      const valPurpose = draft ? draft.purpose : (f.purpose || '');
      const valPeople = draft ? draft.people_count : (f.people_count || '');
      const valResNo = draft ? draft.reservation_no : (it.reservation_no || f.reservation_no || '');
      const badgeCls = it.confirm_status === 'confirmed' ? 'ds-badge-ok' : it.confirm_status === 'captured' ? 'ds-badge-info' : 'ds-badge-neutral';
      const badgeTxt = it.confirm_status === 'confirmed' ? '確定記録済' : it.confirm_status === 'captured' ? '画面確認済' : '未記録';
      const confirmBtnCls = 'btn-ghost';
      const confirmBtnTxt = it.confirm_status === 'confirmed' ? '更新' : '確定記録';
      return `<tr data-outcome-uid="${escapeHtml(it.outcome_uid)}">
        <td>${escapeHtml(it.owner_name || it.user_id)}${it.multi_win_same_user ? '<span class="multi-win-note">同人複数当選</span>' : ''}<div class="cell-subline cell-mono">${escapeHtml(it.user_id)}</div></td>
        <td><span class="nowrap">${escapeHtml(formatShortDate(it.play_date))} ${escapeHtml(it.slot_label)}</span><div class="cell-subline">${escapeHtml(formatParkName(it.park_name))}</div></td>
        <td><input type="text" class="input input-full s10-purpose" value="${escapeHtml(valPurpose)}" placeholder="サイト上の利用目的" /></td>
        <td><input type="number" min="1" class="input input-full s10-people" value="${escapeHtml(valPeople)}" placeholder="人数" /></td>
        <td><input type="text" class="input input-full s10-resno" value="${escapeHtml(valResNo)}" placeholder="任意" /></td>
        <td>
          <div class="toolbar-actions">
            <span class="ds-badge ${badgeCls}">${escapeHtml(badgeTxt)}</span>
            <button type="button" class="btn ${confirmBtnCls} btn-sm s10-confirm-btn">${confirmBtnTxt}</button>
          </div>
        </td>
      </tr>`;
    })
    .join('');

  tbody.querySelectorAll('tr[data-outcome-uid]').forEach((tr) => {
    const uid = tr.dataset.outcomeUid;
    const syncDraft = () => {
      state.step10Drafts[uid] = {
        purpose: tr.querySelector('.s10-purpose').value,
        people_count: tr.querySelector('.s10-people').value,
        reservation_no: tr.querySelector('.s10-resno').value,
      };
    };
    tr.querySelectorAll('input').forEach((inp) => inp.addEventListener('input', syncDraft));
  });

  tbody.querySelectorAll('.s10-confirm-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const tr = btn.closest('tr');
      const uid = tr.dataset.outcomeUid;
      const purpose = tr.querySelector('.s10-purpose').value;
      const peopleRaw = tr.querySelector('.s10-people').value;
      const resNo = tr.querySelector('.s10-resno').value;
      const res = await window.pywebview.api.record_win_confirmation(state.targetYm, uid, {
        status: 'confirmed',
        purpose,
        people_count: peopleRaw ? Number(peopleRaw) : null,
        reservation_no: resNo,
      });
      if (!res || !res.ok) {
        await showAlert('入力確認', (res && res.message) || '利用目的と予定人数を確認してください。');
        return;
      }
      delete state.step10Drafts[uid];
      if (res.state) renderStep10(res.state);
      await loadMonthlyResumeSummary();
    });
  });
}

async function loadStep10() {
  const res = await window.pywebview.api.get_step10_state(state.targetYm);
  if (res && res.ok) renderStep10(res);
}

// === STEP 11: RESERVATION RECONCILIATION & CLOSE ===
function renderStep11(data) {
  state.step11Data = data;
  const s = data.summary || {};
  const needsReserveFetch =
    !data.month_closed &&
    (s.total_verified_courts || 0) === 0 &&
    (s.pending_reflection_count || 0) > 0;
  if (qs('step11-run-reserve-btn')) {
    qs('step11-run-reserve-btn').disabled = Boolean(data.month_closed);
    setButtonPrimary(qs('step11-run-reserve-btn'), needsReserveFetch);
  }
  if (qs('step11-reconcile-btn')) {
    qs('step11-reconcile-btn').disabled = Boolean(data.month_closed);
    setButtonPrimary(qs('step11-reconcile-btn'), false);
  }
  renderKpiStrip('step11-summary-strip', [
    { label: '希望計', value: `${s.total_desired_courts || 0} 面` },
    { label: '予約確認済', value: `${s.total_verified_courts || 0} 面` },
    { label: '不足合計（枠別）', value: `${s.total_shortage || 0} 面` },
    { label: '超過合計', value: `${s.total_excess || 0} 面` },
    { label: '反映待ち', value: `${s.pending_reflection_count || 0} 件` },
  ]);

  const closedBanner = qs('step11-closed-banner');
  if (closedBanner) {
    if (data.month_closed) {
      closedBanner.textContent = `${formatYmLabel(data.target_ym)} は締め完了済みです（${formatShortTimestamp(data.month_closed_at)}）。`;
      closedBanner.classList.remove('hidden');
    } else {
      closedBanner.classList.add('hidden');
    }
  }

  const alertsEl = qs('step11-alerts-banner');
  if (alertsEl) {
    const msgs = (data.upstream_blockers || []).map((b) => b.message).filter(Boolean);
    if (s.pending_reflection_count > 0) msgs.push(`反映待ち ${s.pending_reflection_count} 件（サイトに掲載されるまで確定済みにしません）`);
    if (s.duplicate_count > 0) msgs.push(`同日時の重複予約 ${s.duplicate_count} 件`);
    if (s.duplicate_rows_count > 0) msgs.push(`同一予約の重複行 ${s.duplicate_rows_count} 件を1面として集計済み`);
    if (s.fetch_failed_count > 0) msgs.push(`取得失敗 ${s.fetch_failed_count} 件`);
    if (s.other_scope_count > 0) msgs.push(`対象外(他月/他種目) ${s.other_scope_count} 件は集計から除外`);
    if (msgs.length) {
      const resumeStep = data.resume_step && STEP_NUM_TO_TAB[data.resume_step] ? Number(data.resume_step) : null;
      const resumeBtnHtml =
        !data.month_closed && resumeStep && resumeStep !== 11
          ? `<button id="step11-resume-step-btn" type="button" class="btn btn-primary btn-sm" style="flex-shrink:0;">${CIRCLED_STEPS[resumeStep] || resumeStep} へ戻る</button>`
          : '';
      alertsEl.innerHTML = `<div style="display:flex;align-items:center;justify-content:space-between;gap:12px;width:100%;flex-wrap:wrap;"><span>${msgs.map((m) => escapeHtml(m)).join(' ／ ')}</span>${resumeBtnHtml}</div>`;
      alertsEl.classList.remove('hidden');
      const rBtn = qs('step11-resume-step-btn');
      if (rBtn && resumeStep) {
        rBtn.addEventListener('click', () => switchTab(STEP_NUM_TO_TAB[resumeStep]));
      }
    } else {
      alertsEl.classList.add('hidden');
    }
  }

  const closeBtn = qs('step11-close-month-btn');
  if (closeBtn) {
    if (data.month_closed) {
      closeBtn.disabled = true;
      closeBtn.textContent = '締め完了済み';
      setButtonPrimary(closeBtn, false);
    } else if (!data.can_close_cleanly) {
      closeBtn.disabled = false;
      closeBtn.textContent = '事情メモ付きで締める';
      setButtonPrimary(closeBtn, false);
    } else {
      closeBtn.disabled = false;
      closeBtn.textContent = '今月を締める';
      setButtonPrimary(closeBtn, !needsReserveFetch);
    }
  }

  const tbody = qs('step11-slots-tbody');
  if (!tbody) return;
  const rows = data.slot_reconciliation || [];
  tbody.innerHTML = rows.length
    ? rows
        .map(
          (r) => `<tr>
            <td class="cell-num">${escapeHtml(formatShortDate(r.play_date))}</td>
            <td class="nowrap">${escapeHtml(r.slot_label)}</td>
            <td>${escapeHtml(formatParkName(r.park_name))}</td>
            <td class="cell-num">${r.desired_courts}</td>
            <td class="cell-num">${r.selected_count}</td>
            <td class="cell-num"><strong>${r.verified_reserved_count}</strong></td>
            <td class="cell-num">${r.pending_reflection_count}</td>
            <td class="cell-num">${r.shortage > 0 ? `<span class="ds-badge ds-badge-warn">${r.shortage}</span>` : '0'}</td>
            <td class="cell-num">${r.excess > 0 ? `<span class="ds-badge ds-badge-info">+${r.excess}</span>` : '0'}</td>
          </tr>`
        )
        .join('')
    : '<tr><td colspan="9" class="muted-text" style="text-align:center;padding:20px;">対象月の枠データがありません。</td></tr>';
}

async function loadStep11() {
  const res = await window.pywebview.api.get_step11_state(state.targetYm);
  if (res && res.ok) renderStep11(res);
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
        <td class="cell-num">${escapeHtml(formatDateSlash(a.expiry_date) || '-')}</td>
        <td class="cell-subline cell-num" style="margin:0;">${escapeHtml(formatShortTimestamp(a.last_checked_at) || '-')}</td>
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
  const installBtn = qs('install-update-btn');
  if (!silent && box) box.textContent = '最新版を確認中...';
  const info = await window.pywebview.api.check_for_updates();
  state.updateInfo = info;
  const banner = qs('update-banner');
  const nowTime = new Date().toLocaleTimeString('ja-JP', { hour: '2-digit', minute: '2-digit' });
  if (!info || !info.ok) {
    if (!silent && box) box.textContent = info ? info.message : '確認に失敗しました。';
    if (installBtn) {
      installBtn.disabled = true;
      setButtonPrimary(installBtn, false);
    }
    return;
  }
  if (info.has_update) {
    qs('update-banner-text').textContent = `v${info.latest_version} あり`;
    banner.classList.remove('hidden');
    if (installBtn) {
      installBtn.disabled = false;
      setButtonPrimary(installBtn, true);
    }
    if (box) box.textContent = `最新バージョン: v${info.latest_version} (現在 v${info.current_version}) [${nowTime}]\n${info.release_notes || ''}`;
  } else {
    banner.classList.add('hidden');
    if (installBtn) {
      installBtn.disabled = true;
      setButtonPrimary(installBtn, false);
    }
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
    state.lastToolContext = null;
    if (!state.running) {
      state.runBannerVisible = false;
      syncInlineRunBanner();
    }
    populateYearMonthControls(state.targetYm);
    await loadAccountWorkspaceSummary();
    await loadMonthlyResumeSummary();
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

  const initial = await window.pywebview.api.get_initial_state();
  state.targetYm = initial.targetYm || '';
  populateYearMonthControls(state.targetYm);
  if (qs('app-version-badge')) qs('app-version-badge').textContent = `v${initial.version || '2.0.7'}`;
  if (workersInput) workersInput.value = initial.workers || 3;
  setStatus({ text: initial.statusText || '待機中', state: initial.statusState || 'idle' });
  setProgress({ countsText: initial.progressText || '完了件数: 0 / 0', percent: initial.progressPercent || 0 });
  setRunning({ running: initial.running, activeTool: initial.activeTool });

  if (initial.demoMode) {
    const demoBar = qs('demo-mode-banner');
    if (demoBar) demoBar.classList.remove('hidden');
    const demoDateEl = qs('demo-mode-date');
    if (demoDateEl && initial.demoToday) {
      demoDateEl.textContent = `想定日: ${formatDateSlash(initial.demoToday)}`;
    }
  }
  if (initial.recoveryNotice) await showAlert('設定の復旧', initial.recoveryNotice);
  await loadAccountWorkspaceSummary();
  await loadStep1();
  await loadMonthlyResumeSummary();
  runUpdateCheck(true).catch(() => {});
}

// === EVENT LISTENERS ===
document.addEventListener('click', (e) => {
  const target = e.target instanceof Element ? e.target : null;
  qsa('details.more-actions-menu[open]').forEach((menu) => {
    if (!target || !menu.contains(target) || target.closest('.more-actions-popover button')) {
      menu.open = false;
    }
  });
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    const visibleModals = qsa('.modal-backdrop:not(.hidden)');
    if (visibleModals.length) {
      const topModal = visibleModals.find((el) => el.classList.contains('is-top')) || visibleModals[visibleModals.length - 1];
      hideModal(topModal.id, { invokeCancel: true });
      return;
    }
    const openMenus = qsa('details.more-actions-menu[open]');
    if (openMenus.length) {
      openMenus.forEach((menu) => { menu.open = false; });
      return;
    }
    if (state.activeWorkspace === 'settings') {
      qs('settings-back-btn')?.click();
    }
  }
});

qsa('[data-modal-close]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const targetId = btn.dataset.modalClose;
    if (targetId) hideModal(targetId, { invokeCancel: true });
  });
});

if (qs('open-log-btn')) {
  qs('open-log-btn').addEventListener('click', () => openLogModal());
}
if (qs('inline-open-log-btn')) {
  qs('inline-open-log-btn').addEventListener('click', () => openLogModal());
}
if (qs('log-modal-close-btn')) {
  qs('log-modal-close-btn').addEventListener('click', () => hideModal('log-modal'));
}
if (inlineRunDismissBtn) {
  inlineRunDismissBtn.addEventListener('click', () => {
    if (state.running) return;
    state.runBannerVisible = false;
    syncInlineRunBanner();
  });
}
if (inlineStopBtn) {
  inlineStopBtn.addEventListener('click', async () => {
    const confirmed = await showConfirm('停止', ['現在実行中のツールを停止しますか？']);
    if (!confirmed) return;
    inlineStopBtn.disabled = true;
    await window.pywebview.api.stop_current_run();
    inlineStopBtn.disabled = false;
  });
}

if (qs('open-help-btn')) {
  qs('open-help-btn').addEventListener('click', () => openHelp());
}

if (qs('toggle-password-visibility-btn') && qs('setting-password-input')) {
  qs('toggle-password-visibility-btn').addEventListener('click', () => {
    const inp = qs('setting-password-input');
    const btn = qs('toggle-password-visibility-btn');
    const nextShow = inp.type === 'password';
    inp.type = nextShow ? 'text' : 'password';
    btn.textContent = nextShow ? '隠す' : '表示';
    btn.setAttribute('aria-pressed', nextShow ? 'true' : 'false');
  });
}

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
qs('header-goto-run-btn').addEventListener('click', () => openLogModal());
qs('header-stop-btn').addEventListener('click', async () => {
  const confirmed = await showConfirm('停止', ['現在実行中のツールを停止しますか？']);
  if (!confirmed) return;
  await window.pywebview.api.stop_current_run();
});

qsa('[data-acc-tab]').forEach((btn) => {
  btn.addEventListener('click', () => switchAccountTab(btn.dataset.accTab));
});

qsa('.phase-btn').forEach((btn) => {
  btn.addEventListener('click', () => {
    const phase = btn.dataset.phase;
    const steps = PHASE_STEPS[phase] || [];
    if (!steps.length) return;
    const currentTab = state.resumeSummary ? STEP_NUM_TO_TAB[state.resumeSummary.current_step] : null;
    if (currentTab && steps.includes(currentTab)) {
      switchTab(currentTab);
      return;
    }
    const remembered = state.lastTabByPhase[phase];
    switchTab(remembered && steps.includes(remembered) ? remembered : steps[0]);
  });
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
  if (action === 'sync_roster') {
    clearStep1SyncError();
    const retrySync = async () => {
      qs('step1-primary-btn')?.click();
    };
    const res = await window.pywebview.api.sync_fixed_roster(state.targetYm);
    if (!res || !res.ok) {
      if (res && res.error_code === 'not_configured') {
        openFixedRosterModal();
      } else {
        renderStep1SyncError(res, retrySync);
      }
      return;
    }
    await loadAccountWorkspaceSummary();
    await loadRosterAccounts();
    await loadStep1();
    await loadMonthlyResumeSummary();
  } else if (action === 'open_accounts') {
    switchWorkspace('accounts', { fromMonthly: true, accTab: 'roster' });
  } else if (action === 'open_renewals') {
    switchWorkspace('accounts', { fromMonthly: true, accTab: 'renewals' });
  } else if (action === 'verify_all' || action === 'verify_remaining') {
    await startLimitVerification([], 'monthly_step1');
  } else if (action === 'go_step2') {
    switchTab('plan');
  }
});

if (qs('step1-goto-step2-btn')) {
  qs('step1-goto-step2-btn').addEventListener('click', () => {
    switchTab('plan');
  });
}

qs('step1-toggle-list-btn').addEventListener('click', () => {
  const card = qs('step1-members-card');
  const currentlyOpen = card && !card.classList.contains('hidden');
  state.step1ListOpen = !currentlyOpen;
  if (state.step1Data) renderStep1(state.step1Data);
  if (!currentlyOpen && card) {
    card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
});

qs('step1-sync-roster-btn').addEventListener('click', async () => {
  clearStep1SyncError();
  const res = await window.pywebview.api.sync_fixed_roster(state.targetYm);
  if (!res || !res.ok) {
    if (res && res.error_code === 'not_configured') {
      openFixedRosterModal();
    } else {
      renderStep1SyncError(res, () => qs('step1-sync-roster-btn')?.click());
    }
    return;
  }
  await loadAccountWorkspaceSummary();
  await loadRosterAccounts();
  await loadStep1();
  await loadMonthlyResumeSummary();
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
  await loadAccountWorkspaceSummary();
  await loadRosterAccounts();
  await loadRenewals();
  await loadStep1();
  const d = res.diff || {};
  const lines = [
    `タブ「${res.tab_name}」: 計 ${d.total_loaded || 0}名`,
    `新規: ${d.added || 0}名 / 更新: ${d.updated || 0}名 / 変更なし: ${d.unchanged || 0}名`,
    `名簿から外れた人: ${d.removed || 0}名 / 重複・空欄: ${(d.duplicates || 0) + (d.blank_ids || 0)}件`,
  ];
  await showAlert('名簿読み込み完了', lines.join('\n'));
});

if (qs('roster-verify-all-btn')) {
  qs('roster-verify-all-btn').addEventListener('click', () => {
    startLimitVerification([], 'all_roster');
  });
}

if (qs('renewals-recheck-requested-btn')) {
  qs('renewals-recheck-requested-btn').addEventListener('click', () => {
    const ids = state.renewalRequestedIds || [];
    if (ids.length) startLimitVerification(ids, '');
  });
}

qs('roster-search-input').addEventListener('input', () => renderRosterAccounts());
qs('roster-filter-select').addEventListener('change', (e) => {
  state.rosterFilter = e.target.value || 'all';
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
  if (countsTool) await handleToolClick(countsTool, true, { preferredCountsMode: 'evening' });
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
  const container = qs('step2-events-container');
  if (!container) return;
  const blankVote = Array.from(container.querySelectorAll('input.step2-vote-input')).find((inp) => inp.value === '');
  const targetEl = blankVote || container.querySelector('.park-choice-btn:not(.is-selected)') || container.querySelector('input.step2-vote-input');
  if (targetEl) {
    targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    targetEl.focus();
  }
});

if (qs('step2-handoff-footer-btn')) {
  qs('step2-handoff-footer-btn').addEventListener('click', () => openHandoffModal());
}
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

// Resume & Step 3-11 events
const bindClick = (id, fn) => {
  const el = qs(id);
  if (el) el.addEventListener('click', fn);
};

bindClick('resume-cta-btn', () => {
  const tab = (qs('resume-cta-btn') && qs('resume-cta-btn').dataset.gotoTab) || 'step1';
  switchTab(tab);
});

qsa('#step3-view-tabs [data-step3-view]').forEach((btn) => {
  btn.addEventListener('click', () => {
    state.step3View = btn.dataset.step3View;
    if (state.step3Data) renderStep3(state.step3Data);
  });
});
bindClick('step3-preview-btn', async () => {
  const pv = await window.pywebview.api.preview_step3_recalculation(state.targetYm, null);
  if (pv && pv.ok) {
    state.step3Preview = pv;
    renderStep3Preview();
  }
});
bindClick('step3-preview-revert-btn', () => {
  state.step3Preview = null;
  renderStep3Preview();
});
bindClick('step3-preview-apply-btn', async () => {
  const keys = state.step3Preview ? state.step3Preview.unlock_keys || null : null;
  const res = await window.pywebview.api.apply_step3_recalculation(state.targetYm, keys);
  if (!res || !res.ok) {
    await showAlert('再計算エラー', (res && res.message) || '反映できませんでした。');
    return;
  }
  state.step3Preview = null;
  if (res.state) renderStep3(res.state);
  else await loadStep3();
  await loadMonthlyResumeSummary();
});
bindClick('step3-edit-close-btn', () => {
  state.step3EditingTicket = null;
  if (qs('step3-edit-panel')) qs('step3-edit-panel').classList.add('hidden');
  if (state.step3Data) renderStep3(state.step3Data);
});
bindClick('step3-move-slot-btn', async () => {
  if (!state.step3EditingTicket) return;
  const val = qs('step3-move-slot-select').value;
  if (!val) return;
  const [pd, sr, pk] = val.split('|');
  await runStep3Mutation({
    op: 'move_slot',
    user_id: state.step3EditingTicket.user_id,
    pref_index: state.step3EditingTicket.pref_index,
    play_date: pd,
    slot_row: Number(sr),
    park_code: pk,
  });
});
bindClick('step3-move-person-btn', async () => {
  if (!state.step3EditingTicket) return;
  const toUid = qs('step3-move-person-select').value;
  if (!toUid) return;
  await runStep3Mutation({
    op: 'move_person',
    user_id: state.step3EditingTicket.user_id,
    pref_index: state.step3EditingTicket.pref_index,
    to_user_id: toUid,
  });
});
bindClick('step3-swap-btn', async () => {
  if (!state.step3EditingTicket) return;
  const val = qs('step3-swap-select').value;
  if (!val) return;
  const [uidB, piB] = val.split('|');
  await runStep3Mutation({
    op: 'swap',
    user_id: state.step3EditingTicket.user_id,
    pref_index: state.step3EditingTicket.pref_index,
    other_user_id: uidB,
    other_pref_index: Number(piB),
  });
});
bindClick('step3-toggle-lock-btn', async () => {
  if (!state.step3EditingTicket) return;
  const nextLocked = !state.step3EditingTicket.is_locked;
  await runStep3Mutation({
    op: 'toggle_lock',
    user_id: state.step3EditingTicket.user_id,
    pref_index: state.step3EditingTicket.pref_index,
    locked: nextLocked,
  });
  if (state.step3EditingTicket) {
    state.step3EditingTicket.is_locked = nextLocked;
    const lockBtn = qs('step3-toggle-lock-btn');
    if (lockBtn) lockBtn.textContent = nextLocked ? '固定を解除する' : 'この票を固定する';
  }
});
bindClick('step3-delete-ticket-btn', async () => {
  if (!state.step3EditingTicket) return;
  await runStep3Mutation({
    op: 'remove',
    user_id: state.step3EditingTicket.user_id,
    pref_index: state.step3EditingTicket.pref_index,
  });
});
bindClick('alloc-export-csv-btn', async () => {
  const res = await window.pywebview.api.export_csv_dialog('allocations', state.targetYm);
  if (res.ok) await showAlert('CSV出力', `保存しました: ${res.path}`);
  else if (!res.cancelled) await showAlert('エラー', res.message || '出力に失敗しました。');
});
bindClick('step3-commit-btn', async () => {
  const res = await window.pywebview.api.commit_step3_handoff(state.targetYm);
  if (!res || !res.ok) {
    await showAlert('④へ進めない条件があります', (res && res.message) || '割り振りを確認してください。');
    return;
  }
  await loadMonthlyResumeSummary();
  switchTab('step4');
});

// Step 4 events
bindClick('step4-start-btn', async () => {
  const resumeOnly = Boolean(state.step4Data && state.step4Data.is_partial_stopped);
  const res = await window.pywebview.api.start_evening_submission(state.targetYm, { resume_only: resumeOnly, mode: 'manual' });
  if (!res || !res.ok) {
    await showAlert('送信開始できません', (res && res.message) || '状態を確認してください。');
    return;
  }
  if (res.state) renderStep4(res.state);
  await loadMonthlyResumeSummary();
});
bindClick('step4-stop-btn', async () => {
  const res = await window.pywebview.api.mark_evening_ops_stopped(state.targetYm);
  if (res && res.state) renderStep4(res.state);
  await loadMonthlyResumeSummary();
});
bindClick('step4-run-tool-btn', async () => {
  const tool = state.tools.find((t) => t.filename === 'tools/抽選申し込み.py');
  if (tool) {
    const v = state.step4Data ? String(state.step4Data.alloc_version || '') : '';
    await handleToolClick(tool, true, { alloc_phase: 'evening', workflow_step: 'step4', workflow_strict: true, alloc_version: v });
  }
});
bindClick('step4-goto-step5-btn', () => switchTab('step5'));

// Step 5 events
bindClick('step5-run-tool-btn', async () => {
  const tool = state.tools.find((t) => t.filename === 'tools/申し込み内容確認.py');
  if (tool) await handleToolClick(tool, true, { alloc_phase: 'evening', workflow_step: 'step5', fresh_fetch: true, workflow_strict: true });
});
bindClick('step5-reconcile-btn', async () => {
  const res = await window.pywebview.api.reconcile_evening_applications(state.targetYm);
  if (res && res.state) renderStep5(res.state);
  await loadMonthlyResumeSummary();
});
bindClick('step5-goto-step6-btn', () => switchTab('step6'));

function syncStep6ProposalFormState() {
  const kindEl = qs('step6-prop-kind');
  const userEl = qs('step6-prop-user');
  const srcEl = qs('step6-prop-source');
  const dateEl = qs('step6-prop-date');
  const slotEl = qs('step6-prop-slot');
  const parkEl = qs('step6-prop-park');
  if (!kindEl || !srcEl) return;
  const kind = kindEl.value;
  if (kind === 'add') {
    srcEl.value = '';
    srcEl.disabled = true;
    if (dateEl) dateEl.disabled = false;
    if (slotEl) slotEl.disabled = false;
    if (parkEl) parkEl.disabled = false;
    if (userEl) {
      userEl.disabled = false;
      const selOpt = userEl.options[userEl.selectedIndex];
      const rem = selOpt && selOpt.dataset ? Number(selOpt.dataset.remaining || 0) : 0;
      if (rem <= 0) {
        const opts = Array.from(userEl.options);
        const best =
          opts.find((o) => Number(o.dataset.remaining || 0) > 0 && o.dataset.reserve === '1') ||
          opts.find((o) => Number(o.dataset.remaining || 0) > 0);
        if (best) userEl.value = best.value;
      }
    }
  } else if (kind === 'cancel') {
    srcEl.disabled = false;
    if (!srcEl.value && srcEl.options.length > 1) srcEl.value = srcEl.options[1].value;
    if (dateEl) dateEl.disabled = true;
    if (slotEl) slotEl.disabled = true;
    if (parkEl) parkEl.disabled = true;
  } else {
    srcEl.disabled = false;
    if (!srcEl.value && srcEl.options.length > 1) srcEl.value = srcEl.options[1].value;
    if (dateEl) dateEl.disabled = false;
    if (slotEl) slotEl.disabled = false;
    if (parkEl) parkEl.disabled = false;
  }
  if (kind !== 'add' && userEl) {
    userEl.disabled = true;
    if (srcEl.value) {
      const selOpt = srcEl.options[srcEl.selectedIndex];
      const srcUid = selOpt && selOpt.dataset ? selOpt.dataset.userId : '';
      if (srcUid) userEl.value = srcUid;
    }
  }
}

if (qs('step6-prop-kind')) {
  qs('step6-prop-kind').addEventListener('change', syncStep6ProposalFormState);
}
if (qs('step6-prop-source')) {
  qs('step6-prop-source').addEventListener('change', syncStep6ProposalFormState);
}

// Step 6 events
bindClick('step6-fetch-counts-btn', async () => {
  const tool = state.tools.find((t) => t.requiresCountsMode);
  if (tool) await handleToolClick(tool, true, { presetCountsMode: 'night' });
});
bindClick('step6-prop-add-btn', async () => {
  const kind = qs('step6-prop-kind').value;
  const srcEl = qs('step6-prop-source');
  const selOpt = srcEl && srcEl.value ? srcEl.options[srcEl.selectedIndex] : null;
  const srcUid = selOpt && selOpt.dataset ? selOpt.dataset.userId : '';
  const res = await window.pywebview.api.create_or_toggle_night_proposal(state.targetYm, {
    action_type: kind,
    user_id: (kind !== 'add' && srcUid) ? srcUid : qs('step6-prop-user').value,
    target_op_uid: kind === 'add' ? '' : srcEl.value,
    play_date: qs('step6-prop-date').value,
    slot_row: Number(qs('step6-prop-slot').value || 5),
    park_code: qs('step6-prop-park').value,
  });
  if (!res || !res.ok) {
    await showAlert('提案追加エラー', (res && res.message) || 'この組み合わせは追加できません。');
    return;
  }
  if (res.state) renderStep6(res.state);
});
bindClick('step6-keep-btn', async () => {
  const res = await window.pywebview.api.keep_evening_without_changes(state.targetYm);
  if (!res || !res.ok) {
    await showAlert('確定できません', (res && res.message) || 'Step ⑤の確認状態を見直してください。');
    if (res && res.state) renderStep6(res.state);
    return;
  }
  await loadMonthlyResumeSummary();
  switchTab('step7');
});
bindClick('step6-approve-btn', async () => {
  let res = await window.pywebview.api.approve_night_changes(state.targetYm, false);
  if (res && res.needs_confirm) {
    const ok = await showConfirm('確認', res.warnings || [res.message], 'このまま夜の変更を確定しますか？');
    if (!ok) return;
    res = await window.pywebview.api.approve_night_changes(state.targetYm, true);
  }
  if (!res || !res.ok) {
    await showAlert('確定エラー', (res && res.message) || '確定できませんでした。');
    return;
  }
  await loadMonthlyResumeSummary();
  switchTab('step7');
});

// Step 7 events
bindClick('step7-start-btn', async () => {
  const res = await window.pywebview.api.start_night_submission(state.targetYm, { mode: 'manual' });
  if (!res || !res.ok) {
    await showAlert('開始できません', (res && res.message) || '状態を確認してください。');
    return;
  }
  if (res.state) renderStep7(res.state);
  await loadMonthlyResumeSummary();
});
bindClick('step7-stop-btn', async () => {
  const res = await window.pywebview.api.mark_night_ops_stopped(state.targetYm);
  if (res && res.state) renderStep7(res.state);
});
bindClick('step7-run-apply-btn', async () => {
  const tool = state.tools.find((t) => t.filename === 'tools/抽選申し込み.py');
  if (tool) await handleToolClick(tool, true, { alloc_phase: 'night', workflow_step: 'step7', workflow_strict: true });
});
bindClick('step7-run-applied-list-btn', async () => {
  const tool = state.tools.find((t) => t.filename === 'tools/申し込み内容確認.py');
  if (tool) await handleToolClick(tool, true, { alloc_phase: 'night', workflow_step: 'step7', fresh_fetch: true, workflow_strict: true });
});
bindClick('step7-reconcile-btn', async () => {
  const res = await window.pywebview.api.reconcile_night_changes(state.targetYm);
  if (res && res.state) renderStep7(res.state);
  await loadMonthlyResumeSummary();
});
bindClick('step7-goto-step8-btn', () => switchTab('step8'));

// Step 8-11 events
bindClick('step8-run-elect-btn', async () => {
  const tool = state.tools.find((t) => t.filename === 'tools/抽選当落.py');
  if (tool) await handleToolClick(tool, true, { fresh_fetch: true, workflow_strict: true });
});
bindClick('step8-reconcile-btn', async () => {
  const res = await window.pywebview.api.reconcile_lottery_outcomes(state.targetYm);
  if (res && res.state) renderStep8(res.state);
  await loadMonthlyResumeSummary();
});
bindClick('step8-next-btn', () => {
  const allLost = Boolean(state.step8Data && state.step8Data.summary && state.step8Data.summary.all_lost);
  switchTab(allLost ? 'step11' : 'step9');
});

document.addEventListener('click', (e) => {
  const popBtn = e.target && e.target.closest ? e.target.closest('.more-actions-popover .btn') : null;
  if (popBtn) {
    const details = popBtn.closest('details.more-actions-menu');
    if (details) details.open = false;
  }
});

bindClick('step9-skip-all-btn', async () => {
  const ok = await showConfirm('すべて見送る', ['当月の未確定な当選枠をすべて見送りますか？']);
  if (!ok) return;
  const res = await window.pywebview.api.skip_all_wins(state.targetYm);
  if (!res || !res.ok) {
    await showAlert('見送りできません', (res && res.message) || '確定済みの枠は保護されています。');
  } else if (res.protected_count > 0 && res.message) {
    await showAlert('一部を保護しました', res.message);
  }
  if (res && res.state) renderStep9(res.state);
  await loadMonthlyResumeSummary();
});
bindClick('step9-goto-step10-btn', () => switchTab('step10'));

bindClick('step10-run-capture-btn', async () => {
  const tool = state.tools.find((t) => t.filename === 'tools/当選確定.py');
  if (tool) await handleToolClick(tool, true, { confirm_win_mode: 'capture', workflow_strict: true, fresh_fetch: true });
});
bindClick('step10-bulk-fill-btn', async () => {
  const bulkPurpose = (qs('step10-bulk-purpose')?.value || '').trim();
  const bulkPeopleRaw = (qs('step10-bulk-people')?.value || '').trim();
  if (!bulkPurpose && !bulkPeopleRaw) {
    await showAlert('一括入力', '利用目的または予定人数を入力してください。');
    return;
  }
  const confirmedUids = new Set(
    ((state.step10Data && state.step10Data.items) || [])
      .filter((it) => it.confirm_status === 'confirmed')
      .map((it) => it.outcome_uid)
  );
  let updated = 0;
  qsa('#step10-items-tbody tr[data-outcome-uid]').forEach((tr) => {
    const uid = tr.dataset.outcomeUid;
    if (!uid || confirmedUids.has(uid)) return;
    const pEl = tr.querySelector('.s10-purpose');
    const cEl = tr.querySelector('.s10-people');
    const rEl = tr.querySelector('.s10-resno');
    if (bulkPurpose && pEl) pEl.value = bulkPurpose;
    if (bulkPeopleRaw && cEl) cEl.value = bulkPeopleRaw;
    state.step10Drafts[uid] = {
      purpose: pEl ? pEl.value : '',
      people_count: cEl ? cEl.value : '',
      reservation_no: rEl ? rEl.value : '',
    };
    updated += 1;
  });
  if (updated === 0) {
    await showAlert('一括入力', '未確定の行がありません。');
  }
});
bindClick('step10-bulk-confirm-btn', async () => {
  const confirmedUids = new Set(
    ((state.step10Data && state.step10Data.items) || [])
      .filter((it) => it.confirm_status === 'confirmed')
      .map((it) => it.outcome_uid)
  );
  const targets = [];
  qsa('#step10-items-tbody tr[data-outcome-uid]').forEach((tr) => {
    const uid = tr.dataset.outcomeUid;
    if (!uid || confirmedUids.has(uid)) return;
    const purpose = (tr.querySelector('.s10-purpose')?.value || '').trim();
    const peopleRaw = (tr.querySelector('.s10-people')?.value || '').trim();
    const peopleCount = peopleRaw ? Number(peopleRaw) : 0;
    const resNo = (tr.querySelector('.s10-resno')?.value || '').trim();
    if (purpose && Number.isFinite(peopleCount) && peopleCount >= 1) {
      targets.push({ uid, purpose, peopleCount, resNo });
    }
  });
  if (!targets.length) {
    await showAlert('入力確認', '利用目的と予定人数が入力済みの未確定行がありません（先に「未確定行へ一括入力」をご利用ください）。');
    return;
  }
  let latestState = null;
  let savedCount = 0;
  for (const t of targets) {
    const res = await window.pywebview.api.record_win_confirmation(state.targetYm, t.uid, {
      status: 'confirmed',
      purpose: t.purpose,
      people_count: t.peopleCount,
      reservation_no: t.resNo,
    });
    if (!res || !res.ok) {
      await showAlert('入力確認', (res && res.message) || '一括確定中にエラーが発生しました。');
      break;
    }
    delete state.step10Drafts[t.uid];
    if (res.state) latestState = res.state;
    savedCount += 1;
  }
  if (latestState) renderStep10(latestState);
  else if (savedCount > 0) await loadStep10();
  await loadMonthlyResumeSummary();
});
bindClick('step10-goto-step11-btn', () => switchTab('step11'));

bindClick('step11-run-reserve-btn', async () => {
  const tool = state.tools.find((t) => t.filename === 'tools/予約確認.py');
  if (tool) await handleToolClick(tool, true, { fresh_fetch: true, workflow_strict: true });
});
bindClick('step11-reconcile-btn', async () => {
  const res = await window.pywebview.api.reconcile_reservations(state.targetYm);
  if (res && res.state) renderStep11(res.state);
  await loadMonthlyResumeSummary();
});
bindClick('step11-close-month-btn', async () => {
  const note = qs('step11-closure-note') ? qs('step11-closure-note').value : '';
  let res = await window.pywebview.api.close_monthly_workflow(state.targetYm, note, false);
  if (res && res.needs_confirm) {
    const ok = await showConfirm('未解消項目の確認', [res.message], '事情メモ付きで今月を締めますか？');
    if (!ok) return;
    res = await window.pywebview.api.close_monthly_workflow(state.targetYm, note, true);
  }
  if (!res || !res.ok) {
    await showAlert('月次締めできません', (res && res.message) || '内容を確認してください。');
    return;
  }
  if (res.state) renderStep11(res.state);
  await loadMonthlyResumeSummary();
});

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
if (qs('help-close')) qs('help-close').addEventListener('click', () => hideModal('help-modal'));
bindClick('demo-reset-btn', async () => {
  const ok = await showConfirm(
    '仮データのリセット',
    ['仮の名簿同期前・未着手の初期状態（2027年1月・想定日 2026/12/05）に戻しますか？']
  );
  if (!ok) return;
  const res = await window.pywebview.api.reset_demo_data();
  if (!res || !res.ok) {
    await showAlert('エラー', (res && res.message) || '仮データのリセットに失敗しました。');
    return;
  }
  state.targetYm = res.targetYm || state.targetYm;
  populateYearMonthControls(state.targetYm);
  if (qs('demo-mode-date') && res.demoToday) {
    qs('demo-mode-date').textContent = `想定日: ${formatDateSlash(res.demoToday)}`;
  }
  state.step1ListOpen = null;
  state.step2FormMode = null;
  state.step3EditingTicket = null;
  state.step3Preview = null;
  state.step10Drafts = {};
  state.lastToolContext = null;
  if (!state.running) {
    state.runBannerVisible = false;
    syncInlineRunBanner();
  }
  await loadAccountWorkspaceSummary();
  await loadRosterAccounts();
  await loadStep1();
  await loadMonthlyResumeSummary();
  switchWorkspace('monthly');
  switchTab('step1');
});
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
