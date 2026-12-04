# SPDX-License-Identifier: MIT
"""The effect file, its container, the wire payloads and the command-line tool. No device, no compiler."""
import base64
import contextlib
import copy
import io
import json
import os
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import transport                                                        # noqa: E402
import vfx                                                              # noqa: E402
import vfxfile                                                          # noqa: E402

BadFile = vfxfile.BadFile


def manifest(target='pedal-a', time_max=900, **extra):
    m = {'manifest': 2, 'target': target, 'abi': 1, 'menu': 'X', 'block': 'delay', 'id': '0x0F020901',
         'name': 'Echo', 'category': 'Delay', 'tail': True, 'description': {'en': 'An echo.'},
         'params': [
             {'name': 'Mix', 'min': 0, 'max': 100, 'step': 1, 'default': 40, 'idx': 0, 'unit': 'percent'},
             {'name': 'Time', 'min': 10, 'max': time_max, 'step': 1, 'default': 200, 'idx': 1, 'unit': 'ms', 'sync': 'Sync'},
             {'name': 'Ratio', 'min': 1, 'max': 20, 'step': 0.1, 'default': 4, 'idx': 2, 'suffix': ':1'},
             {'name': 'Tail', 'min': 0, 'max': 1, 'step': 1, 'default': 1, 'idx': 3, 'switch': True,
              'tail_switch': True, 'options': ['Off', 'On']},
             {'name': 'Sync', 'min': 0, 'max': 1, 'step': 1, 'default': 0, 'idx': 4, 'switch': True},
         ]}
    m.update(extra)
    return m


def container(m, record=b'\x01\x02\x03\x04\x05'):
    return vfxfile.pack_container(m['target'], m['abi'], m['block'], vfxfile.fxid(m['id']), m['name'], record)


def entry(m):
    return m, container(m)


def two():
    a = manifest(cost=5)
    for p in a['params']:
        p['f3'] = 21
    b = manifest('pedal-b', time_max=250, name='Echo B')
    del b['params'][2]                                      # no Ratio there
    b['params'].append({'name': 'Tone', 'min': 0, 'max': 10, 'step': 1, 'default': 5, 'idx': 2})
    b['params'].sort(key=lambda p: p['idx'])
    return a, b


class Container(unittest.TestCase):
    def test_round_trip_and_layout(self):
        raw = container(manifest())
        c = vfxfile.parse_container(raw)
        self.assertEqual((raw[:4], len(raw), struct.unpack_from('<H', raw, 6)[0]), (b'VFX\0', 72, 64))
        self.assertEqual((c['target'], c['abi'], c['block'], c['id'], c['name']), ('pedal-a', 1, 'delay', 0x0F020901, 'Echo'))
        self.assertEqual(c['record'], b'\x01\x02\x03\x04\x05\0\0\0')

    def test_every_corrupted_byte_is_refused(self):
        raw = container(manifest())
        for i in range(len(raw)):
            bad = bytearray(raw)
            bad[i] ^= 0x40
            with self.assertRaises(BadFile, msg='byte %d' % i):
                vfxfile.parse_container(bytes(bad))
        for cut in (0, 10, 63, len(raw) - 4):
            with self.assertRaises(BadFile):
                vfxfile.parse_container(raw[:cut])


