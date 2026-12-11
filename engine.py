"""惡房東模擬器 — 遊戲邏輯（純 Python，不依賴網頁框架，可離線測試）。

所有回呼函式都接收舊 state、回傳新 state（深拷貝），不會修改呼叫端傳入的物件。
每一局的房東個性、建物與風險版本記錄在 state["scenario"]（見 scenario.py），同一局內固定不變。
"""
import random
from copy import deepcopy

import knowledge
from property_details import WITH_RISK, detail_answer, detect_details
import market
import viewing
from scenario import CLASSIC, DEMO, DEMO_SEED, listing_info, opening_line, persona_of, random_scenario, risk_variant, scenario_of

MAX_INPUT_LENGTH = 300

# 風險類別（每局都一樣）；這一局的真相與房東說法由 risk_info(state, key) 取得。
# keywords：判斷「問到這類」；evidence：判斷「有要求證明或實際確認」（評分用）。比對前會先轉小寫。
RISKS = {
    "electricity": {
        "name": "電費計算",
        "keywords": ["電費", "電價", "一度", "每度", "度數", "幾度", "電表", "電錶",
                     "水電", "台電", "臺電", "用電", "公共電"],
        "evidence": ["帳單", "單據", "怎麼算出來", "計算方式", "依據", "合約", "書面",
                     "指的是", "包含", "包括", "哪些", "為什麼", "看電表", "看一下", "給我看", "拍"],
        "tip": "詢問每度電價怎麼算、是否有獨立電表，以及能否對照台電帳單；實際是否合理要依目前適用規範核對。",
        "senior": "電費記得問清楚一度怎麼算出來的，夏天開冷氣電費會差很多喔。",
    },
    "leak": {
        "name": "漏水及屋況",
        "keywords": ["漏水", "滲水", "水漬", "壁癌", "潮濕", "濕氣", "發霉", "霉",
                     "雨天", "下雨", "颱風", "防水", "屋況", "漏過", "會漏", "有漏", "滲漏"],
        "evidence": ["修繕紀錄", "紀錄", "收據", "單據", "給我看", "看一下", "看看", "照片", "拍", "檢查",
                     "哪裡", "摸", "聞", "現況確認", "修好", "修過", "處理", "合約"],
        "tip": "可觀察天花板、牆角和窗框有無水漬，並詢問先前漏水及修繕紀錄。",
        "senior": "看一下天花板跟牆角有沒有黃黃的水痕，聞聞看有沒有霉味，騙不了人的。",
    },
    "noise": {
        "name": "房屋隔音",
        # 只管房屋本身；「吵、安靜、噪音」這類籠統說法見 detect_topics 的 GENERIC_NOISE
        "keywords": ["隔音", "隔間", "木板", "牆薄", "牆很薄", "薄牆", "門縫", "門很薄", "門板", "樓板", "腳步聲", "傳聲"],
        "evidence": ["敲", "關門", "關起來", "聽聽看", "聽一下", "試聽", "聽得到", "聽的到", "聽到", "多大聲",
                     "材質", "水泥", "實心", "隔音條", "晚上再來", "晚上來", "實際"],
        "tip": "敲敲隔間牆、關上房門聽聽看，確認隔間材質與門縫，也留意樓上的腳步聲。",
        "senior": "可以把門關起來、敲敲牆壁聽聽看，聲音傳不傳得過來一試就知道。",
    },
    "surroundings": {
        "name": "周邊環境",
        "keywords": ["附近", "周邊", "周圍", "週邊", "環境", "巷子", "巷口", "馬路", "車聲", "車多",
                     "平交道", "火車", "鐵路", "鐵道", "早餐店", "油煙", "夜市", "熱炒", "店家", "餐廳",
                     "廟", "鞭炮", "工地", "施工", "蓋房子", "回收場", "蟑螂", "老鼠"],
        "evidence": ["晚上再來", "晚上來", "不同時段", "幾點", "營業到", "週末", "假日", "清晨", "早上幾點", "傍晚",
                     "繞一圈", "走走看", "走一圈", "多遠", "距離", "幾公尺", "實際", "聽得到", "聽的到", "聽到",
                     "多大聲", "節慶", "拜拜", "什麼時候", "多久", "蓋好", "噴藥", "消毒"],
        "tip": "在不同時段到巷口繞一圈，留意鐵路、店家營業時間、宮廟、工地等噪音與衛生來源。",
        "senior": "附近環境最好自己繞一圈，白天跟晚上、平日跟週末可能完全不一樣。",
    },
    "neighbors": {
        "name": "鄰居與同住房客",
        "keywords": ["鄰居", "隔壁", "樓上住", "樓上的人", "樓上是", "室友", "其他房客", "別的房客", "同層",
                     "住戶", "同住", "作息", "有人養", "狗叫", "吵架", "唱歌", "樂器", "吉他", "夜班"],
        "evidence": ["晚上再來", "晚上來", "幾點", "作息", "平常", "聽得到", "聽的到", "聽到", "多大聲",
                     "什麼人", "幾個人", "規定", "處理", "反映", "講過", "合約", "實際"],
        "tip": "詢問同層與樓上樓下住戶的作息，晚上看屋時留意走廊與隔壁的聲音。",
        "senior": "可以問問隔壁住的是什麼人、作息怎樣，晚上那個時段最準。",
    },
    "deposit": {
        "name": "押金與費用",
        "keywords": ["押金", "保證金", "訂金", "定金", "退租", "清潔費", "扣錢", "扣款",
                     "費用", "雜費", "額外", "收據", "退還"],
        "evidence": ["合約", "書面", "白紙黑字", "收據", "明細", "扣款項目", "哪些項目",
                     "轉帳", "匯款", "簽收", "註明", "怎麼扣", "扣哪些", "多久退", "什麼時候退", "現金"],
        "tip": "要求契約寫明押金返還條件、可扣款事項與交屋點交方式，並保留收據。",
        "senior": "押金最怕退租被亂扣，可以扣什麼最好現在就請他講清楚、寫下來。",
    },
    "contract": {
        "name": "租賃契約",
        "keywords": ["合約", "契約", "租約", "簽約", "條款", "解約", "違約", "租期",
                     "公證", "轉租", "內政部"],
        "evidence": ["先看合約", "合約給我看", "看合約", "帶回去", "副本", "一人一份", "範本", "定型化",
                     "看一下", "審閱", "內容", "條款", "影本", "拍照", "內政部"],
        "tip": "簽約前要先取得完整契約，確認租期、費用、解約條款及雙方權利義務。",
        "senior": "合約一定要先拿到手、整份看完再付錢，不要被催一下就付了。",
    },
    "repair": {
        "name": "設備與修繕",
        # 洗衣機、網路、家具等「有沒有、要不要錢」屬於日常資料（property_details.py），不在這裡
        "keywords": ["修理", "修繕", "維修", "冷氣", "熱水器", "熱水", "壞掉", "壞了", "故障",
                     "設備", "誰負責", "誰修"],
        "evidence": ["合約", "書面", "拍照", "試試", "開開看", "開看看", "打開", "試用", "測試", "檢查", "幾年",
                     "看一下", "多久", "保固", "換過", "誰出"],
        "tip": "看屋時實際測試設備，記錄現況並確認維修責任及聯絡方式。",
        "senior": "冷氣熱水器現場開開看，順便拍照留底，壞了才不會說是你弄的。",
    },
}

