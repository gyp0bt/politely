"""elections.jsonl → Neo4j 取り込み。冪等。

  python tools/import_elections.py -i data/elections.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from ppp.graph import (
    DEFAULT_PASSWORD,
    DEFAULT_URI,
    DEFAULT_USER,
    ensure_constraints,
    get_driver,
    import_election,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Election JSONL を Neo4j に取り込む")
    parser.add_argument("-i", "--input", default="data/elections.jsonl")
    parser.add_argument("--uri", default=os.environ.get("NEO4J_URI", DEFAULT_URI))
    parser.add_argument("--user", default=os.environ.get("NEO4J_USER", DEFAULT_USER))
    parser.add_argument(
        "--password", default=os.environ.get("NEO4J_PASSWORD", DEFAULT_PASSWORD)
    )
    args = parser.parse_args()

    driver = get_driver(args.uri, args.user, args.password)
    try:
        ensure_constraints(driver)
        with open(args.input, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                e = json.loads(line)
                n_c, n_k = import_election(driver, e)
                print(f"{e['id']}: candidates={n_c} constituencies={n_k}", file=sys.stderr)
    finally:
        driver.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
