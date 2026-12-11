"""engine.py 離線測試：不需網路、不呼叫任何模型。執行：python -m unittest -v"""
import unittest

from engine import (
    MAX_INPUT_LENGTH, MSG_EMPTY, MSG_FINISHED, MSG_TOO_LONG, REPLY_ACCEPT, REPLY_REFUSE,
    REPLY_REPEAT, REPLY_UNKNOWN, RISKS, build_report, detect_decision, detect_topic,
    detect_topics, finish, found_topics, fresh_state, reset, risk_info, senior_help, submit,
)


def classic(key):
    """經典情境（fresh_state 預設）的風險資料。"""
    return risk_info(fresh_state(), key)


def play(*messages):
    """依序送出多則訊息，回傳最後的 (messages, state, status, box)。"""
    state = fresh_state()
    result = None
    for msg in messages:
        result = submit(msg, state)
        state = result[1]
    return result


def last_content(state):
    return state["messages"][-1]["content"]


class TestDetectTopics(unittest.TestCase):
    CASES = {
        "electricity": ["電費怎麼算？", "一度多少錢", "有獨立電錶嗎", "水電怎麼收"],
        "leak": ["下雨會漏水嗎？", "牆壁有壁癌嗎", "窗框會滲水嗎", "天花板有水漬"],
        "noise": ["隔音好嗎？", "晚上會很吵嗎", "隔間是木板嗎", "樓板會不會很薄"],
        "surroundings": ["附近會很吵嗎", "附近馬路車多嗎", "外面吵嗎", "隔壁是早餐店嗎", "會有蟑螂嗎", "旁邊有工地嗎"],
        "neighbors": ["隔壁吵嗎", "隔壁住什麼人", "其他房客作息正常嗎", "有人養狗嗎"],
        "deposit": ["押金會退嗎？", "有清潔費嗎", "要付訂金嗎", "還有其他雜費嗎"],
        "contract": ["合約可以先給我看嗎", "可以提前解約嗎", "租期多久", "可以公證嗎"],
        "repair": ["冷氣壞了誰修？", "熱水器正常嗎", "家具壞掉由誰負責", "設備故障怎麼辦"],
    }

    def test_each_risk_and_synonyms(self):
        for key, texts in self.CASES.items():
            for text in texts:
                with self.subTest(text=text):
                    self.assertIn(key, detect_topics(text))

    def test_management_fee_is_daily_detail(self):
        """「管理費」問的是每月費用（日常資料），不是押金風險（2026-12-07 實測回饋）。"""
        self.assertNotIn("deposit", detect_topics("有管理費嗎"))
        state = fresh_state()
        messages, state, _, _ = submit("有管理費嗎", state)
        self.assertIn("沒有管理費", messages[-1]["content"])
        self.assertEqual(state["asked"], {})

    def test_other_fees_answers_monthly_fees_too(self):
        """「其他費用」仍算問到押金與費用，但每月費用也照實回答。"""
        messages, state, _, _ = submit("還有其他費用嗎", fresh_state())
        self.assertEqual(state["asked"], {"deposit": 1})
        self.assertIn("水費固定 100", messages[-1]["content"])

    def test_sound_questions_go_to_one_category(self):
        """「隔音好嗎」→ 房屋隔音；「隔壁吵嗎」→ 鄰居；「外面吵嗎」→ 周邊環境（V0.6 階段 2）。"""
        self.assertEqual(detect_topics("隔音好嗎"), ["noise"])
        self.assertEqual(detect_topics("晚上會很吵嗎"), ["noise"])
        self.assertEqual(detect_topics("隔壁吵嗎"), ["neighbors"])
        self.assertEqual(detect_topics("外面吵嗎"), ["surroundings"])
        self.assertEqual(detect_topics("附近晚上安靜嗎"), ["surroundings"])

    def test_everyday_questions_not_misread_as_sound_risks(self):
        for text in ["衣服可以晾外面嗎", "房門可以換鎖嗎", "可以養狗嗎", "有蚊子嗎"]:
            with self.subTest(text=text):
                self.assertEqual(detect_topics(text), [])

    def test_multiple_topics_in_one_sentence(self):
        self.assertEqual(detect_topics("電費和押金怎麼算？"), ["electricity", "deposit"])

    def test_unrelated_text(self):
        self.assertEqual(detect_topics("今天天氣不錯"), [])
        self.assertIsNone(detect_topic("今天天氣不錯"))

    def test_none_and_empty(self):
        self.assertEqual(detect_topics(None), [])
        self.assertEqual(detect_topics(""), [])

    def test_detect_topic_backward_compatible(self):
        self.assertEqual(detect_topic("電費和押金"), "electricity")


