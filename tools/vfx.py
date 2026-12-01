#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read and put together .vfx files (spec/05-effect-file.md). Nothing of a file is executed.

    python tools/vfx.py info echo.vfx                             JSON: every target, its manifest, what is wrong
    python tools/vfx.py extract echo.vfx --target T --abi 1 -o echo.bin [--record]
    python tools/vfx.py merge a.vfx b.vfx -o echo.vfx             the targets of several files of one effect
    python tools/vfx.py aggregate *.vfx --target T -o effects.json

Exit status 0 only when everything asked for is valid. The JSON of `info` has "version": 1.
"""
import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vfxfile                                                          # noqa: E402


def read(path):
    with open(path, 'rb') as f:
        return vfxfile.load(f.read(vfxfile.MAX_FILE + 1))


def dump(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False) + '\n'


def info(doc):
    out = []
    for target, abi, m, raw, error in vfxfile.builds(doc):
        item = {'target': target, 'abi': abi, 'valid': error is None}
        if error is None:
            item.update(container_bytes=len(raw), manifest=m)
        else:
            item['error'] = error
        out.append(item)
    return {'format': 'vfx-info', 'version': 1, 'name': doc.get('name'), 'builds': out}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('info').add_argument('file')
    x = sub.add_parser('extract')
    x.add_argument('file')
    x.add_argument('--target', required=True)
    x.add_argument('--abi', type=int, required=True)
    x.add_argument('--record', action='store_true', help='the record only, without the container header')
    x.add_argument('-o', required=True)
    m = sub.add_parser('merge')
    m.add_argument('files', nargs='+')
    m.add_argument('-o', required=True)
    g = sub.add_parser('aggregate')
    g.add_argument('files', nargs='+')
    g.add_argument('--target', required=True)
    g.add_argument('--abi', type=int)
    g.add_argument('-o', required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'info':
            result = info(read(a.file))
            sys.stdout.write(dump(result))
            return 0 if all(b['valid'] for b in result['builds']) else 1
        if a.cmd == 'extract':
            _, raw = vfxfile.select(read(a.file), a.target, a.abi)
            with open(a.o, 'wb') as f:
                f.write(vfxfile.parse_container(raw)['record'] if a.record else raw)
        elif a.cmd == 'merge':
            doc = vfxfile.merge([read(p) for p in a.files])
            with open(a.o, 'w', encoding='utf-8') as f:
                f.write(dump(doc))
        else:
            now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            doc = vfxfile.aggregate([read(p) for p in a.files], a.target, a.abi, now)
            if not doc['effects']:
                raise vfxfile.BadFile('no valid effect for %s' % a.target)
            with open(a.o, 'w', encoding='utf-8') as f:
                f.write(dump(doc))
    except (vfxfile.BadFile, OSError) as e:
        print('error: %s' % e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
