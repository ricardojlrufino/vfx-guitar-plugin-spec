# VFX: lessons learned in firmware reverse engineering

What went wrong, or nearly did, while analyzing and modifying firmwares for VFX. Read it **before** starting a new firmware and add what you learn
(rules and entry template in [AGENT.md](AGENT.md), section 6).

Addresses and numbers belong to the firmware named in **Source**: they are examples and are not valid elsewhere. **Evidence** says where the lesson
was observed: `device`, `emulator` or `analysis` (reading the binary or captures).

## Method

### An emulator stub must honor the same contract as the real function
- **Source:** GP-150 V1.1.1. **Evidence:** device.
- **Symptom:** the code passed in the emulator and failed on the device; it cost three diagnostic flashes.
- **Cause:** the app function returned the data pointer; the stub returned the address of a cell holding the pointer.
- **Rule:** before writing a stub, check in the original caller what the function receives and returns, including the level of indirection.

### Check the ABI at the caller before emulating
- **Source:** GP-5. **Evidence:** emulator and analysis.
- **Symptom:** the processing function of some blocks seemed to do nothing.
- **Cause:** the work went through an accelerator, with a handshake the emulator did not know about.
- **Rule:** read the whole caller. Output equal to input may be an unmodeled peripheral, not an empty function.

### The emulator does not prove the device
- **Source:** GP-150 V1.1.1. **Evidence:** device.
- **Symptom:** boot freeze (black screen, backlight only) with an image that passed the tests.
- **Cause:** `Init` copied and executed code at boot, with a storage pointer valid only during `Init`. Execution from code memory, cache and pointer
  lifetime were not modeled.
- **Rule:** everything the firmware initializes runs at boot if it is in the active preset. In `Init`, only copy and prepare; execute later. Have
  recovery tested before the first flash.

### A short test, or one that changes two things, lies
- **Source:** GP-150 V1.1.1. **Evidence:** emulator.
- **Symptom:** "identical" delays that were only repeating the dry signal; a wrong conclusion about a sample rate change.
- **Cause:** the window ended before the first echo; the comparison changed the rate label without changing the samples.
- **Rule:** run until the repeats and the tail show up, change one variable at a time and use a resolution finer than the difference being measured.
  A best fit at the edge of a search range means the model is wrong.

### A test can pass by accident
- **Source:** GP-150 V1.1.1. **Evidence:** emulator.
- **Symptom:** a selection test passed even with the value ignored.
- **Cause:** the preset load overwrote the knob written before it, and the preset's value led to the same expected result.
- **Rule:** check the state after all loads and use an expected value different from the default.

