"""FFmpeg 相关操作：DASH 音视频合并、durl 分段拼接、时长探测。"""

import os
import shutil
import subprocess

from .paths import get_ffmpeg, get_ffprobe


class MediaError(Exception):
    """FFmpeg/ffprobe 调用失败。"""


def _run(cmd):
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            **kwargs,
        )
    except FileNotFoundError:
        raise MediaError("找不到 FFmpeg/ffprobe，请安装 FFmpeg 或使用内置 FFmpeg 的安装包")
    except OSError as exc:
        raise MediaError(f"无法启动 FFmpeg/ffprobe: {exc}")


def _failure_detail(proc, action):
    tail = (proc.stderr or "").strip().splitlines()[-8:]
    detail = " | ".join(line.strip() for line in tail if line.strip())
    if not detail:
        detail = f"返回码 {proc.returncode}"
    return f"{action}失败: {detail}"


def tool_available(path):
    """判断可执行文件路径是否真实存在，或能在 PATH 中找到。"""
    if not path:
        return False
    if os.path.isfile(path):
        return True
    return shutil.which(path) is not None


def merge_av(video_path, audio_path, out_path, ffmpeg_bin=None):
    """将 DASH 视频流和音频流无损合并为 MP4。"""
    ffmpeg = ffmpeg_bin or get_ffmpeg()
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", video_path,
    ]
    if audio_path:
        cmd += ["-i", audio_path]
    cmd += ["-map", "0:v:0"]
    if audio_path:
        cmd += ["-map", "1:a:0?"]
    cmd += ["-c", "copy", "-movflags", "+faststart", out_path]
    proc = _run(cmd)
    if proc.returncode != 0 or not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        raise MediaError(_failure_detail(proc, "FFmpeg 合并"))
    return out_path


def _concat_line(path):
    # concat demuxer 中单引号需要写成 '\''；Windows 路径统一使用正斜杠。
    safe = os.path.abspath(path).replace("\\", "/").replace("'", "'\\''")
    return "file '{}'\n".format(safe)


def concat_mp4(segment_paths, out_path, ffmpeg_bin=None):
    """将多个 durl 片段无损拼接成一个 MP4。"""
    if not segment_paths:
        raise MediaError("没有可拼接的视频片段")
    ffmpeg = ffmpeg_bin or get_ffmpeg()
    list_path = os.path.join(os.path.dirname(os.path.abspath(out_path)), "concat.txt")
    with open(list_path, "w", encoding="utf-8") as f:
        for path in segment_paths:
            f.write(_concat_line(path))
    try:
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-f", "concat", "-safe", "0", "-i", list_path,
            "-map", "0", "-c", "copy", "-movflags", "+faststart", out_path,
        ]
        proc = _run(cmd)
    finally:
        try:
            os.remove(list_path)
        except OSError:
            pass
    if proc.returncode != 0 or not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        raise MediaError(_failure_detail(proc, "FFmpeg 拼接"))
    return out_path


def probe_duration(path, ffprobe_bin=None):
    """用 ffprobe 读取媒体时长（秒）；失败返回 0。"""
    ffprobe = ffprobe_bin or get_ffprobe()
    try:
        proc = _run([
            ffprobe, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ])
    except MediaError:
        return 0.0
    if proc.returncode != 0:
        return 0.0
    try:
        return max(0.0, float((proc.stdout or "").strip()))
    except ValueError:
        return 0.0
