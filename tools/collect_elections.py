"""国会議員一覧 (現職) から選挙データ JSONL を作る CLI。

  python tools/collect_elections.py -o data/elections.jsonl

直近の衆参 選挙 (現職分のみ、当選者のみ) を 1 ファイルに書き出す。
"""

from __future__ import annotations

import argparse
import json
import sys

from ppp.elections import collect_all


def main() -> int:
    parser = argparse.ArgumentParser(description="現職国会議員一覧 → 選挙 JSONL")
    parser.add_argument("-o", "--output", default="data/elections.jsonl")
    args = parser.parse_args()

    elections = collect_all()
    with open(args.output, "w", encoding="utf-8", buffering=1) as f:
        for e in elections:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
            print(f"{e['id']} kind={e['kind']} date={e['date']} candidates={len(e['candidates'])}",
                  file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
