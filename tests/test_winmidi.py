# SPDX-License-Identifier: MIT
"""tools/winmidi.py against a stand-in for winmm.dll: it runs on any system."""
import ctypes as C
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import winmidi                                                              # noqa: E402


class Winmm:
    """a driver with one port: it fills the input buffers in the order they were given"""

    def __init__(self):
        self.given, self.sent, self.closed = [], [], 0

    def midiInGetNumDevs(self):
        return 1

    midiOutGetNumDevs = midiInGetNumDevs

    def midiInGetDevCapsW(self, i, caps, size):
        caps._obj.szPname = 'Pedal MIDI 1'
        return 0

    midiOutGetDevCapsW = midiInGetDevCapsW

    def midiOutOpen(self, handle, *a):
        handle._obj.value = 1
        return 0

    midiInOpen = midiOutOpen

    def midiInAddBuffer(self, hin, header, size):
        self.given.append(header._obj)
        return 0

    def midiOutLongMsg(self, hout, header, size):
        h = header._obj
        self.sent.append(C.string_at(h.lpData, h.dwBufferLength))
        h.dwFlags |= winmidi.MHDR_DONE
        return 0

    def receive(self, data):
        h = self.given.pop(0)
        C.memmove(h.lpData, data, len(data))
        h.dwBytesRecorded = len(data)
        h.dwFlags |= winmidi.MHDR_DONE

    def midiInClose(self, hin):
        self.closed += 1
        return 0

    midiOutClose = midiInClose

    def __getattr__(self, name):
        return lambda *a: 0


class WinMidiTest(unittest.TestCase):
    def test_send_and_close(self):
        mm = Winmm()
        port = winmidi.WinMidi('pedal midi', winmm=mm)
        port.send(b'\xf0\x7f\x01\xf7')
        self.assertEqual(mm.sent, [b'\xf0\x7f\x01\xf7'])
        port.close()
        port.close()
        self.assertEqual(mm.closed, 2)

    def test_order_holds_when_the_buffers_wrap(self):
        mm = Winmm()
        port = winmidi.WinMidi('Pedal', winmm=mm)
        sent = [bytes([0xF0, i, 0xF7]) for i in range(3 * winmidi.BUFFERS)]
        got = []
        for at in range(0, len(sent), 5):
            for frame in sent[at:at + 5]:
                mm.receive(frame)
            got += port.poll()
        self.assertEqual(got, sent)

    def test_a_frame_in_two_buffers(self):
        mm = Winmm()
        port = winmidi.WinMidi('Pedal', winmm=mm)
        mm.receive(b'\xf0\x01')
        self.assertEqual(port.poll(), [])
        mm.receive(b'\x02\xf7')
        self.assertEqual(port.poll(), [b'\xf0\x01\x02\xf7'])

    def test_no_port(self):
        self.assertRaises(RuntimeError, winmidi.WinMidi, 'nothing', winmm=Winmm())


if __name__ == '__main__':
    unittest.main()
