#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Send a VFX file to a slot of the pedal over USB-MIDI (GP-150 protocol, protocol.py).

    python upload.py half.vfx --snap 60 --name Half [--dry-run]    # stored as "@Half"
    python upload.py half.vfx --nam 12 --name Half
    python upload.py --list                              # what the slots hold (read only)
    python upload.py --restart                           # optional command: restart the pedal (unsaved preset changes are lost)

Needs `pip install mido python-rtmidi` (not for --dry-run). The slot is OVERWRITTEN. The pedal reads the slots at boot: restart it after (--restart, or by hand).
Another firmware changes the slot table in the target file and, if its upload protocol differs, protocol.py.
"""
import argparse
import json
import os
import struct
import sys

import protocol

HERE = os.path.dirname(os.path.abspath(__file__))


def payload(data, kind):
    """what goes into the slot: the whole file, or (small slots) the file cut right after the container"""
    if data[0x1F0:0x1F4] != b'VFX\0':
        raise ValueError('not a VFX file (no VFX container)')
    n = struct.unpack_from('<I', data, 0x1F0 + 12)[0]
    blob = data[:0x210 + n] if kind['truncate'] else data
    used = 0x210 + n
    if used > kind['max_bytes']:
        raise ValueError('the effect needs %d bytes, this slot holds %d' % (used, kind['max_bytes']))
    return blob


def list_slots(target):
    pedal = protocol.Pedal(target['midi_port'])
    for name, kind in target['slots'].items():
        for slot, empty, text in pedal.slots(int(kind['list_command'], 0)):
            if kind['first'] <= slot <= kind['last']:
                print('%-4s %3d  %s' % (name, slot, '(empty)' if empty else text))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file', nargs='?')
    ap.add_argument('--target', default=os.path.join(HERE, 'target-gp150.json'))
    with open(ap.parse_known_args()[0].target, encoding='utf-8') as f:
        target = json.load(f)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--list', action='store_true', help='show what the slots hold, write nothing')
    g.add_argument('--restart', action='store_true', help='restart the pedal (VFX command), write nothing')
    for k, s in target['slots'].items():
        g.add_argument('--' + k, type=int, metavar='SLOT', help='slot %d..%d' % (s['first'], s['last']))
    ap.add_argument('--name', help='up to 14 ASCII characters; "@" is added in front')
    ap.add_argument('--dry-run', action='store_true', help='build the message, open no port')
    a = ap.parse_args()
    if a.list:
        try:
            list_slots(target)
        except (RuntimeError, OSError) as ex:
            sys.exit('error: %s' % ex)
        return 0
    if a.restart:
        if a.dry_run:
            print('restart message: %s' % protocol.restart_message().hex(' '))
            return 0
        try:
            protocol.Pedal(target['midi_port']).restart()
        except (RuntimeError, OSError) as ex:
            sys.exit('error: %s' % ex)
        print('the pedal is restarting')
        return 0
    if not a.file or a.name is None:
        ap.error('sending needs the file and --name')
    kind_name = next(k for k in target['slots'] if getattr(a, k) is not None)
    kind, slot = target['slots'][kind_name], getattr(a, kind_name)
    try:
        if not kind['first'] <= slot <= kind['last']:
            raise ValueError('%s slot %d: the writable ones are %d..%d' % (kind_name, slot, kind['first'], kind['last']))
        with open(a.file, 'rb') as f:
            blob = payload(f.read(), kind)
        name = protocol.slot_name(a.name)
        msg = protocol.upload_message(int(kind['command'], 0), slot, name, blob)
        print('%s slot %d, name %r: message of %d bytes' % (kind_name, slot, name, len(msg)))
        if a.dry_run:
            return 0
        done = protocol.Pedal(target['midi_port']).transact(msg, want_reply={protocol.P_DONE}, ack_timeout=5.0, reply_timeout=10.0)
    except (ValueError, RuntimeError, OSError) as ex:
        sys.exit('error: %s' % ex)
    print('done; restart the pedal' if done else "the pedal sent NO 'upload done' reply")
    return 0 if done else 1


if __name__ == '__main__':
    sys.exit(main())
