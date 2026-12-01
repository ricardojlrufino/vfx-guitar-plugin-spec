# SPDX-License-Identifier: MIT
"""Build a portable effect (include/vfx_effect.h) for this computer and run it.

Loading the library runs the effect's native code here, without isolation: only build sources you trust.
Python standard library and Zig 0.14.
"""
import ctypes as C
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INCLUDE = os.path.join(ROOT, 'include')
ADAPTER = os.path.join(ROOT, 'targets', 'host', 'adapter.c')
MAGIC, API, MAX_FRAMES, MAX_PARAMS = 0x32584656, 1, 64, 15
CFLAGS = ['-std=c11', '-O2', '-ffp-contract=off', '-fno-strict-aliasing', '-Wall', '-Wextra', '-Wno-unused-parameter']
GUARD = 64


class Param(C.Structure):
    _fields_ = [('name', C.c_char_p), ('min', C.c_float), ('max', C.c_float), ('step', C.c_float),
                ('def_', C.c_float), ('unit', C.c_uint8), ('flags', C.c_uint8), ('sync_param', C.c_uint8),
                ('reserved', C.c_uint8), ('options', C.c_void_p), ('suffix', C.c_char_p)]


class Env(C.Structure):
    _fields_ = [('api', C.c_uint32), ('rate', C.c_float), ('max_frames', C.c_uint16),
                ('buffer_bytes', C.c_uint32)]


class IO(C.Structure):
    _fields_ = [('io', C.POINTER(C.c_float)), ('dry', C.POINTER(C.c_float)), ('knobs', C.POINTER(C.c_float)),
                ('beat_ms', C.c_uint32), ('frames', C.c_uint16), ('enabled', C.c_uint8)]


INIT = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p, C.POINTER(Env), C.POINTER(C.c_float))
PROCESS = C.CFUNCTYPE(None, C.c_void_p, C.POINTER(IO))
BACKGROUND = C.CFUNCTYPE(C.c_int, C.c_void_p, C.POINTER(C.c_float))


class Effect(C.Structure):
    _fields_ = [('magic', C.c_uint32), ('api', C.c_uint32), ('name', C.c_char_p), ('category', C.c_char_p),
                ('block', C.c_uint8), ('nparams', C.c_uint8), ('needs', C.c_uint16),
                ('traits', C.c_uint16),
                ('rates', C.c_uint16),
                ('params', C.POINTER(Param)), ('state_size', C.c_uint32), ('buffer_size', C.c_uint32),
                ('buffer_min', C.c_uint32),
                ('init', INIT), ('process', PROCESS), ('background', BACKGROUND)]


def find_zig():
    z = os.environ.get('ZIG') or shutil.which('zig')
    if not z or not os.path.exists(z):
        raise RuntimeError('Zig 0.14 not found: put it on PATH or set $ZIG')
    return z


def build(sources, outdir):
    """compile the effect and the host adapter -> path of the shared library"""
    os.makedirs(outdir, exist_ok=True)
    lib = os.path.join(outdir, 'effect.dll' if os.name == 'nt' else 'effect.so')
    cmd = [find_zig(), 'cc', *CFLAGS, '-shared', '-fPIC', '-I', INCLUDE, *sources, ADAPTER, '-o', lib]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError('compile failed:\n' + r.stderr)
    return lib


class Host:
    """a built effect"""

    def __init__(self, lib):
        self.lib = C.CDLL(os.path.abspath(lib))
        self.lib.vfx_host_effect.restype = C.POINTER(Effect)
        self.d = self.lib.vfx_host_effect().contents
        if self.d.magic != MAGIC or self.d.api != API:
            raise ValueError('not a VFX effect of API %d' % API)

    def params(self):
        return [self.d.params[i] for i in range(self.d.nparams)]

    def options(self, p):
        """the option names of a parameter, as many as its range asks for"""
        if not p.options:
            return None
        at, out = p.options, []
        for _ in range(int(p.max - p.min) + 1):
            s = C.string_at(at)
            out.append(s.decode('latin1'))
            at += len(s) + 1
            if not s:
                break
        return out

    @property
    def rate(self):
        """the rate the effect is run at unless another is asked for: 48000, or 44100 when it accepts no other"""
        return 44100 if self.d.rates == 1 else 48000

    def instance(self, rate=None, knobs=None, fill=0, buffer_bytes=None):
        return Instance(self, rate or self.rate, knobs, fill, buffer_bytes)


class Instance:
    """one running copy. `knobs`: {parameter index: value} over the defaults; `fill`: the byte state and buffer
    hold before init; `buffer_bytes`: the buffer granted (default: all the effect would like)"""

    def __init__(self, host, rate, knobs=None, fill=0, buffer_bytes=None):
        self.d = d = host.d
        self.knobs = (C.c_float * MAX_PARAMS)()
        for i, p in enumerate(host.params()):
            self.knobs[i] = p.def_
        self.set(knobs or {})
        self.state, self._state = self._memory(d.state_size, fill)
        granted = d.buffer_size if buffer_bytes is None else buffer_bytes
        self.buffer, self._buffer = self._memory(granted, fill, d.buffer_size)
        env = Env(API, rate, MAX_FRAMES, granted)
        self.status = d.init(self.state, self.buffer, C.byref(env), self.knobs)

    @staticmethod
    def _memory(size, fill, room=0):
        """(address given to the effect, backing array): 8-byte aligned, with a guard on both sides. With `room` above
        `size`, everything up to it is guard too, so running past a small grant is seen instead of crashing"""
        words = (max(size, room) + 7) // 8 + 2 * GUARD // 8
        raw = (C.c_uint64 * words)()
        C.memset(raw, 0x5C, C.sizeof(raw))
        addr = C.addressof(raw) + GUARD
        C.memset(addr, fill, size)
        return (addr if size else None), (raw, size)

    def guards_intact(self):
        for raw, size in (self._state, self._buffer):
            b = bytes(raw)
            if b[:GUARD] != b'\x5c' * GUARD or b[GUARD + size:] != b'\x5c' * (len(b) - GUARD - size):
                return False
        return True

    def set(self, knobs):
        for i, v in knobs.items():
            self.knobs[i] = v

    def process(self, samples, enabled=True, dry=None, beat_ms=500):
        """one block: interleaved L R floats, up to 2 * MAX_FRAMES -> a list of the same length"""
        n = len(samples)
        if self.status:
            return list(samples)
        io = (C.c_float * n)(*samples)
        side = (C.c_float * n)(*(samples if dry is None else dry))
        call = IO(io, side if self.d.needs & 1 else None, self.knobs, beat_ms, n // 2, 1 if enabled else 0)
        self.d.process(self.state, C.byref(call))
        if self.d.background:
            self.d.background(self.state, self.knobs)
        return list(io)


if __name__ == '__main__':
    sys.exit('use tools/check.py')
