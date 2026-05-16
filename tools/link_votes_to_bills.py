"""Vote.subject ⇔ Bill.title を突合して (Vote)-[:ON]->(Bill) を張る CLI。

突合キー: (session_no, normalized_title)。同セッション内で正規化後タイトルが一致すれば結ぶ。
正規化:
  - 全角→半角の数字
  - 「（修正案）」「（趣旨説明）」「（参議院送付）」など括弧書きを除去
  - 末尾の「外○○件」を除去
  - 空白除去
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import defaultdict

from ppp.graph import (
    DEFAULT_PASSWORD,
    DEFAULT_URI,
    DEFAULT_USER,
    get_driver,
    run_read,
)


_PAREN_RE = re.compile(r"[（(][^（）()]*[）)]")
_EXT_TAIL_RE = re.compile(r"外[〇零一二三四五六七八九十百千０-９0-9]+(?:件|案)?$")


def normalize(title: str | None) -> str:
    if not title:
        return ""
    t = title
    t = t.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    for _ in range(3):
        t = _PAREN_RE.sub("", t)
    t = _EXT_TAIL_RE.sub("", t)
    t = re.sub(r"\s|　", "", t)
    return t


# Vote → 完全に Bill 対応がない種類のキーワード (人事承認・NHK財務承認 等)
_NON_BILL_KEYWORDS = (
    "内閣総理大臣指名",
    "国家公務員等の任命",
    "日本放送協会",
    "予備費",
    "予算外二案",
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Vote ↔ Bill 突合")
    parser.add_argument("--uri", default=os.environ.get("NEO4J_URI", DEFAULT_URI))
    parser.add_argument("--user", default=os.environ.get("NEO4J_USER", DEFAULT_USER))
    parser.add_argument(
        "--password", default=os.environ.get("NEO4J_PASSWORD", DEFAULT_PASSWORD)
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    driver = get_driver(args.uri, args.user, args.password)
    try:
        bills = run_read(driver, "MATCH (b:Bill) RETURN b.id AS id, b.title AS title, b.session_no AS s")
        votes = run_read(driver, "MATCH (v:Vote) RETURN v.id AS id, v.subject AS title, v.session_no AS s")
        # bill index: (session, normalized_title) -> bill_id (collision -> list)
        idx_session: dict[tuple[int, str], list[str]] = defaultdict(list)
        idx_loose: dict[str, list[str]] = defaultdict(list)
        for b in bills:
            n = normalize(b["title"])
            if not n:
                continue
            idx_session[(b["s"], n)].append(b["id"])
            idx_loose[n].append(b["id"])

        links: list[tuple[str, str]] = []
        unmatched = 0
        ambiguous = 0
        skipped_non_bill = 0
        for v in votes:
            subj = v["title"] or ""
            if any(kw in subj for kw in _NON_BILL_KEYWORDS):
                skipped_non_bill += 1
                continue
            n = normalize(subj)
            if not n:
                continue
            cands = idx_session.get((v["s"], n)) or []
            if not cands:
                cands = idx_loose.get(n, [])
            if len(cands) == 1:
                links.append((v["id"], cands[0]))
            elif len(cands) > 1:
                # 複数候補: 同セッションを優先、それも複数なら最大 session_no を取る
                same = [c for c in cands if (v["s"], n) in idx_session and c in idx_session[(v["s"], n)]]
                if len(same) == 1:
                    links.append((v["id"], same[0]))
                else:
                    ambiguous += 1
            else:
                unmatched += 1

        print(
            f"votes={len(votes)} bills={len(bills)} "
            f"linked={len(links)} unmatched={unmatched} ambiguous={ambiguous} "
            f"skipped_non_bill={skipped_non_bill}",
            file=sys.stderr,
        )

        if args.dry_run or not links:
            return 0
        with driver.session() as sess:
            sess.run(
                """
                UNWIND $rows AS r
                MATCH (v:Vote {id: r.vid}), (b:Bill {id: r.bid})
                MERGE (v)-[:ON]->(b)
                """,
                rows=[{"vid": vid, "bid": bid} for vid, bid in links],
            )
        print("links written.", file=sys.stderr)
    finally:
        driver.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
