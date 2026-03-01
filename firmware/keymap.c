// Copyright 2024 kb_rgb
// SPDX-License-Identifier: GPL-2.0-or-later
//
// Custom keymap for CXT Studio with per-key RGB + EEPROM macro/key-action support.
//
// RGB protocol (raw HID, 32-byte packets):
//   CMD 0xFE  IDENTIFY        → resp[1]=0xCB, resp[2]=LED_COUNT
//   CMD 0x10  SET_HSV h s v   → set all LEDs to HSV, disable per-key mode
//   CMD 0x11  SET_EFFECT mode  → set RGB matrix mode (0=off, 1=solid, 2+=anim)
//   CMD 0x20  SET_KEY_RGB idx r g b  → override one LED color
//   CMD 0x21  GET_KEY_RGB idx  → resp[2]=r, [3]=g, [4]=b
//   CMD 0x22  CLEAR_KEYS      → revert all per-key overrides
//   CMD 0x23  SET_BATCH start count r g b r g b ...  → bulk LED update
//
// Action protocol:
//   CMD 0x30  SET_KEY_ACTION   key_idx type mod keycode macro_idx
//   CMD 0x31  GET_KEY_ACTION   key_idx → resp[2..5] = type mod keycode macro_idx
//   CMD 0x32  SET_ENC_ACTION   enc_idx dir type mod keycode macro_idx
//   CMD 0x33  GET_ENC_ACTION   enc_idx dir → resp[2..5] = type mod keycode macro_idx
//   CMD 0x34  SET_MACRO        macro_idx len str... (max 24 bytes)
//   CMD 0x35  GET_MACRO        macro_idx → resp[2]=len, resp[3..] = str
//   CMD 0x36  CLEAR_ACTIONS   (reset all action EEPROM slots to none)
//   CMD 0xEE  (unsolicited) ENC_EVENT enc_idx direction  (0=CW 1=CCW)

#include QMK_KEYBOARD_H
#include "raw_hid.h"
#include "eeprom.h"
#include <string.h>

// ---- Custom keycodes for encoder push buttons ----
enum custom_keycodes {
    ENC_CLICK_0 = SAFE_RANGE,
    ENC_CLICK_1,
    ENC_CLICK_2,
    ENC_CLICK_3,
};

// ---- EEPROM layout ----
// Base offset 128 avoids QMK reserved area.
#define EEPROM_BASE     128
// Offset 128: magic[2], offset 130: version, offset 131: reserved
#define EEPROM_KEY_BASE 132   // key_actions[12][4]  = 48 bytes → ends at 180
#define EEPROM_ENC_BASE 180   // enc_actions[4][3][4]= 48 bytes → ends at 228
#define EEPROM_MAC_BASE 228   // macros[20][25]      =500 bytes → ends at 728

#define EEPROM_MAGIC_0  0x4B
#define EEPROM_MAGIC_1  0x42
#define EEPROM_VERSION  1

// Action struct (4 bytes in EEPROM)
// type: 0=none, 1=keycode+mods, 2=send_string macro, 3=layer switch, 4=RGB effect
// modifier: MOD_LCTL=0x01 MOD_LSFT=0x02 MOD_LALT=0x04 MOD_LGUI=0x08
// keycode: HID usage ID for type=1; layer index for type=3; effect mode for type=4
// macro_idx: index into macros[] for type=2
typedef struct {
    uint8_t type;
    uint8_t modifier;
    uint8_t keycode;
    uint8_t macro_idx;
} kb_action_t;

// ---- Per-key color storage (12 LEDs) ----
static uint8_t key_r[RGB_MATRIX_LED_COUNT];
static uint8_t key_g[RGB_MATRIX_LED_COUNT];
static uint8_t key_b[RGB_MATRIX_LED_COUNT];
static bool    per_key_active = false;

// ---- Protocol command IDs ----
#define CMD_IDENTIFY    0xFE
#define CMD_SET_HSV     0x10
#define CMD_SET_EFFECT  0x11
#define CMD_SET_KEY_RGB 0x20
#define CMD_GET_KEY_RGB 0x21
#define CMD_CLEAR_KEYS  0x22
#define CMD_SET_BATCH   0x23

#define CMD_SET_KEY_ACTION 0x30
#define CMD_GET_KEY_ACTION 0x31
#define CMD_SET_ENC_ACTION 0x32
#define CMD_GET_ENC_ACTION 0x33
#define CMD_SET_MACRO      0x34
#define CMD_GET_MACRO      0x35
#define CMD_CLEAR_ACTIONS  0x36
#define CMD_ENC_EVENT      0xEE

