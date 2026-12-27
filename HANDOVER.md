# 抽選ツールを自宅PCで開発するための引き継ぎ

対象は [softtennis_automation](https://github.com/fushu25/softtennis_automation) の `main`、アプリ v2.0.7。移行時の機能確認は `10a8555` を基準にした。この文書を追加したコミットでは、文書名を許可する構成チェックだけを変更した。

**開発だけなら、GitHubから取得したコードとデモで始められる。** 実名簿、鍵、本番DBを持ち込む必要はない。運用も移す場合だけ、後半の「運用データの切り替え」を行う。

## 初回セットアップ

Git、Python 3.13（開発機は 3.13.1）、SQLite と Tkinter を含む Python 環境を用意する。配布用の [GitHub Actions](.github/workflows/release.yml) は macOS と Windows の Python 3.12 を使う。pywebview の表示には macOS の WebKit または Windows の WebView2 Runtime、サイト操作には Google Chrome を使う。OS SDK のバージョン指定や Node.js のビルド工程はない。

新しい作業フォルダの親で以下を実行する。以降はリポジトリ直下で作業する。直下の構成チェックに通るよう、仮想環境はリポジトリの外に作る。

```sh
git clone --branch main https://github.com/fushu25/softtennis_automation.git Codes
cd Codes
git status -sb
git log -1 --oneline
```

**macOS**（zsh または bash）

```sh
python3.13 -m venv "$HOME/.venvs/court-dev"
source "$HOME/.venvs/court-dev/bin/activate"
```

**Windows**（PowerShell）

```powershell
py -3.13 -m venv "$HOME\.venvs\court-dev"
& "$HOME\.venvs\court-dev\Scripts\Activate.ps1"
$env:PYTHONUTF8 = "1"
```

**両OS共通**　有効化した仮想環境で実行する。

```sh
python -m pip install --upgrade pip
python -m pip install pyinstaller pywebview selenium beautifulsoup4 google-api-python-client google-auth
python -c "import tkinter, sqlite3, webview, selenium, bs4, googleapiclient, google.auth"
python app/scripts/check_project.py
python app/launcher.py --demo
```

「仮データ検証」の表示を確認する。ブラウザで試す場合は `python app/launcher.py --demo-web --no-open --port 8765` を実行し、[ローカル画面](http://127.0.0.1:8765) を開く。終了は Ctrl+C。デモ用の保存先は `~/Documents/抽選申込ツール/demo_sandbox/`。初期化するときだけデモ起動に `--demo-reset` を加える。

依存関係の固定ファイルはない。移行元で動作した版は PyInstaller 6.18.0、pywebview 6.1、Selenium 4.28.0、Beautiful Soup 4.13.4、google-api-python-client 2.187.0、google-auth 2.47.0。環境差を調べる際の比較用。

## 何ができるか、なぜこの設計か

都立公園のテニスコート抽選について、名簿の整備から必要面数の計画、申込み、当落、確保できた面数の確認までを一つのデスクトップアプリで追う。通年の名簿と月次①〜⑪の画面・保存・照合処理がある。**全工程を無人で完了できる段階ではない。** 特に⑦の取消と⑩の確定に注意する。

| 工程 | 今回までに決めたことと理由 | 主な実装（app/core/） |
| --- | --- | --- |
| 名簿・① | 通年の固定タブに氏名・会員番号・期限・ペナルティ・紹介者を持つ。月初に全員を確認し、成功した分だけ反映する。古い情報で票数を見積もらないため。更新依頼は14日前から紹介者へ手動で行う。担当者欄や依頼文生成は不要。 | `account_management.py` |
| ② 計画 | 水・金を一括追加し、初期値は17〜19時が3面、19〜21時が1面。他曜日や同日の別公園も扱う。練習試合などの事情があるので、公園の選択と不足票の調整は人が行う。推奨票は空欄だけに入れる。 | `court_planning.py` |
| ③ 割り振り | 日時・公園別に計画と人を比較する。1人最大2票、同日時の重複禁止。固定と夜の温存を保ち、可能な限り2票ずつまとめて夜の調整に使える人を残す。 | `court_allocation.py` |
| ④ 申込み・⑤ 照合 | 承認した内容で実行する。申込完了画面の確認とサイトの申込一覧との一致は別に記録する。送信直後の停止や一覧の取得漏れで二重申込みを起こさないため、結果不明なら先に照合する。 | `court_execution.py`、`../tools/抽選申し込み.py` |
| ⑥ 23時の再調整・⑦ 反映 | 夕方の票の取消・移動・追加を選んで承認する。移動元の取消と移動先の追加を分けて追う。途中停止時にどちらが済んだか分かるようにするため。現状の取消はサイトで手動。 | `court_readjustment.py` |
| ⑧ 当落・⑨ 選択・⑩ 確定・⑪ 予約照合 | 一覧で見えない票は未確認として残す。希望面数を超えて当選することがあるため、確定する人は手動で選ぶ。選択・確定記録・予約一覧との一致を区別し、確保数を確認する。 | `court_results.py`、`../tools/当選確定.py` |

- 月次データはローカル SQLite を正本にして、名簿以外のシート間の転記を減らす。旧 Sheets モードは互換用に維持する。固定名簿のタブが不明な場合は月別タブに自動で切り替えない。
- 引き継いだ人が次の操作に迷わないようライト基調で、通年の名簿と月次の進行を分ける。設計用の[画面案](docs/development/COURT_DELIVERY.md)には将来の動作も含む。実装確認は上記のデモを使う。
- 入口は `app/launcher.py`。画面は `app/launcher_web/`、画面からの呼出しは `app/launcher_core/web_api.py`、実行制御は同階層の `run_context.py` と `run_controller.py`。DBは `app/core/local_db.py` と `storage.py`。サイト操作は `app/tools/` の7ツールに分かれる。

## 既知の問題・保留事項と次の作業

1. **認証情報の見直し**　`app/core/tool_config.py` の `DEFAULT_PASSWORD` に空でない既定値がある。実際に使用中なら変更し、次の配布前に外部設定へ移す。既存利用者の未設定時の案内と互換性も確認する。履歴に残る値はファイルから消すだけでは失効しない。
2. **⑩の本番確定は未検証**　`LOTTERY_CONFIRM_WIN_MODE` の既定は `capture`。画面を採取するだけで確定しない。14〜20日の実画面で検証した `confirm_win_selectors.json` が `execute` の前提。確認項目や完了判定を推測で設定しない。採取HTMLには個人情報が含まれ得る。
3. **⑦の自動取消は未実装**　当面はサイトで取り消し、アプリで記録して再照合する。承認済みの票に限定する仕組み、取消直後に止まった場合の復旧、追加の二重送信防止を検証してから自動化する。
4. **公園の範囲**　計画で選べる公園と自動取得の対象は別。`申込数取得.py` の取得先は猿江・光が丘。別公園を増やす際は対象施設と取得不能時の表示を確認する。
5. **再発防止**　[前回の監査](docs/development/MONTHLY_REVIEW_20261217.md)後に `79118e1`、`dcdc3a8`、`10a8555` で修正が入った。下記の追試では4件の誤判定は再現しなかった。新PCでも再確認し、観察用スクリプトの結果を自動判定できるテストとして維持する。

## テストとビルド

```sh
python app/scripts/check_project.py
python -B app/scripts/inspect_monthly_handoff.py
python -B app/scripts/inspect_monthly_gaps.py
```

全体チェックの末尾が `OK project checks` になること。後ろの2本は出力も確認する。架空の4人8票で⑤の一致が8件、⑪の予約一致が8件。欠損ケースでは以下が移行元の結果。

| 条件 | 期待する結果 |
| --- | --- |
| 一致済みの8票を再照合 | 未反映0、再送候補0 |
| 取消が未確認 | `manual_required` のまま移動先の追加を開始しない |
| 当選表が見出しだけ | 落選0、未確認8、通常締め不可 |
| 確定済みの1票が一覧から消えた | 当落は未確認、確定記録と予約番号は保持 |

Chrome と対応する ChromeDriver を使える場合は、次も実行できる。以下は macOS の例。パスは実際の実行ファイルに置き換える。

```sh
export LOTTERY_TEST_CHROMEDRIVER="/path/to/chromedriver"
python3 -B app/scripts/check_lifecycle.py --chrome
python3 -B app/scripts/check_lottery_completion_browser.py --driver "$LOTTERY_TEST_CHROMEDRIVER"
```

| ビルド先 | 仮想環境内で実行 | 成果物 |
| --- | --- | --- |
| macOS | `bash packaging/build_macos.sh` | `artifacts/dist/抽選ツール.app` |
| Windows PowerShell | `.\packaging\build_windows.ps1` | `artifacts/dist/抽選ツール/抽選ツール.exe` を含むフォルダ一式 |

各OS上でビルドする。どちらも pip を更新し、依存パッケージを導入してから PyInstaller を実行する。配布は別作業。通常の main への push ではリリースされない。移行のためにタグを付ける必要はない。

移行元では全体チェック、月次追試、ローカルChrome、デモWebの応答、macOSの一時ディレクトリへの PyInstaller ビルドを確認した。Windows版、実名簿の同期、本番サイトへの送信・取消・確定、新PCへの実データ移行は未検証。

## 必要な秘密情報（名前のみ）

| 用途 | 設定名・識別名 |
| --- | --- |
| 予約サイト | `password`、`LOTTERY_PASSWORD`、会員別パスワード（`password_map`） |
| 固定名簿・旧 Sheets 連携 | Google サービスアカウント鍵 JSON（`sheets_credentials`、`LOTTERY_SHEETS_CREDENTIALS`） |
| 非公開リリースの取得時のみ | `github_token` |

## 運用データの切り替え

Gitで移るのはコードと資料。実行時データの既定の置き場所は `~/Documents/抽選申込ツール/`。開発用PCでデモだけを使う場合はこの作業を省く。

1. 両方のPCでランチャーとワーカーを終了し、移行元の `db_path` を確認する。元のDBを残し、SQLite のバックアップ機能で整合したコピーを作る。稼働中のDB本体だけをコピーすると未反映の変更が欠ける場合がある。
2. 必要な場合だけ `court_reserve.db`、`launcher_settings.json`、サービスアカウント鍵を安全な別経路で移す。移行先に既存のデータがあれば先に退避する。DB・設定・鍵・ログ・診断ファイルは Git に追加しない。
3. 新PCで `python app/launcher.py` を起動し、設定の保存先・鍵のパス・`storage_mode`・`roster_sheet_id`・`roster_tab_name` を確認する。旧 Sheets モードなら入出力先も確認する。旧PCの絶対パスを使い回さない。
4. 対象月、名簿件数、未確認の票、確定済みの予約番号を移行元と照合する。結果不明の操作は再送前にサイトで照合する。複数PCのDBは自動同期されないので、運用の書き込み元は1台に絞る。

関連資料は [共同作業ルール](AGENTS.md)、[月次の全工程](docs/development/COURT_WORKFLOW.md)、[資料一覧](docs/README.md) を参照。
