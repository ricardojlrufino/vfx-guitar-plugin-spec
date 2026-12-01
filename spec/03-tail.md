# Tail

A delay or a reverb may keep sounding after it is switched off. An effect that does sets the trait `VFX_HAS_TAIL`, and may offer a switch that turns
the tail on and off: a parameter with `VFX_SWITCH | VFX_TAIL_SWITCH`.

| | Rule |
|---|---|
| C1 | Only an effect with `VFX_HAS_TAIL` keeps sounding when bypassed; every other one follows P5 |
| C2 | Bypassed with the tail on: the effect stops taking the input, with a short fade (100 ms at most). The dry signal passes whole and the tail is added to it |
| C3 | When the tail has stayed below a floor (about -90 dB of full scale) the output equals the input again, and the effect may stop working |
| C4 | Bypassed with the tail off: what is left fades out over at most one block, then the output equals the input |
| C5 | Switched on again, the input fades in. Without a tail, no old audio comes back: the effect discards it, or lets it die unheard |
| C6 | Letting a tail ring across a preset change is an optional feature of a firmware: it keeps the old effect running for a while, with a silent input. The effect needs nothing beyond P2 and these rules |

With feedback at its maximum a tail may never end; the firmware limits how long it lets one run.

[`examples/portable/echo.c`](../examples/portable/echo.c) shows one way: it counts the frames written since it last rested instead of clearing a long
buffer.
