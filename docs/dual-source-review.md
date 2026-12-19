# BWIKI + GameWith 収集元移行（第1段階：オフライン候補統合）

2026-12-19 JST。ユーザーの12/18指示に基づき、モンスト公式を新しい収集元から除外。攻略Labの明示拒否も尊重し、新しい収集元への切替を検討する。

## 入力・出力契約

- 怪物弹珠BWIKI: https://wiki.biligame.com/gwdz/ （図鑑No.、日本語正式名、形態、属性、進化前を含むアイコン参照）。
- GameWith: https://xn--eckwa2aa3a9c8j8bve9d.gamewith.jp/ （日本語正式名、種族、撃種、戦型、性能・入手方法）。
- どちらも利用条件・権利・各HTML/画像ホストのrobots・負荷制御を確認した許可済み経路から取得・正規化したデータを入力する。今回のスクリプトはHTTP要求、画像ダウンロード、公開・保存済みレコード変更を一切行わない。未承認の自動収集は開始しない。
- 2つのJSONはそれぞれ `{"characters":[...]}`。各要素はCollectorのフィールド名に正規化済みとする。BWIKIは整数dexNo、name（日本語正式名）、formation、element、source_urlが必須。GameWithはdexNoのみ省略可（記事番号と図鑑番号を混同しない）。画像はBWIKIの該当形態に明示されたURLだけをimage_sourceに設定する。画像ファイル自体・由来・許可は別途検証。
- race/shot/battleType/rarity、stats、statsWithTasu、statsWithGauge、abilityRows、pageMetadataは任意。欠損は省略/null。空のアビリティ配列は明示確認済みの「なし」に限る。数値は必ず表示基準を合わせ、3項目の数値を1行として扱う。statsはタス前のLv極/Lv120とタス最大値、statsWithTasuはタス強化後、statsWithGaugeはタス強化かつゲージ成功後。ゲージ攻撃力から未表示の通常攻撃力を推定しない。中国語の性能語彙は確認済みの日本語辞書で正規化してから渡す。
- 正式名（NFKC、空白差のみ吸収）＋形態が両方で一意、属性が一致、BWIKIのdexNoが一意、GameWithにもdexNoがある場合は一致を要求する。番号順や短い名前だけ、掲載ページの一致だけでは分岐を決めない。
- 項目別出典URLと出典種別を残す。同一表示基準の値が異なる場合は該当フィールドを欠損・要確認へ。片方にしかない値は出典を残して候補に追加。曖昧/未一致/不正レコードはreview/errorsへ隔離。
- 出力は別ディレクトリのレビュー専用JSON（常にpublishable=false）。既存レコード、収集キュー、画像、認識pack、アプリや保存領域に直接適用しない。出力先がcatalog/なら拒否する。既存ファイルを上書きしない。

```sh
python scripts/source_merge.py --bwiki review-input/bwiki.json \
  --gamewith review-input/gamewith.json --output review-output/merged.json
python -m unittest discover -s scripts -p 'test_full_source_merge.py' -v
```

## 検証と後続のゲート

