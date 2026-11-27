#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Compile a C effect into a VFX file. Standalone: Python 3.10+ (standard library only) and Zig 0.14.

    python pack.py example/half.json -o half.vfx [--target target-gp150.json]

manifest + C  ->  linked at the block's memory window  ->  effect entry  ->  VFX container  ->  file

Everything that depends on the firmware is in the target file (compiler flags, memory windows, limits, file wrapper). The entry layout
written by `entry()` is the GP-150's: a firmware with its own effect record replaces that function and keeps the rest. AGENT.md has the format.
"""
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

HEADER = 0x34                 # the entry's header; the metadata follows
MAGIC = 0xFFAA55AA
STUB = bytes.fromhex('40f20000c0f2000070470000')
MAX_PARAMS = 15
MAX_LEN = {'name': 15, 'category': 11, 'param': 11}

LINKER = '''
ENTRY(Process)
MEMORY {{
  CODE (rx) : ORIGIN = {code[0]:#x}, LENGTH = {code[1]:#x}
  RAM  (rw) : ORIGIN = {ram[0]:#x}, LENGTH = {ram[1]:#x}
  BIG  (rw) : ORIGIN = {big[0]:#x}, LENGTH = {big[1]:#x}
}}
SECTIONS {{
  .text  : {{ *(.text.Init) *(.text.Process) *(.text*) {text_ro} . = ALIGN(4); }} > CODE
  .const : {{ {const_ro} . = ALIGN(4); }} > BIG
  .data  : {{ *(.data*) }} > RAM
  .bss  (NOLOAD) : {{ *(.bss*) . = ALIGN(8); }} > RAM
  .sram (NOLOAD) : {{ *(.sram.bss*) }} > BIG
  /DISCARD/ : {{ *(.ARM.exidx*) *(.ARM.extab*) *(.init_array*) *(.fini_array*) *(.comment) *(.note*) }}
}}
'''


def find_zig():
    z = os.environ.get('ZIG') or shutil.which('zig')
    if not z or not os.path.exists(z):
        raise ValueError('Zig 0.14 not found: put it on PATH or set $ZIG')
    return z


def run(cmd, what):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise ValueError('%s failed:\n%s' % (what, r.stderr))
    if r.stderr.strip():
        print(r.stderr.strip(), file=sys.stderr)


def read_elf(path):
    """ELF32 -> ({section: (address, size, bytes)}, {symbol: value})"""
    e = open(path, 'rb').read()
    shoff, = struct.unpack_from('<I', e, 32)
    shnum, shstr = struct.unpack_from('<HH', e, 48)
    secs = [struct.unpack_from('<10I', e, shoff + 40 * i) for i in range(shnum)]

    def text(table, o):
        at = secs[table][4] + o
        return e[at:e.index(b'\0', at)].decode()
    out, syms = {}, {}
    for s in secs:
        out[text(shstr, s[0])] = (s[3], s[5], e[s[4]:s[4] + s[5]] if s[1] != 8 else b'')
        if s[1] == 2:                                   # SYMTAB
            for k in range(s[5] // 16):
                name, value = struct.unpack_from('<II', e, s[4] + 16 * k)
                if name:
                    syms[text(s[6], name)] = value
    return out, syms


def compile_link(manifest, mdir, target, tdir, block, out):
    """-> (code, constants, init address, process address, address the constants / code were linked at)"""
    rodata = manifest.get('rodata', 'code')
    if rodata not in ('code', 'itcm', 'sdram'):
        raise ValueError('rodata must be "code" or "sdram"')
    in_big = rodata == 'sdram'
    if in_big and not block['sdram'][1]:
        raise ValueError('this block has no SDRAM window; keep the constants with the code')
    zig = find_zig()
    sources = [os.path.join(mdir, s) for s in manifest['sources']] + [os.path.join(tdir, s) for s in target['runtime']]
    flags = target['cflags'] + ['-I', os.path.join(tdir, target['include'])] + list(manifest.get('cflags', []))
    objects = []
    for n, s in enumerate(sources):
        o = os.path.join(out, '%d.o' % n)
        run([zig, 'cc'] + flags + ['-c', s, '-o', o], 'compile of ' + s)
        objects.append(o)
    ld = os.path.join(out, 'module.ld')
    with open(ld, 'w') as f:
        f.write(LINKER.format(code=block['code'], ram=block['ram'], big=block['sdram'],
                              text_ro='' if in_big else '*(.rodata*)', const_ro='*(.rodata*)' if in_big else ''))
    elf = os.path.join(out, 'module.elf')
    run([zig, 'ld.lld', '-T', ld, '--gc-sections', '--undefined=Init', '--undefined=Process', '-o', elf] + objects,
        'link (does the effect fit the block\'s window?)')
    secs, syms = read_elf(elf)
    if secs.get('.data', (0, 0, b''))[1]:
        raise ValueError('initialised static data: the loader does not copy it. Make it const, or set it in Init')
    text_at, _, code = secs.get('.text', (None, 0, b''))
    if text_at != block['code'][0]:
        raise ValueError('.text is not at the block\'s code window')
    for f in ('Init', 'Process'):
        if f not in syms:
            raise ValueError('the effect does not define %s()' % f)
    const_at, const_size, const = secs.get('.const', (0, 0, b''))
    const = const if const_size else b''
    if const and const_at != block['sdram'][0]:
        raise ValueError('the constants must start the SDRAM window')
    return code, const, syms['Init'] | 1, syms['Process'] | 1, block['sdram'][0] if const else block['code'][0]


def params_of(manifest):
    ps = []
    for i, p in enumerate(manifest['params']):
        q = dict(name=p['name'], min=float(p['min']), max=float(p['max']), step=float(p['step']), default=float(p['default']),
                 idx=int(p.get('idx', i)), f1=int(p.get('f1', 0xFF)), f2=int(p.get('f2', 0)), f3=int(p.get('f3', 0x15)))
        if not (q['min'] <= q['default'] <= q['max']) or q['step'] <= 0:
            raise ValueError('%s: need min <= default <= max and step > 0' % q['name'])
        ps.append(q)
    idx = [p['idx'] for p in ps]
    if len(ps) > MAX_PARAMS or len(set(idx)) != len(idx) or any(not 0 <= i < MAX_PARAMS for i in idx):
        raise ValueError('at most %d parameters, each with its own idx below %d' % (MAX_PARAMS, MAX_PARAMS))
    return ps


def entry(fxid, name, category, cost, params, code, const, init, process, base):
    """the effect record, GP-150 layout (offsets relative to its start)"""
    for kind, t in [('name', name), ('category', category)] + [('param', p['name']) for p in params]:
        if len(t) > MAX_LEN[kind]:
            raise ValueError('%s %r is longer than %d characters' % (kind, t, MAX_LEN[kind]))
    strings, seen = bytearray(), {}

    def add(t):
        if t not in seen:
            seen[t] = len(strings)
            strings.extend(t.encode('latin1') + b'\0')
        return seen[t]
    params_at = HEADER + 0x18
    strings_at = params_at + 24 * len(params)
    offsets = [add(name), add(category)] + [add(p['name']) for p in params]
    offsets = [strings_at + o for o in offsets]
    records = b''.join(struct.pack('<I4f4B', offsets[2 + i], p['min'], p['max'], p['step'], p['default'], p['idx'], p['f1'], p['f2'], p['f3'])
                       for i, p in enumerate(params))
    body = bytearray(records + strings)
    while (params_at + len(body)) % 4:
        body.append(0)
    code_at = params_at + len(body)
    total = code_at + len(code) + len(const)
    header = struct.pack('<5I', 0, total, code_at, len(code), HEADER)
    header += struct.pack('<5I', fxid, base, init, process, MAGIC) + STUB
    meta = struct.pack('<IIIiHHI', fxid, offsets[0], offsets[1], -1, cost, len(params), params_at)
    return header + meta + bytes(body) + code + const


def wrap(data, menu, target, tdir):
    """the entry in a VFX container, inside the file the pedal's upload accepts (GP-150: a .vfx)"""
    if len(data) % 4:
        raise ValueError('the entry must be a multiple of 4 bytes')
    if len(data) > target['max_entry']:
        raise ValueError('the entry is %d bytes, the loader accepts %d' % (len(data), target['max_entry']))
    container = struct.pack('<4s7I', b'VFX\0', target['container_version'], menu, len(data), zlib.crc32(data), 0, 0, 0) + data
    f = target['file']
    header = open(os.path.join(tdir, f['header']), 'rb').read()[:f['container_offset']]
    room = f['size'] - f['container_offset']
    if len(container) > room:
        raise ValueError('the container is %d bytes, the file holds %d' % (len(container), room))
    buf = bytearray(header + container + bytes(room - len(container)))
    at = f['crc_offset']
    struct.pack_into('<I', buf, at, zlib.crc32(bytes(buf[:at]) + bytes(buf[at + 4:])))
    return bytes(buf)


