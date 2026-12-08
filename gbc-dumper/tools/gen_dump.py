# gbc-dumper: Game Boy / Game Boy Color cartridge dumper over joybus.
#
# gb_boot ($8000, LCD off): palette, copy the stub to HRAM, LCD on, jp $FF80.
# gb_stub (HRAM): blue; wait ~0.8 s of steady A-released (= cart in and
#   settled; without a cart the joypad reads "held"); LCD off in vblank;
#   copy the payload image $8200 -> WRAM $C000; jp $C000.
# gb_pay (WRAM): LCD on, green; then the dumper loop (see below).
#
# Link: the gbc_mbresp / gbc_everdrive build 18 responder. Each data bit is
# a group of 4 serial tokens "1 d d 1", placed by timed SC writes; the Wii
# decodes group nibbles 1111 = 1, 1001 = 0.
#
# v2 packet = 32 bytes = 256 groups = 128 reply bytes (the SI maximum):
#   chunk (3 bytes, big endian), 28 ROM bytes (ROM offset chunk * 28,
#   crossing banks where needed), 8-bit sum of the first 31.
#
# v5: SELECT on the yellow screen = line capture (cyan): 4 KB of raw SI
# samples, served like a save with chunk flag bits 23-22 = 11.
#
# v4: after the cart is in, the screen is YELLOW: press A for a ROM dump
# (green) or B for a save dump (magenta). The save stream is chunked like the
# ROM (chunk numbers carry bit 23 = save): 28 header bytes $134-$14F, then the
# save (MBC1/3/5 RAM banks at $A000 via $4000, MBC2 512 nibbles, MBC7 EEPROM
# read into WRAM first), then for MBC3 clock carts ($0F/$10) the 5 latched
# clock registers. RAM is enabled ($0A) only while a chunk is copied; nothing
# is ever written to the save. After ~2.6 s without commands (dump over) the
# Game Boy goes back to yellow.
#
# Flow control: after each reply the Game Boy does NOT answer the next
# command; it times it instead. DIV is reset at the start of the reply, so
# DIV at the next command = time since then (64 M = 61 us per tick):
#   pause < ~1.5 ms after the reply: resend the same chunk
#   pause >= ~1.5 ms:                next chunk
#   pause >= ~5 ms:                  previous chunk
#   no command for ~9.4 ms:          resend
# The Wii waits accordingly before its next command (its "signal"), then
# polls until the Game Boy answers again.
#
# Packet prep uses 4 page tables (byte -> nibble block address) so the
# Game Boy is ready again sooner. Stack moved to WRAM (65 entries).
#
# Bank switching: [$3000] = bank >> 8 (MBC5), [$2100] = bank & $FF,
# [$4000] = (bank >> 5) & 3 (MBC1 upper bits; RAM bank on MBC3/5, harmless).
# MBC1 (type $01-$03): banks $20/$40/$60 can't appear at $4000; v3 reads
# them at $0000-$3FFF in MBC1 mode 1 ($6000 = 1, upper bits in $4000).
# Crossing from such a bank into the next continues at $4000, which in
# mode 1 shows the next bank ($21/$41/$61). $6000 is only written on MBC1.

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from asm import J, A16, assemble, emit

PAY_IMG, PAY_RUN = 0x8200, 0xC000
CNT = 0xD000                    # WRAM counter
DELAY = 32
BLUE, GREEN, YELLOW, MAGENTA, CYAN = 0x7C00, 0x03E0, 0x03FF, 0x7C1F, 0x7FE0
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

G1 = [0x72, 0, 0, 0, 0, 0x72, 0, 0, 0, 0, 0x72, 0, 0, 0xE2, 0x72]   # d = 1, 20 M
G0 = [0, 0, 0, 0, 0x72, 0, 0, 0, 0, 0x72, 0x72, 0, 0, 0xE2, 0x72]   # d = 0, 20 M

def nib_block(v):
    out = []
    for k in range(4):
        g = G1 if (v >> (3 - k)) & 1 else G0
        out += g + ([0, 0, 0, 0] if k < 3 else [0xC9])   # 4 M: nops or ret
    return out


PKT, CUR, OFF = 0xD000, 0xD020, 0xD024  # packet; chunk (lo,mid,hi); ROM offset (lo,mid,hi)
MB1 = 0xD028                    # 1 = MBC1 cart (type $01-$03)
MODE, KIND, SS, TIM = 0xD029, 0xD02A, 0xD02B, 0xD02E  # 0 ROM / 1 save; save kind; size (3); clock
TV, IDL, ACT = 0xD030, 0xD033, 0xD034   # save stream position (3); idle count; dump active
RTC5 = 0xD040                   # MBC3 clock registers $08-$0C
EEBUF = 0xD500                  # MBC7 EEPROM copy (512 bytes)
SVBK, CAPBUF, TMP = 0x70, 0xD000, 0xCF00  # capture: 4 KB in WRAM bank 2
HDR = 28                        # save stream: 28 header bytes $134-$14F first
TLL = 0xD100                    # 4 pages: low-nibble block lo/hi, high-nibble lo/hi
NBYTES, NDATA = 32, 28
REPLY_M = 2 + 2 + 4 + 2 * NBYTES * 96 + 11  # DIV reset -> listening again
R = REPLY_M // 64                           # DIV ticks at reply end
T_ADV, T_BACK, T_TIME = R + 25, R + 82, 250 # 1.5 ms, 5 ms, timeout
assert R + 120 < T_TIME

