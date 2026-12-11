"""浴室通風：對外窗、抽風機的圖，以及「開抽風機、聞聞味道」動作（2026-12-09 使用者要求精進浴室圖）。離線。"""
import unittest

import engine
import scene_art
import viewing
from scenario import BUILDINGS, RISK_VARIANTS, SCENES


def contains(outer, inner):
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    return ox <= ix and oy <= iy and ix + iw <= ox + ow and iy + ih <= oy + oh


def game_with(building, leak):
    state = engine.fresh_state({"persona": "pushy", "building": building, "price": "fair",
                                "risks": {**{k: 0 for k in RISK_VARIANTS}, "electricity": 2 if building != "family_flat" else 4,
                                          "leak": leak, "neighbors": 4},
                                "slots": engine.CLASSIC["slots"]})
    state = engine.start_scheduling(state)[1]
    return engine.choose_slot(state, 0)[1]


class BathArtTest(unittest.TestCase):
    def test_vent_hotspot_frames_fan_or_window(self):
        for building, scene in SCENES.items():
            with self.subTest(building=building):
                box = scene_art.hotspot_boxes(building)["bathroom"]["check_vent"]
                part = scene_art.BATH_FAN if scene["bathroom"]["fan"] else scene_art.BATH_WINDOW
                self.assertTrue(contains(box, part))

    def test_window_not_behind_curtain_or_ceiling_stain(self):
        wx, wy, ww, wh = scene_art.BATH_WINDOW
        self.assertLess(wx + ww, 960)                                   # 浴簾桿從 x=960 開始
        cx, cy, cw, ch = scene_art.anchor_pixels("old_apartment")["bath_ceiling"][1]
        self.assertTrue(wy - 12 >= cy + ch or wx + ww + 12 <= cx)      # 不和天花板水漬錨點重疊

    def test_curtain_does_not_hide_shower_or_drain(self):
        spots = scene_art.BATH_HOTSPOTS
        for action in ("hot_water", "check_drain"):
            x, _, w, _ = spots[action]
            self.assertLess(x + w, 1256, action)                        # 收起來的浴簾從 x≈1256 開始

    def test_mold_overlay_exists(self):
        self.assertIn("mold_spots.svg", scene_art.all_sprites())


class VentActionTest(unittest.TestCase):
    def test_every_building_has_vent_action(self):
        for building in BUILDINGS:
            self.assertIn("check_vent", viewing.actions_of(building))

    def test_text_follows_window_and_fan(self):
        expect = {"old_apartment": "對外小窗", "townhouse": "沒有窗戶", "rooftop": "沒有抽風機",
                  "first_floor_suite": "沒有窗戶"}
        for building, word in expect.items():
            with self.subTest(building=building):
                text, found = viewing.observe_text(game_with(building, 2), "check_vent")
                self.assertIn(word, text)
                self.assertEqual(found, [])

    def test_upstairs_leak_shows_mold(self):
        state = game_with("old_apartment", 1)
        text, found = viewing.observe_text(state, "check_vent")
        self.assertIn("霉味", text)
        self.assertNotIn("沒有霉味", text)
        self.assertEqual([k for k, _ in found], ["leak"])
        self.assertEqual(found[0][1]["overlay"], ("bath_vent", "mold_spots"))

    def test_no_mold_when_no_leak(self):
        text, _ = viewing.observe_text(game_with("old_apartment", 2), "check_vent")
        self.assertIn("沒有霉味", text)


if __name__ == "__main__":
    unittest.main()
