"""Offline unit + integration tests for the Korea IPO Tracker parsers.

Run from the actor directory:
    python3 -m unittest discover -s tests -v

The tests replay the real pages captured on 2026-12-31 in tests/fixtures/
(see tests/fixtures/capture_meta.json) so they need no network access.
"""

from __future__ import annotations

import os
import sys
import unittest
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src import korea_ipo as K  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures")
TODAY = date(2026, 12, 31)
STAMP = "2026-12-31T00:00:00Z"


def read_fixture(name: str) -> str:
    with open(os.path.join(FIX, name), "rb") as fh:
        return fh.read().decode("euc-kr", errors="replace")


class ScalarParserTests(unittest.TestCase):
    def test_parse_int(self):
        self.assertEqual(K.parse_int("7,000"), 7000)
        self.assertEqual(K.parse_int("-148,064"), -148064)
        self.assertIsNone(K.parse_int("-"))
        self.assertIsNone(K.parse_int(""))

    def test_parse_ratio(self):
        self.assertEqual(K.parse_ratio("123.88:1"), 123.88)
        self.assertEqual(K.parse_ratio("65.52"), 65.52)
        self.assertEqual(K.parse_ratio("253:1"), 253.0)
        self.assertIsNone(K.parse_ratio("-"))
        self.assertIsNone(K.parse_ratio("실권없음"))

    def test_parse_pct(self):
        self.assertEqual(K.parse_pct("1.07%"), 1.07)
        self.assertEqual(K.parse_pct("0.00%"), 0.0)
        self.assertEqual(K.parse_pct("-6.65%"), -6.65)
        self.assertIsNone(K.parse_pct("-"))
        self.assertIsNone(K.parse_pct("%"))

    def test_parse_price_range(self):
        self.assertEqual(K.parse_price_range("7,000~9,000"), (7000, 9000))
        self.assertEqual(K.parse_price_range("2,000~2,000"), (2000, 2000))
        self.assertEqual(K.parse_price_range("-"), (None, None))

    def test_parse_date_range(self):
        self.assertEqual(K.parse_date_range("2027.02.02~02.03"), (date(2027, 2, 2), date(2027, 2, 3)))
        self.assertEqual(
            K.parse_date_range("2027.01.04 ~ 2027.01.08"), (date(2027, 1, 4), date(2027, 1, 8))
        )
        # crosses New Year: the end month is smaller than the start month
        self.assertEqual(K.parse_date_range("2026.12.30~01.02"), (date(2026, 12, 30), date(2027, 1, 2)))
        self.assertEqual(K.parse_date_range(""), (None, None))

    def test_parse_date_formats(self):
        self.assertEqual(K.parse_date("2026/12/24"), date(2026, 12, 24))
        self.assertEqual(K.parse_date("2026.12.24"), date(2026, 12, 24))
        self.assertEqual(K.parse_date("06/26", ref_year=2026), date(2026, 6, 26))
        self.assertIsNone(K.parse_date("-"))

    def test_strip_market_hint(self):
        self.assertEqual(K._strip_market_hint("소노인터내셔널(유가)"), ("소노인터내셔널", "KOSPI"))
        self.assertEqual(K._strip_market_hint("바이다"), ("바이다", None))

    def test_window_status(self):
        self.assertEqual(K._window_status(TODAY, date(2027, 1, 1), date(2027, 1, 2)), "upcoming")
        self.assertEqual(K._window_status(TODAY, date(2026, 12, 31), date(2027, 1, 2)), "open")
        self.assertEqual(K._window_status(TODAY, date(2026, 12, 1), date(2026, 12, 2)), "closed")
        self.assertIsNone(K._window_status(TODAY, None, None))


class TableParserTests(unittest.TestCase):
    def test_tables_are_split_rows(self):
        tables = K.parse_tables(read_fixture("new_listings_p1.html"))
        rows = K.find_table(tables, ["기업명", "신규상장일", "현재가", "공모가(원)", "첫날종가"])
        self.assertIsNotNone(rows)
        # header first, then 20 data rows + 1 spacer row
        self.assertEqual(rows[0][0].text, "기업명")
        data = K._data_rows(rows, min_cells=8)
        self.assertEqual(len(data), 20)
        self.assertEqual(data[0][0].text, "제논")

    def test_rights_table_with_leading_spacer_row(self):
        tables = K.parse_tables(read_fixture("rights_offerings_p1.html"))
        rows = K.find_table(tables, ["종류", "상장예정일", "종목명", "1차발행가", "확정발행가", "주간사"])
        self.assertIsNotNone(rows)
        self.assertEqual(K._norm_header(rows[0][0].text), "종류")


class ScheduleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = K.parse_schedule(read_fixture("schedule_p1.html"), TODAY, STAMP)
        cls.by_name = {r["companyName"]: r for r in cls.rows}

    def test_row_count_and_status_split(self):
        self.assertEqual(len(self.rows), 30)
        statuses = [r["subscriptionStatus"] for r in self.rows]
        self.assertEqual(statuses.count("upcoming"), 9)
        self.assertEqual(statuses.count("closed"), 21)

    def test_upcoming_row(self):
        r = self.by_name["바이다"]
        self.assertEqual(r["recordType"], "ipo_schedule")
        self.assertEqual(r["subscriptionStart"], "2027-02-02")
        self.assertEqual(r["subscriptionEnd"], "2027-02-03")
        self.assertEqual(r["subscriptionStatus"], "upcoming")
        self.assertEqual(r["daysUntilSubscriptionStart"], 33)
        self.assertEqual(r["daysUntilSubscriptionEnd"], 34)
        self.assertIsNone(r["confirmedOfferPriceKrw"])
        self.assertEqual((r["hopePriceLowKrw"], r["hopePriceHighKrw"]), (7000, 9000))
        self.assertEqual(r["underwriters"], ["NH투자증권"])
        self.assertEqual(r["underwriterCount"], 1)
        self.assertEqual(r["ipoId"], "2367")
        self.assertIn("no=2367", r["detailUrl"])
        self.assertEqual(r["sourceUrl"], "https://www.38.co.kr/html/fund/?o=k")

    def test_closed_row_with_competition_ratio(self):
        r = self.by_name["제논"]
        self.assertEqual(r["subscriptionStart"], "2026-12-14")
        self.assertEqual(r["subscriptionEnd"], "2026-12-15")
        self.assertEqual(r["subscriptionStatus"], "closed")
        self.assertEqual(r["daysUntilSubscriptionStart"], -17)
        self.assertEqual(r["confirmedOfferPriceKrw"], 8000)
        self.assertEqual(r["subscriptionCompetitionRatio"], 123.88)
        self.assertEqual(r["underwriters"], ["삼성증권"])

    def test_multiple_underwriters(self):
        r = self.by_name["제이앤티지"]
        self.assertEqual(r["underwriters"], ["대신증권", "NH투자증권"])
        self.assertEqual(r["underwriterCount"], 2)
        self.assertEqual(r["subscriptionStatus"], "upcoming")

    def test_integer_ratio_without_colon(self):
        r = self.by_name["우리투자스팩1호"]
        self.assertEqual(r["subscriptionCompetitionRatio"], 145.33)


class BookbuildingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = K.merge_bookbuilding(
            read_fixture("bookbuilding_schedule_p1.html"),
            read_fixture("bookbuilding_results_p1.html"),
            TODAY,
            STAMP,
        )
        cls.by_name = {r["companyName"]: r for r in cls.rows}

    def test_merge_counts(self):
        self.assertEqual(len(self.rows), 29)
        self.assertEqual(sum(1 for r in self.rows if r["resultPublished"]), 20)
        self.assertEqual(sum(1 for r in self.rows if r["forecastStatus"] == "upcoming"), 9)

    def test_result_only_row(self):
        # 이에스티 left page 1 of the schedule table but its result is still on the results table
        r = self.by_name["이에스티"]
        self.assertTrue(r["resultPublished"])
        self.assertIsNone(r["forecastStart"])
        self.assertEqual(r["forecastResultDate"], "2026-10-14")
        self.assertEqual(r["forecastStatus"], "closed")
        self.assertEqual(r["confirmedOfferPriceKrw"], 12400)
        self.assertEqual(r["offerPricePosition"], "at_or_above_band_top")
        self.assertEqual(r["institutionalCompetitionRatio"], 630.1)
        self.assertEqual(r["lockupCommitmentPct"], 0.24)

    def test_merged_row_below_band(self):
        r = self.by_name["제논"]
        self.assertEqual(r["forecastStart"], "2026-12-03")
        self.assertEqual(r["forecastEnd"], "2026-12-09")
        self.assertEqual(r["forecastResultDate"], "2026-12-03")
        self.assertEqual(r["confirmedOfferPriceKrw"], 8000)
        self.assertEqual(r["offerPricePosition"], "below_band")
        self.assertEqual(r["offerAmountMillionKrw"], 14080)
        self.assertEqual(r["institutionalCompetitionRatio"], 65.52)
        self.assertIsNone(r["lockupCommitmentPct"])  # the source prints '-'
        self.assertEqual(r["ipoId"], "2341")

    def test_merged_row_at_band_top(self):
        r = self.by_name["엠디에스코리아"]
        self.assertEqual(r["hopePriceLowKrw"], 9500)
        self.assertEqual(r["hopePriceHighKrw"], 11500)
        self.assertEqual(r["confirmedOfferPriceKrw"], 11500)
        self.assertEqual(r["offerPricePosition"], "at_or_above_band_top")
        self.assertEqual(r["institutionalCompetitionRatio"], 879.92)
        self.assertEqual(r["lockupCommitmentPct"], 1.07)

    def test_schedule_only_upcoming(self):
        r = self.by_name["바이다"]
        self.assertFalse(r["resultPublished"])
        self.assertEqual(r["forecastStatus"], "upcoming")
        self.assertEqual(r["daysUntilForecastStart"], 25)
        self.assertEqual(r["offerAmountMillionKrw"], 15400)
        self.assertIsNone(r["confirmedOfferPriceKrw"])


class NewListingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = K.parse_new_listings(read_fixture("new_listings_p1.html"), TODAY, STAMP)
        cls.by_name = {r["companyName"]: r for r in cls.rows}

    def test_count(self):
        self.assertEqual(len(self.rows), 20)

    def test_first_row(self):
        r = self.by_name["제논"]
        self.assertEqual(r["recordType"], "new_listing")
        self.assertEqual(r["listingDate"], "2026-12-24")
        self.assertEqual(r["daysSinceListing"], 7)
        self.assertEqual(r["offerPriceKrw"], 8000)
        self.assertEqual(r["firstDayOpenPriceKrw"], 25300)
        self.assertEqual(r["firstDayOpenVsOfferPct"], 216.25)
        self.assertEqual(r["firstDayClosePriceKrw"], 22850)
        self.assertEqual(r["firstDayCloseVsOfferPct"], 185.62)
        self.assertEqual(r["currentPriceKrw"], 50100)
        self.assertEqual(r["dailyChangePct"], 29.79)
        self.assertEqual(r["returnVsOfferPct"], 526.25)
        self.assertEqual(r["ipoId"], "2341")

    def test_dash_values_become_null(self):
        r = self.by_name["바로팜"]
        self.assertEqual(r["offerPriceKrw"], 16400)
        self.assertIsNone(r["currentPriceKrw"])
        self.assertEqual(r["firstDayOpenVsOfferPct"], -2.44)
        self.assertIsNone(r["returnVsOfferPct"])  # source prints only '%'
        self.assertEqual(r["firstDayCloseVsOfferPct"], -28.17)

    def test_negative_return(self):
        r = self.by_name["유캐스트"]
        self.assertEqual(r["returnVsOfferPct"], -59.79)
        self.assertEqual(r["firstDayCloseVsOfferPct"], -27.95)


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.approved = K.parse_pipeline_approved(read_fixture("pipeline_approved_p1.html"), STAMP)
        cls.requested = K.parse_pipeline_requested(read_fixture("pipeline_requested_p1.html"), STAMP)

    def test_counts(self):
        self.assertEqual(len(self.approved), 12)
        self.assertEqual(len(self.requested), 30)

    def test_approved_row_cleans_market_hint_and_infers_year(self):
        r = self.approved[0]
        self.assertEqual(r["recordType"], "pipeline_approved")
        self.assertEqual(r["companyName"], "소노인터내셔널")
        self.assertEqual(r["marketHint"], "KOSPI")
        self.assertEqual(r["approvedDate"], "2026-12-23")
        self.assertEqual(r["requestedDateRaw"], "06/26")
        self.assertEqual(r["requestedDate"], "2026-06-26")
        self.assertEqual(r["capitalMillionKrw"], 23022)
        self.assertEqual(r["revenueMillionKrw"], 2093051)
        self.assertEqual(r["netIncomeMillionKrw"], -148064)
        self.assertEqual(r["underwriters"], ["대신증권", "미래에셋증권"])
        self.assertEqual(r["sector"], "휴양콘도 운영업")
        self.assertEqual(
            r["detailUrl"], "https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=1&no=3534&page=1"
        )

    def test_approved_requested_date_after_approval_rolls_back_a_year(self):
        # 카카오페이스팩1호: approved 2026/12/02, requested 11/06 -> 2026-11-06
        r = [x for x in self.approved if x["companyName"] == "카카오페이스팩1호"][0]
        self.assertEqual(r["requestedDate"], "2026-11-06")
        # 피지티: approved 2026/11/19, requested 02/27 -> 2026-02-27
        r = [x for x in self.approved if x["companyName"] == "피지티"][0]
        self.assertEqual(r["requestedDate"], "2026-02-27")

    def test_requested_row(self):
        r = [x for x in self.requested if x["companyName"] == "제이더블유엠티"][0]
        self.assertEqual(r["recordType"], "pipeline_requested")
        self.assertEqual(r["requestedDate"], "2026-12-22")
        self.assertIsNone(r["approvedDate"])
        self.assertEqual(r["capitalMillionKrw"], 8097)
        self.assertEqual(r["revenueMillionKrw"], 8276)
        self.assertEqual(r["netIncomeMillionKrw"], -6185)
        self.assertEqual(r["underwriters"], ["미래에셋증권"])
        self.assertIn("key=2&no=3599", r["detailUrl"])

    def test_requested_row_with_kospi_hint(self):
        r = [x for x in self.requested if x["companyName"] == "구다이글로벌"][0]
        self.assertEqual(r["marketHint"], "KOSPI")
        self.assertEqual(r["requestedDate"], "2026-11-13")


class RightsOfferingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = K.parse_rights_offerings(read_fixture("rights_offerings_p1.html"), STAMP)

    def test_count(self):
        self.assertEqual(len(self.rows), 8)

    def test_general_offering(self):
        r = [x for x in self.rows if x["companyName"] == "디티앤씨알오"][0]
        self.assertEqual(r["recordType"], "rights_offering")
        self.assertEqual(r["offeringType"], "일반공모")
        self.assertEqual(r["listingDate"], "2026-12-24")
        self.assertEqual(r["firstIssuePriceKrw"], 1427)
        self.assertEqual(r["finalIssuePriceKrw"], 1242)
        self.assertEqual(r["referencePriceKrw"], 1414)
        self.assertEqual(r["priceVsIssuePct"], 113.85)
        self.assertEqual(r["subscriptionCompetitionRatio"], 0.96)
        self.assertEqual(r["subscriptionCompetitionRaw"], "0.96:1")
        self.assertEqual(r["underwriters"], ["SK증권"])
        self.assertIn("/html/fund2/index.htm?o=v&no=1846", r["detailUrl"])

    def test_rights_offering_without_competition(self):
        r = [x for x in self.rows if x["companyName"] == "큐리언트"][0]
        self.assertEqual(r["offeringType"], "실권주")
        self.assertIsNone(r["firstIssuePriceKrw"])
        self.assertEqual(r["finalIssuePriceKrw"], 9940)
        self.assertIsNone(r["subscriptionCompetitionRatio"])
        self.assertEqual(r["subscriptionCompetitionRaw"], "실권없음")


