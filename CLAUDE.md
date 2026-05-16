# ppp — 国会記名投票・議員活動解析

国会議員ごとの国会活動 (採決・法案立案・選挙) を定量把握するためのデータ収集・分析基盤。
**バックエンドDB は Neo4j 一本** (SQL バックエンドは廃止)。

## ディレクトリ構成

```
ppp/
├── ppp/                          # Python パッケージ (共通モジュール)
│   ├── __init__.py
│   ├── graph.py                  # Neo4j 接続・スキーマ・取り込み・クエリ補助
│   ├── shugiin.py                # 衆議院 国会会議録API + 記名投票パーサ
│   ├── sangiin.py                # 参議院 押しボタン投票HTMLスクレイパ
│   ├── bills.py                  # 衆議院議案DB (kaiji/keika) スクレイパ
│   ├── elections.py              # 国会議員一覧 (現職) → 選挙データ生成
│   ├── categorize.py             # subject/title キーワード分類ルール
│   ├── parties.py                # 党名正規化辞書 + normalize_party / split_parties
│   └── queries.py                # 議員ベース集計関数 (Cypher)
├── tools/                        # CLI エントリポイント
│   ├── collect_votes.py          # 衆議院 記名投票 一括収集 → JSONL
│   ├── collect_sangiin_votes.py  # 参議院 押しボタン投票 一括収集 → JSONL
│   ├── collect_bills.py          # 衆議院議案 一括収集 → JSONL
│   ├── collect_elections.py      # 国会議員一覧 → 選挙 JSONL
│   ├── import_votes.py           # 衆議院 JSONL → Neo4j
│   ├── import_sangiin_votes.py   # 参議院 JSONL → Neo4j
│   ├── import_bills.py           # bills.jsonl → Neo4j
│   ├── import_elections.py       # elections.jsonl → Neo4j
│   ├── import_ministry_councils.py # data/ministry_councils.csv → Neo4j
│   ├── normalize_party_nodes.py # 党名 alias を canonical に統合 (Party / BELONGS_TO / VOTED.party / RAN_IN.party)
│   ├── categorize_votes.py       # Vote.category と OF_CATEGORY を埋める
│   ├── categorize_bills.py       # Bill.category と OF_CATEGORY を埋める
│   ├── link_votes_to_bills.py    # Vote.subject ⇔ Bill.title 突合 → :ON
│   ├── member_votes.py           # 議員別 採決履歴・立案法案・当落 (Cypher)
│   ├── fetch_kimei_votes.py      # 衆議院 プローブCLI (試行)
│   ├── fetch_sangiin_votes.py    # 参議院 プローブCLI (試行)
│   └── fetch_takaichi_speeches.py # 旧 高市発言取得スクリプト
├── data/                         # JSONL/CSV 出力先
│   ├── votes.jsonl               # 衆議院記名投票
│   ├── sangiin_votes.jsonl       # 参議院押しボタン投票
│   ├── bills.jsonl               # 衆議院議案DB スナップショット
│   ├── elections.jsonl           # 現職議員から導出した直近選挙データ
│   └── ministry_councils.csv     # 省庁×審議会 (手キュレーション)
├── docker-compose.yml            # Neo4j 5.26 Community
├── queries.cypher                # Neo4j サンプルクエリ集
└── pyproject.toml                # ppp パッケージ定義
```

## セットアップ

```bash
# 仮想環境は uv で管理
/home/nishioka/envs/python/base/bin/uv pip install -e .

# Neo4j 起動 (必須)
docker compose up -d
# → bolt://localhost:7687, http://localhost:7474 (neo4j / pppvotes)
```

## 典型ワークフロー

```bash
# === 採決データ ===
.venv/bin/python tools/collect_votes.py --n-meetings 300 -o data/votes.jsonl
.venv/bin/python tools/collect_sangiin_votes.py --sessions 217,219 -o data/sangiin_votes.jsonl
.venv/bin/python tools/import_votes.py
.venv/bin/python tools/import_sangiin_votes.py
.venv/bin/python tools/categorize_votes.py

# === 法案 / 立案省庁 / 審議会 ===
.venv/bin/python tools/collect_bills.py --sessions 215,217,219,221 -o data/bills.jsonl
.venv/bin/python tools/import_bills.py
.venv/bin/python tools/categorize_bills.py
.venv/bin/python tools/link_votes_to_bills.py        # Vote ↔ Bill 突合
.venv/bin/python tools/import_ministry_councils.py   # 静的 CSV

# === 選挙 (現職議員 = 直近の当選者のみ) ===
.venv/bin/python tools/collect_elections.py -o data/elections.jsonl
.venv/bin/python tools/import_elections.py

# === 分析 ===
.venv/bin/python tools/member_votes.py --member 高市早苗 --exclude-procedural --summary
.venv/bin/python tools/member_votes.py --member 重徳和彦 --bills
.venv/bin/python tools/member_votes.py --member 高市早苗 --elections
.venv/bin/python tools/member_votes.py --house 参議院 --category energy

# === Neo4j Browser でクエリ ===
# → http://localhost:7474 (neo4j / pppvotes) → queries.cypher を貼り付け
```

