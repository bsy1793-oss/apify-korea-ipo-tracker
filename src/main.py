"""Apify Actor entry point — Korea IPO Tracker (38.co.kr).

Run on Apify:   CMD ["python", "-m", "src.main"]   (see Dockerfile)
Local fallback: python3 -m src.local_run ...       (no Apify SDK needed)

Pricing: Pay-Per-Event. Each dataset item pushed is charged as one `ipo-record` event.
The synthetic `apify-actor-start` event is charged by Apify automatically.
Configure the `ipo-record` event in Apify Console → Actor → Publishing → Monetization
before publishing (see store-submission-kit.md). If the event is missing, charging is
skipped with a warning so the run still returns data.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from .korea_ipo import DISCLAIMER, build_config, iter_items

EVENT_RECORD = "ipo-record"
EVENT_DETAIL = "ipo-detail"  # optional add-on event for detail-enriched rows (not charged in v1)

try:  # Apify SDK is preinstalled in apify/actor-python images
    from apify import Actor  # type: ignore
except Exception:  # pragma: no cover - local development without the SDK
    Actor = None


async def charge_safely(event_name: str) -> Any:
    """Charge one event; never crash the run because of billing misconfiguration."""
    try:
        return await Actor.charge(event_name=event_name)
    except Exception as exc:  # noqa: BLE001
        Actor.log.warning(f"Charge '{event_name}' failed: {exc}")
        return None


async def main() -> None:
    if Actor is None:
        raise SystemExit(
            "Apify SDK is not installed. Run locally with: python3 -m src.local_run --help"
        )

    await Actor.init()
    try:
        actor_input = await Actor.get_input() or {}
        cfg = build_config(actor_input)
        Actor.log.info(
            f"Korea IPO Tracker: mode={cfg.mode} maxItems={cfg.max_items} maxPages={cfg.max_pages} "
            f"onlyUpcoming={cfg.only_upcoming} includeDetails={cfg.include_details}"
        )

        pushed = 0
        limit_reached = False
        for item in iter_items(cfg, log=Actor.log.info):
            await Actor.push_data(item)
            pushed += 1
            charge = await charge_safely(EVENT_RECORD)
            if charge is not None and getattr(charge, "event_charge_limit_reached", False):
                limit_reached = True
                Actor.log.warning(
                    "The user's max total charge was reached; stopping after the items already saved."
                )
                break

        summary = {
            "actor": "korea-ipo-tracker",
            "mode": cfg.mode,
            "itemsPushed": pushed,
            "onlyUpcoming": cfg.only_upcoming,
            "includeDetails": cfg.include_details,
            "chargeLimitReached": limit_reached,
            "finishedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "disclaimer": DISCLAIMER,
        }
        await Actor.set_value("SUMMARY", summary)
        Actor.log.info("SUMMARY " + json.dumps(summary, ensure_ascii=False))
    finally:
        await Actor.exit()


if __name__ == "__main__":
    asyncio.run(main())