// ---- Consumer/media key remapping ----
// Stored keycodes 0xB5-0xB7 and 0xCD, 0xE2, 0xE9-0xEA are Consumer HID usage IDs.
// Map them to QMK keycodes; all others pass through as basic keyboard keycodes.
static uint16_t hid_to_qmk(uint8_t hid_code) {
    switch (hid_code) {
        case 0xB5: return KC_MNXT;
        case 0xB6: return KC_MPRV;
        case 0xB7: return KC_MSTP;
        case 0xCD: return KC_MPLY;
        case 0xE2: return KC_MUTE;
        case 0xE9: return KC_VOLU;
        case 0xEA: return KC_VOLD;
        default:   return (uint16_t)hid_code;
    }
}

// ---- Execute a stored action ----
static void execute_action(kb_action_t *a) {
    if (a->type == 1) {
        // Register modifier keys
        if (a->modifier & 0x01) register_mods(MOD_BIT(KC_LCTL));
        if (a->modifier & 0x02) register_mods(MOD_BIT(KC_LSFT));
        if (a->modifier & 0x04) register_mods(MOD_BIT(KC_LALT));
        if (a->modifier & 0x08) register_mods(MOD_BIT(KC_LGUI));

        tap_code16(hid_to_qmk(a->keycode));

        if (a->modifier & 0x01) unregister_mods(MOD_BIT(KC_LCTL));
        if (a->modifier & 0x02) unregister_mods(MOD_BIT(KC_LSFT));
        if (a->modifier & 0x04) unregister_mods(MOD_BIT(KC_LALT));
        if (a->modifier & 0x08) unregister_mods(MOD_BIT(KC_LGUI));
    } else if (a->type == 2) {
        // Read macro text from EEPROM and type it character by character
        if (a->macro_idx < 20) {
            uint16_t addr = EEPROM_MAC_BASE + (uint16_t)a->macro_idx * 25;
            for (uint8_t i = 0; i < 24; i++) {
                uint8_t ch = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + i)));
                if (ch == 0) break;
                send_char((char)ch);
            }
        }
    } else if (a->type == 3) {
        // Layer switch: notify host via unsolicited HID packet (0x37)
        uint8_t pkt[RAW_EPSIZE];
        memset(pkt, 0, sizeof(pkt));
        pkt[0] = 0x37;
        pkt[1] = a->keycode;  // layer index
        raw_hid_send(pkt, RAW_EPSIZE);
    } else if (a->type == 4) {
        // RGB effect: switch animation mode on the whole keyboard
        per_key_active = false;
        rgb_matrix_mode_noeeprom(a->keycode ? a->keycode : RGB_MATRIX_SOLID_COLOR);
    }
}

// ---- EEPROM initialization ----
void keyboard_post_init_user(void) {
    uint8_t m0  = eeprom_read_byte((const uint8_t *)((uintptr_t)(EEPROM_BASE)));
    uint8_t m1  = eeprom_read_byte((const uint8_t *)((uintptr_t)(EEPROM_BASE + 1)));
    uint8_t ver = eeprom_read_byte((const uint8_t *)((uintptr_t)(EEPROM_BASE + 2)));

    if (m0 != EEPROM_MAGIC_0 || m1 != EEPROM_MAGIC_1 || ver != EEPROM_VERSION) {
        // First run: write magic and zero all action/macro slots
        eeprom_write_byte((uint8_t *)((uintptr_t)(EEPROM_BASE)),     EEPROM_MAGIC_0);
        eeprom_write_byte((uint8_t *)((uintptr_t)(EEPROM_BASE + 1)), EEPROM_MAGIC_1);
        eeprom_write_byte((uint8_t *)((uintptr_t)(EEPROM_BASE + 2)), EEPROM_VERSION);
        eeprom_write_byte((uint8_t *)((uintptr_t)(EEPROM_BASE + 3)), 0);
        for (uint16_t i = EEPROM_KEY_BASE; i < EEPROM_MAC_BASE + 500; i++) {
            eeprom_write_byte((uint8_t *)((uintptr_t)i), 0);
        }
    }
}

