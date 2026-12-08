# Builds the Game Boy Color ROM and code (gbc/), then the GBA multiboot
# image (gba/). The Wii program is built on NetBSD: cd wii && make
all:
	$(MAKE) -C gbc
	$(MAKE) -C gba

clean:
	$(MAKE) -C gbc clean
	$(MAKE) -C gba clean
