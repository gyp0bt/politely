"""衆議院議案DB から指定会期の議案を一括収集して JSONL に書き出す CLI。

  python tools/collect_bills.py --sessions 217,219 -o data/bills.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys

from ppp.bills import collect_session


def main() -> int:
    parser = argparse.ArgumentParser(description="衆議院議案を JSONL に収集")
    parser.add_argument("--sessions", required=True, help="例: 217,219")
    parser.add_argument("-o", "--output", default="data/bills.jsonl")
    args = parser.parse_args()

    sessions = [int(s) for s in args.sessions.split(",") if s.strip()]
    n_ok = 0
    n_err = 0
    with open(args.output, "w", encoding="utf-8", buffering=1) as f:
        for s in sessions:
            print(f"[session {s}] start", file=sys.stderr, flush=True)
            for bill in collect_session(s):
                f.write(json.dumps(bill, ensure_ascii=False) + "\n")
                if "_error" in bill:
                    n_err += 1
                else:
                    n_ok += 1
            print(f"[session {s}] done n_ok={n_ok} n_err={n_err}", file=sys.stderr, flush=True)
    print(f"bills={n_ok}  errors={n_err}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
