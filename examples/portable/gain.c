/* SPDX-License-Identifier: MIT */
/* Gain: the smallest effect with a parameter. The level moves over one block, so a knob or the switch never clicks. */
#include "vfx_effect.h"
#include "vfx_math.h"

static const struct vfx_param params[] = {
    { .name = "Level", .min = -24.0f, .max = 12.0f, .step = 0.5f, .def = -6.0f, .unit = VFX_DB },
};

struct state {
    float gain;                     /* where the last block ended */
};

static int init(void *state, void *buffer, const struct vfx_env *env, const float *knobs)
{
    struct state *s = state;
    s->gain = 1.0f;
    return 0;
}

static void process(void *state, const struct vfx_io *io)
{
    struct state *s = state;
    float to = io->enabled ? vfx_db_to_gain(io->knobs[0]) : 1.0f;
    float step = (to - s->gain) / (float)io->frames, g = s->gain;
    for (uint32_t i = 0; i < io->frames; i++) {
        g += step;
        io->io[2 * i] *= g;
        io->io[2 * i + 1] *= g;
    }
    s->gain = to;
}

VFX_EFFECT = {
    VFX_HEADER,
    .name = "Gain", .category = "Utility", .block = VFX_PRE,
    .params = params, .nparams = VFX_COUNT(params),
    .state_size = sizeof(struct state),
    .init = init, .process = process,
};
