#!/usr/bin/env python3
"""Live health-check script for all configured Follow DB Builders RSS/Atom sources."""

from __future__ import annotations

import argparse
import concurrent.futures
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SKILL_SCRIPTS_DIR = PROJECT_ROOT / ".claude" / "skills" / "follow-db-builders" / "scripts"
sys.path.insert(0, str(SKILL_SCRIPTS_DIR))

from prepare_digest import fetch_single_source, load_sources, parse_datetime  # noqa: E402


def check_one(source: dict, timeout: float) -> dict:
    src, entries, err, elapsed_ms = fetch_single_source(source, max_items=3, max_summary_chars=200, timeout=timeout, retries=1)
    latest_dt = None
    latest_title = ""
    for e in entries:
        if e["published_at"] and latest_dt is None:
            latest_dt = e["published_at"]
            latest_title = e["title"]
    return {
        "id": src.get("id"),
        "name": src.get("name"),
        "group": src.get("group"),
        "source_type": src.get("source_type", "blog"),
        "url": src.get("url"),
        "ok": err is None and len(entries) > 0,
        "items": len(entries),
        "latency_ms": elapsed_ms,
        "latest_published": latest_dt,
        "latest_title": latest_title[:60],
        "error": err,
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Verify live RSS/Atom feeds in sources.json.")
    parser.add_argument("--sources", type=Path, default=None, help="Custom sources.json path")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--only-failed", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    sources = [s for s in load_sources(args.sources) if s.get("enabled", True)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        results = list(ex.map(lambda s: check_one(s, args.timeout), sources))

    ok_count = sum(1 for r in results if r["ok"])
    if args.as_json:
        print(json.dumps({
            "checked_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "total": len(results),
            "ok": ok_count,
            "failed": len(results) - ok_count,
            "results": results,
        }, ensure_ascii=False, indent=2))
        return 0 if ok_count == len(results) else 1

    print(f"共检测 {len(results)} 个已启用信源：成功 {ok_count}，失败 {len(results) - ok_count}\n")
    for r in results:
        if args.only_failed and r["ok"]:
            continue
        mark = "OK  " if r["ok"] else "FAIL"
        info = f"{r['latency_ms']:6.0f}ms | items={r['items']} | {r['latest_published'] or 'no-date':20s} | {r['latest_title']}" if r["ok"] else f"ERROR: {r['error']}"
        print(f"[{mark}] {r['group']:13s} | {r['name']:32s} | {info}")
    return 0 if ok_count == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
