"""隨機情境離線測試：每局不同、同一局固定、可用 seed 重現。"""
import random
import unittest
from itertools import product

from engine import LANDLORD_PREFIX, RISKS, fresh_state, new_game, risk_info, submit
from scenario import (BUILDINGS, CLASSIC, MIN_RISKY, PERSONAS, PRICE_TIERS, RISK_VARIANTS, allowed_variants,
                      opening_line, property_info, random_scenario)


class TestScenarioData(unittest.TestCase):
    def test_every_risk_has_variants(self):
        self.assertEqual(set(RISK_VARIANTS), set(RISKS))
        for key, variants in RISK_VARIANTS.items():
            with self.subTest(key=key):
                self.assertGreaterEqual(len(variants), 2)
                self.assertEqual(variants[0]["kind"], "risk")       # 經典情境都是有問題的版本
                self.assertTrue(any(v["kind"] == "ok" for v in variants))
                for v in variants:
                    self.assertIn(v["kind"], ("risk", "ok"))
                    self.assertTrue(v["truth"] and v["reply"] and v["followup"])

    def test_classic_is_default(self):
        state = fresh_state()
        self.assertEqual(state["scenario"], CLASSIC)
        self.assertIn("7,500", state["messages"][0]["content"])

    def test_openings_and_info_use_building_rent(self):
        for persona in PERSONAS:
            for (building, data), price in product(BUILDINGS.items(), PRICE_TIERS):
                state = fresh_state({**CLASSIC, "persona": persona, "building": building, "price": price})
                rent = f"{data['rents'][price]:,}"
                self.assertIn(rent, opening_line(state))
                self.assertIn(rent, property_info(state))
                self.assertEqual(state["messages"][0]["content"], LANDLORD_PREFIX + opening_line(state))
                self.assertNotIn("{", opening_line(state))
                if "這間" in opening_line(state):   # 開場白提到房型時要和建物一致
                    self.assertIn("這間" + data["kind"], opening_line(state))


class TestRandomScenario(unittest.TestCase):
    def test_same_seed_same_game(self):
        self.assertEqual(new_game(42), new_game(42))

    def test_games_differ(self):
        scenarios = {repr(sorted(new_game(seed)["scenario"].items())) for seed in range(30)}
        self.assertGreater(len(scenarios), 10)

    def test_all_options_appear(self):
        rng = random.Random(0)
        seen = [random_scenario(rng) for _ in range(300)]
        self.assertEqual({s["persona"] for s in seen}, set(PERSONAS))
        self.assertEqual({s["building"] for s in seen}, set(BUILDINGS))
        for key, variants in RISK_VARIANTS.items():
            self.assertEqual({s["risks"][key] for s in seen}, set(range(len(variants))))

    def test_building_exclusions_respected(self):
        rng = random.Random(2)
        for _ in range(500):
            scenario = random_scenario(rng)
            for key, index in scenario["risks"].items():
                self.assertIn(index, allowed_variants(scenario["building"], key))
        self.assertNotIn(1, allowed_variants("rooftop", "leak"))   # 頂加沒有樓上管線

    def test_ok_variant_not_too_common(self):
        rng = random.Random(3)
        picks = [random_scenario(rng) for _ in range(600)]
        ok = sum(RISK_VARIANTS[k][i]["kind"] == "ok" for s in picks for k, i in s["risks"].items())
        self.assertLess(ok / (600 * len(RISK_VARIANTS)), 0.45)

    def test_minimum_risky_items(self):
        rng = random.Random(1)
        for _ in range(300):
            scenario = random_scenario(rng)
            risky = sum(RISK_VARIANTS[k][i]["kind"] == "risk" for k, i in scenario["risks"].items())
            self.assertGreaterEqual(risky, MIN_RISKY)

    def test_scenario_fixed_within_game(self):
        state = new_game(7)
        scenario = dict(state["scenario"])
        for text in ["電費怎麼算", "有獨立電表嗎", "會漏水嗎", "我要租"]:
            state = submit(text, state)[1]
        self.assertEqual(state["scenario"], scenario)

    def test_rule_replies_follow_variant(self):
        for index, variant in enumerate(RISK_VARIANTS["leak"]):
            scenario = {**CLASSIC, "risks": {**CLASSIC["risks"], "leak": index}}
            state = submit("會漏水嗎", fresh_state(scenario))[1]
            state = submit("真的沒漏過水嗎", state)[1]
            contents = [m["content"] for m in state["messages"]]
            with self.subTest(index=index):
                self.assertEqual(contents[2], LANDLORD_PREFIX + variant["reply"])
                self.assertEqual(contents[4], LANDLORD_PREFIX + variant["followup"])
                self.assertEqual(risk_info(state, "leak")["truth"], variant["truth"])

    def test_old_state_without_scenario_still_works(self):
        state = fresh_state()
        del state["scenario"]
        state = submit("電費怎麼算", state)[1]
        self.assertIn(RISK_VARIANTS["electricity"][0]["reply"], state["messages"][-1]["content"])


if __name__ == "__main__":
    unittest.main()
