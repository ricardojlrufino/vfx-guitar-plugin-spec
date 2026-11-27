<p align="center">
  <img src="assets/vfx-logo.webp" alt="VFX logo" width="420">
</p>

<h1 align="center">VFX: Programmable Guitar Effects</h1>

**Specification status: alpha.** The file format, commands and behavior may change without backward compatibility.

VFX is a native effect that a guitar multi-effects pedal loads from a file: code, name, knobs and DSP cost in a record identical to a factory effect,
stored in memory the user can write. At boot, the firmware validates the files and appends them to its effect lists. Instead of waiting for the
manufacturer, anyone with a good algorithm can write an effect for their own gear.

This repository holds the specification, a guide for implementing VFX support in a firmware, the effect SDK, the packer, the upload tool and examples.
The reference implementation is the **Valeton GP-150, firmware V1.1.1**, verified on the device. No other model is supported yet.

## Contents

| Path | What it is |
|---|---|
| [AGENT.md](AGENT.md) | the guide and specification, for developers and AI agents: firmware support, file format, SDK, upload, acceptance tests |
| [LESSONS.md](LESSONS.md) | lessons learned while reverse engineering firmwares; read it before starting, add yours |
| `pack.py` | C + manifest → VFX file (Python standard library and Zig only) |
| `target-gp150.json` | the target description: compiler flags, memory windows, file wrapper, slots |
| `upload.py`, `protocol.py` | list the slots and send an effect to one of them (GP-150 USB-MIDI protocol) |
| `namb-header.bin` | header of the file accepted by the GP-150 upload |
| `sdk/` | effect SDK: the ABI header and a minimal runtime |
| `example/` | `half` (stateless) and `echo` (with a buffer) |
| `tests/` | checks that the examples build and the messages are well formed |

This repository contains no firmware, flasher, emulator or code that patches a manufacturer's firmware. Firmware support is what you implement.

## Quick start

Requires Python 3.10+ and Zig 0.14 on `PATH` (or in `$ZIG`).

```sh
git clone https://github.com/ricardojlrufino/vfx-guitar-plugin-spec.git
cd vfx-guitar-plugin-spec
python pack.py example/half.json -o half.vfx
python upload.py half.vfx --snap 60 --name Half --dry-run    # builds the message, opens no port
```

Reading slots and uploading need `pip install mido python-rtmidi`. Uploading also needs a pedal **whose firmware already supports VFX**.

To hand the work to an AI agent:

```
Read https://github.com/ricardojlrufino/vfx-guitar-plugin-spec (start with AGENT.md) and follow the guide to implement VFX support in my firmware.
Ask for my authorization before writing anything to the device.
```

## Integration examples and cases

| Case | What it shows | Status |
|---|---|---|
| Valeton GP-150, firmware V1.1.1: firmware support | a boot hook adds the effects stored in capture slots to the pedal's own effect lists ([AGENT.md](AGENT.md), sections 4 and 5) | verified on the device |
| GP-150: command-line workflow | `pack.py` builds an effect and `upload.py` lists the slots and sends it | builds are tested here; the upload protocol is verified on the device |
| GP-150: editor integration | the protocol query that lets an editor read effect names, cost and knobs ([AGENT.md](AGENT.md), section 10) | reference implementation |
| ToneFX web studio | writes effects and, from the browser (Web MIDI), sends them to the pedal's slots, only to a firmware with VFX support | separate project, not part of this repository |
| Valeton GP-5 | analysis of a different architecture (two processors, 44.1 kHz), see [LESSONS.md](LESSONS.md) | study only, not supported |
| Valeton GP-180 | same product family; the firmware hook is not mapped for it | not supported yet |

Did you integrate VFX in another pedal, editor or tool? Add your case to this table through a pull request, saying how it was verified.

## Safety

Installing VFX support means flashing unofficial firmware: it can brick the device and may void the warranty. A VFX effect is native code running
without isolation: only load files whose origin you trust. Uploading overwrites the chosen slot. You do all of this at your own risk.

## Contributing

Contributions are welcome: support for new pedals and firmware versions, effects, SDK and tool improvements, fixes to the specification, and
lessons learned (including the failures). See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Copyright (c) 2026 the VFX Guitar Plugin Spec contributors.

You may use, modify and redistribute the specification, tools and SDK, including inside effects of any license, as long as the copyright and
license notice are kept. Provided "as is", without any warranty.

## Trademarks

Independent project, not affiliated with, sponsored or endorsed by Valeton or the Neural Amp Modeler (NAM) project. Names and trademarks belong to
their respective owners. A `.vfx` file borrows the envelope of a capture file so that the pedal accepts the upload; it is not a NAM model.
