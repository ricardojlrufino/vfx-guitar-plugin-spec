# SPDX-License-Identifier: MIT
"""The specification names no pedal (the lessons learned are the exception: there the model is part of the lesson), its
schemas are JSON and its links point somewhere."""
import glob
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARTS = ('*.md', 'spec/*.md', 'schema/*.json', 'include/*.h', 'runtime/*.c', 'targets/host/*', 'tools/*.py',
         'examples/portable/*', 'tests/test_[bpv]*.py')
EXCEPT = {'LESSONS.md'}
NAMES = re.compile(r'valeton|sonicake|matribox|\bgp-?\d|pocket ?master|waveod|snaptone|\bnamb?\b|\bfrost\b', re.I)


def files():
    return sorted(f for p in PARTS for f in glob.glob(os.path.join(ROOT, p))
                  if os.path.isfile(f) and os.path.basename(f) not in EXCEPT)


class Neutral(unittest.TestCase):
    def test_no_pedal_names(self):
        self.assertGreater(len(files()), 25)
        found = []
        for f in files():
            with open(f, encoding='utf-8') as h:
                found += ['%s:%d %s' % (os.path.relpath(f, ROOT), n, line.strip()) for n, line in enumerate(h, 1)
                          if NAMES.search(line)]
        self.assertEqual(found, [])

    def test_schemas_and_links(self):
        for f in glob.glob(os.path.join(ROOT, 'schema', '*.json')):
            with open(f, encoding='utf-8') as h:
                json.load(h)
        for f in glob.glob(os.path.join(ROOT, 'spec', '*.md')) + glob.glob(os.path.join(ROOT, '*.md')):
            with open(f, encoding='utf-8') as h:
                text = h.read()
            for link in re.findall(r'\]\(([^)#:]+)(?:#[^)]*)?\)', text):
                self.assertTrue(os.path.exists(os.path.join(os.path.dirname(f), link)), '%s -> %s' % (f, link))


if __name__ == '__main__':
    unittest.main()
