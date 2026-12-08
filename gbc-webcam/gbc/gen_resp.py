# gbc-webcam (formerly gbc_mbresp, "multiboot responder"): the build 18
# responder (gbc_everdrive), multibooted.
#
# gb_boot ($8000, LCD off): palette, copy the stub to HRAM, LCD on, jp $FF80.
# gb_stub (HRAM): blue; wait ~0.8 s of steady A-released (= cart in and
#   settled; without a cart the joypad reads "held"); LCD off in vblank;
#   copy the payload image $8200 -> WRAM $C000; jp $C000.
# gb_pay (WRAM): LCD on, green; then the responder: listen on SI, reply
#   to each identify with 6 groups "1 d d 1" carrying a 6-bit counter.
#   Normal speed, timing as gbc_everdrive build 18 (delay DELAY M).
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from asm import J, A16, assemble, emit

PAY_IMG, PAY_RUN = 0x8200, 0xC000
CNT = 0xD000                    # WRAM counter
DELAY = 32
BLUE, GREEN = 0x7C00, 0x03E0
SB, SC, DIV, LY, LCDC, BCPS, BCPD, P1 = 0x01, 0x02, 0x04, 0x44, 0x40, 0x68, 0x69, 0x00

def ldbc(v, c):
    return (None, [0x01, v & 0xFF, v >> 8], "ld bc, $%04X    ; %s" % (v, c))

def setcol(prefix):
    return [
        (prefix, [0xF0, LY], "ldh a, [LY]"),
        (None, [0xFE, 144], "cp 144"),
        (None, J(0x38, prefix), "jr c, ." + prefix),
        (None, [0x3E, 0x80], "ld a, $80"),
        (None, [0xE0, BCPS], "ldh [BCPS], a"),
        (None, [0x79], "ld a, c"),
        (None, [0xE0, BCPD], "ldh [BCPD], a"),
        (None, [0x78], "ld a, b"),
        (None, [0xE0, BCPD], "ldh [BCPD], a"),
    ]

def stub(paylen):
    return [ldbc(BLUE, "blue: waiting for the cart")] + setcol("s1") + [
        (None, [0x3E, 0x10], "ld a, $10        ; action buttons"),
        (None, [0xE0, P1], "ldh [P1], a"),
        ("rel", [0x01, 0x00, 0x00], "ld bc, 0         ; ~0.8 s steady"),
        ("r1", [0xF0, P1], "ldh a, [P1]"),
        (None, [0x1F], "rra              ; A -> C (1 = released)"),
        (None, J(0x30, "rel"), "jr nc, .rel"),
        (None, [0x0B], "dec bc"),
        (None, [0x78], "ld a, b"),
        (None, [0xB1], "or c"),
        (None, J(0x20, "r1"), "jr nz, .r1"),
        ("vb", [0xF0, LY], "ldh a, [LY]"),
        (None, [0xFE, 144], "cp 144"),
        (None, J(0x38, "vb"), "jr c, .vb"),
        (None, [0xAF], "xor a"),
        (None, [0xE0, LCDC], "ldh [LCDC], a    ; LCD off"),
        (None, [0x21, PAY_IMG & 0xFF, PAY_IMG >> 8], "ld hl, PAY_IMG"),
        (None, [0x11, PAY_RUN & 0xFF, PAY_RUN >> 8], "ld de, PAY_RUN"),
        (None, [0x01, paylen & 0xFF, paylen >> 8], "ld bc, LEN"),
        ("cp", [0x2A], "ld a, [hl+]"),
        (None, [0x12], "ld [de], a"),
        (None, [0x13], "inc de"),
        (None, [0x0B], "dec bc"),
        (None, [0x78], "ld a, b"),
        (None, [0xB1], "or c"),
        (None, J(0x20, "cp"), "jr nz, .cp"),
        (None, [0xC3, PAY_RUN & 0xFF, PAY_RUN >> 8], "jp PAY_RUN"),
    ]

# v2: packets. The Wii asks identify with 36 reply bytes = 72 groups = 72
# data bits = 9 bytes: index hi, index lo, 6 data bytes, sum (8-bit sum of
# the first 8). The Game Boy sends a 3584-byte test frame (byte o =
# (o & $FF) ^ (o >> 8)) in 598 numbered chunks, round and round.
# Groups are sent per nibble: 16 ready-made 4-group blocks (96 M each,
# ending in ret); before listening, the Game Boy pushes 18 block addresses
# (last nibble first) plus END.
BUF, PKT, IDX, FRM, EXP = 0xD000, 0xDE80, 0xDF10, 0xDF12, 0xDF13  # v7: PKT 32 bytes
# v7: 128-byte replies = 256 groups = 32 bytes: frame, chunk, 29 data, sum
ND, NIMG = 29, 124
NCHUNK = NIMG + 1  # 124 image chunks + 1 info chunk (exposure hi, lo, frame, A004)
INFO = BUF + NIMG * ND
# v3: GB Camera. Default-contrast matrix (gb_camera_doc v1.1.1, set 1 high light)
MTX = bytes.fromhex(
    "8992A28F9EC68A95AB91A1CF"
    "8D9ABA8B96AE8F9DC38C99B7"
    "8A94A890A0CC8993A5909FC9"
    "8E9CC08C98B48E9BBD8B97B1")
