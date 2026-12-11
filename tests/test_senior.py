"""學長姐（V0.3）離線測試：規則版與 LLM 版都用 MockProvider，不連網。"""
import unittest

from engine import (MSG_FINISHED, MSG_SENIOR, MSG_TOO_LONG, RISKS, SENIOR_PREFIX,
                    SENIOR_QUESTION_PREFIX, finish, fresh_state, new_game, senior_help, submit)
from scenario import RISK_VARIANTS, property_info
from llm_landlord import build_messages as landlord_messages
from llm_senior import NO_WIKI_REMINDER, build_messages, build_transcript, clean_reply
from providers import MockProvider, RateLimitError


def play(*texts):
    state = fresh_state()
    for text in texts:
        state = submit(text, state)[1]
    return state


class TestSeniorRules(unittest.TestCase):
    def test_question_topic_takes_priority(self):
        state = play("電費怎麼算？")
        _, state, status = senior_help(state, "押金要注意什麼？")
        content = state["messages"][-1]["content"]
        self.assertTrue(content.startswith(SENIOR_PREFIX + RISKS["deposit"]["senior"]))
        self.assertEqual(state["messages"][-2]["content"], SENIOR_QUESTION_PREFIX + "押金要注意什麼？")
        self.assertEqual(status, MSG_SENIOR)

    def test_typed_legal_question_uses_wiki_without_source_in_chat(self):
        """白話規定講在對話裡；來源不放對話，記到 senior_refs、列在結算報告。"""
        _, state, _ = senior_help(play(), "押金最多可以收幾個月？")
        content = state["messages"][-1]["content"]
        self.assertIn("最多 2 個月租金", content)
        self.assertNotIn("LLM Wiki", content)
        self.assertNotIn("相關規定整理自", content)   # 來源說明只放結算報告
        self.assertEqual(state["senior_refs"], ["deposit"])
        report = finish(state)[1]["messages"][-1]["content"]
        self.assertNotIn("LLM Wiki", report)   # 報告也不列 Wiki

    def test_wiki_only_question(self):
        _, state, _ = senior_help(play(), "跟二房東租要注意什麼？")
        self.assertIn("renting-from-sublandlord", state["senior_refs"])

    def test_blank_help_stays_short(self):
        """按鈕空白呼叫：只給一句生活提醒，不附 Wiki 段落、不附免責括號。"""
        _, state, _ = senior_help(play("押金會退嗎？"), "")
        self.assertEqual(state["messages"][-1]["content"], SENIOR_PREFIX + RISKS["deposit"]["senior"])

    def test_question_does_not_count_as_asking_landlord(self):
        state = play()
        _, state, _ = senior_help(state, "押金要注意什麼？")
        self.assertEqual(state["asked"], {})
        self.assertEqual(state["questions"], 0)
        self.assertEqual(state["help_count"], 1)

    def test_blank_question_uses_last_topic(self):
        state = play("下雨會漏水嗎？")
        _, state, _ = senior_help(state, "   ")
        self.assertEqual(state["messages"][-1]["content"], SENIOR_PREFIX + RISKS["leak"]["senior"])
        self.assertFalse(any(m["content"].startswith(SENIOR_QUESTION_PREFIX) for m in state["messages"]))

    def test_too_long_question_rejected(self):
        state = play()
        messages, new_state, status = senior_help(state, "字" * 301)
        self.assertEqual(status, MSG_TOO_LONG)
        self.assertEqual(new_state["help_count"], 0)

    def test_finished(self):
        state = finish(play())[1]
        self.assertEqual(senior_help(state, "嗨")[2], MSG_FINISHED)


