/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* Former name of the SDK header, kept so existing sources keep building: the GP150_* names are aliases of the VFX1_* ones.
 * New code includes "vfx1_module.h". Both headers and both sets of names can be mixed.
 */
#ifndef GP150_MODULE_H
#define GP150_MODULE_H

#include "vfx1_module.h"

#define GP150_RATE         VFX1_RATE
#define GP150_BLOCK        VFX1_BLOCK
#define GP150_PI           VFX1_PI
#define GP150_SRAM         VFX1_SRAM
#define GP150_INIT(fn)     VFX1_INIT(fn)
#define GP150_PROCESS(fn)  VFX1_PROCESS(fn)

#endif
