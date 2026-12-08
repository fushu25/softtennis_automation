from __future__ import annotations

from datetime import date
from html import escape
from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parents[2]
OUTPUT_PDF = ROOT / "docs/handoff/assets/抽選ツール_引き継ぎ教科書.pdf"
DIAGRAM_DIR = ROOT / "docs/development/diagrams"
UPDATED = date.today().isoformat()

pdfmetrics.registerFont(UnicodeCIDFont("HeiseiKakuGo-W5"))
FONT = "HeiseiKakuGo-W5"

PAGE_W, PAGE_H = A4
MARGIN_X = 17 * mm
CONTENT_W = PAGE_W - MARGIN_X * 2

INK = colors.HexColor("#1f2937")
MUTED = colors.HexColor("#667085")
NAVY = colors.HexColor("#0f172a")
LINE = colors.HexColor("#d9e2ef")
SOFT = colors.HexColor("#f8fafc")
ACCENT = colors.HexColor("#2563eb")
ACCENT_SOFT = colors.HexColor("#eef2ff")
GREEN = colors.HexColor("#047857")
GREEN_SOFT = colors.HexColor("#ecfdf5")
AMBER = colors.HexColor("#b45309")
AMBER_SOFT = colors.HexColor("#fffbeb")
RED = colors.HexColor("#b42318")
RED_SOFT = colors.HexColor("#fff1f2")

styles = getSampleStyleSheet()
styles.add(
    ParagraphStyle(
        "JPTitle",
        fontName=FONT,
        fontSize=25,
        leading=31,
        textColor=NAVY,
        alignment=TA_CENTER,
        spaceAfter=8,
        wordWrap="CJK",
        splitLongWords=1,
    )
)
styles.add(
    ParagraphStyle(
        "JPSubtitle",
        fontName=FONT,
        fontSize=11.5,
        leading=17,
        textColor=MUTED,
        alignment=TA_CENTER,
        spaceAfter=10,
        wordWrap="CJK",
        splitLongWords=1,
    )
)
styles.add(
    ParagraphStyle(
        "Section",
        fontName=FONT,
        fontSize=16,
        leading=22,
        textColor=NAVY,
        spaceBefore=2,
        spaceAfter=9,
        wordWrap="CJK",
        splitLongWords=1,
    )
)
styles.add(
    ParagraphStyle(
        "Subsection",
        fontName=FONT,
        fontSize=11.4,
        leading=16,
        textColor=NAVY,
        spaceBefore=5,
        spaceAfter=5,
        wordWrap="CJK",
        splitLongWords=1,
    )
)
styles.add(
    ParagraphStyle(
        "BodyJP",
        fontName=FONT,
        fontSize=9.2,
        leading=13.3,
        textColor=INK,
        spaceAfter=4,
        wordWrap="CJK",
        splitLongWords=1,
    )
)
styles.add(
    ParagraphStyle(
        "SmallJP",
        fontName=FONT,
        fontSize=7.5,
        leading=10,
        textColor=MUTED,
        spaceAfter=2,
        wordWrap="CJK",
        splitLongWords=1,
    )
)
styles.add(
    ParagraphStyle(
        "CodeJP",
        fontName=FONT,
        fontSize=7.2,
        leading=9.8,
        textColor=NAVY,
        backColor=colors.HexColor("#f3f6fa"),
        borderColor=LINE,
        borderWidth=0.35,
        borderPadding=4,
        wordWrap="CJK",
        splitLongWords=1,
        spaceAfter=5,
    )
)
styles.add(
    ParagraphStyle(
        "Number",
        fontName=FONT,
        fontSize=10.5,
        leading=14,
        textColor=colors.white,
        alignment=TA_CENTER,
        wordWrap="CJK",
    )
)
styles.add(
    ParagraphStyle(
        "TableHead",
        fontName=FONT,
        fontSize=8.1,
        leading=10.8,
        textColor=colors.white,
        alignment=TA_CENTER,
        wordWrap="CJK",
        splitLongWords=1,
    )
)
styles.add(
    ParagraphStyle(
        "TableCell",
        fontName=FONT,
        fontSize=7.3,
        leading=9.8,
        textColor=INK,
        wordWrap="CJK",
        splitLongWords=1,
    )
)


def para(text: str, style: str = "BodyJP") -> Paragraph:
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), styles[style])


def h(text: str) -> Paragraph:
    return para(text, "Section")


def sh(text: str) -> Paragraph:
    return para(text, "Subsection")


def bullet_list(items: list[str]) -> Table:
    rows = [[para("-", "BodyJP"), para(item)] for item in items]
    tbl = Table(rows, colWidths=[6 * mm, CONTENT_W - 6 * mm], hAlign="LEFT")
    tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ]
        )
    )
    return tbl


def numbered(items: list[str]) -> Table:
    rows = [[para(str(i), "Number"), para(item)] for i, item in enumerate(items, 1)]
    tbl = Table(rows, colWidths=[8 * mm, CONTENT_W - 8 * mm], hAlign="LEFT")
    tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (0, -1), ACCENT),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEBELOW", (0, 0), (-1, -2), 0.35, LINE),
            ]
        )
    )
    return tbl


