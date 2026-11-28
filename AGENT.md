# VFX: guide to implementing support in a firmware

VFX is a native effect that the pedal loads from a file: code, name, knobs and DSP cost in a record identical to a factory effect, stored in memory
the user can write. At boot, the firmware validates the files and appends them to its effect lists. The specification is in **alpha**: format and
commands may change.

This guide is for a developer, or an AI agent, who is going to **implement support in a firmware** (any manufacturer or model) or **create effects**
for a firmware that already supports it. The parts marked **GP-150 example** show how the reference implementation (Valeton GP-150, firmware V1.1.1,
verified on the device) solved each point. They are strategies to adapt: **its addresses and limits are not valid on any other firmware**.

## 1. Rules for whoever executes (mandatory for agents)

1. Never write firmware or a slot to the device without the owner's explicit authorization. Say beforehand what will be overwritten.
2. Have the original firmware and a recovery mode that does not depend on the modified firmware **before** the first write.
3. Do not reuse addresses from another firmware or version. Check the original bytes before changing any of them, and refuse if they do not match.
4. In your report, separate what was verified in an emulator or simulation, what was verified on the device and what was not verified.
5. A VFX effect is native code without isolation. The CRC detects corruption, not authorship. Do not load a file of unknown origin.
6. Read [LESSONS.md](LESSONS.md) before analyzing a firmware and record new lessons while you work (section 12).

## 2. The kit

Clone `https://github.com/ricardojlrufino/vfx-guitar-plugin-spec`. All paths below are relative to its root.

| File | What it is |
|---|---|
| `AGENT.md` | this guide |
| `LESSONS.md` | lessons learned in reverse engineering; you add yours (section 12) |
| `pack.py` | C + manifest → VFX file. Only the Python standard library and Zig |
| `target-gp150.json` | the target description: compiler flags, memory windows, file, slots |
| `upload.py`, `protocol.py` | reading the slots and uploading to a slot (GP-150 USB-MIDI protocol) |
| `namb-header.bin` | header of the file that the GP-150 upload accepts |
| `sdk/` | effect SDK: the ABI header and the minimal runtime |
| `example/` | `half` (stateless) and `echo` (with a buffer) |

There is no firmware, flasher, emulator or code that patches the GP-150 firmware here: firmware support is what you implement (sections 4 and 5).

```sh
# Python 3.10+ and Zig 0.14 on PATH (or $ZIG)
python pack.py example/half.json -o half.vfx
python pack.py example/echo.json -o echo.vfx
python upload.py half.vfx --snap 60 --name @Half --dry-run    # builds the message, opens no port
python upload.py --list                                        # what the slots hold (read only)
```

Listing needs `pip install mido python-rtmidi` and the GP-150 turned on. Actually uploading also needs a GP-150 **that already has VFX support** and
the owner's authorization.

## 3. The parts

| Part | Responsibility | Defined by |
|---|---|---|
| Effect ABI (SDK) | signature of `Init` and `Process`, audio, knobs, memory | each firmware |
| Effect record | metadata, parameters and code | each firmware (use the one it already has) |
| `VFX` container | version, block, size and CRC around the record | VFX |
| Storage | where the user writes the files | each firmware |
| Boot loader | validate, copy, append to the lists | each firmware |
| Protocol | upload to a slot, slot names, effect query: the same on every firmware (sections 9 and 10) | VFX |
| Build and upload | generate and install the file | `pack.py`, `upload.py` adapted |

## 4. What the firmware must offer

With the source code you implement it directly. When patching a binary you must **find and prove** each item.

| Requirement | Why | GP-150 example |
|---|---|---|
| Effect lists that can be changed in RAM, used by **all** readers (screen, preset load, protocol) | a reader that looks at another copy ignores the effect or breaks | the library is copied from flash to SDRAM at boot; each block has a `[count, pointers...]` table |
| A point in the boot after the library is loaded and before the first preset | the active preset may use a VFX | hook in the function that loads the library (a single caller) |
| User-writable storage, readable at that point | install without reflashing the firmware | reuses the NAM (20) and SnapTone (50 user) capture slots, which already have an upload protocol |
| A fixed memory window per block | the code is linked in advance; there is no relocation | the firmware's own window table; the effect loader copies the code into the window |
| Presets store a stable identifier (fxid), not the position | adding or removing effects does not change presets | the firmware already did this and falls back to the first effect when the fxid does not exist |
| Free RAM for the copies and the new tables | the records stay available all the time | 1 MB of SDRAM proven to be unused |

