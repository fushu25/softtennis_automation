# デザインシステム仕様（Court Ledger / ウォームライト基調）

2026年12月12日策定。次期「抽選ツール ランチャー」の全画面（アカウント管理・月次①〜⑪）で共通使用するデザインシステム。
今後 ② 以降の画面を追加・改修する際は、必ず [design_system.css](../../app/launcher_web/design_system.css) の CSS 変数と共通コンポーネントを使用し、個別の直書き色や別ルールのボタンを作らないこと。

---

## 1. 設計方針（Operate Mode / デスクトップ業務台帳）

- **対象環境**: PC デスクトップアプリ（標準 `1200×900`、最小 `960×720`）。
- **初見・後任者への分かりやすさ**: 画面上部に「現在の利用月」「全体工程」「次に押すべき主操作 1 つ」を常時明確に配置する。
- **状態の分離**: 「人の状態（利用可能 / 対象外 / 要確認・期限）」と「作業の状態（依頼未・済 / 名簿反映待ち / 競合）」を別の列・別の意味トーンで示す。
- **過剰装飾の禁止**: グラデーション背景、ぼかしガラスカード、多層ネストカード、片側だけのアクセントバー、装飾絵文字アイコンを使わない。アイコンは線画 SVG（`1.75px` ストローク統一）を用いる。

---

## 2. カラーパレット（WCAG AA 準拠・コントラスト 4.5:1 以上）

| 用途 | CSS 変数 | 値 | 備考 |
| --- | --- | --- | --- |
| アプリ背景（ウォームキャンバス） | `--bg-canvas` | `#F5F5F0` | 長時間の台帳閲覧でも眩しくない暖色オフホワイト |
| 補助サーフェス（ナビ帯・集計帯） | `--bg-subtle` | `#ECECE5` | キャンバスより一段落ち着いたツールバー/サイド層 |
| カード・テーブル面 | `--bg-surface` | `#FFFFFF` | 情報カード・テーブル本体・モーダル |
| ホバー行・選択前反応 | `--bg-hover` | `#F2F4EE` | テーブル行・選択可能要素のホバー |
| 罫線（標準 / 強調） | `--border` / `--border-strong` | `#DDDCD3` / `#C6C4B8` | `1px solid` で境界を明確化 |
| 文字（主 / 副 / 補足） | `--text-primary` / `--text-secondary` / `--text-muted` | `#1A211C` / `#49544C` / `#626E65` | 濃炭色ベース。グレー文字は AA 基準を下回らない範囲のみ |
| ブランド主色（コートグリーン） | `--brand` / `--brand-hover` | `#226643` / `#195034` | 主ボタン・アクティブ工程のみに使用 |
| ブランド薄色 | `--brand-soft` | `#E6F2EB` | 選択中タブ・アクティブ行・誘導バナー背景 |
| フォーカスリング | `--focus-ring` | `#1D56A5` | `:focus-visible` で `2px` アウトライン明示 |
| 成功（利用可能・完了・反映済） | `--success` / `--success-bg` | `#1D6F42` / `#E7F4EC` |  |
| 注意（14日以内・暫定・反映待ち） | `--warning` / `--warning-bg` | `#9A5706` / `#FEF4DD` |  |
| 危険（期限切れ・停止・競合・削除） | `--danger` / `--danger-bg` | `#B42318` / `#FDECEC` |  |
| 情報（依頼済・参考通知） | `--info` / `--info-bg` | `#1D56A5` / `#EAF1FC` |  |
| 実行ログ領域 | `--log-bg` / `--log-text` | `#181C19` / `#E6E8E3` | ログターミナルのみ暗色背景で視認分離 |

---

## 3. タイポグラフィ

- **UI フォント（`--font-ui`）**: `"Hiragino Sans", "Hiragino Kaku Gothic ProN", "Yu Gothic UI", "Meiryo", "Noto Sans JP", sans-serif`
- **データ・数値等幅（`--font-mono`）**: `"SF Mono", "JetBrains Mono", Menlo, Consolas, monospace`（`font-variant-numeric: tabular-nums;` を会員番号・日付・残り日数・票数に適用）
- **サイズスケール**:
  - `--text-xs`: `11px`（表見出し補足・タイムスタンプ・ヒント）
  - `--text-sm`: `12px`（標準フォーム・補助ボタン・バッジ）
  - `--text-base`: `13.5px`（本文・テーブルセル標準）
  - `--text-md`: `15px`（セクション見出し）
  - `--text-lg`: `18px`（画面タイトル・KPI 数値）
  - `--text-xl`: `22px`（最上位サマリ数値）

---

## 4. 余白・角丸・共通コンポーネント

- **余白スケール**: `--space-1` (`4px`), `--space-2` (`8px`), `--space-3` (`12px`), `--space-4` (`16px`), `--space-5` (`24px`), `--space-6` (`32px`)
- **角丸**: `--radius-sm` (`6px`), `--radius-md` (`8px`), `--radius-lg` (`10px`)
- **共通クラス（`design_system.css`）**:
  - `.ds-btn` + `.ds-btn-primary` / `.ds-btn-secondary` / `.ds-btn-ghost` / `.ds-btn-danger` + `.ds-btn-sm` / `.ds-btn-md`
  - `.ds-badge`（`neutral` / `ok` / `warn` / `danger` / `info` / `brand`）— **1 セルあたり原則 1〜2 個まで**
  - `.ds-panel` / `.ds-panel-header`（フラットな `1px` 枠線面、ネストカード禁止）
  - `.ds-action-bar`（現在の状態要約＋次に押す主ボタン 1 つを配置）
  - `.ds-callout`（`info` / `warn` / `danger` / `ok` — 全幅枠線で左帯だけの強調はしない）
  - `.ds-table-wrap` / `.ds-table`（スティッキーヘッダ、`tabular-nums`、明確な選択/ホバー状態）
  - `.ds-field` / `.ds-input` / `.ds-select`（必ず `<label>` と関連付け、`:focus-visible` リング必須）
  - `.ds-modal-backdrop` / `.ds-modal`

---

## 5. アクセシビリティ・動作ルール

- キーボード操作（Tab / Enter / Esc）と `:focus-visible` の `2px` フォーカスリングを全操作要素で維持する。
- アイコン専用ボタンや非テキスト SVG には `aria-label` または `aria-hidden="true"` を付ける。
- `@media (prefers-reduced-motion: reduce)` でトランジションを無効化できるようにする。
- 状態・エラー・件数更新のライブ通知領域には `role="status"` / `aria-atomic="true"` を使う。
