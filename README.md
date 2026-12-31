# Korea IPO Tracker — 공모주 청약일정, 수요예측, 신규상장

South Korean IPO (공모주) data as clean, English-labelled JSON — the retail subscription calendar, book-building (demand forecast) schedule and results, new-listing first-day performance against the offer price, and the KRX listing approval / request pipeline.

No login, no API key, no proxy, no browser. One HTTP request per list page, plus optional company detail pages.

> Independent tool. Not affiliated with or endorsed by 38 Communications (38.co.kr), the Financial Supervisory Service (DART), or the Korea Exchange. Information only — not investment advice.

---

## What you get

Pick a **mode** in the input. Every row carries `recordType`, Korean company name, ISO dates, numeric KRW fields, the source URL and a UTC `scrapedAt` timestamp.

| `mode` | Korean source table | One row is | Highlights |
| --- | --- | --- | --- |
| `schedule` *(default)* | 공모주 청약일정 (`?o=k`) | One IPO subscription window | subscription start/end, `upcoming` / `open` / `closed` status, days-to-start/end, confirmed vs hope price band, retail competition ratio, underwriters, detail link. With `includeDetails` adds a full `detail` object (below). |
| `bookbuilding` | 수요예측 일정 (`?o=r`) + 수요예측 결과 (`?o=r1`) merged by company | One demand-forecast record | forecast window, result date, hope band, confirmed offer price, `offerPricePosition` (`below_band` / `within_band` / `at_or_above_band_top`), offer amount, **institutional competition ratio**, **lock-up commitment %**, `resultPublished` |
| `new_listings` | 신규상장 (`?o=nw`) | One newly listed IPO | listing date, offer price, first-day open / close and % vs offer, current price, daily change, cumulative return vs offer |
| `pipeline` | 승인종목 (`ipo.htm?key=1`) + 청구종목 (`key=2`) | One company in the listing pipeline | approval date, request date, capital / revenue / net income (KRW million), underwriters, sector, market hint (KOSPI/KOSDAQ) |
| `rights_offerings` | 상장예정일 (`listed_plan.php`) | One rights (실권주) or general (일반공모) offering | listing date, first/final issue price, reference share price, price vs issue %, subscription competition |

### `detail` object (mode `schedule` + `includeDetails: true`)

The company's IPO detail page adds:

- **profile**: market (코스닥 / 유가증권), ticker, sector, CEO, company type, address, homepage, phone, revenue / net income / capital (KRW million)
- **offering terms**: total offering shares, par value, offering structure (`신주모집 : … / 구주매출 : …`), hope band, confirmed price, offer amount
- **calendar**: demand-forecast period, subscription period, allotment notice date, payment date, refund date, listing date
- **demand-forecast result**: institutional competition ratio, lock-up commitment %
- **underwriting syndicate**: company, shares range, quota, role (대표주관 / 공동주관 / 인수회사, …)
- **allocation split**: 우리사주조합 (employee), 기관투자자등 (institutional), 일반청약자 (retail)

One extra request per company, capped by `maxDetails`.

---

## Input

All fields are optional; defaults return the upcoming subscription calendar.

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `mode` | string enum | `schedule` | `schedule` · `bookbuilding` · `new_listings` · `pipeline` · `rights_offerings` |
| `maxItems` | integer 1–2000 | `100` | Stop after this many records are saved. |
| `maxPages` | integer 1–30 | `3` | Result pages (30 rows each) to read per source table. |
| `onlyUpcoming` | boolean | `true` | For `schedule` / `bookbuilding`: keep only windows open today or later (Korea time). Turn **off** to include history — needed to see past book-building results. |
| `includeDetails` | boolean | `false` | `schedule` mode: open each company's detail page and add `detail`. |
| `maxDetails` | integer 1–100 | `10` | Cap on detail pages fetched. |
| `pipelineScope` | string enum | `all` | `pipeline` mode: `all` · `approved` · `requested`. |
| `requestDelayMs` | integer 0–5000 | `800` | Polite pause between HTTP requests. |

Example — the whole upcoming IPO calendar with company details for the first 10 rows:

```json
{ "mode": "schedule", "maxItems": 20, "includeDetails": true, "maxDetails": 10 }
```

Example — recent book-building results (institutional competition ratio and lock-up commitment):

```json
{ "mode": "bookbuilding", "onlyUpcoming": false, "maxItems": 40, "maxPages": 1 }
```

---

## Output example (real rows collected 2026-12-31)

### `schedule` row (with detail enrichment)