### Rebuild the start-up RAM image before searching for pointers
- **Source:** Valeton GP-50 V1.1.0, DSP firmware. **Evidence:** analysis.
- **Symptom:** a search for every literal and `movw/movt` pair pointing at the module library and at the overlay RAM found no loader.
- **Cause:** the library base was an immediate passed as an argument, and the per-block destination table lived in initialized data that the
  image stores compressed (the compiler's scatter-load decompresses it at start-up), so its pointers never appear in the file.
- **Rule:** reproduce the start-up scatter-load (copy, zero and decompress regions) and search the resulting RAM image too; follow the link
  command handlers to their consumer instead of searching for addresses alone.

## Hardware, audio and memory

### Do not assume the architecture or the sample rate
- **Source:** GP-5, compared with the GP-150 from the same manufacturer. **Evidence:** analysis and emulator.
- **Symptom:** what held for one model did not apply to the other.
- **Cause:** the GP-5 has two processors, the library is split between them (code on one, metadata on the other) and audio runs at 44.1 kHz, not 48.
- **Rule:** identify the processor of each section and measure the rate (through the echo of a factory delay) before porting anything.

### Limits inherited from another model reject the right firmware
- **Source:** GP-5. **Evidence:** analysis.
- **Symptom:** the tool refused the original firmware.
- **Cause:** a flash limit copied from the other model.
- **Rule:** addresses and limits are target parameters, checked on every model and version.

### Buffers and state have a size fixed at compile time
- **Source:** GP-150 V1.1.1. **Evidence:** emulator.
- **Symptom:** echoes at wrong times; a relocated module passed in the emulator but would have written into the neighboring block's code.
- **Cause:** the time limit went past the circular buffer; there was state stored after the code, outside the declared sections.
- **Rule:** measure every memory access, flag the ones leaving the window and reduce the knob range when the buffer cannot hold it.

### DSP cost may be checked in several places
- **Source:** GP-150 V1.1.1. **Evidence:** device.
- **Symptom:** a block would not turn on although the meter showed headroom.
- **Cause:** five functions summed the cost for the limit through a different path than the meter.
- **Rule:** when you change how an effect is identified, find **all** readers. Declare the cost from the measured peak, not the average.

### The UI assumes the entry does not change while on screen
- **Source:** GP-150 V1.1.1. **Evidence:** emulator.
- **Symptom:** the screen stopped on an invalid memory read.
- **Cause:** the entry's knob count changed with the knob page open. A selection knob without a label list also stopped the screen.
- **Rule:** do not change the parameter count while it is in use, and do not use a display format without checking the data it reads.

### The app clamps values to the entry's range
- **Source:** GP-150 V1.1.1. **Evidence:** device.
- **Symptom:** a sent value arrived truncated.
- **Cause:** the app fitted the knob to the declared range before the code saw it.
- **Rule:** the declared range must cover every value a preset may store.

### A patch with no RAM of its own can keep its state inside an allocation the firmware reaches through a global
- **Source:** Valeton GP-50 V1.1.0, DSP firmware. **Evidence:** emulator.
- **Symptom:** the loader patch, appended to code that runs from flash, needed to remember the accepted slots for a later list query, and the
  firmware had no free static RAM proven unused.
- **Cause:** the firmware's RAM was laid out by its own linker; a word that looks unused may belong to a region zeroed or reused at start-up.
- **Rule:** allocate from the firmware's own heap a larger copy of a structure it already reaches through one global (here the library
  header), put the patch's state after the original fields with a marker, build everything, and switch the global last. Link the patch so
  that any RAM variable is an error.

### When there is no room to copy a slot, the CRC is checked where the effect is read from
- **Source:** Valeton GP-50 V1.1.0, DSP firmware. **Evidence:** analysis.
- **Symptom:** the loader could not check the CRC over a copy: the largest module is many times the processor's free heap.
- **Cause:** the firmware copies a module from storage into its block's window each time the effect is selected, not at boot.
- **Rule:** check the CRC over the stored bytes the firmware will copy from, record that choice, and accept that a later change to storage
  is not caught until the next boot ([`spec/10`](spec/10-firmware.md) leaves the place to the firmware).

## Protocol, storage and flashing

### An unanswered query may be a missing handshake
- **Source:** GP-150 V1.1.1. **Evidence:** device.
- **Symptom:** the slot names query got no answer.
- **Cause:** the warm-up command that the official editor sends first was missing.
- **Rule:** capture the official editor's whole session, not just the message of interest, before concluding that a command does not exist.

### The MIDI port may be exclusive and hang whoever opens it
- **Source:** GP-150, on Linux. **Evidence:** device.
- **Symptom:** the flashing tool stopped without a message.
- **Cause:** a browser tab using Web MIDI held the port, and the open call blocked forever.
- **Rule:** open without blocking, report who holds the port and check it before starting any flash.

### Changing a storage geometry may erase the user's data
- **Source:** GP-150 V1.1.1. **Evidence:** analysis.
- **Cause:** the app checks the storage header at boot and reformats if it does not match the constants in the code.
- **Rule:** before adding slots, find that check and tell the owner what will be erased. Prefer reusing the existing format.

### A flash region with no references is not a free region
- **Source:** GP-150 V1.1.1. **Evidence:** analysis.
- **Cause:** no constant pointing to an area does not prove it is unused.
- **Rule:** prove it with a canary on the device (write, restart, use, read) before storing anything there.

### An erased run of flash may still be read through a computed address
- **Source:** Valeton GP-50 V1.1.0. **Evidence:** analysis.
- **Symptom:** a block of erased flash right after the effect library looked free; in fact a data table sat in the middle of it, and the
  factory-preset reader reached into it.
- **Cause:** the earlier check sampled the region coarsely; the preset reader computes `base + slot * size` for slot numbers past the
  factory presets that exist, guarded only by a two-byte signature, and two other tables were reached through argument constants.
