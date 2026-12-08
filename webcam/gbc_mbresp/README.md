# Game Boy Camera webcam (gbc_mbresp)

Streams pictures from a Game Boy Camera in a real Game Boy Color to the
Wii over joybus, about one picture (128 x 112, 4 greys) per second. On the
Wii, `frame` shows them in the terminal, saves them, records them for a
video, or streams them to a Linux PC as a live feed or virtual webcam.

Hardware: a flash cart, the MGB-008 link cable, a third-party
GameCube-GBA link cable adapter, and the DOL-011 cable (details below).
The camera ROM and its saved photos are never written to. `man ./wii/frame.1` has the same
instructions as a man page.

## What you need

- Game Boy Color with a flash cart (EverDrive) and the Game Boy Camera.
- GBC -> MGB-008 link cable -> [GameCube-GBA link cable adapter](https://lectronz.com/products/gamecube-game-boy-advance-link-cable-adapter) -> DOL-011
  -> Wii port 1 (another port: `frame -d /dev/gcport1`-`3`). (The MGB-010 cable does not work with the adapter.)
- A GBA or GBA SP can't be used: inserting the camera resets it.

## Build

    make            # gbc_webcam.gbc (copy it to the flash cart)
    cd wii && make  # on NetBSD: frame (and its man page)

## Start the camera

1. Start `gbc_webcam.gbc` from the flash cart. The screen **blinks blue**.
2. Take out the flash cart and insert the Game Boy Camera. It keeps
   blinking blue.
3. Press **A**. The camera picture appears on the GBC with a **blue
   border**: this is the preview (about 6 pictures/s, nothing sent).
4. Frame the shot and adjust with the D-pad.
5. Press **SELECT**. The border turns **green**: it's streaming to the Wii,
   and the GBC screen updates once per picture sent.

| Control | Effect |
|---|---|
| up / down | exposure longer / shorter (brighter / darker) |
| left / right | Vref lower / higher (how the shades are split) |
| SELECT (preview) | start streaming |
| SELECT held (streaming) | back to preview, once the border turns blue |

A tap is one step; holding a direction repeats.

## Use it on the Wii

**Watch in the terminal:** `./frame`. Each picture is drawn as text, the
latest is written to `cam.pgm`, and a status line shows chunks received,
seconds per picture, exposure, Vref and the shade counts. Options: `-o
file` (instead of `cam.pgm`), `-q` (no drawing), `-s N` (stop after N
seconds), `-d device` (default `/dev/gcport0`).

**Record a video:** `./frame -r rec1`, stop with ^C. Copy `rec1` to a
computer with ffmpeg and run:

    ffmpeg -f concat -i rec1/frames.ffconcat -fps_mode vfr \
        -vf scale=512:448:flags=neighbor -pix_fmt yuv420p out.mp4

The video plays at the real speed, enlarged 4x with sharp pixels (older
ffmpeg: `-vsync vfr` instead of `-fps_mode vfr`).

**Live on a Linux PC:** start the PC side first. To watch in a window:

    nc -l 5000 | ffplay -fflags nobuffer -f yuv4mpegpipe \
        -vf scale=512:448:flags=neighbor -i -

or as a webcam other programs can pick ("Game Boy Camera"):

    sudo modprobe v4l2loopback video_nr=10 card_label="Game Boy Camera" exclusive_caps=1
    nc -l 5000 | ffmpeg -use_wallclock_as_timestamps 1 -f yuv4mpegpipe -i - \
        -vf "fps=15,scale=512:448:flags=neighbor" -pix_fmt yuv420p -f v4l2 /dev/video10

Then on the Wii: `./frame -y - | nc PC-ADDRESS 5000`. The PC's `nc -l`
accepts one connection, so restart it before reconnecting.

If NPF is enabled on the Wii, allow the outgoing connection (otherwise
`nc` says "Network is unreachable"), e.g. in `/etc/npf.conf`:

    $stream_pc = PC-ADDRESS
    pass stateful out on $wired_if proto tcp from $wii_addr to $stream_pc port 5000

## How it works

- **Surviving the cart swap:** a Game Boy Color, unlike a GBA or GB
  Pocket, keeps running when a cart is pulled and another inserted. The
  ROM parks the camera code in VRAM and waits in a small loop in HRAM
  (inside the CPU) while the flash cart is swapped for the camera; on A it
  copies the code to WRAM and runs it from there.
- **Camera:** registers and photo RAM are reached through the camera's
  mapper (RAM bank $10). Each capture is read from RAM bank 0 and shown on
  the GBC screen. RAM writes are never enabled.
- **The link:** the Game Boy has no joybus hardware. It answers the Wii's
  joybus identify command with a 128-byte reply that the Wii's SI hardware
  accepts, built from precisely timed writes to its serial port: each data
  bit is a group of 4 serial "tokens". The Game Boy watches its serial
  input to catch the start of each command and replies in step with it.
- **Packets:** each reply carries 32 bytes: frame number, chunk number,
  29 bytes of picture and a checksum. A picture is 124 chunks plus one info
  chunk (exposure, Vref). The Game Boy sends each picture once, then the
  next; `frame` assembles them by chunk number and keeps the previous
  picture's data for any chunk it missed.
- **Speed:** about 5 KB/s on the wire, ~1.1 s per 3584-byte picture.

The same link carries the cartridge dumper (`gbc-dumper`). Development
notes, including the GBA multiboot attempt (the `gba/` code, blocked
because the camera resets a GBA) and every test result, are in
[HISTORY.md](HISTORY.md).
