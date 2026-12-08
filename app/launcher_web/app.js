    const state = {
      tools: [],
      running: false,
      activeTool: null,
      helpTopics: [],
      statusText: '待機中',
      statusState: 'idle',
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

    function escapeHtml(text) {
      return text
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
        const warnFlag = /(停止|強制停止)/.test(line);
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

    window.launcher = { setStatus, setProgress, setRunning, appendLog, clearLog };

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

    async function openSettings() {
      const settings = await window.pywebview.api.get_settings();
      qsa('[data-setting]').forEach((input) => {
        input.value = settings[input.dataset.setting] || '';
      });
      showModal('settings-modal');
    }

    async function saveSettings() {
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

    async function checkSettings() {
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

    async function resetSettings() {
      const defaults = await window.pywebview.api.get_default_settings();
      qsa('[data-setting]').forEach((input) => {
        input.value = defaults[input.dataset.setting] || '';
      });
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

    async function handleToolClick(tool) {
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
      const prep = await window.pywebview.api.prepare_run(tool.filename, countsMode);
      if (!prep.ok) {
        await showAlert(prep.title || 'エラー', prep.message || '実行できませんでした。');
        return;
      }
      const confirmed = await showConfirm('実行確認', prep.summary, '以下の内容で実行しますか？');
      if (!confirmed) {
        return;
      }
      const result = await window.pywebview.api.run_tool(tool.filename, countsMode);
      if (!result.ok) {
        await showAlert(result.title || 'エラー', result.message || '実行できませんでした。');
      }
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
        btn.onclick = () => handleToolClick(tool);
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
      workersInput.value = initial.workers || 3;
      setStatus({ text: initial.statusText || '待機中', state: initial.statusState || 'idle' });
      setProgress({ countsText: initial.progressText || '完了件数: 0 / 0', percent: initial.progressPercent || 0 });
      setRunning({ running: initial.running, activeTool: initial.activeTool });

      if (initial.recoveryNotice) {
        await showAlert('設定の復旧', initial.recoveryNotice);
      }
      if (initial.needsSetup) {
        await showAlert('初回セットアップ', '初回セットアップが必要です。設定を確認してください。');
        openSettings();
      }
    }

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

    qs('settings-btn').addEventListener('click', openSettings);
    qs('settings-save').addEventListener('click', saveSettings);
    qs('settings-check').addEventListener('click', checkSettings);
    qs('settings-reset').addEventListener('click', resetSettings);
    qs('settings-close').addEventListener('click', () => hideModal('settings-modal'));
    qs('settings-file').addEventListener('click', async () => {
      const path = await window.pywebview.api.open_file_dialog();
      if (path) {
        const input = document.querySelector('[data-setting="sheets_credentials"]');
        if (input) input.value = path;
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

    window.addEventListener('pywebviewready', () => {
      init();
    });
