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


def mix_color(start: str, end: str, fraction: float) -> str:
    """Interpolate two #RRGGBB colors without relying on Tk display state."""
    fraction = max(0.0, min(1.0, fraction))
    first = tuple(int(start[index:index + 2], 16) for index in (1, 3, 5))
    second = tuple(int(end[index:index + 2], 16) for index in (1, 3, 5))
    values = tuple(round(a + (b - a) * fraction) for a, b in zip(first, second))
    return "#" + "".join(f"{value:02x}" for value in values)


def chamfer_points(
    x0: float, y0: float, x1: float, y1: float, cut: float = 12
) -> tuple[float, ...]:
    left, right = sorted((x0, x1))
    top, bottom = sorted((y0, y1))
    cut = max(0.0, min(cut, (right - left) / 2, (bottom - top) / 2))
    return (
        left + cut, top,
        right - cut, top,
        right, top + cut,
        right, bottom - cut,
        right - cut, bottom,
        left + cut, bottom,
        left, bottom - cut,
        left, top + cut,
    )


class Backdrop(tk.Canvas):
    """Static HUD backdrop; child widgets remain ordinary packed Tk widgets."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, bg=BG, highlightthickness=0, borderwidth=0)
        self._redraw_after: str | None = None
        self.bind("<Configure>", self._schedule_redraw, add=True)

    def _schedule_redraw(self, _event: tk.Event | None = None) -> None:
        if self._redraw_after is not None:
            try:
                self.after_cancel(self._redraw_after)
            except tk.TclError:
                pass
        self._redraw_after = self.after(24, self.redraw)

    def _glow(self, x: float, y: float, radius: float, color: str) -> None:
        for step in range(12, 0, -1):
            scale = step / 12
            shade = mix_color(BG, color, 0.012 + (12 - step) * 0.002)
            self.create_oval(
                x - radius * scale,
                y - radius * 0.58 * scale,
                x + radius * scale,
                y + radius * 0.58 * scale,
                fill=shade,
                outline="",
                tags="backdrop",
            )

    def redraw(self) -> None:
        self._redraw_after = None
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1 or height <= 1:
            return
        self.delete("backdrop")
        gradient_end = mix_color(BG, BORDER, 0.18)
        stripe_height = 8
        for top in range(0, height, stripe_height):
            shade = mix_color(BG, gradient_end, top / max(height, 1))
            self.create_rectangle(
                0, top, width, top + stripe_height,
                fill=shade, outline="", tags="backdrop",
            )
        self._glow(width * 0.98, height * 0.06, 300, BRAND)
        self._glow(width * 0.02, height * 0.96, 280, ACCENT)
        grid_color = mix_color(BG, BORDER, 0.34)
        for x in range(16, width, 32):
            self.create_line(x, 0, x, height, fill=grid_color, tags="backdrop")
        for y in range(16, height, 32):
            self.create_line(0, y, width, y, fill=grid_color, tags="backdrop")
        for y in range(0, height, 4):
            self.create_line(0, y, width, y, fill=BG, tags="backdrop")
        self.tag_lower("backdrop")


class HudPanel(tk.Canvas):
    """Chamfered panel with a real Tk frame as its content container."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        title: str = "",
        subtitle: str = "",
        surface: str = SURFACE,
        accent: str = BRAND,
        padding: int = 14,
        auto_height: bool = True,
    ) -> None:
        try:
            background = parent.cget("background")
        except tk.TclError:
            background = BG
        super().__init__(
            parent,
            bg=background,
            highlightthickness=0,
            borderwidth=0,
            height=40 if title else padding * 2 + 1,
        )
        self.title_text = title
        self.subtitle = subtitle
        self.surface = surface
        self.accent = accent
        self.padding = padding
        self.auto_height = auto_height
        self._sync_after: str | None = None
        self._last_height = 0
        self.body = tk.Frame(self, bg=surface, highlightthickness=0, borderwidth=0)
        self._body_window = self.create_window(0, 0, anchor="nw", window=self.body)
        self.bind("<Configure>", self._schedule_sync, add=True)
        self.body.bind("<Configure>", self._schedule_sync, add=True)
        self.after_idle(self._sync)

    def _schedule_sync(self, _event: tk.Event | None = None) -> None:
        if self._sync_after is not None:
            try:
                self.after_cancel(self._sync_after)
            except tk.TclError:
                pass
        self._sync_after = self.after_idle(self._sync)

    def _sync(self) -> None:
        self._sync_after = None
        width = self.winfo_width()
        if width <= 1:
            return
        pad = self.padding
        header_height = 38 if self.title_text else 0
        body_y = header_height + 4 if header_height else pad
        body_width = max(1, width - pad * 2)
        requested_body_height = max(1, self.body.winfo_reqheight())
        if self.auto_height:
            desired_height = body_y + requested_body_height + pad
            if abs(desired_height - self._last_height) > 1:
                self._last_height = desired_height
                self.configure(height=desired_height)
        height = self.winfo_height()
        body_height = max(1, height - body_y - pad) if not self.auto_height else requested_body_height
        self.coords(self._body_window, pad, body_y)
        self.itemconfigure(self._body_window, width=body_width, height=body_height)
        self.delete("decoration")
        self.create_polygon(
            chamfer_points(1, 1, width - 2, height - 2, 14),
            fill=self.surface,
            outline=BORDER,
            width=1,
            tags=("decoration", "panel-surface"),
        )
        self.create_line(
            18, 1, min(142, width - 18), 1,
            fill=self.accent, width=2, tags="decoration",
        )
        self.create_line(
            1, 18, 1, min(76, height - 18),
            fill=self.accent, width=2, tags="decoration",
        )
        if self.title_text:
            self.create_text(
                pad + 4, 11,
                text=self.title_text,
                anchor="nw",
                fill=TEXT,
                font=FONT_SANS_BOLD,
                tags="decoration",
            )
            if self.subtitle:
                self.create_text(
                    width - pad, 19,
                    text=self.subtitle,
                    anchor="e",
                    fill=MUTED,
                    font=FONT_MONO_SMALL,
                    tags="decoration",
                )
            self.create_line(
                pad, header_height, width - pad, header_height,
                fill=BORDER, tags="decoration",
            )
        self.create_line(
            width - 15, height - 1, width - 1, height - 1,
            width - 1, height - 15,
            fill=self.accent, width=2, tags="decoration",
        )
        self.tag_lower("panel-surface")
        self.tag_raise(self._body_window, "panel-surface")


