"""成大周邊租金行情快照（knowledge/rent_ncku.json）：主要來源、來源與日期、分位數可由原始資料重算。離線。"""
import json
import math
import unittest
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "knowledge" / "rent_ncku.json"
QUARTILES = ("p25", "p50", "p75")


def nearest_rank(values, p):
    ordered = sorted(values)
    return ordered[math.ceil(p * len(ordered)) - 1]


def quartile_rows(node):
    """遞迴找出所有帶 p25/p50/p75 的資料列。"""
    if isinstance(node, dict):
        if all(k in node for k in QUARTILES):
            yield node
        for value in node.values():
            yield from quartile_rows(value)
    elif isinstance(node, list):
        for value in node:
            yield from quartile_rows(value)


class RentSnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(PATH.read_text(encoding="utf-8"))
        cls.sources = cls.data["sources"]

    def test_primary_is_moi_2026_district_stats(self):
        """2026-12-09 使用者決定：主要來源用內政部 2026-03-31 行政區租金統計；2024 大學周邊版保留參考。"""
        self.assertEqual(self.data["primary"], "moi_district_2026_03")
        primary = self.sources[self.data["primary"]]
        self.assertEqual(primary["contracts_valid_at"], "2026-03-31")
        shared = primary["by_type"]["分租套(雅)房"]
        self.assertEqual((shared["n"], shared["p25"], shared["p50"], shared["p75"]), (4553, 5000, 6000, 7100))
        univ = self.sources["moi_university_2024"]
        self.assertEqual((univ["n"], univ["p25"], univ["p50"], univ["p75"]), (7395, 5100, 6750, 10000))

    def test_every_source_has_origin_and_date(self):
        self.assertRegex(self.data["retrieved_at"], r"^\d{4}-\d{2}-\d{2}$")
        for key, source in self.sources.items():
            with self.subTest(source=key):
                self.assertTrue(source.get("name"))
                self.assertTrue(source.get("file_url") or source.get("source_url"))
                self.assertTrue(source.get("contracts_valid_at") or source.get("retrieved_at"))

    def test_quartiles_are_ordered(self):
        rows = list(quartile_rows(self.sources))
        self.assertGreater(len(rows), 5)
        for row in rows:
            self.assertLessEqual(row["p25"], row["p50"])
            self.assertLessEqual(row["p50"], row["p75"])

    def test_district_subtypes_add_up(self):
        shared = self.sources["moi_district_2026_03"]["by_type"]["分租套(雅)房"]
        by_age = [d["n"] for d in shared["detail"] if d["floors"] == "不分類"]
        self.assertEqual(sum(by_age), shared["n"])

    def test_lvr_labels(self):
        lvr = self.sources["lvr_rentals"]["by_type"]
        self.assertIn("可能偏高", lvr["套房"]["status"])
        self.assertIn("不採用", lvr["雅房"]["status"])

    def test_lvr_shared_room_quartiles_match_raw_rents(self):
        row = self.sources["lvr_rentals"]["by_type"]["雅房"]
        self.assertEqual(len(row["rents"]), row["n"])
        for p, key in [(0.25, "p25"), (0.5, "p50"), (0.75, "p75")]:
            self.assertEqual(nearest_rank(row["rents"], p), row[key])

    def test_lvr_suite_quartiles_match_counts(self):
        """套房分位數由「≤ X」「< X」筆數定出：第 ceil(p·n) 名落在 (<X, ≤X] 之間就是 X。"""
        row = self.sources["lvr_rentals"]["by_type"]["套房"]
        for p, key in [(0.25, "p25"), (0.5, "p50"), (0.75, "p75")]:
            rank = math.ceil(p * row["n"])
            with self.subTest(key=key):
                self.assertLess(row["counts"][f"< {row[key]}"], rank)
                self.assertGreaterEqual(row["counts"][f"≤ {row[key]}"], rank)

    def test_whole_unit_quartiles_match_counts(self):
        """整戶出租依房數：每個分位數都由「< X」「≤ X」筆數夾出第 ceil(p·n) 名。"""
        whole = self.sources["lvr_whole_unit"]
        self.assertEqual(sum(whole["rooms_count"].values()), whole["n_total"])
        for group, row in whole["by_rooms"].items():
            for p, key in [(0.25, "p25"), (0.5, "p50"), (0.75, "p75")]:
                rank = math.ceil(p * row["n"])
                counts = row["counts"]
                with self.subTest(group=group, key=key):
                    self.assertLess(counts[f"< {row[key]}"], rank)
                    self.assertGreaterEqual(counts[f"≤ {row[key]}"], rank)

    def test_whole_unit_per_person_and_notes(self):
        whole = self.sources["lvr_whole_unit"]
        rooms = whole["by_rooms"]
        self.assertEqual(rooms["2房"]["per_person_p50"], rooms["2房"]["p50"] // 2)
        self.assertEqual(rooms["3房"]["per_person_p50"], rooms["3房"]["p50"] // 3)
        self.assertEqual(rooms["4房以上"]["n"], sum(rooms["4房以上"]["rooms"].values()))
        text = "".join(whole["notes"])
        for words in ("仲介或代管", "管理費", "一人一房"):
            self.assertIn(words, text)
        for name, row in whole["by_building_type"].items():
            with self.subTest(name=name):
                self.assertTrue(row.get("p50") or row.get("p50_range"))   # 沒查完的不能編數字


if __name__ == "__main__":
    unittest.main()


class BuildingTypeMedianTest(unittest.TestCase):
    """2026-12-09 補查後，四種建物型態都有確切的中位數，且和記錄的筆數一致（最近序位法）。"""

    def test_all_four_types_have_exact_median(self):
        import json
        from pathlib import Path
        data = json.loads((Path(__file__).resolve().parents[1] / "knowledge" / "rent_ncku.json").read_text(encoding="utf-8"))
        types = data["sources"]["lvr_whole_unit"]["by_building_type"]
        expect = {"公寓": 13000, "華廈": 15732, "住宅大樓": 16000, "透天厝": 16000}
        for name, p50 in expect.items():
            row = types[name]
            rank = -(-row["n"] // 2)
            with self.subTest(name=name):
                self.assertEqual(row["p50"], p50)
                self.assertNotIn("p50_range", row)
                below = row["counts"].get(f"< {p50}")
                if below is not None:
                    self.assertLess(below, rank)
                at_or_below = row["counts"].get(f"≤ {p50}")
                if at_or_below is not None:
                    self.assertGreaterEqual(at_or_below, rank)
