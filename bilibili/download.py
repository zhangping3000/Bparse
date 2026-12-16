"""链接下载共享核心：选择通道、下载视频流、合并/拼接并校验完整性。

合规边界：充电专属 / 付费内容只使用用户自己提供的登录 Cookie（即账号本身
已拥有的观看权益）向 B 站官方接口请求播放地址；本模块不包含任何绕过付费墙、
破解或伪造权益的逻辑。没有完整权益时只能得到官方下发的试看片段，并会通过
时长校验识别出来。
"""

import os
import re
import shutil
import uuid

from bilibili.client import (
    BiliApiError,
    BiliNetworkError,
    get_playurl_dash,
    get_playurl_html5,
)
from bilibili.media import concat_mp4, merge_av, probe_duration, tool_available
from bilibili.paths import get_ffmpeg, get_ffprobe
from downloader import DownloadCancelled, DownloadError, download_stream

QUALITY_LABELS = {
    127: "8K 超高清",
    126: "杜比视界",
    125: "HDR 真彩",
    120: "4K 超清",
    116: "1080P 60帧",
    112: "1080P+ 高码率",
    80: "1080P 高清",
    74: "720P 60帧",
    64: "720P 高清",
    32: "480P 清晰",
    16: "360P 流畅",
    6: "240P 极速",
}

# (界面显示, qn)。自动档请求 127，B 站会按账号权益自动下调到最高可用清晰度。
QUALITY_CHOICES = [
    ("自动（最高可用）", 127),
    ("8K 超高清", 127),
    ("杜比视界", 126),
    ("HDR 真彩", 125),
    ("4K 超清", 120),
    ("1080P 60帧", 116),
    ("1080P+ 高码率", 112),
    ("1080P 高清", 80),
    ("720P 高清", 64),
    ("480P 清晰", 32),
    ("360P 流畅", 16),
]

_ILLEGAL_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def quality_label(qn):
    try:
        key = int(qn or 0)
    except (TypeError, ValueError):
        key = 0
    return QUALITY_LABELS.get(key, "未知清晰度")


def sanitize_filename(name, max_len=120):
    """清理 Windows 非法文件名字符，并规避保留设备名。"""
    text = _ILLEGAL_CHARS.sub("_", str(name or ""))
    text = re.sub(r"\s+", " ", text).strip().rstrip(". ")
    if not text:
        text = "untitled"
    if text.upper() in _RESERVED_NAMES:
        text = "_" + text
    if max_len and len(text) > max_len:
        text = text[:max_len].rstrip(". ")
    return text or "untitled"


def build_output_stem(info, page, is_preview=False):
    """根据标题/分P生成输出文件名（不含 .mp4）。"""
    title_raw = (info.get("title") or "bilibili").strip()
    title = sanitize_filename(title_raw, 60)
    pages = info.get("pages") or []
    page_no = int(page.get("page") or 1)
    part_raw = (page.get("part") or "").strip()
    multi = len(pages) > 1 or page_no > 1

    stem = title
    if multi:
        extras = [f"P{page_no}"]
        part = sanitize_filename(part_raw, 36) if part_raw else ""
        if part and part.lower() not in ("正片", "视频", "untitled") \
                and part != title and part != title_raw:
            extras.append(part)
        stem = f"{title} - {' '.join(extras)}"
    stem = sanitize_filename(stem, 95)
    if is_preview:
        stem = sanitize_filename(stem + "（试看）", 105)
    return stem


def unique_path(path):
    """输出文件已存在时追加 (2)、(3)…，不覆盖已有文件。"""
    if not os.path.exists(path):
        return path
    root, ext = os.path.splitext(path)
    for index in range(2, 10000):
        candidate = f"{root} ({index}){ext}"
        if not os.path.exists(candidate):
            return candidate
    raise DownloadError("输出目录中同名文件过多，无法生成新文件名")


def find_page(pages, page_no):
    try:
        wanted = int(page_no or 1)
    except (TypeError, ValueError):
        wanted = 1
    for page in pages or []:
        if int(page.get("page") or 0) == wanted:
            return page
    raise DownloadError(f"分P P{wanted} 不存在（该视频共 {len(pages or [])} P）")


