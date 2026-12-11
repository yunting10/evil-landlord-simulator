"""現場看屋畫面：聲音示意（聽聲音、時間事件）。離線。"""
import json
import unittest
from unittest import mock

from fastapi.testclient import TestClient

import engine
import scene_art
import viewing
import web
from engine import choose_slot, fresh_state, new_game, observe, start_scheduling, submit
from scenario import BUILDINGS, CLASSIC, RISK_VARIANTS

LISTEN_CLUES = [clue for entries in viewing.CLUES.values() for _, _, clues in entries
                for clue in clues if clue["action"] == "listen"]
RAILWAY = next(i for i, v in enumerate(RISK_VARIANTS["surroundings"]) if "鐵路平交道" in v["truth"])
EVENING = {"kind": "weekday_evening", "day": "週三", "time": "傍晚 6:30", "weather": "sunny"}


def viewing_state(scenario=None, seed=None):
    state = new_game(seed) if seed is not None else fresh_state(scenario)
    return choose_slot(start_scheduling(state)[1], 0)[1]


def scenario_with(slot=EVENING, **risks):
    return {**CLASSIC, "risks": {**CLASSIC["risks"], **risks}, "slots": [slot]}


def spend(state, minutes):
    """一直講話到看屋經過 minutes 分鐘（每句 0.5 分鐘）。"""
    while viewing.TOTAL_MINUTES - state["time_left"] < minutes and state["phase"] == "viewing":
        state = submit("你好", state)[1]
    return state


def public_text(state):
    return json.dumps({"view": viewing.public_view(state),
                       "messages": [m["content"] for m in state["messages"]]}, ensure_ascii=False)


class SoundDataTest(unittest.TestCase):
    def test_every_listen_clue_has_a_source(self):
        for clue in LISTEN_CLUES:
            with self.subTest(text=clue["text"]):
                direction, sound_id = clue["sound"]
                self.assertIn(direction, scene_art.SOUND_DIRECTIONS)
                self.assertRegex(sound_id, r"^[a-z_]+$")
        for direction, _, _ in viewing.AMBIENT_EVENTS:
            self.assertIn(direction, scene_art.SOUND_DIRECTIONS)

    def test_points_inside_room(self):
        for building in BUILDINGS:
            for direction, (x, y) in scene_art.sound_points(building).items():
                self.assertTrue(0 < x < scene_art.W and 0 < y < scene_art.H, (building, direction))


class ListenTest(unittest.TestCase):
    def test_no_sounds_before_listening(self):
        for seed in range(30):
            self.assertEqual(viewing.public_view(viewing_state(seed=seed))["scene"]["sounds"], [])

    def test_listen_shows_bubbles_with_whitelisted_fields(self):
        state = observe(viewing_state(scenario_with(surroundings=RAILWAY)), "listen")[1]
        sounds = viewing.public_view(state)["scene"]["sounds"]
        self.assertTrue(any("平交道" in s["text"] for s in sounds))
        for s in sounds:
            self.assertEqual(set(s), {"id", "source", "text", "x", "y"})
            self.assertEqual(s["source"], "listen")
        self.assertNotIn("railway_crossing", public_text(state))      # sound_id 不送到瀏覽器

    def test_listen_always_gives_at_least_one_bubble(self):
        """沒聽到特別的聲音也有一句一般描述（有問題、沒問題的版本結構一樣）。"""
        for seed in range(40):
            state = observe(viewing_state(seed=seed), "listen")[1]
            with self.subTest(seed=seed):
                self.assertGreaterEqual(len(viewing.public_view(state)["scene"]["sounds"]), 1)


class TimedEventTest(unittest.TestCase):
    def test_same_seed_same_event(self):
        for seed in range(20):
            self.assertEqual(viewing_state(seed=seed)["timed_event"], viewing_state(seed=seed)["timed_event"])

    def test_every_viewing_has_one_event_in_range(self):
        for seed in range(40):
            event = viewing_state(seed=seed)["timed_event"]
            with self.subTest(seed=seed):
                self.assertEqual(set(event), {"minute", "risk", "text", "key", "direction", "sound_id", "fired"})
                self.assertTrue(viewing.EVENT_MINUTES[0] <= event["minute"] <= viewing.EVENT_MINUTES[1])
                self.assertFalse(event["fired"])

    def test_problem_sound_preferred(self):
        event = viewing_state(scenario_with(surroundings=RAILWAY))["timed_event"]
        self.assertIsNotNone(event["risk"])
        self.assertTrue(event["key"])

    def test_not_sent_before_due(self):
        for seed in range(40):
            state = viewing_state(seed=seed)
            event = state["timed_event"]
            state = spend(state, event["minute"] - 1)
            with self.subTest(seed=seed):
                self.assertFalse(state["timed_event"]["fired"])
                self.assertNotIn(engine.TIMED_PREFIX, public_text(state))
                self.assertNotIn('"minute"', json.dumps(viewing.public_view(state)))

    def test_fires_once_after_due(self):
        for seed in range(40):
            state = viewing_state(seed=seed)
            state = spend(state, state["timed_event"]["minute"])
            state = spend(state, state["timed_event"]["minute"] + 3)
            with self.subTest(seed=seed):
                notes = [n for n in state["notebook"] if n["action"] == "timed"]
                self.assertEqual(len(notes), 1)
                self.assertEqual(public_text(state).count(engine.TIMED_PREFIX), 2)   # 一次在筆記、一次在對話
                timed = [s for s in viewing.public_view(state)["scene"]["sounds"] if s["source"] == "timed"]
                self.assertEqual(len(timed), 1)

    def test_problem_event_counts_as_heard_once(self):
        state = viewing_state(scenario_with(surroundings=RAILWAY))
        risk = state["timed_event"]["risk"]
        state = spend(state, state["timed_event"]["minute"])
        self.assertTrue(state["seen_keys"].get(risk))
        state = observe(state, "listen")[1]                         # 再聽一次同樣的聲音，報告只記一次
        texts = [c["text"] for c in state["seen_clues"]]
        self.assertEqual(len(texts), len(set(texts)))

    def test_no_event_after_viewing_ends(self):
        state = viewing_state(seed=3)
        state = engine.end_viewing(state)[1]
        for _ in range(30):
            state = submit("還有一個問題", state)[1]
        self.assertFalse(state["timed_event"]["fired"])
        self.assertNotIn(engine.TIMED_PREFIX, public_text(state))

    def test_web_response_has_no_hidden_event(self):
        scenario = scenario_with(surroundings=RAILWAY)
        with mock.patch.object(web, "reset", lambda *a, **k: ([], engine.fresh_state(scenario), "", None)):
            client = TestClient(web.create_app(provider=None, mode_text="規則模式（測試）"))
            client.get("/api/game/state")
            client.post("/api/game/schedule")
            res = client.post("/api/game/slot", json={"index": 0})
        text = res.text
        for word in ("timed_event", "sound_id", "railway_crossing", engine.TIMED_PREFIX, "平交道"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
