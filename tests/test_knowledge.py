"""LLM Wiki 知識庫離線測試：讀檔、查詢、引用格式，以及情境裡引用的頁面都存在。"""
import re
import unittest
from unittest import mock

import knowledge
from scenario import RISK_VARIANTS


class TestLoadPages(unittest.TestCase):
    def test_pages_loaded(self):
        pages = knowledge.load_pages()
        self.assertEqual(len([p for p in pages.values() if p["section"] == "concepts"]), 16)
        self.assertEqual(len([p for p in pages.values() if p["section"] == "scenarios"]), 9)
        self.assertEqual(len([p for p in pages.values() if p["section"] == "sources"]), 7)

    def test_every_page_has_title_plain_and_dates(self):
        for name, item in knowledge.load_pages().items():
            with self.subTest(page=name):
                self.assertTrue(item["title"])
                self.assertTrue(item["plain"])          # 每頁都有「白話」摘要
                self.assertTrue(item["source_dates"])   # 每頁都能對到來源日期
                self.assertRegex(item["updated"], r"^\d{4}-\d{2}-\d{2}$")

    def test_single_date_frontmatter(self):
        item = knowledge.page("deposit-not-returned")    # source_date: 2023-02-08（不是 dict）
        self.assertEqual(set(item["source_dates"].values()), {"2023-02-08"})

    def test_missing_folder_is_harmless(self):
        knowledge.load_pages.cache_clear()
        try:
            with mock.patch.object(knowledge, "WIKI_DIR", knowledge.WIKI_DIR / "不存在"):
                self.assertEqual(knowledge.load_pages(), {})
                self.assertEqual(knowledge.search("押金"), [])
                self.assertEqual(knowledge.plain_note("deposit"), "")
        finally:
            knowledge.load_pages.cache_clear()


class TestSearch(unittest.TestCase):
    CASES = {
        "押金最多可以收幾個月": "deposit",
        "押金不退怎麼辦": "deposit-not-returned",
        "公共電費合理嗎": "rent-and-fees",
        "合約可以帶回去看嗎": "contract-review-period",
        "跟二房東租要注意什麼": "renting-from-sublandlord",
        "冷氣壞了誰修": "repair-responsibility",
        "房東說租期中要漲房租": "landlord-raises-rent",
        "合約寫廣告僅供參考可以嗎": "prohibited-terms",
    }

    def test_cases(self):
        for text, expected in self.CASES.items():
            with self.subTest(text=text):
                self.assertEqual(knowledge.search(text, limit=1), [expected])

    def test_no_match(self):
        self.assertEqual(knowledge.search("隔音好嗎"), [])
        self.assertEqual(knowledge.search(""), [])

    def test_sources_pages_not_returned(self):
        self.assertNotIn("rental-housing-act", knowledge.search("租賃條例 押金", limit=5))


class TestCitation(unittest.TestCase):
    def test_cite_has_title_sources_and_dates(self):
        text = knowledge.cite("deposit")
        self.assertIn("〈押金〉", text)
        self.assertIn("租賃住宅市場發展及管理條例（2023-02-08）", text)
        self.assertIn("Wiki 更新 2026-11-12", text)

    def test_cited_pages(self):
        self.assertEqual(knowledge.cited_pages("〈押金〉有寫", ["rent-and-fees", "deposit"]), ["deposit"])
        self.assertEqual(knowledge.cited_pages("押金最多兩個月", ["deposit"]), [])


class TestScenarioReferences(unittest.TestCase):
    def test_variant_wiki_pages_exist(self):
        for key, variants in RISK_VARIANTS.items():
            for index, variant in enumerate(variants):
                for ref in variant.get("wiki", []):
                    with self.subTest(risk=key, index=index, page=ref["page"]):
                        self.assertIsNotNone(knowledge.page(ref["page"]))
                        self.assertTrue(ref["note"])

    def test_note_clauses_appear_in_page(self):
        """結算報告引用的條款編號，必須在該 Wiki 頁原文中找得到（避免自己編條號）。"""
        clause = re.compile(r"(壹-[一二三四五六七八九十]+(?:\([一二三四五六七八九十]+\))?"
                            r"|貳-[一二三四五六七八九十]+"
                            r"|注意事項[一二三四五六七八九十]+(?:\([一二三四五六七八九十]+\))?"
                            r"|第 \d+ 條)")
        for key, variants in RISK_VARIANTS.items():
            for variant in variants:
                for ref in variant.get("wiki", []):
                    item = knowledge.page(ref["page"])
                    text = (knowledge.WIKI_DIR / item["section"] / f"{ref['page']}.md").read_text(encoding="utf-8")
                    for found in clause.findall(ref["note"]):
                        with self.subTest(page=ref["page"], clause=found):
                            self.assertIn(found.replace(" ", ""), text.replace(" ", ""))

    def test_ok_variants_have_no_rule_note(self):
        for key, variants in RISK_VARIANTS.items():
            for variant in variants:
                if variant["kind"] == "ok":
                    self.assertNotIn("wiki", variant)


if __name__ == "__main__":
    unittest.main()
