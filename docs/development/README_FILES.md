# Codes フォルダの見方

## 入口
- `README.md`
  利用者向けの入口。起動、設定、基本操作、詳細資料へのリンク。
- `app/launcher.py`
  ランチャー入口。`--run-tool` と Tk/WebView の起動切り替え。
- `app/launcher_web/`
  ランチャーのWebView UI。`index.html`、`style.css`、`app.js` に分割。
- `app/launcher_ui.html`
  互換用の小さい案内ファイル。
- `app/tool_registry.py`
  ツール一覧、出力範囲、進捗シート、出力ヘッダの単一情報源。

## ランチャー内部（`app/launcher_core/`）
- `app/launcher_core/tk_app.py` Tk版ランチャーUI本体
- `app/launcher_core/tk_dialogs.py` Tk版の設定画面、ヘルプ、初回セットアップ
- `app/launcher_core/tk_runtime.py` Tk版の実行制御、ログ表示、停止/強制停止
- `app/launcher_core/web_api.py` WebView版ランチャーのJavaScript API
- `app/launcher_core/web_assets.py` 分割したWebView資産の読み込み
- `app/launcher_core/run_context.py` 実行前チェック、出力先、申込数モードの解決
- `app/launcher_core/run_controller.py` 実行中状態、進捗、停止/強制停止
- `app/launcher_core/tool_process.py` 子プロセス起動、`--run-tool` 実行
- `app/launcher_core/process_lifecycle.py` 実行ごとのプロセス所有権と関連プロセスの回収
- `app/launcher_core/settings_store.py` 設定保存、入力値整形、設定チェック
- `app/launcher_core/tool_catalog.py` ツール一覧、出力先初期値、ヘルプ
- `app/launcher_core/diagnostics.py` 診断レポート

## 業務ツール（`app/tools/`）
- `app/tools/抽選申し込み.py` 抽選申込み実行
- `app/tools/lottery_apply_support.py` 抽選申込みの設定、入力解析、ログ整形
- `app/tools/申込数取得.py` 既申込数の取得
- `app/tools/counts_support.py` 申込数取得の設定、シートレイアウト、日付/HTML解析
- `app/tools/抽選当落.py` 当落結果取得
- `app/tools/予約確認.py` 予約一覧取得
- `app/tools/アカウント期限確認.py` ペナルティ/期限確認
- `app/tools/申し込み内容確認.py` 申込内容一覧取得

## 共通処理（`app/core/`）

読む順番と変更ルールは [共通処理の地図](../../app/core/README.md) を参照してください。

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

## 補助スクリプト（`app/scripts/`）
- `app/scripts/recover_progress_from_log.py`
  実行ログから進捗シートを復元する保守用スクリプト。
- `app/scripts/check_project.py`
  構文、主要import、`--run-tool`、生成物、古い説明文、ルート構成をまとめて確認する検査スクリプト。

- `app/scripts/check_core.py`
  外部接続なしで、共通処理の動作とimport互換性を検証する回帰チェック。
- `app/scripts/check_lifecycle.py`
  起動と停止の競合・ワーカー起動失敗・関連プロセス回収の検証。`--chrome` は空ページの実Chrome検証。
- `app/scripts/fixtures/lifecycle_tool.py`
  上記の検証専用ツール。実業務には使わず、配布アプリには同梱しない。

## ドキュメント/資料
- `README.md` 利用者向け入口
- `docs/README.md` ドキュメント全体の入口
- `docs/handoff/assets/抽選ツール_引き継ぎ教科書.pdf` docs内の資料を一本化した初心者向け引き継ぎPDF
- `docs/handoff/HANDOFF.md` 引き継ぎ向け説明
- `docs/handoff/assets/` 業務資料、参考テンプレ、説明資料
- `docs/operations/TROUBLESHOOTING.md` トラブル対応
- `docs/operations/SHEETS_FORMAT.md` Google Sheets形式
- `docs/development/BUILD.md` ビルド手順
- `docs/development/PROJECT_STRUCTURE.md` 構成ルール
- `docs/development/MODULE_STRUCTURE.md` モジュール構成図
- `docs/development/diagrams/` 構成図の画像版（SVG/PNG）
- `docs/development/TOOL_COMMON_MAP.md` launcher/tools/core の責務と共通化マップ

## ビルド設定
- `packaging/build_macos.sh` macOS向けビルド
- `packaging/build_windows.ps1` Windows向けビルド
- `packaging/抽選ツール.spec` PyInstaller設定

## 整理ルール
- `.gitignore` ローカル生成物、PyInstaller生成物、認証情報を管理対象から外すための設定
- `__pycache__/` と `.DS_Store` は不要な生成物なので削除してよい
- `artifacts/build/` は再生成可能なPyInstaller作業ディレクトリ
- `artifacts/dist/` は配布アプリの出力先なので、配布前は残す
