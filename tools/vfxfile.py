# SPDX-License-Identifier: MIT
"""The effect file and what is inside it (spec/04-manifest.md, 05-effect-file.md, 06-container.md).

    container   64-byte header + the target's record: what a pedal receives
    .vfx        JSON: what the targets share at the root, one item of "builds" per target with its container
    manifest    one target's view of the effect (the root plus the item)

Python standard library only. Nothing of a file is executed.
"""
import base64
import binascii
import copy
import json
import math
import struct
import zlib

MAGIC = b'VFX\0'
VERSION = 5
HEADER = struct.Struct('<4sHHII16sHBBI24s')
BLOCKS = ('gate', 'pre', 'wah', 'drive', 'amp', 'eq', 'mod', 'delay', 'reverb')
UNITS = (None, 'percent', 'db', 'ms', 'hz', 'degrees', 'pan', 'khz', 's')     # the numbers of enum vfx_unit
RATES = (44100, 48000)
MAX_PARAMS, NAME_LEN, CATEGORY_LEN, PARAM_LEN, SUFFIX_LEN = 15, 23, 11, 11, 7
MAX_FILE = 4 << 20
PROVISIONAL = (0x7F000000, 0x7FFFFFFF)      # identifiers of unpublished effects (spec/04-manifest.md)
SHARED = ('name', 'category', 'block', 'id', 'description', 'origin', 'tail', 'rates')     # may live at the root
TARGET_KEYS = ('f1', 'f2', 'f3')                    # knob fields of one target: they always go in its item


class BadFile(ValueError):
    pass


def _need(cond, why):
    if not cond:
        raise BadFile(why)


def fxid(value):
    """"0x0F020901" -> int"""
    _need(isinstance(value, str) and value.lower().startswith('0x'), 'id must be a string like "0x0F020901"')
    try:
        n = int(value, 16)
    except ValueError:
        raise BadFile('id %r is not a number' % value)
    _need(0 <= n < 1 << 32, 'id out of range')
    return n


def _ascii(text, limit, what):
    _need(isinstance(text, str) and 0 < len(text) <= limit and all(' ' <= c <= '~' for c in text),
          '%s must have 1..%d ASCII characters' % (what, limit))
    return text


# ---------------------------------------------------------------- container

def pack_container(target, abi, block, effect_id, name, record):
    """effect_id: int; record: the target's bytes (padded to a multiple of 4)"""
    t = _ascii(target, 16, 'target').encode()
    n = _ascii(name, NAME_LEN, 'name').encode()
    _need(block in BLOCKS, 'unknown block %r' % block)
    record = bytes(record) + bytes(-len(record) % 4)
    total = HEADER.size + len(record)
    fields = [MAGIC, VERSION, HEADER.size, total, 0, t, abi, BLOCKS.index(block), 0, effect_id, n]
    fields[4] = zlib.crc32(HEADER.pack(*fields) + record)
    return HEADER.pack(*fields) + record


def parse_container(data):
    """-> {target, abi, block, id (int), name, record, size}; BadFile otherwise"""
    _need(len(data) >= HEADER.size, 'container shorter than its header')
    magic, version, header, total, crc, target, abi, block, flags, eid, name = HEADER.unpack_from(data)
    _need(magic == MAGIC, 'not a VFX container')
    _need(version == VERSION, 'container version %d; this tool reads %d' % (version, VERSION))
    _need(header >= HEADER.size and header % 4 == 0 and header <= total, 'invalid header size')
    _need(total == len(data) and total % 4 == 0, 'size field %d, %d bytes' % (total, len(data)))
    _need(zlib.crc32(data[:0x0C] + bytes(4) + data[0x10:]) == crc, 'CRC does not match')
    _need(block < len(BLOCKS) and flags == 0, 'unknown block or flags')

    def text(raw, limit, what):
        raw, sep, rest = raw.partition(b'\0')
        _need(not rest.strip(b'\0'), '%s has bytes after its end' % what)
        return _ascii(raw.decode('latin1'), limit, what)
    return dict(target=text(target, 16, 'target'), abi=abi, block=BLOCKS[block], id=eid,
                name=text(name, NAME_LEN, 'name'), record=bytes(data[header:]), size=total)


# ---------------------------------------------------------------- parts

PART_MAGIC, PART_VERSION = b'VFXP', 1
PART = struct.Struct('<BBHIII')                  # after HEADER: index, count, 0, size and CRC32 field of the whole container, 0
PART_HEADER = HEADER.size + PART.size            # 80
MAX_PARTS = 255


