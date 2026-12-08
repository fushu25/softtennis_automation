import os

from tool_registry import upgrade_lottery_output_range

from .constants import (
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


def resolve_run_context(settings, filename, workers, counts_mode=None, running=False):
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

    mode_label = ""
    if is_counts_tool(filename):
        if counts_mode not in COUNTS_MODE_LABELS:
            return {
                "ok": False,
                "title": "更新範囲",
                "message": "申し込み数取得の更新範囲を選択してください。",
            }
        mode_label = COUNTS_MODE_LABELS[counts_mode]

    return {
        "ok": True,
        "workers": workers,
        "effective_output_range": effective_output_range,
        "effective_progress_title": effective_progress_title,
        "counts_mode": counts_mode if is_counts_tool(filename) else "",
        "mode_label": mode_label,
    }


def apply_run_context_env(filename, context):
    os.environ["LOTTERY_WORKERS"] = str(context["workers"])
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
        f"入力シートID: {settings.get('sheets_input_id', '')}",
        f"入力範囲: {settings.get('sheets_input_range', '')}",
        f"出力シートID: {settings.get('sheets_output_id', '')}",
        f"出力範囲: {context['effective_output_range']}",
        f"進捗シート名: {context['effective_progress_title']}",
    ]
    if context["mode_label"]:
        lines.append(f"申し込み数取得の更新範囲: {context['mode_label']}")
    return lines