- **Rule:** map erased runs at fine granularity, follow every reader that computes an address from an index (with its largest index), and
  keep stored data from forming a valid signature at any position such a reader may land on.

### Record where every claim about the flasher came from
- **Source:** GP-5. **Evidence:** capture analysis.
- **Symptom:** the official program refused the update in a virtual machine, and the protocol known from another model did not fit.
- **Cause:** framing, bootloader USB identification and checks differ between models of the same manufacturer.
- **Rule:** send nothing to a bootloader using a protocol inferred from another model. Without a capture or the flasher code for that model, stop and
  ask for authorization.

### A missing restart command can be built from the firmware's own reset path
- **Source:** Valeton GP-150 and GP-180 V1.1.1. **Evidence:** analysis and emulator; device (GP-150).
- **Symptom:** the protocol had no command to restart the device; only one that restarts into the update mode.
- **Cause:** both ways into a reset share a request variable in RAM and one monitor task; no command writes the normal-restart value alone.
- **Rule:** follow the update command to the reset and look for the other values its monitor accepts. Run the manufacturer's shutdown sequence
  instead of writing the reset register directly. Prefer a copy that writes the normal value from the start over calling the update routine and
  changing its value afterwards (a race against the monitor); check the copied sequence against the application's code at install.

### A preset that names a missing effect keeps its identifier
- **Source:** Valeton GP-150 V1.1.1. **Evidence:** device.
- **Symptom:** the file in a slot was replaced by the same effect with another fxid, and the preset that used the old one was selected and then
  restarted with.
- **Cause:** the block passed the audio unchanged (no freeze); the preset still held the old fxid, and the effect came back as soon as a file with
  that fxid was listed again, without saving anything. What the screen showed was not checked.
- **Rule:** never change an effect's fxid between versions. Test the missing-effect case on every firmware, both selecting the preset and booting
  with it.

### A device may have more than one message link: prove on the one the cable uses
- **Source:** Valeton GP-150 V1.1.1. **Evidence:** emulator.
- **Symptom:** a proof of long messages passed, but its replies never reached the USB endpoint.
- **Cause:** two instances of the same message library dispatch to the same handlers; the first one found was not the USB one.
- **Rule:** inject at the endpoint's own read function and check what its write function sends, framing and acknowledgement included.

### Check the device's power before a long update
- **Source:** Valeton GP-150 V1.1.1. **Evidence:** device.
- **Symptom:** the update failed twice when the device left the USB bus, 42 s into a transfer and again while idle in update mode.
- **Cause:** not confirmed; the owner suspects the battery, the device was also turning itself off.
- **Rule:** make sure the device is powered for the whole update and stays on the bus for a while before starting. The bootloader was left
  untouched and the same image was written on a later attempt.

### An emulator that stubs the flash driver says nothing about writing the flash
- **Source:** Valeton GP-150 V1.1.1. **Evidence:** device.
- **Symptom:** a new write command passed every emulator test; on the device the data was stored and then the device froze before replying.
- **Cause:** not confirmed. The handler ran from the memory-mapped flash it was asking to write; erase, program and caches are stubbed or absent
  in the emulator.
- **Follow-up (device):** moving the handler to RAM, with the data cache cleaned and the instruction cache invalidated after the copy, ended
  the freeze (nine writes). Treat code that writes the flash it runs from as unsafe.
- **Rule:** list what the emulator replaces next to every proof. Treat the first write by new code as untested: have the owner at the device and
  a way to read back what happened.

### Before calling a compressed image risky to rebuild, recompress the original
- **Source:** Valeton GP-50 V1.1.0, firmware image. **Evidence:** analysis.
- **Symptom:** the image payload is one compressed stream; the plan counted rebuilding it as a risk, since the loader might
  want a stream with particular properties.
- **Cause:** the vendor used a standard compressor at its default level: compressing the decompressed payload again with
  the same library gave the original file byte for byte.
- **Rule:** decompress the original, compress it again with the likely library and levels, and compare. A byte-identical
  rebuild removes the format risk; keep it as a test of the image tool, and check every rebuilt image by decompressing it
  with a second, independent decoder.

## Build

