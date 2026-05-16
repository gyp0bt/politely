"""Bill.title をキーワード分類し Bill.category と OF_CATEGORY 関係を更新する CLI。

  python tools/categorize_bills.py [--dry-run]
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter

from ppp.categorize import classify
from ppp.graph import (
    DEFAULT_PASSWORD,
    DEFAULT_URI,
    DEFAULT_USER,
    get_driver,
    iter_bill_titles,
    set_bill_categories,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Bill.title をキーワード分類")
    parser.add_argument("--uri", default=os.environ.get("NEO4J_URI", DEFAULT_URI))
    parser.add_argument("--user", default=os.environ.get("NEO4J_USER", DEFAULT_USER))
    parser.add_argument(
        "--password", default=os.environ.get("NEO4J_PASSWORD", DEFAULT_PASSWORD)
    )
    parser.add_argument("--dry-run", action="store_true", help="更新せず予測のみ表示")
    args = parser.parse_args()

    driver = get_driver(args.uri, args.user, args.password)
    try:
        id_to_cat: dict[str, str] = {}
        counter: Counter[str] = Counter()
        for bid, title in iter_bill_titles(driver):
            cat = classify(title)
            id_to_cat[bid] = cat
            counter[cat] += 1
        if not args.dry_run:
            set_bill_categories(driver, id_to_cat)
        for cat, n in counter.most_common():
            print(f"{cat}: {n}", file=sys.stderr)
        print(f"total: {sum(counter.values())}", file=sys.stderr)
    finally:
        driver.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