class TestSeniorLLM(unittest.TestCase):
    def test_casual_reply_has_no_disclaimer(self):
        provider = MockProvider(responses=["學長姐：住一樓蟑螂通常比較多，記得看一下排水孔。"])
        _, state, status = senior_help(play("會有蚊蟲嗎？"), "", provider)
        content = state["messages"][-1]["content"]
        self.assertEqual(content, SENIOR_PREFIX + "住一樓蟑螂通常比較多，記得看一下排水孔。")
        self.assertEqual(status, MSG_SENIOR)

    def test_no_disclaimer_paragraph(self):
        provider = MockProvider(responses=["清潔費多少最好請他寫進合約。"])
        _, state, _ = senior_help(play("押金會退嗎？"), "", provider)
        self.assertEqual(state["messages"][-1]["content"], SENIOR_PREFIX + "清潔費多少最好請他寫進合約。")

    def test_wiki_reference_recorded_not_shown(self):
        provider = MockProvider(responses=["押金最多兩個月，多收的要問清楚（〈押金〉）。"])
        _, state, _ = senior_help(play("押金會退嗎？"), "", provider)
        content = state["messages"][-1]["content"]
        self.assertEqual(content, SENIOR_PREFIX + "押金最多兩個月，多收的要問清楚。")   # 出處括號被拿掉
        self.assertEqual(state["senior_refs"], ["deposit"])

    def test_uncited_legal_claim_still_recorded(self):
        """學長姐講了規定卻沒標頁名，仍要記下來源（列在結算報告）。"""
        provider = MockProvider(responses=["要申請租金補助，房子必須是合法登記且有房屋稅籍。"])
        _, state, _ = senior_help(play("頂樓加蓋可以申請租補嗎"), "", provider)
        self.assertEqual(state["senior_refs"], ["rent-subsidy-lease-requirements"])
        self.assertNotIn("相關規定整理自", state["messages"][-1]["content"])

    def test_casual_reply_records_nothing(self):
        provider = MockProvider(responses=["晚上再來聽一次比較準。"])
        _, state, _ = senior_help(play("押金會退嗎？"), "", provider)
        self.assertEqual(state["senior_refs"], [])

    def test_no_wiki_found_reminds_not_to_talk_law(self):
        user = build_messages(play("隔音好嗎？"))[-1]["content"]
        self.assertTrue(user.endswith(NO_WIKI_REMINDER))
        user = build_messages(play("押金會退嗎？"))[-1]["content"]
        self.assertNotIn(NO_WIKI_REMINDER, user)

    def test_prompt_includes_relevant_wiki(self):
        system = build_messages(play("押金會退嗎？"))[0]["content"]
        self.assertIn("〈押金〉", system)
        self.assertIn("最多 2 個月租金", system)
        system = build_messages(play("隔音好嗎？"))[0]["content"]
        self.assertIn("這次沒有找到相關資料", system)

    def test_blank_request_points_to_last_landlord_question(self):
        user = build_messages(play("會有蚊蟲嗎？"))[-1]["content"]
        self.assertIn("租客：會有蚊蟲嗎？", user)
        self.assertIn("最後問房東", user)

    def test_blank_request_quotes_last_question(self):
        """2026-12-04 實測：最後問的是租補，學長姐卻回答更早的電燈問題。"""
        user = build_messages(play("電燈壞掉誰負責", "可以租補嗎"))[-1]["content"]
        self.assertIn("「可以租補嗎」", user.split("【學弟妹問你】")[1])

    def test_fallback_to_rule_tip_on_error(self):
        provider = MockProvider(error=RateLimitError("Groq 請求過於頻繁（429）"))
        _, state, status = senior_help(play("電費怎麼算？"), "", provider)
        self.assertEqual(state["messages"][-1]["content"], SENIOR_PREFIX + RISKS["electricity"]["senior"])
        self.assertIn("429", status)
        self.assertIn("改用預設提示", status)

    def test_prompt_never_contains_hidden_truths(self):
        """任何一局、任何風險版本的真相與追問說法都不可出現在學長姐的提示裡。"""
        for seed in range(10):
            provider = MockProvider(responses=["好"])
            state = submit("你好", new_game(seed))[1]
            senior_help(state, "幫我", provider)
            sent = "\n".join(m["content"] for m in provider.calls[0])
            with self.subTest(seed=seed):
                self.assertIn(property_info(state), sent)   # 公開資訊可以給
                for variants in RISK_VARIANTS.values():
                    for variant in variants:
                        self.assertNotIn(variant["truth"], sent)
                        self.assertNotIn(variant["followup"], sent)

    def test_prompt_contains_context_and_question(self):
        state = play("電費怎麼算？")
        messages = build_messages(state, "接下來問什麼？")
        user = messages[-1]["content"]
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("租客：電費怎麼算？", user)
        self.assertIn("房東：", user)
        self.assertIn("接下來問什麼？", user)
        self.assertIn("電費計算", user.split("【還沒問過的類別】")[0])  # 已問過
        self.assertIn("租屋資料", messages[0]["content"])

    def test_transcript_excludes_senior_messages(self):
        state = senior_help(play("電費怎麼算？"), "私下問你")[1]
        transcript = build_transcript(state)
        self.assertNotIn("私下問你", transcript)
        self.assertNotIn("學長姐", transcript)

    def test_clean_reply(self):
        self.assertEqual(clean_reply("**學長姐（提示）：** 嗨"), "嗨")
        self.assertTrue(clean_reply("字" * 800).endswith("…"))


class TestLandlordCannotHearSenior(unittest.TestCase):
    def test_senior_question_not_sent_to_landlord(self):
        state = senior_help(play("電費怎麼算？"), "房東是不是在唬我？")[1]
        history = [m["content"] for m in landlord_messages(state) if m["role"] != "system"]
        joined = "\n".join(history)
        self.assertNotIn("房東是不是在唬我", joined)
        self.assertNotIn("學長姐", joined)


if __name__ == "__main__":
    unittest.main()
