"""現場看屋畫面：場景資料與物件卡一致、隱藏資訊不進公開場景。離線。"""
import json
import unittest

from engine import fresh_state, new_game
from property_details import DETAILS
from scenario import (BUILDINGS, CLASSIC, EQUIPMENT_ITEMS, LISTINGS, RISK_VARIANTS, SCENE_TABS, SCENES,
                      building_of, listing_info, scene_of, scene_public)

ALL_TRUTHS = [v["truth"] for variants in RISK_VARIANTS.values() for v in variants]
# 物件卡設備 → 房東描述家具／房間時一定會提到的字
EQUIPMENT_WORDS = {"床": "床", "書桌椅": "書桌", "衣櫃": "衣櫃", "冷氣": "冷氣", "小冰箱": "冰箱", "對外窗": "對外窗"}
# 會隨風險版本改變的東西，不可以畫在背景（交給狀態圖層）
VARIANT_DEPENDENT = ["partition", "meter", "heater", "stain", "wood", "concrete"]


def state_for(building, **risks):
    return fresh_state({**CLASSIC, "building": building, "risks": {**CLASSIC["risks"], **risks}})


def detail_text(building, key):
    return BUILDINGS[building].get("details", {}).get(key) or DETAILS[key]["answer"]


class SceneDataTest(unittest.TestCase):
    def test_every_building_has_scene(self):
        self.assertEqual(set(SCENES), set(BUILDINGS))
        self.assertEqual([key for key, _ in SCENE_TABS], ["room", "bathroom", "common", "street"])

    def test_scene_items_come_from_listing(self):
        """物件卡寫的設備場景都畫得到；物件卡沒寫的不畫（同一份資料）。"""
        for building in BUILDINGS:
            with self.subTest(building=building):
                state = state_for(building)
                equipment = listing_info(state)["equipment"]
                self.assertEqual(scene_of(state)["room"]["items"], [EQUIPMENT_ITEMS[e] for e in equipment])

    def test_listing_equipment_matches_landlord_details(self):
        """物件卡的設備要和房東回答的家具、房間說法一致（冰箱只有寫在房間裡的才算）。"""
        for building in BUILDINGS:
            text = detail_text(building, "furniture") + detail_text(building, "room")
            for item in LISTINGS[building]["equipment"]:
                with self.subTest(building=building, item=item):
                    self.assertIn(EQUIPMENT_WORDS[item], text)
            if "小冰箱" not in LISTINGS[building]["equipment"]:
                self.assertNotIn("房間有床架、床墊、書桌椅、衣櫃、冷氣跟一台小冰箱", text)

    def test_bathroom_and_common_match_building(self):
        for building in BUILDINGS:
            scene = SCENES[building]
            listing = LISTINGS[building]
            bathroom = detail_text(building, "bathroom")
            with self.subTest(building=building):
                bath = scene["bathroom"]
                self.assertEqual(bath["type"] == "suite_small", "獨立衛浴" in listing["tags"])
                self.assertEqual(bath["type"] == "suite_small", "自己的衛浴" in bathroom)
                self.assertEqual(bath["window"], "窗" in bathroom and "沒有窗" not in bathroom)
                self.assertEqual(bath["fan"], "抽風機" in bathroom and "沒有抽風機" not in bathroom)
                self.assertEqual(scene["common"] == "elevator_hall", "電梯" in listing["tags"])
                self.assertEqual(scene["common"] == "townhouse_stairs", listing["type"] == "透天厝")
                self.assertEqual(bath["type"] == "rooftop", listing["type"] == "頂樓加蓋")
                self.assertEqual(scene["room"]["ceiling"] == "metal_slope", "鐵皮" in detail_text(building, "room"))
                self.assertEqual(scene["room"].get("door") == "bathroom", "獨立衛浴" in listing["tags"])

    def test_background_has_nothing_variant_dependent(self):
        text = json.dumps(SCENES)
        for word in VARIANT_DEPENDENT:
            self.assertNotIn(word, text)


class StreetTest(unittest.TestCase):
    def test_every_surroundings_variant_has_street(self):
        """沒問題的版本也有自己的街景，不能從「有沒有街景」推測答案。"""
        streets = [v["street"] for v in RISK_VARIANTS["surroundings"]]
        self.assertEqual(len(set(streets)), len(streets))
        ok = [v["street"] for v in RISK_VARIANTS["surroundings"] if v["kind"] == "ok"]
        self.assertEqual(ok, ["street_quiet"])
        for index, variant in enumerate(RISK_VARIANTS["surroundings"]):
            with self.subTest(index=index):
                self.assertEqual(scene_of(state_for("old_apartment", surroundings=index))["street"], variant["street"])

    def test_only_surroundings_has_street(self):
        for key, variants in RISK_VARIANTS.items():
            if key != "surroundings":
                self.assertFalse(any("street" in v for v in variants), key)


class ScenePublicTest(unittest.TestCase):
    def test_public_scene_has_no_street_or_truth(self):
        for seed in range(60):
            state = new_game(seed)
            public = scene_public(state)
            with self.subTest(seed=seed):
                expected = {"room", "bathroom", "common"} | ({"kitchen"} if SCENES[state["scenario"]["building"]].get("kitchen") else set())
                self.assertEqual(set(public), expected)
                text = json.dumps(public, ensure_ascii=False)
                self.assertNotIn("street", text)
                for truth in ALL_TRUTHS:
                    self.assertNotIn(truth, text)

    def test_public_scene_same_for_every_variant(self):
        """同一棟建物，不論風險版本為何，公開場景都一樣（背景不洩漏答案）。"""
        for building in BUILDINGS:
            scenes = {json.dumps(scene_public(state_for(building, **{key: index})), sort_keys=True)
                      for key, variants in RISK_VARIANTS.items() for index in range(len(variants))}
            self.assertEqual(len(scenes), 1, building)

    def test_same_seed_same_scene(self):
        for seed in range(20):
            self.assertEqual(scene_of(new_game(seed)), scene_of(new_game(seed)))
            self.assertEqual(building_of(new_game(seed))["name"], building_of(new_game(seed))["name"])


if __name__ == "__main__":
    unittest.main()