## データ構造 (Neo4j グラフモデル)

```
(Member {name})
(Vote {id, subject, date, house, session_no, category, vote_kind, result,
       vote_total, for_count, against_count, url, speech_order,
       meeting_issue_id, meeting_name, meeting_issue})
(Category {name}), (Party {name})
(Bill {id, kind, title, session_no, bill_no, status, submitted_date,
       voted_date, result, source_url, category})
(Ministry {name}), (Council {name})
(Election {id, kind, date, round, term_start, term_end})
(Constituency {id, name, kind})

(Member)-[:VOTED {position, party}]->(Vote)
(Member)-[:BELONGS_TO]->(Party)
(Vote)-[:OF_CATEGORY]->(Category)
(Bill)-[:OF_CATEGORY]->(Category)
(Member)-[:SUBMITTED {role}]->(Bill)
(Bill)-[:SUBMITTED_BY_PARTY]->(Party)
(Bill)-[:DRAFTED_BY]->(Ministry)
(Ministry)-[:HAS_COUNCIL]->(Council)
(Vote)-[:ON]->(Bill)
(Member)-[:RAN_IN {party, constituency, votes, vote_share, elected,
                   list_rank, status}]->(Election)
(Constituency)-[:OF_ELECTION]->(Election)
```

- `Vote.position`: `for` / `against` / `absent` (absent は参議院押しボタンの「投票なし」)
- `Vote.vote_kind`: `bill_or_resolution` / `pm_designation` / `sangiin_button`
- `Bill.kind`: `閣法` / `衆法` / `参法` / `条約` / `予算` / `承認` / `決議` / `規則` / `規程`
- `SUBMITTED.role`: `代表提出者` / `共同提出者` / `委員長提出`
- `Election.kind`: `衆院選` / `参院選`
- `Election.term_start` / `term_end`: その選挙の当選者の任期 (衆: 4年 or 次選挙前日、参: 6年)
- 一意制約: `Vote.id` / `Member.name` / `Category.name` / `Party.name` / `Bill.id` / `Ministry.name` / `Council.name` / `Election.id` / `Constituency.id`

### Vote.id 採番

- **衆議院**: `{meeting_issueID}:#{index}` (会議内 votes 配列の 0-based 位置。speech_order は PM 指名で衝突するため index を使う)
- **参議院**: `sangiin:{session}-{MMDD}-v{NNN}` (個別投票ページURLパスから)
  - フォールバック `sangiin:{session}-{date}`

### Bill.id 採番

`{session}-{kind_short}-{bill_no}` 例: `217-閣-1`, `215-衆-1`, `219-参-3`
kind_short: `閣` / `衆` / `参` (議案種類の頭字)

### Election.id 採番

`shu-{回次}` / `san-{回次}` 例: `shu-50` (2024-10-27), `san-26` (2022-07-10), `san-27` (2025-07-20)

### Constituency.id 採番

- 衆 小選挙区: `shu-小-{選挙区名}` (例: `shu-小-奈良2`)
- 衆 比例: `shu-比-{ブロック}` (例: `shu-比-近畿`)
- 参 選挙区: `san-選-{選挙区名}` (例: `san-選-鳥取・島根`)
- 参 比例: `san-比`

## 接続情報 (Neo4j)

環境変数 (CLI フラグ `--uri / --user / --password` でも上書き可):

```
NEO4J_URI       (既定: bolt://localhost:7687)
NEO4J_USER      (既定: neo4j)
NEO4J_PASSWORD  (既定: pppvotes)
```

## 党名正規化

党名の表記ゆれは `ppp/parties.py` の `PARTY_ALIASES` 辞書で **canonical 名に集約**。

```python
PARTY_ALIASES = {
  "自由民主党": ["自由民主党", "自由民主党・無所属の会", "自民党", "自民"],
  "立憲民主党": ["立憲民主党・無所属", "立憲民主・社民・無所属", ...],
  "日本維新の会": ["日本維新の会・教育無償化を実現する会", "日本維新の会", "維教", "維新"],
  ...
  "チームみらい": ["チームみらい", "みらい", "みら"],
  "中道改革連合": ["中道改革連合・無所属", "中道改革連合", "中道"],
  "ＮＨＫ党": ["ＮＨＫから国民を守る党", "ＮＨＫ党", ...],
}
```

