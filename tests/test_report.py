"""V0.6 階段 5：決定評語、結構化報告、整輪回饋與報告頁 API。離線，不呼叫任何模型。"""
import json
import unittest

from fastapi.testclient import TestClient

import web
from engine import RISKS, decline, finish, fresh_state, observe, start_scheduling, choose_slot, submit, end_viewing, accept
from scenario import CLASSIC, RISK_VARIANTS
from scoring import decision_review, report_data, round_feedback

ALL_OK = {key: next(i for i, v in enumerate(RISK_VARIANTS[key]) if v["kind"] == "ok") for key in RISK_VARIANTS}
ALL_TRUTHS = [v["truth"] for variants in RISK_VARIANTS.values() for v in variants]


def play(*texts, scenario=None):
    state = fresh_state(scenario)
    for text in texts:
        state = submit(text, state)[1]
    return state


def declined(state):
    return decline(state)[1]


class DecisionReviewTest(unittest.TestCase):
    def case(self, state):
        return decision_review(state)["case"]

    def test_decline_clean(self):
        self.assertEqual(self.case(declined(fresh_state({**CLASSIC, "risks": ALL_OK}))), "decline_clean")

    def test_decline_found_is_positive(self):
        review = decision_review(declined(play("電費怎麼算", "有獨立電表嗎")))
        self.assertEqual((review["case"], review["tone"]), ("decline_found", "good"))
        self.assertIn("明智", review["text"])
        self.assertIn("沒發現", review["text"])          # 其他沒發現的類別也會提醒

    def test_decline_found_by_seeing(self):
        state = start_scheduling(fresh_state())[1]
        state = choose_slot(state, 0)[1]
        state = observe(state, "walk_around")[1]       # 經典情境：晚上看到熱炒店（周邊環境 key 線索）
        review = decision_review(declined(state))
        self.assertEqual(review["case"], "decline_found")
        self.assertIn("周邊環境", review["text"])

    def test_decline_missed(self):
        review = decision_review(declined(play("電費怎麼算")))   # 只問一次不算發現
        self.assertEqual(review["case"], "decline_missed")
        self.assertIn("下次可以試試", review["text"])

    def test_accept_clean(self):
        state = play("我要租", scenario={**CLASSIC, "risks": ALL_OK})
        self.assertEqual(self.case(state), "accept_clean")

    def test_accept_aware(self):
        review = decision_review(play("電費怎麼算", "有獨立電表嗎", "我要租"))
        self.assertEqual(review["case"], "accept_aware")
        self.assertIn("寫進合約", review["text"])

    def test_accept_unaware_warns(self):
        review = decision_review(play("我要租"))
        self.assertEqual((review["case"], review["tone"]), ("accept_unaware", "warn"))

    def test_accept_after_viewing(self):
        state = choose_slot(start_scheduling(fresh_state())[1], 0)[1]
        state = end_viewing(state)[1]
        state = accept(state, "")[1]
        self.assertEqual(self.case(state), "accept_unaware")

    def test_no_decision(self):
        self.assertEqual(self.case(finish(fresh_state())[1]), "none")

    def test_review_is_stable(self):
        a = decision_review(declined(play("電費怎麼算", "有獨立電表嗎")))
        b = decision_review(declined(play("電費怎麼算", "有獨立電表嗎")))
        self.assertEqual(a, b)


class ReportDataTest(unittest.TestCase):
    def test_fields_and_json(self):
        state = choose_slot(start_scheduling(fresh_state())[1], 0)[1]
        state = observe(state, "walk_around")[1]
        data = report_data(declined(state), "週三傍晚 6:30（晴）")
        json.dumps(data, ensure_ascii=False)           # 可以直接送到瀏覽器
        self.assertEqual(data["slot"], "週三傍晚 6:30（晴）")
        self.assertEqual(data["decision"], "decline")
        self.assertEqual(data["observed"], 1)
        self.assertEqual(len(data["items"]), 8)
        surroundings = next(i for i in data["items"] if i["key"] == "surroundings")
        self.assertTrue(surroundings["checks"]["實際確認"])
        self.assertTrue(surroundings["clues"])
        self.assertTrue(all(isinstance(r, str) for i in data["items"] for r in i["rules"]))

    def test_tips_only_for_incomplete_items(self):
        data = report_data(play("電費怎麼算", "有獨立電表嗎", "可以給我看台電帳單嗎"))
        self.assertNotIn("電費計算", [t["name"] for t in data["tips"]])
        self.assertEqual(len(data["tips"]), 7)


class RoundFeedbackTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(round_feedback([]), [])

    def test_common_miss_and_summary(self):
        reports = [report_data(declined(play("電費怎麼算", "有獨立電表嗎"))),
                   report_data(play("電費怎麼算", "我要租"))]
        lines = round_feedback(reports)
        self.assertTrue(lines[0].startswith("你常漏問："))
        self.assertIn("（2/2 間沒問到）", lines[0])
        self.assertIn("追問房東", lines[1])
        self.assertIn("婉拒 1 間、決定租 1 間", lines[2])
        self.assertIn("1 間是發現問題後婉拒", lines[2])

    def test_confirmed_is_not_a_miss(self):
        """沒問但在現場確認了，不算「常漏問」。"""
        state = fresh_state()
        state["seen_keys"] = {key: True for key in RISKS}
        lines = round_feedback([report_data(state)])
        self.assertNotIn("你常漏問", lines[0])

    def test_nothing_confirmed(self):
        lines = round_feedback([report_data(finish(fresh_state())[1])])
        self.assertIn("還沒有追問或實際確認", lines[1])


class ReportApiTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(web.create_app(provider=None, mode_text="規則模式（測試）"))
        self.client.get("/api/game/state")

    def test_report_after_two_houses(self):
        self.client.post("/api/game/message", json={"text": "電費怎麼算"})
        self.client.post("/api/game/message", json={"text": "有獨立電表嗎"})
        state = self.client.post("/api/game/decline", json={"text": ""}).json()
        self.assertIn("婉拒", state["last_settled"]["summary"])
        self.client.post("/api/game/schedule")
        self.client.post("/api/game/slot", json={"index": 0})
        self.client.post("/api/game/end-viewing")
        self.client.post("/api/game/accept", json={"text": ""})
        data = self.client.get("/api/report").json()
        self.assertEqual([h["house_no"] for h in data["houses"]], [1, 2])
        self.assertEqual([h["decision"] for h in data["houses"]], ["decline", "accept"])
        self.assertTrue(data["houses"][1]["slot"])
        self.assertEqual(len(data["feedback"]), 3)

    def test_game_state_never_carries_report_fields(self):
        """遊戲中的狀態（含上一間小卡）不能帶真相、房東個性或評分細節。"""
        self.client.post("/api/game/message", json={"text": "電費怎麼算"})
        state = self.client.post("/api/game/decline", json={"text": ""}).json()
        self.assertEqual(set(state["last_settled"]), {"house_no", "name", "declined", "summary"})
        text = json.dumps(state, ensure_ascii=False)
        for truth in ALL_TRUTHS:
            self.assertNotIn(truth, text)
        for word in ("這次的真相", "persona", "verdict", "實際確認"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
