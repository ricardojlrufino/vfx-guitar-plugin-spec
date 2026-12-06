# Container, version 5

What a pedal receives and stores: a 64-byte header and the target's record. Little-endian.

| Offset | Field | Type | Content |
|---|---|---|---|
| `0x00` | magic | 4 bytes | `VFX\0` |
| `0x04` | version | u16 | 5 |
| `0x06` | header size | u16 | 64; a later header may be longer, the record starts where it says |
| `0x08` | total size | u32 | header and record, a multiple of 4 |
| `0x0C` | CRC32 | u32 | zlib CRC32 of the whole container with this field zero |
| `0x10` | target | 16 bytes | the profile's identifier, zero filled |
| `0x20` | ABI | u16 | the version of the target's record format |
| `0x22` | block | u8 | gate 0, pre 1, wah 2, drive 3, amp 4, eq 5, mod 6, delay 7, reverb 8 |
| `0x23` | flags | u8 | 0 |
| `0x24` | identifier | u32 | what presets store |
| `0x28` | name | 24 bytes | up to 23 ASCII characters and a zero |
| `0x40` | record | | the target's format: code, knobs and data the firmware loads |

A firmware refuses a container whose identifier or block differ from the ones in its record, and one made for another target or ABI.

## Parts

A firmware may take a container larger than one slot, cut into **parts**, one per slot. Optional: it says how many parts it takes in the
[information reply](08-transport.md#information-0x1003). The `.vfx` file does not change: the tool cuts the container when it installs it.

A part starts with the container's header, with these differences, and 16 more bytes:

| Offset | Field | Type | Content |
|---|---|---|---|
| `0x00` | magic | 4 bytes | `VFXP` |
| `0x04` | version | u16 | 1 |
| `0x06` | header size | u16 | 80; the data starts where it says |
| `0x08` | total size | u32 | this part, header and data, a multiple of 4 |
| `0x0C` | CRC32 | u32 | zlib CRC32 of this part with this field zero |
| `0x10` to `0x3F` | | | target, ABI, block, flags, identifier and name, as in the whole container |
| `0x40` | index | u8 | 0 to count − 1 |
| `0x41` | count | u8 | 2 or more |
| `0x42` | | u16 | 0 |
| `0x44` | size | u32 | of the whole container |
| `0x48` | whole CRC32 | u32 | the whole container's CRC32 field |
| `0x4C` | | u32 | 0 |
| `0x50` | data | | the next slice of the whole container, header included |

- Each part is written with the same write command, into a slot of its own; the slots need not be next to each other, and the order of
  writing does not matter. The pedal checks each part (CRC, target, ABI, block) before storing it.
- At boot the firmware puts together the parts with the same identifier, count, size and whole CRC32, and checks the result as any container.
  **An incomplete set is ignored.** Overwriting one part removes the effect; the other slots keep their parts until written again.
