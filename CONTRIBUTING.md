# Contributing

Thank you for helping. The project is in alpha: open an issue before a large change, especially one that touches a format, the protocol or the
source interface.

## What helps

- **Lessons learned**: an entry in [LESSONS.md](LESSONS.md), even without code. Failures save others from bricking a device.
- **Targets and effect collections** live outside this repository ([target profile](spec/09-target-profile.md)); send them to a collection.
- **Examples**: small, readable effects under `examples/portable/`.
- **Specification and tools**: corrections, clarifications, bug fixes.

## How to send it

1. Fork the repository and create a branch.
2. Make one focused change per pull request.
3. Run the tests: `python -m unittest discover tests` (those that compile are skipped without Zig).
4. Open a pull request saying **what was verified and where**: on a device (model and firmware version), in an emulator, by static analysis, or not
   verified. Do not present an untested change as tested.

## Rules

- **Do not submit manufacturer material**: no firmware images, firmware bytes or disassembly dumps, proprietary code, keys, or files you have no
  right to share. Describe formats and strategies in your own words.
- **No personal data**: no serial numbers, account data or local file paths.
- The specification and its tools name no pedal (a test checks it). [LESSONS.md](LESSONS.md) is the exception: there the model is part of the lesson.
- A change to a format or to the protocol updates the chapter, the tools, the schemas and the tests together, and the number in [VERSIONING.md](VERSIONING.md).
- Lesson entries follow the template in [AGENT.md](AGENT.md), section 6.
- Code, comments and documentation are written in English.

## License of contributions

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE), like the rest of the project, and you confirm that you
have the right to submit it. Start new source files with `SPDX-License-Identifier: MIT` in a comment.
