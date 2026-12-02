"""控制台赛博科技风主题：颜色、字体与 ttk 样式的单一来源。"""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk

BG = "#05080F"
SURFACE = "#0B1523"
INSET = "#07111D"
RAISED = "#10243A"
HOVER = "#143049"
TEXT = "#E9FCFF"
BODY = "#D8E9F3"
MUTED = "#86A6B9"
CODE = "#8FB3C7"
BORDER = "#25465C"
DIVIDER = "#1D4B60"
BRAND = "#36F1FF"
BRAND_TEXT = "#69F6FF"
BRAND_ON = "#021116"
ACCENT = "#FF3DBB"
SUCCESS = "#42F5A7"
DANGER = "#FF5C7A"
DISABLED_BG = "#0A1420"
DISABLED_FG = "#4B6474"

if sys.platform == "win32":
    FONT_SANS = ("Microsoft YaHei UI", 10)
    FONT_SANS_BOLD = ("Microsoft YaHei UI", 10, "bold")
    FONT_TITLE = ("Microsoft YaHei UI", 13, "bold")
    FONT_SMALL = ("Microsoft YaHei UI", 9)
    FONT_MONO = ("Consolas", 10)
    FONT_MONO_SMALL = ("Consolas", 9)
elif sys.platform == "darwin":
    FONT_SANS = ("PingFang SC", 13)
    FONT_SANS_BOLD = ("PingFang SC", 13, "bold")
    FONT_TITLE = ("PingFang SC", 15, "bold")
    FONT_SMALL = ("PingFang SC", 11)
    FONT_MONO = ("Menlo", 11)
    FONT_MONO_SMALL = ("Menlo", 10)
else:
    FONT_SANS = ("TkDefaultFont", 10)
    FONT_SANS_BOLD = ("TkDefaultFont", 10, "bold")
    FONT_TITLE = ("TkDefaultFont", 13, "bold")
    FONT_SMALL = ("TkDefaultFont", 9)
    FONT_MONO = ("TkFixedFont", 10)
    FONT_MONO_SMALL = ("TkFixedFont", 9)


def apply_theme(root: tk.Misc) -> ttk.Style:
    """把赛博科技风配色应用到 root 及其 ttk 控件。"""
    root.configure(background=BG)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(
        ".",
        background=BG,
        foreground=BODY,
        fieldbackground=INSET,
        bordercolor=BORDER,
        lightcolor=SURFACE,
        darkcolor=BG,
        troughcolor=INSET,
        focuscolor=BRAND,
        selectbackground=RAISED,
        selectforeground=TEXT,
        font=FONT_SANS,
    )
    style.configure("TFrame", background=BG)
    style.configure("Panel.TFrame", background=SURFACE)
    style.configure("TLabel", background=BG, foreground=BODY)
    style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=FONT_SMALL)
    style.configure("Brand.TLabel", background=BG, foreground=BRAND_TEXT, font=FONT_SANS_BOLD)
    style.configure("Status.TLabel", background=SURFACE, foreground=TEXT, font=FONT_MONO)
    style.configure("StatusMuted.TLabel", background=SURFACE, foreground=MUTED, font=FONT_SMALL)
    style.configure("StatusBody.TLabel", background=SURFACE, foreground=BODY, font=FONT_SANS)

    style.configure(
        "TButton",
        background=RAISED,
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=RAISED,
        darkcolor=RAISED,
        relief="flat",
        padding=(10, 5),
        focusthickness=1,
        focuscolor=BRAND,
    )
    style.map(
        "TButton",
        background=[("disabled", DISABLED_BG), ("pressed", INSET), ("active", HOVER)],
        foreground=[("disabled", DISABLED_FG), ("active", BRAND_TEXT)],
        bordercolor=[("disabled", BORDER), ("active", BRAND)],
    )
    style.configure(
        "Ghost.TButton",
        background=INSET,
        foreground=BODY,
        bordercolor=BORDER,
        lightcolor=INSET,
        darkcolor=INSET,
        relief="flat",
        padding=(10, 5),
    )
    style.map(
        "Ghost.TButton",
        background=[("disabled", DISABLED_BG), ("pressed", INSET), ("active", HOVER)],
        foreground=[("disabled", DISABLED_FG), ("active", BRAND_TEXT)],
        bordercolor=[("disabled", BORDER), ("active", BRAND)],
    )
    style.configure(
        "Primary.TButton",
        background=BRAND,
        foreground=BRAND_ON,
        bordercolor=BRAND,
        lightcolor=BRAND,
        darkcolor=BRAND,
        relief="flat",
        padding=(12, 6),
        font=FONT_SANS_BOLD,
    )
    style.map(
        "Primary.TButton",
        background=[("disabled", "#134450"), ("pressed", "#1FB6CC"), ("active", "#7DFBFF")],
        foreground=[("disabled", "#5E8C93")],
        bordercolor=[("disabled", "#134450")],
    )
    style.configure(
        "Design.TButton",
        background="#24132D",
        foreground=TEXT,
        bordercolor=ACCENT,
        lightcolor="#24132D",
        darkcolor="#24132D",
        relief="flat",
        padding=(12, 6),
    )
    style.map(
        "Design.TButton",
        background=[("disabled", "#160F1D"), ("pressed", "#3A1C47"), ("active", "#3A1C47")],
        foreground=[("disabled", "#6E5568"), ("active", "#FFC7EA")],
        bordercolor=[("disabled", "#3B273D"), ("active", ACCENT)],
    )

    style.configure(
        "TEntry",
        fieldbackground=INSET,
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=INSET,
        darkcolor=INSET,
        insertcolor=BRAND,
        padding=6,
    )
    style.map("TEntry", bordercolor=[("focus", BRAND)], lightcolor=[("focus", BRAND)])
    style.configure(
        "TCheckbutton",
        background=BG,
        foreground=BODY,
        indicatorcolor=INSET,
        focuscolor=BRAND,
    )
    style.map(
        "TCheckbutton",
        background=[("active", BG)],
        foreground=[("disabled", DISABLED_FG), ("active", BRAND_TEXT)],
        indicatorcolor=[("selected", BRAND), ("disabled", DISABLED_BG)],
    )

    style.configure(
        "TLabelframe",
        background=SURFACE,
        foreground=BRAND_TEXT,
        bordercolor=BORDER,
        lightcolor=SURFACE,
        darkcolor=SURFACE,
        relief="solid",
        borderwidth=1,
    )
    style.configure(
        "TLabelframe.Label",
        background=SURFACE,
        foreground=BRAND_TEXT,
        font=FONT_SANS_BOLD,
    )

    style.configure(
        "Treeview",
        background=INSET,
        fieldbackground=INSET,
        foreground=BODY,
        bordercolor=BORDER,
        lightcolor=INSET,
        darkcolor=INSET,
        rowheight=22,
        font=FONT_SANS,
    )
    style.map(
        "Treeview",
        background=[("selected", RAISED)],
        foreground=[("selected", TEXT)],
    )
    style.configure(
        "Treeview.Heading",
        background=RAISED,
        foreground=BRAND_TEXT,
        bordercolor=BORDER,
        lightcolor=RAISED,
        darkcolor=RAISED,
        relief="flat",
        padding=(8, 4),
        font=FONT_SANS_BOLD,
    )
    style.map("Treeview.Heading", background=[("active", HOVER)])

    style.configure("TPanedwindow", background=BG)
    style.configure("Sash", sashthickness=6, background=BORDER)
    style.configure("TScrollbar", background=RAISED, troughcolor=INSET, bordercolor=INSET)
    style.configure(
        "Vertical.TScrollbar",
        background=RAISED,
        troughcolor=INSET,
        bordercolor=INSET,
        lightcolor=RAISED,
        darkcolor=RAISED,
        arrowcolor=MUTED,
        gripcount=0,
        arrowsize=12,
    )
    style.map(
        "Vertical.TScrollbar",
        background=[("pressed", INSET), ("active", HOVER)],
        arrowcolor=[("pressed", BRAND), ("active", BRAND_TEXT)],
    )
    return style


