// ============================================================
// 国会記名投票DB - Neo4j Cypher サンプルクエリ集
// アクセス: http://localhost:7474/  (neo4j / pppvotes)
// グラフモデル:
//   (Member {name}), (Vote {...}), (Category {name}), (Party {name})
//   (Bill {id, kind, title, session_no, bill_no, result, ...})
//   (Ministry {name}), (Council {name})
//   (Election {id, kind, date, round, term_start, term_end})
//   (Constituency {id, name, kind})
//   (Member)-[:VOTED {position, party}]->(Vote)
//   (Member)-[:BELONGS_TO]->(Party)
//   (Vote)-[:OF_CATEGORY]->(Category)
//   (Bill)-[:OF_CATEGORY]->(Category)
//   (Member)-[:SUBMITTED {role}]->(Bill)
//   (Bill)-[:SUBMITTED_BY_PARTY]->(Party)   ← 連名提出党を党単位で表現
//   (Bill)-[:DRAFTED_BY]->(Ministry)
//   (Ministry)-[:HAS_COUNCIL]->(Council)
//   (Vote)-[:ON]->(Bill)
//   (Member)-[:RAN_IN {party, constituency, votes, elected, ...}]->(Election)
//   (Constituency)-[:OF_ELECTION]->(Election)
//
// 党名は ppp/parties.py の正規化辞書で canonical 名に統一済 (例: "立憲民主党・無所属" → "立憲民主党")。
// "立憲民主党・無所属; れいわ新選組; 日本共産党" のような ";" 区切り連名は分割されて
// 各党個別の SUBMITTED_BY_PARTY エッジになる。
// ============================================================


// -------- 全体俯瞰 --------

// ノード/関係総数
MATCH (m:Member) WITH count(m) AS members
MATCH (v:Vote)   WITH members, count(v) AS votes
MATCH ()-[r:VOTED]->()
RETURN members, votes, count(r) AS voted_relationships;

// カテゴリ別 投票数
MATCH (v:Vote)-[:OF_CATEGORY]->(c:Category)
RETURN c.name AS category, count(v) AS n
ORDER BY n DESC;


// -------- 議案ベースの探索 --------

// AI推進法の党派別賛否
MATCH (m:Member)-[r:VOTED]->(v:Vote)
WHERE v.subject CONTAINS '人工知能'
RETURN r.party AS party, r.position AS pos, count(m) AS n
ORDER BY r.party, r.position;

// energy カテゴリの全議案
MATCH (v:Vote)-[:OF_CATEGORY]->(:Category {name:'energy'})
RETURN v.date AS date, v.house AS house, v.session_no AS session, v.subject AS subject
ORDER BY v.date DESC;

// 党派の結束度ランキング (議案ごとの賛否一致率)
MATCH (m:Member)-[r:VOTED]->(v:Vote)
WHERE r.party IS NOT NULL AND r.position IN ['for','against']
WITH v, r.party AS party, r.position AS pos, count(m) AS n
WITH v, party, collect({pos:pos, n:n}) AS dist
WITH v, party, dist,
     reduce(s=0, x IN dist | s + x.n) AS total,
     reduce(mx=0, x IN dist | CASE WHEN x.n > mx THEN x.n ELSE mx END) AS top
WITH v, party, toFloat(top)/total AS cohesion
WHERE v.subject CONTAINS '人工知能'
RETURN party, cohesion ORDER BY cohesion DESC;


// -------- 議員ベースの探索 --------

// 高市早苗の政策投票 (procedural除外、新しい順)
MATCH (:Member {name:'高市早苗'})-[r:VOTED]->(v:Vote)-[:OF_CATEGORY]->(c:Category)
WHERE NOT c.name IN ['no_confidence','dismissal','budget','pm_designation']
RETURN v.date AS date, v.session_no AS session, c.name AS category,
       r.position AS pos, v.subject AS subject
ORDER BY v.date DESC LIMIT 20;

// 議員のカテゴリ別賛否率
MATCH (m:Member {name:'山田太郎'})-[r:VOTED]->(v:Vote)-[:OF_CATEGORY]->(c:Category)
WHERE v.house='参議院' AND r.position IN ['for','against']
RETURN c.name AS category,
       sum(CASE r.position WHEN 'for' THEN 1 ELSE 0 END) AS for_n,
       sum(CASE r.position WHEN 'against' THEN 1 ELSE 0 END) AS against_n
ORDER BY for_n+against_n DESC;

// 議員同士の投票一致度 (同じ参議院投票での position 一致回数)
MATCH (a:Member)-[ra:VOTED]->(v:Vote)<-[rb:VOTED]-(b:Member)
WHERE v.house='参議院' AND id(a) < id(b)
  AND ra.position = rb.position
  AND ra.position IN ['for','against']
