"""data/ministry_councils.csv を Neo4j に取り込む CLI。

  python tools/import_ministry_councils.py [-i data/ministry_councils.csv]
"""

from __future__ import annotations

import argparse
import csv
import os
import sys

from ppp.graph import (
    DEFAULT_PASSWORD,
    DEFAULT_URI,
    DEFAULT_USER,
    ensure_constraints,
    get_driver,
    import_ministry_council,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="省庁×審議会 CSV を取り込む")
    parser.add_argument("-i", "--input", default="data/ministry_councils.csv")
    parser.add_argument("--uri", default=os.environ.get("NEO4J_URI", DEFAULT_URI))
    parser.add_argument("--user", default=os.environ.get("NEO4J_USER", DEFAULT_USER))
    parser.add_argument(
        "--password", default=os.environ.get("NEO4J_PASSWORD", DEFAULT_PASSWORD)
    )
    args = parser.parse_args()

    driver = get_driver(args.uri, args.user, args.password)
    n = 0
    try:
        ensure_constraints(driver)
        with open(args.input, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                ministry = (row.get("ministry") or "").strip()
                council = (row.get("council") or "").strip()
                if ministry and council:
                    import_ministry_council(driver, ministry, council)
                    n += 1
        print(f"pairs={n}", file=sys.stderr)
    finally:
        driver.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
