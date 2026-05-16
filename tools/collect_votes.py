"""直近の本会議から記名投票を一括収集してJSONLに保存する。

例: python tools/collect_votes.py -o data/votes.jsonl --n-meetings 300
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
from pathlib import Path

from ppp.shugiin import extract_votes, fetch_meetings, polite_sleep


def collect_bulk(
    house: str = "衆議院",
    meeting: str = "本会議",
    n_meetings: int = 50,
    page_size: int = 10,
) -> list[dict]:
    out: list[dict] = []
    start = 1
    fetched = 0
    while fetched < n_meetings:
        batch = min(page_size, n_meetings - fetched)
        data = fetch_meetings(
            house=house,
            meeting=meeting,
            maximum_records=batch,
            start_record=start,
        )
        records = data.get("meetingRecord", [])
        if not records:
            break
        for rec in records:
            fetched += 1
            votes = extract_votes(rec)
            if not votes:
                continue
            out.append(
                {
                    "meeting": {
                        "issueID": rec.get("issueID"),
                        "session": rec.get("session"),
                        "nameOfHouse": rec.get("nameOfHouse"),
                        "nameOfMeeting": rec.get("nameOfMeeting"),
                        "issue": rec.get("issue"),
                        "date": rec.get("date"),
                        "meetingURL": rec.get("meetingURL"),
                    },
                    "votes": votes,
                }
            )
            if fetched >= n_meetings:
                break
        next_pos = data.get("nextRecordPosition")
        if not next_pos or fetched >= n_meetings:
            break
        start = int(next_pos)
        polite_sleep()
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="記名投票を一括収集してJSONLに保存")
    parser.add_argument("--output", "-o", default="data/votes.jsonl")
    parser.add_argument("--n-meetings", type=int, default=50)
    parser.add_argument("--house", default="衆議院")
    parser.add_argument("--meeting", default="本会議")
    args = parser.parse_args()

    try:
        results = collect_bulk(
            house=args.house,
            meeting=args.meeting,
            n_meetings=args.n_meetings,
        )
    except urllib.error.URLError as e:
        print(f"API取得エラー: {e}", file=sys.stderr)
        return 1

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for entry in results:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    n_votes = sum(len(e["votes"]) for e in results)
    n_member_votes = sum(
        v["for_members_n"] + v["against_members_n"] for e in results for v in e["votes"]
    )
    print(
        f"会議 {len(results)} 件 / 記名投票 {n_votes} 件 / 議員票 {n_member_votes} 件 → {out_path}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
