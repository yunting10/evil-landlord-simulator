"""V0.6 階段 3：現場看屋的遊戲邏輯（viewing.py＋engine 流程）。離線，不呼叫任何模型。"""
import json
import unittest
from itertools import product

import viewing
from engine import (ACCEPT_DEFAULT, MSG_ACTION_DONE, MSG_BAD_ACTION, MSG_BAD_SLOT, MSG_DECIDING, MSG_FINISHED,
                    MSG_NOT_DECIDING, MSG_NOT_LISTING, MSG_NOT_SCHEDULING, MSG_NOT_VIEWING, OBSERVE_PREFIX,
                    accept, choose_slot, decline, end_viewing, fresh_state, new_game, observe, senior_help,
                    start_scheduling, submit)
from llm_landlord import build_messages as landlord_messages
from llm_senior import build_messages as senior_messages
from providers.base import ProviderError
from providers.mock import MockProvider
from scenario import CLASSIC, RISK_VARIANTS

ALL_TRUTHS = [v["truth"] for variants in RISK_VARIANTS.values() for v in variants]
ALL_CLUE_TEXTS = {c["text"] for entries in viewing.CLUES.values() for _, _, clues in entries for c in clues}
ALL_SLOTS = [{"kind": kind, "day": "週三", "time": "傍晚 6:30", "weather": weather}
             for kind, weather in product(viewing.SLOT_KINDS, ("sunny", "rain"))]
SEEDS = range(60)


def viewing_state(scenario=None, slot=0, seed=None):
    """直接進到現場看屋。"""
    state = new_game(seed) if seed is not None else fresh_state(scenario)
    state = start_scheduling(state)[1]
    return choose_slot(state, slot)[1]


def classic(**risks):
    return {**CLASSIC, "risks": {**CLASSIC["risks"], **risks}}


def last(state):
    return state["messages"][-1]["content"]


# 看屋時不出現明顯危險的情況（使用者要求，2026-12-08）：這些字不可以出現在任何觀察文字
DANGER_WORDS = ["瓦斯味", "漏瓦斯", "漏電", "火花", "冒煙", "焦黑", "燒焦", "一氧化碳"]


class ClueDataTest(unittest.TestCase):
    def test_no_obviously_dangerous_observation(self):
        texts = [c["text"] for entries in viewing.CLUES.values() for _, _, clues in entries for c in clues]
        texts += list(viewing.NEUTRAL.values()) + [text for _, _, text in viewing.AMBIENT_EVENTS]
        for text in texts:
            for word in DANGER_WORDS:
                self.assertNotIn(word, text)

    def test_actions_table(self):
        self.assertTrue(12 <= len(viewing.ACTIONS) <= 24)   # 計畫初版 12～14 個；2026-12-08 使用者要求增加可互動的東西；2026-12-09 加浴室通風、窗戶、洗衣機、機車格
        for spec in viewing.ACTIONS.values():
            self.assertIn(spec["minutes"], (1, 2, 3))
        self.assertEqual(set(viewing.NEUTRAL) | {"check_fire"}, set(viewing.ACTIONS))

    def test_every_variant_has_exactly_one_entry(self):
        for key, variants in RISK_VARIANTS.items():
            for variant in variants:
                with self.subTest(truth=variant["truth"]):
                    hits = [f for f, _, _ in viewing.CLUES[key] if f in variant["truth"]]
                    self.assertEqual(len(hits), 1)
            self.assertEqual(len(viewing.CLUES[key]), len(variants), key)

    def test_clue_fields(self):
        for key, entries in viewing.CLUES.items():
            for fragment, excuse, clues in entries:
                variant = next(v for v in RISK_VARIANTS[key] if fragment in v["truth"])
                with self.subTest(key=key, fragment=fragment):
                    self.assertTrue(clues)
                    for clue in clues:
                        self.assertIn(clue["action"], viewing.ACTIONS)
                        self.assertNotEqual(clue["action"], "check_fire")
                        self.assertTrue(set(clue["when"]) <= viewing.WHEN_TOKENS)
                        if clue["herring"]:
                            self.assertFalse(clue["key"])
                            self.assertTrue(clue["note"])
                    self.assertTrue(any(c["key"] for c in clues), "每個版本都要有可確認的觀察")
                    if variant["kind"] == "risk":
                        self.assertTrue(excuse, "有問題的版本要有房東解釋")
                        self.assertFalse(any(c["herring"] for c in clues))
                    else:
                        self.assertEqual(excuse, "")

    def test_clue_texts_are_not_truths(self):
        for text in ALL_CLUE_TEXTS:
            self.assertNotIn(text, ALL_TRUTHS)

    def test_every_problem_visible_somewhere(self):
        """每一個有問題的版本，至少有一個時段＋動作看得到 key 線索。"""
        for key, entries in viewing.CLUES.items():
            for fragment, _, clues in entries:
                with self.subTest(key=key, fragment=fragment):
                    self.assertTrue(any(c["key"] and viewing.slot_matches(c["when"], s)
                                        for c in clues for s in ALL_SLOTS))

    def test_some_red_herrings_exist(self):
        herrings = [c for entries in viewing.CLUES.values() for _, _, clues in entries for c in clues if c["herring"]]
        self.assertGreaterEqual(len(herrings), 3)


