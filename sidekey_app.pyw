# -*- coding: utf-8 -*-
"""侧键宏 — 独立的 Windows 桌面程序（Tkinter + pynput）。

两个鼠标侧键同时按住 = Win（默认预设），也可以给单个侧键设置动作；
多套预设可新建/删除/切换，按键支持全局录制，改动即时生效。

配置文件：%APPDATA%\\SideKeyWin\\config.json
"""

from __future__ import annotations

import copy
import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

import sidekey_core as core

APP_TITLE = "侧键宏 — 鼠标侧键组合键"
BG = "#f4f5f7"
CARD = "#ffffff"
BORDER = "#e1e5ea"
TEXT = "#1f2329"
SUB = "#6b7280"
MUTED = "#9ca3af"
ACCENT = "#4d6bfe"
ACCENT_SOFT = "#eef1ff"
DANGER = "#c62828"
OK = "#1a7f37"
WARN = "#9a6700"
FONT = "Microsoft YaHei UI"

SIDE_LABELS = {
    "x1": "侧键 X1（通常后退）",
    "x2": "侧键 X2（通常前进）",
    "middle": "滚轮中键",
    "left": "鼠标左键",
    "right": "鼠标右键",
}
SIDE_SHORT = {"x1": "X1", "x2": "X2", "middle": "中键", "left": "左键", "right": "右键"}

KEY_LABELS = {
    "win": "Win", "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift",
    "esc": "Esc", "tab": "Tab", "enter": "Enter", "space": "空格",
    "backspace": "退格", "delete": "Delete", "insert": "Insert",
    "home": "Home", "end": "End", "pageup": "PageUp", "pagedown": "PageDown",
    "up": "↑", "down": "↓", "left": "←", "right": "→",
    "caps_lock": "Caps Lock", "num_lock": "Num Lock", "scroll_lock": "Scroll Lock",
    "print_screen": "Print Screen", "pause": "Pause", "menu": "菜单键",
    "media_play_pause": "播放/暂停", "media_next": "下一曲", "media_prev": "上一曲",
    "media_stop": "停止播放", "volume_up": "音量+", "volume_down": "音量-",
    "volume_mute": "静音",
    "browser_back": "浏览器后退", "browser_forward": "浏览器前进",
    "browser_refresh": "浏览器刷新", "browser_stop": "停止加载",
    "browser_search": "浏览器搜索", "browser_favorites": "收藏夹",
    "browser_home": "浏览器主页", "launch_mail": "邮件", "launch_media": "媒体",
    "launch_app1": "应用键1", "launch_app2": "应用键2",
    "minus": "-", "equal": "=", "comma": ",", "period": ".", "slash": "/",
    "backslash": "\\", "semicolon": ";", "quote": "'", "left_bracket": "[",
    "right_bracket": "]", "grave": "`",
}
for _ch in "abcdefghijklmnopqrstuvwxyz0123456789":
    KEY_LABELS[_ch] = _ch.upper()
for _i in range(1, 25):
    KEY_LABELS[f"f{_i}"] = f"F{_i}"

CHORD_ALIASES = {
    "windows": "win", "cmd": "win", "meta": "win", "super": "win",
    "control": "ctrl", "escape": "esc", "return": "enter",
    "pgup": "pageup", "pgdn": "pagedown", "del": "delete", "ins": "insert",
    "spacebar": "space", "prtsc": "print_screen",
    "volumeup": "volume_up", "volumedown": "volume_down", "mute": "volume_mute",
    "playpause": "media_play_pause", "next": "media_next", "prev": "media_prev",
}


def key_label(key):
    return KEY_LABELS.get(key, str(key).upper())


def chord_label(action):
    keys = action.get("keys") if isinstance(action, dict) else []
    if not keys:
        return "未设置"
    return " + ".join(key_label(key) for key in keys)


def parse_chord(text):
    keys = []
    unknown = []
    for part in str(text or "").split("+"):
        token = part.strip().lower()
        if not token:
            continue
        token = CHORD_ALIASES.get(token, token)
        if token in core.ALL_KEY_NAMES:
            if token not in keys:
                keys.append(token)
        else:
            unknown.append(part.strip())
    return keys, unknown


def font(size=10, bold=False):
    return tkfont.Font(family=FONT, size=size, weight="bold" if bold else "normal")


def setup_dpi():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


# ── 通用控件 ──────────────────────────────────────────────────────────────

def flat_button(parent, text, command, kind="ghost", size=9):
    colors = {
        "primary": (ACCENT, "#ffffff", "#5f7bff", ACCENT),
        "ghost": ("#f4f5f8", "#4b5563", "#e8ecff", "#dfe3e9"),
        "danger": ("#fff5f5", DANGER, "#fde8e8", "#f3c9c9"),
        "plain": (BG, SUB, "#e9ecf2", BORDER),
    }
    bg, fg, hover, border = colors.get(kind, colors["ghost"])
    button = tk.Button(
        parent, text=text, command=command, bd=0, relief="flat",
        bg=bg, fg=fg, activebackground=hover, activeforeground=fg,
        font=font(size), cursor="hand2", padx=10, pady=4,
        highlightthickness=1, highlightbackground=border,
    )
    button.bind("<Enter>", lambda _e: button.configure(bg=hover))
    button.bind("<Leave>", lambda _e: button.configure(bg=bg))
    return button


