"""V0.6 階段 6：學長姐——分享物件卡與快速提問。規則與 LLM（mock）都測，離線。"""
import json
import unittest

import engine
import web
from engine import (MSG_BAD_QUICK, MSG_FINISHED, MSG_NO_NOTE, RISKS, SENIOR_PREFIX, SENIOR_QUESTION_PREFIX,
                    SHARE_MARK, choose_slot, finish, fresh_state, new_game, observe, senior_quick,
                    start_scheduling, submit)
from llm_senior import KIND_HINTS, build_messages
from providers import MockProvider
from scenario import BUILDINGS, CLASSIC, RISK_VARIANTS, listing_info
from tests.test_web import ALL_TRUTHS, LeakCheck, make_client

KINDS = ["share", "reasonable", "what_else", "price", "observed"]
# 房東在規則模式的追問說法（版本專屬），學長姐不能講出來
FOLLOWUPS = [v.get("followup", "") for variants in RISK_VARIANTS.values() for v in variants if v.get("followup")]


def senior_reply(state):
    content = state["messages"][-1]["content"]
    assert content.startswith(SENIOR_PREFIX), content
    return content[len(SENIOR_PREFIX):]


def viewing_state(scenario=None, seed=None):
    state = new_game(seed) if seed is not None else fresh_state(scenario)
    return choose_slot(start_scheduling(state)[1], 0)[1]


class ShareCardTest(unittest.TestCase):
    def test_card_has_only_public_listing_info(self):
        for building in BUILDINGS:
            state = fresh_state({**CLASSIC, "building": building})
            card = engine.share_card_text(state)
            info = listing_info(state)
            with self.subTest(building=building):
                self.assertTrue(card.startswith(SHARE_MARK + info["title"]))
                self.assertNotIn("\n", card)
                self.assertIn(f"{info['rent']:,} 元", card)
                self.assertEqual(card[len(SHARE_MARK):].split("；")[0], info["title"])   # 前端用「；」切出標題
                for truth in ALL_TRUTHS:
                    self.assertNotIn(truth, card)

    def test_share_sends_card_and_reply(self):
        _, state, _ = senior_quick(fresh_state(), "share")
        self.assertTrue(state["messages"][-2]["content"].startswith(SENIOR_QUESTION_PREFIX + SHARE_MARK))
        self.assertIn("收到", senior_reply(state))


