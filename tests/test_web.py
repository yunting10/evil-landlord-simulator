"""V0.6 階段 1：HTML 介面後端（web.py）的離線測試。

一律用 create_app(provider=None)＝規則模式，不讀 .env、不連網。
重點：API 流程、輸入防呆、session 互不影響、所有遊戲中的回應都不含隱藏資訊。
"""
import json
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

import engine
import viewing
import web
from engine import MAX_INPUT_LENGTH, MSG_EMPTY, MSG_FINISHED, MSG_TOO_LONG
from scenario import BUILDINGS, CLASSIC, LISTINGS, PERSONAS, RISK_VARIANTS, listing_info

ALL_TRUTHS = [v["truth"] for variants in RISK_VARIANTS.values() for v in variants]
# 「二房東」是房東自己會講的身分（日常資料「你是屋主嗎」），不算隱藏資訊
HIDDEN_PERSONA_NAMES = [p["name"] for p in PERSONAS.values() if p["name"] != "二房東"]
HIDDEN_KEYS = {"scenario", "risks", "truth", "persona", "asked", "evidence", "decision", "messages"}
RISK_QUESTIONS = ["電費怎麼算？", "下雨會漏水嗎？", "隔音好嗎？", "附近吵嗎？", "隔壁住什麼人？",
                  "押金會退嗎？", "合約可以先看嗎？", "設備壞了誰修？"]
LISTING_KEYS = {"title", "name", "kind", "rent", "deposit", "size", "floor", "type", "area", "equipment",
                "includes", "extras", "tags"}
STATIC = Path(web.__file__).with_name("static")
ALL_CLUE_TEXTS = {c["text"] for entries in viewing.CLUES.values() for _, _, clues in entries for c in clues}


def make_client(store=None):
    return TestClient(web.create_app(provider=None, mode_text="規則模式（測試）", store=store))


def keys_of(obj):
    if isinstance(obj, dict):
        return set(obj) | set().union(*(keys_of(v) for v in obj.values()))
    if isinstance(obj, list):
        return set().union(*(keys_of(v) for v in obj)) if obj else set()
    return set()


class LeakCheck:
    """收集遊戲中（非報告頁）的所有回應，檢查不含隱藏資訊。"""

    def assert_clean(self, test, response):
        text = response.text
        for truth in ALL_TRUTHS:
            test.assertNotIn(truth, text)
        for name in HIDDEN_PERSONA_NAMES:
            test.assertNotIn(name, text)
        test.assertNotIn("本次看屋報告", text)
        seen = " ".join(response.json().get("viewing", {}).get("notebook", []))
        for clue in ALL_CLUE_TEXTS:      # 沒看到的線索不能出現
            if clue not in seen:
                test.assertNotIn(clue, text)
        test.assertNotIn("這次的真相", text)
        test.assertFalse(keys_of(response.json()) & HIDDEN_KEYS, keys_of(response.json()) & HIDDEN_KEYS)


