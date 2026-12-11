"""V0.6 階段 2：風險擴充為 8 類（房屋隔音、周邊環境、鄰居與同住房客）的離線測試。"""
import random
import unittest

from engine import RISKS, detect_topics, fresh_state, senior_help, submit
from property_details import detail_answer
from scenario import BUILDINGS, CLASSIC, RISK_VARIANTS, allowed_variants, random_scenario

EIGHT = ["electricity", "leak", "noise", "surroundings", "neighbors", "deposit", "contract", "repair"]
NEW = ["surroundings", "neighbors"]


def state_with(building="old_apartment", **risks):
    return fresh_state({**CLASSIC, "building": building, "risks": {**CLASSIC["risks"], **risks}})


def variant_index(key, word):
    """依真相裡的關鍵字找版本 index（避免測試寫死順序）。"""
    matches = [i for i, v in enumerate(RISK_VARIANTS[key]) if word in v["truth"]]
    assert len(matches) == 1, (key, word, matches)
    return matches[0]


class CategoryTest(unittest.TestCase):
    def test_eight_categories_in_order(self):
        self.assertEqual(list(RISKS), EIGHT)
        self.assertEqual(list(RISK_VARIANTS), EIGHT)
        self.assertEqual(RISKS["noise"]["name"], "房屋隔音")
        self.assertEqual(RISKS["surroundings"]["name"], "周邊環境")
        self.assertEqual(RISKS["neighbors"]["name"], "鄰居與同住房客")

    def test_new_categories_have_enough_variants(self):
        """周邊環境至少 5 個有問題＋1 個沒問題；鄰居至少 4＋1。"""
        for key, risky_min in [("surroundings", 5), ("neighbors", 4)]:
            kinds = [v["kind"] for v in RISK_VARIANTS[key]]
            self.assertGreaterEqual(kinds.count("risk"), risky_min, key)
            self.assertGreaterEqual(kinds.count("ok"), 1, key)

    def test_variant_fields(self):
        for key in NEW + ["noise"]:
            for v in RISK_VARIANTS[key]:
                with self.subTest(key=key, truth=v["truth"]):
                    for field in ["truth", "reply", "followup"]:
                        self.assertTrue(v[field].strip())
                    self.assertNotEqual(v["reply"], v["followup"])

    def test_noise_is_only_about_the_house(self):
        """房屋隔音的真相不再提到馬路、熱炒店這類外部聲音。"""
        for v in RISK_VARIANTS["noise"]:
            for word in ["馬路", "熱炒", "巷口", "平交道"]:
                self.assertNotIn(word, v["truth"])

    def test_senior_lines_have_no_truth_words(self):
        for key in NEW + ["noise"]:
            line = RISKS[key]["senior"]
            for v in RISK_VARIANTS[key]:
                for word in ["平交道", "早餐店", "熱炒", "宮廟", "工地", "吉他", "情侶", "夜班", "養一隻狗", "木板", "樓板"]:
                    if word in v["truth"]:
                        self.assertNotIn(word, line, key)


class KeywordTest(unittest.TestCase):
    def test_new_category_keywords(self):
        cases = {
            "surroundings": ["附近有平交道嗎", "樓下早餐店會很早開嗎", "附近有夜市嗎", "旁邊是不是有廟",
                             "對面在施工嗎", "會有老鼠嗎", "巷子晚上安靜嗎"],
            "neighbors": ["鄰居是什麼樣的人", "隔壁會不會很吵", "其他房客作息怎樣", "有人養狗嗎",
                          "同層住幾個人", "樓上住什麼人"],
        }
        for key, texts in cases.items():
            for text in texts:
                with self.subTest(text=text):
                    self.assertIn(key, detect_topics(text))

    def test_generic_noise_defaults_to_house(self):
        self.assertEqual(detect_topics("這間會吵嗎"), ["noise"])
        self.assertEqual(detect_topics("樓上會吵嗎"), ["noise"])     # 樓板聲音算房屋本身

    def test_one_sentence_can_cover_several(self):
        self.assertEqual(detect_topics("隔音好嗎？隔壁跟附近吵不吵？"), ["noise", "surroundings", "neighbors"])

    def test_cockroach_moved_to_surroundings(self):
        self.assertEqual(detect_topics("會有蟑螂嗎"), ["surroundings"])
        self.assertEqual(detect_topics("有蚊子嗎"), [])


