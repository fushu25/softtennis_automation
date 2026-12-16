import os

from core.local_db import LocalDatabase, default_target_ym
from tool_registry import upgrade_lottery_output_range

from .constants import (
    DEFAULT_DB_PATH,
    DEFAULT_PROGRESS_SHEET_TITLE,
    DEFAULT_SHEETS_OUTPUT_RANGE,
    DEFAULT_WORKERS,
)
from .settings_store import apply_settings_env, normalize_settings_values, validate_settings
from .tool_catalog import COUNTS_TOOL_FILE, TOOL_SHEET_DEFAULTS, TOOLS


COUNTS_MODE_LABELS = {
    "evening": "夕方のみ",
    "night": "夜のみ",
    "both": "両方",
}

ALLOC_PHASE_LABELS = {
    "all": "すべて",
    "evening": "夕方分のみ",
    "night": "夜の最終調整のみ",
}

CONFIRM_WIN_MODE_LABELS = {
    "capture": "DOM採取モード（安全・確定押下なし）",
    "execute": "確定実行モード（検証済みセレクタ使用）",
}


def get_tool_name(filename):
    for name, tool_file in TOOLS:
        if tool_file == filename or name == filename:
            return name
    return None


def is_counts_tool(filename):
    return filename == COUNTS_TOOL_FILE


def resolve_effective_sheet_settings(settings, filename):
    settings = normalize_settings_values(settings)
    effective_output_range = settings.get("sheets_output_range", "")
    effective_progress_title = settings.get("progress_sheet_title", "")
    tool_defaults = TOOL_SHEET_DEFAULTS.get(filename)
    if not tool_defaults:
        return effective_output_range, effective_progress_title

    current_is_launcher_default = (
        effective_output_range == DEFAULT_SHEETS_OUTPUT_RANGE
        and effective_progress_title == DEFAULT_PROGRESS_SHEET_TITLE
    )
    if current_is_launcher_default:
        return tool_defaults["output_range"], tool_defaults["progress_title"]

    if filename == "tools/抽選申し込み.py":
        effective_output_range = upgrade_lottery_output_range(effective_output_range)
    return effective_output_range, effective_progress_title


def parse_worker_count(value):
    raw = str(value).strip()
    if not raw:
        return DEFAULT_WORKERS, ""
    try:
        workers = int(raw)
    except ValueError:
        return None, "同時実行数は数字で入力してください。"
    if workers < 1:
        return None, "同時実行数は1以上で入力してください。"
    if workers > 10:
        return None, "同時実行数は10以下で入力してください。"
    return workers, ""


