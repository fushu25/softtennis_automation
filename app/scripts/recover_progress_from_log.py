import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.lottery_apply_support import load_config, OUTPUT_HEADER
from core.lottery_progress import LotteryProgressTracker
from core.lottery_sheets import SheetsClient

PATTERN = re.compile(r"PROGRESS\s+\d+/\d+\s+(\d+)\s+第([12])希望\s+(DONE|SKIP|ERROR)")

STATUS_RANK = LotteryProgressTracker.STATUS_PRIORITY


def read_log_text(path: Path | None) -> list[str]:
    if path:
        return path.read_text(encoding="utf-8", errors="ignore").splitlines()
    return sys.stdin.read().splitlines()


def parse_progress(lines: list[str]) -> dict[tuple[str, int], str]:
    results: dict[tuple[str, int], str] = {}
    for line in lines:
        for match in PATTERN.finditer(line):
            user_id, pref, status = match.groups()
            key = (user_id, int(pref))
            if STATUS_RANK[status] >= STATUS_RANK.get(results.get(key), -1):
                results[key] = status
    return results


def main():
    log_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    lines = read_log_text(log_path)
    recovered = parse_progress(lines)
    if not recovered:
        print("PROGRESS行が見つかりませんでした。")
        return

    config = load_config()
    sheets = SheetsClient(config)
    output_id = config.sheets_output_id or config.sheets_input_id
    output_range = config.sheets_output_range
    # シート名は引用符ごと残し、既存行の位置は読み込んだ範囲の左上を基準にする。
    sheet_name, separator, cells = output_range.rpartition("!")
    if not separator:
        sheet_name, cells = output_range, "A:F"
    match = re.fullmatch(r"\$?([A-Za-z]+)(?:\$?(\d+))?(?::\$?([A-Za-z]+)(?:\$?\d+)?)?", cells)
    if not sheet_name or not match:
        raise ValueError(f"ログ復元の出力範囲を確認してください: {output_range}")
    first_col, first_row, last_col = match.groups()
    data_start = int(first_row or 1)

    sheets.ensure_output_header(OUTPUT_HEADER)
    existing_rows = sheets.read_values(output_id, output_range)

    existing_map: dict[tuple[str, int], tuple[int, str]] = {}
    for idx, row in enumerate(existing_rows, start=data_start):
        if len(row) < 3:
            continue
        user_id = str(row[0]).strip()
        try:
            pref_index = int(str(row[1]).strip())
        except ValueError:
            continue
        status = str(row[2]).strip()
        key = (user_id, pref_index)
        previous = existing_map.get(key)
        if previous is None or STATUS_RANK.get(status, -1) > STATUS_RANK.get(previous[1], -1):
            existing_map[key] = (idx, status)

    updates = 0
    appends = []
    skips = 0
    for (user_id, pref_index), status in sorted(recovered.items()):
        # PROGRESS行には確定日時がないため、記録日時は推測せず空欄。
        row = [user_id, str(pref_index), status, "", "ログ復元", ""]
        existing = existing_map.get((user_id, pref_index))
        if existing:
            row_idx, prev_status = existing
            if STATUS_RANK[status] <= STATUS_RANK.get(prev_status, -1):
                skips += 1
                continue
            range_a1 = f"{sheet_name}!{first_col}{row_idx}"
            if last_col:
                range_a1 += f":{last_col}{row_idx}"
            sheets.update_values(output_id, range_a1, [row])
            updates += 1
        else:
            appends.append(row)

    if appends:
        sheets.append_output_rows(appends)

    print(
        f"復元完了: recovered={len(recovered)} updated={updates} "
        f"appended={len(appends)} skipped={skips}"
    )


if __name__ == "__main__":
    main()
