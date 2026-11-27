/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* Echo: the minimal effect with state. A big buffer in the block's SDRAM window, cleared by Init (the loader zeroes nothing).
 *   knobs[0] Mix 0..100   knobs[1] Repeat 0..90 (feedback)   knobs[2] Time 10..900 ms
 */
#include "vfx1_module.h"

#define LEN 48000u                      /* 1 s at 48 kHz */

static float line[LEN][2] VFX1_SRAM;
static uint32_t pos;

void Init(const float *knobs, const uint32_t *beat_ms)
{
    (void)knobs; (void)beat_ms;
    for (uint32_t i = 0; i < LEN; i++)
        line[i][0] = line[i][1] = 0.0f;
    pos = 0;
}

void Process(float *io, uint16_t nframes, const float *knobs, float *aux,
             const uint8_t *enabled, const uint32_t *beat_ms, void *extra)
{
    (void)aux; (void)beat_ms; (void)extra;
    float mix = knobs[0] * 0.01f, fb = knobs[1] * 0.01f;
    uint32_t delay = (uint32_t)(gp_clampf(knobs[2], 10.0f, 900.0f) * 48.0f);
    for (uint16_t i = 0; i < nframes; i++) {
        uint32_t rd = pos >= delay ? pos - delay : pos + LEN - delay;
        for (int c = 0; c < 2; c++) {
            float y = line[rd][c];
            line[pos][c] = io[2 * i + c] + y * fb;
            if (*enabled)                /* bypassed: the signal goes through, the line keeps running */
                io[2 * i + c] += y * mix;
        }
        if (++pos >= LEN)
            pos = 0;
    }
}
