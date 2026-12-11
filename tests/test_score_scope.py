"""報告的分數範圍提醒：分數只涵蓋八類風險，滿分時特別提醒（2026-12-09 使用者要求）。離線。"""
import unittest
from unittest import mock

import engine
import scoring


def settled_state():
    state = engine.fresh_state()
    state = engine.start_scheduling(state)[1]
    state = engine.choose_slot(state, 0)[1]
    state = engine.end_viewing(state)[1]
    return engine.decline(state, "")[1]


class ScopeNoteTest(unittest.TestCase):
    def test_normal_score_has_scope_note(self):
        data = scoring.report_data(settled_state())
        self.assertLess(data["score"], 100)
        self.assertEqual(data["scope_note"], scoring.SCOPE_NOTE)
        self.assertIn("八類", data["scope_note"])

    def test_perfect_score_says_not_everything(self):
        state = settled_state()
        real = scoring.score_game(state)
        with mock.patch.object(scoring, "score_game", lambda s: {**real, "score": 100}):
            data = scoring.report_data(state)
        self.assertEqual(data["scope_note"], scoring.PERFECT_NOTE)
        self.assertIn("滿分不代表", data["scope_note"])

    def test_markdown_report_includes_note(self):
        state = settled_state()
        self.assertIn(scoring.SCOPE_NOTE, scoring.build_report(state))


if __name__ == "__main__":
    unittest.main()
