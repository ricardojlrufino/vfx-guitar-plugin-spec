# SPDX-License-Identifier: MIT
"""SysEx over Windows' own MIDI (winmm.dll), so installing on Windows needs no extra package.
Windows gives a MIDI port to one program at a time: close any editor before."""
import collections
import ctypes as C
import ctypes.wintypes as W
import time

MHDR_DONE = 0x1
STILL_PLAYING = 65          # MIDIERR_STILLPLAYING
BUFFERS, SIZE = 32, 1024


class MIDIHDR(C.Structure):
    _fields_ = [('lpData', C.c_void_p), ('dwBufferLength', W.DWORD), ('dwBytesRecorded', W.DWORD),
                ('dwUser', C.c_size_t), ('dwFlags', W.DWORD), ('lpNext', C.c_void_p), ('reserved', C.c_size_t),
                ('dwOffset', W.DWORD), ('dwReserved', C.c_size_t * 8)]


class MIDIINCAPSW(C.Structure):
    _fields_ = [('wMid', W.WORD), ('wPid', W.WORD), ('vDriverVersion', W.UINT), ('szPname', W.WCHAR * 32),
                ('dwSupport', W.DWORD)]


class MIDIOUTCAPSW(C.Structure):
    _fields_ = [('wMid', W.WORD), ('wPid', W.WORD), ('vDriverVersion', W.UINT), ('szPname', W.WCHAR * 32),
                ('wTechnology', W.WORD), ('wVoices', W.WORD), ('wNotes', W.WORD), ('wChannelMask', W.WORD),
                ('dwSupport', W.DWORD)]


def _names(count, caps_of, struct):
    out = []
    for i in range(count()):
        caps = struct()
        ok = caps_of(i, C.byref(caps), C.sizeof(caps)) == 0
        out.append(caps.szPname if ok else '')          # the position is the device number: keep it
    return out


def _check(result, what):
    if result:
        raise RuntimeError('%s failed (Windows error %d): is another program using the MIDI port?' % (what, result))


class WinMidi:
    """a port as the Link of upload.py uses one: send(frame), poll() -> frames received"""

    def __init__(self, hint, winmm=None):
        self.mm = mm = winmm or C.WinDLL('winmm')
        inputs = _names(mm.midiInGetNumDevs, mm.midiInGetDevCapsW, MIDIINCAPSW)
        outputs = _names(mm.midiOutGetNumDevs, mm.midiOutGetDevCapsW, MIDIOUTCAPSW)
        i, o = (next((k for k, n in enumerate(names) if n and hint.lower() in n.lower()), None) for names in (inputs, outputs))
        if i is None or o is None:
            raise RuntimeError('no MIDI port matching %r. Inputs: %s; outputs: %s' % (hint, inputs, outputs))
        self.hin, self.hout = W.HANDLE(), W.HANDLE()
        self.queue, self.pending = collections.deque(), b''      # the input buffers, in the order the driver fills them
        _check(mm.midiOutOpen(C.byref(self.hout), o, None, None, 0), 'opening the MIDI output')
        try:
            _check(mm.midiInOpen(C.byref(self.hin), i, None, None, 0), 'opening the MIDI input')
            for _ in range(BUFFERS):
                buf = C.create_string_buffer(SIZE)
                h = MIDIHDR(lpData=C.cast(buf, C.c_void_p), dwBufferLength=SIZE)
                _check(mm.midiInPrepareHeader(self.hin, C.byref(h), C.sizeof(h)), 'preparing the MIDI input')
                self.queue.append((buf, h))
                _check(mm.midiInAddBuffer(self.hin, C.byref(h), C.sizeof(h)), 'preparing the MIDI input')
            _check(mm.midiInStart(self.hin), 'starting the MIDI input')
        except RuntimeError:
            self.close()
            raise

    def send(self, frame):
        mm = self.mm
        data = C.create_string_buffer(bytes(frame), len(frame))
        h = MIDIHDR(lpData=C.cast(data, C.c_void_p), dwBufferLength=len(frame))
        size = C.sizeof(h)
        _check(mm.midiOutPrepareHeader(self.hout, C.byref(h), size), 'sending')
        try:
            _check(mm.midiOutLongMsg(self.hout, C.byref(h), size), 'sending')
            end = time.monotonic() + 2
            while not h.dwFlags & MHDR_DONE:
                if time.monotonic() > end:
                    mm.midiOutReset(self.hout)                  # gives the buffer back
                    raise RuntimeError('sending timed out: the MIDI port does not answer')
                time.sleep(0.001)
        finally:
            while mm.midiOutUnprepareHeader(self.hout, C.byref(h), size) == STILL_PLAYING:
                time.sleep(0.001)
        time.sleep(0.002)

    def poll(self):
        got = b''
        for _ in range(len(self.queue)):
            buf, h = self.queue[0]
            if not h.dwFlags & MHDR_DONE:
                break
            got += buf.raw[:h.dwBytesRecorded]
            h.dwFlags &= ~MHDR_DONE
            h.dwBytesRecorded = 0
            self.mm.midiInAddBuffer(self.hin, C.byref(h), C.sizeof(h))
            self.queue.rotate(-1)
        data, frames = self.pending + got, []
        while True:
            start = data.find(b'\xf0')
            end = data.find(b'\xf7', start) if start >= 0 else -1
            if end < 0:
                self.pending = data[start:] if start >= 0 else b''
                return frames
            frames.append(data[start:end + 1])
            data = data[end + 1:]

    def close(self):
        if self.hin:
            self.mm.midiInStop(self.hin)
            self.mm.midiInReset(self.hin)
            for _, h in self.queue:
                self.mm.midiInUnprepareHeader(self.hin, C.byref(h), C.sizeof(h))
            self.mm.midiInClose(self.hin)
        if self.hout:
            self.mm.midiOutClose(self.hout)
        self.queue.clear()
        self.hin, self.hout = W.HANDLE(), W.HANDLE()
