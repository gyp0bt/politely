"""国会議員一覧 (現職) スクレイパ。

直近の選挙について `(Member)-[:RAN_IN]->(Election)` を当選者ベースで取得する。
落選候補者データは v2 のスコープ (総務省 PDF が要 PDF パース)。

衆議院: shugiin.go.jp/internet/itdb_annai.nsf/html/statics/syu/1giin.htm
   - 表: 氏名 / ふりがな / 会派 / 選挙区 / 当選回数
   - 全員 shu-50 (2024-10-27) で当選した現職とみなす

参議院: sangiin.go.jp/japanese/joho1/kousei/giin/{N}/giin.htm
   - 表: 議員氏名 / 読み方 / 会派 / 選挙区 / 任期満了
   - 任期満了から所属選挙を逆算する (任期満了 - 6年 = 当選年):
       任期満了 令和10年7月 (2028) → san-26 (2022)
       任期満了 令和13年7月 (2031) → san-27 (2025)
"""

from __future__ import annotations

import re
import urllib.request
from datetime import date

from ppp.parties import normalize_party
from ppp.shugiin import polite_sleep

UA_SHU = "ppp-research-bot/0.1 (member list)"
UA_SAN = "Mozilla/5.0 (X11; Linux) Firefox/120.0 ppp-research-bot/0.1"

SHU_URL_TEMPLATE = "https://www.shugiin.go.jp/internet/itdb_annai.nsf/html/statics/syu/{n}giin.htm"
SHU_PAGES = list(range(1, 11))  # 1giin.htm ... 10giin.htm (50音順)
SAN_URL = "https://www.sangiin.go.jp/japanese/joho1/kousei/giin/current/giin.htm"

# 当選回次 → 投票日 (主要選挙のみ)
SHU_ELECTION_DATES = {
    47: "2014-12-14",
    48: "2017-10-22",
    49: "2021-10-31",
    50: "2024-10-27",
}
SAN_ELECTION_DATES = {
    23: "2013-07-21",
    24: "2016-07-10",
    25: "2019-07-21",
    26: "2022-07-10",
    27: "2025-07-20",  # 予定 (任期満了日から逆算)
}

DEFAULT_SHU_ROUND = 50  # 2024-10-27 第50回
# 参議院は 任期満了 → 当選回次
SAN_TERM_END_TO_ROUND = {
    "令和7": 25,    # 2025-07: 第25回 (2019) — 既に任期切れ
    "令和10": 26,   # 2028-07: 第26回 (2022)
    "令和13": 27,   # 2031-07: 第27回 (2025)
}


