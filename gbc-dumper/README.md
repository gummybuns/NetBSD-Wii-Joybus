# gbc-dumper

Dumps a Game Boy / Game Boy Color cartridge, or its save, to a file on the
Wii over joybus, in one of two ways:

- **GBA or GBA SP:** the Wii multiboots it over the DOL-011 cable alone,
  and it switches itself to GBC mode.
- **Game Boy Color:** it runs the dumper from a flash cart, connected
  through the MGB-008 link cable, a third-party
  [GameCube-GBA link cable adapter](https://lectronz.com/products/gamecube-game-boy-advance-link-cable-adapter), and the DOL-011.

Like [gba-dump-gb](https://github.com/NovaSquirrel/gba-dump-gb), but that
one needs a USB link-port adapter on the receiving end; here the Wii is the
receiver. `man ./wii/dump.1` has the same instructions as a man page.

## Build

    make            # gba/gba_mb.gba (GBA multiboot) and gbc_dumper.gbc (real GBC)
    cd wii && make  # on NetBSD: dump (and its man page)

The multiboot loader is the repo's `multiboot_helloworld/wii` tool.

## Dump with a GBA or GBA SP

1. GBA off, **no cart**, DOL-011 plugged straight into the GBA and into
   Wii port 1. (Another port: `/dev/gcport1`-`3` for ports 2-4, with `-d`
   on both `multiboot` and `dump`.)
2. On the Wii, in `multiboot_helloworld/wii`:
   `./multiboot -d /dev/gcport0 -g ../../gbc-dumper/gba/gba_mb.gba`
3. GBA menu ("GBC CART DUMPER"): press **A**. The screen turns **blue**.
4. Insert the cart. After about a second the screen turns **yellow**.
5. Choose what to dump (below), then run `./dump` in `gbc-dumper/wii`.

Some carts reset the console the moment they're inserted (Super Mario Land
2, Wario Land, the GB Camera); you'll see the GBC boot logo and the game
instead of yellow. They can't be dumped with a GBA. On a Game Boy Color,
Super Mario Land 2 and Wario Land reset it too; the GB Camera doesn't.

## Dump with a Game Boy Color

1. Connect GBC -> MGB-008 -> [GameCube-GBA link cable adapter](https://lectronz.com/products/gamecube-game-boy-advance-link-cable-adapter) -> DOL-011
   -> Wii port 1. (The MGB-010 cable does not work with the adapter.)
2. Start `gbc_dumper.gbc` from the flash cart (EverDrive). The screen turns
   **yellow**.
3. With the GBC still on, pull out the flash cart and insert the cart to
   dump. The screen stays yellow; the dumper keeps running from the GBC's
   own RAM.
4. Choose what to dump (below), then run `./dump` in `gbc-dumper/wii`.

Skipping step 3 dumps the flash cart itself (title "GBCDUMPER", 32 KB), a
quick link test.

## ROM or save

On the **yellow** screen:

| Press | Screen | Dumps | Written as |
|---|---|---|---|
| **A** | green | the ROM | `<title>.gb` / `<title>.gbc` |
| **B** | magenta | the save (battery RAM / EEPROM) | `<title>.sav` |

Then run `./dump` on the Wii; it says which kind is arriving, prints
progress once a second, and names the file from the cart title (`-o file`
to choose the name). About 3 s after `dump` finishes, the Game Boy goes
back to yellow, so you can dump the other one without re-inserting the cart.

- **ROM:** the size comes from the cart header; at the end `dump` checks
  the header and global checksums and prints OK or BAD.
- **Save:** saves have no checksum: dump twice and compare with `cmp`.
  MBC3 carts with a clock (Pokemon Gold/Silver/Crystal) get the 48-byte
  clock footer that VBA-M, BGB and mGBA read. The dumper only reads; it
  never writes to the save.

Speed is about 2.7 KB/s: 32 KB in ~12 s, 1 MB in ~6.5 min, 2 MB in ~13 min.

## Supported carts

| Cart type | ROM | Save |
|---|---|---|
| ROM only | yes | - |
| MBC1 (incl. banks $20/$40/$60) | yes | RAM |
| MBC2 | yes | 512 x 4 bits |
| MBC3 (with or without clock) | yes | RAM + clock |
| MBC5 | yes | RAM |
| MBC7 (Kirby Tilt 'n' Tumble) | yes | EEPROM |
| GB Camera | GBC only (resets a GBA); dump not yet checked | RAM (photos), not yet checked |

Save support for MBC2 and MBC7 is the least tested.

## Tested carts (ROM dumps)

GBA SP, 2026-12-07:

| Cart | Mapper / size | Result |
|---|---|---|
| Tetris | ROM only ($00), 32 KB | OK, 11.9 s |
| Pac-Man | MBC1, 64 KB | OK |
| Pokemon Silver | MBC3+RTC+battery, 2 MB | OK, 763 s; two dumps identical |
| Pokemon Red | MBC3+battery, 1 MB | OK |
| Donkey Kong Land 2 | MBC1+RAM+battery ($03), 512 KB | OK |
| Game & Watch Gallery 2 | MBC5+RAM+battery ($1B), 1 MB | OK |
| Kirby Tilt 'n' Tumble | MBC7 + sensor + EEPROM ($22), 1 MB | OK, 378 s |
| Super Mario Land 2 | MBC1+battery, 512 KB | console reboots on insertion (GBC too) |
| Wario Land | MBC1+battery, 512 KB | console reboots on insertion (GBC too) |
| GB Camera | MAC-GBD, 1 MB | GBA reboots on insertion; a GBC doesn't |

Real GBC, 2026-12-08: `gbc_dumper.gbc` dumps itself correctly (both
checksums OK) over the MGB-008 chain. The GBA SP also dumps through that
chain.

Save dump, 2026-12-08: Pokemon Red (MBC3+RAM+battery, 32 KB) - the game's
own save checksum is correct and the save loads in VisualBoyAdvance
(CONTINUE, same as on the cart).

Real GBC, 2026-12-08: Pac-Man (MBC1, 64 KB), hot-swapped in on the yellow
screen, dumps correctly and runs in VisualBoyAdvance.

## How it works

The Game Boy answers the Wii's joybus identify command with a 128-byte
reply that the Wii's SI hardware accepts, made from timed serial-port
writes (see `webcam/gbc_mbresp`). Each reply carries a 32-byte packet:
chunk number, 28 bytes of the cart, and a checksum. The Wii steers the
transfer by how long it pauses before its next command: no pause = send
the same chunk again, ~2.5 ms = the next chunk, ~7 ms = the previous one.

Development notes, test results and the research on why some carts reset
the console are in [HISTORY.md](HISTORY.md).