WITH a, b, count(v) AS agree
WHERE agree > 100
RETURN a.name, b.name, agree
ORDER BY agree DESC LIMIT 20;


// -------- グラフ可視化 (Neo4j Browserで実行) --------

// AI推進法の周辺グラフ (議案 + 反対議員 + 党派)
MATCH path = (m:Member)-[r:VOTED {position:'against'}]->(v:Vote)
WHERE v.subject CONTAINS '人工知能'
RETURN path LIMIT 100;

// 高市早苗の政策投票ネットワーク (議員→投票→カテゴリ)
MATCH p = (:Member {name:'高市早苗'})-[:VOTED]->(v:Vote)-[:OF_CATEGORY]->(c:Category)
WHERE NOT c.name IN ['no_confidence','dismissal','budget','pm_designation']
RETURN p LIMIT 50;

// 共産党 vs 自民党が分かれた採決上位
MATCH (v:Vote)
WHERE v.house='参議院'
MATCH (jcp:Member)-[rj:VOTED]->(v) WHERE rj.party='日本共産党'
MATCH (ldp:Member)-[rl:VOTED]->(v) WHERE rl.party='自由民主党'
WITH v,
     sum(CASE WHEN rj.position='against' THEN 1 ELSE 0 END) AS jcp_against,
     sum(CASE WHEN rl.position='for' THEN 1 ELSE 0 END) AS ldp_for
WHERE jcp_against >= 8 AND ldp_for >= 100
RETURN v.date AS date, v.session_no AS session,
       left(v.subject, 60) AS subject, jcp_against, ldp_for
ORDER BY v.date DESC;


// ============================================================
// 法案 (Bill) ベースの探索
// ============================================================

// 法案件数 (会期×種類別)
MATCH (b:Bill)
RETURN b.session_no AS session, b.kind AS kind, count(*) AS n
ORDER BY session DESC, kind;

// 再エネ法案を立案した党/議員と採択率 (議員→所属党)
MATCH (p:Party)<-[:BELONGS_TO]-(m:Member)
      -[s:SUBMITTED]->(b:Bill)-[:OF_CATEGORY]->(:Category {name:'energy'})
OPTIONAL MATCH (v:Vote)-[:ON]->(b)
RETURN p.name AS party, m.name AS member, b.title AS title, s.role AS role,
       b.result AS result, v.for_count AS for, v.against_count AS against
ORDER BY party, member;

// 再エネ法案を立案した党 (連名 OK、SUBMITTED_BY_PARTY 経由でより正確)
MATCH (b:Bill)-[:OF_CATEGORY]->(:Category {name:'energy'})
MATCH (b)-[:SUBMITTED_BY_PARTY]->(p:Party)
OPTIONAL MATCH (v:Vote)-[:ON]->(b)
RETURN p.name AS party, count(DISTINCT b) AS bills,
       collect(DISTINCT b.title)[..3] AS examples,
       sum(v.for_count) AS total_for, sum(v.against_count) AS total_against
ORDER BY bills DESC;

// 議員ごとの立案分野ヒートマップ (上位50議員)
MATCH (m:Member)-[:SUBMITTED]->(b:Bill)-[:OF_CATEGORY]->(c:Category)
RETURN m.name AS member, c.name AS category, count(*) AS bills
ORDER BY bills DESC LIMIT 50;

// 法案を一度も提出していない議員 (党別人数)
MATCH (m:Member)
WHERE NOT EXISTS { (m)-[:SUBMITTED]->(:Bill) }
OPTIONAL MATCH (m)-[:BELONGS_TO]->(p:Party)
RETURN coalesce(p.name, '(党不明)') AS party, count(DISTINCT m) AS n
ORDER BY n DESC;

// 政党 × 分野 × 立案件数 × その党所属者の賛成率
MATCH (p:Party)<-[:BELONGS_TO]-(submitter:Member)
      -[:SUBMITTED]->(b:Bill)-[:OF_CATEGORY]->(c:Category)
OPTIONAL MATCH (v:Vote)-[:ON]->(b)
OPTIONAL MATCH (voter:Member)-[r:VOTED]->(v)
  WHERE (voter)-[:BELONGS_TO]->(p)
WITH p, c, count(DISTINCT b) AS bills,
     sum(CASE WHEN r.position='for'     THEN 1 ELSE 0 END) AS for_n,
     sum(CASE WHEN r.position='against' THEN 1 ELSE 0 END) AS against_n
RETURN p.name AS party, c.name AS category, bills,
       for_n, against_n,
       CASE WHEN for_n+against_n=0 THEN null
            ELSE round(toFloat(for_n)/(for_n+against_n), 3) END AS for_ratio
ORDER BY party, bills DESC;

