# Source interface

**Status: alpha.** How an effect is written once and built for any pedal. This chapter names no device: what a firmware expects belongs to a
target, which adapts this interface to it.

| File | What it is |
|---|---|
| [`include/vfx_effect.h`](../include/vfx_effect.h) | the interface: descriptor, parameters, calls |
| [`include/vfx_math.h`](../include/vfx_math.h) | the math an effect may use |
| [`runtime/vfx_rt.c`](../runtime/vfx_rt.c) | `memset`, `memcpy`, `memmove`, which a compiler may call |
| [`examples/portable/`](../examples/portable) | `gain`, `echo` (buffer), `tremolo` (modulation and options) |

## The descriptor

A source defines one `struct vfx_effect` with `VFX_EFFECT = { VFX_HEADER, ... };`: name, category, block, parameters, memory and calls.
It holds no identifier and no DSP cost: the first comes from a registry and the second from measurement, both outside the source.

| Field | Rule |
|---|---|
| `name`, `category` | 1 to 23 and 1 to 11 ASCII characters; a target may accept fewer |
| `block` | `VFX_GATE`, `VFX_PRE`, `VFX_WAH`, `VFX_DRIVE`, `VFX_AMP`, `VFX_EQ`, `VFX_MOD`, `VFX_DELAY` or `VFX_REVERB` |
| `params`, `nparams` | up to 15, **most important first**; names up to 11 characters, unique |
| `state_size` | bytes per instance, in fast memory when it fits ([memory](02-memory.md)) |
| `buffer_size`, `buffer_min` | bytes of large memory: what the effect would like (may be 0), and the fewest it works with (0 = exactly `buffer_size`) |
| `rates` | the rates it accepts: `VFX_RATE_44100`, `VFX_RATE_48000`; 0 (preferred) = any in the range. A target at another rate does not build it |
| `traits` | `VFX_HAS_TAIL`: may keep sounding when bypassed ([tail](03-tail.md)) |
| `needs` | what a target must offer: `VFX_NEEDS_DRY`, `VFX_NEEDS_BACKGROUND`, `VFX_NEEDS_DOUBLE`, `VFX_STATE_FAST_ONLY` |

A parameter has a range, a step, a default, a unit for the display (percent, dB, ms, s, Hz, kHz, degrees, pan, or a `suffix` of up to 7
characters for any other), optional names for its values, and an optional tempo link (`VFX_TEMPO_SYNCED`
with `sync_param` naming a `VFX_SWITCH` parameter). `VFX_BUFFER_LIMITED` marks one whose
maximum depends on the buffer granted. `VFX_TAIL_SWITCH`
marks the switch of a tail.

## Calls

| Call | When | Contract |
|---|---|---|
| `init(state, buffer, env, knobs)` | before the first block, again when the host reloads the effect | memory holds anything; set all of it. 0 = ready, otherwise the host passes the signal |
| `process(state, io)` | every block, bypassed or not | up to `env->max_frames` stereo frames, interleaved, in place |
| `background(state, knobs)` | outside the audio path | optional; may be interrupted by `process` |

`knobs[i]` is the value of parameter `i`. `io->enabled == 0` means bypassed.

## Rules of a portable effect

| | Rule |
|---|---|
| P1 | Use `env->rate` (44100 to 48000). Size buffers for `VFX_MAX_RATE`. An effect that cannot (filters designed for one rate) declares it in `rates` |
| P2 | Keep everything an instance needs in its state and buffer: no writable statics. Constant tables are fine |
| P3 | No double precision, unless `VFX_NEEDS_DOUBLE` |
| P4 | No library calls: only `vfx_math.h` and what the compiler inlines |
| P5 | Bypassed, the output equals the input after at most one block, except for a declared [tail](03-tail.md) |
| P6 | Order parameters by importance: a target with fewer knobs holds the last ones at their defaults |

## Memory

Sizes, placement and the adjustable buffer: [02-memory.md](02-memory.md). `state` and `buffer` are 8-byte aligned and are not cleared. Pointers into them may be kept in the state: they do not move between `init` and the last
`process`. Nothing is freed: the host simply stops calling.