class SlotTest(unittest.TestCase):
    def test_classic_slots(self):
        state = start_scheduling(fresh_state())[1]
        self.assertEqual(state["phase"], "scheduling")
        offer = last(state)
        for label in ["週三傍晚 6:30（晴）", "週六早上 9:00（晴）", "週四下午 3:00（預報有雨）"]:
            self.assertIn(label, offer)

    def test_same_seed_same_slots_and_clues(self):
        for seed in range(10):
            a, b = viewing_state(seed=seed), viewing_state(seed=seed)
            self.assertEqual(a["scenario"], b["scenario"])
            for action in viewing.ACTIONS:
                self.assertEqual(observe(a, action)[1]["notebook"], observe(b, action)[1]["notebook"])

    def test_seeds_differ(self):
        slots = {json.dumps(new_game(seed)["scenario"]["slots"], ensure_ascii=False) for seed in SEEDS}
        self.assertGreater(len(slots), 30)

    def test_three_distinct_slot_kinds(self):
        for seed in SEEDS:
            slots = new_game(seed)["scenario"]["slots"]
            self.assertEqual(len(slots), 3)
            self.assertEqual(len({s["kind"] for s in slots}), 3)

    def test_some_slot_reveals_a_problem(self):
        """3 個時段至少一個能看出這一局的某個問題；有「只有某些時段看得到」的問題時，至少一個時段看得到它。"""
        for seed in SEEDS:
            scenario = new_game(seed)["scenario"]
            with self.subTest(seed=seed):
                self.assertTrue(any(viewing.reveals_any_problem(scenario, s) for s in scenario["slots"]))
                avoid = viewing.PERSONA_AVOID.get(scenario["persona"], [])   # 房東不帶看的時段不算
                offered = [s for s in ALL_SLOTS if s["kind"] not in avoid]
                if any(viewing.reveals_time_problem(scenario, s) for s in offered):
                    self.assertTrue(any(viewing.reveals_time_problem(scenario, s) for s in scenario["slots"]))

    def test_busy_landlord_has_no_weekday_day(self):
        found = 0
        for seed in range(200):
            state = new_game(seed)
            if state["scenario"]["persona"] == "busy":
                found += 1
                self.assertNotIn("weekday_day", [s["kind"] for s in state["scenario"]["slots"]])
                self.assertIn("平日白天我要上班沒空", viewing.slot_offer_text(state))
        self.assertGreater(found, 0)

    def test_scenario_without_slots_gets_fixed_slots(self):
        scenario = {**CLASSIC}
        scenario.pop("slots")
        a, b = fresh_state(scenario), fresh_state(scenario)
        self.assertEqual(len(a["scenario"]["slots"]), 3)
        self.assertEqual(a["scenario"]["slots"], b["scenario"]["slots"])


