@ Position-independent Thumb stub, copied to IWRAM 0x03006000 (above the
@ 16 KB of IWRAM that becomes GBC VRAM) and called with r0 = pointer to the
@ DISPCNT value (0x0408).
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
	ldr	r1, 1f		@ dst = DISPCNT
	movs	r2, #1		@ 1 halfword, 16-bit copy
	swi	0x0B		@ CpuSet(r0 -> DISPCNT)
	swi	0x02		@ Halt -> GBC mode starts
2:	b	2b		@ not reached on hardware
	.align 2
1:	.word	0x04000000
gbc_switch_stub_end:
