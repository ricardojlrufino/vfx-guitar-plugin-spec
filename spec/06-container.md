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
