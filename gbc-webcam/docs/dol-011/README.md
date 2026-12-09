# Inside the DOL-011 (GameCube – GBA link cable)

The Game Boy's link port runs at 5 V when a Game Boy cart is in the slot,
and the Wii's controller port data line runs at about 3.4 V. Before running
any Game Boy-mode code on the Wii, we wanted to know whether that 5 V could
reach the Wii. This page collects what we found by opening the cable and
measuring it.

**Short answer:** no. The GBA plug's pins only reach the Wii's data line
through a small transistor circuit that the Wii powers. The lowest
resistance from any GBA-side pin to the data wire is about 1.1 MΩ.

## Photos

| File                                                 | What it shows                                                                                                                                                          |
| ---------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [board.jpg](board.jpg)                               | The board inside the GBA-end plug, component side.                                                                                                                     |
| [board_wires_labelled.jpg](board_wires_labelled.jpg) | Same photo, with the four cable wire joints labelled (black, yellow, blue, red).                                                                                       |
| [probe_points.png](probe_points.png)                 | Close-up with the probe points used below: the red (data) wire joint and joints 1–6 where the GBA plug's pins are soldered. Joint numbers are our own, not Nintendo's. |

Tauwasser's teardown has more photos, including the other side of the
board (Wayback copy, the live site has broken SSL):
http://web.archive.org/web/20260611201532/https://pics.tauwasser.eu/album/nintendo-gamecube-game-boy-advance-link-cable-dol-11.9Vx

## What is on the board

- Two transistors, **Q1 and Q2** (SOT-363 packages, marked `HE`).
- Ten resistors, **R1–R10**. Values read from the photos: 750 Ω, 1 kΩ,
  7.5 kΩ, 10 kΩ (×4) and 100 kΩ (×2). Read from photos, not measured.
- Two capacitors, **C1 and C2**.
- No chip. Tauwasser calls the board "completely passive".

Only **four wires** run down the cable to the GameCube plug:

| Wire   | Carries                 |
| ------ | ----------------------- |
| Blue   | 3.43 V from the console |
| Yellow | 5 V from the console    |
| Red    | Data (the joybus line)  |
| Black  | Ground                  |

So the GBA's link-port pins (SO, SI, SC, SD) never run down the cable
themselves. They drive the transistor circuit, which drives the single
data wire, using power from the console. We never found a schematic, so
the exact topology is not known.

## Measurements

### 1. Voltages, cable plugged into nothing (2026-12-03)

- At the GameCube plug's data pin, with a GBA in GBA mode toggling its
  link pins: a steady ~0.08 V, never following the GBA. With the plug out
  of the Wii the transistor circuit has no power, so nothing passes
  through. (At the time this looked like a probing failure; the teardown
  photos explained it.)
- On the opened lectronz adapter (GBA side of the DOL-011), on the data
  line: **~3 V in GBA mode** and **~4.8 V in Game Boy mode** (cart
  inserted). So the Game Boy's 5 V does reach the cable's input; the
  question was only whether it gets past the circuit.

### 2. Resistance, cable unplugged at both ends (2026-12-06)

Note - I suck at this sort of thing I am fairly confident in the numbers
but if you have any hesitation test them again for yourself.

Joints as marked in [probe_points.png](probe_points.png). `open` = the
meter showed `1` on that range.

**Ground first, to prove the probes make contact** (200k range, firm
pressure into the centre of each joint; the first round read open
everywhere because of poor contact):

| Joint | BLACK wire ↔ joint             |
| ----- | ------------------------------ |
| 1     | ~56 kΩ                         |
| 2     | ~55 kΩ                         |
| 3     | open                           |
| 4     | ~55 kΩ                         |
| 5     | ~56 kΩ                         |
| 6     | **0 Ω: the plug's ground pin** |

**Then the data wire** (RED joint ↔ joints 1–6):

| Joint | 20k range, both directions | 200M range |
| ----- | -------------------------- | ---------- |
| 1     | open                       | ~1.1 MΩ    |
| 2     | open                       | ~1.1 MΩ    |
| 3     | open                       | open       |
| 4     | open                       | ~1.1 MΩ    |
| 5     | open                       | open       |
| 6     | open                       | open       |

Diode mode, RED ↔ joint 6 (ground), both directions: open.

## What it means

- **Trust the readings first.** An "open" only means something once the
  same setup has shown it can read a real connection. Probe tips together
  read 0, BLACK ↔ joint 6 read 0, and RED ↔ joints 1, 2, 4 read ~1.1 MΩ,
  which proves the probe was really touching the RED joint.
- **No direct path.** There is no wire and no low-value resistor between
  any GBA pin and the data wire. The lowest path is ~1.1 MΩ.
- **Worst case is tiny.** 5 V across 1.1 MΩ is about 4.5 µA, thousands of
  times less than what the Wii's own pull-up on the data line supplies. It
  can shift the line by millivolts at most.
- **The signal still gets through** because the GBA pins switch the
  transistors, and the transistors pull the data line toward ground with
  the Wii's own power. A 5 V Game Boy only switches them harder than a
  3.3 V GBA does; it never pushes its own voltage onto the line. On a
  resistance range, an unpowered transistor reads open, so those paths
  don't show up in the table.
- Caveat: on the 200M range, touching both probe tips with your hands can
  add a reading around 1 MΩ. That could only make the real path look
  lower than it is, so the conclusion stands.

Real-world evidence agrees: a GBA running Pokémon Red (real Game Boy mode,
5 V link port) had been connected to the Wii through this cable before
any of this, and the port kept working. Every Game Boy-mode test since,
including the finished webcam and dumper, has run through this cable
without problems.

## Wiring chain that works

```
GBC or GBA ── MGB-008 ── lectronz adapter ── DOL-011 ── Wii controller port
```

- Adapter: https://lectronz.com/products/gamecube-game-boy-advance-link-cable-adapter
- The adapter is made for the MGB-008 / CGB-003 cable. An MGB-010 only
  carried data from the Wii to the Game Boy, not back.
- A GBA can also plug straight into the DOL-011 with no adapter.
- When the chain mysteriously stops working, reseat every plug first: at
  least one long run of failures turned out to be a loose connection.
