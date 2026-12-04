#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build effect folders into .vfx files, one file per effect with every target that worked (spec/09-target-profile.md).

    python tools/build.py effects/echo --targets targets -o dist [--target T] [--no-check]

An effect folder holds manifest.json (the authoring manifest) and its sources. A target folder holds target.json and
the code of its binding. The binding is Python that runs here, and the conformance check runs the effect's native
code here: build only folders you trust.
"""
import argparse
import importlib.util
import json
import os
import sys
import tempfile
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import describe as descriptor_reader                                    # noqa: E402
import placement                                                        # noqa: E402
import vfxfile                                                          # noqa: E402
import vfxhost                                                          # noqa: E402

NEEDS = {0x0001: 'dry', 0x0002: 'background', 0x0004: 'double'}
BadFile = vfxfile.BadFile


@dataclass
class Job:
    """what a binding's record(job) -> bytes gets"""
    manifest: dict          # resolved for this target
    descriptor: dict
    sources: list           # absolute paths of the effect's C files
    cflags: list            # the manifest's, for this effect
    profile: dict
    target_dir: str
    outdir: str             # for intermediate files
    block: str              # canonical name of the block chosen
    memory: dict            # {'state': 'fast' | 'large', 'buffer_bytes': n}
    knobs: list             # per knob of the descriptor: its position on this target, or None (held at the default)
    zig: str


def _load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def candidates(profile, wanted, natural):
    """the blocks to try, in order: the manifest's "blocks" (canonical or menu names) or the effect's own"""
    blocks = profile['blocks']
    out = []
    for w in wanted or [natural]:
        name = w if w in blocks else next((b for b, v in blocks.items() if v['menu'] == w), None)
        if name:
            memory = dict(blocks[name]['memory'])
            key = 'shared' if 'shared' in memory else 'fast'
            memory[key] -= profile.get('reserved', 0)           # what the binding itself keeps there
            out.append((name, memory))
    if not out:
        raise BadFile('the target takes no effect in %s' % ', '.join(wanted or [natural]))
    return out


def resolve_target(authoring, descriptor, profile):
    """-> (resolved manifest, memory, knob positions) of one target; BadFile / DoesNotFit when it cannot run there"""
    tid = profile['id']
    mine = authoring['targets'][tid]
    rate = profile['audio']['rate']
    bits = sum({44100: 1, 48000: 2}[r] for r in descriptor['rates'])
    if not placement.accepts_rate(bits, rate):
        raise BadFile('the effect does not accept %d Hz' % rate)
    missing = [n for bit, n in NEEDS.items() if descriptor['needs'] & bit and n not in profile.get('provides', [])]
    if missing:
        raise BadFile('the target does not provide: %s' % ', '.join(missing))
    where = placement.place(descriptor, candidates(profile, mine.get('blocks'), authoring.get('block', descriptor['block'])))
    block = where.pop('block')

    def pick(key, default=None):
        return mine.get(key, authoring.get(key, default))
    m = {'manifest': 2, 'target': tid, 'abi': profile['abi'], 'menu': profile['blocks'][block]['menu'], 'block': block,
         'id': pick('id'), 'name': pick('name', descriptor['name']), 'category': pick('category', descriptor['category'])}
    for key in ('description', 'origin'):
        if pick(key) is not None:
            m[key] = pick(key)
    cost = mine.get('cost')
    if cost is not None and cost != 'auto':
        m['cost'] = cost
    if descriptor['tail']:
        m['tail'] = True
    if descriptor['rates']:
        m['rates'] = descriptor['rates']
    changes = dict(mine.get('params', {}))
    params, knobs = [], []
    for i, p in enumerate(descriptor['params']):
        change = changes.pop(p['name'], {})
        q = dict(p, idx=i)
        if q.get('buffer_limited'):
            top = placement.usable_max(dict(q, flags=placement.BUFFER_LIMITED), descriptor['buffer_size'],
                                       where['buffer_bytes'], profile['audio']['rate'])
            q.update(max=top, default=min(q['default'], top))
        q.update(change)
        if q.pop('hidden', False) or q['idx'] >= profile['params']['max']:
            knobs.append(None)                  # knobs are ordered by importance: the last ones go first
        else:
            params.append(q)
            knobs.append(q['idx'])
    if changes:
        raise BadFile('"params" names knobs the effect does not have: %s' % ', '.join(sorted(changes)))
    shown = {p['name'] for p in params}
    for p in params:
        if p.get('sync') not in shown:
            p.pop('sync', None)
    m['params'] = sorted(params, key=lambda p: p['idx'])
    bad = vfxfile.check_manifest(m)
    if bad:
        raise BadFile('; '.join(bad))
    return m, where, knobs


