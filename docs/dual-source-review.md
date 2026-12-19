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
