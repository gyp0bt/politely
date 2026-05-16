"""Vote.subject をキーワード分類し Vote.category と OF_CATEGORY 関係を更新する CLI。"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter

from ppp.categorize import categorize_all, classify
from ppp.graph import (
    DEFAULT_PASSWORD,
    DEFAULT_URI,
    DEFAULT_USER,
    get_driver,
    iter_vote_subjects,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Vote.subject をキーワード分類")
    parser.add_argument("--uri", default=os.environ.get("NEO4J_URI", DEFAULT_URI))
    parser.add_argument("--user", default=os.environ.get("NEO4J_USER", DEFAULT_USER))
    parser.add_argument(
        "--password", default=os.environ.get("NEO4J_PASSWORD", DEFAULT_PASSWORD)
    )
    parser.add_argument("--dry-run", action="store_true", help="更新せず予測のみ表示")
    args = parser.parse_args()

    driver = get_driver(args.uri, args.user, args.password)
    try:
        if args.dry_run:
            counter: Counter[str] = Counter()
            examples: dict[str, list[str]] = {}
            for _vid, subject in iter_vote_subjects(driver):
                cat = classify(subject)
                counter[cat] += 1
                examples.setdefault(cat, []).append(subject or "")
            for cat, n in counter.most_common():
                print(f"{cat}: {n}", file=sys.stderr)
                for ex in examples[cat][:2]:
                    print(f"  - {ex[:80]}", file=sys.stderr)
            return 0

        counts = categorize_all(driver)
    finally:
        driver.close()

    total = sum(counts.values())
    print(f"categorized: total={total}", file=sys.stderr)
    for cat, n in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"  {cat}: {n}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