class WebFlowTest(unittest.TestCase):
    def setUp(self):
        self.client = make_client()

    def test_pages_served(self):
        for path in ["/", "/report", "/static/style.css", "/static/app.js", "/static/report.js"]:
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_report_is_inside_the_page(self):
        """報告改成首頁內切換：/report 導回 /#report，不再另開分頁。"""
        res = self.client.get("/report", follow_redirects=False)
        self.assertEqual((res.status_code, res.headers["location"]), (307, "/#report"))
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        for element_id in ["report-view", "report-houses", "report-back", "pane-scene", "side-tabs"]:
            self.assertIn(f'id="{element_id}"', html)
        self.assertFalse((STATIC / "report.html").exists())
        for name in ("index.html", "app.js", "report.js"):
            self.assertNotIn('target="_blank"', (STATIC / name).read_text(encoding="utf-8"), name)
            self.assertNotIn(".target =", (STATIC / name).read_text(encoding="utf-8"), name)

    def test_state_creates_session_cookie(self):
        res = self.client.get("/api/game/state")
        self.assertEqual(res.status_code, 200)
        self.assertIn(web.COOKIE_NAME, res.cookies)
        data = res.json()
        self.assertEqual(data["house_no"], 1)
        self.assertFalse(data["finished"])
        self.assertEqual(set(data["listing"]), LISTING_KEYS)
        self.assertEqual(len(data["chat"]), 1)               # 房東開場白
        self.assertEqual(data["chat"][0]["role"], "assistant")
        self.assertFalse(data["chat"][0]["text"].startswith("**"))   # 前綴已拿掉
        self.assertEqual(data["senior"], [])
        self.assertIsNone(data["last_settled"])

    def test_same_cookie_keeps_game(self):
        first = self.client.get("/api/game/state").json()
        self.client.post("/api/game/message", json={"text": "電費怎麼算？"})
        again = self.client.get("/api/game/state").json()
        self.assertEqual(again["listing"], first["listing"])
        self.assertEqual(len(again["chat"]), 3)

    def test_message_to_landlord(self):
        self.client.get("/api/game/state")
        res = self.client.post("/api/game/message", json={"text": "電費怎麼算？"})
        self.assertEqual(res.status_code, 200)
        chat = res.json()["chat"]
        self.assertEqual(chat[-2], {"role": "user", "text": "電費怎麼算？"})
        self.assertEqual(chat[-1]["role"], "assistant")

    def test_status_hides_progress(self):
        """遊戲中不顯示「已問到幾類」。"""
        self.client.get("/api/game/state")
        status = self.client.post("/api/game/message", json={"text": "電費怎麼算？"}).json()["status"]
        self.assertNotIn("已問到", status)
        self.assertNotIn("/6", status)

    def test_empty_and_too_long_rejected(self):
        before = self.client.get("/api/game/state").json()["chat"]
        for text, msg in [("", MSG_EMPTY), ("   ", MSG_EMPTY), ("長" * (MAX_INPUT_LENGTH + 1), MSG_TOO_LONG)]:
            res = self.client.post("/api/game/message", json={"text": text})
            self.assertEqual(res.status_code, 400)
            self.assertEqual(res.json()["error"], msg)
            self.assertEqual(res.json()["chat"], before)

    def test_senior_private(self):
        self.client.get("/api/game/state")
        res = self.client.post("/api/senior", json={"text": "押金最多收幾個月？"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(len(data["chat"]), 1)               # 房東那邊沒有多任何訊息
        self.assertEqual(data["senior"][0], {"role": "user", "text": "押金最多收幾個月？"})
        self.assertEqual(data["senior"][-1]["role"], "assistant")

    def test_senior_blank_gives_tip(self):
        self.client.get("/api/game/state")
        data = self.client.post("/api/senior", json={"text": ""}).json()
        self.assertEqual(len(data["senior"]), 1)
        self.assertEqual(data["senior"][0]["role"], "assistant")

    def test_senior_too_long(self):
        self.client.get("/api/game/state")
        res = self.client.post("/api/senior", json={"text": "長" * (MAX_INPUT_LENGTH + 1)})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["senior"], [])

    def test_decline_moves_to_next_house(self):
        self.client.get("/api/game/state")
        self.client.post("/api/game/message", json={"text": "電費怎麼算？"})
        res = self.client.post("/api/game/decline", json={"text": "我再想想，謝謝"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["house_no"], 2)
        self.assertFalse(data["finished"])
        self.assertEqual(len(data["chat"]), 1)               # 新一間只有開場白
        self.assertEqual(data["last_settled"]["house_no"], 1)
        self.assertTrue(data["last_settled"]["declined"])
        self.assertEqual(data["settled_count"], 1)
        houses = self.client.get("/api/report").json()["houses"]
        self.assertEqual(len(houses), 1)
        self.assertTrue(houses[0]["declined"])
        self.assertEqual(houses[0]["decision"], "decline")
        self.assertEqual(len(houses[0]["items"]), 8)
        self.assertEqual(data["last_settled"]["summary"], houses[0]["review"]["short"])

    def test_decline_reason_too_long(self):
        self.client.get("/api/game/state")
        res = self.client.post("/api/game/decline", json={"text": "長" * (MAX_INPUT_LENGTH + 1)})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["house_no"], 1)
        self.assertEqual(self.client.get("/api/report").json()["houses"], [])

    def test_finish_then_blocked(self):
        self.client.get("/api/game/state")
        res = self.client.post("/api/game/finish")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["finished"])
        for path, body in [("/api/game/message", {"text": "電費？"}), ("/api/senior", {"text": "嗨"}),
                           ("/api/game/decline", {"text": ""})]:
            res = self.client.post(path, json=body)
            self.assertEqual(res.status_code, 400, path)
            self.assertEqual(res.json()["error"], MSG_FINISHED)
        self.assertEqual(self.client.post("/api/game/finish").status_code, 400)
        houses = self.client.get("/api/report").json()["houses"]
        self.assertEqual(len(houses), 1)                      # 重複結束不會多一份報告
        self.assertFalse(houses[0]["declined"])

    def test_new_round_resets(self):
        self.client.get("/api/game/state")
        self.client.post("/api/game/decline", json={"text": ""})
        self.client.post("/api/game/finish")
        data = self.client.post("/api/game/new").json()
        self.assertEqual(data["house_no"], 1)
        self.assertFalse(data["finished"])
        self.assertIsNone(data["last_settled"])
        self.assertEqual(self.client.get("/api/report").json()["houses"], [])

    def test_report_empty_before_settle(self):
        self.client.get("/api/game/state")
        self.client.post("/api/game/message", json={"text": "電費怎麼算？"})
        self.assertEqual(self.client.get("/api/report").json(), {"houses": [], "feedback": []})

    def test_sessions_isolated(self):
        other = make_client()
        self.client.get("/api/game/state")
        other.get("/api/game/state")
        self.client.post("/api/game/message", json={"text": "電費怎麼算？"})
        self.client.post("/api/game/finish")
        other_view = other.get("/api/game/state").json()
        self.assertEqual(len(other_view["chat"]), 1)
        self.assertFalse(other_view["finished"])
        self.assertEqual(other.get("/api/report").json()["houses"], [])

    def test_shared_store_two_cookies(self):
        """同一個伺服器、兩個不同 cookie。"""
        store = web.SessionStore()
        a, b = make_client(store), make_client(store)
        a.get("/api/game/state")
        b.get("/api/game/state")
        self.assertEqual(len(store), 2)
        a.post("/api/game/decline", json={"text": ""})
        self.assertEqual(a.get("/api/game/state").json()["house_no"], 2)
        self.assertEqual(b.get("/api/game/state").json()["house_no"], 1)

    def test_busy_session_rejected(self):
        store = web.SessionStore()
        client = make_client(store)
        sid = client.get("/api/game/state").cookies[web.COOKIE_NAME]
        session = store._sessions[sid]
        session.lock.acquire()
        try:
            res = client.post("/api/game/message", json={"text": "電費怎麼算？"})
            self.assertEqual(res.status_code, 429)
            self.assertEqual(res.json(), {"error": web.MSG_BUSY})
        finally:
            session.lock.release()
        self.assertEqual(len(client.get("/api/game/state").json()["chat"]), 1)

    def test_expired_session_replaced(self):
        store = web.SessionStore(ttl=-1)    # 立刻過期
        client = make_client(store)
        first = client.get("/api/game/state").cookies[web.COOKIE_NAME]
        res = client.get("/api/game/state")
        self.assertIn(web.COOKIE_NAME, res.cookies)
        self.assertNotEqual(res.cookies[web.COOKIE_NAME], first)
        self.assertEqual(len(store), 1)

    def test_unknown_cookie_gets_new_session(self):
        client = make_client()
        client.cookies.set(web.COOKIE_NAME, "not-a-real-session")
        res = client.get("/api/game/state")
        self.assertEqual(res.status_code, 200)
        self.assertNotEqual(res.cookies[web.COOKIE_NAME], "not-a-real-session")

    def test_cookie_httponly(self):
        header = self.client.get("/api/game/state").headers["set-cookie"].lower()
        self.assertIn("httponly", header)
        self.assertIn("samesite=lax", header)


