# SPDX-License-Identifier: MIT
"""The portable interface: the examples conform, and each rule is caught when an effect breaks it."""
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import check                                                            # noqa: E402
import placement                                                        # noqa: E402
import vfxhost                                                          # noqa: E402

EXAMPLES = os.path.join(ROOT, 'examples', 'portable')
HAS_ZIG = os.path.exists(os.environ.get('ZIG') or shutil.which('zig') or '')

# rule -> (example, [(text, replacement)], the check that has to fail)
BROKEN = {
    'writable static': ('gain', [('    struct state *s = state;\n    float to',
                                  '    static int calls;\n    calls++;\n    struct state *s = state;\n'
                                  '    if (calls < 0) return;\n    float to')], 'no writable statics'),
    'library call': ('gain', [('g += step;', 'extern float sinf(float);\n        g += step + 0.0f * sinf(g);')], 'no library calls'),
    'double': ('gain', [('s->gain = to;', 's->gain = (float)((double)to * 1.0000001);')],
               'no double precision unless declared'),
    'fixed rate': ('tremolo', [('/ s->rate, depth', '/ 44100.0f, depth')], 'behaves the same at 44.1 and 48 kHz'),
    'no bypass': ('gain', [('io->enabled ? vfx_db_to_gain(io->knobs[0]) : 1.0f', 'vfx_db_to_gain(io->knobs[0])')],
                  'bypass gives the input back after one block'),
    'uncleared state': ('tremolo', [('    s->phase = 0.0f;\n', '')], 'does not rely on cleared memory'),
    'writes past its state': ('tremolo', [('.state_size = sizeof(struct state)', '.state_size = 4')],
                              'finite and inside its memory at every extreme'),
    'infinite output': ('gain', [('g += step;', 'g += step;\n        if (io->knobs[0] > 11.0f) g = 1.0f / (g - g);')],
                        'finite and inside its memory at every extreme'),
    'grows past a smaller buffer': ('echo', [('        delay = s->len;\n', '        s->len = delay;\n')],
                                    'stays inside a smaller buffer'),
    'assumes the whole buffer': ('echo', [('s->len = env->buffer_bytes / FRAME;', 's->len = LEN;')],
                                 'stays inside a smaller buffer'),
    'tail never ends': ('echo', [('+ y * fb;', '+ y * (io->enabled ? fb : 1.0f);')],
                        'the tail rings over the input and ends'),
    'tail keeps taking input': ('echo', [('float take_to = io->enabled ? 1.0f : 0.0f,', 'float take_to = 1.0f,')],
                                'the tail takes no new input'),
    'tail cut though on': ('echo', [('wet_to = io->enabled || tail ? 1.0f : 0.0f;', 'wet_to = io->enabled ? 1.0f : 0.0f;')],
                           'the tail rings over the input and ends'),
    'old audio comes back': ('echo', [('        s->valid = 0;\n', '')], 'no old audio comes back'),
    'tail left on when off': ('echo', [('wet_to = io->enabled || tail ? 1.0f : 0.0f;', 'wet_to = 1.0f;'),
                                       ('(!tail || s->quiet >= s->len)', '(s->quiet >= s->len)')],
                              'bypass gives the input back after one block'),
    'rings without declaring it': ('echo', [(', .traits = VFX_HAS_TAIL', ''),
                                            ('VFX_SWITCH | VFX_TAIL_SWITCH', 'VFX_SWITCH')],
                                   'bypass gives the input back after one block'),
    'tail switch without a tail': ('echo', [(', .traits = VFX_HAS_TAIL', '')], 'descriptor is valid'),
    'limited without a minimum': ('echo', [(', .buffer_min = MIN_LEN * FRAME', '')], 'descriptor is valid'),
    'unknown rate': ('gain', [('.block = VFX_PRE,', '.block = VFX_PRE, .rates = 4,')], 'descriptor is valid'),
    'suffix with a unit': ('gain', [('.unit = VFX_DB }', '.unit = VFX_DB, .suffix = "ct" }')], 'descriptor is valid'),
    'bad default': ('gain', [('.def = -6.0f', '.def = 40.0f')], 'descriptor is valid'),
}


def variant(name, changes, out):
    with open(os.path.join(EXAMPLES, name + '.c'), encoding='utf-8') as f:
        s = f.read()
    for old, new in changes:
        assert s.count(old) == 1, '%s: %r is not in %s.c once' % (name, old, name)
        s = s.replace(old, new)
    path = os.path.join(out, name + '.c')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(s)
    return path


