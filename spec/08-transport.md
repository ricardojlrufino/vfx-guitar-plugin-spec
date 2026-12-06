# Transport and commands

One protocol for every pedal: a tool needs only the [profile](09-target-profile.md)'s MIDI port name. A firmware whose own protocol differs
implements this one beside it. [`tools/transport.py`](../tools/transport.py) builds and reads these messages (it opens no port).

**Status:** the framing is in use; the four commands are implemented by one firmware, and proven on its device.

## Framing

SysEx frames: `F0 7F chk TOTAL(3) OFF(3) SEQ IDX data F7`.

- `chk`: CRC-8, polynomial 0x31, start 0, over the bytes after it up to `F7`, `& 0x7F`.
- `TOTAL`, `OFF`: 21 bits each, in three bytes of seven bits, low first: the message length and this packet's offset in it. The message's own
  `length` is 16 bits, so a message, and the container in it, is at most 65535 bytes less its headers; what a pedal takes is its profile's
  `container.max_bytes`.
- A firmware that reads 14-bit lengths (two bytes of seven, up to 16383 bytes a message) declares `midi.length_bytes` 2 in its
  [profile](09-target-profile.md); everything else in the frame is the same. The default is 3.
- `data`: up to 119 bytes of the message per packet, each as two nibbles, high first.
- The receiver acknowledges a whole message with a frame of zero `TOTAL` and `OFF` and the same `SEQ`.

A message: `01 | crc8 | length u16 | P | T | command u16 | command u16 | size u16 | arguments`. `length` and `crc8` cover everything from `P`.
`T` is the command's top nibble. `P`: 0 set, 3 query and reply. A firmware may require a session-opening command before it answers; the profile
names it.

## Commands

| Command | P | Arguments | Reply arguments |
|---|---|---|---|
| `0x1000` write | 0 | u16 slot, u16 0, [container or part](06-container.md) | u16 status, u16 slot; sent after the data is stored |
| `0x1001` query | 3 | u8 block, u8 0, u16 index | an effect description |
| `0x1002` restart (optional) | 0 | `VFXR` | u16 status; sent before restarting |
| `0x1003` information | 3 | none | the pedal and its slots |

Status: 0 stored, 1 no such slot, 2 too large for the slot, 3 unknown format or version, 4 wrong CRC, 5 another target or ABI, 6 block not
accepted, 7 write failed, 8 the record does not match the header.

Slots are numbered from 1 to N; where the firmware keeps them is its own matter. Writing overwrites: a tool shows what a slot holds and asks first.
A slot that holds something other than an effect (a user's capture, say) is reported by `0x1003` as not empty, with identifier 0, block 0 and the
name the device shows; writing an effect there replaces it, and the firmware does not refuse.
Lists are built at boot, so a new effect appears after a restart. Nothing happens on `0x1002` without the key.

## Information (`0x1003`)

`u16 protocol (1), u16 ABI, 16 bytes target, u16 number of slots, u16 parts`, then per slot (40 bytes):
`u16 slot, u16 flags (1 = empty, 2 = holds a part), u32 largest container, u32 identifier, u8 block, u8 part, u8 parts, u8 0,
24 bytes name`.

- `parts` of the head: how many [parts](06-container.md#parts) a container may be cut into; 0 = the firmware takes none.
- `part` (from 1) and `parts` of a slot: only with flag 2.

## Query (`0x1001`)

The same layout on every firmware, whatever its record looks like: the firmware converts. Texts end in zero.

`u8 block, u8 flags (1 = installed from a container), u16 index, u16 count, u16 0`. An index past the list gets these 8 bytes only. Otherwise:

`u32 identifier, u8 block, u8 cost (0 = none), u8 knobs, u8 flags (1 = has a tail), name, category`, then per knob:
`name, f32 min, max, step, default, u8 position, u8 unit, u8 flags, u8 sync knob (0xFF = none), suffix, u8 options, option names`.

- unit: 0 none, 1 percent, 2 dB, 3 ms, 4 Hz, 5 degrees, 6 pan, 7 kHz, 8 s.
- knob flags: 1 tempo synced, 2 switch, 4 limited by the buffer, 8 tail switch.

Decoded, it is the resolved [manifest](04-manifest.md) without the texts a pedal does not keep.
