# Memory

An effect asks for two kinds of memory and never learns where they are:

| | Descriptor | Meant for |
|---|---|---|
| **state** | `state_size` | what every sample touches: filters, positions, small tables. Fast memory when it fits |
| **buffer** | `buffer_size`, `buffer_min` | long lines and large work areas. Large, slower memory |

Pedals differ: some share large pools between the effects of a preset, others give each block a fixed area, and some have a single memory.
The sizes must be known before an effect is loaded, so there is no allocation call. [`tools/placement.py`](../tools/placement.py) decides, at build
time, where the memory goes.

## 1. The state may move to large memory

A target may put the state in large memory when the fast memory of a block is too small. It is slower. An effect whose state must be fast sets
`VFX_STATE_FAST_ONLY`; a block that cannot hold it then refuses the effect.

## 2. Alternative blocks

`block` in the descriptor is the effect's natural kind. A manifest may list, for a target, other blocks that can hold it, in order of preference:
the first one with enough memory is used. This changes where the effect appears in the pedal's menus, never its source.

## 3. Adjustable buffer

With `buffer_min` above zero the effect works with any buffer from `buffer_min` to `buffer_size` (multiples of 8). With `buffer_min` zero it gets
exactly `buffer_size`.

- `env->buffer_bytes` is the size granted. The effect sizes its lines from it.
- A parameter flagged `VFX_BUFFER_LIMITED` (a delay time) shows a smaller maximum: `max * granted / needed`, rounded down to a step and never
  below `min`, where `needed` is `buffer_size` scaled by the target's audio rate over `VFX_MAX_RATE`, the rate capped at `VFX_MAX_RATE` (a 44.1 kHz target needs less than 48 kHz; a faster one needs no more).
  This assumes the buffer grows in proportion to the parameter's maximum.
- A knob may still arrive above that maximum (a preset made on another pedal): the effect clamps what it reads and never leaves its buffer.
- Size `buffer_size` for `VFX_MAX_RATE`, as always.

## Targets

A block's memory is described as `fast` and `large` bytes, or as one `shared` size where state and buffer live together (then the state counts as
fast). Constants a target keeps in the same area are subtracted first. Where several effects share a pool, the numbers are what one instance may
take.
