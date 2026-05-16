"""bills.jsonl → Neo4j 取り込み。冪等。

  python tools/import_bills.py -i data/bills.jsonl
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
    import_bill,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Bill JSONL を Neo4j に取り込む")
    parser.add_argument("-i", "--input", default="data/bills.jsonl")
    parser.add_argument("--uri", default=os.environ.get("NEO4J_URI", DEFAULT_URI))
    parser.add_argument("--user", default=os.environ.get("NEO4J_USER", DEFAULT_USER))
    parser.add_argument(
        "--password", default=os.environ.get("NEO4J_PASSWORD", DEFAULT_PASSWORD)
    )
    args = parser.parse_args()

    driver = get_driver(args.uri, args.user, args.password)
    try:
        ensure_constraints(driver)
        n_bills = 0
        n_subs = 0
        n_mns = 0
        with open(args.input, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                bill = json.loads(line)
                if "_error" in bill:
                    continue
                s, m = import_bill(driver, bill)
                n_bills += 1
                n_subs += s
                n_mns += m
        print(f"bills={n_bills}  submitters={n_subs}  ministries={n_mns}", file=sys.stderr)
    finally:
        driver.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
