# Contributing

Thank you for helping. The project is in alpha: open an issue before a large change, especially one that touches the file format or the ABI.

## What helps

- **Lessons learned**: an entry in [LESSONS.md](LESSONS.md), even without code. Failures save others from bricking a device.
- **New targets**: a pedal or firmware version, as a `target-<model>.json` plus whatever the SDK, `pack.py` or `midi.py` need.
- **Effects**: small, readable examples under `example/`.
- **Specification and tools**: corrections, clarifications, bug fixes.

## How to send it

1. Fork the repository and create a branch.
2. Make one focused change per pull request.
3. Run the tests: `python -m unittest discover tests` (the build tests are skipped without Zig).
4. Open a pull request saying **what was verified and where**: on a device (model and firmware version), in an emulator, by static analysis, or not
   verified. Do not present an untested change as tested.

## Rules

- **Do not submit manufacturer material**: no firmware images, firmware bytes or disassembly dumps, proprietary code, keys, or files you have no
  right to share. Describe formats and strategies in your own words.
- **No personal data**: no serial numbers, account data or local file paths.
- A change to the file format bumps `container_version` and updates [AGENT.md](AGENT.md), `pack.py` and the tests together.
- Addresses and limits belong to one model and firmware version: say which.
- Lesson entries follow the template in [AGENT.md](AGENT.md), section 12.
- Code, comments and documentation are written in English.

## License of contributions

By contributing you agree that your contribution is licensed under `LGPL-3.0-or-later`, like the rest of the project, and you confirm that you have
the right to submit it. Start new source files with `SPDX-License-Identifier: LGPL-3.0-or-later` in a comment.