assert len(MTX) == 48
CAM01, CAM04, CAM05, EXP0 = 0xE0, 0x04, 0x80, 0x1000
LPAD, RCNT = 0xDF1A, 0xDF1B      # v8: D-pad last state, repeat count
MCOL = 0xDF18                   # v6: border colour (2 bytes)
A04 = 0xDF16                    # current A004 (v5: Vref adjustable, starts 2.0 V)

G1 = [0x72, 0, 0, 0, 0, 0x72, 0, 0, 0, 0, 0x72, 0, 0, 0xE2, 0x72]   # d = 1, 20 M
G0 = [0, 0, 0, 0, 0x72, 0, 0, 0, 0, 0x72, 0x72, 0, 0, 0xE2, 0x72]   # d = 0, 20 M

def nib_block(v):
    out = []
    for k in range(4):
        g = G1 if (v >> (3 - k)) & 1 else G0
        out += g + ([0, 0, 0, 0] if k < 3 else [0xC9])   # 4 M: nops or ret
    return out

def mapfill(v, img, lab):
    # 20x18 map at $9800: border = v, 16x14 picture at row 2, col 2:
    # tile numbers 0-223 if img else 0
    return [
        (lab, [0x21, 0x00, 0x98, 0x01, 0x40, 0x02], "hl = $9800, bc = 576"),
        (lab + "f", [0x3E, v, 0x22, 0x0B, 0x78, 0xB1], "fill border value"),
        (None, J(0x20, lab + "f"), ""),
        (None, [0x21, 0x42, 0x98, 0x1E, 0x00, 0x16, 14], "hl = $9842, e = 0, d = 14 rows"),
        (lab + "r", [0x0E, 16], "ld c, 16"),
        (lab + "c", [0x7B if img else 0xAF, 0x22, 0x1C, 0x0D], "picture tile / inc e"),
        (None, J(0x20, lab + "c"), ""),
        (None, [0x7D, 0xC6, 16, 0x6F, 0x30, 0x01, 0x24], "hl += 16"),
        (None, [0x15], "dec d"),
        (None, J(0x20, lab + "r"), ""),
    ]

def show_routine():
    out = []
    for k in range(4):
        src, dst = 0xD000 + k * 0x380, 0x8000 + k * 0x380
        a = "SH" if k == 0 else "sh%da" % k
        out += [
            (a, [0xF0, LY, 0xFE, 144], "SHOW: wait until not vblank" if k == 0 else "wait until not vblank"),
            (None, J(0x30, a), ""),
            ("sh%db" % k, [0xF0, LY, 0xFE, 144], "wait for vblank start"),
            (None, J(0x20, "sh%db" % k), ""),
            (None, [0x3E, src >> 8, 0xE0, 0x51, 0x3E, src & 0xFF, 0xE0, 0x52,
                    0x3E, dst >> 8, 0xE0, 0x53, 0x3E, dst & 0xFF, 0xE0, 0x54,
                    0x3E, 0x37, 0xE0, 0x55], "GDMA 896 bytes $%04X -> $%04X" % (src, dst)),
        ]
    return out + [
        (None, [0x3E, 0x88, 0xE0, BCPS], "palette 1 colour 0 = MCOL (border)"),
        (None, [0xFA, MCOL & 0xFF, MCOL >> 8, 0xE0, BCPD], ""),
        (None, [0xFA, (MCOL + 1) & 0xFF, MCOL >> 8, 0xE0, BCPD, 0xC9], "ret"),
    ]