Method for binary patching: (1) find the library load; (2) list every reader of the lists; (3) prove that the chosen RAM is not written, in emulation
and then with a canary on the device; (4) install the hook, checking the original bytes; (5) test with the whole firmware in emulation; (6) only then
flash.

## 5. The boot loader

Generic algorithm:

```
vfx_boot():
    load_factory_library()                      # the original one, first
    if it failed: return
    for each slot, in a fixed order:
        validate the file signature, "VFX\0", version, allowed block, size (within the slot and the maximum), alignment
        validate the record fields (size, offsets, signature)
        copy to RAM and check the CRC32 OVER THE COPY
        discard an fxid already used in the block (the factory one, or the earlier slot, wins)
    for each block with new effects:
        build a new table: the factory entries, in the original order, then the VFX sorted by fxid
        swap the table pointer in a single store, last
```

Rules that came from practice:

- The loader executes **nothing** from the effect: `Init` and `Process` are called when the effect is selected, through the firmware's normal path.
- Any failure discards only that slot. With no valid files, the firmware behaves like the factory one.
- Trust no field before checking the limits: the slot content is user input.
- Limit the total number of effects and reserve room for the tables before accepting copies.
- Mind cache coherency if the code is written as data and executed afterwards.
- Blocks that are not ordinary effects (capture engine, IR, volume) stay out.

### On the GP-150 V1.1.1

**GP-150 example**, illustrative only: the reference implementation.

| Item | Strategy |
|---|---|
| Hook | the first 8 bytes of `lib_init(dst, max, src)` (`0x3f4c`) become `ldr.w pc,[pc,#0]` + address; a stub redoes the replaced instructions and returns |
| Where the code lives | about 0.75 KB at the end of the app section, executing from flash, no `.data`/`.bss` (work lists on the stack) |
| Scan | NAM 1..20 and then SnapTone 51..100, using the app function that returns each slot's pointer in flash |
| Copies and new tables | SDRAM `0x81D00000..0x81E00000` (1 MB) |
| Swap | the block's table pointer at `L+0x18+4·menu` (`L = *0x20258514`) |
| Accepted blocks | PRE, WAH, DST, AMP, NR, EQ, MOD, DLY and RVB (not NS, CAB or VOL) |
| Limits | 64 effects on the device; record of up to 8 KB, in addition to the slot limit |
| Check | installation refuses if the bytes at the patched addresses are not those of V1.1.1 |

Porting to another model or version requires mapping these addresses and proving on the device that the memory area is free.

## 6. File format

Little-endian. The **container** is the VFX part. The file around it is the same on every firmware as far as a sending tool is concerned: the
container starts at `0x1F0` and the record at `0x210` (section 9).

Container:

| Offset | Field |
|---|---|
| `+0x00` | `VFX\0` (4 bytes: `56 46 58 00`) |
| `+0x04` | u32 container version (GP-150: **3**). A different record layout must use a different version, which defines the fields from `+0x14` on |
| `+0x08` | u32 target block |
| `+0x0C` | u32 record size, multiple of 4 |
| `+0x10` | u32 CRC32 (zlib) of the record |
| `+0x14` | 3 × u32 zero |
| `+0x20` | the record |

**Envelope on the GP-150:** a 7980-byte `.vfx`, so that the capture upload accepts it: `BMAN` header, container at `0x1F0` (record at `0x210`) and, at
`0x18`, the CRC32 of the whole file except those 4 bytes. It is not a NAM model. Blocks: PRE 0, WAH 1, DST 2, AMP 4, NR 5, EQ 7, MOD 8, DLY 9,
RVB 10 (NS 3, CAB 6 and VOL 11 do not take VFX).

**Record (GP-150 layout)**, offsets relative to its start. Use the record your firmware already has; this is the reference one:

