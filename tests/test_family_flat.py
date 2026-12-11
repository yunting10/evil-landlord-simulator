"""家庭式三房兩廳（2026-12-08 新增；2026-12-09 改為整層出租給三人合租）：客廳廚房分頁、廚房動作只在家庭式、可開伙。離線。"""
import json
import unittest

import engine
import scene_art
import viewing
from engine import MSG_BAD_ACTION, choose_slot, fresh_state, observe, start_scheduling
from property_details import detail_answer
from scenario import BUILDINGS, CLASSIC, LISTINGS, RISK_VARIANTS, SCENES, scene_tabs
from tests.test_web import ALL_TRUTHS

FAMILY = "family_flat"
KITCHEN_ACTIONS = [a for a, spec in viewing.ACTIONS.items() if spec["area"] == "廚房"]


def viewing_state(building=FAMILY, **risks):
    state = fresh_state({**CLASSIC, "building": building, "risks": {**CLASSIC["risks"], **risks}})
    return choose_slot(start_scheduling(state)[1], 0)[1]


def variant_index(key, word):
    return next(i for i, v in enumerate(RISK_VARIANTS[key]) if word in v["truth"])


class FamilyDataTest(unittest.TestCase):
    def test_listing_says_family_style_and_cooking(self):
        tags = LISTINGS[FAMILY]["tags"]
        for tag in ("整層出租", "三房兩廳兩衛", "適合三人合租", "可開伙"):
            self.assertIn(tag, tags)
        self.assertEqual(BUILDINGS[FAMILY]["kind"], "整層住家")
        self.assertIn("可以開伙", detail_answer(fresh_state({**CLASSIC, "building": FAMILY}), "cooking"))
        self.assertIn("不能開伙", detail_answer(fresh_state(), "cooking"))      # 其他房子維持不能開伙

    def test_kitchen_tab_only_in_family(self):
        for building in BUILDINGS:
            ids = [key for key, _ in scene_tabs(building)]
            with self.subTest(building=building):
                if building == FAMILY:
                    self.assertEqual(ids, ["room", "bathroom", "kitchen", "common", "street"])
                else:
                    self.assertNotIn("kitchen", ids)
                    self.assertFalse(SCENES[building].get("kitchen"))

    def test_kitchen_draws_washer_dispenser_heater(self):
        text = scene_art.all_scenes()[f"kitchen_{FAMILY}.svg"]
        for cls in ("item-washer", "item-dispenser", "item-water-heater", "item-kitchen", "item-bigfridge"):
            self.assertIn(f'class="{cls}', text)

    def test_every_building_still_needs_choices(self):
        for building in BUILDINGS:
            total = sum(viewing.ACTIONS[a]["minutes"] for a in viewing.actions_of(building))
            self.assertGreater(total, viewing.TOTAL_MINUTES, building)


class KitchenActionTest(unittest.TestCase):
    def test_kitchen_actions_rejected_elsewhere(self):
        state = viewing_state("old_apartment")
        listed = [a["id"] for a in viewing.public_view(state)["actions"]]
        for action in KITCHEN_ACTIONS:
            with self.subTest(action=action):
                self.assertNotIn(action, listed)
                self.assertEqual(observe(state, action)[2], MSG_BAD_ACTION)

    def test_kitchen_actions_work_in_family(self):
        state = viewing_state()
        view = viewing.public_view(state)
        self.assertEqual(set(KITCHEN_ACTIONS) - {a["id"] for a in view["actions"]}, set())
        self.assertIn("kitchen", view["scene"]["images"])
        self.assertEqual({h["id"] for h in view["scene"]["hotspots"] if h["scene"] == "kitchen"}, set(KITCHEN_ACTIONS))
        for action in KITCHEN_ACTIONS:
            before = state["time_left"]
            state = observe(state, action)[1]
            with self.subTest(action=action):
                self.assertEqual(state["notebook"][-1]["action"], action)
                self.assertEqual(state["time_left"], before - viewing.ACTIONS[action]["minutes"])

    def test_dog_food_on_neighbor_balcony_counts_as_confirmed(self):
        """整層出租沒有同住房客：狗是隔壁戶的，從後陽台看得到隔壁戶陽台（背景沒畫，所以不加圖層）。"""
        state = observe(viewing_state(neighbors=variant_index("neighbors", "偷養一隻狗")), "check_laundry")[1]
        self.assertIn("隔壁戶的陽台", state["notebook"][-1]["text"])
        self.assertTrue(state["seen_keys"].get("neighbors"))
        layers = [o for o in viewing.overlays_of(state) if o["action"] == "check_laundry"]
        self.assertFalse([o for o in layers if o["scene"]])

    def test_no_roommate_variants_in_whole_unit(self):
        """整層出租：不會抽到「隔壁房的學生」「隔壁房客」這類同住房客版本。"""
        roommates = {variant_index("neighbors", "隔壁房的學生"), variant_index("neighbors", "隔壁房客")}
        for seed in range(300):
            scenario = engine.random_scenario(__import__("random").Random(seed))
            if scenario["building"] == FAMILY:
                self.assertNotIn(scenario["risks"]["neighbors"], roommates)

    def test_details_say_whole_unit(self):
        state = fresh_state({**CLASSIC, "building": FAMILY})
        self.assertIn("整層出租", detail_answer(state, "building"))
        self.assertIn("只有你們三個", detail_answer(state, "neighbors"))

    def test_neutral_texts_without_problems(self):
        state = viewing_state(leak=variant_index("leak", "外牆做過防水"))
        for action in KITCHEN_ACTIONS:
            state = observe(state, action)[1]
            with self.subTest(action=action):
                self.assertEqual(state["notebook"][-1]["text"], viewing.NEUTRAL[action])

    def test_no_indoor_balcony_heater_variant(self):
        indoor = variant_index("repair", "室內陽台")
        for seed in range(200):
            scenario = engine.random_scenario(__import__("random").Random(seed))
            if scenario["building"] == FAMILY:
                self.assertNotEqual(scenario["risks"]["repair"], indoor)

    def test_public_view_has_no_truth(self):
        for key, variants in RISK_VARIANTS.items():
            for index in range(len(variants)):
                if index in BUILDINGS[FAMILY]["exclude"].get(key, []):
                    continue
                state = viewing_state(**{key: index})
                for action in KITCHEN_ACTIONS:
                    state = observe(state, action)[1]
                text = json.dumps(viewing.public_view(state), ensure_ascii=False)
                for truth in ALL_TRUTHS:
                    self.assertNotIn(truth, text, (key, index))


if __name__ == "__main__":
    unittest.main()
