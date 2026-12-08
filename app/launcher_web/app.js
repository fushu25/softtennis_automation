const state = {
  tools: [],
  running: false,
  activeTool: null,
  helpTopics: [],
  statusText: '待機中',
  statusState: 'idle',
  activeTab: 'plan',
  targetYm: '',
  planPhase: 'evening',
  planDetail: null,
  allocData: null,
  resultsKey: 'apply',
  resultsData: null,
  accounts: [],
  updateInfo: null,
};

const qs = (id) => document.getElementById(id);
const qsa = (selector) => Array.from(document.querySelectorAll(selector));

const statusDot = qs('status-dot');
const statusText = qs('status-text');
const statusMeta = qs('status-meta');
const headerDot = qs('header-status-dot');
const headerText = qs('header-status-text');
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

function switchTab(tabName) {
  state.activeTab = tabName;
  qsa('.tab-btn').forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  qsa('.tab-panel').forEach((panel) => {
    panel.classList.toggle('active', panel.id === `tab-${tabName}`);
  });
  if (tabName === 'plan') loadPlanDetail();
  else if (tabName === 'alloc') loadAllocations();
  else if (tabName === 'results') loadResults();
  else if (tabName === 'settings') {
    loadAccounts();
    loadSettingsForm();
  }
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
  statusText.textContent = text;
  const headerMap = {
    idle: '待機中',
    running: '実行中',
    success: '完了',
  };
  const colorMap = {
    idle: 'var(--primary)',
    running: 'var(--primary)',
    success: 'var(--success)',
  };
  const color = colorMap[statusState] || 'var(--primary)';
  headerText.textContent = headerMap[statusState] || text;
  headerText.style.color = color;
  headerDot.style.background = color;
  statusDot.style.background = color;
  renderStatusMeta();
}

function setProgress({ countsText, percent }) {
  progressCount.textContent = countsText;
  progressBar.style.width = `${percent}%`;
}

function setRunning({ running, activeTool }) {
  state.running = running;
  state.activeTool = activeTool;
  qsa('.tool-btn').forEach((btn) => {
    btn.disabled = running;
    const isTarget = btn.dataset.name === activeTool;
    btn.classList.toggle('active', running && isTarget);
    btn.classList.toggle('recent', !running && isTarget);
  });
  stopBtn.disabled = !running;
  forceStopBtn.disabled = !running;
  renderStatusMeta();
}