| Offset | Field |
|---|---|
| `+0x00` | u32 0 (the firmware writes the load mark here) |
| `+0x04` | u32 total size |
| `+0x08` / `+0x0C` | u32 code offset and size |
| `+0x10` | u32 metadata offset = `0x34` |
| `+0x14` / `+0x18` | u32 informative id / base address of the constants |
| `+0x1C` / `+0x20` | u32 addresses of `Init` and `Process` (Thumb, inside the block's code window) |
| `+0x24` | u32 `0xFFAA55AA` |
| `+0x28` | 12 bytes: `movw r0,#0; movt r0,#0; bx lr` |
| `+0x34` | u32 fxid, u32 name offset, u32 category offset, i32 link (−1), u16 cost, u16 number of parameters, u32 parameters offset |
| parameters | 24 bytes each: u32 name offset, f32 min, max, step, default, u8 idx, u8 f1, u8 f2, u8 f3 |
| after | zero-terminated strings, alignment to 4, code, constants |

## 7. SDK and effects

The ABI belongs to the firmware. **GP-150 example** (`sdk/vfx1_module.h`):

```c
void Init(const float *knobs, const uint32_t *beat_ms);
void Process(float *io, uint16_t nframes, const float *knobs, float *aux,
             const uint8_t *enabled, const uint32_t *beat_ms, void *extra);
```

- `io`: 64 interleaved stereo float frames, 48 kHz, processed in place. `knobs[idx]` is parameter `idx` of the manifest.
- With `*enabled == 0` the output equals the input.
- The loader copies code and constants. It **does not zero RAM or copy initialized data** (`pack.py` refuses `.data`): `Init` prepares all state.
- No libc, no libm. Large buffers with `VFX1_SRAM`.
- `VFX1_INIT(Init)` and `VFX1_PROCESS(Process)` write both signatures. The former names (`gp150_module.h`, `GP150_*`) are still accepted as aliases;
  new code uses `VFX1_*`.

For another firmware, write the equivalent header (signatures, audio format, section macros) and document the loader's guarantees.

Manifest:

| Field | Rule in `pack.py` |
|---|---|
| `name`, `category` | up to 15 and 11 characters; the `@` put in front of the name counts |
| `menu` | a block from the target's list |
| `id` | u32 fxid, unique within the block, the same in every version of the effect. There is no registry across authors yet |
| `cost` | integer 1..100. The GP-150 refuses presets whose sum exceeds 100. Measure the load; never understate it |
| `sources` | C files, relative to the manifest |
| `rodata` | `"code"` (default) or `"sdram"` to move constants out of the code window |
| `params` | up to 15: `name` (up to 11), `min`, `max`, `step`, `default`; optional `idx`, `f1`, `f2` (tempo link), `f3` (display format) |

## 8. Adapting the build to another firmware

1. Copy `target-gp150.json` and adjust: `cflags` (CPU and floating-point ABI), `runtime`, `blocks` (index and `[address, size]` in decimal of the
   code, RAM and SDRAM windows), `max_entry`, `container_version`, `file`, `slots`, `midi_port`.
2. Replace `sdk/` with your header and runtime.
3. If the effect record differs, rewrite `entry()` in `pack.py`. Keep the container at `0x1F0`, and keep the protocol (section 9).
4. `python pack.py effect.json --target target-<model>.json -o effect.bin`

The code is not relocated: an effect is valid for the block, model and firmware version whose windows were used. The container does not declare model
or version yet; control that in distribution.

## 9. Upload

### One protocol for every firmware

A tool that writes VFX must work with any pedal that supports it, changing only the target file. So the protocol below, documented with the GP-150
as reference, is **part of VFX**: when the manufacturer's protocol differs, the **firmware** implements this one (next to its own, which keeps
working), not the tool a new one.

| Same on every firmware | Described by the target file |
|---|---|
| framing, logical message, CRC-8, ACK and the "done" reply (`protocol.py`) | MIDI port name |
| warm-up `0x1070` | the slot areas that exist (at least one) |
| upload `0x1090` / `0x1050`, with 8192 bytes of data | first and last slot of each area, its maximum size and whether the file is cut |
| slot names `0x1092` / `0x1052`, for each area that exists | the blocks |
| slot name rule (`@` and 1 to 14 characters) | container version and record layout |
| effect query `0x1001` (section 10) | |
| file: container at `0x1F0` | file size and header |

