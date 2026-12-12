# AGENTS.md

このリポジトリ（`/Users/shugofurusawa/Codes`）で複数エージェント（Codex / Antigravity）が安全に共同作業するための共通ガイドです。

## 1. プロジェクト概要

- 都営公園スポーツ施設予約システムの抽選自動化デスクトップアプリ（v2 オールインワン）。
- スタック: Python 3.13 + pywebview（Web UI）+ Selenium + ローカル SQLite。
- GitHub リポジトリ / 配信元: `fushu25/softtennis_automation`（GitHub Actions により macOS / Windows ビルドを GitHub Releases へ自動配信）。

## 2. ディレクトリ構成と重要な境界

- **コードリポジトリ（Git 管理対象）**: `/Users/shugofurusawa/Codes`
  - `app/core/` — DB（`local_db.py`）、ストレージアダプタ（`storage.py`）、固定名簿（`account_management.py`）、計画（`court_planning.py`）、割り振り（`court_allocation.py`）、共通・従来計画（`planner.py`）、CSV/Excel/Google Sheets 取込（`import_export.py`）、ブラウザ基盤・設定・ランタイム。
  - `app/launcher_core/` — pywebview API（`web_api.py`）、実行制御（`run_context.py`, `run_controller.py`）、自己更新（`updater.py`）、定数・診断。
  - `app/launcher_web/` — フロントエンド（`index.html`, `style.css`, `app.js`）。
  - `app/tools/` — 7 種の Selenium 実行ツール（`抽選申し込み.py`, `申込数取得.py`, `抽選当落.py`, `当選確定.py`, `予約確認.py`, `申し込み内容確認.py`, `アカウント期限確認.py`）。
  - `app/scripts/` — テスト・検証スクリプト（`check_project.py` を含む）。
  - `packaging/`・`.github/workflows/release.yml` — PyInstaller 設定とマルチ OS リリースワークフロー。
- **実行時データ（Git 管理外・コミット厳禁）**: `~/Documents/抽選申込ツール/`
  - `court_reserve.db` / `launcher_settings.json` / サービスアカウント鍵 JSON / `logs/` / `diagnostics/`
  - **禁止事項**: 実パスワード、サービスアカウント JSON、`.db` ファイル、個人データを含むスクショ・ログをリポジトリ内にコピー・コミットしないこと。

## 3. エージェント共同作業ルール（Codex / Antigravity 共通）

1. **作業開始時の確認**: 編集前に `git status` と `git log -n 5 --oneline` を確認する。他エージェントによる未コミット変更が残っている場合は、勝手に破棄・上書きせずユーザーへ確認する。
2. **作業終了時はクリーンに**: 依頼されたタスク単位でコミットし、`git status` に不要な差分や一時ファイルが残らないようにする。
3. **同時並行が必要な場合**: 同一ディレクトリを同時に編集せず、`git worktree` で別作業ツリー・別ブランチへ分離し、完了後に `main` へ統合する。
4. **破壊的操作の禁止**: ユーザー指示なしに `git reset --hard`、`git push --force`、本番用 `court_reserve.db` の直接書き換えを行わない。

## 4. 主要仕様・壊してはいけない注意点

- **ストレージ後方互換**: 既定は `storage_mode="sqlite"`。旧 Google Sheets モード（`"sheets"`）および既存テスト（`check_core.py`, `check_results.py`）が `SheetsClient` モジュール属性をモックするため、ツール側の `SheetsClient` バインディング互換を保つこと。
- **通年のアカウント管理（`core/account_management.py`）** は設定済みの固定タブを使う。未設定・タブ不在の場合は利用者に知らせ、月別タブへの自動切り替えは行わない。
- **従来の名簿取込（`core/import_export.py`）** は名簿スプレッドシート（既定 ID: `1GZSXCS6TYkfvarsYJoHVhCnqmgbffmKGxTWelqh4pFI`）で明示されたタブを優先し、未指定時だけ最新の `YYYY.M` タブを使う。
- **計画と割り振り（`core/court_planning.py`、`core/court_allocation.py`、`core/planner.py`）**
  - 通常の計算条件を満たすときは `必要票数 = MAX(希望面数, ROUNDUP(他団体票数 × 希望面数 / (総面数 − 希望面数))) + 上乗せ票`。希望0面は0票。総面数の不足・不明・不一致、全数希望や取得不可の場合は画面の状態表示を維持し、式を強制しない。
  - 自動割り振りは 1 名義最大 2 票、`(user_id, play_date, slot_row)` 重複禁止、`locked=1`（固定）維持、夜温存枠の保持を厳守。
- **当選確定ツール（`app/tools/当選確定.py`）**:
  - 既定モードは `capture`（`diagnostics/win_dom_*.html` の DOM 採取のみで確定ボタンを押さない安全仕様）。
  - `execute` モードは検証済み `confirm_win_selectors.json` が必須。毎月 14〜20 日の実画面 HTML を採取・確認するまで、推測のセレクタを絶対に書き込まないこと。
- **アプリ内アップデータ（`app/launcher_core/updater.py`）**:
  - macOS bash スクリプトは日本語・空白パス対応のため `shlex.quote` と `awk 'NR==1{print}'`（`set -euo pipefail` 下の SIGPIPE 回避）を使い、`AppTranslocation` や書込不可パスから起動された場合は `/Applications/抽選ツール.app`（または `~/Applications/抽選ツール.app`）へ再配置する仕様を維持すること。
  - Windows PowerShell スクリプトはシングルクォートエスケープ＋ `utf-8-sig`（BOM 付き UTF-8）出力を維持すること。
- **ルートディレクトリ制約**: `app/scripts/check_project.py` の `check_root_layout()` がルート直下のファイル・フォルダをホワイトリスト検査するため、作業メモや一時スクリプトをリポジトリ直下に置かないこと。

## 5. 検証コマンド（コミット前必須）

コード変更後はリポジトリルート（`/Users/shugofurusawa/Codes`）で以下を実行し、通過を確認してからコミットすること（Windows CI では UTF-8 出力前提のため日本語文字化け・`cp1252` 非対応に注意）。

```bash
# 全体チェック（コンパイル・import・core・result・v2・lifecycle・レイアウト）
python3 app/scripts/check_project.py
```

フロントエンド JS（`app/launcher_web/app.js`）を編集した場合は、macOS 上で構文チェックも行うこと：

```bash
osascript -l JavaScript -e 'ObjC.import("Foundation"); const src = ObjC.unwrap($.NSString.stringWithContentsOfFileEncodingError("app/launcher_web/app.js", $.NSUTF8StringEncoding, null)); new Function(src); "OK";'
```

## 6. バージョン更新・リリース手順（ユーザー指示時のみ）

1. バージョン番号は以下の **3 箇所** を揃えて更新する：
   - `app/version.py`（`APP_VERSION`）
   - `app/launcher_web/index.html`（`#app-version-badge`）
   - `app/launcher_web/app.js`（`init()` 内のフォールバック表示）
2. `check_project.py` 通過後、`main` にコミット＆プッシュする。
3. リリース配信が必要な場合のみタグを作成してプッシュする（`.github/workflows/release.yml` が自動実行される）：
   ```bash
   git tag v2.x.y && git push origin v2.x.y
   ```