def r16(op, a):
    return [op, a & 0xFF, a >> 8]

HI_NTAB = (lambda pc, L: [0x16, (L["NTAB"] >> 8) if L else 0])

payload = [
    (None, [0x31, 0x00, 0xE0], "ld sp, $E000     ; stack in WRAM (HRAM too small)"),
    (None, [0x3E, 0x81], "ld a, $81"),
    (None, [0xE0, LCDC], "ldh [LCDC], a    ; LCD on"),
    ldbc(YELLOW, "yellow: choose"),
] + setcol("s2") + [
    # byte -> nibble block address tables (TLL..TLL+$3FF)
    (None, r16(0x21, TLL), "ld hl, TLL"),
    ("tl", [0x7D, 0xE6, 0x0F, 0x87, 0x5F], "e = (v & 15) * 2"),
    (None, HI_NTAB, "ld d, HIGH(NTAB)"),
    (None, [0x1A, 0x77, 0x1C, 0x1A, 0x24, 0x77], "TLL[v], TLH[v]"),
    (None, [0x7D, 0xCB, 0x37, 0xE6, 0x0F, 0x87, 0x5F], "e = (v >> 4) * 2"),
    (None, [0x1A, 0x24, 0x77, 0x1C, 0x1A, 0x24, 0x77], "THL[v], THH[v]"),
    (None, [0x26, TLL >> 8, 0x2C], "ld h, HIGH(TLL) / inc l"),
    (None, J(0x20, "tl"), "jr nz, .tl"),
    (None, [0xAF], "xor a"),
] + [(None, r16(0xEA, a), "ld [%04X], a" % a) for a in (CUR, CUR + 1, CUR + 2, OFF, OFF + 1, OFF + 2, MB1)] + [
    (None, r16(0xFA, 0x0147), "ld a, [$0147]     ; cart type"),
    (None, [0x3D, 0xFE, 0x03], "dec a / cp 3"),
    (None, J(0x30, "nm"), "jr nc, .nm        ; not $01-$03"),
    (None, [0x3E, 0x01], "ld a, 1"),
    (None, r16(0xEA, MB1), "ld [MB1], a"),
    ("nm", [0x00], "nop"),
    (None, A16(0xC3, "CH"), "jp CHOOSE"),
    # Q: build the packet for chunk CUR (ROM offset OFF)
    ("Q", r16(0xFA, CUR + 2), "ld a, [CUR+2]"),
    (None, r16(0xEA, PKT), "ld [PKT], a       ; chunk, big endian"),
    (None, r16(0xFA, CUR + 1), "ld a, [CUR+1]"),
    (None, r16(0xEA, PKT + 1), "ld [PKT+1], a"),
    (None, r16(0xFA, CUR), "ld a, [CUR]"),
    (None, r16(0xEA, PKT + 2), "ld [PKT+2], a"),
    (None, r16(0xFA, MODE), "ld a, [MODE]"),
    (None, [0xB7], "or a"),
    (None, J(0x28, "rom"), "jr z, .rom"),
    (None, [0xFE, 0x02], "cp 2"),
    (None, A16(0xCA, "CQ"), "jp z, CAPQ"),
    (None, r16(0xFA, PKT), "ld a, [PKT]"),
    (None, [0xF6, 0x80], "or $80            ; save dump flag"),
    (None, r16(0xEA, PKT), "ld [PKT], a"),
    (None, A16(0xCD, "SD"), "call SAVEDATA"),
    (None, A16(0xC3, "SU"), "jp SUM"),
    ("rom", [0x00], "nop"),
    # bank bc = OFF >> 14 = (o2 << 2) | (o1 >> 6)
    (None, r16(0xFA, OFF + 1), "ld a, [OFF+1]"),
    (None, [0x4F], "ld c, a"),
    (None, r16(0xFA, OFF + 2), "ld a, [OFF+2]"),
    (None, [0x47], "ld b, a"),
    (None, [0xCB, 0x11, 0xCB, 0x10, 0xCB, 0x11, 0xCB, 0x10], "bc <<= 2 (rl c / rl b x2)"),
    (None, [0x48], "ld c, b"),
    (None, r16(0xFA, OFF + 2), "ld a, [OFF+2]"),
    (None, [0xCB, 0x3F, 0xCB, 0x3F, 0xCB, 0x3F, 0xCB, 0x3F, 0xCB, 0x3F, 0xCB, 0x3F], "a = o2 >> 6"),
    (None, [0x47], "ld b, a           ; bc = bank"),
    # in-bank address hl = (o1 & $3F) << 8 | o0, + $4000 unless bank 0
    (None, r16(0xFA, OFF + 1), "ld a, [OFF+1]"),
    (None, [0xE6, 0x3F, 0x67], "and $3F / ld h, a"),
    (None, r16(0xFA, OFF), "ld a, [OFF]"),
    (None, [0x6F], "ld l, a"),
    (None, [0x78, 0xB1], "ld a, b / or c"),
    (None, J(0x20, "bk"), "jr nz, .bk"),
    (None, [0x0C], "inc c             ; bank 0: select bank 1 for $4000+"),
    (None, A16(0xCD, "SEL"), "call SEL"),
    (None, [0x0D], "dec c"),
    (None, J(0x18, "rd"), "jr .rd"),
    ("bk", A16(0xCD, "SEL"), "call SEL          ; a = window base"),
    (None, [0xB4, 0x67], "or h / ld h, a"),
    ("rd", r16(0x11, PKT + 3), "ld de, PKT+3"),
    ("cp", [0x2A, 0x12, 0x13], "ld a, [hl+] / ld [de], a / inc de"),
    (None, [0xCB, 0x7C], "bit 7, h"),
    (None, J(0x28, "cq"), "jr z, .cq"),
    (None, [0x03], "inc bc            ; crossed $8000: next bank"),
    (None, A16(0xCD, "SEL"), "call SEL"),
    (None, [0x67], "ld h, a           ; window base"),
    ("cq", [0x7B, 0xFE, (PKT + 3 + NDATA) & 0xFF], "ld a, e / cp end"),
    (None, J(0x20, "cp"), "jr nz, .cp"),
    ("SU", r16(0x21, PKT), "SUM: ld hl, PKT"),
    (None, [0xAF, 0x06, NBYTES - 1], "xor a / ld b, 31"),
    ("sm", [0x86, 0x23, 0x05], "add [hl] / inc hl / dec b"),
    (None, J(0x20, "sm"), "jr nz, .sm"),
    (None, [0x77], "ld [hl], a        ; sum"),
    # push END, then per byte (last first): low-nibble block, high-nibble block
    (None, A16(0x21, "E"), "ld hl, END"),
    (None, [0xE5], "push hl"),
    (None, r16(0x11, PKT + NBYTES - 1), "ld de, last byte"),
    ("nb", [0x1A, 0x6F, 0x26, TLL >> 8], "l = byte, h = TLL"),
    (None, [0x4E, 0x24, 0x46, 0xC5], "push low-nibble block"),
    (None, [0x24, 0x4E, 0x24, 0x46, 0xC5], "push high-nibble block"),
    (None, [0x1B, 0x7B, 0x3C], "dec de / ld a, e / inc a"),
    (None, J(0x20, "nb"), "jr nz, .nb        ; until de = PKT - 1"),
    (None, [0x21, SC, 0xFF], "ld hl, SC"),
    (None, [0x0E, SB], "ld c, SB"),
    (None, [0x16, 0x83], "ld d, $83         ; start, fast, internal"),
    (None, [0x1E, 0x03], "ld e, $03         ; stop"),
    (None, [0x06, 0x00, 0xAF], "ld b, 0 / xor a"),
    (None, r16(0xEA, IDL), "ld [IDL], a       ; idle count 256 x 256 passes"),
    # L: reply-listen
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
    (None, [0x05], "dec b             ; transfer done, nothing: idle"),
    (None, J(0x20, "L"), "jr nz, .L"),
    (None, r16(0xFA, ACT), "ld a, [ACT]"),
    (None, [0xB7], "or a"),
    (None, J(0x28, "L"), "jr z, .L          ; no dump yet: wait forever"),
    (None, r16(0x21, IDL), "ld hl, IDL"),
    (None, [0x35], "dec [hl]"),
    (None, [0x21, SC, 0xFF], "ld hl, SC"),
    (None, J(0x20, "L"), "jr nz, .L"),
    (None, A16(0xC3, "CH"), "jp CHOOSE         ; ~2.6 s of silence"),
    ("F", [0x00] * DELAY, "delay %d M" % DELAY),
    (None, [0x73], "ld [hl], e        ; stop"),
    (None, [0x3E, 0x55], "ld a, $55"),
    (None, [0xE2], "ld [c], a         ; SB = $55"),
    (None, [0xE0, DIV], "ldh [DIV], a      ; DIV reset"),
    (None, [0x72], "ld [hl], d        ; start (slot 0)"),
    (None, [0x72], "ld [hl], d        ; token 0 (slot 2)"),
    (None, [0xC9], "ret               ; -> nibble blocks -> END"),
    # E: reply sent. S: signal-listen (time the next command, don't answer)
    ("E", [0x3E, 0x01], "ld a, 1"),
    (None, r16(0xEA, ACT), "ld [ACT], a"),
    (None, [0x3E, 0xFF], "ld a, $FF"),
    (None, [0xE0, SB], "ldh [SB], a"),
    ("S", [0x3E, 0xFF, 0xE0, SB], "SB = $FF"),
    (None, [0x3E, 0x83, 0xE0, SC], "SC = $83"),
    ("SP", [0xF0, DIV], "ldh a, [DIV]"),
    (None, [0xFE, T_TIME], "cp T_TIME"),
    (None, J(0x30, "keep"), "jr nc, .keep      ; nothing for a while: resend"),
    (None, [0xF0, SB, 0x3C], "ldh a, [SB] / inc a"),
    (None, J(0x20, "SF"), "jr nz, .SF        ; command seen"),
    (None, [0xF0, SC, 0x87], "ldh a, [SC] / add a"),
    (None, J(0x38, "SP"), "jr c, .SP"),
    (None, J(0x18, "S"), "jr .S"),
    ("SF", [0xF0, DIV], "ldh a, [DIV]"),
    (None, [0x47], "ld b, a"),
    (None, [0x3E, 0x03, 0xE0, SC], "SC = $03: stop"),
    (None, [0x78, 0xFE, T_BACK], "cp T_BACK"),
    (None, J(0x30, "back"), "jr nc, .back"),
    (None, [0xFE, T_ADV], "cp T_ADV"),
    (None, J(0x38, "keep"), "jr c, .keep"),
    # next: CUR += 1, OFF += 28
    (None, r16(0x21, CUR), "ld hl, CUR"),
    (None, [0x7E, 0xC6, 0x01, 0x22, 0x7E, 0xCE, 0x00, 0x22, 0x7E, 0xCE, 0x00, 0x77], "CUR += 1"),
    (None, r16(0x21, OFF), "ld hl, OFF"),
    (None, [0x7E, 0xC6, NDATA, 0x22, 0x7E, 0xCE, 0x00, 0x22, 0x7E, 0xCE, 0x00, 0x77], "OFF += 28"),
    ("keep", A16(0xC3, "Q"), "jp Q"),
    ("back", r16(0x21, CUR), "ld hl, CUR       ; previous chunk"),
    (None, [0x2A, 0xB6, 0x23, 0xB6], "a = [CUR] | [CUR+1] | [CUR+2]"),
    (None, J(0x28, "keep"), "jr z, .keep       ; already 0"),
    (None, r16(0x21, CUR), "ld hl, CUR"),
    (None, [0x7E, 0xD6, 0x01, 0x22, 0x7E, 0xDE, 0x00, 0x22, 0x7E, 0xDE, 0x00, 0x77], "CUR -= 1"),
    (None, r16(0x21, OFF), "ld hl, OFF"),
    (None, [0x7E, 0xD6, NDATA, 0x22, 0x7E, 0xDE, 0x00, 0x22, 0x7E, 0xDE, 0x00, 0x77], "OFF -= 28"),
    (None, A16(0xC3, "Q"), "jp Q"),
    # CHOOSE: yellow; A = ROM dump (green), B = save dump (magenta)
    ("CH", [0x31, 0x00, 0xE0], "CHOOSE: ld sp, $E000"),
    (None, [0xAF], "xor a"),
    (None, r16(0xEA, 0x0000), "ld [$0000], a     ; RAM off"),
    (None, r16(0xEA, ACT), "ld [ACT], a"),
] + [ldbc(YELLOW, "yellow")] + setcol("s3") + [
    (None, [0x3E, 0x10, 0xE0, P1], "P1 = $10: buttons"),
    ("cr", [0xF0, P1, 0xF0, P1, 0xE6, 0x07, 0xFE, 0x07], "A, B, SELECT released?"),
    (None, J(0x20, "cr"), "jr nz, .cr"),
    ("cw", [0xF0, P1, 0xF0, P1], "ldh a, [P1] x2"),
    (None, [0xCB, 0x47], "bit 0, a"),
    (None, J(0x28, "ca"), "jr z, .ca         ; A"),
    (None, [0xCB, 0x57], "bit 2, a"),
    (None, A16(0xCA, "CAP"), "jp z, CAPTURE     ; SELECT"),
    (None, [0xCB, 0x4F], "bit 1, a"),
    (None, J(0x20, "cw"), "jr nz, .cw"),
    (None, A16(0xCD, "SS0"), "call SAVESETUP    ; B"),
] + [ldbc(MAGENTA, "magenta: save")] + setcol("s4") + [
    (None, [0x3E, 0x01], "ld a, 1"),
    (None, J(0x18, "cg"), "jr .cg"),
    ("ca", [0x00], "nop"),
] + [ldbc(GREEN, "green: ROM")] + setcol("s5") + [
    (None, [0xAF], "xor a"),
    ("cg", r16(0xEA, MODE), "ld [MODE], a"),
    (None, [0xAF], "xor a"),
] + [(None, r16(0xEA, a), "ld [%04X], a" % a) for a in (CUR, CUR + 1, CUR + 2, OFF, OFF + 1, OFF + 2)] + [
    (None, A16(0xC3, "Q"), "jp Q"),

    # SAVESETUP: kind, size and clock from the header; MBC3 clock and MBC7
    # EEPROM are read here into WRAM (read commands only).
    ("SS0", [0xAF], "SAVESETUP: xor a"),
] + [(None, r16(0xEA, a), "ld [%04X], a" % a) for a in (KIND, SS, SS + 1, SS + 2, TIM)] + [
    (None, r16(0xFA, 0x0147), "ld a, [$0147]"),
    (None, [0x47], "ld b, a"),
] + [x for t, lab in ((0x02, "k1"), (0x03, "k1"), (0x05, "k2"), (0x06, "k2"), (0x0F, "kt"),
                      (0x10, "kt"), (0x12, "k3"), (0x13, "k3"), (0x1A, "k5"), (0x1B, "k5"),
                      (0x1D, "k5"), (0x1E, "k5"), (0xFC, "k5"), (0x22, "k7"))
     for x in [(None, [0x78, 0xFE, t], "cp $%02X" % t), (None, A16(0xCA, lab), "jp z, ." + lab)]] + [
    (None, [0xC9], "ret               ; no save"),
    ("k1", [0x3E, 0x01], "ld a, 1"),
    (None, J(0x18, "kz"), "jr .kz"),
    ("k5", [0x3E, 0x05], "ld a, 5"),
    (None, J(0x18, "kz"), "jr .kz"),
    ("kt", [0x3E, 0x01], "ld a, 1"),
    (None, r16(0xEA, TIM), "ld [TIM], a"),
    ("k3", [0x3E, 0x03], "ld a, 3"),
    ("kz", r16(0xEA, KIND), "ld [KIND], a"),
    (None, r16(0xFA, 0x0149), "ld a, [$0149]     ; RAM size code"),
    (None, [0xFE, 0x06], "cp 6"),
    (None, J(0x30, "rtc"), "jr nc, .rtc"),
    (None, [0x4F, 0x87, 0x81], "a = code * 3"),
    (None, [0x4F, 0x06, 0x00], "bc = a"),
    (None, A16(0x21, "RSZ"), "ld hl, RSZ"),
    (None, [0x09], "add hl, bc"),
    (None, [0x2A], "ld a, [hl+]"),
    (None, r16(0xEA, SS), "ld [SS], a"),
    (None, [0x2A], "ld a, [hl+]"),
    (None, r16(0xEA, SS + 1), "ld [SS+1], a"),
    (None, [0x7E], "ld a, [hl]"),
    (None, r16(0xEA, SS + 2), "ld [SS+2], a"),
    ("rtc", r16(0xFA, TIM), "ld a, [TIM]"),
    (None, [0xB7, 0xC8], "or a / ret z"),
    (None, [0x3E, 0x0A], "ld a, $0A"),
    (None, r16(0xEA, 0x0000), "ld [$0000], a     ; RAM/clock on"),
    (None, [0xAF], "xor a"),
    (None, r16(0xEA, 0x6000), "ld [$6000], a"),
    (None, [0x3C], "inc a"),
    (None, r16(0xEA, 0x6000), "ld [$6000], a     ; latch clock"),
    (None, r16(0x21, RTC5), "ld hl, RTC5"),
    (None, [0x06, 0x08], "ld b, 8"),
    ("rl", [0x78], "ld a, b"),
    (None, r16(0xEA, 0x4000), "ld [$4000], a     ; clock register b"),
    (None, r16(0xFA, 0xA000), "ld a, [$A000]"),
    (None, [0x22, 0x04, 0x78, 0xFE, 0x0D], "ld [hl+], a / inc b / cp $0D"),
    (None, J(0x20, "rl"), "jr nz, .rl"),
    (None, [0xAF], "xor a"),
    (None, r16(0xEA, 0x4000), "ld [$4000], a"),
    (None, r16(0xEA, 0x0000), "ld [$0000], a     ; off"),
    (None, [0xC9], "ret"),
    ("k2", [0x3E, 0x02], "ld a, 2           ; MBC2: 512 x 4 bits"),
    (None, J(0x18, "k512"), "jr .k512"),
    ("k7", [0x3E, 0x07], "ld a, 7           ; MBC7: EEPROM"),
    ("k512", r16(0xEA, KIND), "ld [KIND], a"),
    (None, [0x3E, 0x02], "ld a, 2"),
    (None, r16(0xEA, SS + 1), "ld [SS+1], a      ; size 512"),
    (None, r16(0xFA, KIND), "ld a, [KIND]"),
    (None, [0xFE, 0x07, 0xC0], "cp 7 / ret nz"),
    # MBC7 EEPROM (93LC56/66) at $A080: bit 7 CS, 6 CLK, 1 DI, 0 DO.
    # READ = start 1, opcode 10, 8 address bits; then 16 data bits.
    (None, [0x3E, 0x0A], "ld a, $0A"),
    (None, r16(0xEA, 0x0000), "ld [$0000], a"),
    (None, [0x3E, 0x40], "ld a, $40"),
    (None, r16(0xEA, 0x4000), "ld [$4000], a     ; MBC7 RAM enable 2"),
    (None, r16(0x21, EEBUF), "ld hl, EEBUF"),
    (None, [0x0E, 0x00], "ld c, 0           ; word address"),
    ("ew", [0x3E, 0x80], "ld a, $80"),
    (None, r16(0xEA, 0xA080), "ld [$A080], a     ; CS"),
    (None, [0x3E, 0x01], "ld a, 1"),
    (None, A16(0xCD, "EB"), "call EBIT        ; start"),
    (None, [0x3E, 0x01], "ld a, 1"),
    (None, A16(0xCD, "EB"), "call EBIT        ; READ = 10"),
    (None, [0xAF], "xor a"),
    (None, A16(0xCD, "EB"), "call EBIT"),
    (None, [0x51, 0x06, 0x08], "ld d, c / ld b, 8"),
    ("ea", [0xCB, 0x22, 0x3E, 0x00, 0x17], "sla d / ld a, 0 / rla"),
    (None, A16(0xCD, "EB"), "call EBIT        ; address bit"),
    (None, [0x05], "dec b"),
    (None, J(0x20, "ea"), "jr nz, .ea"),
    (None, [0x06, 0x10, 0x11, 0x00, 0x00], "ld b, 16 / ld de, 0"),
    ("er", [0x3E, 0x80], "ld a, $80"),
    (None, r16(0xEA, 0xA080), "ld [$A080], a     ; CLK low"),
    (None, [0x3E, 0xC0], "ld a, $C0"),
    (None, r16(0xEA, 0xA080), "ld [$A080], a     ; CLK high"),
    (None, r16(0xFA, 0xA080), "ld a, [$A080]"),
    (None, [0x1F, 0xCB, 0x13, 0xCB, 0x12], "rra / rl e / rl d  ; DO into de"),
    (None, [0x05], "dec b"),
    (None, J(0x20, "er"), "jr nz, .er"),
    (None, [0x72, 0x23, 0x73, 0x23], "store d, e (high byte first)"),
    (None, [0xAF], "xor a"),
    (None, r16(0xEA, 0xA080), "ld [$A080], a     ; CS off"),
    (None, [0x0C], "inc c"),
    (None, J(0x20, "ew"), "jr nz, .ew        ; 256 words"),
    (None, r16(0xEA, 0x4000), "ld [$4000], a"),
    (None, r16(0xEA, 0x0000), "ld [$0000], a     ; off"),
    (None, [0xC9], "ret"),
    ("EB", [0x87, 0xF6, 0x80], "EBIT: a = $80 | bit << 1"),
    (None, r16(0xEA, 0xA080), "ld [$A080], a     ; CLK low, DI"),
    (None, [0xF6, 0x40], "or $40"),
    (None, r16(0xEA, 0xA080), "ld [$A080], a     ; CLK high"),
    (None, [0xC9], "ret"),
    ("RSZ", [0, 0, 0, 0x00, 0x08, 0, 0x00, 0x20, 0, 0x00, 0x80, 0, 0x00, 0x00, 0x02, 0x00, 0x00, 0x01],
     "RAM size by $0149: 0, 2K, 8K, 32K, 128K, 64K"),

    # SAVEDATA: 28 bytes of the save stream at OFF into PKT+3
    ("SD", r16(0xFA, OFF), "SAVEDATA: TV = OFF"),
    (None, r16(0xEA, TV), "ld [TV], a"),
    (None, r16(0xFA, OFF + 1), "ld a, [OFF+1]"),
    (None, r16(0xEA, TV + 1), "ld [TV+1], a"),
    (None, r16(0xFA, OFF + 2), "ld a, [OFF+2]"),
    (None, r16(0xEA, TV + 2), "ld [TV+2], a"),
    (None, r16(0xFA, MB1), "ld a, [MB1]"),
    (None, [0xB7], "or a"),
    (None, J(0x28, "sn"), "jr z, .sn"),
    (None, [0x3E, 0x01], "ld a, 1"),
    (None, r16(0xEA, 0x6000), "ld [$6000], a     ; MBC1 mode 1: RAM banks"),
    ("sn", [0x3E, 0x0A], "ld a, $0A"),
    (None, r16(0xEA, 0x0000), "ld [$0000], a     ; RAM on (this chunk only)"),
    (None, [0xAF], "xor a"),
    (None, r16(0xEA, 0x4000), "ld [$4000], a     ; bank 0 (MBC1 mode 1 maps $0000 by it)"),
    (None, r16(0x11, PKT + 3), "ld de, PKT+3"),
    ("sb", [0xD5], "push de"),
    (None, A16(0xCD, "GB"), "call GETB"),
    (None, [0xD1, 0x12, 0x13], "pop de / ld [de], a / inc de"),
    (None, r16(0x21, TV), "ld hl, TV"),
    (None, [0x34], "inc [hl]"),
    (None, J(0x20, "si"), "jr nz, .si"),
    (None, [0x23, 0x34], "inc hl / inc [hl]"),
    (None, J(0x20, "si"), "jr nz, .si"),
    (None, [0x23, 0x34], "inc hl / inc [hl]"),
    ("si", [0x7B, 0xFE, (PKT + 3 + NDATA) & 0xFF], "ld a, e / cp end"),
    (None, J(0x20, "sb"), "jr nz, .sb"),
    (None, [0xAF], "xor a"),
    (None, r16(0xEA, 0x0000), "ld [$0000], a     ; RAM off"),
    (None, [0xC9], "ret"),

    # GETB: a = save stream byte TV. Stream: header $134-$14F (28), save
    # (SS bytes), clock registers (5, if TIM), then $FF.
    ("GB", r16(0xFA, TV), "GETB: l, h, b = TV"),
    (None, [0x6F], "ld l, a"),
    (None, r16(0xFA, TV + 1), "ld a, [TV+1]"),
    (None, [0x67], "ld h, a"),
    (None, r16(0xFA, TV + 2), "ld a, [TV+2]"),
    (None, [0x47, 0xB4], "ld b, a / or h"),
    (None, J(0x20, "gd"), "jr nz, .gd"),
    (None, [0x7D, 0xFE, HDR], "ld a, l / cp 28"),
    (None, J(0x30, "gd"), "jr nc, .gd"),
    (None, [0xC6, 0x34, 0x6F, 0x26, 0x01, 0x7E, 0xC9], "a = [$0134 + l]; ret"),
    ("gd", [0x7D, 0xD6, HDR, 0x6F, 0x7C, 0xDE, 0x00, 0x67, 0x78, 0xDE, 0x00, 0x47], "b:h:l -= 28"),
    (None, r16(0xFA, SS), "ld a, [SS]"),
    (None, [0x4F, 0x7D, 0x91, 0x5F], "e = l - SS"),
    (None, r16(0xFA, SS + 1), "ld a, [SS+1]"),
    (None, [0x4F, 0x7C, 0x99, 0x57], "d = h - SS1 - c"),
    (None, r16(0xFA, SS + 2), "ld a, [SS+2]"),
    (None, [0x4F, 0x78, 0x99], "a = b - SS2 - c"),
    (None, J(0x38, "gr"), "jr c, .gr         ; inside the save"),
    (None, [0xB2], "or d"),
    (None, J(0x20, "gf"), "jr nz, .gf"),
    (None, r16(0xFA, TIM), "ld a, [TIM]"),
    (None, [0xB7], "or a"),
    (None, J(0x28, "gf"), "jr z, .gf"),
    (None, [0x7B, 0xFE, 0x05], "ld a, e / cp 5"),
    (None, J(0x30, "gf"), "jr nc, .gf"),
    (None, [0xC6, RTC5 & 0xFF, 0x6F, 0x26, RTC5 >> 8, 0x7E, 0xC9], "a = RTC5[e]; ret"),
    ("gf", [0x3E, 0xFF, 0xC9], "ld a, $FF / ret"),
    ("gr", r16(0xFA, KIND), "ld a, [KIND]"),
    (None, [0xFE, 0x07], "cp 7"),
    (None, J(0x28, "ge"), "jr z, .ge"),
    (None, [0xFE, 0x02], "cp 2"),
    (None, J(0x28, "g2"), "jr z, .g2"),
    (None, [0x7C, 0xCB, 0x37, 0x0F, 0xE6, 0x07, 0x4F], "c = h >> 5"),
    (None, [0x78, 0x87, 0x87, 0x87, 0xB1], "a = b << 3 | c: RAM bank"),
    (None, r16(0xEA, 0x4000), "ld [$4000], a"),
    (None, [0x7C, 0xE6, 0x1F, 0xF6, 0xA0, 0x67, 0x7E, 0xC9], "a = [$A000 + (hl & $1FFF)]; ret"),
    ("g2", [0x7C, 0xF6, 0xA0, 0x67, 0x7E, 0xF6, 0xF0, 0xC9], "a = [$A000 + hl] | $F0; ret"),
    ("ge", [0x7C, 0xC6, EEBUF >> 8, 0x67, 0x7E, 0xC9], "a = EEBUF[hl]; ret"),
    # CAPTURE (SELECT): record the raw SI line, 4096 x 8 samples, one
    # sample per 4 M (3.81 us), 8 per 44 M period (no sampling for 12 M of
    # each period while the transfer restarts). Bytes MSB = earliest. Stack
    # is unusable while WRAM bank 2 is mapped, so no calls.
    ("CAP", [0x00], "CAPTURE:"),
] + [ldbc(CYAN, "cyan: capture")] + setcol("s6") + [
    (None, [0x3E, 0x02, 0xE0, SVBK], "WRAM bank 2"),
    (None, r16(0x21, CAPBUF), "ld hl, CAPBUF"),
    (None, [0x16, 0xFF, 0x1E, 0x83], "ld d, $FF / ld e, $83"),
    ("cl", [0xF0, SB], "ldh a, [SB]       ; previous 8 samples"),
    (None, [0x4F, 0x7A], "ld c, a / ld a, d"),
    (None, [0xE0, SB], "ldh [SB], a       ; $FF: SO stays high"),
    (None, [0x7B, 0xE0, SC], "ld a, e / ldh [SC], a  ; restart, fast clock"),
    (None, [0x79, 0x22], "ld a, c / ld [hl+], a"),
    (None, [0x00] * 24, "24 x nop: period 44 M"),
    (None, [0xCB, 0x6C], "bit 5, h"),
    (None, J(0x28, "cl"), "jr z, .cl         ; until $E000"),
    (None, [0x3E, 0x01, 0xE0, SVBK], "WRAM bank 1"),
    (None, [0x3E, 0x02], "ld a, 2"),
    (None, A16(0xC3, "cg"), "jp .cg            ; serve it"),
    ("CQ", r16(0xFA, PKT), "CAPQ: ld a, [PKT]"),
    (None, [0xF6, 0xC0], "or $C0            ; capture flag"),
    (None, r16(0xEA, PKT), "ld [PKT], a"),
    (None, r16(0xFA, OFF), "ld a, [OFF]"),
    (None, [0x6F], "ld l, a"),
    (None, r16(0xFA, OFF + 1), "ld a, [OFF+1]"),
    (None, [0xC6, CAPBUF >> 8, 0x67], "add $D0 / ld h, a"),
    (None, r16(0x11, TMP), "ld de, TMP"),
    (None, [0x06, NDATA], "ld b, 28"),
    (None, [0x3E, 0x02, 0xE0, SVBK], "WRAM bank 2"),
    ("cq1", [0x2A, 0x12, 0x13, 0x05], "ld a,[hl+] / ld [de],a / inc de / dec b"),
    (None, J(0x20, "cq1"), "jr nz"),
    (None, [0x3E, 0x01, 0xE0, SVBK], "WRAM bank 1"),
    (None, r16(0x21, TMP), "ld hl, TMP"),
    (None, r16(0x11, PKT + 3), "ld de, PKT+3"),
    (None, [0x06, NDATA], "ld b, 28"),
    ("cq2", [0x2A, 0x12, 0x13, 0x05], "copy"),
    (None, J(0x20, "cq2"), "jr nz"),
    (None, A16(0xC3, "SU"), "jp SUM"),

    # SEL: select ROM bank bc; returns a = high byte of the window it is
    # readable at: $40 normally; $00 for MBC1 banks $20/$40/$60, which only
    # appear at $0000-$3FFF in MBC1 mode 1 (upper bits in $4000).
    ("SEL", r16(0xFA, MB1), "SEL: ld a, [MB1]"),
    (None, [0xB7], "or a"),
    (None, J(0x28, "sd"), "jr z, .sd"),
    (None, [0x79, 0xE6, 0x1F], "ld a, c / and $1F"),
    (None, J(0x20, "m0"), "jr nz, .m0"),
    (None, [0x3E, 0x01], "ld a, 1"),
    (None, r16(0xEA, 0x6000), "ld [$6000], a     ; MBC1 mode 1"),
    (None, [0x79], "ld a, c"),
    (None, r16(0xEA, 0x2100), "ld [$2100], a     ; low 5 = 0 -> 1: $4000 shows bank+1"),
    (None, [0x79, 0x07, 0x07, 0x07, 0xE6, 0x03], "(c >> 5) & 3"),
    (None, r16(0xEA, 0x4000), "ld [$4000], a"),
    (None, [0xAF, 0xC9], "xor a / ret      ; read at $0000"),
    ("m0", [0xAF], "xor a"),
    (None, r16(0xEA, 0x6000), "ld [$6000], a     ; MBC1 mode 0"),
    ("sd", [0x78], "ld a, b"),
    (None, r16(0xEA, 0x3000), "ld [$3000], a     ; bank bit 8 (MBC5)"),
    (None, [0x79], "ld a, c"),
    (None, r16(0xEA, 0x2100), "ld [$2100], a     ; bank low 8"),
    (None, [0x07, 0x07, 0x07, 0xE6, 0x03], "(c >> 5) & 3"),
    (None, r16(0xEA, 0x4000), "ld [$4000], a     ; MBC1 upper bits"),
    (None, [0x3E, 0x40, 0xC9], "ld a, $40 / ret"),
]
assert PKT + 3 + NDATA < 0xD100 and (PKT + NBYTES - 1) & 0xFF != 0xFF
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
f.write("/* Generated by tools/gen_dump.py - do not edit. */\n")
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


