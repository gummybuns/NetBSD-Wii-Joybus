/*
 * gbc-dumper - Wii side
 *
 * Receives a Game Boy cartridge ROM from the multibooted, GBC-mode GBA.
 * v2: each identify asks for 128 reply bytes (the SI maximum) = 256 groups
 * "1 d d 1" = 32 bytes: chunk (3 bytes, big endian), 28 ROM bytes (offset
 * chunk * 28), 8-bit sum of the first 31.
 *
 * Flow control: the Game Boy times the pause between the end of its reply
 * and our next command (it doesn't answer that one):
 *   immediately      resend the same chunk
 *   ~2.5 ms pause    next chunk (Game Boy threshold 1.5 ms)
 *   ~7 ms pause      previous chunk (threshold 5 ms, gives up at 9.4)
 * After a good packet we pause (next/previous), otherwise we poll at once.
 *
 * The ROM size comes from header byte $148; the header checksum ($14D)
 * and global checksum ($14E-$14F) are checked at the end.
 *
 * v4: save dumps. On the GBA (yellow screen) A = ROM, B = save; chunk
 * numbers with bit 23 set are a save stream: 28 header bytes $134-$14F,
 * the save (MBC1/3/5 RAM, MBC2 512 nibbles, MBC7 EEPROM), then for MBC3
 * clock carts ($0F/$10) the 5 clock registers. Written as <title>.sav, with
 * the 48-byte clock footer emulators (VBA-M, BGB, mGBA) read: 5 current +
 * 5 latched registers as 32-bit little-endian, then a 64-bit UNIX time.
 *
 * v5: line capture (SELECT, cyan). Chunk flag bits 23-22 = 11: 4096 bytes
 * of raw samples of the Game Boy's SI line, MSB first, 8 samples 4 M (3.81
 * us) apart in each 44 M (41.96 us) period, 12 M unsampled per period. The
 * NetBSD si driver polls every port once per frame with $40 03 00; this
 * shows what that poll looks like on the wire. -p: first send $40 03 00 via
 * SICOMCSR every 2 ms for 20 s (press SELECT during it) for comparison.
 */
#include <sys/ioctl.h>

#include <ctype.h>
#include <err.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "../../wiishared/lib/gcport_ioctl.h"

#define DEFAULT_DEV	"/dev/gcport0"
#define REPLY		128
#define NBYTES		32
#define NDATA		28
#define GAP_NOW		50	/* us */
#define GAP_NEXT	2200	/* ~2.5 ms after the reply, with ioctl overhead */
#define GAP_BACK	6700	/* ~7 ms */
#define MAXROM		(8 * 1024 * 1024 + NDATA)

static double
now(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
}

/* 256 nibbles -> 32 bytes; -1 if a group is malformed or the sum is wrong. */
static int
decode(const uint8_t in[REPLY], uint8_t pkt[NBYTES])
{
	int g, nib, sum = 0;

	memset(pkt, 0, NBYTES);
	for (g = 0; g < 8 * NBYTES; g++) {
		nib = (in[g / 2] >> (g % 2 ? 0 : 4)) & 0xF;
		if ((nib & 0x9) != 0x9)
			return -1;
		pkt[g / 8] |= (nib == 0xF) << (7 - g % 8);
	}
	for (g = 0; g < NBYTES - 1; g++)
		sum += pkt[g];
	return (sum & 0xFF) == pkt[NBYTES - 1] ? 0 : -1;
}

/*
 * Header title: $134-$143 on old carts. GBC carts use $143 as the CGB flag,
 * and newer ones $13F-$142 as a 4-character manufacturer code, leaving 11
 * characters (POKEMON_SLV + AAXE). Stops at NUL; drops unprintables.
 */
static void
get_title(const uint8_t *rom, char title[17])
{
	int i, n = 16, code = 1;

	if (rom[0x143] & 0x80) {
		n = 15;
		for (i = 0x13F; i <= 0x142; i++)
			if (!isupper(rom[i]) && !isdigit(rom[i]))
				code = 0;
		if (code)
			n = 11;
	}
	for (i = 0; i < n && rom[0x134 + i]; i++)
		title[i] = isprint(rom[0x134 + i]) ? rom[0x134 + i] : '?';
	title[i] = '\0';
}

