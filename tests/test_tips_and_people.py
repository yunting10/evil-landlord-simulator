"""報告「下次可以注意」依玩家做了什麼給建議；「租客會很吵嗎」算問到鄰居（2026-12-10 實測後修正）。"""
import unittest

import engine
from engine import RISKS
from scoring import NEXT_STEPS, POINTS_PER_RISK, tips


def item(key, asked, points):
    return {"key": key, "name": RISKS[key]["name"], "points": points,
            "checks": {"問到": asked, "追問": False, "實際確認": False}}


class TipsTest(unittest.TestCase):
    def test_asked_gets_next_step_not_same_advice(self):
        out = tips({"items": [item("electricity", True, 1)]})
        self.assertEqual(len(out), 1)
        self.assertIn("這次有問到", out[0]["tip"])
        self.assertIn(NEXT_STEPS["electricity"], out[0]["tip"])
        self.assertNotEqual(out[0]["tip"], RISKS["electricity"]["tip"])

    def test_not_asked_gets_general_tip(self):
        self.assertEqual(tips({"items": [item("neighbors", False, 0)]})[0]["tip"], RISKS["neighbors"]["tip"])

    def test_full_points_no_tip(self):
        self.assertEqual(tips({"items": [item("leak", True, POINTS_PER_RISK)]}), [])

    def test_every_risk_has_next_step(self):
        self.assertEqual(set(NEXT_STEPS), set(RISKS))


class PeopleNoiseTest(unittest.TestCase):
    def test_tenants_noisy_counts_as_neighbors(self):
        self.assertEqual(engine.detect_topics("這裡的房間隔音好嗎?租客會很吵嗎?"), ["noise", "neighbors"])
        self.assertIn("neighbors", engine.detect_topics("其他房客會吵嗎"))

    def test_tenant_without_noise_is_not_neighbors(self):
        self.assertNotIn("neighbors", engine.detect_topics("房客要自己繳電費嗎"))
        self.assertEqual(engine.detect_topics("這裡吵嗎"), ["noise"])


if __name__ == "__main__":
    unittest.main()