class File(unittest.TestCase):
    def test_shared_at_the_root_differences_in_the_build(self):
        a, b = two()
        doc = vfxfile.make([entry(a), entry(b)])
        self.assertEqual([p['name'] for p in doc['params']], ['Mix', 'Time', 'Ratio', 'Tail', 'Sync'])
        self.assertNotIn('f3', doc['params'][0])
        first, second = doc['builds']
        self.assertEqual(first['params']['Mix'], {'f3': 21})
        self.assertEqual(second['params'], {'Time': {'max': 250}, 'Ratio': {'hidden': True},
                                            'Tone': {'min': 0, 'max': 10, 'step': 1, 'default': 5, 'idx': 2}})
        self.assertEqual(second['name'], 'Echo B')
        again = vfxfile.load(json.dumps(doc))
        for original, (_, _, m, raw, error) in zip((a, b), vfxfile.builds(again)):
            self.assertIsNone(error)
            self.assertEqual(m, original)
            self.assertEqual(raw, container(original))

    def test_a_bad_build_does_not_stop_the_others(self):
        a, b = two()
        doc = vfxfile.make([entry(a), entry(b)])
        doc['builds'][0]['id'] = '0x0F020999'               # no longer what the container says
        states = vfxfile.builds(doc)
        self.assertIn('container', states[0][4])
        self.assertIsNone(states[1][4])
        self.assertEqual(vfxfile.select(doc, 'pedal-b', 1)[0]['name'], 'Echo B')
        for target, abi in (('pedal-a', 1), ('pedal-b', 2), ('pedal-c', 1)):
            with self.assertRaises(BadFile):
                vfxfile.select(doc, target, abi)

    def test_refused_files(self):
        good = vfxfile.make([entry(manifest())])
        for bad in (b'', b'\x00\x01', b'[]', b'{"format": "vfx"}', json.dumps(dict(good, version=2)),
                    json.dumps(dict(good, builds=[])), b'[' * 100000):
            with self.assertRaises(BadFile):
                vfxfile.load(bad)
        for change in (lambda b: b.update(binary={'encoding': 'base64', 'data': '***'}), lambda b: b.pop('binary'),
                       lambda b: b.update(params=[1]), lambda b: b.update(abi='1'),
                       lambda b: b.update(params={'Mix': {'default': 400}})):
            doc = copy.deepcopy(good)
            change(doc['builds'][0])
            self.assertIsNotNone(vfxfile.builds(doc)[0][4])
        doc = copy.deepcopy(good)
        doc['builds'] *= 2
        self.assertIn('twice', vfxfile.builds(doc)[1][4])

    def test_manifest_rules(self):
        self.assertEqual(vfxfile.check_manifest(manifest()), [])
        for key, value in (('block', 'x'), ('id', 5), ('name', 'n' * 24), ('rates', [96000]), ('cost', 0)):
            self.assertTrue(vfxfile.check_manifest(manifest(**{key: value})), key)
        for i, change in ((0, {'unit': 'ft'}), (0, {'idx': 1}), (0, {'suffix': 'x'}), (1, {'sync': 'Mix'}),
                          (2, {'suffix': 'too long!'}), (3, {'options': ['On']}), (3, {'switch': False})):
            m = manifest()
            m['params'][i].update(change)
            self.assertTrue(vfxfile.check_manifest(m), change)

    def test_merge_and_aggregate(self):
        a, b = two()
        merged = vfxfile.merge([vfxfile.make([entry(a)]), vfxfile.make([entry(dict(b, name='Echo'))])])
        self.assertEqual([x[0] for x in vfxfile.builds(merged)], ['pedal-a', 'pedal-b'])
        with self.assertRaises(BadFile):
            vfxfile.merge([vfxfile.make([entry(a)]), vfxfile.make([entry(b)])])         # another name
        other = manifest(name='Gate', block='gate', id='0x0F020501')
        out = vfxfile.aggregate([merged, vfxfile.make([entry(other)])], 'pedal-a')
        self.assertEqual([e['name'] for e in out['effects']], ['Gate', 'Echo'])
        with self.assertRaises(BadFile):
            vfxfile.aggregate([merged, merged], 'pedal-a')


