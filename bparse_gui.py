#!/usr/bin/env python3
"""Bparse - B站缓存视频转换与链接下载 PC 端 GUI 应用"""

import os
import sys
import json
import subprocess
import threading
import queue
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from bilibili.paths import (
    default_download_dir,
    get_ffmpeg as find_ffmpeg,
    get_ffprobe as find_ffprobe,
    resource_file,
)
from link_download_gui import LinkDownloadFrame
import ui_theme as ui


def get_ffmpeg():
    """获取ffmpeg路径，支持PyInstaller打包环境"""
    return find_ffmpeg()


def get_ffprobe():
    """获取ffprobe路径，支持PyInstaller打包环境"""
    return find_ffprobe()

CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".bparse_config.json")

DEFAULT_CONFIG = {
    "cache_path": "",
    "output_path": "",
    "mode": "copy",
    "download_dir": default_download_dir(),
    "cookie_file": "",
    "download_qn": 127,
}


def load_config():
    """加载配置文件"""
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
            # 合并默认值，防止字段缺失
            return {**DEFAULT_CONFIG, **cfg}
    except Exception:
        return dict(DEFAULT_CONFIG)


def save_config(cfg):
    """保存配置文件"""
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def scan_bili_cache(base_path):
    """扫描B站缓存目录，返回视频列表"""
    videos = []

    if not os.path.exists(base_path):
        return videos

    for folder_name in os.listdir(base_path):
        video_folder = os.path.join(base_path, folder_name)
        if not os.path.isdir(video_folder):
            continue

        for sub_folder in os.listdir(video_folder):
            c_folder = os.path.join(video_folder, sub_folder)
            if not os.path.isdir(c_folder):
                continue

            entry_path = os.path.join(c_folder, "entry.json")
            if not os.path.exists(entry_path):
                continue

            try:
                with open(entry_path, "r", encoding="utf-8") as f:
                    entry = json.load(f)

                title = entry.get("title", "未知标题")
                avid = entry.get("avid", "")
                bvid = entry.get("bvid", "")
                video_id = str(avid) if avid else str(bvid) if bvid else folder_name

                # 查找质量目录（数字命名的文件夹）
                quality_dirs = [
                    d for d in os.listdir(c_folder)
                    if os.path.isdir(os.path.join(c_folder, d)) and d.isdigit()
                ]

                # 取最高质量（数字最大的目录）
                quality_dirs.sort(key=int, reverse=True)

                segments = []
                for q_dir in quality_dirs:
                    q_path = os.path.join(c_folder, q_dir)
                    video_m4s = os.path.join(q_path, "video.m4s")
                    audio_m4s = os.path.join(q_path, "audio.m4s")

                    if os.path.exists(video_m4s):
                        segments.append({
                            "video_path": video_m4s,
                            "audio_path": audio_m4s if os.path.exists(audio_m4s) else None
                        })

                if segments:
                    videos.append({
                        "id": video_id,
                        "title": title,
                        "segments": segments,
                        "cache_path": c_folder
                    })
            except Exception:
                pass

    return videos


def sanitize_filename(name):
    """清理文件名中的非法字符"""
    for char in ['/', '\\', ':', '*', '?', '"', '<', '>', '|']:
        name = name.replace(char, '_')
    return name.strip().rstrip('.')


def get_video_duration(video_path):
    """用ffprobe获取视频时长（秒）"""
    try:
        result = subprocess.run(
            [get_ffprobe(), '-v', 'error', '-show_entries', 'format=duration',
             '-of', 'default=noprint_wrappers=1:nokey=1', video_path],
            capture_output=True, text=True, timeout=10,
            encoding='utf-8', errors='replace'
        )
        if result.returncode == 0 and result.stdout.strip():
            return float(result.stdout.strip())
    except Exception:
        pass
    return 0


def detect_hw_encoder():
    """实际测试硬件编码器是否可用（列表中有不代表能用）"""
    test_input = os.path.join(os.path.dirname(__file__), "demo")
    # 用一个极小的测试视频验证编码器能否初始化
    for enc in ['h264_nvenc', 'h264_qsv', 'h264_amf']:
        try:
            result = subprocess.run(
                [get_ffmpeg(), '-f', 'lavfi', '-i', 'color=black:s=64x64:d=0.1',
                 '-c:v', enc, '-f', 'null', '-'],
                capture_output=True, text=True, timeout=10,
                encoding='utf-8', errors='replace'
            )
            if result.returncode == 0:
                return enc
        except Exception:
            pass
    return None


