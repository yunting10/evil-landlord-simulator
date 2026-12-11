"""畫面分區測試：看屋對話、學長姐私訊、報告分開顯示；不改遊戲狀態。"""
import unittest

from display import split_messages
from engine import (LANDLORD_PREFIX, SENIOR_PREFIX, SENIOR_QUESTION_PREFIX, finish, fresh_state,
                    senior_help, submit)


def full_game():
    state = submit("電費怎麼算？", fresh_state())[1]
    state = senior_help(state, "押金要注意什麼？")[1]
    state = senior_help(state, "")[1]
    return finish(state)[1]


class TestSplit(unittest.TestCase):
    def test_three_areas(self):
        chat, senior, report = split_messages(full_game()["messages"])
        # 看屋對話：開場白、租客、房東
        self.assertEqual([m["role"] for m in chat], ["assistant", "user", "assistant"])
        # 學長姐私訊：問題＋兩次回覆
        self.assertEqual([m["role"] for m in senior], ["user", "assistant", "assistant"])
        self.assertEqual(senior[0]["content"], "押金要注意什麼？")
        # 報告另外顯示
        self.assertTrue(report.startswith("**本次看屋報告**"))
        self.assertFalse(any("本次看屋報告" in m["content"] for m in chat + senior))

    def test_prefixes_removed(self):
        chat, senior, _ = split_messages(full_game()["messages"])
        for m in chat + senior:
            for prefix in (LANDLORD_PREFIX, SENIOR_PREFIX, SENIOR_QUESTION_PREFIX):
                self.assertFalse(m["content"].startswith(prefix))

    def test_no_report_before_finish(self):
        state = submit("電費怎麼算？", fresh_state())[1]
        self.assertEqual(split_messages(state["messages"])[2], "")

    def test_state_is_not_modified(self):
        state = full_game()
        before = [dict(m) for m in state["messages"]]
        split_messages(state["messages"])
        self.assertEqual(state["messages"], before)


if __name__ == "__main__":
    unittest.main()
