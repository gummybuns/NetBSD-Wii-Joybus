/*
 * gbc_mbresp - Wii side frame receiver (v3: GB Camera)
 *
 * v7: sends identify asking for 128 reply bytes = 256 groups "1 d d 1" =
 * 32 data bytes: frame, chunk, 29 data bytes, 8-bit sum of the first 31.
 * Chunks 0-123 are the 3584-byte picture (128x112, 2 bits per pixel, Game
 * Boy tiles); chunk 124 is info (exposure hi, lo, frame, A004).
 *
 * The Game Boy sends each capture once round (one pass), then the next.
 * Missed chunks keep the previous picture's data. When the frame number
 * changes, the finished picture is drawn in the terminal and written to
 * the PGM file (-o, default cam.pgm).
 *
 * -r DIR records: each finished frame is also written as DIR/frame_NNNNN.pgm
 * and DIR/frames.ffconcat lists them with how long each was shown, so
 *   ffmpeg -f concat -i DIR/frames.ffconcat -fps_mode vfr \
 *       -vf scale=512:448:flags=neighbor -pix_fmt yuv420p out.mp4
 * makes a video at the real speed. ^C stops cleanly.
 *
 * -y FILE streams: every finished frame goes to FILE ("-" = stdout) as
 * YUV4MPEG (128x112 grey), e.g. to a Linux PC as a virtual webcam:
 *   PC:  nc -l 5000 | ffmpeg -use_wallclock_as_timestamps 1 \
 *            -f yuv4mpegpipe -i - -vf fps=15,scale=512:448:flags=neighbor \
 *            -pix_fmt yuv420p -f v4l2 /dev/video10
 *   Wii: ./frame -y - | nc PC 5000
 * With -y -, status lines go to stderr and the terminal picture is off.
 */
#include <sys/ioctl.h>

#include <sys/stat.h>

#include <err.h>
#include <errno.h>
#include <signal.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "../../../wiishared/lib/gcport_ioctl.h"

#define DEFAULT_DEV	"/dev/gcport0"
#define DELAY		50
#define FRAME		3584
#define NIMG		124	/* image chunks; chunk 124 = info */
#define NCHUNK		125
#define ND		29	/* data bytes per chunk */
#define PKT		32
#define REPLY		128
#define W		128
#define H		112

static volatile sig_atomic_t stop;

static void
onint(int sig)
{
	(void)sig;
	stop = 1;
}

static double
now(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
}

/* 256 nibbles -> 32 bytes; -1 if a group is malformed or the sum is wrong. */
static int
decode(const uint8_t in[REPLY], uint8_t pkt[PKT])
{
	int g, nib, sum = 0;

	memset(pkt, 0, PKT);
	for (g = 0; g < PKT * 8; g++) {
		nib = (in[g / 2] >> (g % 2 ? 0 : 4)) & 0xF;
		if ((nib & 0x9) != 0x9)
			return -1;
		pkt[g / 8] |= (nib == 0xF) << (7 - g % 8);
	}
	for (g = 0; g < PKT - 1; g++)
		sum += pkt[g];
	return (sum & 0xFF) == pkt[PKT - 1] ? 0 : -1;
}

/* Game Boy colour 0..3 (0 = white) of pixel x, y. */
static int
pixel(const uint8_t *f, int x, int y)
{
	int t = (y / 8) * 16 + x / 8, b = 7 - x % 8;
	const uint8_t *row = f + t * 16 + (y % 8) * 2;

	return ((row[0] >> b) & 1) | ((row[1] >> b) & 1) << 1;
}

static void
write_y4m(FILE *fp, const uint8_t *f)
{
	static const uint8_t shade[4] = { 255, 170, 85, 0 };
	int x, y;

	fputs("FRAME\n", fp);
	for (y = 0; y < H; y++)
		for (x = 0; x < W; x++)
			fputc(shade[pixel(f, x, y)], fp);
	fflush(fp);
}

static void
write_pgm(const char *path, const uint8_t *f)
{
	static const uint8_t shade[4] = { 255, 170, 85, 0 };
	char tmp[1024];
	FILE *fp;
	int x, y;

	snprintf(tmp, sizeof(tmp), "%s.tmp", path);
	if ((fp = fopen(tmp, "w")) == NULL)
		err(1, "%s", tmp);
	fprintf(fp, "P5\n%d %d\n255\n", W, H);
	for (y = 0; y < H; y++)
		for (x = 0; x < W; x++)
			fputc(shade[pixel(f, x, y)], fp);
	fclose(fp);
	rename(tmp, path);
}

/* 64 x 28 characters, each the average of 2 x 4 pixels. */
static void
draw(const uint8_t *f)
{
	static const char ramp[] = " .:-=+*#%@";	/* light -> dark */
	int cx, cy, x, y, sum;

	printf("\033[H\033[J");
	for (cy = 0; cy < H / 4; cy++) {
		for (cx = 0; cx < W / 2; cx++) {
			sum = 0;
			for (y = 0; y < 4; y++)
				for (x = 0; x < 2; x++)
					sum += pixel(f, cx * 2 + x, cy * 4 + y);
			putchar(ramp[sum * 9 / 24]);
		}
		putchar('\n');
	}
}

