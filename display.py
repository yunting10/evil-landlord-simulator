"""畫面顯示：把遊戲訊息分到三個區塊（只影響外觀，不改遊戲狀態）。

- 看屋對話：租客 ↔ 房東
- 學長姐私訊：租客問學長姐的話、學長姐的回覆（房東看不到）
- 看屋報告：結束後另外顯示，不放在對話裡

遊戲狀態裡的訊息保留原本的前綴（例如「**房東：** 」），學長姐、結算都靠它判斷是誰說的；
這裡只在顯示前拿掉前綴。
"""
from engine import LANDLORD_PREFIX, SENIOR_PREFIX, SENIOR_QUESTION_PREFIX

REPORT_TITLE = "**本次看屋報告**"


def _strip(msg, prefix):
    return {"role": msg["role"], "content": msg["content"][len(prefix):].lstrip()}


def split_messages(messages):
    """回傳 (看屋對話, 學長姐私訊, 報告文字)。報告不存在時為空字串。"""
    chat, senior, report = [], [], ""
    for msg in messages:
        content = msg["content"] if isinstance(msg["content"], str) else ""
        if msg["role"] == "user" and content.startswith(SENIOR_QUESTION_PREFIX):
            senior.append(_strip(msg, SENIOR_QUESTION_PREFIX))
        elif msg["role"] == "assistant" and content.startswith(SENIOR_PREFIX):
            senior.append(_strip(msg, SENIOR_PREFIX))
        elif msg["role"] == "assistant" and content.startswith(REPORT_TITLE):
            report = content
        elif msg["role"] == "assistant" and content.startswith(LANDLORD_PREFIX):
            chat.append(_strip(msg, LANDLORD_PREFIX))
        else:
            chat.append(msg)
    return chat, senior, report
