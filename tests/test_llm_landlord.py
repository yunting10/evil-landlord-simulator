"""LLM 房東離線測試：只用 MockProvider，不連網。"""
import unittest

from engine import (LANDLORD_PREFIX, RISKS, finish, found_topics, fresh_state, new_game,
                    risk_info, senior_help, submit)
from scenario import CLASSIC, persona_of, property_info
from llm_landlord import (HISTORY_LIMIT, MAX_REPLY_LENGTH, build_messages, build_system_prompt,
                          clean_reply)
from providers import MockProvider, ProviderError, RateLimitError


def last_content(state):
    return state["messages"][-1]["content"]


def classic(key):
    """經典情境（fresh_state 預設）的風險資料。"""
    return risk_info(fresh_state(), key)


class TestPrompt(unittest.TestCase):
    def test_system_prompt_contains_all_truths(self):
        prompt = build_system_prompt()
        for key in RISKS:
            with self.subTest(risk=key):
                self.assertIn(classic(key)["truth"], prompt)
        self.assertIn("月租 7,500 元", prompt)
        self.assertIn("不可否認", prompt)

    def test_prompt_follows_this_games_scenario(self):
        for seed in range(20):
            state = new_game(seed)
            prompt = build_messages(state)[0]["content"]
            with self.subTest(seed=seed):
                self.assertIn(persona_of(state)["style"], prompt)
                self.assertIn(property_info(state), prompt)
                for key in RISKS:
                    info = risk_info(state, key)
                    self.assertIn(info["truth"], prompt)
                    label = "【缺點】" if info["kind"] == "risk" else "【沒問題】"
                    self.assertIn(f"{info['name']}{label}", prompt)

    def test_turn_note_ok_variant_answers_plainly(self):
        scenario = {**CLASSIC, "risks": {**CLASSIC["risks"], "leak": 2}}   # 漏水這項沒問題
        provider = MockProvider(responses=["嗯"])
        submit("會漏水嗎", fresh_state(scenario), provider)
        self.assertIn("這項沒問題，大方照實回答", provider.calls[0][0]["content"])

    def test_turn_note_first_time_and_followup(self):
        provider = MockProvider(responses=["嗯"])
        state = submit("電費怎麼算", fresh_state(), provider)[1]
        state = submit("有獨立電表嗎", state, provider)[1]
        first, second = provider.calls[0][0]["content"], provider.calls[1][0]["content"]
        self.assertIn("電費計算」（第一次問", first)
        self.assertIn("電費計算」（第 2 次追問", second)

    def test_turn_note_unrelated(self):
        provider = MockProvider(responses=["嗯"])
        submit("你好", fresh_state(), provider)
        note = provider.calls[0][0]["content"].split("【本回合內部提示")[1]
        self.assertIn("沒有問到上面兩份資料", note)
        self.assertIn("不要說要再確認", note)

    def test_turn_note_detail(self):
        provider = MockProvider(responses=["嗯"])
        submit("洗衣機要付費嗎", fresh_state(), provider)
        note = provider.calls[0][0]["content"].split("【本回合內部提示")[1]
        self.assertIn("日常資料「洗衣與晾衣」", note)
        self.assertNotIn("固定事實", note)   # 洗衣機不再被當成「設備與修繕」要含糊帶過

    def test_system_prompt_contains_details_and_rules(self):
        from property_details import DETAILS
        prompt = build_system_prompt()
        for item in DETAILS.values():
            self.assertIn(item["answer"], prompt)
        self.assertIn("不可以宣稱「政府規定」", prompt)
        self.assertIn("不可以說「我再確認一下」", prompt)

    def test_messages_exclude_senior_and_strip_prefix(self):
        state = submit("下雨會漏水嗎", fresh_state())[1]
        state = senior_help(state)[1]
        state = submit("那隔音呢", state)[1]
        messages = build_messages(state)
        self.assertEqual(messages[0]["role"], "system")
        contents = [m["content"] for m in messages[1:]]
        self.assertFalse(any("學長姐" in c for c in contents))
        self.assertFalse(any(c.startswith(LANDLORD_PREFIX) for c in contents))
        self.assertEqual([m["role"] for m in messages[1:]],
                         ["assistant", "user", "assistant", "user", "assistant"])

    def test_history_limit(self):
        state = fresh_state()
        for i in range(20):
            state = submit(f"問題{i}", state)[1]
        self.assertEqual(len(build_messages(state)), HISTORY_LIMIT + 1)

    def test_clean_reply(self):
        self.assertEqual(clean_reply("  房東：電費六塊啦  "), "電費六塊啦")
        self.assertEqual(clean_reply("**房東：** 好啦"), "好啦")
        self.assertEqual(clean_reply(None), "")
        long = clean_reply("啦" * (MAX_REPLY_LENGTH + 50))
        self.assertEqual(len(long), MAX_REPLY_LENGTH + 1)
        self.assertTrue(long.endswith("…"))


class TestSubmitWithProvider(unittest.TestCase):
    def test_uses_provider_reply_and_keeps_scoring(self):
        provider = MockProvider(responses=["房東：電費喔，跟大家一樣啦。"])
        _, state, status, _ = submit("電費怎麼算？", fresh_state(), provider)
        self.assertEqual(last_content(state), f"{LANDLORD_PREFIX}電費喔，跟大家一樣啦。")
        self.assertEqual(found_topics(state), ["electricity"])
        self.assertIn("1/8", status)
        self.assertNotIn("改用", status)   # 出錯時狀態列會寫「…改用規則／預設…」

    def test_provider_sees_latest_user_message(self):
        provider = MockProvider(responses=["嗯"])
        submit("押金會退嗎", fresh_state(), provider)
        self.assertEqual(provider.calls[0][-1], {"role": "user", "content": "押金會退嗎"})

    def test_rate_limit_falls_back_to_rules(self):
        provider = MockProvider(error=RateLimitError("Groq 請求過於頻繁（429）"))
        _, state, status, _ = submit("下雨會漏水嗎", fresh_state(), provider)
        self.assertEqual(last_content(state), f"{LANDLORD_PREFIX}{classic('leak')['reply']}")
        self.assertIn("429", status)
        self.assertIn("改用規則回覆", status)
        self.assertEqual(found_topics(state), ["leak"])

    def test_provider_error_falls_back(self):
        provider = MockProvider(error=ProviderError("無法連線到 Groq"))
        _, state, status, _ = submit("隔音好嗎", fresh_state(), provider)
        self.assertIn(classic("noise")["reply"], last_content(state))
        self.assertIn("無法連線", status)

    def test_unexpected_exception_does_not_crash(self):
        provider = MockProvider(error=RuntimeError("boom"))
        with self.assertLogs("llm_landlord", level="ERROR"):
            _, state, status, _ = submit("隔音好嗎", fresh_state(), provider)
        self.assertIn(classic("noise")["reply"], last_content(state))
        self.assertIn("未預期錯誤", status)

    def test_empty_reply_falls_back(self):
        provider = MockProvider(responses=["   "])
        _, state, status, _ = submit("隔音好嗎", fresh_state(), provider)
        self.assertIn(classic("noise")["reply"], last_content(state))
        self.assertIn("空白", status)

    def test_provider_not_called_for_invalid_input_or_finished(self):
        provider = MockProvider()
        submit("   ", fresh_state(), provider)
        finished = finish(fresh_state())[1]
        submit("電費呢", finished, provider)
        self.assertEqual(provider.calls, [])


if __name__ == "__main__":
    unittest.main()