LANDLORD_PREFIX = "**房東：** "
SENIOR_PREFIX = "**學長姐（提示）：** "
SENIOR_QUESTION_PREFIX = "**（問學長姐）** "   # 租客對學長姐說的話，不傳給房東
OBSERVE_PREFIX = "**（看屋觀察）** "          # 現場看屋時看到的結果（旁白，不是任何人說的話）
TIMED_PREFIX = "突然聽到："                     # 看屋中途自動發生的聲音（時間事件）

# 問句形式（例如「要不要租」）含有拒租字樣，需先排除。
DECISION_QUESTIONS = ["要不要租", "租不租", "可不可以租", "能不能租", "該不該租"]
REFUSE_WORDS = ["不租", "不要租", "先不考慮", "再考慮", "考慮一下", "不想租"]
ACCEPT_WORDS = ["我要租", "決定租", "我租了", "就租這", "我想租", "租下來"]

REPLY_REFUSE = "好吧，但這間真的很搶手喔。你也可以直接按『結束看屋』查看結果。"
REPLY_ACCEPT = "好啊，那接下來就談簽約。不過你也可以先繼續問問題，確認清楚比較好。"
REPLY_UNKNOWN = "這個嘛，我覺得房間很不錯啦。你想知道什麼都可以問，房租費用、房間狀況，或是洗衣、垃圾、停車這些生活上的事都行。"
REPLY_REPEAT = "這個剛剛不是講過了嗎？就跟你說的一樣啦。"

MSG_EMPTY = "請先輸入問題。"
MSG_TOO_LONG = f"訊息太長了，請精簡到 {MAX_INPUT_LENGTH} 字以內。"
MSG_FINISHED = "這回合已結束，請按『重新開始』。"
MSG_START = "開始看屋！請自由輸入問題。"
MSG_SENIOR = "學長姐已提供提醒；提示並非法規判定。"
MSG_END = "看屋結束，請按『重新開始』再玩一次。"
MSG_NEXT_HOUSE = "已婉拒上一間（報告在下方），現在看第 {n} 間。"
DECLINE_DEFAULT = "謝謝您帶我看，不過這間跟我想找的不太一樣，我先不考慮了，不好意思。"

# 現場看屋（V0.6 階段 3；資料與計算在 viewing.py）
MSG_NOT_LISTING = "已經約過看屋了。"
MSG_NOT_SCHEDULING = "現在不是選看屋時段的時候。"
MSG_BAD_SLOT = "請選房東提供的其中一個時段。"
MSG_NOT_VIEWING = "現在不是看屋時間。"
MSG_BAD_ACTION = "沒有這個觀察動作。"
MSG_ACTION_DONE = "這個已經看過了。"
MSG_NEED_DOWNSTAIRS = "要先到樓下和巷口繞一圈，才看得到這個。"
MSG_NO_TIME = "剩下的時間不夠做這件事（需要 {need} 分鐘，只剩 {left} 分鐘）。"
MSG_NOT_DECIDING = "看完屋才能決定要不要租。"
MSG_SCHEDULE = "請選一個看屋時段。"
MSG_VIEWING = "到現場了！看屋總共 {total} 分鐘，跟房東講話每句 0.5 分鐘，觀察動作 1～3 分鐘。"
MSG_BAD_QUICK = "沒有這個快速提問。"
MSG_NO_NOTE = "筆記本還沒有東西，先到現場看看再問。"
MSG_NO_EXCHANGE = "還沒有和房東的對話可以傳，先問房東一句再說。"
MSG_DECIDING = "看屋結束，可以繼續傳訊息問房東（不花時間），再決定要不要租。"
SCHEDULE_ASK = "我想約時間去現場看房。"
SLOT_PICK = "那就約{label}，麻煩您了。"
SLOT_ARRIVE = "好，{label}見。……到了，就是這間，你慢慢看，有問題就問我。"
SLOT_ARRIVE_RAIN = "好，{label}見。……外面在下雨，鞋子放門口就好。這間就是了，你慢慢看。"
VIEW_DONE_SAY = "我看得差不多了，謝謝。"
VIEW_DONE_REPLY = "好，那你考慮看看，決定了再跟我說。"
VIEW_TIMEOUT_REPLY = "差不多了吧？我等一下還有事。你考慮看看，決定了再跟我說。"
ACCEPT_DEFAULT = "我考慮好了，想租這間。"
ACCEPT_REPLY = "好啊，那我們約時間簽約。"


