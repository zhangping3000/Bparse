"""B站 HTTP 客户端：UA/Referer/Cookie/buvid 指纹、播放地址与错误分类。"""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")
REFERER = "https://www.bilibili.com/"

API_VIEW = "https://api.bilibili.com/x/web-interface/view"
API_PLAYURL = "https://api.bilibili.com/x/player/playurl"
API_NAV = "https://api.bilibili.com/x/web-interface/nav"
API_SPI = "https://api.bilibili.com/x/frontend/finger/spi"

_ERROR_HINTS = {
    -101: "账号未登录或登录 Cookie 已失效，请重新导入 Cookie",
    -352: "触发 B 站风控，请稍后重试或更新 Cookie",
    -403: "访问权限不足",
    -404: "视频不存在或当前账号无权访问",
    -412: "请求被 B 站拦截，请稍后重试",
    -509: "请求过于频繁，请稍后重试",
    -10403: "该内容受地区限制",
    62002: "稿件不可见",
    62004: "稿件审核中",
    62012: "仅 UP 主自己可见",
    87007: "该视频为充电专属视频，需使用已为该 UP 主充电的账号 Cookie",
    87008: "该视频为充电专属视频，当前账号无完整观看权益",
}


def api_error_hint(code):
    try:
        return _ERROR_HINTS.get(int(code), "")
    except (TypeError, ValueError):
        return ""


class BiliApiError(Exception):
    """B 站接口返回 code != 0 或 HTTP 错误。"""

    def __init__(self, code, message, hint=None):
        self.code = code
        self.message = str(message or "接口请求失败")
        self.hint = hint if hint is not None else api_error_hint(code)
        text = f"[{code}] {self.message}"
        if self.hint:
            text += f"（{self.hint}）"
        super().__init__(text)


class BiliNetworkError(Exception):
    """网络不可达、超时或响应无法解析。"""