- 公開情報の少数例を目視確認：BWIKIの鮮血・誓いのページからスカーレットの9598、9599、9600を特定。GameWith記事595121の3つの詳細見出しと種族・撃種・戦型・属性・レア度を照合。手動で正規化した一時入力の3形態すべてをマージ確認。BWIKIの攻撃力はゲージ込みの表示例があり、GameWithの通常タス後/ゲージ成功欄と分けると2終端のLv120ゲージ値が一致。未掲載のタス前行は埋めない。実際の画像は未取得・未検証。
- 16件の合成オフライン検査：分岐、進化前、No.未掲載、重複、別属性、別形態、出典ホスト、欠損、数値基準、競合、既存入力非破壊。
- 今回の実装は正規化済み入力の統合・検証基盤。生HTMLパーサー、実際の自動通信、全図鑑収集は未実装かつ未検証。収集許可後、取得元ごとのポリシーと独立したバックオフを実装し、実HTML/画像を少数検証してから段階的に収集する。
- 下流の `nuvell-preview/tools/plan-terminal-forms.py` と `build-recognition-index.py` は攻略Lab URL/フラグメントに依存する。旧URLは過去の出典としてそのまま残し、安定した図鑑No.と検証済みの進化関係を別フィールドで扱う。新サイトのURLを旧URLに偽装しない。分類、詳細変換、増分適用、ローカル画像の寸法/切り抜き、認識packの一致と回帰検査まで接続する前に本番配布しない。
- GameWithの公開利用規約 https://gamewith.jp/terms は過大な負荷・権利侵害等を禁止。BWIKIおよび画像CDNのrobotsと画像再利用許諾、GameWithのモンストサブドメインのrobots・利用条件は未確認。過去のGameWith CDN robots 403 も尊重。許可を確認できない場合は許可済みの素材・エクスポートを用いたレビューを継続する。

## 第2段階：ローカル正規化と既存カタログへの非破壊接続（2026-12-19）

BWIKIの共通規約 https://wiki.biligame.com/wiki/WIKI社区规则 の「使用规则」「知识产权」を確認。ゲーム別の別規定が優先される例外はあるが、外部転載は原則として権利者の許可と出典表示が必要。ゲーム素材の権利は別途確認する。怪物弹珠個別板の例外・両サイトの自動取得許可、各取得ホストのrobotsは未確認。未許諾素材の再配布・大量取得を開始しない。

### 正規化（source_normalize.py）

許可済み資料から形態ごとに整理したローカルJSONだけを入力する。生HTMLの自動抽出ではない。入力は `{"characters":[...]}`。主なフィールドは `name_ja`（掲載された日本語正式名）、`formation`、`element`、BWIKIの `dexNo`、`source_url`、必要に応じて `image_source`、`race`、`shot`、`battleType`、`rarity`、`acquisition`、`abilities`（base/gauge/connect/shot/assistの明示アイテム配列）、`statRows`（各行 level、basis、hp、attack、speed）とする。basis は raw / bonus / with_tasu / gauge_with_tasu。最大LV表示だけでbasisを決めない。未対応語彙・不明な取得方法・数値の基準は未解決とし、他方で補完できても警告を保存。未対応アビリティが含まれるグループを完全な一覧と偽らない。失敗した行の同一性もマージ時の重複検査に渡す。

```sh
python scripts/source_normalize.py --source bwiki --input review-input/bwiki-reviewed.json --output review-data/bwiki.json
python scripts/source_normalize.py --source gamewith --input review-input/gamewith-reviewed.json --output review-data/gamewith.json
python scripts/source_merge.py --bwiki review-data/bwiki.json --gamewith review-data/gamewith.json --output review-output/merged.json
```

### 進化と画像の統合レビュー（source_review_bridge.py）

既存previewの `catalog/terminal-candidate` を読み取り専用で指定。manifestと全detailsの対応・歴史No.の承認済みretiredToを検証する。旧出典を新URLに置き換えず、同じNo.の身元・属性・形態等の競合を隔離。収集元ページが同じ、同じ名前、No.が隣接するだけでは進化関係と見なさない。別ファイルの明示レビュー済みの進化辺を入力する（例では架空の番号/URL）。
`[{"from":101,"to":102,"kind":"evolution","reviewed":true,"evidence":[{"source":"bwiki","url":"https://wiki.biligame.com/gwdz/Test","from":101,"to":102}]}]`
出典・対象・段階・属性・入手方法が確認できない辺、重複や同段階の絵違い推定は隔離する。複数終端の分岐をすべてレビュー候補として残す。画像検査は別途許可済みのローカル画像を入力したときにファイル形式/寸法/ハッシュを読み取り比較するだけ。既存アイコンは変更しない。これは画像一致・認識精度・利用許諾を証明するものではない。

