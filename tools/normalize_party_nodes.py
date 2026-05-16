"""Party ノードと VOTED.party / RAN_IN.party を ppp.parties の正規化辞書で統合する。

冪等。alias ノードに紐づく BELONGS_TO / SUBMITTED_BY_PARTY を canonical ノードに付け替えてから
alias ノードを削除する。
"""

from __future__ import annotations

import argparse
import os
import sys

from ppp.graph import DEFAULT_PASSWORD, DEFAULT_URI, DEFAULT_USER, get_driver, run_read
from ppp.parties import PARTY_ALIASES, normalize_party, split_parties


def main() -> int:
    parser = argparse.ArgumentParser(description="Party ノードを正規化辞書で統合")
    parser.add_argument("--uri", default=os.environ.get("NEO4J_URI", DEFAULT_URI))
    parser.add_argument("--user", default=os.environ.get("NEO4J_USER", DEFAULT_USER))
    parser.add_argument(
        "--password", default=os.environ.get("NEO4J_PASSWORD", DEFAULT_PASSWORD)
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    alias_to_canon: dict[str, str] = {}
    for canon, aliases in PARTY_ALIASES.items():
        for a in aliases:
            if a != canon:
                alias_to_canon[a] = canon

    driver = get_driver(args.uri, args.user, args.password)
    try:
        # 既存 Party ノードのうち、PARTY_ALIASES に含まれない名前も正規化対象に
        parties = run_read(driver, "MATCH (p:Party) RETURN p.name AS name")
        # ";" 入り連名 Party は分割対象
        compound: dict[str, list[str]] = {}
        for row in parties:
            name = row["name"]
            if not name:
                continue
            if ";" in name or "；" in name:
                splits = split_parties(name)
                if splits:
                    compound[name] = splits
                continue
            canon = normalize_party(name)
            if canon and canon != name:
                alias_to_canon[name] = canon

        if not alias_to_canon and not compound:
            print("no aliases to merge", file=sys.stderr)
            return 0

        print(f"will merge {len(alias_to_canon)} single-alias parties:", file=sys.stderr)
        for a, c in sorted(alias_to_canon.items()):
            print(f"  '{a}' -> '{c}'", file=sys.stderr)
        if compound:
            print(f"will split {len(compound)} compound parties:", file=sys.stderr)
            for a, cs in sorted(compound.items()):
                print(f"  '{a}' -> {cs}", file=sys.stderr)

        if not alias_to_canon:
            print("no aliases to merge", file=sys.stderr)
            return 0

        print(f"will merge {len(alias_to_canon)} alias parties:", file=sys.stderr)
        for a, c in sorted(alias_to_canon.items()):
            print(f"  '{a}' -> '{c}'", file=sys.stderr)

        if args.dry_run:
            return 0

        with driver.session() as sess:
            # canonical Party を先に MERGE で確保
            canons = set(alias_to_canon.values())
            for cs in compound.values():
                canons.update(cs)
            sess.run(
                "UNWIND $names AS n MERGE (:Party {name: n})",
                names=list(canons),
            )

            # 0) 連名 Party の分解: BELONGS_TO を各分割党に複製してから alias を切る
            for alias, splits in compound.items():
                sess.run(
                    """
                    UNWIND $splits AS canon_name
                    MATCH (m:Member)-[:BELONGS_TO]->(alias:Party {name: $alias})
                    MATCH (canon:Party {name: canon_name})
                    MERGE (m)-[:BELONGS_TO]->(canon)
                    """,
                    alias=alias, splits=splits,
                )
                sess.run(
                    """
                    UNWIND $splits AS canon_name
                    MATCH (b:Bill)-[:SUBMITTED_BY_PARTY]->(alias:Party {name: $alias})
                    MATCH (canon:Party {name: canon_name})
                    MERGE (b)-[:SUBMITTED_BY_PARTY]->(canon)
                    """,
                    alias=alias, splits=splits,
                )
                sess.run(
                    """
                    MATCH (alias:Party {name: $alias})
                    DETACH DELETE alias
                    """,
                    alias=alias,
                )
            # 1) VOTED.party 正規化 (参議院由来)
            sess.run(
                """
                UNWIND $rows AS row
                MATCH (:Member)-[r:VOTED]->(:Vote)
                WHERE r.party = row.alias
                SET r.party = row.canonical
                """,
                rows=[{"alias": a, "canonical": c} for a, c in alias_to_canon.items()],
            )
            # 2) RAN_IN.party 正規化 (念のため)
            sess.run(
                """
                UNWIND $rows AS row
                MATCH (:Member)-[r:RAN_IN]->(:Election)
                WHERE r.party = row.alias
                SET r.party = row.canonical
                """,
                rows=[{"alias": a, "canonical": c} for a, c in alias_to_canon.items()],
            )
            # 3) BELONGS_TO 付け替え (alias → canonical)
            sess.run(
                """
                UNWIND $rows AS row
                MATCH (m:Member)-[b:BELONGS_TO]->(alias:Party {name: row.alias})
                MATCH (canon:Party {name: row.canonical})
                MERGE (m)-[:BELONGS_TO]->(canon)
                DELETE b
                """,
                rows=[{"alias": a, "canonical": c} for a, c in alias_to_canon.items()],
            )
            # 4) SUBMITTED_BY_PARTY 付け替え (今回は新 jsonl 投入で alias 側は生まれてないはずだが念のため)
            sess.run(
                """
                UNWIND $rows AS row
                MATCH (b:Bill)-[s:SUBMITTED_BY_PARTY]->(alias:Party {name: row.alias})
                MATCH (canon:Party {name: row.canonical})
                MERGE (b)-[:SUBMITTED_BY_PARTY]->(canon)
                DELETE s
                """,
                rows=[{"alias": a, "canonical": c} for a, c in alias_to_canon.items()],
            )
            # 5) 孤立した alias ノードを削除
            sess.run(
                """
                UNWIND $aliases AS name
                MATCH (alias:Party {name: name})
                WHERE NOT (alias)<-[:BELONGS_TO]-() AND NOT (alias)<-[:SUBMITTED_BY_PARTY]-()
                DETACH DELETE alias
                """,
                aliases=list(alias_to_canon.keys()),
            )

        print("done.", file=sys.stderr)
    finally:
        driver.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
