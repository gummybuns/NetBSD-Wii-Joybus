@ Position-independent Thumb stub, copied to IWRAM 0x03006000 (above the
@ 16 KB of IWRAM that becomes GBC VRAM) and called with r0 = pointer to the
@ DISPCNT value (0x0408).
@
@ v4: first waits until the cartridge-slot switch reads pressed
@ (WAITCNT bit 15) without a break for ~1 s. The camera is already
@ seated in its contacts but not pushed home; pushing it the last
@ millimetres presses the switch. EWRAM stops working at that point, so
@ this wait must run here in IWRAM (the stack is in IWRAM too).
@
@ The DISPCNT CGB-mode bit can only be written from code running in the
@ BIOS, so CpuSet copies the halfword. Writing HALTCNT (via SWI Halt) then
@ starts GBC mode.

	.syntax unified
	.section .rodata
	.align 2
	.global gbc_switch_stub, gbc_switch_stub_end
	.thumb
gbc_switch_stub:
	ldr	r3, 3f		@ WAITCNT
	ldr	r4, 4f		@ steady count (~1 s)
5:	movs	r5, r4		@ restart the count
6:	ldrh	r6, [r3]
	lsls	r6, r6, #16	@ bit 15 -> N
	bpl	5b		@ switch up: start over
	subs	r5, r5, #1
	bne	6b
	ldr	r1, 1f		@ dst = DISPCNT
	movs	r2, #1		@ 1 halfword, 16-bit copy
	swi	0x0B		@ CpuSet(r0 -> DISPCNT)
	swi	0x02		@ Halt -> GBC mode starts
2:	b	2b		@ not reached on hardware
	.align 2
1:	.word	0x04000000
3:	.word	0x04000204
4:	.word	0x00200000
gbc_switch_stub_end:
