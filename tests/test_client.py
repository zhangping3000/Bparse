import unittest

from bilibili.client import (
    API_PLAYURL,
    API_VIEW,
    BiliApiError,
    BiliClient,
    get_playurl,
    get_playurl_dash,
    get_playurl_html5,
    get_video_info,
    has_login_cookie,
    normalize_cookie,
)


class CookieTests(unittest.TestCase):
    def test_cookie_header_input(self):
        raw = "Cookie: SESSDATA=abc%2C123; bili_jct=xyz; DedeUserID=42"
        self.assertEqual(
            normalize_cookie(raw),
            "SESSDATA=abc%2C123; bili_jct=xyz; DedeUserID=42",
        )

    def test_multiline_name_value_input(self):
        raw = "\nSESSDATA=abc\nbili_jct=def\n\nbuvid3=123\n"
        self.assertEqual(
            normalize_cookie(raw), "SESSDATA=abc; bili_jct=def; buvid3=123",
        )

    def test_netscape_cookie_file(self):
        raw = (
            "# Netscape HTTP Cookie File\n"
            ".bilibili.com\tTRUE\t/\tFALSE\t0\tSESSDATA\tabc%2C123\n"
            "#HttpOnly_.bilibili.com\tTRUE\t/\tFALSE\t0\tbili_jct\txyz\n"
        )
        self.assertEqual(
            normalize_cookie(raw), "SESSDATA=abc%2C123; bili_jct=xyz",
        )

    def test_duplicates_keep_last_and_invalid_names_dropped(self):
        self.assertEqual(
            normalize_cookie("a=1; a=2; bad name=3; =empty; b=4"),
            "a=2; b=4",
        )

    def test_login_detection(self):
        self.assertTrue(has_login_cookie("foo=1; SESSDATA=abc; bar=2"))
        self.assertFalse(has_login_cookie("foo=1; SESSDATA=; bar=2"))
        self.assertFalse(has_login_cookie("buvid3=123"))
        self.assertFalse(has_login_cookie(""))

    def test_cookie_header_adds_buvid_without_duplicates(self):
        client = BiliClient("SESSDATA=abc; buvid3=old", auto_buvid=False)
        client.buvid = {"b_3": "new3", "b_4": "new4"}
        header = client._cookie_header()
        self.assertIn("SESSDATA=abc", header)
        self.assertEqual(header.count("buvid3="), 1)
        self.assertIn("buvid3=old", header)
        self.assertIn("buvid4=new4", header)


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def get_json(self, url, params=None):
        self.calls.append((url, params))
        return self.response


class ApiTests(unittest.TestCase):
    def test_view_mapping_and_exclusive_flag(self):
        client = FakeClient({
            "code": 0,
            "data": {
                "bvid": "BV1test",
                "aid": 1,
                "title": "标题",
                "duration": 10,
                "owner": {"name": "UP"},
                "rights": {"is_upower_exclusive": True},
                "pages": [{"cid": 111, "page": 1, "part": "P1", "duration": 10}],
            },
        })
        info = get_video_info(client, bvid="BV1test")
        self.assertEqual(client.calls[0][0], API_VIEW)
        self.assertEqual(info["owner"], "UP")
        self.assertTrue(info["is_upower_exclusive"])
        self.assertEqual(info["pages"][0]["cid"], 111)

    def test_view_error(self):
        client = FakeClient({"code": -404, "message": "啥都木有"})
        with self.assertRaises(BiliApiError) as ctx:
            get_video_info(client, bvid="BV1test")
        self.assertEqual(ctx.exception.code, -404)

    def test_html5_channel_parameters(self):
        client = FakeClient({"code": 0, "data": {"quality": 64, "durl": []}})
        data = get_playurl_html5(client, "BV1test", 222, qn=80)
        self.assertEqual(data["quality"], 64)
        url, params = client.calls[0]
        self.assertEqual(url, API_PLAYURL)
        self.assertEqual(params["platform"], "html5")
        self.assertEqual(params["high_quality"], 1)
        self.assertEqual(params["qn"], 80)

    def test_dash_channel_parameters_auto_quality(self):
        client = FakeClient({"code": 0, "data": {"dash": {"video": []}}})
        get_playurl_dash(client, "BV1test", 222, qn=0)
        _url, params = client.calls[0]
        self.assertEqual(params["qn"], 127)
        self.assertEqual(params["fnval"], 4048)
        self.assertEqual(params["fourk"], 1)

    def test_compat_alias(self):
        client = FakeClient({"code": 0, "data": {"dash": {"video": []}}})
        get_playurl(client, "BV1test", 222, qn=64, fnval=16)
        _url, params = client.calls[0]
        self.assertEqual(params["qn"], 64)
        self.assertEqual(params["fnval"], 16)

    def test_charging_error_has_clear_hint(self):
        client = FakeClient({"code": 87007, "message": "充电专属视频"})
        with self.assertRaises(BiliApiError) as ctx:
            get_playurl_html5(client, "BV1test", 222)
        self.assertIn("充电", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
