"""「链接下载」页签：解析 B 站链接、配置登录 Cookie、排队下载 MP4。"""

import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from bilibili.client import (
    BiliApiError,
    BiliClient,
    BiliNetworkError,
    get_video_info,
    has_login_cookie,
    load_cookie,
    normalize_cookie,
)
from bilibili.download import (
    QUALITY_CHOICES,
    DownloadCancelled,
    DownloadError,
    download_video,
)
from bilibili.media import MediaError
from bilibili.paths import (
    default_cookie_path,
    default_download_dir,
    get_ffmpeg,
    get_ffprobe,
)
from bilibili.url_parser import parse_url
import ui_theme as ui

_TASK_COLUMNS = ("title", "quality", "progress", "status")
_COOKIE_STATE_TEXT = {
    "login": "已保存登录 Cookie（含 SESSDATA）",
    "no_login": "已保存 Cookie，但未检测到 SESSDATA",
    "empty": "未配置 Cookie",
    "error": "Cookie 文件读取失败",
}


def format_duration(seconds):
    try:
        total = int(round(float(seconds or 0)))
    except (TypeError, ValueError):
        return "未知"
    if total < 0:
        total = 0
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def describe_exception(exc):
    if isinstance(exc, (BiliApiError, BiliNetworkError, DownloadError,
                        DownloadCancelled, MediaError, ValueError, OSError)):
        text = str(exc).strip()
        return text or type(exc).__name__
    return f"{type(exc).__name__}: {exc}"


def task_display_title(info, page):
    title = (info.get("title") or "未命名视频").replace("\n", " ").strip()
    pages = info.get("pages") or []
    page_no = int(page.get("page") or 1)
    if len(pages) > 1 or page_no > 1:
        extra = f"P{page_no}"
        part = (page.get("part") or "").strip()
        if part and part != title:
            extra += f" {part}"
        title = f"{title} · {extra}"
    if len(title) > 80:
        title = title[:77] + "..."
    return title


