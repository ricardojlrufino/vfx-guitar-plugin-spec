#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Install a .vfx on a pedal over USB-MIDI (spec/08-transport.md). The pedal says what it is; no profile is needed.

    python tools/upload.py --port NAME --list                      what the slots hold (reads only)
    python tools/upload.py --port NAME echo.vfx --slot 3 [--yes]   --yes: overwrite a slot that is not empty
    (an effect larger than the slot goes in parts into slot 3 and the ones after it, or into --slot 3,7,9)
    python tools/upload.py --port NAME --restart                   unsaved preset changes are lost

--open 0xNNNN: the session-opening command some firmwares require. --length-bytes 2: firmwares whose frames carry 14-bit lengths. On Windows the MIDI is the system's own (winmidi.py), nothing to install; elsewhere: `pip install mido python-rtmidi`.
"""
import argparse
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transport                                                        # noqa: E402
import vfxfile                                                          # noqa: E402

BadFile = vfxfile.BadFile


class Midi:
    """a port of mido, as the Link uses one: send(frame), poll() -> frames received"""

    def __init__(self, hint):
        import mido
        self.mido = mido
        names = [[n for n in f() if hint.lower() in n.lower()] for f in (mido.get_output_names, mido.get_input_names)]
        if not all(names):
            raise RuntimeError('no MIDI port matching %r. Outputs: %s' % (hint, mido.get_output_names()))
        self.out, self.inp = mido.open_output(names[0][0]), mido.open_input(names[1][0])

    def send(self, frame):
        self.out.send(self.mido.Message('sysex', data=list(frame[1:-1])))
        time.sleep(0.002)

    def poll(self):
        return [bytes([0xF0, *m.data, 0xF7]) for m in self.inp.iter_pending() if m.type == 'sysex']


def open_port(hint):
    if sys.platform == 'win32':
        import winmidi
        return winmidi.WinMidi(hint)
    return Midi(hint)


class Link:
    """messages over a port: packets, acknowledgements, reassembly"""

    def __init__(self, port, timeout=5.0, length_bytes=transport.LENGTH_BYTES):
        self.port, self.timeout, self.n = port, timeout, length_bytes
        self.seq = random.randint(1, 0x60)
        self.rx, self.acked, self.inbox = {}, set(), []

    def _pump(self):
        for f in self.port.poll():
            if len(f) < transport.header(self.n) + 1:
                continue
            total, off, seq, _ = transport.frame_fields(f, self.n)
            if total == 0:
                if off == 0:
                    self.acked.add(seq)
                continue
            wire = f[transport.header(self.n):-1]
            if f[2] != transport.crc8(f[3:-1]) & 0x7F:
                continue
            data = bytes(wire[i] << 4 | wire[i + 1] for i in range(0, len(wire) - 1, 2))
            got = self.rx.setdefault(seq, bytearray())
            if off == len(got):
                got += data
            if len(got) >= total:
                self.port.send(transport.ack_frame(seq, self.n))
                self.inbox.append(bytes(self.rx.pop(seq)))

    def _wait(self, found, timeout):
        end = time.monotonic() + timeout
        while True:
            self._pump()
            got = found()
            if got is not None or time.monotonic() > end:
                return got
            time.sleep(0.002)

    def ask(self, msg, cmd):
        """send a message, wait for its acknowledgement and for the reply of `cmd` -> the reply's arguments"""
        self.inbox.clear()
        self.rx.clear()
        seq, self.seq = self.seq, self.seq % 0x7F + 1
        self.acked.discard(seq)
        for f in transport.packetize(msg, seq, self.n):
            self.port.send(f)
        if self._wait(lambda: True if seq in self.acked else None, self.timeout) is None:
            raise RuntimeError('the pedal did not acknowledge command 0x%04X' % cmd)

        def reply():
            for raw in self.inbox:
                try:
                    p, got, args = transport.parse_message(raw)
                except BadFile:
                    continue
                if got == cmd and p == transport.P_QUERY:
                    return args
            return None
        args = self._wait(reply, self.timeout)
        if args is None:
            raise RuntimeError('no reply to command 0x%04X' % cmd)
        return args

    def info(self):
        return transport.parse_info(self.ask(transport.info_request(), transport.CMD_INFO))

    def write(self, slot, container):
        status, got = transport.write_reply(self.ask(transport.write_request(slot, container), transport.CMD_WRITE))
        if status:
            why = transport.STATUS[status] if status < len(transport.STATUS) else 'unknown'
            raise RuntimeError('the pedal refused the effect: %s (status %d)' % (why, status))
        if got != slot:
            raise RuntimeError('the pedal answered for slot %d, not %d' % (got, slot))

    def restart(self):
        status, = __import__('struct').unpack_from('<H', self.ask(transport.restart_request(), transport.CMD_RESTART))
        if status:
            raise RuntimeError('the pedal did not restart (status %d)' % status)


