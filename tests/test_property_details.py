"""房屋日常資料離線測試：以使用者實際問過的問題為案例。"""
import unittest

from engine import (LANDLORD_PREFIX, REPLY_ACCEPT, REPLY_UNKNOWN, found_topics, fresh_state,
                    risk_info, submit)
from property_details import DETAILS, detail_answer, detect_details
from scenario import BUILDINGS, CLASSIC, PERSONAS, RISK_VARIANTS


def classic(key):
    return risk_info(fresh_state(), key)


def reply_to(text, state=None):
    state = submit(text, state or fresh_state())[1]
    return state["messages"][-1]["content"][len(LANDLORD_PREFIX):], state


class TestDetectDetails(unittest.TestCase):
    # 2026-12-03 實測對話中出現的問題
    CASES = {
        "subsidy": ["可以租補嗎", "可以申請租屋補助嗎", "可以遷戶籍嗎"],
        "building": ["有電梯嗎", "是頂樓加蓋或是國宅出租嗎", "在幾樓"],
        "neighbors": ["這裡的住戶群體是?", "房客都是學生嗎"],
        "laundry": ["洗衣機要付費嗎", "晾衣服是公共空間嗎", "有烘衣機嗎"],
        "water": ["有飲水機嗎", "水壓夠嗎", "水費怎麼算"],
        "trash": ["要自行追垃圾車嗎", "垃圾怎麼丟"],
        "parking": ["有停車格嗎", "機車停哪裡"],
        "landlord": ["你是屋主還是房仲", "怎麼聯絡你"],
        "security": ["房門可以換鎖嗎", "有監視器嗎"],
        "internet": ["有提供網路嗎", "WiFi 穩定嗎"],
        "smoking": ["有禁菸嗎", "可以抽菸嗎"],
        "pests": ["有蚊蟲嗎", "會有螞蟻嗎"],
        "pets": ["可以養貓嗎"],
        "cooking": ["可以煮飯嗎", "房間可以用電鍋嗎"],
        "guests": ["朋友可以來過夜嗎"],
        "furniture": ["有附哪些家具", "有冰箱嗎"],
        "discount": ["可以算便宜一點嗎"],
        "move_in": ["什麼時候可以入住"],
        "bathroom": ["浴室有對外窗嗎", "有抽風嗎", "共用浴室有人打掃嗎", "廁所是共用的嗎"],
    }
    # 2026-12-03 第二次實測：消防設備沒有資料，模型自己編
    CASES["fire"] = ["有消防設備嗎", "有火災警報器嗎"]
    # 2026-12-04 第三次實測：逃生通道答成鑰匙、頂加說合法、簽約前要先付押金
    CASES["fire"] += ["消防設備和通道", "逃生要走哪裡"]
    CASES["building"] += ["頂樓加蓋合法嗎", "這是違建嗎", "有使用執照嗎"]
    CASES["hold"] = ["需要付訂金嗎", "可以先幫我保留嗎", "押金什麼時候付"]
    # 2026-12-04 第四次實測：房東說熱水器「哪裡安的我沒特別記」
    CASES["heater"] = ["熱水器是什麼類型 安裝在室內還是室外", "熱水器裝在哪", "瓦斯費怎麼算"]

    def test_escape_route_is_not_door_keys(self):
        self.assertEqual(detect_details("消防設備和通道"), ["fire"])

    def test_bathroom_window_is_not_room_window(self):
        self.assertEqual(detect_details("浴室有對外窗嗎"), ["bathroom"])
        self.assertEqual(detect_details("房間有對外窗嗎"), ["room"])

    def test_cases(self):
        for key, texts in self.CASES.items():
            for text in texts:
                with self.subTest(text=text):
                    self.assertIn(key, detect_details(text))

    def test_unrelated(self):
        self.assertEqual(detect_details("今天天氣不錯"), [])

    def test_every_detail_has_fields(self):
        for key, item in DETAILS.items():
            with self.subTest(key=key):
                self.assertTrue(item["name"] and item["answer"] and item["keywords"])
                self.assertEqual(item["keywords"], [w.lower() for w in item["keywords"]])


class TestRuleReplies(unittest.TestCase):
    def test_washer_fee_is_answered_directly(self):
        reply, state = reply_to("洗衣機要付費嗎")
        self.assertEqual(reply, DETAILS["laundry"]["answer"])
        self.assertIn("20 元", reply)
        self.assertNotIn("確認", reply)
        self.assertEqual(found_topics(state), [])   # 日常資料不計分
        self.assertEqual(state["questions"], 1)

    def test_fire_safety_is_not_repair_question(self):
        reply, state = reply_to("有消防設備嗎")
        self.assertEqual(found_topics(state), [])
        self.assertIn("滅火器", reply)

    def test_heater_location_answered_with_risk(self):
        """問到熱水器算修繕風險，但裝在哪、什麼種類房東一定會講。"""
        reply, state = reply_to("熱水器是什麼類型 安裝在室內還是室外")
        self.assertTrue(reply.startswith(classic("repair")["reply"]))
        self.assertIn(DETAILS["heater"]["answer"], reply)
        self.assertEqual(found_topics(state), ["repair"])

    def test_old_gas_heater_variant_overrides_location(self):
        state = fresh_state({**CLASSIC, "risks": {**CLASSIC["risks"], "repair": 1}})
        answer = detail_answer(state, "heater")
        self.assertIn("室內陽台", answer)
        self.assertNotIn("十幾年", answer)      # 老舊是要追問才承認的缺點
        self.assertNotIn("通風", answer)

    def test_smoking_is_not_allowed(self):
        reply, _ = reply_to("有禁菸嗎")
        self.assertIn("禁菸", reply)

    def test_risk_takes_priority_over_detail(self):
        reply, state = reply_to("洗衣機壞了誰修")
        self.assertEqual(reply, classic("repair")["reply"])
        self.assertEqual(state["last_details"], ["laundry"])

    def test_detail_before_decision(self):
        reply, _ = reply_to("我要租，什麼時候可以入住")
        self.assertEqual(reply, DETAILS["move_in"]["answer"])
        self.assertNotEqual(reply, REPLY_ACCEPT)

    def test_at_most_two_details(self):
        reply, _ = reply_to("有電梯、停車位、網路嗎")
        self.assertEqual(reply, DETAILS["building"]["answer"] + DETAILS["internet"]["answer"])

    def test_unknown_still_falls_back(self):
        reply, _ = reply_to("你喜歡什麼顏色")
        self.assertEqual(reply, REPLY_UNKNOWN)