payload = [(None, [0x31, 0x00, 0xE0], "ld sp, $E000      ; v7: 64 pushes per reply")] + mapfill(224, True, "m0") + [
    (None, [0x3E, 0x01, 0xE0, 0x4F], "VBK 1: attributes"),
] + mapfill(1, False, "m1") + [
    (None, [0xAF, 0xE0, 0x4F], "VBK 0"),
    (None, [0x3E, 0x91], "ld a, $91"),
    (None, [0xE0, LCDC], "ldh [LCDC], a    ; LCD on, tiles at $8000"),
    ldbc(GREEN, "green: responding"),
] + setcol("s2") + [
    (None, [0x3E, 0x80, 0xE0, BCPS], "palette 0: white, light, dark, black"),
] + [(None, [0x3E, v, 0xE0, BCPD], "") for v in (0xFF, 0x7F, 0xB5, 0x56, 0x4A, 0x29, 0x00, 0x00)] + [
    (None, [0x3E, 0x10], "ld a, $10        ; camera registers"),
    (None, [0xEA, 0x00, 0x40], "ld [$4000], a"),
    (None, A16(0x21, "MTX"), "ld hl, MTX"),
    (None, [0x11, 0x06, 0xA0], "ld de, $A006"),
    (None, [0x06, 48], "ld b, 48"),
    ("mx", [0x2A], "ld a, [hl+]"),
    (None, [0x12], "ld [de], a"),
    (None, [0x13], "inc de"),
    (None, [0x05], "dec b"),
    (None, J(0x20, "mx"), "jr nz, .mx"),
    (None, [0x3E, CAM01], "ld a, CAM01      ; N=1 VH=11 (2D enhance), gain 14 dB"),
    (None, [0xEA, 0x01, 0xA0], "ld [$A001], a"),
    (None, [0x3E, CAM04], "ld a, CAM04      ; edge 50%, no invert, Vref 2.0 V"),
    (None, [0xEA, A04 & 0xFF, A04 >> 8], "ld [A04], a"),
    (None, [0xEA, 0x04, 0xA0], "ld [$A004], a"),
    (None, [0x3E, CAM05], "ld a, CAM05      ; zero point calibration, offset 0"),
    (None, [0xEA, 0x05, 0xA0], "ld [$A005], a"),
    (None, [0x3E, EXP0 >> 8], "ld a, HIGH(EXP0)"),
    (None, [0xEA, EXP & 0xFF, EXP >> 8], "ld [EXP], a"),
    (None, [0x3E, EXP0 & 0xFF], "ld a, LOW(EXP0)"),
    (None, [0xEA, (EXP + 1) & 0xFF, (EXP + 1) >> 8], "ld [EXP+1], a"),
    (None, [0xAF], "xor a"),
    (None, [0xEA, FRM & 0xFF, FRM >> 8], "ld [FRM], a"),
    (None, [0xEA, IDX & 0xFF, IDX >> 8], "ld [IDX], a"),
    (None, [0xEA, (IDX + 1) & 0xFF, (IDX + 1) >> 8], "ld [IDX+1], a"),
    (None, A16(0xCD, "W"), "call WRAP        ; first frame (+ start capture)"),
    # PV: preview on the GBC screen until SELECT, then stream
    ("PV", [0x3E, BLUE & 0xFF, 0xEA, MCOL & 0xFF, MCOL >> 8, 0x3E, BLUE >> 8,
            0xEA, (MCOL + 1) & 0xFF, MCOL >> 8], "MCOL = BLUE"),
    (None, A16(0xCD, "W"), "call WRAP"),
    (None, A16(0xCD, "SH"), "call SHOW"),
    (None, [0x3E, 0x10, 0xE0, P1, 0xF0, P1, 0xF0, P1, 0xCB, 0x57], "SELECT?"),
    (None, J(0x20, "PV"), "jr nz, PV"),
    ("pvr", [0xF0, P1, 0xCB, 0x57], "wait for release"),
    (None, J(0x28, "pvr"), "jr z, pvr"),
    (None, [0xAF, 0xEA, IDX & 0xFF, IDX >> 8, 0xEA, (IDX + 1) & 0xFF, IDX >> 8], "IDX = 0"),
    (None, [0x3E, GREEN & 0xFF, 0xEA, MCOL & 0xFF, MCOL >> 8, 0x3E, GREEN >> 8,
            0xEA, (MCOL + 1) & 0xFF, MCOL >> 8], "MCOL = GREEN"),
    # Q: build the packet for chunk IDX
    ("Q", [0xFA, FRM & 0xFF, FRM >> 8], "ld a, [FRM]"),
    (None, [0xEA, PKT & 0xFF, PKT >> 8], "ld [PKT], a       ; frame"),
    (None, [0xFA, IDX & 0xFF, IDX >> 8], "ld a, [IDX]"),
    (None, [0xEA, (PKT + 1) & 0xFF, PKT >> 8], "ld [PKT+1], a     ; chunk"),
    (None, [0x26, 0x00, 0x6F, 0x54, 0x5D], "hl = de = idx"),
    (None, [0x29, 0x29, 0x44, 0x4D], "hl = 4x, bc = 4x"),
    (None, [0x29, 0x09, 0x29, 0x09, 0x19], "hl = 8x+4x = 12x, 24x+4x = 28x, +x = 29x"),
    (None, [0x11, BUF & 0xFF, BUF >> 8, 0x19], "hl += BUF"),
    (None, [0x11, (PKT + 2) & 0xFF, PKT >> 8, 0x06, ND], "de = PKT+2, b = 29"),
    ("cpd", [0x2A, 0x12, 0x13, 0x05], "copy"),
    (None, J(0x20, "cpd"), "jr nz, .cpd"),
    (None, [0x21, PKT & 0xFF, PKT >> 8, 0xAF, 0x06, 31], "hl = PKT, a = 0, b = 31"),
    ("sm", [0x86, 0x23, 0x05], "add [hl] / inc hl / dec b"),
    (None, J(0x20, "sm"), "jr nz, .sm"),
    (None, [0x77], "ld [hl], a        ; PKT+31 = sum"),
    # push END, then the nibble blocks, last nibble first
    (None, A16(0x21, "E"), "ld hl, END"),
    (None, [0xE5], "push hl"),
    (None, [0x11, (PKT + 31) & 0xFF, PKT >> 8], "ld de, PKT+31"),
    (None, [0x0E, 32], "ld c, 32"),
    ("nb", [0x1A], "ld a, [de]"),
    (None, [0xE6, 0x0F], "and $0F           ; low nibble"),
    (None, [0x87], "add a, a"),
    (None, [0x6F], "ld l, a"),
    (None, A16(0x26, "NTAB") if False else (lambda pc, L: [0x26, (L["NTAB"] >> 8) if L else 0]), "ld h, HIGH(NTAB)"),
    (None, [0x2A], "ld a, [hl+]"),
    (None, [0x66], "ld h, [hl]"),
    (None, [0x6F], "ld l, a"),
    (None, [0xE5], "push hl"),
    (None, [0x1A], "ld a, [de]"),
    (None, [0xCB, 0x37], "swap a"),
    (None, [0xE6, 0x0F], "and $0F           ; high nibble"),
    (None, [0x87], "add a, a"),
    (None, [0x6F], "ld l, a"),
    (None, (lambda pc, L: [0x26, (L["NTAB"] >> 8) if L else 0]), "ld h, HIGH(NTAB)"),
    (None, [0x2A], "ld a, [hl+]"),
    (None, [0x66], "ld h, [hl]"),
    (None, [0x6F], "ld l, a"),
    (None, [0xE5], "push hl"),
    (None, [0x1B], "dec de"),
    (None, [0x0D], "dec c"),
    (None, J(0x20, "nb"), "jr nz, .nb"),
    (None, [0x21, SC, 0xFF], "ld hl, SC"),
    (None, [0x0E, SB], "ld c, SB"),
    (None, [0x16, 0x83], "ld d, $83         ; start, fast, internal"),
    (None, [0x1E, 0x03], "ld e, $03         ; stop"),
    ("L", [0x3E, 0xFF], "ld a, $FF         ; listen: SO stays high"),
    (None, [0xE0, SB], "ldh [SB], a"),
    (None, [0x3E, 0x83], "ld a, $83"),
    (None, [0xE0, SC], "ldh [SC], a"),
] + [x for k in range(3) for x in [
    (("P" if k == 0 else None), [0xF0, SB], "ldh a, [SB]"),
    (None, [0x3C], "inc a             ; $FF -> 0"),
    (None, J(0x20, "F"), "jr nz, .F         ; a 0 bit: command"),
]] + [
    (None, [0xF0, SC], "ldh a, [SC]"),
    (None, [0x87], "add a, a"),
    (None, J(0x38, "P"), "jr c, .P"),
    (None, J(0x18, "L"), "jr .L"),
    ("F", [0x00] * DELAY, "delay %d M" % DELAY),
    (None, [0x73], "ld [hl], e        ; stop"),
    (None, [0x3E, 0x55], "ld a, $55"),
    (None, [0xE2], "ld [c], a         ; SB = $55"),
    (None, [0xE0, DIV], "ldh [DIV], a      ; DIV reset"),
    (None, [0x72], "ld [hl], d        ; start (slot 0)"),
    (None, [0x72], "ld [hl], d        ; token 0 (slot 2)"),
    (None, [0xC9], "ret               ; -> nibble blocks -> END"),
    ("E", [0x3E, 0xFF], "ld a, $FF"),
    (None, [0xE0, SB], "ldh [SB], a"),
    (None, [0xFA, IDX & 0xFF, IDX >> 8], "ld a, [IDX]"),
    (None, [0x6F], "ld l, a"),
    (None, [0xFA, (IDX + 1) & 0xFF, (IDX + 1) >> 8], "ld a, [IDX+1]"),
    (None, [0x67], "ld h, a"),
    (None, [0x23], "inc hl"),
    (None, [0x7C], "ld a, h"),
    (None, [0xFE, NCHUNK >> 8], "cp HIGH(NCHUNK)"),
    (None, J(0x20, "ok"), "jr nz, .ok"),
    (None, [0x7D], "ld a, l"),
    (None, [0xFE, NCHUNK & 0xFF], "cp LOW(NCHUNK)"),
    (None, J(0x20, "ok"), "jr nz, .ok"),
    (None, A16(0xCD, "W"), "call WRAP        ; pass done: next frame"),
    (None, A16(0xCD, "SH"), "call SHOW"),
    (None, [0x3E, 0x10, 0xE0, P1, 0xF0, P1, 0xF0, P1, 0xCB, 0x57], "SELECT held?"),
    (None, J(0x20, "ns"), "jr nz, .ns"),
    ("psr", [0xF0, P1, 0xCB, 0x57], "wait for release"),
    (None, J(0x28, "psr"), "jr z, psr"),
    (None, A16(0xC3, "PV"), "jp PV             ; back to preview"),
    ("ns", [0x00], ""),
    (None, [0x21, 0, 0], "ld hl, 0          ; wrap"),
    ("ok", [0x7D], "ld a, l"),
    (None, [0xEA, IDX & 0xFF, IDX >> 8], "ld [IDX], a"),
    (None, [0x7C], "ld a, h"),
    (None, [0xEA, (IDX + 1) & 0xFF, (IDX + 1) >> 8], "ld [IDX+1], a"),
    (None, A16(0xC3, "Q"), "jp Q"),
]
# WRAP: d-pad adjusts exposure; wait for the capture; copy it to BUF;
# start the next capture.
def r16(op, a):
    return [op, a & 0xFF, a >> 8]
