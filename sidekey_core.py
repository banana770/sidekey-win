#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sidekey_core.py — 鼠标侧键宏引擎（pynput 全局钩子）。

供 sidekey_app.pyw（Tkinter 桌面界面）使用；引擎只负责全局鼠标/键盘监听、
组合键状态机与按键注入，界面通过回调接收事件。

配置（%APPDATA%\\SideKeyWin\\config.json）：
    {
      "enabled": true,
      "activePresetId": "preset-win",
      "options": { "individualDelayMs": 160 },
      "presets": [{
        "id": "preset-win", "name": "侧键 Win",
        "side1": "x1", "side2": "x2",
        "action1": { "keys": [], "hold": false },
        "action2": { "keys": [], "hold": false },
        "combo":   { "keys": ["win"], "hold": true }
      }]
    }

语义：
    - 两个侧键“同时按住” -> 触发 combo（hold=true 时按住期间一直保持，松开任一键释放）；
    - 只按一个侧键 -> 在 individualDelayMs 判定窗口后触发它自己的 action
      （窗口内另一个键也按下，则取消单键动作，只走 combo）；
    - action.hold 对单键动作同样有效（按住侧键期间保持，松开释放）。

设计约束：
    - 绝不吞掉鼠标事件（不 suppress），侧键原本的后退/前进行为仍由系统处理；
    - 注入按键前先释放自己按住的所有键，配置更新/退出时也先释放，避免卡键；
    - 不写 PID 文件，进程存活状态由界面自己掌握。
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time

VERSION = "1.0.0"

# ── 按键名表 ────────────────────────────────────────────────────────────────

MOD_NAMES = ("ctrl", "win", "alt", "shift")

# 友好名 -> pynput Key 枚举属性名
SPECIAL_KEY_ATTR = {
    "esc": "esc",
    "tab": "tab",
    "enter": "enter",
    "space": "space",
    "backspace": "backspace",
    "delete": "delete",
    "insert": "insert",
    "home": "home",
    "end": "end",
    "pageup": "page_up",
    "pagedown": "page_down",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "caps_lock": "caps_lock",
    "num_lock": "num_lock",
    "scroll_lock": "scroll_lock",
    "print_screen": "print_screen",
    "pause": "pause",
    "menu": "menu",
    "media_play_pause": "media_play_pause",
    "media_next": "media_next",
    "media_prev": "media_previous",
    "media_stop": "media_stop",
    "volume_up": "media_volume_up",
    "volume_down": "media_volume_down",
    "volume_mute": "media_volume_mute",
}

# pynput 没有 browser_* 枚举，用 Windows 虚拟键码直接发
EXTRA_VK = {
    "browser_back": 0xA6,
    "browser_forward": 0xA7,
    "browser_refresh": 0xA8,
    "browser_stop": 0xA9,
    "browser_search": 0xAA,
    "browser_favorites": 0xAB,
    "browser_home": 0xAC,
    "launch_mail": 0xB4,
    "launch_media": 0xB5,
    "launch_app1": 0xB6,
    "launch_app2": 0xB7,
}

# 标点符号友好名 -> 字符；反向表用于录制
PUNCT_CHAR = {
    "minus": "-",
    "equal": "=",
    "comma": ",",
    "period": ".",
    "slash": "/",
    "backslash": "\\",
    "semicolon": ";",
    "quote": "'",
    "left_bracket": "[",
    "right_bracket": "]",
    "grave": "`",
}
CHAR_PUNCT = {v: k for k, v in PUNCT_CHAR.items()}

ALL_KEY_NAMES = set(SPECIAL_KEY_ATTR) | set(EXTRA_VK) | set(PUNCT_CHAR) | set(MOD_NAMES)
ALL_KEY_NAMES |= set("abcdefghijklmnopqrstuvwxyz") | set("0123456789")
ALL_KEY_NAMES |= {"f%d" % i for i in range(1, 25)}

SIDE_NAMES = ("x1", "x2", "middle", "left", "right")


