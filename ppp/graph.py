"""Neo4j データアクセス層。

ppp の唯一の永続化バックエンドは Neo4j。SQL バックエンドは廃止済み。

接続情報 (環境変数):
  NEO4J_URI       (既定: bolt://localhost:7687)
  NEO4J_USER      (既定: neo4j)
  NEO4J_PASSWORD  (既定: pppvotes)

グラフモデル:
  (Member {name})
  (Vote {id, subject, date, house, session_no, category, vote_kind,
         result, vote_total, for_count, against_count, url, speech_order,
         meeting_issue_id, meeting_name, meeting_issue})
  (Category {name})
  (Party {name})
  (Bill {id, kind, title, session_no, bill_no, status, submitted_date,
         voted_date, result, source_url, category})
  (Ministry {name})
  (Council {name})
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

Election.term_start / term_end は議員の任期。当選日から:
  - 衆院選: 次回総選挙の前日まで (なければ任期満了4年後)
  - 参院選: 6年後 (半数改選を考慮し、当選日を起点とする簡易計算)

Vote.id 命名規約:
  衆議院: "{meeting_issueID}:#{index}" (会議内 votes 配列の 0-based 位置)
        ※ speech_order だけだと PM 指名で複数候補が衝突するため index を使う
  参議院: "sangiin:{session}-{MMDD}-v{NNN}" (URL末尾から)
        フォールバック "sangiin:{session}-{date}"

Bill.id 命名規約:
  "{session}-{kind_short}-{bill_no}"   例: "217-閣-1"
  kind_short: 閣 / 衆 / 参 (議案種類の頭文字)

Election.id 命名規約:
  "shu-{回次}" / "san-{回次}"   例: "shu-50" / "san-26"

Constituency.id 命名規約:
  衆 小選挙区: "shu-小-{都道府県}{N}区"
  衆 比例:    "shu-比-{ブロック}"
  参 選挙区:  "san-選-{都道府県}"
  参 比例:    "san-比"
"""

from __future__ import annotations

import os
import re
from typing import Any, Iterable

from neo4j import Driver, GraphDatabase

DEFAULT_URI = "bolt://localhost:7687"
DEFAULT_USER = "neo4j"
DEFAULT_PASSWORD = "pppvotes"

CONSTRAINTS = (
    "CREATE CONSTRAINT IF NOT EXISTS FOR (v:Vote) REQUIRE v.id IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (m:Member) REQUIRE m.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (c:Category) REQUIRE c.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (p:Party) REQUIRE p.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (b:Bill) REQUIRE b.id IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (mn:Ministry) REQUIRE mn.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (cn:Council) REQUIRE cn.name IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (e:Election) REQUIRE e.id IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (k:Constituency) REQUIRE k.id IS UNIQUE",
)


def get_driver(
    uri: str | None = None,
    user: str | None = None,
    password: str | None = None,
) -> Driver:
    return GraphDatabase.driver(
        uri or os.environ.get("NEO4J_URI", DEFAULT_URI),
        auth=(
            user or os.environ.get("NEO4J_USER", DEFAULT_USER),
            password or os.environ.get("NEO4J_PASSWORD", DEFAULT_PASSWORD),
        ),
    )


def ensure_constraints(driver: Driver) -> None:
    with driver.session() as sess:
        for c in CONSTRAINTS:
            sess.run(c)


def wipe(driver: Driver) -> None:
    with driver.session() as sess:
        sess.run("MATCH (n) DETACH DELETE n")


# --- Vote.id 採番 ---

_SANGIIN_URL_TAIL_RE = re.compile(r"(\d+)-(\d{4})-v(\d+)\.htm")


def shugiin_vote_id(issue_id: str, index: int) -> str:
    return f"{issue_id}:#{index}"


def sangiin_vote_id(url: str | None, session_no: int | None, date: str | None) -> str:
    if url:
        m = _SANGIIN_URL_TAIL_RE.search(url)
        if m:
            return f"sangiin:{m.group(1)}-{m.group(2)}-v{m.group(3)}"
    return f"sangiin:{session_no}-{date}"


# --- 取り込み (UNWIND バッチ) ---

_MERGE_VOTES_CYPHER = """
UNWIND $rows AS r
MERGE (v:Vote {id: r.id})
SET v += {
    subject: r.subject, vote_kind: r.vote_kind, result: r.result,
    vote_total: r.vote_total, for_count: r.for_count, against_count: r.against_count,
    speech_order: r.speech_order, date: date(r.date), house: r.house,
    session_no: r.session_no, url: r.url, meeting_issue_id: r.meeting_issue_id,
    meeting_name: r.meeting_name, meeting_issue: r.meeting_issue
}
"""