class ButtonShell(tk.Canvas):
    """A chamfered outline around a genuine ttk.Button."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        text: str,
        command,
        style: str = "Ghost.TButton",
        accent: str = BORDER,
        width: int = 1,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=42,
            bg=parent.cget("background"),
            highlightthickness=0,
            borderwidth=0,
        )
        self.accent = accent
        self.button = ttk.Button(self, text=text, command=command, style=style)
        self._button_window = self.create_window(0, 0, anchor="nw", window=self.button)
        self.bind("<Configure>", self._redraw, add=True)
        self.button.bind("<FocusIn>", self._redraw, add=True)
        self.button.bind("<FocusOut>", self._redraw, add=True)

    def _redraw(self, _event: tk.Event | None = None) -> None:
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 4 or height <= 4:
            return
        focused = self.focus_get() == self.button
        outline = TEXT if focused else self.accent
        self.delete("shell")
        self.create_polygon(
            chamfer_points(1, 1, width - 2, height - 2, 9),
            fill=RAISED,
            outline=outline,
            width=2 if focused else 1,
            tags="shell",
        )
        self.coords(self._button_window, 4, 4)
        self.itemconfigure(self._button_window, width=width - 8, height=height - 8)
        self.tag_raise("shell")


def button_shell(parent: tk.Misc, **kwargs) -> ButtonShell:
    return ButtonShell(parent, **kwargs)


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
    canvas = tk.Canvas(parent, height=66, background=parent.cget("background"), highlightthickness=0, bd=0)

    def redraw(_event: tk.Event | None = None) -> None:
        width = canvas.winfo_width()
        if width <= 1:
            return
        canvas.delete("all")
        left, top, right, bottom, cut = 10, 6, width - 10, 56, 14
        points = chamfer_points(left, top, right, bottom, cut)
        canvas.create_polygon(points, fill=SURFACE, outline="")
        gradient_left, gradient_right = left + cut, right - cut
        stripes = 48
        for index in range(stripes):
            start_x = gradient_left + (gradient_right - gradient_left) * index / stripes
            end_x = gradient_left + (gradient_right - gradient_left) * (index + 1) / stripes
            color = mix_color(SURFACE, BORDER, 0.16 * (1 - index / stripes))
            canvas.create_rectangle(start_x, top + 1, end_x + 1, bottom - 1, fill=color, outline="")
        grid_color = mix_color(SURFACE, BORDER, 0.36)
        for x in range(40, max(41, int(right - 30)), 40):
            canvas.create_line(x, top + 4, x, bottom - 4, fill=grid_color)
        for y in range(top + 4, bottom - 3, 4):
            canvas.create_line(left + cut, y, right - cut, y, fill=SURFACE)
        canvas.create_polygon(points, fill="", outline=BORDER, width=1)
        for index, color in enumerate((BRAND, ACCENT, BRAND)):
            offset = 28 + index * 8
            canvas.create_polygon(
                offset + 5, 18, offset + 9, 18, offset + 4, 42, offset, 42,
                fill=color, outline="",
            )
        canvas.create_text(70, 24, text=title, anchor="w", fill=TEXT, font=FONT_TITLE)
        canvas.create_text(70, 44, text=subtitle, anchor="w", fill=MUTED, font=FONT_SMALL)
        if width >= 720:
            canvas.create_text(
                right - 34, 22, text="LOCAL NODE / ONLINE", anchor="e",
                fill=BRAND_TEXT, font=FONT_MONO_SMALL,
            )
            canvas.create_text(
                right - 34, 40, text="循环里，创造新的可能", anchor="e",
                fill=MUTED, font=FONT_SMALL,
            )
        canvas.create_line(left + cut, bottom, right - cut, bottom, fill=BRAND, width=1)
        canvas.create_line(right - 112, bottom, right - cut, bottom, fill=ACCENT, width=2)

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
