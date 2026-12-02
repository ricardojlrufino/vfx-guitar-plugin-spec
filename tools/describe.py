# SPDX-License-Identifier: MIT
"""Read a portable effect's descriptor out of its compiled object, without running it."""
import os
import struct
import subprocess

import vfxfile
import vfxhost

# the same generic 32-bit core the portability checks use: the descriptor has the layout every 32-bit target sees
FLAGS = ['-target', 'thumb-freestanding-eabihf', '-mcpu=cortex_m4+vfp4d16sp', '-mfloat-abi=hard', '-O2', '-std=c11',
         '-ffreestanding', '-fno-builtin', '-fno-pic', '-fno-sanitize=all', '-fno-common', '-ffp-contract=off',
         '-ffunction-sections', '-fdata-sections', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables']
SCRIPT = '''SECTIONS {
 .text 0x10000 : { *(.text*) }
 .rodata 0x1000000 : { *(.rodata*) *(.data*) }
 .bss 0x3000000 (NOLOAD) : { *(.bss*) *(COMMON) }
 /DISCARD/ : { *(.ARM.exidx*) *(.comment) *(.note*) }
}
'''
EFFECT = struct.Struct('<4I2B3H7I')                 # struct vfx_effect
PARAM = struct.Struct('<I4f4B2I')                   # struct vfx_param
SYMBOL = 'vfx_plugin'


def _run(cmd, what):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError('%s failed:\n%s' % (what, r.stderr))


def _elf(path):
    """ELF32 -> ([(address, type, bytes)], {symbol: value})"""
    with open(path, 'rb') as f:
        e = f.read()
    shoff, = struct.unpack_from('<I', e, 32)
    shnum, = struct.unpack_from('<H', e, 48)
    secs = [struct.unpack_from('<10I', e, shoff + 40 * i) for i in range(shnum)]
    syms = {}
    for s in secs:
        if s[1] == 2:
            for k in range(1, s[5] // 16):
                name, value = struct.unpack_from('<II', e, s[4] + 16 * k)
                at = secs[s[6]][4] + name
                syms[e[at:e.index(b'\0', at)].decode()] = value
    return [(s[3], s[1], e[s[4]:s[4] + s[5]]) for s in secs if s[2] & 2 and s[1] != 8], syms


def describe(sources, outdir, extra=()):
    """-> the descriptor as a dict; knobs in order, units and block by name"""
    zig = vfxhost.find_zig()
    os.makedirs(outdir, exist_ok=True)
    objects = []
    runtime = os.path.join(vfxhost.ROOT, 'runtime', 'vfx_rt.c')
    for n, src in enumerate([*sources, runtime]):
        o = os.path.join(outdir, 'describe-%d.o' % n)
        _run([zig, 'cc', *FLAGS, '-I', vfxhost.INCLUDE, *extra, '-c', src, '-o', o], 'compile of ' + src)
        objects.append(o)
    script, elf = os.path.join(outdir, 'describe.ld'), os.path.join(outdir, 'describe.elf')
    with open(script, 'w') as f:
        f.write(SCRIPT)
    # the code is never run, only the descriptor read: calls the generic core cannot resolve (double precision) are not an
    # error here; the portability checks (check.py) report them against what the effect declares
    _run([zig, 'ld.lld', '-T', script, '--unresolved-symbols=ignore-all', '--gc-sections', '--undefined=' + SYMBOL, '-e', SYMBOL, '-o', elf, *objects],
         'link of the effect')
    sections, syms = _elf(elf)

    def at(addr, size):
        for base, _, data in sections:
            if base <= addr < base + len(data):
                return data[addr - base:addr - base + size]
        raise ValueError('the descriptor points outside the effect (%#x)' % addr)

    def text(addr):
        return at(addr, 128).split(b'\0')[0].decode('latin1') if addr else ''
    if SYMBOL not in syms:
        raise ValueError('no VFX_EFFECT in the sources')
    (magic, api, name, category, block, n, needs, traits, rates, params, state, buffer, buffer_min, _, _,
     _) = EFFECT.unpack(at(syms[SYMBOL], EFFECT.size))
    if magic != vfxhost.MAGIC or api != vfxhost.API:
        raise ValueError('not a VFX effect of API %d' % vfxhost.API)
    if block >= len(vfxfile.BLOCKS) or n > vfxfile.MAX_PARAMS or rates > 3:
        raise ValueError('invalid descriptor: block, number of knobs or rates')

    def number(v):
        v = float('%.7g' % v)
        return int(v) if v.is_integer() else v
    out = []
    for i in range(n):
        pn, low, high, step, default, unit, flags, sync, _, options, suffix = PARAM.unpack(
            at(params + PARAM.size * i, PARAM.size))
        p = dict(name=text(pn), min=number(low), max=number(high), step=number(step), default=number(default))
        if unit >= len(vfxfile.UNITS):
            raise ValueError('knob %d: unknown unit' % i)
        if unit:
            p['unit'] = vfxfile.UNITS[unit]
        if suffix:
            p['suffix'] = text(suffix)
        if options:
            names = []
            for _i in range(int(high - low) + 1):
                names.append(text(options))
                options += len(names[-1]) + 1
            p['options'] = names
        for bit, key in ((0x02, 'switch'), (0x04, 'buffer_limited'), (0x08, 'tail_switch')):
            if flags & bit:
                p[key] = True
        if flags & 0x01:
            p['sync_index'] = sync
        out.append(p)
    for p in out:
        if 'sync_index' in p:
            p['sync'] = out[p.pop('sync_index')]['name']
    return dict(name=text(name), category=text(category), block=vfxfile.BLOCKS[block], needs=needs,
                tail=bool(traits & 1), rates=[r for bit, r in ((1, 44100), (2, 48000)) if rates & bit],
                state_size=state, buffer_size=buffer, buffer_min=buffer_min, params=out)