def install(link, doc, slot, overwrite=False, say=print):
    """pick the pedal's build, check the slots, write. -> the manifest installed.
    slot: a number, or a list of them. A container larger than the first slot goes in parts (spec/06-container.md): into the slots of
    the list, or into `slot` and the ones after it. Nothing is written unless every slot needed can be."""
    pedal = link.info()
    manifest, container = vfxfile.select(doc, pedal['target'], pedal['abi'])
    by_number = {s['slot']: s for s in pedal['slots']}
    asked = list(slot) if isinstance(slot, (list, tuple)) else [slot]
    for n in asked:
        if n not in by_number:
            raise RuntimeError('the pedal has no slot %d' % n)
    if len(set(asked)) != len(asked):
        raise RuntimeError('a slot is given twice')
    room = by_number[asked[0]]['max_bytes']
    if len(container) <= room:
        pieces, numbers = [container], asked[:1]
    elif pedal.get('max_parts', 0) < 2:
        raise RuntimeError('%d bytes, slot %d takes %d' % (len(container), asked[0], room))
    else:
        if not isinstance(slot, (list, tuple)):
            asked = [n for n in range(slot, slot + pedal['max_parts']) if n in by_number]
        try:
            pieces = vfxfile.split_container(container, [by_number[n]['max_bytes'] for n in asked])
        except BadFile as e:
            raise RuntimeError(str(e))
        if len(pieces) > pedal['max_parts']:
            raise RuntimeError('%d parts, the pedal takes %d' % (len(pieces), pedal['max_parts']))
        numbers = asked[:len(pieces)]
    held = [by_number[n] for n in numbers if not by_number[n]['empty']]
    if held and not overwrite:
        raise RuntimeError('%s: nothing written (--yes overwrites)' % ', '.join('slot %d holds "%s"' % (s['slot'], s['name']) for s in held))
    again = [s['slot'] for s in pedal['slots'] if not s['empty'] and s['slot'] not in numbers
             and s['id'] == '0x%08X' % vfxfile.fxid(manifest['id'])]
    for n, piece in zip(numbers, pieces):
        link.write(n, piece)
    where = 'slot %d' % numbers[0] if len(numbers) == 1 else 'slots %s (%d parts)' % (', '.join(map(str, numbers)), len(numbers))
    say('stored %s in %s; restart the pedal to list it' % (manifest['name'], where))
    if again:
        say('slot %s still holds this identifier: the pedal lists one of them only' % ', '.join(map(str, again)))
    return manifest


def main(argv=None, port=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file', nargs='?')
    ap.add_argument('--port', required=port is None)
    ap.add_argument('--slot', type=lambda v: [int(x) for x in v.split(',')], help='N, or N,M,... for an effect in parts')
    ap.add_argument('--yes', action='store_true')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--restart', action='store_true')
    ap.add_argument('--open', type=lambda v: int(v, 0))
    ap.add_argument('--length-bytes', type=int, choices=(2, 3), default=transport.LENGTH_BYTES,
                    help='bytes of TOTAL and OFF in a frame: the profile\'s midi.length_bytes (default %(default)s)')
    a = ap.parse_args(argv)
    if sum((a.list, a.restart, a.file is not None)) != 1 or (a.file and a.slot is None):
        ap.error('give --list, --restart, or a file with --slot')
    opened = None
    try:
        doc = None
        if a.file:
            with open(a.file, 'rb') as f:
                doc = vfxfile.load(f.read(vfxfile.MAX_FILE + 1))
        if port is None:
            port = opened = open_port(a.port)
        link = Link(port, length_bytes=a.length_bytes)
        if a.open is not None:
            for f in transport.packetize(transport.message(transport.P_QUERY, a.open, b''), 0x7F, a.length_bytes):
                link.port.send(f)
            time.sleep(0.3)
        if a.list:
            pedal = link.info()
            print('%s, ABI %d' % (pedal['target'], pedal['abi']))
            for s in pedal['slots']:
                print('%3d  %6d bytes  %s' % (s['slot'], s['max_bytes'],
                                              '(empty)' if s['empty'] else '%s %s %s' % (s['block'], s['id'], s['name'])
                                              + (' [part %d of %d]' % (s['part'], s['parts']) if s.get('parts') else '')))
        elif a.restart:
            link.restart()
            print('the pedal is restarting')
        else:
            install(link, doc, a.slot if len(a.slot) > 1 else a.slot[0], a.yes)
    except (BadFile, RuntimeError, OSError, ImportError) as e:
        print('error: %s' % e, file=sys.stderr)
        return 1
    finally:
        if hasattr(opened, 'close'):
            opened.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
