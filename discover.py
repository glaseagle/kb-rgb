#!/usr/bin/env python3
"""
Step 1 - Run this first.
Finds your VIA keyboard, confirms communication, writes config.json.

Usage: python discover.py
"""

import hid
import json
import sys
import time

VIA_USAGE_PAGE = 0xFF60
VIA_USAGE      = 0x61
CONFIG_PATH    = "config.json"


def find_via_devices():
    return [
        d for d in hid.enumerate()
        if d['usage_page'] == VIA_USAGE_PAGE and d['usage'] == VIA_USAGE
    ]


def probe(path, packet_size):
    """Return VIA protocol version int if device responds, else None."""
    dev = hid.device()
    try:
        dev.open_path(path)
        dev.set_nonblocking(False)
        buf = bytearray(packet_size + 1)
        buf[1] = 0x01   # CMD_GET_PROTOCOL_VERSION
        dev.write(buf)
        time.sleep(0.05)
        resp = dev.read(packet_size, timeout_ms=500)
        if resp and resp[0] == 0x01:
            return (resp[1] << 8) | resp[2]
        return None
    except Exception:
        return None
    finally:
        dev.close()


def main():
    print("=" * 55)
    print("  KB RGB - Keyboard Discovery")
    print("=" * 55)

    devices = find_via_devices()
    if not devices:
        print("\nNo VIA keyboards found.")
        print("Make sure the keyboard is plugged in and firmware has VIA enabled.")
        sys.exit(1)

    print(f"\nFound {len(devices)} candidate device(s):\n")

    probed = []
    for i, d in enumerate(devices):
        name = f"{d['manufacturer_string'] or '?'} {d['product_string'] or '?'}".strip()
        vid, pid = d['vendor_id'], d['product_id']
        print(f"  [{i}]  VID=0x{vid:04X}  PID=0x{pid:04X}  {name}")

        result = None
        for ps in [32, 64]:
            v = probe(d['path'], ps)
            if v is not None:
                result = (v, ps)
                print(f"        VIA protocol v{v}, {ps}-byte packets  [OK]")
                break
        if result is None:
            print(f"        No VIA response  [may still work]")

        probed.append((d, result))

    print()

    if len(probed) == 1:
        sel_d, sel_r = probed[0]
        print("Auto-selected the only device.")
    else:
        idx = input(f"Select device number (0-{len(probed)-1}): ").strip()
        sel_d, sel_r = probed[int(idx)]

    packet_size = sel_r[1] if sel_r else 32
    name = f"{sel_d['manufacturer_string'] or ''} {sel_d['product_string'] or ''}".strip()

    # Four layers, four easily-distinguished colors
    default_profiles = [
        {"name": "Base",    "hue": 170, "sat": 255, "brightness": 200, "effect": 1, "speed": 128, "channel": 2},
        {"name": "Layer 1", "hue": 0,   "sat": 255, "brightness": 200, "effect": 1, "speed": 128, "channel": 2},
        {"name": "Layer 2", "hue": 85,  "sat": 255, "brightness": 200, "effect": 1, "speed": 128, "channel": 2},
        {"name": "Layer 3", "hue": 43,  "sat": 255, "brightness": 200, "effect": 1, "speed": 128, "channel": 2},
    ]

    config = {
        "_note": "Edit profiles to change per-layer colors. Run main.py to start.",
        "keyboard": {
            "name": name,
            "vid":  sel_d['vendor_id'],
            "pid":  sel_d['product_id'],
            "packet_size": packet_size
        },
        "layer_hotkeys": {
            "_note": (
                "Add rules so the app knows when you switch QMK layers. "
                "Key names: https://pynput.readthedocs.io/en/latest/keyboard.html . "
                "Example: hold right-alt to activate layer 1."
            ),
            "_example": {"hold": ["Key.alt_r"], "layer": 1},
            "rules": []
        },
        "profiles": default_profiles
    }

    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)

    print(f"\nConfig saved -> {CONFIG_PATH}")
    print()
    print("Default layer colors:")
    print("  Layer 0  (Base)    ->  Blue    hue=170")
    print("  Layer 1            ->  Red     hue=0")
    print("  Layer 2            ->  Green   hue=85")
    print("  Layer 3            ->  Yellow  hue=43")
    print()
    print("Next steps:")
    print("  1. Run:  python test_color.py   <- confirms VIA works")
    print("  2. Edit config.json -> layer_hotkeys.rules (your layer-switch keys)")
    print("  3. Run:  python main.py          <- tray app, switches LEDs on layer change")
    print()
    print("  channel 2 = RGB Matrix (per-key LEDs).  If colors don't show,")
    print("  try changing 'channel' to 1 (RGBLight / underglow) in config.json.")


if __name__ == "__main__":
    main()