class FlowTest(unittest.TestCase):
    def test_skip_messages_and_go_viewing(self):
        state = fresh_state()
        self.assertEqual(state["phase"], "listing")
        _, state, status = start_scheduling(state)
        _, state, status = choose_slot(state, 0)
        self.assertEqual(state["phase"], "viewing")
        self.assertEqual(state["time_left"], 20)
        self.assertEqual(state["slot"]["kind"], "weekday_evening")
        self.assertIn("20 分鐘", status)

    def test_phase_errors(self):
        state = fresh_state()
        self.assertEqual(observe(state, "listen")[2], MSG_NOT_VIEWING)
        self.assertEqual(choose_slot(state, 0)[2], MSG_NOT_SCHEDULING)
        self.assertEqual(end_viewing(state)[2], MSG_NOT_VIEWING)
        self.assertEqual(accept(state)[2], MSG_NOT_DECIDING)
        scheduling = start_scheduling(state)[1]
        self.assertEqual(start_scheduling(scheduling)[2], MSG_NOT_LISTING)
        for bad in [-1, 3, "0", None, True]:
            self.assertEqual(choose_slot(scheduling, bad)[2], MSG_BAD_SLOT)
        state = viewing_state()
        self.assertEqual(observe(state, "fly_away")[2], MSG_BAD_ACTION)
        self.assertEqual(accept(state)[2], MSG_NOT_DECIDING)

    def test_talk_costs_time_only_while_viewing(self):
        state = submit("電費怎麼算", fresh_state())[1]
        self.assertEqual(state["time_left"], 20)
        state = start_scheduling(state)[1]
        state = submit("可以晚一點嗎", state)[1]
        self.assertEqual(state["time_left"], 20)
        state = choose_slot(state, 0)[1]
        state = submit("電費怎麼算", state)[1]
        self.assertEqual(state["time_left"], 19.5)
        state = end_viewing(state)[1]
        self.assertEqual(state["phase"], "deciding")
        state = submit("押金會退嗎", state)[1]
        self.assertEqual(state["time_left"], 19.5)

    def test_rejected_message_costs_no_time(self):
        state = viewing_state()
        self.assertEqual(submit("", state)[1]["time_left"], 20)
        self.assertEqual(submit("字" * 301, state)[1]["time_left"], 20)

    def test_actions_cost_minutes_once(self):
        state = viewing_state()
        _, state, status = observe(state, "walk_around")
        self.assertEqual(state["time_left"], 18)
        self.assertIn("18", status)
        self.assertEqual(observe(state, "walk_around")[2], MSG_ACTION_DONE)
        _, state, _ = observe(state, "listen")
        self.assertEqual(state["time_left"], 17)
        self.assertEqual(state["done_actions"], ["walk_around", "listen"])

    def test_not_enough_time(self):
        state = viewing_state()
        for action in ["walk_around", "check_walls", "test_ac", "hot_water", "read_contract", "electric_bill",
                       "knock_wall", "listen", "check_drain", "check_meter", "check_hallway",
                       "check_fire", "open_wardrobe", "check_bed", "test_signal", "check_water", "check_vent"]:
            state = observe(state, action)[1]
        self.assertEqual(state["time_left"], 2)
        state = submit("請問這邊安全嗎", state)[1]
        state = submit("冷氣幾年了", state)[1]
        self.assertEqual(state["time_left"], 1)
        _, same, status = observe(state, "check_trash")
        self.assertEqual(same["time_left"], 0)          # 1 分鐘的動作剛好做得完
        self.assertEqual(same["phase"], "deciding")       # 時間用完自動進入決定
        self.assertEqual(status, MSG_DECIDING)

    def test_not_enough_time_message(self):
        state = viewing_state()
        state["time_left"] = 1
        _, same, status = observe(state, "walk_around")
        self.assertIn("需要 2 分鐘，只剩 1 分鐘", status)
        self.assertEqual(same["time_left"], 1)
        self.assertNotIn("walk_around", same["done_actions"])

    def test_talk_until_time_runs_out(self):
        state = viewing_state()
        state["time_left"] = 0.5
        _, state, status, _ = submit("這邊安全嗎", state)
        self.assertEqual(state["phase"], "deciding")
        self.assertEqual(status, MSG_DECIDING)
        self.assertIn("我等一下還有事", last(state))

    def test_cannot_do_every_action(self):
        """動作合計比看屋時間多，一定要取捨；時間用完就進入決定。"""
        self.assertGreater(sum(spec["minutes"] for spec in viewing.ACTIONS.values()), viewing.TOTAL_MINUTES)
        state = viewing_state()
        for action in viewing.ACTIONS:
            if state["phase"] == "viewing" and viewing.action_status(state, action)[0]:
                state = observe(state, action)[1]
        self.assertEqual(state["phase"], "deciding")
        self.assertLess(len(state["done_actions"]), len(viewing.ACTIONS))

    def test_accept_settles(self):
        state = end_viewing(viewing_state())[1]
        _, state, _ = accept(state)
        self.assertTrue(state["finished"])
        self.assertEqual(state["phase"], "settled")
        self.assertEqual(state["decision"], "accept")
        self.assertTrue(any(m["content"] == ACCEPT_DEFAULT for m in state["messages"]))
        self.assertEqual(observe(state, "listen")[2], MSG_FINISHED)

    def test_decline_during_viewing(self):
        state = observe(viewing_state(), "listen")[1]
        _, state, _ = decline(state)
        self.assertTrue(state["finished"])
        self.assertEqual(state["phase"], "settled")

    def test_old_flow_without_viewing_still_settles(self):
        """訊息階段直接婉拒（不看屋）仍可以結算。"""
        _, state, _ = decline(submit("電費怎麼算", fresh_state())[1])
        self.assertTrue(state["finished"])


