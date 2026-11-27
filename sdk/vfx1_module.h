/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* VFX1 effect module SDK: Valeton GP-150.
 *
 * A module is two functions the pedal calls through its library entry:
 *
 *     void Init(const float *knobs, const uint32_t *beat_ms);
 *     void Process(float *io, uint16_t nframes, const float *knobs, float *aux,
 *                  const uint8_t *enabled, const uint32_t *beat_ms, void *extra);
 *
 *   io       nframes stereo frames, interleaved L,R,L,R..., float, processed in place
 *   nframes  64 per block, 48 kHz
 *   knobs    15 floats; knobs[p.idx] is parameter p of the manifest
 *   aux      the dry input of the chain (not needed by ordinary effects)
 *   enabled  *enabled == 0 when the block is bypassed: then io must come out as it went in
 *            (the module may keep running underneath, e.g. to let a delay's repeats ring out)
 *   beat_ms  *beat_ms = 60000 / BPM
 *
 * Init runs on every preset load and chain edit. Process runs every block for every slot, bypassed
 * or not.
 *
 * Memory: each menu has a fixed window (read from the firmware, see target-gp150.json), and the module is
 * linked straight into it - no relocation happens on the pedal.
 *   code + const     -> ITCM window (code_cap bytes, e.g. MOD 16 KB, DLY 12 KB)
 *   static variables -> OCRAM window (DLY has only 3 KB of it, MOD 57 KB)
 *   VFX1_SRAM        -> SDRAM window (big buffers: DLY 4 MB, MOD 380 KB, some menus none)
 *
 * The loader copies code and constants only. It does NOT zero RAM and does NOT copy initialised
 * data: a static variable with an initialiser is refused by the build, and Init must set every piece
 * of state (delay lines included) itself. No libc, no libm: what is here, or what you write.
 *
 * "gp150_module.h" and the GP150_* names are the former spelling and keep working.
 */
#ifndef VFX1_MODULE_H
#define VFX1_MODULE_H

#include <stdint.h>
#include <stddef.h>

#define VFX1_RATE   48000.0f
#define VFX1_BLOCK  64
#define VFX1_PI     3.14159265358979f

/* big buffers: SDRAM window of the menu (uninitialised, clear them in Init) */
#define VFX1_SRAM   __attribute__((section(".sram.bss"), aligned(8)))

#define VFX1_INIT(fn)    void Init(const float *knobs, const uint32_t *beat_ms)
#define VFX1_PROCESS(fn) void Process(float *io, uint16_t nframes, const float *knobs, float *aux, \
                                       const uint8_t *enabled, const uint32_t *beat_ms, void *extra)

void Init(const float *knobs, const uint32_t *beat_ms);
void Process(float *io, uint16_t nframes, const float *knobs, float *aux,
             const uint8_t *enabled, const uint32_t *beat_ms, void *extra);

/* ---- small math, single precision (what the M7 is fast at) ---------------------------------- */

static inline float gp_clampf(float x, float lo, float hi) { return x < lo ? lo : (x > hi ? hi : x); }
static inline float gp_absf(float x) { return x < 0 ? -x : x; }

/* sin(2*pi*ph) for ph in [0,1): parabolic approximation refined once, error < 0.0011 */
static inline float gp_sin01(float ph)
{
    float t = 2.0f * ph - 1.0f;                          /* sin(2 pi ph) = -sin(pi t), t in [-1,1) */
    float y = 4.0f * t * (1.0f - gp_absf(t));            /* parabola through 0, +-1, 0             */
    y += 0.225f * (y * gp_absf(y) - y);                  /* one refinement step                    */
    return -y;
}

/* 2^x, |x| < 30; 0.1 % accuracy, enough for gains and frequencies */
static inline float gp_exp2f(float x)
{
    int i = (int)(x < 0 ? x - 1.0f : x);
    float f = x - (float)i;
    float p = 1.0f + f * (0.6931472f + f * (0.2402265f + f * (0.0555041f + f * 0.0096181f)));
    union { float f; int32_t i; } u = { p };
    u.i += i << 23;
    return u.f;
}

static inline float gp_db_to_gain(float db) { return gp_exp2f(db * 0.16609640f); }   /* 10^(db/20) */

/* smooth saturation, tanh-like, odd, |out| < 1 */
static inline float gp_softclip(float x)
{
    x = gp_clampf(x, -3.0f, 3.0f);
    return x * (27.0f + x * x) / (27.0f + 9.0f * x * x);
}

/* one-pole smoothing coefficient for a time constant in ms */
static inline float gp_smooth_coef(float ms)
{
    return 1.0f - gp_exp2f(-1.442695f * 1000.0f / (ms * VFX1_RATE));
}

#endif
