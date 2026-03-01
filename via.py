"""
Keyboard protocol layer supporting two firmware variants:

1. VIA-C firmware (original, pre-reflash):
   Reverse-engineered from VIA-C app.asar.
   Commands: 18=SET, 13=GET, 17=SAVE
   Value IDs: 128=brightness, 129=effect, 130=speed, 131=color(hue,sat)

2. KB RGB custom firmware (post-reflash, per-key + macro capable):
   Custom raw HID protocol.
   CMD 0xFE = IDENTIFY  (resp[1]=0xCB if new firmware)
   CMD 0x10 = SET_HSV h s v
   CMD 0x11 = SET_EFFECT mode
   CMD 0x20 = SET_KEY_RGB idx r g b
   CMD 0x22 = CLEAR_KEYS
   CMD 0x23 = SET_BATCH start count r g b ...
   CMD 0x30 = SET_KEY_ACTION   key_idx type mod keycode macro_idx
   CMD 0x31 = GET_KEY_ACTION   key_idx → resp[2..5]
   CMD 0x32 = SET_ENC_ACTION   enc_idx dir type mod keycode macro_idx
   CMD 0x33 = GET_ENC_ACTION   enc_idx dir → resp[2..5]
   CMD 0x34 = SET_MACRO        macro_idx len str...
   CMD 0x35 = GET_MACRO        macro_idx → resp[2]=len resp[3..]=str
   CMD 0x36 = CLEAR_ACTIONS
   CMD 0xEE = (unsolicited) ENC_EVENT enc_idx direction

Call keyboard.identify() after connect() to auto-detect firmware type.
keyboard.is_perkey_firmware will be True after a successful identify().
"""

import hid
import time
import threading

VIA_USAGE_PAGE = 0xFF60
VIA_USAGE      = 0x61

# ---- Old VIA-C protocol ----
CMD_SET  = 18   # 0x12
CMD_GET  = 13   # 0x0D
CMD_SAVE = 17   # 0x11

VAL_BRIGHTNESS = 128
VAL_EFFECT     = 129
VAL_SPEED      = 130
VAL_COLOR      = 131

# ---- New custom firmware protocol ----
NCMD_IDENTIFY    = 0xFE
NCMD_SET_HSV     = 0x10
NCMD_SET_EFFECT  = 0x11
NCMD_SET_KEY_RGB = 0x20
NCMD_GET_KEY_RGB = 0x21
NCMD_CLEAR_KEYS  = 0x22
NCMD_SET_BATCH   = 0x23

# Action / macro commands (new firmware only)
NCMD_SET_KEY_ACTION = 0x30
NCMD_GET_KEY_ACTION = 0x31
NCMD_SET_ENC_ACTION = 0x32
NCMD_GET_ENC_ACTION = 0x33
NCMD_SET_MACRO      = 0x34
NCMD_GET_MACRO      = 0x35
NCMD_CLEAR_ACTIONS  = 0x36
ENC_EVENT_CMD       = 0xEE
LAYER_SWITCH_CMD    = 0x37

IDENTIFY_MAGIC = 0xCB


class VIAError(Exception):
    pass


