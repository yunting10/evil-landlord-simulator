"""現場看屋畫面：SVG 場景插圖（scene_art.py）與看屋時送出的場景資料。離線。"""
import json
import re
import unittest

from fastapi.testclient import TestClient

import scene_art
import viewing
import web
from engine import choose_slot, fresh_state, new_game, observe, start_scheduling
from scenario import BUILDINGS, CLASSIC, EQUIPMENT_ITEMS, LISTINGS, RISK_VARIANTS, SCENES

FILES = scene_art.all_scenes()
STREETS = [v["street"] for v in RISK_VARIANTS["surroundings"]]


def viewing_state(scenario=None, seed=None):
    state = new_game(seed) if seed is not None else fresh_state(scenario)
    return choose_slot(start_scheduling(state)[1], 0)[1]


class SavedFilesTest(unittest.TestCase):
    def test_files_saved_and_up_to_date(self):
        """插圖要存在專案裡，而且和程式產生的一致（改了 scene_art.py 要重跑 python scene_art.py）。"""
        saved = {p.name for p in scene_art.OUT_DIR.glob("*.svg")}
        self.assertEqual(saved, set(FILES))
        for name, text in FILES.items():
            with self.subTest(name=name):
                self.assertEqual((scene_art.OUT_DIR / name).read_text(encoding="utf-8"), text)

    def test_file_list(self):
        kitchens = [b for b in BUILDINGS if SCENES[b].get("kitchen")]
        self.assertEqual(len(FILES), 3 * len(BUILDINGS) + len(kitchens) + len(STREETS))
        for building in kitchens:
            self.assertIn(f"kitchen_{building}.svg", FILES)
        for building in BUILDINGS:
            for prefix in ("room", "bath", "common"):
                self.assertIn(f"{prefix}_{building}.svg", FILES)

    def test_svg_is_self_contained(self):
        """不含文字、外部圖片或連結；畫布 16:9。"""
        for name, text in FILES.items():
            with self.subTest(name=name):
                self.assertTrue(text.startswith("<svg "))
                self.assertIn('viewBox="0 0 1600 900"', text)
                self.assertNotIn("<text", text)
                self.assertNotIn("<image", text)
                self.assertIsNone(re.search(r'href="(?!#)', text))
                self.assertNotIn("<script", text)

    def test_room_draws_only_listed_equipment(self):
        for building in BUILDINGS:
            text = FILES[f"room_{building}.svg"]
            listed = {EQUIPMENT_ITEMS[e] for e in LISTINGS[building]["equipment"]}
            for item in EQUIPMENT_ITEMS.values():
                with self.subTest(building=building, item=item):
                    self.assertEqual(f'class="item-{item}' in text, item in listed)

    def test_bathroom_window_and_fan_follow_details(self):
        for building in BUILDINGS:
            text = FILES[f"bath_{building}.svg"]
            bath = SCENES[building]["bathroom"]
            with self.subTest(building=building):
                self.assertEqual('class="item-window' in text, bath["window"])
                self.assertEqual('class="item-fan' in text, bath["fan"])

    def test_no_problem_drawn_in_backgrounds(self):
        """問題本身（水痕、蟑螂、電表、熱水器）不畫在背景，交給狀態圖層。"""
        for name, text in FILES.items():
            for word in ("stain", "mold", "cockroach", "meter", "heater", "dog"):
                if word == "heater" and name.startswith("kitchen_"):
                    continue          # 家庭式的熱水器固定在開放式後陽台（見下一個測試）
                self.assertNotIn(word, text, name)

    def test_drawn_water_heater_is_the_same_in_every_variant(self):
        """家庭式的客廳廚房畫了熱水器（開放式後陽台），所以不能抽到「室內陽台舊瓦斯熱水器」版本。"""
        indoor = [i for i, v in enumerate(RISK_VARIANTS["repair"]) if "室內陽台" in v["truth"]]
        self.assertTrue(indoor)
        for building in BUILDINGS:
            name = f"kitchen_{building}.svg"
            if name in FILES and "water-heater" in FILES[name]:
                self.assertTrue(set(indoor) <= set(BUILDINGS[building]["exclude"].get("repair", [])), building)

    def test_each_street_has_its_landmark(self):
        for street in STREETS:
            self.assertIn('class="landmark-', FILES[f"{street}.svg"], street)


