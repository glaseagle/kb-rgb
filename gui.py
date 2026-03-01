#!/usr/bin/env python3
"""
KB RGB - Per-layer keyboard lighting + macro GUI.
Usage: python gui.py

Supports two firmware modes:
  - Old VIA-C firmware: global hue/sat/brightness per layer
  - New kb_rgb firmware: per-key RGB + key/encoder macro assignment (requires reflash)
"""

import tkinter as tk
from tkinter import ttk
import json
import os
import sys
import threading
import colorsys

from via import VIAKeyboard, VIAError
from actions import (
    ACTION_NONE, ACTION_KEYCODE, ACTION_TEXT, ACTION_LAYER_SWITCH, ACTION_RGB,
    MOD_LCTL, MOD_LSFT, MOD_LALT, MOD_LGUI,
    HID_KEYS, KEY_NAMES,
    RGB_EFFECTS,
    action_label, encode_action, decode_action,
    default_action, default_actions,
)

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.json")

# ------------------------------------------------------------------ theme
BG             = "#1e1e2e"
BG_MID         = "#2a2a3d"
BG_CARD        = "#313150"
BG_CARD_ACTIVE = "#3d3d60"
FG             = "#cdd6f4"
FG_DIM         = "#6c7086"
ACCENT         = "#89b4fa"
GREEN          = "#a6e3a1"
RED_COL        = "#f38ba8"

# ------------------------------------------------------------------ LED layout
# Physical key grid → LED index mapping.
# grid[row][col] = LED index (0-11)
#
#   col:    0      1      2      3
#   row 0: LED 3 | LED 2 | LED 1 | LED 0   (top row)
#   row 1: LED 4 | LED 5 | LED 6 | LED 7   (middle row)
#   row 2: LED11 | LED10 | LED 9 | LED 8   (bottom row)
KEY_TO_LED = [
    [3,  2,  1,  0],
    [4,  5,  6,  7],
    [11, 10, 9,  8],
]
NUM_LEDS = 12


# ------------------------------------------------------------------ helpers

def hue_sat_to_hex(hue, sat, val=0.9):
    r, g, b = colorsys.hsv_to_rgb(hue / 255, sat / 255, val)
    return f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}"


def rgb_to_hex(r, g, b):
    return f"#{int(r):02x}{int(g):02x}{int(b):02x}"


def default_keys():
    """Return 12 default [r,g,b] values (dim white)."""
    return [[100, 100, 100] for _ in range(NUM_LEDS)]


# ------------------------------------------------------------------ key color picker

class KeyColorPicker(tk.Toplevel):
    """Mini popup for picking the RGB color of a single key."""

    def __init__(self, parent, led_idx, current_rgb, on_set):
        super().__init__(parent)
        self.led_idx = led_idx
        self.on_set = on_set

        self.title(f"Key color — LED {led_idx}")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.grab_set()
        self.lift()

        r, g, b = current_rgb
        self._r = tk.IntVar(value=r)
        self._g = tk.IntVar(value=g)
        self._b = tk.IntVar(value=b)
        for v in (self._r, self._g, self._b):
            v.trace_add('write', self._refresh)

        self._build()
        self._refresh()

    def _build(self):
        self._preview = tk.Canvas(self, height=56, bg="#000", highlightthickness=0)
        self._preview.pack(fill="x")

        body = tk.Frame(self, bg=BG, padx=16, pady=8)
        body.pack(fill="both", expand=True)

        for row, (lbl, var) in enumerate([("R", self._r), ("G", self._g), ("B", self._b)]):
            tk.Label(body, text=lbl, bg=BG, fg=FG_DIM, font=("Segoe UI", 9),
                     width=3, anchor="w").grid(row=row, column=0, sticky="w", pady=2)
            tk.Scale(body, variable=var, from_=0, to=255, orient="horizontal",
                     bg=BG, fg=FG, troughcolor=BG_MID, activebackground=ACCENT,
                     highlightthickness=0, relief="flat", sliderrelief="flat",
                     length=190, showvalue=False).grid(row=row, column=1, sticky="ew", padx=6)
            tk.Label(body, textvariable=var, bg=BG, fg=FG,
                     font=("Segoe UI", 9, "bold"), width=4).grid(row=row, column=2, sticky="e")
        body.columnconfigure(1, weight=1)

        btn_row = tk.Frame(body, bg=BG)
        btn_row.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        tk.Button(btn_row, text="Set", font=("Segoe UI", 10, "bold"),
                  bg=ACCENT, fg=BG, relief="flat", padx=16, pady=5,
                  command=self._apply, cursor="hand2").pack(side="left")
        tk.Button(btn_row, text="Cancel", font=("Segoe UI", 10),
                  bg=BG_MID, fg=FG, relief="flat", padx=16, pady=5,
                  command=self.destroy, cursor="hand2").pack(side="left", padx=6)

    def _refresh(self, *_):
        try:
            self._preview.configure(bg=rgb_to_hex(self._r.get(), self._g.get(), self._b.get()))
        except Exception:
            pass

    def _apply(self):
        self.on_set(self.led_idx, self._r.get(), self._g.get(), self._b.get())
        self.destroy()


# ------------------------------------------------------------------ key grid widget

