"""参議院押しボタン投票ページのプローブCLI。"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error

from ppp.sangiin import fetch_session_index, fetch_vote, polite_sleep


def main() -> int:
    parser = argparse.ArgumentParser(description="参議院押しボタン投票プローブ")
    parser.add_argument("--session", type=int, default=217)
    parser.add_argument("--probe", action="store_true", help="議案一覧と先頭1件を表示")
    parser.add_argument("--url-path", help="議案 URL path (例: 217-0620-v001.htm)")
    args = parser.parse_args()

    try:
        if args.url_path:
            vote = fetch_vote(args.session, args.url_path)
            json.dump(vote, sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        elif args.probe:
            idx = fetch_session_index(args.session)
            print(f"# 第{args.session}回国会 議案数: {len(idx)}", file=sys.stderr)
            for r in idx[:5]:
                print(f"  {r['date']} {r['url_path']} {r['title'][:50]}", file=sys.stderr)
            polite_sleep()
            if idx:
                first = idx[0]
                vote = fetch_vote(args.session, first["url_path"])
                v = vote.copy()
                v["for_members"] = f"<{len(vote['for_members'])} names>"
                v["against_members"] = f"<{len(vote['against_members'])} names>"
                v["no_vote_members"] = f"<{len(vote['no_vote_members'])} names>"
                json.dump(v, sys.stdout, ensure_ascii=False, indent=2)
                sys.stdout.write("\n")
        else:
            idx = fetch_session_index(args.session)
            json.dump(idx, sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
    except urllib.error.URLError as e:
        print(f"取得エラー: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