def _try_json(body):
    if isinstance(body, (bytes, bytearray)):
        text = bytes(body).decode("utf-8", "replace")
    else:
        text = body or ""
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _get_json(url, params=None, headers=None, timeout=20):
    if params:
        pairs = []
        for key, value in params.items():
            if value is None:
                continue
            pairs.append(
                f"{quote(str(key), safe='')}={quote(str(value), safe='')}"
            )
        if pairs:
            url += ("&" if "?" in url else "?") + "&".join(pairs)

    req = Request(url, headers=headers or {"User-Agent": UA})
    try:
        with urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except HTTPError as exc:
        body = b""
        try:
            body = exc.read()
        except Exception:
            pass
        finally:
            try:
                exc.close()
            except Exception:
                pass
        api_code = exc.code
        api_message = f"HTTP {exc.code}: {exc.reason}"
        parsed = _try_json(body)
        if isinstance(parsed, dict) and parsed.get("code") is not None:
            api_code = parsed.get("code")
            api_message = parsed.get("message") or api_message
        raise BiliApiError(api_code, api_message)
    except (URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise BiliNetworkError(f"网络请求失败: {reason}")

    data = _try_json(body)
    if not isinstance(data, dict):
        raise BiliNetworkError("接口返回内容无法解析")
    return data


def normalize_cookie(raw):
    """整理浏览器复制的 Cookie：支持 Cookie 头、多行、Netscape cookie.txt。"""
    if not raw:
        return ""
    text = str(raw).replace("\ufeff", "").strip()
    pairs = {}

    for line in re.split(r"[\r\n]+", text):
        line = line.strip()
        if not line:
            continue
        line = re.sub(r"^cookie\s*:\s*", "", line, flags=re.IGNORECASE).strip()
        if not line:
            continue

        if "\t" in line:
            cols = line.split("\t")
            # Netscape 格式: domain, flag, path, secure, expiry, name, value
            if len(cols) >= 7:
                name = cols[-2].strip()
                value = cols[-1].strip()
                if name and re.match(r"^[A-Za-z0-9_.\-]+$", name):
                    pairs[name] = value
                continue

        for item in line.split(";"):
            item = item.strip().strip(",")
            if not item or "=" not in item:
                continue
            name, value = item.split("=", 1)
            name = name.strip()
            if name and re.match(r"^[A-Za-z0-9_.\-]+$", name):
                pairs[name] = value.strip()

    return "; ".join(f"{name}={value}" for name, value in pairs.items())


def load_cookie(path):
    """读取并整理本地 Cookie 文件。文件不存在会抛出 OSError。"""
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        return normalize_cookie(f.read())


def has_login_cookie(cookie):
    """Cookie 中是否包含非空的 SESSDATA（登录态）。"""
    return bool(re.search(r"(?:^|;\s*)SESSDATA\s*=\s*[^;\s]+", cookie or "",
                          re.IGNORECASE))


class BiliClient:
    """免登录 / 带 Cookie 的通用请求封装。"""

    def __init__(self, cookie="", auto_buvid=True):
        self.cookie = normalize_cookie(cookie)
        self.is_logged_in = has_login_cookie(self.cookie)
        self.uname = ""
        self.login_verified = None
        self.buvid = {}
        if auto_buvid and not self._has_cookie_name("buvid3"):
            self._load_buvid()

    def _has_cookie_name(self, name):
        return bool(re.search(
            r"(?:^|;\s*)" + re.escape(name) + r"\s*=",
            self.cookie or "", re.IGNORECASE,
        ))

    def _load_buvid(self):
        """申请官方游客指纹（buvid3/buvid4），降低 -352 风控概率。"""
        try:
            data = _get_json(API_SPI, timeout=10)
        except Exception:
            self.buvid = {}
            return
        if data.get("code") == 0:
            self.buvid = data.get("data") or {}

    def _cookie_header(self):
        parts = []
        if self.cookie:
            parts.append(self.cookie)
        if not self._has_cookie_name("buvid3") and self.buvid.get("b_3"):
            parts.append(f"buvid3={self.buvid['b_3']}")
        if not self._has_cookie_name("buvid4") and self.buvid.get("b_4"):
            parts.append(f"buvid4={self.buvid['b_4']}")
        return "; ".join(parts)

    def get_json(self, url, params=None):
        headers = {
            "User-Agent": UA,
            "Referer": REFERER,
            "Accept": "application/json, text/plain, */*",
        }
        cookie = self._cookie_header()
        if cookie:
            headers["Cookie"] = cookie
        return _get_json(url, params, headers=headers)

    def check_login(self):
        """调用 nav 接口确认账号登录状态，返回 is_login/uname/mid。"""
        resp = self.get_json(API_NAV)
        if resp.get("code") not in (0, -101, None):
            raise BiliApiError(resp.get("code"), resp.get("message", "nav 接口失败"))
        data = resp.get("data") or {}
        return {
            "is_login": bool(data.get("isLogin")),
            "uname": data.get("uname") or "",
            "mid": data.get("mid") or 0,
        }

    def verify_login(self):
        """校验 Cookie 登录态。

        返回 True（有效）、False（无登录 Cookie 或已失效）或 None（网络异常，
        暂时无法确认）。
        """
        if not self.is_logged_in:
            self.login_verified = False
            return False
        try:
            result = self.check_login()
        except (BiliApiError, BiliNetworkError):
            return None
        self.login_verified = bool(result["is_login"])
        self.uname = result.get("uname") or ""
        return self.login_verified


def get_video_info(client, bvid=None, avid=None):
    """获取视频信息：标题、UP 主、cid 列表、分P、充电专属标记。"""
    if bvid:
        params = {"bvid": bvid}
    elif avid:
        params = {"aid": avid}
    else:
        raise ValueError("缺少视频 ID")

    resp = client.get_json(API_VIEW, params)
    if resp.get("code") != 0:
        raise BiliApiError(resp.get("code"), resp.get("message", "view 接口失败"))
    d = resp.get("data") or {}
    rights = d.get("rights") or {}
    owner = d.get("owner") or {}
    pages = []
    for p in d.get("pages") or []:
        pages.append({
            "cid": p.get("cid"),
            "page": int(p.get("page") or len(pages) + 1),
            "part": p.get("part") or "",
            "duration": int(p.get("duration") or 0),
        })
    pages = [p for p in pages if p["cid"]]
    if not pages:
        raise BiliApiError(-404, "视频信息中没有分P数据")

    return {
        "bvid": d.get("bvid") or bvid or "",
        "aid": d.get("aid") or avid or 0,
        "title": d.get("title") or "未命名视频",
        "owner": owner.get("name") or "",
        "duration": int(d.get("duration") or 0),
        "is_upower_exclusive": bool(
            d.get("is_upower_exclusive") or rights.get("is_upower_exclusive")
        ),
        "is_upower_preview": bool(
            d.get("is_upower_preview") or rights.get("is_upower_preview")
        ),
        "pages": pages,
    }


def _get_playurl_data(client, params, label):
    resp = client.get_json(API_PLAYURL, params)
    if resp.get("code") != 0:
        raise BiliApiError(resp.get("code"), resp.get("message", f"{label}失败"))
    data = resp.get("data")
    if not isinstance(data, dict):
        raise BiliApiError(-404, f"{label}响应为空")
    return data


def get_playurl_dash(client, bvid, cid, qn=127, fnval=4048):
    """带登录态时优先使用的 DASH 通道，返回 data（dash 或 durl）。"""
    qn = int(qn or 0)
    if qn <= 0:
        qn = 127
    return _get_playurl_data(client, {
        "bvid": bvid,
        "cid": cid,
        "qn": qn,
        "fnval": int(fnval),
        "fourk": 1,
        "platform": "pc",
    }, "playurl")


def get_playurl_html5(client, bvid, cid, qn=64):
    """免登录优先使用的 html5 通道，返回 durl（现成 MP4，最高 720P）。"""
    qn = int(qn or 0)
    if qn <= 0:
        qn = 64
    return _get_playurl_data(client, {
        "bvid": bvid,
        "cid": cid,
        "qn": qn,
        "platform": "html5",
        "high_quality": 1,
    }, "playurl(html5)")


def get_playurl(client, bvid, cid, qn=64, fnval=16):
    """兼容旧调用：按 DASH 接口取播放地址。"""
    return get_playurl_dash(client, bvid, cid, qn=qn, fnval=fnval)
