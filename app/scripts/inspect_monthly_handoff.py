"""月次の受け渡しを架空の8票で観測する。画面操作、外部通信、実行ツールの起動はしない。

2026年12月13日のレビュー用。終了コードは観測処理の成否を示す。
測定値の読み方は docs/development/MONTHLY_REVIEW_20261213.md を参照。
"""

from datetime import date
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import court_execution as evening
from core import court_readjustment as night
from core import court_results as results
from core.court_allocation import commit_step3_handoff
from core.local_db import LocalDatabase
from core.storage import LocalDBStorageClient
from scripts.check_monthly_workflow import _seed_jan2027_4evening_1night
from tools.申し込み内容確認 import ApplyListBrowser
from tools.抽選当落 import LotteryResultBrowser, normalize_row_data
from tools.予約確認 import ReservationBrowser


MONTH = "2027-01"
TODAY = date(2026, 12, 10)


def new_plan(folder, name):
    db = LocalDatabase(folder / f"{name}.db")
    _seed_jan2027_4evening_1night(db, MONTH, today=TODAY)
    ops = evening.get_step4_state(db, MONTH, today=TODAY)["ops"]
    if len(ops) != 8:
        raise RuntimeError("前提となる架空の8票を作成できませんでした。")
    return db, ops


def storage(db, key):
    config = SimpleNamespace(target_ym=MONTH, alloc_phase="evening")
    return LocalDBStorageClient(config, tool_key=key, db=db)


def site_list(ops):
    """年月日を保持した対照用の一覧。1名義につき2件。"""
    grouped = {}
    for op in ops:
        record = {k: op[k] for k in ("play_date", "slot_row", "park_code")}
        grouped.setdefault(op["user_id"], []).append(record)
    return grouped


def read_html(db, key, records, *, missing_table=False):
    """実ツールのHTML抽出関数とSQLite保存処理を通す。driverの代わりに文字列だけを渡す。"""
    output = []
    for uid, items in records.items():
        rows = []
        for item in items:
            park = {"hikari": "光が丘公園", "sarue": "猿江恩賜公園"}[item["park_code"]]
            day = date.fromisoformat(item["play_date"]).strftime("%Y年%m月%d日")
            slot = {5: "17:00～19:00", 6: "19:00～21:00"}[item["slot_row"]]
            columns = {
                "applied_list": ["", "", "テニス", park, day, slot],
                "elect": [park, day, slot],
                "reserve": ["", day, slot, park],
            }[key]
            rows.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in columns) + "</tr>")
        html = (
            '<section id="lottery-application"><table class="table sp-block-table">'
            '<thead><tr><th>項目</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></section>"
        )
        if missing_table:
            html = '<main id="plwfa2000">読み込み中</main>'
        browser = SimpleNamespace(driver=SimpleNamespace(page_source=html))
        if key == "applied_list":
            output.append(ApplyListBrowser.extract_apply_list(browser, uid))
        elif key == "elect":
            output.append(normalize_row_data(LotteryResultBrowser.extract_lottery(browser, uid)))
        else:
            output.extend(ReservationBrowser.extract_reservation(browser, uid))
    storage(db, key).replace_output_rows(output)


def require_ok(result):
    if not result["ok"]:
        raise RuntimeError(result.get("message", "テストの前提を準備できませんでした。"))


def sent_plan(folder, name):
    db, ops = new_plan(folder, name)
    run = evening.start_evening_submission(db, MONTH, today=TODAY)
    require_ok(run)
    for op in ops:
        require_ok(evening.record_evening_op_outcome(
            db, MONTH, op["op_uid"], outcome="applied", execution_id=run["execution_id"]
        ))
    return db, ops


def inspect_start(folder):
    db, _ = new_plan(folder, "start")
    client = storage(db, "apply")
    try:
        print("④ 開始前に読める名義数", len(client.read_input_rows()))
    except TypeError as exc:
        print("④ 開始前の入力変換エラー", exc)
    run = evening.start_evening_submission(db, MONTH, today=TODAY)
    print("④ 開始記録の票数 / 開始後に読める名義数", len(run["queued_ops"]), len(client.read_input_rows()))

    require_ok(evening.mark_evening_ops_stopped(db, MONTH))
    again = commit_step3_handoff(db, MONTH, today=TODAY)
    state = evening.get_step4_state(db, MONTH, today=TODAY)
    print("③ 停止後の再確定可否 / 送信候補の票数", again["ok"], state["summary"]["sendable_count"])
    evening.save_site_observations(db, MONTH, "applied_list", site_list(run["queued_ops"]))
    print("⑤ 一覧8件との一致数", evening.reconcile_evening_applications(db, MONTH)["matched_count"])