def fresh_state(scenario=None):
    """建立新的一局。scenario 為 None 時使用經典情境（固定、可重現，供測試）。"""
    state = {
        "scenario": deepcopy(scenario or CLASSIC),
        "asked": {},          # 風險 key -> 被問到的次數
        "evidence": {},       # 風險 key -> 是否要求過證明／實際確認（評分用）
        "decision": None,     # 最後一次表態：'accept' / 'refuse' / None
        "last_topics": [],    # 最近一次提問命中的風險
        "recent_topics": [],  # 最近幾句各自命中的風險（要求證明可往前算）
        "senior_refs": [],    # 學長姐提到規定時參考的 Wiki 頁（來源列在結算報告，不放對話裡）
        "last_details": [],   # 最近一次提問命中的日常資料（不計分）
        "finished": False,
        "declined": False,    # 是否用「婉拒，看下一間」結束
        "house_no": 1,        # 今天看的第幾間
        "questions": 0,
        "help_count": 0,
        "messages": [],
        # 現場看屋（V0.6 階段 3）
        "phase": "listing",   # listing → scheduling → viewing → deciding → settled
        "slot": None,         # 選定的看屋時段
        "time_left": viewing.TOTAL_MINUTES,
        "done_actions": [],
        "notebook": [],       # 玩家已經看到的觀察結果：{"action", "text"}（不含真相）
        "seen_keys": {},      # 風險 key -> 看到 key 線索（算「實際確認」）
        "seen_clues": [],     # 看到的線索：{"risk", "text", "key"}（結算報告列出）
        "seen_herrings": [],  # 看到的誤導線索：{"risk", "text", "note"}
        "sounds": [],         # 已經聽到的聲音（聲音氣泡）：{"source", "direction", "text"}
        "timed_event": None,  # 這次看屋的時間事件（只存在後端，時間到才寫進筆記與 sounds）
        "last_observation": "",   # 這一回合剛看到的觀察結果（給 LLM 房東反應用）
    }
    viewing.ensure_slots(state["scenario"])
    state["messages"].append({"role": "assistant", "content": f"{LANDLORD_PREFIX}{opening_line(state)}"})
    return state


def new_game(seed=None):
    """隨機情境的新一局；傳入 seed 可重現同一局（含看屋時段、天氣與線索）。"""
    rng = random.Random(seed)
    scenario = random_scenario(rng)
    scenario["slots"] = viewing.make_slots(rng, scenario)
    return fresh_state(scenario)


def risk_info(state, key):
    """這一局某項風險的完整資料：類別資料（名稱、提示）＋本局版本（kind、truth、reply、followup）。"""
    return {**RISKS[key], **risk_variant(state, key)}


def found_topics(state):
    """依 RISKS 順序回傳已詢問的風險 key。"""
    return [key for key in RISKS if state["asked"].get(key, 0) > 0]


# 含風險關鍵字、但其實是日常資料的說法（例如「消防設備」含「設備」，但問的是門禁安全）
NOT_RISK_PHRASES = ["消防設備", "安全設備", "逃生設備"]


# 籠統的吵不吵：有提到隔壁、外面等位置時，由鄰居或周邊環境的關鍵字判斷；都沒有就算問房屋隔音。
# 例：「隔音好嗎」→ 房屋隔音；「隔壁吵嗎」→ 鄰居；「外面吵嗎」→ 周邊環境；「晚上會很吵嗎」→ 房屋隔音。
GENERIC_NOISE = ["吵", "噪音", "安靜", "聲音"]
# 只有和籠統的吵不吵一起出現才算周邊環境（「衣服可以晾外面嗎」不算）
OUTSIDE_WORDS = ["外面", "外頭", "窗外"]
# 「吵」＋講到住在這裡的人（例如「其他租客會很吵嗎」）：算問到鄰居與同住房客
PEOPLE_WORDS = ["租客", "房客", "住的人", "住這裡的人", "學生"]


def detect_topics(text):
    """回傳文字中提到的所有風險 key（依 RISKS 順序）。"""
    text = (text or "").lower()
    for phrase in NOT_RISK_PHRASES:
        text = text.replace(phrase, "")
    found = {key for key, item in RISKS.items() if any(word in text for word in item["keywords"])}
    if any(word in text for word in GENERIC_NOISE):
        if any(word in text for word in OUTSIDE_WORDS):
            found.add("surroundings")
        if any(word in text for word in PEOPLE_WORDS):
            found.add("neighbors")
        if not found & {"noise", "surroundings", "neighbors"}:
            found.add("noise")
    return [key for key in RISKS if key in found]