@unittest.skipUnless(HAS_ZIG, 'Zig not available')
class Conformance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)

    def test_examples_conform(self):
        for name in ('gain', 'echo', 'tremolo'):
            with self.subTest(name):
                results = check.check([os.path.join(EXAMPLES, name + '.c')], os.path.join(self.tmp.name, name))
                self.assertEqual([r for r in results if not r[1]], [])
                self.assertEqual(len(results), 14 if name == 'echo' else 11)

    def test_each_rule_is_caught(self):
        for n, (rule, (name, changes, expected)) in enumerate(BROKEN.items()):
            with self.subTest(rule):
                out = os.path.join(self.tmp.name, str(n))
                os.makedirs(out)
                results = check.check([variant(name, changes, out)], out)
                self.assertIn(expected, [r[0] for r in results if not r[1]])

    def test_a_crash_is_reported(self):
        out = os.path.join(self.tmp.name, 'crash')
        os.makedirs(out)
        src = variant('gain', [('g += step;', 'g += step;\n        *(volatile int *)(uintptr_t)(io->frames - 64) = 0;')], out)
        r = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'tools', 'check.py'), src],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('ok   descriptor is valid', r.stdout)
        self.assertIn('FAIL the effect crashed', r.stdout)

    def test_echo_time_follows_the_rate(self):
        lib = vfxhost.build([os.path.join(EXAMPLES, 'echo.c')], os.path.join(self.tmp.name, 'echo'))
        host = vfxhost.Host(lib)
        for rate in (44100, 48000):
            x = host.instance(rate=rate, knobs={0: 100, 1: 0, 2: 100})
            out = []
            for b in range(rate // 5 // 64):
                out += x.process([1.0, 1.0] + [0.0] * 126 if b == 0 else [0.0] * 128)
            echo = next(i for i in range(1, len(out) // 2) if abs(out[2 * i]) > 0.5)
            self.assertLessEqual(abs(echo / rate - 0.1), 1 / rate, 'at %d Hz' % rate)

    def test_one_rate_effect(self):
        out = os.path.join(self.tmp.name, 'fixed')
        os.makedirs(out)
        src = variant('tremolo', [('/ s->rate, depth', '/ 44100.0f, depth'),
                                  ('.block = VFX_MOD,', '.block = VFX_MOD, .rates = VFX_RATE_44100,')], out)
        results = check.check([src], out)
        self.assertEqual([r for r in results if not r[1]], [])
        self.assertIn('44100 Hz only', results[-1][2])
        self.assertEqual(vfxhost.Host(vfxhost.build([src], out)).rate, 44100)

    def test_gain_level(self):
        host = vfxhost.Host(vfxhost.build([os.path.join(EXAMPLES, 'gain.c')], os.path.join(self.tmp.name, 'gain')))
        x = host.instance()
        x.process([0.5] * 128)
        self.assertAlmostEqual(x.process([0.5] * 128)[-1], 0.5 * 10 ** (-6 / 20), delta=1e-4)


    def test_echo_shortens_with_a_smaller_buffer(self):
        host = vfxhost.Host(vfxhost.build([os.path.join(EXAMPLES, 'echo.c')], os.path.join(self.tmp.name, 'small')))
        granted = (48000 // 10) * 8                         # a tenth of a second of line
        top = placement.usable_max({'min': 10, 'max': 900, 'step': 1, 'flags': 4}, host.d.buffer_size, granted)
        self.assertEqual(top, 99)
        for asked, expected in ((50, 0.05), (900, 0.1)):    # inside the line; beyond it: the line's length
            x = host.instance(knobs={0: 100, 1: 0, 2: asked}, buffer_bytes=granted)
            out = []
            for b in range(200):
                out += x.process([1.0, 1.0] + [0.0] * 126 if b == 0 else [0.0] * 128)
            echo = next(i for i in range(1, len(out) // 2) if abs(out[2 * i]) > 0.5)
            self.assertLessEqual(abs(echo / 48000 - expected), 1 / 48000)


class Placement(unittest.TestCase):
    """invented blocks: no device"""
    def test_rates(self):
        self.assertTrue(placement.accepts_rate(0, 48000))
        self.assertTrue(placement.accepts_rate(1, 44100))
        self.assertFalse(placement.accepts_rate(1, 48000))

    SMALL = {'fast': 1024, 'large': 10000}
    ROOMY = {'fast': 65536, 'large': 1000000}

    def effect(self, state=100, buffer=0, least=0, needs=0):
        return {'state_size': state, 'buffer_size': buffer, 'buffer_min': least, 'needs': needs}

    def test_state_in_fast_memory_when_it_fits(self):
        self.assertEqual(placement.place(self.effect(1024), [('a', self.SMALL)]),
                         {'block': 'a', 'state': 'fast', 'buffer_bytes': 0})

    def test_state_moves_to_large_memory(self):
        got = placement.place(self.effect(4000, 6000), [('a', self.SMALL)])
        self.assertEqual((got['state'], got['buffer_bytes']), ('large', 6000))
        with self.assertRaises(placement.DoesNotFit):       # what is left after the state is too little
            placement.place(self.effect(4000, 6008), [('a', self.SMALL)])

    def test_fast_only(self):
        e = self.effect(4000, needs=placement.STATE_FAST_ONLY)
        with self.assertRaises(placement.DoesNotFit) as c:
            placement.place(e, [('a', self.SMALL)])
        self.assertIn('fast memory', c.exception.reasons['a'])
        self.assertEqual(placement.place(e, [('a', self.SMALL), ('b', self.ROOMY)])['block'], 'b')

    def test_alternative_blocks_in_order(self):
        e = self.effect(100, 500000)
        self.assertEqual(placement.place(e, [('a', self.SMALL), ('b', self.ROOMY)])['block'], 'b')
        self.assertEqual(placement.place(self.effect(), [('a', self.SMALL), ('b', self.ROOMY)])['block'], 'a')

    def test_adjustable_buffer(self):
        got = placement.place(self.effect(100, 500000, 800), [('a', self.SMALL), ('b', self.ROOMY)])
        self.assertEqual((got['block'], got['buffer_bytes']), ('a', 10000))     # the order is the author's choice
        with self.assertRaises(placement.DoesNotFit):
            placement.place(self.effect(100, 500000, 20000), [('a', self.SMALL)])

    def test_reserved_and_shared_memory(self):
        self.assertEqual(placement.place(self.effect(100, 50000, 8), [('a', self.SMALL)], reserved=4001)
                         ['buffer_bytes'], 5992)
        got = placement.place(self.effect(100, 50000, 8), [('one', {'shared': 5000})])
        self.assertEqual((got['state'], got['buffer_bytes']), ('fast', 4896))
        with self.assertRaises(placement.DoesNotFit):
            placement.place(self.effect(6000), [('one', {'shared': 5000})])

    def test_usable_max(self):
        p = {'min': 10, 'max': 900, 'step': 5, 'flags': placement.BUFFER_LIMITED}
        self.assertEqual(placement.usable_max(p, 1000, 1000), 900)
        self.assertEqual(placement.usable_max(p, 1000, 333), 295)
        self.assertEqual(placement.usable_max(p, 1000, 1), 10)
        self.assertEqual(placement.usable_max(p, 1000, 459, 24000), 825)       # half the rate needs half the buffer
        self.assertEqual(placement.usable_max(dict(p, flags=0), 1000, 1), 900)


@unittest.skipUnless(HAS_ZIG, 'Zig not available')
class Math(unittest.TestCase):
    def test_accuracy(self):
        src = '''#include "vfx_effect.h"
#include "vfx_math.h"
static const struct vfx_param p[] = { { .name = "F", .min = 0, .max = 5, .step = 1, .def = 0 },
                                      { .name = "X", .min = -100, .max = 100, .step = 1, .def = 0 } };
static int init(void *s, void *b, const struct vfx_env *e, const float *k) { return 0; }
static void process(void *s, const struct vfx_io *io) {
    int f = (int)io->knobs[0]; float x = io->knobs[1];
    io->io[0] = f == 0 ? vfx_sin01(x) : f == 1 ? vfx_exp2f(x) : f == 2 ? vfx_log2f(x) : f == 3 ? vfx_sqrtf(x)
              : f == 4 ? vfx_db_to_gain(x) : vfx_cos01(x);
}
VFX_EFFECT = { VFX_HEADER, .name = "Math", .category = "Test", .block = VFX_PRE, .params = p, .nparams = 2,
               .state_size = 4, .init = init, .process = process };
'''
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as out:
            path = os.path.join(out, 'math.c')
            with open(path, 'w') as f:
                f.write(src)
            x = vfxhost.Host(vfxhost.build([path], out)).instance()

            def call(f, v):
                x.set({0: f, 1: v})
                return x.process([0.0, 0.0])[0]
            for v in (-7.3, -0.26, 0.0, 0.1, 0.25, 0.77, 3.5, 99.9):
                self.assertAlmostEqual(call(0, v), math.sin(2 * math.pi * x.knobs[1]), delta=2e-5)
                self.assertAlmostEqual(call(5, v), math.cos(2 * math.pi * x.knobs[1]), delta=2e-5)
            for v in (-20.0, -1.5, 0.0, 0.3, 7.0, 20.0):
                self.assertAlmostEqual(call(1, v) / 2 ** x.knobs[1], 1.0, delta=1e-4)
                self.assertAlmostEqual(call(4, v) / 10 ** (x.knobs[1] / 20), 1.0, delta=1e-4)
            for v in (0.001, 0.5, 1.0, 3.0, 100.0):
                self.assertAlmostEqual(call(2, v), math.log2(x.knobs[1]), delta=1e-4)
                self.assertAlmostEqual(call(3, v) / math.sqrt(x.knobs[1]), 1.0, delta=1e-5)


if __name__ == '__main__':
    unittest.main()
