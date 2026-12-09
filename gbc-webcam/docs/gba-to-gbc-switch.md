# Running our own code after the GBA's switch to GBC mode

A GBA can switch itself into GBC mode from software, and our own Game Boy
code can keep control afterwards. This page collects what we learned
doing it, from a multibooted GBA with no cartridge in the slot.

Sources: AntonioND's
[gba-switch-to-gbc](https://github.com/AntonioND/gba-switch-to-gbc) (the
switch sequence), the gbdev wiki page
[Gameboy and Gameboy Color special modes and features](https://gbdev.gg8.se/wiki/articles/Gameboy_and_Gameboy_Color_special_modes_and_features)
(boot ROM skip, memory mapping), and
[NovaSquirrel's gba-dump-gb](https://github.com/NovaSquirrel/gba-dump-gb)
(prior art). Everything else was measured on hardware.

## The switch

Bit 3 of `DISPCNT` (0x04000000) selects CGB mode, but only code running in
the BIOS can set it. So the BIOS copy routine does the write, then the ARM
halts and the Game Boy CPU core starts:

```asm
@ r0 = address of a halfword holding 0x0408 (mode 0, CGB bit, BG2 on)
ldr   r1, =0x04000000   @ dst = DISPCNT
movs  r2, #1            @ copy 1 halfword
swi   0x0B              @ CpuSet: the BIOS writes DISPCNT
swi   0x02              @ Halt: ARM stops, the Game Boy core takes over
```

Code: `gba/source/switch_stub.s` and `switch_to_gbc()` in
`gba/source/main.c`.

- The stub must run from IWRAM above the first 16 KB (we use
  0x03006000), because the first 16 KB becomes GBC VRAM.
- Before switching, reset the GBA I/O registers (AntonioND's
  `prepare_registers()`). BG2 is set up as an offset bitmap layer because
  the GBA's video hardware draws the 160×144 GB screen on the 240×160
  LCD.
- **The switch is one-way.** The ARM never woke up again: not on joybus,
  VBlank or timer interrupts. Only a power cycle returns to GBA mode.

## Getting our code to run

### GBC VRAM is the first 16 KB of IWRAM

Write the Game Boy code into IWRAM before switching. The layout is
interleaved: each 32-bit IWRAM word holds the same offset of four VRAM
areas.

```
IWRAM word at 0x03000000 + 4*k:
   byte 0 = VRAM bank 0, $8000 + k
   byte 1 = VRAM bank 0, $9000 + k
   byte 2 = VRAM bank 1, $8000 + k
   byte 3 = VRAM bank 1, $9000 + k        (k = 0 .. $FFF)
```

In code: `GBC_8000(k)` is `0x03000000 + 4*k` and `GBC_9000(k)` is one
byte higher.

### Skip the boot ROM

Set bit 3 of the undocumented register 0x04000800 before switching
(`REG_IMC |= 0x0008`). The GB CPU then starts at $0000 instead of running
the boot ROM. With no cart, ROM reads as $00 (`NOP`), so the CPU slides
through ROM into VRAM at $8000, where our code waits. The bits 1–3 of
this register are believed to drive the GBC CPU's test pins, which
matters below.

## What is missing until a cart is inserted

With no cartridge in the slot, after the switch:

- **The joypad reads 0**, which means every button held (the joypad is
  active-low). A "wait for A released" loop never finishes.
- **WRAM reads 0.** Code or data can't live there yet.
- **The cartridge bus reads 0.**
- **The link port seems dead:** a GB-mode partner never completed a
  transfer with it. Once a cart was inserted, it worked. We never isolated
  this cleanly, but NovaSquirrel's dumper also inserts the cart after
  switching before using the port.

Inserting any Game Boy cart (it presses the slot switch) brings all of
them to life. Our code uses the joypad coming alive as its cart detect.

## Surviving the cart insertion

- **Wait in HRAM** ($FF80–$FFFE, 127 bytes). Code running in WRAM during
  insertion crashed (white screen). VRAM is readable only while the LCD is
  off or not drawing; with the LCD on, a spin loop in VRAM read $FF
  (`rst $38`) and crashed.
- **Wait for the cart to settle.** Contacts bounce for a while after the
  joypad comes alive. Wait until the joypad state is steady for about a
  second before timing-sensitive code, and debounce single joypad reads.
- **Then move in:** turn the LCD off, copy the payload from VRAM to WRAM
  ($C000), and jump to it. WRAM works normally once the cart is in,
  including banks 1–7.
- A button held in the GBA menu can carry over into the GB code's first
  button wait.
- On the GBA side, before switching, WAITCNT (0x04000204) bit 15 shows
  whether the slot switch is pressed. Once a GB cart is in, the GBA's
  EWRAM is unusable.
- Some carts reset the console when hot-inserted. The GB Camera resets a
  GBA, GBA SP and GB Pocket every time, but not a GBC. Carts with an
  MM1026 battery supervisor (Super Mario Land 2, Wario Land) reset even a
  GBC. The slot switch closes before the contacts touch, so insertion
  order can't avoid it.

## What doesn't work from the GB side

- **The GBA's joybus registers are invisible** to the GB CPU. Writing
  marker values to them and scanning the whole GB address space found
  nothing.
- **GBA DMA doesn't run** after the switch (VBlank and HBlank DMA both
  tried), so it can't bridge data either.
- **RCNT settings persist into GBC mode.** With RCNT left in JOY mode, the
  GBA's joybus hardware kept answering the Wii on its own after the
  switch, with the ARM halted. With RCNT in normal or GPIO mode it stopped
  answering. The GB link port uses the pins in normal mode, so set
  `RCNT = 0` and `SIOCNT = 0` before switching.
- **No double speed.** `STOP` never resumes after this switch, so the CPU
  can't change speed. We tried it from HRAM and WRAM, with the LCD on and
  off, with `P1 = $30`, `IE = 0` and with a settled cart. A plain `STOP`
  woken by a button press also never returned to our code. KEY0 reads
  `$F2` and ignores writes; KEY1 reads `$7E`, so the speed-switch register
  exists. The same steps work after a normal boot (from an EverDrive), so
  the boot-ROM-skip test mode is the likely cause.
