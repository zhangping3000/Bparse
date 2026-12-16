import tkinter as tk
import unittest

from bparse_gui import BparseApp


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
            self.assertEqual(tabs, ["缓存转换", "链接下载"])
            self.assertIsNotNone(app.link_tab)
            self.assertIn("Cookie", app.link_tab.cookie_btn.cget("text"))
            self.assertEqual(app.link_tab.tree.cget("columns")[0], "title")
        finally:
            if app is not None:
                app.link_tab.shutdown()
            root.destroy()


if __name__ == "__main__":
    unittest.main()