def split_container(container, rooms):
    """a container larger than a slot -> its parts, one for each of the first slots of `rooms` (what each takes, in bytes) that it needs"""
    parse_container(container)
    chunks, at = [], 0
    for room in rooms:
        if at == len(container):
            break
        n = min((room - PART_HEADER) & ~3, len(container) - at)
        _need(n > 0, 'a slot of %d bytes holds no part' % room)
        chunks.append(container[at:at + n])
        at += n
    _need(at == len(container), '%d bytes do not fit the %d slots given' % (len(container), len(rooms)))
    _need(2 <= len(chunks) <= MAX_PARTS, 'a container goes in 2..%d parts, not %d' % (MAX_PARTS, len(chunks)))
    f = list(HEADER.unpack_from(container))
    whole = f[4]
    out = []
    for i, chunk in enumerate(chunks):
        f[0], f[1], f[2], f[3], f[4] = PART_MAGIC, PART_VERSION, PART_HEADER, PART_HEADER + len(chunk), 0
        tail = PART.pack(i, len(chunks), 0, len(container), whole, 0) + chunk
        f[4] = zlib.crc32(HEADER.pack(*f) + tail)
        out.append(HEADER.pack(*f) + tail)
    return out


def parse_part(data):
    """-> {target, abi, block, id, name, index, count, size, whole_crc, data}; BadFile otherwise"""
    _need(len(data) > PART_HEADER, 'part shorter than its header')
    magic, version, header, total, crc, target, abi, block, flags, eid, name = HEADER.unpack_from(data)
    index, count, zero, size, whole, zero2 = PART.unpack_from(data, HEADER.size)
    _need(magic == PART_MAGIC and version == PART_VERSION, 'not a part of a VFX container')
    _need(header >= PART_HEADER and header % 4 == 0 and header < total, 'invalid header size')
    _need(total == len(data) and total % 4 == 0, 'size field %d, %d bytes' % (total, len(data)))
    _need(zlib.crc32(data[:0x0C] + bytes(4) + data[0x10:]) == crc, 'CRC does not match')
    _need(block < len(BLOCKS) and flags == 0 and not zero and not zero2, 'unknown block or flags')
    _need(2 <= count and index < count and size % 4 == 0 and total - header <= size, 'part numbers do not hold')
    return dict(target=target.rstrip(b'\0').decode('latin1'), abi=abi, block=BLOCKS[block], id=eid,
                name=name.rstrip(b'\0').decode('latin1'), index=index, count=count, size=size, whole_crc=whole, data=bytes(data[header:]))


def join_parts(parts):
    """the parts of one container, in any order -> the container (what a firmware does at boot)"""
    got = [parse_part(p) for p in parts]
    first = got[0]
    _need(all((g['id'], g['count'], g['size'], g['whole_crc']) == (first['id'], first['count'], first['size'], first['whole_crc'])
              for g in got), 'parts of different containers')
    got.sort(key=lambda g: g['index'])
    _need([g['index'] for g in got] == list(range(first['count'])), 'a part is missing or repeated')
    out = b''.join(g['data'] for g in got)
    _need(len(out) == first['size'] and parse_container(out) and HEADER.unpack_from(out)[4] == first['whole_crc'], 'the whole does not hold')
    return out


# ---------------------------------------------------------------- manifest