class KeyGrid(tk.Frame):
    """Interactive 3×4 keyboard grid for per-key color editing."""

    def __init__(self, parent, keys, on_click, **kw):
        super().__init__(parent, bg=BG_MID, padx=4, pady=4, **kw)
        self._keys = [list(k) for k in keys]
        self._on_click = on_click
        self._btns = {}
        self._build()

    def _build(self):
        for grow, led_row in enumerate(KEY_TO_LED):
            for gcol, led_idx in enumerate(led_row):
                r, g, b = self._keys[led_idx]
                color = rgb_to_hex(r, g, b)
                btn = tk.Button(
                    self, bg=color, activebackground=color,
                    relief="solid", bd=1, width=4, height=2, cursor="hand2",
                    command=lambda i=led_idx: self._on_click(i),
                )
                btn.grid(row=grow, column=gcol, padx=2, pady=2)
                self._btns[led_idx] = btn

    def update_key(self, led_idx, r, g, b):
        self._keys[led_idx] = [r, g, b]
        color = rgb_to_hex(r, g, b)
        btn = self._btns.get(led_idx)
        if btn:
            btn.configure(bg=color, activebackground=color)

    def get_keys(self):
        return [list(k) for k in self._keys]


# ------------------------------------------------------------------ action editor popup

class ActionEditor(tk.Toplevel):
    """
    Popup for editing a single key/encoder action.
    Calls on_set(action_dict) when the user clicks Set.

    action_dict keys: type, modifier, keycode, macro_idx, text (for type=2).
    layer_names: optional list of profile name strings used by the Switch Layer panel.
    """

    def __init__(self, parent, title, action, macros, on_set, layer_names=None):
        super().__init__(parent)
        self._action = dict(action)
        self._macros = macros
        self._on_set = on_set
        self._layer_names = layer_names or []

        self.title(title)
        self.configure(bg=BG)
        self.resizable(False, False)
        self.grab_set()
        self.lift()

        self._type_var = tk.IntVar(value=self._action.get('type', ACTION_NONE))
        self._mod_ctrl  = tk.BooleanVar(value=bool(self._action.get('modifier', 0) & MOD_LCTL))
        self._mod_shift = tk.BooleanVar(value=bool(self._action.get('modifier', 0) & MOD_LSFT))
        self._mod_alt   = tk.BooleanVar(value=bool(self._action.get('modifier', 0) & MOD_LALT))
        self._mod_gui   = tk.BooleanVar(value=bool(self._action.get('modifier', 0) & MOD_LGUI))

        kc = self._action.get('keycode', 0)
        self._key_var   = tk.StringVar(value=KEY_NAMES.get(kc, '') if kc else '')

        mi = self._action.get('macro_idx', 0)
        stored_text = self._action.get('text', '')
        if not stored_text and 0 <= mi < len(self._macros):
            stored_text = self._macros[mi]
        self._text_var  = tk.StringVar(value=stored_text)

        # Switch Layer: store chosen layer index
        layer_idx = kc if self._action.get('type') == ACTION_LAYER_SWITCH else 0
        self._layer_var = tk.IntVar(value=layer_idx)

        # RGB Effect: store chosen mode number
        rgb_mode = kc if self._action.get('type') == ACTION_RGB else 1
        self._rgb_mode_var = tk.IntVar(value=rgb_mode)

        self._build()
        self._refresh_type()

    def _build(self):
        body = tk.Frame(self, bg=BG, padx=20, pady=14)
        body.pack(fill="both", expand=True)

        # Type selector — two rows of radio buttons
        tk.Label(body, text="Action type", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9)).grid(row=0, column=0, columnspan=2,
                                             sticky="w", pady=(0, 4))
        type_frame = tk.Frame(body, bg=BG)
        type_frame.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 10))
        radio_opts = [
            ("None",         ACTION_NONE),
            ("Key Combo",    ACTION_KEYCODE),
            ("Type Text",    ACTION_TEXT),
            ("Switch Layer", ACTION_LAYER_SWITCH),
            ("RGB Effect",   ACTION_RGB),
        ]
        for col, (label, val) in enumerate(radio_opts):
            tk.Radiobutton(type_frame, text=label, variable=self._type_var, value=val,
                           bg=BG, fg=FG, selectcolor=BG_MID,
                           activebackground=BG, activeforeground=FG,
                           font=("Segoe UI", 9),
                           command=self._refresh_type).grid(
                               row=0, column=col, sticky="w", padx=(0, 10))

        # ---- Key combo panel ----
        self._combo_frame = tk.Frame(body, bg=BG)
        self._combo_frame.grid(row=2, column=0, columnspan=2, sticky="ew")

        tk.Label(self._combo_frame, text="Modifiers:", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w", pady=(0, 4))
        mod_row = tk.Frame(self._combo_frame, bg=BG)
        mod_row.grid(row=0, column=1, sticky="w", padx=6)
        for lbl, var in [("Ctrl", self._mod_ctrl), ("Shift", self._mod_shift),
                          ("Alt",  self._mod_alt),  ("Win",  self._mod_gui)]:
            tk.Checkbutton(mod_row, text=lbl, variable=var,
                           bg=BG, fg=FG, selectcolor=BG_MID,
                           activebackground=BG, activeforeground=FG,
                           font=("Segoe UI", 9)).pack(side="left", padx=2)

        tk.Label(self._combo_frame, text="Key:", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", pady=(6, 2))
        tk.Entry(self._combo_frame, textvariable=self._key_var,
                 bg=BG_MID, fg=FG, insertbackground=FG,
                 relief="flat", bd=6, font=("Segoe UI", 11), width=14
                 ).grid(row=1, column=1, sticky="w", padx=6)
        tk.Label(self._combo_frame,
                 text="e.g. c, f5, enter, esc, up, vol+, mute",
                 bg=BG, fg=FG_DIM, font=("Segoe UI", 8)
                 ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 4))

        # ---- Text macro panel ----
        self._text_frame = tk.Frame(body, bg=BG)
        self._text_frame.grid(row=2, column=0, columnspan=2, sticky="ew")
        tk.Label(self._text_frame, text="Text to type:", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w", pady=(0, 4))
        text_entry = tk.Entry(self._text_frame, textvariable=self._text_var,
                              bg=BG_MID, fg=FG, insertbackground=FG,
                              relief="flat", bd=6, font=("Segoe UI", 11), width=26)
        text_entry.grid(row=1, column=0, sticky="ew")
        text_entry.bind('<KeyRelease>', self._clamp_text)
        tk.Label(self._text_frame, text="Max 24 characters", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 8)).grid(row=2, column=0, sticky="w", pady=(0, 4))

        # ---- Switch Layer panel ----
        self._layer_frame = tk.Frame(body, bg=BG)
        self._layer_frame.grid(row=2, column=0, columnspan=2, sticky="ew")
        tk.Label(self._layer_frame, text="Switch to layer:", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w", pady=(0, 6))
        layer_choices = [f"{i}  \u00b7  {name}" for i, name in enumerate(self._layer_names)] \
                        or [str(i) for i in range(8)]
        self._layer_combo = ttk.Combobox(self._layer_frame, values=layer_choices,
                                         state="readonly", width=22,
                                         font=("Segoe UI", 10))
        self._layer_combo.grid(row=1, column=0, sticky="w")
        cur = self._layer_var.get()
        if cur < len(layer_choices):
            self._layer_combo.current(cur)
        elif layer_choices:
            self._layer_combo.current(0)

        # ---- RGB Effect panel ----
        self._rgb_frame = tk.Frame(body, bg=BG)
        self._rgb_frame.grid(row=2, column=0, columnspan=2, sticky="ew")
        tk.Label(self._rgb_frame, text="Animation effect:", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w", pady=(0, 6))
        effect_names = list(RGB_EFFECTS.keys())
        self._rgb_combo = ttk.Combobox(self._rgb_frame, values=effect_names,
                                       state="readonly", width=18,
                                       font=("Segoe UI", 10))
        self._rgb_combo.grid(row=1, column=0, sticky="w")
        effect_values = list(RGB_EFFECTS.values())
        cur_mode = self._rgb_mode_var.get()
        if cur_mode in effect_values:
            self._rgb_combo.current(effect_values.index(cur_mode))
        else:
            self._rgb_combo.current(0)

        # ---- Buttons ----
        btn_row = tk.Frame(body, bg=BG)
        btn_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        tk.Button(btn_row, text="Set", font=("Segoe UI", 10, "bold"),
                  bg=ACCENT, fg=BG, relief="flat", padx=20, pady=8,
                  command=self._apply, cursor="hand2").pack(side="left")
        tk.Button(btn_row, text="Cancel", font=("Segoe UI", 10),
                  bg=BG_MID, fg=FG, relief="flat", padx=20, pady=8,
                  command=self.destroy, cursor="hand2").pack(side="left", padx=8)

    def _refresh_type(self):
        t = self._type_var.get()
        for frame in (self._combo_frame, self._text_frame,
                      self._layer_frame, self._rgb_frame):
            frame.grid_remove()
        if t == ACTION_KEYCODE:
            self._combo_frame.grid()
        elif t == ACTION_TEXT:
            self._text_frame.grid()
        elif t == ACTION_LAYER_SWITCH:
            self._layer_frame.grid()
        elif t == ACTION_RGB:
            self._rgb_frame.grid()

    def _clamp_text(self, *_):
        v = self._text_var.get()
        if len(v) > 24:
            self._text_var.set(v[:24])

    def _apply(self):
        t = self._type_var.get()
        action = default_action()
        action['type'] = t

        if t == ACTION_KEYCODE:
            mod = 0
            if self._mod_ctrl.get():  mod |= MOD_LCTL
            if self._mod_shift.get(): mod |= MOD_LSFT
            if self._mod_alt.get():   mod |= MOD_LALT
            if self._mod_gui.get():   mod |= MOD_LGUI
            action['modifier'] = mod
            key_name = self._key_var.get().strip().lower()
            action['keycode'] = HID_KEYS.get(key_name, 0)

        elif t == ACTION_TEXT:
            text = self._text_var.get()[:24]
            slot = self._action.get('macro_idx', 0)
            for i, m in enumerate(self._macros):
                if m == text:
                    slot = i
                    break
            else:
                for i, m in enumerate(self._macros):
                    if not m:
                        slot = i
                        break
            if 0 <= slot < len(self._macros):
                self._macros[slot] = text
            action['macro_idx'] = slot
            action['text'] = text

        elif t == ACTION_LAYER_SWITCH:
            action['keycode'] = self._layer_combo.current()

        elif t == ACTION_RGB:
            effect_values = list(RGB_EFFECTS.values())
            idx = self._rgb_combo.current()
            action['keycode'] = effect_values[idx] if idx >= 0 else 1

        self._on_set(action)
        self.destroy()


# ------------------------------------------------------------------ key assign grid

class KeyAssignGrid(tk.Frame):
    """3×4 grid of buttons showing action labels; click to edit an action."""

    def __init__(self, parent, actions, macros, on_change, layer_names=None, **kw):
        super().__init__(parent, bg=BG_MID, padx=4, pady=4, **kw)
        self._actions = [dict(a) for a in actions]
        self._macros = macros
        self._on_change = on_change
        self._layer_names = layer_names or []
        self._btns = {}
        self._build()

    def _build(self):
        for grow in range(3):
            for gcol in range(4):
                key_idx = grow * 4 + gcol
                btn = tk.Button(
                    self, font=("Segoe UI", 8),
                    bg=BG_CARD, fg=FG, relief="flat", bd=1,
                    width=8, height=2, cursor="hand2", wraplength=60,
                    command=lambda i=key_idx: self._edit(i),
                )
                btn.grid(row=grow, column=gcol, padx=2, pady=2)
                self._btns[key_idx] = btn
                self._refresh_btn(key_idx)

    def _refresh_btn(self, key_idx):
        btn = self._btns.get(key_idx)
        if btn:
            lbl = action_label(self._actions[key_idx])
            btn.configure(text=lbl,
                          fg=ACCENT if self._actions[key_idx].get('type', 0) != 0 else FG_DIM)

    def _edit(self, key_idx):
        def on_set(new_action):
            self._actions[key_idx] = new_action
            self._refresh_btn(key_idx)
            self._on_change()

        ActionEditor(self, f"Key {key_idx + 1} action",
                     self._actions[key_idx], self._macros, on_set,
                     layer_names=self._layer_names)

    def get_actions(self):
        return [dict(a) for a in self._actions]

    def set_actions(self, actions):
        for i, a in enumerate(actions[:12]):
            self._actions[i] = dict(a)
            self._refresh_btn(i)


# ------------------------------------------------------------------ encoder panel

class EncoderPanel(tk.Frame):
    """4 rows (one per encoder) with CW / CCW / Click action buttons."""

    def __init__(self, parent, enc_actions, macros, on_change, layer_names=None, **kw):
        super().__init__(parent, bg=BG, **kw)
        self._enc = [[dict(enc.get('cw',    default_action())),
                      dict(enc.get('ccw',   default_action())),
                      dict(enc.get('click', default_action()))]
                     for enc in enc_actions]
        self._macros = macros
        self._on_change = on_change
        self._layer_names = layer_names or []
        self._btns = {}
        self._build()

    _DIR_LABELS = ['↻ CW', '↺ CCW', '● Click']
    _DIR_KEYS   = ['cw',   'ccw',    'click']

    def _build(self):
        for enc_idx in range(4):
            tk.Label(self, text=f"Enc {enc_idx + 1}", bg=BG, fg=FG_DIM,
                     font=("Segoe UI", 9), width=6, anchor="w"
                     ).grid(row=enc_idx, column=0, padx=(0, 8), pady=3)
            for dir_idx, dir_lbl in enumerate(self._DIR_LABELS):
                btn = tk.Button(
                    self, font=("Segoe UI", 8),
                    bg=BG_CARD, fg=FG, relief="flat", bd=1,
                    width=10, height=1, cursor="hand2", wraplength=70,
                    command=lambda e=enc_idx, d=dir_idx: self._edit(e, d),
                )
                btn.grid(row=enc_idx, column=dir_idx + 1, padx=2, pady=2)
                self._btns[(enc_idx, dir_idx)] = btn
                self._refresh_btn(enc_idx, dir_idx)

    def _refresh_btn(self, enc_idx, dir_idx):
        btn = self._btns.get((enc_idx, dir_idx))
        if btn:
            action = self._enc[enc_idx][dir_idx]
            dir_lbl = self._DIR_LABELS[dir_idx]
            lbl = f"{dir_lbl}\n{action_label(action)}"
            btn.configure(text=lbl,
                          fg=ACCENT if action.get('type', 0) != 0 else FG_DIM)

    def _edit(self, enc_idx, dir_idx):
        def on_set(new_action):
            self._enc[enc_idx][dir_idx] = new_action
            self._refresh_btn(enc_idx, dir_idx)
            self._on_change()

        ActionEditor(self, f"Encoder {enc_idx + 1} {self._DIR_LABELS[dir_idx]}",
                     self._enc[enc_idx][dir_idx], self._macros, on_set,
                     layer_names=self._layer_names)

    def get_actions(self):
        """Return list of 4 encoder action dicts with 'cw'/'ccw'/'click' keys."""
        result = []
        for enc_idx in range(4):
            result.append({
                'cw':    dict(self._enc[enc_idx][0]),
                'ccw':   dict(self._enc[enc_idx][1]),
                'click': dict(self._enc[enc_idx][2]),
            })
        return result

    def set_actions(self, enc_actions):
        for enc_idx, enc in enumerate(enc_actions[:4]):
            for dir_idx, dir_key in enumerate(self._DIR_KEYS):
                self._enc[enc_idx][dir_idx] = dict(enc.get(dir_key, default_action()))
                self._refresh_btn(enc_idx, dir_idx)


# ------------------------------------------------------------------ layer editor (tabbed)

class LayerEditor(tk.Toplevel):
    """
    Tabbed editor for a profile: Colors | Keys | Encoders.
    Replaces the old ColorEditor with three ttk.Notebook tabs.
    """

    def __init__(self, parent, layer_idx, profile, macros, on_apply,
                 perkey_mode=False, layer_names=None):
        super().__init__(parent)
        self.layer_idx = layer_idx
        self.profile = dict(profile)
        self._macros = list(macros)
        self.on_apply = on_apply
        self._perkey_supported = perkey_mode
        self._layer_names = layer_names or []

        self.title(f"Edit — {profile.get('name', f'Layer {layer_idx}')}")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.grab_set()
        self.lift()

        self._hue      = tk.IntVar(value=profile.get('hue', 128))
        self._sat      = tk.IntVar(value=profile.get('sat', 255))
        self._bri      = tk.IntVar(value=profile.get('brightness', 200))
        self._eff      = tk.IntVar(value=profile.get('effect', 1))
        self._name_var = tk.StringVar(value=profile.get('name', f'Layer {layer_idx}'))

        has_keys = bool(profile.get('keys') and len(profile['keys']) == NUM_LEDS)
        self._use_perkey = tk.BooleanVar(value=has_keys and perkey_mode)
        self._keys = [list(k) for k in profile['keys']] if has_keys else default_keys()

        for v in (self._hue, self._sat, self._bri):
            v.trace_add('write', self._refresh_preview)

        self._build()

    def _build(self):
        # Preview bar at the top
        self._preview = tk.Canvas(self, height=56, bg="#000", highlightthickness=0)
        self._preview.pack(fill="x")
        self._refresh_preview()

        # Name row
        name_row = tk.Frame(self, bg=BG, padx=20, pady=6)
        name_row.pack(fill="x")
        tk.Label(name_row, text="Name", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9)).pack(anchor="w")
        tk.Entry(name_row, textvariable=self._name_var, bg=BG_MID, fg=FG,
                 insertbackground=FG, relief="flat", bd=6,
                 font=("Segoe UI", 11)).pack(fill="x", pady=(2, 0))

        # Notebook
        style = ttk.Style()
        style.theme_use('default')
        style.configure('TNotebook',      background=BG, borderwidth=0)
        style.configure('TNotebook.Tab',  background=BG_MID, foreground=FG,
                        padding=[12, 6], font=('Segoe UI', 9))
        style.map('TNotebook.Tab',
                  background=[('selected', BG_CARD)],
                  foreground=[('selected', FG)])

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=0, pady=0)

        # ---- Tab 1: Colors ----
        colors_tab = tk.Frame(nb, bg=BG, padx=20, pady=10)
        nb.add(colors_tab, text=" Colors ")
        colors_tab.columnconfigure(1, weight=1)

        if self._perkey_supported:
            mode_frame = tk.Frame(colors_tab, bg=BG)
            mode_frame.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 8))
            tk.Label(mode_frame, text="Mode:", bg=BG, fg=FG_DIM,
                     font=("Segoe UI", 9)).pack(side="left")
            for label, val in [("Global color", False), ("Per-key colors", True)]:
                tk.Radiobutton(mode_frame, text=label, variable=self._use_perkey,
                               value=val, bg=BG, fg=FG, selectcolor=BG_MID,
                               activebackground=BG, activeforeground=FG,
                               font=("Segoe UI", 9),
                               command=self._refresh_mode).pack(side="left", padx=(8, 0))

        self._global_frame = tk.Frame(colors_tab, bg=BG)
        self._global_frame.grid(row=1, column=0, columnspan=3, sticky="ew")
        self._global_frame.columnconfigure(1, weight=1)

        for row, (label, var, lo, hi) in enumerate([
            ("Hue",        self._hue, 0, 255),
            ("Saturation", self._sat, 0, 255),
            ("Brightness", self._bri, 0, 255),
            ("Effect",     self._eff, 0, 20),
        ]):
            tk.Label(self._global_frame, text=label, bg=BG, fg=FG_DIM,
                     font=("Segoe UI", 9), width=11, anchor="w").grid(
                row=row, column=0, sticky="w", pady=3)
            tk.Scale(self._global_frame, variable=var, from_=lo, to=hi,
                     orient="horizontal", bg=BG, fg=FG, troughcolor=BG_MID,
                     activebackground=ACCENT, highlightthickness=0,
                     relief="flat", sliderrelief="flat",
                     length=250, showvalue=False).grid(
                row=row, column=1, sticky="ew", padx=6)
            tk.Label(self._global_frame, textvariable=var, bg=BG, fg=FG,
                     font=("Segoe UI", 9, "bold"), width=4).grid(row=row, column=2, sticky="e")
        tk.Label(self._global_frame, text="Effect: 0=off  1=solid  2+=animations",
                 bg=BG, fg=FG_DIM, font=("Segoe UI", 8)).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(0, 4))

        self._perkey_frame = tk.Frame(colors_tab, bg=BG)
        self._perkey_frame.grid(row=1, column=0, columnspan=3, sticky="ew")
        tk.Label(self._perkey_frame, text="Click a key to change its color:",
                 bg=BG, fg=FG_DIM, font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 4))
        self._key_grid = KeyGrid(self._perkey_frame, self._keys, on_click=self._edit_key)
        self._key_grid.pack(anchor="w")
        fill_bar = tk.Frame(self._perkey_frame, bg=BG)
        fill_bar.pack(fill="x", pady=(8, 0))
        tk.Button(fill_bar, text="Fill all from global color", font=("Segoe UI", 9),
                  bg=BG_MID, fg=FG, relief="flat", padx=10, pady=3,
                  command=self._fill_all, cursor="hand2").pack(side="left")

        self._refresh_mode()

        # ---- Tab 2: Keys ----
        keys_tab = tk.Frame(nb, bg=BG, padx=16, pady=12)
        nb.add(keys_tab, text=" Keys ")
        tk.Label(keys_tab, text="Click a key to assign an action:",
                 bg=BG, fg=FG_DIM, font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 6))
        profile_actions = self.profile.get('actions', default_actions())
        self._key_assign = KeyAssignGrid(
            keys_tab,
            profile_actions.get('keys', [default_action()] * 12),
            self._macros,
            on_change=lambda: None,
            layer_names=self._layer_names,
        )
        self._key_assign.pack(anchor="w")

        # ---- Tab 3: Encoders ----
        enc_tab = tk.Frame(nb, bg=BG, padx=16, pady=12)
        nb.add(enc_tab, text=" Encoders ")
        tk.Label(enc_tab, text="Click a direction to assign an action:",
                 bg=BG, fg=FG_DIM, font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 6))
        self._enc_panel = EncoderPanel(
            enc_tab,
            profile_actions.get('encoders', [
                {'cw': default_action(), 'ccw': default_action(), 'click': default_action()}
                for _ in range(4)
            ]),
            self._macros,
            on_change=lambda: None,
            layer_names=self._layer_names,
        )
        self._enc_panel.pack(anchor="w")

        # ---- Apply / Cancel ----
        btn_row = tk.Frame(self, bg=BG_MID, padx=12, pady=8)
        btn_row.pack(fill="x", side="bottom")
        tk.Button(btn_row, text="Apply", font=("Segoe UI", 10, "bold"),
                  bg=ACCENT, fg=BG, relief="flat", padx=20, pady=8,
                  command=self._apply, cursor="hand2").pack(side="left")
        tk.Button(btn_row, text="Cancel", font=("Segoe UI", 10),
                  bg=BG_MID, fg=FG, relief="flat", padx=20, pady=8,
                  command=self.destroy, cursor="hand2").pack(side="left", padx=8)

    # ---- color mode switching ----

    def _refresh_mode(self):
        if self._use_perkey.get():
            self._global_frame.grid_remove()
            self._perkey_frame.grid()
            self._draw_perkey_preview()
        else:
            self._perkey_frame.grid_remove()
            self._global_frame.grid()
            self._refresh_preview()

    def _refresh_preview(self, *_):
        try:
            color = hue_sat_to_hex(self._hue.get(), self._sat.get(),
                                   self._bri.get() / 255)
            self._preview.configure(bg=color)
        except Exception:
            pass

    def _draw_perkey_preview(self):
        self._preview.configure(bg=BG_MID)
        self._preview.update_idletasks()
        w = self._preview.winfo_width() or 420
        h = self._preview.winfo_height() or 56
        self._preview.delete("all")
        sw = w / NUM_LEDS
        for i, (r, g, b) in enumerate(self._key_grid.get_keys()):
            self._preview.create_rectangle(
                i * sw, 0, (i + 1) * sw, h,
                fill=rgb_to_hex(r, g, b), outline="")

    def _edit_key(self, led_idx):
        r, g, b = self._key_grid.get_keys()[led_idx]

        def on_set(idx, r, g, b):
            self._key_grid.update_key(idx, r, g, b)
            self._draw_perkey_preview()

        KeyColorPicker(self, led_idx, (r, g, b), on_set)

    def _fill_all(self):
        r, g, b = colorsys.hsv_to_rgb(
            self._hue.get() / 255,
            self._sat.get() / 255,
            self._bri.get() / 255,
        )
        ri, gi, bi = int(r * 255), int(g * 255), int(b * 255)
        for led_idx in range(NUM_LEDS):
            self._key_grid.update_key(led_idx, ri, gi, bi)
        self._draw_perkey_preview()

    # ---- apply ----

    def _apply(self):
        self.profile.update({
            'name':       self._name_var.get(),
            'hue':        self._hue.get(),
            'sat':        self._sat.get(),
            'brightness': self._bri.get(),
            'effect':     self._eff.get(),
        })
        if self._use_perkey.get():
            self.profile['keys'] = self._key_grid.get_keys()
        else:
            self.profile.pop('keys', None)

        self.profile['actions'] = {
            'keys':     self._key_assign.get_actions(),
            'encoders': self._enc_panel.get_actions(),
        }

        self.on_apply(self.profile, self._macros)
        self.destroy()