_DELETE_VOTED_FOR_VOTE = """
UNWIND $ids AS id
MATCH (:Member)-[r:VOTED]->(v:Vote {id: id})
DELETE r
"""

_MERGE_VOTED_CYPHER = """
UNWIND $rows AS r
MERGE (m:Member {name: r.member_name})
WITH m, r
MATCH (v:Vote {id: r.vote_id})
MERGE (m)-[rel:VOTED {position: r.position}]->(v)
SET rel.party = r.party
"""


def _flush_votes(driver: Driver, vote_rows: list[dict]) -> None:
    if not vote_rows:
        return
    with driver.session() as sess:
        sess.run(_MERGE_VOTES_CYPHER, rows=vote_rows)


def _reset_voted_relationships(driver: Driver, vote_ids: list[str]) -> None:
    if not vote_ids:
        return
    with driver.session() as sess:
        sess.run(_DELETE_VOTED_FOR_VOTE, ids=vote_ids)


def _flush_voted(driver: Driver, voted_rows: list[dict]) -> None:
    if not voted_rows:
        return
    with driver.session() as sess:
        sess.run(_MERGE_VOTED_CYPHER, rows=voted_rows)


def import_shugiin_meeting(driver: Driver, entry: dict) -> tuple[int, int]:
    """衆議院 JSONL の 1 会議分を Neo4j に取り込む。

    冪等。同じ Vote.id が既に存在する場合は VOTED 関係を貼り直す。
    Returns (n_votes, n_member_votes)。
    """
    m = entry["meeting"]
    issue_id: str = m["issueID"]
    date_iso: str = m["date"]
    house: str = m["nameOfHouse"]
    session_no: int = m["session"]
    meeting_name: str = m["nameOfMeeting"]
    meeting_issue = m.get("issue")
    meeting_url = m.get("meetingURL")

    vote_rows: list[dict] = []
    voted_rows: list[dict] = []
    for i, v in enumerate(entry.get("votes", [])):
        vid = shugiin_vote_id(issue_id, i)
        vote_rows.append(
            {
                "id": vid,
                "subject": v.get("subject"),
                "vote_kind": v.get("vote_kind") or "other",
                "result": v.get("result"),
                "vote_total": v.get("vote_total"),
                "for_count": v.get("for_count"),
                "against_count": v.get("against_count"),
                "speech_order": v.get("speech_order"),
                "date": date_iso,
                "house": house,
                "session_no": session_no,
                "url": meeting_url,
                "meeting_issue_id": issue_id,
                "meeting_name": meeting_name,
                "meeting_issue": meeting_issue,
            }
        )
        for name in v.get("for_members", []):
            voted_rows.append(
                {"vote_id": vid, "member_name": name, "position": "for", "party": None}
            )
        for name in v.get("against_members", []):
            voted_rows.append(
                {"vote_id": vid, "member_name": name, "position": "against", "party": None}
            )

    _flush_votes(driver, vote_rows)
    _reset_voted_relationships(driver, [r["id"] for r in vote_rows])
    _flush_voted(driver, voted_rows)
    return len(vote_rows), len(voted_rows)


def import_sangiin_vote(driver: Driver, entry: dict) -> tuple[int, int]:
    """参議院 JSONL の 1 議案分を Neo4j に取り込む。冪等。"""
    session_no = entry.get("session_no")
    date_iso = entry.get("date")
    url = entry.get("url")
    if not date_iso:
        return 0, 0

    vid = sangiin_vote_id(url, session_no, date_iso)
    fc = entry.get("for_count") or 0
    ac = entry.get("against_count") or 0
    result = "可決" if fc > ac else ("否決" if ac > 0 else None)

    vote_row = {
        "id": vid,
        "subject": entry.get("subject"),
        "vote_kind": "sangiin_button",
        "result": result,
        "vote_total": entry.get("vote_total"),
        "for_count": fc,
        "against_count": ac,
        "speech_order": None,
        "date": date_iso,
        "house": "参議院",
        "session_no": session_no,
        "url": url,
        "meeting_issue_id": vid,
        "meeting_name": "本会議",
        "meeting_issue": entry.get("index_title") or entry.get("subject"),
    }

    voted_rows: list[dict] = []
    for mv in entry.get("for_members", []):
        voted_rows.append(
            {"vote_id": vid, "member_name": mv["name"], "position": "for", "party": mv.get("party")}
        )
    for mv in entry.get("against_members", []):
        voted_rows.append(
            {"vote_id": vid, "member_name": mv["name"], "position": "against", "party": mv.get("party")}
        )
    for mv in entry.get("no_vote_members", []):
        voted_rows.append(
            {"vote_id": vid, "member_name": mv["name"], "position": "absent", "party": mv.get("party")}
        )

    _flush_votes(driver, [vote_row])
    _reset_voted_relationships(driver, [vid])
    _flush_voted(driver, voted_rows)
    return 1, len(voted_rows)


