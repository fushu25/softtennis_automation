# モジュール構成図

この資料は、ソースコード全体の役割分担と依存方向を把握するための構成図です。
細かい全importではなく、保守時に見るべき主要モジュール単位で整理しています。

## 参考画像（責務別分離より前の版）

以下のSVG/PNGは過去の構成です。最新の依存関係は、このページのMermaid図と [共通処理の地図](../../app/core/README.md) を参照してください。

PNGはそのまま開いて確認できます。SVGは拡大しても文字が崩れにくい版です。

### モジュール全体像

[SVG](diagrams/module_overview.svg) / [PNG](diagrams/module_overview.png)

![モジュール全体像](diagrams/module_overview.png)

### 実行フロー

[SVG](diagrams/execution_flow.svg) / [PNG](diagrams/execution_flow.png)

![実行フロー](diagrams/execution_flow.png)

### tools と core の関係

[SVG](diagrams/tools_core.svg) / [PNG](diagrams/tools_core.png)

![tools と core の関係](diagrams/tools_core.png)

## 全体像

```mermaid
flowchart TB
  user["利用者"] --> launcher["app/launcher.py<br/>起動入口"]

  launcher --> webui["app/launcher_web/<br/>WebView UI"]
  launcher --> webapi["launcher_core/web_api.py<br/>Web UI向けAPI"]
  launcher --> tkui["launcher_core/tk_app.py<br/>Tk fallback UI"]
  launcher --> process["launcher_core/tool_process.py<br/>子プロセス起動"]

  webui --> webapi
  webapi --> settings["launcher_core/settings_store.py<br/>設定保存/検証"]
  webapi --> context["launcher_core/run_context.py<br/>実行前チェック"]
  webapi --> controller["launcher_core/run_controller.py<br/>実行状態/停止制御"]
  webapi --> diagnostics["launcher_core/diagnostics.py<br/>診断レポート"]
  webapi --> catalog["launcher_core/tool_catalog.py<br/>ヘルプ/ツール一覧"]

  tkui --> settings
  tkui --> context
  tkui --> controller
  tkui --> diagnostics
  tkui --> catalog

  catalog --> registry["app/tool_registry.py<br/>ツール定義の単一情報源"]
  context --> registry
  settings --> constants["launcher_core/constants.py<br/>ランチャー定数"]
  context --> constants
  diagnostics --> constants

  controller --> process
  process --> lifecycle["launcher_core/process_lifecycle.py<br/>実行単位のプロセス回収"]
  process --> child["--run-tool 子プロセス"]
  child --> tools["app/tools/*.py<br/>業務ツール"]

  tools --> runtime["core/tool_runtime.py<br/>共通実行処理"]
  tools --> common["core/browser.py<br/>Selenium共通"]
  tools --> sheets["core/lottery_sheets.py<br/>Google Sheets I/O"]
  tools --> progress["core/lottery_progress.py<br/>進捗管理"]
  tools --> toolconfig["core/tool_config.py<br/>ツール設定ロード"]

  toolconfig --> registry
  runtime --> workers["core/account_worker.py<br/>1アカウントの処理"]
  runtime --> pool["core/worker_pool.py<br/>行の割り振り"]
  tools --> workers
  tools --> stop["core/stop_control.py<br/>停止判定"]
  workers --> errors["core/errors.py<br/>例外分類"]
  common --> errors
  toolconfig --> environment["core/environment.py<br/>環境変数"]
  runtime --> sheets
  runtime --> progress

  tools --> selenium["Selenium / Chrome"]
  common --> selenium
  sheets --> google["Google Sheets API"]
```

## 実行フロー

```mermaid
sequenceDiagram
  participant User as 利用者
  participant UI as launcher_web / Tk UI
  participant API as WebLauncherAPI / TkRuntime
  participant Context as run_context
  participant Controller as run_controller
  participant Process as tool_process
  participant Tool as tools/*.py
  participant Core as core/*
  participant Sheets as Google Sheets
  participant Site as 施設予約サイト

  User->>UI: ツールを選択
  UI->>API: prepare_run(filename)
  API->>Context: 設定/入力/出力先を検証
  Context-->>API: 実行条件/確認文
  API-->>UI: 実行確認を表示
  User->>UI: 実行
  UI->>API: run_tool(filename)
  API->>Controller: start(name, filename)
  Controller->>Process: 子プロセス起動
  Process->>Tool: app/launcher.py --run-tool tools/...
  Tool->>Core: 設定ロード/入力読込/進捗管理
  Tool->>Sheets: 入力取得/結果出力
  Tool->>Site: Selenium操作
  Tool-->>Controller: 標準出力ログ / PROGRESS
  Controller-->>UI: ログ/進捗/状態を更新
```

## ディレクトリ別の役割