int
main(int argc, char **argv)
{
	const char *dev = DEFAULT_DEV, *pgm = "cam.pgm", *rec = NULL, *y4m = NULL;
	FILE *msg = stdout, *yf = NULL;
	char path[1024];
	FILE *cf = NULL;
	double tprev = 0;
	int nrec = 0;
	struct si_payload p;
	uint8_t out[1] = { 0x00 }, in[REPLY], pkt[PKT];
	static uint8_t img[NIMG * ND], have[NCHUNK];
	uint32_t status;
	int ch, secs = 0, quiet = 0, i, idx, fr, cur = -1, nhave = 0;
	int frames = 0, exposure = -1, a004 = 0;
	unsigned long polls = 0, good = 0;
	double t0, tlast;

	while ((ch = getopt(argc, argv, "d:s:o:qr:y:")) != -1) {
		switch (ch) {
		case 'd': dev = optarg; break;
		case 's': secs = atoi(optarg); break;
		case 'o': pgm = optarg; break;
		case 'q': quiet = 1; break;
		case 'r': rec = optarg; break;
		case 'y': y4m = optarg; break;
		default:
			fprintf(stderr, "frame [-d dev] [-s seconds (0 = forever)] "
			    "[-o out.pgm] [-q (no picture in terminal)] [-r dir (record)]\n"
			    "\t[-y file|- (YUV4MPEG stream)]\n");
			return 1;
		}
	}
	int fd = open(dev, O_RDONLY);
	if (fd < 0)
		err(1, "%s", dev);

	if (y4m != NULL) {
		if (strcmp(y4m, "-") == 0) {
			yf = stdout;
			msg = stderr;
			quiet = 1;
		} else if ((yf = fopen(y4m, "w")) == NULL)
			err(1, "%s", y4m);
		fprintf(yf, "YUV4MPEG2 W%d H%d F1:1 Ip A1:1 Cmono\n", W, H);
		fflush(yf);
	}
	if (rec != NULL) {
		if (mkdir(rec, 0755) != 0 && errno != EEXIST)
			err(1, "%s", rec);
		snprintf(path, sizeof(path), "%s/frames.ffconcat", rec);
		if ((cf = fopen(path, "w")) == NULL)
			err(1, "%s", path);
		fprintf(cf, "ffconcat version 1.0\n");
		fflush(cf);
	}
	signal(SIGINT, onint);
	t0 = tlast = now();
	while (!stop && (secs == 0 || now() < t0 + secs)) {
		memset(in, 0, sizeof(in));
		p.in = in;
		p.out = out;
		p.insize = REPLY;
		p.outsize = 1;
		p.status = &status;
		udelay(DELAY);
		if (ioctl(fd, SI_SEND, &p) != 0) {
			if (stop)
				break;
			errx(1, "ioctl failed");
		}
		polls++;
		if (decode(in, pkt) < 0)
			continue;
		idx = pkt[1];
		fr = pkt[0];
		if (idx >= NCHUNK)
			continue;
		good++;
		if (fr != cur) {
			if (cur >= 0 && nhave > 0) {
				frames++;
				write_pgm(pgm, img);
				if (yf != NULL)
					write_y4m(yf, img);
				if (cf != NULL) {
					double tn = now();
					if (nrec > 0)
						fprintf(cf, "duration %.3f\n",
						    tn - tprev);
					snprintf(path, sizeof(path),
					    "%s/frame_%05d.pgm", rec, ++nrec);
					write_pgm(path, img);
					fprintf(cf, "file 'frame_%05d.pgm'\n",
					    nrec);
					fflush(cf);
					tprev = tn;
				}
				if (!quiet)
					draw(img);
				int hist[4] = { 0 }, y, x;
				for (y = 0; y < H; y++)
					for (x = 0; x < W; x++)
						hist[pixel(img, x, y)]++;
				fprintf(msg, "frame %d (#%d): %d/%d chunks new, "
				    "%.2f s, exposure $%04X, Vref %.1f V, %.0f%% good polls; "
				    "pixels white %d light %d dark %d black %d\n",
				    frames, cur, nhave, NCHUNK, now() - tlast,
				    exposure, (a004 & 7) * 0.5, 100.0 * good / polls,
				    hist[0], hist[1], hist[2], hist[3]);
				fflush(msg);
				tlast = now();
			}
			cur = fr;
			memset(have, 0, sizeof(have));
			nhave = 0;
		}
		if (idx == NIMG)
		{
			exposure = pkt[2] << 8 | pkt[3];
			a004 = pkt[5];
		}
		else
			for (i = 0; i < ND; i++)
				if (idx * ND + i < FRAME)
					img[idx * ND + i] = pkt[2 + i];
		if (!have[idx]) {
			have[idx] = 1;
			nhave++;
		}
	}
	close(fd);
	if (cf != NULL) {
		if (nrec > 0)	/* the last frame: shown until stop */
			fprintf(cf, "duration %.3f\nfile 'frame_%05d.pgm'\n",
			    now() - tprev, nrec);
		fclose(cf);
		fprintf(msg, "recorded %d frames in %s; make a video with:\n"
		    "  ffmpeg -f concat -i %s/frames.ffconcat -fps_mode vfr "
		    "-vf scale=512:448:flags=neighbor -pix_fmt yuv420p out.mp4\n",
		    nrec, rec, rec);
	}
	if (yf != NULL && yf != stdout)
		fclose(yf);
	fprintf(msg, "total: %lu polls, %lu good, %d frames, last picture in %s\n",
	    polls, good, frames, pgm);
	return 0;
}