class ScrollFrame(tk.Frame):
    """垂直滚动容器。"""

    def __init__(self, parent, bg=BG, width=None):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        if width:
            self.canvas.configure(width=width)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _on_inner(self, _event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)

    def _bind_wheel(self, _event):
        self.canvas.bind_all("<MouseWheel>", self._wheel)

    def _unbind_wheel(self, _event):
        self.canvas.unbind_all("<MouseWheel>")

    def _wheel(self, event):
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def clear(self):
        for child in self.inner.winfo_children():
            child.destroy()


class Switch(tk.Canvas):
    def __init__(self, parent, variable, command=None, bg=CARD):
        super().__init__(parent, width=44, height=24, bg=bg, highlightthickness=0, cursor="hand2")
        self.variable = variable
        self.command = command
        self.bind("<Button-1>", self._toggle)
        self.variable.trace_add("write", lambda *_a: self._draw())
        self._draw()

    def _toggle(self, _event=None):
        self.variable.set(not bool(self.variable.get()))
        if self.command:
            self.command()

    def _draw(self):
        self.delete("all")
        on = bool(self.variable.get())
        track = ACCENT if on else "#cfd4dc"
        self.create_oval(2, 3, 22, 23, fill=track, outline=track)
        self.create_oval(22, 3, 42, 23, fill=track, outline=track)
        self.create_rectangle(12, 3, 32, 23, fill=track, outline=track)
        x = 24 if on else 4
        self.create_oval(x, 5, x + 16, 21, fill="#ffffff", outline="#ffffff")


class Card(tk.Frame):
    def __init__(self, parent, title=None, hint=None, bg=CARD):
        super().__init__(parent, bg=bg, highlightbackground=BORDER, highlightthickness=1)
        self.body = tk.Frame(self, bg=bg, padx=16, pady=14)
        self.body.pack(fill="both", expand=True)
        if title:
            tk.Label(self.body, text=title, bg=bg, fg=TEXT, font=font(11, True), anchor="w").pack(fill="x")
        if hint:
            tk.Label(
                self.body, text=hint, bg=bg, fg=SUB, font=font(9),
                anchor="w", justify="left", wraplength=600,
            ).pack(fill="x", pady=(3, 9))

    def row(self):
        frame = tk.Frame(self.body, bg=CARD)
        frame.pack(fill="x", pady=(6, 0))
        return frame


class Pill(tk.Label):
    TONES = {
        "ok": ("#e7f6ec", OK),
        "warn": ("#fff6e0", WARN),
        "bad": ("#fdecec", DANGER),
        "idle": ("#eef0f3", SUB),
    }

    def __init__(self, parent, text, tone="idle", bg=CARD):
        bg_color, fg = self.TONES.get(tone, self.TONES["idle"])
        super().__init__(parent, text="  ●  " + text, bg=bg_color, fg=fg, font=font(9), padx=8, pady=3)
        self._bg_color = bg_color
        self._fg = fg

    def set(self, text, tone):
        bg_color, fg = self.TONES.get(tone, self.TONES["idle"])
        self.configure(text="  ●  " + text, bg=bg_color, fg=fg)


# ── 对话窗 ────────────────────────────────────────────────────────────────

def center_window(window, width, height):
    window.update_idletasks()
    screen_w = window.winfo_screenwidth()
    screen_h = window.winfo_screenheight()
    x = (screen_w - width) // 2
    y = (screen_h - height) // 3
    window.geometry(f"{width}x{height}+{x}+{y}")