// 立案省庁ランキング
MATCH (b:Bill)-[:DRAFTED_BY]->(mn:Ministry)
RETURN mn.name AS ministry, count(b) AS bills
ORDER BY bills DESC;

// 主管省 × 分野
MATCH (b:Bill)-[:DRAFTED_BY]->(mn:Ministry)
MATCH (b)-[:OF_CATEGORY]->(c:Category)
RETURN mn.name AS ministry, c.name AS category, count(b) AS bills
ORDER BY ministry, bills DESC;


// ============================================================
// 選挙 (Election / RAN_IN) + 任期ベースの探索
// ============================================================

// 選挙ごとの当選者数 + 任期
MATCH (e:Election)<-[r:RAN_IN {elected:true}]-(:Member)
RETURN e.id, e.kind, e.date, e.term_start, e.term_end, count(r) AS elected
ORDER BY e.date;

// 2025-07-01 時点で在任していた議員 (院別)
MATCH (m:Member)-[r:RAN_IN {elected:true}]->(e:Election)
WHERE e.term_start <= date('2025-07-01') AND e.term_end >= date('2025-07-01')
RETURN e.kind AS house, count(DISTINCT m) AS active
ORDER BY house;

// 2023年 (1年間のいずれか) に在任していた自民議員一覧
MATCH (m:Member)-[r:RAN_IN {elected:true}]->(e:Election)
WHERE e.term_start <= date('2023-12-31')
  AND e.term_end   >= date('2023-01-01')
  AND r.party = '自由民主党'
RETURN DISTINCT m.name, e.kind, e.id, r.constituency
ORDER BY e.kind, m.name LIMIT 30;

// 党×院 × 在任議員数 (指定日時点)
WITH date('2025-12-01') AS d
MATCH (m:Member)-[r:RAN_IN {elected:true}]->(e:Election)
WHERE e.term_start <= d AND e.term_end >= d
RETURN e.kind AS house, r.party AS party, count(DISTINCT m) AS n
ORDER BY house, n DESC;

// 高市早苗の当落履歴
MATCH (m:Member {name:'高市早苗'})-[r:RAN_IN]->(e:Election)
RETURN e.id, e.date, r.party, r.constituency, r.votes, r.elected
ORDER BY e.date;

// 選挙区別の当選議員 (鳥取1区など)
MATCH (e:Election)<-[r:RAN_IN]-(m:Member)
WHERE r.constituency = '鳥取1' AND e.kind = '衆院選'
RETURN e.id, e.date, m.name, r.party;

// 党所属の歴史的変化 (同一議員 × 複数選挙の党)
MATCH (m:Member)-[r:RAN_IN]->(e:Election)
WITH m, collect({date: e.date, party: r.party, eid: e.id}) AS history
WHERE size(history) > 1
RETURN m.name, history LIMIT 30;

// 比例代表で当選した議員 (衆)
MATCH (m:Member)-[r:RAN_IN]->(e:Election {kind:'衆院選'})
WHERE r.constituency STARTS WITH '北' OR r.constituency IN ['東北','北関東','南関東','東京','北陸信越','東海','近畿','中国','四国','九州']
RETURN e.id, m.name, r.party, r.constituency
ORDER BY e.id, r.party LIMIT 50;


// ============================================================
// 全体像: 政党 - 議員 - 立案 - 採択 - 分野 - 賛成率
// ============================================================

// 党×分野: 立案件数 / 採決時の賛成率 / 議席数
MATCH (p:Party)
OPTIONAL MATCH (p)<-[:BELONGS_TO]-(m:Member)
WITH p, count(DISTINCT m) AS seats
OPTIONAL MATCH (p)<-[:BELONGS_TO]-(submitter:Member)-[:SUBMITTED]->(b:Bill)-[:OF_CATEGORY]->(c:Category)
WITH p, seats, c, count(DISTINCT b) AS bills_submitted
OPTIONAL MATCH (b2:Bill)-[:OF_CATEGORY]->(c)
OPTIONAL MATCH (v:Vote)-[:ON]->(b2)
OPTIONAL MATCH (voter:Member)-[r:VOTED]->(v)-[:OF_CATEGORY]->(c)
  WHERE (voter)-[:BELONGS_TO]->(p)
WITH p.name AS party, seats, c.name AS category, bills_submitted,
     sum(CASE WHEN r.position='for' THEN 1 ELSE 0 END) AS for_n,
     sum(CASE WHEN r.position='against' THEN 1 ELSE 0 END) AS against_n
WHERE category IS NOT NULL
RETURN party, seats, category, bills_submitted, for_n, against_n,
       CASE WHEN for_n+against_n=0 THEN null
            ELSE round(toFloat(for_n)/(for_n+against_n),3) END AS for_ratio
ORDER BY party, bills_submitted DESC;