class QuickRulesTest(unittest.TestCase):
    def test_every_kind_answers_in_rule_mode(self):
        state = viewing_state()
        state = observe(submit("電費怎麼算？", state)[1], "check_walls")[1]
        for kind in KINDS:
            _, after, status = senior_quick(state, kind)
            with self.subTest(kind=kind):
                self.assertEqual(status, engine.MSG_SENIOR)
                self.assertTrue(senior_reply(after))

    def test_quick_is_free_and_not_a_question(self):
        state = viewing_state()
        for kind in ["share", "reasonable", "what_else", "price"]:
            after = senior_quick(state, kind)[1]
            self.assertEqual(after["time_left"], state["time_left"])
            self.assertEqual(after["asked"], state["asked"])
            self.assertEqual(after["questions"], state["questions"])

    def test_observed_needs_a_note(self):
        state = fresh_state()
        self.assertEqual(senior_quick(state, "observed")[2], MSG_NO_NOTE)
        self.assertNotIn("observed", [o["id"] for o in engine.senior_quick_options(state)])
        state = observe(viewing_state(), "listen")[1]
        self.assertIn("observed", [o["id"] for o in engine.senior_quick_options(state)])
        _, after, _ = senior_quick(state, "observed")
        self.assertIn(state["notebook"][-1]["text"], after["messages"][-2]["content"])

    def test_bad_kind_and_finished(self):
        self.assertEqual(senior_quick(fresh_state(), "spoil")[2], MSG_BAD_QUICK)
        done = finish(fresh_state())[1]
        self.assertEqual(senior_quick(done, "share")[2], MSG_FINISHED)

    def test_reasonable_points_out_vague_words(self):
        state = submit("押金會退嗎？", fresh_state())[1]
        line = engine._last_landlord_line(state)
        reply = senior_reply(senior_quick(state, "reasonable")[1])
        vague = next((p for p in engine.VAGUE_PHRASES if p in line), None)
        if vague:
            self.assertIn(f"「{vague}」", reply)
        self.assertIn(RISKS["deposit"]["senior"], reply)

    def test_screenshot_needs_an_exchange(self):
        """還沒問過房東就沒有對話截圖可以傳。"""
        state = fresh_state()
        self.assertNotIn("reasonable", [o["id"] for o in engine.senior_quick_options(state)])
        self.assertEqual(senior_quick(state, "reasonable")[2], engine.MSG_NO_EXCHANGE)

    def test_screenshot_has_last_exchange_and_polite_opening(self):
        state = submit("押金會退嗎？", submit("電費怎麼算？", fresh_state())[1])[1]
        _, after, _ = senior_quick(state, "reasonable")
        sent = after["messages"][-2]["content"][len(SENIOR_QUESTION_PREFIX):]
        lines = sent.split("\n")
        self.assertEqual(lines[0], engine.CHAT_MARK + "我：押金會退嗎？")
        self.assertTrue(lines[1].startswith("房東："))
        self.assertTrue(lines[2].startswith("學長姐好，請問"))

    def test_every_quick_message_is_polite(self):
        state = observe(submit("電費怎麼算？", viewing_state())[1], "check_walls")[1]
        for kind in KINDS:
            sent = senior_quick(state, kind)[1]["messages"][-2]["content"]
            with self.subTest(kind=kind):
                self.assertIn("學長姐好", sent)

    def test_what_else_names_only_unasked_categories(self):
        state = submit("電費怎麼算？", fresh_state())[1]
        reply = senior_reply(senior_quick(state, "what_else")[1])
        self.assertNotIn(RISKS["electricity"]["name"], reply)
        named = [item["name"] for item in RISKS.values() if item["name"] in reply]
        self.assertTrue(1 <= len(named) <= 2)

    def test_price_cites_market_numbers_and_source(self):
        """2026-12-09 起：學長姐引用本機行情快照的數字與來源，說明這間在行情哪一段。"""
        import market
        for building in BUILDINGS:
            state = fresh_state({**CLASSIC, "building": building})
            reply = senior_reply(senior_quick(state, "price")[1])
            info = listing_info(state)
            found = market.summary(info["rent"], info["kind"])
            with self.subTest(building=building):
                self.assertIn(f"中位數 {found['market']['p50']:,} 元", reply)
                self.assertIn(found["source"], reply)
                self.assertIn(market.POSITIONS[found["position"]], reply)


class NoSpoilerTest(unittest.TestCase):
    def test_no_truth_in_any_quick_reply(self):
        for seed in range(30):
            state = viewing_state(seed=seed)
            for text in ["電費怎麼算？", "隔音好嗎？", "押金會退嗎？"]:
                state = submit(text, state)[1]
            for action in ["check_walls", "listen", "check_hallway"]:
                state = observe(state, action)[1]
            for kind in KINDS:
                reply = senior_reply(senior_quick(state, kind)[1])
                with self.subTest(seed=seed, kind=kind):
                    for truth in ALL_TRUTHS:
                        self.assertNotIn(truth, reply)
                    for followup in FOLLOWUPS:
                        self.assertNotIn(followup, reply)

    def test_same_public_info_same_reply_for_every_variant(self):
        """同一棟、同樣的提問，不論風險版本為何，分享／還有什麼／價格的回覆都一樣（學長姐不知道真相）。"""
        for building in BUILDINGS:
            replies = {}
            for key, variants in RISK_VARIANTS.items():
                for index in range(len(variants)):
                    state = fresh_state({**CLASSIC, "building": building, "risks": {**CLASSIC["risks"], key: index}})
                    state = submit("電費怎麼算？", state)[1]
                    for kind in ["share", "what_else", "price"]:
                        replies.setdefault(kind, set()).add(senior_reply(senior_quick(state, kind)[1]))
            for kind, found in replies.items():
                self.assertEqual(len(found), 1, (building, kind))

    def test_observed_reply_depends_only_on_action(self):
        replies = set()
        for key, variants in RISK_VARIANTS.items():
            for index in range(len(variants)):
                state = viewing_state({**CLASSIC, "risks": {**CLASSIC["risks"], key: index}})
                state = observe(state, "check_walls")[1]
                replies.add(senior_reply(senior_quick(state, "observed")[1]))
        self.assertEqual(len(replies), 1)


