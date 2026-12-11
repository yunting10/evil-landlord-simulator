"""封面（開始畫面）：首頁有標語與「開始」按鈕，不載入外部資源。離線。"""
import unittest

from fastapi.testclient import TestClient

import web


class CoverTest(unittest.TestCase):
    def test_cover_on_home_page(self):
        html = TestClient(web.create_app(provider=None)).get("/").text
        self.assertIn('id="cover"', html)
        self.assertIn("第一次在成大附近租房？", html)
        self.assertIn("先來模擬一次", html)
        self.assertIn('id="cover-start"', html)
        self.assertIn(">開始<", html)

    def test_cover_has_no_external_resources(self):
        html = TestClient(web.create_app(provider=None)).get("/").text
        cover = html[html.index('id="cover"'):html.index("</section>")]
        self.assertNotIn("http", cover)


if __name__ == "__main__":
    unittest.main()