def resolve_run_context(
    settings,
    filename,
    workers,
    counts_mode=None,
    running=False,
    *,
    target_ym=None,
    alloc_phase="all",
    confirm_win_mode="capture",
    target_user_ids=None,
    limit_scope="",
    workflow_strict=False,
    alloc_version="",
    execution_id="",
    fresh_fetch=False,
):
    if running:
        return {
            "ok": False,
            "title": "実行中",
            "message": "既に実行中です。完了までお待ちください。",
        }

    if not isinstance(workers, int):
        return {"ok": False, "title": "エラー", "message": "同時実行数は数字で入力してください。"}
    if workers < 1 or workers > 10:
        return {"ok": False, "title": "エラー", "message": "同時実行数は1〜10で指定してください。"}

    effective_output_range, effective_progress_title = resolve_effective_sheet_settings(
        settings,
        filename,
    )
    effective_settings = dict(settings)
    effective_settings["sheets_output_range"] = effective_output_range
    effective_settings["progress_sheet_title"] = effective_progress_title

    ok, report = validate_settings(effective_settings)
    if not ok:
        return {
            "ok": False,
            "title": "設定チェック",
            "message": "⚠ 設定に問題があります。\n\n" + report,
        }
    apply_settings_env(effective_settings)

    storage_mode = str(effective_settings.get("storage_mode", "sqlite") or "sqlite").lower()
    db_path = str(effective_settings.get("db_path", "") or "").strip() or str(DEFAULT_DB_PATH)
    resolved_ym = str(target_ym or effective_settings.get("default_target_ym", "") or "").strip() or default_target_ym()
    resolved_phase = alloc_phase if alloc_phase in ALLOC_PHASE_LABELS else "all"
    resolved_confirm_mode = confirm_win_mode if confirm_win_mode in CONFIRM_WIN_MODE_LABELS else "capture"

    mode_label = ""
    if is_counts_tool(filename):
        if counts_mode not in COUNTS_MODE_LABELS:
            return {
                "ok": False,
                "title": "更新範囲",
                "message": "申し込み数取得の更新範囲を選択してください。",
            }
        mode_label = COUNTS_MODE_LABELS[counts_mode]

    if filename == "tools/当選確定.py" and resolved_confirm_mode == "execute":
        from tools.当選確定 import validate_confirm_win_runtime

        try:
            validate_confirm_win_runtime("execute")
        except Exception as exc:
            return {"ok": False, "title": "当選確定（安全ガード）", "message": str(exc)}

    if storage_mode == "sqlite":
        db = LocalDatabase(db_path)
        accounts = db.list_accounts(active_only=True)
        if filename == "tools/申込数取得.py":
            plan = db.get_or_create_plan(resolved_ym)
            days = db.list_plan_days(plan["id"])
            events = db.list_plan_events(plan["id"])
            if not days and not events:
                return {
                    "ok": False,
                    "title": "対象日付なし",
                    "message": f"{resolved_ym} の練習日が登録されていません。「② 練習日・票数」で日付を追加してください。",
                }
            if not str(plan.get("counts_login_user_id", "")).strip() and not accounts:
                return {
                    "ok": False,
                    "title": "アカウント未登録",
                    "message": "申込数取得に使う会員番号が未設定です。計画タブまたはアカウント台帳を設定してください。",
                }
        elif filename == "tools/アカウント期限確認.py":
            roster_accounts = db.list_accounts(in_roster_only=True)
            explicit_ids = [str(u).strip() for u in (target_user_ids or []) if str(u).strip()]
            if not explicit_ids and not roster_accounts:
                return {
                    "ok": False,
                    "title": "アカウント未登録",
                    "message": "確認対象のアカウントがありません。「アカウント管理」で名簿を読み込んでください。",
                }
        elif filename == "tools/抽選申し込み.py":
            plan = db.get_or_create_plan(resolved_ym)
            if workflow_strict:
                from core.court_execution import get_step4_state
                from core.court_readjustment import get_step7_state

                if resolved_phase in {"all", "evening"}:
                    st4 = get_step4_state(db, resolved_ym)
                    if st4.get("blockers"):
                        return {
                            "ok": False,
                            "title": "送信前チェック",
                            "message": st4["blockers"][0],
                        }
                    s4_sum = st4.get("summary") or {}
                    if resolved_phase == "evening" and s4_sum.get("sendable_count", 0) == 0 and s4_sum.get("sending_count", 0) == 0:
                        return {
                            "ok": False,
                            "title": "送信対象なし",
                            "message": f"{resolved_ym} の夕方申込みで送信可能な未完了枠がありません。",
                        }
                if resolved_phase == "night":
                    st7 = get_step7_state(db, resolved_ym)
                    sending_night = any(
                        op.get("op_type") != "manual_cancel" and op.get("status") == "sending"
                        for op in (st7.get("ops") or [])
                    )
                    if (st7.get("status_buckets") or {}).get("unsent", 0) == 0 and not sending_night:
                        return {
                            "ok": False,
                            "title": "送信対象なし",
                            "message": f"{resolved_ym} の⑦（夜追加）で送信可能な未送信枠がありません。",
                        }
            else:
                allocs = db.list_allocations(plan["id"], phase=resolved_phase)
                if not allocs:
                    return {
                        "ok": False,
                        "title": "割り振りなし",
                        "message": f"{resolved_ym}（{ALLOC_PHASE_LABELS[resolved_phase]}）の割り振りがありません。「自動割り振り」タブで先に割り振りを生成してください。",
                    }
        elif filename == "tools/当選確定.py" and workflow_strict:
            from core.court_results import get_step9_state

            st9 = get_step9_state(db, resolved_ym)
            if (st9.get("summary") or {}).get("selected_count", 0) <= 0:
                return {
                    "ok": False,
                    "title": "確保枠未選択",
                    "message": "⑨ で確保する当選枠が1件も選択されていません。先に⑨で確保枠を選択してください。",
                }
        else:
            if not accounts:
                return {
                    "ok": False,
                    "title": "アカウント未登録",
                    "message": "有効なアカウントが1件も登録されていません。「アカウント & 設定」タブから登録または取り込みを行ってください。",
                }

    return {
        "ok": True,
        "workers": workers,
        "storage_mode": storage_mode,
        "db_path": db_path,
        "target_ym": resolved_ym,
        "alloc_phase": resolved_phase,
        "confirm_win_mode": resolved_confirm_mode,
        "effective_output_range": effective_output_range,
        "effective_progress_title": effective_progress_title,
        "counts_mode": counts_mode if is_counts_tool(filename) else "",
        "mode_label": mode_label,
        "target_user_ids": [str(u).strip() for u in (target_user_ids or []) if str(u).strip()],
        "limit_scope": str(limit_scope or "").strip(),
        "workflow_strict": bool(workflow_strict),
        "alloc_version": str(alloc_version or "").strip(),
        "execution_id": str(execution_id or "").strip(),
        "fresh_fetch": bool(fresh_fetch),
    }