class ClueTimingTest(unittest.TestCase):
    """經典情境：平日傍晚（晴）、早上（晴）、平日白天（下雨）。"""

    def notebook(self, slot, action, scenario=None):
        return observe(viewing_state(scenario, slot), action)[1]["notebook"][-1]["text"]

    def test_singing_neighbor_only_on_weekday_evening(self):
        self.assertIn("吉他聲", self.notebook(0, "listen"))
        self.assertNotIn("吉他聲", self.notebook(1, "listen"))
        self.assertNotIn("吉他聲", self.notebook(2, "listen"))

    def test_window_leak_depends_on_rain(self):
        self.assertIn("起泡", self.notebook(0, "check_walls"))
        rainy = self.notebook(2, "check_walls")
        self.assertIn("新的水痕", rainy)
        self.assertNotIn("起泡", rainy)

    def test_breakfast_shop_only_morning(self):
        index = next(i for i, v in enumerate(RISK_VARIANTS["surroundings"]) if "早餐店" in v["truth"])
        scenario = classic(surroundings=index)
        self.assertIn("油煙", self.notebook(1, "listen", scenario))
        self.assertNotIn("油煙", self.notebook(0, "listen", scenario))
        self.assertIn("蟑螂", self.notebook(0, "check_drain", scenario))   # 排水孔任何時段都看得到

    def test_several_clues_merge_in_fixed_order(self):
        """「安靜待一分鐘」在平日晚上同時聽到平交道與隔壁唱歌，依固定順序合併。"""
        text = self.notebook(0, "listen")
        self.assertIn("平交道", text)
        self.assertIn("吉他聲", text)
        self.assertLess(text.index("平交道"), text.index("吉他聲"))

    def test_contract_described_before_its_clauses(self):
        """看合約：先講合約本身，再講押金條款（2026-12-08 試玩：原本順序讀起來不順）。"""
        text = self.notebook(0, "read_contract")
        self.assertLess(text.index("一頁摘要"), text.index("押金那條"))

    def test_neutral_text_when_nothing(self):
        ok = {key: next(i for i, v in enumerate(RISK_VARIANTS[key]) if v["kind"] == "ok") for key in RISK_VARIANTS}
        self.assertEqual(self.notebook(0, "check_trash", {**CLASSIC, "risks": {**ok, "surroundings": 0}}),
                         viewing.NEUTRAL["check_trash"])

    def test_ok_versions_also_describe_something(self):
        """沒問題的版本也有正常描述，玩家不能靠「有沒有字」判斷。"""
        ok = {key: next(i for i, v in enumerate(RISK_VARIANTS[key]) if v["kind"] == "ok") for key in RISK_VARIANTS}
        self.assertIn("水泥", self.notebook(0, "knock_wall", {**CLASSIC, "risks": ok}))

    def test_fire_action_uses_building_detail(self):
        self.assertIn("滅火器", self.notebook(0, "check_fire"))


