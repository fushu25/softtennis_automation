// 架空の1か月を通して見る画面案。実アプリ、外部サイト、名簿に接続しない。
'use strict';

const people = { A: '青木 りん', B: '小林 けい', C: '森 あき', D: '水野 はる', E: '佐野 まい' };
const slots = [
  {date: '1/13（水）', park: '光が丘', time: '17〜19時', want: 2, total: 9},
  {date: '1/13（水）', park: '光が丘', time: '19〜21時', want: 1, total: 11},
  {date: '1/15（金）', park: '猿江',   time: '17〜19時', want: 3, total: 7},
  {date: '1/15（金）', park: '猿江',   time: '19〜21時', want: 1, total: 13}
];
const evening = {A1: 0, A2: 1, B1: 0, B2: 2, C1: 2, C2: 0, D1: 2, D2: 3};
const proposals = [
  {kind: '移動', id: 'C2', to: 3},
  {kind: '取消', id: 'B2', to: null},
  {kind: '追加', id: 'E1', to: 1}
];
const titles = ['夕方の申込み', '申込内容の照合', '23時の再調整', '変更と再照合',
  '当落の確認', '確定する当選分を選ぶ', '予約確定の確認', '予約内容の照合'];
const labels = ['申込み', '申込照合', '再調整', '変更', '当落', '手動選択', '予約確定', '予約照合'];
const numbers = ['④','⑤','⑥','⑦','⑧','⑨','⑩','⑪'];
const $ = id => document.getElementById(id);
let state;

function scene(name) {
  const step = {start: 4, stop: 5, night: 6, moved: 7, results: 8, lost: 8, choice: 9, verify: 11}[name];
  state = {
    step, eveningStop: name === 'stop', resume: false, approved: new Set(),
    moved: name === 'moved' ? 'unknown' : 'ready',
    outcomesRead: name !== 'results', allLost: name === 'lost',
    selected: new Set(), forms: {}, checked: false, closed: false
  };
  if (step >= 7) state.approved = new Set(proposals.map(item => item.id));
  if (name === 'verify') state.selected = new Set(['A1', 'E1', 'C1', 'D2']);
  render();
}

function changeSet() {
  return proposals.filter(item => state.approved.has(item.id));
}

// 原案は不変。変更案を個別に外した後も今の選択から各枠の数を求め直す。
function revised() {
  const draft = {...evening};
  for (const {id, to} of changeSet()) {
    if (to === null) delete draft[id];
    else draft[id] = to;
  }
  return draft;
}

function at(plan, index) {
  return Object.keys(plan).filter(id => plan[id] === index);
}

function outcome(id) {
  if (state.allLost) return '落選';
  if (!state.outcomesRead && id === 'D1') return '未確認';
  return ['B1','B2','D1'].includes(id) ? '落選' : '当選';
}

function winners() {
  return Object.keys(revised()).filter(id => outcome(id) === '当選');
}

function locationName(index) {
  if (index == null) return '—';
  const s = slots[index];
  return s.date + ' ' + s.park + ' ' + s.time;
}

function account(id) {
  return people[id[0]] + ' <small>第' + id[1] + '</small>';
}

function slotCell(s) {
  return s.date + '<small class="block">' + s.time + '</small>';
}

function pillList(ids) {
  return '<div class="pills">' + (ids.map(id => '<span class="tag">' + account(id) + '</span>').join('') || '—') + '</div>';
}

function choice(id, field, description) {
  const checked = state[field].has(id) ? ' checked' : '';
  return '<label class="choice"><input type="checkbox" data-set="' + field + '" value="' +
    id + '"' + checked + '>' + description + '</label>';
}

function badge(label, type='') {
  return '<span class="label ' + type + '">' + label + '</span>';
}

function notice(text, type='') {
  return '<p class="notice ' + type + '">' + text + '</p>';
}

function panel(title, side, columns, rows) {
  return '<section class="panel"><div class="panel-title"><h2>' + title + '</h2>' + side +
    '</div><div class="scroll"><table aria-label="' + title + '"><thead><tr>' +
    columns.map(col => '<th scope="col">' + col + '</th>').join('') + '</tr></thead><tbody>' +
    rows.map(row => '<tr>' + row.map(cell => '<td>' + cell + '</td>').join('') + '</tr>').join('') +
    '</tbody></table></div></section>';
}

