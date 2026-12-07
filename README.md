<p align="center">
  <img src="assets/vfx-logo.webp" alt="VFX logo" width="420">
</p>

<h1 align="center">VFX: Programmable Guitar Effects</h1>

**Specification status: alpha.** The file formats, commands and behaviour may change without backward compatibility. Firmware support is
**experimental**: this version has been implemented and tried on a device, but no firmware is published as fully conformant.

VFX lets an effect be written once, built for several guitar multi-effects pedals, distributed as one file and installed without reflashing. This
repository is the contract: it names no pedal. What belongs to one pedal and firmware is a **target**, kept with the effect collections that
support it.

## Chapters

| Chapter | About |
|---|---|
| [01 Source interface](spec/01-source-api.md) | writing an effect once |
| [02 Memory](spec/02-memory.md) | state, buffers, placement |
| [03 Tail](spec/03-tail.md) | sounding after bypass |
| [04 Manifest](spec/04-manifest.md) | describing an effect; identifiers; effect lists |
| [05 Effect file](spec/05-effect-file.md) | `.vfx`: manifests and binaries for several targets |
| [06 Container](spec/06-container.md) | what a pedal receives |
| [07 Conformance](spec/07-conformance.md) | testing an effect and a firmware |
| [08 Transport](spec/08-transport.md) | framing and the four commands |
| [09 Target profile](spec/09-target-profile.md) | what a pedal's support consists of; building |
| [10 Firmware](spec/10-firmware.md) | what a firmware does |
| [Versioning](VERSIONING.md) | what each number means |

[AGENT.md](AGENT.md) is the guide for whoever implements VFX in a firmware, person or AI agent. [LESSONS.md](LESSONS.md) holds what went wrong
before: read it first.

## Tools

Python 3.10+ (standard library only) and Zig 0.14 on `PATH` (or in `$ZIG`).

| Command | What it does |
|---|---|
| `python tools/check.py examples/portable/echo.c` | checks an effect on this computer, with no pedal |
| `python tools/build.py EFFECT_DIR --targets DIR -o dist` | builds an effect folder into a `.vfx` |
| `python tools/vfx.py info FILE.vfx` | reads, extracts, merges and lists effect files |
| `python tools/upload.py --port NAME --list` | lists, writes and restarts a pedal over USB-MIDI (needs `mido`, `python-rtmidi`) |
| `python -m unittest discover tests` | the tests of this repository |

Checking runs the effect's native code on your computer, and building also runs the target's packer: use only sources you trust.

## Safety

Adding VFX support to a closed firmware means flashing unofficial firmware: it can brick the device and may void the warranty. An effect is native
code running without isolation: only load files whose origin you trust. Installing overwrites the chosen slot. You do all of this at your own risk.

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md). [MIT](LICENSE). Copyright (c) 2026 the VFX Guitar Plugin Spec contributors. Independent project, not
affiliated with or endorsed by any manufacturer. Names and trademarks belong to their owners.