static long
rom_size(uint8_t code)
{
	switch (code) {
	case 0x52: return 72 * 16384L;
	case 0x53: return 80 * 16384L;
	case 0x54: return 96 * 16384L;
	default: return code <= 8 ? 32768L << code : -1;
	}
}

/* Save size in bytes from the header (h = 28 bytes $134-$14F). */
static long
save_size(const uint8_t *h, int *clock, int *eeprom)
{
	static const long ram[6] = { 0, 2048, 8192, 32768, 131072, 65536 };
	uint8_t type = h[0x147 - 0x134], code = h[0x149 - 0x134];

	*clock = (type == 0x0F || type == 0x10);
	*eeprom = (type == 0x22);
	switch (type) {
	case 0x02: case 0x03: case 0x0F: case 0x10: case 0x12: case 0x13:
	case 0x1A: case 0x1B: case 0x1D: case 0x1E: case 0xFC:
		return code < 6 ? ram[code] : 0;
	case 0x05: case 0x06: case 0x22:
		return 512;
	default:
		return 0;
	}
}

static void
put32(FILE *fp, uint32_t v)
{
	int i;

	for (i = 0; i < 4; i++)
		fputc(v >> (8 * i) & 0xFF, fp);
}

static void
make_name(char *name, size_t len, const char *title, const char *ext)
{
	char *s = name;
	int i;

	for (i = 0; title[i] && s < name + len - 8; i++)
		if (isalnum((unsigned char)title[i]) || title[i] == '_' ||
		    title[i] == '-')
			*s++ = tolower((unsigned char)title[i]);
	if (s == name)
		s += snprintf(s, len, "rom");
	snprintf(s, len - (s - name), "%s", ext);
}

/*
 * Bursts in a line capture: sample k of byte n is at (44 n + 4 k) M.
 * A burst starts at a 0 and ends after 16 samples of 1 (idle high).
 */
static void
show_capture(const uint8_t *cap)
{
	const double M = 4.0 / 4194304 * 1e6;	/* us */
	char pat[200];
	double t, last = -1;
	int n, k, ones = 0, inb = 0, nb = 0, plen = 0;

	printf("bursts: start ms, gap ms, samples (3.81 us each, '|' = 11.4 us\n"
	    "unsampled, ends with 16 idle 1s)\n");
	for (n = 1; n < 4096; n++) {
		for (k = 0; k < 8; k++) {
			int bit = cap[n] >> (7 - k) & 1;
			t = (44.0 * n + 4 * k) * M / 1000;
			if (!inb) {
				if (bit)
					continue;
				inb = 1;
				ones = 0;
				plen = 0;
				printf("%8.3f %7.3f  ", t,
				    last < 0 ? 0.0 : t - last);
				last = t;
			}
			if (k == 0 && plen && plen < (int)sizeof(pat) - 2)
				pat[plen++] = '|';
			if (plen < (int)sizeof(pat) - 1)
				pat[plen++] = '0' + bit;
			ones = bit ? ones + 1 : 0;
			if (ones >= 16) {
				pat[plen] = '\0';
				printf("%s\n", pat);
				inb = 0;
				nb++;
			}
		}
	}
	if (inb) {
		pat[plen] = '\0';
		printf("%s (cut off)\n", pat);
		nb++;
	}
	printf("%d bursts in %.1f ms\n", nb, 4096 * 44 * M / 1000);
}