function button(op, label, css='', disabled=false) {
  return '<button type="button" data-op="' + op + '" class="' + css + '"' +
    (disabled ? ' disabled' : '') + '>' + label + '</button>';
}

function footer(hint, ...buttons) {
  $('actions').innerHTML = '<p class="hint">' + hint + '</p><div class="buttons">' +
    buttons.join('') + '</div>';
}

function page(summary, content) {
  $('summary').textContent = summary;
  $('content').innerHTML = content;
}

function render(keepFocus=false) {
  const index = state.step - 4;
  $('content').dataset.step = state.step;
  $('month').textContent = '2027年1月 利用分　／　' + (index < 2 ? '12月10日 夕方' :
    index < 4 ? '12月10日 23時台' : state.step === 11 && state.checked ? '12月21日 予約再照合' : '12月14日 当落発表後') + '（日本時間）';
  $('heading').textContent = numbers[index] + ' ' + titles[index];
  $('steps').innerHTML = labels.map((label, i) => {
    const attr = i === index ? ' aria-current="step"' : i > index ? ' class="upcoming"' : '';
    return '<span' + attr + '>' + numbers[i] + ' ' + label + '</span>';
  }).join('');
  [apply, reconcile, adjust, executeChanges, results, pick, confirmWins, verify][index]();
  if (!keepFocus) {
    $('heading').focus({preventScroll: true});
    window.scrollTo(0, 0);
    $('steps').querySelector('[aria-current]').scrollIntoView({block:'nearest', inline:'nearest'});
  }
  $('announce').textContent = $('heading').textContent + '　' + $('summary').textContent;
}

function go(step) {
  state.step = step;
  render();
}

function review(title, details, action, confirm, risky=false) {
  const dialog = $('review');
  dialog.innerHTML = '<h2 id="review-title">' + title + '</h2>' + details +
    '<p class="muted">画面案のため、外部への送信はありません。</p><section>' +
    button('back', '戻る') + button('confirm', action, risky ? 'risk primary' : 'primary') + '</section>';
  dialog.querySelector('[data-op=back]').onclick = () => dialog.close();
  dialog.querySelector('[data-op=confirm]').onclick = () => {
    dialog.close();
    confirm();
  };
  dialog.showModal();
  dialog.querySelector('[data-op=back]').focus();
}

// ④・⑤ 送信後の完了画面と申込一覧は別々に扱う。
function apply() {
  const sending = state.resume ? ['D2'] : Object.keys(evening);
  const rows = slots.map((s, i) => {
    const ids = at(evening, i).filter(id => sending.includes(id));
    return ids.length ? [slotCell(s), s.park, ids.length + '票', pillList(ids)] : null;
  }).filter(Boolean);
  page(state.resume ? '7票を照合済み　残り1票' : '4人で8票　夜に1人温存',
    (state.resume ? notice('水野さんの第1希望は申込一覧にありました。未送信の第2希望だけを表示しています。','info') : '') +
    panel('今回申し込む票', badge('③で8票を割り振った例', 'neutral'), ['日時','公園','送信対象','申し込む人'], rows));
  footer('確認画面で対象を見直してから進みます。',
    state.resume ? '' : button('stop', '途中停止を試す'), button('send', sending.length + '票の内容を確認', 'primary'));
}

function reconcile() {
  const stopped = state.eveningStop;
  page(stopped ? '6 / 8票 一致' : '8 / 8票 一致',
    (stopped ? notice('水野さんの第1希望は送信直後に停止。第2希望は未送信です。まず第1希望を照合します。') : '') +
    panel('テニスの申込一覧　' + (stopped ? '完了画面 6票' : state.resume ? '完了画面 7票・一覧で確認 1票' : '完了画面 8票'), badge(stopped ? '要確認 1票・未送信 1票' : '差異なし', stopped ? 'warn' : ''),
      ['日時','公園','照合した人','一覧と一致','次の操作'], slots.map((s,i) => {
        const ids = at(evening, i);
        const ok = ids.filter(id => !stopped || !id.startsWith('D'));
        return [slotCell(s), s.park, pillList(ok), ok.length + ' / ' + ids.length + '票',
          stopped && i >= 2 ? badge(i === 2 ? '水野さんを再照合' : '再照合後に申込む', 'warn') : '—'];
      })));
  footer(stopped ? '結果が分からない票は再送しません。' : 'この8票を基準に、23時の申込数と比較します。',
    stopped ? button('retry', '水野さんの1票を再照合', 'primary') : button('night', '⑥ 23時の再調整へ', 'primary'));
}