def build(manifest_path, target_path, mark='@'):
    """-> (file bytes, entry bytes, block name)"""
    with open(manifest_path, encoding='utf-8') as f:
        m = json.load(f)
    with open(target_path, encoding='utf-8') as f:
        target = json.load(f)
    tdir = os.path.dirname(os.path.abspath(target_path))
    name = m.get('menu', '').upper()
    if name not in target['blocks']:
        raise ValueError('"menu" must be one of %s' % ', '.join(target['blocks']))
    block = target['blocks'][name]
    cost = m.get('cost')
    if not isinstance(cost, int) or not 1 <= cost <= 100:
        raise ValueError('"cost" must be an integer 1..100 (DSP load; measure it, never understate it)')
    params = params_of(m)
    with tempfile.TemporaryDirectory() as out:
        code, const, init, process, base = compile_link(m, os.path.dirname(os.path.abspath(manifest_path)), target, tdir, block, out)
    title = m['name'] if m['name'].startswith(mark) else mark + m['name']
    data = entry(int(str(m['id']), 0), title, m['category'], cost, params, code, const, init, process, base)
    return wrap(data, block['menu'], target, tdir), data, name


def main():
    ap = argparse.ArgumentParser(description='compile a C effect into a VFX file')
    ap.add_argument('manifest')
    ap.add_argument('-o', '--out', required=True)
    ap.add_argument('--target', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'target-gp150.json'))
    a = ap.parse_args()
    try:
        data, e, block = build(a.manifest, a.target)
    except (ValueError, KeyError, OSError) as ex:
        sys.exit('error: %s' % ex)
    with open(a.out, 'wb') as f:
        f.write(data)
    with open(a.target, encoding='utf-8') as f:
        slots = json.load(f)['slots']
    used = 0x210 + len(e)
    fits = [k for k, s in slots.items() if used <= s['max_bytes']]
    print('wrote %s: block %s, entry %d bytes; fits the slot kinds: %s' % (a.out, block, len(e), ', '.join(fits) or 'none'))


if __name__ == '__main__':
    main()