def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def check_manifest(m):
    """-> [what is wrong] of one target's manifest"""
    bad = []

    def want(cond, why):
        if not cond:
            bad.append(why)

    def text(v, limit, what):
        want(isinstance(v, str) and 0 < len(v) <= limit and v.isascii(), '%s: 1..%d ASCII characters' % (what, limit))
    if not isinstance(m, dict):
        return ['not an object']
    text(m.get('target'), 16, 'target')
    text(m.get('name'), NAME_LEN, 'name')
    if 'category' in m:
        text(m['category'], CATEGORY_LEN, 'category')
    want(m.get('block') in BLOCKS, 'block: one of %s' % ', '.join(BLOCKS))
    try:
        fxid(m.get('id'))
    except BadFile as e:
        bad.append(str(e))
    want('cost' not in m or isinstance(m['cost'], int) and 1 <= m['cost'] <= 100, 'cost: 1..100')
    want('rates' not in m or isinstance(m['rates'], list) and m['rates'] and set(m['rates']) <= set(RATES),
         'rates: a list among 44100 and 48000')
    params = m.get('params')
    if not isinstance(params, list) or len(params) > MAX_PARAMS:
        return bad + ['params: a list of up to %d' % MAX_PARAMS]
    names, knobs, switches = set(), set(), set()
    for p in params:
        if isinstance(p, dict) and p.get('switch'):
            switches.add(p.get('name'))
    for i, p in enumerate(params):
        if not isinstance(p, dict):
            bad.append('params[%d]: not an object' % i)
            continue
        k = 'knob %s' % p.get('name', i)
        text(p.get('name'), PARAM_LEN, k + ' name')
        want(p.get('name') not in names, k + ': name repeats')
        names.add(p.get('name'))
        if all(_number(p.get(f)) for f in ('min', 'max', 'step', 'default')):
            want(p['min'] < p['max'] and p['min'] <= p['default'] <= p['max'] and p['step'] > 0,
                 k + ': needs min < max, min <= default <= max and step > 0')
        else:
            bad.append(k + ': min, max, step and default are numbers')
        idx = p.get('idx', i)
        want(isinstance(idx, int) and 0 <= idx < MAX_PARAMS and idx not in knobs, k + ': idx invalid or repeated')
        knobs.add(idx)
        want(p.get('unit') in UNITS, k + ': unknown unit')
        if 'suffix' in p:
            text(p['suffix'], SUFFIX_LEN, k + ' suffix')
            want('unit' not in p and 'options' not in p, k + ': a suffix goes with no unit and no options')
        if 'options' in p:
            o = p['options']
            want(isinstance(o, list) and all(isinstance(x, str) and x for x in o) and _number(p.get('min'))
                 and _number(p.get('max')) and len(o) == int(p['max'] - p['min']) + 1, k + ': one option per value')
        if 'sync' in p:
            want(p['sync'] in switches and p['sync'] != p.get('name'), k + ': sync names a switch')
        if p.get('tail_switch'):
            want(bool(p.get('switch')) and bool(m.get('tail')), k + ': a tail switch is a switch of an effect with a tail')
    return bad


# ---------------------------------------------------------------- the .vfx file

def resolve(doc, build):
    """the manifest of one item of "builds": the root plus the item (a null removes what the root says)"""
    m = {k: copy.deepcopy(v) for k, v in doc.items() if k not in ('format', 'version', 'builds', 'params')}
    for k, v in build.items():
        if k not in ('binary', 'params'):
            if v is None:
                m.pop(k, None)
            else:
                m[k] = copy.deepcopy(v)
    root = doc.get('params', [])
    changes = build.get('params', {})
    _need(isinstance(root, list) and all(isinstance(p, dict) and isinstance(p.get('name'), str) for p in root),
          'the root "params" is a list of named knobs')
    _need(isinstance(changes, dict) and all(isinstance(v, dict) for v in changes.values()),
          '"params" of a build is an object of knob name to changes')
    out, left = [], dict(changes)
    for i, p in enumerate(root):
        q = dict(copy.deepcopy(p), idx=p.get('idx', i))
        for k, v in left.pop(p['name'], {}).items():
            if v is None:
                q.pop(k, None)
            else:
                q[k] = copy.deepcopy(v)
        if not q.pop('hidden', False):
            out.append(q)
    for name, p in left.items():                    # knobs only this target has
        _need({'min', 'max', 'step', 'default', 'idx'} <= set(p), 'knob %s is not in the root: give it whole, with idx' % name)
        out.append(dict(copy.deepcopy(p), name=name))
    m['params'] = sorted(out, key=lambda p: p['idx'] if isinstance(p.get('idx'), int) else MAX_PARAMS)
    m['manifest'] = 2
    return m


def load(data):
    """bytes or text of a .vfx -> the document; the items are checked one by one by `builds`"""
    _need(len(data) <= MAX_FILE, 'file too large')
    try:
        doc = json.loads(data)
    except (ValueError, RecursionError) as e:
        raise BadFile('not JSON: %s' % e)
    _need(isinstance(doc, dict) and doc.get('format') == 'vfx', 'not a VFX file ("format": "vfx")')
    _need(doc.get('version') == 1, 'file version %r; this tool reads 1' % doc.get('version'))
    _need(isinstance(doc.get('builds'), list) and doc['builds'], 'no "builds"')
    return doc