def _import_pynput():
    """延迟导入，import 失败时给出可读错误（宿主会原样展示）。"""
    try:
        from pynput import keyboard, mouse  # noqa: F401
        from pynput.keyboard import Controller, Key, KeyCode  # noqa: F401
    except Exception as exc:  # pragma: no cover - 仅运行环境缺失时走到
        sys.stderr.write(
            "IMPORT_FAILED: 无法导入 pynput（%s）。请在该 Python 环境执行: pip install pynput\n"
            % exc
        )
        raise


_import_pynput()
from pynput import keyboard, mouse  # noqa: E402
from pynput.keyboard import Controller, Key, KeyCode  # noqa: E402


# ── 键名解析 / 反解 ─────────────────────────────────────────────────────────

_REVERSE_SPECIAL = {v: k for k, v in SPECIAL_KEY_ATTR.items()}
_REVERSE_SPECIAL.update({
    "media_volume_up": "volume_up",
    "media_volume_down": "volume_down",
    "media_volume_mute": "volume_mute",
    "media_previous": "media_prev",
})


def resolve_key(name):
    """友好名 -> pynput 可注入对象；未知名返回 None。"""
    name = str(name or "").strip().lower()
    if name in ("win", "cmd", "super", "meta"):
        return Key.cmd
    if name == "ctrl":
        return Key.ctrl
    if name == "alt":
        return Key.alt
    if name == "shift":
        return Key.shift
    if name in SPECIAL_KEY_ATTR:
        return getattr(Key, SPECIAL_KEY_ATTR[name], None)
    if name in EXTRA_VK:
        return KeyCode.from_vk(EXTRA_VK[name])
    if name in PUNCT_CHAR:
        return KeyCode.from_char(PUNCT_CHAR[name])
    if len(name) == 1 and (name.isalpha() or name.isdigit()):
        return KeyCode.from_char(name)
    if name.startswith("f") and name[1:].isdigit() and 1 <= int(name[1:]) <= 24:
        return KeyCode.from_vk(0x70 + int(name[1:]) - 1)  # VK_F1 = 0x70
    return None


def canon_key(key):
    """pynput 回调收到的 key -> 友好名；不认识的返回 None。"""
    if key is None:
        return None
    if isinstance(key, KeyCode):
        ch = getattr(key, "char", None)
        if ch:
            low = ch.lower()
            if low.isalpha() or low.isdigit():
                return low
            return CHAR_PUNCT.get(ch)
        vk = getattr(key, "vk", None)
        if vk:
            for name, code in EXTRA_VK.items():
                if code == vk:
                    return name
            if 0x70 <= vk <= 0x87:
                return "f%d" % (vk - 0x70 + 1)
        return None
    name = getattr(key, "name", None)
    if name is None:
        return None
    if name in ("ctrl_l", "ctrl_r"):
        return "ctrl"
    if name in ("shift_l", "shift_r"):
        return "shift"
    if name in ("alt_l", "alt_r", "alt_gr"):
        return "alt"
    if name in ("cmd", "cmd_l", "cmd_r"):
        return "win"
    if name in _REVERSE_SPECIAL:
        return _REVERSE_SPECIAL[name]
    if name in ALL_KEY_NAMES:
        return name
    return None


def clean_keys(raw):
    """配置里的按键数组 -> 去重后的友好名列表（最多 4 个）。"""
    out = []
    if not isinstance(raw, list):
        return out
    for item in raw[:4]:
        if not isinstance(item, str):
            continue
        key = item.strip().lower()
        if key and key in ALL_KEY_NAMES and key not in out:
            out.append(key)
    return out


# ── 配置 ────────────────────────────────────────────────────────────────────

SIDES = ("x1", "x2", "middle", "left", "right")
APP_NAME = "侧键宏"


def default_config():
    return {
        "version": 1,
        "enabled": True,
        "activePresetId": "preset-win",
        "options": {"individualDelayMs": 160},
        "presets": [
            {
                "id": "preset-win",
                "name": "侧键 Win",
                "side1": "x1",
                "side2": "x2",
                "action1": {"keys": [], "hold": False},
                "action2": {"keys": [], "hold": False},
                "combo": {"keys": ["win"], "hold": True},
            }
        ],
    }


def _clamp(value, low, high, fallback):
    try:
        number = int(float(value))
    except Exception:
        return fallback
    return max(low, min(high, number))