class HotspotTest(unittest.TestCase):
    AREA_SCENE = {"房間": "room", "浴室": "bathroom", "公共區": "common", "廚房": "kitchen", "外面": "street"}

    def test_every_action_has_one_place(self):
        """每個動作剛好在一個地方：圖上的熱區、場景上方的按鈕，或街景的下樓按鈕。"""
        for building in BUILDINGS:
            ids = [h["id"] for h in scene_art.hotspots(building)]
            with self.subTest(building=building):
                self.assertEqual(len(ids), len(set(ids)))
                self.assertEqual(sorted(ids + scene_art.TOOL_ACTIONS + [scene_art.STREET_ACTION]),
                                 sorted(viewing.actions_of(building)))

    def test_hotspot_in_its_area_scene(self):
        for building in BUILDINGS:
            for h in scene_art.hotspots(building):
                self.assertEqual(h["scene"], self.AREA_SCENE[viewing.ACTIONS[h["id"]]["area"]], h["id"])

    def test_hotspots_are_small(self):
        """熱區只框住東西本身（使用者回饋：一次點選的範圍太大）：每個不超過畫面的 10%。"""
        for building in BUILDINGS:
            for scene, boxes in scene_art.hotspot_boxes(building).items():
                for action, (x, y, w, h) in boxes.items():
                    self.assertLessEqual(w * h, scene_art.W * scene_art.H * .10, (building, scene, action))

    def test_window_hotspot_does_not_cover_furniture(self):
        for building in BUILDINGS:
            x, y, w, h = scene_art.hotspot_boxes(building)["room"]["check_walls"]
            self.assertLessEqual(y + h, 548, building)   # 床頭板與書桌桌面從 y=548 開始

    def test_inside_canvas_and_not_overlapping(self):
        for building in BUILDINGS:
            for scene, boxes in scene_art.hotspot_boxes(building).items():
                items = list(boxes.items())
                for i, (a, (x, y, w, h)) in enumerate(items):
                    with self.subTest(building=building, action=a):
                        self.assertTrue(0 <= x and 0 <= y and x + w <= scene_art.W and y + h <= scene_art.H)
                    for b, (x2, y2, w2, h2) in items[i + 1:]:
                        overlap = x < x2 + w2 and x2 < x + w and y < y2 + h2 and y2 < y + h
                        self.assertFalse(overlap, f"{building} {scene}: {a} 和 {b} 重疊")

    def test_hotspot_covers_the_drawn_item(self):
        """熱區要框住畫出來的東西（冷氣、窗戶、電箱）。"""
        for building in BUILDINGS:
            boxes = scene_art.hotspot_boxes(building)
            for scene, action, cls, prefix in [("room", "test_ac", "item-ac", "room"),
                                               ("room", "check_walls", "item-window", "room"),
                                               ("common", "check_meter", "item-utility", "common")]:
                text = FILES[f"{prefix}_{building}.svg"]
                start = text.index(f'class="{cls}')
                first = re.search(r'<rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)"', text[start:])
                rx, ry, rw, rh = map(int, first.groups())
                if action == "check_walls":   # 熱區框窗戶下半部：要包含窗框下緣（水痕出現的地方）
                    rx, ry, rw, rh = scene_art.anchor_pixels(building)["window_bottom"][1]
                x, y, w, h = boxes[scene][action]
                with self.subTest(building=building, action=action):
                    self.assertTrue(x <= rx and y <= ry and rx + rw <= x + w and ry + rh <= y + h)


CLUE_OVERLAYS = [(risk, clue) for risk, entries in viewing.CLUES.items() for _, _, clues in entries
                 for clue in clues if clue["overlay"]]
SPRITES = scene_art.all_sprites()


