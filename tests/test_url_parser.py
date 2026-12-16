import unittest
from unittest import mock

from bilibili.url_parser import parse_url


class UrlParserTests(unittest.TestCase):
    def test_bv_url_and_page(self):
        self.assertEqual(
            parse_url("https://www.bilibili.com/video/BV1GJ411x7h7/?p=3"),
            {"bvid": "BV1GJ411x7h7", "page": 3},
        )

    def test_bare_bv(self):
        self.assertEqual(
            parse_url("BV1GJ411x7h7"), {"bvid": "BV1GJ411x7h7", "page": 1},
        )

    def test_av_url(self):
        self.assertEqual(
            parse_url("https://www.bilibili.com/video/av170001?p=2"),
            {"avid": 170001, "page": 2},
        )

    def test_page_zero_is_clamped(self):
        self.assertEqual(
            parse_url("https://www.bilibili.com/video/BV1GJ411x7h7?p=0")["page"],
            1,
        )

    @mock.patch(
        "bilibili.url_parser._follow_redirect",
        return_value="https://www.bilibili.com/video/BV1GJ411x7h7/?p=4",
    )
    def test_short_link_in_share_text(self, follow):
        result = parse_url("【分享】快来看 https://b23.tv/AbC123x 这个视频")
        self.assertEqual(result, {"bvid": "BV1GJ411x7h7", "page": 4})
        follow.assert_called_once_with("https://b23.tv/AbC123x")

    @mock.patch(
        "bilibili.url_parser._follow_redirect",
        return_value="https://www.bilibili.com/video/av170001",
    )
    def test_short_link_without_scheme(self, follow):
        result = parse_url("bili2233.cn/xyz987")
        self.assertEqual(result, {"avid": 170001, "page": 1})
        follow.assert_called_once_with("https://bili2233.cn/xyz987")

    def test_bangumi_is_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            parse_url("https://www.bilibili.com/bangumi/play/ep123456")
        self.assertIn("暂不支持", str(ctx.exception))

    @mock.patch(
        "bilibili.url_parser._follow_redirect",
        return_value="https://www.bilibili.com/bangumi/play/ep123456",
    )
    def test_short_link_to_bangumi_is_rejected(self, _follow):
        with self.assertRaises(ValueError):
            parse_url("https://b23.tv/bangumi1")

    def test_garbage_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_url("https://example.com/not-a-video")
        with self.assertRaises(ValueError):
            parse_url("   ")

if __name__ == "__main__":
    unittest.main()