def _clean_action(raw):
    data = raw if isinstance(raw, dict) else {}
    return {"keys": clean_keys(data.get("keys")), "hold": bool(data.get("hold"))}


def _clean_preset(raw, index):
    data = raw if isinstance(raw, dict) else {}
    side1 = data.get("side1") if data.get("side1") in SIDES else "x1"
    side2 = data.get("side2") if data.get("side2") in SIDES else "x2"
    if side2 == side1:
        side2 = next((side for side in SIDES if side != side1), "x2")
    name = str(data.get("name") or "").replace("\r", " ").replace("\n", " ").strip()[:40]
    return {
        "id": str(data.get("id") or f"preset-{index + 1}")[:64],
        "name": name or f"预设 {index + 1}",
        "side1": side1,
        "side2": side2,
        "action1": _clean_action(data.get("action1")),
        "action2": _clean_action(data.get("action2")),
        "combo": _clean_action(data.get("combo")),
    }


def sanitize_config(raw):
    data = raw if isinstance(raw, dict) else {}
    presets = []
    seen = set()
    for index, item in enumerate((data.get("presets") or [])[:30]):
        preset = _clean_preset(item, index)
        base = preset["id"]
        suffix = 2
        while preset["id"] in seen:
            preset["id"] = f"{base}-{suffix}"
            suffix += 1
        seen.add(preset["id"])
        presets.append(preset)
    if not presets:
        presets = [_clean_preset(default_config()["presets"][0], 0)]
    active = data.get("activePresetId")
    if active not in seen:
        active = presets[0]["id"]
    options = data.get("options") if isinstance(data.get("options"), dict) else {}
    return {
        "version": 1,
        "enabled": data.get("enabled") is not False,
        "activePresetId": active,
        "options": {"individualDelayMs": _clamp(options.get("individualDelayMs"), 0, 2000, 160)},
        "presets": presets,
    }


def config_dir():
    override = os.environ.get("SIDEKEY_HOME")
    if override:
        return override
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "SideKeyWin")


def config_path():
    return os.path.join(config_dir(), "config.json")


def load_config(path=None):
    path = path or config_path()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return sanitize_config(json.load(handle))
    except FileNotFoundError:
        config = default_config()
        save_config(config, path)
        return config
    except Exception:
        config = default_config()
        try:
            save_config(config, path)
        except Exception:
            pass
        return config


def save_config(config, path=None):
    path = path or config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    config = sanitize_config(config)
    temp = f"{path}.tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(config, handle, ensure_ascii=False, indent=2)
    os.replace(temp, path)
    return config


# ── 引擎 ────────────────────────────────────────────────────────────────────