def _binding(target_dir, profile):
    path = os.path.join(target_dir, profile['binding']['packer'])
    spec = importlib.util.spec_from_file_location('vfx_binding_' + profile['id'].replace('-', '_'), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build(effect_dir, targets_dir, out, only=None, check=True, work=None):
    """-> (path of the .vfx or None, [(target, ok, message)])"""
    effect_dir = os.path.abspath(effect_dir)
    name = os.path.basename(effect_dir)
    authoring = _load(os.path.join(effect_dir, 'manifest.json'))
    if authoring.get('manifest') != 2 or not isinstance(authoring.get('targets'), dict):
        raise BadFile('manifest.json needs "manifest": 2 and "targets"')
    sources = [os.path.normpath(os.path.join(effect_dir, s)) for s in authoring.get('sources', [])]
    if not sources:
        raise BadFile('no "sources"')
    unknown = set(only or []) - set(authoring['targets'])
    if unknown:
        raise BadFile('the manifest does not list: %s' % ', '.join(sorted(unknown)))
    report = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = work or tmp
        cflags = authoring.get('cflags', [])
        if check:
            import check as conformance
            failed = [r for r in conformance.check(sources, os.path.join(work, name, 'check')) if not r[1]]
            if failed:
                raise BadFile('conformance: ' + '; '.join('%s %s' % (r[0], r[2]) for r in failed))
        descriptor = descriptor_reader.describe(sources, os.path.join(work, name, 'describe'), cflags)
        entries = []
        for tid in only or authoring['targets']:
            try:
                target_dir = os.path.join(os.path.abspath(targets_dir), tid)
                profile = _load(os.path.join(target_dir, 'target.json'))
                if profile['id'] != tid:
                    raise BadFile('target.json says id %r' % profile['id'])
                manifest, memory, knobs = resolve_target(authoring, descriptor, profile)
                job = Job(manifest, descriptor, sources, cflags, profile, target_dir,
                          os.path.join(work, name, tid), manifest['block'], memory, knobs, vfxhost.find_zig())
                os.makedirs(job.outdir, exist_ok=True)
                record = _binding(target_dir, profile).record(job)    # may complete the manifest (cost)
                raw = vfxfile.pack_container(tid, profile['abi'], manifest['block'], vfxfile.fxid(manifest['id']),
                                             manifest['name'], record)
                if len(raw) > profile['container']['max_bytes']:
                    raise BadFile('%d bytes, the target takes %d' % (len(raw), profile['container']['max_bytes']))
                entries.append((manifest, raw))
                report.append((tid, True, '%d bytes in %s (state in %s memory, buffer %d)' % (
                    len(raw), manifest['menu'], memory['state'], memory['buffer_bytes'])))
            except Exception as e:                              # one target failing leaves the others
                report.append((tid, False, str(e)))
    if not entries:
        return None, report
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, name + '.vfx')
    doc = vfxfile.make(entries)
    if only and os.path.isfile(path):                           # only some targets rebuilt: keep the rest
        with open(path, 'rb') as f:
            doc = vfxfile.merge([vfxfile.load(f.read()), doc])
    with open(path, 'w', encoding='utf-8') as f:
        f.write(json.dumps(doc, indent=2, ensure_ascii=False) + '\n')
    return path, report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('effects', nargs='+', help='effect folders')
    ap.add_argument('--targets', required=True, help='the folder that holds the target folders')
    ap.add_argument('-o', '--out', default='dist')
    ap.add_argument('--target', action='append', help='only these targets')
    ap.add_argument('--work', help='keep intermediate files here')
    ap.add_argument('--no-check', action='store_true', help='skip the conformance check (it runs the effect here)')
    a = ap.parse_args(argv)
    failed = 0
    for effect in a.effects:
        try:
            path, report = build(effect, a.targets, a.out, a.target, not a.no_check, a.work)
        except (BadFile, RuntimeError, ValueError, OSError, KeyError) as e:
            print('%s: error: %s' % (effect, e))
            failed += 1
            continue
        for target, ok, message in report:
            print('%s  %-14s %-4s %s' % (os.path.basename(os.path.abspath(effect)), target, 'ok' if ok else 'FAIL', message))
            failed += not ok
        if path:
            print('wrote', path)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