def data_table(rows: list[list[str]], widths: list[float] | None = None) -> Table:
    converted = []
    for row_idx, row in enumerate(rows):
        style = "TableHead" if row_idx == 0 else "TableCell"
        converted.append([para(cell, style) for cell in row])
    widths = widths or [CONTENT_W / len(rows[0])] * len(rows[0])
    tbl = Table(converted, colWidths=widths, hAlign="LEFT", repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT]),
                ("GRID", (0, 0), (-1, -1), 0.35, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tbl


def callout(title: str, body: str, kind: str = "info") -> Table:
    color_map = {
        "info": (ACCENT_SOFT, ACCENT),
        "ok": (GREEN_SOFT, GREEN),
        "warn": (AMBER_SOFT, AMBER),
        "danger": (RED_SOFT, RED),
    }
    bg, edge = color_map.get(kind, color_map["info"])
    title_style = ParagraphStyle(
        f"CalloutTitle-{kind}",
        parent=styles["Subsection"],
        textColor=edge,
        spaceBefore=0,
        spaceAfter=3,
    )
    body_style = ParagraphStyle(
        f"CalloutBody-{kind}",
        parent=styles["BodyJP"],
        fontSize=8.8,
        leading=12.6,
        spaceAfter=0,
    )
    cell = [Paragraph(escape(title), title_style), Paragraph(escape(body).replace("\n", "<br/>"), body_style)]
    tbl = Table([[cell]], colWidths=[CONTENT_W], hAlign="LEFT")
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg),
                ("BOX", (0, 0), (-1, -1), 0.8, edge),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return tbl


def diagram(filename: str, caption: str, max_height: float = 118 * mm) -> KeepTogether:
    path = DIAGRAM_DIR / filename
    with PILImage.open(path) as image:
        width, height = image.size
    scale = min(CONTENT_W / width, max_height / height)
    return KeepTogether(
        [
            Image(str(path), width=width * scale, height=height * scale),
            para(caption, "SmallJP"),
        ]
    )


def header_footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(LINE)
    canvas.setLineWidth(0.4)
    canvas.line(MARGIN_X, PAGE_H - 11 * mm, PAGE_W - MARGIN_X, PAGE_H - 11 * mm)
    canvas.line(MARGIN_X, 11 * mm, PAGE_W - MARGIN_X, 11 * mm)
    canvas.setFont(FONT, 7.2)
    canvas.setFillColor(MUTED)
    canvas.drawString(MARGIN_X, PAGE_H - 8 * mm, "抽選ツール 引き継ぎ教科書")
    canvas.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 8 * mm, f"更新日 {UPDATED}")
    canvas.drawString(MARGIN_X, 7 * mm, "認証情報は安全に管理し、サービスアカウントJSONはGitやメールに載せない")
    canvas.drawRightString(PAGE_W - MARGIN_X, 7 * mm, str(doc.page))
    canvas.restoreState()


