"""B站链接解析：BV/av/b23.tv 短链/带分P参数 → {bvid 或 avid, page}。"""

import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_BV_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
_AV_RE = re.compile(r"(?<![0-9A-Za-z])av(\d{1,15})", re.IGNORECASE)
_P_RE = re.compile(r"[?&]p=(\d{1,4})")
_SHORT_URL_RE = re.compile(
    r"(?:https?://)?(?:b23\.tv|bili2233\.cn)/[0-9A-Za-z]+",
    re.IGNORECASE,
)
_UNSUPPORTED_RE = re.compile(r"/(?:bangumi|cheese|read)/", re.IGNORECASE)
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")


def _follow_redirect(url):
    """跟随短链跳转，返回最终 URL（b23.tv → www.bilibili.com/video/BVxxx）。"""
    req = Request(url, headers={"User-Agent": _UA})
    try:
        with urlopen(req, timeout=15) as resp:
            return resp.geturl()
    except (HTTPError, URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ValueError(f"短链解析失败: {reason}")


def parse_url(url):
    """解析任意形态的 B 站普通投稿视频链接。

    返回 dict: {"bvid": ...} 或 {"avid": ...}，另含 "page"。
    解析失败或遇到不支持的番剧/课程/PGC 链接时抛出 ValueError。
    """
    text = (url or "").strip()
    if not text:
        raise ValueError("请输入 B 站视频链接或 BV/av 号")

    # 分享文案里可能夹着短链，先取出并跟随跳转。
    short = _SHORT_URL_RE.search(text)
    target = text
    if short:
        short_url = short.group(0)
        if not re.match(r"^https?://", short_url, re.IGNORECASE):
            short_url = "https://" + short_url
        target = _follow_redirect(short_url)

    if _UNSUPPORTED_RE.search(target):
        raise ValueError(
            "暂不支持番剧、影视、课程等 PGC/付费内容链接，仅支持普通投稿视频（BV/av）"
        )

    page = 1
    m = _P_RE.search(target)
    if m:
        page = max(1, int(m.group(1)))

    m = _BV_RE.search(target)
    if m:
        return {"bvid": m.group(1), "page": page}

    m = _AV_RE.search(target)
    if m:
        return {"avid": int(m.group(1)), "page": page}

    raise ValueError(f"无法从链接中解析出视频 ID: {text[:120]}")
