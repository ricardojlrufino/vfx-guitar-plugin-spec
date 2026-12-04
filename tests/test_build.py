# SPDX-License-Identifier: MIT
"""Building effect folders for an invented target, and installing the file on an invented pedal. No device."""
import contextlib
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import build                                                            # noqa: E402
import describe                                                         # noqa: E402
import transport                                                        # noqa: E402
import upload                                                           # noqa: E402
import vfxfile                                                          # noqa: E402
import vfxhost                                                          # noqa: E402

EXAMPLES = os.path.join(ROOT, 'examples', 'portable')
HAS_ZIG = os.path.exists(os.environ.get('ZIG') or shutil.which('zig') or '')
# an invented packer: its "record" says what it was given
PACKER = '''import json
def record(job):
    job.manifest.setdefault('cost', 3)
    return json.dumps({'block': job.block, 'memory': job.memory, 'knobs': job.knobs}).encode()
'''


def target(folder, tid, rate=48000, knobs=15, delay_large=1 << 20, max_bytes=8000, provides=('dry',)):
    d = os.path.join(folder, tid)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'pack.py'), 'w') as f:
        f.write(PACKER)
    with open(os.path.join(d, 'target.json'), 'w') as f:
        json.dump({'spec': '0.2', 'id': tid, 'abi': 1, 'cpu': {}, 'audio': {'rate': rate, 'max_frames': 64},
                   'params': {'max': knobs}, 'provides': list(provides), 'reserved': 16,
                   'blocks': {'delay': {'menu': 'D', 'memory': {'fast': 4096, 'large': delay_large}},
                              'mod': {'menu': 'M', 'memory': {'fast': 4096, 'large': 1 << 20}},
                              'pre': {'menu': 'P', 'memory': {'shared': 4096}}},
                   'binding': {'adapter': '-', 'packer': 'pack.py'}, 'container': {'max_bytes': max_bytes},
                   'midi': {'port': 'x'}, 'firmware': []}, f)


def effect(folder, name, targets, **extra):
    d = os.path.join(folder, name)
    os.makedirs(d, exist_ok=True)
    shutil.copyfile(os.path.join(EXAMPLES, name + '.c'), os.path.join(d, name + '.c'))
    with open(os.path.join(d, 'manifest.json'), 'w') as f:
        json.dump(dict({'manifest': 2, 'sources': [name + '.c'], 'id': '0x7F000002', 'targets': targets}, **extra), f)
    return d


