"""月次の再取得で記録が変わるケースを観測する。外部通信・実行ツールの起動なし。

終了コードは観測の成否。判断基準は docs/development/MONTHLY_REVIEW_20261217.md。
"""

import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.inspect_monthly_handoff import (
    MONTH, TODAY, ApplyListBrowser, evening, matched_plan, night, read_html,
    require_ok, results, site_list, storage,
)


MENU_ONLY = (
    '<div id="modal-menus"><table><tr><td>メニュー</td></tr></table></div>'
    '<main id="lottery-application">取得中</main>'
)


def save_incomplete_list(db, users):
    browser = SimpleNamespace(driver=SimpleNamespace(page_source=MENU_ONLY))
    rows = [ApplyListBrowser.extract_apply_list(browser, uid) for uid in users]
    storage(db, "applied_list").replace_output_rows(rows)


def inspect_evening(folder):
    db, ops = matched_plan(folder, "evening")
    save_incomplete_list(db, site_list(ops))
    result = evening.reconcile_evening_applications(db, MONTH)
    summary = result["state"]["summary"]
    count = evening.get_step4_state(db, MONTH)["summary"]["sendable_count"]
    print("⑤ 一致済み8票を再照合　未反映 / 再送候補", summary["missing_count"], count)


def inspect_move(folder):
    db, ops = matched_plan(folder, "move")
    source = next(op for op in ops if op["user_id"] == "1002")
    require_ok(night.create_or_toggle_night_proposal(
        db, MONTH, action_type="modify", user_id=source["user_id"],
        target_op_uid=source["op_uid"], play_date="2027-01-15", slot_row=6, park_code="sarue",
    ))
    require_ok(night.approve_night_changes(
        db, MONTH, acknowledge_shortage=True, acknowledge_low_votes=True,
    ))
    save_incomplete_list(db, [source["user_id"]])
    state = night.reconcile_night_changes(db, MONTH)["state"]
    cancel = next(op for op in state["ops"] if op["op_type"] == "manual_cancel")
    # 一時DBの開始可否だけを調べる。ランチャーには接続しない。
    started = night.start_night_submission(db, MONTH)
    print("⑦ 取消の状態 / 移動先の追加開始可否", cancel["status"], started["ok"])


def inspect_empty_winners(folder):
    db, ops = matched_plan(folder, "empty")
    require_ok(night.keep_evening_without_changes(db, MONTH))
    read_html(db, "elect", {uid: [] for uid in site_list(ops)})
    summary = results.reconcile_lottery_outcomes(db, MONTH)["state"]["summary"]
    closed = results.close_monthly_workflow(db, MONTH)
    print("⑧ 見出しだけの当選表　落選 / 未確認 / 通常締め可否",
          summary["lose_count"], summary["unconfirmed_count"], closed["ok"])


def inspect_confirmed_win(folder):
    db, ops = matched_plan(folder, "confirmed")
    require_ok(night.keep_evening_without_changes(db, MONTH))
    read_html(db, "elect", site_list(ops))
    win = results.reconcile_lottery_outcomes(db, MONTH)["state"]["won_outcomes"][0]
    key = win["outcome_uid"]
    require_ok(results.toggle_win_selection(db, MONTH, key, "confirm"))
    require_ok(results.record_win_confirmation(
        db, MONTH, key, status="confirmed", purpose="テニス", people_count=8, reservation_no="DEMO",
    ))
    remaining = [op for op in ops if op["op_uid"] != win["op_uid"]]
    if len(remaining) != 7:
        raise RuntimeError("確定した1票を特定できません。")
    read_html(db, "elect", site_list(remaining))
    results.reconcile_lottery_outcomes(db, MONTH)
    rows = db.list_lottery_outcomes(db.get_or_create_plan(MONTH)["id"])
    row = next(r for r in rows if r["outcome_uid"] == key)
    print("⑩ 一覧から消えた1票　当落 / 確定状態 / 予約番号保持",
          row["result_status"], row["confirm_status"], row["reservation_no"] == "DEMO")


def main():
    with tempfile.TemporaryDirectory(prefix="monthly-gaps-") as tmp, patch.dict(os.environ):
        for key in list(os.environ):
            if key.startswith("LOTTERY_"):
                del os.environ[key]
        os.environ["LOTTERY_WORKFLOW_STRICT"] = "1"
        os.environ["LOTTERY_DB_PATH"] = str(Path(tmp) / "unused.db")
        with patch("core.account_management.today_jst", return_value=TODAY):
            for inspect in (inspect_evening, inspect_move, inspect_empty_winners, inspect_confirmed_win):
                inspect(Path(tmp))


if __name__ == "__main__":
    main()
