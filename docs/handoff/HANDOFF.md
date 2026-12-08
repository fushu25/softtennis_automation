# コート予約自動化 引き継ぎ（わかりやすい版）

**1分でわかる全体像**
- 入力は「出力一部!A:K」に値貼り付けして準備する
- ランチャーで同時実行数を選び、目的のツールを実行する
- macOSは `artifacts/dist/抽選ツール.app`、Windowsは `artifacts/dist/抽選ツール/抽選ツール.exe` を起動する
- Windows版の `.exe` がない場合は、Windows PCで `packaging/build_windows.ps1` を実行して作成する
- ランチャー本体は親プロセスとして残り、各ツールは子プロセスで実行される
- 処理中は「進捗シート」に記録され、最後に出力シートへ反映される
- 申込数取得は「申し込み数用」シートのJ3/J4のID/PWを使う
- 途中で止まっても再実行すればDONE/SKIP済みは自動で飛ばされる
- コード構造の地図は `docs/development/TOOL_COMMON_MAP.md` を参照

**資料の使い分け**
- `docs/README.md`: ドキュメント全体の入口。迷ったらここから読む。
- `docs/handoff/assets/抽選ツール_引き継ぎ教科書.pdf`: 初心者に渡す一本化済みの引き継ぎ資料。まずこれを読む。
- `README.md`: 利用者向けの入口。起動、設定、基本操作。
- `docs/operations/TROUBLESHOOTING.md`: エラー時の確認手順。
- `docs/operations/SHEETS_FORMAT.md`: Google Sheetsの列定義と範囲。
- `docs/development/BUILD.md`: 配布版アプリのビルド手順。
- `docs/development/PROJECT_STRUCTURE.md`: フォルダ構成と配置ルール。
- `docs/development/TOOL_COMMON_MAP.md`: `app/launcher_core/`、`app/tools/`、`app/core/` の責務境界。
- `docs/handoff/HANDOFF.md`: 保守担当者向けの全体引き継ぎ。

**ファイル別 役割（ランチャー/ビルド）**
- `app/launcher.py` ランチャー入口、`--run-tool`、Tk/WebView起動切り替え
- `app/tool_registry.py` ツール一覧、出力範囲、進捗シート、出力ヘッダの単一情報源
- `app/launcher_web/` WebView版UIのHTML/CSS/JavaScript
- `app/launcher_core/` ランチャーの設定保存、診断、ツール一覧、子プロセス起動、Tk共通部品
- `packaging/build_macos.sh` macOSアプリのビルド
- `packaging/build_windows.ps1` Windows版のビルド
- `packaging/抽選ツール.spec` PyInstallerの設定

**ファイル別 役割（抽選関連）**
- `app/tools/抽選申し込み.py` 抽選申込の自動実行、SKIP/DONE/ERRORの判定と出力
- `app/tools/lottery_apply_support.py` 抽選申込みの設定値、入力解析、ログ整形
- `app/tools/抽選当落.py` 抽選当落結果の取得と出力
- `app/tools/予約確認.py` 予約一覧の取得と出力
- `app/tools/申し込み内容確認.py` 抽選申込の一覧取得と出力
- `app/tools/アカウント期限確認.py` ペナルティ/期限の取得と出力

**ファイル別 役割（申込数/シート操作/復元）**
- `app/tools/申込数取得.py` 申込数（猿江/光の17-19・19-21）取得と書き込み
- `app/tools/counts_support.py` 申込数取得の設定値、シートレイアウト、日付/HTML解析
- `docs/handoff/assets/申し込み数用_テンプレ.xlsx` 申込数用シートの参考テンプレ
- `app/scripts/recover_progress_from_log.py` 実行ログから進捗を復元（Python）

