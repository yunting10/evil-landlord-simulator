"""V0.6 評分與報告：透明、可重現的檢查清單評分（不呼叫任何模型）。

每類風險 3 分（8 類共 24 分），換算成 100 分：
  1. 問到：有問到這一類（訊息或看屋時；state["asked"] ≥ 1）
  2. 追問：同一類問了 2 次以上（有問題的房子，追問房東才會承認）；
     非文件型風險追問具體細節（例如「漏在哪裡」「幾點」，命中 engine.RISKS["evidence"]）也算追問
  3. 實際確認：在現場看到這一類的 key 線索（viewing.py）；
     電費、押金、契約這類文件型風險，也可以在對話中要求佐證、要求寫進合約（關鍵字見 engine.RISKS["evidence"]）。
「其實沒問題」的類別同樣計分；問到並實際確認後判定為「確認沒問題」。
實際確認是最強的證據：只要實際確認了，這一類直接拿滿 3 分，沒做的「問到／追問」標成「已由實際確認涵蓋」
（checks 仍記錄玩家實際做了什麼，covered 列出被涵蓋的項目）。

決定評語（decision_review）另外顯示、不併入 100 分：依「這間真正有問題的類別」與「玩家發現了哪些」
（看到 key 線索，或追問到房東承認）判斷，共 6 種情況，例如發現問題後婉拒給正面回饋。
同一份對話與看屋紀錄一定得到同樣分數與評語。判斷依據是關鍵字規則，報告中會寫出每一分的理由。
"""
from engine import RISKS, found_topics, risk_info
import market
from scenario import building_of, listing_info, persona_of

POINTS_PER_RISK = 3
GRADES = [(80, "精明租客"), (50, "還算小心"), (25, "有點危險"), (0, "很容易被坑")]
DOC_RISKS = ["electricity", "deposit", "contract"]   # 文件型：對話中要求佐證也算實際確認
CHECKS = ["問到", "追問", "實際確認"]

DISCLAIMER = "評分依關鍵字與現場觀察規則判斷；問到主題不等於識破房東話術，也不是法律風險評估。"
# 分數只涵蓋遊戲的八類風險（2026-12-09 使用者提醒：100 分不代表真實看屋沒有其他風險）
SCOPE_NOTE = ("這個分數只看遊戲裡的八類常見風險；真實看屋還有很多沒列進來的事，"
              "例如房東是不是屋主、建物是否合法、夜歸路線與治安、和室友處不處得來、簽約與入住點交，都要另外確認。")
PERFECT_NOTE = "八類都確認到了！不過滿分不代表這間房子完全沒問題，" + SCOPE_NOTE
WIKI_NOTE = ("相關規定整理自租賃住宅市場發展及管理條例、住宅租賃定型化契約應記載及不得記載事項"
             "與內政部住宅租賃契約書範本（括號內為條號），僅供學習、不是法律意見；實際以主管機關最新公告為準。")


def confirmed(state, key):
    """實際確認：看到 key 線索；文件型風險也可以靠對話要求佐證。"""
    if state.get("seen_keys", {}).get(key):
        return True
    return key in DOC_RISKS and bool(state.get("evidence", {}).get(key))


def followed_up(state, key):
    """追問：問 2 次以上；非文件型風險追問具體細節也算。"""
    if state["asked"].get(key, 0) >= 2:
        return True
    return key not in DOC_RISKS and bool(state.get("evidence", {}).get(key))


def discovered(state, key):
    """玩家是否「發現」了這項問題：看到 key 線索，或追問到房東承認。"""
    return bool(state.get("seen_keys", {}).get(key)) or state["asked"].get(key, 0) >= 2


def _verdict(kind, asked, seen, sure, followed=False):
    if kind == "risk":
        if seen and asked >= 2:
            return "追問＋現場確認：問題完全被你掌握"
        if seen:
            return "實際確認：你在現場看到了問題"
        if asked >= 2:
            return "識破：追問後房東承認了問題"
        if followed:
            return "有追問細節，但房東沒有承認問題（可以再問一次或到現場確認）"
        if asked == 1:
            return "只問一次，被房東含糊帶過"
        return "沒問到，問題被藏起來了"
    if sure:
        return "確認沒問題"
    if asked:
        return "問過，房東說沒問題（這項其實沒問題，但你還沒實際確認）"
    return "沒問到（這項其實沒問題，但你無從得知）"


