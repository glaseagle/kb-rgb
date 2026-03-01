# KB RGB Custom Firmware for CXT Studio

Adds per-key RGB control, EEPROM-backed key/encoder action macros, and a raw HID
protocol for the kb_rgb Python GUI. No VIA/VIA-C dependency.

## Prerequisites

1. Install QMK MSYS2 from https://msys2.org
   (Or QMK CLI: `pip install qmk` then `qmk setup`)
2. Run initial setup once: `qmk setup` inside QMK MSYS2

## Setup

1. Open QMK MSYS2 (or a terminal with QMK in PATH)
2. Copy the keymap files into the QMK source tree:

```
mkdir qmk_firmware/keyboards/cxt_studio/keymaps/kb_rgb
cp keymap.c  qmk_firmware/keyboards/cxt_studio/keymaps/kb_rgb/
cp config.h  qmk_firmware/keyboards/cxt_studio/keymaps/kb_rgb/
cp rules.mk  qmk_firmware/keyboards/cxt_studio/keymaps/kb_rgb/
```

3. Compile:

```bash
qmk compile -kb cxt_studio -km kb_rgb
```

The output file will be something like:
`qmk_firmware/cxt_studio_kb_rgb.hex`

## Flashing

### Method 1: Via QMK Toolbox (recommended)
1. Download QMK Toolbox from https://github.com/qmk/qmk_toolbox/releases
2. Put keyboard into bootloader mode (one of these):
   - In VIA-C: use the bootloader jump command
   - Hold top-left key (ESC) while plugging in USB
   - Press the reset button on the PCB
3. Open the .hex file in QMK Toolbox and click Flash

### Method 2: Compile + flash in one step
```bash
qmk flash -kb cxt_studio -km kb_rgb
```
Then put the keyboard into bootloader mode when prompted.

## After Flashing

The keyboard will enumerate with the same VID/PID (0x5754/0xC401).
The Python app (gui.py) will automatically detect the new firmware
and switch to per-key RGB mode.

## LED Layout

```
Physical grid (what you see):
  ┌──────┬──────┬──────┬──────┐
  │ LED3 │ LED2 │ LED1 │ LED0 │  ← top row
  ├──────┼──────┼──────┼──────┤
  │ LED4 │ LED5 │ LED6 │ LED7 │  ← middle row
  ├──────┼──────┼──────┼──────┤
  │ LED11│ LED10│ LED9 │ LED8 │  ← bottom row
  └──────┴──────┴──────┴──────┘
```

## Reverting to Original Firmware

The original VIA-C firmware .hex is not included here.
To revert: use VIA-C's firmware update feature, or flash the
original .hex using QMK Toolbox (if you backed it up).
