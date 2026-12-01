#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Conformance of a portable effect, with no device (spec/07-conformance.md).

    python tools/check.py examples/portable/echo.c [more sources]

Loading the effect runs its native code on this computer: only check sources you trust.
"""
import argparse
import math
import os
import random
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vfxhost                                                          # noqa: E402

FRAMES, UNITS, BLOCKS = vfxhost.MAX_FRAMES, 9, 9
NEEDS_DRY, NEEDS_BACKGROUND, NEEDS_DOUBLE = 1, 2, 4
HAS_TAIL, SWITCH, TAIL_SWITCH = 0x0001, 0x02, 0x08
TAIL_FADE_S, TAIL_LIMIT_S, TAIL_QUIET_S = 0.1, 30, 2
# a generic single-precision ARM core: what links here needs no double precision unit and no library
FREESTANDING = ['-target', 'thumb-freestanding-eabihf', '-mcpu=cortex_m4+vfp4d16sp', '-mfloat-abi=hard', '-O2',
                '-std=c11', '-ffreestanding', '-fno-builtin', '-fno-pic', '-fno-sanitize=all', '-fno-common',
                '-ffp-contract=off', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables']
RUNTIME = {'memset', 'memcpy', 'memmove', '__aeabi_memset', '__aeabi_memset4', '__aeabi_memset8', '__aeabi_memcpy',
           '__aeabi_memcpy4', '__aeabi_memcpy8', '__aeabi_memmove', '__aeabi_memmove4', '__aeabi_memmove8',
           '__aeabi_memclr', '__aeabi_memclr4', '__aeabi_memclr8'}


# ---------------------------------------------------------------- the object file: portability

def elf_object(path):
    """ELF32 relocatable -> ({writable section: size}, [undefined symbols])"""
    with open(path, 'rb') as f:
        e = f.read()
    shoff, = struct.unpack_from('<I', e, 32)
    shnum, shstr = struct.unpack_from('<HH', e, 48)
    secs = [struct.unpack_from('<10I', e, shoff + 40 * i) for i in range(shnum)]

    def text(table, o):
        at = secs[table][4] + o
        return e[at:e.index(b'\0', at)].decode()
    writable = {text(shstr, s[0]): s[5] for s in secs if s[2] & 1 and s[2] & 2 and s[5]
                and not text(shstr, s[0]).startswith('.data.rel.ro')}
    undefined = []
    for s in secs:
        if s[1] == 2:
            for k in range(1, s[5] // 16):
                name, _, _, _, _, shndx = struct.unpack_from('<IIIBBH', e, s[4] + 16 * k)
                if name and shndx == 0:
                    undefined.append(text(s[6], name))
    return writable, undefined


def portability(sources, needs, outdir):
    zig = vfxhost.find_zig()
    writable, undefined, defined = {}, set(), set()
    for n, src in enumerate(sources):
        o = os.path.join(outdir, 'portable-%d.o' % n)
        r = subprocess.run([zig, 'cc', *FREESTANDING, '-I', vfxhost.INCLUDE, '-c', src, '-o', o],
                           capture_output=True, text=True)
        if r.returncode:
            return [('compiles freestanding', False, r.stderr.strip()[:600])]
        w, u = elf_object(o)
        writable.update(w)
        undefined.update(u)
    if len(sources) > 1:                                    # symbols the sources provide to each other
        merged = os.path.join(outdir, 'portable-all.o')
        r = subprocess.run([zig, 'ld.lld', '-r', '-o', merged] +
                           [os.path.join(outdir, 'portable-%d.o' % n) for n in range(len(sources))],
                           capture_output=True, text=True)
        if r.returncode:
            return [('links', False, r.stderr.strip()[:600])]
        undefined = set(elf_object(merged)[1])
    doubles = sorted(u for u in undefined if u.startswith('__aeabi_d') or u in ('__aeabi_f2d', '__aeabi_i2d',
                                                                                '__aeabi_ui2d', '__aeabi_l2d'))
    library = sorted(undefined - RUNTIME - set(doubles))
    return [
        ('no writable statics', not writable, ', '.join('%s %d bytes' % kv for kv in writable.items())),
        ('no library calls', not library, ', '.join(library)),
        ('no double precision unless declared', not doubles or bool(needs & NEEDS_DOUBLE), ', '.join(doubles)),
    ]


# ---------------------------------------------------------------- behaviour

def signal(blocks, rate=48000, seed=1):
    """tones at changing levels, with silences: interleaved, one list per block"""
    r = random.Random(seed)
    out = []
    for b in range(blocks):
        level = (0.5, 0.02, 0.8, 0.0)[(b * FRAMES * 10 // rate) % 4]
        blk = []
        for i in range(FRAMES):
            t = (b * FRAMES + i) / rate
            blk += [level * math.sin(2 * math.pi * 220 * t), level * (r.random() * 0.2 - 0.1)]
        out.append(blk)
    return out


def run(inst, blocks, **kw):
    out = []
    for blk in blocks:
        out += inst.process(blk, **kw)
    return out


def descriptor(h):
    d, bad = h.d, []

    def text(v, limit, what):
        if not v or len(v) > limit:
            bad.append('%s must have 1..%d characters' % (what, limit))
    text(d.name, 23, 'name')
    text(d.category, 11, 'category')
    if d.block >= BLOCKS:
        bad.append('unknown block %d' % d.block)
    if d.nparams > vfxhost.MAX_PARAMS:
        return bad + ['more than %d parameters' % vfxhost.MAX_PARAMS]
    if not d.init or not d.process:
        bad.append('init and process are required')
    if bool(d.background) != bool(d.needs & NEEDS_BACKGROUND):
        bad.append('background() and VFX_NEEDS_BACKGROUND go together')
    params = h.params()
    for i, p in enumerate(params):
        text(p.name, 11, 'parameter %d name' % i)
        if not (p.min < p.max and p.min <= p.def_ <= p.max and p.step > 0):
            bad.append('parameter %d needs min < max, min <= default <= max and step > 0' % i)
        if p.unit >= UNITS:
            bad.append('parameter %d: unknown unit' % i)
        if p.flags & 1 and not (p.sync_param < d.nparams and p.sync_param != i and params[p.sync_param].flags & 2):
            bad.append('parameter %d: sync_param must name a switch' % i)
        if p.options and p.max >= p.min:
            names = h.options(p)
            if len(names) != int(p.max - p.min) + 1 or not all(names):
                bad.append('parameter %d: one option name per value' % i)
    if d.buffer_min > d.buffer_size:
        bad.append('buffer_min is larger than buffer_size')
    if any(p.flags & 4 for p in params) and not d.buffer_min:
        bad.append('VFX_BUFFER_LIMITED needs a buffer_min')
    if d.buffer_min % 8:
        bad.append('buffer_min must be a multiple of 8')
    switches = [i for i, p in enumerate(params) if p.flags & TAIL_SWITCH]
    if switches and not d.traits & HAS_TAIL:
        bad.append('VFX_TAIL_SWITCH needs VFX_HAS_TAIL')
    if len(switches) > 1 or any(not params[i].flags & SWITCH or (params[i].min, params[i].max) != (0, 1)
                                for i in switches):
        bad.append('at most one tail switch, a VFX_SWITCH from 0 to 1')
    if d.rates > 3:
        bad.append('unknown rate in rates')
    for i, p in enumerate(params):
        if p.suffix is not None and (p.unit or p.options or not 0 < len(p.suffix) <= 7):
            bad.append('parameter %d: a suffix has 1..7 characters, with no unit and no options' % i)
    if len({p.name for p in params}) != len(params):
        bad.append('parameter names repeat')
    return bad


def behaviour(h):
    blocks = signal(750)                                    # 1 s at 48 kHz
    inst = h.instance()
    if inst.status:
        yield 'init succeeds', False, 'returned %d' % inst.status
        return
    ref = run(inst, blocks)
    yield 'output is finite at the defaults', all(map(math.isfinite, ref)), ''
    bad = []
    for i, p in enumerate(h.params()):
        for v in (p.min, p.max):
            x = h.instance(knobs={i: v})
            if x.status or not all(map(math.isfinite, run(x, blocks[:150]))) or not x.guards_intact():
                bad.append('%s = %g' % (p.name.decode(), v))
    for pick in (0, 1):
        x = h.instance(knobs={i: (p.min, p.max)[pick] for i, p in enumerate(h.params())})
        if x.status or not all(map(math.isfinite, run(x, blocks[:150]))) or not x.guards_intact():
            bad.append('every parameter at %s' % ('min', 'max')[pick])
    yield 'finite and inside its memory at every extreme', not bad and inst.guards_intact(), ', '.join(bad)

    yield small_buffer(h, blocks)

    # 0x4B bytes read as large numbers (about 1.3e7 as a float), 0xFF as NaN and -1
    dirty = all(same(ref, run(h.instance(fill=f), blocks)) for f in (0x4B, 0xFF))
    yield 'does not rely on cleared memory', dirty, ''

    one, two = h.instance(), h.instance(knobs={i: p.max for i, p in enumerate(h.params())})
    mixed = []
    for blk in blocks:
        mixed += one.process(blk)
        two.process(blk[::-1])
    yield 'two instances do not disturb each other', same(ref, mixed), ''

    tail = bool(h.d.traits & HAS_TAIL)
    switch = next((i for i, p in enumerate(h.params()) if p.flags & TAIL_SWITCH), None)
    name = 'bypass gives the input back after one block'
    if tail and switch is None:
        yield name, True, 'always rings: see the tail checks'
    else:                                           # with the tail off an effect with one behaves like the others
        yield (name,) + bypass_check(h, blocks, {} if switch is None else {switch: 0})
    if tail:
        yield from tail_checks(h, blocks, switch)

    yield rate_check(h)


def bypass_check(h, blocks, knobs):
    """(passed, detail): switched off after a second of signal, long enough for a delay to have filled, and bypassed
    from the start"""
    x = h.instance(knobs=knobs)
    run(x, blocks)
    late = False
    for n, blk in enumerate(blocks):
        y = x.process(blk, enabled=False)
        if n >= 1 and any(abs(a - b) > 1e-6 for a, b in zip(y, blk)):
            late = True
    cold = h.instance(knobs=knobs)
    cold.process(blocks[0], enabled=False)
    late |= any(abs(a - b) > 1e-6 for blk in blocks[1:] for a, b in zip(cold.process(blk, enabled=False), blk))
    return not late, ''


def tail_checks(h, blocks, switch):
    """spec/03-tail.md, at the default knobs: the tail rings over the input and ends; nothing played after the bypass
    gets into it; and nothing old is heard when the effect comes back"""
    on = {} if switch is None else {switch: 1}
    per_s = 48000 // FRAMES
    silent = [0.0] * (2 * FRAMES)

    def warmed(knobs):
        x = h.instance(knobs=knobs)
        run(x, blocks)                              # a second of signal
        return x

    # the same bypass with silence after it, and with new signal after the fade: the tail must be the same
    one, two = warmed(on), warmed(on)
    grace, differs = int(TAIL_FADE_S * per_s), 0.0
    for n in range(2 * per_s):
        new = silent if n < grace else blocks[n % 150]
        a = one.process(silent, enabled=False)
        b = two.process(new, enabled=False)
        differs = max(differs, max(abs((y - i) - t) for y, i, t in zip(b, new, a)))
    yield 'the tail takes no new input', differs < 1e-5, '' if differs < 1e-5 else 'off by %g' % differs

    # over a playing input: first there is a tail, in the end only the input
    x = warmed(on)
    heard, quiet, ended = 0.0, 0, False
    for n in range(TAIL_LIMIT_S * per_s):
        blk = blocks[n % 750]
        d = max(abs(y - i) for y, i in zip(x.process(blk, enabled=False), blk))
        if n >= grace:
            heard = max(heard, d)
        quiet = quiet + 1 if d <= 1e-6 else 0
        if quiet >= TAIL_QUIET_S * per_s:
            ended = True
            break
    ok = ended and heard > 1e-4
    yield 'the tail rings over the input and ends', ok, '' if ok else (
        'no tail heard' if ended else 'still there after %d s' % TAIL_LIMIT_S)

    # bypassed for long enough, then back with silence
    x = warmed({} if switch is None else {switch: 0})
    for _ in range((TAIL_LIMIT_S if switch is None else 10) * per_s):
        x.process(silent, enabled=False)
    old = max(abs(v) for _ in range(2 * per_s) for v in x.process(silent))
    yield 'no old audio comes back', old < 1e-4, '' if old < 1e-4 else 'peak %g' % old


def small_buffer(h, blocks):
    """an adjustable buffer: the effect stays inside what it is granted, whatever the knobs (a preset may come from a
    pedal that granted more). Reading past the buffer shows as an output far above full scale"""
    d, bad = h.d, []
    name = 'stays inside a smaller buffer'
    if not d.buffer_min:
        return name, True, 'the buffer is fixed'
    top = {i: p.max for i, p in enumerate(h.params())}
    for size in (d.buffer_min, (d.buffer_min + d.buffer_size) // 2 // 8 * 8):
        for knobs in ({}, top):
            x = h.instance(knobs=knobs, buffer_bytes=size)
            out = [] if x.status else run(x, blocks)
            if x.status or not x.guards_intact() or not all(math.isfinite(v) and abs(v) < 100 for v in out):
                bad.append('%d bytes, knobs at %s' % (size, 'max' if knobs else 'default'))
    return name, not bad, ', '.join(bad)


def same(a, b):
    """bit for bit"""
    return struct.pack('%df' % len(a), *a) == struct.pack('%df' % len(b), *b)


def envelope(h, rate, seconds=2.0, window=0.025):
    """the output's level in dB per window of time, for a tone that steps between two levels"""
    x = h.instance(rate=rate)
    total, win = int(seconds * rate), window * rate
    sums, counts = [0.0] * int(seconds / window), [0] * int(seconds / window)
    for start in range(0, total, FRAMES):
        blk = []
        for i in range(start, start + FRAMES):
            t = i / rate
            v = (0.5 if int(t * 2) % 2 == 0 else 0.05) * math.sin(2 * math.pi * 220 * t)
            blk += [v, v]
        y = x.process(blk)
        for k, i in enumerate(range(start, start + FRAMES)):
            w = int(i / win)
            if w < len(sums):
                sums[w] += y[2 * k] ** 2
                counts[w] += 1
    return [10 * math.log10(s / max(c, 1) + 1e-12) for s, c in zip(sums, counts)]


