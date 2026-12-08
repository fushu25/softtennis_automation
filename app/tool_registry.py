import re


TOOL_REGISTRY = [
    {
        "name": "抽選申し込み",
        "filename": "tools/抽選申し込み.py",
        "tool_key": "apply",
        "description": "計画・割り振りに沿って抽選申込みを実行します。",
        "output_range": "抽選申し込み!A:F",
        "progress_title": "抽選申し込み_進捗",
        "output_header": ["会員番号", "希望番号", "結果", "申込内容", "メモ", "記録日時"],
        "default_workers": 1,
        "default_wait_timeout_sec": 30,
        "default_max_retries_per_user": 5,
    },
    {
        "name": "申し込み数取得",
        "filename": "tools/申込数取得.py",
        "tool_key": "counts",
        "description": "夕方・夜の各枠について、現在の申込数を取得します。",
        "requires_counts_mode": True,
    },
    {
        "name": "抽選当落",
        "filename": "tools/抽選当落.py",
        "tool_key": "elect",
        "description": "抽選結果を取得して当選枠を反映します。",
        "output_range": "抽選当落一覧!A:G",
        "progress_title": "抽選当落_進捗",
        "output_header": ["会員番号", "日付", "時間帯", "コート", "日付", "時間帯", "コート"],
        "default_workers": 10,
        "default_wait_timeout_sec": 10,
        "default_max_retries_per_user": 10,
    },
    {
        "name": "当選確定",
        "filename": "tools/当選確定.py",
        "tool_key": "confirm_win",
        "description": "当選画面のDOM採取、または検証済みセレクタでの予約確定を行います。",
        "output_range": "当選確定!A:F",
        "progress_title": "当選確定_進捗",
        "output_header": ["会員番号", "日付", "時間帯", "コート", "結果", "メモ"],
        "default_workers": 1,
        "default_wait_timeout_sec": 15,
        "default_max_retries_per_user": 3,
    },
    {
        "name": "予約確認",
        "filename": "tools/予約確認.py",
        "tool_key": "reserve",
        "description": "予約済みの枠を確認して一覧に書き出します。",
        "output_range": "予約確認!A:D",
        "progress_title": "予約確認_進捗",
        "output_header": ["会員番号", "日付", "時間帯", "コート"],
        "default_workers": 3,
        "default_wait_timeout_sec": 10,
        "default_max_retries_per_user": 5,
    },
    {
        "name": "アカウント期限確認",
        "filename": "tools/アカウント期限確認.py",
        "tool_key": "limit",
        "description": "各アカウントのペナルティと有効期限を確認します。",
        "output_range": "期限確認!A:C",
        "progress_title": "期限確認_進捗",
        "output_header": ["会員番号", "ペナルティ", "期限"],
        "default_workers": 3,
        "default_wait_timeout_sec": 10,
        "default_max_retries_per_user": 5,
    },
    {
        "name": "申し込み内容確認",
        "filename": "tools/申し込み内容確認.py",
        "tool_key": "applied_list",
        "description": "テニスの抽選申込み内容を最大2件取得して確認用に出力します。",
        "output_range": "申し込み確認!A:G",
        "progress_title": "申し込み確認_進捗",
        "output_header": ["会員番号", "コート1", "日付1", "時間帯1", "コート2", "日付2", "時間帯2"],
        "default_workers": 3,
        "default_wait_timeout_sec": 15,
        "default_max_retries_per_user": 5,
    },
]

TOOLS = [(tool["name"], tool["filename"]) for tool in TOOL_REGISTRY]


def upgrade_lottery_output_range(range_name):
    """抽選結果の旧5列範囲だけを6列へ拡張する。シート名・開始位置は維持。"""
    match = re.fullmatch(r"(.+!)(\$?[A-Za-z]+)(\$?\d*):(\$?)([A-Za-z]+)(\$?\d*)", range_name)
    if not match:
        return range_name
    title, start, start_row, end_dollar, end, end_row = match.groups()

    def column_number(letters):
        value = 0
        for letter in letters.lstrip("$").upper():
            value = value * 26 + ord(letter) - ord("A") + 1
        return value

    if column_number(end) - column_number(start) != 4:
        return range_name
    number = column_number(end) + 1
    letters = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return f"{title}{start}{start_row}:{end_dollar}{letters}{end_row}"


COUNTS_TOOL_FILE = next(
    tool["filename"] for tool in TOOL_REGISTRY if tool.get("requires_counts_mode")
)

TOOL_SHEET_DEFAULTS = {
    tool["filename"]: {
        "output_range": tool["output_range"],
        "progress_title": tool["progress_title"],
    }
    for tool in TOOL_REGISTRY
    if tool.get("output_range") and tool.get("progress_title")
}


def get_tool(filename):
    for tool in TOOL_REGISTRY:
        if tool["filename"] == filename:
            return tool
    return None


def require_tool(filename):
    tool = get_tool(filename)
    if not tool:
        raise KeyError(f"unknown tool: {filename}")
    return tool


def get_output_header(filename):
    return list(require_tool(filename).get("output_header", []))