# --- カテゴリ ---


def iter_vote_subjects(driver: Driver) -> Iterable[tuple[str, str | None]]:
    with driver.session() as sess:
        for rec in sess.run("MATCH (v:Vote) RETURN v.id AS id, v.subject AS subject"):
            yield rec["id"], rec["subject"]


def set_vote_categories(driver: Driver, id_to_category: dict[str, str]) -> None:
    """Vote.category を更新し、(Vote)-[:OF_CATEGORY]->(Category) を張り直す。"""
    rows = [{"id": vid, "category": cat} for vid, cat in id_to_category.items()]
    if not rows:
        return
    with driver.session() as sess:
        sess.run(
            """
            UNWIND $rows AS r
            MATCH (v:Vote {id: r.id})
            SET v.category = r.category
            WITH v, r
            OPTIONAL MATCH (v)-[old:OF_CATEGORY]->(:Category)
            DELETE old
            WITH v, r
            MERGE (c:Category {name: r.category})
            MERGE (v)-[:OF_CATEGORY]->(c)
            """,
            rows=rows,
        )


# --- 法案 (Bill) ---

_KIND_SHORT = {"閣法": "閣", "衆法": "衆", "参法": "参"}


def bill_id(session_no: int | str, kind: str, bill_no: int | str) -> str:
    short = _KIND_SHORT.get(kind, kind[:1] if kind else "?")
    return f"{session_no}-{short}-{bill_no}"


_MERGE_BILL_CYPHER = """
UNWIND $rows AS r
MERGE (b:Bill {id: r.id})
SET b += {
    kind: r.kind, title: r.title, session_no: r.session_no, bill_no: r.bill_no,
    status: r.status,
    submitted_date: CASE WHEN r.submitted_date IS NULL THEN null ELSE date(r.submitted_date) END,
    voted_date:     CASE WHEN r.voted_date     IS NULL THEN null ELSE date(r.voted_date)     END,
    result: r.result, source_url: r.source_url
}
"""

_DELETE_BILL_RELS = """
UNWIND $ids AS id
MATCH (b:Bill {id: id})
OPTIONAL MATCH (:Member)-[s:SUBMITTED]->(b)
OPTIONAL MATCH (b)-[d:DRAFTED_BY]->(:Ministry)
OPTIONAL MATCH (b)-[sp:SUBMITTED_BY_PARTY]->(:Party)
DELETE s, d, sp
"""

_MERGE_SUBMITTED_BY_PARTY_CYPHER = """
UNWIND $rows AS r
MERGE (p:Party {name: r.party})
WITH p, r
MATCH (b:Bill {id: r.bill_id})
MERGE (b)-[:SUBMITTED_BY_PARTY]->(p)
"""

_MERGE_SUBMITTED_CYPHER = """
UNWIND $rows AS r
MERGE (m:Member {name: r.member_name})
WITH m, r
MATCH (b:Bill {id: r.bill_id})
MERGE (m)-[s:SUBMITTED {role: r.role}]->(b)
"""

_MERGE_DRAFTED_BY_CYPHER = """
UNWIND $rows AS r
MERGE (mn:Ministry {name: r.ministry})
WITH mn, r
MATCH (b:Bill {id: r.bill_id})
MERGE (b)-[:DRAFTED_BY]->(mn)
"""


