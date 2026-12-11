"""「婉拒，看下一間」離線測試：不呼叫模型。"""
import unittest

from engine import (DECLINE_DEFAULT, LANDLORD_PREFIX, MSG_FINISHED, MSG_TOO_LONG, decline, finish,
                    fresh_state, reset, submit)
from scenario import RISK_VARIANTS, CLASSIC, PERSONAS


class TestDecline(unittest.TestCase):
    def test_default_polite_line_and_persona_reply(self):
        messages, state, _ = decline(fresh_state())
        self.assertEqual(messages[-3]["content"], DECLINE_DEFAULT)
        self.assertEqual(messages[-2]["content"], LANDLORD_PREFIX + PERSONAS["pushy"]["decline"])
        self.assertTrue(messages[-1]["content"].startswith("**本次看屋報告**"))
        self.assertTrue(state["finished"])
        self.assertTrue(state["declined"])
        self.assertEqual(state["decision"], "refuse")

    def test_own_reason_used(self):
        messages, state, _ = decline(fresh_state(), "  頂加我真的沒辦法，不好意思  ")
        self.assertEqual(messages[-3]["content"], "頂加我真的沒辦法，不好意思")
        self.assertEqual(state["questions"], 0)      # 婉拒不算提問
        self.assertEqual(state["asked"], {})         # 也不算問到任何風險

    def test_every_persona_has_decline_line(self):
        for name, persona in PERSONAS.items():
            with self.subTest(persona=name):
                self.assertTrue(persona["decline"])
                _, state, _ = decline(fresh_state({**CLASSIC, "persona": name}))
                self.assertIn(persona["decline"], state["messages"][-2]["content"])

    def test_report_explains_decline(self):
        state = submit("電費怎麼算", fresh_state())[1]
        report = decline(state)[1]["messages"][-1]["content"]
        self.assertIn("婉拒沒問題，但你其實沒發現", report)      # 只問一次不算發現
        state = submit("有獨立電表嗎", submit("電費怎麼算", fresh_state())[1])[1]
        report = decline(state)[1]["messages"][-1]["content"]
        self.assertIn("你發現了 電費計算，婉拒是明智的決定", report)

    def test_decline_all_ok_house(self):
        ok = {key: next(i for i, v in enumerate(RISK_VARIANTS[key]) if v["kind"] == "ok") for key in RISK_VARIANTS}
        report = decline(fresh_state({**CLASSIC, "risks": ok}))[1]["messages"][-1]["content"]
        self.assertIn("這間其實沒大問題", report)

    def test_typed_refusal_still_says_not_rent(self):
        report = finish(submit("我先不考慮", fresh_state())[1])[1]["messages"][-1]["content"]
        self.assertIn("婉拒沒問題", report)

    def test_too_long_or_finished(self):
        self.assertEqual(decline(fresh_state(), "字" * 301)[2], MSG_TOO_LONG)
        done = finish(fresh_state())[1]
        self.assertEqual(decline(done)[2], MSG_FINISHED)

    def test_next_house_number(self):
        _, state, status, box = reset(seed=1, house_no=3)
        self.assertEqual(state["house_no"], 3)
        self.assertIn("第 3 間", status)
        self.assertEqual(box, "")
        self.assertEqual(reset(seed=1)[1]["house_no"], 1)


if __name__ == "__main__":
    unittest.main()