```mermaid
flowchart LR
  subgraph app["app/"]
    launcher["launcher.py<br/>入口"]
    registry["tool_registry.py<br/>ツール定義"]
    web["launcher_web/<br/>HTML/CSS/JS"]
    lc["launcher_core/<br/>ランチャー制御"]
    tools["tools/<br/>業務ツール"]
    core["core/<br/>共通基盤"]
    scripts["scripts/<br/>保守スクリプト"]
  end

  subgraph docs["docs/"]
    ops["運用/構成/引き継ぎ資料"]
  end

  subgraph packaging["packaging/"]
    build["PyInstaller設定"]
  end

  launcher --> web
  launcher --> lc
  lc --> registry
  lc --> tools
  tools --> core
  tools --> registry
  scripts --> tools
  packaging --> launcher
  packaging --> web
  packaging --> tools
  packaging --> core
```

## launcher_core の責務

```mermaid
flowchart TB
  api["web_api.py<br/>WebView API"] --> runctx["run_context.py<br/>実行前チェック"]
  api --> runctl["run_controller.py<br/>実行状態/停止"]
  api --> store["settings_store.py<br/>設定保存/復旧"]
  api --> diag["diagnostics.py<br/>診断レポート"]
  api --> catalog["tool_catalog.py<br/>ヘルプ/一覧"]

  tk["tk_app.py / tk_runtime.py / tk_dialogs.py<br/>Tk fallback"] --> runctx
  tk --> runctl
  tk --> store
  tk --> diag
  tk --> catalog

  runctl --> proc["tool_process.py<br/>子プロセス/停止ファイル"]
  proc --> lifecycle["process_lifecycle.py<br/>プロセス所有権・終了"]
  catalog --> registry["app/tool_registry.py"]
  runctx --> registry
  store --> constants["constants.py"]
  diag --> log["logging_utils.py"]
```

## tools と core の関係

```mermaid
flowchart TB
  tools["tools/*.py<br/>各ツール固有の遷移と出力列"]
  support["tools/*_support.py<br/>各ツール固有の設定・解析"]
  runtime["tool_runtime.py<br/>入力・復元・実行・出力の順序"]
  worker["account_worker.py<br/>1アカウントの処理・再試行・復旧"]
  pool["worker_pool.py<br/>行の割り振り"]
  browser["browser.py<br/>共通ログイン・待機"]
  stop["stop_control.py<br/>停止判定"]
  errors["errors.py<br/>例外分類"]
  normalize["text_normalizer.py<br/>文字列整形"]
  config["tool_config.py<br/>設定ロード"]
  env["environment.py<br/>環境変数"]
  sheets["lottery_sheets.py<br/>認証・Sheets I/O"]
  progress["lottery_progress.py<br/>進捗管理"]
  registry["tool_registry.py<br/>ツール定義"]

  tools --> support
  tools --> runtime
  tools --> worker
  tools --> pool
  tools --> browser
  tools --> stop
  tools --> normalize
  tools --> config
  runtime --> pool
  runtime --> sheets
  runtime --> progress
  runtime -. 旧importの互換 .-> worker
  runtime -. 旧importの互換 .-> stop
  worker --> errors
  pool --> stop
  browser --> errors
  browser --> env
  config --> env
  config --> registry
```

具体的なブラウザ・取得関数は各ツールがワーカーに渡します。
`lottery_common.py` は旧import互換だけの窓口で、実装の依存先としては使用しません。

## 依存方向のルール

- `app/launcher.py` は入口。業務ロジックは置かない。
- `app/launcher_web/` は表示とユーザー操作だけ。実行判断は `launcher_core` に寄せる。
- `launcher_core` はランチャーの設定、検証、実行制御、診断を担当する。
- `app/tools/` は各業務ツールの処理本体を担当する。
- `app/core/` は複数ツールで使う共通処理を担当する。
- ツール一覧、出力範囲、進捗名、説明文は `app/tool_registry.py` を単一情報源にする。
- `tools` から `launcher_core` へは依存させない。ツール単体でも `--run-tool` で動く状態を保つ。
- `core` から具体的なUIへは依存させない。

## 変更時の目安

- ランチャー画面の見た目を変える: `app/launcher_web/style.css`
- ランチャー画面の表示要素を変える: `app/launcher_web/index.html`
- Web UIの操作ロジックを変える: `app/launcher_web/app.js`
- 実行前チェックや確認文を変える: `app/launcher_core/run_context.py`
- 実行中の停止/強制停止/進捗反映を変える: `app/launcher_core/run_controller.py`
- 設定項目や保存/復旧を変える: `app/launcher_core/settings_store.py`
- ツール名、説明、出力範囲、進捗シート名を変える: `app/tool_registry.py`
- Selenium共通処理を変える: `app/core/browser.py`
- 1アカウントの再試行を変える: `app/core/account_worker.py`
- ワーカー割り振りを変える: `app/core/worker_pool.py`
- ツール内の停止判定を変える: `app/core/stop_control.py`
- Sheets入出力を変える: `app/core/lottery_sheets.py`
- 個別業務の挙動を変える: `app/tools/*.py`