payload += [
    ("W", [0x3E, 0x20], "WRAP: ld a, $20  ; d-pad"),
    (None, [0xE0, P1], "ldh [P1], a"),
    (None, [0xF0, P1, 0xF0, P1, 0xF0, P1, 0xF0, P1], "ldh a, [P1] x4"),
    (None, [0x47], "ld b, a           ; bit 2 up, bit 3 down (0 = held)"),
    # v8: act on a new press; when held, repeat after 2 more calls, then
    # every 2nd call (b = $FF: treat as nothing held)
    (None, [0x2F, 0xE6, 0x0F, 0x4F], "c = pressed (1 = held)"),
    (None, r16(0x21, LPAD), "ld hl, LPAD"),
    (None, [0x7E, 0x71, 0xB9], "ld a, [hl] / ld [hl], c / cp c"),
    (None, r16(0x21, RCNT), "ld hl, RCNT"),
    (None, J(0x20, "pn"), "jr nz, .pn        ; changed: act"),
    (None, [0x79, 0xB7], "ld a, c / or a"),
    (None, J(0x28, "pn"), "jr z, .pn         ; nothing held"),
    (None, [0x34, 0x7E, 0xFE, 0x03], "inc [hl] / cp 3"),
    (None, J(0x30, "pr"), "jr nc, .pr        ; repeat"),
    (None, [0x06, 0xFF], "ld b, $FF         ; held, not yet: ignore"),
    (None, J(0x18, "pg"), "jr .pg"),
    ("pr", [0x36, 0x01], "ld [hl], 1"),
    (None, J(0x18, "pg"), "jr .pg"),
    ("pn", [0x36, 0x00], "ld [hl], 0"),
    ("pg", [0x00], ""),
    (None, [0x3E, 0x10], "ld a, $10"),
    (None, [0xE0, P1], "ldh [P1], a       ; back to buttons"),
    (None, r16(0xFA, EXP), "ld a, [EXP]"),
    (None, [0x57], "ld d, a"),
    (None, r16(0xFA, EXP + 1), "ld a, [EXP+1]"),
    (None, [0x5F], "ld e, a           ; de = exposure"),
    (None, [0xCB, 0x50], "bit 2, b"),
    (None, J(0x20, "nu"), "jr nz, .nu"),
    (None, [0x7A], "ld a, d"),
    (None, [0xFE, 0xC0], "cp $C0"),
    (None, J(0x30, "nu"), "jr nc, .nu        ; max"),
    (None, [0x62, 0x6B, 0xCB, 0x3C, 0xCB, 0x1D, 0xCB, 0x3C, 0xCB, 0x1D], "hl = de >> 2"),
    (None, [0x19], "add hl, de        ; x1.25"),
    (None, [0x54, 0x5D], "de = hl"),
    ("nu", [0xCB, 0x58], "bit 3, b"),
    (None, J(0x20, "nd"), "jr nz, .nd"),
    (None, [0x7A], "ld a, d"),
    (None, [0xB7], "or a"),
    (None, J(0x20, "dd"), "jr nz, .dd"),
    (None, [0x7B], "ld a, e"),
    (None, [0xFE, 0x40], "cp $40"),
    (None, J(0x38, "nd"), "jr c, .nd         ; min"),
    ("dd", [0x62, 0x6B, 0xCB, 0x3C, 0xCB, 0x1D, 0xCB, 0x3C, 0xCB, 0x1D], "hl = de >> 2"),
    (None, [0x7B, 0x95, 0x5F, 0x7A, 0x9C, 0x57], "de -= hl          ; x0.75"),
    ("nd", [0x7A], "ld a, d"),
    (None, r16(0xEA, EXP), "ld [EXP], a"),
    (None, r16(0xFA, A04), "ld a, [A04]"),
    (None, [0x4F], "ld c, a           ; left/right: Vref (A004 bits 0-2)"),
    (None, [0xCB, 0x40], "bit 0, b          ; right"),
    (None, J(0x20, "vr"), "jr nz, .vr"),
    (None, [0xE6, 0x07, 0xFE, 0x07], "and 7 / cp 7"),
    (None, J(0x28, "vr"), "jr z, .vr"),
    (None, [0x0C], "inc c"),
    ("vr", [0xCB, 0x48], "bit 1, b          ; left"),
    (None, J(0x20, "vl"), "jr nz, .vl"),
    (None, [0x79, 0xE6, 0x07], "ld a, c / and 7"),
    (None, J(0x28, "vl"), "jr z, .vl"),
    (None, [0x0D], "dec c"),
    ("vl", [0x79], "ld a, c"),
    (None, r16(0xEA, A04), "ld [A04], a"),
    (None, [0x7B], "ld a, e"),
    (None, r16(0xEA, EXP + 1), "ld [EXP+1], a"),
    ("wt", r16(0xFA, 0xA000), "ld a, [$A000]"),
    (None, [0xE6, 0x01], "and 1"),
    (None, J(0x20, "wt"), "jr nz, .wt        ; capture running"),
    (None, [0xAF], "xor a"),
    (None, r16(0xEA, 0x4000), "ld [$4000], a     ; RAM bank 0 (read only)"),
    (None, [0x21, 0x00, 0xA1], "ld hl, $A100      ; last captured image"),
    (None, r16(0x11, BUF), "ld de, BUF"),
    (None, [0x01, 0x00, 0x0E], "ld bc, 3584"),
    ("cy", [0x2A, 0x12, 0x13, 0x0B, 0x78, 0xB1], "copy"),
    (None, J(0x20, "cy"), "jr nz, .cy"),
    (None, [0x3E, 0x10], "ld a, $10"),
    (None, r16(0xEA, 0x4000), "ld [$4000], a     ; camera registers"),
    (None, [0x21, FRM & 0xFF, FRM >> 8, 0x34], "inc [FRM]"),
    (None, r16(0xFA, EXP), "ld a, [EXP]"),
    (None, r16(0xEA, INFO + 0), "info: exposure hi"),
    (None, r16(0xEA, 0xA002), "ld [$A002], a"),
    (None, r16(0xFA, EXP + 1), "ld a, [EXP+1]"),
    (None, r16(0xEA, INFO + 1), "info: exposure lo"),
    (None, r16(0xEA, 0xA003), "ld [$A003], a"),
    (None, r16(0xFA, A04), "ld a, [A04]"),
    (None, r16(0xEA, 0xA004), "ld [$A004], a"),
    (None, r16(0xEA, INFO + 3), "info: A004"),
    (None, r16(0xFA, FRM), "ld a, [FRM]"),
    (None, r16(0xEA, INFO + 2), "info: frame"),
    (None, [0x3E, 0x03], "ld a, $03"),
    (None, r16(0xEA, 0xA000), "ld [$A000], a     ; capture (positive)"),
    (None, [0xC9], "ret"),
] + show_routine() + [
    ("MTX", list(MTX), "contrast/dither matrix"),
]
# NTAB: 256-aligned table of the 16 block addresses, then the blocks
_end = sum(len(c(0, None) if callable(c) else c) for _, c, _ in payload) + PAY_RUN
_pad = (-_end) & 0xFF
payload += [(None, [0x00] * _pad, "pad to 256")] if _pad else []
payload += [("NTAB", (lambda pc, L, v=v: [L["NB%X" % v] & 0xFF, L["NB%X" % v] >> 8] if L else [0, 0]),
             "dw NB%X" % v) for v in range(16)]