class Wire(unittest.TestCase):
    def test_framing_bytes(self):
        """fixed bytes: the framing pedals already speak"""
        msg = transport.restart_request()
        self.assertEqual(msg.hex(), '01f20c00000102100210040056465852')
        self.assertEqual(transport.packetize(msg, 5)[0].hex(),
                         'f07f65100000000000050000010f02000c0000000000010002010000020100000400000506040605080502f7')
        self.assertEqual(transport.ack_frame(9).hex(), 'f07f430000000000000900f7')

    def test_two_byte_lengths(self):
        """a profile with midi.length_bytes 2: the 14-bit frames of the older firmwares"""
        msg = transport.restart_request()
        fr = transport.packetize(msg, 5, 2)
        self.assertEqual(len(fr[0]), len(transport.packetize(msg, 5)[0]) - 2)
        self.assertEqual(transport.frame_fields(fr[0], 2), (len(msg), 0, 5, 0))
        self.assertEqual(transport.frame_fields(transport.ack_frame(9, 2), 2), (0, 0, 9, 0))
        with self.assertRaises(BadFile):
            transport.packetize(bytes(16384), 1, 2)
        self.assertEqual(len(transport.packetize(bytes(16383), 1, 2)), 138)

    def test_write(self):
        c = container(manifest())
        p, cmd, args = transport.parse_message(transport.write_request(7, c))
        self.assertEqual((p, cmd, args[:4], args[4:]), (0, 0x1000, struct.pack('<HH', 7, 0), c))
        self.assertEqual(transport.write_reply(struct.pack('<HH', 5, 7)), (5, 7))
        with self.assertRaises(BadFile):
            transport.write_request(1, b'not a container')

    def test_query_gives_the_manifest(self):
        m = manifest(cost=5)
        got = transport.parse_query(transport.query_reply('delay', 3, 9, m, True), 'pedal-a')
        self.assertEqual((got['block'], got['index'], got['count'], got['installed']), ('delay', 3, 9, True))
        expected = {k: v for k, v in m.items() if k not in ('abi', 'menu', 'description')}
        self.assertEqual(got['manifest'], expected)
        self.assertIsNone(transport.parse_query(transport.query_reply('delay', 9, 9), 'pedal-a')['manifest'])
        raw = transport.query_reply('delay', 3, 9, m)
        for cut in (3, 12, 20, len(raw) - 1):
            with self.assertRaises(BadFile):
                transport.parse_query(raw[:cut], 'pedal-a')

    def test_info(self):
        raw = transport.info_reply('pedal-a', 1, [(1, False, 4096, 0x0F020901, 'delay', 'Echo'), (2, True, 4096, 0, None, '')])
        got = transport.parse_info(raw)
        self.assertEqual((got['target'], got['abi']), ('pedal-a', 1))
        self.assertEqual(got['slots'][0]['name'], 'Echo')
        self.assertEqual(got['slots'][1], dict(slot=2, empty=True, max_bytes=4096, id=None, block=None, name=None))
        with self.assertRaises(BadFile):
            transport.parse_info(raw[:-1])


class Tool(unittest.TestCase):
    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = vfx.main(list(args))
        return status, out.getvalue(), err.getvalue()

    def test_commands(self):
        a, b = two()
        with tempfile.TemporaryDirectory() as d:
            path = lambda n: os.path.join(d, n)
            for name, m in (('a.vfx', a), ('b.vfx', dict(b, name='Echo'))):
                with open(path(name), 'w') as f:
                    json.dump(vfxfile.make([entry(m)]), f)
            self.assertEqual(self.call('merge', path('a.vfx'), path('b.vfx'), '-o', path('echo.vfx'))[0], 0)
            status, out, _ = self.call('info', path('echo.vfx'))
            self.assertEqual((status, [x['target'] for x in json.loads(out)['builds']]), (0, ['pedal-a', 'pedal-b']))
            self.assertEqual(self.call('extract', path('echo.vfx'), '--target', 'pedal-a', '--abi', '1', '-o', path('c'))[0], 0)
            with open(path('c'), 'rb') as f:
                self.assertEqual(f.read(), container(a))
            self.assertEqual(self.call('aggregate', path('echo.vfx'), '--target', 'pedal-b', '-o', path('e.json'))[0], 0)
            with open(path('e.json')) as f:
                self.assertEqual(json.load(f)['effects'][0]['target'], 'pedal-b')
            with open(path('broken.vfx'), 'w') as f:
                f.write('{')
            for args in (('info', path('broken.vfx')), ('info', path('missing.vfx')),
                         ('extract', path('echo.vfx'), '--target', 'z', '--abi', '1', '-o', path('z'))):
                status, _, err = self.call(*args)
                self.assertEqual(status, 1)
                self.assertIn('error:', err)


if __name__ == '__main__':
    unittest.main()