@unittest.skipUnless(HAS_ZIG, 'Zig not available')
class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.d = self.tmp.name
        self.targets = os.path.join(self.d, 'targets')
        self.dist = os.path.join(self.d, 'dist')

    def path(self, *p):
        return os.path.join(self.d, *p)

    def test_descriptor_matches_the_loaded_one(self):
        for name in ('gain', 'echo', 'tremolo'):
            src = os.path.join(EXAMPLES, name + '.c')
            got = describe.describe([src], self.path(name))
            host = vfxhost.Host(vfxhost.build([src], self.path(name)))
            self.assertEqual(got['name'], host.d.name.decode())
            self.assertEqual((got['state_size'] > 0, got['buffer_min']), (True, host.d.buffer_min))
            self.assertEqual([p['name'] for p in got['params']], [p.name.decode() for p in host.params()])
        self.assertEqual(got['params'][2]['options'], ['Sine', 'Triangle'])

    def test_one_file_for_several_targets(self):
        target(self.targets, 'big')
        target(self.targets, 'small', rate=44100, knobs=3, delay_large=(48000 // 10) * 8)
        target(self.targets, 'tiny', max_bytes=70)
        d = effect(self.d, 'echo', {'big': {'cost': 7}, 'small': {'params': {'Mix': {'default': 55}}}, 'tiny': {}})
        path, report = build.build(d, self.targets, self.dist)
        self.assertEqual([(t, ok) for t, ok, _ in report], [('big', True), ('small', True), ('tiny', False)])
        with open(path, 'rb') as f:
            doc = vfxfile.load(f.read())
        big, big_raw = vfxfile.select(doc, 'big', 1)
        small, small_raw = vfxfile.select(doc, 'small', 1)
        self.assertEqual((big['cost'], small['cost'], big['menu'], big['tail']), (7, 3, 'D', True))
        self.assertEqual([p['name'] for p in small['params']], ['Mix', 'Repeat', 'Time'])       # the last knob goes first
        self.assertEqual((small['params'][0]['default'], small['params'][2]['max'], big['params'][2]['max']), (55, 108, 900))      # 99 at 48 kHz; the small target runs at 44.1 kHz
        record = json.loads(vfxfile.parse_container(small_raw)['record'].rstrip(b'\0'))
        self.assertEqual((record['knobs'], record['memory']['buffer_bytes']), ([0, 1, 2, None], 38400))
        # rebuilding one target keeps the others
        with open(os.path.join(d, 'manifest.json')) as f:
            m = json.load(f)
        m['targets']['big']['cost'] = 9
        with open(os.path.join(d, 'manifest.json'), 'w') as f:
            json.dump(m, f)
        build.build(d, self.targets, self.dist, only=['big'], check=False)
        with open(path, 'rb') as f:
            doc = vfxfile.load(f.read())
        self.assertEqual(vfxfile.select(doc, 'big', 1)[0]['cost'], 9)
        self.assertEqual(vfxfile.select(doc, 'small', 1)[1], small_raw)

    def test_refusals_and_alternative_blocks(self):
        target(self.targets, 'a', delay_large=0)
        d = effect(self.d, 'echo', {'a': {}})
        path, report = build.build(d, self.targets, self.dist, check=False)
        self.assertIsNone(path)
        self.assertIn('buffer', report[0][2])
        d = effect(self.d, 'echo', {'a': {'blocks': ['delay', 'M']}})
        path, report = build.build(d, self.targets, self.dist, check=False)
        self.assertIn('in M', report[0][2])
        for targets, why in (({'a': {'blocks': ['drive']}}, 'takes no effect'),
                             ({'a': {'blocks': ['mod'], 'params': {'Nope': {}}}}, 'does not have')):
            _, report = build.build(effect(self.d, 'echo', targets), self.targets, self.dist, check=False)
            self.assertIn(why, report[0][2])
        with self.assertRaises(vfxfile.BadFile):
            build.build(d, self.targets, self.dist, only=['zz'], check=False)

    def test_a_non_conforming_effect_builds_nothing(self):
        target(self.targets, 'a')
        d = effect(self.d, 'gain', {'a': {'blocks': ['mod']}})
        with open(os.path.join(d, 'gain.c')) as f:
            src = f.read().replace('io->enabled ? vfx_db_to_gain(io->knobs[0]) : 1.0f', 'vfx_db_to_gain(io->knobs[0])')
        with open(os.path.join(d, 'gain.c'), 'w') as f:
            f.write(src)
        with self.assertRaisesRegex(vfxfile.BadFile, 'bypass'):
            build.build(d, self.targets, self.dist)


class Pedal:
    """an invented pedal behind a port: reassembles, acknowledges and answers"""

    def __init__(self, status=0):
        self.slots = {1: [True, 4096, 0, None, ''], 2: [False, 4096, 0x7F000001, 'mod', 'Old']}
        self.rx, self.out, self.status, self.written = {}, [], status, []

    def send(self, f):
        total, off, seq, _ = transport.frame_fields(f)
        if total == 0:
            return
        wire = f[transport.HEADER:-1]
        got = self.rx.setdefault(seq, bytearray())
        got += bytes(wire[i] << 4 | wire[i + 1] for i in range(0, len(wire), 2))
        if len(got) >= total:
            _, cmd, args = transport.parse_message(bytes(self.rx.pop(seq)))
            self.out.append(transport.ack_frame(seq))
            if cmd == transport.CMD_INFO:
                answer = transport.info_reply('pedal-a', 1, [(n, *s) for n, s in self.slots.items()])
            elif cmd == transport.CMD_WRITE:
                slot, _ = struct.unpack_from('<HH', args)
                if not self.status:
                    self.written.append((slot, args[4:]))
                answer = struct.pack('<HH', self.status, slot)
            else:
                answer = struct.pack('<H', 0)
            self.out += transport.packetize(transport.message(transport.P_QUERY, cmd, answer), 0x33)

    def poll(self):
        out, self.out = self.out, []
        return out


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        m = {'manifest': 2, 'target': 'pedal-a', 'abi': 1, 'block': 'mod', 'id': '0x7F000003', 'name': 'T', 'params': []}
        self.container = vfxfile.pack_container('pedal-a', 1, 'mod', 0x7F000003, 'T', bytes(600))
        self.file = os.path.join(self.tmp.name, 't.vfx')
        with open(self.file, 'w') as f:
            json.dump(vfxfile.make([(m, self.container)]), f)

    def call(self, pedal, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = upload.main(list(args), port=pedal)
        return status, out.getvalue() + err.getvalue()

    def test_list_install_restart(self):
        p = Pedal()
        status, text = self.call(p, '--list')
        self.assertEqual((status, 'Old' in text, p.written), (0, True, []))
        self.assertEqual(self.call(p, self.file, '--slot', '1')[0], 0)
        self.assertEqual(p.written, [(1, self.container)])
        self.assertEqual(self.call(p, '--restart')[0], 0)

    def test_nothing_is_overwritten_unasked(self):
        p = Pedal()
        status, text = self.call(p, self.file, '--slot', '2')
        self.assertEqual((status, 'Old' in text, p.written), (1, True, []))
        self.assertEqual(self.call(p, self.file, '--slot', '2', '--yes')[0], 0)
        self.assertEqual(len(p.written), 1)

    def test_refusals(self):
        status, text = self.call(Pedal(status=5), self.file, '--slot', '1')
        self.assertEqual((status, 'another target' in text), (1, True))
        p = Pedal()
        self.assertEqual(self.call(p, self.file, '--slot', '9')[0], 1)
        p.slots[1][1] = 100
        self.assertEqual(self.call(p, self.file, '--slot', '1')[0], 1)
        self.assertEqual(p.written, [])


if __name__ == '__main__':
    unittest.main()
