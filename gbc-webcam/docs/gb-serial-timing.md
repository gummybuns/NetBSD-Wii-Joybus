# Game Boy serial port timing, measured

These are the serial-port details that made the joybus responder
possible (see [protocol.md](protocol.md)). None of them were documented
where we looked, so we measured them.

**Setup:** CGB mode, normal speed, internal fast clock (`SC = $83`, a bit
every 4 M-cycles = 3.81 µs). Measured on a GBA booted from an EverDrive,
and confirmed in use on a multibooted GBA in GBC mode and on a real GBC.
Timings are in M-cycles (1 M = 0.954 µs at normal speed). Shift times were
measured by reading SB at known cycle offsets after a start, with DIV
reset just before the start so every run had the same clock phase.

## Findings

### SO only changes at the serial clock's falling edge

- Writing SB in the middle of a transfer changes the bits still to be
  shifted out, but **SO does not move until the next shift edge**.
- Restarting a transfer (`SB = $7F`, then a start every 4, 5 or 6 M) does
  not drive SO immediately either.
- So with plain SB writes, SO edges are stuck on the 4 M (3.81 µs) bit
  grid, too coarse for joybus.

### DIV sets the phase, but can't bend a running clock

- Resetting DIV **before** a start gives a clean, repeatable phase. Without
  it, the serial clock runs from a free-running divider and results blur.
- Writing DIV **during** a transfer changed nothing: no extra or missing
  edges.

### SC writes can add, remove or move shifts

This is the trick. The serial clock behaves like a switch between a fast
tap and a slow tap of the clock divider:

- **Writing SC in the first half of a bit period** (either `$81` or
  `$83`): the next natural shift still happens, about 0.5 M after the
  write. Then the bit timer restarts, so the following shift comes only
  **2 M** later instead of 4, then every 4 M again.
- Writing SC in the second half of a bit period does nothing.
- Writing `$81` (slow clock) stops shifting at once. Holding it for 4 M
  swallows the shift that would have happened.
- Toggling `$83` / `$81` every 2 M keeps shifts at the full rate even
  though the fast clock is selected only half the time: the toggles
  themselves create the shifts.
- Extra shifts land on a **2 M (1.9 µs) grid**, the same as double speed,
  not finer. Writing SC every 6 M locks into a stable pattern.

### The two tokens

With `SB = $55` (so each shift flips SO) and one SC write per token:

| Token | SC write | Line | Wii reads |
|---|---|---|---|
| "1" | 0.5 M before the 1st shift | low 1.9 µs, high 3.8 µs | 1, always |
| "0" | 0.5 M before the 2nd shift | low 3.8 µs, high 1.9 µs | 0, sometimes 1 |

Both tokens are 6 M (5.7 µs), just under the Wii's ~6 µs limit. The "0"
sits at the Wii's threshold, which is why the protocol sends each bit
twice (`1 d d 1`).

### Receiving works too

With the cable plugged into the Wii, SI on the Game Boy sees the Wii's
commands. Sampling SI with internal-clock transfers is enough to detect
the start of a command and time the reply from it.

## Double speed, for reference

- At double speed the serial unit still moves SO once per bit, so every
  high is at least 1.91 µs. Plain double-speed serial can only make 1s
  for the Wii.
- A plain stream of `$55` at double speed, with nothing synchronised,
  did decode on the Wii as a fixed repeating bit pattern. It was the
  first thing the Wii ever decoded from a Game Boy, but not data we
  could choose.
- The SC trick at double speed (likely a 0.95 µs grid) is untested.
- Double speed can't be entered after the GBA's software switch to GBC
  mode (see [gba-to-gbc-switch.md](gba-to-gbc-switch.md)), but works
  after a normal boot.
