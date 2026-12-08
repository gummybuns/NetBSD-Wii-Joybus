# Regenerates the Game Boy code, then builds the GBA multiboot image.
all: gba/source/gb_code.h
	$(MAKE) -C gba

gba/source/gb_code.h: tools/gen_dump.py tools/asm.py
	python3 tools/gen_dump.py $@ gbc_dumper.gbc

clean:
	$(MAKE) -C gba clean