// ⑥・⑦ 票数の比較と、個別の変更に対する承認を分ける。
function changeRows(editable) {
  const items = editable ? proposals : changeSet();
  return items.map(({id, kind, to}) => [
    editable ? choice(id, 'approved', kind) : badge(kind, kind === '取消' ? 'warn' : 'neutral'),
    account(id), locationName(evening[id]), kind === '取消' ? '<small>本人の希望で取消</small>' : locationName(to)
  ]);
}

function adjust() {
  const draft = revised();
  const count = changeSet().length;
  const lacking = at(draft, 2).length < slots[2].want;
  const comparison = slots.map((s, i) => {
    const own = at(evening, i).length;
    const others = s.total - own;
    const recommend = Math.max(s.want, Math.ceil(others * s.want / (8 - s.want)));
    const after = at(draft, i).length;
    const diff = after - own;
    return [s.date + '　' + s.time, s.park, s.want + '面', s.total + '票', own + '票', others + '票',
      recommend + '票', '<b>' + after + '票</b> ' + (diff ? badge((diff > 0 ? '+' : '−') + Math.abs(diff),
        after < s.want ? 'warn' : '') : '')];
  });
  page('夕方 8票　→　変更後 ' + Object.keys(draft).length + '票',
    panel('申込数の比較', '<small>23時05分 取得　各枠8面・上乗せなし</small>',
      ['日時','公園','希望','全体','自分たち','他団体','推奨','変更後'], comparison) +
    panel('実行する変更を選ぶ', badge(count + ' / 3件 選択', count ? '' : 'neutral'),
      ['操作','対象','現在の申込先','変更先'], changeRows(true)));
  footer(lacking ? '<span class="alert">猿江の17〜19時は希望3面に対して2票になります。</span>' :
    '選んでいない票はそのまま残ります。', button('keep', '変更せず発表待ちへ', '', count > 0),
    button('preview', count + '件の変更を確認', 'primary', count === 0));
}

function executeChanges() {
  const stage = state.moved;
  const hasMove = state.approved.has('C2');
  if (stage === 'verified') {
    const plan = revised();
    page(Object.keys(plan).length + '票 すべて一致',
      panel('夜の最終申込一覧', badge('変更 ' + changeSet().length + '件を照合済み'),
        ['日時','公園','夕方','最終','申し込んだ人'], slots.map((s,i) => {
          const ids = at(plan, i);
          return [slotCell(s), s.park, at(evening,i).length + '票', ids.length + '票', pillList(ids)];
        })));
    footer('この一覧を当落確認に使います。', button('next-results', '⑧ 当落発表後へ', 'primary'));
    return;
  }

  const paused = stage !== 'ready';
  const unknown = stage === 'unknown';
  const status = !paused ? '' : unknown
    ? notice('森さんの移動元を取り消した直後に停止しました。移動元と変更先の両方を確認します。')
    : notice('森さんの光が丘の票は取消済みです。猿江の19〜21時はまだ申し込んでいません。');
  const rows = changeRows(false).map((row, i) => row.concat(i === 0 && paused ?
    badge(unknown ? '結果不明' : '取消済み・追加待ち', 'warn') : badge('未着手', 'neutral')));
  page(paused ? '中断中　再開には確認が必要です' : '承認済み ' + rows.length + '件',
    status + panel('今回の変更', '', ['操作','対象','元の申込先','変更先','状況'], rows));
  if (unknown) {
    footer('確認するだけで、取り消しや申込みは行いません。', button('check-move', '移動元と変更先を照合', 'primary'));
  } else {
    footer(paused ? '取り消した票は自動で元に戻りません。' : '開始前に対象の票と残り時間を確認します。',
      paused ? '' : button('edit', '選び直す'),
      hasMove && !paused ? button('interrupt', '取消直後の停止を試す') : '',
      button('execute', paused ? '未実行分を確認' : '変更を実行して照合', 'primary'));
  }
}