def import_bill(driver: Driver, bill: dict) -> tuple[int, int]:
    """法案 1 件分を Neo4j に取り込む。冪等。

    bill dict 期待形 (collect_bills の JSONL と同形):
      id, kind, title, session_no, bill_no, status, submitted_date, voted_date,
      result, source_url, submitters: [{name, role}], ministries: [str]
    Returns (n_submitters, n_ministries)。
    """
    if not bill.get("id"):
        return 0, 0
    row = {k: bill.get(k) for k in (
        "id", "kind", "title", "session_no", "bill_no", "status",
        "submitted_date", "voted_date", "result", "source_url",
    )}
    submitters = bill.get("submitters") or []
    ministries = bill.get("ministries") or []
    parties = bill.get("submitter_parties") or []
    with driver.session() as sess:
        sess.run(_MERGE_BILL_CYPHER, rows=[row])
        sess.run(_DELETE_BILL_RELS, ids=[bill["id"]])
        if submitters:
            sess.run(
                _MERGE_SUBMITTED_CYPHER,
                rows=[
                    {"bill_id": bill["id"], "member_name": s["name"], "role": s.get("role", "提出者")}
                    for s in submitters
                ],
            )
        if ministries:
            sess.run(
                _MERGE_DRAFTED_BY_CYPHER,
                rows=[{"bill_id": bill["id"], "ministry": mn} for mn in ministries],
            )
        if parties:
            sess.run(
                _MERGE_SUBMITTED_BY_PARTY_CYPHER,
                rows=[{"bill_id": bill["id"], "party": p} for p in parties],
            )
    return len(submitters), len(ministries)


def iter_bill_titles(driver: Driver) -> Iterable[tuple[str, str | None]]:
    with driver.session() as sess:
        for rec in sess.run("MATCH (b:Bill) RETURN b.id AS id, b.title AS title"):
            yield rec["id"], rec["title"]


def set_bill_categories(driver: Driver, id_to_category: dict[str, str]) -> None:
    """Bill.category を更新し、(Bill)-[:OF_CATEGORY]->(Category) を張り直す。"""
    rows = [{"id": bid, "category": cat} for bid, cat in id_to_category.items()]
    if not rows:
        return
    with driver.session() as sess:
        sess.run(
            """
            UNWIND $rows AS r
            MATCH (b:Bill {id: r.id})
            SET b.category = r.category
            WITH b, r
            OPTIONAL MATCH (b)-[old:OF_CATEGORY]->(:Category)
            DELETE old
            WITH b, r
            MERGE (c:Category {name: r.category})
            MERGE (b)-[:OF_CATEGORY]->(c)
            """,
            rows=rows,
        )


def link_vote_to_bill(driver: Driver, vote_id: str, bill_id: str) -> None:
    with driver.session() as sess:
        sess.run(
            """
            MATCH (v:Vote {id: $vid}), (b:Bill {id: $bid})
            MERGE (v)-[:ON]->(b)
            """,
            vid=vote_id, bid=bill_id,
        )


# --- 省庁 / 審議会 ---


def import_ministry_council(driver: Driver, ministry: str, council: str) -> None:
    with driver.session() as sess:
        sess.run(
            """
            MERGE (mn:Ministry {name: $ministry})
            MERGE (cn:Council {name: $council})
            MERGE (mn)-[:HAS_COUNCIL]->(cn)
            """,
            ministry=ministry, council=council,
        )


# --- 選挙 (Election / Constituency / RAN_IN) ---


def election_id(kind: str, round_: int | str) -> str:
    prefix = "shu" if kind == "衆院選" else "san" if kind == "参院選" else kind
    return f"{prefix}-{round_}"


def constituency_id(election_kind: str, kind: str, name: str | None) -> str:
    prefix = "shu" if election_kind == "衆院選" else "san"
    if kind == "比例代表(衆)":
        return f"{prefix}-比-{name}"
    if kind == "比例代表(参)":
        return f"{prefix}-比"
    if kind == "小選挙区":
        return f"{prefix}-小-{name}"
    if kind == "選挙区(参)":
        return f"{prefix}-選-{name}"
    return f"{prefix}-{kind}-{name}"


# 任期計算用の選挙日テーブル (ppp/elections.py のものを継承)
SHU_ELECTION_DATES = {
    47: "2014-12-14", 48: "2017-10-22", 49: "2021-10-31", 50: "2024-10-27",
}
SAN_ELECTION_DATES = {
    23: "2013-07-21", 24: "2016-07-10", 25: "2019-07-21",
    26: "2022-07-10", 27: "2025-07-20",
}