class LinkDownloadFrame(ttk.Frame):
    """链接下载页签。所有 Tk 操作都在主线程，解析/下载在后台线程。"""

    def __init__(self, parent, config, save_config_cb=None):
        super().__init__(parent, padding=(12, 10, 12, 10), style="Page.TFrame")
        self.config = config
        self.save_config_cb = save_config_cb or (lambda: None)

        self.ui_queue = queue.Queue()
        self.task_queue = queue.Queue()
        self.tasks = {}
        self.cancel_events = {}
        self._next_task_id = 1
        self.running_tid = None
        self.parse_result = None
        self.parse_pages = []
        self.page_labels = []
        self._closing = False
        self._poll_after_id = None

        self._build_ui()
        self._update_cookie_button()

        self.worker = threading.Thread(
            target=self._worker_loop, name="bparse-download", daemon=True,
        )
        self.worker.start()
        self._poll_ui_queue()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        self.columnconfigure(0, weight=1)

        # 1. 链接输入与解析
        parse_frame = ttk.LabelFrame(self, text="1. 解析视频链接", padding=(12, 10))
        parse_frame.pack(fill="x")
        parse_frame.columnconfigure(1, weight=1)

        ttk.Label(parse_frame, text="视频链接:").grid(row=0, column=0, sticky="w")
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(parse_frame, textvariable=self.url_var)
        self.url_entry.grid(row=0, column=1, sticky="ew", padx=6)
        self.url_entry.bind("<Return>", lambda _e: self.start_parse())
        self.parse_btn = ttk.Button(
            parse_frame, text="解析链接", width=9, command=self.start_parse,
            style="Primary.TButton",
        )
        self.parse_btn.grid(row=0, column=2)
        self.cookie_btn = ttk.Button(
            parse_frame, text="登录 Cookie", width=19,
            command=self.open_cookie_dialog,
        )
        self.cookie_btn.grid(row=0, column=3, padx=(6, 0))

        self.parse_status_var = tk.StringVar(
            value="粘贴 B 站视频链接、分享短链，或直接输入 BV/av 号"
        )
        self.parse_status_label = ttk.Label(
            parse_frame, textvariable=self.parse_status_var,
            style="BparseHint.TLabel", anchor="w", justify="left", wraplength=860,
        )
        self.parse_status_label.grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(6, 0),
        )

        self.info_var = tk.StringVar(value="")
        self.info_label = ttk.Label(
            parse_frame, textvariable=self.info_var, style="BparseInfo.TLabel",
            justify="left", anchor="w", wraplength=860,
        )
        self.info_label.grid(row=2, column=0, columnspan=4, sticky="w", pady=(5, 0))

        self.hint_var = tk.StringVar(value="")
        self.hint_label = ttk.Label(
            parse_frame, textvariable=self.hint_var, style="BparseHint.TLabel",
            justify="left", anchor="w", wraplength=860,
        )
        self.hint_label.grid(row=3, column=0, columnspan=4, sticky="w", pady=(3, 0))

        def resize_parse_labels(event):
            wrap = max(320, event.width - 28)
            for label in (
                self.parse_status_label, self.info_label, self.hint_label,
            ):
                label.configure(wraplength=wrap)

        parse_frame.bind("<Configure>", resize_parse_labels, add="+")

        # 2. 分P、清晰度、输出目录
        options_frame = ttk.LabelFrame(
            self, text="2. 选择分P、清晰度与保存位置", padding=(12, 10),
        )
        options_frame.pack(fill="x", pady=(8, 0))
        options_frame.columnconfigure(1, weight=1)
        options_frame.columnconfigure(4, weight=1)

        ttk.Label(options_frame, text="分P:").grid(row=0, column=0, sticky="w")
        self.page_var = tk.StringVar()
        self.page_combo = ttk.Combobox(
            options_frame, textvariable=self.page_var, state="disabled", width=36,
        )
        self.page_combo.grid(row=0, column=1, sticky="w", padx=(4, 14))

        ttk.Label(options_frame, text="清晰度:").grid(row=0, column=2, sticky="w")
        self.quality_var = tk.StringVar()
        quality_labels = [label for label, _qn in QUALITY_CHOICES]
        self.quality_combo = ttk.Combobox(
            options_frame, textvariable=self.quality_var, state="readonly",
            width=20, values=quality_labels,
        )
        self.quality_combo.grid(row=0, column=3, sticky="w", padx=(4, 0))
        try:
            wanted_qn = int(self.config.get("download_qn") or 127)
        except (TypeError, ValueError):
            wanted_qn = 127
        default_quality = next(
            (i for i, (_label, qn) in enumerate(QUALITY_CHOICES) if qn == wanted_qn),
            0,
        )
        self.quality_combo.current(default_quality)

        ttk.Label(options_frame, text="保存到:").grid(
            row=1, column=0, sticky="w", pady=(6, 0),
        )
        self.outdir_var = tk.StringVar(
            value=(self.config.get("download_dir") or default_download_dir())
        )
        self.outdir_entry = ttk.Entry(options_frame, textvariable=self.outdir_var)
        self.outdir_entry.grid(
            row=1, column=1, columnspan=3, sticky="ew", padx=(4, 6), pady=(6, 0),
        )
        self.browse_btn = ttk.Button(
            options_frame, text="浏览...", width=8, command=self._browse_output,
        )
        self.browse_btn.grid(row=1, column=4, sticky="w", pady=(6, 0))
        self.open_dir_btn = ttk.Button(
            options_frame, text="打开目录", width=10, command=self.open_output_dir,
        )
        self.open_dir_btn.grid(
            row=1, column=5, sticky="w", padx=(6, 0), pady=(6, 0),
        )

        self.add_btn = ttk.Button(
            options_frame, text="加入下载队列", width=13,
            command=self.enqueue_task, state="disabled",
            style="Primary.TButton",
        )
        self.add_btn.grid(
            row=0, column=4, columnspan=2, sticky="e", padx=(0, 0),
        )

        # 3. 下载队列
        queue_frame = ttk.LabelFrame(self, text="3. 下载队列", padding=(12, 8))
        self.queue_frame = queue_frame

        tree_holder = ttk.Frame(queue_frame)
        tree_holder.columnconfigure(0, weight=1)
        tree_holder.rowconfigure(0, weight=1)

        self.tree = ttk.Treeview(
            tree_holder, columns=_TASK_COLUMNS, show="headings", height=4,
            selectmode="browse",
        )
        headings = {
            "title": ("视频 / 分P", 420, True),
            "quality": ("清晰度", 115, False),
            "progress": ("进度", 125, False),
            "status": ("状态", 105, False),
        }
        for column, (text, width, stretch) in headings.items():
            self.tree.heading(column, text=text)
            self.tree.column(
                column, width=width, minwidth=70,
                anchor="w" if column == "title" else "center",
                stretch=stretch,
            )
        self.tree.tag_configure("success", foreground=ui.SUCCESS)
        self.tree.tag_configure("preview", foreground=ui.WARNING)
        self.tree.tag_configure("failed", foreground=ui.DANGER)
        self.tree.tag_configure("cancelled", foreground=ui.MUTED)
        yscroll = ttk.Scrollbar(
            tree_holder, orient="vertical", command=self.tree.yview,
        )
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")

        queue_buttons = ttk.Frame(queue_frame)
        queue_buttons.pack(side="bottom", fill="x", pady=(6, 0))
        self.cancel_btn = ttk.Button(
            queue_buttons, text="取消当前任务", state="disabled",
            command=self.cancel_current, style="Danger.TButton",
        )
        self.cancel_btn.pack(side="left")
        ttk.Button(
            queue_buttons, text="重试所选任务", command=self.retry_selected,
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            queue_buttons, text="清除已结束", command=self.clear_finished,
        ).pack(side="left", padx=(6, 0))
        ttk.Label(
            queue_buttons,
            text="提示：充电任务需先导入登录 Cookie；试看片段可配置 Cookie 后重试",
            style="Muted.TLabel",
        ).pack(side="right")
        tree_holder.pack(side="top", fill="both", expand=True)

        # 底部当前任务进度
        bottom = ttk.Frame(self, style="Page.TFrame")
        self.status_var = tk.StringVar(value="就绪")
        self.log_btn = ttk.Button(
            bottom, text="显示日志", width=8, command=self._toggle_log,
            style="Soft.TButton",
        )
        self.log_btn.pack(side="right", padx=(6, 0))
        ttk.Label(
            bottom, textvariable=self.status_var, width=38, anchor="e",
            style="Page.TLabel",
        ).pack(side="right", padx=(8, 0))
        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(
            bottom, variable=self.progress_var, maximum=100,
        )
        self.progress_bar.pack(side="left", fill="x", expand=True)

        # 日志
        log_frame = ttk.LabelFrame(self, text="日志", padding=(10, 6))
        self.log_frame = log_frame
        self.log_text = tk.Text(log_frame, height=5, wrap="word", state="disabled")
        ui.style_log_text(self.log_text)
        log_scroll = ttk.Scrollbar(
            log_frame, orient="vertical", command=self.log_text.yview,
        )
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        # 队列与日志共用主区域，通过底部按钮切换，避免小窗口下互相挤压。
        bottom.pack(side="bottom", fill="x", pady=(7, 0))
        queue_frame.pack(side="top", fill="both", expand=True, pady=(8, 0))

    def _toggle_log(self):
        if self.log_frame.winfo_manager():
            self.log_frame.pack_forget()
            self.queue_frame.pack(side="top", fill="both", expand=True, pady=(8, 0))
            self.log_btn.config(text="显示日志")
        else:
            self.queue_frame.pack_forget()
            self.log_frame.pack(
                side="top", fill="both", expand=True, pady=(8, 0),
            )
            self.log_btn.config(text="返回队列")
            self.log_text.see("end")

    # -------------------------------------------------------------- cookie
    def _cookie_path(self):
        configured = (self.config.get("cookie_file") or "").strip()
        return configured or default_cookie_path()

    def _cookie_state(self):
        path = self._cookie_path()
        if not os.path.isfile(path):
            return "empty", path
        try:
            raw = load_cookie(path)
        except OSError:
            return "error", path
        if raw and has_login_cookie(raw):
            return "login", path
        if raw:
            return "no_login", path
        return "empty", path

    def _update_cookie_button(self):
        state, _path = self._cookie_state()
        labels = {
            "login": "登录 Cookie（已配置）",
            "no_login": "Cookie（未检测到登录）",
            "empty": "登录 Cookie（未配置）",
            "error": "登录 Cookie（读取失败）",
        }
        self.cookie_btn.config(text=labels[state])

    def _make_client(self):
        path = self._cookie_path()
        cookie = load_cookie(path) if os.path.isfile(path) else ""
        return BiliClient(cookie=cookie)

    def _compose_parse_hint(self, info, logged_in, note=""):
        if info.get("is_upower_exclusive"):
            if logged_in:
                hint = (
                    "充电专属视频：将使用已配置的账号 Cookie 尝试获取完整内容；"
                    "仅当该账号已为 UP 主充电时才能下载完整版，否则会提示仅获取到试看片段。"
                )
            else:
                hint = (
                    "充电专属视频：当前没有登录 Cookie，只能获取官方试看片段。"
                    "请点击右上角「登录 Cookie」导入已充电账号的 Cookie 后再下载。"
                )
        elif not logged_in:
            hint = "免登录最高支持 720P；如需 1080P 及以上清晰度，请导入已登录账号的 Cookie。"
        else:
            hint = "清晰度以该账号实际可用权益为准；1080P 及以上需要登录账号。"
        if note:
            hint += "\n" + note
        return hint

    def _refresh_parse_cookie_state(self, logged_in, cookie_loaded, status_text):
        """Cookie 保存/清除后同步已解析视频的提示，无需重新请求。"""
        payload = self.parse_result
        if not payload:
            return
        payload["logged_in"] = bool(logged_in)
        payload["cookie_loaded"] = bool(cookie_loaded)
        self.parse_status_var.set(f"解析成功 · {status_text}")
        self.hint_var.set(self._compose_parse_hint(
            payload.get("info") or {}, bool(logged_in), payload.get("note") or "",
        ))

    def open_cookie_dialog(self):
        path = self._cookie_path()
        state, _path = self._cookie_state()
        existing = ""
        load_error = ""
        if os.path.isfile(path):
            try:
                existing = load_cookie(path)
            except OSError as exc:
                load_error = str(exc)
        if load_error:
            state_text = f"Cookie 文件读取失败: {load_error}"
        elif not existing or state == "empty":
            state_text = "未配置 Cookie"
        else:
            state_text = (
                _COOKIE_STATE_TEXT.get(state, state)
                + "；点击「保存并校验」时会重新校验有效性"
            )

        top = self.winfo_toplevel()
        dialog = tk.Toplevel(self)
        dialog.title("登录 Cookie 设置")
        dialog.transient(top)
        dialog.configure(bg=ui.SURFACE)
        dialog_w, dialog_h = 800, 540
        top.update_idletasks()
        parent_x = top.winfo_rootx()
        parent_y = top.winfo_rooty()
        parent_w = max(top.winfo_width(), dialog_w)
        parent_h = max(top.winfo_height(), dialog_h)
        pos_x = parent_x + (parent_w - dialog_w) // 2
        pos_y = parent_y + (parent_h - dialog_h) // 2
        pos_x = max(0, min(pos_x, max(0, top.winfo_screenwidth() - dialog_w)))
        pos_y = max(0, min(pos_y, max(0, top.winfo_screenheight() - dialog_h)))
        dialog.geometry(f"{dialog_w}x{dialog_h}+{pos_x}+{pos_y}")
        dialog.minsize(660, 480)
        dialog.grab_set()

        body = ttk.Frame(dialog, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(3, weight=1)

        ttk.Label(
            body,
            text=(
                "从已登录的 B 站账号复制 Cookie（需包含 SESSDATA），粘贴或修改后点击「保存并校验」。\n"
                "程序会调用 B 站接口确认 Cookie 是否有效，校验通过后才会保存；无效或过期会提示且不保存。\n"
                "Cookie 仅保存在本机，用于请求你的账号本来就能观看的视频；"
                "充电专属内容需要该账号已为对应 UP 主充电。\n"
                "本工具不会绕过充电/付费权益，未充电时只能获取官方下发的试看片段。"
            ),
            justify="left", wraplength=750,
        ).grid(row=0, column=0, sticky="w")

        ttk.Label(
            body,
            text=(
                f"当前保存位置: {path}\n当前状态: {state_text}\n"
                "已保存的 Cookie 会回显在下方，可直接修改；Cookie 相当于登录凭证，"
                "请勿在公用电脑或录屏时暴露。"
            ),
            justify="left", wraplength=750,
        ).grid(row=1, column=0, sticky="w", pady=(8, 6))

        ttk.Label(
            body,
            text="Cookie 内容（支持浏览器请求头格式、多行 name=value 或 cookie.txt）：",
        ).grid(row=2, column=0, sticky="w")

        text_holder = ttk.Frame(body)
        text_holder.grid(row=3, column=0, sticky="nsew", pady=(4, 6))
        text_holder.columnconfigure(0, weight=1)
        text_holder.rowconfigure(0, weight=1)
        cookie_text = tk.Text(text_holder, height=9, wrap="char", undo=True)
        ui.style_cookie_text(cookie_text)
        text_scroll = ttk.Scrollbar(
            text_holder, orient="vertical", command=cookie_text.yview,
        )
        cookie_text.configure(yscrollcommand=text_scroll.set)
        cookie_text.grid(row=0, column=0, sticky="nsew")
        text_scroll.grid(row=0, column=1, sticky="ns")
        if existing:
            cookie_text.insert("1.0", existing)

        dialog_var = tk.StringVar(
            value="点击「保存并校验」后，程序会调用 B 站接口确认 Cookie 是否有效，通过后才会保存。"
        )
        ttk.Label(
            body, textvariable=dialog_var, style="BparseHint.TLabel",
            justify="left", wraplength=750,
        ).grid(row=4, column=0, sticky="w", pady=(0, 6))

        buttons = ttk.Frame(body)
        buttons.grid(row=5, column=0, sticky="ew")

        def set_busy(busy, message=""):
            state = "disabled" if busy else "normal"
            save_btn.config(
                state=state, text="校验中..." if busy else "保存并校验",
            )
            import_btn.config(state=state)
            clear_btn.config(state=state)
            cookie_text.config(state="disabled" if busy else "normal")
            if message:
                dialog_var.set(message)

        def import_file():
            filename = filedialog.askopenfilename(
                parent=dialog, title="选择 Cookie 文本文件",
                filetypes=[("Cookie 文本", "*.txt"), ("所有文件", "*.*")],
            )
            if not filename:
                return
            try:
                raw = load_cookie(filename)
            except OSError as exc:
                messagebox.showerror("读取失败", str(exc), parent=dialog)
                return
            if not raw:
                messagebox.showwarning("提示", "文件里没有识别到 Cookie。", parent=dialog)
                return
            cookie_text.delete("1.0", "end")
            cookie_text.insert("1.0", raw)
            dialog_var.set("已从文件读取 Cookie 内容，请点击「保存并校验」。")

        def save_cookie():
            raw = normalize_cookie(cookie_text.get("1.0", "end"))
            if not raw:
                messagebox.showwarning(
                    "提示", "请先粘贴 Cookie，或点击「从文件导入」。", parent=dialog,
                )
                return
            if not has_login_cookie(raw):
                dialog_var.set("校验失败：未检测到 SESSDATA，Cookie 未保存。")
                messagebox.showwarning(
                    "Cookie 无效",
                    "Cookie 中未检测到 SESSDATA，不是有效的登录 Cookie，未保存。\n"
                    "请重新登录网页 B 站后复制完整 Cookie。",
                    parent=dialog,
                )
                return

            result_queue = queue.Queue()
            poll_after_id = [None]
            set_busy(True, "正在向 B 站校验 Cookie 是否有效，请稍候...")

            def validate():
                try:
                    client = BiliClient(cookie=raw)
                    result_queue.put(("ok", client.check_login()))
                except BiliApiError as exc:
                    result_queue.put(("api_error", str(exc)))
                except BiliNetworkError as exc:
                    result_queue.put(("network_error", str(exc)))
                except Exception as exc:  # noqa: BLE001 - 线程边界
                    result_queue.put(("error", describe_exception(exc)))

            threading.Thread(
                target=validate, name="bparse-cookie-check", daemon=True,
            ).start()

            def finish_with_failure(title, message, status):
                set_busy(False, status)
                messagebox.showwarning(title, message, parent=dialog)

            def handle_result(kind, payload):
                if kind == "network_error":
                    finish_with_failure(
                        "无法校验 Cookie",
                        f"无法连接 B 站校验 Cookie：{payload}\n"
                        "请检查网络后重试，Cookie 未保存。",
                        "网络异常，无法校验 Cookie，未保存。",
                    )
                    return
                if kind in ("api_error", "error"):
                    finish_with_failure(
                        "校验失败",
                        f"B 站校验失败：{payload}\nCookie 未保存，请稍后重试。",
                        "校验失败：B 站接口返回异常，未保存。",
                    )
                    return

                result = payload if isinstance(payload, dict) else {}
                if not result.get("is_login"):
                    finish_with_failure(
                        "Cookie 无效",
                        "B 站校验结果：该 Cookie 当前不是有效登录状态"
                        "（可能已过期、已退出登录或复制不完整），未保存。\n"
                        "请重新登录网页 B 站后再复制 Cookie。",
                        "校验失败：Cookie 无效或已过期，未保存。",
                    )
                    return

                file_path = self._cookie_path()
                try:
                    parent_dir = os.path.dirname(os.path.abspath(file_path))
                    os.makedirs(parent_dir, exist_ok=True)
                    with open(file_path, "w", encoding="utf-8", newline="\n") as f:
                        f.write(raw + "\n")
                except OSError as exc:
                    set_busy(False, f"校验通过，但保存文件失败：{exc}")
                    messagebox.showerror("保存失败", str(exc), parent=dialog)
                    return

                self.config["cookie_file"] = os.path.abspath(file_path)
                self.save_config_cb()
                self._update_cookie_button()
                self._refresh_parse_cookie_state(True, True, "登录 Cookie 已校验")
                uname = result.get("uname") or ""
                mid = result.get("mid") or 0
                account = uname or (f"UID {mid}" if mid else "已登录账号")
                self._log(
                    f"Cookie 校验通过，已保存登录 Cookie（账号: {account}）: {file_path}"
                )
                messagebox.showinfo(
                    "Cookie 有效",
                    f"Cookie 校验通过，当前登录账号：{account}。\n"
                    "已保存到本机，后续解析和下载会自动使用它。",
                    parent=dialog,
                )
                dialog.destroy()

            def poll_validation():
                poll_after_id[0] = None
                try:
                    if not dialog.winfo_exists():
                        return
                    try:
                        kind, payload = result_queue.get_nowait()
                    except queue.Empty:
                        poll_after_id[0] = dialog.after(100, poll_validation)
                        return
                    handle_result(kind, payload)
                except tk.TclError:
                    return

            def cancel_validation_poll(event=None):
                if event is not None and event.widget is not dialog:
                    return
                if poll_after_id[0] is not None:
                    try:
                        dialog.after_cancel(poll_after_id[0])
                    except tk.TclError:
                        pass
                    poll_after_id[0] = None

            dialog.bind("<Destroy>", cancel_validation_poll, add="+")
            poll_after_id[0] = dialog.after(100, poll_validation)

        def clear_cookie():
            if not messagebox.askyesno(
                "清除 Cookie",
                "确定清除本机保存的 Cookie 吗？\n清除后充电专属视频只能获取试看片段。",
                parent=dialog,
            ):
                return
            file_path = self._cookie_path()
            try:
                if os.path.isfile(file_path):
                    os.remove(file_path)
            except OSError as exc:
                messagebox.showerror("清除失败", str(exc), parent=dialog)
                return
            self._update_cookie_button()
            self._refresh_parse_cookie_state(False, False, "免登录")
            self._log("已清除本机保存的 Cookie")
            dialog.destroy()

        import_btn = ttk.Button(
            buttons, text="从文件导入...", command=import_file,
        )
        import_btn.pack(side="left")
        clear_btn = ttk.Button(
            buttons, text="清除已保存 Cookie", command=clear_cookie,
        )
        clear_btn.pack(side="left", padx=(6, 0))
        ttk.Button(buttons, text="取消", command=dialog.destroy).pack(side="right")
        save_btn = ttk.Button(
            buttons, text="保存并校验", command=save_cookie,
            style="Primary.TButton",
        )
        save_btn.pack(
            side="right", padx=(0, 6),
        )
        cookie_text.mark_set("insert", "1.0")
        cookie_text.focus_set()

    # --------------------------------------------------------------- parse
    def start_parse(self):
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning(
                "提示", "请输入 B 站视频链接或 BV/av 号。", parent=self,
            )
            return
        self.parse_btn.config(state="disabled")
        self.add_btn.config(state="disabled")
        self.parse_result = None
        self.parse_pages = []
        self.page_labels = []
        self.page_combo.config(values=[], state="disabled")
        self.page_var.set("")
        self.parse_status_var.set("正在解析链接，请稍候…")
        self.info_var.set("")
        self.hint_var.set("")
        cookie_path = self._cookie_path()

        def work():
            try:
                parsed = parse_url(url)
                client = BiliClient(
                    cookie=load_cookie(cookie_path) if os.path.isfile(cookie_path) else ""
                )
                info = get_video_info(
                    client, bvid=parsed.get("bvid"), avid=parsed.get("avid"),
                )
                pages = info["pages"]
                wanted = int(parsed.get("page") or 1)
                selected_index = next(
                    (i for i, p in enumerate(pages) if int(p.get("page") or 0) == wanted),
                    0,
                )
                note = ""
                if int(pages[selected_index].get("page") or 0) != wanted:
                    note = (
                        f"链接中的 P{wanted} 不存在，已选择 "
                        f"P{pages[selected_index].get('page')}"
                    )
                self.ui_queue.put(("parse_ok", {
                    "url": url,
                    "info": info,
                    "selected_index": selected_index,
                    "note": note,
                    "logged_in": bool(client.is_logged_in),
                    "cookie_loaded": bool(client.cookie),
                }))
            except Exception as exc:  # noqa: BLE001 - 线程边界，统一转成界面提示
                self.ui_queue.put(("parse_error", describe_exception(exc)))

        threading.Thread(
            target=work, name="bparse-parse", daemon=True,
        ).start()

    def _handle_parse_ok(self, payload):
        self.parse_btn.config(state="normal")
        self.parse_result = payload
        info = payload["info"]
        self.parse_pages = info["pages"]
        logged_in = payload["logged_in"]
        cookie_loaded = payload["cookie_loaded"]

        if logged_in:
            cookie_text = "登录 Cookie 已加载"
        elif cookie_loaded:
            cookie_text = "已加载 Cookie（未检测到登录态）"
        else:
            cookie_text = "免登录"
        self.parse_status_var.set(f"解析成功 · {cookie_text}")

        title = (info.get("title") or "未命名视频").replace("\n", " ").strip()
        exclusive = bool(info.get("is_upower_exclusive"))
        self.info_var.set(
            f"{title}\n"
            f"UP主: {info.get('owner') or '未知'}    时长: {format_duration(info.get('duration'))}"
            f"    共 {len(self.parse_pages)} P"
            + ("    类型: 充电专属" if exclusive else "")
        )

        self.hint_var.set(self._compose_parse_hint(
            info, logged_in, payload.get("note") or "",
        ))

        self.page_labels = []
        for page in self.parse_pages:
            part = (page.get("part") or "").strip() or "正片"
            self.page_labels.append(
                f"P{page.get('page')} · {part} ({format_duration(page.get('duration'))})"
            )
        self.page_combo.config(values=self.page_labels, state="readonly")
        self.page_combo.current(int(payload.get("selected_index") or 0))
        self.add_btn.config(state="normal")

        self._log(f"解析成功: {title}（{info.get('bvid')}，共 {len(self.parse_pages)} P）")
        if exclusive:
            self._log("检测到充电专属视频；不会绕过付费/充电权益。")
        if payload.get("note"):
            self._log(payload["note"])

    def _handle_parse_error(self, error):
        self.parse_btn.config(state="normal")
        self.add_btn.config(state="disabled")
        self.parse_result = None
        self.parse_pages = []
        self.page_labels = []
        self.page_combo.config(values=[], state="disabled")
        self.page_var.set("")
        self.parse_status_var.set("解析失败")
        self.info_var.set("")
        self.hint_var.set(error)
        self._log("解析失败: " + error)
        messagebox.showerror("解析失败", error, parent=self)

    # ------------------------------------------------------------- browsing
    def _browse_output(self):
        current = self.outdir_var.get().strip() or default_download_dir()
        initial = current if os.path.isdir(current) else os.path.expanduser("~")
        path = filedialog.askdirectory(
            parent=self, title="选择下载保存目录", initialdir=initial,
        )
        if path:
            path = os.path.abspath(path)
            self.outdir_var.set(path)
            self.config["download_dir"] = path
            self.save_config_cb()

    def open_output_dir(self):
        path = self.outdir_var.get().strip()
        if not path:
            messagebox.showwarning("提示", "请先设置保存目录。", parent=self)
            return
        try:
            os.makedirs(path, exist_ok=True)
            if os.name == "nt":
                os.startfile(path)  # noqa: S606 - 打开用户指定的本地目录
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("无法打开目录", str(exc), parent=self)

    # ---------------------------------------------------------------- queue
    def enqueue_task(self):
        result = self.parse_result
        if not result:
            messagebox.showwarning("提示", "请先解析视频链接。", parent=self)
            return
        out_dir = self.outdir_var.get().strip()
        if not out_dir:
            messagebox.showwarning("提示", "请先选择保存目录。", parent=self)
            return
        try:
            out_dir = os.path.abspath(out_dir)
            os.makedirs(out_dir, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("无法创建目录", str(exc), parent=self)
            return

        page_index = self.page_combo.current()
        if page_index < 0 or page_index >= len(self.parse_pages):
            messagebox.showwarning("提示", "请选择要下载的分P。", parent=self)
            return
        page = self.parse_pages[page_index]

        quality_index = self.quality_combo.current()
        if quality_index < 0 or quality_index >= len(QUALITY_CHOICES):
            quality_index = 0
        requested_label, qn = QUALITY_CHOICES[quality_index]

        info = result["info"]
        tid = self._next_task_id
        self._next_task_id += 1
        display = task_display_title(info, page)
        task = {
            "id": tid,
            "info": info,
            "page": page,
            "qn": qn,
            "requested_label": requested_label,
            "out_dir": out_dir,
            "display_title": display,
            "status": "waiting",
            "result": None,
        }
        self.tasks[tid] = task
        self.tree.insert(
            "", "end", iid=str(tid),
            values=(display, requested_label, "0%", "排队中"),
        )
        self.task_queue.put(task)

        self.config["download_dir"] = out_dir
        self.config["download_qn"] = qn
        self.save_config_cb()
        self._log(f"已加入下载队列: {display}（请求清晰度: {requested_label}）")

    def _worker_loop(self):
        while True:
            task = self.task_queue.get()
            try:
                if task is None:
                    return
                if self._closing:
                    continue
                tid = task["id"]
                cancel_event = threading.Event()
                self.cancel_events[tid] = cancel_event
                self.ui_queue.put(("task_started", tid))
                try:
                    def progress(event, tid=tid):
                        self.ui_queue.put(("task_progress", tid, event))

                    def log(message, task=task):
                        self.ui_queue.put(
                            ("log", f"[{task['display_title']}] {message}")
                        )

                    # 下载执行时重新读取 Cookie，允许用户为排队/试看任务更新登录态。
                    client = self._make_client()
                    result = download_video(
                        client, task["info"], task["page"], task["qn"], task["out_dir"],
                        progress_cb=progress, log_cb=log,
                        cancel_event=cancel_event,
                        ffmpeg_bin=get_ffmpeg(), ffprobe_bin=get_ffprobe(),
                    )
                except DownloadCancelled:
                    self.ui_queue.put((
                        "task_done", tid,
                        {"status": "cancelled", "warning": "已取消"},
                    ))
                except Exception as exc:  # noqa: BLE001 - 线程边界
                    self.ui_queue.put((
                        "task_done", tid,
                        {"status": "failed", "warning": describe_exception(exc)},
                    ))
                else:
                    status = "preview" if result.get("is_preview") else "success"
                    self.ui_queue.put((
                        "task_done", tid,
                        {
                            "status": status,
                            "result": result,
                            "warning": result.get("warning") or "",
                        },
                    ))
                finally:
                    self.cancel_events.pop(tid, None)
            finally:
                self.task_queue.task_done()

    # ------------------------------------------------------------ task UI
    def _set_task_row(self, tid, quality=None, progress=None, status=None, tags=None):
        iid = str(tid)
        if not self.tree.exists(iid):
            return
        values = list(self.tree.item(iid, "values"))
        while len(values) < len(_TASK_COLUMNS):
            values.append("")
        if quality is not None:
            values[1] = quality
        if progress is not None:
            values[2] = progress
        if status is not None:
            values[3] = status
        if tags is None:
            self.tree.item(iid, values=values)
        else:
            self.tree.item(iid, values=values, tags=tags)

    def _handle_task_started(self, tid):
        self.running_tid = tid
        task = self.tasks.get(tid)
        if task:
            task["status"] = "running"
        self.cancel_btn.config(state="normal")
        self.progress_var.set(0)
        self._set_task_row(tid, progress="准备中...", status="下载中")
        if task:
            self.status_var.set(f"下载中: {task['display_title'][:30]}")

    def _handle_task_progress(self, tid, event):
        task = self.tasks.get(tid)
        if not task:
            return
        phase = event.get("phase") or "下载"
        percent = float(event.get("percent") or 0)
        total = int(event.get("total") or 0)
        done = int(event.get("done") or 0)
        if total > 0:
            progress_text = f"{percent:.0f}% · {phase}"
            status_text = f"{task['display_title'][:28]} · {phase} {percent:.0f}%"
        else:
            progress_text = f"{done / 1048576:.1f}MB · {phase}"
            status_text = f"{task['display_title'][:28]} · {phase}"
        self._set_task_row(tid, progress=progress_text, status="下载中")
        self.progress_var.set(percent if total > 0 else 0)
        self.status_var.set(status_text)

    def _handle_task_done(self, tid, outcome):
        task = self.tasks.get(tid)
        if task:
            task["status"] = outcome.get("status") or "failed"
            task["result"] = outcome.get("result")
        if self.running_tid == tid:
            self.running_tid = None
            self.cancel_btn.config(state="disabled")

        status = outcome.get("status")
        result = outcome.get("result") or {}
        warning = outcome.get("warning") or ""
        if status == "success":
            self.progress_var.set(100)
            self._set_task_row(
                tid, quality=result.get("quality_label"),
                progress="100%", status="已完成", tags=("success",),
            )
            self._log(
                f"下载完成: {result.get('path')}（{result.get('size', 0) / 1048576:.1f} MB，"
                f"清晰度 {result.get('quality_label')}，通道 {result.get('channel')}）"
            )
            self.status_var.set("下载完成")
        elif status == "preview":
            self.progress_var.set(100)
            self._set_task_row(
                tid, quality=result.get("quality_label"),
                progress="试看片段", status="仅试看片段", tags=("preview",),
            )
            self._log(f"仅获取到试看片段: {result.get('path')} — {warning}")
            self.status_var.set("仅获取到试看片段")
            messagebox.showwarning(
                "仅获取到试看片段",
                f"{warning}\n\n已保存文件：\n{result.get('path')}\n\n"
                "配置有充电权益的账号 Cookie 后，可在队列中选中该任务并点击「重试所选任务」。",
                parent=self,
            )
        elif status == "cancelled":
            self.progress_var.set(0)
            self._set_task_row(
                tid, progress="已取消", status="已取消", tags=("cancelled",),
            )
            self._log(f"任务已取消: {task.get('display_title') if task else tid}")
            self.status_var.set("已取消")
        else:
            self.progress_var.set(0)
            self._set_task_row(
                tid, progress="失败", status="失败", tags=("failed",),
            )
            self._log("下载失败: " + warning)
            self.status_var.set("下载失败")
            messagebox.showerror("下载失败", warning, parent=self)

        if self.running_tid is None:
            waiting = sum(
                1 for item in self.tasks.values() if item.get("status") == "waiting"
            )
            if waiting and status in ("success", "preview", "cancelled", "failed"):
                self.status_var.set(f"还有 {waiting} 个任务等待下载")

    def cancel_current(self):
        if self.running_tid is None:
            return
        tid = self.running_tid
        event = self.cancel_events.get(tid)
        if event is not None:
            event.set()
            self.cancel_btn.config(state="disabled")
            self._set_task_row(tid, progress="取消中...", status="正在取消")
            self._log("正在取消当前任务...")

    def retry_selected(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("提示", "请先在下载队列中选择一个任务。", parent=self)
            return
        tid = int(selection[0])
        task = self.tasks.get(tid)
        if not task:
            return
        if task.get("status") not in ("failed", "cancelled", "preview"):
            messagebox.showinfo(
                "提示", "只能重试失败、已取消或仅试看片段的任务。", parent=self,
            )
            return
        task["status"] = "waiting"
        task["result"] = None
        self._set_task_row(
            tid, quality=task.get("requested_label"),
            progress="0%", status="排队中", tags=(),
        )
        self._log(f"重新加入下载队列: {task['display_title']}")
        self.task_queue.put(task)

    def clear_finished(self):
        finished = {"success", "preview", "cancelled", "failed"}
        removed = 0
        for tid, task in list(self.tasks.items()):
            if task.get("status") in finished:
                iid = str(tid)
                if self.tree.exists(iid):
                    self.tree.delete(iid)
                self.tasks.pop(tid, None)
                removed += 1
        if removed:
            self._log(f"已清除 {removed} 个已结束任务。")
        else:
            messagebox.showinfo("提示", "没有可清除的已结束任务。", parent=self)

    # ------------------------------------------------------------- shutdown
    def has_active_work(self):
        if self.running_tid is not None:
            return True
        return any(task.get("status") == "waiting" for task in self.tasks.values())

    def shutdown(self, timeout=2.5):
        if self._closing:
            return
        self._closing = True
        if self._poll_after_id is not None:
            try:
                self.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None
        for event in list(self.cancel_events.values()):
            event.set()
        try:
            self.task_queue.put_nowait(None)
        except Exception:
            pass
        try:
            self.worker.join(timeout=timeout)
        except RuntimeError:
            pass

    # ------------------------------------------------------------- log/poll
    def _log(self, message):
        timestamp = time.strftime("%H:%M:%S")
        self.log_text.config(state="normal")
        self.log_text.insert("end", f"[{timestamp}] {message}\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def _poll_ui_queue(self):
        self._poll_after_id = None
        if self._closing:
            return
        try:
            while True:
                message = self.ui_queue.get_nowait()
                kind = message[0]
                if kind == "parse_ok":
                    self._handle_parse_ok(message[1])
                elif kind == "parse_error":
                    self._handle_parse_error(message[1])
                elif kind == "task_started":
                    self._handle_task_started(message[1])
                elif kind == "task_progress":
                    self._handle_task_progress(message[1], message[2])
                elif kind == "task_done":
                    self._handle_task_done(message[1], message[2])
                elif kind == "log":
                    self._log(message[1])
        except queue.Empty:
            pass
        if not self._closing:
            self._poll_after_id = self.after(100, self._poll_ui_queue)