class ViewingApiTest(unittest.TestCase):
    """V0.6 階段 4：看屋 API。"""

    def setUp(self):
        self.store = web.SessionStore()
        self.client = make_client(self.store)
        self.client.get("/api/game/state")

    def post(self, path, body=None):
        return self.client.post(path, json=body) if body is not None else self.client.post(path)

    def test_full_viewing_flow(self):
        data = self.client.get("/api/game/state").json()
        self.assertEqual(data["viewing"]["phase"], "listing")
        building = next(b for b in BUILDINGS if LISTINGS[b]["title"] == data["listing"]["title"])   # 每局隨機
        data = self.post("/api/game/schedule").json()
        self.assertEqual(data["viewing"]["phase"], "scheduling")
        self.assertEqual(len(data["viewing"]["slots"]), 3)
        data = self.post("/api/game/slot", {"index": 0}).json()
        v = data["viewing"]
        self.assertEqual((v["phase"], v["time_left"], len(v["actions"])), ("viewing", 20, len(viewing.actions_of(building))))
        self.assertTrue(v["slot"])
        data = self.post("/api/game/observe", {"action": "walk_around"}).json()
        self.assertEqual(data["viewing"]["time_left"], 18)
        self.assertEqual(len(data["viewing"]["notebook"]), 1)
        observes = [b for b in data["chat"] if b["role"] == "observe"]
        self.assertEqual(len(observes), 1)
        self.assertFalse(observes[0]["text"].startswith("**"))
        self.assertIn("18", data["status"])
        data = self.post("/api/game/message", {"text": "電費怎麼算？"}).json()
        self.assertEqual(data["viewing"]["time_left"], 17.5)
        self.assertNotIn("已問到", data["status"])
        data = self.post("/api/game/end-viewing").json()
        self.assertEqual(data["viewing"]["phase"], "deciding")
        self.assertEqual(data["viewing"]["actions"], [])
        self.assertEqual(len(data["viewing"]["notebook"]), 1)      # 看完後筆記還在
        data = self.post("/api/game/accept", {"text": "我決定租了"}).json()
        self.assertTrue(data["finished"])
        houses = self.client.get("/api/report").json()["houses"]
        self.assertEqual([h["decision"] for h in houses], ["accept"])

    def test_viewing_errors(self):
        for path, body in [("/api/game/observe", {"action": "listen"}), ("/api/game/slot", {"index": 0}),
                           ("/api/game/end-viewing", None), ("/api/game/accept", {"text": ""})]:
            res = self.post(path, body)
            self.assertEqual(res.status_code, 400, path)
            self.assertEqual(res.json()["viewing"]["phase"], "listing")
        self.post("/api/game/schedule")
        self.assertEqual(self.post("/api/game/schedule").status_code, 400)
        res = self.post("/api/game/slot", {"index": 5})
        self.assertEqual((res.status_code, res.json()["error"]), (400, engine.MSG_BAD_SLOT))
        self.assertEqual(self.post("/api/game/slot", {"index": "早上"}).status_code, 422)
        self.post("/api/game/slot", {"index": 1})
        res = self.post("/api/game/observe", {"action": "fly"})
        self.assertEqual((res.status_code, res.json()["error"]), (400, engine.MSG_BAD_ACTION))
        self.post("/api/game/observe", {"action": "listen"})
        res = self.post("/api/game/observe", {"action": "listen"})
        self.assertEqual((res.status_code, res.json()["error"]), (400, engine.MSG_ACTION_DONE))
        self.assertEqual(res.json()["viewing"]["time_left"], 19)

    def test_not_enough_time_rejected(self):
        self.post("/api/game/schedule")
        self.post("/api/game/slot", {"index": 0})
        session = next(iter(self.store._sessions.values()))
        session.state["time_left"] = 1
        res = self.post("/api/game/observe", {"action": "walk_around"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("只剩 1 分鐘", res.json()["error"])
        actions = {a["id"]: a for a in res.json()["viewing"]["actions"]}
        self.assertFalse(actions["walk_around"]["available"])

    def test_time_runs_out_goes_to_deciding(self):
        self.post("/api/game/schedule")
        self.post("/api/game/slot", {"index": 0})
        for action in viewing.ACTIONS:
            data = self.post("/api/game/observe", {"action": action}).json()
        self.assertEqual(data["viewing"]["phase"], "deciding")
        self.assertEqual(data["viewing"]["time_left"], 0)

    def test_decline_while_deciding_goes_next_house(self):
        self.post("/api/game/schedule")
        self.post("/api/game/slot", {"index": 0})
        self.post("/api/game/end-viewing")
        data = self.post("/api/game/decline", {"text": ""}).json()
        self.assertEqual(data["house_no"], 2)
        self.assertEqual(data["viewing"]["phase"], "listing")
        self.assertEqual(data["viewing"]["notebook"], [])
        houses = self.client.get("/api/report").json()["houses"]
        self.assertEqual(houses[0]["decision"], "decline")

    def test_senior_free_during_viewing(self):
        self.post("/api/game/schedule")
        self.post("/api/game/slot", {"index": 0})
        data = self.post("/api/senior", {"text": "這間怎麼樣"}).json()
        self.assertEqual(data["viewing"]["time_left"], 20)


class NoLeakTest(unittest.TestCase, LeakCheck):
    def play(self, client, responses):
        responses.append(client.get("/api/game/state"))
        for q in RISK_QUESTIONS:
            for text in [q, q, "可以給我看證明嗎？"]:     # 問、追問、要求證明
                responses.append(client.post("/api/game/message", json={"text": text}))
        responses.append(client.post("/api/senior", json={"text": ""}))
        responses.append(client.post("/api/senior", json={"text": "還有什麼該問的？"}))
        self.view_house(client, responses, actions=list(viewing.ACTIONS)[:6])
        responses.append(client.post("/api/game/decline", json={"text": ""}))
        responses.append(client.post("/api/game/message", json={"text": "會漏水嗎？"}))
        self.view_house(client, responses, actions=list(viewing.ACTIONS)[6:], slot=2)
        responses.append(client.post("/api/game/accept", json={"text": ""}))
        responses.append(client.get("/api/game/state"))

    def view_house(self, client, responses, actions, slot=0):
        responses.append(client.post("/api/game/schedule"))
        responses.append(client.post("/api/game/slot", json={"index": slot}))
        for action in actions:
            responses.append(client.post("/api/game/observe", json={"action": action}))
        responses.append(client.post("/api/game/message", json={"text": "這邊晚上吵嗎？"}))
        responses.append(client.post("/api/game/end-viewing"))

    def test_fixed_seed_no_leak(self):
        with mock.patch.object(web, "reset", lambda seed=None, house_no=1, demo=False: engine.reset(seed=1, house_no=house_no)):
            responses = []
            self.play(make_client(), responses)
        for res in responses:
            self.assert_clean(self, res)

    def test_many_seeds_no_leak(self):
        for seed in range(40):
            def seeded_reset(seed_=None, house_no=1, demo=False, _s=seed):
                return engine.reset(seed=_s * 100 + house_no, house_no=house_no)
            with self.subTest(seed=seed), mock.patch.object(web, "reset", seeded_reset):
                responses = []
                self.play(make_client(), responses)
                for res in responses:
                    self.assert_clean(self, res)

    def test_report_only_after_settle_has_truth(self):
        """真相只在報告頁、而且只在結算後出現。"""
        client = make_client()
        client.get("/api/game/state")
        self.assertEqual(client.get("/api/report").json()["houses"], [])
        client.post("/api/game/finish")
        house = client.get("/api/report").json()["houses"][0]
        self.assertTrue(all(item["truth"] for item in house["items"]))
        self.assertIn("persona", house)


class ListingTest(unittest.TestCase):
    def test_every_building_has_listing(self):
        self.assertEqual(set(LISTINGS), set(BUILDINGS))

    def test_listing_whitelist_and_clean(self):
        for building in BUILDINGS:
            state = engine.fresh_state({**CLASSIC, "building": building})
            info = listing_info(state)
            self.assertEqual(set(info), LISTING_KEYS)
            self.assertEqual(info["rent"], BUILDINGS[building]["rents"][CLASSIC["price"]])
            text = json.dumps(info, ensure_ascii=False)
            for truth in ALL_TRUTHS:
                self.assertNotIn(truth, text)
            self.assertNotIn("號", info["area"])           # 不寫門牌

    def test_listing_is_copy(self):
        state = engine.fresh_state()
        listing_info(state)["tags"].append("x")
        self.assertNotIn("x", listing_info(state)["tags"])


class StaticFilesTest(unittest.TestCase):
    def test_no_external_resources(self):
        """頁面不依賴外部 CDN、字型或圖片。"""
        for path in (p for p in STATIC.rglob("*") if p.suffix in (".html", ".js", ".css", ".svg")):
            text = path.read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")   # SVG 命名空間只是名稱，不會連線
            self.assertNotIn("http://", text, path.name)
            self.assertNotIn("https://", text, path.name)
            self.assertNotIn("@import", text, path.name)

    def test_pages_do_not_inject_html(self):
        """對話一律用 textContent 顯示。"""
        app_js = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", app_js)

    def test_page_has_viewing_controls(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        for element_id in ["schedule", "slot-cards", "view-bar", "end-viewing", "accept", "decline-decide",
                           "view-panel", "scene", "hotspots", "scene-tools", "scene-touch", "downstairs"]:
            self.assertIn(f'id="{element_id}"', html)
        self.assertNotIn('id="finish"', html)     # 新介面改成「看完 → 決定」，不再有結束看屋按鈕


class ImportTest(unittest.TestCase):
    def test_import_does_not_create_provider(self):
        """import web 不讀 .env、不建立 provider（避免測試時連到 Groq／Claude）。"""
        self.assertFalse(hasattr(web, "PROVIDER"))
        self.assertFalse(hasattr(web, "app"))


if __name__ == "__main__":
    unittest.main()