def check_build(doc, build):
    """-> (manifest, container bytes, parsed container); BadFile with everything that is wrong"""
    _need(isinstance(build, dict), 'a build is an object')
    m = resolve(doc, build)
    bad = check_manifest(m)
    _need(isinstance(m.get('abi'), int), 'abi: an integer')
    _need(not bad, '; '.join(bad))
    binary = build.get('binary')
    _need(isinstance(binary, dict) and binary.get('encoding') == 'base64' and isinstance(binary.get('data'), str),
          'binary: {"encoding": "base64", "data": ...}')
    try:
        raw = base64.b64decode(binary['data'], validate=True)
    except (binascii.Error, ValueError):
        raise BadFile('binary is not base64')
    c = parse_container(raw)
    for key, mine in (('target', m['target']), ('abi', m['abi']), ('block', m['block']), ('id', fxid(m['id'])),
                      ('name', m['name'])):
        _need(c[key] == mine, 'the manifest says %s %r, the container %r' % (key, mine, c[key]))
    return m, raw, c


def builds(doc):
    """[(target, abi, manifest or None, container or None, error or None)]: one bad item does not stop the others"""
    out, seen = [], set()
    for b in doc['builds']:
        target, abi = (b.get('target'), b.get('abi')) if isinstance(b, dict) else (None, None)
        try:
            m, raw, _ = check_build(doc, b)
            _need((target, abi) not in seen, 'target %s abi %s appears twice' % (target, abi))
            seen.add((target, abi))
            out.append((target, abi, m, raw, None))
        except (BadFile, TypeError, KeyError) as e:
            out.append((target, abi, None, None, str(e)))
    return out


def select(doc, target, abi):
    """the (manifest, container) a pedal of `target` and `abi` takes; BadFile when the file has none"""
    for t, a, m, raw, error in builds(doc):
        if (t, a) == (target, abi):
            _need(error is None, error)
            return m, raw
    raise BadFile('the file has nothing for %s abi %d' % (target, abi))


def make(entries):
    """[(manifest, container bytes)] of one effect -> the document, the first manifest giving the root"""
    _need(entries, 'nothing to pack')
    first = entries[0][0]
    root = {'format': 'vfx', 'version': 1}
    root.update({k: copy.deepcopy(first[k]) for k in SHARED if k in first})
    base = [{k: v for k, v in p.items() if k not in TARGET_KEYS and k != 'idx'} for p in first['params']]
    for i, p in enumerate(first['params']):
        if p.get('idx', i) != i:
            base[i]['idx'] = p['idx']
    root['params'] = copy.deepcopy(base)
    items = []
    for m, raw in entries:
        item = {k: copy.deepcopy(v) for k, v in m.items() if k not in ('manifest', 'params') and root.get(k) != v}
        item.update({k: None for k in SHARED if k in root and k not in m})
        mine = {p['name']: dict(p, idx=p.get('idx', i)) for i, p in enumerate(m['params'])}
        changes = {}
        for i, p in enumerate(base):
            q = mine.pop(p['name'], None)
            if q is None:
                changes[p['name']] = {'hidden': True}
                continue
            was = dict(p, idx=p.get('idx', i))
            d = {k: v for k, v in q.items() if k not in was or was[k] != v}
            d.update({k: None for k in was if k not in q})
            if d:
                changes[p['name']] = d
        changes.update({name: {k: v for k, v in q.items() if k != 'name'} for name, q in mine.items()})
        if changes:
            item['params'] = changes
        item['binary'] = {'encoding': 'base64', 'data': base64.b64encode(raw).decode('ascii')}
        items.append(item)
    doc = dict(root, builds=items)
    for t, a, _, _, error in builds(doc):
        _need(error is None, '%s abi %s: %s' % (t, a, error))
    return doc


def merge(docs):
    """the items of several files of one effect -> one file; an item given twice: the later file wins"""
    _need(len({d.get('name') for d in docs}) == 1, 'the files are of different effects (name)')
    got = {}
    for doc in docs:
        for t, a, m, raw, error in builds(doc):
            _need(error is None, '%s abi %s: %s' % (t, a, error))
            got[t, a] = (m, raw)
    return make(list(got.values()))


def aggregate(docs, target, abi=None, generated=None, source=None):
    """the manifests of one target from several files -> a "vfx-effects" document"""
    effects, seen = [], set()
    for doc in docs:
        for t, a, m, _, error in builds(doc):
            if t == target and (abi is None or a == abi) and error is None:
                key = (m['block'], fxid(m['id']))
                _need(key not in seen, 'two effects with id %s in block %s' % (m['id'], m['block']))
                seen.add(key)
                effects.append(m)
    effects.sort(key=lambda m: (BLOCKS.index(m['block']), fxid(m['id'])))
    out = {'format': 'vfx-effects', 'version': 1, 'target': target}
    if generated:
        out['generated'] = generated
    out.update(source=source or {'kind': 'files'}, effects=effects)
    return out