def score_risk(state, key):
    """回傳單項評分（dict），含得分、各檢查項目、判定說明與這類看到的線索。"""
    info = risk_info(state, key)
    asked = state["asked"].get(key, 0)
    sure = confirmed(state, key)
    followed = followed_up(state, key)
    checks = {"問到": asked >= 1, "追問": followed, "實際確認": sure}
    covered = [name for name, ok in checks.items() if sure and not ok]   # 實際確認後不再扣問到／追問的分
    seen = bool(state.get("seen_keys", {}).get(key))
    clues = [c["text"] for c in state.get("seen_clues", []) if c["risk"] == key and c["key"]]
    return {
        "key": key,
        "name": info["name"],
        "kind": info["kind"],
        "truth": info["truth"],
        "wiki": info.get("wiki", []),
        "checks": checks,
        "covered": covered,
        "points": POINTS_PER_RISK if sure else sum(checks.values()),
        "verdict": _verdict(info["kind"], asked, seen, sure, followed),
        "clues": clues,
        "discovered": info["kind"] == "risk" and discovered(state, key),
    }


def score_game(state):
    items = [score_risk(state, key) for key in RISKS]
    points = sum(item["points"] for item in items)
    total = POINTS_PER_RISK * len(items)
    score = round(points * 100 / total)
    grade = next(label for threshold, label in GRADES if score >= threshold)
    return {"items": items, "points": points, "total": total, "score": score, "grade": grade}


def decision_of(state):
    """'accept'（決定租）、'decline'（婉拒或表示不租）或 'none'（沒做決定就結束）。"""
    if state.get("declined") or state.get("decision") == "refuse":
        return "decline"
    if state.get("decision") == "accept":
        return "accept"
    return "none"


def _names(items):
    return "、".join(item["name"] for item in items)


def decision_review(state, result=None):
    """決定評語：{"case", "tone"(good/ok/warn), "text", "short"}。6 種情況＋沒做決定。"""
    result = result or score_game(state)
    risky = [item for item in result["items"] if item["kind"] == "risk"]
    found = [item for item in risky if item["discovered"]]
    missed = [item for item in risky if not item["discovered"]]
    decision = decision_of(state)
    if decision == "decline":
        if not risky:
            return {"case": "decline_clean", "tone": "ok", "short": "你婉拒了（這間其實沒什麼問題）",
                    "text": "這間其實沒大問題；不過覺得不適合本來就可以婉拒，不用勉強。"}
        if found:
            text = f"你發現了 {_names(found)}，婉拒是明智的決定。"
            if missed:
                text += f"另外這間還有 {_names(missed)} 的問題你沒發現，下次可以多看看、多問問。"
            return {"case": "decline_found", "tone": "good", "text": text,
                    "short": f"你發現 {len(found)} 個問題並婉拒"}
        first = missed[0]
        return {"case": "decline_missed", "tone": "ok", "short": "你婉拒了，但沒發現這間的問題",
                "text": f"婉拒沒問題，但你其實沒發現 {_names(missed)} 的問題。下次可以試試：{RISKS[first['key']]['tip']}"}
    if decision == "accept":
        if not risky:
            return {"case": "accept_clean", "tone": "good", "short": "你決定租（好選擇）",
                    "text": "好選擇。這間的各項都沒問題，簽約時記得把談好的條件寫進合約。"}
        if found:
            text = (f"你知道有 {_names(found)} 的問題還是決定租。簽約前要把處理方式（誰負責、怎麼改善、費用怎麼算）"
                    "寫進合約，入住時拍照留下現況。")
            if missed:
                text += f"另外你沒發現 {_names(missed)}，入住後可能會遇到。"
            return {"case": "accept_aware", "tone": "ok", "text": text, "short": "你知道問題仍決定租"}
        return {"case": "accept_unaware", "tone": "warn", "short": "你沒發現問題就決定租",
                "text": f"你沒發現這間的問題就決定租，入住後可能會遇到：{_names(missed)}。"}
    return {"case": "none", "tone": "ok", "short": "沒有做決定就結束",
            "text": "你沒有做出租或不租的決定就結束了這一間。"}


