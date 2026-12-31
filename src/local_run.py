"""Local runner for the Korea IPO Tracker parsers (no Apify SDK required).

Examples
--------
    # live run, default mode (schedule, upcoming only)
    python3 -m src.local_run --mode schedule --max-items 50 --out samples/sample_schedule.json

    # enrich schedule rows with company detail pages
    python3 -m src.local_run --mode schedule --details --max-details 3 --out sample_output.json

    # replay the captured fixtures offline (deterministic, no network)
    python3 -m src.local_run --mode schedule --offline tests/fixtures --out samples/sample_schedule.json

    # take the whole input JSON from a file (same shape as the Apify input schema)
    python3 -m src.local_run --input input.json --out out.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime

from .korea_ipo import KST, build_config, iter_items


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run the Korea IPO Tracker parsers locally.")
    ap.add_argument("--input", help="JSON file with Actor input (mode, maxItems, ...)")
    ap.add_argument("--mode", default=None)
    ap.add_argument("--max-items", type=int, default=None)
    ap.add_argument("--max-pages", type=int, default=None)
    ap.add_argument("--all", action="store_true", help="include closed/past rows (onlyUpcoming=false)")
    ap.add_argument("--details", action="store_true", help="schedule mode: enrich with detail pages")
    ap.add_argument("--max-details", type=int, default=None)
    ap.add_argument("--pipeline-scope", choices=["all", "approved", "requested"], default=None)
    ap.add_argument("--delay-ms", type=int, default=None)
    ap.add_argument("--offline", metavar="FIXTURES_DIR", help="replay captured fixtures (tests/fixtures)")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD, Asia/Seoul)")
    ap.add_argument("--out", help="write dataset items as a JSON array to this path")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    inp: dict = {}
    if args.input:
        with open(args.input, "r", encoding="utf-8") as fh:
            inp = json.load(fh)
    if args.mode is not None:
        inp["mode"] = args.mode
    if args.max_items is not None:
        inp["maxItems"] = args.max_items
    if args.max_pages is not None:
        inp["maxPages"] = args.max_pages
    if args.all:
        inp["onlyUpcoming"] = False
    if args.details:
        inp["includeDetails"] = True
    if args.max_details is not None:
        inp["maxDetails"] = args.max_details
    if args.pipeline_scope is not None:
        inp["pipelineScope"] = args.pipeline_scope
    if args.delay_ms is not None:
        inp["requestDelayMs"] = args.delay_ms
    if args.offline:
        inp.setdefault("requestDelayMs", 0)

    today = date.fromisoformat(args.today) if args.today else datetime.now(KST).date()
    cfg = build_config(inp, offline_dir=args.offline, today=today)
    log = None if args.quiet else (lambda msg: print(f"[korea-ipo] {msg}", file=sys.stderr))

    items = list(iter_items(cfg, log=log))
    counts = Counter(i["recordType"] for i in items)
    summary = {
        "mode": cfg.mode,
        "today": today.isoformat(),
        "offline": bool(args.offline),
        "items": len(items),
        "byRecordType": dict(counts),
    }
    if log:
        log("summary: " + json.dumps(summary, ensure_ascii=False))

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(items, fh, ensure_ascii=False, indent=2)
        log and log(f"wrote {len(items)} items to {args.out}")
    elif not args.quiet:
        print(json.dumps(items, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