def extract_urls(entry):
    """从播放流对象中取出主地址与所有备选 CDN 地址（去重保序）。"""
    if not isinstance(entry, dict):
        return []
    urls = []
    for key in ("baseUrl", "base_url", "url"):
        value = entry.get(key)
        if isinstance(value, str) and value:
            urls.append(value)
    for key in ("backupUrl", "backup_url"):
        value = entry.get(key)
        if isinstance(value, str) and value:
            urls.append(value)
        elif isinstance(value, (list, tuple)):
            urls.extend(v for v in value if isinstance(v, str) and v)
    seen = set()
    result = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            result.append(url)
    return result


def select_dash_streams(dash, qn):
    """按目标清晰度选择视频流（优先 AVC/H.264，其次 HEVC/AV1）和最佳音频流。"""
    dash = dash or {}
    videos = [
        v for v in (dash.get("video") or [])
        if isinstance(v, dict) and extract_urls(v)
    ]
    if not videos:
        raise DownloadError("播放地址中没有可用的视频流")

    target = int(qn or 127)
    ids = sorted({
        int(v.get("id") or 0) for v in videos if int(v.get("id") or 0) > 0
    })
    if not ids:
        chosen_id = 0
    else:
        eligible = [quality_id for quality_id in ids if quality_id <= target]
        chosen_id = max(eligible) if eligible else min(ids)

    same_quality = [v for v in videos if int(v.get("id") or 0) == chosen_id]
    chosen = None
    # codecid: 7=AVC/H.264, 12=HEVC/H.265, 13=AV1
    for codec in (7, 12, 13):
        for video in same_quality:
            if int(video.get("codecid") or 0) == codec:
                chosen = video
                break
        if chosen is not None:
            break
    if chosen is None:
        chosen = same_quality[0]

    audio = None
    audios = [
        a for a in (dash.get("audio") or [])
        if isinstance(a, dict) and extract_urls(a)
    ]
    if not audios:
        dolby = dash.get("dolby") or {}
        audios = [
            a for a in (dolby.get("audio") or [])
            if isinstance(a, dict) and extract_urls(a)
        ]
    if audios:
        audio = max(audios, key=lambda a: int(a.get("id") or 0))
    return chosen, audio


def _ensure_cancel(cancel_event):
    if cancel_event is not None and cancel_event.is_set():
        raise DownloadCancelled("下载已取消")