class TestConsistencyWithTruths(unittest.TestCase):
    """日常資料不可和固定事實矛盾。"""

    def test_no_contradictions(self):
        """日常資料（各建物版本）不可提到會隨風險版本改變的細節。"""
        answers = [item["answer"] for item in DETAILS.values()]
        for source in list(BUILDINGS.values()) + list(PERSONAS.values()):
            answers += list(source["details"].values())
        joined = "".join(answers)
        # 「押金」只准出現在「押金簽約當天付」，不可提金額、退不退、收據（這些隨風險版本改變）
        for phrase in ["押金兩", "押金一", "押金三", "押金不退", "押金會退", "退押金", "收據", "分電表",
                       "漏水", "隔音", "木板", "水泥", "一度", "冷氣是", "換新", "十幾年", "老舊",
                       "室內陽台",
                       "可以抽菸", "合約"]:
            self.assertNotIn(phrase, joined)

    def test_subsidy_answer_differs_by_landlord(self):
        """租補的回答依房東個性不同（不是每個房東都要加 500）；頂加不能申請，房東個性改不了。"""
        answers = {detail_answer(fresh_state({**CLASSIC, "persona": p}), "subsidy") for p in PERSONAS}
        self.assertEqual(len(answers), len(PERSONAS))
        self.assertEqual(sum("加 500" in a for a in answers), 1)
        for persona in PERSONAS:
            state = fresh_state({**CLASSIC, "persona": persona, "building": "rooftop"})
            self.assertEqual(detail_answer(state, "subsidy"), BUILDINGS["rooftop"]["details"]["subsidy"])

    def test_building_overrides(self):
        for name, building in BUILDINGS.items():
            state = fresh_state({**CLASSIC, "building": name})
            for key in DETAILS:
                expected = building["details"].get(key, DETAILS[key]["answer"])
                self.assertEqual(detail_answer(state, key), expected)
            for key in building["details"]:
                self.assertIn(key, DETAILS)   # 覆寫的 key 必須存在

    def test_persona_overrides_take_priority(self):
        for name, persona in PERSONAS.items():
            for key in persona["details"]:
                self.assertIn(key, DETAILS)
        state = fresh_state({**CLASSIC, "persona": "sublandlord"})
        self.assertIn("二房東", detail_answer(state, "landlord"))
        self.assertIn("屋主", detail_answer(fresh_state(), "landlord"))

    def test_every_building_states_bathroom_window(self):
        """每種建物的浴室都要寫明有沒有窗戶、有沒有抽風機（避免房東前後矛盾）。"""
        for name in BUILDINGS:
            answer = detail_answer(fresh_state({**CLASSIC, "building": name}), "bathroom")
            with self.subTest(building=name):
                self.assertIn("窗", answer)
                self.assertIn("抽風機", answer)

    def test_every_building_states_escape_route(self):
        for name in BUILDINGS:
            answer = detail_answer(fresh_state({**CLASSIC, "building": name}), "fire")
            with self.subTest(building=name):
                self.assertIn("滅火器", answer)
                self.assertIn("逃生", answer)

    def test_every_building_states_heater_location(self):
        for name in BUILDINGS:
            answer = detail_answer(fresh_state({**CLASSIC, "building": name}), "heater")
            with self.subTest(building=name):
                self.assertIn("熱水器是", answer)
                self.assertIn("裝在", answer)

    def test_rooftop_is_not_called_legal(self):
        answer = detail_answer(fresh_state({**CLASSIC, "building": "rooftop"}), "building")
        self.assertIn("違建", answer)
        self.assertNotIn("合法", answer)

    def test_deposit_is_paid_at_signing(self):
        """訂金先付保留，押金簽約當天才付（不在簽約前付押金）。"""
        self.assertIn("簽約當天", DETAILS["hold"]["answer"])
        self.assertIn("訂金", DETAILS["hold"]["answer"])

    def test_details_do_not_mention_room_kind_mismatch(self):
        """套房要有自己的衛浴；雅房是共用衛浴。"""
        for name, building in BUILDINGS.items():
            answer = detail_answer(fresh_state({**CLASSIC, "building": name}), "bathroom")
            with self.subTest(building=name):
                if building["kind"] == "套房":
                    self.assertIn("自己的衛浴", answer)
                else:
                    self.assertIn("共用", answer)

    def test_elevator_building_trash_reply(self):
        state = fresh_state({**CLASSIC, "building": "elevator"})
        reply, _ = reply_to("要自己追垃圾車嗎", state)
        self.assertIn("地下室", reply)


if __name__ == "__main__":
    unittest.main()