class OverlayTest(unittest.TestCase):
    AREA_SCENE = {"房間": "room", "浴室": "bathroom", "公共區": "common", "廚房": "kitchen", "外面": "street"}

    def test_sprites_saved_and_up_to_date(self):
        folder = scene_art.OUT_DIR / "overlays"
        self.assertEqual({p.name for p in folder.glob("*.svg")}, set(SPRITES))
        for name, text in SPRITES.items():
            with self.subTest(name=name):
                self.assertEqual((folder / name).read_text(encoding="utf-8"), text)
                self.assertNotIn("<text", text)
                self.assertNotIn("<script", text)

    def test_every_overlay_has_sprite_and_anchor(self):
        for risk, clue in CLUE_OVERLAYS:
            anchor, layer = clue["overlay"]
            with self.subTest(text=clue["text"]):
                self.assertIn(f"{layer}.svg", SPRITES)
                for building in BUILDINGS:
                    if clue["action"] not in viewing.actions_of(building):     # 廚房的線索只有家庭式看得到
                        continue
                    scene, _ = scene_art.anchor_boxes(building)[anchor]
                    self.assertEqual(scene, self.AREA_SCENE[viewing.ACTIONS[clue["action"]]["area"]])

    def test_anchors_inside_canvas(self):
        for building in BUILDINGS:
            for name, (scene, (x, y, w, h)) in scene_art.anchor_pixels(building).items():
                self.assertTrue(0 <= x and 0 <= y and x + w <= scene_art.W and y + h <= scene_art.H, (building, name))

    def test_no_overlay_before_action(self):
        for seed in range(40):
            state = viewing_state(seed=seed)
            self.assertEqual(viewing.public_view(state)["scene"]["overlays"], [])

    def test_overlays_only_for_done_actions(self):
        for seed in range(40):
            state = viewing_state(seed=seed)
            done = []
            for action in ["check_walls", "check_hallway", "read_contract"]:
                state = observe(state, action)[1]
                done.append(action)
                overlays = viewing.public_view(state)["scene"]["overlays"]
                with self.subTest(seed=seed, action=action):
                    self.assertEqual({o["action"] for o in overlays}, set(done))   # 每個做過的動作至少一筆
                    for o in overlays:
                        self.assertEqual(set(o), {"action", "layer", "scene", "x", "y", "w", "h"})
                        self.assertTrue(o["layer"] == "clean" or f"{o['layer']}.svg" in SPRITES)

    def test_ok_and_risk_versions_look_alike_in_structure(self):
        """沒問題的版本也會回傳圖層（或 clean），不能從「有沒有圖層」判斷。"""
        for key, variants in RISK_VARIANTS.items():
            for index in range(len(variants)):
                scenario = {**CLASSIC, "risks": {**CLASSIC["risks"], key: index}}
                if index in BUILDINGS[CLASSIC["building"]].get("exclude", {}).get(key, []):
                    continue
                state = viewing_state(scenario)
                for action in viewing.ACTIONS:
                    if viewing.action_status(state, action)[0]:
                        state = observe(state, action)[1]
                overlays = viewing.public_view(state)["scene"]["overlays"]
                with self.subTest(key=key, index=index):
                    self.assertEqual({o["action"] for o in overlays}, set(state["done_actions"]))

    def test_time_effect_is_public_slot_info(self):
        state = viewing_state()
        time = viewing.public_view(state)["scene"]["time"]
        self.assertEqual(time["period"], state["slot"]["kind"])
        self.assertEqual(time["rain"], state["slot"]["weather"] == "rain")
        self.assertEqual(set(time["window"]), {"x", "y", "w", "h"})


class SceneViewTest(unittest.TestCase):
    def test_no_scene_before_viewing(self):
        state = fresh_state()
        self.assertIsNone(viewing.public_view(state)["scene"])
        self.assertIsNone(viewing.public_view(start_scheduling(state)[1])["scene"])

    def test_street_hidden_until_walk_around(self):
        for seed in range(60):
            state = viewing_state(seed=seed)
            with self.subTest(seed=seed):
                scene = viewing.public_view(state)["scene"]
                self.assertIsNone(scene["images"]["street"])
                self.assertNotIn("street_", json.dumps(viewing.public_view(state)))
                for action in viewing.ACTIONS:
                    if action != viewing.STREET_ACTION:
                        state = observe(state, action)[1]
                self.assertNotIn("street_", json.dumps(viewing.public_view(state)))

    def test_street_after_walk_around(self):
        for index, variant in enumerate(RISK_VARIANTS["surroundings"]):
            scenario = {**CLASSIC, "risks": {**CLASSIC["risks"], "surroundings": index}}
            if index in BUILDINGS[CLASSIC["building"]].get("exclude", {}).get("surroundings", []):
                continue
            state = observe(viewing_state(scenario), viewing.STREET_ACTION)[1]
            with self.subTest(index=index):
                self.assertEqual(viewing.public_view(state)["scene"]["images"]["street"],
                                 f"{viewing.SCENE_DIR}{variant['street']}.svg")

    def test_scene_same_for_every_variant_of_a_building(self):
        """同一棟建物、還沒下樓時，場景資料都一樣（不能從圖推測風險版本）。"""
        for building in BUILDINGS:
            seen = set()
            for key, variants in RISK_VARIANTS.items():
                for index in range(len(variants)):
                    scenario = {**CLASSIC, "building": building, "risks": {**CLASSIC["risks"], key: index}}
                    seen.add(json.dumps(viewing.public_view(viewing_state(scenario))["scene"], sort_keys=True))
            self.assertEqual(len(seen), 1, building)

    def test_images_exist_and_are_served(self):
        client = TestClient(web.create_app(provider=None, mode_text="規則模式（測試）"))
        state = observe(viewing_state(), viewing.STREET_ACTION)[1]
        for url in viewing.public_view(state)["scene"]["images"].values():
            with self.subTest(url=url):
                res = client.get(url)
                self.assertEqual(res.status_code, 200)
                self.assertIn("svg", res.headers["content-type"])


if __name__ == "__main__":
    unittest.main()
