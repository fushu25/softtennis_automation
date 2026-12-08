# 抽選ツール ランチャー

都営公園の施設予約システムを自動操作するためのフォルダです。

このフォルダを初めて受け取った人は、まずこのREADMEを上から読んでください。日常運用だけなら、コードを読む必要はありません。

## まず開くもの

1. [引き継ぎ教科書PDF](docs/handoff/assets/抽選ツール_引き継ぎ教科書.pdf)
   配布当時の使い方をまとめた参考資料です。最新の設定・停止方法はこのREADMEとドキュメント入口を参照してください。

2. 配布版アプリ
   - macOS: `artifacts/dist/抽選ツール.app`
   - Windows: `artifacts/dist/抽選ツール/抽選ツール.exe`

   普段は配布版アプリを開きます。Windows版の `.exe` がない場合は、Windows PCでビルドが必要です。

3. [ドキュメント入口](docs/README.md)
   トラブル対応、シート形式、ビルド手順、構成図などへの入口です。

## このツールでできること（v2 オールインワン）

1. **アカウント台帳管理**（会員番号・名義人・期限・ペナルティ管理、CSV / Excel / 旧Google Sheets からの移行取込）
2. **月次計画 & 必要票数計算**（練習日設定 → 申込数取得 → 夕方・夜の必要票数を自動計算）
3. **制約付き自動割り振り**（1名義最大2票、同一名義×同時間帯重複禁止、夜用温存、手動調整）
4. **自動操作実行**（抽選申し込み / 申込数取得 / 抽選当落 / 当選確定［DOM採取・安全ガード付］ / 予約確認 / 申し込み内容確認 / アカウント期限確認）
5. **結果閲覧 & CSV出力**（日別確保面数の集計、結果クリア）
6. **GitHub Releases 自動配信・ワンクリック更新**（`fushu25/softtennis_automation`）

既定ではローカル SQLite（`~/Documents/抽選申込ツール/court_reserve.db`）で完結し、Google スプレッドシートやサービスアカウント JSON なしでも動作します（設定から旧 Google Sheets モードへの切替や移行取込も可能）。

## 動かす前に必要なもの

- Google Chrome
- インターネット接続
- 配布版アプリ
  - macOS: `artifacts/dist/抽選ツール.app`
  - Windows: `artifacts/dist/抽選ツール/抽選ツール.exe`

※ Google Sheets からの移行や旧モードを使う場合のみ、サービスアカウントJSONが必要です。JSONは鍵ファイルのため Git・メール・公開フォルダには置かないでください。

## 初回セットアップ

1. 配布版アプリを起動する。
   - macOS: `artifacts/dist/抽選ツール.app`
   - Windows: `artifacts/dist/抽選ツール/抽選ツール.exe`
2. 右上の「設定」を開く。
3. 以下を確認する。
   - サービスアカウントJSON
   - 入力シートID
   - 入力範囲
   - 出力シートID
   - 出力範囲
4. 「設定チェック」を実行する。
5. 少数行で `予約確認` などを実行し、出力シートへ書き込まれることを確認する。

シートID欄にはGoogle SheetsのURLを貼っても、自動でID部分を取り出します。

## Windowsで初めて使う場合

Windowsで引き継ぐ場合は、まず `artifacts/dist/抽選ツール/抽選ツール.exe` が存在するか確認してください。

### `.exe` がある場合

1. Google Chromeをインストールする。
2. サービスアカウントJSONを安全な場所に置く。
   - 例: `C:\Users\<ユーザー名>\Documents\抽選申込ツール\service-account.json`
3. `artifacts/dist/抽選ツール/抽選ツール.exe` を起動する。
4. 「設定」でJSONパス、入力シートID、出力シートID、入力範囲、出力範囲を確認する。
5. 「設定チェック」を実行する。
6. 少数行で `予約確認` などを実行し、出力シートと進捗シートが更新されることを確認する。

### `.exe` がない場合

Windows PCでPowerShellを開き、このフォルダ直下で以下を実行します。

```powershell
powershell -ExecutionPolicy Bypass -File packaging/build_windows.ps1
```

作成されるファイル:

```text
artifacts\dist\抽選ツール\抽選ツール.exe
```

ビルド後は、以下で最低限の起動確認をします。

```powershell
.\artifacts\dist\抽選ツール\抽選ツール.exe --run-tool tools/存在しない.py
```

期待結果:

- ランチャー画面は出ない
- `ファイルが見つかりません` と表示される
- 終了コードが `2` になる

その後、通常どおり `.exe` を起動して設定チェックと少数行テストを行います。

## 使用するシートやGoogleアカウントを変える場合

ここでいうGoogleアカウントは、Google Sheets APIで使うサービスアカウントのことです。施設予約サイトの会員番号/パスワードはGoogleのJSONとは別で、Google Sheets上の入力データとして扱います。