class DetailPageTests(unittest.TestCase):
    def test_upcoming_company_detail(self):
        d = K.parse_detail(read_fixture("detail_2366.html"), "u", STAMP)["detail"]
        self.assertEqual(d["progress"], "공모주")
        self.assertEqual(d["market"], "코스닥")
        self.assertEqual(d["ticker"], "450550")
        self.assertEqual(d["ceo"], "김태년")
        self.assertEqual(d["companyType"], "중소일반")
        self.assertEqual(d["revenueMillionKrw"], 72378)
        self.assertEqual(d["netIncomeMillionKrw"], 9904)
        self.assertEqual(d["capitalMillionKrw"], 7790)
        self.assertEqual(d["totalOfferingShares"], 3860000)
        self.assertEqual(d["parValueKrw"], 500)
        self.assertEqual((d["hopePriceLowKrw"], d["hopePriceHighKrw"]), (21000, 26000))
        self.assertIsNone(d["confirmedOfferPriceKrw"])
        self.assertEqual(d["offerAmountMillionKrw"], 81060)
        self.assertEqual(d["underwriters"], ["대신증권", "NH투자증권"])
        self.assertEqual(d["demandForecastPeriod"], {"start": "2027-01-04", "end": "2027-01-08"})
        self.assertEqual(d["subscriptionPeriod"], {"start": "2027-01-13", "end": "2027-01-14"})
        self.assertEqual(d["allotmentNoticeDate"], "2027-01-18")
        self.assertEqual(d["paymentDate"], "2027-01-18")
        self.assertEqual(d["refundDate"], "2027-01-18")
        self.assertIsNone(d["listingDate"])
        self.assertIsNone(d["institutionalCompetitionRatio"])
        # book-building has not ended yet: the page's placeholder 0.00% lock-up is treated as missing
        self.assertIsNone(d["lockupCommitmentPct"])
        self.assertEqual(len(d["syndicate"]), 2)
        self.assertEqual(d["syndicate"][0]["company"], "대신증권")
        self.assertEqual(d["syndicate"][0]["role"], "대표주관")
        self.assertEqual(d["allocation"]["employee"], "43,000 주 (1.1%)")
        self.assertEqual(d["allocation"]["retail"], "965,000~1,158,000 주 (25.0~30.0%)")

    def test_listed_company_detail(self):
        d = K.parse_detail(read_fixture("detail_2341.html"), "u", STAMP)["detail"]
        self.assertEqual(d["progress"], "신규상장")
        self.assertEqual(d["ticker"], "0158J0")
        self.assertEqual(d["confirmedOfferPriceKrw"], 8000)
        self.assertEqual(d["offerAmountMillionKrw"], 14080)
        self.assertEqual(d["subscriptionCompetitionRatio"], 123.88)
        self.assertEqual(d["institutionalCompetitionRatio"], 65.52)
        self.assertEqual(d["lockupCommitmentPct"], 0.0)
        self.assertEqual(d["listingDate"], "2026-12-24")
        self.assertEqual(d["paymentDate"], "2026-12-17")


class OfflineRunnerTests(unittest.TestCase):
    """End-to-end through build_config/iter_items replaying the saved pages."""

    def run_offline(self, **inp):
        inp.setdefault("requestDelayMs", 0)
        cfg = K.build_config(inp, offline_dir=FIX, today=TODAY)
        return list(K.iter_items(cfg))

    def test_schedule_upcoming_default(self):
        items = self.run_offline(mode="schedule")
        self.assertEqual(len(items), 9)
        self.assertTrue(all(i["subscriptionStatus"] == "upcoming" for i in items))

    def test_schedule_all_rows(self):
        items = self.run_offline(mode="schedule", onlyUpcoming=False, maxItems=500)
        self.assertEqual(len(items), 30)

    def test_schedule_max_items(self):
        items = self.run_offline(mode="schedule", maxItems=3)
        self.assertEqual(len(items), 3)

    def test_schedule_include_details_offline(self):
        items = self.run_offline(mode="schedule", maxItems=12, includeDetails=True, maxDetails=10)
        # only 제이앤티지 (no=2366) has a captured detail page in the offline set
        with_detail = [i for i in items if "detail" in i]
        self.assertEqual([i["companyName"] for i in with_detail], ["제이앤티지"])
        self.assertEqual(with_detail[0]["detail"]["ticker"], "450550")

    def test_bookbuilding_modes(self):
        self.assertEqual(len(self.run_offline(mode="bookbuilding")), 9)
        items = self.run_offline(mode="bookbuilding", onlyUpcoming=False, maxItems=500)
        self.assertEqual(len(items), 29)

    def test_new_listings_mode(self):
        items = self.run_offline(mode="new_listings", maxItems=5)
        self.assertEqual(len(items), 5)
        self.assertEqual(items[0]["companyName"], "제논")

    def test_pipeline_scopes(self):
        self.assertEqual(len(self.run_offline(mode="pipeline", pipelineScope="approved", maxItems=500)), 12)
        self.assertEqual(len(self.run_offline(mode="pipeline", pipelineScope="requested", maxItems=500)), 30)
        self.assertEqual(len(self.run_offline(mode="pipeline", maxItems=500)), 42)

    def test_rights_offerings_mode(self):
        self.assertEqual(len(self.run_offline(mode="rights_offerings", maxItems=500)), 8)

    def test_invalid_mode_raises(self):
        with self.assertRaises(ValueError):
            K.build_config({"mode": "nope"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
