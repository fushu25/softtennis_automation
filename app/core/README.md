# 共通処理を読むときの地図

まず「何を変えたいか」でファイルを選んでください。全部を順番に読む必要はありません。
日常運用の入力範囲や同時実行数は、これまでどおりランチャーの設定で変更できます。

## どこに何を書く？

| 変えたいこと | ファイル | 主な入口 |
|---|---|---|
| ログイン、クリック、読み込み待ち | `browser.py` | `BaseBrowser.login_common` / `safe_get` |
| ログイン不可・接続断・一時エラーの区別 | `errors.py` | `LoginSkipError` / `is_network_error` |
| ツール内の停止要求・登録済みブラウザの終了 | `stop_control.py` | `StopController` / `create_stop_api` |
| 日付・時間・コート名の表記 | `text_normalizer.py` | `TextNormalizer` |
| 環境変数の読み方・不正値の扱い | `environment.py` | `env_int` / `env_str` / `env_path` |
| 設定の初期値・ツール別設定の組み立て | `tool_config.py` | `load_account_tool_config` |
| 1アカウントの再試行・ブラウザ復旧 | `account_worker.py` | `BrowserWorkerBase` / `SimpleAccountWorker` |
| 複数ワーカーへの行の割り振り | `worker_pool.py` | `run_workers` |
| 入力→復元→実行→出力の順序 | `tool_runtime.py` | `run_simple_account_tool` |
| シート認証・読み書き・API再試行 | `lottery_sheets.py` | `build_sheets_service` / `SheetsClient` |
| 完了記録・進捗バー・一時シートからの反映 | `lottery_progress.py` | `SimpleProgressTracker` / `LotteryProgressTracker` |

「ボタンで停止を要求する親ランチャー」と「要求を受け取るツール」は別プロセスです。
前者は `../launcher_core/run_controller.py` / `tool_process.py`、後者が `stop_control.py` です。
`stop_control.py` だけを変更しても、OS上の子孫プロセスの終了方法までは変わりません。
プロセスの所有範囲と回収は `../launcher_core/process_lifecycle.py` に集約しています。
macOS/Linuxは実行ごとに独立したプロセスグループ、Windowsの強制停止は対象PIDのツリーを使います。
通常のChromeを名前で探して終了する処理はありません。

## 予約確認を例に、読む順番

```text
tools/予約確認.py の main()
  └─ tool_config.py：実行設定を作る
  └─ tool_runtime.py：入力を読み、保存済み進捗を復元する
       └─ worker_pool.py：次の入力行を空いたワーカーに渡す
            └─ account_worker.py：ログイン→取得→記録、失敗時は再試行
                 ├─ browser.py：共通ログイン・ブラウザ操作
                 ├─ tools/予約確認.py：予約画面へ移動・予約一覧を読む
                 └─ lottery_progress.py → lottery_sheets.py：進捗を保存
       └─ lottery_progress.py → lottery_sheets.py：最終出力へ反映
```

`core` は特定の `tools` をimportしません。ツールが「ブラウザを作る関数」や
「1アカウント分を取得する関数」を渡すことで、共通処理から呼び出してもらいます。
`worker_pool.py` は抽選申込・期限・シートの列を知りません。行を配ることだけが仕事です。
入力がない場合や停止済みの場合にはブラウザを作りません。起動・終了に失敗した場合は
`WorkerPoolError` を呼び出し元へ返すため、単にスレッドが終わっただけで成功表示には進みません。
起動に失敗したワーカーが取り出した行はキューへ戻し、他のワーカーが処理できるようにします。

## 無理に共通化しないところ

- 抽選申し込みは希望単位の処理とDONE/SKIP/ERROR判定を `tools/抽選申し込み.py` に残す。
- 申込数取得はJ3/J4からの認証情報読込、カレンダー巡回、夕方/夜の更新を `tools/` に残す。
- アカウント期限確認はペナルティでも終了せず、停止期間と有効期限を取得する特別な流れを残す。
- 各ツールのHTML抽出、出力列順、ログアウト後の追加操作は違いがあるため、そのまま保持する。

似て見える処理でも「片方だけ違う理由」がある場合は、先にその理由を確認してください。

## 古い資料との対応

以前の `lottery_common.py` に入っていた実装は、上記の責務別ファイルに移しました。
`lottery_common.py` は旧importを壊さないための窓口で、実装のコピーはありません。
たとえば旧 `core.lottery_common.LoginSkipError` と新 `core.errors.LoginSkipError` は同じクラスです。

`tool_runtime.py` のワーカーは `account_worker.py`、並列実行は `worker_pool.py`、
STOP APIは `stop_control.py` へ移りました。旧名でのimportも互換用に残しています。
新しく書くコードは、表に載っている実装元から直接importしてください。

抽選申込みの確定処理は、サイト側が出す通常の確認アラートを既存の順番で処理しながら進みます。ブラウザ操作の基本待機は各ツールの `safe_click()`、`safe_send_keys()`、`safe_js()` と画面固有の `WebDriverWait` が担当します。サイト固有のアラートを共通処理で先回りして判定しないようにしてください。

## 変更後の確認

Codesフォルダで実行します。

```bash
python3 -B app/scripts/check_core.py
python3 -B app/scripts/check_lifecycle.py
python3 app/scripts/check_project.py
```

`check_core.py` はログイン例外、期限確認の特別分岐、再試行、停止フラグ、行の割り振り、
出力失敗時の進捗保持、旧importの互換性を検証します。実シートや実サイトには接続しません。
`check_lifecycle.py` は起動と停止の競合、起動失敗の伝播を検査します。macOS/Linuxでは
ローカルの検証用子プロセスを起動し、通常停止・強制停止・異常終了後の回収も確認します。
実Chromeの空ページ検証は `--chrome` を指定したときだけです（実サイトへはアクセスしません）。
`check_project.py` は両方の通常検証に加え、構文、起動入口、資料配置なども検査します。

業務ルール、通常時の待機時間、リトライ回数、UI、出力先は維持しています。
構造整理に続けて、以下の終了制御を改善しました。

- 停止フラグをシグナル処理内で直接ブラウザに渡さず、専用監視スレッドが受け取る。
- 停止時は各ブラウザを別々の終了スレッドで閉じる。1つの `quit()` 待ちで全体を止めない。
- 起動前・起動直後・再起動前・画面待機中に停止要求を確認する。
- 実行ごとの状態を `ToolRun` に保持し、起動途中の停止要求も起動直後に適用する。
- 停止時は一時進捗を残し、申込数取得では停止後に「取得不可」でシートを上書きしない。
- 親ツールが異常終了しても、macOS/Linuxでは同じ実行の残存プロセスを回収する。

検証はローカルの空ページ・検証用プロセスで実施します。実サイトや本番シートへの操作、
Windows実機の終了動作は別の検証です。Windows配布前には実機確認が必要です。

配布アプリはソース変更だけでは更新されません。反映には再ビルドが必要です。
