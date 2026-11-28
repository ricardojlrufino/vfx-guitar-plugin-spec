# SPDX-License-Identifier: MIT
"""The slot side of the editor's USB-MIDI protocol (NAM / SnapTone slots), for upload.py: list and upload.

Wire frame      F0 7F chk TOTAL(2) OFF(2) SEQ IDX nibble-data F7
                chk   = CRC-8 poly 0x31 over the bytes after chk, up to F7, & 0x7F
                TOTAL/OFF = 14-bit, lo7 then hi7; data = 119 bytes per packet, high nibble first
                TOTAL = 0 -> control frame; ACK = all zeros + the SEQ of the acknowledged message
Logical message 01 crc8 len16LE | P T cmd16LE | payload      (crc8 and len cover everything from P on; T = cmd >> 12)
                P: 00 set, 01 upload, 03 query / reply, 09 "done" (pedal)
Upload          P = 01 | payload = 50 10 1C 20 | slot u32 | 50 10 1C 20 | name[16] | the data padded with zeros to 8192
                cmd 0x1090 = NAM slot, 0x1050 = SnapTone slot
Slot names      P = 03, cmd 0x1092 (NAM) or 0x1052 (SnapTone) | payload = cmd u16 | 2 u16; read only, after the 0x1070 warm-up
                reply: P = 03 | cmd u16 | size u16 | records of 20 bytes: slot u16 | empty u16 | name[16] (ends at the first zero)

Restart         optional: P = 00, cmd 0x1002 (VFX command) | payload = cmd u16 | 4 u16 | "VFXR"; after the 0x1070 warm-up
                reply: P = 03 | cmd u16 | size u16 | status u16 (0 = restarting), then the pedal restarts

The upload and the names query are verified on the pedal. The restart is verified on the GP-150.
Needs `pip install mido python-rtmidi`; close anything that holds the pedal's MIDI port (browser editor, Suite).
"""
import random
import struct
import time

P_SET, P_UPLOAD, P_QUERY, P_DONE = 0x00, 0x01, 0x03, 0x09
CMD_OPEN = 0x1070                              # warm-up: queries are only answered after it
CMD_RESTART = 0x1002                           # VFX: restart the pedal
RESTART_KEY = b'VFXR'
TAG = bytes([0x50, 0x10, 0x1C, 0x20])          # observed in the capture
DATA_SIZE = 8192
NAME_FIELD = 16                                # 15 characters and a zero (checked on the pedal)
NAME_MAX = 14                                  # of an effect slot, after its "@"
CHUNK = 119


def crc8(data, poly=0x31):
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ poly) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def slot_name(name):
    """the name of a slot with an effect: "@" (added here, the mark of a VFX in the pedal's lists) and 1..14 characters"""
    bare = name.lstrip('@')
    if not (bare.strip() and len(bare) <= NAME_MAX and all(' ' <= c <= '~' for c in bare)):
        raise ValueError('name must be 1..%d ASCII characters (the "@" is added)' % NAME_MAX)
    return '@' + bare


def message(p, cmd, payload):
    rest = bytes([p, cmd >> 12]) + struct.pack('<H', cmd) + payload
    return bytes([0x01, crc8(rest)]) + struct.pack('<H', len(rest)) + rest


def list_message(cmd):
    """the query for the names of one slot area (0x1092 NAM, 0x1052 SnapTone); with CMD_OPEN it is the warm-up query"""
    return message(P_QUERY, cmd, struct.pack('<HH', cmd, 2))


def restart_message():
    """the request that restarts the pedal (VFX command)"""
    return message(P_SET, CMD_RESTART, struct.pack('<HH', CMD_RESTART, len(RESTART_KEY)) + RESTART_KEY)


def parse_slots(reply):
    """the logical reply of a names query -> [(slot, empty, name)], record 0 ("None") included"""
    out = []
    for o in range(12, len(reply) - 19, 20):
        slot, empty = struct.unpack_from('<HH', reply, o)
        out.append((slot, empty == 1, reply[o + 4:o + 20].split(b'\0')[0].decode('ascii', 'replace')))
    return out


def _frame(body, wire):
    chk = crc8(bytes(body) + bytes(wire)) & 0x7F
    return bytes([0xF0, 0x7F, chk, *body, *wire, 0xF7])


def upload_message(cmd, slot, name, data):
    """the logical message that puts `data` in `slot` (cmd 0x1090 NAM, 0x1050 SnapTone) under `name`"""
    nm = name.encode('ascii')
    if not 0 < len(nm) < NAME_FIELD:
        raise ValueError('name must be 1..%d ASCII characters' % (NAME_FIELD - 1))
    if len(data) > DATA_SIZE:
        raise ValueError('%d bytes, an upload carries %d' % (len(data), DATA_SIZE))
    payload = TAG + struct.pack('<I', slot) + TAG + nm.ljust(NAME_FIELD, b'\0') + data.ljust(DATA_SIZE, b'\0')
    return message(P_UPLOAD, cmd, payload)


