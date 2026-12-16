"""Bparse UI 主题：配色、字体、ttk 样式与文本控件样式。"""

from tkinter import ttk

FONT = "Microsoft YaHei UI"
MONO_FONT = "Consolas"

BG = "#F3F6FB"
SURFACE = "#FFFFFF"
SURFACE_ALT = "#F8FAFC"
BORDER = "#E2E8F0"
BORDER_STRONG = "#CBD5E1"
TEXT = "#182132"
TEXT_SECONDARY = "#475569"
MUTED = "#7A879B"

ACCENT = "#DB2777"
ACCENT_HOVER = "#BE185D"
ACCENT_PRESSED = "#9D174D"
ACCENT_SOFT = "#FDF2F8"
ACCENT_SOFT_BORDER = "#FBCFE8"
INFO = "#145C9E"
SUCCESS = "#15803D"
WARNING = "#B45309"
DANGER = "#B91C1C"


def apply_theme(root):
    """在创建控件前调用：启用 clam 主题并配置统一的 Bparse 样式。"""
    root.option_add("*Font", f"{{{FONT}}} 10")
    root.option_add("*TCombobox*Listbox.font", f"{{{FONT}}} 10")
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_SOFT)
    root.option_add("*TCombobox*Listbox.selectForeground", ACCENT_PRESSED)
    root.option_add("*TCombobox*Listbox.borderWidth", 0)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure(".", font=(FONT, 10), background=SURFACE, foreground=TEXT)

    # 基础容器
    style.configure("TFrame", background=SURFACE)
    style.configure("Page.TFrame", background=BG)
    style.configure("Header.TFrame", background=SURFACE)
    style.configure("Separator.TFrame", background=BORDER)

    # 文本与标签
    style.configure("TLabel", background=SURFACE, foreground=TEXT)
    style.configure("Muted.TLabel", background=SURFACE, foreground=MUTED)
    style.configure("Page.TLabel", background=BG, foreground=TEXT_SECONDARY)
    style.configure("Header.TLabel", background=SURFACE, foreground=TEXT,
                    font=(FONT, 17, "bold"))
    style.configure("HeaderSub.TLabel", background=SURFACE, foreground=MUTED,
                    font=(FONT, 9))
    style.configure("Badge.TLabel", background=ACCENT_SOFT,
                    foreground=ACCENT_PRESSED, font=(FONT, 9), padding=(12, 5))
    style.configure("BparseHint.TLabel", background=SURFACE,
                    foreground=WARNING, font=(FONT, 9))
    style.configure("BparseInfo.TLabel", background=SURFACE,
                    foreground=INFO, font=(FONT, 10))

    # 卡片（LabelFrame）
    style.configure(
        "TLabelframe", background=SURFACE, bordercolor=BORDER,
        lightcolor=SURFACE, darkcolor=SURFACE, relief="solid", borderwidth=1,
    )
    style.configure(
        "TLabelframe.Label", background=SURFACE, foreground=TEXT,
        font=(FONT, 10, "bold"),
    )

    # 页签
    style.configure(
        "TNotebook", background=BG, borderwidth=0, tabmargins=(16, 8, 0, 0),
        bordercolor=BG, lightcolor=BG, darkcolor=BG, relief="flat",
    )
    style.configure(
        "TNotebook.Tab", background="#E7ECF4", foreground=TEXT_SECONDARY,
        padding=(24, 8), font=(FONT, 10, "bold"), borderwidth=0,
        focuscolor=BG, bordercolor=BG, lightcolor="#E7ECF4",
        darkcolor="#E7ECF4",
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", ACCENT), ("active", "#DCE4EF")],
        foreground=[("selected", "#FFFFFF"), ("active", TEXT)],
        bordercolor=[("selected", ACCENT), ("active", "#DCE4EF")],
        lightcolor=[("selected", ACCENT), ("active", "#DCE4EF")],
        darkcolor=[("selected", ACCENT), ("active", "#DCE4EF")],
    )

    # 按钮
    style.configure(
        "TButton", background="#F1F5F9", foreground=TEXT,
        bordercolor="#D8E1EC", lightcolor="#F1F5F9", darkcolor="#F1F5F9",
        font=(FONT, 10),
        padding=(12, 7), relief="flat", borderwidth=1, focusthickness=0,
    )
    style.map(
        "TButton",
        background=[("disabled", "#F8FAFC"), ("pressed", "#CFD9E5"),
                    ("active", "#E3EAF3")],
        foreground=[("disabled", "#94A3B8")],
        bordercolor=[("disabled", BORDER), ("active", BORDER_STRONG)],
        lightcolor=[("pressed", "#CFD9E5"), ("active", "#E3EAF3")],
        darkcolor=[("pressed", "#CFD9E5"), ("active", "#E3EAF3")],
    )
    style.configure(
        "Primary.TButton", background=ACCENT, foreground="#FFFFFF",
        bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
        font=(FONT, 10, "bold"), padding=(16, 8), relief="flat",
        borderwidth=1, focusthickness=0,
    )
    style.map(
        "Primary.TButton",
        background=[("disabled", "#F2B8CE"), ("pressed", ACCENT_PRESSED),
                    ("active", ACCENT_HOVER)],
        foreground=[("disabled", "#FFFFFF")],
        bordercolor=[("disabled", "#F2B8CE"), ("pressed", ACCENT_PRESSED),
                     ("active", ACCENT_HOVER)],
        lightcolor=[("pressed", ACCENT_PRESSED), ("active", ACCENT_HOVER),
                    ("disabled", "#F2B8CE")],
        darkcolor=[("pressed", ACCENT_PRESSED), ("active", ACCENT_HOVER),
                   ("disabled", "#F2B8CE")],
    )
    style.configure(
        "Danger.TButton", background="#FFF1F2", foreground="#BE123C",
        bordercolor="#FECDD3", lightcolor="#FFF1F2", darkcolor="#FFF1F2",
        font=(FONT, 10), padding=(12, 7), relief="flat", borderwidth=1,
        focusthickness=0,
    )
    style.map(
        "Danger.TButton",
        background=[("disabled", "#F8FAFC"), ("pressed", "#FECDD3"),
                    ("active", "#FFE4E6")],
        foreground=[("disabled", "#D6A5A5")],
        bordercolor=[("disabled", BORDER), ("active", "#FDA4AF")],
        lightcolor=[("pressed", "#FECDD3"), ("active", "#FFE4E6")],
        darkcolor=[("pressed", "#FECDD3"), ("active", "#FFE4E6")],
    )
    style.configure(
        "Soft.TButton", background=ACCENT_SOFT, foreground=ACCENT_PRESSED,
        bordercolor=ACCENT_SOFT_BORDER, lightcolor=ACCENT_SOFT,
        darkcolor=ACCENT_SOFT, font=(FONT, 10), padding=(12, 7),
        relief="flat", borderwidth=1, focusthickness=0,
    )
    style.map(
        "Soft.TButton",
        background=[("disabled", "#F8FAFC"), ("pressed", "#FBCFE8"),
                    ("active", "#FCE7F3")],
        foreground=[("disabled", "#D8A5B8")],
        bordercolor=[("disabled", BORDER), ("active", "#F9A8D4")],
        lightcolor=[("pressed", "#FBCFE8"), ("active", "#FCE7F3")],
        darkcolor=[("pressed", "#FBCFE8"), ("active", "#FCE7F3")],
    )
    style.configure(
        "Outline.TButton", background=SURFACE, foreground=TEXT_SECONDARY,
        bordercolor="#D7DFEA", lightcolor=SURFACE, darkcolor=SURFACE,
        font=(FONT, 10), padding=(12, 7), relief="flat", borderwidth=1,
        focusthickness=0,
    )
    style.map(
        "Outline.TButton",
        background=[("disabled", "#F8FAFC"), ("pressed", "#F1F5F9"),
                    ("active", "#F8FAFC")],
        foreground=[("disabled", "#94A3B8")],
        bordercolor=[("disabled", BORDER), ("active", BORDER_STRONG)],
        lightcolor=[("pressed", "#F1F5F9"), ("active", "#F8FAFC")],
        darkcolor=[("pressed", "#F1F5F9"), ("active", "#F8FAFC")],
    )

    # 输入控件
    style.configure(
        "TEntry", fieldbackground=SURFACE_ALT, foreground=TEXT,
        insertcolor=ACCENT, bordercolor=BORDER, lightcolor=SURFACE_ALT,
        darkcolor=SURFACE_ALT, padding=(9, 7), relief="flat", borderwidth=1,
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", ACCENT)],
        lightcolor=[("focus", ACCENT)],
        darkcolor=[("focus", ACCENT)],
        fieldbackground=[("disabled", "#F1F5F9")],
        foreground=[("disabled", MUTED)],
    )
    style.configure(
        "TCombobox", fieldbackground=SURFACE_ALT, background=SURFACE_ALT,
        foreground=TEXT, arrowcolor=TEXT_SECONDARY, bordercolor=BORDER,
        lightcolor=SURFACE_ALT, darkcolor=SURFACE_ALT, padding=(9, 6),
        arrowsize=14, relief="flat", borderwidth=1,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", SURFACE_ALT), ("disabled", "#F1F5F9")],
        background=[("readonly", SURFACE_ALT), ("active", "#EEF2F7"),
                    ("disabled", "#F1F5F9")],
        foreground=[("readonly", TEXT), ("disabled", MUTED)],
        selectbackground=[("readonly", SURFACE_ALT)],
        selectforeground=[("readonly", TEXT)],
        bordercolor=[("focus", ACCENT)],
        lightcolor=[("focus", ACCENT)],
        darkcolor=[("focus", ACCENT)],
        arrowcolor=[("disabled", "#94A3B8")],
    )
    style.configure(
        "TCheckbutton", background=SURFACE, foreground=TEXT, font=(FONT, 10),
        focuscolor=SURFACE, padding=(2, 3), indicatorbackground=SURFACE,
        indicatorforeground=ACCENT, upperbordercolor=BORDER_STRONG,
        lowerbordercolor=BORDER_STRONG,
    )
    style.map(
        "TCheckbutton", background=[("active", SURFACE)],
        foreground=[("disabled", MUTED)], indicatorforeground=[
            ("selected", ACCENT), ("!selected", SURFACE),
        ],
        upperbordercolor=[("selected", ACCENT), ("active", ACCENT)],
        lowerbordercolor=[("selected", ACCENT), ("active", ACCENT)],
    )
    style.configure(
        "TRadiobutton", background=SURFACE, foreground=TEXT, font=(FONT, 10),
        focuscolor=SURFACE, padding=(2, 3), indicatorbackground=SURFACE,
        indicatorforeground=ACCENT, upperbordercolor=BORDER_STRONG,
        lowerbordercolor=BORDER_STRONG,
    )
    style.map(
        "TRadiobutton", background=[("active", SURFACE)],
        foreground=[("disabled", MUTED)], indicatorforeground=[
            ("selected", ACCENT), ("!selected", SURFACE),
        ],
        upperbordercolor=[("selected", ACCENT), ("active", ACCENT)],
        lowerbordercolor=[("selected", ACCENT), ("active", ACCENT)],
    )

    # 进度条、滚动条、列表
    style.configure(
        "Horizontal.TProgressbar", troughcolor="#E7ECF4", background=ACCENT,
        bordercolor="#E7ECF4", lightcolor=ACCENT, darkcolor=ACCENT,
        thickness=9,
    )
    style.configure(
        "Vertical.TScrollbar", background="#CBD5E1", troughcolor="#F1F5F9",
        bordercolor="#F1F5F9", lightcolor="#CBD5E1", darkcolor="#CBD5E1",
        arrowcolor=TEXT_SECONDARY, relief="flat", borderwidth=0,
        arrowsize=13, width=11,
    )
    style.map(
        "Vertical.TScrollbar",
        background=[("active", "#94A3B8"), ("pressed", "#64748B")],
        lightcolor=[("active", "#94A3B8"), ("pressed", "#64748B")],
        darkcolor=[("active", "#94A3B8"), ("pressed", "#64748B")],
    )
    style.configure(
        "Treeview", background=SURFACE, fieldbackground=SURFACE,
        foreground=TEXT, rowheight=30, borderwidth=0, relief="flat",
        font=(FONT, 10),
    )
    style.map(
        "Treeview",
        background=[("selected", ACCENT_SOFT)],
        foreground=[("selected", ACCENT_PRESSED)],
    )
    style.configure(
        "Treeview.Heading", background="#F1F5F9", foreground=TEXT_SECONDARY,
        font=(FONT, 9, "bold"), relief="flat", padding=(8, 8),
        borderwidth=0, lightcolor="#F1F5F9", darkcolor="#F1F5F9",
        bordercolor=BORDER,
    )
    style.map(
        "Treeview.Heading",
        background=[("active", "#E2E8F0")],
        lightcolor=[("active", "#E2E8F0")],
        darkcolor=[("active", "#E2E8F0")],
    )
    return style


def style_log_text(widget):
    """日志文本区：浅灰蓝底、低对比文字，避免抢视觉焦点。"""
    widget.configure(
        background=SURFACE_ALT, foreground=TEXT_SECONDARY,
        insertbackground=ACCENT, selectbackground=ACCENT_SOFT_BORDER,
        selectforeground=TEXT, relief="flat", borderwidth=0,
        highlightthickness=1, highlightbackground=BORDER,
        highlightcolor=ACCENT, padx=10, pady=8, font=(FONT, 9),
        spacing1=1, spacing3=3,
    )


def style_cookie_text(widget):
    """Cookie 文本框：等宽字体，便于核对和修改 Cookie。"""
    widget.configure(
        background=SURFACE_ALT, foreground=TEXT, insertbackground=ACCENT,
        selectbackground=ACCENT_SOFT_BORDER, selectforeground=TEXT,
        relief="flat", borderwidth=0, highlightthickness=1,
        highlightbackground=BORDER, highlightcolor=ACCENT,
        padx=10, pady=8, font=(MONO_FONT, 9),
    )