def download_video(client, info, page, qn, out_dir, progress_cb=None,
                   log_cb=None, cancel_event=None, ffmpeg_bin=None,
                   ffprobe_bin=None):
    """下载单个视频分P并输出 MP4。

    返回 dict：包含 path/size/quality/quality_label/channel/is_preview/warning/
    duration/expected_duration/title/page/part/bvid/cid/out_dir 等字段。
    progress_cb 接收 {"phase", "done", "total", "percent", "message"}。
    """
    if not info:
        raise DownloadError("缺少视频信息")
    if not page:
        raise DownloadError("缺少分P信息")

    qn = int(qn or 0)
    if qn <= 0:
        qn = 127
    out_dir = os.path.abspath(out_dir or ".")
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as exc:
        raise DownloadError(f"无法创建输出目录: {exc}")

    ffmpeg = ffmpeg_bin or get_ffmpeg()
    ffprobe = ffprobe_bin or get_ffprobe()
    title = info.get("title") or "Bilibili 视频"
    page_no = int(page.get("page") or 1)
    cid = page.get("cid")

    def log(message):
        if log_cb:
            try:
                log_cb(str(message))
            except Exception:
                pass

    def emit(phase, done=0, total=0, percent=None, message=""):
        if progress_cb is None:
            return
        if percent is None:
            percent = (done * 100.0 / total) if total else 0.0
        try:
            progress_cb({
                "phase": phase,
                "done": int(done),
                "total": int(total),
                "percent": max(0.0, min(100.0, float(percent))),
                "message": message,
            })
        except Exception:
            pass

    def stream_progress(phase):
        def callback(done, total):
            _ensure_cancel(cancel_event)
            percent = (done * 100.0 / total) if total else 0.0
            emit(phase, done, total, percent)
        return callback

    # 1. 确认登录 Cookie 是否真的有效；失效时按免登录方式处理。
    use_login = bool(client.is_logged_in)
    if use_login:
        verified = client.verify_login()
        if verified is False:
            log("登录 Cookie 无效或已过期，将使用免登录方式（最高 720P；充电视频只能试看）")
            use_login = False

    log(f"开始处理: {title} · P{page_no}")

    # 2. 选择播放通道：登录用户优先 DASH，免登录优先 html5 单文件 MP4。
    html5_qn = 64 if (not use_login or qn > 64) else qn
    order = ["dash", "html5"] if use_login else ["html5", "dash"]
    play = None
    channel = None
    channel_errors = []
    for candidate_channel in order:
        _ensure_cancel(cancel_event)
        try:
            if candidate_channel == "dash":
                data = get_playurl_dash(client, info["bvid"], cid, qn=qn)
            else:
                data = get_playurl_html5(client, info["bvid"], cid, qn=html5_qn)
        except (BiliApiError, BiliNetworkError) as exc:
            channel_errors.append(f"{candidate_channel}: {exc}")
            log(f"{'DASH' if candidate_channel == 'dash' else 'HTML5'} 通道请求失败: {exc}")
            continue
        if data.get("dash") or data.get("durl"):
            play = data
            channel = candidate_channel
            break
        channel_errors.append(f"{candidate_channel}: 响应中没有可用播放流")

    if play is None:
        detail = "；".join(channel_errors) or "未知错误"
        raise DownloadError(f"获取播放地址失败（{detail}）")

    kind = "dash" if play.get("dash") else "durl"
    will_merge = kind == "dash" or len(play.get("durl") or []) > 1
    if will_merge and not tool_available(ffmpeg):
        raise DownloadError(
            "未找到 FFmpeg，无法合并音视频。请安装 FFmpeg 或使用带内置 FFmpeg 的安装包"
        )
    if kind == "dash" and not use_login:
        log("DASH 兜底通道在免登录时清晰度可能低于 720P")

    # 不使用 tempfile.mkdtemp：Windows 下它可能创建仅当前受限令牌可访问的
    # 0700 目录。这里用普通目录 + 随机后缀，权限与输出目录一致。
    temp_dir = os.path.join(
        out_dir,
        f".bparse_{info.get('bvid') or 'video'}_P{page_no}_{uuid.uuid4().hex[:10]}",
    )
    try:
        os.makedirs(temp_dir)
    except OSError as exc:
        raise DownloadError(f"无法创建临时下载目录: {exc}")
    try:
        expected_duration = float(page.get("duration") or 0)
        actual_duration = 0.0
        quality_qn = 0

        if kind == "dash":
            video, audio = select_dash_streams(play["dash"], qn)
            quality_qn = int(video.get("id") or play.get("quality") or 0)
            log(f"播放通道: DASH；清晰度: {quality_label(quality_qn)}"
                f"（codecid={video.get('codecid', '?')}）")

            video_path = os.path.join(temp_dir, "video.m4s")
            emit("视频", 0, 0, 0.0, "准备下载视频流")
            log("开始下载视频流 ...")
            download_stream(
                extract_urls(video), video_path,
                progress_cb=stream_progress("视频"),
                cancel_event=cancel_event,
            )
            _ensure_cancel(cancel_event)

            audio_path = None
            if audio is not None:
                audio_path = os.path.join(temp_dir, "audio.m4s")
                emit("音频", 0, 0, 0.0, "准备下载音频流")
                log("开始下载音频流 ...")
                download_stream(
                    extract_urls(audio), audio_path,
                    progress_cb=stream_progress("音频"),
                    cancel_event=cancel_event,
                )
                _ensure_cancel(cancel_event)

            emit("合并", 0, 1, 50.0, "正在合并音视频")
            log("合并音视频为 MP4 ...")
            work_path = os.path.join(temp_dir, "merged.mp4")
            merge_av(video_path, audio_path, work_path, ffmpeg)
            _ensure_cancel(cancel_event)

            actual_duration = probe_duration(work_path, ffprobe)
            if actual_duration <= 0:
                try:
                    actual_duration = float(play.get("timelength") or 0) / 1000.0
                except (TypeError, ValueError):
                    actual_duration = 0.0
        else:
            segments = [
                seg for seg in (play.get("durl") or [])
                if isinstance(seg, dict) and extract_urls(seg)
            ]
            if not segments:
                raise DownloadError("播放地址中没有可下载的视频片段")

            segment_paths = []
            total_length_ms = 0.0
            total_segments = len(segments)
            for index, segment in enumerate(segments, start=1):
                _ensure_cancel(cancel_event)
                segment_path = os.path.join(temp_dir, f"seg_{index}.mp4")
                try:
                    expected_size = int(segment.get("size") or 0)
                except (TypeError, ValueError):
                    expected_size = 0
                try:
                    total_length_ms += float(segment.get("length") or 0)
                except (TypeError, ValueError):
                    pass

                if total_segments == 1:
                    phase = "视频"
                    log("开始下载视频 ...")
                else:
                    phase = f"视频 {index}/{total_segments}"
                    log(f"开始下载视频片段 {index}/{total_segments} ...")
                emit(phase, 0, expected_size, 0.0, "准备下载")
                download_stream(
                    extract_urls(segment), segment_path,
                    expected_size=expected_size,
                    progress_cb=stream_progress(phase),
                    cancel_event=cancel_event,
                )
                segment_paths.append(segment_path)
                _ensure_cancel(cancel_event)

            if len(segment_paths) == 1:
                work_path = segment_paths[0]
            else:
                emit("合并", 0, 1, 50.0, "正在拼接视频片段")
                log("拼接视频片段 ...")
                work_path = os.path.join(temp_dir, "merged.mp4")
                concat_mp4(segment_paths, work_path, ffmpeg)
                _ensure_cancel(cancel_event)

            quality_qn = int(play.get("quality") or 0)
            actual_duration = total_length_ms / 1000.0 if total_length_ms > 0 else 0.0
            if actual_duration <= 0:
                actual_duration = probe_duration(work_path, ffprobe)
            actual_channel = "HTML5" if channel == "html5" else "整段 MP4"
            log(f"播放通道: {actual_channel}；清晰度: {quality_label(quality_qn)}")

        if actual_duration <= 0:
            actual_duration = probe_duration(work_path, ffprobe)

        # 3. 通过时长判断是否为官方下发的试看片段（不靠标题或猜测）。
        is_preview = bool(
            expected_duration > 0 and actual_duration > 0
            and actual_duration < expected_duration * 0.95
        )
        warning = ""
        if is_preview:
            if info.get("is_upower_exclusive"):
                if use_login:
                    tail = "当前 Cookie 对应的账号可能未为该 UP 主充电，或 Cookie 已失效"
                else:
                    tail = "请先导入已充电账号的登录 Cookie 后重试"
            else:
                tail = "当前账号可能没有完整观看权限"
            warning = (
                f"仅获取到 {actual_duration:.0f} 秒 / 共 {expected_duration:.0f} 秒"
                f" 的试看片段，{tail}。"
            )
            log("警告: " + warning)

        # 4. 移动到最终文件名；试看文件在名称中标注，避免误认为完整视频。
        emit("完成", 1, 1, 100.0, "正在写入输出文件")
        stem = build_output_stem(info, page, is_preview=is_preview)
        output_path = unique_path(os.path.join(out_dir, stem + ".mp4"))
        try:
            os.replace(work_path, output_path)
        except OSError as exc:
            raise DownloadError(f"无法写入输出文件: {exc}")

        size = os.path.getsize(output_path)
        if is_preview:
            log(f"已保存试看片段: {output_path}")
        else:
            log(f"下载完成: {output_path}（{size / 1048576:.1f} MB）")

        if kind == "dash":
            actual_channel = "DASH"
        return {
            "path": output_path,
            "out_dir": out_dir,
            "size": size,
            "title": title,
            "page": page_no,
            "part": page.get("part") or "",
            "bvid": info.get("bvid") or "",
            "cid": cid,
            "quality": int(quality_qn or 0),
            "quality_label": quality_label(quality_qn),
            "requested_qn": qn,
            "channel": actual_channel if kind == "durl" else "DASH",
            "is_preview": is_preview,
            "warning": warning,
            "duration": actual_duration,
            "expected_duration": expected_duration,
            "logged_in": use_login,
        }
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
