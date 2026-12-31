"""Korea IPO Tracker — 38.co.kr (38 Communications) 공모주/IPO data client & parsers.

Source pages (public HTML, no login, no API key):
    https://www.38.co.kr/html/fund/?o=k           공모주 청약일정        (subscription schedule)
    https://www.38.co.kr/html/fund/?o=r           수요예측 일정          (book-building schedule)
    https://www.38.co.kr/html/fund/?o=r1          수요예측 결과          (book-building results)
    https://www.38.co.kr/html/fund/?o=nw          신규상장               (new listings / performance)
    https://www.38.co.kr/html/ipo/ipo.htm?key=1   승인종목               (IPO approval pipeline)
    https://www.38.co.kr/html/ipo/ipo.htm?key=2   청구종목               (IPO request pipeline)
    https://www.38.co.kr/html/ipo/listed_plan.php 상장예정일 (실권주/일반공모)
    https://www.38.co.kr/html/fund/?o=v&no=<id>   company detail page (공모 개요·일정·인수단·수요예측)

The 38.co.kr site is served over TLS with a legacy DH key that newer OpenSSL builds
reject by default, so the HTTP session below lowers the OpenSSL security level for the
cipher negotiation only (DEFAULT@SECLEVEL=1). Everything is read-only HTTP GET.

All parse functions are pure (HTML text in, dicts out) so they can be unit-tested
offline against the fixtures captured in tests/fixtures/.
"""

from __future__ import annotations

import json
import re
import ssl
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any, Iterable, Iterator, Optional
from urllib.parse import urljoin

BASE = "https://www.38.co.kr"
SOURCE_NAME = "38 Communications (38.co.kr) — IPO / 공모주 section"
DISCLAIMER = (
    "Information only. Data is parsed from the public 38.co.kr IPO pages, which in turn "
    "summarise FSS DART filings and issuer announcements; figures can be revised. "
    "Not investment advice. Not affiliated with or endorsed by 38 Communications."
)

KST = timezone(timedelta(hours=9))

# Paths (query string included) of every list page the Actor reads.
PATH_SCHEDULE = "/html/fund/?o=k"
PATH_BOOKBUILDING_SCHEDULE = "/html/fund/?o=r"
PATH_BOOKBUILDING_RESULTS = "/html/fund/?o=r1"
PATH_NEW_LISTINGS = "/html/fund/?o=nw"
PATH_PIPELINE_APPROVED = "/html/ipo/ipo.htm?key=1"
PATH_PIPELINE_REQUESTED = "/html/ipo/ipo.htm?key=2"
PATH_RIGHTS_OFFERINGS = "/html/ipo/listed_plan.php"
PATH_DETAIL = "/html/fund/?o=v&no={ipo_id}&l=&page=1"

SOURCE_URLS = {
    "schedule": BASE + PATH_SCHEDULE,
    "bookbuilding": BASE + PATH_BOOKBUILDING_SCHEDULE,
    "bookbuilding_results": BASE + PATH_BOOKBUILDING_RESULTS,
    "new_listings": BASE + PATH_NEW_LISTINGS,
    "pipeline_approved": BASE + PATH_PIPELINE_APPROVED,
    "pipeline_requested": BASE + PATH_PIPELINE_REQUESTED,
    "rights_offerings": BASE + PATH_RIGHTS_OFFERINGS,
}

MODES = ["schedule", "bookbuilding", "new_listings", "pipeline", "rights_offerings"]

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0 Safari/537.36"
)


# --------------------------------------------------------------------------- #
# HTTP layer
# --------------------------------------------------------------------------- #
def make_session():
    """requests.Session that tolerates 38.co.kr's legacy TLS parameters."""
    import requests
    from requests.adapters import HTTPAdapter

    class _LegacyTlsAdapter(HTTPAdapter):
        def init_poolmanager(self, *args, **kwargs):  # noqa: D401
            ctx = ssl.create_default_context()
            try:
                ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
            except ssl.SSLError:  # pragma: no cover - depends on OpenSSL build
                pass
            kwargs["ssl_context"] = ctx
            return super().init_poolmanager(*args, **kwargs)

    session = requests.Session()
    session.mount("https://", _LegacyTlsAdapter())
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.6",
            "Referer": BASE + "/html/fund/",
        }
    )
    return session


class FetchError(RuntimeError):
    pass


class Fetcher:
    """Small polite GET wrapper. `offline_dir` replays captured fixtures instead of the web."""

    def __init__(
        self,
        session=None,
        delay_ms: int = 800,
        timeout: int = 30,
        retries: int = 2,
        offline_dir: Optional[str] = None,
    ):
        self.session = session if session is not None or offline_dir else make_session()
        self.delay_s = max(0, delay_ms) / 1000.0
        self.timeout = timeout
        self.retries = max(0, retries)
        self.offline_map: dict[str, str] = {}
        self._last_request = 0.0
        self.request_count = 0
        if offline_dir:
            meta_path = f"{offline_dir}/capture_meta.json"
            with open(meta_path, "r", encoding="utf-8") as fh:
                meta = json.load(fh)
            for rec in meta["requests"]:
                self.offline_map[rec["url"]] = f"{offline_dir}/{rec['file']}"

    def get(self, url: str) -> Optional[str]:
        """Return the decoded (EUC-KR) page text, or None when the page does not exist."""
        if self.offline_map:
            path = self.offline_map.get(url)
            if not path:
                return None
            with open(path, "rb") as fh:
                raw = fh.read()
            return raw.decode("euc-kr", errors="replace")

        if self.delay_s:
            wait = self.delay_s - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
        last_exc = None
        for attempt in range(self.retries + 1):
            try:
                resp = self.session.get(url, timeout=self.timeout)
                self._last_request = time.monotonic()
                self.request_count += 1
                if resp.status_code == 404:
                    return None
                if resp.status_code >= 500:
                    raise FetchError(f"HTTP {resp.status_code} for {url}")
                resp.raise_for_status()
                return resp.content.decode("euc-kr", errors="replace")
            except FetchError:
                raise
            except Exception as exc:  # network / TLS hiccup -> small back-off then retry
                last_exc = exc
                self._last_request = time.monotonic()
                if attempt < self.retries:
                    time.sleep(1.5 * (attempt + 1))
        raise FetchError(f"GET {url} failed after {self.retries + 1} attempts: {last_exc}")

    def get_page_file(self, path: str, page: int) -> Optional[str]:
        """Base URL path plus a `page` parameter (no page=1 suffix, matching the site)."""
        if page <= 1:
            return self.get(BASE + path)
        sep = "&" if "?" in path else "?"
        return self.get(f"{BASE}{path}{sep}page={page}")