```json
{
  "recordType": "ipo_schedule",
  "companyName": "바이다",
  "subscriptionStart": "2027-02-02",
  "subscriptionEnd": "2027-02-03",
  "subscriptionStatus": "upcoming",
  "daysUntilSubscriptionStart": 33,
  "confirmedOfferPriceKrw": null,
  "hopePriceLowKrw": 7000,
  "hopePriceHighKrw": 9000,
  "subscriptionCompetitionRatio": null,
  "underwriters": ["NH투자증권"],
  "underwriterCount": 1,
  "ipoId": "2367",
  "detailUrl": "https://www.38.co.kr/html/fund/?o=v&no=2367&l=&page=1",
  "detail": {
    "progress": "공모주",
    "market": "코스닥",
    "ticker": "489620",
    "sector": "그 외 기타 전자부품 제조업",
    "ceo": "김병성",
    "companyType": "중소일반",
    "revenueMillionKrw": 14432,
    "netIncomeMillionKrw": -3951,
    "capitalMillionKrw": 1388,
    "totalOfferingShares": 2200000,
    "parValueKrw": 100,
    "offeringStructure": "신주모집 : 2,200,000 주 (100%)",
    "hopePriceLowKrw": 7000,
    "hopePriceHighKrw": 9000,
    "confirmedOfferPriceKrw": null,
    "offerAmountMillionKrw": 15400,
    "demandForecastPeriod": {"start": "2027-01-25", "end": "2027-01-29"},
    "subscriptionPeriod": {"start": "2027-02-02", "end": "2027-02-03"},
    "allotmentNoticeDate": "2027-02-05",
    "paymentDate": "2027-02-05",
    "refundDate": "2027-02-05",
    "institutionalCompetitionRatio": null,
    "lockupCommitmentPct": null,
    "syndicate": [],
    "allocation": {
      "employee": null,
      "institutional": "1,540,000~1,650,000 주 (70.0~75.0%)",
      "retail": "550,000~660,000 주 (25.0~30.0%)"
    }
  },
  "source": "38 Communications (38.co.kr) — IPO / 공모주 section",
  "sourceUrl": "https://www.38.co.kr/html/fund/?o=k",
  "scrapedAt": "2026-12-31T02:17:59Z"
}
```

A second live row, with a two-broker syndicate:

```json
"companyName": "피지티",
"subscriptionStart": "2027-01-26", "subscriptionEnd": "2027-01-27",
"hopePriceLowKrw": 15000, "hopePriceHighKrw": 18000,
"underwriters": ["한국투자증권", "유안타증권"],
"detail": {
  "ticker": "483490", "market": "코스닥",
  "demandForecastPeriod": {"start": "2027-01-15", "end": "2027-01-21"},
  "syndicate": [
    {"company": "한국투자증권", "shares": "280,000 ~ 350,000 주", "quota": "4,500 ~ 5,500 주", "role": "대표주관"},
    {"company": "유안타증권", "shares": "70,000 주", "quota": "1,500 주", "role": "인수회사"}
  ]
}
```

### `bookbuilding` row (result published)

```json
{
  "recordType": "bookbuilding",
  "companyName": "제논",
  "forecastStart": "2026-12-03",
  "forecastEnd": "2026-12-09",
  "forecastStatus": "closed",
  "forecastResultDate": "2026-12-03",
  "resultPublished": true,
  "hopePriceLowKrw": 9700,
  "hopePriceHighKrw": 12200,
  "confirmedOfferPriceKrw": 8000,
  "offerPricePosition": "below_band",
  "offerAmountMillionKrw": 14080,
  "institutionalCompetitionRatio": 65.52,
  "lockupCommitmentPct": null,
  "underwriters": ["삼성증권"],
  "underwriterCount": 1,
  "ipoId": "2341",
  "detailUrl": "https://www.38.co.kr/html/fund/?o=v&no=2341&l=&page=1",
  "sourceUrl": "https://www.38.co.kr/html/fund/?o=r",
  "sourceResultsUrl": "https://www.38.co.kr/html/fund/?o=r1",
  "scrapedAt": "2026-12-31T02:18:07Z"
}
```

### `new_listings` row

