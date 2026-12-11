"""租屋知識庫：讀取 LLM Wiki 的頁面，給學長姐引用、放進結算報告。

資料在 knowledge/wiki/。這份 Wiki 是 -llm-wiki-rental 專案整理的政府法規與內政部契約範本，
每頁都有 YAML frontmatter。程式只讀資料、不修改，全部離線，不連網。
只使用每頁的「白話」摘要、標題、來源名稱與日期，不自行推論法律效果。
Wiki 的內容不是即時法規，也不是法律意見；畫面上會附上來源和日期，方便玩家自己查證。
"""
import re
from functools import lru_cache
from pathlib import Path

WIKI_DIR = Path(__file__).with_name("wiki")
ANSWER_SECTIONS = ("concepts", "scenarios")   # 可拿來回答的頁；sources/ 只用來顯示來源名稱

# 玩家常用的口語說法 → 頁面（補 aliases 不足的地方）。字典順序也是同分時的優先順序。
EXTRA_KEYWORDS = {
    "deposit-not-returned": ["押金不退", "不退押金", "押金被扣", "不還押金", "扣押金"],
    "deposit": ["押金", "保證金"],
    "rent-and-fees": ["電費", "一度", "每度", "公共電費", "公設電費", "管理費", "漲價", "房屋稅"],
    "landlord-raises-rent": ["漲房租", "漲租", "調漲", "調租"],
    "contract-review-period": ["審閱", "帶回去看", "先看合約", "先看契約"],
    "prohibited-terms": ["不得記載", "不能寫", "僅供參考", "遷戶籍", "遷入戶籍", "設籍", "繳回"],
    "landlord-wont-repair": ["不修", "不肯修", "不幫修"],
    "repair-responsibility": ["修繕", "維修", "誰修", "修理費", "壞了", "壞掉", "誰負責"],
    "need-to-move-out-early": ["提前搬", "提早搬"],
    "early-termination": ["提前解約", "提前退租", "提早解約", "解約", "違約金"],
    "move-in-day": ["收據", "拍照", "存證", "入住"],
    "move-out-handover": ["退租", "點交", "遺留"],
    "renting-from-sublandlord": ["二房東", "轉租", "屋主同意"],
    "student-applies-subsidy": ["租補", "租屋補助", "租金補助", "補貼", "補助"],
    "rent-subsidy-lease-requirements": ["頂加", "頂樓加蓋", "違建"],
    "before-signing-checklist": ["簽約", "現況確認", "滲漏水"],
    "dispute-mediation": ["調處", "糾紛", "申訴", "檢舉", "吵架"],
    "lease-expiry": ["續約", "到期"],
    "tenant-obligations": ["賠償", "弄壞", "失火"],
}

_DATE_RE = re.compile(r"([\w-]+)\s*:\s*(\d{4}-\d{2}-\d{2})")


def _parse_list(value):
    value = value.strip().strip("[]")
    return [item.strip() for item in value.split(",") if item.strip()]


def _parse_page(path):
    text = path.read_text(encoding="utf-8")
    meta = {}
    body = text
    if text.startswith("---"):
        _, front, body = text.split("---", 2)
        for line in front.strip().splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip()
    plain = ""
    for line in body.splitlines():
        if line.startswith("> 白話："):
            plain = line[len("> 白話："):].strip()
            break
    raw_dates = meta.get("source_date", "")
    sources = _parse_list(meta.get("sources", ""))
    dates = dict(_DATE_RE.findall(raw_dates))
    if not dates and re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_dates):
        dates = {name: raw_dates for name in sources} or {path.stem: raw_dates}
    return {
        "name": path.stem,
        "section": path.parent.name,
        "title": meta.get("title", path.stem),
        "aliases": _parse_list(meta.get("aliases", "")),
        "sources": sources,
        "source_dates": dates,
        "updated": meta.get("updated", ""),
        "plain": plain,
    }


@lru_cache(maxsize=1)
def load_pages():
    """回傳 {頁面代號: 頁面資料}；資料夾不存在時回傳空 dict（遊戲照常可玩）。"""
    pages = {}
    if not WIKI_DIR.is_dir():
        return pages
    for section in ANSWER_SECTIONS + ("sources",):
        for path in sorted((WIKI_DIR / section).glob("*.md")):
            pages[path.stem] = _parse_page(path)
    return pages


def page(name):
    return load_pages().get(name)


def _keywords(item):
    words = [item["title"]] + item["aliases"] + EXTRA_KEYWORDS.get(item["name"], [])
    return [w.lower() for w in words if w]


def search(text, limit=2):
    """找出跟這句話有關的頁面代號（只找 concepts/scenarios，且要有白話摘要）。

    依命中的關鍵字總長度排序，同分時照 EXTRA_KEYWORDS 的順序。
    """
    text = (text or "").lower()
    if not text.strip():
        return []
    order = {name: i for i, name in enumerate(EXTRA_KEYWORDS)}
    scored = []
    for name, item in load_pages().items():
        if item["section"] not in ANSWER_SECTIONS or not item["plain"]:
            continue
        score = sum(len(word) for word in set(_keywords(item)) if word in text)
        if score:
            scored.append((-score, order.get(name, len(order)), name))
    return [name for _, _, name in sorted(scored)[:limit]]


def source_line(name, max_sources=2):
    """例：「租賃住宅市場發展及管理條例（2023-02-08）等；Wiki 更新 2026-11-12」。"""
    item = page(name)
    if not item:
        return ""
    names = []
    for source in item["sources"] or list(item["source_dates"]):
        source_page = page(source)
        label = source_page["title"] if source_page else source
        date = item["source_dates"].get(source)
        names.append(f"{label}（{date}）" if date else label)
    shown = "、".join(names[:max_sources]) + ("等" if len(names) > max_sources else "")
    updated = f"；Wiki 更新 {item['updated']}" if item["updated"] else ""
    return f"{shown}{updated}" if shown else updated.lstrip("；")


def cite(name):
    """一行引用：「LLM Wiki〈押金〉，來源：…」。"""
    item = page(name)
    return f"LLM Wiki〈{item['title']}〉，來源：{source_line(name)}" if item else ""


def plain_note(name):
    """白話摘要＋出處，給學長姐（規則模式）在玩家主動問時附上。"""
    item = page(name)
    if not item:
        return ""
    return f"📚 {item['plain']}\n（{cite(name)}）"


def prompt_excerpt(names):
    """給 LLM 學長姐的參考資料：每頁一行「〈標題〉白話摘要」。"""
    lines = []
    for name in names:
        item = page(name)
        if item:
            lines.append(f"- 〈{item['title']}〉{item['plain']}")
    return "\n".join(lines)


def cited_pages(text, names):
    """回覆裡用〈標題〉引用到的頁面代號（依 names 順序）。"""
    return [name for name in names if page(name) and f"〈{page(name)['title']}〉" in (text or "")]