# 已經問到、但還沒實際確認時的下一步（只依玩家做了什麼，與這一局的風險版本無關；動作名稱與看屋畫面一致）
NEXT_STEPS = {
    "electricity": "請房東拿最近的電費單來看，對照每度單價是怎麼算的",
    "leak": "到現場看窗框、牆角、天花板，下雨天去看最準",
    "noise": "到現場敲敲隔間牆、關門聽聲音",
    "surroundings": "到樓下和巷口繞一圈，或換一個時段再去看",
    "neighbors": "到現場看走廊、鞋櫃、信箱，或選晚上的時段安靜待一分鐘聽聲音",
    "deposit": "請房東拿合約範本來看，確認押金那一條怎麼寫",
    "contract": "請房東拿合約範本來看，最好先帶回去看幾天",
    "repair": "到現場試開冷氣、開熱水，看看設備的狀況",
}


def tips(result):
    """沒拿滿分的類別給一條建議：還沒問到就給一般建議；已經問到就建議下一步怎麼實際確認。"""
    out = []
    for item in result["items"]:
        if item["points"] >= POINTS_PER_RISK:
            continue
        if item["checks"]["問到"]:
            tip = "這次有問到；下次可以再實際確認：" + NEXT_STEPS[item["key"]] + "。"
        else:
            tip = RISKS[item["key"]]["tip"]
        out.append({"name": item["name"], "tip": tip})
    return out


def report_data(state, slot_label=None):
    """結算報告的結構化資料（結算後才可以送到瀏覽器；含真相與房東個性）。"""
    result = score_game(state)
    review = decision_review(state, result)
    info = listing_info(state)
    price = market.summary(info["rent"], info["kind"])
    return {
        "house_no": state.get("house_no", 1),
        "building": building_of(state)["name"],
        "persona": persona_of(state)["name"],
        "slot": slot_label,
        "decision": decision_of(state),
        "review": review,
        "score": result["score"],
        "points": result["points"],
        "total": result["total"],
        "grade": result["grade"],
        "questions": state.get("questions", 0),
        "help_count": state.get("help_count", 0),
        "observed": len(state.get("done_actions", [])),
        "items": [{key: item[key] for key in ("key", "name", "kind", "checks", "covered", "points", "verdict", "truth",
                                              "clues", "discovered")}
                  | {"rules": [ref["note"] for ref in item["wiki"]]} for item in result["items"]],
        "price": {"rent": info["rent"], "position": price["position"], "text": price["text"],
                  "note": PRICE_NOTES.get((decision_of(state), price["position"]), "")},
        "herrings": [{"text": h["text"], "note": h["note"]} for h in state.get("seen_herrings", [])],
        "tips": tips(result),
        "disclaimer": DISCLAIMER,
        "scope_note": PERFECT_NOTE if result["score"] == 100 else SCOPE_NOTE,
        "wiki_note": WIKI_NOTE if any(item["wiki"] for item in result["items"]) else "",
    }


# 價格評語（只依月租在行情哪一段與玩家的決定，不併入分數）
PRICE_NOTES = {
    ("accept", "high"): "這間比行情貴，下次可以先問行情、試著議價，或多看幾間比較。",
    ("accept", "low"): "這間比行情便宜很多，便宜的原因要先問清楚，晚上再去看看環境和鄰居。",
}


