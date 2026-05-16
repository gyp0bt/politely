"""議員ベース集計クエリ (Neo4j バックエンド)。"""

from __future__ import annotations

from collections import Counter
from typing import Any

from ppp.categorize import PROCEDURAL
from ppp.graph import get_driver, run_read


def _date_str(value: Any) -> str | None:
    if value is None:
        return None
    iso = getattr(value, "iso_format", None)
    return iso() if callable(iso) else str(value)


def get_member_votes(
    member_name: str = "高市早苗",
    vote_kind: str | None = None,
    category: str | None = None,
    exclude_procedural: bool = False,
    house: str | None = None,
    session_no: int | None = None,
    position: str | None = None,
    date_from: str | None = None,
    date_until: str | None = None,
    limit: int | None = None,
    uri: str | None = None,
    user: str | None = None,
    password: str | None = None,
) -> list[dict[str, Any]]:
    """指定議員の採決履歴を新しい順に返す。"""
    where = ["m.name = $member_name"]
    params: dict[str, Any] = {"member_name": member_name}
    if vote_kind:
        where.append("v.vote_kind = $vote_kind")
        params["vote_kind"] = vote_kind
    if category:
        where.append("v.category = $category")
        params["category"] = category
    if exclude_procedural:
        where.append("(v.category IS NULL OR NOT v.category IN $procedural)")
        params["procedural"] = list(PROCEDURAL)
    if house:
        where.append("v.house = $house")
        params["house"] = house
    if session_no is not None:
        where.append("v.session_no = $session_no")
        params["session_no"] = session_no
    if position:
        where.append("r.position = $position")
        params["position"] = position
    if date_from:
        where.append("v.date >= date($date_from)")
        params["date_from"] = date_from
    if date_until:
        where.append("v.date <= date($date_until)")
        params["date_until"] = date_until

    cypher = (
        "MATCH (m:Member)-[r:VOTED]->(v:Vote)\n"
        f"WHERE {' AND '.join(where)}\n"
        "RETURN v.date AS date, v.session_no AS session_no, v.house AS house,\n"
        "       v.meeting_name AS meeting_name, v.meeting_issue AS meeting_issue,\n"
        "       v.url AS meeting_url, v.subject AS subject, v.vote_kind AS vote_kind,\n"
        "       v.category AS category, v.result AS result, v.vote_total AS vote_total,\n"
        "       v.for_count AS for_count, v.against_count AS against_count,\n"
        "       v.speech_order AS speech_order,\n"
        "       r.position AS position, r.party AS party\n"
        "ORDER BY v.date DESC, v.speech_order ASC"
    )
    if limit:
        cypher += "\nLIMIT $limit"
        params["limit"] = limit

    driver = get_driver(uri, user, password)
    try:
        rows = run_read(driver, cypher, **params)
    finally:
        driver.close()

    out: list[dict[str, Any]] = []
    for r in rows:
        meeting_issue = r.get("meeting_issue") or ""
        meeting_name = r.get("meeting_name") or ""
        out.append(
            {
                "date": _date_str(r["date"]),
                "session_no": r["session_no"],
                "house": r["house"],
                "meeting": f"{meeting_name} {meeting_issue}".strip(),
                "meeting_url": r["meeting_url"],
                "subject": r["subject"],
                "vote_kind": r["vote_kind"],
                "category": r["category"],
                "result": r["result"],
                "position": r["position"],
                "party": r["party"],
                "vote_total": r["vote_total"],
                "for_count": r["for_count"],
                "against_count": r["against_count"],
            }
        )
    return out


def summarize(votes: list[dict[str, Any]], member_name: str) -> dict[str, Any]:
    pos = Counter(v["position"] for v in votes)
    cat = Counter(v["category"] or "other_policy" for v in votes)
    hs = Counter(v["house"] for v in votes)
    yr = Counter((v["date"] or "")[:4] for v in votes if v["date"])
    parties = Counter(v["party"] for v in votes if v["party"])
    return {
        "member": member_name,
        "total": len(votes),
        "for": pos.get("for", 0),
        "against": pos.get("against", 0),
        "absent": pos.get("absent", 0),
        "by_house": dict(hs),
        "by_category": dict(cat.most_common()),
        "by_year": dict(sorted(yr.items())),
        "by_party": dict(parties.most_common()),
        "sessions": sorted({v["session_no"] for v in votes if v["session_no"] is not None}),
    }


def list_top_members(
    house: str | None = None,
    category: str | None = None,
    exclude_procedural: bool = False,
    limit: int = 30,
    uri: str | None = None,
    user: str | None = None,
    password: str | None = None,
) -> list[dict[str, Any]]:
    """採決レコード数が多い議員を上位 limit 名取得。"""
    where: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    if house:
        where.append("v.house = $house")
        params["house"] = house
    if category:
        where.append("v.category = $category")
        params["category"] = category
    if exclude_procedural:
        where.append("(v.category IS NULL OR NOT v.category IN $procedural)")
        params["procedural"] = list(PROCEDURAL)

    cypher = "MATCH (m:Member)-[r:VOTED]->(v:Vote)\n"
    if where:
        cypher += f"WHERE {' AND '.join(where)}\n"
    cypher += (
        "RETURN m.name AS name, count(r) AS n\n"
        "ORDER BY n DESC\n"
        "LIMIT $limit"
    )

    driver = get_driver(uri, user, password)
    try:
        rows = run_read(driver, cypher, **params)
    finally:
        driver.close()
    return [{"member": r["name"], "votes": r["n"]} for r in rows]