def compute_term(kind: str, round_: int | None) -> tuple[str | None, str | None]:
    """選挙の当選者の任期 (term_start, term_end) を ISO 文字列で返す。

    衆院選: 当選日 ~ 次回総選挙の前日 (なければ当選日 + 4年)
    参院選: 当選日 ~ 当選日 + 6年 (半数改選なので Election ごとに独立)
    """
    from datetime import date, timedelta
    if round_ is None:
        return None, None
    if kind == "衆院選":
        start = SHU_ELECTION_DATES.get(round_)
        if not start:
            return None, None
        nxt = SHU_ELECTION_DATES.get(round_ + 1)
        if nxt:
            end = (date.fromisoformat(nxt) - timedelta(days=1)).isoformat()
        else:
            y, m, d = start.split("-")
            end = f"{int(y)+4:04d}-{m}-{d}"
        return start, end
    if kind == "参院選":
        start = SAN_ELECTION_DATES.get(round_)
        if not start:
            return None, None
        y, m, d = start.split("-")
        end = f"{int(y)+6:04d}-{m}-{d}"
        return start, end
    return None, None


_MERGE_ELECTION_CYPHER = """
MERGE (e:Election {id: $id})
SET e.kind = $kind, e.date = date($date), e.round = $round,
    e.term_start = CASE WHEN $term_start IS NULL THEN null ELSE date($term_start) END,
    e.term_end   = CASE WHEN $term_end   IS NULL THEN null ELSE date($term_end)   END
"""

_DELETE_RAN_IN_FOR_ELECTION = """
MATCH (:Member)-[r:RAN_IN]->(:Election {id: $id})
DELETE r
"""

_MERGE_CONSTITUENCY_CYPHER = """
UNWIND $rows AS r
MERGE (k:Constituency {id: r.id})
SET k.name = r.name, k.kind = r.kind
WITH k, r
MATCH (e:Election {id: r.election_id})
MERGE (k)-[:OF_ELECTION]->(e)
"""

_MERGE_RAN_IN_CYPHER = """
UNWIND $rows AS r
MERGE (m:Member {name: r.member_name})
WITH m, r
MATCH (e:Election {id: r.election_id})
MERGE (m)-[ri:RAN_IN]->(e)
SET ri.party = r.party,
    ri.constituency = r.constituency,
    ri.votes = r.votes,
    ri.vote_share = r.vote_share,
    ri.elected = r.elected,
    ri.list_rank = r.list_rank,
    ri.status = r.status
"""


def import_election(driver: Driver, election: dict) -> tuple[int, int]:
    """選挙 1 回分 (候補者全員) を取り込む。冪等。

    election dict:
      id, kind, date, round, candidates: [{name, party, constituency,
        constituency_id, constituency_kind, votes, vote_share, elected,
        list_rank, status}]
    Returns (n_candidates, n_constituencies)。
    """
    if not election.get("id"):
        return 0, 0
    cands = election.get("candidates") or []
    term_start, term_end = compute_term(election["kind"], election.get("round"))
    with driver.session() as sess:
        sess.run(
            _MERGE_ELECTION_CYPHER,
            id=election["id"], kind=election["kind"],
            date=election["date"], round=election.get("round"),
            term_start=election.get("term_start") or term_start,
            term_end=election.get("term_end") or term_end,
        )
        sess.run(_DELETE_RAN_IN_FOR_ELECTION, id=election["id"])

        seen: dict[str, dict] = {}
        for c in cands:
            cid = c.get("constituency_id")
            if cid and cid not in seen:
                seen[cid] = {
                    "id": cid,
                    "name": c.get("constituency"),
                    "kind": c.get("constituency_kind"),
                    "election_id": election["id"],
                }
        if seen:
            sess.run(_MERGE_CONSTITUENCY_CYPHER, rows=list(seen.values()))

        rows = []
        for c in cands:
            if not c.get("name"):
                continue
            rows.append({
                "election_id": election["id"],
                "member_name": c["name"],
                "party": c.get("party"),
                "constituency": c.get("constituency"),
                "votes": c.get("votes"),
                "vote_share": c.get("vote_share"),
                "elected": c.get("elected"),
                "list_rank": c.get("list_rank"),
                "status": c.get("status"),
            })
        if rows:
            sess.run(_MERGE_RAN_IN_CYPHER, rows=rows)
    return len(cands), len(seen)


# --- 検索 (queries.py で利用) ---


def run_read(driver: Driver, cypher: str, **params: Any) -> list[dict]:
    with driver.session() as sess:
        return [dict(rec) for rec in sess.run(cypher, **params)]
