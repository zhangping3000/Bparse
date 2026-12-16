"""运行时路径与内置工具定位。

源码运行时使用项目自带的 FFmpeg；PyInstaller 打包后使用解包目录中的
ffmpeg.exe / ffprobe.exe。Cookie 与下载目录按用户习惯放在程序旁边或下载目录，
避免因为从开始菜单启动导致工作目录不可预期。
"""

import glob
import os
import shutil
import sys


def app_base_dir():
    """程序所在目录（打包后为 exe 所在目录，源码运行时为项目根目录）。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_dir():
    """打包后为 _MEIPASS，源码运行时为项目根目录。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", app_base_dir())
    return app_base_dir()


def resource_file(*parts):
    """定位随程序分发的资源文件（源码运行时位于项目根目录）。"""
    return os.path.join(resource_dir(), *parts)


def find_binary(name):
    """查找 ffmpeg/ffprobe：内置优先，其次 PATH，最后返回原名让系统解析。"""
    exe_name = name + ".exe"
    candidates = []
    res = resource_dir()
    candidates.extend([os.path.join(res, name), os.path.join(res, exe_name)])

    base = app_base_dir()
    candidates.extend([os.path.join(base, name), os.path.join(base, exe_name)])
    for bin_dir in sorted(glob.glob(os.path.join(base, "ffmpeg-*", "bin"))):
        candidates.extend([
            os.path.join(bin_dir, name),
            os.path.join(bin_dir, exe_name),
        ])

    seen = set()
    for path in candidates:
        key = os.path.normcase(os.path.abspath(path))
        if key in seen:
            continue
        seen.add(key)
        if os.path.isfile(path):
            return path

    return shutil.which(name) or shutil.which(exe_name) or name


def get_ffmpeg():
    return find_binary("ffmpeg")


def get_ffprobe():
    return find_binary("ffprobe")


def default_cookie_path():
    """默认 Cookie 文件：程序目录下的 cookie.txt。"""
    return os.path.join(app_base_dir(), "cookie.txt")


def default_download_dir():
    """默认下载目录：用户下载目录下的 Bparse。"""
    home = os.path.expanduser("~")
    return os.path.join(home, "Downloads", "Bparse")
