# Game Boy Color side: generates the GBC ROM (gbc_webcam.gbc, for a flash cart)
# and the same code as ../gba/source/gb_code.h for the GBA multiboot image.
all: gbc_webcam.gbc

gbc_webcam.gbc ../gba/source/gb_code.h: gen_resp.py asm.py
	python3 gen_resp.py ../gba/source/gb_code.h gbc_webcam.gbc

clean:
	rm -f gbc_webcam.gbc gbc_webcam.lst ../gba/source/gb_code.h
