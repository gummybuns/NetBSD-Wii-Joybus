# Game Boy Color side: generates the GBC ROM (gbc_dumper.gbc, for a flash cart)
# and the same code as ../gba/source/gb_code.h for the GBA multiboot image.
all: gbc_dumper.gbc

gbc_dumper.gbc ../gba/source/gb_code.h: gen_dump.py asm.py
	python3 gen_dump.py ../gba/source/gb_code.h gbc_dumper.gbc

clean:
	rm -f gbc_dumper.gbc gbc_dumper.lst ../gba/source/gb_code.h