// ⑧〜⑪ 当選、手動選択、確定操作、予約の実績は別々の値。
function results() {
  const plan = revised();
  const pending = !state.outcomesRead;
  const n = winners().length;
  const rows = slots.map((s, i) => {
    const ids = at(plan, i);
    const wins = ids.filter(id => outcome(id) === '当選');
    const lost = ids.filter(id => outcome(id) === '落選');
    const gaps = ids.filter(id => outcome(id) === '未確認');
    return [slotCell(s), s.park, s.want + '面', pillList(wins), lost.length + '票',
      gaps.length ? badge(people[gaps[0][0]] + ' 1票','warn') : '—'];
  });
  page('当選 ' + n + '票　落選 ' + (Object.keys(plan).length - n - Number(pending)) + '票',
    (pending ? notice('水野さんの第1希望が、当選にも落選にも見つかりません。予約済みかどうかも確認します。') : '') +
    panel('最終申込みの当落', pending ? badge('未確認 1票', 'warn') : badge('全票を確認済み'),
      ['日時','公園','希望','当選した人','落選','未確認'], rows));
  footer(pending ? '記録が見つからない票を落選に含めません。' : n ? '当選分から確定する人を手動で選びます。' :
    '全件の落選を確認しました。予約確定は省略します。',
    pending ? button('read-again', '未確認の1票を再確認', 'primary') :
    n ? button('choose', '⑨ 確定する人を選ぶ', 'primary') : button('empty', '確保状況へ', 'primary'));
}

function pick() {
  let excess = 0;
  const rows = slots.map((s,i) => {
    const ids = winners().filter(id => revised()[id] === i);
    const chosen = ids.filter(id => state.selected.has(id)).length;
    excess += Math.max(0, chosen - s.want);
    const options = ids.map(id => choice(id, 'selected', account(id))).join('');
    return [slotCell(s), s.park, s.want + '面',
      '<div class="pills">' + (options || '当選なし') + '</div>', chosen + ' / ' + ids.length + '件',
      chosen > s.want ? badge('希望を超過','warn') : chosen === s.want ? badge('希望どおり') :
      badge('あと' + (s.want - chosen) + '面', 'neutral')];
  });
  const n = state.selected.size;
  page(winners().length + '件の当選から ' + n + '件選択',
    panel('確定する当選分', '<small>同じ人でも1件ずつ選択</small>',
      ['日時','公園','希望','当選した人','選択 / 当選','選択後'], rows));
  footer(excess ? '希望より' + excess + '面多く選んでいます。内容確認時に再度表示します。' :
    '選んでいない当選分は、次の画面でまとめて確認できます。',
    button('skip', 'すべて見送る', '', n > 0), button('to-confirm', n + '件の選択を確認', 'primary', n === 0));
}

function bySlot(ids) {
  const plan = revised();
  return [...ids].sort((a,b) => plan[a] - plan[b] || a.localeCompare(b));
}

function ticketList(ids) {
  const plan = revised();
  return '<ul>' + bySlot(ids).map(id => '<li>' + people[id[0]] + '　' + locationName(plan[id]) + '</li>').join('') + '</ul>';
}

