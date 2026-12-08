# launcher / tools / core コードマップ

## 1. 目的
- `app/launcher.py`, `app/launcher_core/`, `app/tools/`, `app/core/` の責務境界を固定し、改修時の迷子を防ぐ
- 「どこを直せば全ツールに効くか」をすぐ判断できるようにする

## 2. ディレクトリ責務
- `app/launcher.py`: ランチャー入口、`--run-tool`、Tk/WebView起動切り替え
- `app/tool_registry.py`: ツール一覧、出力範囲、進捗シート、出力ヘッダの単一情報源
- `app/launcher_web/`: WebView版UIのHTML/CSS/JavaScript
- `app/launcher_core/`: ランチャー支援処理（設定、診断、ツール一覧、子プロセス起動、Tk共通部品）
- `app/tools/`: 業務ごとの個別ロジック（ページ遷移、画面要素、出力列）
- `app/core/`: 全ツール共通ロジック（ログイン共通、進捗、Sheets I/O）
- `app/scripts/`: 復旧・保守用の補助スクリプト

## 3. launcher_core の中身（ランチャー共通）
### `app/launcher_core/tk_app.py`
- Tk版ランチャーUI
- 進捗表示、実行確認、停止/強制停止ボタン
- 実行前確認後、共通の `run_context.py` / `run_controller.py` に処理を渡す

### `app/launcher_core/tk_dialogs.py`
- Tk版の設定画面、ヘルプ、初回セットアップ
- `tk_app.py` から mixin として使う

### `app/launcher_core/tk_runtime.py`
- Tk版の実行制御、ログ表示、停止/強制停止
- `run_context.py` / `run_controller.py` とUI部品の橋渡し

### `app/launcher_core/constants.py`
- 設定ファイル保存先、初期値、環境変数名

### `app/launcher_core/settings_store.py`
- 設定ファイルの読み書き、フォーム入力値の整形、バックアップ復旧、シート設定チェック

### `app/launcher_core/tool_catalog.py`
- ランチャーに表示するツール一覧、ツールごとの出力先/進捗シート初期値、ヘルプ文言

### `app/launcher_core/run_context.py`
- Tk版/WebView版で共通の実行前チェック
- workers、ツール別出力先、進捗シート名、申込数取得モードを確定
- 子プロセス実行前に必要な環境変数を反映

### `app/launcher_core/run_controller.py`
- Tk版/WebView版で共通の実行中状態管理
- 子プロセスの標準出力からログと `PROGRESS x/y` を処理
- 停止/強制停止、終了コードごとのログ文言、停止ファイル削除を担当

### `app/launcher_core/web_api.py`
- WebView版UIから呼ばれるJavaScript API
- 設定取得/保存、実行確認、実行開始、停止、ログ/進捗通知を担当

### `app/launcher_core/web_assets.py`
- `app/launcher_web/` のHTML/CSS/JavaScriptを読み込む
- pywebviewには従来通りインライン化したHTML文字列を渡す

### `app/launcher_core/tool_process.py`
- 子プロセス起動、`--run-tool` 実行、停止ファイル、ツールモジュール読込

### `app/launcher_core/process_lifecycle.py`
- `OwnedToolProcess`: この実行が起動したプロセスの所有権を保持
- macOS/Linuxは独立プロセスグループの回収、Windowsは対象PIDツリーの強制停止
- プロセス名で通常のChromeを検索して終了することはしない

### `app/launcher_core/diagnostics.py`
- 診断レポート作成、依存ライブラリ/Chrome/設定状態の保存

### `app/launcher_core/widgets.py`
- Tk版ランチャーの角丸カード/ボタン

## 4. core の中身（全ツール共通）

