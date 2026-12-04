# VFX: guide to implementing support in a firmware

For a developer, or an AI agent, who is going to **add VFX to a firmware** (or move an earlier implementation to this version). The contract is in
[spec/](spec/09-target-profile.md); this is the order of work and the rules.

## 1. Rules for whoever executes (mandatory for agents)

1. Never write firmware or a slot to a device without the owner's explicit authorization. Say beforehand what will be overwritten.
2. Have the original firmware and a recovery mode that does not depend on the modified firmware **before** the first write.
3. Do not reuse addresses from another firmware or version. Check the original bytes before changing any of them, and refuse if they do not match.
4. In your report, separate what was verified by tests on a computer or emulator, what was verified on the device and what was not verified.
5. An effect is native code without isolation. CRCs detect corruption, not authorship. Do not load a file of unknown origin.
6. Read [LESSONS.md](LESSONS.md) before analyzing a firmware and record new lessons while you work (section 6).
7. Always keep the analysis of the firmware in `docs/firmware-map.md`, in the working directory of the target project, written in English (section 3, step 1).

## 2. What to read

| Step | Chapters |
|---|---|
| Understand the effect side | [01](spec/01-source-api.md), [02](spec/02-memory.md), [03](spec/03-tail.md) |
| The target | [09](spec/09-target-profile.md): profile, adapter, runtime, packer |
| The firmware | [10](spec/10-firmware.md): requirements, loading, missing effects |
| What goes over the wire | [06](spec/06-container.md), [08](spec/08-transport.md) |
| Proving it | [07](spec/07-conformance.md) |

## 3. Order of work

1. **Find and prove each requirement** of [chapter 10](spec/10-firmware.md). With a closed binary: find the library load; list **every** reader of
   the effect lists; prove that the memory you take is not used, in an emulator and then with a canary on the device.

   **Record every finding in `docs/firmware-map.md`** (that exact path, always English, whatever language the conversation is in), as you
   find it, not at the end. Create it at the first finding; update it, do not start another file. It holds the address maps, commands,
   measurements and the open questions, each marked `device`, `emulator` or `analysis`, plus what is not verified yet. Same restrictions as
   a lesson: no manufacturer code or bytes, keys, personal data, serial numbers or local paths.
2. **Write the target** and build the examples (`tools/build.py`). Compare the audio of a built effect, run in an emulator, with the same source run
   on the computer (`tools/vfxhost.py`).
3. **Boot loader**, tested with the whole firmware in an emulator, including bad containers.
4. **Commands** `0x1000` to `0x1003`, tested against `tools/transport.py` in the emulator, before any device. A firmware whose own protocol differs
   implements this one beside it: the tool does not change.
5. **Device**, read only first (`0x1003`, `0x1001`), then one write to an empty slot the owner chose.
6. Run the firmware list of [chapter 07](spec/07-conformance.md) and record the proof per block in the profile.

## 4. Moving from the earlier alpha (container 3 or 4)

| Earlier | Now |
|---|---|
| a file of another format wrapping the container | the container alone goes to the pedal; the file is JSON ([05](spec/05-effect-file.md)) |
| upload through the manufacturer's capture commands, fixed size | command `0x1000`, the container's size, slots numbered 1..N |
| slot names through factory queries, per storage area | `0x1003` |
| the query returned the firmware's own record | `0x1001` returns one layout on every pedal |
| container 3 / 4 | container 5, which names target and ABI |

There is no compatibility mode: files made for the earlier format are built again. Keep what the user's presets store: the identifier.

## 5. Safety checks in the firmware

Refuse, with the right status, everything [chapter 08](spec/08-transport.md) lists. Validate in the firmware even what the tool validates. Write the
slot only after the whole message arrived and its CRC matched. A restart never happens without its key.

## 6. Lessons learned (mandatory on a new firmware)

`LESSONS.md` keeps the next firmware from repeating a mistake already paid for. It is part of the work, like testing.

**Before starting:** read the whole file and tell the owner which lessons apply to this firmware.

**While working,** record as soon as it happens: a hypothesis that turned out wrong and what disproved it; a difference between emulator and device,
a freeze, a refusal or a repeated flash; anything that differs from this specification; a technique that solved what others did not; an existing
lesson that was confirmed, does not apply or is wrong (note the model in the entry, without erasing the history).

```markdown
### A title that already states the rule
- **Source:** manufacturer, model and firmware version. **Evidence:** device | emulator | analysis.
- **Symptom:** what was observed.
- **Cause:** what caused it, or "not confirmed".
- **Rule:** what to do next time.
```

- One lesson per entry, short. Do not record a guess as a fact.
- Address maps, commands and measurements go in the target's `docs/firmware-map.md`. A lesson may quote an address as an example.
- No manufacturer code or bytes, keys, personal data, serial numbers or paths from the machine of whoever ran the work.

**When finishing:** show the owner the new or changed entries, or say there were none, and suggest sending them as a pull request. Do not publish or
send anything without authorization.

## 7. Open in the alpha

File signing; a stable ABI; a conformance tool for firmwares; how manufacturers' own editors behave with installed effects (untested).