// ---- Raw HID handler ----
void raw_hid_receive(uint8_t *data, uint8_t length) {
    switch (data[0]) {

        // ---- RGB commands ----
        case CMD_IDENTIFY:
            data[1] = 0xCB;
            data[2] = (uint8_t)RGB_MATRIX_LED_COUNT;
            break;

        case CMD_SET_HSV: {
            rgb_matrix_sethsv_noeeprom(data[1], data[2], data[3]);
            per_key_active = false;
            break;
        }

        case CMD_SET_EFFECT:
            rgb_matrix_mode_noeeprom(data[1] ? data[1] : RGB_MATRIX_NONE);
            break;

        case CMD_SET_KEY_RGB: {
            uint8_t idx = data[1];
            if (idx < RGB_MATRIX_LED_COUNT) {
                key_r[idx] = data[2];
                key_g[idx] = data[3];
                key_b[idx] = data[4];
                per_key_active = true;
            }
            break;
        }

        case CMD_GET_KEY_RGB: {
            uint8_t idx = data[1];
            if (idx < RGB_MATRIX_LED_COUNT) {
                data[2] = key_r[idx];
                data[3] = key_g[idx];
                data[4] = key_b[idx];
            }
            break;
        }

        case CMD_CLEAR_KEYS:
            per_key_active = false;
            memset(key_r, 0, sizeof(key_r));
            memset(key_g, 0, sizeof(key_g));
            memset(key_b, 0, sizeof(key_b));
            break;

        case CMD_SET_BATCH: {
            uint8_t start = data[1];
            uint8_t count = data[2];
            for (uint8_t i = 0; i < count; i++) {
                uint8_t led  = start + i;
                uint8_t base = 3 + i * 3;
                if (led >= RGB_MATRIX_LED_COUNT) break;
                if (base + 2 >= length) break;
                key_r[led] = data[base];
                key_g[led] = data[base + 1];
                key_b[led] = data[base + 2];
            }
            per_key_active = true;
            break;
        }

        // ---- Action commands ----

        case CMD_SET_KEY_ACTION: {
            // data[1]=key_idx [2]=type [3]=mod [4]=keycode [5]=macro_idx
            uint8_t key_idx = data[1];
            if (key_idx < 12) {
                uint16_t addr = EEPROM_KEY_BASE + (uint16_t)key_idx * 4;
                eeprom_write_byte((uint8_t *)((uintptr_t)(addr)),     data[2]);
                eeprom_write_byte((uint8_t *)((uintptr_t)(addr + 1)), data[3]);
                eeprom_write_byte((uint8_t *)((uintptr_t)(addr + 2)), data[4]);
                eeprom_write_byte((uint8_t *)((uintptr_t)(addr + 3)), data[5]);
            }
            break;
        }

        case CMD_GET_KEY_ACTION: {
            // data[1]=key_idx → resp[2..5] = type mod keycode macro_idx
            uint8_t key_idx = data[1];
            if (key_idx < 12) {
                uint16_t addr = EEPROM_KEY_BASE + (uint16_t)key_idx * 4;
                data[2] = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr)));
                data[3] = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 1)));
                data[4] = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 2)));
                data[5] = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 3)));
            }
            break;
        }

        case CMD_SET_ENC_ACTION: {
            // data[1]=enc_idx [2]=dir [3]=type [4]=mod [5]=keycode [6]=macro_idx
            uint8_t enc_idx = data[1];
            uint8_t dir     = data[2];
            if (enc_idx < 4 && dir < 3) {
                uint16_t addr = EEPROM_ENC_BASE + ((uint16_t)enc_idx * 3 + dir) * 4;
                eeprom_write_byte((uint8_t *)((uintptr_t)(addr)),     data[3]);
                eeprom_write_byte((uint8_t *)((uintptr_t)(addr + 1)), data[4]);
                eeprom_write_byte((uint8_t *)((uintptr_t)(addr + 2)), data[5]);
                eeprom_write_byte((uint8_t *)((uintptr_t)(addr + 3)), data[6]);
            }
            break;
        }

        case CMD_GET_ENC_ACTION: {
            // data[1]=enc_idx [2]=dir → resp[2..5] = type mod keycode macro_idx
            uint8_t enc_idx = data[1];
            uint8_t dir     = data[2];
            if (enc_idx < 4 && dir < 3) {
                uint16_t addr = EEPROM_ENC_BASE + ((uint16_t)enc_idx * 3 + dir) * 4;
                data[2] = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr)));
                data[3] = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 1)));
                data[4] = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 2)));
                data[5] = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 3)));
            }
            break;
        }

        case CMD_SET_MACRO: {
            // data[1]=macro_idx [2]=len [3..]=text (max 24 bytes)
            uint8_t macro_idx = data[1];
            uint8_t len       = data[2];
            if (macro_idx < 20 && len <= 24) {
                uint16_t addr = EEPROM_MAC_BASE + (uint16_t)macro_idx * 25;
                for (uint8_t i = 0; i < len; i++) {
                    eeprom_write_byte((uint8_t *)((uintptr_t)(addr + i)), data[3 + i]);
                }
                eeprom_write_byte((uint8_t *)((uintptr_t)(addr + len)), 0);
            }
            break;
        }

        case CMD_GET_MACRO: {
            // data[1]=macro_idx → resp[2]=len, resp[3..]=text
            uint8_t macro_idx = data[1];
            if (macro_idx < 20) {
                uint16_t addr = EEPROM_MAC_BASE + (uint16_t)macro_idx * 25;
                uint8_t len = 0;
                for (uint8_t i = 0; i < 24; i++) {
                    uint8_t ch = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + i)));
                    if (ch == 0) break;
                    data[3 + i] = ch;
                    len++;
                }
                data[2] = len;
            }
            break;
        }

        case CMD_CLEAR_ACTIONS: {
            // Zero out all key_actions and enc_actions slots
            for (uint16_t i = EEPROM_KEY_BASE; i < EEPROM_MAC_BASE; i++) {
                eeprom_write_byte((uint8_t *)((uintptr_t)i), 0);
            }
            break;
        }

        default:
            data[0] = 0xFF;
            break;
    }
    raw_hid_send(data, length);
}

