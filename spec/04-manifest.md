# Manifest

The manifest describes an effect in JSON. It has two forms, one schema ([`schema/manifest.schema.json`](../schema/manifest.schema.json)).

| Form | Written by | Targets | Used in |
|---|---|---|---|
| **authoring** | the author | one or several, in `targets` | an effect's folder or project archive |
| **resolved** | the packer | exactly one | the items of a [`.vfx`](05-effect-file.md), effect lists, a pedal's [query](08-transport.md) once decoded |

`"manifest": 2` marks this version. A file without it is read as a resolved manifest of the earlier kind, with the same field names. A reader
ignores the fields it does not know and keeps them when it writes the file again. The number changes only when a field changes meaning.

## Fields

| Field | Resolved | Meaning |
|---|---|---|
| `target`, `abi` | required | the profile and the version of its record format |
| `block` | required | `gate`, `pre`, `wah`, `drive`, `amp`, `eq`, `mod`, `delay` or `reverb` |
| `menu` | optional | the name the target gives that block. A pitch effect or a filter uses one of the blocks above |
| `id` | required | the effect identifier a preset stores, as text: `"0x0F020901"` |
| `name`, `category` | name required | up to 23 and 11 ASCII characters |
| `cost` | optional | DSP cost 1..100, where the target has one |
| `description`, `origin` | optional | text by language, and where the effect comes from |
| `tail` | optional | the effect may keep sounding when bypassed ([tail](03-tail.md)) |
| `rates` | optional | the rates it accepts; absent = any |
| `params` | required | up to 15 knobs |

A knob: `name` (up to 11 characters, unique), `min`, `max`, `step`, `default`, and optionally `idx` (its position, 0..14; default: its place in
the list), `unit` (`percent`, `db`, `ms`, `s`, `hz`, `khz`, `degrees`, `pan`), `suffix` (up to 7 characters for any other unit), `options`
(one name per value), `switch`, `sync` (the name of the switch that ties it to the tempo), `tail_switch`, `buffer_limited` and `description`.
Fields only one target understands, such as display codes, are allowed and belong to that target.

## Authoring

```json
{
  "manifest": 2,
  "sources": ["echo.c"],
  "id": "0x0F020901",
  "targets": {
    "example-a": {"blocks": ["DELAY", "MOD"], "cost": "auto"},
    "example-b": {"params": {"Time": {"default": 200}}}
  }
}
```

- `sources`: C files, relative to the manifest. With a [portable source](01-source-api.md), name, block and knobs come from its descriptor and the
  manifest only overrides them.
- `compat`: the bridge that adapts a source written for another interface.
- `targets`: only these are built. Per target: `blocks` ([alternative blocks](02-memory.md), in order), `cost`, `params` (changes by knob name,
  `"hidden": true` to leave a knob out), and the target's own fields.
- An authoring manifest holds no address and no code of a target.

## Identifiers

An identifier is unique within a block and never changes between versions of an effect: presets store it. It is **assigned by the registry when
the effect is published**; a registry may reserve ranges for effects that already have their own. Since the identifier is inside the container
and the record, a publisher that assigns one rebuilds or restamps the binaries.

**Provisional range: `0x7F000000` to `0x7FFFFFFF`.** For unpublished effects, left to developers and manufacturers to use as they see fit. The
registry never assigns from it and nobody guarantees it is unique: two effects from different people may clash on a pedal, which then lists only one.
Publishing replaces a provisional identifier with an assigned one, and presets saved with the old one stop finding the effect.

## Effect lists

An editor imports the new effects of one pedal as a list ([`schema/effects.schema.json`](../schema/effects.schema.json)):

```json
{"format": "vfx-effects", "version": 1, "target": "example-a", "generated": "2026-01-01T00:00:00Z",
 "source": {"kind": "files"}, "effects": ["resolved manifests"]}
```

`source.kind` is `files`, `firmware` or `pedal`. The effects are sorted by block and then identifier; the pair does not repeat.
