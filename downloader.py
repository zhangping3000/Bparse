"""流下载器：Referer/UA 头、Range 断点续传、重试、进度回调"""

import os
import time
from urllib.request import Request, urlopen

from bilibili.client import UA, REFERER


def download_stream(url, out_path, headers=None, retries=3,
                    progress_cb=None, expected_size=0):
    """单流下载，支持断点续传（HTTP Range）与指数退避重试。"""
    headers = headers or {}
    done = os.path.getsize(out_path) if os.path.exists(out_path) else 0
    attempt = 0
    while attempt < retries:
        try:
            h = {"User-Agent": UA, "Referer": REFERER}
            h.update(headers)
            if done > 0:
                h["Range"] = f"bytes={done}-"
            req = Request(url, headers=h)
            with urlopen(req, timeout=60) as resp, \
                 open(out_path, "ab" if done else "wb") as f:
                total = expected_size or int(
                    resp.headers.get("Content-Length", 0)) + done
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if progress_cb and total:
                        progress_cb(done, total)
            if expected_size and done < expected_size:
                raise IOError(f"下载不完整 {done}/{expected_size}")
            return out_path
        except Exception:
            attempt += 1
            if attempt >= retries:
                raise
            time.sleep(2 * attempt)
            done = os.path.getsize(out_path) if os.path.exists(out_path) else 0
