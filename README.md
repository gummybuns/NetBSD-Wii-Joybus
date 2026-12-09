# NetBSD Wii Joybus

Demos of using NetBSD to communicate with a gameboy

## Setup

TODO
But in the meantime

- You will need the custom kernel from [here](https://github.com/gummybuns/NetBSD-src/tree/wii-identify)
- You will need devkitpro installed on another machine to build the gba files
- You will need a wii set up with netbsd in the first place

## Multiboot

Implements the multiboot protocol from [FIX94](https://github.com/FIX94/gba-link-cable-rom-sender) and boots up a demo game. Use the `-g` to specify a different game file

https://github.com/user-attachments/assets/0b396abd-d4bc-44c5-9934-aab94953b360

## Echo

Send messages to/from the gameboy

https://github.com/user-attachments/assets/20626d87-c592-433a-9fab-a6adaeaa7d64

## AI Projects

All of the projects below here were written 100% by AI. I think it is worth having this disclaimer since the ones above (and the NetBSD Drivers) were written by me.

## gbc-dumper

Dumps ROM and SRAM data from a Gameboy / Gameboy Color Cartrdige onto the Wii.

### Tested carts

| Cart                   | Mapper / size                | Result                                        |
| ---------------------- | ---------------------------- | --------------------------------------------- |
| Tetris                 | ROM only, 32 KB              | ROM OK                                        |
| Pac-Man                | MBC1, 64 KB                  | ROM OK (GBA SP, and on a GBC by hot-swap)     |
| Pokemon Silver         | MBC3+RTC+battery, 2 MB       | ROM OK                                        |
| Pokemon Red            | MBC3+battery, 1 MB           | ROM OK; save loads in VisualBoyAdvance        |
| Donkey Kong Land 2     | MBC1+RAM+battery, 512 KB     | ROM OK                                        |
| Game & Watch Gallery 2 | MBC5+RAM+battery, 1 MB       | ROM OK                                        |
| Kirby Tilt 'n' Tumble  | MBC7 + sensor + EEPROM, 1 MB | ROM OK                                        |
| Super Mario Land 2     | MBC1+battery, 512 KB         | resets the console on insertion (GBA and GBC) |
| Wario Land             | MBC1+battery, 512 KB         | resets the console on insertion (GBA and GBC) |
| GB Camera              | MAC-GBD, 1 MB                | resets a GBA; a GBC keeps running             |

## gbc-webcam

Using a Gameboy Color you can stream frames to the Wii!

<img width="128" height="112" alt="dog" src="https://github.com/user-attachments/assets/69c22b09-94a7-49f3-88ea-596abf4b9575" />



https://github.com/user-attachments/assets/a2ed8391-4f64-4151-8f3d-99f1472886fe