def detect_topic(text):
    """相容舊介面：回傳第一個命中的風險，沒有則 None。"""
    topics = detect_topics(text)
    return topics[0] if topics else None


def detect_decision(text):
    """回傳 'refuse'、'accept' 或 None。問句形式不算決定。"""
    text = (text or "").strip()
    if any(q in text for q in DECISION_QUESTIONS):
        return None
    if any(w in text for w in REFUSE_WORDS):
        return "refuse"
    if any(w in text for w in ACCEPT_WORDS):
        return "accept"
    return None


EVIDENCE_WINDOW = 3   # 要求證明可以算給前面幾句問到的主題（含這句）


def record_evidence(text, topics, state):
    """這句話有要求證明／實際確認／問具體細節時記下來，算給這句和前兩句的主題。

    例如「會漏水嗎」→「有電梯嗎」→「可以給我看修繕紀錄嗎」：最後一句也算給漏水。
    """
    text = (text or "").lower()
    recent = (state.get("recent_topics") or [])[-(EVIDENCE_WINDOW - 1):]
    keys = list(topics) + [k for sentence in recent for k in sentence]
    for key in dict.fromkeys(keys):
        if any(word in text for word in RISKS[key]["evidence"]):
            state.setdefault("evidence", {})[key] = True
    state["recent_topics"] = (recent + [list(topics)])[-(EVIDENCE_WINDOW - 1):]


def landlord_reply(text, state):
    """產生規則版房東回覆，並更新 state（會修改 state）。

    順序：風險問題 → 日常資料 → 租不租的表態 → 其他。
    例如「我要租，但電費怎麼算？」會回答電費；「我要租，幾號可以搬進去？」會回答入住時間。
    """
    topics = detect_topics(text)
    details = detect_details(text)
    decision = detect_decision(text)
    record_evidence(text, topics, state)
    state["last_topics"] = topics
    state["last_details"] = details
    if decision:
        state["decision"] = decision
    if topics:
        replies = []
        for key in topics:
            count = state["asked"].get(key, 0) + 1
            state["asked"][key] = count
            info = risk_info(state, key)
            if count == 1:
                replies.append(info["reply"])
            elif count == 2:
                replies.append(info["followup"])
            else:
                replies.append(REPLY_REPEAT)
        # 同一句話多個主題都重複時，只說一次「講過了」
        unique = list(dict.fromkeys(replies))
        # 房東一定知道的表面事實（例如熱水器裝在哪）照樣回答，接在後面
        unique += [detail_answer(state, k) for k in details if k in WITH_RISK]
        return "".join(unique)
    if details:
        return "".join(detail_answer(state, k) for k in details[:2])
    if decision == "refuse":
        return REPLY_REFUSE
    if decision == "accept":
        return REPLY_ACCEPT
    return REPLY_UNKNOWN


def status_text(state):
    return f"已提問 {state['questions']} 次｜已問到 {len(found_topics(state))}/{len(RISKS)} 類重點"


def submit(message, state, provider=None):
    """回傳 (messages, state, status, 清空後的輸入框)。

    provider 為 None 時使用規則回覆；否則由模型產生房東措辭。
    不論哪種模式，風險計分都由規則判斷，模型失敗時自動退回規則回覆。
    """
    state = deepcopy(state or fresh_state())
    text = (message or "").strip()
    if state["finished"]:
        return state["messages"], state, MSG_FINISHED, ""
    if not text:
        return state["messages"], state, MSG_EMPTY, ""
    if len(text) > MAX_INPUT_LENGTH:
        # 保留輸入內容讓使用者修改
        return state["messages"], state, MSG_TOO_LONG, message
    state["messages"].append({"role": "user", "content": text})
    state["questions"] += 1
    state["last_observation"] = ""
    reply = landlord_reply(text, state)
    status = status_text(state)
    if state.get("phase") == "viewing":   # 看屋中講話要花時間；看屋前、看完後傳訊息不花時間
        state["time_left"] = max(0.0, state["time_left"] - viewing.TALK_MINUTES)
    if provider is not None:
        # 延遲匯入，避免 engine 與 llm_landlord 循環匯入
        from llm_landlord import generate_landlord_reply
        llm_reply, error = generate_landlord_reply(provider, state)
        if llm_reply:
            reply = llm_reply
        else:
            status += f"｜{error}（本句改用規則回覆）"
    state["messages"].append({"role": "assistant", "content": f"{LANDLORD_PREFIX}{reply}"})
    _fire_timed_event(state)
    if state.get("phase") == "viewing" and state["time_left"] <= 0:
        status = _to_deciding(state, timeout=True)
    return state["messages"], state, status, ""


def senior_rule_tip(state, question=""):
    """規則版學長姐提示：先看問學長姐的這句話，沒有主題再看最近一次問房東的主題。

    玩家有打字問學長姐、而且 LLM Wiki 有相關頁面時，另外用口語講一句白話規定
    （來源不寫在對話裡，由 senior_help 記到 state["senior_refs"]，列在結算報告）。
    按鈕空白呼叫時只給一句生活提醒，保持簡短。
    """
    pages = senior_rule_pages(question)
    topics = detect_topics(question) or ([] if pages else state.get("last_topics") or [])
    if topics:
        tip = "".join(RISKS[k]["senior"] for k in topics[:2])  # 最多講兩件，像聊天不像清單
    elif pages:
        tip = "這個我之前有查過，大概是這樣："
    else:
        missing = [RISKS[k]["name"] for k in RISKS if k not in found_topics(state)]
        if missing:
            tip = f"欸你好像還沒問到{missing[0]}耶，可以問問看。"
        else:
            tip = "該問的都問得差不多了，房東講得含糊的地方再追問一下就好。"
    if pages:
        tip += "\n\n我之前查過：" + knowledge.page(pages[0])["plain"]
    return tip