```json
{
  "recordType": "new_listing",
  "companyName": "제논",
  "listingDate": "2026-12-24",
  "daysSinceListing": 7,
  "offerPriceKrw": 8000,
  "firstDayOpenPriceKrw": 25300,
  "firstDayOpenVsOfferPct": 216.25,
  "firstDayClosePriceKrw": 22850,
  "firstDayCloseVsOfferPct": 185.62,
  "currentPriceKrw": 50100,
  "dailyChangePct": 29.79,
  "returnVsOfferPct": 526.25,
  "ipoId": "2341",
  "detailUrl": "https://www.38.co.kr/html/fund/?o=v&no=2341&l=",
  "sourceUrl": "https://www.38.co.kr/html/fund/?o=nw",
  "scrapedAt": "2026-12-31T02:18:20Z"
}
```

### `pipeline` rows

```json
{
  "recordType": "pipeline_approved",
  "companyName": "소노인터내셔널",
  "marketHint": "KOSPI",
  "approvedDate": "2026-12-23",
  "requestedDate": "2026-06-26",
  "requestedDateRaw": "06/26",
  "capitalMillionKrw": 23022,
  "revenueMillionKrw": 2093051,
  "netIncomeMillionKrw": -148064,
  "underwriters": ["대신증권", "미래에셋증권"],
  "sector": "휴양콘도 운영업",
  "ipoId": "3534",
  "detailUrl": "https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=1&no=3534&page=1",
  "sourceUrl": "https://www.38.co.kr/html/ipo/ipo.htm?key=1",
  "scrapedAt": "2026-12-31T02:18:21Z"
}
```

```json
{
  "recordType": "pipeline_requested",
  "companyName": "제이더블유엠티",
  "marketHint": null,
  "requestedDate": "2026-12-22",
  "requestedDateRaw": "2026/12/22",
  "capitalMillionKrw": 8097,
  "revenueMillionKrw": 8276,
  "netIncomeMillionKrw": -6185,
  "underwriters": ["미래에셋증권"],
  "sector": "기타 전문 도매업",
  "ipoId": "3599",
  "detailUrl": "https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=2&no=3599&page=1",
  "sourceUrl": "https://www.38.co.kr/html/ipo/ipo.htm?key=2",
  "scrapedAt": "2026-12-31T02:18:24Z"
}
```

### `rights_offerings` row

```json
{
  "recordType": "rights_offering",
  "offeringType": "일반공모",
  "companyName": "디티앤씨알오",
  "listingDate": "2026-12-24",
  "firstIssuePriceKrw": 1427,
  "finalIssuePriceKrw": 1242,
  "referencePriceKrw": 1414,
  "priceVsIssuePct": 113.85,
  "subscriptionCompetitionRatio": 0.96,
  "subscriptionCompetitionRaw": "0.96:1",
  "underwriters": ["SK증권"],
  "ipoId": "1846",
  "detailUrl": "https://www.38.co.kr/html/fund2/index.htm?o=v&no=1846&l=&page=&month=12&year=2026",
  "sourceUrl": "https://www.38.co.kr/html/ipo/listed_plan.php",
  "scrapedAt": "2026-12-31T02:18:27Z"
}
```

Full datasets from the same run are in `sample_output.json` and `samples/`.

---

## Dataset views

The dataset schema ships six Output-tab views: **Overview (all modes)**, **Subscription schedule**, **Book-building**, **New listings**, **IPO pipeline** and **Rights & general offerings**, plus field descriptions for AI agents calling the Actor through Apify's MCP server.

---

## Pricing

**Pay-per-event (PPE).** You pay for records saved to the dataset — nothing for list pages, failed requests or filtered-out rows.

| Event | Price | What it covers |
| --- | --- | --- |
| `ipo-record` (primary) | **$0.004 per record** ($4 per 1,000 records) | One saved dataset row, including a detail-enriched schedule row |
| `apify-actor-start` (synthetic) | Apify default ($0.05 per 1,000 starts) | Run start, charged automatically by Apify |

Typical run costs: the upcoming calendar (≈9 rows) ≈ **$0.04**; 30-row history ≈ **$0.12**; a 10-company enriched schedule ≈ **$0.04**. Set *Max total charge* on a run to cap spend; the Actor stops cleanly when the limit is reached.

---

## Data source, robots and fair use

| Source | URL | robots.txt | Access |
| --- | --- | --- | --- |
| 38 Communications IPO section (38.co.kr) | `https://www.38.co.kr/html/fund/?o=k` (and `?o=r`, `?o=r1`, `?o=nw`, `ipo.htm?key=1|2`, `listed_plan.php`, `?o=v&no=<id>`) | `User-agent: * / Disallow:` — nothing disallowed (checked 2026-12-31) | Public HTML pages, no login, no CAPTCHA, read-only GET |