function confirmWins() {
  const plan = revised();
  const skipped = winners().filter(id => !state.selected.has(id));
  const rows = bySlot(state.selected).map(id => {
    const s = slots[plan[id]];
    const title = people[id[0]] + ' ' + locationName(plan[id]);
    return [slotCell(s), s.park, account(id),
      '<select aria-label="' + title + 'の利用目的" data-form="' + id + '" data-key="purpose">' +
      '<option value="">選択</option><option>練習</option><option>試合</option></select>',
      '<div class="inputs"><input data-form="' + id + '" data-key="size" aria-label="' + title +
      'の予定人数" type="number" inputmode="numeric" min="1" step="1"> 人</div>'];
  });
  page('確定対象 ' + rows.length + '件　見送り ' + skipped.length + '件',
    notice('12月20日までに手続きが必要です。利用目的の候補はデモ用です。','info') +
    panel('選択した当選分', button('example', '入力例を入れる'), ['日時','公園','名義','利用目的','予定人数'], rows) +
    (skipped.length ? '<details class="hint"><summary>見送る' + skipped.length + '件を確認</summary>' + ticketList(skipped) + '</details>' : ''));
  document.querySelectorAll('[data-form]').forEach(input => {
    input.value = state.forms[input.dataset.form]?.[input.dataset.key] || '';
  });
  footer('入力が済んだら、送信前の確認へ進みます。', button('choose', '⑨ 選び直す'), button('final', '確定内容を確認', 'primary', !complete()));
}

function complete() {
  return state.selected.size > 0 && [...state.selected].every(id => {
    const fields = state.forms[id];
    return fields?.purpose && Number.isSafeInteger(Number(fields.size)) && Number(fields.size) > 0;
  });
}

function verify() {
  const ids = bySlot(state.selected);
  const pending = !state.checked && ids.length > 0 ? ids.at(-1) : null;
  let missing = 0;
  let extra = 0;
  const plan = revised();
  const rows = slots.map((s, i) => {
    const confirmed = ids.filter(id => plan[id] === i && id !== pending);
    const gap = s.want - confirmed.length;
    missing += Math.max(gap, 0);
    extra += Math.max(-gap, 0);
    const label = plan[pending] === i ? badge('反映待ち 1件', 'warn') :
      gap > 0 ? badge(gap + '面不足','warn') : gap < 0 ? badge(-gap + '面超過','warn') : badge('希望どおり');
    return [slotCell(s), s.park, s.want + '面', confirmed.length + '面', pillList(confirmed), label];
  });
  const summary = pending ? '予約 ' + (ids.length - 1) + '件を確認　残り1件' :
    '確保 ' + ids.length + '面　不足 ' + missing + '面　超過 ' + extra + '面';
  const info = pending ? notice(people[pending[0]] + 'さんの' + locationName(plan[pending]) +
    'は確定手続き済み。予約一覧への反映を待ち、再確定はしません。') :
    state.closed ? notice('1月分の作業が完了しました。確保した日時と不足はこの一覧で確認できます。','info') : '';
  page(summary, info + panel('日時・公園別の確保状況', badge(state.closed ? '完了' : pending ? '照合中' :
    !ids.length ? state.allLost ? '全件落選' : '全件見送り' : '照合済み', pending ? 'warn' : ''),
    ['日時','公園','希望','確保','予約を確認した人','状況'], rows));
  footer(pending ? '反映待ちは確保に含めません。デモでは次の操作で21日に進みます。' : '別の枠の余りで不足を相殺しません。',
    pending ? button('verify-again', '21日の予約一覧を再照合', 'primary') : state.closed ?
    button('reset', 'もう一度試す') : button('close-month', '確保状況を記録して完了', 'primary'));
}

function approval() {
  const count = changeSet().length;
  const risks = [];
  if (state.approved.has('C2')) risks.push('移動元の取消後に申込みに失敗すると、森さんの元の票は戻りません。');
  if (state.approved.has('B2')) risks.push('小林さんの取消後、猿江の17〜19時は希望3面に対して2票になります。');
  const list = changeSet().map(({id, kind, to}) => '<li>' + kind + '　' + account(id) + '<br>' +
    (evening[id] != null ? locationName(evening[id]) : '') + (kind === '移動' ? ' → ' : '') +
    (to != null ? locationName(to) : '') + '</li>').join('');
  review(count + '件の変更を承認しますか？', '<ul>' + list + '</ul>' +
    risks.map(r => '<p class="risk-text">' + r + '</p>').join('') + '<p>実行前にもう一度見直せます。</p>',
    count + '件を承認', () => go(7));
}

