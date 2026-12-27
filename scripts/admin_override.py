#!/usr/bin/env python3
"""
Admin CLI for managing authoritative manual fixture overrides in data/overrides.json.
Overrides ALWAYS take precedence over automated API syncs.

Examples:
  python3 scripts/admin_override.py list
  python3 scripts/admin_override.py set pl-2026-mw17-cov-che --status PST --reason "Official postponement" --by editor
  python3 scripts/admin_override.py remove pl-2026-mw17-cov-che
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OVERRIDES_PATH = ROOT / "data" / "overrides.json"


def load() -> dict:
    if not OVERRIDES_PATH.exists():
        return {"_comment": "Admin-controlled manual fixture corrections.", "overrides": {}}
    return json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))


def save(data: dict) -> None:
    OVERRIDES_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage Fútbol Libre fixture overrides")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="List active overrides")

    p_set = sub.add_parser("set", help="Create or update a fixture override")
    p_set.add_argument("fixture_id")
    p_set.add_argument("--kickoff-utc")
    p_set.add_argument("--status")
    p_set.add_argument("--home-score", type=int)
    p_set.add_argument("--away-score", type=int)
    p_set.add_argument("--channel-hint")
    p_set.add_argument("--notes")
    p_set.add_argument("--reason", required=True)
    p_set.add_argument("--by", default="admin")

    p_rm = sub.add_parser("remove", help="Remove an override")
    p_rm.add_argument("fixture_id")

    args = parser.parse_args()
    data = load()

    if args.cmd == "list":
        print(json.dumps(data.get("overrides", {}), ensure_ascii=False, indent=2))
        return

    if args.cmd == "remove":
        if args.fixture_id in data.get("overrides", {}):
            del data["overrides"][args.fixture_id]
            save(data)
            print(f"Removed override: {args.fixture_id}")
        else:
            print(f"Not found: {args.fixture_id}")
        return

    patch = {}
    if args.kickoff_utc is not None:
        patch["kickoffUtc"] = args.kickoff_utc
    if args.status is not None:
        patch["statusCode"] = args.status.upper()
    if args.home_score is not None:
        patch["homeScore"] = args.home_score
    if args.away_score is not None:
        patch["awayScore"] = args.away_score
    if args.channel_hint is not None:
        patch["channelHint"] = args.channel_hint
    if args.notes is not None:
        patch["notes"] = args.notes

    data.setdefault("overrides", {})[args.fixture_id] = {
        "reason": args.reason,
        "updatedBy": args.by,
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "patch": patch,
    }
    save(data)
    print(f"Saved override for {args.fixture_id}. Run `python3 scripts/sync_fixtures.py` to apply.")


if __name__ == "__main__":
    main()
