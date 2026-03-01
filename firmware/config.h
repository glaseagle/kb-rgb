#pragma once
// USB IDs are set in keyboards/cxt_studio/info.json (0x5754/0xC401)

// Override default mode: keyboard config defaults to TYPING_HEATMAP which we disable below.
#undef  RGB_MATRIX_DEFAULT_MODE
#define RGB_MATRIX_DEFAULT_MODE RGB_MATRIX_SOLID_COLOR

// Framebuffer / keypresses support only needed for heatmap + reactive effects; drop them.
#undef RGB_MATRIX_FRAMEBUFFER_EFFECTS
#undef RGB_MATRIX_KEYPRESSES

// ---- Disable every animation the keyboard config enables ----
#undef ENABLE_RGB_MATRIX_TYPING_HEATMAP
#undef ENABLE_RGB_MATRIX_DIGITAL_RAIN
#undef ENABLE_RGB_MATRIX_MULTISPLASH
#undef ENABLE_RGB_MATRIX_SOLID_REACTIVE
#undef ENABLE_RGB_MATRIX_SOLID_REACTIVE_SIMPLE
#undef ENABLE_RGB_MATRIX_SOLID_REACTIVE_WIDE
#undef ENABLE_RGB_MATRIX_SOLID_REACTIVE_MULTIWIDE
#undef ENABLE_RGB_MATRIX_SOLID_REACTIVE_CROSS
#undef ENABLE_RGB_MATRIX_SOLID_REACTIVE_MULTICROSS
#undef ENABLE_RGB_MATRIX_SOLID_REACTIVE_NEXUS
#undef ENABLE_RGB_MATRIX_SOLID_REACTIVE_MULTINEXUS
#undef ENABLE_RGB_MATRIX_SPLASH
#undef ENABLE_RGB_MATRIX_SOLID_SPLASH
#undef ENABLE_RGB_MATRIX_SOLID_MULTISPLASH

// ---- Re-enable a curated set for RGB-action key assignments ----
// Mode numbers are assigned sequentially from the compiled-in set.
// With exactly these four enabled the mapping is:
//   0 = none  1 = solid  2 = BREATHING  3 = CYCLE_ALL
//   4 = CYCLE_LEFT_RIGHT  5 = RAINBOW_MOVING_CHEVRON
// Keep in sync with RGB_EFFECTS in kb_rgb/actions.py.
#define ENABLE_RGB_MATRIX_BREATHING
#define ENABLE_RGB_MATRIX_CYCLE_ALL
#define ENABLE_RGB_MATRIX_CYCLE_LEFT_RIGHT
#define ENABLE_RGB_MATRIX_RAINBOW_MOVING_CHEVRON
