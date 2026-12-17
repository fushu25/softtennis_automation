# ドキュメント入口

`docs` は目的別に分けています。最初に読む資料だけ確認したい場合は、上から順に見てください。

## 次期アプリの設計
- [コート抽選の業務フロー](development/COURT_WORKFLOW.md)
  通年の名簿管理と、利用月ごとの11工程。各工程の判断、完了条件、途中で止まったときの再開先をまとめた設計案。
- [アカウント管理の画面設計と実装依頼](development/ACCOUNT_MANAGEMENT.md)
  固定名簿の読み込み、紹介者への更新依頼、確認結果の自動反映、月次①への引き渡し。末尾にAntigravity用の依頼文を掲載。
- [② コート・票数の決定](development/COURT_PLANNING.md)
  水・金の一括登録、公園の比較、夕方の票数調整、③へ渡す条件。実装時に使える検証例を掲載。
- [③ 申込先の割り振り](development/COURT_ALLOCATION.md)
  日時・公園別の確認、1人2票へのまとめ方、手動変更と固定、再計算の差分、④に渡す条件。末尾にAntigravity用の依頼文を掲載。
- [④〜⑪を体験する画面案](development/monthly-demo/index.html) と [Antigravityへの引き継ぎ](development/COURT_DELIVERY.md)
  ローカルでHTMLを開くと、外部送信なしで途中停止・再調整・当選分の手動選択を試せる。引き継ぎには実装順とテスト例を掲載。
- [④⑤ 夕方の申込みと照合](development/COURT_EXECUTION.md) ／ [⑥⑦ 23時の再調整](development/COURT_READJUSTMENT.md) ／ [⑧〜⑪ 当落から予約確認まで](development/COURT_RESULTS.md)
  各画面の操作と、結果が分からないときの再開先を具体例で確認できる。
- [共通デザイン](development/DESIGN_SYSTEM.md)
  アカウント管理・月次作業で共有する色、文字、表、ボタンと操作のルール。
- [月次①〜⑪の動作レビュー（2026年12月13日）](development/MONTHLY_REVIEW_20261213.md)
  架空の8票で見つかった実行・再開・照合の問題、追試方法、修正後の確認項目。
- [担当者の目線での再監査（2026年12月17日）](development/MONTHLY_REVIEW_20261217.md)
  不完全な一覧での再送・取消・当落判定、操作に迷う場面、改善点と追試方法。

## 引き継ぎ
- [抽選ツール_引き継ぎ教科書.pdf](handoff/assets/抽選ツール_引き継ぎ教科書.pdf)
  配布当時の運用説明をまとめたPDF。最新のコード配置・停止仕様は下記Markdown資料を参照。
- [HANDOFF.md](handoff/HANDOFF.md)
  保守担当者向けの全体引き継ぎメモ。
- [handoff/assets/](handoff/assets/)
  業務資料、参考テンプレ、過去説明資料。

## 運用
- [TROUBLESHOOTING.md](operations/TROUBLESHOOTING.md)
  エラー時の確認手順。
- [SHEETS_FORMAT.md](operations/SHEETS_FORMAT.md)
  Google Sheetsの列定義、入力範囲、出力範囲。

## 開発・保守
- [共通処理の地図](../app/core/README.md)
  「何を変えたいか」からファイルを選ぶ入口。実行の流れと検証手順も記載。
- [リファクタリング記録](development/REFACTORING.md)
  今回の変更範囲、維持した業務ルール、検証内容と未検証の範囲。
- [BUILD.md](development/BUILD.md)
  配布版アプリのビルド手順。
- [PROJECT_STRUCTURE.md](development/PROJECT_STRUCTURE.md)
  Codesフォルダ全体の構成ルール。
- [MODULE_STRUCTURE.md](development/MODULE_STRUCTURE.md)
  ソースコードのモジュール構成図。
- [TOOL_COMMON_MAP.md](development/TOOL_COMMON_MAP.md)
  `launcher_core`、`tools`、`core` の責務境界。
- [README_FILES.md](development/README_FILES.md)
  ファイル別の役割一覧。

## 生成スクリプト
- [build_handoff_pdf.py](handoff/build_handoff_pdf.py)
  引き継ぎ教科書PDFの再生成スクリプト。