- `normalize_party(raw)`: 完全一致のみ (部分一致は誤ヒット多発のため不採用)。マッチしなければ素通し。
- `split_parties("立憲民主党・無所属; れいわ新選組; 日本共産党")` → `["立憲民主党", "れいわ新選組", "日本共産党"]`。Bill 連名提出会派の分割に使う。
- 既存データに対しては `tools/normalize_party_nodes.py` を実行すれば alias Party ノードを canonical に統合 + BELONGS_TO / SUBMITTED_BY_PARTY / VOTED.party / RAN_IN.party を全部正規化する (冪等)。

`Bill.submitter_parties` は **連名を split + normalize したリスト** が入る。`(Bill)-[:SUBMITTED_BY_PARTY]->(Party)` も連名なら複数 Party に張られる。

## 重要な実装メモ

### 採決
- **衆議院は記名投票が稀** (大半は起立採決で個人別不記録)。procedural (不信任/解任/予算/PM指名) に偏る。
- **参議院は押しボタン式** で全議案・全議員賛否を記録。
- 衆議院氏名パーサは `君` で分割する (`君` + 全角空白3個 が名前間区切り)。
- 参議院 vote_ind.htm の `<TR>` 1行 = 1議案。同日複数議案は2行目以降が rowspan継承で TH なし。

### 法案
- 衆議院議案DB `shugiin.go.jp/internet/itdb_gian.nsf/html/gian/keika/{ID}.htm` (Shift_JIS) を縦長 2 列表でパース。
- **主管省は keika ページに無い** → 衆議院付託委員会名から `COMMITTEE_TO_MINISTRY` で推定 (閣法のみ)。
- 議案提出者は 1 行目の代表提出者のみ取得 (`〜君外○○名` の追従議員は名前未掲載)。
- 提出者名末尾の敬称「君」は `_parse_submitter()` で除去する (regex の最長一致で 「大塚 耕平**君**」 までキャプチャされる事故への防衛)。
- Bill.session_no は **提出回次** (継続審査で別セッションに持ち越されてもキーは不変)。

### 選挙と任期 (v1)
- 衆議院議員一覧 `/syu/{1..10}giin.htm` (Shift_JIS, 10ページ分) + 参議院議員一覧 `/giin/current/giin.htm` (UTF-8, JS リダイレクト)。
- `Election.term_start` = 投票日。`term_end` は **衆: 4年後** (次選挙日があればその前日)、**参: 6年後**。年フィルタは `term_start <= date(...) AND term_end >= date(...)` で書ける (`get_members_active_on(year)` / `member_votes.py --active-in YYYY`)。
- 参議院は **任期満了日 → 当選回次** を `SAN_TERM_END_TO_ROUND` でマップ。
- **落選候補者データは v1 スコープ外** (v2 で対応予定)。総務省 PDF (`shugiin50/main_content/000979134.pdf` 等) のパースが必要。

### 全般
- subject/title の自動分類は **PR優先制** (上から順に最初にマッチしたカテゴリを採用)。`classify()` は Vote と Bill の両方で再利用。
- ファイル取得は **random 0.3〜1.5秒 sleep** をかける (`polite_sleep()`)。
- 取り込みは **MERGE ベースで冪等**。同じ Vote.id / Bill.id / Election.id が既存ならぶら下がる関係を DELETE してから再投入。
- BELONGS_TO は次の 3 ソースから派生 (canonical 党名)。1 議員が複数党と関係を持つことを許容している:
  1. 参議院 VOTED.party (押しボタン投票時の所属会派)
  2. RAN_IN.party (現職議員一覧の所属会派)
  3. 単独党提出 Bill の SUBMITTED 議員 → 提出党
- Bill 連名提出者の所属党は誰がどの党かが判別できないので BELONGS_TO 派生からは外し、`(Bill)-[:SUBMITTED_BY_PARTY]->(Party)` で代替表現する。
- **参法 (参議院議員提出議案) の限界**: 衆議院議案DBの「議案提出会派」は衆議院視点なので **参法では空欄** になる → `SUBMITTED_BY_PARTY` が張れない → 単独党提出からの BELONGS_TO 派生でも救えない。過去議員 (例: 2024年に辞職した大塚耕平) は他の派生ソースにも該当しないため、BELONGS_TO が空のままになる。**参議院議案DBスクレイパ (v2) で解消予定**。

## ロードマップ

v1 で実装済 / 既知の制約 / v2 以降にやる事を整理する。

