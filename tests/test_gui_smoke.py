import os
import shutil
import time
import tkinter as tk
import unittest
import uuid
from tkinter import ttk
from unittest import mock

import link_download_gui
import ui_theme
from bparse_gui import BparseApp
from bilibili.client import BiliNetworkError
from bilibili.paths import resource_file


def _walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from _walk(child)


def _find_button(widget, text):
    for child in _walk(widget):
        if isinstance(child, ttk.Button) and child.cget("text") == text:
            return child
    raise AssertionError(f"button not found: {text}")


class _FakeLoginClient:
    def __init__(self, cookie="", auto_buvid=True):
        self.cookie = cookie

    def check_login(self):
        if "SESSDATA=valid" in self.cookie:
            return {"is_login": True, "uname": "测试账号", "mid": 123}
        return {"is_login": False, "uname": "", "mid": 0}


class _NetworkErrorClient:
    def __init__(self, cookie="", auto_buvid=True):
        raise BiliNetworkError("连接超时")


class GuiSmokeTests(unittest.TestCase):
    def test_main_window_has_both_tabs(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"当前环境无法创建 Tk 窗口: {exc}")
        root.withdraw()
        app = None
        try:
            app = BparseApp(root)
            root.update_idletasks()
            tabs = [app.notebook.tab(tab, "text").strip()
                    for tab in app.notebook.tabs()]
            self.assertEqual(tabs, ["链接下载", "缓存转换"])
            selected = app.notebook.tab(app.notebook.select(), "text").strip()
            self.assertEqual(selected, "链接下载")
            self.assertIsNotNone(app.link_tab)
            self.assertIn("Cookie", app.link_tab.cookie_btn.cget("text"))
            self.assertEqual(app.link_tab.tree.cget("columns")[0], "title")
            self.assertIsNotNone(app._window_icon)
            self.assertEqual(
                app.link_tab.queue_frame.winfo_manager(), "pack",
            )
            self.assertEqual(
                app.link_tab.log_frame.winfo_manager(), "",
            )
            app.link_tab._toggle_log()
            root.update_idletasks()
            self.assertEqual(
                app.link_tab.log_frame.winfo_manager(), "pack",
            )
            self.assertEqual(
                app.link_tab.queue_frame.winfo_manager(), "",
            )
            self.assertEqual(
                str(app.link_tab.log_btn.cget("text")), "返回队列",
            )
            app.link_tab._toggle_log()
            root.update_idletasks()
            self.assertEqual(
                app.link_tab.queue_frame.winfo_manager(), "pack",
            )
            app._toggle_convert_log()
            root.update_idletasks()
            self.assertEqual(
                app.convert_log_frame.winfo_manager(), "pack",
            )
            self.assertEqual(app.list_frame.winfo_manager(), "")
            app._toggle_convert_log()
            root.update_idletasks()
            self.assertEqual(app.list_frame.winfo_manager(), "pack")
        finally:
            if app is not None:
                app.link_tab.shutdown()
            root.destroy()

    def test_brand_assets_exist(self):
        for name in ("bparse.ico", "bparse-48.png", "bparse-128.png",
                     "bparse-256.png"):
            self.assertTrue(
                os.path.isfile(resource_file("assets", name)),
                f"缺少资源文件: {name}",
            )


class CookieDialogTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"当前环境无法创建 Tk 窗口: {exc}")
        ui_theme.apply_theme(self.root)
        self.root.withdraw()
        base = os.path.join(os.path.dirname(__file__), "_runtime")
        os.makedirs(base, exist_ok=True)
        self.tmp = os.path.join(base, "cookie_" + uuid.uuid4().hex[:10])
        os.makedirs(self.tmp)
        self.cookie_path = os.path.join(self.tmp, "cookie.txt")
        self.config = {
            "cookie_file": self.cookie_path,
            "download_qn": 127,
            "download_dir": self.tmp,
        }
        self.saved = 0
        self.alerts = []
        self.patches = [
            mock.patch.object(
                link_download_gui.messagebox, "showwarning",
                side_effect=lambda title, message, **_k: self.alerts.append(
                    ("warning", title, message)
                ),
            ),
            mock.patch.object(
                link_download_gui.messagebox, "showinfo",
                side_effect=lambda title, message, **_k: self.alerts.append(
                    ("info", title, message)
                ),
            ),
            mock.patch.object(
                link_download_gui.messagebox, "showerror",
                side_effect=lambda title, message, **_k: self.alerts.append(
                    ("error", title, message)
                ),
            ),
            mock.patch.object(link_download_gui, "BiliClient", _FakeLoginClient),
        ]
        for patch in self.patches:
            patch.start()
        self.frame = link_download_gui.LinkDownloadFrame(
            self.root, self.config, self._on_saved,
        )
        self.frame.pack()

    def tearDown(self):
        if getattr(self, "frame", None) is not None:
            self.frame.shutdown()
        for patch in getattr(self, "patches", []):
            patch.stop()
        if getattr(self, "root", None) is not None:
            try:
                self.root.destroy()
            except tk.TclError:
                pass
        if getattr(self, "tmp", None):
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _on_saved(self):
        self.saved += 1

    def _open_dialog(self):
        self.frame.open_cookie_dialog()
        self.root.update()
        dialogs = [
            child for child in _walk(self.root)
            if isinstance(child, tk.Toplevel)
        ]
        self.assertTrue(dialogs, "Cookie 对话框未打开")
        return dialogs[-1]

    def _dialog_text(self, dialog):
        return next(
            child for child in _walk(dialog) if isinstance(child, tk.Text)
        )

    def _pump_until(self, predicate, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.root.update()
            if predicate():
                return True
            time.sleep(0.02)
        self.root.update()
        return bool(predicate())

    def test_valid_cookie_is_checked_saved_and_echoed(self):
        dialog = self._open_dialog()
        text = self._dialog_text(dialog)
        self.assertEqual(text.get("1.0", "end-1c").strip(), "")
        text.insert(
            "1.0", "Cookie: SESSDATA=valid; bili_jct=xyz; DedeUserID=42\n",
        )
        _find_button(dialog, "保存并校验").invoke()
        self.assertTrue(
            self._pump_until(lambda: os.path.isfile(self.cookie_path)),
            "有效 Cookie 未保存",
        )
        self.assertTrue(self._pump_until(lambda: not dialog.winfo_exists()))
        with open(self.cookie_path, "r", encoding="utf-8") as f:
            self.assertEqual(
                f.read().strip(),
                "SESSDATA=valid; bili_jct=xyz; DedeUserID=42",
            )
        self.assertEqual(self.saved, 1)
        self.assertIn("已配置", self.frame.cookie_btn.cget("text"))
        info_alerts = [
            message for kind, title, message in self.alerts
            if kind == "info" and title == "Cookie 有效"
        ]
        self.assertTrue(info_alerts)
        self.assertIn("测试账号", info_alerts[0])

        # 再次打开时应回显已保存的 Cookie，并且可直接编辑后重新校验。
        reopened = self._open_dialog()
        self.assertEqual(
            self._dialog_text(reopened).get("1.0", "end-1c").strip(),
            "SESSDATA=valid; bili_jct=xyz; DedeUserID=42",
        )
        _find_button(reopened, "取消").invoke()

    def test_invalid_cookie_is_rejected_with_prompt(self):
        dialog = self._open_dialog()
        self._dialog_text(dialog).insert("1.0", "SESSDATA=invalid; bili_jct=x")
        _find_button(dialog, "保存并校验").invoke()
        self.assertTrue(self._pump_until(
            lambda: any(title == "Cookie 无效" for _kind, title, _msg in self.alerts)
        ))
        self.assertFalse(os.path.exists(self.cookie_path))
        self.assertEqual(self.saved, 0)
        self.assertTrue(dialog.winfo_exists())
        save_button = _find_button(dialog, "保存并校验")
        self.assertEqual(str(save_button.cget("state")), "normal")
        self.assertTrue(any(
            kind == "warning" and title == "Cookie 无效" and "未保存" in message
            for kind, title, message in self.alerts
        ))
        _find_button(dialog, "取消").invoke()

    def test_cookie_without_sessdata_is_rejected_locally(self):
        dialog = self._open_dialog()
        self._dialog_text(dialog).insert("1.0", "buvid3=only-a-visitor-cookie")
        _find_button(dialog, "保存并校验").invoke()
        self.root.update()
        self.assertFalse(os.path.exists(self.cookie_path))
        self.assertFalse(any(title == "Cookie 有效" for _k, title, _m in self.alerts))
        self.assertTrue(any(
            kind == "warning" and title == "Cookie 无效"
            and "SESSDATA" in message
            for kind, title, message in self.alerts
        ))
        self.assertTrue(dialog.winfo_exists())
        _find_button(dialog, "取消").invoke()

    def test_network_failure_does_not_save_unverified_cookie(self):
        with mock.patch.object(
            link_download_gui, "BiliClient", _NetworkErrorClient,
        ):
            dialog = self._open_dialog()
            self._dialog_text(dialog).insert("1.0", "SESSDATA=valid")
            _find_button(dialog, "保存并校验").invoke()
            self.assertTrue(self._pump_until(
                lambda: any(
                    title == "无法校验 Cookie"
                    for _kind, title, _message in self.alerts
                )
            ))
        self.assertFalse(os.path.exists(self.cookie_path))
        self.assertEqual(self.saved, 0)
        self.assertTrue(dialog.winfo_exists())
        _find_button(dialog, "取消").invoke()


if __name__ == "__main__":
    unittest.main()