### Confirm that the image contains the new version
- **Source:** GP-150 V1.1.1. **Evidence:** device.
- **Symptom:** the change did not show up after flashing.
- **Cause:** the image had not been rebuilt after the loader code changed.
- **Rule:** rebuild and check the image (hash or expected excerpt) before flashing.

### Compiler optimization can overflow the window
- **Source:** GP-150 V1.1.1. **Evidence:** emulator and device.
- **Symptom:** the code barely fit in the available space.
- **Cause:** `-O2` inlines and unrolls loops; with `-Os` the same code went from about 4.1 KB to 2.3 KB.
- **Rule:** measure size part by part before cutting features, and try `-Os` on anything that is not on the critical audio path.

### What does not go into the file must be refused
- **Source:** GP-150 V1.1.1. **Evidence:** emulator.
- **Symptom:** constants were left behind without warning.
- **Cause:** the format carried only the code, and the packer accepted sections it did not copy.
- **Rule:** the packer fails, with a message, on any section or option the loader does not support.

### A reference run must start from the target's defaults, not the effect's
- **Source:** Pocket Master CFW1.1, effects repository. **Evidence:** emulator.
- **Symptom:** the emulated pedal and the same source on the computer differed by one echo (0.2 of full scale) at block 84.
- **Cause:** the buffer the target grants cuts a knob range (Echo's Time to 122 ms) and its default with it; the host instance started
  from the effect's own default (300 ms) and clamped it to the buffer's length instead, a different delay.
- **Rule:** build the reference instance with the knob values the target's manifest declares, not the source's, and grant it the same buffer.

### Data only one processor can read needs a question to that processor
- **Source:** Pocket Master CFW1.1 (two processors). **Evidence:** emulator.
- **Symptom:** the command that lists the slots (identifier, block, name of each) could not be answered by the processor that speaks USB.
- **Cause:** the slot contents live in the flash the other processor owns and validates; the USB side only keeps the clone names.
- **Rule:** extend the existing internal query of the owner (here one more category of command 0x3000) and answer from live data, never from a cache that a native editor command can make stale. Tests must run the other task while the first waits.

### A time constant computed with a coarse exponential depends on the sample rate
- **Source:** waveod blocks run at 44.1 and 48 kHz. **Evidence:** computer and emulator.
- **Symptom:** a compressor's release of 300 ms measured about 40 % off, and differently at 44.1 and at 48 kHz; a modulation whose speed was
  divided by a fixed 44100 ran 8.8 % fast at 48 kHz.
- **Cause:** the smoothing coefficient is `1 - 1/(ms * rate / 1000)`, about 0.9999, and the exponential that computed it had a relative error
  of 8.5e-5, as large as the `1/(...)` that matters. Constants designed for one rate stayed in the code as well.
- **Rule:** compute coefficients with a function whose error is far below the coefficient's distance from 1, and take every rate-dependent
  constant from the rate the host passes. Test with the same signal, defined in time, at both rates, and compare the output at the same instants.

### A block designed for one rate says so, and the checks must not stop at the first mistake
- **Source:** the ten modulation, delay, reverb and synth blocks of waveod. **Evidence:** computer and emulator.
- **Symptom:** none of the sixteen blocks built at first: `__builtin_fmaxf` became a libm call on the generic core, `double` code broke the
  descriptor link, `"2x\0" "4x\0"` written as `"2x\04x\0"` made one option, and a `poll()` had no `background()`.
- **Cause:** (1) the builtins have no instruction on a core without ARMv8 FP; (2) the descriptor link ran the linker's undefined-symbol check on
  code it never runs; (3) `\0` followed by a digit is an octal escape; (4) the bridge did not map `poll`.
- **Rule:** replace min/max builtins with comparisons in a patch; let the descriptor link ignore unresolved symbols (the portability checks
  report them against what the effect declares); emit each option as its own literal; map `poll` to `background` and declare it.
  A block with constants of 44.1 kHz declares `VFX_RATE_44100` rather than run wrong at 48 kHz; patch only the ones whose rate flows
  from one place (Vibe, Phaser, Flanger), and test with a chord defined in time at both rates against a control with the sweep 9 % faster.
- **Size:** `-Os` made the same modules 20-45 % smaller; measure the container before reaching for a bigger message.