class CaptureDialog(tk.Toplevel):
    def __init__(self, app, on_cancel):
        super().__init__(app)
        self.app = app
        self.on_cancel = on_cancel
        self.remaining = 10
        self.overrideredirect(True)
        self.configure(bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        center_window(self, 460, 240)
        self.transient(app)
        self.grab_set()
        self.focus_force()
        self.bind("<Escape>", lambda _e: self._cancel())

        tk.Label(self, text="⌨", bg=CARD, fg=TEXT, font=font(22)).pack(pady=(22, 4))
        tk.Label(self, text="请按下要绑定的按键", bg=CARD, fg=TEXT, font=font(13, True)).pack()
        tk.Label(
            self, text="组合键请按住不放，例如 Ctrl + Shift + Esc；单个 Win 键直接按一下 Win。",
            bg=CARD, fg=SUB, font=font(9), wraplength=390, justify="center",
        ).pack(pady=(8, 2))
        self.count_label = tk.Label(self, text="Esc 取消 · 10 秒无操作自动结束", bg=CARD, fg=MUTED, font=font(9))
        self.count_label.pack()
        flat_button(self, "取消录制", self._cancel, "ghost", 9).pack(pady=14)
        self._tick()

    def _tick(self):
        if not self.winfo_exists():
            return
        self.remaining = max(0, self.remaining - 1)
        if self.remaining <= 0:
            self.count_label.configure(text="即将结束…")
        else:
            self.count_label.configure(text=f"Esc 取消 · {self.remaining} 秒无操作自动结束")
        self.after(1000, self._tick)

    def _cancel(self):
        self.on_cancel()
        self.close()

    def close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()


class ManualDialog(tk.Toplevel):
    def __init__(self, app, initial, on_apply):
        super().__init__(app)
        self.app = app
        self.on_apply = on_apply
        self.overrideredirect(True)
        self.configure(bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        center_window(self, 420, 210)
        self.transient(app)
        self.grab_set()
        self.focus_force()
        tk.Label(self, text="手动输入按键", bg=CARD, fg=TEXT, font=font(12, True)).pack(pady=(18, 4))
        tk.Label(
            self, text="用 + 连接，例如 ctrl+shift+esc 或 win+r；也支持 f13、media_play_pause。",
            bg=CARD, fg=SUB, font=font(9), wraplength=370, justify="center",
        ).pack()
        self.entry = tk.Entry(
            self, font=font(11), bg="#f7f8fa", fg=TEXT, relief="flat",
            highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
        )
        self.entry.pack(fill="x", padx=24, pady=10, ipady=6)
        self.entry.insert(0, initial or "")
        self.error = tk.Label(self, text="", bg=CARD, fg=DANGER, font=font(9))
        self.error.pack()
        row = tk.Frame(self, bg=CARD)
        row.pack(pady=10)
        flat_button(row, "取消", self.destroy, "ghost", 9).pack(side="left", padx=5)
        flat_button(row, "应用", self._apply, "primary", 9).pack(side="left", padx=5)
        self.bind("<Return>", lambda _e: self._apply())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.entry.focus_set()

    def _apply(self):
        keys, unknown = parse_chord(self.entry.get())
        if unknown:
            self.error.configure(text="无法识别：" + "、".join(unknown))
            return
        if not keys:
            self.error.configure(text="请输入至少一个按键")
            return
        self.on_apply(keys)
        self.destroy()


class ConfirmDialog(tk.Toplevel):
    def __init__(self, app, title, message):
        super().__init__(app)
        self.result = False
        self.overrideredirect(True)
        self.configure(bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        center_window(self, 380, 180)
        self.transient(app)
        self.grab_set()
        self.focus_force()
        tk.Label(self, text=title, bg=CARD, fg=TEXT, font=font(12, True)).pack(pady=(20, 6))
        tk.Label(self, text=message, bg=CARD, fg=SUB, font=font(9), wraplength=320, justify="center").pack()
        row = tk.Frame(self, bg=CARD)
        row.pack(pady=16)
        flat_button(row, "取消", self._cancel, "ghost", 9).pack(side="left", padx=5)
        flat_button(row, "删除", self._ok, "danger", 9).pack(side="left", padx=5)
        self.bind("<Escape>", lambda _e: self._cancel())

    def _ok(self):
        self.result = True
        self.destroy()

    def _cancel(self):
        self.result = False
        self.destroy()


# ── 动作编辑行 ────────────────────────────────────────────────────────────

class ActionRow(tk.Frame):
    def __init__(self, parent, app, preset_id, field, label=None):
        super().__init__(parent, bg="#fafbfc", highlightbackground=BORDER, highlightthickness=1)
        self.app = app
        self.preset_id = preset_id
        self.field = field
        self.label = label
        self.inner = tk.Frame(self, bg="#fafbfc", padx=10, pady=9)
        self.inner.pack(fill="x")
        self.refresh()

    def refresh(self):
        for child in self.inner.winfo_children():
            child.destroy()
        preset = self.app.preset_by_id(self.preset_id)
        action = preset.get(self.field, {"keys": [], "hold": False}) if preset else {"keys": [], "hold": False}
        keys = action.get("keys") or []

        if self.label:
            tk.Label(self.inner, text=self.label, bg="#fafbfc", fg=SUB, font=font(9)).pack(anchor="w", pady=(0, 4))

        row = tk.Frame(self.inner, bg="#fafbfc")
        row.pack(fill="x")
        chips = tk.Frame(row, bg="#fafbfc")
        chips.pack(side="left", fill="x", expand=True)
        if keys:
            for index, key in enumerate(keys):
                if index:
                    tk.Label(chips, text="+", bg="#fafbfc", fg=MUTED, font=font(9)).pack(side="left", padx=2)
                tk.Label(
                    chips, text=key_label(key), bg="#ffffff", fg=TEXT, font=("Consolas", 9),
                    padx=6, pady=2, highlightbackground=BORDER, highlightthickness=1,
                ).pack(side="left")
            if action.get("hold"):
                tk.Label(chips, text="按住", bg="#eef1ff", fg=ACCENT, font=font(8), padx=6, pady=1).pack(
                    side="left", padx=(8, 0))
            else:
                tk.Label(chips, text="点按", bg="#eef0f3", fg=SUB, font=font(8), padx=6, pady=1).pack(
                    side="left", padx=(8, 0))
        else:
            tk.Label(chips, text="未设置", bg="#fafbfc", fg=MUTED, font=font(9)).pack(side="left")

        tools = tk.Frame(row, bg="#fafbfc")
        tools.pack(side="right")
        flat_button(tools, "重新录制" if keys else "录制按键", self._capture, "ghost", 8).pack(side="left", padx=2)
        flat_button(tools, "手动", self._manual, "ghost", 8).pack(side="left", padx=2)
        if keys:
            flat_button(tools, "清除", self._clear, "ghost", 8).pack(side="left", padx=2)

        if keys:
            var = tk.BooleanVar(value=bool(action.get("hold")))
            check = tk.Checkbutton(
                self.inner, text="按住不放（按下时保持，松开才释放）", variable=var,
                bg="#fafbfc", fg=SUB, activebackground="#fafbfc", font=font(9),
                selectcolor="#ffffff", bd=0, highlightthickness=0, cursor="hand2",
                command=lambda: self.app.change_action(
                    self.preset_id, self.field, {**action, "hold": bool(var.get())}),
            )
            check.pack(anchor="w", pady=(5, 0))

    def _capture(self):
        self.app.start_capture(self.preset_id, self.field)

    def _manual(self):
        preset = self.app.preset_by_id(self.preset_id)
        action = (preset or {}).get(self.field, {})
        initial = "+".join(action.get("keys") or [])
        ManualDialog(self.app, initial, lambda keys: self.app.set_action_keys(self.preset_id, self.field, keys))

    def _clear(self):
        self.app.change_action(self.preset_id, self.field, {"keys": [], "hold": False})


# ── 主程序 ────────────────────────────────────────────────────────────────

class App(tk.Tk):
    def __init__(self):
        setup_dpi()
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1020x780")
        self.minsize(920, 680)
        self.configure(bg=BG)
        icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
        if os.path.exists(icon):
            try:
                self.iconbitmap(icon)
            except Exception:
                pass

        self.path = core.config_path()
        self.config = core.load_config(self.path)
        self.engine = core.Engine(self.path)
        self.engine.on_message = self._on_engine_message
        self.queue = queue.Queue()
        self.capture_target = None
        self.capture_dialog = None
        self.save_job = None
        self.last_event = None
        self.legacy_pids = []
        self.editing_id = self.config["activePresetId"]
        self._build_ui()
        self._refresh_all()
        self.engine.start()
        self.after(80, self._pump)
        self.after(300, self._check_legacy_async)
        self.after(250, self._ensure_visible)
        self.after(400, self._hide_tk_monitor)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _ensure_visible(self):
        try:
            if self.state() != "normal":
                self.state("normal")
            self.deiconify()
            self.lift()
        except Exception:
            pass

    def _hide_tk_monitor(self):
        """Tk 8.6 在部分 Windows/DPI 环境会多出一个空的 TtkMonitorWindow，隐藏它。"""
        try:
            for name in self.tk.call("winfo", "children", "."):
                name = str(name)
                try:
                    title = str(self.tk.call("wm", "title", name))
                except Exception:
                    continue
                if "TtkMonitorWindow" in title:
                    self.tk.call("wm", "withdraw", name)
        except Exception:
            pass
        self.after(1500, self._hide_tk_monitor)

    # -- 基础 ---------------------------------------------------------------
    def preset_by_id(self, preset_id):
        return next((p for p in self.config["presets"] if p["id"] == preset_id), None)

    def editing_preset(self):
        return self.preset_by_id(self.editing_id) or self.config["presets"][0]

    def active_preset(self):
        return self.preset_by_id(self.config["activePresetId"]) or self.config["presets"][0]

    def mutate(self, fn, save=True):
        self.config = copy.deepcopy(self.config)
        fn(self.config)
        if save:
            self.schedule_save()

    def schedule_save(self):
        if self.save_job:
            self.after_cancel(self.save_job)
        self.save_job = self.after(350, self.save_now)

    def save_now(self):
        self.save_job = None
        self.config = core.save_config(self.config, self.path)
        self.engine.set_config(self.config)
        self.status_var.set("已保存 " + time.strftime("%H:%M:%S"))

    # -- 引擎消息 -----------------------------------------------------------
    def _on_engine_message(self, message):
        self.queue.put(message)

    def _pump(self):
        try:
            while True:
                message = self.queue.get_nowait()
                self._handle_message(message)
        except queue.Empty:
            pass
        except Exception:
            pass
        self.after(80, self._pump)

    def _handle_message(self, message):
        kind = message.get("type")
        if kind == "event":
            self.last_event = message
            self._update_status_line()
        elif kind == "captured":
            self._finish_capture(message.get("keys") or [])
        elif kind == "capture_timeout":
            self._close_capture()
            self.status_var.set(message.get("message") or "没有检测到按键")
        elif kind == "capture_state" and not message.get("active"):
            self._close_capture()
        elif kind == "error":
            self.status_var.set("引擎提示：" + str(message.get("message") or ""))
        elif kind == "legacy":
            pids = message.get("pids") or []
            self.legacy_pids = pids
            if pids and not self.legacy_bar.winfo_ismapped():
                self.legacy_bar.pack(fill="x", side="bottom")
            elif not pids and self.legacy_bar.winfo_ismapped():
                self.legacy_bar.pack_forget()

    def _update_status_line(self):
        event = self.last_event
        if not event:
            self.event_var.set("尚无触发")
            return
        names = {
            "combo": "组合按下", "combo-end": "组合释放", "tap": "单键点按",
            "hold-start": "单键按住", "hold-end": "单键释放",
        }
        keys = event.get("keys") or []
        suffix = (" · " + " + ".join(key_label(k) for k in keys)) if keys else ""
        preset = (event.get("preset") or {}).get("name") or ""
        self.event_var.set(f"{names.get(event.get('kind'), event.get('kind'))}{suffix}  {preset}")

    # -- 录制 ---------------------------------------------------------------
    def start_capture(self, preset_id, field):
        self.capture_target = (preset_id, field)
        self.capture_dialog = CaptureDialog(self, self.cancel_capture)
        self.engine.begin_capture()

    def cancel_capture(self):
        self.engine.cancel_capture()
        self._close_capture()

    def _close_capture(self):
        dialog = getattr(self, "capture_dialog", None)
        self.capture_dialog = None
        self.capture_target = None
        if dialog is not None:
            try:
                dialog.close()
            except Exception:
                pass

    def _finish_capture(self, keys):
        target = self.capture_target
        self._close_capture()
        if not target or not keys:
            return
        preset_id, field = target
        self.change_action(preset_id, field, {"keys": list(keys), "hold": self._current_hold(preset_id, field)})
        self.status_var.set("已录制：" + " + ".join(key_label(k) for k in keys))

    def _current_hold(self, preset_id, field):
        preset = self.preset_by_id(preset_id)
        action = (preset or {}).get(field) or {}
        return bool(action.get("hold"))

    def set_action_keys(self, preset_id, field, keys):
        self.change_action(preset_id, field, {"keys": list(keys), "hold": self._current_hold(preset_id, field)})

    # -- 配置操作 -----------------------------------------------------------
    def change_action(self, preset_id, field, action):
        def apply(cfg):
            preset = next((p for p in cfg["presets"] if p["id"] == preset_id), None)
            if preset:
                preset[field] = {"keys": list(action.get("keys") or []), "hold": bool(action.get("hold"))}
        self.mutate(apply)
        self._refresh_editor()
        self._refresh_presets()

    def change_side(self, field, value):
        preset = self.editing_preset()
        other = "side2" if field == "side1" else "side1"

        def apply(cfg):
            target = next((p for p in cfg["presets"] if p["id"] == preset["id"]), None)
            if not target:
                return
            if target[other] == value:
                target[other] = target[field]
            target[field] = value
        self.mutate(apply)
        self._refresh_all()

    def add_preset(self):
        index = len(self.config["presets"]) + 1
        while any(p["name"] == f"预设 {index}" for p in self.config["presets"]):
            index += 1
        preset_id = f"preset-{int(time.time() * 1000):x}"
        preset = {
            "id": preset_id, "name": f"预设 {index}", "side1": "x1", "side2": "x2",
            "action1": {"keys": [], "hold": False}, "action2": {"keys": [], "hold": False},
            "combo": {"keys": [], "hold": False},
        }

        def apply(cfg):
            cfg["presets"].append(preset)
        self.mutate(apply, save=False)
        self.editing_id = preset_id
        self.save_now()
        self._refresh_all()

    def delete_preset(self, preset_id):
        if len(self.config["presets"]) <= 1:
            self.status_var.set("至少保留一个预设")
            return
        preset = self.preset_by_id(preset_id) or {}
        dialog = ConfirmDialog(self, "删除预设", f"确定删除「{preset.get('name') or preset_id}」？")
        self.wait_window(dialog)
        if not dialog.result:
            return

        def apply(cfg):
            cfg["presets"] = [p for p in cfg["presets"] if p["id"] != preset_id]
            if cfg["activePresetId"] == preset_id:
                cfg["activePresetId"] = cfg["presets"][0]["id"]
        self.mutate(apply, save=False)
        if self.editing_id == preset_id:
            self.editing_id = self.config["presets"][0]["id"]
        self.save_now()
        self._refresh_all()

    def activate_preset(self, preset_id):
        self.mutate(lambda cfg: cfg.__setitem__("activePresetId", preset_id), save=False)
        self.save_now()
        self._refresh_all()
        self.status_var.set("已切换当前生效预设")

    def toggle_enabled(self):
        enabled = not bool(self.config.get("enabled"))

        def apply(cfg):
            cfg["enabled"] = enabled
        self.mutate(apply, save=False)
        self.save_now()
        self._refresh_header()

    def simulate(self):
        preset = self.editing_preset()
        if not (preset.get("combo") or {}).get("keys"):
            self.status_var.set("该预设没有设置组合动作")
            return
        self.engine.simulate(700, preset["id"])
        self.status_var.set("已发送一次组合动作")

    # -- 旧版脚本检测 -------------------------------------------------------
    def _check_legacy_async(self):
        def work():
            pids = []
            try:
                command = (
                    "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' or Name='python.exe'\" | "
                    "Where-Object { $_.CommandLine -match 'win_key\\.py' } | "
                    "Select-Object -ExpandProperty ProcessId"
                )
                result = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                    capture_output=True, text=True, timeout=10,
                    creationflags=0x08000000,
                )
                pids = [line.strip() for line in (result.stdout or "").splitlines() if line.strip().isdigit()]
            except Exception:
                pids = []
            self.queue.put({"type": "legacy", "pids": pids})
        threading.Thread(target=work, daemon=True).start()

    def kill_legacy(self):
        for pid in list(self.legacy_pids):
            try:
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True,
                               creationflags=0x08000000, timeout=8)
            except Exception:
                pass
        self.legacy_pids = []
        self.legacy_bar.pack_forget()
        self.status_var.set("已结束旧版 win_key.py")

    # -- UI 构建 ------------------------------------------------------------
    def _build_ui(self):
        header = tk.Frame(self, bg=CARD)
        header.pack(fill="x")
        left = tk.Frame(header, bg=CARD)
        left.pack(side="left", padx=24, pady=(16, 14))
        tk.Label(left, text="侧键宏", bg=CARD, fg=TEXT, font=font(17, True)).pack(anchor="w")
        tk.Label(
            left, text="两个侧键组合成一个按键 · 单键也能各干各的 · 多套预设 · 改动即时生效",
            bg=CARD, fg=SUB, font=font(9),
        ).pack(anchor="w", pady=(3, 0))

        right = tk.Frame(header, bg=CARD)
        right.pack(side="right", padx=24, pady=(18, 14))
        self.run_pill = Pill(right, "运行中", "ok")
        self.run_pill.pack(side="left", padx=(0, 14))
        self.enabled_var = tk.BooleanVar(value=bool(self.config.get("enabled")))
        Switch(right, self.enabled_var, self.toggle_enabled).pack(side="left")
        tk.Label(right, text="启用", bg=CARD, fg=TEXT, font=font(9)).pack(side="left", padx=(7, 0))

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x")

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        side = tk.Frame(body, bg=BG, width=286)
        side.grid(row=0, column=0, sticky="ns", padx=(18, 0), pady=16)
        side.grid_propagate(False)
        side_head = tk.Frame(side, bg=BG)
        side_head.pack(fill="x", pady=(0, 10))
        tk.Label(side_head, text="预设", bg=BG, fg=SUB, font=font(10, True)).pack(side="left")
        flat_button(side_head, "＋ 新建", self.add_preset, "primary", 8).pack(side="right")
        self.preset_scroll = ScrollFrame(side, bg=BG)
        self.preset_scroll.pack(fill="both", expand=True)

        self.editor_scroll = ScrollFrame(body, bg=BG)
        self.editor_scroll.grid(row=0, column=1, sticky="nsew", padx=(16, 18), pady=16)

        status = tk.Frame(self, bg=CARD)
        status.pack(fill="x", side="bottom")
        tk.Frame(status, bg=BORDER, height=1).pack(fill="x")
        inner = tk.Frame(status, bg=CARD)
        inner.pack(fill="x", padx=18, pady=7)
        self.status_var = tk.StringVar(value="就绪")
        self.event_var = tk.StringVar(value="尚无触发")
        tk.Label(inner, textvariable=self.status_var, bg=CARD, fg=SUB, font=font(8)).pack(side="left")
        tk.Label(inner, textvariable=self.event_var, bg=CARD, fg=MUTED, font=font(8)).pack(side="right")

        # 旧版脚本提醒条（默认隐藏）
        self.legacy_bar = tk.Frame(self, bg="#fff8e6")
        tk.Label(
            self.legacy_bar, text="检测到旧版「侧键Win」脚本正在运行，可能与本软件重复发送 Win 键。",
            bg="#fff8e6", fg=WARN, font=font(9),
        ).pack(side="left", padx=18, pady=7)
        flat_button(self.legacy_bar, "结束旧版进程", self.kill_legacy, "danger", 8).pack(side="right", padx=18)

    def _refresh_header(self):
        enabled = bool(self.config.get("enabled"))
        self.enabled_var.set(enabled)
        self.run_pill.set("运行中" if enabled else "已暂停", "ok" if enabled else "warn")

    def _refresh_all(self):
        self._refresh_header()
        self._refresh_presets()
        self._refresh_editor()

    def _refresh_presets(self):
        self.preset_scroll.clear()
        parent = self.preset_scroll.inner
        for preset in self.config["presets"]:
            active = preset["id"] == self.config["activePresetId"]
            editing = preset["id"] == self.editing_id
            row = tk.Frame(
                parent, bg=ACCENT_SOFT if active else CARD,
                highlightbackground=ACCENT if editing else BORDER, highlightthickness=1,
                cursor="hand2",
            )
            row.pack(fill="x", pady=4)

            top = tk.Frame(row, bg=row["bg"])
            top.pack(fill="x", padx=10, pady=(8, 2))
            radio = tk.Canvas(top, width=16, height=16, bg=row["bg"], highlightthickness=0, cursor="hand2")
            radio.pack(side="left")
            radio.create_oval(2, 2, 14, 14, outline=ACCENT if active else "#c6ccd4", width=1.5)
            if active:
                radio.create_oval(5, 5, 11, 11, fill=ACCENT, outline=ACCENT)
            radio.bind("<Button-1>", lambda _e, pid=preset["id"]: self.activate_preset(pid))

            name = tk.Label(top, text=preset["name"], bg=row["bg"], fg=TEXT, font=font(10, True), anchor="w")
            name.pack(side="left", padx=(6, 0), fill="x", expand=True)
            close = tk.Label(top, text="×", bg=row["bg"], fg=MUTED, font=font(11), cursor="hand2")
            close.pack(side="right")
            close.bind("<Button-1>", lambda _e, pid=preset["id"]: self.delete_preset(pid))

            summary = self._preset_summary(preset)
            sub = tk.Label(
                row, text=summary, bg=row["bg"], fg=SUB, font=font(8), anchor="w",
                justify="left", wraplength=230,
            )
            sub.pack(fill="x", padx=(32, 10), pady=(0, 8))

            for widget in (row, top, name, sub):
                widget.bind("<Button-1>", lambda _e, pid=preset["id"]: self._select_preset(pid))

    def _select_preset(self, preset_id):
        if self.editing_id == preset_id:
            return
        self.editing_id = preset_id
        self._refresh_presets()
        self._refresh_editor()

    def _preset_summary(self, preset):
        side1 = SIDE_SHORT.get(preset["side1"], preset["side1"])
        side2 = SIDE_SHORT.get(preset["side2"], preset["side2"])
        combo = preset.get("combo") or {}
        combo_text = (chord_label(combo) + ("（按住）" if combo.get("hold") else "（点按）")) if combo.get("keys") else "组合未设置"
        extras = []
        if (preset.get("action1") or {}).get("keys"):
            extras.append(f"{side1} 单键 → {chord_label(preset['action1'])}")
        if (preset.get("action2") or {}).get("keys"):
            extras.append(f"{side2} 单键 → {chord_label(preset['action2'])}")
        return f"{side1} + {side2} → {combo_text}" + ((" · " + " · ".join(extras)) if extras else "")

    def _refresh_editor(self):
        self.editor_scroll.clear()
        parent = self.editor_scroll.inner
        preset = self.editing_preset()
        active = preset["id"] == self.config["activePresetId"]
        side1 = SIDE_SHORT.get(preset["side1"], preset["side1"])
        side2 = SIDE_SHORT.get(preset["side2"], preset["side2"])

        # 卡片 1：基本
        card = Card(parent, "预设设置")
        card.pack(fill="x", pady=(0, 12))
        head = tk.Frame(card.body, bg=CARD)
        head.pack(fill="x")
        if active:
            Pill(head, "当前生效", "ok").pack(side="right")
        else:
            flat_button(head, "设为当前生效", lambda: self.activate_preset(preset["id"]), "ghost", 8).pack(side="right")
        tk.Label(head, text=preset["name"], bg=CARD, fg=TEXT, font=font(12, True)).pack(side="left")

        form = tk.Frame(card.body, bg=CARD)
        form.pack(fill="x", pady=(10, 0))
        tk.Label(form, text="预设名称", bg=CARD, fg=SUB, font=font(9)).grid(row=0, column=0, sticky="w")
        name_var = tk.StringVar(value=preset["name"])
        entry = tk.Entry(
            form, textvariable=name_var, font=font(10), bg="#f7f8fa", fg=TEXT, relief="flat",
            highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
        )
        entry.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 10), ipady=5)
        form.grid_columnconfigure(0, weight=1)
        form.grid_columnconfigure(1, weight=1)

        def name_changed(*_args):
            value = name_var.get()

            def apply(cfg):
                target = next((p for p in cfg["presets"] if p["id"] == preset["id"]), None)
                if target:
                    target["name"] = value
            self.mutate(apply)
            self._refresh_presets()
        name_var.trace_add("write", name_changed)

        tk.Label(form, text="侧键 1", bg=CARD, fg=SUB, font=font(9)).grid(row=2, column=0, sticky="w")
        tk.Label(form, text="侧键 2", bg=CARD, fg=SUB, font=font(9)).grid(row=2, column=1, sticky="w", padx=(10, 0))
        combo1 = ttk.Combobox(
            form, values=[SIDE_LABELS[s] for s in core.SIDES], state="readonly", font=font(10),
        )
        combo1.set(SIDE_LABELS[preset["side1"]])
        combo1.grid(row=3, column=0, sticky="ew", pady=(4, 0), ipady=3)
        combo2 = ttk.Combobox(
            form, values=[SIDE_LABELS[s] for s in core.SIDES], state="readonly", font=font(10),
        )
        combo2.set(SIDE_LABELS[preset["side2"]])
        combo2.grid(row=3, column=1, sticky="ew", padx=(10, 0), pady=(4, 0), ipady=3)
        combo1.bind("<<ComboboxSelected>>", lambda _e: self.change_side("side1", core.SIDES[combo1.current()]))
        combo2.bind("<<ComboboxSelected>>", lambda _e: self.change_side("side2", core.SIDES[combo2.current()]))

        # 卡片 2：两键组合
        card = Card(
            parent, f"两键组合：{side1} + {side2}",
            "两个侧键同时按住时触发。勾选「按住不放」= 按住期间保持按键（例如 Win，可以继续接 Win+R / Win+E）；不勾选 = 触发一次点按。",
        )
        card.pack(fill="x", pady=(0, 12))
        ActionRow(card.body, self, preset["id"], "combo").pack(fill="x")
        row = tk.Frame(card.body, bg=CARD)
        row.pack(fill="x", pady=(9, 0))
        flat_button(row, "试发组合动作", self.simulate, "ghost", 8).pack(side="left")
        tk.Label(row, text="会真的发送一次按键", bg=CARD, fg=MUTED, font=font(8)).pack(side="left", padx=8)
        if self.last_event:
            tk.Label(row, text="上次触发：" + (self.last_event.get("kind") or ""), bg=CARD, fg=MUTED, font=font(8)).pack(
                side="left", padx=10)

        # 卡片 3：单键
        card = Card(
            parent, "单键动作（可选）",
            f"只按其中一个侧键时触发。若两个键在判定窗口（当前 {self.config['options']['individualDelayMs']} ms）内同时按下，单键动作会被取消，只执行组合动作。",
        )
        card.pack(fill="x", pady=(0, 12))
        ActionRow(card.body, self, preset["id"], "action1", f"只按 {side1}").pack(fill="x", pady=(0, 8))
        ActionRow(card.body, self, preset["id"], "action2", f"只按 {side2}").pack(fill="x")

        # 卡片 4：全局
        card = Card(parent, "全局设置")
        card.pack(fill="x", pady=(0, 12))
        grid = tk.Frame(card.body, bg=CARD)
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)
        tk.Label(grid, text="单键判定窗口（毫秒）", bg=CARD, fg=SUB, font=font(9)).grid(row=0, column=0, sticky="w")
        delay_var = tk.StringVar(value=str(self.config["options"]["individualDelayMs"]))
        spin = tk.Spinbox(
            grid, from_=0, to=2000, increment=10, textvariable=delay_var, font=font(10),
            bg="#f7f8fa", fg=TEXT, relief="flat", highlightthickness=1,
            highlightbackground=BORDER, highlightcolor=ACCENT, buttonbackground="#eef0f3",
        )
        spin.grid(row=1, column=0, sticky="ew", pady=(4, 0), ipady=4, padx=(0, 10))
        tk.Label(
            grid, text="越小越灵敏，也越容易把“想按组合”误判成单击。建议 120–220。",
            bg=CARD, fg=MUTED, font=font(8), wraplength=300, justify="left",
        ).grid(row=2, column=0, sticky="w", pady=(4, 0))

        def delay_changed(*_args):
            try:
                value = max(0, min(2000, int(float(delay_var.get()))))
            except Exception:
                return

            def apply(cfg):
                cfg["options"]["individualDelayMs"] = value
            self.mutate(apply)
        delay_var.trace_add("write", delay_changed)

        status_box = tk.Frame(grid, bg=CARD)
        status_box.grid(row=0, column=1, rowspan=3, sticky="nw", padx=(14, 0))
        tk.Label(status_box, text="引擎", bg=CARD, fg=SUB, font=font(9)).pack(anchor="w")
        tk.Label(
            status_box, text=f"Python {sys.version.split()[0]} · 全局钩子已启动",
            bg=CARD, fg=TEXT, font=font(9),
        ).pack(anchor="w", pady=(4, 2))
        tk.Label(
            status_box, text="配置文件：" + self.path, bg=CARD, fg=MUTED, font=font(8),
            wraplength=300, justify="left",
        ).pack(anchor="w")
        flat_button(status_box, "打开配置文件夹", self._open_config_dir, "ghost", 8).pack(anchor="w", pady=(6, 0))

        # 卡片 5：说明
        card = Card(parent, "说明")
        card.pack(fill="x", pady=(0, 20))
        tips = [
            "第一个预设「侧键 Win」保持原版行为：两个侧键同时按住 = 按住 Win 键，松开任一键 = 释放。",
            "侧键原本的后退 / 前进仍会由鼠标驱动发送，本软件只负责“额外”发送配置的按键。",
            "关闭本窗口即退出并释放所有按住的按键；最小化后仍在后台运行。",
            "不修改注册表、不安装驱动；配置保存在 %APPDATA%\\SideKeyWin\\config.json。",
        ]
        for tip in tips:
            tk.Label(
                card.body, text="• " + tip, bg=CARD, fg=SUB, font=font(8), anchor="w",
                justify="left", wraplength=640,
            ).pack(fill="x", pady=1)

    def _open_config_dir(self):
        try:
            os.startfile(os.path.dirname(self.path))
        except Exception:
            pass

    # -- 关闭 ---------------------------------------------------------------
    def _on_close(self):
        try:
            if self.save_job:
                self.after_cancel(self.save_job)
            self.save_now()
        except Exception:
            pass
        try:
            self._close_capture()
            self.engine.stop()
        except Exception:
            pass
        self.destroy()


def acquire_single_instance():
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "Local\\SideKeyWin_SingleInstance")
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle


def main():
    mutex = acquire_single_instance()
    if mutex is None:
        ctypes.windll.user32.MessageBoxW(0, "侧键宏已经在运行。", "侧键宏", 0x40)
        return
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()

