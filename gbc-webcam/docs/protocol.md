# How the Game Boy talks joybus

The Game Boy has no joybus hardware. It fakes joybus replies with its
ordinary serial port (link port), using carefully timed writes to the
serial control register SC. This page explains the trick and the
protocol built on top of it.

## 1. How the Wii reads a bit

The Wii only measures how long the line stays **high**.

```
        ┌──────────┐                    ┌────┐
   ─────┘          └──── ...       ─────┘    └──── ...
    low    high                     low   high
          ≥ 1.9 µs  →  "1"               ≤ 1.4 µs  →  "0"

   Whole bit (low + high) longer than ~6 µs  →  the Wii aborts the reply.
```

## 2. The Game Boy serial port, normal use

With SB = `$55` (`01010101`), every shift moves SO to the next bit, so the
line flips on every shift. Shifts come on a fixed 4 M-cycle grid (3.8 µs).

```
   shift:   |       |       |       |       |
            ┌───────┐       ┌───────┐
   SO:   ───┘       └───────┘       └───────
              3.8 µs  3.8 µs
            └─── one bit = 7.6 µs ───┘   →  too long, the Wii aborts.  ✗
```

## 3. The SC trick

Writing SC in the first half of a bit period restarts the serial bit
timer: the next shift comes only 2 M-cycles (1.9 µs) later instead of 4.

```
   shift:   |       |   |       |   |
                        ▲           ▲
                    SC write    SC write  →  extra early shifts
```

So the CPU decides where the short half goes:

```
   token "1":   L 1.9  H 3.8            token "0":   L 3.8  H 1.9
                  ┌───────┐                              ┌───┐
             ─────┘       └──                    ────────┘   └──
             └── 5.7 µs ──┘                      └── 5.7 µs ──┘
             high 3.8 → always "1"  ✓            high 1.9 → usually "0"
                                                 (right at the Wii's
                                                  threshold, so a 0
                                                  sometimes reads as 1,
                                                  but never twice in a row)
```

## 4. One data bit = a group of four tokens: `1 d d 1`

The outer 1s are fixed: the timing scheme needs them (start of the
transfer and SB reload). The middle two are the same data bit sent twice.

```
   data 0 →  1 0 0 1   (Wii nibble 9)
   data 1 →  1 1 1 1   (Wii nibble F)
```

A 0 → 1 error only ever hits one of the two copies:

```
   1 0 0 1   ok        →  0 AND 0 = 0
   1 1 0 1   flipped   →  1 AND 0 = 0   ✓ still 0
   1 0 1 1   flipped   →  0 AND 1 = 0   ✓ still 0
```

On the Wii (`wii/frame.c`, `decode()`): each reply byte holds two
nibbles. A nibble without both outer bits set is malformed. A data bit is
1 only when the nibble is `F`, which is the same as ANDing the two copies.

## 5. A full exchange

```
   Wii:   ──[ command ]──────────────────────────────────────▶
   GB:      watches SI, sees the command start,
            waits a fixed delay (~30 M-cycles), then replies:

   GB:                   ──[ 128-byte reply ]──────────────────▶
                            = 1024 tokens
                            = 256 groups  →  256 data bits
                            = one 32-byte packet:
                              [frame][chunk][ 29 bytes ][sum]
```

- The picture is 128×112 at 2 bits per pixel = 3584 bytes, sent as
  chunks 0–123. Chunk 124 carries info (exposure, frame number, A004).
- `sum` is the 8-bit sum of the first 31 bytes. Packets with a bad sum
  or a malformed nibble are dropped.
- The Game Boy sends each capture as one pass over the chunks, then
  captures the next. Missed chunks keep the previous picture's data.
- The Game Boy can't answer every poll (it is busy preparing the next
  reply), so only part of the Wii's polls get a valid reply. A frame
  takes about 1.1 s.

## The idea in one line

The Wii judges each bit only by how long the line stays high. A well-timed
SC write lets the Game Boy put a short (1.9 µs) or long (3.8 µs) high
wherever it wants: short = 0, long = 1. Each data bit goes out twice and
the Wii ANDs the copies, so the occasional misread 0 never gets through.