# Standalone ROM for a real Game Boy Color (EverDrive): boot, clear the
# screen the menu left, copy the payload to WRAM and run it. It starts on
# the yellow screen; A dumps the cart it runs from (this ROM, 32 KB), which
# checks the link to the Wii both ways without a hot-swap.
if len(sys.argv) > 2:
    IMG = 0x1000
    pimg = bytes(b for _, _, bb, _ in pout for b in bb)
    rboot = [
        (None, [0xF3, 0x31, 0xFE, 0xFF], "di / ld sp, $FFFE"),
        (None, [0xAF, 0xE0, 0xFF, 0xE0, 0x0F], "IE = IF = 0"),
        (None, [0xF0, LCDC, 0x87], "LCD on?"),
        (None, J(0x30, "off"), "jr nc, off"),
        ("vb", [0xF0, LY, 0xFE, 144], "wait for vblank"),
        (None, J(0x20, "vb"), "jr nz, vb"),
        ("off", [0xAF, 0xE0, LCDC], "LCD off"),
        (None, [0xE0, 0x4F, 0x21, 0x00, 0x80, 0x01, 0x00, 0x20], "VBK 0: clear $8000-$9FFF"),
        ("c1", [0xAF, 0x22, 0x0B, 0x78, 0xB1], ""),
        (None, J(0x20, "c1"), "jr nz"),
        (None, [0x3C, 0xE0, 0x4F, 0x21, 0x00, 0x98, 0x01, 0x00, 0x08], "VBK 1: attributes $9800-$9FFF"),
        ("c2", [0xAF, 0x22, 0x0B, 0x78, 0xB1], ""),
        (None, J(0x20, "c2"), "jr nz"),
        (None, [0xE0, 0x4F], "VBK 0"),
        (None, [0x3E, 0x80, 0xE0, BCPS, 0x0E, 0x08, 0xAF], "palette 0 all black"),
        ("pl", [0xE0, BCPD, 0x0D], ""),
        (None, J(0x20, "pl"), "jr nz"),
        (None, [0x21, IMG & 0xFF, IMG >> 8, 0x11, PAY_RUN & 0xFF, PAY_RUN >> 8,
                0x01, len(pimg) & 0xFF, len(pimg) >> 8], "copy payload to WRAM"),
        ("cp", [0x2A, 0x12, 0x13, 0x0B, 0x78, 0xB1], ""),
        (None, J(0x20, "cp"), "jr nz"),
        (None, [0x3E, 0x81, 0xE0, LCDC], "LCD on"),
        (None, [0xC3, PAY_RUN & 0xFF, PAY_RUN >> 8], "jp payload"),
    ]
    rout, _ = assemble(0x150, rboot)
    # header logo bytes ($0104-$0133) the boot ROM checks
    logo = bytes.fromhex("ceed6666cc0d000b03730083000c000d0008111f8889000edccc6ee6ddddd999bbbb67636e0eecccdddc999fbbb9333e")
    rom = bytearray(0x8000)
    rom[0x100:0x104] = bytes([0x00, 0xC3, 0x50, 0x01])
    rom[0x104:0x134] = logo
    rom[0x134:0x143] = b"GBCDUMPER".ljust(15, b"\0")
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
    g = sum(rom) - rom[0x14E] - rom[0x14F]
    rom[0x14E] = (g >> 8) & 0xFF; rom[0x14F] = g & 0xFF
    open(sys.argv[2], "wb").write(rom)