def get_member_bills(
    member_name: str,
    category: str | None = None,
    role: str | None = None,
    uri: str | None = None,
    user: str | None = None,
    password: str | None = None,
) -> list[dict[str, Any]]:
    """指定議員が提出した法案の一覧。"""
    where = ["m.name = $member_name"]
    params: dict[str, Any] = {"member_name": member_name}
    if category:
        where.append("b.category = $category")
        params["category"] = category
    if role:
        where.append("s.role = $role")
        params["role"] = role

    cypher = (
        "MATCH (m:Member)-[s:SUBMITTED]->(b:Bill)\n"
        f"WHERE {' AND '.join(where)}\n"
        "OPTIONAL MATCH (b)-[:OF_CATEGORY]->(c:Category)\n"
        "OPTIONAL MATCH (v:Vote)-[:ON]->(b)\n"
        "RETURN b.id AS id, b.kind AS kind, b.title AS title,\n"
        "       b.session_no AS session_no, b.result AS result,\n"
        "       b.submitted_date AS submitted_date, b.voted_date AS voted_date,\n"
        "       c.name AS category, s.role AS role,\n"
        "       count(v) AS votes_attached\n"
        "ORDER BY b.submitted_date DESC"
    )
    driver = get_driver(uri, user, password)
    try:
        rows = run_read(driver, cypher, **params)
    finally:
        driver.close()
    out = []
    for r in rows:
        out.append({
            "id": r["id"], "kind": r["kind"], "title": r["title"],
            "session_no": r["session_no"], "role": r["role"],
            "category": r["category"], "result": r["result"],
            "submitted_date": _date_str(r["submitted_date"]),
            "voted_date": _date_str(r["voted_date"]),
            "votes_attached": r["votes_attached"],
        })
    return out


def get_member_elections(
    member_name: str,
    uri: str | None = None,
    user: str | None = None,
    password: str | None = None,
) -> list[dict[str, Any]]:
    """指定議員の当落履歴 (RAN_IN) + その選挙の任期。"""
    cypher = (
        "MATCH (m:Member {name:$name})-[r:RAN_IN]->(e:Election)\n"
        "RETURN e.id AS id, e.kind AS kind, e.date AS date, e.round AS round,\n"
        "       e.term_start AS term_start, e.term_end AS term_end,\n"
        "       r.party AS party, r.constituency AS constituency,\n"
        "       r.votes AS votes, r.elected AS elected, r.status AS status\n"
        "ORDER BY e.date"
    )
    driver = get_driver(uri, user, password)
    try:
        rows = run_read(driver, cypher, name=member_name)
    finally:
        driver.close()
    return [
        {
            "id": r["id"], "kind": r["kind"], "date": _date_str(r["date"]),
            "round": r["round"], "party": r["party"],
            "constituency": r["constituency"], "votes": r["votes"],
            "elected": r["elected"], "status": r["status"],
            "term_start": _date_str(r["term_start"]),
            "term_end": _date_str(r["term_end"]),
        }
        for r in rows
    ]


def get_members_active_on(
    year: int | None = None,
    date_iso: str | None = None,
    house: str | None = None,
    party: str | None = None,
    uri: str | None = None,
    user: str | None = None,
    password: str | None = None,
) -> list[dict[str, Any]]:
    """指定年 (またはISO日付) に在任していた議員を返す。

    year=2025 なら 2025-01-01 ~ 2025-12-31 のどこかに在任していた議員。
    date_iso='2025-07-15' なら、その日に任期内だった議員。
    house='衆議院' / '参議院' で院をフィルタ。party (canonical 名) で党フィルタ。
    """
    if not year and not date_iso:
        raise ValueError("year または date_iso を指定")
    if date_iso:
        date_from = date_iso
        date_until = date_iso
    else:
        date_from = f"{year:04d}-01-01"
        date_until = f"{year:04d}-12-31"

    where = [
        "r.elected = true",
        "e.term_start <= date($date_until)",
        "e.term_end   >= date($date_from)",
    ]
    params: dict[str, Any] = {"date_from": date_from, "date_until": date_until}
    if house:
        kind = "衆院選" if house == "衆議院" else "参院選"
        where.append("e.kind = $kind")
        params["kind"] = kind
    if party:
        where.append("r.party = $party")
        params["party"] = party

    cypher = (
        "MATCH (m:Member)-[r:RAN_IN]->(e:Election)\n"
        f"WHERE {' AND '.join(where)}\n"
        "RETURN DISTINCT m.name AS name, e.kind AS kind,\n"
        "       r.party AS party, r.constituency AS constituency,\n"
        "       e.term_start AS term_start, e.term_end AS term_end\n"
        "ORDER BY kind, party, name"
    )
    driver = get_driver(uri, user, password)
    try:
        rows = run_read(driver, cypher, **params)
    finally:
        driver.close()
    return [
        {
            "name": r["name"], "kind": r["kind"], "party": r["party"],
            "constituency": r["constituency"],
            "term_start": _date_str(r["term_start"]),
            "term_end": _date_str(r["term_end"]),
        }
        for r in rows
    ]