class TestDecision(unittest.TestCase):
    def test_refuse(self):
        for text in ["我不租了", "我再考慮看看", "我不要租"]:
            with self.subTest(text=text):
                self.assertEqual(detect_decision(text), "refuse")

    def test_accept(self):
        for text in ["我要租", "決定租這間", "就租這間吧"]:
            with self.subTest(text=text):
                self.assertEqual(detect_decision(text), "accept")

    def test_question_form_is_not_decision(self):
        for text in ["你覺得我要不要租？", "到底租不租呢"]:
            with self.subTest(text=text):
                self.assertIsNone(detect_decision(text))

    def test_decision_replies(self):
        self.assertIn(REPLY_REFUSE, last_content(play("我不租了")[1]))
        self.assertIn(REPLY_ACCEPT, last_content(play("我要租")[1]))

    def test_risk_question_beats_decision(self):
        state = play("我要租，但電費怎麼算？")[1]
        self.assertIn(classic("electricity")["reply"], last_content(state))
        self.assertEqual(found_topics(state), ["electricity"])


class TestSubmit(unittest.TestCase):
    def test_each_risk_reply_and_count(self):
        for key, texts in TestDetectTopics.CASES.items():
            with self.subTest(key=key):
                _, state, status, box = play(texts[0])
                self.assertEqual(last_content(state), f"**房東：** {classic(key)['reply']}")
                self.assertEqual(found_topics(state), [key])
                self.assertEqual(state["questions"], 1)
                self.assertIn("1/8", status)
                self.assertEqual(box, "")

    def test_all_risks(self):
        texts = [cases[0] for cases in TestDetectTopics.CASES.values()]
        _, state, status, _ = play(*texts)
        self.assertEqual(found_topics(state), list(RISKS))
        self.assertIn(f"{len(RISKS)}/{len(RISKS)}", status)

    def test_multi_topic_reply(self):
        state = play("電費和押金怎麼算？")[1]
        content = last_content(state)
        self.assertIn(classic("electricity")["reply"], content)
        self.assertIn(classic("deposit")["reply"], content)
        self.assertEqual(state["last_topics"], ["electricity", "deposit"])

    def test_repeated_question_gives_followup_then_repeat(self):
        _, state, status, _ = play("電費怎麼算", "電費可以再說清楚嗎", "電費到底多少")
        assistant = [m["content"] for m in state["messages"] if m["role"] == "assistant"]
        self.assertIn(classic("electricity")["reply"], assistant[1])
        self.assertIn(classic("electricity")["followup"], assistant[2])
        self.assertIn(REPLY_REPEAT, assistant[3])
        self.assertEqual(state["asked"]["electricity"], 3)
        self.assertEqual(state["questions"], 3)
        self.assertIn("1/8", status)  # 重複詢問不重複計算風險

    def test_unrelated_question(self):
        _, state, status, _ = play("房東你好")
        self.assertIn(REPLY_UNKNOWN, last_content(state))
        self.assertEqual(found_topics(state), [])
        self.assertEqual(state["last_topics"], [])
        self.assertEqual(state["questions"], 1)
        self.assertIn("0/8", status)

    def test_empty_and_whitespace(self):
        state = fresh_state()
        for msg in ["", "   ", None]:
            with self.subTest(msg=msg):
                messages, new_state, status, _ = submit(msg, state)
                self.assertEqual(status, MSG_EMPTY)
                self.assertEqual(new_state["questions"], 0)
                self.assertEqual(len(messages), 1)

    def test_too_long_keeps_input(self):
        text = "電" * (MAX_INPUT_LENGTH + 1)
        _, state, status, box = submit(text, fresh_state())
        self.assertEqual(status, MSG_TOO_LONG)
        self.assertEqual(box, text)
        self.assertEqual(state["questions"], 0)

    def test_input_is_stripped(self):
        state = play("  電費怎麼算？  ")[1]
        self.assertEqual(state["messages"][1], {"role": "user", "content": "電費怎麼算？"})

    def test_does_not_mutate_input_state(self):
        state = fresh_state()
        submit("電費怎麼算", state)
        self.assertEqual(state, fresh_state())

    def test_none_state_is_handled(self):
        _, state, _, _ = submit("電費怎麼算", None)
        self.assertEqual(found_topics(state), ["electricity"])