def _fetch(url: str, ua: str, encoding: str | None = None) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": ua,
        "Referer": url,
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    if encoding:
        return raw.decode(encoding, errors="replace")
    for enc in ("utf-8", "shift_jis", "cp932", "euc-jp"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


_TAG_RE = re.compile(r"<[^>]+>")
_ROW_RE = re.compile(r"<TR[^>]*>(.*?)</TR>", re.S | re.I)
_CELL_RE = re.compile(r"<TD[^>]*>(.*?)</TD>", re.S | re.I)
_NAME_SUFFIX_RE = re.compile(r"君$")
_FULL_SPACE = re.compile(r"[\s　]+")


def _text(html: str) -> str:
    s = _TAG_RE.sub(" ", html)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&")
    s = _FULL_SPACE.sub(" ", s)
    return s.strip()


def _shu_constituency(raw: str) -> tuple[str | None, str]:
    """選挙区文字列を ((id用) 識別子, kind) に分解。
    例: "岡山1" -> ("岡山1", "小選挙区")
        "（比）北関東" -> ("北関東", "比例代表(衆)")
    """
    r = raw.strip()
    if not r:
        return None, "小選挙区"
    m = re.match(r"[（(]比[）)]\s*(.+)", r)
    if m:
        return m.group(1).strip(), "比例代表(衆)"
    return r, "小選挙区"


def _san_constituency(raw: str) -> tuple[str | None, str]:
    r = raw.strip()
    if r == "比例" or r.startswith("比例"):
        return None, "比例代表(参)"
    return r, "選挙区(参)"


def parse_shu_members(sleep: bool = True) -> list[dict]:
    """衆議院 議員一覧 (50音順、10ページ分) をパースして 1 つのリストにする。"""
    out: list[dict] = []
    seen_names: set[str] = set()
    for n in SHU_PAGES:
        url = SHU_URL_TEMPLATE.format(n=n)
        try:
            text = _fetch(url, UA_SHU, encoding="shift_jis")
        except Exception:
            continue
        if sleep:
            polite_sleep(0.3, 0.8)
        for tr in _ROW_RE.findall(text):
            cells = [_text(c) for c in _CELL_RE.findall(tr)]
            if len(cells) < 5:
                continue
            name = _NAME_SUFFIX_RE.sub("", cells[0]).replace(" ", "")
            kana = cells[1]
            party = cells[2]
            const_raw = cells[3]
            cnt_raw = cells[4]
            if not name or "氏名" in name:
                continue
            if name in seen_names:
                continue
            seen_names.add(name)
            const_name, const_kind = _shu_constituency(const_raw)
            cnt_m = re.match(r"(\d+)", cnt_raw)
            elected_count = int(cnt_m.group(1)) if cnt_m else None
            out.append({
                "name": name,
                "kana": kana,
                "party": party,
                "constituency": const_name,
                "constituency_kind": const_kind,
                "elected_count": elected_count,
                "raw_count": cnt_raw,
            })
    return out


def parse_san_members() -> list[dict]:
    # 参議院は giin/current/giin.htm が JS リダイレクトで giin/NNN/giin.htm に飛ばす
    # 直接最新ページを開く
    landing = _fetch(SAN_URL, UA_SAN, encoding="utf-8")
    m = re.search(r'location\.replace\("([^"]+)"\)', landing)
    next_url = "https://www.sangiin.go.jp" + m.group(1) if m else SAN_URL
    text = _fetch(next_url, UA_SAN, encoding="utf-8")
    out: list[dict] = []
    for tr in _ROW_RE.findall(text):
        cells = [_text(c) for c in _CELL_RE.findall(tr)]
        if len(cells) < 5:
            continue
        name = cells[0].replace(" ", "")
        kana = cells[1]
        party = cells[2]
        const_raw = cells[3]
        term_end_raw = cells[4]
        if not name or "議員氏名" in name or name in ("あ行","か行","さ行","た行","な行","は行","ま行","や行","ら行","わ行"):
            continue
        const_name, const_kind = _san_constituency(const_raw)
        # 任期満了 → 当選回次
        round_no = None
        term_end_iso = None
        em = re.match(r"(令和|平成)(\d+)年(\d+)月(\d+)日", term_end_raw)
        if em:
            era, y, mo, d = em.group(1), int(em.group(2)), int(em.group(3)), int(em.group(4))
            year = (2018 if era == "令和" else 1988) + y
            term_end_iso = f"{year:04d}-{mo:02d}-{d:02d}"
            key = f"{era}{y}"
            round_no = SAN_TERM_END_TO_ROUND.get(key)
        out.append({
            "name": name,
            "kana": kana,
            "party": party,
            "constituency": const_name,
            "constituency_kind": const_kind,
            "term_end": term_end_iso,
            "round": round_no,
        })
    return out


def build_shu_election(members: list[dict], round_no: int = DEFAULT_SHU_ROUND) -> dict:
    """衆議院 議員一覧 → Election dict (全員 elected=true) を構築。"""
    from ppp.graph import constituency_id, election_id

    eid = election_id("衆院選", round_no)
    date_iso = SHU_ELECTION_DATES.get(round_no, "2024-10-27")
    cands: list[dict] = []
    for m in members:
        const = m.get("constituency")
        kind = m["constituency_kind"]
        cid = constituency_id("衆院選", kind, const)
        cands.append({
            "name": m["name"],
            "party": normalize_party(m.get("party")),
            "party_raw": m.get("party"),
            "constituency": const,
            "constituency_id": cid,
            "constituency_kind": kind,
            "votes": None,
            "vote_share": None,
            "elected": True,
            "list_rank": None,
            "status": "現職",
        })
    return {
        "id": eid,
        "kind": "衆院選",
        "date": date_iso,
        "round": round_no,
        "candidates": cands,
    }


def build_san_elections(members: list[dict]) -> list[dict]:
    """参議院 議員一覧 → 任期満了で分けた複数 Election dict を構築。"""
    from ppp.graph import constituency_id, election_id

    by_round: dict[int, list[dict]] = {}
    for m in members:
        r = m.get("round")
        if r is None:
            continue
        const = m.get("constituency")
        kind = m["constituency_kind"]
        cid = constituency_id("参院選", kind, const)
        by_round.setdefault(r, []).append({
            "name": m["name"],
            "party": normalize_party(m.get("party")),
            "party_raw": m.get("party"),
            "constituency": const,
            "constituency_id": cid,
            "constituency_kind": kind,
            "votes": None,
            "vote_share": None,
            "elected": True,
            "list_rank": None,
            "status": "現職",
        })
    out: list[dict] = []
    for r, cands in sorted(by_round.items()):
        eid = election_id("参院選", r)
        date_iso = SAN_ELECTION_DATES.get(r)
        out.append({
            "id": eid,
            "kind": "参院選",
            "date": date_iso,
            "round": r,
            "candidates": cands,
        })
    return out


def collect_all(sleep: bool = True) -> list[dict]:
    shu = parse_shu_members()
    if sleep:
        polite_sleep(0.5, 1.5)
    san = parse_san_members()
    if sleep:
        polite_sleep(0.5, 1.5)
    elections: list[dict] = [build_shu_election(shu)]
    elections.extend(build_san_elections(san))
    return elections
