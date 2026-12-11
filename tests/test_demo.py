"""V0.6 階段 8：示範模式（拍影片用的固定情境）。離線、規則模式。"""
import unittest

from fastapi.testclient import TestClient

import engine
import viewing
import web
from scenario import DEMO, RISK_VARIANTS, allowed_variants
from tests.test_web import LeakCheck


def demo_client(demo=True):
    return TestClient(web.create_app(provider=None, mode_text="規則模式（測試）", demo=demo))


def key_clues(scenario, slot):
    """這個時段看得到的「有問題」線索：{風險 key}。"""
    found = set()
    for action in viewing.ACTIONS:
        for key, clue in viewing.clues_for(scenario, action, slot):
            if clue["key"] and RISK_VARIANTS[key][scenario["risks"][key]]["kind"] == "risk":
                found.add(key)
    return found


class DemoScenarioTest(unittest.TestCase):
    def test_demo_variants_fit_building(self):
        for key, index in DEMO["risks"].items():
            with self.subTest(key=key):
                self.assertIn(index, allowed_variants(DEMO["building"], key))

    def test_demo_has_planned_problems(self):
        truths = {k: RISK_VARIANTS[k][i]["truth"] for k, i in DEMO["risks"].items()}
        self.assertIn("早餐店", truths["surroundings"])
        self.assertIn("唱歌", truths["neighbors"])
        self.assertIn("窗框", truths["leak"])
        risky = {k for k, i in DEMO["risks"].items() if RISK_VARIANTS[k][i]["kind"] == "risk"}
        self.assertEqual(risky, {"surroundings", "neighbors", "leak", "deposit"})

    def test_each_slot_shows_a_different_problem(self):
        evening, morning, rain = DEMO["slots"]
        self.assertEqual((evening["kind"], morning["kind"], rain["weather"]),
                         ("weekday_evening", "morning", "rain"))
        self.assertIn("neighbors", key_clues(DEMO, evening))
        self.assertNotIn("neighbors", key_clues(DEMO, morning))
        listen_morning = [k for k, _ in viewing.clues_for(DEMO, "listen", morning)]
        self.assertIn("surroundings", listen_morning)
        rain_text = " ".join(c["text"] for _, c in viewing.clues_for(DEMO, "check_walls", rain))
        self.assertIn("水痕", rain_text)

    def test_demo_game_is_always_the_same(self):
        self.assertEqual(engine.demo_game()["scenario"], engine.demo_game()["scenario"])
        self.assertEqual(engine.demo_game(2)["scenario"], engine.demo_game(2)["scenario"])
        self.assertEqual(engine.demo_game()["scenario"]["risks"], DEMO["risks"])

    def test_reset_demo_keeps_house_number(self):
        _, state, _, _ = engine.reset(house_no=3, demo=True)
        self.assertEqual(state["house_no"], 3)
        self.assertEqual(state["scenario"], engine.demo_game(3)["scenario"])


class DemoWebTest(unittest.TestCase, LeakCheck):
    def test_default_off(self):
        data = demo_client(demo=False).get("/api/game/state").json()
        self.assertFalse(data["demo"])

    def test_env_flag_starts_demo(self):
        client = demo_client()
        res = client.get("/api/game/state")
        self.assertTrue(res.json()["demo"])
        self.assertEqual(res.json()["listing"]["name"], "老公寓四樓雅房")
        self.assertEqual(res.json()["listing"]["rent"], 5800)
        self.assert_clean(self, res)

    def test_url_switch_on_and_off(self):
        client = demo_client(demo=False)
        client.get("/api/game/state")
        on = client.post("/api/game/new", json={"demo": True}).json()
        self.assertTrue(on["demo"])
        self.assertEqual(on["listing"]["name"], "老公寓四樓雅房")
        again = client.post("/api/game/new").json()    # 重新開始：沿用示範模式
        self.assertTrue(again["demo"])
        off = client.post("/api/game/new", json={"demo": False}).json()
        self.assertFalse(off["demo"])

    def test_slots_and_decline_are_fixed(self):
        first = demo_client().post("/api/game/schedule").json()
        second = demo_client().post("/api/game/schedule").json()
        self.assertEqual(first["viewing"], second["viewing"])
        a = demo_client().post("/api/game/decline", json={"text": ""}).json()
        b = demo_client().post("/api/game/decline", json={"text": ""}).json()
        self.assertTrue(a["demo"])
        self.assertEqual(a["listing"], b["listing"])
        self.assertEqual(a["house_no"], 2)

    def test_demo_view_has_no_hidden_info(self):
        client = demo_client()
        self.assert_clean(self, client.post("/api/game/message", json={"text": "押金會退嗎？"}))
        self.assert_clean(self, client.post("/api/game/schedule"))
        self.assert_clean(self, client.post("/api/game/slot", json={"index": 0}))
        self.assert_clean(self, client.post("/api/game/observe", json={"action": "listen"}))

    def test_page_has_badge(self):
        html = demo_client().get("/").text
        self.assertIn('id="demo-badge"', html)
        self.assertIn("示範情境", html)


if __name__ == "__main__":
    unittest.main()
