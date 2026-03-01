// Copyright 2024 kb_rgb
// SPDX-License-Identifier: GPL-2.0-or-later
//
// Custom keymap for CXT Studio 12E4 with per-key RGB control via raw HID.
//
// Protocol (raw HID, 32-byte packets):
//   CMD 0xFE  IDENTIFY        → resp[1]=0xCB, resp[2]=LED_COUNT
//   CMD 0x10  SET_HSV h s v   → set all LEDs to HSV, disable per-key mode
//   CMD 0x11  SET_EFFECT mode  → set RGB matrix mode (0=off, 1=solid, 2+=anim)
//   CMD 0x20  SET_KEY_RGB idx r g b  → override one LED color
//   CMD 0x21  GET_KEY_RGB idx  → resp[2]=r, [3]=g, [4]=b
//   CMD 0x22  CLEAR_KEYS      → revert all per-key overrides
//   CMD 0x23  SET_BATCH start count r g b r g b ...  → bulk LED update

#include QMK_KEYBOARD_H
#include "raw_hid.h"
#include <string.h>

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

// ---- Raw HID handler ----
void raw_hid_receive(uint8_t *data, uint8_t length) {
    switch (data[0]) {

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
                uint8_t led = start + i;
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

        default:
            data[0] = 0xFF; // unknown command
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

// ---- Keymaps ----
// Row 3 (matrix positions 3,0-3,3) = encoder push buttons.
// Keep default media keys; QK_BOOT on last encoder for re-flashing.
const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [0] = LAYOUT(
        KC_ESC,  KC_F11,  KC_NO,   KC_MSTP,
        KC_NO,   KC_NO,   KC_MRWD, KC_MFFD,
        KC_NO,   KC_MPLY, KC_MPLY, KC_MNXT,
        KC_MUTE, KC_NO,   KC_NO,   RM_TOGG
    )
};

// ---- Encoder callbacks ----
// Customize as desired; left as no-ops for now.
bool encoder_update_kb(uint8_t index, bool clockwise) {
    if (!encoder_update_user(index, clockwise)) return false;
    return true;
}