### v1 (実装済 — 2026-05 時点)

| 領域 | 取得範囲 | 注 |
|---|---|---|
| 衆議院 記名投票 | `ppp/shugiin.py` 経由で国会会議録 API から取得 | 衆議院は記名投票が稀 (起立採決は個人別不記録) |
| 参議院 押しボタン投票 | `ppp/sangiin.py` で `vote_ind.htm` HTML スクレイプ | 全議案・全議員賛否を記録 |
| 衆議院 議案 (Bill) | 衆議院議案DB `keika/{ID}.htm` (Shift_JIS) を縦長 2 列表でパース | 参法も衆議院DBに掲載されている |
| 議案 → 主管省 | 衆議院付託委員会名から `COMMITTEE_TO_MINISTRY` で推定 (閣法のみ) | keika ページに主管省フィールド無し。8〜9割は単一省 |
| 議案 → 提出者 | **代表提出者 1 名のみ** + 委員長提出 | 「○○君外○○名」の追従議員は HTML 上どこにも無い。`SUBMITTED` 445 件 (うち代表提出者 401 / 委員長提出 44) |
| 議案 → 提出会派 | `;` 区切り連名を分割 → 党名正規化 → `(Bill)-[:SUBMITTED_BY_PARTY]->(Party)` | 連名表記揺れは `ppp/parties.py` で吸収。**参法は衆議院議案DBで会派欄が空欄になるため `SUBMITTED_BY_PARTY` が張れない** (= 提出議員→党の派生も不能) |
| 議案 → カテゴリ | `categorize.py:classify()` で title を分類 | Vote と共通ルール |
| 選挙 (Election) | **当選者のみ**: 衆議院議員一覧 10 ページ + 参議院議員一覧 | v1 は現職者のみ。落選者は v2 |
| 任期 (term_start/term_end) | Election ノードに付与。衆: 4年 or 次選挙前日、参: 6年 | `get_members_active_on(year)` で年フィルタ |
| 審議会 | 省庁×審議会の静的 CSV `data/ministry_councils.csv` | 法案単位の諮問先は v2 |
| 党名正規化 | `ppp/parties.py:PARTY_ALIASES` 辞書 (完全一致のみ) | 部分一致は誤ヒット多発で不採用 |
| Vote ↔ Bill 突合 | `link_votes_to_bills.py` で (session, normalized_title) キー | 突合率 ~55%。残りは人事承認・PM 指名等で Bill 不在 |

### v2 (次にやる事 — 優先度順)

1. **議員別の共同提出者の取得** (最重要 — 議員ベースの立案分析の精度に直結)
   - 現状の制約: 衆議院議案DB の keika ページは **代表提出者 1 名のみ** 掲載。本文 (houan)・要綱 (youkou) にも提出者一覧は無い。共同提出者 (典型 10-30 名/法案) が丸ごと欠落。
   - 候補ルート A: 衆議院議案PDF (議案配布版) 冒頭の提出者ページを `pdfplumber` 等で抽出。PDF URL は keika/honbun HTML からは取得できないので別経路が必要 (議案番号 → URL 推定 or 国会図書館サーチ経由)。
   - 候補ルート B: 国会会議録 API で本会議趣旨説明の議題発言から「○○君外 N 名提出」の N 名分のリストを抽出。発言の中で「賛成者」として列挙されるケースを正規表現で拾う。

2. **参議院議案DBスクレイパ** (v1 で唯一カバーできない一塊。優先度高)
   - **解決する問題**:
     a. 参法の `submitter_party` を取得 (衆議院議案DBでは空欄) → 大塚耕平など参議院過去議員の BELONGS_TO 派生が可能に。
     b. 参議院先議の議案 (条約・予算・参議院議員提出議案) の一次データを参議院視点で取得。
     c. 参議院での代表提出者・賛成者 (参議院議案DBには共同提出者欄がある可能性)。
   - URL 構造: `sangiin.go.jp/japanese/joho1/kousei/gian/{session}/gian.htm`
   - **現状で v1 BELONGS_TO が空になる議員 = 22 名** (全員「参法のみ提出した過去議員」パターン)

3. **落選候補者データ** (選挙分析の網羅性向上)
   - 総務省選挙部 PDF (`shugiin50/main_content/000979134.pdf` 等) をパース → `RAN_IN {elected:false}` を投入。
   - `落選経験` `当選回数` を Cypher で集計可能になる。
   - PDF レイアウトの揺れに耐えるパースが要。`pdfplumber` + 後処理ルールベースが現実的。

