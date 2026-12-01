/* SPDX-License-Identifier: MIT */
/* The host target: the effect as a shared library on the computer that builds it, for tests with no device.
 * tools/vfxhost.py loads it. It adds no behaviour: it only hands the descriptor out. */
#include "vfx_effect.h"

#if defined(_WIN32)
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif

EXPORT const struct vfx_effect *vfx_host_effect(void)
{
    return &VFX_DESCRIPTOR;
}
