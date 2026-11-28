# SPDX-License-Identifier: MIT
"""The kit works on its own. Run from the repository root: python -m unittest discover tests"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import protocol  # noqa: E402

HAS_ZIG = os.path.exists(os.environ.get('ZIG') or shutil.which('zig') or '')


def run(*a):
    return subprocess.run([sys.executable, *a], cwd=ROOT, capture_output=True, text=True, timeout=600)


class Messages(unittest.TestCase):
    def test_names_query_and_reply(self):
        self.assertEqual(protocol.list_message(0x1092)[4:].hex(), '0301921092100200')
        rec = (struct.pack('<HH16s', 0, 0, b'None') + struct.pack('<HH16s', 1, 1, b'Empty\0xx')
               + struct.pack('<HH16s', 2, 0, b'ABCDEFGHIJKLMNOP'))
        self.assertEqual(protocol.parse_slots(bytes(12) + rec), [(0, False, 'None'), (1, True, 'Empty'), (2, False, 'ABCDEFGHIJKLMNOP')])

    def test_restart(self):
        self.assertEqual(protocol.restart_message()[4:].hex(), '000102100210040056465852')
        r = run('upload.py', '--restart', '--dry-run')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_slot_name(self):
        self.assertEqual(protocol.slot_name('Half'), '@Half')
        self.assertEqual(protocol.slot_name('@Half'), '@Half')
        with self.assertRaises(ValueError):
            protocol.slot_name('a' * 15)


@unittest.skipUnless(HAS_ZIG, 'Zig not available')
class Build(unittest.TestCase):
    def test_examples_pack_and_upload_dry_run(self):
        with tempfile.TemporaryDirectory() as out:
            for name in ('half', 'echo'):
                f = os.path.join(out, name + '.vfx')
                r = run('pack.py', 'example/%s.json' % name, '-o', f)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(os.path.getsize(f), 7980)
                for slot in (('--snap', '60'), ('--nam', '12')):
                    r = run('upload.py', f, *slot, '--name', 'x', '--dry-run')
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = run('upload.py', f, '--snap', '3', '--name', 'x', '--dry-run')
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('51..100', r.stderr)


if __name__ == '__main__':
    unittest.main()