class TestSeniorHelp(unittest.TestCase):
    def test_tip_for_last_topic(self):
        state = play("下雨會漏水嗎")[1]
        _, state, _ = senior_help(state)
        self.assertEqual(last_content(state), f"**學長姐（提示）：** {RISKS['leak']['senior']}")
        self.assertEqual(state["help_count"], 1)

    def test_tips_for_multiple_topics(self):
        state = play("電費和押金怎麼算？")[1]
        content = last_content(senior_help(state)[1])
        self.assertIn(RISKS["electricity"]["senior"], content)
        self.assertIn(RISKS["deposit"]["senior"], content)

    def test_at_most_two_topics_like_chat(self):
        state = play("電費、押金、合約怎麼算？")[1]
        content = last_content(senior_help(state)[1])
        self.assertNotIn(RISKS["contract"]["senior"], content)
        self.assertNotIn("\n", content)

    def test_rule_senior_lines_do_not_spoil_truth(self):
        spoilers = {"leak": "窗框", "noise": "木板", "contract": "解約", "electricity": "帳單"}
        for key, word in spoilers.items():
            self.assertNotIn(word, RISKS[key]["senior"], key)

    def test_no_topic_suggests_first_missing(self):
        content = last_content(senior_help(fresh_state())[1])
        self.assertIn(RISKS["electricity"]["name"], content)

    def test_after_unrelated_question_suggests_missing(self):
        state = play("電費怎麼算", "你好")[1]
        content = last_content(senior_help(state)[1])
        self.assertIn(RISKS["leak"]["name"], content)

    def test_all_found_and_no_last_topic(self):
        texts = [cases[0] for cases in TestDetectTopics.CASES.values()] + ["你好"]
        content = last_content(senior_help(play(*texts)[1])[1])
        self.assertIn("問得差不多了", content)

    def test_senior_does_not_count_as_question_or_find_risk(self):
        _, state, _ = senior_help(fresh_state())
        self.assertEqual(state["questions"], 0)
        self.assertEqual(found_topics(state), [])

    def test_senior_does_not_reveal_followup_truth(self):
        state = play("下雨會漏水嗎")[1]
        content = last_content(senior_help(state)[1])
        self.assertNotIn(classic("leak")["followup"], content)


class TestFinishAndReset(unittest.TestCase):
    def test_report_found_missing_and_followup(self):
        state = play("電費怎麼算", "有獨立電表嗎", "押金會退嗎")[1]
        state = senior_help(state)[1]
        _, state, status = finish(state)
        report = last_content(state)
        self.assertTrue(state["finished"])
        self.assertIn("提問次數：3", report)
        self.assertIn("呼叫學長姐：1 次", report)
        self.assertIn("已詢問風險（2/8）：電費計算、押金與費用", report)
        self.assertIn("有追問的項目：電費計算", report)
        self.assertIn("尚未詢問：漏水及屋況、房屋隔音、周邊環境、鄰居與同住房客、租賃契約、設備與修繕", report)
        self.assertIn(RISKS["leak"]["tip"], report)
        self.assertIn("看屋結束", status)

    def test_report_empty_game(self):
        report = build_report(fresh_state())
        self.assertIn("尚未發現", report)
        self.assertIn("沒有做出租或不租的決定", report)
        self.assertIn("有追問的項目：無", report)
        self.assertIn("得分：0 / 100", report)

    def test_report_all_found(self):
        texts = [cases[0] for cases in TestDetectTopics.CASES.values()]
        report = build_report(play(*texts)[1])
        self.assertIn("全部都問到了", report)
        self.assertIn("下次可以注意", report)   # 只問一次、沒追問，仍有改進空間

    def test_truths_only_revealed_after_finish(self):
        state = play("電費怎麼算", "押金多少")[1]
        visible = "\n".join(m["content"] for m in state["messages"])
        self.assertNotIn(classic("leak")["truth"], visible)
        report = last_content(finish(state)[1])
        self.assertIn(classic("leak")["truth"], report)
        self.assertIn("推銷型房東", report)

    def test_actions_blocked_after_finish(self):
        state = finish(play("電費怎麼算")[1])[1]
        count = len(state["messages"])

        messages, after, status, _ = submit("押金呢", state)
        self.assertEqual(status, MSG_FINISHED)
        self.assertEqual(len(messages), count)
        self.assertEqual(after["questions"], 1)

        messages, _, status, _ = submit("", state)
        self.assertEqual(status, MSG_FINISHED)

        messages, _, status = senior_help(state)
        self.assertEqual(status, MSG_FINISHED)
        self.assertEqual(len(messages), count)

        messages, _, status = finish(state)
        self.assertEqual(status, MSG_FINISHED)
        self.assertEqual(len(messages), count)

    def test_reset(self):
        messages, state, status, box = reset(seed=1)
        self.assertEqual(state, fresh_state(state["scenario"]))
        self.assertEqual(len(messages), 1)
        self.assertEqual(box, "")
        self.assertIn("開始看屋", status)
        self.assertEqual(reset(seed=1)[1], state)   # 同一個 seed 可重現

    def test_fresh_states_are_independent(self):
        a, b = fresh_state(), fresh_state()
        a["messages"].append({"role": "user", "content": "x"})
        a["asked"]["leak"] = 1
        self.assertEqual(b, fresh_state())


if __name__ == "__main__":
    unittest.main()