function finalReview() {
  if (!complete()) return;
  const plan = revised();
  const items = bySlot(state.selected).map(id => '<li>' + people[id[0]] + '　' + locationName(plan[id]) +
    '<br>' + state.forms[id].purpose + '　' + Number(state.forms[id].size) + '人</li>');
  const extra = slots.flatMap((s, i) => {
    const n = at(plan, i).filter(id => state.selected.has(id)).length;
    return n > s.want ? [locationName(i) + '　希望' + s.want + '面・選択' + n + '面'] : [];
  });
  review('選んだ' + items.length + '件を予約確定しますか？',
    (extra.length ? '<div class="notice">希望面数を超える枠<br>' + extra.join('<br>') + '</div>' : '') +
    '<ul>' + items.join('') + '</ul><p>見送り ' + (winners().length - items.length) + '件。操作後は予約一覧で照合します。</p>',
    items.length + '件を確定する', () => go(11));
}

const actions = {
  stop() { state.eveningStop = true; go(5); },
  send() {
    const ids = state.resume ? ['D2'] : Object.keys(evening);
    review('夕方の' + ids.length + '票を申し込みますか？',
      '<p>2027年1月利用分</p><ul>' + ids.map(id =>
        '<li>' + account(id) + '　' + locationName(evening[id]) + '</li>').join('') + '</ul>',
      ids.length + '票を申し込む', () => { state.eveningStop = false; go(5); });
  },
  retry() { state.resume = true; go(4); },
  night() { go(6); },
  keep() {
    review('夕方の8票を維持しますか？','<p>取消・移動・追加を行わず、発表待ちにします。</p>',
      '8票を維持', () => go(8));
  },
  preview: approval,
  edit() { go(6); },
  interrupt() { state.moved = 'unknown'; render(); },
  'check-move'() { state.moved = 'absent'; render(); },
  execute() {
    const pending = state.moved === 'absent';
    const items = changeSet().map(({id, kind, to}) => {
      const resumeMove = pending && kind === '移動';
      const source = evening[id] == null || resumeMove ? '' : locationName(evening[id]);
      return '<li>' + (resumeMove ? '移動先に申込む' : kind) + '　' + account(id) + '<br>' + source +
        (source && to != null ? ' → ' : '') + (to == null ? '' : locationName(to)) + '</li>';
    });
    const cancel = state.approved.has('B2') || (state.approved.has('C2') && !pending);
    review(pending ? '未実行の操作を再開しますか？' : '承認した変更を実行しますか？',
      '<p>12月10日 23時10分（日本時間）　受付終了まで50分</p>' +
      '<ul>' + items.join('') + '</ul>' + (cancel ? '<p class="risk-text">取り消した票は元に戻りません。</p>' : ''),
      '実行して照合', () => { state.moved = 'verified'; render(); }, cancel);
  },
  'next-results'() { go(8); },
  'read-again'() { state.outcomesRead = true; render(); },
  choose() { go(9); },
  empty() { go(11); },
  skip() {
    review('当選した全件を見送りますか？',ticketList(winners()) + '<p>確定操作は行いません。確保0面として記録に進みます。</p>',
      '全件を見送る', () => go(11), true);
  },
  'to-confirm'() { go(10); },
  example() {
    for (const id of state.selected) {
      const form = state.forms[id] ??= {};
      form.purpose ||= '練習';
      form.size ||= '6';
    }
    render();
  },
  final: finalReview,
  'verify-again'() { state.checked = true; render(); },
  'close-month'() { state.closed = true; render(); },
  reset() { scene('start'); }
};

$('scene').addEventListener('change', event => {
  const value = event.target.value;
  event.target.value = '';
  scene(value);
});
document.querySelector('main').addEventListener('click', event => {
  const button = event.target.closest('button[data-op]');
  if (button && !button.disabled) actions[button.dataset.op]();
});
$('content').addEventListener('change', event => {
  const input = event.target;
  if (!input.dataset.set) return;
  const ids = state[input.dataset.set];
  if (input.checked) ids.add(input.value);
  else ids.delete(input.value);
  render(true);
  document.querySelector('input[value="' + input.value + '"]').focus({preventScroll:true});
});
$('content').addEventListener('input', event => {
  const input = event.target;
  const {form, key} = input.dataset;
  if (!form) return;
  (state.forms[form] ??= {})[key] = input.value;
  document.querySelector('[data-op=final]').disabled = !complete();
});
scene('start');