**共通化の置き場（重要）**
- `app/launcher_core/tk_app.py` Tk版ランチャーUI、進捗表示、停止/強制停止ボタン
- `app/launcher_core/tk_dialogs.py` Tk版の設定画面、ヘルプ、初回セットアップ
- `app/launcher_core/tk_runtime.py` Tk版の実行制御、ログ表示、停止/強制停止
- `app/launcher_core/constants.py` ランチャー設定値、設定ファイル保存先、環境変数名
- `app/launcher_core/settings_store.py` ランチャー設定の読み書き、入力値整形、バックアップ復旧、設定チェック
- `app/launcher_core/run_context.py` 実行前チェック、workers/出力先/進捗シート/申込数モードの解決、実行環境変数反映
- `app/launcher_core/run_controller.py` 実行中状態、進捗行解析、子プロセス終了判定、停止/強制停止
- `app/launcher_core/web_api.py` WebView版ランチャーのJavaScript API
- `app/launcher_core/web_assets.py` 分割したWebView資産の読み込み
- `app/launcher_core/tool_catalog.py` ランチャーに表示するツール一覧、出力先初期値、ヘルプ
- `app/launcher_core/tool_process.py` 子プロセス起動、`--run-tool` 入口、停止ファイル
- `app/launcher_core/process_lifecycle.py` 実行ごとの子プロセス所有範囲と終了・回収
- `app/core/browser.py` 共通ログイン・Selenium操作
- `app/core/stop_control.py` 停止判定、`errors.py` 例外分類、`text_normalizer.py` 表記統一
- `app/core/lottery_common.py` 旧importの互換窓口（ここに処理を追加しない）
- `app/core/tool_config.py` ツール共通の初期設定値と設定ロード
- `app/core/lottery_progress.py` DONE/SKIP/ERRORの進捗管理と最終出力整形
- `app/core/lottery_sheets.py` Google Sheetsの読み書き共通
- `app/core/tool_runtime.py` 入力読込・進捗復元・実行・出力の順序
- `app/core/account_worker.py` 1アカウントの再試行・復旧、`worker_pool.py` 行の割り振り
- 読む順番は [共通処理の地図](../../app/core/README.md) を参照
- ルール: ランチャー支援処理は `app/launcher_core/`、ツール固有は `app/tools/`、全ツール共通は `app/core/` に寄せる

**シート入出力（抽選系）**
- **抽選申し込み** 入力: `出力一部!A:K` / 出力: `抽選申し込み!A:F` / 進捗: `抽選申し込み_進捗`
- **抽選当落** 入力: `出力一部!A:K` / 出力: `抽選当落一覧!A:G` / 進捗: `抽選当落_進捗`
- **予約確認** 入力: `出力一部!A:K` / 出力: `予約確認!A:D` / 進捗: `予約確認_進捗`
- **申し込み内容確認** 入力: `出力一部!A:K` / 出力: `申し込み確認!A:G` / 進捗: `申し込み確認_進捗`
- **アカウント期限確認** 入力: `出力一部!A:K` / 出力: `期限確認!A:C` / 進捗: `期限確認_進捗`

**シート入出力（申込数取得）**
- **認証情報** `申し込み数用` の `J3/J4` に会員番号/パスワードを入力
- **出力範囲** `申し込み数用` の `D:G`（夕方/夜の申込数）

**SKIP / DONE / ERROR の判断（抽選申し込み）**
- DONE: 送信後、完了ページ内の「抽選の申込みが完了しました。」の表示を確認した場合。カレンダーへの復帰だけでは判定しない。DONE保存後に次の希望へ進み、復帰失敗時も完了済みの希望を再申込みしない。
- SKIP: ログイン時アラート／「一時停止期間中です」表示（ペナルティ扱い）
- ERROR: 入力データ不足（メモ「申し込み内容一部欠け」）または再試行上限の例外
- 再実行時はDONE/SKIP済みを自動でスキップ
- 結果シートは会員番号＋希望番号で1行にまとめ、ERROR→DONEは上書きする。過去の重複も整理し、古いERRORでDONE/SKIPを戻さない。
- 結果F列と一時進捗G列は記録日時（日本時間）。状態を記録した時刻を保存し、復元では変えない。ERROR→DONEの場合は成功時の日時へ更新する。旧データの時刻は空欄。
- 再実行の開始時は旧進捗を結果へ転記し、成功後だけ進捗シートを削除する。完了済み判定は結果から読み、新しい処理分は再作成した進捗へ保存する。転記・削除に失敗したら新規処理を始めない。
- 申し込み内容確認は分類がテニスの申込みだけを表示順で最大2件出力する。再取得が必要な会員は、記録・一時進捗の両方から対象行を消して再実行する。

