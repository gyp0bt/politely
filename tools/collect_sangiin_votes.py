"""参議院押しボタン投票を一括収集してJSONLに保存する。

例:
  python tools/collect_sangiin_votes.py --sessions 217,219 -o data/sangiin_votes.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
from pathlib import Path

from ppp.sangiin import fetch_session_index, fetch_vote, polite_sleep


def collect_session(session_no: int) -> list[dict]:
    out: list[dict] = []
    try:
        idx = fetch_session_index(session_no)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            print(f"第{session_no}回は議案ページなし (404), スキップ", file=sys.stderr)
            return out
        raise
    print(f"第{session_no}回: {len(idx)} 議案を収集", file=sys.stderr)
    for i, row in enumerate(idx):
        polite_sleep()
        try:
            vote = fetch_vote(session_no, row["url_path"])
        except urllib.error.URLError as e:
            print(
                f"  ! 第{session_no}回 {row['url_path']} 取得失敗: {e}",
                file=sys.stderr,
            )
            continue
        vote["index_title"] = row.get("title")
        out.append(vote)
        if (i + 1) % 10 == 0:
            print(f"  第{session_no}回: {i+1}/{len(idx)} 完了", file=sys.stderr)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="参議院押しボタン投票を一括収集")
    parser.add_argument("--sessions", required=True, help="例: 215,217,219,221")
    parser.add_argument("--output", "-o", default="data/sangiin_votes.jsonl")
    args = parser.parse_args()

    sessions = [int(s.strip()) for s in args.sessions.split(",") if s.strip()]
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    total_votes = 0
    total_member_votes = 0
    with out_path.open("w", encoding="utf-8") as f:
        for s in sessions:
            for v in collect_session(s):
                f.write(json.dumps(v, ensure_ascii=False) + "\n")
                total_votes += 1
                total_member_votes += (
                    len(v["for_members"]) + len(v["against_members"])
                )

    print(
        f"完了: {total_votes} 議案 / 議員票 (賛+反) {total_member_votes} 件 → {out_path}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