- An area uses the commands of NAM (`0x1090`, `0x1092`) or of SnapTone (`0x1050`, `0x1052`). A firmware with a single capture area uses the
  SnapTone ones.
- Slot numbers are the ones the pedal shows, from the first slot of the area. A names reply has record 0 and then one record per slot up to the last
  one at least; its size comes from its header, so it differs between firmwares.
- The firmware stores what its slot holds, starting wherever it wants in the data (it may keep only the container). It answers "done" after the
  write ends, and refuses (no "done") a slot out of range or data without a container that fits.
- The restart command stays optional.

### Read the slots before uploading

Uploading overwrites the slot: read what is in it and show the owner first (rule 1). Every firmware with VFX offers, for each storage area, the
query that returns `(slot, empty, name)` for each slot; an editor shows the list in the slot selection field.

**GP-150 example:** two **factory** queries (they do not depend on VFX support), one per area. Read only.

| Area | Command | Records in the reply | Slots that take VFX |
|---|---|---|---|
| NAM | `0x1092` | slots 1 to 20 (the table goes on beyond them: ignore it) | 1 to 20 |
| SnapTone | `0x1052` | slots 1 to 100 (1 to 50 are factory ones) | 51 to 100 |

Logical message (`01`, CRC-8, u16 length of what follows), sent after the warm-up command `0x1070`:

| Direction | Bytes after the length |
|---|---|
| Query | `03 01` · cmd u16 · cmd u16 · `02 00` (for `0x1092`: `03 01 92 10 92 10 02 00`) |
| Reply (2032 bytes in total) | `03 01` · cmd u16 · cmd u16 · u16 data size (2020) · 101 records of 20 bytes |

| Record | Field |
|---|---|
| `+0x00` | u16 slot number (record 0 is `None`, not a slot) |
| `+0x02` | u16 1 = empty (the name is a default text: do not treat it as content) |
| `+0x04` | 16 bytes: name, up to the first zero or all 16; ignore what comes after the zero |

The query gives the name, not the content: it does not tell a capture from a VFX (the `@` in the name is only a convention). For the effects already
loaded, use the query in section 10. `protocol.py` builds and reads these messages (`list_message`, `parse_slots`).

```sh
python upload.py --list                              # the NAM and SnapTone slots that take VFX
```

### Writing a slot

`upload.py` implements the GP-150 protocol (documented in `protocol.py`): SysEx in 119-byte packets with nibble data, a logical message with CRC-8,
confirmation by ACK. The slot table comes from the target.

| Slot (GP-150) | Command | What is sent | Maximum record |
|---|---|---|---|
| NAM 1 to 20 | `0x1090` | the whole file | 7452 bytes |
| SnapTone 51 to 100 | `0x1050` | the file cut right after the container (4096-byte block) | 3568 bytes |

**Slot name** (16-byte field: up to 15 ASCII characters and a zero; spaces allowed): in a slot with a VFX it is `@` followed by 1 to 14 characters.
The `@` is added by the sender (`upload.py`, `protocol.slot_name`), whether or not the given name has it. Do not confuse it with the effect name, which
is in the record and appears in the block's list (up to 15 characters, including the `@`). On the GP-150, 15 characters were checked in a NAM slot
and in a SnapTone slot.

```sh
python upload.py echo.vfx --snap 60 --name "Lab Echo"     # stores "@Lab Echo"; overwrites the slot: confirm with the owner which one to use
```

Restart the device: the lists are built at boot. Close editors that hold the MIDI port. Do not select in the capture block a slot that holds a VFX
(the engine would read it as a model; untested). On another firmware, keep the scripts and pass its target file (`--target`).

## 10. Protocol query (for editors)

An editor does not know a VFX in advance: the firmware answers command `0x1001` which, given `(block, index)`, returns the list count, whether the
entry is a VFX and the record up to the start of the code (name, cost, parameters). It is also how a sending tool finds out that the firmware has VFX
support. The request and the reply header are the same on every firmware; the record bytes follow the layout of the target's container version.

**GP-150 example:** command `0x1001`, in an empty entry of the MIDI command table. Query (mode 3): `[menu u8][index u16]`. Reply:
`[menu u8][flags u8: bit 0 = VFX][index u16][count u16][0 u16]` + the record up to the code; an index beyond the list returns only the 8 bytes. It
only answers after the editor protocol's warm-up command `0x1070`.