### シートだけ変える場合

JSONを取り直す必要はありません。今使っているサービスアカウントを新しいスプレッドシートへ共有し、ランチャー設定を変更します。

1. 今使っているサービスアカウントJSONを開き、`client_email` を確認する。
2. 新しい入力スプレッドシートと出力スプレッドシートを、その `client_email` に共有する。
   - 出力や進捗シートを書き込むため、通常は編集者権限にします。
3. ランチャー右上の「設定」を開く。
4. 入力シートID、入力範囲、出力シートID、出力範囲を新しいシートに合わせる。
5. 「設定チェック」を実行する。
6. 少数行で `予約確認` などを実行し、出力シートと進捗シートが更新されることを確認する。

### Google Cloudの管理アカウントやサービスアカウントを変える場合

この場合はJSONを取り直します。

1. 新しい管理者のGoogleアカウントでGoogle Cloudに入る。
2. 既存プロジェクトを使うか、新しいGoogle Cloudプロジェクトを作る。
3. Google Sheets APIを有効化する。
4. サービスアカウントを作成する。
5. サービスアカウントのキーをJSON形式で作成し、ダウンロードする。
   - JSONキーは後から同じものを再ダウンロードできません。安全な場所に保管してください。
6. JSON内の `client_email` を確認する。
7. 使用する入力/出力スプレッドシートを、その `client_email` に編集者共有する。
8. ランチャーの「設定」でサービスアカウントJSONのパスとシートID/範囲を差し替える。
9. 「設定チェック」を実行する。
10. 少数行で実行し、Google Sheetsへの書き込みまで確認する。

古いJSONを使わなくなる場合は、Google Cloud側で古いキーを無効化または削除し、スプレッドシート共有から古い `client_email` を外します。

公式資料:

- Google Workspace API有効化: https://developers.google.com/workspace/guides/enable-apis
- サービスアカウント作成: https://cloud.google.com/iam/docs/service-accounts-create
- サービスアカウントキー作成/削除: https://cloud.google.com/iam/docs/keys-create-delete
- Google Drive/Sheets共有: https://support.google.com/docs/answer/2494822

## 普段の使い方

1. Google Sheets側で入力データを準備する。
2. ランチャーを起動する。
3. 同時実行数を選ぶ。
4. 実行したいツールのボタンを押す。
5. 実行確認の内容を確認して開始する。
6. 進捗バーと実行ログを確認する。

`申込数取得` は、実行前に `夕方のみ`、`夜のみ`、`両方` を選びます。

## よく使うシート

- `出力一部!A:K`
  抽選申し込み、抽選当落、予約確認、申し込み内容確認、アカウント期限確認の入力。

- `申し込み数用`
  申込数取得で使うシート。`J3/J4` に会員番号/パスワードを入れます。

- `_*_進捗`
  実行途中の復旧用シートです。基本的に手で編集しません。

詳しい列の意味は [シート形式](docs/operations/SHEETS_FORMAT.md) を確認してください。

## 止まったとき

- サイト混雑や一時的な通信エラーは、時間を置いて再実行します。
- 途中でPCが落ちた場合も、同じツールを再実行します。DONE/SKIP済みは自動で飛ばされます。
- 止めたいときは、ランチャーの「停止」を使います。必要な場合だけ「強制停止」を使います。
- 強制停止は、このツール実行で起動した関連プロセスを終了します。通常のChromeは対象にしません。
- 停止時は保存済みの進捗を保持します。ランチャーが「待機中」に戻ってから再実行してください。

詳しくは [トラブル対応](docs/operations/TROUBLESHOOTING.md) を見てください。

## フォルダの見方

- `app/`
  ツール本体のコード。日常運用では触りません。

- `artifacts/dist/`
  配布アプリの出力先。macOSは `.app`、Windowsは `.exe` を置きます。

- `docs/`
  引き継ぎ、運用、開発向け資料。

- `packaging/`
  配布版アプリを作るための設定。

## 開発・修正する人へ

コードの読む順番と変更場所は [共通処理の地図](app/core/README.md) を参照してください。
共通処理の動作チェックは実サイトや実シートに接続せず、次の検査コマンドに含まれています。

開発中は以下でランチャーを起動できます。

```bash
python3 app/launcher.py
```

修正後は最低限、以下を実行してください。

```bash
python3 app/scripts/check_project.py
```

配布版アプリに反映するには再ビルドが必要です。

macOS:

```bash
python3 -m PyInstaller -y --distpath artifacts/dist --workpath artifacts/build packaging/抽選ツール.spec
```

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File packaging/build_windows.ps1
```

詳しくは [ビルド手順](docs/development/BUILD.md) を見てください。
