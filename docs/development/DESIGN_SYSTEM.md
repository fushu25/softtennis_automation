# コート抽選の画面仕様（ライト固定）

2026年12月12日改訂。全画面の基準は[アカウント管理のライト版](diagrams/account-due-light.png)と[月次①のライト版](diagrams/account-month-light.png)。以下は改修後の目標。現行の [design_system.css](../../app/launcher_web/design_system.css) にある共通変数を更新し、個別画面に独自色を足さない。OSの設定にかかわらず、フォーム、ダイアログ、ログを含めてライトで統一する（ルートに `color-scheme: light`）。

---

## 1. 設計方針（Operate Mode / デスクトップ業務台帳）

- **対象環境**: PC デスクトップアプリ（標準 `1200×900`、最小 `960×720`）。
- **最初に見る情報**　月ごとの申込みでは利用月・現在の工程・次の主操作を明確にする。通年のアカウント管理では名簿・依頼対象者が中心。月選択を持ち込まない。集計は表の見出し近くに短く併記し、同じ数字や説明を繰り返さない。
- **状態の分離**: 「人の状態（利用可能 / 対象外 / 要確認・期限）」と「作業の状態（依頼未・済 / 名簿反映待ち / 競合）」を別の列・別の意味トーンで示す。
- **過剰装飾の禁止**: グラデーション背景、ぼかしガラスカード、多層ネストカード、片側だけのアクセントバー、装飾絵文字アイコンを使わない。アイコンは線画 SVG（`1.75px` ストローク統一）を用いる。

---

## 2. カラーパレット（通常文字のコントラスト目標 4.5 対 1 以上）

| 用途 | CSS 変数 | 値 | 備考 |
| --- | --- | --- | --- |
| アプリ背景 | `--bg-canvas` | `#F6F8F3` | 淡い緑がかった白 |
| 表の見出し | `--bg-subtle` | `#F6F8F3` | 上部ナビと表の本文は白 |
| カード・テーブル面 | `--bg-surface` | `#FFFFFF` | 情報カード・テーブル本体・モーダル |
| ホバー行・選択前反応 | `--bg-hover` | `#F2F4EE` | テーブル行・選択可能要素のホバー |
| 罫線（標準 / 強調） | `--border` / `--border-strong` | `#D9E1D8` / `#7B897E` | 表は細い横線。強調は入力境界などに限定 |
| 文字（主 / 副 / 補足） | `--text-primary` / `--text-secondary` / `--text-muted` | `#192B22` / `#596A5E` / `#596A5E` | 日付・残日数は通常の文字と同じ書体 |
| 主操作 | `--brand` / `--brand-hover` | `#295736` / `#195034` | 主ボタンと選択中タブの下線 |
| 選択中 | `--brand-soft` | `#E3EEDF` | 業務切替の選択面、件数の背景 |
| フォーカスリング | `--focus-ring` | `#1D56A5` | `:focus-visible` で `2px` アウトライン明示 |
| 完了・依頼済み | `--success` / `--success-bg` | `#2A593B` / `#E3EEDF` | 依頼済みと更新完了は文言で区別 |
| 注意（未依頼・暫定・反映待ち） | `--warning` / `--warning-bg` | `#924E13` / `#FFF0DB` |  |
| 危険（期限切れ・停止・競合・削除） | `--danger` / `--danger-bg` | `#B42318` / `#FDECEC` |  |
| 情報（参考通知） | `--info` / `--info-bg` | `#1D56A5` / `#EAF1FC` | 常設の説明には使わない |
| 実行ログ領域 | `--log-bg` / `--log-text` / `--log-muted` | `#FFFFFF` / `#192B22` / `#596A5E` | 警告やエラーもライト背景で確認する |

---

## 3. タイポグラフィ

- **UI フォント（`--font-ui`）**: `"Hiragino Sans", "Hiragino Kaku Gothic ProN", "Yu Gothic UI", "Meiryo", "Noto Sans JP", sans-serif`
- **データ・数値等幅（`--font-mono`）**: `"SF Mono", "JetBrains Mono", Menlo, Consolas, monospace`（`font-variant-numeric: tabular-nums;` を会員番号・日付・残り日数・票数に適用）
- **サイズスケール**:
  - `--text-xs`: `11px`（表見出し補足・タイムスタンプ・ヒント）
  - `--text-sm`: `12px`（標準フォーム・補助ボタン・バッジ）
  - `--text-base`: `13px`（テーブルセル。通常の本文は14px）
  - `--text-md`: `15px`（セクション見出し）
  - `--text-lg`: `18px`（業務名・重要な数値）
  - `--text-xl`: `22px`（画面タイトル）

---

## 4. 余白・角丸・共通コンポーネント

- **余白スケール**: `--space-1` (`4px`), `--space-2` (`8px`), `--space-3` (`12px`), `--space-4` (`16px`), `--space-5` (`24px`), `--space-6` (`32px`)
- **角丸**　小さな状態表示は7px、ボタンは9px、白い表は12px。本文の左右は24〜30px、見出しと表の間は16px、セルは上下12〜13px・左右16pxを目安にする。表やヘッダーに影を重ねない。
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
