# gbc-dumper: development history

Notes from each iteration, in order, kept for reference. For using the
dumper see README.md. Early sections describe older versions (e.g. 80-byte
replies, green after insertion) that later sections replace.

Dumps a Game Boy / Game Boy Color cartridge to a file on the Wii, over the
stock GameCube-to-GBA cable (DOL-011). No extra hardware: the Wii
multiboots a GBA, the GBA switches itself to GBC mode, you insert the cart,
and the Game Boy reads the ROM and sends it to the Wii.

Like [gba-dump-gb](https://github.com/NovaSquirrel/gba-dump-gb), but that
one needs a USB link-port adapter on the receiving end; here the Wii is the
receiver, through the joybus link found in `webcam/gbc_mbresp`.

## Run

1. GBA (or SP) off, **no cart**, DOL-011 plugged straight into the GBA.
2. On the Wii, in `multiboot_helloworld/wii` (the repo's multiboot tool):
   `./multiboot -d /dev/gcport3 -g ../../gbc-dumper/gba/gba_mb.gba`
3. GBA menu ("GBC CART DUMPER"): press **A**. Blue screen.
4. Insert the GB/GBC cart. Yellow after ~1 s: press **A** for the ROM
   (green) or **B** for the save (magenta), see v4 below.
5. On the Wii, in `gbc-dumper/wii`: `./dump` (`-o file` to name it).
   `man ./dump.1` has the full walkthrough, also for a real GBC.
   It prints the title, cart type and size, then progress once a second,
   and at the end checks the header and global checksums and writes
   `<title>.gb` / `.gbc`.

Some carts reset the console when hot-inserted (the GB Camera always does on
a GBA SP; so did Super Mario Land 2 and Wario Land). Those can't be dumped
this way: you'll see the GBC boot logo and the game instead of yellow.
Use a real Game Boy Color for them (see the end of this file).

## How it works

**Link** (from `webcam/gbc_mbresp`): the Game Boy answers the Wii's identify
command with a reply the Wii's SI hardware accepts, made by timed SC
writes: each data bit is a group of 4 serial tokens `1 d d 1`. Each reply is
80 bytes = 160 groups = a 20-byte packet: chunk number (3 bytes), 16 ROM
bytes, 8-bit sum.

**Flow control:** after each reply, the Game Boy doesn't answer the next
command but times it (DIV is reset at the start of the reply, 61 us/tick):

| Wii pauses after the reply | Game Boy then sends |
|---|---|
| < 1.8 ms (polls at once) | the same chunk again |
| 1.8-6 ms (Wii waits ~3 ms) | the next chunk |
| > 6 ms (Wii waits ~8.5 ms) | the previous chunk |

The Wii waits ~3 ms after a good packet it needed, polls at once after a bad
or missing one, and asks for the previous chunk if the Game Boy got ahead
(a late poll misread as "next").

**ROM access:** bank = chunk >> 10; for banks >= 1 the Game Boy writes
`[$3000] = bank >> 8` (MBC5), `[$2100] = bank & $FF`, `[$4000] = (bank >> 5)
& 3` (MBC1 upper bits; RAM bank on MBC3/5, harmless) and reads $4000-$7FFF.
RAM is never enabled, so saves can't be changed. MBC1 banks $20/$40/$60
(see v3 below).

Expected speed ~1.5-2 KB/s: 32 KB in ~20 s, 1 MB in ~10 min.

## Build

    make            # regenerates gba/source/gb_code.h, then gba/gba_mb.gba
    cd wii && make  # on NetBSD: dump

## Result v1 (2026-12-07): it works

PAC-MAN (cart type $01 = MBC1, 64 KB): 64 KB in 37.9 s (1.69 KB/s), header
and global checksums OK, `pacman.gb` written. 4096 chunks, 4606 good packets
(510 repeats: Game Boy resends the Wii didn't need), 31107 polls, 0 steps
back. ~9.3 ms per chunk: 3.7 ms reply + ~3 ms pause + ~2.5 ms of polls while
the Game Boy prepares the next packet.

## v2: 128-byte replies

- Replies are now 128 bytes (the SI maximum) = 32-byte packets: chunk (3
  bytes), **28 ROM bytes** (offset chunk * 28; the Game Boy switches bank
  mid-chunk when it crosses $8000), sum. 1.75x the data per reply.
- Packet prep uses four 256-byte tables (byte -> nibble block address),
  built at start-up in WRAM; the stack moved to WRAM ($E000) since 65 return
  addresses don't fit in HRAM.
- Shorter "next" pause: Game Boy threshold 1.5 ms, Wii waits ~2.5 ms. Back:
  threshold 5 ms, Wii ~7 ms; the Game Boy gives up waiting at 9.4 ms.
- Title fix: GBC carts with a manufacturer code ($13F-$142, e.g. `AAXE`)
  have an 11-character title; $143 is the CGB flag. Silver -> `pokemon_slv.gbc`.

Expected ~2.5-3 KB/s.

## Result v1: Pokemon Silver (2026-12-07)

MBC3 + RTC + RAM + battery (type $10), 2048 KB: hot insert survived; done in
1207 s (1.70 KB/s), header and global checksums OK. 150441 good packets of
1015378 polls, 4 steps back (late Wii polls read as "next", all recovered).

## Result v2: Pokemon Silver (2026-12-07)

2048 KB in 763 s (2.68 KB/s, v1: 1207 s), header and global checksums OK,
named `pokemon_slv.gbc`; `cmp` with the v1 dump: identical.

## v3: MBC1 banks $20/$40/$60

MBC1 (cart type $01-$03) can't map banks $20/$40/$60 at $4000: their low 5
bits are 0, which MBC1 turns into 1. In MBC1 mode 1 ($6000 = 1) the upper
two bank bits also apply to $0000-$3FFF, so v3 reads those banks there
(window base returned by `SEL`). It sets the low register to 0 (= 1), so a
chunk running past $3FFF continues at $4000 with bank $21/$41/$61. Every
other bank switches MBC1 back to mode 0. $6000 is only written on MBC1
carts. Only matters for MBC1 carts of 1 MB or 2 MB; Wii side unchanged.

## Cart results (v3, 2026-12-07, GBA SP)

| Cart | Mapper / size | Result |
|---|---|---|
| Tetris | ROM only ($00), 32 KB | OK, 11.9 s |
| Pac-Man | MBC1, 64 KB | OK, identical to v1 dump |
| Pokemon Silver | MBC3+RTC+battery, 2 MB | OK (v1 and v2, identical) |
| Pokemon Red | MBC3+battery, 1 MB | OK |
| Donkey Kong Land 2 | MBC1+RAM+battery ($03), 512 KB | OK |
| Game & Watch Gallery 2 | MBC5+RAM+battery ($1B), 1 MB | OK |
| Super Mario Land 2 | MBC1+battery, 512 KB | console reboots on insertion, 5 of 5 |
| Wario Land | MBC1+battery, 512 KB | console reboots on insertion, 3 of 3 |
| GB Camera | MAC-GBD, 1 MB | console reboots on insertion, 10 of 10 |
| Kirby Tilt 'n' Tumble | MBC7 + sensor + EEPROM ($22), 1 MB | OK, 378 s |

Reboot-on-insert depends on the cart, not on having a battery (Red, Silver
and DKL2 have one and work). Likely the cart's reset/power-detect circuit on
pin 30, as on the camera (unconfirmed for these two).

## Why some carts reset the console (research, 2026-12-07)

Cart pin 30 is the console's /RESET line. On battery-save carts, a
supervisor chip (U4) protects the save RAM, and per the MouseBiteLabs
[Battery Management Considerations](https://github.com/MouseBiteLabs/Game-Boy-Cartridges/wiki/Battery-Management-Considerations)
wiki: "the open collector output of the MM chip, pin 2, is connected to the
/RESET cart edge pin (pin 30)", and "/RESET output and CS output pins will
be pulled to GND whenever voltage on the VCC pin is below ~4.2V". It exists
to stop the CPU while the power switch is turned off, so the save isn't
corrupted. A cart out of a console has VCC = 0, so (likely) that output is
already low, kept alive by the cart's battery, when pin 30 touches: the
console's reset is pulled low and it reboots. Same idea as the GB Camera's
discrete power-detect circuit on pin 30 (Q1/C15, see webcam/gbc_mbresp).

gbhwdb boards (one entry each; your carts may differ):

| Cart | Here | Board | U4 supervisor |
|---|---|---|---|
| Super Mario Land 2 (DMG-MQE-0) | resets | DMG-DECN-02, MBC1B | Mitsumi MM1026A |
| Wario Land (DMG-WJA-0) | resets | DMG-DECN-02, MBC1B | not recorded |
| GB Camera | resets | MAC-GBD | discrete Q1/C15 on pin 30 |
| Donkey Kong Land 2 (DMG-ADDE-0) | works | DMG-DECN-20, MBC1B1 | ROHM BA6735 |
| Pokemon Red (DMG-APAE-0) | works | DMG-KFDN-10, MBC3A | ROHM BA6735 |

Pattern (not proven): the older MM1026 carts reset the console, the later
ROHM BA6735 ones don't. The wiki treats MM1134/BA6735 as a different pinout
(jumper SJ3 on its MBC1 board). Only opening the carts would show which
chip each of yours has. Nothing in software can avoid it: the reset happens
at the moment of contact, before any code could react.

## v4: save dumps

After the cart is in, the screen turns **yellow**: press **A** for a ROM
dump (green) or **B** for a save dump (magenta), then run `./dump` on the
Wii; it tells which kind arrives. About 3 s after the Wii stops asking, the
Game Boy goes back to yellow, so you can dump the other one without
re-inserting the cart.

| Cart type | Save | Read as |
|---|---|---|
| MBC1 $02/$03 | RAM per $0149 (2-32 KB) | mode 1, bank in $4000, $A000-$BFFF |
| MBC2 $05/$06 | 512 x 4 bits | $A000-$A1FF, upper nibble set ($F0) |
| MBC3 $10/$12/$13 (+$0F clock only) | RAM per $0149 | banks via $4000; clock regs $08-$0C latched |
| MBC5 $1A/$1B/$1D/$1E, Camera $FC | RAM per $0149 (up to 128 KB) | banks via $4000 |
| MBC7 $22 | 93LC56/66 EEPROM | READ commands through $A080 (bit 7 CS, 6 CLK, 1 DI, 0 DO), 256 words, high byte first; 256 bytes if the halves match |

Output `<title>.sav`. MBC3 clock carts get the 48-byte footer emulators read
(5 current + 5 latched registers as 32-bit LE, 64-bit UNIX time). RAM is
enabled only while each 28-byte chunk is copied; the dumper never writes to
the save (only reads and the EEPROM READ command). No checksum: dump twice
and `cmp`. Least certain: MBC7 (EEPROM bit layout and byte order are from
memory) and MBC2.

## v5: line capture (does the SI poll look like joybus?)

The NetBSD si driver polls every port once per frame with `$40 03 00`
through SICxOUTBUF/SIPOLL (`si.c` attach and `si_enable_polling`), a
separate engine from the SICOMCSR transfers we use. Question: on the wire,
is the poll the same signal as our transfers?

On the yellow screen press **SELECT**: the screen turns **cyan** and the Game
Boy records 172 ms of its SI line (4096 x 8 samples, 3.81 us apart, with an
11.4 us unsampled gap every 8 samples), then serves the recording. `./dump`
writes `capture.bin` and prints every burst: start time, gap since the
previous one, and the samples (0 = line low).

- Run 1, polls only: press SELECT, then `./dump`.
- Run 2, comparison: `./dump -p` first. It sends `$40 03 00` through
  SICOMCSR every 2 ms for 20 s; press SELECT during that time.

Joybus bits are 4 us with a forced low (1 us for a 1, 3 us for a 0), so
each sample roughly reads one bit. `$40 03 00` + stop looks like
`0100000000000011000000001`, cut up by the `|` gaps.

## Real Game Boy Color: `gbc_dumper.gbc`

`make` also writes `gbc_dumper.gbc`, the same Game Boy code as a ROM for
the EverDrive on a real GBC: it clears the screen the menu left, copies the
code to WRAM $C000 and starts on the **yellow** screen. Link test with no
hot-swap: press **A** (green) and run `./dump`; it dumps the cart it runs
from (this ROM: title "GBCDUMPER", 32 KB) and both checksums must be OK.

**Result (2026-12-08):** `gbc_dumper.gbc` on a **real GBC** dumps correctly
over GBC -> MGB-008 -> link adapter -> DOL-011 -> Wii. (A first try on the
same chain gave nothing; a loose connection.) The GBA SP also dumps through
that chain. The MGB-010 does not work with the adapter.

## Results after v5 (2026-12-08)

- Real GBC: `gbc_dumper.gbc` dumps itself correctly (both checksums OK)
  over the MGB-008 chain. The GBA SP also dumps through that chain.
- Save dump: Pokemon Red (MBC3+RAM+battery, 32 KB) - the game's own save
  checksum is correct and the save loads in VisualBoyAdvance (CONTINUE,
  same as on the cart). VBA 1.8 (SDL) reads battery saves from `~/.vba/`,
  not the ROM's folder.
- Real GBC hot-swap: Pac-Man (MBC1, 64 KB) swapped in on the yellow
  screen dumps correctly and runs in VisualBoyAdvance.
- Super Mario Land 2 and Wario Land reset a real GBC on insertion too;
  the GB Camera does not.
- Defaults changed: `/dev/gcport0`, opened read-only (no root needed).
- Tested on the GBA SP (2026-12-07): Tetris 11.9 s, Pokemon Silver 763 s
  (two dumps identical), Kirby Tilt 'n' Tumble 378 s.