- Every request is a plain GET to the same public pages a browser opens. Requests are spaced by `requestDelayMs` (default 800 ms) and the Actor reads only page 1–3 by default.
- 38.co.kr's IPO pages summarise issuer filings accepted by the Financial Supervisory Service (DART / 유가증권신고서). Figures can be revised after a 정정신고 — the row's `scrapedAt` tells you when it was read. For decisions, confirm with the DART filing linked from the detail page.
- Company names, sectors and allocation strings stay in Korean exactly as published. Field names, labels, statuses and derived percentages are English.
- This Actor is independent and not affiliated with or endorsed by 38 Communications, FSS/DART or KRX. Data is provided for information only and is **not** investment advice.

---

## What is *not* included / limitations

- **No real-time quotes.** Values are as printed on 38.co.kr at run time; schedule the Actor daily (or hourly during subscription days) if you need freshness.
- **Page 1 is the newest.** Older rows need higher `maxPages`; the site keeps many pages of history for schedule and new listings, fewer for book-building results.
- **`requestedDate` year inference (pipeline approved rows).** The source prints only MM/DD for 청구일 on the 승인 table; the year is inferred from the approval date and rolls back a year when the month/day is later than the approval date. `requestedDateRaw` always keeps the printed text.
- **`lockupCommitmentPct` / `institutionalCompetitionRatio`** are null until the demand-forecast result is published (the detail page's placeholder 0.00% is treated as missing).
- **Syndicate** is empty when the company has a single lead manager and the site shows no syndicate table.
- **Derived fields**: `daysUntilSubscriptionStart/End`, `daysUntilForecastStart`, `daysSinceListing`, `firstDayCloseVsOfferPct` and `offerPricePosition` are computed by the Actor from the published values; everything else is parsed as printed.
- Korean names remain Korean (no romanisation, no machine translation).

---

## FAQ

**Do I need a Korean account or an API key?** No. The source is public HTML.

**Which mode should I schedule daily?** `schedule` (with `includeDetails` for the first few rows) to catch new filings, and `bookbuilding` with `onlyUpcoming: false` if you track institutional demand and lock-up commitment.

**Does it cover KOSPI and KOSDAQ?** Yes — both appear in the same tables; market is in `detail.market` (schedule mode) or `marketHint` (pipeline rows, when the source name carries `(유가)`).

**Can I get SPACs?** Yes, they appear as issued (e.g. `BNK스팩4호`, `우리투자스팩1호`); filter on the name if you want to exclude them.

**How do I join across modes?** Use `ipoId` (the 38.co.kr `no` identifier) or `companyName`.

**Is the offer-price position reliable?** `offerPricePosition` compares the confirmed price with the company's hope band on the same row. If the band is missing it is null.

---

## Run locally / development

```bash
# 1) unit tests — offline, replay the pages captured on 2026-12-31 in tests/fixtures/
python3 -m unittest discover -s tests -v

# 2) schema + sample validation
python3 tests/validate_output.py --check-schemas
python3 tests/validate_output.py sample_output.json samples/*.json

# 3) run the parser locally (no Apify SDK needed)
python3 -m src.local_run --mode schedule --max-items 10 --details --max-details 3 --out my_run.json
python3 -m src.local_run --mode bookbuilding --all --max-pages 1 --out bookbuilding.json
python3 -m src.local_run --mode schedule --offline tests/fixtures --today 2026-12-31   # offline replay
```

On Apify the Actor starts with `python -m src.main` (see `Dockerfile`, base image `apify/actor-python:3.13`). `src/main.py` pushes each record with `Actor.push_data` and charges one `ipo-record` event per saved record with `Actor.charge`; if the event is not configured in Console it logs a warning and still returns data.

Repository layout:

```
.actor/actor.json            Actor definition
.actor/input_schema.json     Input schema (mode, caps, filters)
.actor/dataset_schema.json   Dataset fields (JSON Schema) + 6 views
.actor/output_schema.json    Output links (dataset items, SUMMARY)
Dockerfile                   apify/actor-python:3.13
requirements.txt             apify, requests
src/main.py                  Apify entry point (SDK + PPE charging)
src/korea_ipo.py             HTTP fetcher + table parsers + normalisers
src/local_run.py             Local / offline runner
tests/                       Unit tests (43), fixtures, schema validator
samples/, sample_output.json Real outputs collected 2026-12-31
store-assets/icon.png        Store icon (512×512)
store-submission-kit.md      Step-by-step guide for publishing and payouts (Korean)
test_results.md              Test and live-run evidence
```
