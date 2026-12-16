#!/usr/bin/env python3
"""链接下载 CLI 原型：python url_dl.py <链接> [--cookie-file cookie.txt] [--qn 64]

免登录可下载公开视频（最高720P）；充电专属视频需已充电账号的 Cookie
（cookie.txt 内容为浏览器复制的原始 Cookie 头或 SESSDATA=xxx 形式）。
"""

import argparse
import os
import subprocess
import sys

from bilibili.client import BiliClient, BiliApiError, get_playurl, get_video_info
from bilibili.url_parser import parse_url
from bilibili.qrlogin import qrcode_login
from downloader import download_stream


def sanitize(name):
    for ch in '/\\:*?"<>|':
        name = name.replace(ch, "_")
    return name.strip().rstrip(".") or "untitled"


def ffmpeg_bin():
    local = os.path.join(os.path.dirname(__file__),
                         "ffmpeg-8.1.2-essentials_build", "bin", "ffmpeg.exe")
    return local if os.path.exists(local) else "ffmpeg"


def show_progress(prefix):
    state = {"last": -1}

    def cb(done, total):
        pct = int(done * 100 / total)
        if pct != state["last"]:
            state["last"] = pct
            sys.stdout.write(f"\r{prefix} {pct:3d}%  ({done}/{total} bytes)")
            sys.stdout.flush()
    return cb


def merge_av(video_path, audio_path, out_path):
    cmd = [ffmpeg_bin(), "-i", video_path]
    if audio_path:
        cmd += ["-i", audio_path]
    cmd += ["-c", "copy", "-movflags", "+faststart", "-y", out_path]
    rc = subprocess.run(cmd, capture_output=True, text=True).returncode
    if rc != 0:
        raise IOError(f"ffmpeg 合并失败 rc={rc}")
    for p in (video_path, audio_path):
        if p and os.path.exists(p):
            os.remove(p)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--cookie-file", default="cookie.txt")
    ap.add_argument("--login", action="store_true",
                    help="启动扫码登录（忘记密码也可用，B站App扫码即可）")
    ap.add_argument("--qn", type=int, default=64, help="目标清晰度: 16/32/64/80/112")
    ap.add_argument("--out-dir", default="downloads")
    args = ap.parse_args()

    cookie = ""
    if args.login:
        cookie = qrcode_login(save_path=args.cookie_file)
    if os.path.exists(args.cookie_file):
        with open(args.cookie_file, "r", encoding="utf-8") as f:
            cookie = f.read().strip()
        print(f"已加载 Cookie（来自 {args.cookie_file}）")
    else:
        print("未找到 Cookie 文件，以免登录模式运行（充电专属视频只能拿到试看片段）")

    parsed = parse_url(args.url)
    client = BiliClient(cookie=cookie)

    info = get_video_info(client, bvid=parsed.get("bvid"), avid=parsed.get("avid"))
    page = parsed.get("page", 1)
    pg = next((p for p in info["pages"] if p["page"] == page), info["pages"][0])

    print(f"标题: {info['title']}")
    print(f"UP主: {info['owner']}  时长: {info['duration']}s  分P: {pg['part']}")
    if info["is_upower_exclusive"]:
        print("!! 充电专属视频：免登录仅能获取试看片段；"
              "完整内容需已充电账号的 Cookie（cookie.txt）")

    data = get_playurl(client, info["bvid"], pg["cid"], qn=args.qn)
    os.makedirs(args.out_dir, exist_ok=True)
    base = sanitize(f"{info['title']}_P{pg['page']}_{pg['part']}")
    out_path = os.path.join(args.out_dir, base + ".mp4")

    if "durl" in data and data["durl"]:
        # 整段式（试看片段/单文件mp4），可能多段
        segs = []
        total = len(data["durl"])
        for i, seg in enumerate(data["durl"]):
            seg_path = os.path.join(args.out_dir, f"_seg_{info['bvid']}_{i}.mp4")
            print(f"\n下载片段 {i+1}/{total} ...")
            download_stream(seg["url"], seg_path,
                            expected_size=seg.get("size", 0),
                            progress_cb=show_progress(f"  seg{i+1}"))
            segs.append(seg_path)
        if len(segs) == 1:
            os.replace(segs[0], out_path)
        else:
            list_file = os.path.join(args.out_dir, "_concat.txt")
            with open(list_file, "w", encoding="utf-8") as f:
                for s in segs:
                    f.write(f"file '{os.path.abspath(s)}'\n")
            subprocess.run([ffmpeg_bin(), "-f", "concat", "-safe", "0",
                            "-i", list_file, "-c", "copy",
                            "-movflags", "+faststart", "-y", out_path],
                           check=True, capture_output=True, text=True)
            os.remove(list_file)
            for s in segs:
                os.remove(s)
        got_seconds = sum(s["length"] for s in data["durl"]) / 1000.0
        if got_seconds < pg["duration"] * 0.95:
            print(f"\n!! 仅获取到 {got_seconds:.0f}s / {pg['duration']}s —— "
                  "这是试看片段。完整下载需要登录Cookie（已充电/有观看权限的账号）")
    elif "dash" in data and data["dash"]:
        d = data["dash"]
        v = max(d["video"], key=lambda x: x["id"])
        audios = d.get("audio") or []
        a = max(audios, key=lambda x: x["id"]) if audios else None
        v_path = os.path.join(args.out_dir, f"_{info['bvid']}_v.m4s")
        a_path = os.path.join(args.out_dir, f"_{info['bvid']}_a.m4s")
        print("\n下载视频流 ...")
        download_stream(v["baseUrl"], v_path, expected_size=0,
                        progress_cb=show_progress("  video"))
        if a:
            print("\n下载音频流 ...")
            download_stream(a["baseUrl"], a_path, expected_size=0,
                            progress_cb=show_progress("  audio"))
        merge_av(v_path, a_path if a else None, out_path)
    else:
        raise BiliApiError(-2, "playurl 响应中既无 durl 也无 dash")

    size_mb = os.path.getsize(out_path) / 1024 / 1024
    print(f"\n完成: {out_path}  ({size_mb:.1f} MB)")


if __name__ == "__main__":
    try:
        main()
    except BiliApiError as e:
        print(f"\nAPI错误: {e}", file=sys.stderr)
        sys.exit(1)
