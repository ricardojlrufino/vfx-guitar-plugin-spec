# Target profile

Everything about one pedal and firmware lives in a **target**, outside this specification: a profile
([`schema/target.schema.json`](../schema/target.schema.json)) and the code that goes with it. The values below are invented.

```json
{
  "spec": "0.2", "id": "example-pedal", "abi": 1,
  "cpu": {"compiler": "zig", "flags": ["-target", "thumb-freestanding-eabihf"]},
  "audio": {"rate": 48000, "max_frames": 64},
  "params": {"max": 8},
  "blocks": {"delay": {"menu": "DLY", "memory": {"fast": 4096, "large": 1048576}},
             "mod": {"menu": "MOD", "memory": {"shared": 12288}}},
  "binding": {"adapter": "adapter.c", "runtime": ["rt.c"], "packer": "pack.py"},
  "provides": ["dry"], "reserved": 32,
  "container": {"max_bytes": 4096},
  "midi": {"port": "Example", "open_command": null},
  "firmware": [{"model": "Example", "version": "1.0", "proof": {"delay": "emulator"}}]
}
```

- `blocks`: only the blocks that accept effects; memory as in [memory](02-memory.md).
- `params.max`: knobs beyond it are hidden, last first (rule P6).
- `midi.length_bytes` (optional, default 3): bytes of `TOTAL` and `OFF` in a transport frame, 3 or 2 ([transport](08-transport.md)). A pedal
  whose firmware reads 14-bit lengths declares 2.
- `proof` per block: `device`, `emulator` or `build`.

## The binding

A target folder holds `target.json`, the **packer** it names and whatever the packer compiles.

The packer is a Python module with `record(job) -> bytes`: it compiles the effect's sources with its **adapter** and **runtime**, links them for the
block chosen, and returns the record the firmware loads. [`tools/build.py`](../tools/build.py) does the rest. `job` holds:

| Field | Content |
|---|---|
| `manifest` | resolved for this target; the packer may complete it (a measured `cost`) and must not change identifier, block or name |
| `descriptor` | what the effect declares |
| `sources`, `cflags` | the effect's C files and the flags its manifest asks for |
| `profile`, `target_dir`, `outdir` | the profile, the target's folder, a folder for intermediate files |
| `block`, `memory` | the block chosen, and `{"state": "fast" \| "large", "buffer_bytes": n}` |
| `knobs` | for each knob of the descriptor, its position on this target, or `None`: the adapter holds it at its default |
| `zig` | the compiler |

| Part | Contract |
|---|---|
| adapter | C compiled with the effect: turns the firmware's calls into [`vfx_effect.h`](../include/vfx_effect.h) calls, including whatever the firmware does not hand over (smoothing, the dry signal) |
| runtime | what the compiler may call; [`runtime/vfx_rt.c`](../runtime/vfx_rt.c) is a start |

Profile fields the builder reads besides those above: `provides` (among `dry`, `double`, `background`: an effect that needs more is not built) and
`reserved` (bytes of fast or shared memory the binding keeps for itself in each block).

A target builds and tests itself with the examples of this repository, without depending on any effect collection. It builds an effect only if
the block, rate, knobs, `needs` and memory allow. A firmware skips an effect whose identifier it already has in that block.

## Building

```sh
python tools/build.py path/to/effect --targets path/to/targets -o dist
```

An effect folder holds `manifest.json` ([authoring](04-manifest.md)) and its sources. The builder checks the effect
([conformance](07-conformance.md)), reads its descriptor without running it, resolves each target, calls its packer and writes one `.vfx` with every
target that worked; the others are reported. With `--target` it rebuilds only those and keeps the rest of an existing file. The packer is Python and
the check runs the effect's native code: build only folders you trust.

## Installing

[`tools/upload.py`](../tools/upload.py) asks the pedal who it is, takes the matching item of a `.vfx`, shows what the slot holds and writes it.
