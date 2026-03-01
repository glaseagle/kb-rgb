# Action type constants
ACTION_NONE         = 0
ACTION_KEYCODE      = 1
ACTION_TEXT         = 2
ACTION_LAYER_SWITCH = 3   # send 0x37 HID event → Python app switches profile
ACTION_RGB          = 4   # change whole-keyboard RGB animation mode

# RGB animation mode numbers — must match QMK compile-time enum order.
# Only the four effects enabled in config.h are compiled in, giving:
#   0=none  1=solid  2=breathing  3=cycle_all  4=cycle_lr  5=rainbow_chevron
# Keep in sync with #define ENABLE_RGB_MATRIX_* in config.h.
RGB_EFFECTS = {
    'Off':     0,
    'Solid':   1,
    'Pulse':   2,
    'Spectrum': 3,
    'Cycle L→R': 4,
    'Rainbow': 5,
}
RGB_EFFECT_NAMES = {v: k for k, v in RGB_EFFECTS.items()}

# Modifier bitmasks (match QMK MOD_* values)
MOD_LCTL = 0x01
MOD_LSFT = 0x02
MOD_LALT = 0x04
MOD_LGUI = 0x08

# HID usage ID table for common keys.
# Basic keyboard keys: ID matches QMK keycode directly.
# Consumer/media keys: stored as Consumer HID usage IDs; firmware maps them.
HID_KEYS = {
    # Letters
    'a': 0x04, 'b': 0x05, 'c': 0x06, 'd': 0x07, 'e': 0x08, 'f': 0x09,
    'g': 0x0A, 'h': 0x0B, 'i': 0x0C, 'j': 0x0D, 'k': 0x0E, 'l': 0x0F,
    'm': 0x10, 'n': 0x11, 'o': 0x12, 'p': 0x13, 'q': 0x14, 'r': 0x15,
    's': 0x16, 't': 0x17, 'u': 0x18, 'v': 0x19, 'w': 0x1A, 'x': 0x1B,
    'y': 0x1C, 'z': 0x1D,
    # Digits
    '1': 0x1E, '2': 0x1F, '3': 0x20, '4': 0x21, '5': 0x22,
    '6': 0x23, '7': 0x24, '8': 0x25, '9': 0x26, '0': 0x27,
    # Common keys
    'enter':     0x28, 'return':    0x28,
    'esc':       0x29, 'escape':    0x29,
    'backspace': 0x2A, 'bksp':      0x2A,
    'tab':       0x2B,
    'space':     0x2C,
    '-':  0x2D, '=':  0x2E, '[': 0x2F, ']': 0x30,
    '\\': 0x31, ';':  0x33, "'": 0x34, '`': 0x35,
    ',':  0x36, '.':  0x37, '/': 0x38,
    'capslock':  0x39, 'caps': 0x39,
    # Function keys
    'f1':  0x3A, 'f2':  0x3B, 'f3':  0x3C, 'f4':  0x3D,
    'f5':  0x3E, 'f6':  0x3F, 'f7':  0x40, 'f8':  0x41,
    'f9':  0x42, 'f10': 0x43, 'f11': 0x44, 'f12': 0x45,
    # Navigation
    'insert':   0x49, 'ins':  0x49,
    'home':     0x4A,
    'pageup':   0x4B, 'pgup': 0x4B,
    'delete':   0x4C, 'del':  0x4C,
    'end':      0x4D,
    'pagedown': 0x4E, 'pgdn': 0x4E,
    'right': 0x4F, 'left': 0x50, 'down': 0x51, 'up': 0x52,
    # Consumer / media keys (Consumer HID usage IDs; handled by firmware hid_to_qmk)
    'next':       0xB5, 'next track':  0xB5,
    'prev':       0xB6, 'prev track':  0xB6,
    'stop':       0xB7,
    'play':       0xCD, 'play/pause':  0xCD,
    'mute':       0xE2,
    'vol+':       0xE9, 'volup':       0xE9,
    'vol-':       0xEA, 'voldown':     0xEA,
}