# ------------------------------------------------------------------ layer card

class LayerCard(tk.Frame):
    def __init__(self, parent, idx, profile, on_activate, on_edit, **kw):
        super().__init__(parent, bg=BG_CARD, **kw)
        self.idx = idx
        self.profile = profile
        self._active = False

        # Swatch canvas (shows solid color or mini per-key grid)
        self._swatch = tk.Canvas(self, width=60, height=46,
                                  bg=BG_CARD, highlightthickness=0)
        self._swatch.pack(side="left", padx=14, pady=12)
        self._draw_swatch(profile)

        # Labels
        info = tk.Frame(self, bg=BG_CARD)
        info.pack(side="left", fill="both", expand=True, pady=10)

        self.name_lbl = tk.Label(info, text=profile.get('name', f'Layer {idx}'),
                                  font=("Segoe UI", 12, "bold"),
                                  bg=BG_CARD, fg=FG, anchor="w")
        self.name_lbl.pack(fill="x")

        self.status_lbl = tk.Label(info, text="",
                                    font=("Segoe UI", 9),
                                    bg=BG_CARD, fg=FG_DIM, anchor="w")
        self.status_lbl.pack(fill="x")

        # Buttons
        btns = tk.Frame(self, bg=BG_CARD)
        btns.pack(side="right", padx=12, pady=10)

        self.act_btn = tk.Button(btns, text="Activate", font=("Segoe UI", 9),
                                  bg=ACCENT, fg=BG, relief="flat", padx=12, pady=5,
                                  command=on_activate, cursor="hand2")
        self.act_btn.pack(pady=2)

        tk.Button(btns, text="Edit", font=("Segoe UI", 9),
                  bg=BG_MID, fg=FG, relief="flat", padx=12, pady=5,
                  command=on_edit, cursor="hand2").pack(pady=2)

    def _draw_swatch(self, profile):
        self._swatch.delete("all")
        keys = profile.get('keys')
        if keys and len(keys) == NUM_LEDS:
            kw, kh = 15, 15  # 4 cols × 15 = 60, 3 rows × 15 = 45
            for grow, led_row in enumerate(KEY_TO_LED):
                for gcol, led_idx in enumerate(led_row):
                    r, g, b = keys[led_idx]
                    color = rgb_to_hex(r, g, b)
                    x0, y0 = gcol * kw + 1, grow * kh + 1
                    self._swatch.create_rectangle(
                        x0, y0, x0 + kw - 1, y0 + kh - 1,
                        fill=color, outline="#1e1e2e", width=1)
        else:
            hue = profile.get('hue', 0)
            sat = profile.get('sat', 255)
            bri = profile.get('brightness', 200)
            color = hue_sat_to_hex(hue, sat, bri / 255)
            self._swatch.create_rectangle(0, 0, 60, 46, fill=color, outline="")

    def refresh_profile(self, profile):
        self.profile = profile
        self._draw_swatch(profile)
        self.name_lbl.configure(text=profile.get('name', f'Layer {self.idx}'))

    def set_active(self, active):
        self._active = active
        bg = BG_CARD_ACTIVE if active else BG_CARD
        self.configure(bg=bg)
        self._swatch.configure(bg=bg)
        for w in self.winfo_children():
            if isinstance(w, tk.Frame):
                w.configure(bg=bg)
                for ww in w.winfo_children():
                    if isinstance(ww, tk.Label):
                        ww.configure(bg=bg)
        self.name_lbl.configure(bg=bg)
        self.status_lbl.configure(
            text="● ACTIVE" if active else "",
            fg=GREEN if active else FG_DIM,
            bg=bg,
        )
        self.act_btn.configure(
            state="disabled" if active else "normal",
            bg=FG_DIM if active else ACCENT,
        )