class RuleReplyTest(unittest.TestCase):
    def test_reply_then_followup_for_new_categories(self):
        for key, question in [("surroundings", "附近吵嗎"), ("neighbors", "隔壁吵嗎")]:
            for index, variant in enumerate(RISK_VARIANTS[key]):
                with self.subTest(key=key, index=index):
                    if index not in allowed_variants("old_apartment", key):
                        continue
                    state = state_with(**{key: index})
                    _, state, _, _ = submit(question, state)
                    self.assertIn(variant["reply"], state["messages"][-1]["content"])
                    _, state, _, _ = submit(question, state)
                    self.assertIn(variant["followup"], state["messages"][-1]["content"])
                    self.assertEqual(state["asked"][key], 2)

    def test_neighbors_question_also_states_who_lives_here(self):
        """「其他房客是什麼人」：房東先講風險說法，再照實講住幾間、住什麼人（表面事實）。"""
        state = state_with(building="elevator")
        _, state, _, _ = submit("其他房客是什麼人", state)
        content = state["messages"][-1]["content"]
        self.assertIn(RISK_VARIANTS["neighbors"][0]["reply"], content)
        self.assertIn("學生跟一位上班族", content)

    def test_location_facts_only_when_asked(self):
        """「附近吵嗎」只談環境；「附近有超商嗎」才接著講交通與生活機能（2026-12-07 試玩：原本每句都重複）。"""
        _, state, _, _ = submit("附近吵嗎", fresh_state())
        self.assertNotIn("走路到學校", state["messages"][-1]["content"])
        _, state, _, _ = submit("附近有超商嗎", fresh_state())
        self.assertIn("便利商店", state["messages"][-1]["content"])
        self.assertEqual(state["asked"], {"surroundings": 1})

    def test_senior_rule_tip_for_new_categories(self):
        for key, question in [("surroundings", "附近吵嗎"), ("neighbors", "隔壁吵嗎")]:
            _, state, _, _ = submit(question, fresh_state())
            content = senior_help(state)[1]["messages"][-1]["content"]
            self.assertIn(RISKS[key]["senior"], content)


class BuildingCompatibilityTest(unittest.TestCase):
    def test_elevator_has_no_street_level_food_noise(self):
        allowed = allowed_variants("elevator", "surroundings")
        self.assertNotIn(variant_index("surroundings", "早餐店"), allowed)
        self.assertNotIn(variant_index("surroundings", "熱炒店"), allowed)

    def test_rooftop_has_nobody_upstairs(self):
        self.assertNotIn(variant_index("noise", "樓板"), allowed_variants("rooftop", "noise"))
        self.assertNotIn(variant_index("noise", "水泥隔間"), allowed_variants("rooftop", "noise"))
        self.assertNotIn(variant_index("neighbors", "樓上住了"), allowed_variants("rooftop", "neighbors"))

    # 家庭式整層：台水台電帳單自繳、各房分電表，電費一律沒問題（使用者決定，2026-12-09）
    ALWAYS_OK = {("family_flat", "electricity")}

    def test_every_building_can_draw_each_category(self):
        for building in BUILDINGS:
            for key in EIGHT:
                if (building, key) in self.ALWAYS_OK:
                    continue
                with self.subTest(building=building, key=key):
                    allowed = allowed_variants(building, key)
                    self.assertTrue(any(RISK_VARIANTS[key][i]["kind"] == "risk" for i in allowed))

    def test_family_flat_pays_utilities_directly(self):
        allowed = allowed_variants("family_flat", "electricity")
        self.assertEqual(len(allowed), 1)
        variant = RISK_VARIANTS["electricity"][allowed[0]]
        self.assertEqual(variant["kind"], "ok")
        self.assertIn("台電電表與台水水表", variant["truth"])
        self.assertIn("分電表", variant["truth"])

    def test_self_pay_variant_only_for_whole_flat(self):
        index = variant_index("electricity", "台電電表與台水水表")
        for building in BUILDINGS:
            if building != "family_flat":
                with self.subTest(building=building):
                    self.assertNotIn(index, allowed_variants(building, "electricity"))

    def test_random_games_respect_exclusions(self):
        rng = random.Random(7)
        for _ in range(300):
            scenario = random_scenario(rng)
            for key, index in scenario["risks"].items():
                self.assertIn(index, allowed_variants(scenario["building"], key))

    def test_pests_detail_does_not_contradict_cockroach_versions(self):
        """抽到早餐店／熱炒店時，蚊蟲日常資料不能說「很少蟲」。"""
        for word in ["早餐店", "熱炒店"]:
            index = variant_index("surroundings", word)
            for building in BUILDINGS:
                if index not in allowed_variants(building, "surroundings"):
                    continue
                answer = detail_answer(state_with(building=building, surroundings=index), "pests")
                with self.subTest(word=word, building=building):
                    self.assertNotIn("少蟲", answer)
                    self.assertNotIn("沒有蟑螂", answer)

    def test_neighbor_details_make_no_promises(self):
        """「其他房客」日常資料只講住什麼人，不保證作息正常（會和鄰居版本矛盾）。"""
        for building in BUILDINGS:
            answer = detail_answer(state_with(building=building), "neighbors")
            with self.subTest(building=building):
                for word in ["作息", "安靜", "正常"]:
                    self.assertNotIn(word, answer)


if __name__ == "__main__":
    unittest.main()