def senior_rule_pages(question):
    return knowledge.search(question, limit=1)


def add_senior_refs(state, pages):
    refs = state.setdefault("senior_refs", [])
    refs += [name for name in pages if name not in refs]


def senior_help(state, question="", provider=None, kind=None):
    """回傳 (messages, state, status)。

    question：輸入框裡想問學長姐的話（可空白）。問學長姐不算問房東，不影響風險計分。
    provider 為 None 時使用規則提示；否則由模型產生，失敗時退回規則提示。
    兩種模式都拿不到房屋固定事實，不會劇透。
    """
    state = deepcopy(state or fresh_state())
    if state["finished"]:
        return state["messages"], state, MSG_FINISHED
    question = (question or "").strip()
    if len(question) > MAX_INPUT_LENGTH:
        return state["messages"], state, MSG_TOO_LONG
    state["help_count"] += 1
    if question:
        state["messages"].append({"role": "user", "content": f"{SENIOR_QUESTION_PREFIX}{question}"})
    status = MSG_SENIOR
    reply = None
    if provider is not None:
        from llm_senior import generate_senior_reply, reply_refs  # 延遲匯入，避免循環匯入
        reply, error = generate_senior_reply(provider, state, question, kind)
        if reply is None:
            status += f"｜{error}（改用預設提示）"
        else:
            add_senior_refs(state, reply_refs(state, question, reply))
    if reply is None and kind:
        reply = senior_quick_tip(state, kind, question)
        if kind == "reasonable" and last_exchange(state):
            add_senior_refs(state, senior_rule_pages(last_exchange(state)[0]))
    elif reply is None:
        reply = senior_rule_tip(state, question)
        add_senior_refs(state, senior_rule_pages(question))
    state["messages"].append({"role": "assistant", "content": f"{SENIOR_PREFIX}{reply}"})
    return state["messages"], state, status


# ---------- 學長姐：分享物件卡與快速提問（V0.6 階段 6）----------
# 規則回覆只用公開資訊（物件卡）、租客與房東的對話、筆記本，以及 RISKS 的一般提醒；不讀這一局的風險版本。
SHARE_MARK = "分享物件："
CHAT_MARK = "對話截圖："
# 快速提問：(按鈕文字, 傳給學長姐的話)；傳出去的話有禮貌的開場
QUICK_QUESTIONS = {
    "reasonable": ("傳對話截圖：這樣回合理嗎？", "學長姐好，請問房東這樣回合理嗎？"),
    "what_else": ("還有什麼該問的？", "學長姐好，請問我還有什麼該問的嗎？"),
    "price": ("這個價格貴嗎？", "學長姐好，請問這個價格會太貴嗎？"),
    "observed": ("我看到的這個是問題嗎？", "學長姐好，我在現場看到這個，請問這是問題嗎？"),
}

# 學長姐看行情後的建議：只依月租落在行情哪一段（公開資訊），不依這間的風險版本
PRICE_ADVICE = {
    "low": "便宜是好事，但比行情低這麼多，要問清楚為什麼這麼便宜；附近環境、鄰居最好挑晚上去看看。",
    "mid_low": "價格算合理，重點放在屋況和費用有沒有問清楚。",
    "mid_high": "價格在常見範圍，可以比較一下同價位的其他間，設備比較新的話也合理。",
    "high": "比行情貴，可以試著議價，或多看幾間比較；房東說「很搶手」不一定是真的。",
}
SHARE_ASK = "學長姐好，我最近在看這間，請問你覺得怎麼樣？"
SNIPPET_LIMIT = 80          # 對話截圖每一句最多幾個字
# 房東常見的含糊說法（只看房東已經說出口的話）
VAGUE_PHRASES = ["到時候再說", "相信我", "大家都", "都這樣", "放心", "很合理", "偶爾", "習慣", "就好了",
                 "再說", "沒什麼", "不用擔心", "沒問題啦", "之前", "已經修好"]
