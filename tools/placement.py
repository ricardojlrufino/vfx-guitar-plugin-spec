# SPDX-License-Identifier: MIT
"""Where an effect's memory goes on a target (spec/02-memory.md). Target tools call this at build time, since the
sizes have to be known before an effect is loaded.

A block's memory is either two areas, {"fast": bytes, "large": bytes}, or one that holds both, {"shared": bytes}.
"""
import math

STATE_FAST_ONLY = 0x0008
BUFFER_LIMITED = 0x04
VFX_MAX_RATE = 48000                # include/vfx_effect.h


class DoesNotFit(ValueError):
    """no candidate block holds the effect; `reasons` is {block: why}"""

    def __init__(self, reasons):
        self.reasons = reasons
        super().__init__('; '.join('%s: %s' % kv for kv in reasons.items()))


def _up(n):
    return (n + 7) & ~7


def fit(effect, memory, reserved=0):
    """one block -> ({'state': 'fast' | 'large', 'buffer_bytes': n}, None) or (None, why not).

    effect: state_size, buffer_size, buffer_min, needs. reserved: bytes of large (or shared) memory the target already
    uses there, for constants for instance."""
    state, want, least = _up(effect['state_size']), effect['buffer_size'], effect.get('buffer_min', 0)
    least = least or want
    if 'shared' in memory:
        where, room = 'fast', memory['shared'] - reserved - state
        if room < 0:
            return None, 'the state needs %d bytes of %d' % (state, memory['shared'] - reserved)
    else:
        room = memory['large'] - reserved
        if state <= memory['fast']:
            where = 'fast'
        elif effect.get('needs', 0) & STATE_FAST_ONLY:
            return None, 'the state needs %d bytes of fast memory, the block has %d' % (state, memory['fast'])
        elif state <= room:
            where, room = 'large', room - state
        else:
            return None, 'the state (%d bytes) fits neither fast nor large memory' % state
    granted = min(want, max(room, 0) // 8 * 8)
    if granted < least:
        return None, 'the buffer needs %d bytes, %d are left' % (least, max(room, 0))
    return {'state': where, 'buffer_bytes': granted}, None


def accepts_rate(rates, rate):
    """whether an effect with this `rates` field (VFX_RATE_*, 0 = any) runs on a target at `rate`"""
    return not rates or bool(rates & {44100: 1, 48000: 2}.get(rate, 0))


def place(effect, candidates, reserved=0):
    """candidates: [(block name, memory)], the preferred first -> the first that holds the effect, as
    {'block', 'state', 'buffer_bytes'}; DoesNotFit otherwise"""
    reasons = {}
    for name, memory in candidates:
        got, why = fit(effect, memory, reserved)
        if got:
            return dict(block=name, **got)
        reasons[name] = why
    raise DoesNotFit(reasons)


def usable_max(param, buffer_size, granted, rate=None):
    """the largest value of a parameter flagged VFX_BUFFER_LIMITED with this much buffer: param is min, max, step,
    flags. Targets show it as the knob's maximum. `buffer_size` is for VFX_MAX_RATE: a target that runs slower needs
    proportionally less (`rate`, the profile's audio rate)."""
    if rate:
        buffer_size = buffer_size * min(rate, VFX_MAX_RATE) / VFX_MAX_RATE
    if not param.get('flags', 0) & BUFFER_LIMITED or granted >= buffer_size:
        return param['max']
    top = param['max'] * granted / buffer_size
    steps = math.floor((top - param['min']) / param['step'] + 1e-6)
    return max(param['min'], param['min'] + steps * param['step'])