class ReactionAndNotebookTest(unittest.TestCase):
    def test_landlord_explains_key_problem(self):
        state = observe(viewing_state(), "walk_around")[1]
        self.assertTrue(state["messages"][-2]["content"].startswith(OBSERVE_PREFIX))
        self.assertIn("住久了就習慣", last(state))
        self.assertTrue(state["seen_keys"]["surroundings"])

    def test_no_landlord_reply_for_neutral_or_ok(self):
        state = observe(viewing_state(), "check_trash")[1]
        self.assertTrue(last(state).startswith(OBSERVE_PREFIX))
        self.assertEqual(state["seen_keys"], {})

    def test_herring_recorded_not_key(self):
        ok_leak = next(i for i, v in enumerate(RISK_VARIANTS["leak"]) if v["kind"] == "ok")
        state = observe(viewing_state(classic(leak=ok_leak)), "check_drain")[1]
        self.assertEqual(len(state["seen_herrings"]), 1)
        self.assertEqual(state["seen_herrings"][0]["risk"], "leak")
        self.assertNotIn("leak", state["seen_keys"])

    def test_llm_reaction_uses_observation(self):
        provider = MockProvider(responses=["那個平交道喔，久了就習慣啦。"])
        state = viewing_state()
        _, state, status = observe(state, "walk_around", provider)
        self.assertIn("久了就習慣啦", last(state))
        self.assertEqual(state["last_observation"], "")
        self.assertNotIn("改用", status)   # 出錯時狀態列會寫「…改用規則／預設…」

    def test_llm_turn_note_has_observation(self):
        state = observe(viewing_state(), "walk_around")[1]
        state["last_observation"] = state["notebook"][-1]["text"]
        system = landlord_messages(state)[0]["content"]
        self.assertIn("租客剛剛在現場親眼看到", system)
        self.assertIn("不可以否認", system)

    def test_llm_history_includes_observation_as_tenant(self):
        state = observe(viewing_state(), "walk_around")[1]
        history = landlord_messages(state)[1:]
        self.assertTrue(any(m["role"] == "user" and "我在現場看了" in m["content"] for m in history))

    def test_llm_failure_falls_back_to_excuse(self):
        provider = MockProvider(error=ProviderError("測試錯誤"))
        _, state, status = observe(viewing_state(), "walk_around", provider)
        self.assertIn("住久了就習慣", last(state))
        self.assertIn("｜測試錯誤", status)

    def test_llm_not_called_without_problem(self):
        provider = MockProvider(error=ProviderError("不該呼叫"))
        _, state, status = observe(viewing_state(), "check_trash", provider)
        self.assertNotIn("改用", status)   # 出錯時狀態列會寫「…改用規則／預設…」

    def test_senior_sees_notebook_but_no_truth(self):
        state = observe(viewing_state(), "listen")[1]
        user = senior_messages(state)[1]["content"]
        self.assertIn("吉他聲", user)
        whole = json.dumps(senior_messages(state), ensure_ascii=False)
        for truth in ALL_TRUTHS:
            self.assertNotIn(truth, whole)

    def test_senior_does_not_cost_time(self):
        state = viewing_state()
        _, state, _ = senior_help(state, "這間怎麼樣")
        self.assertEqual(state["time_left"], 20)


