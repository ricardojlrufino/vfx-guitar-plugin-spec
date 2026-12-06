# SPDX-License-Identifier: MIT
"""A container in parts (spec/06-container.md "Parts") and its installation (tools/upload.py)."""
import json
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import transport                                                            # noqa: E402
import upload                                                               # noqa: E402
import vfxfile                                                              # noqa: E402

BIG = vfxfile.pack_container('mypedal', 1, 'delay', 0x0F010901, '@Big', bytes(range(256)) * 60)        # 15424 bytes


class Link:
    def __init__(self, rooms, max_parts=8, used=()):
        self.written = {}
        self.slots = [dict(slot=i + 1, empty=i + 1 not in used, max_bytes=r, id='0x00000000', name='Cap') for i, r in enumerate(rooms)]
        self.max_parts = max_parts

    def info(self):
        return dict(target='mypedal', abi=1, slots=self.slots, max_parts=self.max_parts)

    def write(self, slot, data):
        transport.write_request(slot, data)
        self.written[slot] = data


def doc():
    return {'format': 'vfx', 'version': 1, 'name': '@Big', 'block': 'delay', 'id': '0x0F010901', 'params': [],
            'builds': [{'target': 'mypedal', 'abi': 1, 'binary': {'encoding': 'base64',
                        'data': __import__('base64').b64encode(BIG).decode()}}]}


class Parts(unittest.TestCase):
    def test_split_and_join(self):
        parts = vfxfile.split_container(BIG, [7980, 4096, 7980, 7980])
        self.assertEqual([len(p) for p in parts], [7980, 4096, 15424 - 7900 - 4016 + 80])
        self.assertEqual(vfxfile.join_parts(parts[::-1]), BIG)
        self.assertRaises(vfxfile.BadFile, vfxfile.join_parts, parts[:2])
        self.assertRaises(vfxfile.BadFile, vfxfile.split_container, BIG, [7980])
        bad = bytearray(parts[1])
        bad[-1] ^= 1
        self.assertRaises(vfxfile.BadFile, vfxfile.parse_part, bytes(bad))

    def test_install_into_consecutive_slots(self):
        link = Link([7980] * 4)
        upload.install(link, vfxfile.load(json.dumps(doc())), 2, say=lambda s: None)
        self.assertEqual(sorted(link.written), [2, 3])
        self.assertEqual(vfxfile.join_parts(list(link.written.values())), BIG)

    def test_install_into_given_slots(self):
        link = Link([7980] * 4)
        upload.install(link, vfxfile.load(json.dumps(doc())), [4, 1], say=lambda s: None)
        self.assertEqual(sorted(link.written), [1, 4])

    def test_nothing_written_when_a_slot_is_taken_or_parts_are_not_taken(self):
        for link in (Link([7980] * 4, used=(3,)), Link([7980] * 4, max_parts=0), Link([7980] * 2)):
            self.assertRaises(RuntimeError, upload.install, link, vfxfile.load(json.dumps(doc())), 2, say=lambda s: None)
            self.assertEqual(link.written, {})

    def test_information_reply(self):
        args = transport.info_reply('mypedal', 1, [(1, False, 7980, 5, 'delay', '@Big', 2, 3), (2, True, 7980, 0, None, '')], max_parts=8)
        info = transport.parse_info(args)
        self.assertEqual((info['max_parts'], info['slots'][0]['part'], info['slots'][0]['parts'], 'parts' in info['slots'][1]), (8, 2, 3, False))


if __name__ == '__main__':
    unittest.main()