class Engine:
    def __init__(self, config_path, dry_run=False, use_hooks=True):
        self.config_path = config_path
        self.dry_run = dry_run
        self.use_hooks = use_hooks
        self.config = None
        self.config_mtime = 0
        self.lock = threading.RLock()
        self.generation = 0
        self.down = set()
        self.combo_active = False
        self.combo_held = []
        self.individual_held = {}
        self.timers = []
        self.capture = None
        self.capture_timeout = None
        self._injecting = False
        # 自注入保护窗口：pynput 的键盘回调可能晚于 press() 返回，
        # 单靠 _injecting 布尔量会把自己的注入录进“录制”里。
        self.inject_guard_until = 0.0
        self.kbd = None if dry_run else Controller()
        self.listeners = []
        self.stop_event = threading.Event()
        self.started_at = time.time()
        self.last_status = 0.0
        self.last_error = ""

    # -- 输出（GUI 回调；不再走 stdout） -------------------------------------
    def emit(self, obj):
        callback = getattr(self, "on_message", None)
        if callback is None:
            return
        try:
            callback(obj)
        except Exception:
            pass

    def warn(self, message):
        msg = str(message)
        self.last_error = msg
        self.emit({"type": "error", "message": msg, "at": time.time()})

    # -- 配置 ---------------------------------------------------------------
    def reload_config(self, force=False):
        try:
            st = os.stat(self.config_path)
            mtime = st.st_mtime_ns
        except OSError:
            mtime = 0
        if not force and mtime and mtime == self.config_mtime:
            return
        try:
            with open(self.config_path, "r", encoding="utf-8") as fh:
                cfg = json.load(fh)
        except Exception as exc:
            self.warn("配置读取失败: %s" % exc)
            return
        with self.lock:
            self.reset_output()
            self.config = cfg
            self.config_mtime = mtime
            self.generation += 1
        preset = self.active_preset()
        self.emit({
            "type": "status",
            "enabled": bool(cfg.get("enabled")),
            "preset": {"id": preset.get("id"), "name": preset.get("name")} if preset else None,
            "loadedAt": time.time(),
            "version": VERSION,
            "dryRun": self.dry_run,
        })

    def active_preset(self):
        cfg = self.config or {}
        if not cfg.get("enabled"):
            return None
        presets = cfg.get("presets")
        if not isinstance(presets, list) or not presets:
            return None
        preset = None
        active_id = cfg.get("activePresetId")
        for item in presets:
            if isinstance(item, dict) and item.get("id") == active_id:
                preset = item
                break
        if preset is None:
            preset = presets[0] if isinstance(presets[0], dict) else None
        if not preset:
            return None
        side1, side2 = preset.get("side1"), preset.get("side2")
        if side1 not in SIDE_NAMES or side2 not in SIDE_NAMES or side1 == side2:
            return None
        return preset

    def delay_ms(self):
        try:
            value = int((self.config or {}).get("options", {}).get("individualDelayMs", 160))
        except Exception:
            value = 160
        return max(0, min(2000, value))

    # -- 注入 ---------------------------------------------------------------
    def _press_raw(self, name):
        key = resolve_key(name)
        if key is None:
            self.warn("无法识别的按键: %s" % name)
            return False
        if self.dry_run:
            return True
        self._injecting = True
        self.inject_guard_until = time.time() + 0.25
        try:
            self.kbd.press(key)
            return True
        except Exception as exc:
            self.warn("发送按键失败 %s: %s" % (name, exc))
            return False
        finally:
            self._injecting = False

    def _release_raw(self, name):
        key = resolve_key(name)
        if key is None or self.dry_run:
            return
        self._injecting = True
        self.inject_guard_until = time.time() + 0.25
        try:
            self.kbd.release(key)
        except Exception:
            pass
        finally:
            self._injecting = False

    def press_keys(self, keys):
        held = []
        for name in keys:
            if self._press_raw(name):
                held.append(name)
            else:
                break
        return held

    def release_keys(self, keys):
        for name in reversed(list(keys)):
            self._release_raw(name)

    def tap_keys(self, keys):
        held = self.press_keys(keys)
        time.sleep(0.02)
        self.release_keys(held)

    # -- 状态机 -------------------------------------------------------------
    def _cancel_timers(self):
        for timer in self.timers:
            try:
                timer.cancel()
            except Exception:
                pass
        self.timers = []

    def _release_individual(self, button=None):
        targets = [button] if button is not None else list(self.individual_held)
        for btn in targets:
            keys = self.individual_held.pop(btn, None)
            if keys:
                self.release_keys(keys)

    def reset_output(self):
        self._cancel_timers()
        self._release_individual()
        if self.combo_held:
            self.release_keys(self.combo_held)
            self.combo_held = []
        self.combo_active = False
        self.down.clear()

    def _action_for(self, preset, button):
        field = "action1" if button == preset.get("side1") else "action2"
        action = preset.get(field)
        return action if isinstance(action, dict) else {}

    def _schedule_individual(self, preset, button):
        action = self._action_for(preset, button)
        keys = clean_keys(action.get("keys"))
        if not keys:
            return
        combo = preset.get("combo") if isinstance(preset.get("combo"), dict) else {}
        combo_keys = clean_keys(combo.get("keys"))
        delay = 0 if not combo_keys else self.delay_ms()
        generation = self.generation
        if action.get("hold"):
            if not combo_keys:
                self._activate_individual_hold(button, action, generation)
            else:
                timer = threading.Timer(
                    delay / 1000.0,
                    self._activate_individual_hold,
                    args=(button, action, generation),
                )
                self._start_timer(timer)
        else:
            timer = threading.Timer(
                delay / 1000.0,
                self._tap_individual,
                args=(preset, button, action, generation),
            )
            self._start_timer(timer)

    def _start_timer(self, timer):
        timer.daemon = True
        self.timers.append(timer)
        timer.start()

    def _alive(self, generation):
        return generation == self.generation and not self.stop_event.is_set()

    def _activate_individual_hold(self, button, action, generation):
        with self.lock:
            if not self._alive(generation) or button not in self.down or self.combo_active:
                return
            keys = clean_keys(action.get("keys"))
            held = self.press_keys(keys)
            if held:
                self.individual_held[button] = held
                self.emit_event("hold-start", button, held)

    def _tap_individual(self, preset, button, action, generation):
        with self.lock:
            if not self._alive(generation) or self.combo_active:
                return
            keys = clean_keys(action.get("keys"))
            if not keys:
                return
        self.tap_keys(keys)
        self.emit_event("tap", button, keys, preset)

    def emit_event(self, kind, button, keys, preset=None):
        preset = preset or self.active_preset() or {}
        self.emit({
            "type": "event",
            "kind": kind,
            "button": button,
            "keys": list(keys),
            "preset": {"id": preset.get("id"), "name": preset.get("name")},
            "at": time.time(),
        })

    def on_button(self, button, pressed):
        if button not in SIDE_NAMES:
            return
        with self.lock:
            if self.stop_event.is_set():
                return
            # 录制期间不执行任何宏动作：否则用户按键会被组合逻辑“截胡”，
            # 录制到的可能是我们自己注入的键。
            if self.capture is not None:
                return
            preset = self.active_preset()
            if not preset:
                return
            side1, side2 = preset.get("side1"), preset.get("side2")
            if button not in (side1, side2):
                return
            if pressed:
                self.down.add(button)
                both = side1 in self.down and side2 in self.down
                if both:
                    self._cancel_timers()
                    self._release_individual()
                    combo = preset.get("combo") if isinstance(preset.get("combo"), dict) else {}
                    combo_keys = clean_keys(combo.get("keys"))
                    if combo_keys and not self.combo_active:
                        self.combo_active = True
                        if combo.get("hold"):
                            self.combo_held = self.press_keys(combo_keys)
                        else:
                            self.tap_keys(combo_keys)
                        self.emit_event("combo", button, combo_keys, preset)
                else:
                    self._schedule_individual(preset, button)
            else:
                self.down.discard(button)
                both = side1 in self.down and side2 in self.down
                if self.combo_active and not both:
                    self.combo_active = False
                    if self.combo_held:
                        self.release_keys(self.combo_held)
                        self.combo_held = []
                    self.emit_event("combo-end", button, [], preset)
                if button in self.individual_held:
                    self._release_individual(button)
                    self.emit_event("hold-end", button, [], preset)

    def on_click(self, x, y, button, pressed):
        name = getattr(button, "name", None) or str(button)
        self.on_button(name, bool(pressed))

    # -- 录制 ---------------------------------------------------------------
    def begin_capture(self):
        with self.lock:
            self._cancel_capture_timer()
            self.capture = {"mods": [], "all": [], "held": [], "started": time.time()}
        self._reset_capture_timeout()
        self.emit({"type": "capture_state", "active": True})

    def _cancel_capture_timer(self):
        if self.capture_timeout is not None:
            try:
                self.capture_timeout.cancel()
            except Exception:
                pass
            self.capture_timeout = None

    def _reset_capture_timeout(self):
        self._cancel_capture_timer()

        def fire():
            with self.lock:
                if not self.capture:
                    return
                mods = list(self.capture.get("all") or [])
            if mods:
                self._finish_capture(mods)
            else:
                self.capture = None
                self.emit({"type": "capture_timeout", "message": "没有检测到按键"})

        timer = threading.Timer(10.0, fire)
        timer.daemon = True
        self.capture_timeout = timer
        timer.start()

    def cancel_capture(self, silent=False):
        with self.lock:
            self._cancel_capture_timer()
            had = self.capture is not None
            self.capture = None
        if had and not silent:
            self.emit({"type": "capture_state", "active": False, "cancelled": True})

    def _finish_capture(self, keys):
        with self.lock:
            self._cancel_capture_timer()
            self.capture = None
        self.emit({"type": "captured", "keys": list(keys), "at": time.time()})

    def on_key_press(self, key):
        if self._injecting or time.time() < self.inject_guard_until:
            return
        with self.lock:
            cap = self.capture
            if not cap:
                return
            name = canon_key(key)
            if not name:
                return
            if name in MOD_NAMES:
                if name not in cap["mods"]:
                    cap["mods"].append(name)
                if name not in cap["all"]:
                    cap["all"].append(name)
                if name not in cap["held"]:
                    cap["held"].append(name)
                self._reset_capture_timeout()
                return
            if name == "esc" and not cap["mods"]:
                self.capture = None
                self._cancel_capture_timer()
                self.emit({"type": "capture_state", "active": False, "cancelled": True})
                return
            keys = list(cap["all"]) + [name]
        self._finish_capture(keys)

    def on_key_release(self, key):
        if self._injecting or time.time() < self.inject_guard_until:
            return
        with self.lock:
            cap = self.capture
            if not cap:
                return
            name = canon_key(key)
            if name not in MOD_NAMES:
                return
            if name in cap["held"]:
                cap["held"].remove(name)
            if not cap["held"] and cap["all"]:
                keys = list(cap["all"])
            else:
                keys = None
        if keys:
            self._finish_capture(keys)

    # -- 模拟 ---------------------------------------------------------------
    def _preset_by_id(self, preset_id):
        cfg = self.config or {}
        presets = cfg.get("presets")
        if isinstance(presets, list):
            for item in presets:
                if isinstance(item, dict) and item.get("id") == preset_id:
                    return item
        return None

    def simulate(self, hold_ms=500, preset_id=None):
        """试发某个预设的组合动作（即使它不是当前生效预设）。"""
        preset = self._preset_by_id(preset_id) if preset_id else None
        if preset is None:
            preset = self.active_preset()
        if not preset:
            self.emit({"type": "error", "message": "找不到可试发的预设"})
            return
        combo = preset.get("combo") if isinstance(preset.get("combo"), dict) else {}
        keys = clean_keys(combo.get("keys"))
        if not keys:
            self.emit({"type": "error", "message": "该预设没有设置组合动作"})
            return
        side = preset.get("side2")

        def run():
            if combo.get("hold"):
                held = self.press_keys(keys)
                self.emit_event("combo", side, keys, preset)
                try:
                    time.sleep(max(0, int(hold_ms)) / 1000.0)
                finally:
                    self.release_keys(held)
                    self.emit_event("combo-end", side, [], preset)
            else:
                self.tap_keys(keys)
                self.emit_event("combo", side, keys, preset)
                self.emit_event("combo-end", side, [], preset)

        threading.Thread(target=run, daemon=True).start()

    # -- 生命周期 -----------------------------------------------------------
    def start(self):
        self.stop_event.clear()
        self.reload_config(force=True)
        if self.use_hooks:
            mouse_listener = mouse.Listener(on_click=self.on_click)
            keyboard_listener = keyboard.Listener(
                on_press=self.on_key_press,
                on_release=self.on_key_release,
            )
            mouse_listener.daemon = True
            keyboard_listener.daemon = True
            mouse_listener.start()
            keyboard_listener.start()
            self.listeners = [mouse_listener, keyboard_listener]

    def stop(self):
        self.stop_event.set()
        self.shutdown()

    def set_config(self, config):
        """GUI 侧写入新配置后立即生效（同时更新内存与 mtime 指纹）。"""
        with self.lock:
            self.config = config
            self.config_mtime = 0
            self.generation += 1
            self.reset_output()
        preset = self.active_preset()
        self.emit({
            "type": "status",
            "enabled": bool((self.config or {}).get("enabled")),
            "preset": {"id": preset.get("id"), "name": preset.get("name")} if preset else None,
            "version": VERSION,
        })

    def shutdown(self):
        with self.lock:
            self.reset_output()
            self.cancel_capture(silent=True)
        for listener in self.listeners:
            try:
                listener.stop()
            except Exception:
                pass
        self.listeners = []