class PublicViewTest(unittest.TestCase):
    def test_public_view_fields(self):
        state = start_scheduling(fresh_state())[1]
        view = viewing.public_view(state)
        self.assertEqual(view["phase"], "scheduling")
        self.assertEqual(len(view["slots"]), 3)
        self.assertEqual(view["actions"], [])
        view = viewing.public_view(choose_slot(state, 1)[1])
        self.assertEqual(view["phase"], "viewing")
        self.assertEqual(view["slot"], "週六早上 9:00（晴）")
        self.assertEqual(len(view["actions"]), len(viewing.actions_of(CLASSIC["building"])))   # 老公寓沒有廚房
        self.assertEqual(set(view["actions"][0]), {"id", "area", "label", "minutes", "done", "available", "reason"})

    def test_action_availability(self):
        state = viewing_state()
        state["time_left"] = 1.5
        actions = {a["id"]: a for a in viewing.public_view(state)["actions"]}
        self.assertFalse(actions["walk_around"]["available"])          # 下樓繞一圈要 2 分鐘
        self.assertIn("時間不夠", actions["walk_around"]["reason"])
        self.assertTrue(actions["listen"]["available"])
        self.assertFalse(actions["check_parking"]["available"])        # 還沒下樓，看不到機車格
        self.assertEqual(actions["check_parking"]["reason"], "要先下樓繞一圈")
        state = observe(viewing_state(), "walk_around")[1]
        actions = {a["id"]: a for a in viewing.public_view(state)["actions"]}
        self.assertTrue(actions["walk_around"]["done"])
        self.assertEqual(actions["walk_around"]["reason"], "已看")
        self.assertTrue(actions["check_parking"]["available"])

    def test_public_view_only_has_seen_text(self):
        """所有 seed、各時段：公開資訊只有已看到的觀察結果，不含真相、沒觸發的線索或房東解釋。"""
        excuses = {e for entries in viewing.CLUES.values() for _, e, _ in entries if e}
        for seed in range(30):
            for slot in range(3):
                state = viewing_state(seed=seed, slot=slot)
                done = ["listen", "walk_around", "check_hallway"][: 1 + (seed % 3)]
                for action in done:
                    state = observe(state, action)[1]
                view = json.dumps(viewing.public_view(state), ensure_ascii=False)
                seen = " ".join(note["text"] for note in state["notebook"])
                with self.subTest(seed=seed, slot=slot):
                    for truth in ALL_TRUTHS:
                        self.assertNotIn(truth, view)
                    for text in ALL_CLUE_TEXTS:
                        if text not in seen:
                            self.assertNotIn(text, view)
                    for excuse in excuses:
                        self.assertNotIn(excuse, view)
                    self.assertNotIn("kind", view)
                    self.assertNotIn("weather", view)


if __name__ == "__main__":
    unittest.main()


class ViewingHoursTest(unittest.TestCase):
    """看屋時間都在 9:00～19:00（2026-12-09 使用者決定）。"""

    @staticmethod
    def hour(text):
        import re
        h, m = map(int, re.search(r"(\d+):(\d+)", text).groups())
        if text.startswith(("下午", "傍晚", "晚上")) and h < 12:
            h += 12
        return h + m / 60

    def test_all_slot_times_between_9_and_19(self):
        times = [t for spec in viewing.SLOT_KINDS.values() for t in spec["times"]]
        times += [s["time"] for s in CLASSIC["slots"]]
        from scenario import DEMO
        times += [s["time"] for s in DEMO["slots"]]
        for t in times:
            with self.subTest(time=t):
                self.assertTrue(9 <= self.hour(t) <= 19)