def brand_bar(
    parent: tk.Misc,
    title: str = "MiniMax Design",
    subtitle: str = "H3 本地代理控制台",
) -> tk.Canvas:
    """固定高度的品牌栏；缩放时重绘，不参与内容布局计算。"""
    canvas = tk.Canvas(parent, height=56, background=BG, highlightthickness=0, bd=0)

    def redraw(_event: tk.Event | None = None) -> None:
        width = canvas.winfo_width()
        if width <= 1:
            return
        canvas.delete("all")
        left, top, right, bottom, cut = 10, 6, width - 10, 48, 10
        canvas.create_polygon(
            left + cut, top, right - cut, top, right, top + cut,
            right, bottom - cut, right - cut, bottom,
            left + cut, bottom, left, bottom - cut, left, top + cut,
            fill=SURFACE, outline=BORDER, width=1,
        )
        for index, color in enumerate((BRAND, ACCENT, BRAND)):
            offset = 26 + index * 8
            canvas.create_polygon(
                offset + 5, 16, offset + 9, 16, offset + 4, 38, offset, 38,
                fill=color, outline="",
            )
        canvas.create_text(66, 21, text=title, anchor="w", fill=TEXT, font=FONT_TITLE)
        canvas.create_text(66, 38, text=subtitle, anchor="w", fill=MUTED, font=FONT_SMALL)
        canvas.create_line(left, bottom, right, bottom, fill=BRAND, width=1)
        canvas.create_line(right - 96, bottom, right, bottom, fill=ACCENT, width=2)

    canvas.bind("<Configure>", redraw)
    return canvas


def style_log_text(widget: tk.Text) -> None:
    """统一日志文本域与滚动条配色。"""
    widget.configure(
        background=INSET,
        foreground=CODE,
        insertbackground=BRAND,
        selectbackground=RAISED,
        selectforeground=TEXT,
        highlightthickness=0,
        borderwidth=0,
        padx=8,
        pady=6,
    )
    scrollbar = getattr(widget, "vbar", None)
    if scrollbar is not None:
        scrollbar.configure(
            background=RAISED,
            troughcolor=INSET,
            activebackground=BRAND,
            highlightthickness=0,
            borderwidth=0,
        )