_HW_ENCODER = None


def build_ffmpeg_command(video_input, audio_input, output_file, mode):
    """构建FFmpeg命令"""
    cmd = [get_ffmpeg(), '-i', video_input]
    if audio_input:
        cmd.extend(['-i', audio_input])

    if mode == "copy":
        # 快速复制：直接复制流，速度快
        cmd.extend(['-c', 'copy', '-movflags', '+faststart', '-y', output_file])
    else:
        # 转码H.264：优先硬件编码，降级到软件编码
        global _HW_ENCODER
        if _HW_ENCODER is None:
            _HW_ENCODER = detect_hw_encoder() or ""

        if _HW_ENCODER:
            # 硬件编码：速度极快
            cmd.extend([
                '-c:v', _HW_ENCODER,
                '-preset', 'p4',        # NVENC速度预设
                '-cq', '23',
                '-c:a', 'aac',
                '-b:a', '128k',
                '-movflags', '+faststart',
                '-y', output_file
            ])
        else:
            # 软件编码：preset fast 兼顾速度与质量
            cmd.extend([
                '-c:v', 'libx264',
                '-preset', 'fast',
                '-crf', '23',
                '-c:a', 'aac',
                '-b:a', '128k',
                '-movflags', '+faststart',
                '-y', output_file
            ])
    return cmd


def run_ffmpeg_with_progress(cmd, duration, log_queue, base_progress, progress_range):
    """运行FFmpeg并实时更新进度，使用 -progress pipe:1 输出结构化进度"""
    # 在输出文件前插入 -progress pipe:1
    output_file = cmd[-1]
    cmd = cmd[:-1] + ['-progress', 'pipe:1', output_file]

    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    )
    last_pct = -1
    while True:
        line = proc.stdout.readline()
        if not line:
            break
        line = line.decode('utf-8', errors='replace').strip()
        # -progress 输出 out_time_us=微秒
        if line.startswith('out_time_us='):
            try:
                val = line.split('=')[1]
                if val == 'N/A':
                    continue
                us = int(val)
                current_time = us / 1000000  # 转为秒
                if duration > 0:
                    percent = min(current_time / duration, 1.0)
                    overall = base_progress + percent * progress_range
                    log_queue.put(("progress", overall * 100))
                    current_pct = int(percent * 100)
                    if current_pct != last_pct and current_pct % 5 == 0:
                        last_pct = current_pct
            except ValueError:
                pass
        elif line.startswith('progress='):
            # progress=end 表示完成
            pass
    proc.wait()
    return proc.returncode


def convert_video(video, output_dir, mode, log_queue, index, total):
    """转换单个视频"""
    title = sanitize_filename(video['title'])
    output_file = os.path.join(output_dir, f"{title}.mp4")

    log_queue.put(("log", f"[{index}/{total}] 开始转换: {video['title']}"))
    log_queue.put(("log", f"  输出: {output_file}"))
    log_queue.put(("log", f"  模式: {'快速复制' if mode == 'copy' else '转码H.264'}"))

    # 计算进度的基础值和范围（每个视频占总进度的1/total）
    video_weight = 1.0 / total
    base = (index - 1) / total

    if len(video['segments']) == 1:
        seg = video['segments'][0]
        duration = get_video_duration(seg['video_path'])
        cmd = build_ffmpeg_command(seg['video_path'], seg['audio_path'], output_file, mode)
        rc = run_ffmpeg_with_progress(cmd, duration, log_queue, base, video_weight)
        if rc != 0:
            log_queue.put(("log", f"  转换失败 (返回码: {rc})"))
            return False
    else:
        # 多分段：先转每段，再合并
        temp_files = []
        seg_weight = video_weight * 0.8 / len(video['segments'])
        for i, seg in enumerate(video['segments']):
            temp_file = os.path.join(output_dir, f"_temp_{video['id']}_{i}.mp4")
            cmd = build_ffmpeg_command(seg['video_path'], seg['audio_path'], temp_file, mode)
            log_queue.put(("log", f"  转换分段 {i+1}/{len(video['segments'])}..."))
            duration = get_video_duration(seg['video_path'])
            seg_base = base + i * seg_weight
            rc = run_ffmpeg_with_progress(cmd, duration, log_queue, seg_base, seg_weight)
            if rc != 0:
                log_queue.put(("log", f"  分段 {i+1} 转换失败 (返回码: {rc})"))
                for tf in temp_files:
                    if os.path.exists(tf):
                        os.remove(tf)
                return False
            temp_files.append(temp_file)

        # 合并
        log_queue.put(("log", "  合并分段..."))
        list_file = os.path.join(output_dir, f"_concat_{video['id']}.txt")
        with open(list_file, 'w', encoding='utf-8') as f:
            for tf in temp_files:
                f.write(f"file '{os.path.abspath(tf)}'\n")

        cmd = [get_ffmpeg(), '-f', 'concat', '-safe', '0', '-i', list_file,
               '-c', 'copy', '-movflags', '+faststart', '-y', output_file]
        merge_base = base + video_weight * 0.8
        rc = run_ffmpeg_with_progress(cmd, 1, log_queue, merge_base, video_weight * 0.2)

        # 清理临时文件
        os.remove(list_file)
        for tf in temp_files:
            if os.path.exists(tf):
                os.remove(tf)

        if rc != 0:
            log_queue.put(("log", f"  合并失败 (返回码: {rc})"))
            return False

    # 验证输出
    if os.path.exists(output_file):
        size_mb = os.path.getsize(output_file) / (1024 * 1024)
        log_queue.put(("log", f"  完成! 文件大小: {size_mb:.1f} MB"))
        return True
    else:
        log_queue.put(("log", f"  失败: 输出文件不存在"))
        return False