function appendLog(text) {
  const lines = text.replace(/\r/g, '').split('\n');
  const timeRegex = /^\[(\d{2}:\d{2}:\d{2})\]\s*/;
  const msRegex = /\b\d+(?:\.\d+)?ms\b/g;
  lines.forEach((line, index) => {
    if (!line && index === lines.length - 1) {
      return;
    }
    const lineEl = document.createElement('div');
    lineEl.className = 'log-line';
    const errorFlag = /(エラー|ERROR|Error|Exception|Traceback)/i.test(line);
    const successFlag = /(完了|成功|終了)/.test(line);
    const warnFlag = /(停止|強制停止|⚠)/.test(line);
    if (errorFlag) lineEl.classList.add('is-error');
    if (successFlag) lineEl.classList.add('is-success');
    if (warnFlag) lineEl.classList.add('is-warn');

    const timeMatch = line.match(timeRegex);
    let rest = line;
    if (timeMatch) {
      const timeSpan = document.createElement('span');
      timeSpan.className = 'log-time';
      timeSpan.textContent = timeMatch[0];
      lineEl.appendChild(timeSpan);
      rest = line.slice(timeMatch[0].length);
    }
    let restHtml = escapeHtml(rest);
    restHtml = restHtml.replace(msRegex, (match) => `<span class="log-accent">${match}</span>`);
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
  logLines.innerHTML = '';
}

function onToolFinished(payload) {
  const filename = payload && payload.filename ? payload.filename : '';
  if (filename === 'tools/申込数取得.py') {
    loadPlanDetail();
  } else if (filename === 'tools/アカウント期限確認.py') {
    loadAccounts();
    loadPlanDetail();
  } else if (filename) {
    loadResults();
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
  qs('confirm-title').textContent = title || '実行確認';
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

function currentRunOptions() {
  return {
    target_ym: state.targetYm,
    alloc_phase: qs('alloc-phase-select') ? qs('alloc-phase-select').value : 'all',
    confirm_win_mode: qs('confirm-win-mode-select') ? qs('confirm-win-mode-select').value : 'capture',
  };
}

async function handleToolClick(tool, switchToRunTab = false) {
  if (state.running) {
    await showAlert('実行中', '既に実行中です。完了までお待ちください。');
    return;
  }
  let countsMode = null;
  if (tool.requiresCountsMode) {
    countsMode = await showCounts();
    if (!countsMode) {
      return;
    }
  }
  const options = currentRunOptions();
  const prep = await window.pywebview.api.prepare_run(tool.filename, countsMode, options);
  if (!prep.ok) {
    await showAlert(prep.title || 'エラー', prep.message || '実行できませんでした。');
    return;
  }
  const confirmed = await showConfirm('実行確認', prep.summary, '以下の内容で実行しますか？');
  if (!confirmed) {
    return;
  }
  const result = await window.pywebview.api.run_tool(tool.filename, countsMode, options);
  if (!result.ok) {
    await showAlert(result.title || 'エラー', result.message || '実行できませんでした。');
    return;
  }
  if (switchToRunTab) {
    switchTab('run');
  }
}

// === TAB 1: PLAN & CALCULATION ===
function renderPlanKPIs(ev) {
  const grid = qs('plan-kpi-grid');
  if (!grid || !ev) return;
  const remEvClass = ev.remaining_evening_capacity < 0 ? 'is-danger' : 'is-ok';
  const remTotalClass = ev.remaining_total_capacity < 0 ? 'is-danger' : 'is-ok';
  const totalClass = ev.planned_total_votes > ev.total_capacity ? 'is-danger' : '';

  grid.innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">有効名義数</div>
      <div class="kpi-value">${ev.eligible_accounts} <span class="cell-sub">(${ev.total_capacity}票)</span></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">夜用温存枠</div>
      <div class="kpi-value">${ev.reserved_night_accounts}名義 <span class="cell-sub">(${ev.night_reserved_capacity}票)</span></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">夕方利用可能票数</div>
      <div class="kpi-value">${ev.evening_capacity}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">夕方計画票数</div>
      <div class="kpi-value ${remEvClass}">${ev.planned_evening_votes} <span class="cell-sub">(残 ${ev.remaining_evening_capacity})</span></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">総計画票数</div>
      <div class="kpi-value ${totalClass}">${ev.planned_total_votes} <span class="cell-sub">/ ${ev.total_capacity}票</span></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">最終残余票数</div>
      <div class="kpi-value ${remTotalClass}">${ev.remaining_total_capacity}</div>
    </div>
  `;
}

function formatPlanDateBadge(playDate) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(playDate || '').trim());
  if (!m) {
    return { md: String(playDate || ''), weekday: '', weekdayClass: 'wd-week' };
  }
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const names = ['日', '月', '火', '水', '木', '金', '土'];
  const wdIdx = d.getDay();
  const weekdayClass = wdIdx === 6 ? 'wd-sat' : wdIdx === 0 ? 'wd-sun' : 'wd-week';
  return {
    md: `${Number(m[2])}/${Number(m[3])}`,
    weekday: names[wdIdx] || '',
    weekdayClass,
  };
}

function renderPlanTable(detail) {
  const { parks, evaluation } = detail;
  const thead = qs('plan-days-thead');
  const tbody = qs('plan-days-tbody');
  const tfoot = qs('plan-days-tfoot');
  const isNight = state.planPhase === 'night';
  qs('plan-table-title').textContent = isNight
    ? '練習日・必要票数一覧（夜の最終調整：他団体票 = 最新申込数 − 夕方確定票）'
    : '練習日・必要票数一覧（夕方計画）';

  const dayAddPark = qs('day-add-park');
  if (dayAddPark && parks) {
    const prevVal = dayAddPark.value || 'sarue';
    dayAddPark.innerHTML = parks
      .map((p) => `<option value="${escapeHtml(p.code)}">${escapeHtml(p.name)} (${p.total_courts}面)</option>`)
      .join('');
    dayAddPark.value = prevVal;
  }

  thead.innerHTML = isNight
    ? `<tr>
        <th>練習日</th>
        <th>時間帯</th>
        <th>使う公園</th>
        <th>夕方に入れた票</th>
        <th>最新申込数<span class="th-sub">猿江 / 光</span></th>
        <th>追加の推奨</th>
        <th>夜に追加する票</th>
        <th>操作</th>
      </tr>`
    : `<tr>
        <th>練習日</th>
        <th>時間帯</th>
        <th>希望面数</th>
        <th>猿江<span class="th-sub">他申込 → 必要</span></th>
        <th>光<span class="th-sub">他申込 → 必要</span></th>
        <th>使う公園</th>
        <th>投票する票数<span class="th-sub">夕方確定</span></th>
        <th>操作</th>
      </tr>`;

  if (!evaluation.days.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:24px;">練習日がまだありません。上の「練習日を追加」または「+ 水・金を一括追加」から登録してください。</td></tr>`;
    if (tfoot) tfoot.innerHTML = '';
    return;
  }

  const fmtVal = (v) => (v === null || v === undefined ? '-' : v);
  const parkOptionsHtml = (selectedCode) =>
    parks
      .map(
        (p) =>
          `<option value="${escapeHtml(p.code)}" ${p.code === selectedCode ? 'selected' : ''}>${escapeHtml(p.name)}</option>`
      )
      .join('');

  const parkCellHtml = (parkCode, selectedCode, otherCount, recObj, desired) => {
    const isSelected = selectedCode === parkCode;
    const parkLabel = parkCode === 'sarue' ? '猿江' : '光';
    const selectedCls = isSelected ? ' is-selected-park' : '';
    let inner;
    if (Number(desired || 0) <= 0) {
      inner = '<span class="vote-none">希望なし</span>';
    } else {
      const otherText = otherCount === null || otherCount === undefined ? '未取得' : `他 ${otherCount}`;
      inner = `<div class="vote-flow"><span class="vote-other">${otherText}</span><span class="vote-arrow">→</span><strong class="vote-rec">${recObj.recommended_votes}票</strong></div>`;
    }
    return `<td class="plan-park-cell${selectedCls}" data-park-code="${parkCode}" title="クリックで「${parkLabel}」を選択">${inner}</td>`;
  };

  const voteInputWithHintHtml = (cls, val, desired, recVotes) => {
    const numVal = Number(val || 0);
    const showHint = Number(desired || 0) > 0 && numVal !== Number(recVotes || 0);
    const hint = showHint ? `<span class="rec-hint">推奨 ${recVotes}</span>` : '';
    return `<div class="input-unit"><input class="input input-xs ${cls}" type="number" min="0" value="${numVal}" /><span class="unit-text">票</span>${hint}</div>`;
  };

  let totalCourts = 0;
  let sarueRecSum = 0;
  let hikariRecSum = 0;
  let evVotesSum = 0;
  let recExtraSum = 0;
  let nightExtraSum = 0;

  tbody.innerHTML = evaluation.days
    .map((d) => {
      const wd = formatPlanDateBadge(d.play_date);
      const dateCell = `<td rowspan="2" class="plan-date-cell" title="${escapeHtml(d.play_date)}">
        <div class="plan-date-wrap">
          <span class="plan-date-md">${escapeHtml(wd.md)}</span>
          ${wd.weekday ? `<span class="weekday-pill ${wd.weekdayClass}">${wd.weekday}</span>` : ''}
        </div>
      </td>`;
      const delCell = `<td rowspan="2"><button class="btn btn-danger btn-sm plan-day-del">削除</button></td>`;
      const c17 = Number(d.desired_courts_17 || 0);
      const c19 = Number(d.desired_courts_19 || 0);
      const e17 = Number(d.evening_votes_17 || 0);
      const e19 = Number(d.evening_votes_19 || 0);
      evVotesSum += e17 + e19;

      if (isNight) {
        const nt17 = d.night_calc.selected_17;
        const nt19 = d.night_calc.selected_19;
        recExtraSum += Number(nt17.recommended_extra || 0) + Number(nt19.recommended_extra || 0);
        nightExtraSum += Number(d.night_extra_votes_17 || 0) + Number(d.night_extra_votes_19 || 0);
        const warn17 = nt17.negative_warning ? ' <span class="status-pill danger">過剰</span>' : '';
        const warn19 = nt19.negative_warning ? ' <span class="status-pill danger">過剰</span>' : '';
        const sarueCls = d.selected_park_code === 'sarue' ? 'is-selected-inline' : '';
        const hikariCls = d.selected_park_code === 'hikari' ? 'is-selected-inline' : '';
        const zero17 = c17 === 0 && e17 === 0 ? ' is-zero-slot' : '';
        const zero19 = c19 === 0 && e19 === 0 ? ' is-zero-slot' : '';

        return `
          <tr class="day-start${zero17}" data-play-date="${escapeHtml(d.play_date)}">
            ${dateCell}
            <td><span class="slot-badge is-evening">17:00-19:00</span></td>
            <td rowspan="2"><select class="input input-md plan-day-park">${parkOptionsHtml(d.selected_park_code)}</select></td>
            <td class="cell-num"><strong>${e17}</strong> 票</td>
            <td class="cell-num"><span class="${sarueCls}">猿江 ${fmtVal(d.night_sarue_17)}</span> / <span class="${hikariCls}">光 ${fmtVal(d.night_hikari_17)}</span></td>
            <td class="cell-num"><strong>+${nt17.recommended_extra}票</strong>${warn17}</td>
            <td><div class="input-unit"><input class="input input-xs plan-day-n17" type="number" min="0" value="${d.night_extra_votes_17}" /><span class="unit-text">票</span></div></td>
            ${delCell}
          </tr>
          <tr class="day-end${zero19}" data-play-date="${escapeHtml(d.play_date)}">
            <td><span class="slot-badge is-night">19:00-21:00</span></td>
            <td class="cell-num"><strong>${e19}</strong> 票</td>
            <td class="cell-num"><span class="${sarueCls}">猿江 ${fmtVal(d.night_sarue_19)}</span> / <span class="${hikariCls}">光 ${fmtVal(d.night_hikari_19)}</span></td>
            <td class="cell-num"><strong>+${nt19.recommended_extra}票</strong>${warn19}</td>
            <td><div class="input-unit"><input class="input input-xs plan-day-n19" type="number" min="0" value="${d.night_extra_votes_19}" /><span class="unit-text">票</span></div></td>
          </tr>
        `;
      }

      const ec = d.evening_calc;
      totalCourts += c17 + c19;
      sarueRecSum += Number(ec.sarue_17.recommended_votes || 0) + Number(ec.sarue_19.recommended_votes || 0);
      hikariRecSum += Number(ec.hikari_17.recommended_votes || 0) + Number(ec.hikari_19.recommended_votes || 0);

      let comparedSlots = 0;
      let cmpSarue = 0;
      let cmpHikari = 0;
      if (c17 > 0 && d.evening_sarue_17 != null && d.evening_hikari_17 != null) {
        comparedSlots += 1;
        cmpSarue += Number(ec.sarue_17.recommended_votes || 0);
        cmpHikari += Number(ec.hikari_17.recommended_votes || 0);
      }
      if (c19 > 0 && d.evening_sarue_19 != null && d.evening_hikari_19 != null) {
        comparedSlots += 1;
        cmpSarue += Number(ec.sarue_19.recommended_votes || 0);
        cmpHikari += Number(ec.hikari_19.recommended_votes || 0);
      }
      let compareHintHtml = '';
      if (comparedSlots > 0) {
        const diff = cmpSarue - cmpHikari;
        const msg = diff < 0 ? `猿江が ${Math.abs(diff)}票少ない` : diff > 0 ? `光が ${diff}票少ない` : '必要票は同数';
        compareHintHtml = `<div class="park-compare-hint">${msg}</div>`;
      }

      const selRec17 = ec.selected_17 ? ec.selected_17.recommended_votes : 0;
      const selRec19 = ec.selected_19 ? ec.selected_19.recommended_votes : 0;
      const zero17 = c17 === 0 ? ' is-zero-slot' : '';
      const zero19 = c19 === 0 ? ' is-zero-slot' : '';

      return `
        <tr class="day-start${zero17}" data-play-date="${escapeHtml(d.play_date)}">
          ${dateCell}
          <td><span class="slot-badge is-evening">17:00-19:00</span></td>
          <td><div class="input-unit"><input class="input input-xs plan-day-c17" type="number" min="0" max="8" value="${c17}" /><span class="unit-text">面</span></div></td>
          ${parkCellHtml('sarue', d.selected_park_code, d.evening_sarue_17, ec.sarue_17, c17)}
          ${parkCellHtml('hikari', d.selected_park_code, d.evening_hikari_17, ec.hikari_17, c17)}
          <td rowspan="2"><select class="input input-md plan-day-park">${parkOptionsHtml(d.selected_park_code)}</select>${compareHintHtml}</td>
          <td>${voteInputWithHintHtml('plan-day-e17', e17, c17, selRec17)}</td>
          ${delCell}
        </tr>
        <tr class="day-end${zero19}" data-play-date="${escapeHtml(d.play_date)}">
          <td><span class="slot-badge is-night">19:00-21:00</span></td>
          <td><div class="input-unit"><input class="input input-xs plan-day-c19" type="number" min="0" max="8" value="${c19}" /><span class="unit-text">面</span></div></td>
          ${parkCellHtml('sarue', d.selected_park_code, d.evening_sarue_19, ec.sarue_19, c19)}
          ${parkCellHtml('hikari', d.selected_park_code, d.evening_hikari_19, ec.hikari_19, c19)}
          <td>${voteInputWithHintHtml('plan-day-e19', e19, c19, selRec19)}</td>
        </tr>
      `;
    })
    .join('');

  if (tfoot) {
    tfoot.innerHTML = isNight
      ? `<tr>
          <td>合計 (${evaluation.days.length}日)</td>
          <td></td>
          <td></td>
          <td class="cell-num">計 ${evVotesSum}票</td>
          <td></td>
          <td class="cell-num">推奨 +${recExtraSum}票</td>
          <td class="cell-num">追加計 +${nightExtraSum}票</td>
          <td></td>
        </tr>`
      : `<tr>
          <td>合計 (${evaluation.days.length}日)</td>
          <td></td>
          <td class="cell-num">計 ${totalCourts}面</td>
          <td class="cell-num">猿江 計 ${sarueRecSum}票</td>
          <td class="cell-num">光 計 ${hikariRecSum}票</td>
          <td></td>
          <td class="cell-num">計 ${evVotesSum}票</td>
          <td></td>
        </tr>`;
  }

  tbody.querySelectorAll('tr[data-play-date]').forEach((tr) => {
    const playDate = tr.dataset.playDate;
    const saveField = async (patch) => {
      await window.pywebview.api.upsert_plan_day(state.targetYm, { play_date: playDate, ...patch });
      await loadPlanDetail();
    };
    const bindInput = (sel, key) => {
      const el = tr.querySelector(sel);
      if (el) el.addEventListener('change', () => saveField({ [key]: parseInt(el.value || '0', 10) }));
    };
    bindInput('.plan-day-c17', 'desired_courts_17');
    bindInput('.plan-day-c19', 'desired_courts_19');
    bindInput('.plan-day-e17', 'evening_votes_17');
    bindInput('.plan-day-e19', 'evening_votes_19');
    bindInput('.plan-day-n17', 'night_extra_votes_17');
    bindInput('.plan-day-n19', 'night_extra_votes_19');
    const parkSel = tr.querySelector('.plan-day-park');
    if (parkSel) parkSel.addEventListener('change', () => saveField({ selected_park_code: parkSel.value }));
    tr.querySelectorAll('.plan-park-cell[data-park-code]').forEach((cell) => {
      cell.addEventListener('click', () => {
        if (!cell.classList.contains('is-selected-park')) {
          saveField({ selected_park_code: cell.dataset.parkCode });
        }
      });
    });
    const delBtn = tr.querySelector('.plan-day-del');
    if (delBtn) {
      delBtn.addEventListener('click', async () => {
        await window.pywebview.api.delete_plan_day(state.targetYm, playDate);
        await loadPlanDetail();
      });
    }
  });
}

async function loadPlanDetail() {
  const detail = await window.pywebview.api.get_plan_detail(state.targetYm);
  if (!detail || !detail.ok) return;
  state.planDetail = detail;
  const plan = detail.plan;
  qs('plan-night-reserve').value = plan.night_reserve_accounts;
  qs('plan-extra-buffer').value = plan.extra_votes_buffer;
  qs('plan-counts-uid').value = plan.counts_login_user_id || '';
  qs('plan-counts-pw').value = plan.counts_login_password || '';
  renderPlanKPIs(detail.evaluation);
  renderPlanTable(detail);
}

// === TAB 2: ALLOCATIONS ===
function renderAllocations(data, warnings = []) {
  state.allocData = data;
  const warnBox = qs('alloc-warnings');
  if (warnings && warnings.length) {
    warnBox.textContent = `⚠ 割り振り注意:\n${warnings.join('\n')}`;
    warnBox.classList.remove('hidden');
  } else {
    warnBox.classList.add('hidden');
  }

  const sumBody = qs('alloc-summary-tbody');
  if (!data.summary.length) {
    sumBody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:16px;">確定票数が設定された練習日がありません。</td></tr>`;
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

  qs('alloc-count-label').textContent = String(data.allocations.length);
  const listBody = qs('alloc-list-tbody');
  if (!data.allocations.length) {
    listBody.innerHTML = `<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:24px;">割り振りデータがありません。「夕方分を自動割り振り」を押してください。</td></tr>`;
    return;
  }

  const daysOpts = (selected) =>
    (data.days || [])
      .map((d) => `<option value="${escapeHtml(d.play_date)}" ${d.play_date === selected ? 'selected' : ''}>${escapeHtml(d.play_date)}</option>`)
      .join('');

  const parkOpts = (selected) =>
    (data.parks || [])
      .filter((p) => p.iname)
      .map((p) => `<option value="${escapeHtml(p.code)}" ${p.code === selected ? 'selected' : ''}>${escapeHtml(p.name)}</option>`)
      .join('');

  listBody.innerHTML = data.allocations
    .map((a) => {
      const phaseLabel = a.phase === 'night' ? '夜追加' : '夕方';
      return `<tr data-alloc-id="${a.id}">
        <td class="cell-num">${escapeHtml(a.user_id)}</td>
        <td>${escapeHtml(a.owner_name || '')}</td>
        <td class="cell-num">第${a.pref_index}</td>
        <td><span class="status-pill ${a.phase === 'night' ? 'warn' : 'ok'}">${phaseLabel}</span></td>
        <td><select class="input input-date alloc-date">${daysOpts(a.play_date)}</select></td>
        <td>
          <select class="input input-md alloc-slot">
            <option value="5" ${Number(a.slot_row) === 5 ? 'selected' : ''}>17:00-19:00</option>
            <option value="6" ${Number(a.slot_row) === 6 ? 'selected' : ''}>19:00-21:00</option>
          </select>
        </td>
        <td><select class="input input-md alloc-park">${parkOpts(a.park_code)}</select></td>
        <td class="cell-num">W${a.week_offset}/C${a.col_index}</td>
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
      };
      const res = await window.pywebview.api.update_allocation(allocId, payload);
      if (!res.ok) {
        await showAlert('更新エラー', res.message || '変更できませんでした。');
      }
      await loadAllocations();
    };
    tr.querySelector('.alloc-date').addEventListener('change', updateRow);
    tr.querySelector('.alloc-slot').addEventListener('change', updateRow);
    tr.querySelector('.alloc-park').addEventListener('change', updateRow);
    tr.querySelector('.alloc-lock').addEventListener('change', async (e) => {
      await window.pywebview.api.toggle_allocation_lock(allocId, e.target.checked);
    });
  });
}

async function loadAllocations(warnings = []) {
  const data = await window.pywebview.api.get_allocations(state.targetYm);
  if (data && data.ok) {
    renderAllocations(data, warnings);
  }
}

// === TAB 4: RESULTS ===
function renderResults(data) {
  state.resultsData = data;
  const chips = qs('results-summary-chips');
  if (data.summary && data.summary.length) {
    chips.innerHTML = data.summary
      .map((s) => `<span class="summary-chip">${escapeHtml(s.label)}: <strong>${s.count}面</strong></span>`)
      .join('');
  } else {
    chips.innerHTML = '';
  }

  const thead = qs('results-thead');
  const tbody = qs('results-tbody');
  thead.innerHTML = `<tr>${(data.header || []).map((h) => `<th>${escapeHtml(h)}</th>`).join('')}</tr>`;

  const query = (qs('results-search-input').value || '').trim().toLowerCase();
  const filtered = (data.rows || []).filter((row) => {
    if (!query) return true;
    return row.some((cell) => String(cell || '').toLowerCase().includes(query));
  });

  if (!filtered.length) {
    const cols = Math.max(1, (data.header || []).length);
    tbody.innerHTML = `<tr><td colspan="${cols}" style="text-align:center;color:var(--muted);padding:24px;">表示できる結果がありません。</td></tr>`;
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
  if (data && data.ok) {
    renderResults(data);
  }
}

// === TAB 5: ACCOUNTS & SETTINGS ===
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
  const activeCount = state.accounts.filter((a) => a.active).length;
  const nightCount = state.accounts.filter((a) => a.reserve_for_night).length;
  const penCount = state.accounts.filter((a) => (a.penalty_status || '').includes('一時停止')).length;
  qs('acc-stats-label').textContent = `全${state.accounts.length}件 / 有効${activeCount} / 夜温存${nightCount} / 停止${penCount}`;

  const query = (qs('acc-search-input').value || '').trim().toLowerCase();
  const filtered = state.accounts.filter((a) => {
    if (!query) return true;
    return [a.user_id, a.owner_name, a.penalty_status, a.notes].some((v) =>
      String(v || '').toLowerCase().includes(query)
    );
  });

  const tbody = qs('accounts-tbody');
  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:24px;">アカウントがありません。「+ 追加」または CSV/Excel/Googleシート移行で取り込んでください。</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map(
      (a) => `<tr data-user-id="${escapeHtml(a.user_id)}">
        <td class="cell-num">${escapeHtml(a.user_id)}</td>
        <td>${escapeHtml(a.owner_name)}</td>
        <td><input type="checkbox" class="acc-toggle-active" ${a.active ? 'checked' : ''} /></td>
        <td><input type="checkbox" class="acc-toggle-night" ${a.reserve_for_night ? 'checked' : ''} /></td>
        <td>${a.penalty_status ? `<span class="status-pill danger">${escapeHtml(a.penalty_status)}</span>` : '-'}</td>
        <td class="cell-num">${escapeHtml(a.expiry_date || '-')}</td>
        <td class="cell-sub">${escapeHtml(a.last_checked_at || '-')}</td>
        <td>${escapeHtml(a.notes || '')}</td>
        <td>
          <button class="btn btn-ghost btn-sm acc-edit-btn">編集</button>
          <button class="btn btn-danger btn-sm acc-del-btn">削除</button>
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
          `<div class="cell-sub">${escapeHtml(p.name)} (${escapeHtml(p.code)}): bname=${escapeHtml(p.bname)} / iname=${escapeHtml(p.iname || '-')} / ${p.total_courts}面</div>`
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
  await showAlert('保存完了', '設定を保存しました。');
}

async function checkSettingsForm() {
  const payload = {};
  qsa('[data-setting]').forEach((input) => {
    payload[input.dataset.setting] = input.value;
  });
  const result = await window.pywebview.api.check_settings(payload);
  if (result.ok) {
    await showAlert('設定チェック', `✅ 設定は問題ありません。\n\n${result.report}`);
  } else {
    await showAlert('設定チェック', `⚠ 設定に問題があります。\n\n${result.report}`);
  }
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
    qs('update-banner-text').textContent = `v${info.latest_version} が利用可能です`;
    banner.classList.remove('hidden');
    if (box) {
      box.textContent = `最新バージョン: v${info.latest_version} (現在 v${info.current_version}) [${nowTime} 確認]\n${info.release_notes || ''}`;
    }
  } else {
    banner.classList.add('hidden');
    if (box) {
      if (!silent) {
        box.textContent = `${info.message || `最新版です (v${info.current_version})`} [${nowTime} 確認]`;
      } else {
        box.textContent = '「更新を確認」を押すと最新バージョンを確認します。';
      }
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
  if (res.restarting) {
    await showAlert('更新完了', res.message || '新しいバージョンを適用してアプリを再起動します。');
  } else {
    await showAlert('アップデート', res.message || '更新処理が完了しました。');
  }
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

function syncDayAddDateBounds(ym) {
  const dateInput = qs('day-add-date');
  if (!dateInput || !ym || !/^\d{4}-\d{2}$/.test(ym)) return;
  const [yearStr, monthStr] = ym.split('-');
  const y = Number(yearStr);
  const m = Number(monthStr);
  const lastDay = String(new Date(y, m, 0).getDate()).padStart(2, '0');
  const minStr = `${yearStr}-${monthStr}-01`;
  const maxStr = `${yearStr}-${monthStr}-${lastDay}`;
  dateInput.min = minStr;
  dateInput.max = maxStr;
  if (!dateInput.value || !dateInput.value.startsWith(`${yearStr}-${monthStr}-`)) {
    dateInput.value = minStr;
  }
}

function populateYearMonthControls(ym) {
  if (!targetYearSelect || !targetMonthSelect) return;
  const match = /^(\d{4})-(\d{2})$/.exec(ym || '');
  const now = new Date();
  const y = match ? Number(match[1]) : now.getFullYear();
  const m = match ? match[2] : String(now.getMonth() + 1).padStart(2, '0');

  const years = new Set([now.getFullYear() - 1, now.getFullYear(), now.getFullYear() + 1, now.getFullYear() + 2, y]);
  const sortedYears = Array.from(years).sort((a, b) => a - b);
  targetYearSelect.innerHTML = sortedYears
    .map((yr) => `<option value="${yr}">${yr}年</option>`)
    .join('');
  targetYearSelect.value = String(y);

  targetMonthSelect.innerHTML = Array.from({ length: 12 }, (_, i) => {
    const mm = String(i + 1).padStart(2, '0');
    return `<option value="${mm}">${i + 1}月</option>`;
  }).join('');
  targetMonthSelect.value = m;

  syncDayAddDateBounds(`${y}-${m}`);
}

async function applyTargetYm(newYm) {
  const res = await window.pywebview.api.set_target_ym(newYm);
  if (res && res.ok) {
    state.targetYm = res.targetYm;
    populateYearMonthControls(state.targetYm);
    switchTab(state.activeTab);
  }
}

async function shiftTargetMonth(delta) {
  const match = /^(\d{4})-(\d{2})$/.exec(state.targetYm || '');
  if (!match) return;
  const d = new Date(Number(match[1]), Number(match[2]) - 1 + delta, 1);
  const nextYm = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
  await applyTargetYm(nextYm);
}

async function init() {
  const tools = await window.pywebview.api.get_tools();
  state.tools = tools;
  const list = qs('tool-list');
  list.innerHTML = '';
  tools.forEach((tool) => {
    const row = document.createElement('div');
    row.className = 'tool-row';
    const btn = document.createElement('button');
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
    btn.title = `${tool.name}: ${tool.description || ''}`;
    btn.onclick = () => handleToolClick(tool, false);

    const info = document.createElement('button');
    info.className = 'tool-info';
    info.textContent = '?';
    info.title = `${tool.name} のヘルプ`;
    info.setAttribute('aria-label', `${tool.name} のヘルプ`);
    info.onclick = (event) => {
      event.stopPropagation();
      openHelp(tool.name);
    };
    row.appendChild(btn);
    row.appendChild(info);
    list.appendChild(row);
  });

  const initial = await window.pywebview.api.get_initial_state();
  state.targetYm = initial.targetYm || '';
  populateYearMonthControls(state.targetYm);
  qs('app-version-badge').textContent = `v${initial.version || '2.0.6'}`;
  workersInput.value = initial.workers || 3;
  setStatus({ text: initial.statusText || '待機中', state: initial.statusState || 'idle' });
  setProgress({ countsText: initial.progressText || '完了件数: 0 / 0', percent: initial.progressPercent || 0 });
  setRunning({ running: initial.running, activeTool: initial.activeTool });

  if (initial.recoveryNotice) {
    await showAlert('設定の復旧', initial.recoveryNotice);
  }
  await loadPlanDetail();

  // 非同期で更新チェック（オフライン時もUIを止めない）
  runUpdateCheck(true).catch(() => {});
}

// === EVENT LISTENERS ===
qsa('.tab-btn').forEach((btn) => {
  btn.addEventListener('click', () => switchTab(btn.dataset.tab));
});

const handleYearMonthDropdownChange = () => {
  if (!targetYearSelect || !targetMonthSelect) return;
  const nextYm = `${targetYearSelect.value}-${targetMonthSelect.value}`;
  applyTargetYm(nextYm);
};

if (targetYearSelect) targetYearSelect.addEventListener('change', handleYearMonthDropdownChange);
if (targetMonthSelect) targetMonthSelect.addEventListener('change', handleYearMonthDropdownChange);
if (monthPrevBtn) monthPrevBtn.addEventListener('click', () => shiftTargetMonth(-1));
if (monthNextBtn) monthNextBtn.addEventListener('click', () => shiftTargetMonth(1));

// Tab 1 events
qsa('#plan-phase-toggle [data-plan-phase]').forEach((btn) => {
  btn.addEventListener('click', () => {
    state.planPhase = btn.dataset.planPhase;
    qsa('#plan-phase-toggle [data-plan-phase]').forEach((b) =>
      b.classList.toggle('active', b === btn)
    );
    if (state.planDetail) renderPlanTable(state.planDetail);
  });
});

async function savePlanSettings(showFeedback = false) {
  const res = await window.pywebview.api.update_plan_settings(state.targetYm, {
    night_reserve_accounts: Number(qs('plan-night-reserve').value || 15),
    extra_votes_buffer: Number(qs('plan-extra-buffer').value || 0),
    counts_login_user_id: qs('plan-counts-uid').value,
    counts_login_password: qs('plan-counts-pw').value,
  });
  if (!res || !res.ok) {
    await showAlert('エラー', (res && res.message) || '保存に失敗しました。');
    return false;
  }
  await loadPlanDetail();
  if (showFeedback) {
    await showAlert('保存完了', '計画設定を保存しました。');
  }
  return true;
}

qs('plan-save-settings-btn').addEventListener('click', () => savePlanSettings(true));

qs('day-add-btn').addEventListener('click', async () => {
  const playDate = qs('day-add-date').value;
  if (!playDate) {
    await showAlert('入力確認', '追加する日付を選択してください。');
    return;
  }
  const res = await window.pywebview.api.upsert_plan_day(state.targetYm, {
    play_date: playDate,
    desired_courts_17: Number(qs('day-add-c17').value || 0),
    desired_courts_19: Number(qs('day-add-c19').value || 0),
    selected_park_code: qs('day-add-park').value || 'sarue',
  });
  if (!res.ok) {
    await showAlert('エラー', res.message || '追加に失敗しました。');
    return;
  }
  await loadPlanDetail();
});

qs('day-add-wed-fri-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.add_plan_days_by_weekdays(state.targetYm, [2, 4], {
    desired_courts_17: Number(qs('day-add-c17').value || 0),
    desired_courts_19: Number(qs('day-add-c19').value || 0),
    selected_park_code: qs('day-add-park').value || 'sarue',
  });
  if (!res.ok) {
    await showAlert('エラー', res.message || '一括追加に失敗しました。');
    return;
  }
  await loadPlanDetail();
});

qs('plan-apply-rec-btn').addEventListener('click', async () => {
  await window.pywebview.api.apply_recommended_votes(state.targetYm, state.planPhase);
  await loadPlanDetail();
});

qs('plan-fetch-counts-btn').addEventListener('click', async () => {
  const saved = await savePlanSettings(false);
  if (!saved) return;
  const countsTool = state.tools.find((t) => t.requiresCountsMode);
  if (countsTool) await handleToolClick(countsTool, true);
});

// Tab 2 events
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

// Tab 3 events
workersInput.addEventListener('change', async (event) => {
  const value = event.target.value;
  const result = await window.pywebview.api.set_workers(value);
  if (!result.ok) {
    workersError.textContent = result.message || '入力値が正しくありません。';
    workersError.style.display = 'block';
    workersInput.value = result.value || 3;
  } else {
    workersError.style.display = 'none';
  }
});

qs('help-btn').addEventListener('click', () => openHelp());
qs('help-close').addEventListener('click', () => hideModal('help-modal'));
diagBtn.addEventListener('click', async () => {
  const result = await window.pywebview.api.create_diagnostic_report();
  if (!result.ok) {
    await showAlert('診断レポート', result.message || '作成に失敗しました。');
    return;
  }
  await showAlert('診断レポート', `診断レポートを作成しました。\n${result.path || ''}`);
});

qs('clear-log-btn').addEventListener('click', async () => {
  clearLog();
  await window.pywebview.api.clear_log();
});

stopBtn.addEventListener('click', async () => {
  const confirmed = await showConfirm('停止', ['実行を停止しますか？']);
  if (!confirmed) return;
  stopBtn.disabled = true;
  await window.pywebview.api.stop_current_run();
});

forceStopBtn.addEventListener('click', async () => {
  const confirmed = await showConfirm('強制停止', ['実行を強制停止しますか？']);
  if (!confirmed) return;
  stopBtn.disabled = true;
  forceStopBtn.disabled = true;
  await window.pywebview.api.force_stop_current_run();
});

// Tab 4 events
qsa('#results-subtabs [data-result-key]').forEach((btn) => {
  btn.addEventListener('click', () => {
    state.resultsKey = btn.dataset.resultKey;
    qsa('#results-subtabs [data-result-key]').forEach((b) =>
      b.classList.toggle('active', b === btn)
    );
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

// Tab 5 events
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
});

qs('acc-import-csv-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.import_accounts_dialog('csv');
  if (res.ok) {
    await showAlert('CSV取込完了', `${res.imported}件のアカウントを取り込みました。`);
    await loadAccounts();
  } else if (!res.cancelled) {
    await showAlert('CSV取込エラー', res.message || '取り込みに失敗しました。');
  }
});

qs('acc-import-xlsx-btn').addEventListener('click', async () => {
  const res = await window.pywebview.api.import_accounts_dialog('xlsx');
  if (res.ok) {
    await showAlert('Excel取込完了', `${res.imported}件のアカウントを取り込みました。`);
    await loadAccounts();
  } else if (!res.cancelled) {
    await showAlert('Excel取込エラー', res.message || '取り込みに失敗しました。');
  }
});

qs('acc-import-sheets-btn').addEventListener('click', async () => {
  const settings = await window.pywebview.api.get_settings();
  qs('roster-sheet-url').value = settings.roster_sheet_id || '';
  qs('roster-tab-name').value = '';
  qs('roster-replace-check').checked = true;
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
    await showAlert(
      '名簿シート取込完了',
      `タブ「${res.tab_name}」から ${res.imported} 件のアカウントを取り込みました。`
    );
    await loadAccounts();
    await loadPlanDetail();
  } else {
    await showAlert('名簿シート取込エラー', res.message || '取込に失敗しました。');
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
    await loadAccounts();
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
