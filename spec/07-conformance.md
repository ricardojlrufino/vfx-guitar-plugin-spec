# Conformance

Of an effect (below) and of a [firmware](#conformance-of-a-firmware).

## An effect

`tools/check.py` builds an effect for the computer it runs on (the **host target**) and checks it with no device. It runs the effect's native code:
only check sources you trust. It runs in a process
of its own, so an effect that crashes is reported as a failure.

```sh
python tools/check.py examples/portable/echo.c          # Python 3.10+ and Zig 0.14
```

| Check | How | Rule |
|---|---|---|
| descriptor is valid | limits, ranges, defaults, option names, sync switch | |
| no writable statics | object file of a freestanding build for a single-precision ARM core | P2 |
| no library calls | undefined symbols other than the memory helpers | P4 |
| no double precision unless declared | double precision helper calls in that object | P3 |
| output is finite at the defaults | one second of tones, noise and silence | |
| finite and inside its memory at every extreme | each parameter at its ends, and all together; guard bytes around state and buffer | |
| stays inside a smaller buffer | at `buffer_min` and halfway, knobs at default and maximum: guards intact, no runaway output | memory |
| does not rely on cleared memory | same output whatever the memory held before `init` | P2 |
| two instances do not disturb each other | a second instance runs between the blocks | P2 |
| bypass gives the input back after one block | switched off after a second of signal, and bypassed from the start; an effect with a tail switch has it off | P5, C4 |
| the tail takes no new input | only with a tail: the same tail with silence and with signal after the fade | C2 |
| the tail rings over the input and ends | only with a tail: heard after the bypass, gone within 30 s at the default knobs | C2, C3 |
| no old audio comes back | only with a tail: bypassed without it for 10 s, then back with a silent input | C5 |
| behaves the same at 44.1 and 48 kHz | output level over time, in 25 ms windows; skipped for an effect that declares one rate | P1 |

## What it does not prove

- **Tails** are checked at the default knobs only. Extreme feedback, and how long a firmware lets a tail run, are not.
- **The rate check is coarse.** It sees times and slow modulation. A filter whose frequency ignores the rate, or a short delay, can pass: test those with
  a measurement of your own.
- Parameter order (P6), sound quality and CPU load are not checked.
- Passing on the computer is not passing on a device: memory sizes, processor speed and the firmware's behaviour belong to each target.

## Conformance of a firmware

Verify in emulation and then on the device. No tool runs this list yet.

- With no installed effect the firmware behaves as before.
- An effect appears at the end of its block's list, loads and processes audio; bypass is transparent; knobs show the manifest's names, ranges and defaults.
- `0x1003` lists the slots truly; `0x1001` gives the same description as the effect file, for installed and factory effects.
- `0x1000` answers with the right status: a good container, a wrong slot, one too large, wrong CRC, another target or ABI, a refused block, a record that does not match.
- Corrupted containers and repeated identifiers are ignored at boot.
- If it takes parts: an effect in parts is listed whatever the slots and the order of writing; with a part missing or corrupted it is not.
- A preset saved with an effect comes back with it after a restart; without the effect, the block does what [missing effects](10-firmware.md) says.
- The DSP cost limit, where there is one, is enforced.
- Recovery is tested before the first write: a faulty effect may freeze the device, even at boot.