class BparseApp:
    def __init__(self, root):
        self.root = root
        ui.apply_theme(self.root)
        self.root.configure(bg=ui.BG)
        self.root.title("Bparse - B站视频下载与缓存转换")
        # 适配 1366×768 / 1920×1080 高缩放等常见笔记本屏幕，避免窗口超出桌面。
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width = min(1040, max(900, screen_w - 100))
        height = min(740, max(620, screen_h - 110))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 20)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(900, 620)

        self.videos = []
        self.log_queue = queue.Queue()
        self.converting = False
        self.config = load_config()
        self._window_icon = None
        self._header_logo = None
        self._load_icons()

        self.setup_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self.process_queue)

    def _load_icons(self):
        png_path = resource_file("assets", "bparse-128.png")
        if os.path.isfile(png_path):
            try:
                self._window_icon = tk.PhotoImage(file=png_path)
                self.root.iconphoto(True, self._window_icon)
            except tk.TclError:
                self._window_icon = None
        ico_path = resource_file("assets", "bparse.ico")
        if os.path.isfile(ico_path):
            try:
                self.root.iconbitmap(default=ico_path)
            except tk.TclError:
                pass
        logo_path = resource_file("assets", "bparse-48.png")
        if os.path.isfile(logo_path):
            try:
                self._header_logo = tk.PhotoImage(file=logo_path)
            except tk.TclError:
                self._header_logo = None

    def _build_header(self):
        header = tk.Frame(self.root, bg=ui.SURFACE, height=66)
        header.pack(fill="x")
        header.pack_propagate(False)

        left = tk.Frame(header, bg=ui.SURFACE)
        left.pack(side="left", padx=(18, 0))
        if self._header_logo is not None:
            tk.Label(
                left, image=self._header_logo, bg=ui.SURFACE, bd=0,
            ).pack(side="left")
        text = tk.Frame(left, bg=ui.SURFACE)
        text.pack(side="left", padx=(10, 0))
        tk.Label(
            text, text="Bparse", bg=ui.SURFACE, fg=ui.TEXT,
            font=(ui.FONT, 17, "bold"),
        ).pack(anchor="w")
        tk.Label(
            text, text="B站视频下载 · 缓存转换", bg=ui.SURFACE, fg=ui.MUTED,
            font=(ui.FONT, 9),
        ).pack(anchor="w")

        tk.Label(
            header, text="本地处理 · Cookie 不上传", bg=ui.ACCENT_SOFT,
            fg=ui.ACCENT_PRESSED, font=(ui.FONT, 9), padx=12, pady=5,
        ).pack(side="right", padx=(0, 18))
        tk.Frame(self.root, bg=ui.BORDER, height=1).pack(fill="x")

    def setup_ui(self):
        self._build_header()
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True)
        self.convert_tab = ttk.Frame(self.notebook, style="Page.TFrame")

        # 顶部：路径设置
        path_frame = ttk.LabelFrame(self.convert_tab, text="路径设置", padding=(12, 10))
        path_frame.pack(fill="x", padx=12, pady=(10, 6))

        # 缓存目录
        ttk.Label(path_frame, text="缓存目录:").grid(row=0, column=0, sticky="w", pady=2)
        self.cache_path_var = tk.StringVar(value=self.config["cache_path"])
        cache_entry = ttk.Entry(path_frame, textvariable=self.cache_path_var, width=60)
        cache_entry.grid(row=0, column=1, sticky="ew", padx=5)
        ttk.Button(path_frame, text="浏览...", width=8,
                   command=self.browse_cache).grid(row=0, column=2)

        # 导出目录
        ttk.Label(path_frame, text="导出目录:").grid(row=1, column=0, sticky="w", pady=2)
        self.output_path_var = tk.StringVar(value=self.config["output_path"])
        output_entry = ttk.Entry(path_frame, textvariable=self.output_path_var, width=60)
        output_entry.grid(row=1, column=1, sticky="ew", padx=5)
        ttk.Button(path_frame, text="浏览...", width=8,
                   command=self.browse_output).grid(row=1, column=2)

        path_frame.columnconfigure(1, weight=1)

        # 中间：模式 + 扫描按钮
        mid_frame = ttk.LabelFrame(
            self.convert_tab, text="转换设置", padding=(12, 8),
        )
        mid_frame.pack(fill="x", padx=12, pady=6)

        ttk.Label(mid_frame, text="转换模式:").pack(side="left")
        self.mode_var = tk.StringVar(value=self.config["mode"])
        ttk.Radiobutton(mid_frame, text="快速复制 (AV1, 速度快)",
                        variable=self.mode_var, value="copy",
                        command=self.on_mode_changed).pack(side="left", padx=5)
        ttk.Radiobutton(mid_frame, text="转码H.264 (兼容性好)",
                        variable=self.mode_var, value="h264",
                        command=self.on_mode_changed).pack(side="left", padx=5)

        self.scan_btn = ttk.Button(
            mid_frame, text="扫描缓存", command=self.scan_videos,
            style="Primary.TButton", width=10,
        )
        self.scan_btn.pack(side="right", padx=(5, 0))

        # 视频列表
        list_frame = ttk.LabelFrame(self.convert_tab, text="视频列表", padding=(10, 8))
        self.list_frame = list_frame

        # 表头
        header_frame = ttk.Frame(list_frame)
        header_frame.pack(fill="x")
        self.select_all_var = tk.BooleanVar()
        ttk.Checkbutton(header_frame, variable=self.select_all_var,
                        command=self.toggle_select_all).pack(side="left")
        ttk.Label(header_frame, text="全选/取消全选").pack(side="left")

        # 列表区域
        list_container = ttk.Frame(list_frame)
        list_container.pack(fill="both", expand=True)

        self.list_canvas = tk.Canvas(
            list_container, highlightthickness=0, bd=0, background=ui.SURFACE,
        )
        scrollbar = ttk.Scrollbar(list_container, orient="vertical",
                                   command=self.list_canvas.yview)
        self.scrollable_frame = ttk.Frame(self.list_canvas)

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))
        )
        self.list_canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.list_canvas.configure(yscrollcommand=scrollbar.set)

        self.list_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 鼠标滚轮支持：仅鼠标在视频列表上时响应
        self.list_canvas.bind("<Enter>",
                              lambda e: self.list_canvas.bind_all("<MouseWheel>",
                                  lambda ev: self.list_canvas.yview_scroll(int(-1*(ev.delta/120)), "units")))
        self.list_canvas.bind("<Leave>",
                              lambda e: self.list_canvas.unbind_all("<MouseWheel>"))

        self.video_checkboxes = []

        # 底部：转换按钮 + 进度
        bottom_frame = ttk.Frame(self.convert_tab, style="Page.TFrame", padding=(0, 4))
        self.convert_bottom_frame = bottom_frame

        self.convert_btn = ttk.Button(bottom_frame, text="开始转换",
                                      command=self.start_conversion,
                                      style="Primary.TButton", width=10)
        self.convert_btn.pack(side="left")

        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(bottom_frame, variable=self.progress_var,
                                            maximum=100, length=300)
        self.progress_bar.pack(side="left", fill="x", expand=True, padx=12)

        self.convert_log_btn = ttk.Button(
            bottom_frame, text="显示日志", width=8,
            command=self._toggle_convert_log, style="Soft.TButton",
        )
        self.convert_log_btn.pack(side="right", padx=(6, 0))

        self.status_label = ttk.Label(bottom_frame, text="就绪", style="Page.TLabel")
        self.status_label.pack(side="right", padx=(8, 0))

        ttk.Button(bottom_frame, text="使用说明",
                   command=self.show_help, style="Outline.TButton").pack(
            side="right", padx=(6, 0),
        )

        # 日志区域
        log_frame = ttk.LabelFrame(self.convert_tab, text="日志", padding=(10, 6))
        self.convert_log_frame = log_frame

        self.log_text = tk.Text(log_frame, height=6, wrap="word", state="disabled")
        ui.style_log_text(self.log_text)
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical",
                                    command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        # 固定底部操作条；日志默认折叠，视频列表占用剩余空间。
        bottom_frame.pack(side="bottom", fill="x", padx=12, pady=(2, 0))
        list_frame.pack(side="top", fill="both", expand=True, padx=12, pady=6)

        # 链接解析下载作为默认页签，缓存转换作为第二个页签
        self.link_tab = LinkDownloadFrame(
            self.notebook, self.config, lambda: save_config(self.config),
        )
        self.notebook.add(self.link_tab, text="链接下载")
        self.notebook.add(self.convert_tab, text="缓存转换")
        self.notebook.select(self.link_tab)

    def _toggle_convert_log(self):
        if self.convert_log_frame.winfo_manager():
            self.convert_log_frame.pack_forget()
            self.list_frame.pack(
                side="top", fill="both", expand=True, padx=12, pady=6,
            )
            self.convert_log_btn.config(text="显示日志")
        else:
            self.list_frame.pack_forget()
            self.convert_log_frame.pack(
                side="top", fill="both", expand=True, padx=12, pady=6,
            )
            self.convert_log_btn.config(text="返回列表")
            self.log_text.see("end")

    def _on_close(self):
        link_tab = getattr(self, "link_tab", None)
        link_active = bool(link_tab and link_tab.has_active_work())
        if self.converting or link_active:
            if not messagebox.askyesno(
                "退出 Bparse",
                "仍有任务正在进行或排队，确定要退出吗？\n"
                "正在进行的下载/转换会被中断。",
                parent=self.root,
            ):
                return
        if link_tab:
            link_tab.shutdown()
        self.root.destroy()

    def browse_cache(self):
        path = filedialog.askdirectory(title="选择B站缓存目录")
        if path:
            self.cache_path_var.set(path)
            self.config["cache_path"] = path
            save_config(self.config)

    def browse_output(self):
        path = filedialog.askdirectory(title="选择导出目录")
        if path:
            self.output_path_var.set(path)
            self.config["output_path"] = path
            save_config(self.config)

    def on_mode_changed(self):
        self.config["mode"] = self.mode_var.get()
        save_config(self.config)

    def show_help(self):
        help_text = (
            "B站缓存视频转换工具 - 使用说明\n"
            "══════════════════════════════════\n\n"
            "1. 设置目录\n"
            "  - 缓存目录：选择B站缓存视频所在的文件夹\n"
            "    手机路径：Android/data/tv.danmaku.bili/download\n"
            "    即包含若干数字命名子文件夹的目录\n"
            "  - 导出目录：转换后MP4文件的输出位置\n"
            "  - 目录设置会自动保存，下次打开无需重设\n\n"
            "2. 选择转换模式\n"
            "  - 快速复制：直接复制音视频流，速度极快，文件小\n"
            "    需要播放器支持AV1编码（VLC、PotPlayer等）\n"
            "  - 转码H.264：重新编码为H.264，兼容所有设备\n"
            "    速度较慢，文件较大，但可在任何播放器播放\n\n"
            "3. 扫描与转换\n"
            "  - 点击「扫描缓存」自动列出所有缓存视频\n"
            "  - 勾选需要转换的视频（可全选/取消全选）\n"
            "  - 点击「开始转换」开始批量转换\n"
            "  - 进度条实时显示转换进度\n\n"
            "4. 目录结构说明\n"
            "  B站缓存目录结构示例：\n"
            "  download/\n"
            "  ├─ 114115620115763/\n"
            "  │  └─ c_28725153677/\n"
            "  │     ├─ entry.json     (视频信息)\n"
            "  │     └─ 80/\n"
            "  │        ├─ video.m4s   (视频流)\n"
            "  │        └─ audio.m4s   (音频流)\n"
            "  └─ ...\n\n"
            "5. 注意事项\n"
            "  - 需要系统已安装FFmpeg（ffmpeg/ffprobe在PATH中）\n"
            "  - 转码H.264模式会尝试使用硬件加速（如有）\n"
            "  - 转换过程中请勿关闭程序\n"
        )
        messagebox.showinfo("使用说明", help_text)

    def scan_videos(self):
        cache_path = self.cache_path_var.get().strip()
        if not cache_path:
            messagebox.showwarning("提示", "请先选择缓存目录")
            return

        if not os.path.exists(cache_path):
            messagebox.showerror("错误", f"路径不存在: {cache_path}")
            return

        self.status_label.config(text="扫描中...")
        self.scan_btn.config(state="disabled")

        def do_scan():
            videos = scan_bili_cache(cache_path)
            self.log_queue.put(("scan_done", videos))

        threading.Thread(target=do_scan, daemon=True).start()

    def on_scan_done(self, videos):
        self.videos = videos
        self.scan_btn.config(state="normal")

        # 清空旧列表
        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()
        self.video_checkboxes.clear()

        if not videos:
            self.status_label.config(text="未找到视频")
            messagebox.showinfo("提示", "未在指定目录找到B站缓存视频\n\n请确认目录结构包含 entry.json 文件")
            return

        for i, video in enumerate(videos):
            var = tk.BooleanVar(value=True)
            frame = ttk.Frame(self.scrollable_frame)
            frame.pack(fill="x", padx=5, pady=1)
            cb = ttk.Checkbutton(frame, variable=var)
            cb.pack(side="left")
            seg_count = len(video['segments'])
            ttk.Label(frame, text=f"{video['title']}  [{seg_count}段]").pack(side="left", padx=5)
            self.video_checkboxes.append(var)

        self.select_all_var.set(True)
        self.status_label.config(text=f"找到 {len(videos)} 个视频")
        self.log("扫描完成，找到 {} 个视频".format(len(videos)))

    def toggle_select_all(self):
        val = self.select_all_var.get()
        for var in self.video_checkboxes:
            var.set(val)

    def log(self, msg):
        self.log_text.config(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def process_queue(self):
        try:
            while True:
                msg_type, data = self.log_queue.get_nowait()
                if msg_type == "log":
                    self.log(data)
                elif msg_type == "scan_done":
                    self.on_scan_done(data)
                elif msg_type == "progress":
                    self.progress_var.set(data)
                elif msg_type == "status":
                    self.status_label.config(text=data)
                elif msg_type == "done":
                    self.converting = False
                    self.convert_btn.config(state="normal")
                    self.progress_var.set(100)
                    self.status_label.config(text=data)
                    messagebox.showinfo("完成", data)
        except queue.Empty:
            pass
        self.root.after(100, self.process_queue)

    def start_conversion(self):
        if self.converting:
            return

        output_dir = self.output_path_var.get().strip()
        if not output_dir:
            messagebox.showwarning("提示", "请先选择导出目录")
            return

        if not self.videos:
            messagebox.showwarning("提示", "请先扫描缓存视频")
            return

        selected = [v for i, v in enumerate(self.videos) if self.video_checkboxes[i].get()]
        if not selected:
            messagebox.showwarning("提示", "请至少选择一个视频")
            return

        os.makedirs(output_dir, exist_ok=True)
        mode = self.mode_var.get()
        self.converting = True
        self.convert_btn.config(state="disabled")
        self.progress_var.set(0)

        def do_convert():
            total = len(selected)
            success = 0
            for i, video in enumerate(selected):
                self.log_queue.put(("progress", i / total * 100))
                self.log_queue.put(("status", f"转换中 {i+1}/{total}..."))
                if convert_video(video, output_dir, mode, self.log_queue, i+1, total):
                    success += 1
            self.log_queue.put(("progress", 100))
            self.log_queue.put(("done", f"转换完成: {success}/{total} 成功"))

        threading.Thread(target=do_convert, daemon=True).start()


def _self_test():
    """打包后的自检入口：校验下载模块、Tk 与内置 FFmpeg 可用。"""
    try:
        from bilibili.download import download_video  # noqa: F401
        from bilibili.media import tool_available

        for binary in (get_ffmpeg(), get_ffprobe()):
            if not tool_available(binary):
                return 1
            kwargs = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "timeout": 15,
            }
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if subprocess.run([binary, "-version"], **kwargs).returncode != 0:
                return 1

        probe = tk.Tk()
        probe.withdraw()
        app = BparseApp(probe)
        probe.update_idletasks()
        if app._header_logo is None or app._window_icon is None:
            app.link_tab.shutdown()
            probe.destroy()
            return 1
        app.link_tab.shutdown()
        probe.destroy()
        return 0
    except Exception:
        return 1


def main():
    if "--self-test" in sys.argv[1:]:
        sys.exit(_self_test())
    root = tk.Tk()
    app = BparseApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