def build_story() -> list:
    story: list = []

    story += [
        Spacer(1, 28 * mm),
        para("抽選ツール 引き継ぎ教科書", "JPTitle"),
        para("施設予約システム自動化の使い方・仕組み・保守手順を、知識がない人にも渡せる形でまとめた資料", "JPSubtitle"),
        Spacer(1, 8 * mm),
        callout(
            "このPDFの読み方",
            "最初に第1章から第4章を読むと、日常運用に必要な流れが分かります。エラーが起きたら第7章、PCや担当者を引き継ぐときは第8章、Windows配布は第11章、コードを直すときは第10章以降を見てください。",
        ),
        Spacer(1, 8 * mm),
        data_table(
            [
                ["項目", "内容"],
                ["対象システム", "都営施設予約サイト向け 抽選/確認/申込数取得ツール"],
                ["主な利用者", "ランチャーで実行する担当者、シートを管理する担当者、保守担当者"],
                ["最新版の主な反映", "混雑ページ再読み込み、ネットワーク接続断判定の見直し、データ通信エラーの未実行扱い、認証/権限の引き継ぎ手順"],
                ["関連資料", "README.md、docs/README.md、docs/operations/TROUBLESHOOTING.md、docs/operations/SHEETS_FORMAT.md、docs/development/MODULE_STRUCTURE.md、docs/handoff/HANDOFF.md"],
                ["更新日", UPDATED],
            ],
            [36 * mm, CONTENT_W - 36 * mm],
        ),
        Spacer(1, 8 * mm),
        bullet_list(
            [
                "普段の運用だけなら、Google Sheetsを準備してランチャーから対象ツールを実行します。",
                "途中で落ちても、進捗シートと記録シートを使ってDONE/SKIP済みを飛ばせます。",
                "サービスアカウントJSONとスプレッドシート共有設定が、このシステムの認証の要です。",
                "macOSは artifacts/dist/抽選ツール.app、Windowsは artifacts/dist/抽選ツール/抽選ツール.exe を起動します。",
            ]
        ),
        PageBreak(),
    ]

    story += [
        h("目次"),
        data_table(
            [
                ["章", "読むタイミング"],
                ["1. 全体像", "最初にシステムの目的と流れを掴む"],
                ["2. 日常運用の手順", "月初/抽選期間/確認作業の流れを実行する"],
                ["3. ランチャーの使い方", "ツール選択、同時実行数、停止、ログを見る"],
                ["4. シートの準備", "入力、出力、申込数取得用シートを整える"],
                ["5. 各ツールの役割", "どのツールが何を読み、どこへ書くか確認する"],
                ["6. 進捗と再開", "途中停止、PC停止、再実行時の扱いを理解する"],
                ["7. エラー対応", "混雑、通信エラー、接続断、取得不可に対応する"],
                ["8. 認証情報・権限の深掘り", "他人や新PCへ引き継ぐ前に必ず読む"],
                ["9. フォルダ構成", "どこに何があるかを確認する"],
                ["10. モジュール構成", "コードを直すときの入口を把握する"],
                ["11. ビルドと配布", "修正をアプリへ反映する"],
                ["12. 引き継ぎチェックリスト", "渡す前の最終確認を行う"],
            ],
            [48 * mm, CONTENT_W - 48 * mm],
        ),
        Spacer(1, 6 * mm),
        callout(
            "迷ったときの順番",
            "設定チェック、実行ログ、ログフォルダ、診断レポートの順に見ます。シート形式の問題なら docs/operations/SHEETS_FORMAT.md、コード構成なら docs/development/MODULE_STRUCTURE.md が詳しいです。",
            "ok",
        ),
        PageBreak(),
    ]

    story += [
        h("1. 全体像"),
        sh("このシステムがしていること"),
        bullet_list(
            [
                "Google Sheetsに置いた会員番号や希望条件を読み取ります。",
                "SeleniumとChromeで施設予約サイトを操作します。",
                "結果をGoogle Sheetsの出力シートへ書き込みます。",
                "処理中は進捗シートへ記録し、途中停止後の再実行で完了済みを飛ばします。",
            ]
        ),
        Spacer(1, 4 * mm),
        data_table(
            [
                ["順番", "やること", "見ればよい場所"],
                ["1", "Google Sheetsへ入力を用意する", "出力一部!A:K、申込数取得は申し込み数用"],
                ["2", "ランチャーでツールを選ぶ", "抽選申し込み、予約確認、申込数取得など"],
                ["3", "ランチャーが子プロセスでツールを起動する", "app/launcher.py --run-tool tools/xxx.py"],
                ["4", "ツールがサイト操作とSheets書き込みを行う", "app/tools/ と app/core/"],
                ["5", "ログ、進捗、出力シートで結果を確認する", "ログ欄、logsフォルダ、各出力シート"],
            ],
            [16 * mm, 92 * mm, CONTENT_W - 108 * mm],
        ),
        Spacer(1, 6 * mm),
        callout(
            "大事な考え方",
            "ランチャーは操作画面です。実際の業務処理は app/tools/ の各ツールで行い、共通処理は app/core/ に置いています。ツール一覧、出力範囲、進捗シート名は app/tool_registry.py が単一情報源です。",
        ),
        PageBreak(),
    ]

    story += [
        h("2. 日常運用の手順"),
        sh("基本の流れ"),
        numbered(
            [
                "入力元の月別データを整え、実行対象だけを 出力一部!A:K に値貼り付けします。",
                "ランチャーを起動し、設定チェックを実行します。",
                "目的のツールを選び、同時実行数を確認します。混雑時は1か2に下げます。",
                "実行ログを見ながら完了を待ちます。途中で止める場合は停止、それでも残る場合は強制停止を使います。",
                "出力シートと進捗シートを確認し、必要なら再実行します。DONE/SKIP済みは自動で飛ばされます。",
            ]
        ),
        Spacer(1, 4 * mm),
        sh("月次作業の目安"),
        data_table(
            [
                ["タイミング", "作業", "注意点"],
                ["抽選申込前", "出力一部!A:K を準備し、抽選申し込みを実行", "入力不足はERROR扱い。希望1/2の列を確認"],
                ["抽選結果後", "抽選当落、予約確認、申し込み内容確認を実行", "A列の会員番号だけ使うツールが多い"],
                ["空き状況確認", "申込数取得を実行", "申し込み数用のJ3/J4、A列日付、更新範囲を確認"],
                ["保守時", "設定チェック、ログ確認、必要なら診断レポート", "認証JSONとシート共有を先に疑う"],
            ],
            [30 * mm, 73 * mm, CONTENT_W - 103 * mm],
        ),
        Spacer(1, 5 * mm),
        callout(
            "混雑時の運用",
            "施設予約サイトが混んでいる時間は、同時実行数を下げるほど安定します。抽選申し込みは既定で1、確認系は3前後が目安です。ERR_CONNECTION_TIMED_OUT などは通常の再試行扱いになっています。",
            "warn",
        ),
        PageBreak(),
    ]

    story += [
        h("3. ランチャーの使い方"),
        sh("画面で見る場所"),
        data_table(
            [
                ["場所", "見る内容"],
                ["ツール選択", "抽選申し込み、申込数取得、抽選当落、予約確認、期限確認、申し込み内容確認"],
                ["実行設定", "同時実行数、申込数取得の更新範囲、出力先/進捗シート名"],
                ["設定チェック", "認証JSON、入力/出力シートID、範囲形式、Google API接続"],
                ["実行ログ", "サイト混雑、再試行、進捗、接続断、書き込み結果"],
                ["停止/強制停止", "通常停止は停止ファイルで通知。強制停止は子プロセスを終了"],
            ],
            [38 * mm, CONTENT_W - 38 * mm],
        ),
        Spacer(1, 5 * mm),
        sh("設定ファイルの保存先"),
        para(
            "設定: ~/Documents/抽選申込ツール/launcher_settings.json\n"
            "バックアップ: ~/Documents/抽選申込ツール/launcher_settings.backup.json\n"
            "ログ: ~/Documents/抽選申込ツール/logs/\n"
            "診断: ~/Documents/抽選申込ツール/diagnostics/",
            "CodeJP",
        ),
        callout(
            "設定ファイルが壊れた場合",
            "launcher_settings.json が読めない場合は、launcher_settings.backup.json から復旧します。復旧した場合はランチャーに通知が出るので、設定内容を確認してください。",
            "ok",
        ),
        PageBreak(),
    ]

    story += [
        h("4. シートの準備"),
        sh("抽選系の共通入力: 出力一部!A:K"),
        data_table(
            [
                ["列", "内容"],
                ["A", "会員番号"],
                ["B-D", "第1希望 週オフセット / 週内列 / 時間帯行"],
                ["E-F", "第1希望 公園 bname / 施設 iname"],
                ["G-I", "第2希望 週オフセット / 週内列 / 時間帯行"],
                ["J-K", "第2希望 公園 bname / 施設 iname"],
            ],
            [22 * mm, CONTENT_W - 22 * mm],
        ),
        Spacer(1, 4 * mm),
        sh("出力先と進捗シート"),
        data_table(
            [
                ["ツール", "出力範囲", "進捗シート"],
                ["抽選申し込み", "抽選申し込み!A:E", "抽選申し込み_進捗"],
                ["抽選当落", "抽選当落一覧!A:G", "抽選当落_進捗"],
                ["予約確認", "予約確認!A:D", "予約確認_進捗"],
                ["申し込み内容確認", "申し込み確認!A:G", "申し込み確認_進捗"],
                ["アカウント期限確認", "期限確認!A:C", "期限確認_進捗"],
            ],
            [40 * mm, 55 * mm, CONTENT_W - 95 * mm],
        ),
        Spacer(1, 4 * mm),
        callout(
            "範囲の書き方",
            "A1範囲は「シート名!A:E」の形です。「抽選申し込み!A;E」のようにセミコロンを使うと Google 側で Unable to parse range になります。基本はコロンを使ってください。",
            "warn",
        ),
        PageBreak(),
    ]

    story += [
        h("5. 各ツールの役割"),
        data_table(
            [
                ["ツール", "読み取り", "書き込み", "完了の見方"],
                ["抽選申し込み", "出力一部!A:K", "抽選申し込み!A:E / 進捗", "DONE/SKIP/ERROR。データ通信エラーは未実行扱い"],
                ["抽選当落", "出力一部!A:K のA列", "抽選当落一覧!A:G / 進捗", "当選枠を日付/時間帯/コートで出力"],
                ["予約確認", "出力一部!A:K のA列", "予約確認!A:D / 進捗", "予約済み枠を一覧出力"],
                ["申し込み内容確認", "出力一部!A:K のA列", "申し込み確認!A:G / 進捗", "現在の申込内容を一覧出力"],
                ["アカウント期限確認", "出力一部!A:K のA列", "期限確認!A:C / 進捗", "ペナルティ/期限を出力"],
                ["申込数取得", "申し込み数用 J3/J4 とA列日付", "申し込み数用 D:G", "通信エラー継続時は取得不可を書かない"],
            ],
            [30 * mm, 52 * mm, 54 * mm, CONTENT_W - 136 * mm],
        ),
        Spacer(1, 5 * mm),
        sh("申込数取得の入力"),
        bullet_list(
            [
                "J3 に会員番号、J4 にパスワードを入れます。",
                "A列に対象日付を入れます。6/9、2026/6/9、6月9日、全角数字に対応しています。",
                "A列の「夜の最終調整」が夜ブロック開始位置の目印です。",
                "実行時に夕方のみ、夜のみ、両方を選べます。",
            ]
        ),
        PageBreak(),
    ]

    story += [
        h("6. 進捗と再開"),
        sh("進捗シートの考え方"),
        bullet_list(
            [
                "各ツールは処理中に進捗シートへ結果を追記します。",
                "最終出力前に止まっても、再実行時に進捗シートから記録シートへ復元します。",
                "DONE と SKIP は再実行時にスキップされます。",
                "ERROR は記録に残りますが、再実行時はもう一度処理対象になります。",
                "進捗シートは復旧用なので、通常は直接編集しません。",
            ]
        ),
        Spacer(1, 4 * mm),
        data_table(
            [
                ["状態", "意味", "再実行時"],
                ["DONE", "正常に完了", "スキップ"],
                ["SKIP", "ログイン不可、一時停止期間中など処理しない判断", "スキップ"],
                ["ERROR", "入力不足、確認不一致、再試行上限など", "再実行対象"],
                ["未記録", "途中停止、通信一時エラー、まだ処理前", "再実行対象"],
            ],
            [28 * mm, 90 * mm, CONTENT_W - 118 * mm],
        ),
        Spacer(1, 5 * mm),
        callout(
            "PCが落ちた場合",
            "次にランチャーから同じツールを再実行します。進捗シートにあるDONE/SKIPは復元され、未完了分だけ処理されます。ただし、進捗シートと記録シートを手で消した場合は復元できません。",
        ),
        PageBreak(),
    ]

    story += [
        h("7. エラー対応"),
        sh("混雑ページ"),
        para(
            "施設予約システムからのお知らせ\n"
            "現在、ご指定のページはアクセスできません。\n"
            "しばらく経ってから、アクセスしてください。",
            "CodeJP",
        ),
        bullet_list(
            [
                "トップページ取得時に検知すると自動で再読み込みします。",
                "既定では最大180回、待機1秒から最大5秒程度までで再試行します。",
                "ログに「サイト混雑ページを検出」が出ます。長時間続く場合は同時実行数を1か2に下げます。",
            ]
        ),
        Spacer(1, 4 * mm),
        sh("データ通信エラー"),
        para(
            "データ通信を正しく行うことができませんでした。\n"
            "時間をあけ再度操作を行って下さい。",
            "CodeJP",
        ),
        callout(
            "最新版の扱い",
            "この文言は予約サイト側の一時エラーとして扱います。ログイン不可、SKIP、DONE、ERRORとして進捗シートへ記録せず、未実行扱いにします。申込数取得では、このエラーが続いた場合に「取得不可」を書き込まず終了します。",
            "ok",
        ),
        Spacer(1, 4 * mm),
        sh("ネットワーク接続断"),
        data_table(
            [
                ["分類", "例", "現在の扱い"],
                ["全ワーカー停止", "ERR_INTERNET_DISCONNECTED、ERR_NETWORK_CHANGED、ERR_NAME_NOT_RESOLVED、network is unreachable、no route to host", "PC/回線側の接続断として停止。復旧後に再実行"],
                ["通常再試行", "ERR_CONNECTION_TIMED_OUT、ERR_CONNECTION_RESET、ERR_CONNECTION_CLOSED、Max retries exceeded with url", "サイト側混雑や一時遅延の可能性が高いため停止しない"],
            ],
            [32 * mm, 82 * mm, CONTENT_W - 114 * mm],
        ),
        PageBreak(),
    ]

    story += [
        h("8. 認証情報・権限の深掘り"),
        callout(
            "ここが引き継ぎの最重要点",
            "このシステムは「アプリを動かすPC」「サービスアカウントJSON」「Google Sheetsの共有権限」の3つが揃って初めて動きます。コードが正しくても、どれか1つが欠けると設定チェックやシート書き込みで失敗します。",
            "danger",
        ),
        sh("1. サービスアカウントJSONとは"),
        bullet_list(
            [
                "Google Sheets APIに接続するための鍵ファイルです。人間のGoogleログインではなく、機械用アカウントとしてSheetsを操作します。",
                "既定の保存先は ~/Documents/抽選申込ツール/ のJSONファイルです。",
                "ランチャー設定の「サービスアカウントJSON」に別パスを入れることもできます。",
                "JSON内の client_email が、Google Sheetsで共有すべきメールアドレスです。",
            ]
        ),
        sh("2. Sheets側で必要な共有"),
        data_table(
            [
                ["対象", "必要な共有", "理由"],
                ["入力スプレッドシート", "client_email に閲覧以上。通常は編集者でも可", "出力一部!A:K や申し込み数用を読むため"],
                ["出力スプレッドシート", "client_email に編集者", "出力行の追記、進捗シート作成、ヘッダ作成を行うため"],
                ["入力と出力が同じ場合", "その1つのスプレッドシートを編集者共有", "読み取りと書き込みの両方に使うため"],
                ["別ブックへ出力する場合", "入力側と出力側の両方を共有", "片方だけ共有しても設定チェックや書き込みで失敗する"],
            ],
            [38 * mm, 68 * mm, CONTENT_W - 106 * mm],
        ),
        sh("3. 設定チェックが見ていること"),
        bullet_list(
            [
                "JSONファイルのパスが空でないか、実ファイルが存在するか。",
                "入力シートID、出力シートID、入力範囲、出力範囲が入っているか。",
                "範囲が「シート名!A:E」のようなA1形式に見えるか。",
                "入力範囲を読み取れるか。",
                "出力スプレッドシートID自体へアクセスできるか。",
            ]
        ),
        callout(
            "設定チェックの限界",
            "設定チェックは出力タブの作成や実際の書き込みまでは保証しません。引き継ぎ時は、少数行で予約確認などを実行し、出力シートと進捗シートが作成/更新されることまで確認してください。",
            "warn",
        ),
        PageBreak(),
    ]

    story += [
        h("8. 認証情報・権限の深掘り 続き"),
        sh("4. 新しいPCへ渡すとき"),
        numbered(
            [
                "アプリ本体を渡します。macOSなら artifacts/dist/抽選ツール.app、Windowsなら artifacts/dist/抽選ツール/抽選ツール.exe が通常起動用です。",
                "サービスアカウントJSONを安全な方法で渡し、PC内の分かる場所に置きます。",
                "ランチャー設定でJSONパス、入力シートID、出力シートID、入力範囲、出力範囲を確認します。",
                "JSON内の client_email が、入力/出力スプレッドシートに共有されていることを確認します。",
                "設定チェックを実行します。",
                "少数行で予約確認などを実行し、書き込みまで確認します。",
            ]
        ),
        Spacer(1, 4 * mm),
        sh("5. 漏えい・紛失・権限変更時の対応"),
        data_table(
            [
                ["事象", "対応"],
                ["JSONが漏えいした疑い", "Google Cloud側で該当キーを無効化/削除し、新しいキーを発行。ランチャー設定のJSONパスを差し替える"],
                ["JSONを紛失した", "管理者が新しいサービスアカウントキーを発行し、同じスプレッドシートへ共有し直す"],
                ["担当者が変わる", "人間のGoogleアカウント権限だけでなく、サービスアカウントの共有が残っているか確認する"],
                ["スプレッドシートをコピーした", "コピー先にも client_email を編集者共有し、ランチャーの入力/出力IDをコピー先へ変える"],
                ["シート名を変えた", "ランチャー設定と app/tool_registry.py / docs/operations/SHEETS_FORMAT.md の範囲を合わせる"],
            ],
            [48 * mm, CONTENT_W - 48 * mm],
        ),
        Spacer(1, 4 * mm),
        sh("6. 権限まわりの切り分け"),
        data_table(
            [
                ["症状", "まず疑うこと"],
                ["サービスアカウントJSONが見つかりません", "PC内のJSONパスが違う。ランチャー設定でパスを直す"],
                ["Google Sheets APIエラー 403", "client_email がスプレッドシートに共有されていない、または編集者ではない"],
                ["Google Sheets APIエラー 404", "スプレッドシートIDが違う、または共有されていない"],
                ["Unable to parse range", "範囲表記が違う。例: A;E ではなく A:E"],
                ["読み取りはできるが書き込みできない", "出力側の共有権限が閲覧者、または出力IDだけ別で共有漏れ"],
            ],
            [58 * mm, CONTENT_W - 58 * mm],
        ),
        PageBreak(),
    ]

    story += [
        h("8. 認証情報・権限の深掘り 続き"),
        sh("7. 使用するシートだけ変える場合"),
        bullet_list(
            [
                "JSONを取り直す必要はありません。今のJSON内 client_email を新しいスプレッドシートに編集者共有します。",
                "入力スプレッドシートと出力スプレッドシートが別なら、両方を同じ client_email に共有します。",
                "ランチャー設定で入力シートID、入力範囲、出力シートID、出力範囲を新しいシートに合わせます。",
                "設定チェック後、少数行で予約確認などを実行し、出力シートと進捗シートが更新されることを確認します。",
            ]
        ),
        Spacer(1, 4 * mm),
        sh("8. Google Cloudアカウントやサービスアカウントを変える場合"),
        numbered(
            [
                "新しい管理者のGoogleアカウントでGoogle Cloudへ入ります。",
                "既存プロジェクトを使うか、新しいGoogle Cloudプロジェクトを作ります。",
                "Google Sheets APIを有効化します。",
                "サービスアカウントを作成します。",
                "サービスアカウントキーをJSON形式で作成し、ダウンロードします。",
                "JSON内の client_email を確認します。",
                "入力/出力スプレッドシートを client_email に編集者共有します。",
                "ランチャー設定でJSONパス、入力ID、出力ID、範囲を差し替えます。",
                "設定チェックを実行します。",
                "少数行で実行し、Google Sheetsへの書き込みまで確認します。",
            ]
        ),
        Spacer(1, 4 * mm),
        callout(
            "間違えやすい点",
            "施設予約サイトの会員番号/パスワードと、Google Sheets API用のサービスアカウントJSONは別物です。JSONを変えても予約サイトの会員情報は変わりません。会員情報はGoogle Sheets側の入力データを変えます。",
            "warn",
        ),
        Spacer(1, 4 * mm),
        data_table(
            [
                ["作業", "忘れやすい確認"],
                ["JSON再発行", "JSONキーは後から同じものを再ダウンロードできないため、安全な場所へ保管する"],
                ["Sheets共有", "client_email を編集者共有する。人間のGoogleアカウントだけ共有してもアプリは動かない"],
                ["古いJSON廃止", "Google Cloud側で古いキーを無効化/削除し、Sheets共有から古い client_email を外す"],
                ["引き継ぎ記録", "Google Cloudプロジェクト、サービスアカウント名、client_email、対象シートIDを残す"],
            ],
            [40 * mm, CONTENT_W - 40 * mm],
        ),
        Spacer(1, 4 * mm),
        para(
            "公式資料: Google Workspace API有効化、サービスアカウント作成、サービスアカウントキー作成/削除、Google Drive/Sheets共有は、READMEまたはdocs/handoff/HANDOFF.mdのリンクを参照してください。",
            "SmallJP",
        ),
        PageBreak(),
    ]

    story += [
        h("9. フォルダ構成"),
        data_table(
            [
                ["場所", "役割"],
                ["README.md", "利用者向けの入口。起動、設定、基本操作"],
                ["app/launcher.py", "ランチャー入口。--run-tool と画面起動の切り替え"],
                ["app/launcher_web/", "WebView版UI。HTML/CSS/JavaScript"],
                ["app/launcher_core/", "設定、診断、実行前チェック、実行制御、停止、ツール起動"],
                ["app/tools/", "抽選申し込み、申込数取得、確認系など業務処理本体"],
                ["app/core/", "Selenium共通、Sheets I/O、進捗管理、共通実行処理"],
                ["app/scripts/", "検査、ログ復元など保守用スクリプト"],
                ["docs/", "目的別ドキュメント。入口は docs/README.md"],
                ["packaging/", "PyInstallerのビルド設定"],
                ["artifacts/dist/", "配布版アプリの出力先"],
            ],
            [42 * mm, CONTENT_W - 42 * mm],
        ),
        Spacer(1, 5 * mm),
        callout(
            "整理ルール",
            "ランチャー支援処理は app/launcher_core/、ツール固有処理は app/tools/、複数ツールで使う処理は app/core/ に寄せます。tools から launcher_core へ依存させないのが基本です。",
        ),
        PageBreak(),
    ]

    story += [
        h("10. モジュール構成"),
        sh("全体の依存関係"),
        diagram("module_overview.png", "図1: ランチャー、UI、launcher_core、tools、core、Google Sheets API、Selenium/Chrome の主要な関係。"),
        PageBreak(),
        h("10. モジュール構成 続き"),
        sh("実行フロー"),
        diagram("execution_flow.png", "図2: 利用者がツールを選んでから、子プロセス、業務ツール、Google Sheets、施設予約サイトへ処理が流れる順番。"),
        PageBreak(),
        h("10. モジュール構成 続き"),
        sh("tools と core の関係"),
        diagram("tools_core.png", "図3: 各業務ツールが app/core の共通処理を使う関係。共通化するときはここを見て置き場所を決める。"),
        Spacer(1, 5 * mm),
        data_table(
            [
                ["変更したいこと", "見る場所"],
                ["UIの見た目", "app/launcher_web/style.css"],
                ["UIの表示要素", "app/launcher_web/index.html"],
                ["UIの操作ロジック", "app/launcher_web/app.js"],
                ["設定チェックや実行前確認", "app/launcher_core/run_context.py / settings_store.py"],
                ["停止、強制停止、進捗表示", "app/launcher_core/run_controller.py"],
                ["ツール名、出力範囲、進捗名", "app/tool_registry.py"],
                ["Selenium共通処理、混雑、通信エラー", "app/core/lottery_common.py"],
                ["Google Sheets読み書き", "app/core/lottery_sheets.py"],
                ["個別業務の動作", "app/tools/*.py"],
            ],
            [58 * mm, CONTENT_W - 58 * mm],
        ),
        PageBreak(),
    ]

    story += [
        h("11. ビルドと配布"),
        sh("修正後の最低限チェック"),
        para("python3 app/scripts/check_project.py", "CodeJP"),
        bullet_list(
            [
                "構文チェック、主要import、--run-tool の最低限動作、Web UI資産、古い説明文、ルート構成を確認します。",
                "コードを直しただけでは配布版アプリには反映されません。macOS版もWindows版も再ビルドが必要です。",
            ]
        ),
        Spacer(1, 4 * mm),
        sh("macOSビルド"),
        para("python3 -m PyInstaller -y --distpath artifacts/dist --workpath artifacts/build packaging/抽選ツール.spec", "CodeJP"),
        sh("macOSビルド後確認"),
        para(
            "artifacts/dist/抽選ツール.app/Contents/MacOS/抽選ツール --run-tool tools/存在しない.py\n"
            "期待: 「ファイルが見つかりません」と表示され、終了コード2",
            "CodeJP",
        ),
        Spacer(1, 4 * mm),
        sh("Windowsビルド"),
        para(
            "powershell -ExecutionPolicy Bypass -File packaging/build_windows.ps1\n"
            "出力: artifacts/dist/抽選ツール/抽選ツール.exe",
            "CodeJP",
        ),
        sh("Windowsビルド後確認"),
        para(
            "./artifacts/dist/抽選ツール/抽選ツール.exe --run-tool tools/存在しない.py\n"
            "期待: ランチャー画面は出ず、「ファイルが見つかりません」と表示され、終了コード2",
            "CodeJP",
        ),
        Spacer(1, 4 * mm),
        data_table(
            [
                ["確認", "Windowsで見ること"],
                ["通常起動", "./artifacts/dist/抽選ツール/抽選ツール.exe でランチャーが開く"],
                ["Chrome", "Google Chromeが入っている"],
                ["認証", "サービスアカウントJSONのパスを設定できる"],
                ["Sheets", "設定チェックが成功する"],
                ["実行", "少数行で予約確認などを実行し、出力シートと進捗シートが更新される"],
            ],
            [34 * mm, CONTENT_W - 34 * mm],
        ),
        Spacer(1, 4 * mm),
        callout(
            "配布前の注意",
            "配布に使うのは macOSなら artifacts/dist/抽選ツール.app、Windowsなら artifacts/dist/抽選ツール/抽選ツール.exe です。Windows版はWindows実機またはWindows VMで最終確認してください。",
            "warn",
        ),
        PageBreak(),
    ]

    story += [
        h("12. 引き継ぎチェックリスト"),
        sh("他人に渡す前に確認すること"),
        data_table(
            [
                ["確認", "OK欄"],
                ["README.md とこのPDFの場所を伝えた", "□"],
                ["配布版アプリが最新ビルドである（macOS: 抽選ツール.app / Windows: 抽選ツール.exe）", "□"],
                ["Windowsへ渡す場合、Windows上で .exe の --run-tool 確認が通った", "□"],
                ["Windowsへ渡す場合、Google Chromeが入っていることを確認した", "□"],
                ["サービスアカウントJSONを安全な方法で渡した", "□"],
                ["JSON内 client_email を入力/出力スプレッドシートへ編集者共有した", "□"],
                ["ランチャー設定のJSONパス、入力ID、出力ID、範囲を確認した", "□"],
                ["設定チェックが成功した", "□"],
                ["少数行で予約確認などを実行し、出力と進捗シートへの書き込みを確認した", "□"],
                ["申込数取得を使う場合、申し込み数用のJ3/J4とA列日付を確認した", "□"],
                ["混雑ページ、データ通信エラー、接続断時の再実行方針を説明した", "□"],
                ["Google Cloud/サービスアカウント管理者、スプレッドシート所有者、PC管理者を決めた", "□"],
            ],
            [CONTENT_W - 20 * mm, 20 * mm],
        ),
        Spacer(1, 5 * mm),
        sh("困ったときの参照先"),
        data_table(
            [
                ["困りごと", "見る資料"],
                ["シートの列や範囲が分からない", "docs/operations/SHEETS_FORMAT.md"],
                ["エラーが出た", "docs/operations/TROUBLESHOOTING.md"],
                ["フォルダやファイルの役割が分からない", "docs/development/README_FILES.md / docs/development/PROJECT_STRUCTURE.md"],
                ["モジュール構成を見たい", "docs/development/MODULE_STRUCTURE.md"],
                ["配布版へ反映したい", "docs/development/BUILD.md"],
                ["保守担当者向けの全体像", "docs/handoff/HANDOFF.md"],
            ],
            [62 * mm, CONTENT_W - 62 * mm],
        ),
        PageBreak(),
        h("付録. 主要設定値クイックリファレンス"),
        data_table(
            [
                ["設定", "既定値/意味"],
                ["設定フォルダ", "~/Documents/抽選申込ツール"],
                ["設定ファイル", "launcher_settings.json"],
                ["設定バックアップ", "launcher_settings.backup.json"],
                ["ログフォルダ", "~/Documents/抽選申込ツール/logs/"],
                ["サービスアカウントJSON", "~/Documents/抽選申込ツール/lateral-imagery-484213-u2-1573d1fece7c.json"],
                ["入力範囲", "出力一部!A:K"],
                ["抽選申し込み出力", "抽選申し込み!A:E"],
                ["予約確認出力", "予約確認!A:D"],
                ["申込数取得入力/出力", "申し込み数用 の J3/J4、A列、D:G"],
                ["混雑ページ再読み込み", "LOTTERY_CONGESTION_RETRY_ATTEMPTS / LOTTERY_CONGESTION_RETRY_WAIT_SEC"],
                ["同時実行数", "LOTTERY_WORKERS。ランチャーから選択"],
            ],
            [50 * mm, CONTENT_W - 50 * mm],
        ),
        Spacer(1, 5 * mm),
        callout(
            "このPDFでカバーしきれない場合",
            "実際のログに出ている文言を docs/operations/TROUBLESHOOTING.md で探し、それでも分からなければ app/core/lottery_common.py、app/core/tool_runtime.py、対象の app/tools/*.py の順に追ってください。",
        ),
    ]
    return story


def main() -> None:
    OUTPUT_PDF.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(OUTPUT_PDF),
        pagesize=A4,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=21 * mm,
        bottomMargin=19 * mm,
        title="抽選ツール 引き継ぎ教科書",
        author="Codex",
        subject="施設予約システム自動化 引き継ぎ資料",
    )
    doc.build(build_story(), onFirstPage=header_footer, onLaterPages=header_footer)
    print(OUTPUT_PDF)
    print(f"{OUTPUT_PDF.stat().st_size} bytes")


if __name__ == "__main__":
    main()