class QuickLLMTest(unittest.TestCase):
    def test_mock_mode_answers_with_kind_hint(self):
        state = observe(viewing_state(), "check_walls")[1]
        for kind in KINDS:
            provider = MockProvider(responses=["學長姐的回覆"])
            _, after, _ = senior_quick(state, kind, provider)
            with self.subTest(kind=kind):
                self.assertEqual(senior_reply(after), "學長姐的回覆")
                user = provider.calls[0][-1]["content"]
                self.assertIn(KIND_HINTS[kind], user)
                prompt = json.dumps(provider.calls[0], ensure_ascii=False)
                for truth in ALL_TRUTHS:
                    self.assertNotIn(truth, prompt)

    def test_mock_failure_falls_back_to_rules(self):
        from providers import RateLimitError
        provider = MockProvider(error=RateLimitError("額度用完"))
        _, after, status = senior_quick(fresh_state(), "price", provider)
        self.assertIn("額度用完", status)
        self.assertIn("行情", senior_reply(after))

    def test_build_messages_without_kind_unchanged(self):
        user = build_messages(fresh_state(), "押金要注意什麼？")[-1]["content"]
        for hint in KIND_HINTS.values():
            self.assertNotIn(hint, user)


class QuickWebTest(unittest.TestCase, LeakCheck):
    def test_quick_api_and_options(self):
        client = make_client()
        data = client.get("/api/game/state").json()
        self.assertEqual([o["id"] for o in data["senior_quick"]], ["what_else", "price"])
        res = client.post("/api/senior/quick", json={"kind": "share"})
        self.assertEqual(res.status_code, 200)
        self.assert_clean(self, res)
        self.assertTrue(res.json()["senior"][0]["text"].startswith(SHARE_MARK))
        self.assertEqual(len(res.json()["chat"]), 1)                      # 房東那邊沒有多訊息
        client.post("/api/game/message", json={"text": "押金會退嗎？"})
        for kind in ["reasonable", "what_else", "price"]:
            res = client.post("/api/senior/quick", json={"kind": kind})
            self.assertEqual(res.status_code, 200, kind)
            self.assert_clean(self, res)

    def test_quick_api_rejects(self):
        client = make_client()
        client.get("/api/game/state")
        self.assertNotEqual(client.post("/api/senior/quick", json={"kind": "spoil"}).status_code, 200)
        self.assertNotEqual(client.post("/api/senior/quick", json={"kind": "observed"}).status_code, 200)

    def test_observed_during_viewing(self):
        client = make_client()
        client.get("/api/game/state")
        client.post("/api/game/schedule")
        client.post("/api/game/slot", json={"index": 0})
        data = client.post("/api/game/observe", json={"action": "check_walls"}).json()
        self.assertIn("observed", [o["id"] for o in data["senior_quick"]])
        res = client.post("/api/senior/quick", json={"kind": "observed"})
        self.assertEqual(res.status_code, 200)
        self.assert_clean(self, res)
        self.assertEqual(res.json()["viewing"]["time_left"], data["viewing"]["time_left"])   # 不花看屋時間


if __name__ == "__main__":
    unittest.main()