def packetize(msg, seq):
    total = len(msg)
    out = []
    for idx, off in enumerate(range(0, total, CHUNK)):
        wire = []
        for b in msg[off:off + CHUNK]:
            wire += [b >> 4, b & 0x0F]
        out.append(_frame([total & 0x7F, (total >> 7) & 0x7F, off & 0x7F, (off >> 7) & 0x7F, seq & 0x7F, idx & 0x7F], wire))
    return out


def ack_frame(seq):
    return _frame([0, 0, 0, 0, seq & 0x7F, 0], [])


class Pedal:
    def __init__(self, port_hint='GP-150', gap=0.002):
        import mido
        self.mido, self.gap = mido, gap
        outs = [n for n in mido.get_output_names() if port_hint.lower() in n.lower()]
        ins = [n for n in mido.get_input_names() if port_hint.lower() in n.lower()]
        if not outs or not ins:
            raise RuntimeError('MIDI port matching %r not found. Outputs: %s' % (port_hint, mido.get_output_names()))
        self.out, self.inp = mido.open_output(outs[0]), mido.open_input(ins[0])
        self.seq = random.randint(1, 0x60)
        self.rx = {}                                  # seq -> [total, bytearray]
        self.acked, self.inbox = set(), []

    def _raw_send(self, f):
        self.out.send(self.mido.Message('sysex', data=list(f[1:-1])))

    def _pump(self, timeout):
        """Read frames until timeout; collect ACKs and complete messages."""
        end = time.time() + timeout
        while time.time() < end:
            got = False
            for m in self.inp.iter_pending():
                if m.type != 'sysex':
                    continue
                got = True
                r = bytes([0xF0, *m.data, 0xF7])
                total, off = r[3] | r[4] << 7, r[5] | r[6] << 7
                seq = r[7]
                if total == 0:
                    if off == 0:
                        self.acked.add(seq)
                    continue
                wire = r[9:-1]
                data = bytes(wire[i] << 4 | wire[i + 1] for i in range(0, len(wire) - 1, 2))
                ent = self.rx.setdefault(seq, [total, bytearray()])
                if off == len(ent[1]):
                    ent[1] += data
                if len(ent[1]) >= ent[0]:
                    self._raw_send(ack_frame(seq))
                    self.inbox.append(bytes(ent[1]))
                    del self.rx[seq]
            if not got:
                time.sleep(0.002)
            yield

    def _wait(self, pred, timeout):
        for _ in self._pump(timeout):
            if pred():
                return True
        return pred()

    def transact(self, msg, want_reply=None, ack_timeout=1.0, reply_timeout=5.0):
        """Send one logical message; return the first reply with P in want_reply (or None)."""
        list(self._pump(0.05))
        self.inbox.clear()
        seq = self.seq
        self.seq = seq % 0x7F + 1
        self.acked.discard(seq)
        for f in packetize(msg, seq):
            self._raw_send(f)
            time.sleep(self.gap)
        if not self._wait(lambda: seq in self.acked, ack_timeout):
            raise RuntimeError('no ACK for SEQ 0x%02X' % seq)
        if want_reply is None:
            return None
        hit = lambda: next((m for m in self.inbox if len(m) > 4 and m[4] in want_reply), None)
        self._wait(lambda: hit() is not None, reply_timeout)
        return hit()

    def query(self, cmd):
        """send the names query of `cmd` (or the warm-up) and return its reply; raises RuntimeError without one"""
        reply = self.transact(list_message(cmd), want_reply={P_QUERY}, ack_timeout=3.0)
        if not reply or reply[6:8] != struct.pack('<H', cmd):
            raise RuntimeError('no reply to the query 0x%04X' % cmd)
        return reply

    def restart(self):
        """restart the pedal; unsaved preset changes are lost. Raises RuntimeError without the reply (a firmware without the command)"""
        self.query(CMD_OPEN)
        list(self._pump(0.3))
        reply = self.transact(restart_message(), want_reply={P_QUERY}, ack_timeout=3.0, reply_timeout=2.0)
        if not reply or reply[6:8] != struct.pack('<H', CMD_RESTART) or reply[10:12] != b'\0\0':
            raise RuntimeError('no reply to the restart command: turn the pedal off and on')

    def slots(self, cmd):
        """[(slot, empty, name)] of one area; writes nothing"""
        self.query(CMD_OPEN)
        list(self._pump(0.3))                         # what the pedal pushes on its own
        return parse_slots(self.query(cmd))
