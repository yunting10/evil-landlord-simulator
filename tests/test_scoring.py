"""V0.5 評分離線測試：固定對話紀錄 → 固定分數與理由。"""
import unittest

from engine import fresh_state, submit
from scenario import CLASSIC
from scoring import build_report, score_game, score_risk


def play(*texts, scenario=None):
    state = fresh_state(scenario)
    for text in texts:
        state = submit(text, state)[1]
    return state


def with_risk(key, index):
    return {**CLASSIC, "risks": {**CLASSIC["risks"], key: index}}


class TestScoreRisk(unittest.TestCase):
    def test_not_asked(self):
        item = score_risk(play(), "electricity")
        self.assertEqual(item["points"], 0)
        self.assertIn("沒問到", item["verdict"])

    def test_asked_once(self):
        item = score_risk(play("電費怎麼算"), "electricity")
        self.assertEqual(item["checks"], {"問到": True, "追問": False, "實際確認": False})
        self.assertIn("含糊帶過", item["verdict"])

    def test_followup_reveals(self):
        item = score_risk(play("電費怎麼算", "有獨立電表嗎"), "electricity")
        self.assertEqual(item["points"], 2)
        self.assertIn("識破", item["verdict"])

    def test_evidence_in_same_sentence(self):
        item = score_risk(play("電費怎麼算，可以給我看台電帳單嗎"), "electricity")
        self.assertTrue(item["checks"]["實際確認"])

    def test_evidence_in_next_sentence(self):
        state = play("押金會退嗎", "那可以寫在合約裡嗎")
        self.assertTrue(score_risk(state, "deposit")["checks"]["實際確認"])
        state = play("會漏水嗎", "可以給我看修繕紀錄嗎")   # V0.6：漏水不是文件型，要到現場看到才算
        self.assertFalse(score_risk(state, "leak")["checks"]["實際確認"])
        self.assertTrue(score_risk(state, "leak")["checks"]["追問"])

    def test_evidence_carried_two_sentences_later(self):
        state = play("押金會退嗎", "有電梯嗎", "可以寫在合約裡嗎")
        self.assertTrue(score_risk(state, "deposit")["checks"]["實際確認"])

    def test_evidence_not_carried_three_sentences_later(self):
        state = play("押金會退嗎", "有電梯嗎", "有停車位嗎", "可以寫在合約裡嗎")
        self.assertFalse(score_risk(state, "deposit")["checks"]["實際確認"])

    def test_detail_followups(self):
        """2026-12-06 實測：追問具體細節要算追問；V0.6 起只有文件型風險能靠對話「實際確認」。"""
        state = play("水電費怎麼算", "公共電斐指的是?水費多少?")   # 打錯字也要算追問
        item = score_risk(state, "electricity")
        self.assertEqual(item["checks"], {"問到": True, "追問": True, "實際確認": True})
        state = play("押金會退嗎", "押金多久退")
        self.assertTrue(score_risk(state, "deposit")["checks"]["實際確認"])
        for texts, key in [(("附近吵嗎", "熱炒店營業到幾點"), "surroundings"),
                           (("外面吵嗎", "八樓了還聽的到熱炒店的聲音?"), "surroundings"),   # 2026-12-06 實測
                           (("隔壁吵嗎", "他們晚上作息怎樣"), "neighbors"),
                           (("會漏水嗎", "漏在哪裡"), "leak")]:
            with self.subTest(texts=texts):
                checks = score_risk(play(*texts), key)["checks"]
                self.assertEqual(checks, {"問到": True, "追問": True, "實際確認": False})

    def test_seen_key_clue_confirms(self):
        """現場看到 key 線索＝實際確認，判定與報告會列出看到的線索。"""
        state = fresh_state()
        state["seen_keys"] = {"surroundings": True}
        state["seen_clues"] = [{"risk": "surroundings", "key": True, "text": "樓下傳來很大的聲音"},
                               {"risk": "surroundings", "key": False, "text": "路口有便利商店"}]
        item = score_risk(state, "surroundings")
        self.assertEqual(item["checks"], {"問到": False, "追問": False, "實際確認": True})
        self.assertIn("在現場看到了問題", item["verdict"])
        self.assertEqual(item["clues"], ["樓下傳來很大的聲音"])
        self.assertTrue(item["discovered"])

    def test_confirmed_gets_full_points(self):
        """實際確認了就拿滿分：沒問、沒追問也不扣分，報告標成「已由實際確認涵蓋」（2026-12-08 使用者決定）。"""
        state = fresh_state()
        state["seen_keys"] = {"surroundings": True}
        item = score_risk(state, "surroundings")
        self.assertEqual(item["points"], 3)
        self.assertEqual(item["covered"], ["問到", "追問"])
        self.assertIn("已由實際確認涵蓋", build_report(state))
        asked = score_risk(play("附近吵嗎"), "surroundings")
        asked_state = play("附近吵嗎")
        asked_state["seen_keys"] = {"surroundings": True}
        item = score_risk(asked_state, "surroundings")
        self.assertEqual((item["points"], item["covered"]), (3, ["追問"]))
        self.assertEqual((asked["points"], asked["covered"]), (1, []))   # 沒確認就照原本計分

    def test_doc_risk_evidence_also_full(self):
        """文件型：在對話中要求寫進合約＝實際確認，沒追問也拿滿分。"""
        item = score_risk(play("押金會退嗎", "可以寫進合約嗎"), "deposit")
        self.assertEqual((item["checks"]["追問"], item["points"], item["covered"]), (False, 3, ["追問"]))

    def test_first_plain_question_is_not_evidence(self):
        for text, key in [("電費怎麼算", "electricity"), ("會漏水嗎", "leak"), ("押金會退嗎", "deposit"),
                          ("合約可以給我嗎", "contract"), ("冷氣會壞嗎", "repair"), ("隔音好嗎", "noise"),
                          ("附近吵嗎", "surroundings"), ("隔壁吵嗎", "neighbors")]:
            with self.subTest(text=text):
                self.assertFalse(score_risk(play(text), key)["checks"]["實際確認"])

    def test_noise_evidence_without_followup(self):
        """隔音不是文件型：說要來聽聽看不算實際確認，要真的在現場聽到。"""
        item = score_risk(play("隔音好嗎", "我可以晚上再來聽聽看嗎"), "noise")
        self.assertEqual(item["checks"], {"問到": True, "追問": True, "實際確認": False})
        self.assertIn("房東沒有承認", item["verdict"])

    def test_ok_variant_verdict(self):
        scenario = with_risk("leak", 2)
        self.assertIn("其實沒問題", score_risk(play("會漏水嗎", scenario=scenario), "leak")["verdict"])
        self.assertIn("其實沒問題", score_risk(play(scenario=scenario), "leak")["verdict"])
        state = play("會漏水嗎", scenario=scenario)
        state["seen_keys"] = {"leak": True}
        self.assertEqual(score_risk(state, "leak")["verdict"], "確認沒問題")
        self.assertFalse(score_risk(state, "leak")["discovered"])     # 沒問題的類別不算「發現問題」