def matched_plan(folder, name):
    """⑤の影響を切り分けるため、工程ごとにDBを作って対照データを照合する。"""
    db, ops = sent_plan(folder, name)
    evening.save_site_observations(db, MONTH, "applied_list", site_list(ops))
    matched = evening.reconcile_evening_applications(db, MONTH)["matched_count"]
    if matched != len(ops):
        raise RuntimeError("対照データの照合に失敗しました。")
    return db, ops


def inspect_cancel(folder):
    db, ops = matched_plan(folder, "cancel")
    proposal = night.create_or_toggle_night_proposal(
        db, MONTH, action_type="cancel", user_id="1005", target_op_uid=ops[0]["op_uid"]
    )
    print("⑥ 別名義の取消案を受理", proposal["ok"])
    if proposal["ok"] and night.approve_night_changes(db, MONTH, acknowledge_shortage=True)["ok"]:
        evening.save_site_observations(db, MONTH, "applied_list", {"1005": []})
        state = night.reconcile_night_changes(db, MONTH)["state"]
        print("⑦ 元の一覧8件が残る場合の最終票数", len(state["final_applications"]["items"]))


def inspect_matching(folder):
    db, ops = sent_plan(folder, "applications")
    read_html(db, "applied_list", site_list(ops))
    summary = evening.reconcile_evening_applications(db, MONTH)["state"]["summary"]
    print("⑤ 申込8件の一致 / 未反映 / 予定外",
          summary["matched_count"], summary["missing_count"], summary["extra_count"])

    for missing in (False, True):
        db, ops = matched_plan(folder, "missing" if missing else "elect")
        require_ok(night.keep_evening_without_changes(db, MONTH))
        read_html(db, "elect", site_list(ops), missing_table=missing)
        summary = results.reconcile_lottery_outcomes(db, MONTH)["state"]["summary"]
        label = "表なし" if missing else "当選8件"
        print(f"⑧ {label}の当選 / 落選 / 未確認",
              summary["won_count"], summary["lose_count"], summary["unconfirmed_count"])

    db, ops = matched_plan(folder, "reserve")
    require_ok(night.keep_evening_without_changes(db, MONTH))
    evening.save_site_observations(db, MONTH, "elect", site_list(ops))
    wins = results.reconcile_lottery_outcomes(db, MONTH)["state"]["won_outcomes"]
    if len(wins) != len(ops):
        raise RuntimeError("予約照合の前提となる架空の当選8件を作成できませんでした。")
    for row in wins:
        uid = row["outcome_uid"]
        require_ok(results.toggle_win_selection(db, MONTH, uid, "confirm"))
        require_ok(results.record_win_confirmation(
            db, MONTH, uid, status="confirmed", purpose="硬式・軟式テニス", people_count=8
        ))
    read_html(db, "reserve", site_list(ops))
    summary = results.reconcile_reservations(db, MONTH)["state"]["summary"]
    print("⑪ 予約8件の一致数", summary["verified_count"])


def main():
    with tempfile.TemporaryDirectory(prefix="monthly-review-") as tmp, patch.dict(os.environ):
        for key in list(os.environ):
            if key.startswith("LOTTERY_"):
                del os.environ[key]
        os.environ["LOTTERY_WORKFLOW_STRICT"] = "1"
        os.environ["LOTTERY_DB_PATH"] = str(Path(tmp) / "unused.db")
        with patch("core.account_management.today_jst", return_value=TODAY):
            inspect_start(Path(tmp))
            inspect_cancel(Path(tmp))
            inspect_matching(Path(tmp))
            db, _ = new_plan(Path(tmp), "closure")
            print("⑪ 8票未送信のまま通常締め可能", results.close_monthly_workflow(db, MONTH)["ok"])


if __name__ == "__main__":
    main()