### Restart command (recommended, optional)

The lists are built at boot, so an uploaded file needs a restart. A firmware **may** offer a command that does it. VFX support is complete without it:
an editor must keep working with a firmware that does not have it, by asking the user to turn the device off and on.

If you implement it:

- nothing happens without the key `VFXR` (4 bytes) in the request, so that a stray or probing message never restarts the device;
- the reply leaves **before** the restart, which goes into the normal application, never into the update mode;
- reuse the firmware's own restart or shutdown path, so that the peripherals are left as the manufacturer leaves them;
- check on the device that it restarts, that an uploaded effect is listed afterwards and that a request without the key does nothing.

The command saves nothing: the editor asks the user first (unsaved preset changes are lost) and sends it only after the "done" reply of an upload,
with no save in progress. Without a reply in about 2 seconds, it asks the user to restart the device by hand.

**GP-150 example:** command `0x1002`, in the same table entry as `0x1001`. A set (`P = 00`), sent after the warm-up `0x1070` (the reply depends on it).

| Direction | Bytes after the length |
|---|---|
| Request | `00 01` · `02 10` · `02 10` · `04 00` · `56 46 58 52` |
| Reply | `03 01` · `02 10` · `02 10` · `02 00` · status u16 (0 = restarting) |

The application has no restart command of its own: the routine sends the reply, runs a copy of the application's shutdown sequence (about 200 ms) with
the value it uses for a normal restart, and the application's monitor task resets. The install refuses an application whose sequence differs.
Verified on a GP-150 V1.1.1 device (an uploaded file with a valid and a replaced fxid, listed after the restart); on the GP-180 V1.1.1, in an
emulator only. The request without the key was checked in an emulator only.

```sh
python upload.py --restart                          # restarts the pedal; ask its owner first
```

## 11. Acceptance

Verify in emulation and then on the device:

- with no files, the firmware behaves like the original;
- the effect appears at the end of the right block's list, loads and processes audio as expected (`half` reduces 6 dB);
- transparent bypass; knobs with the manifest's names, ranges and defaults;
- a preset saved with the VFX comes back with it after a restart; without the file, the block falls back to a factory effect without freezing;
- wrong CRC, invalid size, forbidden block and repeated fxid are ignored;
- the DSP cost sum is enforced;
- recovery tested: a defective effect can freeze the device, even at boot if the active preset uses it.

## 12. Lessons learned (mandatory on a new firmware)

`LESSONS.md` keeps the next firmware from repeating a mistake already paid for. It is part of the work, like testing.

**Before starting:** read the whole file and tell the owner which lessons apply to this firmware.

**While working,** record as soon as it happens (do not leave it for the end, or to the conversation's memory):

- a hypothesis that turned out wrong, and what disproved it;
- a difference between emulator and device, a freeze, a refusal or a repeated flash;
- anything that differs from this guide or from the reference firmware (processor, memory, sample rate, format, protocol, update);
- a technique that solved what others did not;
- an existing lesson that was confirmed, does not apply or is wrong: note the model in the entry, without erasing the history.

**How to record:** add to `LESSONS.md`, under the closest topic (create one if none fits), with this template:

```markdown
### A title that already states the rule
- **Source:** manufacturer, model and firmware version. **Evidence:** device | emulator | analysis.
- **Symptom:** what was observed.
- **Cause:** what caused it, or "not confirmed".
- **Rule:** what to do next time.
```

- One lesson per entry, short, so that someone without your context understands and applies it.
- Do not record a guess as a fact: **Evidence** and **Cause** say how far it was verified.
- Address maps, commands and measurements go in the firmware document of your own project, not here. A lesson may quote an address as an example.
- Do not include manufacturer code or bytes, keys, personal data, serial numbers or paths from the machine of whoever ran the work.

**When finishing:** show the owner the new or changed entries, or say there were none, and suggest sending them as a pull request
([CONTRIBUTING.md](CONTRIBUTING.md)). Do not publish or send anything without authorization.

## 13. Open in the alpha

fxid registry across authors; file signing; firmware model and version inside the container; a stable ABI. How the official editor or app behaves
with a VFX has not been tested.
