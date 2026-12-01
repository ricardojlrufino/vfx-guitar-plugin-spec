# The effect file (`.vfx`)

A `.vfx` is JSON in UTF-8: what the targets share at the root, and in `builds` one item per target with its binary
([`schema/vfx.schema.json`](../schema/vfx.schema.json)). One file is enough to distribute and install an effect.

```json
{
  "format": "vfx", "version": 1,
  "name": "Echo", "category": "Delay", "block": "delay", "id": "0x0F020901",
  "params": [
    {"name": "Mix",  "min": 0,  "max": 100, "step": 1, "default": 40,  "unit": "percent"},
    {"name": "Time", "min": 10, "max": 900, "step": 1, "default": 300, "unit": "ms"}
  ],
  "builds": [
    {"target": "example-a", "abi": 1, "menu": "DELAY", "cost": 5,
     "binary": {"encoding": "base64", "data": "..."}},
    {"target": "example-b", "abi": 1,
     "params": {"Time": {"max": 250, "default": 200}},
     "binary": {"encoding": "base64", "data": "..."}}
  ]
}
```

| | Rule |
|---|---|
| I1 | One or more items; the pair `target`, `abi` does not repeat |
| I2 | A target's [manifest](04-manifest.md) is the root plus the item. A field of the item replaces the root's; `null` removes it |
| I3 | `params` is a list at the root; in an item it is an object by knob name, holding only what changes |
| I4 | The order of the root's list is the order of the knobs; an item may move one with `idx` |
| I5 | `"hidden": true` leaves a knob out of a target (the firmware holds it at its default); a knob only one target has is given whole, with `idx` |
| I6 | Cost, menu and a target's own knob fields go in the item |
| I7 | The item's `target`, `abi`, `block`, `id` and `name` match the header of its [container](06-container.md) |
| I8 | A sender decodes and sends only the container of the pedal's item; with none, it says so and sends nothing |
| I9 | An invalid item does not stop the others |
| I10 | A packer adds or replaces an item without changing what the others resolve to |

The binary is protected by the container's CRC. The texts of the JSON are not protected.

## Tool

[`tools/vfx.py`](../tools/vfx.py) reads and puts files together; [`tools/vfxfile.py`](../tools/vfxfile.py) is the same as a module. It needs no
target profile and executes nothing from a file.

| Command | Result |
|---|---|
| `info` | JSON (`"format": "vfx-info", "version": 1`): every item, its manifest or what is wrong with it |
| `extract` | the container, or with `--record` the record, of one target |
| `merge` | the items of several files of one effect |
| `aggregate` | the [effect list](04-manifest.md) of one target |

It exits with a non-zero status when a file or an item asked for is invalid. [`tools/build.py`](../tools/build.py) writes these files from effect
folders and [`tools/upload.py`](../tools/upload.py) installs them ([targets](09-target-profile.md)).