def round_feedback(reports):
    """這一輪（多間）的整體回饋。reports：report_data 的清單。"""
    if not reports:
        return []
    lines = []
    missed = {}
    for report in reports:
        for item in report["items"]:
            if not item["checks"]["問到"] and not item["checks"]["實際確認"]:
                missed[item["name"]] = missed.get(item["name"], 0) + 1
    if missed:
        top = max(missed.values())
        names = [name for name, count in missed.items() if count == top]
        lines.append(f"你常漏問：{'、'.join(names[:3])}（{top}/{len(reports)} 間沒問到）")
    else:
        lines.append("每一間的八類重點你都有問到")
    methods = {"追問房東": 0, "現場觀察": 0, "要求看文件或寫進合約": 0}
    for report in reports:
        for item in report["items"]:
            if item["checks"]["追問"]:
                methods["追問房東"] += 1
            if item["clues"]:
                methods["現場觀察"] += 1
            elif item["checks"]["實際確認"]:
                methods["要求看文件或寫進合約"] += 1
    best = max(methods, key=methods.get)
    if methods[best]:
        lines.append(f"你最常用的確認方式：{best}（{methods[best]} 次）")
    else:
        lines.append("你還沒有追問或實際確認過任何一項；下次試試追問房東，或到現場親眼看看。")
    declined = sum(r["decision"] == "decline" for r in reports)
    accepted = sum(r["decision"] == "accept" for r in reports)
    good = sum(r["review"]["case"] == "decline_found" for r in reports)
    summary = f"這一輪看了 {len(reports)} 間：婉拒 {declined} 間、決定租 {accepted} 間"
    if good:
        summary += f"；其中 {good} 間是發現問題後婉拒"
    lines.append(summary + "。")
    return lines


def build_report(state):
    """文字版報告（/api/game/finish 與婉拒時寫進對話紀錄；內容與 report_data 相同）。"""
    data = report_data(state)
    found = found_topics(state)
    lines = [
        "**本次看屋報告**",
        "",
        f"第 {data['house_no']} 間｜房東：{data['persona']}｜房子：{data['building']}",
        "",
        f"**得分：{data['score']} / 100（{data['grade']}）**　（{data['points']}/{data['total']} 分）",
        "",
        data["scope_note"],
        "",
        f"**決定：** {data['review']['text']}",
        "",
        f"- 提問次數：{data['questions']}",
        f"- 呼叫學長姐：{data['help_count']} 次",
        f"- 已詢問風險（{len(found)}/{len(RISKS)}）：{'、'.join(RISKS[k]['name'] for k in found) or '尚未發現'}",
        f"- 尚未詢問：{'、'.join(RISKS[k]['name'] for k in RISKS if k not in found) or '全部都問到了！'}",
        f"- 有追問的項目：{'、'.join(i['name'] for i in data['items'] if i['checks']['追問']) or '無'}",
    ]
    lines += ["", "**逐項評分**（每項 3 分：問到／追問／實際確認）"]
    for item in data["items"]:
        mark = "【有問題】" if item["kind"] == "risk" else "【沒問題】"
        checks = "　".join(f"{name} {'✓' if ok else '（已由實際確認涵蓋）' if name in item['covered'] else '✗'}"
                          for name, ok in item["checks"].items())
        lines.append(f"- {mark} **{item['name']}** {item['points']}/{POINTS_PER_RISK}：{checks}")
        lines.append(f"  - 判定：{item['verdict']}")
        for clue in item["clues"]:
            lines.append(f"  - 你看到：{clue}")
        lines.append(f"  - 這次的真相：{item['truth']}")
        for note in item["rules"]:   # 規定內容取自 LLM Wiki，但報告裡不列 Wiki 頁名（使用者要求）
            lines.append(f"  - 相關規定：{note}")
    if data["herrings"]:
        lines += ["", "**看起來可疑、其實沒事的地方：**"]
        lines += [f"- {h['text']}（{h['note']}）" for h in data["herrings"]]
    if data["tips"]:
        lines += ["", "**下次可以注意：**"]
        lines += [f"- {t['name']}：{t['tip']}" for t in data["tips"]]
    lines += ["", "【有問題】＝這次真的有問題的項目，【沒問題】＝這次其實沒問題的項目。", DISCLAIMER]
    if data["wiki_note"]:
        lines += ["", data["wiki_note"]]
    return "\n".join(lines)
