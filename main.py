#!/usr/bin/env python3
"""
KB RGB - Layer-aware keyboard lighting controller.

Sits in the system tray. When you switch QMK layers (via configured hotkeys
or by clicking the tray menu), it pushes the matching color profile to the
keyboard over VIA raw HID.

Usage: python main.py

Hotkey config (config.json -> layer_hotkeys.rules):
  [{"hold": ["Key.alt_r"], "layer": 1}]
  means: while right-alt is held, activate Layer 1 profile.
  When released, return to Layer 0.

  Key names: https://pynput.readthedocs.io/en/latest/keyboard.html
"""

import json
import os
import sys
import time
import threading
import colorsys

from via import VIAKeyboard, VIAError

CONFIG_PATH = "config.json"

# Optional deps - degrade gracefully
try:
    from pynput import keyboard as pynput_kb
except ImportError:
    pynput_kb = None

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:
    pystray = None


# ------------------------------------------------------------------ icon helper

def _make_icon(hue_0_255, size=64):
    r, g, b = colorsys.hsv_to_rgb(hue_0_255 / 255.0, 1.0, 0.9)
    color = (int(r * 255), int(g * 255), int(b * 255))
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    m = 4
    draw.ellipse([m, m, size - m, size - m], fill=(*color, 255))
    return img


def _hue_name(hue):
    h = int(hue) % 256
    names = [
        (16,  "red"), (32,  "orange"), (64,  "yellow"), (96,  "chartreuse"),
        (128, "green"), (160, "cyan"), (192, "blue"), (224, "purple"),
        (256, "magenta"),
    ]
    for threshold, name in names:
        if h < threshold:
            return name
    return "red"


# ------------------------------------------------------------------ controller

class LayerController:

    def __init__(self, config):
        self.config   = config
        kb            = config["keyboard"]
        self.keyboard = VIAKeyboard(kb["vid"], kb["pid"], kb.get("packet_size", 32))
        self.profiles = config.get("profiles", [])
        self.current  = 0
        self._lock    = threading.Lock()
        self._tray    = None
        self._listener= None

    # -- connection ----------------------------------------------------------

    def connect(self):
        while True:
            try:
                self.keyboard.connect()
                name = self.config["keyboard"].get("name", "keyboard")
                print(f"Connected: {name}")
                self._apply(0, announce=False)
                return
            except VIAError as e:
                print(f"Connect failed: {e}  (retry in 3 s)")
                time.sleep(3)

    # -- layer switching -----------------------------------------------------

    def switch(self, layer_idx):
        """Public: switch to layer_idx. Thread-safe."""
        with self._lock:
            self._apply(layer_idx)

    def _apply(self, layer_idx, announce=True):
        if layer_idx >= len(self.profiles):
            return
        profile = self.profiles[layer_idx]
        try:
            self.keyboard.apply_profile(profile)
            self.current = layer_idx
            name = profile.get("name", f"Layer {layer_idx}")
            hue  = profile.get("hue", 0)
            if announce:
                print(f"Layer -> [{layer_idx}] {name}  ({_hue_name(hue)})")
            self._update_tray(profile, layer_idx)
        except VIAError:
            print("Connection lost, reconnecting...")
            self.keyboard.disconnect()
            threading.Thread(target=self._reconnect_and_apply,
                             args=(profile, layer_idx), daemon=True).start()

    def _reconnect_and_apply(self, profile, layer_idx):
        self.connect()
        with self._lock:
            try:
                self.keyboard.apply_profile(profile)
                self.current = layer_idx
            except VIAError as e:
                print(f"Re-apply failed: {e}")

    def save(self):
        try:
            self.keyboard.save()
            print("Saved to keyboard EEPROM.")
        except VIAError as e:
            print(f"Save failed: {e}")

    # -- tray ----------------------------------------------------------------

    def _update_tray(self, profile, layer_idx):
        if self._tray is None or pystray is None:
            return
        hue  = profile.get("hue", 0)
        name = profile.get("name", f"Layer {layer_idx}")
        self._tray.icon  = _make_icon(hue)
        self._tray.title = f"KB RGB  [{layer_idx}] {name}"

    def start_tray(self):
        if pystray is None:
            print("pystray/Pillow not installed - no system tray.")
            print("Ctrl+C to exit.")
            return False

        def _layer_action(idx):
            def _action(icon, item):
                self.switch(idx)
            return _action

        def _save(icon, item):
            self.save()

        def _quit(icon, item):
            icon.stop()
            if self._listener:
                try:
                    self._listener.stop()
                except Exception:
                    pass
            self.keyboard.disconnect()
            os._exit(0)

        menu = pystray.Menu(
            *[
                pystray.MenuItem(
                    p.get("name", f"Layer {i}"),
                    _layer_action(i)
                )
                for i, p in enumerate(self.profiles)
            ],
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Save to keyboard EEPROM", _save),
            pystray.MenuItem("Quit", _quit),
        )

        first = self.profiles[0] if self.profiles else {}
        self._tray = pystray.Icon(
            "kb_rgb",
            _make_icon(first.get("hue", 0)),
            "KB RGB",
            menu,
        )
        self._tray.run()   # blocks
        return True

    # -- key monitoring ------------------------------------------------------

    def start_key_monitor(self):
        if pynput_kb is None:
            print("pynput not installed - key monitoring disabled.")
            return

        rules_raw = self.config.get("layer_hotkeys", {}).get("rules", [])
        if not rules_raw:
            print("No layer_hotkeys.rules configured. Switch layers via tray menu.")
            return

        # Parse key names -> pynput Key objects or strings
        parsed = []
        for rule in rules_raw:
            hold = set()
            for k in rule.get("hold", []):
                if k.startswith("Key."):
                    try:
                        hold.add(getattr(pynput_kb.Key, k[4:]))
                    except AttributeError:
                        hold.add(k)
                else:
                    hold.add(k)
            parsed.append((hold, int(rule["layer"])))

        held = set()
        _self = self

        def on_press(key):
            held.add(key)
            _check(held)

        def on_release(key):
            held.discard(key)
            _check(held)

        def _check(held_now):
            new_layer = 0
            for combo, layer in parsed:
                if combo.issubset(held_now):
                    new_layer = max(new_layer, layer)
            if new_layer != _self.current:
                threading.Thread(target=_self.switch, args=(new_layer,), daemon=True).start()

        self._listener = pynput_kb.Listener(on_press=on_press, on_release=on_release)
        self._listener.daemon = True
        self._listener.start()
        print(f"Key monitoring active ({len(parsed)} rule(s)).")


# ------------------------------------------------------------------ entry

def main():
    if not os.path.exists(CONFIG_PATH):
        print("config.json not found. Run discover.py first.")
        sys.exit(1)

    with open(CONFIG_PATH) as f:
        config = json.load(f)

    ctrl = LayerController(config)
    ctrl.connect()
    ctrl.start_key_monitor()

    if pystray and Image:
        print("System tray active. Right-click the colored circle to switch layers.")
        ctrl.start_tray()          # blocks until Quit
    else:
        print("Running headless (no tray). Ctrl+C to exit.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            ctrl.keyboard.disconnect()
            print("Bye.")


if __name__ == "__main__":
    main()