# ------------------------------------------------------------------ main app

class App(tk.Tk):
    def __init__(self, config):
        super().__init__()
        self.config_data = config
        self.profiles = config.get('profiles', [])
        # Ensure global macros list exists (20 slots)
        if 'macros' not in self.config_data:
            self.config_data['macros'] = [''] * 20
        self.current_layer = None
        self._cards = []
        self._kb = None
        self._lock = threading.Lock()
        self._tray = None

        self.title("KB RGB")
        self.configure(bg=BG)
        self.geometry("520x580")
        self.minsize(480, 400)

        self._build()
        self._setup_tray()
        self.protocol("WM_DELETE_WINDOW", self._hide)

        threading.Thread(target=self._connect_and_activate, daemon=True).start()

    # ---- build UI ----

    def _build(self):
        hdr = tk.Frame(self, bg=BG_MID, padx=16, pady=10)
        hdr.pack(fill="x")

        tk.Label(hdr, text="KB RGB", font=("Segoe UI", 16, "bold"),
                 bg=BG_MID, fg=FG).pack(side="left")

        self._status_var = tk.StringVar(value="Connecting…")
        self._status_lbl = tk.Label(hdr, textvariable=self._status_var,
                                     font=("Segoe UI", 9), bg=BG_MID, fg=FG_DIM)
        self._status_lbl.pack(side="right")

        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=12, pady=10)

        canvas = tk.Canvas(outer, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        self._list_frame = tk.Frame(canvas, bg=BG)

        self._list_frame.bind("<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self._list_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        canvas.bind("<MouseWheel>",
            lambda e: canvas.yview_scroll(-1 * (e.delta // 120), "units"))

        self._rebuild_cards()

        bottom = tk.Frame(self, bg=BG_MID, padx=12, pady=8)
        bottom.pack(fill="x", side="bottom")

        tk.Button(bottom, text="+ Add Layer", font=("Segoe UI", 9),
                  bg=BG_MID, fg=ACCENT, relief="flat", padx=10, pady=6,
                  command=self._add_layer, cursor="hand2").pack(side="left")

        tk.Button(bottom, text="Save to EEPROM", font=("Segoe UI", 9),
                  bg=BG_MID, fg=FG, relief="flat", padx=10, pady=6,
                  command=self._save_eeprom, cursor="hand2").pack(side="right", padx=(4, 0))

        tk.Button(bottom, text="Save Config", font=("Segoe UI", 9),
                  bg=BG_MID, fg=FG, relief="flat", padx=10, pady=6,
                  command=self._save_config, cursor="hand2").pack(side="right")

    def _rebuild_cards(self):
        for w in self._list_frame.winfo_children():
            w.destroy()
        self._cards = []

        for i, profile in enumerate(self.profiles):
            card = LayerCard(
                self._list_frame, i, profile,
                on_activate=lambda i=i: self._activate(i),
                on_edit=lambda i=i: self._edit(i),
            )
            card.pack(fill="x", pady=3)
            self._cards.append(card)

        self._update_active_cards()

    def _update_active_cards(self):
        for i, card in enumerate(self._cards):
            card.set_active(i == self.current_layer)

    # ---- connection ----

    def _connect_and_activate(self):
        kb_cfg = self.config_data['keyboard']
        try:
            kb = VIAKeyboard(kb_cfg['vid'], kb_cfg['pid'], kb_cfg.get('packet_size', 32))
            kb.connect()
            with self._lock:
                self._kb = kb
            kb.identify()
            if kb.is_perkey_firmware:
                self._set_status(
                    f"Connected: {kb_cfg.get('name', 'keyboard')} — per-key + macro mode",
                    GREEN)
                kb.start_event_poller(
                    layer_callback=lambda idx: self.after(0, lambda i=idx: self._activate(i))
                )
            else:
                self._set_status(f"Connected: {kb_cfg.get('name', 'keyboard')}", GREEN)
            self._do_activate(0)
        except VIAError as e:
            self._set_status(f"Not connected — {e}", RED_COL)

    def _set_status(self, text, color=None):
        self.after(0, lambda: self._status_var.set(text))
        if color:
            self.after(0, lambda: self._status_lbl.configure(fg=color))

    # ---- layer switching ----

    def _activate(self, idx):
        threading.Thread(target=self._do_activate, args=(idx,), daemon=True).start()

    def _do_activate(self, idx):
        if idx >= len(self.profiles):
            return
        profile = self.profiles[idx]
        try:
            with self._lock:
                if self._kb is None:
                    raise VIAError("Not connected")
                kb = self._kb
                kb.apply_profile(profile)
                # Download actions if new firmware
                if kb.is_perkey_firmware:
                    kb.download_actions(
                        profile.get('actions', {}),
                        self.config_data.get('macros', []),
                    )
            self.current_layer = idx
            name = profile.get('name', f'Layer {idx}')
            self._set_status(f"Active: {name}", GREEN)
            self.after(0, self._update_active_cards)
            self._update_tray(profile)
        except VIAError as e:
            self._set_status(f"Error: {e}", RED_COL)
            with self._lock:
                self._kb = None

    # ---- edit ----

    def _edit(self, idx):
        profile = self.profiles[idx]
        with self._lock:
            perkey = bool(self._kb and self._kb.is_perkey_firmware)
        macros = list(self.config_data.get('macros', [''] * 20))
        layer_names = [p.get('name', f'Layer {i}') for i, p in enumerate(self.profiles)]

        def on_apply(updated, updated_macros):
            self.profiles[idx] = updated
            for i, text in enumerate(updated_macros[:20]):
                if i < len(self.config_data['macros']):
                    self.config_data['macros'][i] = text
            self._cards[idx].refresh_profile(updated)
            if idx == self.current_layer:
                self._activate(idx)

        LayerEditor(self, idx, profile, macros, on_apply,
                    perkey_mode=perkey, layer_names=layer_names)

    # ---- add layer ----

    def _add_layer(self):
        self.profiles.append({
            'name': f'Layer {len(self.profiles)}',
            'hue': 0, 'sat': 255, 'brightness': 200, 'effect': 1,
            'actions': default_actions(),
        })
        self._rebuild_cards()

    # ---- save ----

    def _save_eeprom(self):
        def _do():
            try:
                with self._lock:
                    if self._kb is None:
                        raise VIAError("Not connected")
                    self._kb.save()
                self._set_status("Saved to keyboard EEPROM", GREEN)
            except VIAError as e:
                self._set_status(f"Save failed: {e}", RED_COL)
        threading.Thread(target=_do, daemon=True).start()

    def _save_config(self):
        self.config_data['profiles'] = self.profiles
        with open(CONFIG_PATH, 'w') as f:
            json.dump(self.config_data, f, indent=2)
        self._set_status("Config saved", GREEN)

    # ---- tray ----

    def _hide(self):
        self.withdraw()

    def _show(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def _setup_tray(self):
        try:
            import pystray
            from PIL import Image, ImageDraw

            def make_icon(hue):
                r, g, b = colorsys.hsv_to_rgb(hue / 255, 1.0, 0.9)
                img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
                ImageDraw.Draw(img).ellipse([4, 4, 60, 60],
                                            fill=(int(r*255), int(g*255), int(b*255), 255))
                return img

            self._make_icon = make_icon

            def layer_action(i):
                return lambda icon, item: self._activate(i)

            menu = pystray.Menu(
                *[pystray.MenuItem(p.get('name', f'Layer {i}'), layer_action(i))
                  for i, p in enumerate(self.profiles)],
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Show", lambda i, it: self.after(0, self._show), default=True),
                pystray.MenuItem("Quit", lambda i, it: self._quit()),
            )

            hue0 = self.profiles[0].get('hue', 0) if self.profiles else 0
            self._tray = pystray.Icon("kb_rgb", make_icon(hue0), "KB RGB", menu)
            threading.Thread(target=self._tray.run, daemon=True).start()

        except Exception as e:
            print(f"Tray unavailable: {e}")

    def _update_tray(self, profile):
        if self._tray and hasattr(self, '_make_icon'):
            self._tray.icon = self._make_icon(profile.get('hue', 0))
            self._tray.title = f"KB RGB – {profile.get('name', '')}"

    def _quit(self):
        if self._tray:
            self._tray.stop()
        with self._lock:
            if self._kb:
                self._kb.disconnect()
        self.after(0, self.destroy)


# ------------------------------------------------------------------ entry

def main():
    if not os.path.exists(CONFIG_PATH):
        print("config.json not found. Run discover.py first.")
        sys.exit(1)

    with open(CONFIG_PATH) as f:
        config = json.load(f)

    app = App(config)
    app.mainloop()


if __name__ == "__main__":
    main()
