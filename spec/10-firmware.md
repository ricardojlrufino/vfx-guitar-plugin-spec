# What a firmware does

| Requirement | Why |
|---|---|
| Effect lists it can extend, read by every reader (screen, preset load, protocol) | a reader of another copy ignores the effect or breaks |
| A point at boot after its own library is loaded and before the first preset | the active preset may use an installed effect |
| Storage the user can write, readable at that point | install without reflashing |
| Memory for each block, where the effect was linked | the code is not relocated unless the target says so |
| Presets that store the identifier, not the position | adding or removing effects changes no preset |
| The [transport](08-transport.md) | one tool for every pedal |

## Loading

At boot: load the factory library; then, for each slot in a fixed order, validate the [container](06-container.md) (magic, version, sizes, target,
ABI, accepted block), check the CRC, check that identifier and block match the record, and skip an identifier already
present in that block (the factory one, or the earlier slot, wins). Append to each block's list after the factory entries, sorted by identifier,
and switch to the new list in one store, last.

- Where the CRC is checked is the firmware's choice: over a copy in RAM when the loader copies the slot, or over the stored bytes when it
  has no room to copy them and the effect is read from storage later. Check it over the bytes the firmware uses, after reading every field
  the check depends on, and record the choice in the firmware's analysis.

- The loader runs nothing of an effect: `init` and `process` are called when it is selected, by the firmware's normal path.
- Any failure discards only that slot. With no valid slot the firmware behaves as before.
- Trust no field before checking its limits: a slot holds user input.
- Mind cache coherency when code is written as data and then executed.

## A preset that names a missing effect

The preset keeps the identifier. The block should pass the signal; the firmware must not freeze, whether the preset is selected or active at boot,
and the effect comes back when it is installed again.

## Tails

[Tail](03-tail.md) rules C1 to C5 belong to the effect. Ringing across a preset change (C6) is the firmware's optional feature.
