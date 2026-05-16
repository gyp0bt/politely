"""衆議院記名投票の試行用CLI: 直近1件を抽出して表示。"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error

from ppp.shugiin import collect_latest


def main() -> int:
    parser = argparse.ArgumentParser(description="直近の衆議院本会議記名投票を1件取得")
    parser.add_argument("--house", default="衆議院")
    parser.add_argument("--meeting", default="本会議")
    parser.add_argument("--max-meetings", type=int, default=5)
    parser.add_argument("--names", action="store_true", help="氏名リストも全件出力")
    args = parser.parse_args()

    try:
        result = collect_latest(
            max_meetings=args.max_meetings, house=args.house, meeting=args.meeting
        )
    except urllib.error.URLError as e:
        print(f"API取得エラー: {e}", file=sys.stderr)
        return 1

    if not result:
        print("記名投票を含む本会議は見つかりませんでした。", file=sys.stderr)
        return 1

    if not args.names:
        for v in result["votes"]:
            v["for_members"] = f"<{len(v['for_members'])} names>"
            v["against_members"] = f"<{len(v['against_members'])} names>"

    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