**設定値・環境変数（ランチャー経由）**
- `LOTTERY_WORKERS` 同時実行数
- `LOTTERY_PASSWORD` / `LOTTERY_MAX_RETRIES_PER_USER`（抽選申し込み用）
- `LOTTERY_SHEETS_CREDENTIALS` / `LOTTERY_SHEETS_INPUT_ID` / `LOTTERY_SHEETS_INPUT_RANGE`
- `LOTTERY_SHEETS_OUTPUT_ID` / `LOTTERY_SHEETS_OUTPUT_RANGE` / `LOTTERY_PROGRESS_SHEET_TITLE`
- `LOTTERY_COUNTS_MODE`（申込数取得: evening/night/both）
- `LOTTERY_COUNTS_MAX_RETRIES` / `LOTTERY_USEDATE_CHANGE_TIMEOUT_SEC`（申込数取得の再試行/待機）
- `LOTTERY_CONGESTION_RETRY_ATTEMPTS` / `LOTTERY_CONGESTION_RETRY_WAIT_SEC`（混雑ページ再読み込み）
- `LOTTERY_STOP` / `LOTTERY_STOP_FILE`（停止要求。子プロセス実行時は停止ファイルも使用）

**認証情報・Google Sheets 権限の引き継ぎ（重要）**
- サービスアカウントJSONはGoogle Sheets API用の鍵ファイル。既定の保存先は `~/Documents/抽選申込ツール/lateral-imagery-484213-u2-1573d1fece7c.json`
- ランチャー設定は `~/Documents/抽選申込ツール/launcher_settings.json` に保存され、バックアップは `launcher_settings.backup.json`
- Windowsでは通常 `C:\Users\<ユーザー名>\Documents\抽選申込ツール\` 配下にJSONと設定が置かれる。パスが違う場合はランチャー設定で明示する
- JSONファイルはGit管理やメール添付に入れない。引き継ぐ場合は安全な方法で渡し、漏えいした場合はGoogle Cloud側で該当キーを無効化して作り直す
- JSON内の `client_email` を、対象スプレッドシートに共有する。読み取りだけでなく出力・進捗シート作成も行うため、通常は編集者権限が必要
- 入力シートIDと出力シートIDは別々に設定できる。別ブックへ出力する場合は、両方のスプレッドシートをサービスアカウントに共有する
- 設定チェックは、入力範囲の読み取り、出力スプレッドシートIDの存在、範囲形式を確認する。実際の出力タブ作成/書き込みまで保証するものではないため、引き継ぎ時は少数行で実行テストする
- `Unable to parse range` が出た場合は、`抽選申し込み!A;E` のような区切り誤りを疑う。範囲は `抽選申し込み!A:F` の形式にする
- シート名はコードと一致している必要がある。特に `出力一部`、`申し込み数用`、各出力シート、`_*_進捗` は安易に改名しない
- 担当者が変わるときは「Google Cloud/サービスアカウントの管理者」「スプレッドシート所有者」「アプリを動かすPCの管理者」を明確にする

**使用するシート・Google Cloudアカウントを変える場合**
- 施設予約サイトの会員番号/パスワードと、Google Sheets API用のサービスアカウントJSONは別物
- シートだけ変える場合は、JSONを取り直す必要はない。今のJSON内 `client_email` を新しい入力/出力スプレッドシートに編集者共有し、ランチャー設定のシートID/範囲だけ変える
- 入力スプレッドシートと出力スプレッドシートが別の場合は、両方を `client_email` に共有する
- Google Cloudの管理アカウント、プロジェクト、サービスアカウントを変える場合はJSONを取り直す

シートだけ変える手順:
1. 現在のサービスアカウントJSONを開き、`client_email` を確認する
2. 新しい入力/出力スプレッドシートを `client_email` に編集者共有する
3. ランチャー設定で入力シートID、入力範囲、出力シートID、出力範囲を新しいシートに合わせる
4. 設定チェックを実行する
5. 少数行で `予約確認` などを実行し、出力シートと進捗シートが更新されることを確認する

JSONを取り直す手順:
1. 新しい管理者のGoogleアカウントでGoogle Cloudへ入る
2. 既存プロジェクトを使うか、新しいGoogle Cloudプロジェクトを作る
3. Google Sheets APIを有効化する
4. サービスアカウントを作成する
5. サービスアカウントキーをJSON形式で作成し、ダウンロードする
6. JSON内の `client_email` を確認する
7. 入力/出力スプレッドシートを `client_email` に編集者共有する
8. ランチャー設定でJSONパス、入力ID、出力ID、範囲を差し替える
9. 設定チェックを実行する
10. 少数行で実行し、Google Sheetsへの書き込みまで確認する

古いJSON/サービスアカウントを使わなくなる場合:
- Google Cloud側で古いキーを無効化または削除する
- スプレッドシート共有から古い `client_email` を外す
- どのGoogle Cloudプロジェクト、どのサービスアカウント、どのスプレッドシートを使うかを引き継ぎメモに残す

公式資料:
- Google Workspace API有効化: https://developers.google.com/workspace/guides/enable-apis
- サービスアカウント作成: https://cloud.google.com/iam/docs/service-accounts-create
- サービスアカウントキー作成/削除: https://cloud.google.com/iam/docs/keys-create-delete
- Google Drive/Sheets共有: https://support.google.com/docs/answer/2494822

**Windows用セットアップ**
- まず `artifacts/dist/抽選ツール/抽選ツール.exe` が存在するか確認する
- `.exe` がある場合は、Chromeをインストールし、`.exe` を起動して設定チェックと少数行テストを行う
- `.exe` がない場合は、Windows PCのPowerShellで以下を実行する

```powershell
powershell -ExecutionPolicy Bypass -File packaging/build_windows.ps1
```

- 出力先は `artifacts\dist\抽選ツール\抽選ツール.exe`
- ビルド後の最低限確認は以下

```powershell
.\artifacts\dist\抽選ツール\抽選ツール.exe --run-tool tools/存在しない.py
```

- 期待結果は「ランチャー画面が出ない」「ファイルが見つかりません と表示される」「終了コード2」
- その後、通常起動して「設定チェック」「少数行で予約確認」「出力シートと進捗シートの更新」まで確認する
- Windows Defenderや社内セキュリティで初回起動が止められた場合は、ブロック理由を確認して許可する。許可できない環境では管理者に確認する

**Windows引き継ぎチェックリスト**
- `artifacts/dist/抽選ツール/抽選ツール.exe` が存在する
- Windows上で `.exe --run-tool tools/存在しない.py` の確認が通る
- Google Chromeが入っている
- サービスアカウントJSONを安全な場所に置いた
- ランチャー設定のJSONパス、入力ID、出力ID、入力範囲、出力範囲を確認した
- JSON内の `client_email` を入力/出力スプレッドシートへ編集者共有した
- 設定チェックが成功した
- 少数行で `予約確認` などを実行し、出力シートと進捗シートへの書き込みを確認した
- 申込数取得を使う場合、`申し込み数用` のJ3/J4とA列日付を確認した
- 失敗時に見る資料として `docs/operations/TROUBLESHOOTING.md` と `docs/development/BUILD.md` を伝えた

**日常運用で触るのはここだけ**
- `出力一部!A:K` に値貼り付け（入力準備）
- ランチャーで同時実行数を選択して実行
- 申込数取得を使う場合は `申し込み数用` のJ3/J4にID/PW
- 進捗シート（_*_進捗）は直接編集しない
- `申し込み数用_テンプレ.xlsx` は参考資料。通常運用では直接使わない

**コードを読むときの入口（ざっくり）**
- `app/launcher.py` → ランチャー入口。`--run-tool` ならCLI実行、通常起動ならWebView/Tkを起動
- `app/tool_registry.py` → ツール定義の単一情報源
- `app/launcher_web/` → WebView版UIの表示とクライアント側操作
- `app/launcher_core/tk_app.py` → Tk版UIの実行入口。実行確認後に共通コントローラへ渡す
- `app/launcher_core/tk_runtime.py` → Tk版の実行開始、ログ表示、停止/強制停止
- `app/launcher_core/web_api.py` → WebView版UIから呼ばれるAPI。設定、確認、実行開始、停止を受ける
- `app/launcher_core/run_context.py` → 実行前に設定、workers、出力先、申込数取得モードを確定
- `app/launcher_core/run_controller.py` → 実行開始後のログ/進捗/停止/終了処理を共通制御
- `python3 app/launcher.py --run-tool tools/xxx.py` → `app/launcher_core/tool_process.py` 経由で、UIを出さず指定ツールの `main()` を実行
- `app/tools/抽選申し込み.py` → `LotteryRunner.run()` が全体の入口、`AccountWorker` が1アカウント処理
- `app/tools/lottery_apply_support.py` → 抽選申込みの設定、入力行解析、ログ整形
- `app/tools/申込数取得.py` → `main()` が入口、`LotteryBrowser` がページ操作
- `app/tools/counts_support.py` → 申込数取得の設定、日付/HTML解析、出力行生成
- `app/tools/予約確認.py` / `app/tools/抽選当落.py` / `app/tools/申し込み内容確認.py` / `app/tools/アカウント期限確認.py` → `main()` が入口。Runnerは `run_simple_account_tool`

**よくあるトラブル**
- reCAPTCHAやアラートで止まる → 再試行かブラウザ再起動で回避
- 進捗が壊れた → ログ復元ツールで復元可能
- HTML構造が変わった → Seleniumのセレクタ修正が必要
- Google API関連のエラー → 認証JSONの場所とシート共有を確認
- 詳細は `docs/operations/TROUBLESHOOTING.md` を参照

---

## 開発者向け（改修/デバッグに必要な最小情報）

**この資料の目的（開発者向け自動化.docxの補足）**
- ランチャー運用だけでは足りない「改修・デバッグ・仕様変更」時の入口をまとめる
- サイト構造変更やシート構成変更時に、どこを触るか迷わないための地図

**環境構築（VS Codeで触る場合）**
- VS Code と Python をインストール
- 依存ライブラリ（mac / windows）
  - mac: `python3 -m pip install selenium beautifulsoup4 google-api-python-client google-auth pywebview`
  - windows: `py -3 -m pip install selenium beautifulsoup4 google-api-python-client google-auth pywebview`
- Chrome が必須。Selenium Managerで自動取得できない場合は chromedriver をPATHに入れる

**「自動化用」シートの詳説（最低限の理解）**
- `原本コピー` は入力元シートの `IMPORTRANGE` で月ごとのタブ名を切り替える
- `担当者抽出` は `QUERY` で担当名をフィルタ（担当が変わる時にここだけ修正）
- `出力全体` は抽選/確認に使える形式へ整形
- 実行対象は `出力一部!A:K` に「値貼り付け」でコピーした行だけ

**各コードの入口（どこから追うか）**
- `app/tools/抽選申し込み.py` → `LotteryRunner.run()` / `AccountWorker.process_row()`
- `app/tools/lottery_apply_support.py` → 設定値 / 入力解析 / ログ整形
- `app/tools/抽選当落.py` / `app/tools/予約確認.py` / `app/tools/申し込み内容確認.py` / `app/tools/アカウント期限確認.py` → `main()` / `AccountWorker`（中身は `SimpleAccountWorker`、Runnerは `run_simple_account_tool`）
- `app/tools/申込数取得.py` → `main()` / `LotteryBrowser`
- `app/tools/counts_support.py` → 申込数取得の日付/HTML解析と出力行生成
- 共通処理の探し方 → [共通処理の地図](../../app/core/README.md) / 進捗 → `app/core/lottery_progress.py` / Sheets → `app/core/lottery_sheets.py`

**ランチャー更新（改修後に反映する流れ）**
- ローカル実行は `python app/launcher.py` で即反映
- 配布版に反映する場合はビルドが必要
  1) `python3 -m PyInstaller -y --distpath artifacts/dist --workpath artifacts/build packaging/抽選ツール.spec`
  2) 必要に応じて `./packaging/build_macos.sh` または `powershell -ExecutionPolicy Bypass -File packaging/build_windows.ps1`
- Windowsへ渡す場合は、Windows実機で `artifacts\dist\抽選ツール\抽選ツール.exe` の起動確認まで行う
- 通常importされる新規モジュールは自動で含まれる。動的importする新規モジュールだけ、ビルドに hidden-import を追加する
- 詳細は `docs/development/BUILD.md` を参照

**その他（改修時のヒント）**
- UI/ログが動かない時は `~/Documents/抽選申込ツール/logs/` のログを確認
- 仕様変更（サイト側）で止まる場合は、該当ページのセレクタを優先的に確認
