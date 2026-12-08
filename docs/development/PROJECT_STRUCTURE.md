# Codesフォルダ構成（目的別）

## 1. どこに何があるか
- `app/launcher.py`, `app/launcher_web/`
  ランチャー本体（ユーザーが普段触る入口）
- `app/launcher_core/`
  ランチャー支援モジュール（設定保存、診断、ツール一覧、子プロセス起動、Tk共通部品）
- `app/tools/`
  業務ツール本体（抽選申込・当落・予約確認・期限確認・申込数取得）
- `app/core/`
  共通ライブラリ（ログイン処理、進捗管理、Sheetsアクセス）
- `app/scripts/`
  補助スクリプト（ログ復元など保守用）
- `docs/`
  ドキュメント入口。目的別に `operations/`, `development/`, `handoff/` へ分割
- `docs/operations/`
  運用資料（トラブル対応、Google Sheets形式）
- `docs/development/`
  開発・保守資料（ビルド手順、構成図、責務境界）
- `docs/handoff/`
  引き継ぎ資料。`assets/` にPDF、業務資料、参考テンプレを配置
- `packaging/build_macos.sh`, `packaging/build_windows.ps1`, `packaging/抽選ツール.spec`
  ビルド設定
- `.gitignore`
  ローカル生成物、PyInstaller生成物、認証情報を管理対象から外すための設定

## 2. 実ファイル一覧（主要）
### launcher
- `README.md`: 利用者向け入口
- `app/launcher.py`: ランチャーの入口。`--run-tool` と Tk/WebView の起動切り替え
- `app/launcher_web/`: WebView版UIのHTML/CSS/JavaScript
- `app/launcher_ui.html`: 互換用の小さい案内ファイル
- `app/tool_registry.py`: ツール一覧、出力範囲、進捗シート、出力ヘッダの単一情報源

### launcher_core
- `app/launcher_core/constants.py`: ランチャー設定値、保存先、環境変数名
- `app/launcher_core/tk_app.py`: Tk版ランチャーUIの本体
- `app/launcher_core/tk_dialogs.py`: Tk版の設定画面、ヘルプ、初回セットアップ
- `app/launcher_core/tk_runtime.py`: Tk版の実行制御、ログ表示、停止/強制停止
- `app/launcher_core/settings_store.py`: 設定ファイルの読み書き、バックアップ復旧、設定チェック
- `app/launcher_core/tool_catalog.py`: ツール一覧、出力先初期値、ヘルプ文言
- `app/launcher_core/run_context.py`: 実行前チェック、workers/出力先/申込数モードの解決、実行環境変数反映
- `app/launcher_core/run_controller.py`: 子プロセス実行中の状態管理、進捗行解析、停止/強制停止
- `app/launcher_core/web_api.py`: WebView版ランチャーのJavaScript API
- `app/launcher_core/web_assets.py`: 分割したWebView資産を起動時に読み込んでHTML化
- `app/launcher_core/tool_process.py`: `--run-tool` 実行、子プロセス起動、停止ファイル
- `app/launcher_core/process_lifecycle.py`: 実行単位のプロセスグループ・関連プロセス終了
- `app/launcher_core/diagnostics.py`: 診断レポート作成
- `app/launcher_core/logging_utils.py`: ランチャーログ出力
- `app/launcher_core/widgets.py`: Tk版ランチャーの共通UI部品

### tools
- `app/tools/抽選申し込み.py`: 抽選申込み自動化
- `app/tools/lottery_apply_support.py`: 抽選申込みの設定値、入力解析、ログ整形
- `app/tools/申込数取得.py`: 申し込み数取得
- `app/tools/counts_support.py`: 申込数取得の設定値、シートレイアウト、日付/HTML解析
- `app/tools/抽選当落.py`: 当落取得
- `app/tools/予約確認.py`: 予約確認
- `app/tools/アカウント期限確認.py`: ペナルティ/期限確認
- `app/tools/申し込み内容確認.py`: 申込内容確認

### core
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

詳しい読み方: [共通処理の地図](../../app/core/README.md)

### scripts
- `app/scripts/recover_progress_from_log.py`: PROGRESSログから進捗復元

### docs
- `docs/README.md`: ドキュメント入口
- `docs/operations/TROUBLESHOOTING.md`: トラブル対応
- `docs/operations/SHEETS_FORMAT.md`: Google Sheets形式
- `docs/development/MODULE_STRUCTURE.md`: ソースコードのモジュール構成図（Mermaid）
- `docs/development/diagrams/`: 構成図の画像版（SVG/PNG）
- `docs/handoff/HANDOFF.md`: 引き継ぎ向け説明
- `docs/handoff/assets/`: 引き継ぎPDF、業務資料、参考テンプレ

## 3. 運用ルール
- ツール固有ロジックは `app/tools/` に実装する。大きくなったツールは `*_support.py` に設定/解析/整形を分ける。
- ランチャー入口だけに関わる処理は `app/launcher.py` に残す。
- Tk版ランチャーUIの本体は `app/launcher_core/tk_app.py`、設定画面/ヘルプ/初回セットアップは `app/launcher_core/tk_dialogs.py`、実行制御/ログ表示は `app/launcher_core/tk_runtime.py` に置く。
- ランチャーの設定/実行前チェック/実行制御/診断/ツール一覧/子プロセス起動は `app/launcher_core/` に寄せる。
- 共通化できる処理は `app/core/` に寄せる。
- ツール一覧、出力範囲、進捗名、出力ヘッダは `app/tool_registry.py` に寄せる。
- WebViewの見た目/動きは `app/launcher_web/` に置き、起動時に `web_assets.py` が読み込む。
- 一時的な検証/復旧スクリプトは `app/scripts/` に置く。
- 運用資料は `docs/operations/`、開発・構成資料は `docs/development/`、引き継ぎ資料は `docs/handoff/` に追加する。
- `__pycache__/` と `.DS_Store` は削除してよい。
- `artifacts/build/` は再生成可能、`artifacts/dist/` は配布アプリの出力先として扱う。

## 4. 実行・ビルドへの影響
- ランチャーは親プロセスとして動き、`--run-tool` モードの子プロセスで `app/tools/*.py` を実行する構成。
- PyInstaller設定も `app/tools/` 配置を参照済み。
- ランチャー支援モジュールは通常importで `app/launcher_core/` から取り込まれる。
- 共通importは `core.*` に統一済み。
