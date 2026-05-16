"""国会会議録検索APIから高市早苗氏の直近の発言を取得する。

API仕様: https://kokkai.ndl.go.jp/api.html
発言単位エンドポイント: https://kokkai.ndl.go.jp/api/speech
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from datetime import date, timedelta

API_ENDPOINT = "https://kokkai.ndl.go.jp/api/speech"


def fetch_speeches(
    speaker: str,
    date_from: str,
    date_until: str,
    maximum_records: int = 10,
    start_record: int = 1,
) -> dict:
    params = {
        "speaker": speaker,
        "from": date_from,
        "until": date_until,
        "recordPacking": "json",
        "maximumRecords": maximum_records,
        "startRecord": start_record,
    }
    url = f"{API_ENDPOINT}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def collect_recent(speaker: str, target_count: int, lookback_days: int) -> list[dict]:
    """直近の発言を新しい順に target_count 件集める。

    APIは古い順に返すため、期間内の全件を取得してから日付降順に並べ替える。
    """
    until = date.today()
    date_from = (until - timedelta(days=lookback_days)).isoformat()
    date_until = until.isoformat()

    speeches: list[dict] = []
    start = 1
    while True:
        data = fetch_speeches(
            speaker=speaker,
            date_from=date_from,
            date_until=date_until,
            maximum_records=100,
            start_record=start,
        )
        records = data.get("speechRecord", [])
        speeches.extend(records)
        next_pos = data.get("nextRecordPosition")
        if not next_pos:
            break
        start = int(next_pos)

    speeches.sort(key=lambda r: (r.get("date", ""), r.get("speechOrder", 0)), reverse=True)
    return speeches[:target_count]


def format_speech(record: dict, max_len: int = 400) -> str:
    text = record.get("speech", "")
    if len(text) > max_len:
        text = text[:max_len] + "…"
    return (
        f"[{record.get('date')}] 第{record.get('session')}回 "
        f"{record.get('nameOfHouse')} {record.get('nameOfMeeting')}\n"
        f"  発言者: {record.get('speaker')} ({record.get('speakerPosition') or '—'})\n"
        f"  URL: {record.get('speechURL')}\n"
        f"  本文: {text}\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="高市早苗氏の直近の国会発言を取得")
    parser.add_argument("--speaker", default="高市早苗", help="発言者名（部分一致）")
    parser.add_argument("--count", type=int, default=10, help="取得件数（直近から）")
    parser.add_argument("--days", type=int, default=365, help="遡る日数")
    parser.add_argument("--json", action="store_true", help="JSON形式で出力")
    args = parser.parse_args()

    try:
        speeches = collect_recent(args.speaker, args.count, args.days)
    except urllib.error.URLError as e:
        print(f"API取得エラー: {e}", file=sys.stderr)
        return 1

    if not speeches:
        print(f"{args.speaker} の発言は直近 {args.days} 日内に見つかりませんでした。")
        return 0

    if args.json:
        json.dump(speeches, sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        print(f"=== {args.speaker} の直近 {len(speeches)} 件の発言 ===\n")
        for rec in speeches:
            print(format_speech(rec))

    return 0


if __name__ == "__main__":
    sys.exit(main())
