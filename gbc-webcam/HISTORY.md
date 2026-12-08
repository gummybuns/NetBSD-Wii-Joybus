# gbc-webcam: development history

This project was developed as `webcam/gbc_mbresp` ("multiboot
responder"); paths below use the old name.

Notes from each iteration, in order, kept for reference: the multibooted
GBA responder (v1-v2), the camera on a GBA (v3-v4, blocked: the camera
resets the GBA when inserted), then the real Game Boy Color (v4 GBC-v8),
recording and live streaming. For using the webcam see README.md.

## v1: the responder, multibooted

The joybus responder from earlier EverDrive tests (build 18, not in this
repo), **multibooted** instead of booted from the EverDrive. After the
software switch the Game Boy runs at normal speed only, which is all the
responder needs.

Flow: the Wii multiboots the GBA over the DOL-011 (plugged straight into the
GBA, no MGB-008). On the GBA press A: it sets RCNT to normal serial mode
(so the GB serial unit owns the pins, not the joybus hardware) and switches
to GBC mode. Blue = waiting for a cart. Insert a **spare** GB cart: after
~1 s of steady contact the code copies itself to WRAM, the screen turns
**green**, and the Game Boy answers every identify it catches with a 6-bit
counter (same timing as build 18, delay 32 M).

Open question: the boot-ROM skip puts the GBC CPU in a test mode (STOP
never resumes there). Does SC-write timing still behave like after a real
boot?

### Run (v1)

1. GBA off, no cart. DOL-011 plugged straight into the GBA.
2. On the Wii, in `multiboot_helloworld/wii` (the repo's multiboot tool):
   `./multiboot -d /dev/gcport3 -g ../../webcam/gbc_mbresp/gba/gba_mb.gba`
3. GBA menu: press **A**. Blue screen.
4. Insert a **spare** GB cart (not the camera). Green after ~1 s.
5. On the Wii: v1 used a test receiver (`rx`, not in this repo) that
   printed valid %, values and steps (+1 = nothing lost); from v2 on the
   receiver is `wii/frame`.


## Result v1 (2026-12-07): multiboot works

`rx`: 5000 identifies in 1.50 s, **4554 valid (91.1%)**, steps +1 x4526,
+2 x27, every value correct. The software switch's test mode doesn't change
the SC-write timing. ~3,330 polls/s x 91% x 6 bits = **~18 kbit/s**, with
no EverDrive.

## v2: numbered packets, test frame

Each identify now asks for **36 reply bytes** = 72 groups = 9 data bytes:
chunk index (2 bytes), 6 frame bytes, an 8-bit sum. The Game Boy sends a
3584-byte test frame (byte o = `(o & $FF) ^ (o >> 8)`, the size of a GB
Camera picture) in 598 chunks, round and round. Groups go out per nibble:
16 ready-made 4-group blocks; before listening the Game Boy pushes the 18
block addresses for the next packet.

Wii side: `wii/frame` (`make` on NetBSD). It fills the frame by chunk
index, checks every byte against the test pattern, and prints once a
second: polls, good / bad packets, chunks so far, completed frames, byte
errors. `-s N` runs N seconds (default 10).

Run as v1, then `./frame` in `gbc_mbresp/wii`. Menu shows **v2**.

## Result v2 (2026-12-07): 36-byte replies work

10 s run: 16522 polls, 4134 good (25%), **0 byte errors**, 4 full frames,
2.1-2.8 s each, ~2.5 KB/s. Polls run ~1650/s; a good reply takes ~1.65 ms
(288 tokens), so ~600 good/s is the ceiling and we get ~410.

## v3: GB Camera

Camera settings from AntonioND's "Game Boy Camera Technical Information"
(v1.1.1): registers
selected with $10 at $4000; matrix = default contrast, set 1 (high light);
A001 = $E0 (N=1, 2D edge enhancement, gain 14 dB); A004 = $07 (edge 50%,
not inverted, Vref 3.5 V: not given by the doc, a guess); A005 = $80 (zero
point calibration, offset 0: guess); exposure starts at $1000 (the camera
ROM's initial value); capture with A000 = $03 (positive, as the ROM does).
RAM writes are never enabled ($0A is never written), so the saved photos
can't be changed; the image is read from RAM bank 0, $A100-$AEFF.

Each pass sends one capture (598 chunks + 1 info chunk: exposure, frame);
at the end of a pass the Game Boy reads the D-pad (up = exposure x1.25,
down = x0.75), copies the finished capture to WRAM, and starts the next.
Packet byte 0 = frame (6 bits) << 2 | chunk hi.

Wii: `./frame` runs until ^C, draws each picture in the terminal as text,
and writes the latest to `cam.pgm` (`-o` to change, `-q` no drawing,
`-s N` stop after N seconds).

## v3 blocker (2026-12-07): the camera resets the console when inserted

GBA SP: 10 of 10 camera insertions rebooted the console into the camera's
own ROM (at the GBA menu and after the switch). The spare cart goes green
first try. A partial schematic of the camera's main board shows
why the camera differs: its cart pin 30 (/RES, the console's reset line in
GB mode) goes to the MAC-GBD reset *and* to a power-detect circuit (Q1 base,
C15 to ground, R3/R4 to Q2) that switches the backup battery. On contact
that node pulls the reset line, most likely resetting the console. The
camera needs that pin (it's how it knows the console is on), so blocking it
isn't an option. To try: an original GBA (different reset circuit).

## v4: no insertion event (camera powered from power-on)

The GBC mode switch reads the cartridge-slot switch, which a GB cart's
base presses only at the very end of its travel (GBA carts have a notch
there); the edge contacts engage before that. So: camera pushed in to its
contacts but not home (switch up) at power-on -> the GBA boots in GBA mode
(multiboot works, as with an empty slot) and the camera powers up with the
console, no contact event later. Press A: the GBA copies everything into
IWRAM, blanks the screen and waits in the IWRAM stub for the switch to
read pressed for ~1 s (EWRAM stops working once it is pressed). Push the
camera home: the switch goes down (cart supply 3.3 V -> 5 V on an already
running cart), the stub switches to GBC mode, then blue -> green as v3.

**v4 result (2026-12-07): failed.** The slot switch is pressed before the
contacts engage: a partial insert at power-on boots in GBC mode with a
garbled logo, and a slow insert switches to GBC mode, then reboots into
the camera ROM when the contacts touch. The GBA route stops here.

## v4 (GBC): `gbc_webcam.gbc` for a real Game Boy Color

The GBC doesn't reboot when the camera goes in (a separate hot-swap test) and it
talks to the Wii over MGB-008 -> link adapter -> DOL-011 (gbc-dumper). So
`make` also writes `gbc_webcam.gbc` (EverDrive), the same v3 camera code:

1. The ROM parks the camera code in VRAM, copies a 92-byte loop to HRAM,
   and blinks **blue**.
2. Swap the EverDrive for the camera (still blinking), press **A**.
3. The loop copies the code to WRAM and runs it: **green**, camera
   capturing, replies to the Wii. D-pad up/down = exposure.
4. Wii: `./frame` (wii/), draws pictures as text, writes `cam.pgm`.

The camera doc: reading RAM and registers is always enabled, and register
writes are always enabled; $0A (RAM write enable) is never written.

### v4 result (2026-12-08) and v5

First GBC run: swap OK, green, ~1.5 s per frame, 596/599 chunks, D-pad
exposure works ($1000 down to $0039), but **every picture all white**.
Likely cause: A004 = $07 puts Vref at 3.5 V, above the default-contrast
matrix thresholds (~$89-$CF = about 2.6-3.5 V), so every pixel reads as
brightest. v5: Vref starts at 2.0 V (A004 = $04) and **D-pad left/right**
steps it 0-3.5 V (one step per frame); the info chunk carries A004 and
`frame` prints Vref plus a white/light/dark/black pixel count per frame.

### v5 result (2026-12-08): first picture

**The webcam works.** Real GBC + Game Boy Camera (hot-swapped) -> MGB-008
-> adapter -> DOL-011 -> Wii: a recognizable picture (a dog) in `frame`'s
ASCII view, a new frame every ~1.5 s. Settings: exposure $0D20, Vref 2.0 V.
Low contrast: white 2264, light 11551, dark 521, black 0 pixels.

### v5 result: first saved picture (a dog) - low contrast, dithered.

### v6: preview on the GBC screen

After the swap and A the GBC starts in **preview**: it captures over and
over and shows each picture on its own screen (16x14 tiles centred, grey
palette, **blue border**), ~6 pictures/s; the D-pad (up/down exposure,
left/right Vref) takes effect at once. **SELECT** switches to **streaming**
to the Wii (**green border**); the GBC screen still updates once per frame
sent. Hold **SELECT** (up to ~1.5 s, until the border turns blue) to go
back to preview. The picture goes to VRAM by GDMA, 4 x 896 bytes, one part
per vblank.

### v6 result (2026-12-08)

Preview works; the second saved picture is clear, using all 4 shades
(white 2446, light 5914, dark 2343, black 3633 of 14336). Streaming is
laggy: ~1.5 s per frame (36-byte replies, 6 data bytes each, 599 per
frame, 23% good polls, ~2.4 KB/s).

### v7: 128-byte replies

Packets are now 32 bytes (the dumper's reply size): frame, chunk, 29 data
bytes, sum. 124 picture chunks + 1 info chunk per frame (was 599), so the
per-reply overhead is paid ~5x less often. 64 nibble blocks are pushed per
reply, so the stack moved to WRAM ($E000) and the packet to $DE80.
`frame` asks for 128 reply bytes. Goal: well under 1 s per frame.

### v8: D-pad press/repeat

v7 feedback: the D-pad was too sensitive (it was read once per capture,
~6x/s in preview, so a tap counted several times). Now a new press is one
step; held, it repeats after 2 more reads, then every 2nd read (preview:
~0.5 s delay, ~3 steps/s).

### Recording (frame -r)

`./frame -r DIR` also saves every finished frame as `DIR/frame_NNNNN.pgm`
plus `DIR/frames.ffconcat` (each frame with how long it was shown). ^C
stops and prints the command for a video at real speed:

    ffmpeg -f concat -i DIR/frames.ffconcat -fps_mode vfr \
        -vf scale=512:448:flags=neighbor -pix_fmt yuv420p out.mp4

(Checked with ffmpeg 6.1 on a fake 3-frame recording: frames at 0, 1.12,
2.16 s, 3.0 s long. Older ffmpeg: `-vsync vfr` instead of `-fps_mode vfr`.)
Copy the whole DIR to a computer with ffmpeg; `scale` enlarges 4x with
sharp pixels.

### Live to a Linux PC (frame -y)

`./frame -y FILE` streams each finished frame as YUV4MPEG (128x112 grey);
`-y -` = stdout (status lines then go to stderr, no terminal picture).

PC, once: `sudo apt install v4l2loopback-dkms` and
`sudo modprobe v4l2loopback video_nr=10 card_label="Game Boy Camera" exclusive_caps=1`

PC, each time (start first):

    nc -l 5000 | ffmpeg -use_wallclock_as_timestamps 1 -f yuv4mpegpipe -i - \
        -vf "fps=15,scale=512:448:flags=neighbor" -pix_fmt yuv420p -f v4l2 /dev/video10

Wii: `./frame -y - | nc PC-ADDRESS 5000`

Then pick "Game Boy Camera" in any app (or `ffplay /dev/video10`).
`fps=15` repeats each picture until the next, so apps get a steady rate.
Checked on the dev PC (2026-12-08) with a fake sender (4 frames, 1.1 s
apart): nc delivered all 57407 bytes; ffmpeg made a steady 15 fps video
with the frames at the right times (to a file; v4l2loopback not loaded).

**Result (2026-12-08): live stream to the Linux PC works.** Wii
`./frame -y - | nc PC 5000`, ~1.1 s per frame, 123/125 chunks; viewed on
the PC with `nc -l 5000 | ffplay -fflags nobuffer -f yuv4mpegpipe -vf
scale=512:448:flags=neighbor -i -`. (The Wii's NPF firewall gave "Network
is unreachable" for the outgoing connection; it was disabled for the
test, so it needs an outgoing rule for TCP to the PC's port.)

**Firewall (2026-12-08):** works with NPF on, using one rule in the Wii's
`group default`:
`pass stateful out on $wired_if proto tcp from $wii_addr to $stream_pc port 5000`
with `$stream_pc` set to the Linux PC's address.