def apply_run_context_env(filename, context):
    os.environ["LOTTERY_WORKERS"] = str(context["workers"])
    os.environ["LOTTERY_STORAGE"] = str(context.get("storage_mode", "sqlite"))
    os.environ["LOTTERY_DB_PATH"] = str(context.get("db_path", DEFAULT_DB_PATH))
    os.environ["LOTTERY_TARGET_YM"] = str(context.get("target_ym", default_target_ym()))
    os.environ["LOTTERY_ALLOC_PHASE"] = str(context.get("alloc_phase", "all"))
    if context.get("workflow_strict"):
        os.environ["LOTTERY_WORKFLOW_STRICT"] = "1"
    else:
        os.environ.pop("LOTTERY_WORKFLOW_STRICT", None)
    if context.get("alloc_version"):
        os.environ["LOTTERY_ALLOC_VERSION"] = str(context["alloc_version"])
    else:
        os.environ.pop("LOTTERY_ALLOC_VERSION", None)
    if context.get("execution_id"):
        os.environ["LOTTERY_EXECUTION_ID"] = str(context["execution_id"])
    else:
        os.environ.pop("LOTTERY_EXECUTION_ID", None)
    if context.get("fresh_fetch"):
        os.environ["LOTTERY_FRESH_FETCH"] = "1"
    else:
        os.environ.pop("LOTTERY_FRESH_FETCH", None)
    if filename == "tools/アカウント期限確認.py":
        t_ids = context.get("target_user_ids") or []
        if t_ids:
            os.environ["LOTTERY_TARGET_USER_IDS"] = ",".join(t_ids)
        else:
            os.environ.pop("LOTTERY_TARGET_USER_IDS", None)
        l_scope = context.get("limit_scope", "")
        if l_scope:
            os.environ["LOTTERY_LIMIT_SCOPE"] = l_scope
        else:
            os.environ.pop("LOTTERY_LIMIT_SCOPE", None)
    else:
        os.environ.pop("LOTTERY_TARGET_USER_IDS", None)
        os.environ.pop("LOTTERY_LIMIT_SCOPE", None)
    if filename == "tools/当選確定.py":
        os.environ["LOTTERY_CONFIRM_WIN_MODE"] = str(context.get("confirm_win_mode", "capture"))
    else:
        os.environ.pop("LOTTERY_CONFIRM_WIN_MODE", None)

    if context["effective_output_range"]:
        os.environ["LOTTERY_SHEETS_OUTPUT_RANGE"] = str(context["effective_output_range"])
    else:
        os.environ.pop("LOTTERY_SHEETS_OUTPUT_RANGE", None)
    if context["effective_progress_title"]:
        os.environ["LOTTERY_PROGRESS_SHEET_TITLE"] = str(context["effective_progress_title"])
    else:
        os.environ.pop("LOTTERY_PROGRESS_SHEET_TITLE", None)
    if is_counts_tool(filename):
        os.environ["LOTTERY_COUNTS_MODE"] = str(context["counts_mode"])
    else:
        os.environ.pop("LOTTERY_COUNTS_MODE", None)


def build_run_summary(name, settings, context):
    lines = [
        f"ツール: {name}",
        f"同時実行数: {context['workers']}",
        f"対象月: {context.get('target_ym', '')}",
    ]
    if context.get("storage_mode", "sqlite") == "sqlite":
        lines.append(f"保存先: ローカルDB ({context.get('db_path', '')})")
        if name == "抽選申し込み":
            phase = context.get("alloc_phase", "all")
            lines.append(f"申込対象フェーズ: {ALLOC_PHASE_LABELS.get(phase, phase)}")
        if name == "当選確定":
            mode = context.get("confirm_win_mode", "capture")
            lines.append(f"実行モード: {CONFIRM_WIN_MODE_LABELS.get(mode, mode)}")
    else:
        lines.extend(
            [
                f"入力シートID: {settings.get('sheets_input_id', '')}",
                f"入力範囲: {settings.get('sheets_input_range', '')}",
                f"出力シートID: {settings.get('sheets_output_id', '')}",
                f"出力範囲: {context['effective_output_range']}",
                f"進捗シート名: {context['effective_progress_title']}",
            ]
        )
    if context.get("mode_label"):
        lines.append(f"申し込み数取得の更新範囲: {context['mode_label']}")
    return lines
