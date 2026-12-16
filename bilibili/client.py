"""B站HTTP客户端：UA/Referer/Cookie/buvid 指纹与错误分类"""

import json
from urllib.parse import quote
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")
REFERER = "https://www.bilibili.com/"

API_VIEW = "https://api.bilibili.com/x/web-interface/view"
API_PLAYURL = "https://api.bilibili.com/x/player/playurl"


def _get_json(url, params=None, headers=None):
    if params:
        url = url + ("&" if "?" in url else "?") + "&".join(
            f"{k}={quote(str(v), safe='')}" for k, v in params.items())
    req = Request(url, headers=headers or {"User-Agent": UA})
    with urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


class BiliApiError(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(f"[{code}] {message}")


class BiliClient:
    """免登录/带Cookie 的通用请求封装"""

    def __init__(self, cookie=""):
        self.cookie = cookie.strip().strip(";")
        self.buvid = {}
        if not self.cookie:
            # 无登录态时申请官方指纹接口（buvid3/buvid4），降低 -352 风控概率
            try:
                data = _get_json("https://api.bilibili.com/x/frontend/finger/spi")
                self.buvid = data.get("data", {}) or {}
            except Exception:
                self.buvid = {}

    def _cookie_header(self):
        parts = []
        if self.cookie:
            parts.append(self.cookie)
        b3 = self.buvid.get("b_3") or ""
        b4 = self.buvid.get("b_4") or ""
        if b3:
            parts.append(f"buvid3={b3}")
        if b4:
            parts.append(f"buvid4={b4}")
        return "; ".join(parts)

    def get_json(self, url, params=None):
        return _get_json(url, params, headers={
            "User-Agent": UA,
            "Referer": REFERER,
            "Cookie": self._cookie_header(),
        })


def get_video_info(client, bvid=None, avid=None):
    """获取视频信息：标题、cid 列表、分P、充电专属标记"""
    params = {"bvid": bvid} if bvid else {"aid": avid}
    info = client.get_json(API_VIEW, params)
    if info.get("code") != 0:
        raise BiliApiError(info.get("code"), info.get("message", "view接口失败"))
    d = info["data"]
    return {
        "bvid": d["bvid"],
        "aid": d["aid"],
        "title": d["title"],
        "owner": d["owner"]["name"],
        "duration": d["duration"],
        "is_upower_exclusive": bool(d.get("is_upower_exclusive")),
        "is_upower_preview": bool(d.get("is_upower_preview")),
        "pages": [{"cid": p["cid"], "page": p["page"],
                   "part": p["part"], "duration": p["duration"]}
                  for p in d["pages"]],
    }


def get_playurl(client, bvid, cid, qn=64, fnval=16):
    """获取播放地址。返回 data 字段：durl（整段mp4）或 dash（音视频分离）"""
    data = client.get_json(API_PLAYURL, {
        "bvid": bvid, "cid": cid, "qn": qn, "fnval": fnval,
        "platform": "pc",
    })
    if data.get("code") != 0:
        raise BiliApiError(data.get("code"), data.get("message", "playurl失败"))
    return data["data"]