- `app/core/browser.py`: Selenium操作・待機・共通ログイン
- `app/core/errors.py`: ログイン不可、一時エラー、接続断の分類
- `app/core/stop_control.py`: ツール内の停止判定・登録したブラウザ資源の終了
- `app/core/text_normalizer.py`: 日付・時間・施設名・停止期間の正規化
- `app/core/environment.py`: 環境変数の読込・不正値のフォールバック
- `app/core/tool_config.py`: ツール共通の初期設定値と設定ロード
- `app/core/account_worker.py`: 1アカウントの再試行・ブラウザ復旧
- `app/core/worker_pool.py`: 単一/並列ワーカーへの行の割り振り
- `app/core/tool_runtime.py`: 入力読込→進捗復元→実行→最終出力の組み立て
- `app/core/lottery_progress.py`: 進捗管理・完了記録・出力整形
- `app/core/lottery_sheets.py`: Google Sheets認証・入出力・API再試行
- `app/core/lottery_common.py`: 旧importの互換窓口（実装は責務別ファイルへ移動）

関数の入口、読む順番、互換窓口の扱いは [共通処理の地図](../../app/core/README.md) にまとめています。

## 5. tools の中身（個別）
- `app/tools/抽選申し込み.py`
  - 抽選申込フロー（第1/第2希望）
  - 抽選特有のDONE/SKIP/ERROR判定
- `app/tools/lottery_apply_support.py`
  - 抽選申込みの設定値、入力行の解析、ログ表示用の整形
- `app/tools/申込数取得.py`
  - 猿江/光のカレンダーから申込数取得
  - bname/iname選択、週送り、読み込み待機
- `app/tools/counts_support.py`
  - 申込数取得の設定値、シートレイアウト判定、日付/HTML解析、出力行生成
- `app/tools/抽選当落.py`
  - 当落結果の取得と整形
- `app/tools/予約確認.py`
  - 予約一覧の取得と整形
- `app/tools/申し込み内容確認.py`
  - 抽選申込内容一覧の取得と整形
- `app/tools/アカウント期限確認.py`
  - 期限情報の取得
  - ペナルティ検知時も期間文言を取りに行く分岐を保持

## 6. 改修時の判断ルール
- ランチャー入口だけの変更は `app/launcher.py`
- ツール一覧、出力範囲、進捗名、出力ヘッダの変更は `app/tool_registry.py`
- WebView版のHTML/CSS/JSだけの変更は `app/launcher_web/`
- Tk版の実行画面/進捗表示だけの変更は `app/launcher_core/tk_app.py`
- Tk版の設定画面/ヘルプ/初回セットアップだけの変更は `app/launcher_core/tk_dialogs.py`
- Tk版の実行開始/ログ表示/停止操作だけの変更は `app/launcher_core/tk_runtime.py`
- ランチャーの設定保存、実行前チェック、実行中制御、診断、ツール一覧、子プロセス起動は `app/launcher_core/`
- 2つ以上のツールで同じ処理を直す必要があるなら `app/core/` に寄せる
- 特定ツールだけの画面要素・列仕様は `app/tools/` に残す
- 特定ツールだけの設定値、入力解析、HTML解析は同じ `app/tools/` 内の `*_support.py` に分ける
- 進捗の書式/集約ロジック変更は `app/core/lottery_progress.py` を最初に確認
- Sheetsの範囲や追記方式の変更は `app/core/lottery_sheets.py` を最初に確認
- 並列割り振りは `app/core/worker_pool.py`、ツール内の停止判定は `app/core/stop_control.py` を確認
- 確認系ツールの再試行、bot検知、接続断停止、ブラウザ復旧は `app/core/account_worker.py` を確認
- 確認系ツールの進捗復元/共通Runner変更は `run_simple_account_tool` を最初に確認

## 7. 代表フロー
1. `app/launcher.py` が親プロセスとして起動する
2. `app/launcher_core/tool_process.py` が `--run-tool tools/xxx.py` の子プロセスを起動する
3. 子プロセス内で各 `tools` の `main()` が実行される
4. 各 `tools` が `core` の共通機構を利用して処理する
5. 進捗は `_*_進捗` シートへ追記される
6. 完了時に最終出力シートへ整形反映される
7. 親プロセスは子プロセスの標準出力を読んでログと進捗バーを更新する