class TestScoreGame(unittest.TestCase):
    TRANSCRIPT = ["電費怎麼算", "有獨立電表嗎", "可以給我看台電帳單嗎",
                  "隔音好嗎", "押金會退嗎", "我要租"]

    def test_stable_score(self):
        a = score_game(play(*self.TRANSCRIPT))
        b = score_game(play(*self.TRANSCRIPT))
        self.assertEqual(a, b)
        # 電費 3 + 隔音 1 + 押金 1 = 5 / 24（V0.6：8 類）
        self.assertEqual((a["points"], a["total"], a["score"]), (5, 24, 21))
        self.assertEqual(a["grade"], "很容易被坑")

    def test_perfect_score(self):
        texts = ["電費怎麼算", "有獨立電表嗎", "可以給我看台電帳單嗎",
                 "會漏水嗎", "窗框會滲水嗎", "可以給我看修繕紀錄嗎",
                 "隔音好嗎", "隔間是什麼材質", "我晚上再來聽聽看",
                 "附近吵嗎", "附近有平交道嗎", "火車晚上幾點還有班次",
                 "隔壁住什麼人", "隔壁會很吵嗎", "他們晚上作息怎樣",
                 "押金會退嗎", "清潔費怎麼扣", "扣款項目可以白紙黑字嗎",
                 "合約可以給我嗎", "合約可以先帶回去看嗎",
                 "冷氣會壞嗎", "冷氣壞了誰修", "我可以試試冷氣嗎"]
        state = play(*texts)
        state["seen_keys"] = {key: True for key in ("leak", "noise", "surroundings", "neighbors", "repair")}
        result = score_game(state)
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["grade"], "精明租客")
        del state["seen_keys"]["repair"]          # 少看一項就不是滿分
        self.assertEqual(score_game(state)["points"], 23)

    def test_accept_with_unresolved_warning(self):
        report = build_report(play(*self.TRANSCRIPT))
        self.assertIn("你知道有 電費計算 的問題還是決定租", report)
        self.assertIn("另外你沒發現", report)
        self.assertIn("漏水及屋況", report.split("另外你沒發現")[1].split("\n")[0])

    def test_refuse_note(self):
        self.assertIn("婉拒沒問題", build_report(play("我先不考慮")))

    def test_report_explains_each_point(self):
        report = build_report(play("電費怎麼算"))
        self.assertIn("逐項評分", report)
        self.assertIn("電費計算** 1/3：問到 ✓　追問 ✗　實際確認 ✗", report)
        self.assertIn("這次的真相", report)
        # 經典電費版本附上規定（含條號），但不列 LLM Wiki 頁名與來源清單
        self.assertIn("相關規定：契約約定電費由房客負擔", report)
        self.assertIn("壹-六(三)", report)
        self.assertNotIn("LLM Wiki", report)
        self.assertIn("僅供學習、不是法律意見", report)


if __name__ == "__main__":
    unittest.main()
