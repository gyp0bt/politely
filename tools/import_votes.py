"""収集済み衆議院JSONLを Neo4j に取り込む。

例:
  python tools/import_votes.py -i data/votes.jsonl
  NEO4J_PASSWORD=... python tools/import_votes.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from ppp.graph import (
    DEFAULT_PASSWORD,
    DEFAULT_URI,
    DEFAULT_USER,
    ensure_constraints,
    get_driver,
    import_shugiin_meeting,
)


def import_jsonl(jsonl_path: Path, driver) -> tuple[int, int, int]:
    n_meetings = n_votes = n_member_votes = 0
    with jsonl_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            entry = json.loads(line)
            nv, nmv = import_shugiin_meeting(driver, entry)
            if nv:
                n_meetings += 1
                n_votes += nv
                n_member_votes += nmv
    return n_meetings, n_votes, n_member_votes


def main() -> int:
    parser = argparse.ArgumentParser(description="衆議院JSONLを Neo4j に取り込む")
    parser.add_argument("--input", "-i", default="data/votes.jsonl")
    parser.add_argument("--uri", default=os.environ.get("NEO4J_URI", DEFAULT_URI))
    parser.add_argument("--user", default=os.environ.get("NEO4J_USER", DEFAULT_USER))
    parser.add_argument(
        "--password", default=os.environ.get("NEO4J_PASSWORD", DEFAULT_PASSWORD)
    )
    args = parser.parse_args()

    inp = Path(args.input)
    if not inp.exists():
        print(f"file not found: {inp}", file=sys.stderr)
        return 1

    driver = get_driver(args.uri, args.user, args.password)
    try:
        ensure_constraints(driver)
        n_m, n_v, n_mv = import_jsonl(inp, driver)
    finally:
        driver.close()
    print(
        f"imported (衆議院): meetings={n_m}, votes={n_v}, member_votes={n_mv}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