class VIAKeyboard:
    def __init__(self, vid, pid, packet_size=32):
        self.vid = vid
        self.pid = pid
        self.packet_size = packet_size
        self._dev = None
        self._lock = threading.Lock()
        self.is_perkey_firmware = False  # set True by identify()

    def connect(self):
        for d in hid.enumerate():
            if (d['vendor_id'] == self.vid and d['product_id'] == self.pid
                    and d['usage_page'] == VIA_USAGE_PAGE and d['usage'] == VIA_USAGE):
                self._dev = hid.device()
                self._dev.open_path(d['path'])
                self._dev.set_nonblocking(True)
                time.sleep(0.05)
                for _ in range(8):
                    self._dev.read(self.packet_size, timeout_ms=20)
                self._dev.set_nonblocking(False)
                return
        raise VIAError(
            f"VIA interface not found for VID=0x{self.vid:04X} PID=0x{self.pid:04X}."
        )

    def disconnect(self):
        if self._dev:
            try:
                self._dev.close()
            except Exception:
                pass
            self._dev = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *_):
        self.disconnect()

    def _send(self, cmd, data=()):
        with self._lock:
            if not self._dev:
                raise VIAError("Not connected")
            buf = bytearray(self.packet_size + 1)
            buf[0] = 0x00
            buf[1] = cmd
            for i, b in enumerate(data):
                if i + 2 < len(buf):
                    buf[i + 2] = b
            self._dev.write(buf)
            time.sleep(0.05)
            return self._dev.read(self.packet_size, timeout_ms=500)

    def _set(self, value_id, *args):
        self._send(CMD_SET, [value_id, *args])

    def _get(self, value_id):
        return self._send(CMD_GET, [value_id])

    def set_effect(self, effect_id):
        """0=off, 1=solid color, 2+=animations."""
        self._set(VAL_EFFECT, effect_id)

    def set_color(self, hue, sat):
        """hue 0-255, sat 0-255."""
        self._set(VAL_COLOR, hue, sat)

    def set_brightness(self, brightness):
        """0-255."""
        self._set(VAL_BRIGHTNESS, brightness)

    def set_speed(self, speed):
        self._set(VAL_SPEED, speed)

    def get_brightness(self):
        resp = self._get(VAL_BRIGHTNESS)
        return resp[2] if resp and len(resp) > 2 else None

    def get_effect(self):
        resp = self._get(VAL_EFFECT)
        return resp[2] if resp and len(resp) > 2 else None

    def save(self):
        """Persist to keyboard EEPROM."""
        self._send(CMD_SAVE)

    # ----------------------------------------------------------------
    # New custom firmware protocol (post-reflash)
    # ----------------------------------------------------------------

    def identify(self):
        """Detect firmware type. Sets is_perkey_firmware. Call after connect()."""
        try:
            resp = self._send(NCMD_IDENTIFY)
            if resp and len(resp) >= 2 and resp[1] == IDENTIFY_MAGIC:
                self.is_perkey_firmware = True
                return True
        except Exception:
            pass
        self.is_perkey_firmware = False
        return False

    def set_hsv(self, h, s, v):
        """New firmware: set all LEDs to one HSV color, disable per-key mode."""
        self._send(NCMD_SET_HSV, [h, s, v])

    def set_effect_new(self, mode):
        """New firmware: 0=off, 1=solid, 2+=animations."""
        self._send(NCMD_SET_EFFECT, [mode])

    def set_key_rgb(self, idx, r, g, b):
        """New firmware: set one LED by index (0-11) to RGB color."""
        self._send(NCMD_SET_KEY_RGB, [idx, r, g, b])

    def get_key_rgb(self, idx):
        """New firmware: get one LED's RGB color. Returns (r, g, b) or None."""
        resp = self._send(NCMD_GET_KEY_RGB, [idx])
        if resp and len(resp) >= 5:
            return (resp[2], resp[3], resp[4])
        return None

    def clear_keys(self):
        """New firmware: revert to effect-controlled colors."""
        self._send(NCMD_CLEAR_KEYS)

    def set_batch_rgb(self, start, colors):
        """New firmware: set a run of LEDs. colors = list of (r,g,b) tuples."""
        data = [start, len(colors)]
        for r, g, b in colors:
            data += [r, g, b]
        self._send(NCMD_SET_BATCH, data)

    def set_all_keys(self, colors):
        """New firmware: set all 12 LEDs. colors = list of (r,g,b) tuples."""
        # Max 9 LEDs per packet (3 header + 27 data = 30 bytes < 32)
        for start in range(0, len(colors), 9):
            self.set_batch_rgb(start, colors[start:start + 9])

    # ----------------------------------------------------------------
    # Action / macro commands (new firmware only)
    # ----------------------------------------------------------------

    def set_key_action(self, key_idx, action_type, modifier, keycode, macro_idx=0):
        """Write a key action to EEPROM (key_idx 0-11)."""
        self._send(NCMD_SET_KEY_ACTION,
                   [key_idx, action_type, modifier, keycode, macro_idx])

    def get_key_action(self, key_idx):
        """Read a key action from EEPROM. Returns dict with type/modifier/keycode/macro_idx."""
        resp = self._send(NCMD_GET_KEY_ACTION, [key_idx])
        if resp and len(resp) >= 6:
            return {'type': resp[2], 'modifier': resp[3],
                    'keycode': resp[4], 'macro_idx': resp[5]}
        return {'type': 0, 'modifier': 0, 'keycode': 0, 'macro_idx': 0}

    def set_encoder_action(self, enc_idx, direction, action_type, modifier, keycode,
                           macro_idx=0):
        """Write an encoder action to EEPROM (enc_idx 0-3, direction 0=CW 1=CCW 2=click)."""
        self._send(NCMD_SET_ENC_ACTION,
                   [enc_idx, direction, action_type, modifier, keycode, macro_idx])

    def get_encoder_action(self, enc_idx, direction):
        """Read an encoder action from EEPROM. Returns dict."""
        resp = self._send(NCMD_GET_ENC_ACTION, [enc_idx, direction])
        if resp and len(resp) >= 6:
            return {'type': resp[2], 'modifier': resp[3],
                    'keycode': resp[4], 'macro_idx': resp[5]}
        return {'type': 0, 'modifier': 0, 'keycode': 0, 'macro_idx': 0}

    def set_macro(self, macro_idx, text):
        """Write a macro string to EEPROM (max 24 ASCII chars, macro_idx 0-19)."""
        text = str(text)[:24]
        encoded = text.encode('ascii', errors='replace')
        self._send(NCMD_SET_MACRO, [macro_idx, len(encoded)] + list(encoded))

    def get_macro(self, macro_idx):
        """Read a macro string from EEPROM. Returns str."""
        resp = self._send(NCMD_GET_MACRO, [macro_idx])
        if resp and len(resp) >= 3:
            length = resp[2]
            if 0 < length <= 24 and len(resp) >= 3 + length:
                return bytes(resp[3:3 + length]).decode('ascii', errors='replace')
        return ''

    def clear_actions(self):
        """Reset all key and encoder action slots in EEPROM to none (type=0)."""
        self._send(NCMD_CLEAR_ACTIONS)

    def download_actions(self, profile_actions, macros=None):
        """
        Send all key+encoder actions and referenced macros to the keyboard EEPROM.

        profile_actions: dict with 'keys' (list of 12 action dicts) and
                         'encoders' (list of 4 dicts with 'cw'/'ccw'/'click' action dicts).
        macros: list of up to 20 strings (global macro slots); may be None.
        """
        if not profile_actions:
            return

        macros = macros or []

        # Upload macros that are referenced by this profile
        referenced = set()
        keys = profile_actions.get('keys', [])
        for action in keys:
            if action.get('type') == 2:
                referenced.add(action.get('macro_idx', 0))
        encoders = profile_actions.get('encoders', [])
        for enc in encoders:
            for dir_key in ('cw', 'ccw', 'click'):
                action = enc.get(dir_key, {})
                if action.get('type') == 2:
                    referenced.add(action.get('macro_idx', 0))

        for slot in referenced:
            if 0 <= slot < len(macros):
                self.set_macro(slot, macros[slot])

        # Upload key actions
        for idx, action in enumerate(keys[:12]):
            self.set_key_action(
                idx,
                action.get('type', 0),
                action.get('modifier', 0),
                action.get('keycode', 0),
                action.get('macro_idx', 0),
            )

        # Upload encoder actions (4 encoders × 3 directions)
        dir_keys = ('cw', 'ccw', 'click')
        for enc_idx, enc in enumerate(encoders[:4]):
            for dir_idx, dir_key in enumerate(dir_keys):
                action = enc.get(dir_key, {})
                self.set_encoder_action(
                    enc_idx, dir_idx,
                    action.get('type', 0),
                    action.get('modifier', 0),
                    action.get('keycode', 0),
                    action.get('macro_idx', 0),
                )

    def start_event_poller(self, enc_callback=None, layer_callback=None):
        """
        Start a background thread that polls for unsolicited firmware events.

        enc_callback(enc_idx, direction) — called for 0xEE encoder rotation events.
        layer_callback(layer_idx)        — called for 0x37 layer-switch key events.

        Returns the Thread object.
        """
        def _poller():
            while True:
                pkt = None
                try:
                    with self._lock:
                        if not self._dev:
                            break
                        self._dev.set_nonblocking(True)
                        pkt = self._dev.read(self.packet_size)
                        self._dev.set_nonblocking(False)
                except Exception:
                    break
                if pkt and len(pkt) >= 2:
                    cmd = pkt[0]
                    if cmd == ENC_EVENT_CMD and enc_callback and len(pkt) >= 3:
                        try:
                            enc_callback(pkt[1], pkt[2])
                        except Exception:
                            pass
                    elif cmd == LAYER_SWITCH_CMD and layer_callback:
                        try:
                            layer_callback(pkt[1])
                        except Exception:
                            pass
                time.sleep(0.05)

        t = threading.Thread(target=_poller, daemon=True)
        t.start()
        return t

    # ----------------------------------------------------------------
    # apply_profile — works with both firmware variants
    # ----------------------------------------------------------------

    def apply_profile(self, profile):
        """Apply a profile dict. Handles both old and new firmware."""
        if self.is_perkey_firmware:
            self._apply_profile_new(profile)
        else:
            self._apply_profile_old(profile)

    def _apply_profile_new(self, profile):
        """New firmware: supports per-key RGB."""
        keys = profile.get('keys')
        mode = profile.get('effect', 1)
        if keys and len(keys) == 12:
            # Per-key mode: set solid base then override each LED
            self.set_effect_new(1)  # solid color as base
            self.set_all_keys([(k[0], k[1], k[2]) for k in keys])
        else:
            # Global HSV mode
            self.clear_keys()
            self.set_effect_new(mode if mode is not None else 1)
            if mode != 0:
                h = profile.get('hue', 128)
                s = profile.get('sat', 255)
                v = profile.get('brightness', 200)
                self.set_hsv(h, s, v)

    def _apply_profile_old(self, profile):
        """Old VIA-C firmware: global color only."""
        if 'brightness' in profile:
            self.set_brightness(profile['brightness'])
        if 'effect' in profile:
            self.set_effect(profile['effect'])
        if 'hue' in profile or 'sat' in profile:
            self.set_color(profile.get('hue', 128), profile.get('sat', 255))
        if 'speed' in profile:
            self.set_speed(profile['speed'])