payload[-16] = ("NTAB",) + payload[-16][1:]
for v in range(16):
    payload[-16 + v] = (("NTAB" if v == 0 else None),) + payload[-16 + v][1:]
payload += [("NB%X" % v, nib_block(v), "nibble %X (96 M)" % v) for v in range(16)]

def boot(n):
    return [
        (None, [0xF3], "di"),
        (None, [0x31, 0xFE, 0xFF], "ld sp, $FFFE"),
        (None, [0xAF], "xor a"),
        (None, [0xE0, 0xFF], "ldh [IE], a"),
        (None, [0xE0, 0x0F], "ldh [IF], a"),
        (None, [0x3E, 0x80], "ld a, $80"),
        (None, [0xE0, BCPS], "ldh [BCPS], a    ; auto-inc"),
        (None, [0xAF], "xor a"),
        (None, [0xE0, BCPD], "ldh [BCPD], a"),
        (None, [0xE0, BCPD], "ldh [BCPD], a"),
        (None, [0x3E, 0xFF], "ld a, $FF        ; colours 1-3: white"),
        (None, [0x0E, 0x06], "ld c, 6"),
        ("p", [0xE0, BCPD], "ldh [BCPD], a"),
        (None, [0x0D], "dec c"),
        (None, J(0x20, "p"), "jr nz, .p"),
        (None, [0x21, 0x60, 0x80], "ld hl, $8060     ; stub image"),
        (None, [0x0E, 0x80], "ld c, $80"),
        (None, [0x06, n], "ld b, %d" % n),
        ("c", [0x2A], "ld a, [hl+]"),
        (None, [0xE2], "ld [$FF00+c], a"),
        (None, [0x0C], "inc c"),
        (None, [0x05], "dec b"),
        (None, J(0x20, "c"), "jr nz, .c"),
        (None, [0x3E, 0x81], "ld a, $81        ; LCD on"),
        (None, [0xE0, LCDC], "ldh [LCDC], a"),
        (None, [0xC3, 0x80, 0xFF], "jp $FF80"),
    ]

