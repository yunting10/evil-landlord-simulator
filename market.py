"""成大周邊租金行情：讀本機快照 knowledge/rent_ncku.json（遊戲執行時不連網、不呼叫 Twinkle Hub）。

- 雅房、分租套房：內政部 115 年上半年租金統計，東區「分租套(雅)房」四分位數（rent_ncku.json 的 primary）。
- 家庭式整層出租：租賃實價登錄，東區整戶出租三房（仲介或代管案件，可能偏高）。
行情、月租都是公開資訊；這裡不碰任何風險版本或真相。
"""
import json
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).with_name("knowledge") / "rent_ncku.json"
WHOLE_UNIT_KINDS = {"整層住家"}

POSITIONS = {
    "low": "低於 P25，比東區大多數同類型便宜",
    "mid_low": "在 P25 到中位數之間，算一般價位",
    "mid_high": "在中位數到 P75 之間，略高但還在常見範圍",
    "high": "高於 P75，比東區大多數同類型貴",
}


@lru_cache(maxsize=1)
def snapshot():
    return json.loads(PATH.read_text(encoding="utf-8"))


def market_for(kind):
    """依房型回傳比較基準：label、p25、p50、p75、n、source（以及整層的每人分攤中位數）。"""
    data = snapshot()
    if kind in WHOLE_UNIT_KINDS:
        source = data["sources"]["lvr_whole_unit"]
        row = source["by_rooms"]["3房"]
        return {"label": "東區整戶出租三房", "p25": row["p25"], "p50": row["p50"], "p75": row["p75"], "n": row["n"],
                "per_person_p50": row["per_person_p50"], "rooms": 3,
                "source": "內政部租賃實價登錄（2024-12～2026-11，仲介或代管案件，可能偏高）"}
    source = data["sources"][data["primary"]]
    row = source["by_type"]["分租套(雅)房"]
    return {"label": "東區分租套(雅)房", "p25": row["p25"], "p50": row["p50"], "p75": row["p75"], "n": row["n"],
            "source": "內政部 115 年上半年租金統計（2026-03-31 租金補貼有效租約）"}


def position(rent, market):
    """月租落在行情的哪一段：low／mid_low／mid_high／high。"""
    if rent < market["p25"]:
        return "low"
    if rent <= market["p50"]:
        return "mid_low"
    if rent <= market["p75"]:
        return "mid_high"
    return "high"


def summary(rent, kind):
    """給學長姐與報告用的一段行情說明（只含公開資訊與來源）。"""
    market = market_for(kind)
    where = position(rent, market)
    text = (f"{market['label']}的月租中位數 {market['p50']:,} 元（P25 {market['p25']:,}、P75 {market['p75']:,}，"
            f"{market['n']:,} 筆；資料：{market['source']}）。這間 {rent:,} 元，{POSITIONS[where]}。")
    if market.get("rooms"):
        text += f"三個人分攤每人約 {rent // market['rooms']:,} 元（行情每人中位數約 {market['per_person_p50']:,} 元）。"
    return {"position": where, "text": text, "source": market["source"], "market": market}
