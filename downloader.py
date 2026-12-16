"""流下载器：Referer/UA、Range 断点续传、重试、主备 CDN 切换、进度回调。"""

import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from bilibili.client import REFERER, UA


class DownloadCancelled(Exception):
    """用户取消下载。"""


class DownloadError(Exception):
    """下载失败（重试耗尽或数据不完整）。"""


def _candidate_urls(urls):
    if isinstance(urls, str):
        urls = [urls]
    result = []
    seen = set()
    for url in urls or []:
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            continue
        if url not in seen:
            seen.add(url)
            result.append(url)
    return result


def _parse_content_length(value):
    try:
        length = int(value)
        return length if length >= 0 else 0
    except (TypeError, ValueError):
        return 0


def _parse_range_total(value):
    """解析 Content-Range: bytes 100-199/1000 中的总大小。"""
    if not value or "/" not in value:
        return 0
    total = value.rsplit("/", 1)[1].strip()
    return _parse_content_length(total)


def _remove_file(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def _sleep_or_cancel(seconds, cancel_event):
    if cancel_event is not None:
        if cancel_event.wait(seconds):
            raise DownloadCancelled("下载已取消")
    else:
        time.sleep(seconds)


def _download_attempt(url, out_path, headers, progress_cb, expected_size,
                      cancel_event, timeout, chunk_size):
    done = os.path.getsize(out_path) if os.path.exists(out_path) else 0

    # 上一次已经完整落盘（例如取消前刚好下完），直接复用。
    if expected_size and done == expected_size:
        if progress_cb:
            progress_cb(done, expected_size)
        return done
    # 本地文件比预期还大，说明是旧文件/损坏文件，重新下载。
    if expected_size and done > expected_size:
        _remove_file(out_path)
        done = 0

    req_headers = {"User-Agent": UA, "Referer": REFERER,
                   "Accept": "*/*", "Accept-Encoding": "identity"}
    req_headers.update(headers or {})
    if done > 0:
        req_headers["Range"] = f"bytes={done}-"

    req = Request(url, headers=req_headers)
    try:
        resp = urlopen(req, timeout=timeout)
    except HTTPError as exc:
        try:
            if exc.code == 416:
                if expected_size and done >= expected_size:
                    return done
                _remove_file(out_path)
                raise DownloadError("服务器拒绝续传范围（HTTP 416），将重新下载")
            raise
        finally:
            try:
                exc.close()
            except Exception:
                pass
    except (URLError, TimeoutError, OSError):
        raise

    with resp:
        status = getattr(resp, "status", None) or resp.getcode()
        content_length = _parse_content_length(resp.headers.get("Content-Length"))
        total = 0

        if status == 206 and done > 0:
            mode = "ab"
            total = (
                expected_size
                or _parse_range_total(resp.headers.get("Content-Range"))
                or (done + content_length)
            )
        else:
            # 服务器忽略了 Range 返回 200：必须截断重写，避免把整片追加到旧数据后面。
            mode = "wb"
            done = 0
            total = expected_size or content_length

        if progress_cb and total:
            progress_cb(done, total)

        with open(out_path, mode) as f:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise DownloadCancelled("下载已取消")
                chunk = resp.read(chunk_size)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if expected_size and done > expected_size:
                    raise DownloadError("下载内容超出预期大小")
                if progress_cb:
                    progress_cb(done, total)

    if total and done < total:
        raise DownloadError(f"下载不完整 {done}/{total} 字节")
    if expected_size and done < expected_size:
        raise DownloadError(f"下载不完整 {done}/{expected_size} 字节")
    if done <= 0:
        raise DownloadError("下载内容为空")
    return done


def download_stream(urls, out_path, headers=None, retries=3,
                    progress_cb=None, expected_size=0, cancel_event=None,
                    timeout=60, retry_delay=1.0, chunk_size=256 * 1024):
    """下载单条流并支持续传。

    urls 可以是单个 URL 或主/备 CDN 地址列表；每个地址最多尝试 retries 次，
    失败后切换下一个地址。返回 out_path。
    """
    candidates = _candidate_urls(urls)
    if not candidates:
        raise DownloadError("没有可用的下载地址")

    expected_size = int(expected_size or 0)
    retries = max(1, int(retries or 1))
    last_error = None
    for candidate in candidates:
        for attempt in range(1, retries + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled("下载已取消")
            try:
                _download_attempt(
                    candidate, out_path, headers, progress_cb, expected_size,
                    cancel_event, timeout, chunk_size,
                )
                return out_path
            except DownloadCancelled:
                raise
            except Exception as exc:
                last_error = exc
                if attempt < retries:
                    _sleep_or_cancel(retry_delay * (2 ** (attempt - 1)),
                                     cancel_event)

    raise DownloadError(f"下载失败（已重试）: {last_error}") from last_error
