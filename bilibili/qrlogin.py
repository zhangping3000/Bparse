"""B站扫码登录：无需密码，用 B站App 扫二维码即可获得登录态。

流程：generate 接口拿 qrcode_key 与登录URL → 渲染二维码 → 轮询 poll 接口
→ 扫码确认后从响应 Set-Cookie 收集 SESSDATA 等会话字段，保存为 cookie.txt。
"""

import json
import time
from urllib.request import Request, urlopen

GEN_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
POLL_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")

CODE_WAIT_SCAN = 86101     # 未扫码
CODE_WAIT_CONFIRM = 86090  # 已扫码，待手机确认
CODE_EXPIRED = 86038       # 二维码过期，需重新生成


def _get_json(url, params=""):
    req = Request(url + params, headers={"User-Agent": UA})
    with urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8", "replace"))
        return payload, resp.headers


def _render_qr(url):
    """终端 ASCII 二维码 + PNG 兜底（终端显示不完整时可打开PNG扫码）"""
    import qrcode
    qr = qrcode.QRCode(border=2)
    qr.add_data(url)
    qr.make(fit=True)
    try:
        qr.print_ascii(invert=True, tty=False)
    except Exception:
        pass
    try:
        png_path = "bili_login_qr.png"
        qr.make_image().save(png_path)
        print(f"二维码已保存: {png_path}（终端显示异常可打开扫码）")
    except Exception:
        pass


def _parse_cookies(set_cookie_headers):
    """从 Set-Cookie 列表提取 name=value 会话字段"""
    pairs = []
    seen = set()
    for raw in set_cookie_headers or []:
        first = raw.split(";", 1)[0].strip()
        name = first.split("=", 1)[0]
        if "=" in first and name not in seen:
            seen.add(name)
            pairs.append(first)
    return pairs


def qrcode_login(save_path="cookie.txt", poll_interval=2.0, timeout_s=180):
    """阻塞式扫码登录，成功返回并保存 Cookie 字符串"""
    while True:
        payload, _ = _get_json(GEN_URL)
        if payload.get("code") != 0:
            raise IOError(f"生成二维码失败: {payload}")
        key = payload["data"]["qrcode_key"]
        login_url = payload["data"]["url"]

        print("请用 B站App（我的-右上角扫码）扫描二维码登录：\n")
        _render_qr(login_url)

        deadline = time.time() + timeout_s
        while time.time() < deadline:
            payload, headers = _get_json(POLL_URL, f"?qrcode_key={key}")
            code = payload.get("data", {}).get("code")
            if code == CODE_WAIT_SCAN:
                print("\r等待扫码 ...      ", end="", flush=True)
            elif code == CODE_WAIT_CONFIRM:
                print("\r已扫码，请在手机上确认 ...", end="", flush=True)
            elif code == CODE_EXPIRED:
                print("\n二维码已过期，重新生成 ...")
                break  # 回到外层重新生成
            elif code == 0:
                cookies = _parse_cookies(headers.get_all("Set-Cookie"))
                cookie_str = "; ".join(cookies)
                if not cookie_str:
                    raise IOError("登录成功但未返回Cookie")
                with open(save_path, "w", encoding="utf-8") as f:
                    f.write(cookie_str)
                print(f"\n登录成功，会话已保存到 {save_path}（请勿分享/提交该文件）")
                return cookie_str
            else:
                raise IOError(f"扫码登录失败: {payload}")
            time.sleep(poll_interval)