# 分享物件卡時學長姐先講的優點：只看物件卡上的標籤（公開資訊），最多講兩個
SHARE_PLUS = {
    "步行到學校約 10 分鐘": "離學校很近，走路大概 10 分鐘，很方便",
    "步行到學校約 15 分鐘": "走路到學校 15 分鐘左右，還算方便",
    "搭公車到學校約 15 分鐘": "搭公車到學校 15 分鐘，通勤還可以",
    "家具齊全": "家具看起來蠻齊全的，可以直接入住",
    "電梯": "有電梯，搬東西比較輕鬆",
    "管理員": "有管理員，進出比較安心",
    "騎樓可停機車": "騎樓可以停機車",
    "獨立衛浴": "有獨立衛浴，不用跟別人排隊洗澡",
    "可開伙": "可以開伙，能省一些伙食費",
    "適合三人合租": "跟朋友合租的話房租可以分攤",
}
# 依建物類型的一般經驗（物件卡上的公開資訊，每一局同一種建物都一樣，不代表這間有問題）：(可以問房東, 看屋時可以注意)
TYPE_TIPS = {
    "公寓": ("隔壁大概住什麼樣的人", "牆角有沒有壁癌，也安靜聽一下隔音"),
    "電梯大樓": ("管理費包含哪些、垃圾怎麼丟", "冷氣大概用了幾年，窗外吵不吵"),
    "透天厝": ("同一層住幾個人", "浴室通不通風，公共區乾不乾淨"),
    "頂樓加蓋": ("夏天會不會很熱", "天花板和窗框有沒有水痕"),
}
# 筆記是哪一類動作看到的 → 一般方向（只用來挑一般提醒，不代表這一局真的有問題）
NOTE_TOPICS = {"check_walls": "leak", "check_drain": "leak", "knock_wall": "noise", "listen": "noise", "timed": "noise",
               "test_ac": "repair", "hot_water": "repair", "check_fire": "repair", "check_meter": "electricity",
               "electric_bill": "electricity", "check_hallway": "neighbors", "check_trash": "surroundings",
               "walk_around": "surroundings", "read_contract": "contract"}


def share_card_text(state):
    """分享給學長姐的物件小卡（只有物件卡的公開資訊）：第一段是標題，各段用「；」分隔（標題本身可能有「｜」）。"""
    info = listing_info(state)
    parts = [info["title"], f"{info['rent']:,} 元／月", f"押金{info['deposit']}",
             f"{info['kind']}・{info['size']}・{info['floor']}", info["type"]]
    if info["extras"]:
        parts.append("、".join(info["extras"]))
    if info["tags"]:
        parts.append("、".join(info["tags"]))
    return SHARE_MARK + "；".join(parts)


def last_exchange(state):
    """最近一次「租客問、房東回」的兩句話（對話截圖用；只有畫面上看得到的對話）。沒有就回 None。"""
    messages = state["messages"]
    for i in range(len(messages) - 1, 0, -1):
        answer, question = messages[i], messages[i - 1]
        if (answer["role"] == "assistant" and answer["content"].startswith(LANDLORD_PREFIX)
                and question["role"] == "user" and not question["content"].startswith(SENIOR_QUESTION_PREFIX)):
            return question["content"], answer["content"][len(LANDLORD_PREFIX):]
    return None


def _snippet(text):
    text = " ".join(text.split())
    return text if len(text) <= SNIPPET_LIMIT else text[:SNIPPET_LIMIT] + "…"


def chat_card_text(state):
    """傳給學長姐的對話截圖（最近一問一答），格式：標記＋「我：…」換行「房東：…」。"""
    question, answer = last_exchange(state)
    return f"{CHAT_MARK}我：{_snippet(question)}\n房東：{_snippet(answer)}"


def senior_quick_options(state):
    """學長姐面板現在可以用的快速提問（公開資訊）：問過房東才有「對話截圖」；
    看屋中、看完後筆記本有東西時才有「我看到的這個」。"""
    keys = (["reasonable"] if last_exchange(state) else []) + ["what_else", "price"]
    if state.get("phase") in ("viewing", "deciding") and state.get("notebook"):
        keys.append("observed")
    return [{"id": key, "label": QUICK_QUESTIONS[key][0]} for key in keys]


def _last_landlord_line(state):
    for msg in reversed(state["messages"]):
        if msg["role"] == "assistant" and msg["content"].startswith(LANDLORD_PREFIX):
            return msg["content"][len(LANDLORD_PREFIX):]
    return ""


def senior_quick_tip(state, kind, question=""):
    """規則版快速提問回覆（1～3 句，不說這一局哪裡有問題）。"""
    info = listing_info(state)
    if kind == "share":
        plus = [SHARE_PLUS[t] for t in info["tags"] if t in SHARE_PLUS][:2]
        tip = "收到～" + ("；".join(plus) if plus else "這間的條件看起來還不錯") + "。"
        ask, look = TYPE_TIPS.get(info["type"], ("住起來的狀況", "屋況和周邊環境"))
        if "電費另計" in info["extras"]:
            ask = "電費一度怎麼算、" + ask
        return tip + f"可以問房東{ask}；看屋時可以注意{look}。"
    if kind == "reasonable":   # 看的是對話截圖裡的那一問一答
        exchange = last_exchange(state)
        if not exchange:
            return "你還沒問房東什麼耶，先問問看，再跟我說他怎麼回。"
        asked, line = exchange
        vague = next((p for p in VAGUE_PHRASES if p in line), "")
        pages = senior_rule_pages(asked)
        if vague:
            tip = f"他說「{vague}」這種講法有點含糊，可以請他講清楚，或拿東西給你看。"
        elif pages:
            tip = "這個跟規定有關，房東講的不一定對，先對照一下規定，談好的最好寫進合約。"
        else:
            tip = "聽起來還算具體，不過口說無憑，重要的最好寫進合約或拍照留底。"
        topics = detect_topics(asked)
        if topics:
            tip += RISKS[topics[0]]["senior"]
        if pages:   # 跟規定有關（例如租屋補助）：用 Wiki 的白話說明
            tip += "\n\n我之前查過：" + knowledge.page(pages[0])["plain"]
        return tip
    if kind == "what_else":
        missing = [RISKS[k]["name"] for k in RISKS if k not in found_topics(state)]
        if not missing:
            return "大方向你都問過了，房東講得含糊的地方再追問一下，能到現場看的就親眼看。"
        return f"你好像還沒問到{'跟'.join(missing[:2])}，可以問問看。"
    if kind == "price":
        found = market.summary(info["rent"], info["kind"])
        tip = "我查過行情：" + found["text"] + PRICE_ADVICE[found["position"]]
        if info["extras"]:
            tip += f"記得把{'、'.join(info['extras'])}也算進去，每個月實際要付多少才是真的價錢。"
        return tip
    if kind == "observed":
        note = state["notebook"][-1] if state.get("notebook") else {}
        topic = NOTE_TOPICS.get(note.get("action"))
        tip = "光聽你描述我也不能確定，可以直接問房東這是怎麼來的、多久了、有沒有處理過，最好拍照留底。"
        if topic:
            tip += RISKS[topic]["senior"]
        return tip
    return senior_rule_tip(state, question)


