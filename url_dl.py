#!/usr/bin/env python3
"""Bparse 链接下载 CLI：python url_dl.py <链接/ BV号> [选项]

示例：
  python url_dl.py https://www.bilibili.com/video/BV1GJ411x7h7
  python url_dl.py https://b23.tv/xxxx --qn 80 --out-dir downloads
  python url_dl.py BV1GJ411x7h7 --list-pages

免登录可下载公开视频（html5 通道最高 720P）；1080P 及以上清晰度、充电专属
视频需要用户自己已登录账号的 Cookie（默认读取程序目录的 cookie.txt）。
充电专属视频只使用账号本身已有的观看权益，不会绕过付费墙；无权益时只会
得到官方下发的试看片段并给出提示。
"""

import argparse
import os
import sys

from bilibili.client import (
    BiliApiError,
    BiliClient,
    BiliNetworkError,
    get_video_info,
    load_cookie,
)
from bilibili.download import (
    DownloadCancelled,
    DownloadError,
    download_video,
    find_page,
)
from bilibili.media import MediaError
from bilibili.paths import (
    default_cookie_path,
    get_ffmpeg,
    get_ffprobe,
)
from bilibili.url_parser import parse_url


def format_duration(seconds):
    try:
        total = int(round(float(seconds or 0)))
    except (TypeError, ValueError):
        return "未知"
    total = max(0, total)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


class ProgressPrinter:
    """把进度事件压缩成适合终端刷新的单行输出。"""

    def __init__(self):
        self.phase = None
        self.percent = -1
        self.megabytes = -1
        self.active = False

    def newline(self):
        if self.active:
            sys.stdout.write("\n")
            sys.stdout.flush()
            self.active = False

    def log(self, message):
        self.newline()
        print(f"  {message}")

    def __call__(self, event):
        phase = event.get("phase") or "下载"
        total = int(event.get("total") or 0)
        done = int(event.get("done") or 0)
        percent = int(float(event.get("percent") or 0))

        if phase != self.phase:
            self.newline()
            self.phase = phase
            self.percent = -1
            self.megabytes = -1
            if phase in ("合并", "完成"):
                return
        if phase in ("合并", "完成"):
            return

        if total > 0:
            if percent == self.percent:
                return
            self.percent = percent
            text = (
                f"  {phase}: {percent:3d}% "
                f"({done / 1048576:.1f}/{total / 1048576:.1f} MB)"
            )
        else:
            megabyte = int(done / 1048576)
            if megabyte == self.megabytes:
                return
            self.megabytes = megabyte
            text = f"  {phase}: {megabyte} MB"
        sys.stdout.write("\r" + text + "    ")
        sys.stdout.flush()
        self.active = True


def build_parser():
    parser = argparse.ArgumentParser(
        description="根据 B 站视频链接解析并下载 MP4（支持已充电账号的 Cookie）",
    )
    parser.add_argument("url", help="B 站视频链接、分享短链、BV 号或 av 号")
    parser.add_argument(
        "--cookie-file", default=None,
        help="Cookie 文件路径；默认读取程序目录的 cookie.txt（存在时）",
    )
    parser.add_argument(
        "--qn", type=int, default=127,
        help="目标清晰度：127=自动最高(默认)，80=1080P，64=720P，32=480P，16=360P",
    )
    parser.add_argument(
        "--out-dir", default="downloads", help="MP4 输出目录（默认 downloads）",
    )
    parser.add_argument(
        "--page", type=int, default=None,
        help="分P序号；默认使用链接中的 ?p= 参数，否则为 P1",
    )
    parser.add_argument(
        "--list-pages", action="store_true", help="只列出分P信息，不下载",
    )
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    args = build_parser().parse_args(argv)
    cookie_path = args.cookie_file or default_cookie_path()
    if args.cookie_file and not os.path.exists(cookie_path):
        print(f"错误: Cookie 文件不存在: {cookie_path}", file=sys.stderr)
        return 2

    cookie = ""
    if os.path.exists(cookie_path):
        try:
            cookie = load_cookie(cookie_path)
        except OSError as exc:
            print(f"错误: 无法读取 Cookie 文件: {exc}", file=sys.stderr)
            return 2
        print(f"已加载 Cookie（来自 {cookie_path}）")
    else:
        print(
            f"未找到 Cookie 文件（{cookie_path}），以免登录模式运行："
            "公开视频最高 720P，充电专属视频只能获取试看片段"
        )

    printer = ProgressPrinter()
    try:
        parsed = parse_url(args.url)
        client = BiliClient(cookie=cookie)
        info = get_video_info(
            client, bvid=parsed.get("bvid"), avid=parsed.get("avid"),
        )
        print(f"标题: {info['title']}")
        print(
            f"UP主: {info['owner'] or '未知'}  "
            f"时长: {format_duration(info['duration'])}  "
            f"共 {len(info['pages'])} P"
        )
        if info["is_upower_exclusive"]:
            if client.is_logged_in:
                print(
                    "提示: 这是充电专属视频，将使用已配置的账号 Cookie 尝试获取完整内容；"
                    "仅当该账号已为 UP 主充电时才能下载完整版。"
                )
            else:
                print(
                    "提示: 这是充电专属视频，当前没有登录 Cookie，只能获取官方试看片段；"
                    "请配置已充电账号的 Cookie 后重试。"
                )

        if args.list_pages:
            wanted = parsed.get("page", 1)
            for page in info["pages"]:
                mark = " *" if int(page.get("page") or 0) == int(wanted) else ""
                print(
                    f"  P{page['page']}{mark}  cid={page['cid']}  "
                    f"时长 {format_duration(page.get('duration'))}  "
                    f"{page.get('part') or ''}".rstrip()
                )
            return 0

        page_no = args.page if args.page is not None else parsed.get("page", 1)
        page = find_page(info["pages"], page_no)
        part = page.get("part") or ""
        print(f"分P: P{page['page']} {part}".rstrip())
        print(f"目标清晰度: {args.qn}（实际以账号权益为准；免登录最高 720P）")

        result = download_video(
            client, info, page, args.qn, args.out_dir,
            progress_cb=printer, log_cb=printer.log,
            ffmpeg_bin=get_ffmpeg(), ffprobe_bin=get_ffprobe(),
        )
    except KeyboardInterrupt:
        printer.newline()
        print("\n已取消", file=sys.stderr)
        return 130
    except (
        BiliApiError, BiliNetworkError, DownloadError, DownloadCancelled,
        MediaError, ValueError, OSError,
    ) as exc:
        printer.newline()
        print(f"\n错误: {exc}", file=sys.stderr)
        return 1

    printer.newline()
    print(f"完成: {result['path']}")
    print(
        f"清晰度: {result['quality_label']}  通道: {result['channel']}  "
        f"大小: {result['size'] / 1048576:.1f} MB"
    )
    if result["is_preview"]:
        print(f"警告: {result['warning']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