f = open(sys.argv[1], "w") if len(sys.argv) > 1 else sys.stdout
f.write("/* Generated by gbc/gen_resp.py - do not edit. */\n")
pout, _ = assemble(PAY_RUN, payload)
plen = sum(len(b) for _, _, b, _ in pout)
sout, _ = assemble(0xFF80, stub(plen))
n = sum(len(b) for _, _, b, _ in sout)
assert 0xFF80 + n <= 0xFFE0, hex(0xFF80 + n)   # leave room for the stack
bout, _ = emit("gb_boot", 0x8000, boot(n), f)
assert sum(len(b) for _, _, b, _ in bout) <= 0x60
emit("gb_stub", 0xFF80, stub(plen), f)
emit("gb_pay", PAY_RUN, payload, f)
f.write("#define GB_PAY_IMG_OFFSET\t0x%X\n" % (PAY_IMG - 0x8000))
assert PAY_IMG + plen <= 0x9000, hex(PAY_IMG + plen)

# Real Game Boy Color (EverDrive) ROM: gbc_webcam.gbc.
#   boot (ROM): clear VRAM and tile attributes, park the payload image in
#     VRAM $8000 (safe while carts are swapped; LCD shows only palette 0,
#     all 4 colours equal, so the bytes don't show), copy the stub to HRAM.
#   stub (HRAM, as gbc_hotswap): blink blue; wait for A released then
#     pressed (swap the EverDrive for the camera first); LCD off in vblank;
#     copy VRAM $8000 -> WRAM $C000; jp $C000 (green, camera, replies).
if len(sys.argv) > 2:
    VIMG, IMG = 0x8000, 0x1000
    pimg = bytes(b for _, _, bb, _ in pout for b in bb)
    assert VIMG + len(pimg) <= 0x9000, hex(len(pimg))
    def gstub(n):
        return [
            ("go", [0x11, BLUE & 0xFF, BLUE >> 8], "ld de, BLUE"),
            ("rel", A16(0xCD, "fr"), "call FRAME: wait for A released"),
            (None, [0xCB, 0x47], "bit 0, a"),
            (None, J(0x28, "rel"), "jr z, rel"),
            ("prs", A16(0xCD, "fr"), "call FRAME: wait for A pressed"),
            (None, [0xCB, 0x47], "bit 0, a"),
            (None, J(0x20, "prs"), "jr nz, prs"),
            (None, [0xAF, 0xE0, LCDC], "LCD off (FRAME returns in vblank)"),
            (None, [0x21, VIMG & 0xFF, VIMG >> 8, 0x11, PAY_RUN & 0xFF, PAY_RUN >> 8,
                    0x01, n & 0xFF, n >> 8], "VRAM image -> WRAM"),
            ("cp", [0x2A, 0x12, 0x13, 0x0B, 0x78, 0xB1], "copy"),
            (None, J(0x20, "cp"), "jr nz, cp"),
            (None, [0xC3, PAY_RUN & 0xFF, PAY_RUN >> 8], "jp payload"),
            ("fr", [0xF0, LY, 0xFE, 144], "FRAME: wait for vblank"),
            (None, J(0x20, "fr"), "jr nz"),
            ("f2", [0xF0, LY, 0xFE, 145], ""),
            (None, J(0x20, "f2"), "jr nz (once per frame)"),
            (None, [0x21, 0xF8, 0xFF, 0x34, 0x7E, 0xE6, 0x10], "CNT ($FFF8)++ / and $10"),
            (None, [0x01, 0x00, 0x00], "ld bc, 0 (black)"),
            (None, J(0x28, "pp"), "jr z, pp"),
            (None, [0x42, 0x4B], "bc = de"),
            ("pp", [0x3E, 0x80, 0xE0, BCPS, 0x2E, 0x04], "BCPS = $80, l = 4"),
            ("pl", [0x79, 0xE0, BCPD, 0x78, 0xE0, BCPD, 0x2D], "all 4 colours"),
            (None, J(0x20, "pl"), "jr nz, pl"),
            (None, [0x3E, 0x10, 0xE0, P1, 0xF0, P1, 0xF0, P1, 0xF0, P1, 0xC9], "buttons -> a; ret"),
        ]
    gout, _ = assemble(0xFF80, gstub(len(pimg)))
    gimg = bytes(b for _, _, bb, _ in gout for b in bb)
    assert 0xFF80 + len(gimg) <= 0xFFF8, hex(0xFF80 + len(gimg))
    GST = IMG + len(pimg)
    rboot = [
        (None, [0xF3, 0x31, 0xFE, 0xFF, 0xAF, 0xE0, 0xFF, 0xE0, 0x0F], "di, sp, IE = IF = 0"),
        (None, [0xF0, LCDC, 0x87], "LCD on?"),
        (None, J(0x30, "off"), "jr nc, off"),
        ("vb", [0xF0, LY, 0xFE, 144], "wait for vblank"),
        (None, J(0x20, "vb"), ""),
        ("off", [0xAF, 0xE0, LCDC], "LCD off"),
        (None, [0xE0, 0x4F, 0x21, 0x00, 0x80, 0x01, 0x00, 0x20], "VBK 0: clear $8000-$9FFF"),
        ("c1", [0xAF, 0x22, 0x0B, 0x78, 0xB1], ""),
        (None, J(0x20, "c1"), ""),
        (None, [0x3C, 0xE0, 0x4F, 0x21, 0x00, 0x98, 0x01, 0x00, 0x08], "VBK 1: attributes"),
        ("c2", [0xAF, 0x22, 0x0B, 0x78, 0xB1], ""),
        (None, J(0x20, "c2"), ""),
        (None, [0xE0, 0x4F], "VBK 0"),
        (None, [0x21, IMG & 0xFF, IMG >> 8, 0x11, VIMG & 0xFF, VIMG >> 8,
                0x01, len(pimg) & 0xFF, len(pimg) >> 8], "payload image -> VRAM"),
        ("c3", [0x2A, 0x12, 0x13, 0x0B, 0x78, 0xB1], ""),
        (None, J(0x20, "c3"), ""),
        (None, [0x21, GST & 0xFF, GST >> 8, 0x11, 0x80, 0xFF, 0x0E, len(gimg)], "stub -> HRAM"),
        ("c4", [0x2A, 0x12, 0x13, 0x0D], ""),
        (None, J(0x20, "c4"), ""),
        (None, [0x3E, 0x81, 0xE0, LCDC], "LCD on"),
        (None, [0xC3, 0x80, 0xFF], "jp $FF80"),
    ]
    rout, _ = assemble(0x150, rboot)
    # header logo bytes ($0104-$0133) the boot ROM checks
    logo = bytes.fromhex("ceed6666cc0d000b03730083000c000d0008111f8889000edccc6ee6ddddd999bbbb67636e0eecccdddc999fbbb9333e")
    rom = bytearray(0x8000)
    rom[0x100:0x104] = bytes([0x00, 0xC3, 0x50, 0x01])
    rom[0x104:0x134] = logo
    rom[0x134:0x143] = b"GBCWEBCAM".ljust(15, b"\0")
    rom[0x143] = 0xC0
    rom[0x14A] = 0x01; rom[0x14B] = 0x33
    x = 0
    for i in range(0x134, 0x14D):
        x = (x - rom[i] - 1) & 0xFF
    rom[0x14D] = x
    for pc, lab, b, txt in rout:
        rom[pc:pc + len(b)] = bytes(b)
    assert 0x150 + sum(len(b) for _, _, b, _ in rout) <= IMG
    rom[IMG:IMG + len(pimg)] = pimg
    rom[GST:GST + len(gimg)] = gimg
    g = sum(rom) - rom[0x14E] - rom[0x14F]
    rom[0x14E] = (g >> 8) & 0xFF; rom[0x14F] = g & 0xFF
    open(sys.argv[2], "wb").write(rom)
    with open(os.path.splitext(sys.argv[2])[0] + ".lst", "w") as lf:
        for pc, lab, b, txt in rout + gout:
            lf.write("%04X %-5s %-30s %s\n" % (pc, (lab + ":") if lab else "", " ".join("%02X" % v for v in b), txt))
    sys.stderr.write("wrote %s: payload %d bytes, HRAM stub %d bytes\n" % (sys.argv[2], len(pimg), len(gimg)))