def senior_quick(state, kind, provider=None):
    """學長姐面板的快速提問或分享物件卡（點了直接送出）。回傳 (messages, state, status)。"""
    state = state or fresh_state()
    if state.get("finished"):
        return state["messages"], state, MSG_FINISHED
    if kind == "share":
        question = f"{share_card_text(state)}\n{SHARE_ASK}"
    elif kind in QUICK_QUESTIONS:
        if kind not in [o["id"] for o in senior_quick_options(state)]:
            return state["messages"], state, MSG_NO_NOTE if kind == "observed" else MSG_NO_EXCHANGE
        question = QUICK_QUESTIONS[kind][1]
        if kind == "reasonable":
            question = f"{chat_card_text(state)}\n{question}"
        if kind == "observed":
            question += f"「{state['notebook'][-1]['text']}」"
    else:
        return state["messages"], state, MSG_BAD_QUICK
    return senior_help(state, question, provider, kind=kind)


def build_report(state):
    from scoring import build_report as _build  # 延遲匯入，避免循環匯入
    return _build(state)


def finish(state):
    """回傳 (messages, state, status)。結束後才公開這一局的真相與評分。"""
    state = deepcopy(state or fresh_state())
    if state["finished"]:
        return state["messages"], state, MSG_FINISHED
    state["finished"] = True
    state["phase"] = "settled"
    state["messages"].append({"role": "assistant", "content": build_report(state)})
    return state["messages"], state, MSG_END


def decline(state, reason=""):
    """租客禮貌婉拒這間：說一句婉拒的話、房東依個性回應，然後結算。回傳 (messages, state, status)。

    reason：輸入框裡自己想說的婉拒理由（可空白，空白時用預設的客氣說法）。房東回應是固定句子，不呼叫模型。
    """
    state = deepcopy(state or fresh_state())
    if state["finished"]:
        return state["messages"], state, MSG_FINISHED
    reason = (reason or "").strip()
    if len(reason) > MAX_INPUT_LENGTH:
        return state["messages"], state, MSG_TOO_LONG
    state["messages"].append({"role": "user", "content": reason or DECLINE_DEFAULT})
    state["messages"].append({"role": "assistant", "content": f"{LANDLORD_PREFIX}{persona_of(state)['decline']}"})
    state["decision"] = "refuse"
    state["declined"] = True
    return finish(state)


# ---------- 現場看屋（V0.6 階段 3） ----------
def _say(state, tenant, landlord):
    if tenant:
        state["messages"].append({"role": "user", "content": tenant})
    if landlord:
        state["messages"].append({"role": "assistant", "content": f"{LANDLORD_PREFIX}{landlord}"})


def _to_deciding(state, timeout=False):
    state["phase"] = "deciding"
    if timeout:
        _say(state, "", VIEW_TIMEOUT_REPLY)
    return MSG_DECIDING


def start_scheduling(state):
    """約看屋（可以完全跳過訊息詢問）：房東提供 3 個時段。回傳 (messages, state, status)。"""
    state = deepcopy(state or fresh_state())
    if state["finished"]:
        return state["messages"], state, MSG_FINISHED
    if state.get("phase", "listing") != "listing":
        return state["messages"], state, MSG_NOT_LISTING
    state["phase"] = "scheduling"
    _say(state, SCHEDULE_ASK, viewing.slot_offer_text(state))
    return state["messages"], state, MSG_SCHEDULE


def choose_slot(state, index):
    """選第 index 個時段（0 起算），進入現場看屋。回傳 (messages, state, status)。"""
    state = deepcopy(state or fresh_state())
    if state["finished"]:
        return state["messages"], state, MSG_FINISHED
    if state.get("phase") != "scheduling":
        return state["messages"], state, MSG_NOT_SCHEDULING
    slots = viewing.slots_of(state)
    if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(slots):
        return state["messages"], state, MSG_BAD_SLOT
    slot = dict(slots[index])
    label = viewing.slot_label(slot)
    state.update(phase="viewing", slot=slot, time_left=viewing.TOTAL_MINUTES, done_actions=[], sounds=[],
                 timed_event=viewing.plan_timed_event(state["scenario"], slot))
    arrive = SLOT_ARRIVE_RAIN if slot["weather"] == "rain" else SLOT_ARRIVE
    _say(state, SLOT_PICK.format(label=label), arrive.format(label=label))
    return state["messages"], state, MSG_VIEWING.format(total=viewing.TOTAL_MINUTES)


def time_status(state):
    return f"看屋剩 {state['time_left']:g} 分鐘"