4. **Vote → Bill 突合率の改善**
   - 現状 linked 123 / votes 763 (procedural・人事 270 除外を考慮しても残り 370 票中 247 が unmatched)。
   - title 正規化を強化: 「に関する法律案」表記揺れ、政府案/議員案併記、参議院送付/修正案の分離、年度跨ぎ予算名等。
   - 90%+ を目標に正規化ルールを `link_votes_to_bills.py:normalize()` で増やす。

5. **法案 → 諮問審議会** (法案単位の立案プロセス可視化)
   - 法案本文 PDF or 国会答弁から「○○審議会の答申を踏まえ」のような語を抽出。
   - 現状は省庁単位の静的マッピングのみ (`data/ministry_councils.csv` 50 ペア)。

6. **同名議員の衝突対策** (識別子の頑健化)
   - 現状 `Member.name` 一意のみ。同姓同名議員は単一ノードに混ざる (例: 「鈴木○○」が複数居る)。
   - 衆議院議員ID (国会議員データベース ID) を取得して `Member.id` をキー化、`name` を property に降格。
   - RAN_IN.party + Constituency が disambiguation 材料として既に揃っている。

7. **任期計算の精緻化**
   - 現状: 衆=4年 or 次選挙前日、参=6年 の簡易計算。
   - 参議院議員は実際には「前任議員の任期満了日翌日 (7/26) から 6 年」。1〜2 週間のズレがある。
   - 衆議院は解散日が `term_end` の正しい値。歴史的に解散日のテーブルを持つ。

8. **法案提出 → 採決 までのライフサイクル可視化**
   - 現状の `Bill` には `submitted_date` `voted_date` `result` があるが、付託 → 委員会審議 → 本会議採決 までのイベント列がフラット。
   - `BillEvent` ノードを派生させ、「審議入り → 委員会通過 → 本会議採決」を時系列で持つ案。

### 設計上の意思決定 (覚え書き)

- `Member.name` を一意キーにする (≠ 議員マスタID)。同名衝突は v2 まで許容。
- `Bill.session_no` は提出回次 (継続審査でセッションをまたいでも ID 不変)。
- `Vote → Bill` リンクはタイトル一致のみ。マッチしない票はリンクなしで残す。
- 党名正規化は **完全一致のみ**。`PARTY_ALIASES` 辞書を編集する方式 (部分一致は NHK 党→国民民主党 のような誤ヒットを起こす)。
- 連名提出会派は `;` 区切りで分割し、各党個別の `SUBMITTED_BY_PARTY` を張る (議員→党の `BELONGS_TO` 派生からは除外)。
- 衆議院議案 → 主管省は付託委員会名から推定 (8〜9割の精度)。複数主管の正確な扱いは v2 まで保留。
- 任期 `term_end` は簡易計算 (衆: 4年/次選挙前日、参: 6年)。実際の任期満了日 (例: 参議院は前任議員の任期満了日翌日から起算) は v2 で精緻化。
- 提出者名は `_parse_submitter()` で末尾「君」を strip する (regex の最長一致で「大塚 耕平**君**」までキャプチャされる事故への防衛)。
- `BELONGS_TO` の派生は 3 ソース (`VOTED.party` / `RAN_IN.party` / 単独党提出 Bill の `SUBMITTED`)。1 議員 × 複数党を許容。連名提出 Bill からの派生は誰がどの党か判別不能なので除外。

### v2 着手時の最初の一歩

1. `ppp/sangiin_bills.py` を作る (参議院議案DBスクレイパ)。`ppp/bills.py` を参考に、構造の違い (UTF-8 / 表レイアウト) を吸収。
2. `data/sangiin_bills.jsonl` を新規キー (例: `Bill.id` を衆・参で衝突しない命名規約に拡張するか、`source: "sangiin"` を持たせる) で投入。
3. 既存 `Bill.id = {session}-{kind_short}-{bill_no}` と衝突する場合は **衆議院DB を優先** (情報量が多い) し、`submitter_party` だけ参議院DBから補完する mode を `import_bills.py` に追加。
4. これで v1 の主要な制約 (参法の BELONGS_TO 派生不能) が解消する。共同提出者は依然 v2 #1 (PDF/議事録) が必要。

### その他のメモ

- 参議院サイトには WAF があり、トップページ等は `User-Agent` ブロックされる。`Referer` 付き Firefox UA で OK。
- 旧 `fetch_takaichi_speeches.py` は ppp パッケージに依存せず単独で動く (国会会議録 speech API)。`tools/` 配下に残しているが、v1 の中核フローには関与しない。

## 認証情報

- Neo4j: `neo4j` / `pppvotes` (docker-compose.yml の `NEO4J_AUTH` で設定)