```sh
python scripts/source_review_bridge.py --catalog /path/to/preview/catalog/terminal-candidate --staged review-output/merged.json --relationships review-input/reviewed-relationships.json --output review-output/bridge.json
# オプション: --proposed-icons /path/to/authorized/local-icons (No.webp/png/jpg/jpeg)
python -m unittest discover -s scripts -p 'test_full_source*.py' -v
```

出力は非公開レビュー用のみ。既存プレビューのplanner・apply・classification・認識pack・本番I/Oには未接続。実地の資料としてBWIKI/GameWithのスカーレット9598–9600の公開事実を手作業で正規化し、実際のpreview 0095 detail shardの既存66体を保持したまま9598→9599/9600の2分岐をレビュー候補として確認した。画像は未取得で、素のステータス不足も残る。現行terminal_detail.pyにはタス未掲載時にタス後合計を拒否する前提があるため、直接掲載された合計値を正しく扱う契約変更とランタイム回帰の検証が次の課題。認識精度の確認は実画像を許可された形で取得できてからとする。

## 第3段階：通信ポリシー確認と少数ページの構造検査（2026-12-19）

ユーザーから両サイトに対する自動取得・利用の許可取得済みとの報告を受けた（許諾内容の独立検証は未実施）。ゲーム素材の権利・表示条件も遵守する。旧収集元とモンスト公式は新規取得対象外。旧詳細・画像・日次収集の自動再開を無効化し、既存の進捗・取得済み資料・保留データは保持する。

- `source_access.py` は目的を明示した固定の User-Agent CharacterCatalogSync/1.0 を新規取得先に限って送信する。ブラウザや検索クローラーを装わない。旧識別子に対する拒否もローカル判定に含め、拒否回避に名称を使わない。許可済みのホスト・パスに限定し、リダイレクト・認証・Cookie・別経路の再試行は行わない。
- 各ホストのrobotsを独立確認。判定不能・拒否・HTTP 401/403・429・5xx・リダイレクト時は取得を停止し状態を保存。間隔は同一ホスト最低80秒か、より厳しいrobots条件。画像CDNの診断はパス接頭辞の判定にすぎず、各実画像の許可は別途必要。
- `source_layout_probe.py` は許可された場合のみ各詳細ホスト1ページの構造を確認。生HTML・素材のファイルは保存せず、図鑑番号/DOM構造/画像参照のみを報告する。画像は取得しない。
- 既存collect-fullワークフローの明示マーカー [diagnose new sources] を含む最初のpush実行のみ。再実行・定期取得は行わない（結果の状態はartifactとして保存）。次のネットワーク検証前に保存状態を復元し、停止条件を引き継ぐ必要がある。常時取得・自動適用・公開は未接続。

### 実測結果（2026-12-19 16:06 JST）

