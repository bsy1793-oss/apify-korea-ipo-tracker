"""Re-capture the 38.co.kr pages used as offline test fixtures.

Run from the actor directory when the source layout changes:
    python3 scripts/capture_fixtures.py

Writes tests/fixtures/*.html plus capture_meta.json (URL -> file map used by the
offline Fetcher). Polite: one request at a time, ~0.8 s apart.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.korea_ipo import Fetcher, SOURCE_URLS, BASE  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures")

TARGETS = [
    ("schedule_p1.html", SOURCE_URLS["schedule"]),
    ("bookbuilding_schedule_p1.html", SOURCE_URLS["bookbuilding"]),
    ("bookbuilding_results_p1.html", SOURCE_URLS["bookbuilding_results"]),
    ("new_listings_p1.html", SOURCE_URLS["new_listings"]),
    ("pipeline_approved_p1.html", SOURCE_URLS["pipeline_approved"]),
    ("pipeline_requested_p1.html", SOURCE_URLS["pipeline_requested"]),
    ("rights_offerings_p1.html", SOURCE_URLS["rights_offerings"]),
    # two detail pages: an upcoming IPO and an already-listed one (ids may be updated)
    ("detail_2366.html", BASE + "/html/fund/?o=v&no=2366&l=&page=1"),
    ("detail_2341.html", BASE + "/html/fund/?o=v&no=2341&l=&page=1"),
    ("detail_fund2_1846.html", BASE + "/html/fund2/index.htm?o=v&no=1846&l=&page=1"),
]


def main() -> int:
    os.makedirs(FIX, exist_ok=True)
    fetcher = Fetcher(delay_ms=800)
    meta = {
        "capturedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "robotsTxt": {"url": BASE + "/robots.txt", "content": None},
        "requests": [],
    }
    meta["robotsTxt"]["content"] = fetcher.get(BASE + "/robots.txt")
    for name, url in TARGETS:
        text = fetcher.get(url)
        if text is None:
            print(f"SKIP {name}: not found ({url})")
            continue
        raw = text.encode("euc-kr", errors="replace")
        with open(os.path.join(FIX, name), "wb") as fh:
            fh.write(raw)
        meta["requests"].append({"file": name, "url": url, "status": 200, "bytes": len(raw)})
        print(f"{name}: {len(raw)} bytes <- {url}")
    with open(os.path.join(FIX, "capture_meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