int
main(int argc, char **argv)
{
	const char *dev = DEFAULT_DEV;
	char name[64], title[17];
	struct si_payload p;
	uint8_t out[1] = { 0x00 }, in[REPLY], pkt[NBYTES];
	uint8_t *buf, hdr[0x150];
	uint32_t status, idx, want = 0, total = 0;
	unsigned gap = GAP_NOW;
	unsigned long polls = 0, good = 0, backs = 0, data = 0;
	uint8_t lastdata[12] = { 0 };
	double t0, tnext;
	int ch, fd, i, mode = -1, sendpoll = 0, clock = 0, eeprom = 0, hinted = 0;
	long size = -1, ssize = 0;
	unsigned hsum, gsum, gwant;
	FILE *fp;

	name[0] = '\0';
	while ((ch = getopt(argc, argv, "d:o:p")) != -1) {
		switch (ch) {
		case 'd': dev = optarg; break;
		case 'o': snprintf(name, sizeof(name), "%s", optarg); break;
		case 'p': sendpoll = 1; break;
		default:
			fprintf(stderr, "dump [-p] [-d dev] [-o file]\n");
			return 1;
		}
	}
	if ((buf = calloc(1, MAXROM)) == NULL)
		err(1, "calloc");
	if ((fd = open(dev, O_RDONLY)) < 0)
		err(1, "%s", dev);

	if (sendpoll) {
		uint8_t cmd[3] = { 0x40, 0x03, 0x00 }, r[8];
		double tend = now() + 20;

		printf("sending $40 03 00 every 2 ms for 20 s: press SELECT "
		    "on the GBA now\n");
		fflush(stdout);
		while (now() < tend) {
			p.in = r;
			p.out = cmd;
			p.insize = 1;
			p.outsize = 3;
			p.status = &status;
			(void)ioctl(fd, SI_SEND, &p);
			udelay(2000);
		}
		printf("now receiving\n");
	}
	t0 = now();
	tnext = t0 + 1;
	while (total == 0 || want < total) {
		memset(in, 0, sizeof(in));
		p.in = in;
		p.out = out;
		p.insize = REPLY;
		p.outsize = 1;
		p.status = &status;
		udelay(gap);
		if (ioctl(fd, SI_SEND, &p) != 0)
			errx(1, "ioctl failed");
		polls++;
		gap = GAP_NOW;
		for (i = 1; i < REPLY && in[i] == 0; i++)
			;
		if (in[0] != 0x08 || i < REPLY) {	/* not "no response" */
			data++;
			memcpy(lastdata, in, sizeof(lastdata));
		}
		if (decode(in, pkt) == 0) {
			good++;
			if ((pkt[0] & 0xC0) == 0x40)
				continue;	/* not a known stream */
			if (mode < 0) {
				mode = pkt[0] >> 6 == 3 ? 2 : pkt[0] >> 7;
				printf("%s\n", mode == 2 ? "line capture" :
				    mode ? "save dump" : "ROM dump");
				if (mode == 2) {
					size = 4096;
					total = (size + NDATA - 1) / NDATA;
				}
			} else if (mode != (pkt[0] >> 6 == 3 ? 2 : pkt[0] >> 7))
				errx(1, "the Game Boy switched dump type");
			idx = (uint32_t)(pkt[0] & 0x3F) << 16 | pkt[1] << 8 | pkt[2];
			if (idx == want && idx < MAXROM / NDATA) {
				memcpy(buf + idx * NDATA, pkt + 3, NDATA);
				want++;
				gap = GAP_NEXT;
			} else if (idx < want) {
				gap = GAP_NEXT;		/* Game Boy is behind */
			} else {
				gap = GAP_BACK;		/* Game Boy is ahead */
				backs++;
			}
			if (total == 0 && mode == 0 && want * NDATA > 0x14F) {
				size = rom_size(buf[0x148]);
				if (size < 0 || size > MAXROM - NDATA)
					errx(1, "unknown ROM size code $%02X",
					    buf[0x148]);
				total = (size + NDATA - 1) / NDATA;
				get_title(buf, title);
				printf("title \"%s\", cart type $%02X, "
				    "ROM %ld KB\n", title, buf[0x147],
				    size / 1024);
			}
			if (total == 0 && mode == 1 && want >= 1) {
				memset(hdr, 0, sizeof(hdr));
				memcpy(hdr + 0x134, buf, 28);
				get_title(hdr, title);
				ssize = save_size(buf, &clock, &eeprom);
				printf("title \"%s\", cart type $%02X, "
				    "save %ld bytes%s\n", title, hdr[0x147],
				    ssize, clock ? " + clock" : "");
				if (ssize == 0 && !clock)
					errx(1, "this cart type has no save "
					    "the dumper knows");
				size = 28 + ssize + (clock ? 5 : 0);
				total = (size + NDATA - 1) / NDATA;
			}
		}
		if (now() >= tnext) {
			double t = now() - t0;
			if (mode < 0) {
				if (!hinted++)
					printf("waiting: on the GBA (yellow "
					    "screen) press A = ROM, B = save\n");
				printf("%4.0f s: %lu polls, %lu replies with "
				    "data, 0 valid; last data:", t, polls, data);
				for (i = 0; i < (int)sizeof(lastdata); i++)
					printf(" %02x", lastdata[i]);
				printf("\n");
			} else
				printf("%4.0f s: %6.1f / %ld KB, %.2f KB/s, "
				    "good %lu of %lu polls, back %lu\n", t,
				    want * NDATA / 1024.0,
				    size > 0 ? size / 1024 : 0,
				    want * NDATA / 1024.0 / t, good, polls, backs);
			fflush(stdout);
			tnext += 1;
		}
	}
	close(fd);

	if (mode == 2) {
		if (name[0] == '\0')
			snprintf(name, sizeof(name), "capture.bin");
		if ((fp = fopen(name, "wb")) == NULL)
			err(1, "%s", name);
		fwrite(buf, 1, 4096, fp);
		fclose(fp);
		printf("wrote %s\n", name);
		show_capture(buf);
		return 0;
	}

	if (mode == 1) {
		uint8_t *ram = buf + 28;
		long n = ssize;

		if (eeprom && n == 512 && memcmp(ram, ram + 256, 256) == 0)
			n = 256;	/* 93LC56: the address wraps */
		if (name[0] == '\0')
			make_name(name, sizeof(name), title, ".sav");
		if ((fp = fopen(name, "wb")) == NULL)
			err(1, "%s", name);
		fwrite(ram, 1, n, fp);
		if (clock) {
			const uint8_t *r = ram + ssize;
			for (i = 0; i < 10; i++)	/* current, latched */
				put32(fp, r[i % 5]);
			put32(fp, (uint32_t)time(NULL));
			put32(fp, (uint32_t)((uint64_t)time(NULL) >> 32));
			printf("clock: %u d %02u:%02u:%02u%s\n",
			    (r[4] & 1) << 8 | r[3], r[2], r[1], r[0],
			    r[4] & 0x40 ? " (halted)" : "");
		}
		fclose(fp);
		printf("done: %ld bytes in %.1f s, wrote %s\n", n,
		    now() - t0, name);
		printf("(no checksum for saves: dump twice and cmp)\n");
		return 0;
	}

	for (hsum = 0, i = 0x134; i <= 0x14C; i++)
		hsum = hsum - buf[i] - 1;
	hsum &= 0xFF;
	for (gsum = 0, i = 0; i < size; i++)
		if (i != 0x14E && i != 0x14F)
			gsum += buf[i];
	gsum &= 0xFFFF;
	gwant = buf[0x14E] << 8 | buf[0x14F];
	printf("done: %ld KB in %.1f s\n", size / 1024, now() - t0);
	printf("header checksum %s ($%02X), global checksum %s "
	    "($%04X, header says $%04X)\n",
	    hsum == buf[0x14D] ? "OK" : "BAD", hsum,
	    gsum == gwant ? "OK" : "BAD", gsum, gwant);

	if (name[0] == '\0')
		make_name(name, sizeof(name), title,
		    buf[0x143] & 0x80 ? ".gbc" : ".gb");
	if ((fp = fopen(name, "wb")) == NULL)
		err(1, "%s", name);
	fwrite(buf, 1, size, fp);
	fclose(fp);
	printf("wrote %s\n", name);
	return 0;
}
