#!/usr/bin/env python3
"""
Step 2 - Run after discover.py.
Cycles through colors on your keyboard to confirm VIA communication works.
Also tests both channels so you know which one your board uses.

Usage: python test_color.py
"""

import json
import sys
import time

from via import VIAKeyboard, VIAError, CH_RGBLIGHT, CH_RGB_MATRIX

CONFIG_PATH = "config.json"

COLORS = [
    (0,   255, "Red"),
    (85,  255, "Green"),
    (170, 255, "Blue"),
    (43,  255, "Yellow"),
    (213, 255, "Purple"),
    (128, 255, "Cyan"),
]


def test_channel(kbd, channel, label):
    print(f"\n  Testing channel {channel} ({label})...")
    try:
        kbd.set_effect(1, channel=channel)   # solid color
        time.sleep(0.1)
        for hue, sat, name in COLORS:
            print(f"    {name}", end="", flush=True)
            kbd.set_color(hue, sat, channel=channel)
            time.sleep(0.8)
        print()
        ans = input(f"  Did you see colors cycle on the keyboard? (y/n): ").strip().lower()
        return ans == "y"
    except VIAError as e:
        print(f"    Error: {e}")
        return False


def main():
    try:
        with open(CONFIG_PATH) as f:
            config = json.load(f)
    except FileNotFoundError:
        print("config.json not found. Run discover.py first.")
        sys.exit(1)

    kb = config["keyboard"]
    print(f"Connecting to {kb.get('name', 'keyboard')}  VID=0x{kb['vid']:04X} PID=0x{kb['pid']:04X}...")

    try:
        kbd = VIAKeyboard(kb["vid"], kb["pid"], kb.get("packet_size", 32))
        kbd.connect()
    except VIAError as e:
        print(f"Failed: {e}")
        sys.exit(1)

    version = kbd.get_protocol_version()
    if version:
        print(f"VIA protocol v{version}  [OK]")
    else:
        print("No protocol version returned (device may still work)")

    working_channel = None

    # Test RGB Matrix first (most common for per-key LEDs)
    if test_channel(kbd, CH_RGB_MATRIX, "RGB Matrix / per-key"):
        working_channel = CH_RGB_MATRIX
    elif test_channel(kbd, CH_RGBLIGHT, "RGBLight / underglow"):
        working_channel = CH_RGBLIGHT
    else:
        print("\nNeither channel responded visually.")
        print("Your keyboard may need firmware recompiled with VIA lighting support.")
        print("Or try: in config.json set packet_size to 64 and re-run.")
        kbd.disconnect()
        sys.exit(1)

    print(f"\nWorking channel: {working_channel}")

    # Patch config with confirmed channel
    for p in config.get("profiles", []):
        p["channel"] = working_channel

    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)

    print(f"config.json updated with channel={working_channel}.")
    print("\nAll good. Run: python main.py")

    kbd.disconnect()


if __name__ == "__main__":
    main()
