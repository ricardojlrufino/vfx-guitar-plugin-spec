# SPDX-License-Identifier: MIT
"""The wire protocol (spec/08-transport.md): framing, messages and the payloads of the four VFX commands.
Pure functions: nothing here opens a port."""
import struct

import vfxfile
from vfxfile import BadFile

P_SET, P_UPLOAD, P_QUERY, P_DONE = 0x00, 0x01, 0x03, 0x09
CMD_WRITE, CMD_QUERY, CMD_RESTART, CMD_INFO = 0x1000, 0x1001, 0x1002, 0x1003
RESTART_KEY = b'VFXR'
CHUNK = 119
LENGTH_BYTES = 3                  # TOTAL and OFF: 7 bits each, low first; 2 is what some firmwares speak (profile midi.length_bytes)
HEADER = 5 + 2 * LENGTH_BYTES      # F0 7F chk, TOTAL, OFF, SEQ, IDX
PROTOCOL = 1
STATUS = ('stored', 'no such slot', 'too large for the slot', 'unknown format or version', 'wrong CRC',
          'another target or ABI', 'block not accepted', 'write failed', 'the record does not match the header')
SLOT = struct.Struct('<HHIIBBBx24s')      # slot, flags (1 empty, 2 a part), room, id, block, part, parts, name
PARAM_SWITCH, PARAM_TEMPO, PARAM_BUFFER, PARAM_TAIL = 0x02, 0x01, 0x04, 0x08
NO_SYNC = 0xFF


def _need(cond, why):
    if not cond:
        raise BadFile(why)


def crc8(data, poly=0x31):
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ poly) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def message(p, cmd, args):
    """01 crc8 len16 | P T cmd16 | cmd16 len16 args"""
    rest = bytes([p, cmd >> 12]) + struct.pack('<HHH', cmd, cmd, len(args)) + args
    return bytes([0x01, crc8(rest)]) + struct.pack('<H', len(rest)) + rest


def parse_message(data):
    """-> (P, command, args)"""
    _need(len(data) >= 12 and data[0] == 1, 'not a message')
    n, = struct.unpack_from('<H', data, 2)
    rest = data[4:4 + n]
    _need(len(rest) == n and n >= 8 and crc8(rest) == data[1], 'message truncated or corrupted')
    p, _, cmd, again, length = struct.unpack_from('<BBHHH', rest)
    _need(cmd == again and length <= n - 8, 'inconsistent command or length')
    return p, cmd, bytes(rest[8:8 + length])


def _frame(body, wire):
    chk = crc8(bytes(body) + bytes(wire)) & 0x7F
    return bytes([0xF0, 0x7F, chk, *body, *wire, 0xF7])


def header(n=LENGTH_BYTES):
    return 5 + 2 * n


def _length(v, n):
    return [(v >> (7 * i)) & 0x7F for i in range(n)]


def frame_fields(f, n=LENGTH_BYTES):
    """a frame -> (TOTAL, OFF, SEQ, IDX); the data starts at f[header(n):-1]"""
    _need(len(f) >= header(n) + 1, 'short frame')
    value = lambda at: sum(f[at + i] << 7 * i for i in range(n))      # noqa: E731
    return value(3), value(3 + n), f[3 + 2 * n], f[4 + 2 * n]


def packetize(msg, seq, n=LENGTH_BYTES):
    """a message -> its SysEx frames; n = bytes of TOTAL and OFF (2: up to 16383 bytes, 3: up to 2097151)"""
    total = len(msg)
    _need(total < 1 << 7 * n, 'message too long')
    out = []
    for idx, off in enumerate(range(0, total, CHUNK)):
        wire = []
        for b in msg[off:off + CHUNK]:
            wire += [b >> 4, b & 0x0F]
        out.append(_frame([*_length(total, n), *_length(off, n), seq & 0x7F, idx & 0x7F], wire))
    return out


def ack_frame(seq, n=LENGTH_BYTES):
    return _frame([*_length(0, n), *_length(0, n), seq & 0x7F, 0], [])


def write_request(slot, container):
    """`container`: a whole one, or one part of one (vfxfile.split_container)"""
    (vfxfile.parse_part if container[:4] == vfxfile.PART_MAGIC else vfxfile.parse_container)(container)
    return message(P_SET, CMD_WRITE, struct.pack('<HH', slot, 0) + container)


def write_reply(args):
    """-> (status, slot)"""
    _need(len(args) >= 4, 'short reply')
    return struct.unpack_from('<HH', args)


def restart_request():
    return message(P_SET, CMD_RESTART, RESTART_KEY)


def query_request(block, index):
    return message(P_QUERY, CMD_QUERY, struct.pack('<BBH', vfxfile.BLOCKS.index(block), 0, index))


def info_request():
    return message(P_QUERY, CMD_INFO, b'')


def info_reply(target, abi, slots, max_parts=0):
    """slots: [(number, empty, max container bytes, id, block, name[, part (1..), parts])] -> args; max_parts: 0 takes no parts"""
    out = struct.pack('<HH16sHH', PROTOCOL, abi, target.encode(), len(slots), max_parts)
    for number, empty, room, eid, block, name, *part in slots:
        i, n = part or (0, 0)
        out += SLOT.pack(number, int(empty) | (2 if n else 0), room, eid, vfxfile.BLOCKS.index(block) if block else 0, i, n, name.encode())
    return out