// ---- Per-key color override (runs after effect rendering) ----
bool rgb_matrix_indicators_advanced_kb(uint8_t led_min, uint8_t led_max) {
    if (!per_key_active) return true;
    for (uint8_t i = led_min; i < led_max && i < RGB_MATRIX_LED_COUNT; i++) {
        rgb_matrix_set_color(i, key_r[i], key_g[i], key_b[i]);
    }
    return true;
}

// ---- Keymap ----
// Rows 0-2: 12 physical keys mapped to F13-F24.
// Row 3: 4 encoder push buttons mapped to custom keycodes ENC_CLICK_0-3.
const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [0] = LAYOUT(
        KC_F13, KC_F14, KC_F15, KC_F16,
        KC_F17, KC_F18, KC_F19, KC_F20,
        KC_F21, KC_F22, KC_F23, KC_F24,
        ENC_CLICK_0, ENC_CLICK_1, ENC_CLICK_2, ENC_CLICK_3
    )
};

// ---- Key event handler ----
// Intercepts F13-F24 (key_actions[0..11]) and ENC_CLICK_0-3 (enc_actions[*][2]).
bool process_record_user(uint16_t keycode, keyrecord_t *record) {
    if (!record->event.pressed) return true;

    if (keycode >= KC_F13 && keycode <= KC_F24) {
        uint8_t idx = (uint8_t)(keycode - KC_F13);
        kb_action_t a;
        uint16_t addr = EEPROM_KEY_BASE + (uint16_t)idx * 4;
        a.type      = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr)));
        a.modifier  = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 1)));
        a.keycode   = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 2)));
        a.macro_idx = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 3)));
        if (a.type != 0) {
            execute_action(&a);
            return false;
        }
        return true;
    }

    if (keycode >= ENC_CLICK_0 && keycode <= ENC_CLICK_3) {
        uint8_t enc_idx = (uint8_t)(keycode - ENC_CLICK_0);
        kb_action_t a;
        // direction 2 = click
        uint16_t addr = EEPROM_ENC_BASE + ((uint16_t)enc_idx * 3 + 2) * 4;
        a.type      = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr)));
        a.modifier  = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 1)));
        a.keycode   = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 2)));
        a.macro_idx = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 3)));
        if (a.type != 0) {
            execute_action(&a);
            return false;
        }
        return true;
    }

    return true;
}

// ---- Encoder handler ----
// Executes stored EEPROM action and sends unsolicited 0xEE event to host.
bool encoder_update_user(uint8_t index, bool clockwise) {
    if (index < 4) {
        uint8_t dir = clockwise ? 0 : 1;
        kb_action_t a;
        uint16_t addr = EEPROM_ENC_BASE + ((uint16_t)index * 3 + dir) * 4;
        a.type      = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr)));
        a.modifier  = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 1)));
        a.keycode   = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 2)));
        a.macro_idx = eeprom_read_byte((const uint8_t *)((uintptr_t)(addr + 3)));
        if (a.type != 0) {
            execute_action(&a);
        }

        // Send unsolicited ENC_EVENT packet to host
        uint8_t pkt[RAW_EPSIZE];
        memset(pkt, 0, sizeof(pkt));
        pkt[0] = CMD_ENC_EVENT;
        pkt[1] = index;
        pkt[2] = dir;
        raw_hid_send(pkt, RAW_EPSIZE);
    }
    return false;
}
