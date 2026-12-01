/* SPDX-License-Identifier: MIT */
/* LabTremolo: a modulation whose speed does not depend on the sample rate, with named options. */
#include "vfx_effect.h"
#include "vfx_math.h"

static const struct vfx_param params[] = {
    { .name = "Rate",  .min = 0.2f, .max = 12.0f, .step = 0.1f, .def = 4.0f, .unit = VFX_HZ },
    { .name = "Depth", .min = 0,    .max = 100,   .step = 1,    .def = 70,   .unit = VFX_PERCENT },
    { .name = "Wave",  .min = 0,    .max = 1,     .step = 1,    .def = 0,    .options = "Sine\0Triangle\0" },
};

struct state {
    float rate, phase;              /* phase in turns, 0..1 */
    float on;                       /* 0 dry .. 1 effect, moved over a block */
};

static int init(void *state, void *buffer, const struct vfx_env *env, const float *knobs)
{
    struct state *s = state;
    s->rate = env->rate;
    s->phase = 0.0f;
    s->on = 0.0f;
    return 0;
}

static void process(void *state, const struct vfx_io *io)
{
    struct state *s = state;
    float inc = vfx_clampf(io->knobs[0], 0.2f, 12.0f) / s->rate, depth = io->knobs[1] * 0.01f;
    int triangle = io->knobs[2] >= 0.5f;
    float to = io->enabled ? 1.0f : 0.0f, step = (to - s->on) / (float)io->frames, on = s->on;
    for (uint32_t i = 0; i < io->frames; i++) {
        float lfo = triangle ? 1.0f - 4.0f * vfx_absf(s->phase - 0.5f) : vfx_sin01(s->phase);
        float g = 1.0f - depth * 0.5f * (1.0f + lfo);
        on += step;
        g = 1.0f + on * (g - 1.0f);
        io->io[2 * i] *= g;
        io->io[2 * i + 1] *= g;
        s->phase += inc;
        if (s->phase >= 1.0f)
            s->phase -= 1.0f;
    }
    s->on = to;
}

VFX_EFFECT = {
    VFX_HEADER,
    .name = "LabTremolo", .category = "Tremolo", .block = VFX_MOD,
    .params = params, .nparams = VFX_COUNT(params),
    .state_size = sizeof(struct state),
    .init = init, .process = process,
};