def parse_info(args):
    _need(len(args) >= 24, 'short reply')
    protocol, abi, target, n, max_parts = struct.unpack_from('<HH16sHH', args)
    _need(protocol == PROTOCOL, 'protocol %d; this tool speaks %d' % (protocol, PROTOCOL))
    _need(len(args) >= 24 + n * SLOT.size, 'slot list truncated')
    slots = []
    for i in range(n):
        number, flags, room, eid, block, part, parts, name = SLOT.unpack_from(args, 24 + i * SLOT.size)
        empty = bool(flags & 1)
        _need(block < len(vfxfile.BLOCKS), 'unknown block')
        slots.append(dict(slot=number, empty=empty, max_bytes=room, id=None if empty else '0x%08X' % eid,
                          block=None if empty else vfxfile.BLOCKS[block],
                          name=None if empty else name.split(b'\0')[0].decode('latin1')))
        if flags & 2:                                   # a part of a larger effect (spec/06-container.md)
            slots[-1].update(part=part, parts=parts)
    return dict(protocol=protocol, abi=abi, target=target.split(b'\0')[0].decode('latin1'), slots=slots, max_parts=max_parts)


def _str(text):
    return (text or '').encode('latin1') + b'\0'


def query_reply(block, index, count, manifest=None, installed=False):
    """what a firmware answers: the header, and the effect's description when the index is in the list"""
    out = struct.pack('<BBHHH', vfxfile.BLOCKS.index(block), int(installed), index, count, 0)
    if manifest is None:
        return out
    m, params = manifest, manifest['params']
    names = [p['name'] for p in params]
    out += struct.pack('<IBBBB', vfxfile.fxid(m['id']), vfxfile.BLOCKS.index(m['block']), m.get('cost', 0),
                       len(params), int(bool(m.get('tail'))))
    out += _str(m['name']) + _str(m.get('category'))
    for i, p in enumerate(params):
        flags = (PARAM_SWITCH if p.get('switch') else 0) | (PARAM_TEMPO if 'sync' in p else 0) \
            | (PARAM_BUFFER if p.get('buffer_limited') else 0) | (PARAM_TAIL if p.get('tail_switch') else 0)
        options = p.get('options', [])
        out += _str(p['name']) + struct.pack('<4f4B', p['min'], p['max'], p['step'], p['default'], p.get('idx', i),
                                             vfxfile.UNITS.index(p.get('unit')), flags,
                                             names.index(p['sync']) if 'sync' in p else NO_SYNC)
        out += _str(p.get('suffix')) + bytes([len(options)]) + b''.join(map(_str, options))
    return out


def parse_query(args, target):
    """-> {block, index, count, installed, manifest or None}: the same manifest a .vfx gives, without what a
    pedal does not keep (descriptions, origin)"""
    at = 0

    def take(fmt):
        nonlocal at
        size = struct.calcsize(fmt)
        _need(at + size <= len(args), 'reply truncated')
        v = struct.unpack_from(fmt, args, at)
        at += size
        return v

    def text():
        nonlocal at
        end = args.find(b'\0', at)
        _need(end >= 0, 'unterminated text')
        s, at = args[at:end].decode('latin1'), end + 1
        return s

    def number(v):
        v = float('%.7g' % v)
        return int(v) if v.is_integer() else v
    block, flags, index, count, _ = take('<BBHHH')
    _need(block < len(vfxfile.BLOCKS), 'unknown block')
    out = dict(block=vfxfile.BLOCKS[block], index=index, count=count, installed=bool(flags & 1), manifest=None)
    if at == len(args):
        return out
    eid, mblock, cost, n, tail = take('<IBBBB')
    _need(mblock < len(vfxfile.BLOCKS) and n <= vfxfile.MAX_PARAMS, 'unknown block or too many knobs')
    m = dict(manifest=2, target=target, block=vfxfile.BLOCKS[mblock], id='0x%08X' % eid, name=text())
    category = text()
    if category:
        m['category'] = category
    if cost:
        m['cost'] = cost
    if tail:
        m['tail'] = True
    params, syncs = [], []
    for _i in range(n):
        p = dict(name=text())
        low, high, step, default, idx, unit, f, sync = take('<4f4B')
        p.update(min=number(low), max=number(high), step=number(step), default=number(default), idx=idx)
        _need(unit < len(vfxfile.UNITS), 'unknown unit')
        if unit:
            p['unit'] = vfxfile.UNITS[unit]
        for bit, key in ((PARAM_SWITCH, 'switch'), (PARAM_BUFFER, 'buffer_limited'), (PARAM_TAIL, 'tail_switch')):
            if f & bit:
                p[key] = True
        suffix = text()
        if suffix:
            p['suffix'] = suffix
        k, = take('<B')
        if k:
            p['options'] = [text() for _o in range(k)]
        params.append(p)
        syncs.append(sync if f & PARAM_TEMPO else NO_SYNC)
    for p, sync in zip(params, syncs):
        if sync != NO_SYNC:
            _need(sync < len(params), 'sync points outside the list')
            p['sync'] = params[sync]['name']
    m['params'] = params
    bad = vfxfile.check_manifest(m)
    _need(not bad, '; '.join(bad))
    out['manifest'] = m
    return out
