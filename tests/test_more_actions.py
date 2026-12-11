"""更多可互動的東西、每個花的時間變少（2026-12-09 使用者要求）：打開窗戶、公共洗衣機、機車停車格。離線。"""
import unittest

import engine
import scene_art
import viewing
from property_details import detail_answer
from scenario import BUILDINGS, RISK_VARIANTS, SCENES

FILES = scene_art.all_scenes()


def viewing_state(building="old_apartment", **risks):
    base = {k: 0 for k in RISK_VARIANTS}
    base["electricity"] = 4 if building == "family_flat" else 2
    if building == "family_flat":
        base["neighbors"] = 4
    base.update(risks)
    state = engine.fresh_state({"persona": "pushy", "building": building, "price": "fair", "risks": base,
                                "slots": engine.CLASSIC["slots"]})
    state = engine.start_scheduling(state)[1]
    return engine.choose_slot(state, 0)[1]


def contains(outer, inner):
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    return ox <= ix and oy <= iy and ix + iw <= ox + ow and iy + ih <= oy + oh


class TimeBudgetTest(unittest.TestCase):
    def test_no_action_longer_than_two_minutes(self):
        self.assertTrue(all(spec["minutes"] <= 2 for spec in viewing.ACTIONS.values()))
        self.assertEqual(viewing.ACTIONS["walk_around"]["minutes"], 2)

    def test_still_must_choose_in_every_building(self):
        for building in BUILDINGS:
            total = sum(viewing.ACTIONS[a]["minutes"] for a in viewing.actions_of(building))
            with self.subTest(building=building):
                self.assertGreater(total, viewing.TOTAL_MINUTES)


class WasherTest(unittest.TestCase):
    def test_washer_drawn_in_common_area_except_family(self):
        for building in BUILDINGS:
            has_kitchen = bool(SCENES[building].get("kitchen"))
            with self.subTest(building=building):
                self.assertEqual("check_washer" in viewing.actions_of(building), not has_kitchen)
                self.assertEqual('class="item-washer' in FILES[f"common_{building}.svg"], not has_kitchen)

    def test_washer_hotspot_frames_washer(self):
        for building in BUILDINGS:
            if SCENES[building].get("kitchen"):
                continue
            x, y = scene_art.COMMON_WASHER[SCENES[building]["common"]]
            box = scene_art.hotspot_boxes(building)["common"]["check_washer"]
            self.assertTrue(contains(box, (x, y, 110, 160)), building)

    def test_washer_text_matches_details(self):
        for building in BUILDINGS:
            if SCENES[building].get("kitchen"):
                continue
            state = viewing_state(building)
            text, _ = viewing.observe_text(state, "check_washer")
            with self.subTest(building=building):
                self.assertIn(detail_answer(state, "laundry"), text)
                self.assertIn("洗衣機", detail_answer(state, "laundry"))

    def test_dog_hair_in_washer(self):
        text, found = viewing.observe_text(viewing_state(neighbors=3), "check_washer")
        self.assertIn("狗毛", text)
        self.assertEqual([k for k, _ in found], ["neighbors"])


class ParkingTest(unittest.TestCase):
    def test_every_street_has_parking_stalls(self):
        for name, text in FILES.items():
            if name.startswith("street_"):
                self.assertIn('class="item-parking', text, name)

    def test_parking_needs_going_downstairs(self):
        state = viewing_state()
        self.assertEqual(viewing.action_status(state, "check_parking"), (False, "要先下樓繞一圈"))
        _, same, status = engine.observe(state, "check_parking")
        self.assertNotIn("check_parking", same["done_actions"])
        state = engine.observe(state, "walk_around")[1]
        self.assertTrue(viewing.action_status(state, "check_parking")[0])
        text, _ = viewing.observe_text(state, "check_parking")
        self.assertIn("機車格", text)
        self.assertIn(detail_answer(state, "parking"), text)

    def test_parking_hotspot_on_street(self):
        for building in BUILDINGS:
            self.assertEqual(scene_art.hotspot_boxes(building)["street"], {"check_parking": scene_art.PARKING_BOX})


class OpenWindowTest(unittest.TestCase):
    def test_every_surroundings_variant_has_window_clue(self):
        for index in range(len(RISK_VARIANTS["surroundings"])):
            _, _, clues = viewing.CLUES["surroundings"][index]
            self.assertIn("open_window", [c["action"] for c in clues], index)

    def test_window_hotspot_above_walls_hotspot(self):
        for building in BUILDINGS:
            room = scene_art.hotspot_boxes(building)["room"]
            x, y, w, h = room["open_window"]
            self.assertLessEqual(y + h, room["check_walls"][1], building)

    def test_breakfast_smell_from_window(self):
        text, found = viewing.observe_text(viewing_state(surroundings=1), "open_window")
        self.assertIn("油煙", text)
        self.assertEqual([k for k, _ in found], ["surroundings"])


if __name__ == "__main__":
    unittest.main()