- CI [50457797402](https://github.com/mainnkrafuto-dev/nuvell-collector/actions/runs/50457797402) ジョブログおよびartifactを確認。robots 3件、詳細ページ2件、合計5リクエスト、画像0件。BWIKIおよびGameWithの詳細ホストでHTTP200のrobots確認・詳細ページ構造検査が成功。
- BWIKI鮮血ページ：143873 bytes、`resp-tab-content` の図鑑No.9598/9599、進化前/後の表、Lv99/120の表示区分を確認。No.9600のアイコンは関連形態の参照のみであって、このページに9600の詳細があるとは見なさない。画像参照Q9598/Q9599/Q9600の掲載を確認。GameWith記事595121：341225 bytes、`#article-body` の各形態の `h2#status` と `q_shousai` / `q_shousai_status` の表を確認。重複IDや記事の要約欄と混同しない。
- 画像ホスト patchwiki.biligame.com のrobots HTTP404。404は明示的拒否とは断定しないが、今回の安全側の設計で取得を保留し、24時間の待機を設定。直接画像を取得していない。画像の許可・配信経路・画質の確認が残る。
- 初回診断CI50457719449は画像検証テストのPillow不足でネットワーク実行前に失敗。診断対象の標準ライブラリの21テストへ限定した修正90dfef411f203033c4b300523c9e1da0031965ab後は成功。別の既存offline validation [50457719403](https://github.com/mainnkrafuto-dev/nuvell-collector/actions/runs/50457719403) で全112単体テスト・既存監査成功。旧画像ワークフロー50457719481は実取得ステップがskipされた。
- artifact 17297333794 の実状態・報告JSONを `catalog/source-policy/progress.json` と `catalog/source-policy/diagnostic-report.json` に保存。今後の明示的な診断は開始前に保存状態を読み込む。これは生HTML・画像・カタログの配布候補ではない。自動収集は未開始。本番・テスターのデータは未変更。

## 第4段階：実HTMLの形態単位抽出・少数候補の統合

- source_html_extract.py：lxmlのネットワーク無効HTML解析、BWIKIのNo.＋星数＋形態の詳細ヘッダーとタブ/単一形態スコープ、Qlihuiの当該No.参照、正式日本語名・属性・撃種・戦型・種族・能力等を明示的な行から抽出。関連キャラのNo.やサマリーは採用しない。GameWithの#article-body内、重複するh2#statusを個別セクションとして処理し、q_shousai/q_shousai_statusに限定して詳細/合計値を取得。SS名・ターン/友情名・威力は別の事実候補として保持し、解説文は保存しない。
- 最大LV表だけではタス強化前後を断定しない。BWIKIのゲージアイコンの有無と同一形態・属性のGameWith明記値が一致した場合に限り基準を付与。それ以外の観測値は別途保持、未確認/不一致を明示する。GameWithのゲージ成功行のHP・速度は直前の明示タス後行と対応する場合に限り補完。確認済み対訳のみ追加し、未対応語彙や欠損を推測しない。
- source_sample_collect.py：前回の保存済みポリシー状態を必須とし、両詳細ホストのrobots＋BWIKI鮮血/誓約とGameWith595121の各記事のみ（最大5通信）。画像CDN・画像は取得しない。3形態の抽出範囲が揃わない場合は統合を保留。既存previewの固定版 e438e70493a15737369f71dc44e94ee322e90107 のmanifest/details全件に対し読み取り専用照合。自動公開・上書きはなし。明示pushマーカー [extract new sources] の初回のみ。artifactの状態を次回照合前に復元する。

### 初回実抽出と修正（2026-12-19）

- CI [50460412688](https://github.com/mainnkrafuto-dev/nuvell-collector/actions/runs/50460412688)：robots2件＋詳細3件の全通信成功、画像0。GameWithの3形態全部で日本語名・属性・種族・撃種・戦型・レア度・アビリティ、タス後値/ゲージ後値、SS名/ターン数・友情名/威力を抽出。BWIKI2ページはNo./星/形態と日本語名が同じthにあるため初期ヘッダー条件が一致せず0形態。統合を安全に停止。既存データは変更なし。全124単体検査CI [50460412689](https://github.com/mainnkrafuto-dev/nuvell-collector/actions/runs/50460412689) と旧監査成功。
- 実HTMLのヘッダー診断で判明した同一th内の日本語名に対応。合成検査追加。初回artifact17298073652の抽出事実と通信stateを保存し、BWIKI側の再検証に限り実ページを再取得（最大3通信）、GameWith側は検証済み3形態を再利用する。制限・待機を引き継ぐ。
- source_detail_projection.py：直接掲載合計値のレビュー専用表現。タス前/最大値を創作せず、取得根拠、直接掲載/合算確認済みの区別、ゲージ別値を保持。既存詳細のJSローダーは合計値と空のrawを同居させても読み込めることをローカル合成検査で確認。ただし既存公開変換の受入条件は変更せず、公開は保留。

### 再実測と手動証拠を分離したオフライン統合

- CI [50460812635](https://github.com/mainnkrafuto-dev/nuvell-collector/actions/runs/50460812635)：BWIKI robots1件＋詳細2件、通信3件成功、GameWithは前回の実抽出3形態を再利用。BWIKIも9598/9599/9600のNo.・形態・日本語名・種族・戦型・レア度・アビリティ・入手方法・各形態Qアイコン参照を自動取得。属性/撃種の画像ラベルと最大LV表は未抽出のため厳格な正規化で3形態とも隔離。既存全4485アクティブ＋履歴1体の読み込み検証成功、候補公開なし。CI [50460812611](https://github.com/mainnkrafuto-dev/nuvell-collector/actions/runs/50460812611) 全131テスト成功。artifact17299130266の状態と抽出事実を保存し、次回の通信待機を維持する。
- 実ページを目視した事実（BWIKI鮮血・誓約ページの9598/9599/9600の属性・撃種・最大Lv表）を sample-reviewed-evidence.json として独立保存。source_sample_replay.py はNo.＋正式名＋形態＋同一出典URLが一致し、欠損のみの場合にこのレビュー証拠を補う。実抽出の欠損を隠さず、reviewedSourceFieldsを明示。これを使う再生は通信0。既存0095 shardの66体を保持し、3形態統合・9598から2終端へのレビュー候補・フィールド競合0・直接掲載値とゲージ値の分離をローカル確認。全自動抽出成功ではない。
- BWIKIの画像ラベルはalt以外にMediaWikiのファイルタイトル/thumbnail名の正確なラベルも対応。同じ種族/戦型テーブルのスコープを限定したフォールバックを追加（合成テストのみ、実地再検証前）。最大LV表の自動読み取りは残件。ユーザーの許可報告を尊重しつつ画像CDNへの実画像アクセスは引き続き行わない。
- source_merge/normalizeでSS名/ターン数・友情名/威力のskillFactsを別群として検証・出典付き統合。解説文や旧形式の完全なabilityRowsを捏造しない。source_discovery_plan.pyを追加、確認済みNo.の新規優先、同一URLの形態単位取得重複抑止、不明/競合は隔離。最新版一覧から欠けた旧No.の自動削除は禁止、全図鑑網羅は未検証。通信なしでの全カタログ照合は既存offline validationの明示pushマーカー [replay source sample] で実行。

### 全カタログの非破壊照合完了（2026-12-19）

- Collector b06bbdd743a23a2d4234b4083f27336afe7e89d9 のオフラインCI [50461292187](https://github.com/mainnkrafuto-dev/nuvell-collector/actions/runs/50461292187) 成功、全143単体検査・既存監査（3987/欠損0）・全preview固定版照合。通信0、artifact17299400348の内容を取得し検証。スカーレット3形態9598/9599/9600の統合候補、既存全4485アクティブ・1履歴の保持、身元競合0、正規化エラー0、比較可能な能力・数値の競合0。明示レビュー済み進化関係9598→9599/9600を保持し自動個体登録/退役/公開は不可。候補3体のうち進化前は2終端選択レビュー、終端2体は新規形態レビュー。
- 実artifactのsummary/merged/bridge/detail-projection/frontierを catalog/source-policy/replay/ に保存。直接掲載値の合計/ゲージ区別とSS・友情の事実情報を保持。BWIKIの属性/撃種と最大LV表は今回手動確認の証拠補完を用いた。旧raw/Tasu必須や旧SS/友情行の契約、実画像の有無/画質/BOX認識精度は未解決。全自動の詳細取得・索引網羅・定期収集・公開は開始していない。今後の索引収集は新規No.を優先し、旧No.の一覧欠落を削除判断に使わない。旧収集/公式収集は再開しない。