# Reverse lookup: HID code → display name (first match wins for duplicates)
KEY_NAMES = {}
for _name, _code in HID_KEYS.items():
    if _code not in KEY_NAMES:
        KEY_NAMES[_code] = _name


def action_label(action):
    """Return a short human-readable string for an action dict."""
    t = action.get('type', ACTION_NONE)
    if t == ACTION_NONE:
        return '\u2014'  # em dash
    if t == ACTION_TEXT:
        text = action.get('text', '')
        preview = text[:14]
        return f'type: {preview}{"…" if len(text) > 14 else ""}'
    if t == ACTION_KEYCODE:
        mods = []
        mod = action.get('modifier', 0)
        if mod & MOD_LCTL: mods.append('Ctrl')
        if mod & MOD_LSFT: mods.append('Shift')
        if mod & MOD_LALT: mods.append('Alt')
        if mod & MOD_LGUI: mods.append('Win')
        kc = action.get('keycode', 0)
        key_name = KEY_NAMES.get(kc, f'0x{kc:02X}')
        parts = mods + [key_name.upper()]
        return '+'.join(parts)
    if t == ACTION_LAYER_SWITCH:
        return f'\u2192 Layer {action.get("keycode", 0)}'
    if t == ACTION_RGB:
        mode = action.get('keycode', 0)
        return f'FX: {RGB_EFFECT_NAMES.get(mode, str(mode))}'
    return '?'


def encode_action(action):
    """Return (type, modifier, keycode, macro_idx) bytes tuple from an action dict."""
    t = action.get('type', ACTION_NONE)
    if t == ACTION_NONE:
        return (0, 0, 0, 0)
    if t == ACTION_KEYCODE:
        return (ACTION_KEYCODE,
                action.get('modifier', 0) & 0xFF,
                action.get('keycode', 0) & 0xFF,
                0)
    if t == ACTION_TEXT:
        return (ACTION_TEXT,
                0,
                0,
                action.get('macro_idx', 0) & 0xFF)
    if t == ACTION_LAYER_SWITCH:
        return (ACTION_LAYER_SWITCH, 0, action.get('keycode', 0) & 0xFF, 0)
    if t == ACTION_RGB:
        return (ACTION_RGB, 0, action.get('keycode', 0) & 0xFF, 0)
    return (0, 0, 0, 0)


def decode_action(type_, mod, keycode, macro_idx):
    """Return an action dict from raw (type, modifier, keycode, macro_idx) bytes."""
    if type_ == ACTION_KEYCODE:
        return {'type': ACTION_KEYCODE, 'modifier': mod, 'keycode': keycode, 'macro_idx': 0}
    if type_ == ACTION_TEXT:
        return {'type': ACTION_TEXT, 'modifier': 0, 'keycode': 0, 'macro_idx': macro_idx}
    if type_ == ACTION_LAYER_SWITCH:
        return {'type': ACTION_LAYER_SWITCH, 'modifier': 0, 'keycode': keycode, 'macro_idx': 0}
    if type_ == ACTION_RGB:
        return {'type': ACTION_RGB, 'modifier': 0, 'keycode': keycode, 'macro_idx': 0}
    return {'type': ACTION_NONE, 'modifier': 0, 'keycode': 0, 'macro_idx': 0}


def default_action():
    """Return a blank (none) action dict."""
    return {'type': ACTION_NONE, 'modifier': 0, 'keycode': 0, 'macro_idx': 0}


def default_actions():
    """Return default profile actions dict (12 keys + 4×3 encoders, all none)."""
    return {
        'keys': [default_action() for _ in range(12)],
        'encoders': [
            {'cw': default_action(), 'ccw': default_action(), 'click': default_action()}
            for _ in range(4)
        ],
    }
