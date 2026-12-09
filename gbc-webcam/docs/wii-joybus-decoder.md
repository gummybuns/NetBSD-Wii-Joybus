# The Wii's joybus reply decoder, measured

What the Wii's serial interface (SI) accepts as a reply, measured from the
outside. All tests ran on NetBSD on the Wii, sending commands with the
`SI_SEND` ioctl on `/dev/gcportN`, through a DOL-011 cable. The replies
were made by a GBA bit-banging its link port pins (GPIO mode) with exact
timings, so every shape below was produced on purpose.

## Bits: only the high time counts

A joybus bit is a low period followed by a high period. The Wii decides
each reply bit from the **high time alone**:

| High time | Decoded as |
|---|---|
| ≤ ~1.4 µs | 0 |
| ≥ ~1.9 µs | 1 |
| in between | unreliable |

- The low time barely matters: anything from about 0.5 µs to 5 µs worked.
- A whole bit (low + high) longer than about **6 µs** breaks the reply. The
  limit sits between 5.7 µs (always fine) and 6.7 µs (always aborts).
- A real controller sends bits of about 4 µs; the Wii's own command bits
  measured about 4.8 µs.

## What an aborted reply looks like

When one bit is too long, the decoder gives up at that bit, and you get a
recognisable pattern instead of an error:

- Bytes already complete are kept.
- The partial byte is what was in the shift register: the **previous**
  byte shifted left by the number of good bits, with the good bits
  appended. The shift register is not cleared between bytes.
- Every byte after that is 0.

Example: the reply should be `AB CD EF`, and bit 12 is too long. Bits 8–11
(`1100`) arrive fine, so the second byte becomes `AB` shifted left by 4
plus `1100` = `BC`. Result: `AB BC 00`.

## When the reply can start

- With clean bit shapes, replies starting anywhere from 0 to 48 µs after
  the end of the command decoded correctly.
- With marginal bit shapes the window looked tighter: starting 12 µs or
  later corrupted the first bits in one sweep. Keep the delay short and
  constant.
- The Game Boy responder detects the start of the command on its serial
  input and replies after a fixed 28–36 M-cycles. Shorter delays
  (12–20 M) were too early and misaligned the reply.

## Pitfall: "no reply" looks like a reply

This one cost days. With the NetBSD driver, when nothing answers:

- the reply buffer is **not** cleared: its first byte is the **last byte
  of the previous real reply**, and the rest are 0;
- `status` in the returned payload is still 0 (ok).

So an empty port, an aborted command and a dead device all produce
plausible-looking replies like `08 00 00` or `18 00 00`. Before trusting
any result:

- run the same test with **nothing plugged in** and compare against that
  baseline;
- make replies carry something that can't be stale, for example a
  counter or a checksum (the webcam and dumper packets both do).

A related trap: a Game Boy that sends continuously, without waiting for
the Wii's command, collides with the command on the shared line. A
garbled command also leaves a stale reply, so "nothing decoded" can mean
"the device talked over the Wii", not "the device never reached the wire".
Send in short bursts, or reply only after hearing a command.

## Other observations

- The driver also polls every port in the background with `40 03 00`
  (25 bits, about 118 µs). A device listening on the line sees these
  between your own commands and should ignore them, for example by
  command length.
- A GBA sitting in its BIOS screen answers identify only intermittently
  (bursts of about 0.1 s every ~0.75 s).
- Throughput seen in practice: about 3,300–4,600 identify commands per
  second from user space.
