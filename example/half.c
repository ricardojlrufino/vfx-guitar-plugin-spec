/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* Half: the smallest effect, no state. Halves the signal (-6 dB): easy to hear, and to check by measuring. The knob does nothing. */
#include "vfx1_module.h"

VFX1_INIT(Init)
{
    (void)knobs; (void)beat_ms;
}

VFX1_PROCESS(Process)
{
    (void)knobs; (void)aux; (void)beat_ms; (void)extra;
    if (!*enabled)                      /* bypassed: transparent */
        return;
    for (uint16_t i = 0; i < nframes * 2u; i++)
        io[i] = io[i] * 0.5f;
}