def rate_check(h):
    """the same level over time, in seconds, at both rates: an effect that ignores env->rate drifts apart.
    A coarse test: it sees times and slow modulation, not the frequency of every filter."""
    name = 'behaves the same at 44.1 and 48 kHz'
    if h.d.rates in (1, 2):
        return name, True, 'declares %d Hz only' % (44100 if h.d.rates == 1 else 48000)
    a, b = envelope(h, 44100), envelope(h, 48000)
    off = [abs(x - y) for x, y in zip(a, b) if max(x, y) > -50]
    wrong = sum(d > 1.5 for d in off)
    ok = wrong <= len(off) // 20
    return (name, ok,
            '' if ok else '%d of %d windows differ by more than 1.5 dB (worst %.1f dB)' % (wrong, len(off), max(off)))


def report(result):
    name, ok, detail = result
    print('  %-4s %s%s' % ('ok' if ok else 'FAIL', name, '  (%s)' % detail if detail else ''), flush=True)


def check(sources, outdir, on_result=lambda r: None):
    """[(check, passed, detail)]; `on_result` gets each as soon as it is known"""
    h = vfxhost.Host(vfxhost.build(sources, outdir))
    results = []

    def add(items):
        for r in items:
            results.append(r)
            on_result(r)
    bad = descriptor(h)
    add([('descriptor is valid', not bad, '; '.join(bad))])
    if not bad:
        add(portability(sources, h.d.needs, outdir))
        add(behaviour(h))
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('sources', nargs='+')
    ap.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    a = ap.parse_args()
    if not a.child:                     # the effect runs in a process of its own: a crash is a result, not our end
        r = subprocess.run([sys.executable, '-B', os.path.abspath(__file__), '--child', *a.sources])
        if r.returncode not in (0, 1):
            print('  FAIL the effect crashed or stopped the process (exit %d)' % r.returncode)
            return 1
        return r.returncode
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as out:
            results = check(a.sources, out, report)
    except (RuntimeError, ValueError, OSError) as ex:
        sys.exit('error: %s' % ex)
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == '__main__':
    sys.exit(main())
