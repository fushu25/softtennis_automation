# ビルド手順

この資料は、ソース修正を配布版アプリへ反映するための手順です。

## 前提
- Python 3 が入っていること
- Google Chrome が入っていること
- macOS版は `python3` コマンドを使う
- Windows版は `py -3` または `python` を使う

## 依存ライブラリ
macOS:

```bash
python3 -m pip install --upgrade pip
python3 -m pip install pyinstaller pywebview selenium beautifulsoup4 google-api-python-client google-auth
```

Windows:

```powershell
py -3 -m pip install --upgrade pip
py -3 -m pip install pyinstaller pywebview selenium beautifulsoup4 google-api-python-client google-auth
```

## 構文チェック
修正後は、まず構文チェックを実行します。

```bash
python3 -m compileall -q app
```

まとめて確認したい場合:

```bash
python3 app/scripts/check_project.py
```

このスクリプトは構文・import・共通処理の回帰テスト・ローカル子プロセスの停止テスト・`--run-tool`・Web UI資産・資料配置を確認します。実サイトや本番シートには接続しません。

実Chromeの空ページで停止まで確認する場合（macOS/Linux）:

```bash
LOTTERY_TEST_CHROMEDRIVER="/path/to/chromedriver" python3 -B app/scripts/check_lifecycle.py --chrome
```

Chromeと対応するバージョンのChromeDriverを指定します。通常起動しているChromeは操作しません。
ビルド済みアプリの実行モードを使って同じテストを行うには、`LOTTERY_TEST_EXECUTABLE` にアプリの実行ファイルの絶対パスも指定してください。

## macOSビルド
推奨:

```bash
python3 -m PyInstaller -y --distpath artifacts/dist --workpath artifacts/build packaging/抽選ツール.spec
```

または:

```bash
./packaging/build_macos.sh
```

出力:

```text
artifacts/dist/抽選ツール
artifacts/dist/抽選ツール.app
```

通常配布・通常起動で使うのは `artifacts/dist/抽選ツール.app` です。
`artifacts/dist/抽選ツール` は onedir 方式の内部確認用出力です。

ZIPで配布する場合は、ビルド・確認が終わってから作り直します。ビルドだけでは以前のZIPは更新されません。

```bash
ditto -c -k --sequesterRsrc --keepParent artifacts/dist/抽選ツール.app artifacts/dist/抽選ツール.new.zip
mv artifacts/dist/抽選ツール.new.zip artifacts/dist/抽選ツール.zip
```

## Windowsビルド
Windows PCのPowerShellで実行します。macOS上ではWindows用 `.exe` の実行確認はできないため、配布前の最終確認はWindows実機かWindows VMで行います。

```powershell
powershell -ExecutionPolicy Bypass -File packaging/build_windows.ps1
```

出力先は `artifacts/dist/抽選ツール/抽選ツール.exe` を確認してください。

## ビルド後の確認
macOSで最低限確認すること:

```bash
artifacts/dist/抽選ツール.app/Contents/MacOS/抽選ツール --run-tool tools/存在しない.py
```

期待結果:
- ランチャー画面は出ない
- `ファイルが見つかりません` と表示される
- 終了コードが `2` になる

この確認は、子プロセス実行モードが壊れていないかを見るためのものです。

通常起動の確認:

```bash
open artifacts/dist/抽選ツール.app
```

確認すること:
- ランチャーが開く
- ヘルプが表示できる
- 設定チェックが実行できる

Windowsで最低限確認すること:

```powershell
.\artifacts\dist\抽選ツール\抽選ツール.exe --run-tool tools/存在しない.py
```

期待結果:
- ランチャー画面は出ない
- `ファイルが見つかりません` と表示される
- 終了コードが `2` になる

通常起動の確認:

```powershell
.\artifacts\dist\抽選ツール\抽選ツール.exe
```

確認すること:
- ランチャーが開く
- ヘルプが表示できる
- 設定チェックが実行できる
- 少数行で `予約確認` などを実行し、出力シートと進捗シートが更新される

Windowsへ渡す前のチェックリスト:
- `artifacts\dist\抽選ツール\抽選ツール.exe` が存在する
- Google Chromeがインストールされている
- サービスアカウントJSONを安全な場所へ置いた
- ランチャー設定のJSONパス、入力ID、出力ID、入力範囲、出力範囲を確認した
- JSON内の `client_email` を入力/出力スプレッドシートへ編集者共有した
- 設定チェックが成功した
- 少数行テストでGoogle Sheetsへの書き込みまで確認した

## PyInstaller警告について
ビルド中に以下のような警告が出ることがあります。

```text
Failed to collect submodules for 'bs4.tests'
Failed to collect submodules for 'webview.platforms.android'
```

これはBeautifulSoupのテスト用モジュールやAndroid用webviewの収集失敗です。macOSアプリ本体には通常影響しません。

macOS版は `onedir` 方式で `.app` を作成します。以前の `onefile + .app` 構成で出ていた警告は避ける構成です。

## 新しいファイルを追加した場合
通常importされるPythonモジュールはPyInstallerが自動で収集します。

`app/tools/`、`app/core/`、`app/launcher_web/`、`app/launcher_ui.html` などをデータとして読み込む場合は、`packaging/抽選ツール.spec` の `datas` に含める必要があります。

確認する場所:
- `packaging/抽選ツール.spec`
- `packaging/build_macos.sh`
- `packaging/build_windows.ps1`

`app/tools/*.py`、`app/core/*.py`、`app/launcher_web/*` は現在のspecで自動的にdataへ含めます。サブフォルダを追加した場合は `datas` の収集対象を広げてください。

動的importされる新しいPythonモジュールを追加してPyInstallerが拾えない場合は、hidden importまたはdataとして追加してください。

## 生成物の整理
ビルド後に配布物だけ残したい場合、以下は削除して問題ありません。

```bash
rm -rf artifacts/build
find app -type d -name __pycache__ -prune -exec rm -rf {} +
find . -name .DS_Store -delete
```

配布に使う `artifacts/dist/抽選ツール.app` と `artifacts/dist/抽選ツール/抽選ツール.exe` は残してください。

## よくある失敗
### 修正がアプリに反映されない
原因:
- ソースだけ直して、`artifacts/dist/抽選ツール.app` を再ビルドしていない。
- 古いランチャーを起動したままにしている。

対応:
1. `python3 -m PyInstaller -y --distpath artifacts/dist --workpath artifacts/build packaging/抽選ツール.spec`
2. ランチャーを終了
3. `artifacts/dist/抽選ツール.app` を起動し直す

### Google APIライブラリがない
対応:

```bash
python3 -m pip install google-api-python-client google-auth
```

### Selenium / Chrome関連で失敗する
確認:
- Chromeがインストールされているか
- Chromeが古すぎないか
- ネットワークが使えるか

Selenium ManagerでDriver取得に失敗する環境では、chromedriverをPATHに入れてください。