# --------------------------------------------------------------------------- #
# HTML table helpers
# --------------------------------------------------------------------------- #
@dataclass
class Cell:
    text: str
    hrefs: list[str] = field(default_factory=list)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\xa0", " ")).strip()


class _TableCollector(HTMLParser):
    """Tolerant <table> parser: survives unclosed <tr>/<td>/<colgroup> tags."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[Cell]]] = []
        self.frames: list[dict] = []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            frame = {"rows": [], "row": None, "cell": None, "hrefs": None}
            self.tables.append(frame["rows"])
            self.frames.append(frame)
        elif tag == "tr" and self.frames:
            frame = self.frames[-1]
            self._close_cell(frame)
            frame["row"] = []
            frame["rows"].append(frame["row"])
        elif tag in ("td", "th") and self.frames:
            frame = self.frames[-1]
            self._close_cell(frame)
            if frame["row"] is None:
                frame["row"] = []
                frame["rows"].append(frame["row"])
            frame["cell"] = []
            frame["hrefs"] = []
        elif tag == "a" and self.frames:
            frame = self.frames[-1]
            if frame["cell"] is not None:
                href = dict(attrs).get("href")
                if href:
                    frame["hrefs"].append(href)
        elif tag == "br" and self.frames and self.frames[-1]["cell"] is not None:
            self.frames[-1]["cell"].append(" ")

    def handle_endtag(self, tag):
        if not self.frames:
            return
        frame = self.frames[-1]
        if tag in ("td", "th"):
            self._close_cell(frame)
        elif tag == "tr":
            self._close_cell(frame)
            frame["row"] = None
        elif tag == "table":
            self._close_cell(frame)
            self.frames.pop()

    def handle_data(self, data):
        if self.frames:
            frame = self.frames[-1]
            if frame["cell"] is not None:
                frame["cell"].append(data)

    def _close_cell(self, frame: dict) -> None:
        if frame["cell"] is None:
            return
        if frame["row"] is not None:
            frame["row"].append(Cell(text=_clean("".join(frame["cell"])), hrefs=frame["hrefs"] or []))
        frame["cell"] = None
        frame["hrefs"] = None


def parse_tables(doc_html: str) -> list[list[list[Cell]]]:
    """Return every <table> in the document as a list of rows of Cells."""
    collector = _TableCollector()
    collector.feed(doc_html)
    collector.close()
    return [t for t in collector.tables if t]


def _norm_header(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _looks_like_header(labels: list[str], req: list[str]) -> bool:
    """True when each required label matches a different, short header cell."""
    if len(labels) < len(req):
        return False
    if any(len(lab) > 40 for lab in labels):
        return False  # wrapper tables collapse whole sections into one cell
    return all(any(r in lab and len(lab) <= len(r) + 8 for lab in labels) for r in req)


def find_table(tables: list[list[list[Cell]]], required: Iterable[str]) -> Optional[list[list[Cell]]]:
    """First table whose header row contains every required label (whitespace-insensitive).

    The returned list starts at the header row so callers can treat rows[0] as the header.
    """
    req = [_norm_header(r) for r in required]
    for rows in tables:
        for idx, row in enumerate(rows[:4]):
            labels = [_norm_header(c.text) for c in row]
            if _looks_like_header(labels, req):
                return rows[idx:] + rows[:idx]
    return None


def _header_index(rows: list[list[Cell]], label: str) -> int:
    """Index of the header cell that contains `label` (whitespace-insensitive)."""
    target = _norm_header(label)
    best = None
    for i, c in enumerate(rows[0]):
        lab = _norm_header(c.text)
        if target and target in lab:
            return i
        if lab and lab in target and best is None:
            best = i
    if best is None:
        raise KeyError(f"header cell {label!r} not found in {[c.text for c in rows[0]]}")
    return best


def _data_rows(rows: list[list[Cell]], min_cells: int) -> list[list[Cell]]:
    """Rows after the header that carry data (skip spacer rows)."""
    header = _norm_header("".join(c.text for c in rows[0]))
    out = []
    for row in rows[1:]:
        if len(row) < min_cells:
            continue
        if not any(c.text for c in row):
            continue
        if _norm_header("".join(c.text for c in row)) == header:
            continue
        out.append(row)
    return out


# --------------------------------------------------------------------------- #
# Scalar parsers
# --------------------------------------------------------------------------- #
def parse_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).strip().replace(",", "")
    if not s or s in {"-", "--", "–"}:
        return None
    m = re.search(r"-?\d+", s)
    return int(m.group()) if m else None


def parse_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace(",", "")
    if not s or s in {"-", "--", "–"}:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return float(m.group()) if m else None


def parse_ratio(value: Any) -> Optional[float]:
    """'1410.87:1' -> 1410.87, '65.52' -> 65.52, '-' -> None (value is the ':1' multiple)."""
    if value is None:
        return None
    s = str(value).strip()
    if not s or s in {"-", "--"} or "실권없음" in s:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", s.replace(",", ""))
    return float(m.group()) if m else None


def parse_pct(value: Any) -> Optional[float]:
    """'1.07%' -> 1.07, '0.00%' -> 0.0, '-' -> None."""
    if value is None:
        return None
    s = str(value).strip()
    if not s or s in {"-", "--"} or s == "%":
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", s.replace(",", "").rstrip("%"))
    return float(m.group()) if m else None


def parse_price_range(value: Any) -> tuple[Optional[int], Optional[int]]:
    """'7,000~9,000' -> (7000, 9000); a single price -> (p, p); '-' -> (None, None)."""
    if value is None:
        return None, None
    s = str(value).strip()
    if not s or s in {"-", "--"}:
        return None, None
    parts = re.split(r"\s*[~∼\-]\s*", s) if "~" in s or "∼" in s else [s]
    nums = [parse_int(p) for p in parts]
    nums = [n for n in nums if n is not None]
    if not nums:
        return None, None
    if len(nums) == 1:
        return nums[0], nums[0]
    return nums[0], nums[-1]


def _date_from_parts(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_date(value: Any, ref_year: Optional[int] = None) -> Optional[date]:
    """Parse '2026.12.24', '2026/12/24', '2026-12-24' or 'MM/DD' (with ref_year)."""
    if value is None:
        return None
    s = str(value).strip()
    if not s or s in {"-", "--"}:
        return None
    m = re.search(r"(\d{4})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{1,2})", s)
    if m:
        return _date_from_parts(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"(?<!\d)(\d{1,2})\s*[./]\s*(\d{1,2})(?!\d)", s)
    if m and ref_year is not None:
        return _date_from_parts(ref_year, int(m.group(1)), int(m.group(2)))
    return None


def parse_date_range(value: Any) -> tuple[Optional[date], Optional[date]]:
    """Parse '2027.02.02~02.03', '2027.01.04 ~ 2027.01.08' -> (start, end)."""
    if value is None:
        return None, None
    s = str(value).strip()
    if not s or s in {"-", "--"}:
        return None, None
    parts = re.split(r"\s*[~∼]\s*", s)
    start = parse_date(parts[0])
    if start is None:
        return None, None
    if len(parts) == 1 or not parts[1].strip():
        return start, start
    tail = parts[1].strip()
    # '02.03' -> month/day in the start year (roll over when it crosses New Year)
    m = re.fullmatch(r"(\d{1,2})\s*[./]\s*(\d{1,2})", tail)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        year = start.year + (1 if month < start.month else 0)
        end = _date_from_parts(year, month, day) or start
        return start, end
    end = parse_date(tail)
    return start, (end or start)


def parse_underwriters(value: Any) -> list[str]:
    if not value:
        return []
    s = _clean(str(value))
    if not s or s in {"-", "--"}:
        return []
    return [p.strip() for p in re.split(r"[,/·]", s) if p.strip()]


def iso(d: Optional[date]) -> Optional[str]:
    return d.isoformat() if d else None


def ipo_id_from_hrefs(hrefs: list[str]) -> Optional[str]:
    for h in hrefs:
        m = re.search(r"[?&]no=(\d+)", h)
        if m:
            return m.group(1)
    return None


def detail_url_for(
    ipo_id: Optional[str],
    hrefs: Optional[list[str]] = None,
    base_dir: str = BASE + "/html/fund/",
) -> Optional[str]:
    if hrefs:
        for h in hrefs:
            if "o=v" in h and "no=" in h:
                return urljoin(base_dir, h)
    if ipo_id:
        return BASE + PATH_DETAIL.format(ipo_id=ipo_id)
    return None


def _window_status(today: date, start: Optional[date], end: Optional[date]) -> Optional[str]:
    if start is None and end is None:
        return None
    start = start or end
    end = end or start
    if today < start:
        return "upcoming"
    if today <= end:
        return "open"
    return "closed"


def _days_until(today: date, target: Optional[date]) -> Optional[int]:
    return (target - today).days if target else None


def _strip_market_hint(name: str) -> tuple[str, Optional[str]]:
    """'소노인터내셔널(유가)' -> ('소노인터내셔널', 'KOSPI')."""
    s = _clean(name)
    m = re.search(r"\(\s*(유가|코스닥|코넥스)\s*\)\s*$", s)
    if not m:
        return s, None
    hint = {"유가": "KOSPI", "코스닥": "KOSDAQ", "코넥스": "KONEX"}[m.group(1)]
    return s[: m.start()].strip(), hint


def _name_key(name: str) -> str:
    return re.sub(r"\s+", "", name or "")


# --------------------------------------------------------------------------- #
# List parsers
# --------------------------------------------------------------------------- #
def parse_schedule(html_text: str, today: date, scraped_at: str) -> list[dict]:
    """공모주 청약일정 (o=k). One item per company subscription schedule."""
    tables = parse_tables(html_text)
    rows = find_table(tables, ["종목명", "공모주일정", "확정공모가", "희망공모가", "청약경쟁률", "주간사"])
    if rows is None:
        return []
    ix = {
        "name": _header_index(rows, "종목명"),
        "period": _header_index(rows, "공모주일정"),
        "confirmed": _header_index(rows, "확정공모가"),
        "hope": _header_index(rows, "희망공모가"),
        "ratio": _header_index(rows, "청약경쟁률"),
        "underwriters": _header_index(rows, "주간사"),
    }
    out: list[dict] = []
    for row in _data_rows(rows, min_cells=6):
        if len(row) <= max(ix.values()):
            continue
        name_cell = row[ix["name"]]
        if not name_cell.text:
            continue
        start, end = parse_date_range(row[ix["period"]].text)
        low, high = parse_price_range(row[ix["hope"]].text)
        confirmed = parse_int(row[ix["confirmed"]].text)
        ratio = parse_ratio(row[ix["ratio"]].text)
        underwriters = parse_underwriters(row[ix["underwriters"]].text)
        pid = ipo_id_from_hrefs(name_cell.hrefs)
        status = _window_status(today, start, end)
        out.append(
            {
                "recordType": "ipo_schedule",
                "companyName": name_cell.text,
                "market": None,
                "subscriptionStart": iso(start),
                "subscriptionEnd": iso(end),
                "subscriptionStatus": status,
                "daysUntilSubscriptionStart": _days_until(today, start),
                "daysUntilSubscriptionEnd": _days_until(today, end),
                "confirmedOfferPriceKrw": confirmed,
                "hopePriceLowKrw": low,
                "hopePriceHighKrw": high,
                "subscriptionCompetitionRatio": ratio,
                "underwriters": underwriters,
                "underwriterCount": len(underwriters),
                "ipoId": pid,
                "detailUrl": detail_url_for(pid, name_cell.hrefs),
                "source": SOURCE_NAME,
                "sourceUrl": SOURCE_URLS["schedule"],
                "scrapedAt": scraped_at,
            }
        )
    return out


def _parse_bookbuilding_schedule(html_text: str) -> list[dict]:
    tables = parse_tables(html_text)
    rows = find_table(tables, ["종목명", "수요예측일", "희망공모가(원)", "확정공모가", "공모금액(백만)", "주간사"])
    if rows is None:
        return []
    ix = {k: _header_index(rows, v) for k, v in {
        "name": "종목명", "period": "수요예측일", "hope": "희망공모가", "confirmed": "확정공모가",
        "amount": "공모금액", "underwriters": "주간사"}.items()}
    out = []
    for row in _data_rows(rows, min_cells=6):
        if len(row) <= max(ix.values()):
            continue
        name_cell = row[ix["name"]]
        if not name_cell.text:
            continue
        start, end = parse_date_range(row[ix["period"]].text)
        low, high = parse_price_range(row[ix["hope"]].text)
        out.append({
            "companyName": name_cell.text,
            "forecastStart": start, "forecastEnd": end,
            "hopePriceLowKrw": low, "hopePriceHighKrw": high,
            "confirmedOfferPriceKrw": parse_int(row[ix["confirmed"]].text),
            "offerAmountMillionKrw": parse_int(row[ix["amount"]].text),
            "underwriters": parse_underwriters(row[ix["underwriters"]].text),
            "ipoId": ipo_id_from_hrefs(name_cell.hrefs),
            "detailUrl": detail_url_for(ipo_id_from_hrefs(name_cell.hrefs), name_cell.hrefs),
        })
    return out


def _parse_bookbuilding_results(html_text: str) -> list[dict]:
    tables = parse_tables(html_text)
    rows = find_table(tables, ["기업명", "예측일", "공모가(원)", "기관", "의무보유", "주간사"])
    if rows is None:
        return []
    ix = {k: _header_index(rows, v) for k, v in {
        "name": "기업명", "date": "예측일", "hope": "공모희망가", "price": "공모가",
        "amount": "공모금액", "inst": "기관", "lockup": "의무보유", "underwriters": "주간사"}.items()}
    out = []
    for row in _data_rows(rows, min_cells=8):
        if len(row) <= max(ix.values()):
            continue
        name_cell = row[ix["name"]]
        if not name_cell.text:
            continue
        low, high = parse_price_range(row[ix["hope"]].text)
        out.append({
            "companyName": name_cell.text,
            "forecastResultDate": parse_date(row[ix["date"]].text),
            "hopePriceLowKrw": low, "hopePriceHighKrw": high,
            "confirmedOfferPriceKrw": parse_int(row[ix["price"]].text),
            "offerAmountMillionKrw": parse_int(row[ix["amount"]].text),
            "institutionalCompetitionRatio": parse_ratio(row[ix["inst"]].text),
            "lockupCommitmentPct": parse_pct(row[ix["lockup"]].text),
            "underwriters": parse_underwriters(row[ix["underwriters"]].text),
            "resultIpoId": ipo_id_from_hrefs(name_cell.hrefs),
            "resultDetailUrl": detail_url_for(None, name_cell.hrefs),
        })
    return out


def _offer_price_position(price: Optional[int], low: Optional[int], high: Optional[int]) -> Optional[str]:
    if price is None or low is None or high is None:
        return None
    if price < low:
        return "below_band"
    if price >= high:
        return "at_or_above_band_top"
    return "within_band"


def merge_bookbuilding(html_schedule: str, html_results: str, today: date, scraped_at: str) -> list[dict]:
    """수요예측 일정 + 결과 merged by company name. Schedule order first, then result-only rows."""
    sched = _parse_bookbuilding_schedule(html_schedule)
    results = _parse_bookbuilding_results(html_results)
    res_by_key: dict[str, dict] = {}
    for r in results:
        res_by_key.setdefault(_name_key(r["companyName"]), r)
    used: set[str] = set()
    out: list[dict] = []
    for s in sched:
        key = _name_key(s["companyName"])
        r = res_by_key.get(key)
        if r is not None:
            used.add(key)
        out.append(_bookbuilding_item(s, r, today, scraped_at))
    for r in results:
        key = _name_key(r["companyName"])
        if key in used:
            continue
        out.append(_bookbuilding_item(None, r, today, scraped_at))
    return out


def _bookbuilding_item(s: Optional[dict], r: Optional[dict], today: date, scraped_at: str) -> dict:
    name = (s or r)["companyName"]
    start = s["forecastStart"] if s else None
    end = s["forecastEnd"] if s else None
    low = (s or {}).get("hopePriceLowKrw")
    high = (s or {}).get("hopePriceHighKrw")
    if (low is None and high is None) and r:
        low, high = r.get("hopePriceLowKrw"), r.get("hopePriceHighKrw")
    price = (r or {}).get("confirmedOfferPriceKrw")
    if price is None and s:
        price = s.get("confirmedOfferPriceKrw")
    amount = (r or {}).get("offerAmountMillionKrw")
    if amount is None and s:
        amount = s.get("offerAmountMillionKrw")
    underwriters = (r or {}).get("underwriters") or (s or {}).get("underwriters") or []
    ipo_id = (s or {}).get("ipoId") or (r or {}).get("resultIpoId")
    detail_url = (s or {}).get("detailUrl") or (r or {}).get("resultDetailUrl")
    status = _window_status(today, start, end)
    if status is None and r:
        status = "closed"  # a published result means the book-building window is over
    return {
        "recordType": "bookbuilding",
        "companyName": name,
        "forecastStart": iso(start),
        "forecastEnd": iso(end),
        "forecastStatus": status,
        "daysUntilForecastStart": _days_until(today, start),
        "forecastResultDate": iso((r or {}).get("forecastResultDate")),
        "resultPublished": r is not None,
        "hopePriceLowKrw": low,
        "hopePriceHighKrw": high,
        "confirmedOfferPriceKrw": price,
        "offerPricePosition": _offer_price_position(price, low, high),
        "offerAmountMillionKrw": amount,
        "institutionalCompetitionRatio": (r or {}).get("institutionalCompetitionRatio"),
        "lockupCommitmentPct": (r or {}).get("lockupCommitmentPct"),
        "underwriters": underwriters,
        "underwriterCount": len(underwriters),
        "ipoId": ipo_id,
        "detailUrl": detail_url,
        "source": SOURCE_NAME,
        "sourceUrl": SOURCE_URLS["bookbuilding"],
        "sourceResultsUrl": SOURCE_URLS["bookbuilding_results"],
        "scrapedAt": scraped_at,
    }


def parse_new_listings(html_text: str, today: date, scraped_at: str) -> list[dict]:
    """신규상장 (o=nw): listing date, offer price vs first-day/first-day-close/current price."""
    tables = parse_tables(html_text)
    rows = find_table(tables, ["기업명", "신규상장일", "현재가", "공모가(원)", "시초가", "첫날종가"])
    if rows is None:
        return []
    ix = {k: _header_index(rows, v) for k, v in {
        "name": "기업명", "date": "신규상장일", "current": "현재가", "change": "전일비",
        "offer": "공모가", "ret": "공모가대비", "open": "시초가", "open_ret": "시초/공모",
        "close": "첫날종가"}.items()}
    out = []
    for row in _data_rows(rows, min_cells=8):
        if len(row) <= max(ix.values()):
            continue
        name_cell = row[ix["name"]]
        if not name_cell.text:
            continue
        listing = parse_date(row[ix["date"]].text)
        offer = parse_int(row[ix["offer"]].text)
        close = parse_int(row[ix["close"]].text)
        close_ret = None
        if offer and close is not None:
            close_ret = round((close - offer) / offer * 100.0, 2)
        pid = ipo_id_from_hrefs(name_cell.hrefs)
        out.append({
            "recordType": "new_listing",
            "companyName": row[ix["name"]].text,
            "listingDate": iso(listing),
            "daysSinceListing": (today - listing).days if listing else None,
            "offerPriceKrw": offer,
            "firstDayOpenPriceKrw": parse_int(row[ix["open"]].text),
            "firstDayOpenVsOfferPct": parse_pct(row[ix["open_ret"]].text),
            "firstDayClosePriceKrw": close,
            "firstDayCloseVsOfferPct": close_ret,
            "currentPriceKrw": parse_int(row[ix["current"]].text),
            "dailyChangePct": parse_pct(row[ix["change"]].text),
            "returnVsOfferPct": parse_pct(row[ix["ret"]].text),
            "ipoId": pid,
            "detailUrl": detail_url_for(pid, name_cell.hrefs),
            "source": SOURCE_NAME,
            "sourceUrl": SOURCE_URLS["new_listings"],
            "scrapedAt": scraped_at,
        })
    return out


def parse_pipeline_approved(html_text: str, scraped_at: str) -> list[dict]:
    """승인종목 (ipo.htm?key=1): listing-approval pipeline."""
    tables = parse_tables(html_text)
    rows = find_table(tables, ["승인일", "기업명", "청구일", "자본금", "매출액", "주간사"])
    if rows is None:
        return []
    ix = {k: _header_index(rows, v) for k, v in {
        "date": "승인일", "name": "기업명", "requested": "청구일", "capital": "자본금",
        "revenue": "매출액", "net": "당기순이익", "underwriters": "주간사", "sector": "주업종"}.items()}
    out = []
    for row in _data_rows(rows, min_cells=8):
        if len(row) <= max(ix.values()):
            continue
        name_cell = row[ix["name"]]
        if not name_cell.text:
            continue
        approved = parse_date(row[ix["date"]].text)
        requested = parse_date(row[ix["requested"]].text, ref_year=approved.year if approved else None)
        if requested and approved and requested > approved:
            requested = _date_from_parts(requested.year - 1, requested.month, requested.day)
        name, hint = _strip_market_hint(name_cell.text)
        pid = ipo_id_from_hrefs(name_cell.hrefs)
        out.append({
            "recordType": "pipeline_approved",
            "companyName": name,
            "marketHint": hint,
            "approvedDate": iso(approved),
            "requestedDate": iso(requested),
            "requestedDateRaw": row[ix["requested"]].text or None,
            "status": None,
            "capitalMillionKrw": parse_int(row[ix["capital"]].text),
            "revenueMillionKrw": parse_int(row[ix["revenue"]].text),
            "netIncomeMillionKrw": parse_int(row[ix["net"]].text),
            "underwriters": parse_underwriters(row[ix["underwriters"]].text),
            "sector": row[ix["sector"]].text or None,
            "ipoId": pid,
            "detailUrl": detail_url_for(pid, name_cell.hrefs, BASE + "/html/ipo/"),
            "source": SOURCE_NAME,
            "sourceUrl": SOURCE_URLS["pipeline_approved"],
            "scrapedAt": scraped_at,
        })
    return out


def parse_pipeline_requested(html_text: str, scraped_at: str) -> list[dict]:
    """청구종목 (ipo.htm?key=2): listing-request pipeline (before approval)."""
    tables = parse_tables(html_text)
    rows = find_table(tables, ["청구일", "기업명", "상태", "자본금", "매출액", "주간사"])
    if rows is None:
        return []
    ix = {k: _header_index(rows, v) for k, v in {
        "date": "청구일", "name": "기업명", "status": "상태", "capital": "자본금",
        "revenue": "매출액", "net": "당기순이익", "underwriters": "주간사", "sector": "주업종"}.items()}
    out = []
    for row in _data_rows(rows, min_cells=8):
        if len(row) <= max(ix.values()):
            continue
        name_cell = row[ix["name"]]
        if not name_cell.text:
            continue
        requested = parse_date(row[ix["date"]].text)
        name, hint = _strip_market_hint(name_cell.text)
        pid = ipo_id_from_hrefs(name_cell.hrefs)
        out.append({
            "recordType": "pipeline_requested",
            "companyName": name,
            "marketHint": hint,
            "approvedDate": None,
            "requestedDate": iso(requested),
            "requestedDateRaw": row[ix["date"]].text or None,
            "status": row[ix["status"]].text or None,
            "capitalMillionKrw": parse_int(row[ix["capital"]].text),
            "revenueMillionKrw": parse_int(row[ix["revenue"]].text),
            "netIncomeMillionKrw": parse_int(row[ix["net"]].text),
            "underwriters": parse_underwriters(row[ix["underwriters"]].text),
            "sector": row[ix["sector"]].text or None,
            "ipoId": pid,
            "detailUrl": detail_url_for(pid, name_cell.hrefs, BASE + "/html/ipo/"),
            "source": SOURCE_NAME,
            "sourceUrl": SOURCE_URLS["pipeline_requested"],
            "scrapedAt": scraped_at,
        })
    return out


def parse_rights_offerings(html_text: str, scraped_at: str) -> list[dict]:
    """상장예정일 (listed_plan.php) — 실권주 / 일반공모 (rights & general offerings)."""
    tables = parse_tables(html_text)
    rows = find_table(tables, ["종류", "상장예정일", "종목명", "1차발행가", "확정발행가", "주간사"])
    if rows is None:
        return []
    ix = {k: _header_index(rows, v) for k, v in {
        "type": "종류", "date": "상장예정일", "name": "종목명", "first": "1차발행가",
        "final": "확정발행가", "ref": "주가", "vs": "발행가대비", "ratio": "청약경쟁률",
        "underwriters": "주간사"}.items()}
    out = []
    for row in _data_rows(rows, min_cells=8):
        if len(row) <= max(ix.values()):
            continue
        name_cell = row[ix["name"]]
        if not name_cell.text:
            continue
        pid = ipo_id_from_hrefs(name_cell.hrefs)
        raw_ratio = row[ix["ratio"]].text or None
        out.append({
            "recordType": "rights_offering",
            "offeringType": row[ix["type"]].text or None,
            "companyName": name_cell.text,
            "listingDate": iso(parse_date(row[ix["date"]].text)),
            "firstIssuePriceKrw": parse_int(row[ix["first"]].text),
            "finalIssuePriceKrw": parse_int(row[ix["final"]].text),
            "referencePriceKrw": parse_int(row[ix["ref"]].text),
            "priceVsIssuePct": parse_pct(row[ix["vs"]].text),
            "subscriptionCompetitionRatio": parse_ratio(raw_ratio),
            "subscriptionCompetitionRaw": raw_ratio,
            "underwriters": parse_underwriters(row[ix["underwriters"]].text),
            "ipoId": pid,
            "detailUrl": detail_url_for(None, name_cell.hrefs),
            "source": SOURCE_NAME,
            "sourceUrl": SOURCE_URLS["rights_offerings"],
            "scrapedAt": scraped_at,
        })
    return out


# --------------------------------------------------------------------------- #
# Detail page (공모 개요 / 일정 / 인수단 / 수요예측 결과 / 배정)
# --------------------------------------------------------------------------- #
_PROFILE_LABELS = [
    "종목명", "진행상황", "시장구분", "종목코드", "업종", "대표자", "기업구분", "본점소재지",
    "홈페이지", "대표전화", "최대주주", "매출액", "법인세비용차감전계속사업이익", "순이익",
    "자본금", "총공모주식수", "액면가", "상장공모", "희망공모가액", "청약경쟁률", "확정공모가",
    "공모금액", "주간사",
]
_SCHEDULE_LABELS = ["수요예측일", "공모청약일", "배정공고일(신문)", "납입일", "환불일", "상장일"]


def _label_pairs(row: list[Cell], labels: Iterable[str]) -> dict[str, str]:
    """Read label -> following cell value pairs out of a row of cells."""
    wanted = {_norm_header(l): l for l in labels}
    cells = [c.text for c in row]
    out: dict[str, str] = {}
    i = 0
    while i < len(cells) - 1:
        key = _norm_header(cells[i])
        if key in wanted and wanted[key] not in out:
            out[wanted[key]] = cells[i + 1]
            i += 2
        else:
            i += 1
    return out


def _find_pair_table(tables: list[list[list[Cell]]], label: str) -> dict[str, str]:
    wanted = {_norm_header(l): l for l in _PROFILE_LABELS + _SCHEDULE_LABELS}
    merged: dict[str, str] = {}
    for rows in tables:
        # skip huge tables (business description, financials)
        if len(rows) > 25:
            continue
        for row in rows:
            for i, c in enumerate(row[:-1]):
                key = _norm_header(c.text)
                if key in wanted and wanted[key] not in merged:
                    # value is the next cell when it is not itself a label
                    nxt = row[i + 1]
                    if _norm_header(nxt.text) in wanted:
                        merged[wanted[key]] = ""
                    else:
                        merged[wanted[key]] = nxt.text
    return merged


def _parse_million(value: Optional[str]) -> Optional[int]:
    return parse_int(value)


def parse_detail(html_text: str, detail_url: Optional[str], scraped_at: str) -> dict:
    """Parse the company detail page (o=v&no=...).

    Returns a nested `detail` object; unknown/unpublished values are None.
    """
    tables = parse_tables(html_text)
    pairs = _find_pair_table(tables, "종목명")

    def get(label: str) -> Optional[str]:
        v = pairs.get(label)
        if v is None:
            return None
        v = v.strip()
        return v if v and v not in {"-", "--"} else None

    # --- underwriting syndicate
    syndicate: list[dict] = []
    syn_rows = find_table(tables, ["인수회사", "주식수", "청약한도", "기타"])
    if syn_rows:
        for row in _data_rows(syn_rows, min_cells=3):
            if len(row) < 3 or not row[0].text:
                continue
            syndicate.append({
                "company": row[0].text,
                "shares": row[1].text or None,
                "quota": row[2].text or None,
                "role": row[3].text if len(row) > 3 and row[3].text else None,
            })

    # --- schedule labels
    sched: dict[str, str] = {}
    for rows in tables:
        if len(rows) > 25:
            continue
        for row in rows:
            cells = [c.text for c in row]
            for i, txt in enumerate(cells[:-1]):
                key = _norm_header(txt)
                for lab in _SCHEDULE_LABELS:
                    if key == _norm_header(lab) and lab not in sched:
                        sched[lab] = cells[i + 1]

    forecast_start, forecast_end = parse_date_range(sched.get("수요예측일"))
    sub_start, sub_end = parse_date_range(sched.get("공모청약일"))

    def first_date(text: Optional[str]) -> Optional[date]:
        return parse_date((text or "").split("(")[0]) if text else None

    # --- demand forecast result + offering terms table
    inst_ratio = None
    lockup_pct = None
    inst_cell_filled = False
    for rows in tables:
        if len(rows) != 1 and len(rows) > 3:
            continue
        row = rows[0]
        cells = [c.text for c in row]
        for i, txt in enumerate(cells[:-1]):
            key = _norm_header(txt)
            if key == _norm_header("기관경쟁률") and inst_ratio is None:
                inst_cell_filled = bool(re.search(r"\d", cells[i + 1] or ""))
                inst_ratio = parse_ratio(cells[i + 1])
            if key == _norm_header("의무보유확약") and lockup_pct is None:
                lockup_pct = parse_pct(cells[i + 1])
    if not inst_cell_filled:
        # before book-building ends the page shows an empty 기관경쟁률 and a placeholder 0.00%
        lockup_pct = None

    allocation: dict[str, Optional[str]] = {"employee": None, "institutional": None, "retail": None}

    def _alloc_value(text: Optional[str]) -> Optional[str]:
        """Keep an allocation cell only when it carries a number (the site prints just '주' when blank)."""
        t = _clean(text or "")
        return t if t and re.search(r"\d", t) else None
    confirmed = parse_int(get("확정공모가"))
    total_shares = parse_int(get("총공모주식수"))
    offer_amount = parse_int(get("공모금액"))
    for rows in tables:
        if len(rows) > 12:
            continue
        for row in rows:
            cells = [c.text for c in row]
            for i, txt in enumerate(cells):
                if txt == "우리사주조합" and i + 1 < len(cells) and allocation["employee"] is None:
                    allocation["employee"] = _alloc_value(cells[i + 1])
                if txt == "기관투자자등" and allocation["institutional"] is None:
                    # value sits in the same cell after the label, or in the next cell
                    after = txt.split("기관투자자등", 1)[-1].strip() if "기관투자자등" in txt else ""
                    allocation["institutional"] = _alloc_value(cells[i + 1] if (not after and i + 1 < len(cells)) else after)
                if txt == "일반청약자" and allocation["retail"] is None:
                    after = txt.split("일반청약자", 1)[-1].strip() if "일반청약자" in txt else ""
                    allocation["retail"] = _alloc_value(cells[i + 1] if (not after and i + 1 < len(cells)) else after)
            # 공모사항 row: "확정공모가 8,000 원 ... 희망공모가액 : ... 총공모주식수 ... 공모금액 : ..."
            joined = " ".join(cells)
            if confirmed is None and "확정공모가" in joined:
                m = re.search(r"확정공모가\s*([\d,]+)", joined)
                if m:
                    confirmed = parse_int(m.group(1))
            if total_shares is None and "총공모주식수" in joined:
                m = re.search(r"총공모주식수\s*([\d,]+)", joined)
                if m:
                    total_shares = parse_int(m.group(1))
            if offer_amount is None and "공모금액" in joined:
                m = re.search(r"공모금액\s*:\s*([\d,]+)", joined)
                if m:
                    offer_amount = parse_int(m.group(1))

    hope_low, hope_high = parse_price_range(get("희망공모가액"))
    detail = {
        "progress": get("진행상황"),
        "market": get("시장구분"),
        "ticker": get("종목코드"),
        "sector": get("업종"),
        "ceo": get("대표자"),
        "companyType": get("기업구분"),
        "address": get("본점소재지"),
        "homepage": get("홈페이지"),
        "phone": get("대표전화"),
        "largestShareholder": get("최대주주"),
        "revenueMillionKrw": _parse_million(get("매출액")),
        "netIncomeMillionKrw": _parse_million(get("순이익")),
        "capitalMillionKrw": _parse_million(get("자본금")),
        "totalOfferingShares": total_shares,
        "parValueKrw": parse_int(get("액면가")),
        "offeringStructure": get("상장공모"),
        "hopePriceLowKrw": hope_low,
        "hopePriceHighKrw": hope_high,
        "confirmedOfferPriceKrw": confirmed,
        "offerAmountMillionKrw": offer_amount,
        "subscriptionCompetitionRatio": parse_ratio(get("청약경쟁률")),
        "underwriters": parse_underwriters(get("주간사")),
        "demandForecastPeriod": {"start": iso(forecast_start), "end": iso(forecast_end)},
        "subscriptionPeriod": {"start": iso(sub_start), "end": iso(sub_end)},
        "allotmentNoticeDate": iso(first_date(sched.get("배정공고일(신문)"))),
        "paymentDate": iso(first_date(sched.get("납입일"))),
        "refundDate": iso(first_date(sched.get("환불일"))),
        "listingDate": iso(first_date(sched.get("상장일"))),
        "institutionalCompetitionRatio": inst_ratio,
        "lockupCommitmentPct": lockup_pct,
        "syndicate": syndicate,
        "allocation": allocation,
    }
    return {"detailUrl": detail_url, "detail": detail}


# --------------------------------------------------------------------------- #
# Collection (pagination, filtering, detail enrichment, charging hook)
# --------------------------------------------------------------------------- #
@dataclass
class Config:
    mode: str = "schedule"
    max_items: int = 100
    max_pages: int = 3
    only_upcoming: bool = True
    include_details: bool = False
    max_details: int = 10
    pipeline_scope: str = "all"  # all | approved | requested
    delay_ms: int = 800
    today: date = field(default_factory=lambda: datetime.now(KST).date())
    offline_dir: Optional[str] = None


def build_config(inp: dict, offline_dir: Optional[str] = None, today: Optional[date] = None) -> Config:
    mode = (inp.get("mode") or "schedule").strip()
    if mode not in MODES:
        raise ValueError(f"Unsupported mode {mode!r}; expected one of {MODES}")

    def _int(key: str, default: int, lo: int, hi: int) -> int:
        try:
            v = int(inp.get(key, default))
        except (TypeError, ValueError):
            v = default
        return max(lo, min(hi, v))

    return Config(
        mode=mode,
        max_items=_int("maxItems", 100, 1, 2000),
        max_pages=_int("maxPages", 3, 1, 30),
        only_upcoming=bool(inp.get("onlyUpcoming", True)),
        include_details=bool(inp.get("includeDetails", False)),
        max_details=_int("maxDetails", 10, 1, 100),
        pipeline_scope=(inp.get("pipelineScope") or "all").strip(),
        delay_ms=_int("requestDelayMs", 800, 0, 5000),
        today=today or datetime.now(KST).date(),
        offline_dir=offline_dir,
    )


def _scrape_pages(fetcher: Fetcher, path: str, parser, max_pages: int, log=None) -> list[dict]:
    """Fetch page 1..N of a list page and concatenate parsed rows (stop on empty page)."""
    items: list[dict] = []
    seen: set[tuple] = set()
    for page in range(1, max_pages + 1):
        html_text = fetcher.get_page_file(path, page)
        if html_text is None:
            break
        try:
            rows = parser(html_text)
        except Exception as exc:  # malformed page -> log and stop this table
            if log:
                log(f"{path} page {page}: parse error {exc}")
            break
        new = 0
        for r in rows:
            key = (r.get("companyName"), r.get("subscriptionStart") or r.get("forecastStart") or r.get("listingDate") or r.get("approvedDate") or r.get("requestedDate"))
            if key in seen:
                continue
            seen.add(key)
            items.append(r)
            new += 1
        if log:
            log(f"{path} page {page}: {len(rows)} rows ({new} new)")
        if new == 0:
            break
    return items


def iter_items(cfg: Config, log=None) -> Iterator[dict]:
    """Yield normalized dataset items for the configured mode (respecting max_items)."""
    now_utc = datetime.now(timezone.utc)
    scraped_at = now_utc.isoformat(timespec="seconds").replace("+00:00", "Z")
    today = cfg.today
    fetcher = Fetcher(delay_ms=cfg.delay_ms, offline_dir=cfg.offline_dir)

    def keep_upcoming(item: dict) -> bool:
        if not cfg.only_upcoming:
            return True
        status = item.get("subscriptionStatus") or item.get("forecastStatus")
        if status is not None:
            return status in ("upcoming", "open")
        # no period on the row: keep it (can't judge)
        return True

    emitted = 0
    if cfg.mode == "schedule":
        rows = _scrape_pages(
            fetcher, PATH_SCHEDULE,
            lambda h: parse_schedule(h, today, scraped_at), cfg.max_pages, log)
        rows = [r for r in rows if keep_upcoming(r)]
        details_used = 0
        for item in rows:
            if emitted >= cfg.max_items:
                return
            if cfg.include_details and item.get("detailUrl") and details_used < cfg.max_details:
                html_text = fetcher.get(item["detailUrl"])
                if html_text:
                    try:
                        item.update(parse_detail(html_text, item["detailUrl"], scraped_at))
                        details_used += 1
                    except Exception as exc:  # detail is optional enrichment
                        if log:
                            log(f"detail {item['detailUrl']}: {exc}")
            yield item
            emitted += 1
        return

    if cfg.mode == "bookbuilding":
        sched_parser = _parse_bookbuilding_schedule
        res_parser = _parse_bookbuilding_results
        sched_html = _collect_html(fetcher, PATH_BOOKBUILDING_SCHEDULE, sched_parser, cfg.max_pages, log)
        res_html = _collect_html(fetcher, PATH_BOOKBUILDING_RESULTS, res_parser, cfg.max_pages, log)
        rows = merge_bookbuilding_pages(sched_html, res_html, today, scraped_at)
        for item in rows:
            if emitted >= cfg.max_items:
                return
            if cfg.only_upcoming and not keep_upcoming(item):
                continue
            yield item
            emitted += 1
        return

    if cfg.mode == "new_listings":
        rows = _scrape_pages(
            fetcher, PATH_NEW_LISTINGS,
            lambda h: parse_new_listings(h, today, scraped_at), cfg.max_pages, log)
        for item in rows:
            if emitted >= cfg.max_items:
                return
            yield item
            emitted += 1
        return

    if cfg.mode == "pipeline":
        rows: list[dict] = []
        if cfg.pipeline_scope in ("all", "approved"):
            rows += _scrape_pages(fetcher, PATH_PIPELINE_APPROVED,
                                  lambda h: parse_pipeline_approved(h, scraped_at), cfg.max_pages, log)
        if cfg.pipeline_scope in ("all", "requested"):
            rows += _scrape_pages(fetcher, PATH_PIPELINE_REQUESTED,
                                  lambda h: parse_pipeline_requested(h, scraped_at), cfg.max_pages, log)
        for item in rows:
            if emitted >= cfg.max_items:
                return
            yield item
            emitted += 1
        return

    if cfg.mode == "rights_offerings":
        rows = _scrape_pages(
            fetcher, PATH_RIGHTS_OFFERINGS,
            lambda h: parse_rights_offerings(h, scraped_at), cfg.max_pages, log)
        for item in rows:
            if emitted >= cfg.max_items:
                return
            yield item
            emitted += 1
        return


def _collect_html(fetcher: Fetcher, path: str, parser, max_pages: int, log=None) -> list[str]:
    """Return the list pages that contain at least one parsed row (used for the merge)."""
    pages: list[str] = []
    seen: set[tuple] = set()
    for page in range(1, max_pages + 1):
        html_text = fetcher.get_page_file(path, page)
        if html_text is None:
            break
        try:
            rows = parser(html_text)
        except Exception as exc:
            if log:
                log(f"{path} page {page}: parse error {exc}")
            break
        new = sum(1 for r in rows if (r["companyName"], r.get("forecastStart"), r.get("forecastResultDate")) not in seen)
        for r in rows:
            seen.add((r["companyName"], r.get("forecastStart"), r.get("forecastResultDate")))
        if log:
            log(f"{path} page {page}: {len(rows)} rows")
        if not rows or new == 0:
            break
        pages.append(html_text)
    return pages


def merge_bookbuilding_pages(sched_pages: list[str], res_pages: list[str], today: date, scraped_at: str) -> list[dict]:
    """Merge multi-page 수요예측 일정 and 결과 pages into one book-building list."""
    sched: list[dict] = []
    results: list[dict] = []
    for h in sched_pages:
        sched += _parse_bookbuilding_schedule(h)
    for h in res_pages:
        results += _parse_bookbuilding_results(h)
    # de-duplicate by company (later pages repeat nothing on 38.co.kr, but be safe)
    def dedupe(rows: list[dict], extra: str) -> list[dict]:
        seen, out = set(), []
        for r in rows:
            k = _name_key(r["companyName"]) + "|" + str(r.get(extra))
            if k in seen:
                continue
            seen.add(k)
            out.append(r)
        return out

    sched = dedupe(sched, "forecastStart")
    results = dedupe(results, "forecastResultDate")
    res_by_key = {_name_key(r["companyName"]): r for r in results}
    used: set[str] = set()
    out: list[dict] = []
    for s in sched:
        key = _name_key(s["companyName"])
        r = res_by_key.get(key)
        if r is not None:
            used.add(key)
        out.append(_bookbuilding_item(s, r or None, today, scraped_at))
    for r in results:
        key = _name_key(r["companyName"])
        if key in used:
            continue
        out.append(_bookbuilding_item(None, r, today, scraped_at))
    return out