def observe(state, action, provider=None):
    """現場做一個觀察動作：扣時間、記進筆記本；看到有問題的線索時房東會解釋。回傳 (messages, state, status)。

    provider 為 None 時房東用固定解釋；否則由模型依個性回應（不可否認玩家已看到的事），失敗時退回固定解釋。
    """
    state = deepcopy(state or fresh_state())
    if state["finished"]:
        return state["messages"], state, MSG_FINISHED
    if action not in viewing.actions_of(scenario_of(state)["building"]):     # 沒有廚房的房子不能看廚房
        return state["messages"], state, MSG_BAD_ACTION
    if state.get("phase") != "viewing":
        return state["messages"], state, MSG_NOT_VIEWING
    if action in state["done_actions"]:
        return state["messages"], state, MSG_ACTION_DONE
    if action in viewing.NEED_DOWNSTAIRS and viewing.STREET_ACTION not in state["done_actions"]:
        return state["messages"], state, MSG_NEED_DOWNSTAIRS
    need = viewing.ACTIONS[action]["minutes"]
    if state["time_left"] < need:
        return state["messages"], state, MSG_NO_TIME.format(need=need, left=f"{state['time_left']:g}")
    state["time_left"] -= need
    state["done_actions"].append(action)
    text, found = viewing.observe_text(state, action)
    state["notebook"].append({"action": action, "text": text})
    if action == "listen":
        state.setdefault("sounds", []).extend(viewing.listen_sounds(state, found))
    for key, clue in found:
        _record_clue(state, key, clue["text"], clue["key"])
        if clue["herring"]:
            state["seen_herrings"].append({"risk": key, "text": clue["text"], "note": clue["note"]})
    state["messages"].append({"role": "assistant",
                              "content": f"{OBSERVE_PREFIX}{viewing.ACTIONS[action]['label']}：{text}"})
    status = time_status(state)
    excuses = viewing.landlord_excuses(state, found)
    if excuses:   # 只有看到真正的問題時房東才開口解釋（也省模型額度）
        reply = "".join(excuses)
        if provider is not None:
            from llm_landlord import generate_landlord_reply   # 延遲匯入，避免循環匯入
            state.update(last_observation=text, last_topics=[], last_details=[])
            llm_reply, error = generate_landlord_reply(provider, state)
            state["last_observation"] = ""
            if llm_reply:
                reply = llm_reply
            else:
                status += f"｜{error}（房東改用預設說法）"
        _say(state, "", reply)
    _fire_timed_event(state)
    if state["time_left"] <= 0:
        status = _to_deciding(state, timeout=True)
    return state["messages"], state, status


def _record_clue(state, key, text, is_key):
    """記下看到／聽到的線索（同一句只記一次）。"""
    seen = state.setdefault("seen_clues", [])
    if not any(c["risk"] == key and c["text"] == text for c in seen):
        seen.append({"risk": key, "text": text, "key": is_key})
    if is_key:
        state["seen_keys"][key] = True


def _fire_timed_event(state):
    """看屋時間到了事件的分鐘數，就「突然聽到」一次（規格 §5.2）：寫進對話、筆記與聲音氣泡，房東不主動解釋。"""
    event = viewing.due_event(state)
    if not event:
        return
    event["fired"] = True
    text = f"{TIMED_PREFIX}{event['text']}"
    state["notebook"].append({"action": "timed", "text": text})
    state.setdefault("sounds", []).append({"source": "timed", "direction": event["direction"], "text": event["text"]})
    state["messages"].append({"role": "assistant", "content": f"{OBSERVE_PREFIX}{text}"})
    if event["risk"]:
        _record_clue(state, event["risk"], event["text"], event["key"])


def end_viewing(state):
    """玩家按「看完了」。回傳 (messages, state, status)。"""
    state = deepcopy(state or fresh_state())
    if state["finished"]:
        return state["messages"], state, MSG_FINISHED
    if state.get("phase") != "viewing":
        return state["messages"], state, MSG_NOT_VIEWING
    _say(state, VIEW_DONE_SAY, VIEW_DONE_REPLY)
    return state["messages"], state, _to_deciding(state)


def accept(state, reason=""):
    """看完屋後決定租這間，然後結算。回傳 (messages, state, status)。決定評語在階段 5。"""
    state = deepcopy(state or fresh_state())
    if state["finished"]:
        return state["messages"], state, MSG_FINISHED
    if state.get("phase") != "deciding":
        return state["messages"], state, MSG_NOT_DECIDING
    reason = (reason or "").strip()
    if len(reason) > MAX_INPUT_LENGTH:
        return state["messages"], state, MSG_TOO_LONG
    _say(state, reason or ACCEPT_DEFAULT, ACCEPT_REPLY)
    state["decision"] = "accept"
    return finish(state)


def demo_game(house_no=1):
    """示範模式：第一間固定是 DEMO 情境，之後每一間用固定 seed，每次重玩都一樣。"""
    if house_no == 1:
        return fresh_state(DEMO)
    return new_game(DEMO_SEED + house_no)


def reset(seed=None, house_no=1, demo=False):
    """開新的一局（隨機情境；demo=True 時用示範情境）。回傳 (messages, state, status, 清空後的輸入框)。

    house_no：這是今天看的第幾間（婉拒後看下一間時 +1）。
    """
    state = demo_game(house_no) if demo else new_game(seed)
    state["house_no"] = house_no
    status = MSG_START if house_no == 1 else MSG_NEXT_HOUSE.format(n=house_no)
    return state["messages"], state, status, ""
