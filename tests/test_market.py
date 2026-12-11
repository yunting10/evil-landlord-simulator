"""月租三個價位與行情（2026-12-09 使用者確認）：價位落點、便宜得可疑、學長姐與報告引用行情。離線。"""
import json
import random
import unittest

import engine
import market
from engine import fresh_state, senior_quick
from providers import MockProvider
from scenario import BUILDINGS, CHEAP_SUSPECT_KEYS, CLASSIC, PRICE_TIERS, RISK_VARIANTS, listing_info, random_scenario
from scoring import report_data
from tests.test_web import ALL_TRUTHS


def state_with(building, price, **extra):
    return fresh_state({**CLASSIC, "building": building, "price": price, **extra})


class PriceTierTest(unittest.TestCase):
    def test_every_building_has_three_rising_rents(self):
        for key, building in BUILDINGS.items():
            rents = [building["rents"][tier] for tier in PRICE_TIERS]
            self.assertEqual(rents, sorted(set(rents)), key)

    def test_tiers_land_where_promised(self):
        """偏低＝低於 P25；行情內＝P25～P75；偏高＝高於 P75（舊公寓偏高剛好 7,500 也高於 P75 7,100）。"""
        for key, building in BUILDINGS.items():
            m = market.market_for(building["kind"])
            with self.subTest(building=key):
                self.assertEqual(market.position(building["rents"]["low"], m), "low")
                self.assertIn(market.position(building["rents"]["fair"], m), ("mid_low", "mid_high"))
                self.assertEqual(market.position(building["rents"]["high"], m), "high")

    def test_family_uses_whole_unit_market(self):
        m = market.market_for(BUILDINGS["family_flat"]["kind"])
        self.assertEqual((m["p25"], m["p50"], m["p75"]), (13000, 15000, 18000))
        self.assertIn("每人約 5,000 元", market.summary(15000, "整層住家")["text"])
        shared = market.market_for("雅房")
        self.assertEqual((shared["p25"], shared["p50"], shared["p75"]), (5000, 6000, 7100))

    def test_listing_shows_drawn_rent_only(self):
        for price in PRICE_TIERS:
            info = listing_info(state_with("rooftop", price))
            self.assertEqual(info["rent"], BUILDINGS["rooftop"]["rents"][price])
            self.assertNotIn("price", info)          # 物件卡不直接標價位，要問學長姐行情


class CheapSuspectTest(unittest.TestCase):
    def test_all_tiers_drawn(self):
        tiers = {random_scenario(random.Random(seed))["price"] for seed in range(60)}
        self.assertEqual(tiers, set(PRICE_TIERS))

    def test_cheap_houses_more_often_have_neighbor_or_area_problems(self):
        risky = {"low": [], "other": []}
        for seed in range(1500):
            scenario = random_scenario(random.Random(seed))
            group = "low" if scenario["price"] == "low" else "other"
            for key in CHEAP_SUSPECT_KEYS:
                risky[group].append(RISK_VARIANTS[key][scenario["risks"][key]]["kind"] == "risk")
        low = sum(risky["low"]) / len(risky["low"])
        other = sum(risky["other"]) / len(risky["other"])
        self.assertGreater(low, 0.7)
        self.assertGreater(low - other, 0.05)


class SeniorAndReportTest(unittest.TestCase):
    def test_advice_follows_position_not_variant(self):
        replies = {}
        for price in PRICE_TIERS:
            for index in range(len(RISK_VARIANTS["neighbors"])):
                state = state_with("townhouse", price, risks={**CLASSIC["risks"], "neighbors": index})
                content = senior_quick(state, "price")[1]["messages"][-1]["content"]
                replies.setdefault(price, set()).add(content)
        self.assertTrue(all(len(found) == 1 for found in replies.values()))
        self.assertIn(engine.PRICE_ADVICE["low"], next(iter(replies["low"])))
        self.assertIn(engine.PRICE_ADVICE["high"], next(iter(replies["high"])))

    def test_llm_price_prompt_has_market_and_no_truth(self):
        provider = MockProvider(responses=["行情回覆"])
        senior_quick(state_with("elevator", "low"), "price", provider)
        prompt = json.dumps(provider.calls[0], ensure_ascii=False)
        self.assertIn("【附近行情】", prompt)
        self.assertIn("中位數 6,000 元", prompt)
        for truth in ALL_TRUTHS:
            self.assertNotIn(truth, prompt)

    def test_report_price_line_and_note(self):
        state = engine.choose_slot(engine.start_scheduling(state_with("old_apartment", "high"))[1], 0)[1]
        state = engine.end_viewing(state)[1]
        accepted = engine.accept(state)[1]
        data = report_data(accepted)
        self.assertEqual(data["price"]["position"], "high")
        self.assertIn("內政部", data["price"]["text"])
        self.assertIn("比行情貴", data["price"]["note"])
        self.assertEqual(report_data(state_with("old_apartment", "fair"))["price"]["note"], "")


if __name__ == "__main__":
    unittest.main()
