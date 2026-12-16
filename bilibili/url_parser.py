"""B站链接解析：BV/av/b23.tv 短链/带分P参数 → (bvid, page)"""

import re
from urllib.request import Request, urlopen

_BV_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
_AV_RE = re.compile(r"(?:av)(\d{1,15})", re.IGNORECASE)
_EP_RE = re.compile(r"(?:ep)(\d{1,12})", re.IGNORECASE)
_P_RE = re.compile(r"[?&]p=(\d{1,4})")
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")


def _follow_redirect(url):
    """跟随短链跳转，返回最终URL（b23.tv → www.bilibili.com/video/BVxxx）"""
    req = Request(url, headers={"User-Agent": _UA})
    resp = urlopen(req, timeout=15)
    return resp.geturl()


def parse_url(url):
    """解析任意形态的B站视频链接。

    返回 dict: {bvid/avid/ep_id, page}，解析失败抛 ValueError。
    """
    url = url.strip()

    # 1. 短链（b23.tv/xxx、bili2233.cn/xxx 等）：先跟随跳转
    if re.search(r"https?://(b23\.tv|bili2233\.cn)", url):
        final = _follow_redirect(url)
        m = _EP_RE.search(final)
        if m and "/bangumi/" in final:
            return {"ep_id": int(m.group(1)), "page": 1}
        url = final

    page = 1
    m = _P_RE.search(url)
    if m:
        page = max(1, int(m.group(1)))

    m = _BV_RE.search(url)
    if m:
        return {"bvid": m.group(1), "page": page}

    m = _AV_RE.search(url)
    if m:
        return {"avid": int(m.group(1)), "page": page}

    m = _EP_RE.search(url)
    if m:
        return {"ep_id": int(m.group(1)), "page": page}

    raise ValueError(f"无法从链接中解析出视频ID: {url}")
